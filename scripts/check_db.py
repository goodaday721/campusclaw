"""数据库核查（七类清单「数据库」一类）：迁移校验 / 慢查询检测 / 回滚测试。

在 api 容器内运行：

    docker compose exec -T api python scripts/check_db.py

三项判据（任何一项不满足即以非 0 退出，供 CI 与门禁拦截）：

1. 迁移校验 —— migrations/ 下的文件齐全且非空、21 张业务表齐全、整套迁移
   可重复执行（幂等，全部 CREATE TABLE IF NOT EXISTS）；
2. 慢查询检测 —— 关键查询必须走索引（EXPLAIN 的 type 不能是 ALL），
   且单次耗时低于 SLOW_QUERY_LIMIT_MS；
3. 回滚测试 —— 事务内写入材料 + 知识条目后回滚，两张表的行数都不变，
   证明失败路径不会留下半条数据。

宿主机快捷入口：`make check-db`。
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import MIGRATIONS  # noqa: E402
from app.config import Config  # noqa: E402
from app.db.connection import get_connection, run_migration  # noqa: E402

MIGRATION_DIR = ROOT / "migrations"
# 只做合理性上限：CI 上 MySQL 刚启动、缓冲池是冷的，首次查询可能是热态的数倍。
# 索引判据由 EXPLAIN 保证（不得出现 type=ALL），这里再兜一个宽松的时间上限。
SLOW_QUERY_LIMIT_MS = 200.0

EXPECTED_TABLES = {
    "classes",
    "users",
    "materials",
    "sessions",
    "knowledge_entries",
    "knowledge_chunks",
    "class_prompts",
    "skills",
    "agents",
    "agent_skills",
    "agent_materials",
    "conversations",
    "messages",
    "mcp_servers",
    "mcp_tools_cache",
    "mcp_call_logs",
    "assignments",
    "submissions",
    "jobs",
    "wrong_questions",
    "audit_logs",
}

# (说明, SQL, 参数) —— 覆盖登录、班级隔离、检索、任务领取四条热路径。
KEY_QUERIES = [
    ("materials 按班级列表", "SELECT id FROM materials WHERE class_id = %s ORDER BY id DESC LIMIT 10", (1,)),
    ("chunks 按班级+状态", "SELECT id FROM knowledge_chunks WHERE class_id = %s AND index_status = 'ready' LIMIT 10", (1,)),
    ("users 按用户名登录", "SELECT id FROM users WHERE username = %s", ("teacher_a",)),
    ("sessions 按会话 id 校验", "SELECT user_id FROM sessions WHERE id = %s", ("probe",)),
    ("jobs 待领取任务", "SELECT id FROM jobs WHERE status = 'pending' ORDER BY id LIMIT 10", None),
]


def check_migrations(conn) -> tuple[str, str]:
    """文件齐全 + 表齐全 + 整套迁移可重放。"""
    missing = [n for n in MIGRATIONS if not (MIGRATION_DIR / n).is_file()]
    empty = [
        n for n in MIGRATIONS
        if (MIGRATION_DIR / n).is_file()
        and not (MIGRATION_DIR / n).read_text(encoding="utf-8").strip()
    ]
    if missing or empty:
        return "RED", f"迁移文件缺失 {missing} 或为空 {empty}"

    with conn.cursor() as cur:
        cur.execute(
            "SELECT table_name AS name FROM information_schema.tables "
            "WHERE table_schema = DATABASE()"
        )
        actual = {row["name"] for row in cur.fetchall()}
    absent = sorted(EXPECTED_TABLES - actual)
    if absent:
        return "RED", f"缺少业务表：{absent}（实际 {len(actual)} 张）"

    # 重放：全部是 CREATE TABLE IF NOT EXISTS，重复执行不应报错。
    try:
        for name in MIGRATIONS:
            run_migration(conn, str(MIGRATION_DIR / name))
    except Exception as exc:  # noqa: BLE001 — 重放失败就是判据不满足
        return "RED", f"迁移重放失败：{type(exc).__name__}: {exc}"

    return "PASS", f"{len(MIGRATIONS)} 个迁移文件、{len(EXPECTED_TABLES)} 张表齐全，重放无报错"


def check_slow_queries(conn) -> tuple[str, str]:
    """EXPLAIN 不允许全表扫描，且单次执行低于阈值。"""
    problems = []
    measured = []
    with conn.cursor() as cur:
        for label, sql, params in KEY_QUERIES:
            cur.execute("EXPLAIN " + sql, params)
            plan = cur.fetchall()
            worst = max((row["type"] for row in plan), default="ALL")
            started = time.perf_counter()
            cur.execute(sql, params)
            cur.fetchall()
            elapsed_ms = (time.perf_counter() - started) * 1000
            measured.append(f"{label} {elapsed_ms:.1f}ms/{worst}")
            if worst == "ALL":
                problems.append(f"{label} 全表扫描(type=ALL)")
            if elapsed_ms > SLOW_QUERY_LIMIT_MS:
                problems.append(f"{label} 超时 {elapsed_ms:.1f}ms > {SLOW_QUERY_LIMIT_MS}ms")
    if problems:
        return "RED", "；".join(problems)
    return "PASS", "；".join(measured)


def check_rollback(conn) -> tuple[str, str]:
    """事务内写入后回滚，材料与知识条目都不应留下行。"""
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM classes ORDER BY id LIMIT 1")
        class_row = cur.fetchone()
        cur.execute("SELECT id FROM users WHERE role = 'teacher' ORDER BY id LIMIT 1")
        teacher = cur.fetchone()
        if not class_row or not teacher:
            return "RED", "缺少种子数据（classes / teacher 用户）"

        class_id, teacher_id = class_row["id"], teacher["id"]
        cur.execute("SELECT COUNT(*) AS n FROM materials")
        materials_before = cur.fetchone()["n"]
        cur.execute("SELECT COUNT(*) AS n FROM knowledge_entries")
        entries_before = cur.fetchone()["n"]

        cur.execute(
            "INSERT INTO materials "
            "(class_id, uploader_user_id, filename, storage_key, mime, size) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (class_id, teacher_id, "rollback-probe.txt", "rollback-probe", "text/plain", 1),
        )
        probe_id = cur.lastrowid
        cur.execute(
            "INSERT INTO knowledge_entries (material_id, class_id, content, source) "
            "VALUES (%s, %s, %s, %s)",
            (probe_id, class_id, "rollback probe", "rollback-probe.txt"),
        )
        # 模拟写入中途失败：整体回滚，不允许半条数据落库。
        conn.rollback()

        cur.execute("SELECT COUNT(*) AS n FROM materials")
        materials_after = cur.fetchone()["n"]
        cur.execute("SELECT COUNT(*) AS n FROM knowledge_entries")
        entries_after = cur.fetchone()["n"]
        cur.execute("SELECT COUNT(*) AS n FROM materials WHERE storage_key = 'rollback-probe'")
        probe_left = cur.fetchone()["n"]

    if materials_after != materials_before or entries_after != entries_before or probe_left:
        return "RED", (
            f"回滚后残余：materials {materials_before}->{materials_after}，"
            f"knowledge_entries {entries_before}->{entries_after}，探针行 {probe_left}"
        )
    return "PASS", (
        f"写入 materials + knowledge_entries 后回滚，两表行数不变"
        f"（{materials_before} / {entries_before}）"
    )


def main() -> int:
    config = Config()
    conn = get_connection(config.db_config())
    try:
        rows = [
            ("DB-01 迁移校验", check_migrations(conn)),
            ("DB-02 慢查询检测", check_slow_queries(conn)),
            ("DB-03 回滚测试", check_rollback(conn)),
        ]
    finally:
        conn.close()

    red = 0
    for name, (status, detail) in rows:
        if status == "RED":
            red += 1
        print(f"[{status}] {name}: {detail}")
    print(f"\n汇总：{len(rows) - red} PASS / {red} RED")
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main())
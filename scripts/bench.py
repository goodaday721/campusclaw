"""关键词检索压测（七类清单「性能」一类）：并发 + P95 阈值门禁。

在 api 容器内运行（经 Nginx 打真实链路）：

    docker compose exec -T api python scripts/bench.py

选用 `mode=keyword`：走 MySQL 全文索引，不调用模型网关，压测结果只反映
本系统的链路开销，不会被外部网关的限流或额度干扰。

判据（任一不满足即非 0 退出）：
  - P95 延迟 <= BENCH_P95_MS（默认 500ms）
  - 失败率 <= BENCH_MAX_ERROR_RATE（默认 0）

结果写入 reports/bench.md（api 服务把 ./reports 挂进容器）。
宿主机快捷入口：`make bench`（跑完自动把报告 cp 回本地 reports/）。
"""
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
BASE_URL = os.environ.get("BENCH_BASE_URL", "http://web:80")
CONCURRENCY = int(os.environ.get("BENCH_CONCURRENCY", "8"))
REQUESTS_PER_WORKER = int(os.environ.get("BENCH_REQUESTS", "40"))
P95_LIMIT_MS = float(os.environ.get("BENCH_P95_MS", "500"))
MAX_ERROR_RATE = float(os.environ.get("BENCH_MAX_ERROR_RATE", "0"))
QUERY = os.environ.get("BENCH_QUERY", "一元一次方程 移项")
REPORT_PATH = ROOT / "reports" / "bench.md"

USER = {"username": "student_a", "password": "student_a_pass"}


def login() -> str:
    resp = requests.post(f"{BASE_URL}/auth/login", json=USER, timeout=30)
    resp.raise_for_status()
    return resp.json()["token"]


def one_request(token: str) -> tuple[float, bool]:
    started = time.perf_counter()
    try:
        resp = requests.post(
            f"{BASE_URL}/search",
            json={"query": QUERY, "mode": "keyword"},
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        )
        ok = resp.status_code == 200
    except requests.RequestException:
        ok = False
    return (time.perf_counter() - started) * 1000, ok


def worker(token: str) -> list[tuple[float, bool]]:
    return [one_request(token) for _ in range(REQUESTS_PER_WORKER)]


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(pct / 100 * len(ordered)) - 1))
    return ordered[idx]


def main() -> int:
    token = login()
    total = CONCURRENCY * REQUESTS_PER_WORKER
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
        batches = list(pool.map(worker, [token] * CONCURRENCY))
    wall = time.perf_counter() - started

    samples = [item for batch in batches for item in batch]
    latencies = [ms for ms, _ in samples]
    failures = sum(1 for _, ok in samples if not ok)
    error_rate = failures / len(samples) if samples else 1.0
    p50, p95, p99 = (percentile(latencies, p) for p in (50, 95, 99))
    throughput = len(samples) / wall if wall else 0.0

    p95_ok = p95 <= P95_LIMIT_MS
    error_ok = error_rate <= MAX_ERROR_RATE
    status = "PASS" if (p95_ok and error_ok) else "RED"

    print(
        f"[{status}] PERF-01 关键词检索压测: {total} 请求 / 并发 {CONCURRENCY} / "
        f"总耗时 {wall:.1f}s / 吞吐 {throughput:.1f} req/s / "
        f"P50 {p50:.1f}ms / P95 {p95:.1f}ms / P99 {p99:.1f}ms / "
        f"失败率 {error_rate:.2%}"
    )
    if not p95_ok:
        print(f"  P95 {p95:.1f}ms 超过阈值 {P95_LIMIT_MS:.0f}ms")
    if not error_ok:
        print(f"  失败率 {error_rate:.2%} 超过阈值 {MAX_ERROR_RATE:.2%}")

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        f"""# 性能压测报告（关键词检索）

- 时间：{time.strftime('%Y-%m-%d %H:%M:%S')}
- 目标：`POST {BASE_URL}/search`，`mode=keyword`（不调模型网关）
- 负载：并发 {CONCURRENCY} × 每线程 {REQUESTS_PER_WORKER} 次 = {total} 请求
- 查询词：`{QUERY}`
- 阈值：P95 ≤ {P95_LIMIT_MS:.0f}ms，失败率 ≤ {MAX_ERROR_RATE:.2%}

| 指标 | 实测 | 判据 | 结论 |
|---|---|---|---|
| 吞吐 | {throughput:.1f} req/s | — | — |
| P50 | {p50:.1f} ms | — | — |
| P95 | {p95:.1f} ms | ≤ {P95_LIMIT_MS:.0f} ms | {'PASS' if p95_ok else 'FAIL'} |
| P99 | {p99:.1f} ms | — | — |
| 失败率 | {error_rate:.2%} | ≤ {MAX_ERROR_RATE:.2%} | {'PASS' if error_ok else 'FAIL'} |

复跑命令：

```bash
docker compose exec -T api python scripts/bench.py
```

阈值可用环境变量覆盖：`BENCH_CONCURRENCY` / `BENCH_REQUESTS` /
`BENCH_P95_MS` / `BENCH_MAX_ERROR_RATE`。
""",
        encoding="utf-8",
    )
    print(f"报告：{REPORT_PATH}")
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
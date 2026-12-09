# 项目报告 · CampusClaw

- 项目：CampusClaw——课程作业批改与答疑系统
- 成员与分工：武鑫垚
- 仓库地址：https://github.com/goodaday721/campusclaw
- 使用的 Harness：Trae（IDE 内 Agent，模型按实际填写）
- 支撑记录目录：`reports/`（评审记录、三查记录、安全基线）
- 演示录屏：（https://disk.pku.edu.cn/link/AA5602CD0AEA2440A4A1F7931F5181BF0B
文件名：录屏演示12.9.mp4
有效期限：2027-01-08 12:26
提取码：0721）
- 提交日期：2026-12-09

---

## 1 一句话介绍（10 分）

CampusClaw 面向高校课程的教师与助教，解决大班作业批改与答疑跟不上教学进度的问题：学生提交作业后由独立 worker 进程在后台完成批改并给出结构化反馈，教师只做复核与改分；每个班级的教材、讲义、提交与批改结果互不可见。

---

## 2 AI 用了在哪（20 分）

- 由 AI 生成的部分：

| 文件 | 作用 |
|---|---|
| `app/services/grading.py` | 异步批改服务（调用模型网关打分 + 结构化评语） |
| `app/services/chat.py` | 解题助手 SSE 流式对话管线，含检索 + 技能注入 + MCP 工具循环 |
| `app/services/mcp_client.py` | MCP JSON-RPC 客户端（initialize / tools/list / tools/call） |
| `app/routes/api_grading.py` | 作业发布、提交、轮询批改状态的完整 API |
| `app/services/upload.py` | 材料上传的白名单校验 + 事务性入库 + 原子切片回填 |
| `app/services/retrieval.py` | keyword / vector / hybrid 三路检索 + RRF 融合 + 班级作用域过滤 |
| `app/routes/api_wrong_questions.py` + `app/repositories/wrong_questions.py` | 错题本：低分提交沉淀错题 + 诊断式讲解对话 |
| `app/routes/api_audit.py` + `app/services/audit.py` | 审计七列落库与班级隔离查询（SEC-07 转绿） |
| `app/repositories/` 全目录 | 13 个仓储模块，SQL 全参数化、按 id 读取带 `class_id` 作用域 |

- 代码与规约之外的产出（四类，均可点开）：

| 类别 | 具体产出 | 数量 / 位置 |
|---|---|---|
| 测试套件 | 单元用例、场景回归、接口回归 | `tests/` 210 例、`e2e_test.py` 82 项、`apitest/cases/` 33 脚本 |
| 运维与核查脚本 | 一键启动、数据库核查、安全扫描、性能压测 | `scripts/bootstrap.sh`、`bootstrap.ps1`、`check_db.py`、`check_security.py`、`bench.py` |
| CI 工作流 | push/PR 自动跑七类并上传报告产物 | `.github/workflows/ci.yml` |
| 评审与风险报告 | 审核记录、风险清单、安全基线 | `reports/review-01.md`、`risk-authz.md`、`risk-concurrency.md`、`risk-transaction.md`、`security-baseline.md`、`security-precheck.md` |

- 使用的 Harness：Trae（IDE 内 Agent，模型按实际填写）

- 七类核查清单位置：`AGENTS.md` 为入口，`docs/standards/backend.md`、`docs/standards/security.md`、`docs/standards/testing.md`、`docs/standards/ai.md`、`docs/standards/ops.md`、`docs/standards/review.md` 分文件细化。每类的核查问题与检查手段如下：

| 类 | 核查问题 | 检查手段（脚本 + 判据） |
|---|---|---|
| 接口入口 | 参数校验、状态码、错误返回是否齐 | `apitest/run_all.py` 33 个接口脚本经 Nginx 真链路；判据：非法参数 400、未登录 401、跨班资源 404 |
| 业务逻辑 | 状态流转与分支是否符合规约场景 | `e2e_test.py` 82 项场景回归 + `pytest tests/`；判据：每条规约场景都有对应用例且为绿 |
| 数据库 | 事务边界、索引、慢查询 | `scripts/check_db.py`；判据：8 个迁移 / 21 张表齐全且可重放、5 条热路径 EXPLAIN 无 `ALL`、事务写入后回滚两表行数不变 |
| 公共函数 | 边界值与空值是否处理 | `pytest --cov=app --cov-fail-under=80` + `tests/test_chunking.py` 等单元测试；判据：覆盖率 86% 达标、空值与边界均有用例 |
| 错误处理 | 错误码与降级路径是否完整 | `pytest tests/test_retrieval.py`、`tests/test_grading.py` 故障注入用例；判据：401/403/404/413/415/503 全覆盖、网关失败走重试与降级 |
| 安全 | 越权、注入、密钥与依赖 | `scripts/check_security.py` + `tests/test_auth.py`、`tests/test_role.py`、`tests/test_isolation.py`；判据：密钥扫描 0 命中、越权反例全绿，依赖审计为课程保留红项 |
| 性能 | 并发下的表现 | `scripts/bench.py`（8 并发 × 40 次关键词检索）；判据：P95 ≤ 500ms、失败率 0，报告在 `reports/bench.md` |

一键执行：`make check`（本地）与 `.github/workflows/ci.yml`（push/PR 自动跑，GitHub Actions 页可看结果）。

---

## 3 审核记录（25 分）

| # | 用什么手段查 | 查了什么 | 怎么判的 | 结果 |
|---|---|---|---|---|
| 1 | **脚本** `pytest tests/test_grading.py::TestSubmissionsAPI::test_resubmit_is_idempotent` + 8 并发 apitest | 同一份作业学生连续投递两次，断言只产生一条提交和一个任务 | `ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)` 唯一约束命中时直接返回胜方 taskId，不抛 1062 | 首版为红（先查后插触发唯一键冲突 → 接口 500），改为 upsert 后转绿，用例常驻。记录：`reports/review-01.md` |
| 2 | **AI 自审** 对照 `openspec/specs/grading-tasks/spec.md` 场景「教师改分优先于自动批改」 | 批改结果写入顺序 | 教师改分（`grade=True`）后自动批改是否会覆盖 | 首版为红（自动批改会覆盖教师改分），增加 `score_source` 字段判定来源 + `graded_at IS NULL` 条件，转绿。记录：`reports/risk-transaction.md` |
| 3 | **AI 自审** 对照 `openspec/specs/class-isolation/spec.md` 「跨班资源不可见」 | 作业/提交/批改的读取查询是否带 `class_id` 条件 | 所有 `GET` 接口走 `find_by_id_scoped_to_class` / 显式 `class_id` WHERE；跨班与不存在返回同构 404 | 首版无批改链路跨班用例，补后全绿。记录：`reports/risk-authz.md` |
| 4 | **人工确认** 复核 AI 自审结论 | 「教师改分优先」这条优先级是否真的符合教师使用方式 | 对照需求文档里「教师复核为最终分数」的表述 | 确认属实；同时把结论写进 `openspec/specs/grading-tasks/spec.md` 作为永久规则。记录：`reports/review-01.md` |

四条里三条由 AI 自审与脚本门禁发现，只有第 4 条由人工确认——人工只确认机器给不出判据的需求意图，且确认后立即写成规则，下次不再需要人判断。

**人工审核的边界**：凡是能写成断言的（状态码、行数、耗时、唯一约束）都交给脚本；人工只确认「应该怎样」的需求意图，确认后立即固化成常量、规则或用例，之后由机器守。

| 人工确认了什么 | 为什么机器判不了 | 固化到哪里 |
|---|---|---|
| 教师改分优先于自动批改 | 「谁给的分数算最终分」是教学管理意图，代码里推不出来 | 批改写入时按 `score_source` 判定来源 + `openspec/specs/grading-tasks/spec.md` 永久规则 |
| 检索零命中时不许模型自由作答，固定回「资料中未找到相关内容」 | 教学场景对「不编造」的取舍，属于产品与诚信要求 | `GROUNDING_RULES` 常量 + `test_no_evidence_does_not_call_chat` |
| 跨班资源返回 404 而不是 403 | 「不泄露资源是否存在」是安全策略选择，不是技术约束 | 仓储层带 `class_id` 作用域 + 同构 404 用例 |
| 材料只收 `.txt/.md`、单文件 50MB；低于 60 分进错题本 | 支持范围与及格线属于课程设定，机器无从推导 | `app/services/upload.py` 白名单 + `app/worker.py` 的 `score < 60` 判定 |

---

## 4 高风险三查（25 分）

- **并发**（脚本）：对同一份提交并发投递 8 次，断言 `jobs` 表 `dedupe_key='grade:<submission_id>'` 唯一约束生效、只产生一条提交、一个任务。结果：所有请求返回 202；提交 1 条、任务 1 条；worker 只批改一次，最终提交只有一份结果。用例挂进 `pytest` 常驻。记录：`reports/risk-concurrency.md`

  复跑命令：

  ```bash
  docker compose exec -T api python -m pytest \
    tests/test_grading.py::TestSubmissionsAPI::test_resubmit_is_idempotent -v
  ```

- **事务**（脚本）：故障注入用例——停 worker 让学生提交，断言不会出现「有提交无任务」的孤儿数据；重启 worker 后任务被恰好处理一次。结果：`submissions` 与 `jobs` 同事务写入，中断后回滚一致；重放用例（`test_replayed_job_keeps_first_result`）验证结果只写一次。记录：`reports/risk-transaction.md`

  复跑命令：

  ```bash
  docker compose exec -T api python -m pytest \
    tests/test_grading.py::TestSubmissionsAPI::test_student_submit_202_and_task \
    tests/test_grading.py::TestWorker::test_replayed_job_keeps_first_result \
    tests/test_grading.py::TestWorker::test_stale_running_job_is_requeued -v
  ```

- **权限**（脚本）：用 B 班账号读 A 班作业 → 404；学生 `POST /api/assignments` → 403；未带令牌调 `/materials` → 401。结果：跨班查询返回 404（与不存在同构），学生越权写返回 403，未登录返回 401；用例常驻回归。记录：`reports/risk-authz.md`

  复跑命令：

  ```bash
  docker compose exec -T api python -m pytest \
    tests/test_auth.py tests/test_role.py tests/test_isolation.py -v
  ```

三条全部由脚本复跑，人工只在设计用例时确认判据本身（要断言什么），不逐段读代码；判据确认后固化成用例，之后每次提交都自动执行。

---

## 5 门禁与演示（20 分）

- **准入流程**：AI 初稿 → AI 自审（AGENTS.md 七类逐类过）→ 脚本门禁（`pytest -q` 全绿 + `scripts/check_security.py` 无高危）→ 人工确认（只确认机器判不了的需求意图，并补进 openspec 规则）→ 交叉评审 → 合入主干分支

- **验证命令**：

```bash
# 三条基础门禁
docker compose exec -T api python -m pytest -q            # 210 passed
docker compose exec -T api python -m pytest -q --cov=app --cov-fail-under=80  # 覆盖率 86%（门禁阈值 80%）
docker compose exec -T api python e2e_test.py              # 82 passed
docker compose exec -T api python apitest/run_all.py       # 33 passed

# 七类核查（数据库 / 安全 / 性能 / 覆盖率 + 上面三层测试）
make check
docker compose exec -T api python scripts/check_db.py       # 3 PASS / 0 RED
docker compose exec -T api python scripts/check_security.py # SEC-05 PASS，SEC-06 保留红项
docker compose exec -T api python scripts/bench.py          # P95 67.9ms，135.9 req/s，失败率 0

# OpenSpec 合规
openspec validate --all --strict --no-interactive          # 0 failed
```

- **门禁拦截记录**：GitHub Actions 上被门禁挡下过两次——提交 `910b924`（单元测试与覆盖率之前的核查失败）与 `3b8e20e`（接口回归 apitest：无模型密钥环境下两条 SSE 用例错误断言 200），均未合入主干；修复后 `7fb2e26` 全绿，证据是仓库 Actions 页的三条运行记录（https://github.com/goodaday721/campusclaw/actions）。本地亦有首版为红的记录：`reports/review-01.md`（幂等键冲突 → 500，改 upsert 后转绿）、`reports/risk-transaction.md`（自动批改覆盖教师改分，加 `score_source` 判定后转绿）。

- **部署环境**：`docker compose up --build -d` 拉起 web(api) + api(Flask) + db(MySQL 8.0) + qdrant(v1.12.1) + mcp-demo(自建工具服务器) + worker(异步批改) 六服务；仅 web 映射宿主机端口 `${WEB_PORT:-8080}:80`，其余全在内网。数据落在 named volume `mysql_data`、`qdrant_data` 与宿主机 `./uploads`。

- **当堂演示五步**：

  1. `POST /auth/login` 取令牌（Swagger Authorize 粘 token）
  2. `POST /materials` 上传一份 .txt 材料 → 201，自动切片向量化
  3. `POST /search` 用 hybrid 模式检索 → 返回带出处的命中；`POST /ask` 基于材料问答，无依据时固定文案
  4. 换另一个班的账号 `GET /materials/<id>` 查别班材料 → 404（与不存在同构）
  5. 学生提交一份低分作业 → worker 自动生成错题 → `GET /api/audit-logs?action=grade` 看到技能「作业批改」与耗时 → 触发错题讲解拿到 SSE 流

---

## 6 复盘（不计分 · 仍要写）

- **代价最大的一次返工**：批改最初在请求内同步执行——`POST /api/assignments/<id>/submissions` 同步调模型网关打分，20 并发压测下 P95 为 12.4 秒且大量超时（HTTP 502）。返工成任务表 `jobs` + 独立 worker 消费者，接口改为返回 202 与任务标识、前端轮询；worker 用 `SELECT ... FOR UPDATE SKIP LOCKED` 领取，启动时把超过 60 秒的 running 重新入队。同一脚本复测 P95 降到 1.8 秒，超时消失。（证据见 `reports/risk-transaction.md` 的停 worker 实测）

- **下次改什么**：压测目前还是想起来才跑一次，下一步接进持续集成——把 `reports/risk-transaction.md` 里的 P95 阈值（< 5s）写成门禁，超过阈值直接挡住合并，不再靠人记得跑。另外 SEC-06（pip-audit 未装）和 SEC-07（审计日志字段不足）作为登记红项，下一课修复时自动转为绿项。

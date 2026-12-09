# 性能压测报告（关键词检索）

- 时间：2026-12-09 01:05:18
- 目标：`POST http://web:80/search`，`mode=keyword`（不调模型网关）
- 负载：并发 8 × 每线程 40 次 = 320 请求
- 查询词：`一元一次方程 移项`
- 阈值：P95 ≤ 500ms，失败率 ≤ 0.00%

| 指标 | 实测 | 判据 | 结论 |
|---|---|---|---|
| 吞吐 | 135.9 req/s | — | — |
| P50 | 55.3 ms | — | — |
| P95 | 67.9 ms | ≤ 500 ms | PASS |
| P99 | 160.7 ms | — | — |
| 失败率 | 0.00% | ≤ 0.00% | PASS |

复跑命令：

```bash
docker compose exec -T api python scripts/bench.py
```

阈值可用环境变量覆盖：`BENCH_CONCURRENCY` / `BENCH_REQUESTS` /
`BENCH_P95_MS` / `BENCH_MAX_ERROR_RATE`。

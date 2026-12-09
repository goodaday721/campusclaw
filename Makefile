# 交付与自检入口（宿主机执行，需 Docker Desktop 已启动）。
#
#   make up       一条命令构建启动六服务，缺 .env 时自动生成随机密钥，
#                 最后轮询 /health/ready 直到依赖就绪
#   make verify   提交前门禁：pytest + e2e + apitest 三条全绿
#   make check    七类核查全量入口（CI 与答辩演示用）：数据库 / 安全 /
#                 性能 / 覆盖率 + 单元 / 场景 / 接口测试
#
# Windows 未安装 make 时用等价入口：
#   powershell -ExecutionPolicy Bypass -File scripts/bootstrap.ps1

# 覆盖率阈值：低于该百分比即失败（实测 86%，留 6 个点余量）。
COVERAGE_MIN ?= 80

.PHONY: help up verify check check-db check-security bench coverage

# 列出可用入口（默认目标，直接敲 make 即可看到）。
help:
	@grep -E '^#   make ' Makefile | sed 's/^#   //'

up:
	sh scripts/bootstrap.sh

verify:
	docker compose exec -T api python -m pytest -q
	docker compose exec -T api python e2e_test.py
	docker compose exec -T api python apitest/run_all.py

# 七类核查：先跑快的（数据库 / 安全 / 性能），再跑耗时的测试套件。
check: check-db check-security bench coverage
	docker compose exec -T api python e2e_test.py
	docker compose exec -T api python apitest/run_all.py

check-db:
	docker compose exec -T api python scripts/check_db.py

check-security:
	docker compose exec -T api python scripts/check_security.py

bench:
	docker compose exec -T api python scripts/bench.py
	docker compose cp api:/app/reports/bench.md reports/bench.md

coverage:
	docker compose exec -T api python -m pytest -q \
		--cov=app --cov-report=term-missing --cov-fail-under=$(COVERAGE_MIN)
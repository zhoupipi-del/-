.PHONY: dev migrate seed test lint

dev:          ## 本地起服务（先建库）
	alembic upgrade head && uvicorn app.main:app --reload

migrate:      ## 应用迁移
	alembic upgrade head

revision:     ## 改完模型后生成迁移：make revision m="加了XX字段"
	alembic revision --autogenerate -m "$(m)"

seed:         ## 灌示例数据
	python -m app.seed

test:
	pytest

lint:
	ruff check app tests || true

ci:           ## 模拟 CI：干净 venv + 按 pin 安装 + 测试 + 迁移
	rm -rf .ci-venv
	python3 -m venv .ci-venv
	.ci-venv/bin/pip install -q --upgrade pip
	.ci-venv/bin/pip install -q -r requirements.txt
	.ci-venv/bin/pip check
	.ci-venv/bin/python -m pytest -q
	rm -f .ci.db && DATABASE_URL=sqlite:///./.ci.db SECRET_KEY=ci .ci-venv/bin/python -m alembic upgrade head
	@echo "CI 模拟通过"

sync-schedule:  ## 从 shared/schedule-spec.json 重新生成前后端的进程表常量
	python3 scripts/sync_schedule_spec.py

check-schedule: ## 检查前后端常量是否与 spec 一致（CI 用）
	python3 scripts/sync_schedule_spec.py --check

corpus:       ## 重建契约用例集：make corpus f=某方案.docx
	python3 scripts/build_schedule_corpus.py "$(f)"
	@echo "记得把 shared/schedule-corpus.json 同步到前端仓库的 shared/"

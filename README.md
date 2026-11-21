# 人才培养方案管理系统

湖南环境职业学院（原长沙环境保护职业技术学院）教务处使用。专业在线编制人才培养方案，系统按学校《专业人才培养方案制订指导意见》自动核查，按学校官方模板导出 Word。

```
backend/rencai-plan-api/   FastAPI + SQLAlchemy + Alembic（16 张表，61 个接口）
  shared/                  进程表规格 schedule-spec.json 与用例集 schedule-corpus.json（前后端共用）
frontend/rencai-plan/      React 19 + Vite 7 + TanStack Query
.github/workflows/         backend.yml、frontend.yml
```

详细说明见各自目录的 README：[后端](backend/rencai-plan-api/README.md)、[前端](frontend/rencai-plan/README.md)。

## 本地跑

后端：

```bash
cd backend/rencai-plan-api
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export SECRET_KEY="$(openssl rand -hex 32)"
alembic upgrade head
python -m app.seed      # 示例数据：zhouning（教务处）/ liling（专业负责人），密码打印一次
uvicorn app.main:app --reload
```

前端：

```bash
cd frontend/rencai-plan
npm install
npm run dev             # http://127.0.0.1:5173，/api 代理到 8000
```

## 前后端两份进程表解析器

前端要边输边校验，所以附表1 单元格解析器前后端各有一份实现（`frontend/rencai-plan/src/lib/schedule.ts`、`backend/rencai-plan-api/app/schedule.py`）。防止走偏有两道关：

1. **常量**（符号含义、全角映射、别名、周次范围）从 `backend/rencai-plan-api/shared/schedule-spec.json` 生成到两份源码的 `GENERATED-BEGIN/END` 标记之间，不要手改。改完 spec 后：

   ```bash
   cd backend/rencai-plan-api
   python3 scripts/sync_schedule_spec.py          # 同时写前后端
   python3 scripts/sync_schedule_spec.py --check  # CI 用
   ```

2. **行为**：两边测试读同一份 `shared/schedule-corpus.json`（后端 `tests/test_schedule_contract.py`，前端 `src/lib/schedule.contract.test.ts`），逐条比对解析、回写、报错。用例集由 `scripts/build_schedule_corpus.py` 用后端实现生成。

## CI

- `backend.yml`：依赖版本检查、前后端常量与 spec 一致、pytest、迁移、种子数据
- `frontend.yml`：typecheck、lint、test（含契约测试）、build；后端 `shared/` 变动也会触发

## 更新说明

见 [CHANGELOG.md](CHANGELOG.md)。

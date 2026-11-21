# 更新说明

## 合并为单仓库（2026-11-21）

- 后端取 11 月 5 日版（`rencai-plan-backend.zip`），前端取 11 月 4 日版（桌面“人才计划/rencai-plan”），合并到同一仓库；11 月 4 日旧版后端不再使用
- 前端 `schedule.ts` 的常量改为从 `shared/schedule-spec.json` 生成（加 GENERATED 标记），周次范围改用生成的 `MIN_WEEK` / `MAX_WEEK`
- 新增前端契约测试 `src/lib/schedule.contract.test.ts`，与后端读同一份用例集；`npm test` 一并运行
- `sync_schedule_spec.py` 识别单仓库布局（`backend/` 与 `frontend/` 并列）
- CI 改为单仓库两个 workflow；后端原 `ci.yml` 中跨仓库的契约 job 改由前端 workflow 承担

## 初始版本

- 人才培养方案编制、核查、导入导出
- 规则引擎（按年级可配置，单条异常不拖垮整体）
- 进程表解析（学校附表1 真实写法，前后端对齐）
- 权限模型（教务处 / 学院 / 专业负责人）
- 配套材料上传下载（大小限制、类型白名单、路径沙箱、删除时清磁盘）
- 批量导出含材料归档
- 真实方案对账脚本 `scripts/verify_real_plan.py`

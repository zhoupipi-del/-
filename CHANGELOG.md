# 更新说明

## 拆分大组件（2026-11-22）

- `editor.tsx`（877 行）按标签页拆到 `components/editor/`：章节、能力链、进程表、课程描述、配套材料、核查、变更，主文件剩 230 行
- `base-data.tsx`（1166 行）按页面拆到 `components/base-data/`：课程库、组织结构、账号、证书、学校与模板，主文件剩 63 行
- 只移动代码，不改逻辑：拆分前后顶层声明一一对应（编辑器 15 个、基础数据 14 个），子文件之间没有反向引用
- typecheck、lint、25 个前端测试（含契约测试）、build 全部通过；浏览器逐个打开各标签页和基础数据各页，无报错、无失败请求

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

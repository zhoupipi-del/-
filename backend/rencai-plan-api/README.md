# 人才培养方案管理系统 · 后端

FastAPI + SQLAlchemy + Alembic。16 张表，61 个接口，273 个测试。

## 跑起来

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

export DATABASE_URL="sqlite:////srv/rencai/app.db"   # 生产建议 postgresql+psycopg://...
export SECRET_KEY="$(openssl rand -hex 32)"          # 不设就起不来
export UPLOAD_ROOT=/srv/rencai/files                 # 上传的配套材料放这，要能写

alembic upgrade head        # 建表 / 升级表结构
python -m app.seed          # 可选：灌一份示例数据
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`make dev` 等价于上面最后两步。

## 改了模型以后

```bash
make revision m="加了XX字段"   # 生成迁移，自己看一眼生成的 SQL
make migrate                   # 应用
```

**不要用 create_all。** `init_db()` 现在会检查 `alembic_version` 表，没有就直接报错——
这是为了防止线上某次部署忘了跑迁移，表结构被 create_all 悄悄建成旧版本。
只有测试会走 `AUTO_CREATE_TABLES=1`。

## 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./rencai_plan.db` | 生产用 Postgres |
| `SECRET_KEY` | 无，必须设 | 签会话令牌，换了等于把所有人踢下线 |
| `UPLOAD_ROOT` | `./uploads` | 配套材料存放目录，要能写 |
| `SESSION_TTL_SECONDS` | `43200`（12 小时） | 登录有效期 |
| `MAX_UPLOAD_MB` | `30` | 单个配套材料上限 |
| `SOFFICE_TIMEOUT` | `180` | `.doc` 转换超时（秒） |
| `BCRYPT_ROUNDS` | `12` | 测试里调到 4，生产别动 |
| `SEED_PASSWORD` | 随机 | 种子账号密码；不设则随机生成并打印一次 |
| `LOGIN_MAX_FAILURES` | `8` | 窗口内失败几次触发锁定 |
| `LOGIN_WINDOW_SECONDS` | `300` | 失败计数窗口 |
| `LOGIN_LOCKOUT_SECONDS` | `900` | 锁定时长 |
| `APP_ENV` | `dev` | 设成 `prod` 时，没有 `SECRET_KEY` 直接拒绝启动 |
| `ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | 前端的真实域名，逗号分隔。生产别填 `*`，`APP_ENV=prod` 时填了会拒绝启动 |
| `AUTO_CREATE_TABLES` | 关 | 只给测试用 |

## 跨域

默认只放行本地开发端口，生产填前端真实域名。`APP_ENV=prod` 时
`ALLOWED_ORIGINS` 里出现 `*` 会直接拒绝启动。

`allow_credentials` 是关的：认证走 `Authorization: Bearer`，不用 cookie，
本来就不需要凭证模式。这一点不只是"用不上"——Starlette 在
`allow_credentials=True` 且 origins 为 `*` 时，会把请求的 Origin 原样回显
并带上 `allow-credentials: true`，等于任何站点都能带凭证跨域。关掉之后
这个组合根本构不成问题，`*` 的返回退化成字面量 `*`。

（本 README 早先把默认值写成了 `*`，和代码不符。照着错文档配置是真会
配出问题的，所以这里特地说明一下。）

## 会话与登录

**token 可以吊销。** token 里带签发时的 `User.session_epoch`，验证时和库里
的当前值比。改密码、管理员重置密码、停用账号都会把代次 +1，已签发的
token 立刻失效——不只是当前这台设备，是所有设备。

这点必须做对：改密码的常见动机就是「怀疑密码泄露了」，如果旧 token 还能
再用满一个 TTL（12 小时），那改密码这个动作基本等于没做。停用账号同理。

**登录有限流，而且不泄露用户名是否存在。** 按「用户名 + 来源 IP」双维度
计数，默认 5 分钟内失败 8 次锁 15 分钟。用户不存在时也会跑一次 bcrypt 比
对假 hash——只统一错误文案是不够的，早期版本因为 `or` 短路掉了 bcrypt，
存在与不存在差了 290ms vs 3ms，隔着网络就能拿来枚举账号。

限流计数在内存里。**上 `--workers N` 或多实例之前必须先换掉**：计数会变成
每个 worker 各一份，实际阈值被放大 N 倍，等于限流形同虚设。换法是把
`app/ratelimit.py` 的 `_HITS` 换成 Redis，三个函数的签名不用动。

**没有初始密码是可以猜的。** 新建账号不给密码时随机生成，只在创建那次
返回给教务处。种子账号同理，`python -m app.seed` 会打印一次，想固定就设
`SEED_PASSWORD`。

## 进程表解析器为什么有两份

前端 `src/lib/schedule.ts` 和后端 `app/schedule.py` 各实现了一遍
`2+※（2-19）` 这类单元格的解析。这是有意的：前端要边输边校验，等提交到
后端才报错的话，老师已经填完一整行了。

两份实现当然可能走偏。**常量和行为分别由两道机制卡住，不靠人记：**

**常量——生成，不手写。** 符号含义、全角映射、别名、周次边界都在
`shared/schedule-spec.json` 里，由 `make sync-schedule` 写进两边源码的
`GENERATED-BEGIN/END schedule-spec` 标记之间。手改源码不改 spec，
`make check-schedule` 就会红（CI 每次都跑）。

```bash
make sync-schedule     # 改完 spec 重新生成
make check-schedule    # 检查有没有人手改过
```

**行为——同一份用例集喂两边。** `shared/schedule-corpus.json` 里是真实方案
里出现过的全部 63 种写法，加上边界和必须报错的用例，共 81 条。后端
`tests/test_schedule_contract.py` 和前端 `src/lib/schedule.contract.test.ts`
读的是同一个文件，CI 里还会比对两个仓库的这份文件是否一字不差。
任何一边改了解析行为而另一边没跟上，构建立刻红，报错会指出是哪个单元格。

**这两道机制保证不了什么，说清楚：** 用例集的期望值是拿后端实现跑出来的，
所以它证明的是"两边一致"和"行为没被悄悄改掉"，**不是"解析得对"**。
正确性靠另外两样：roundtrip 测试（真实方案导入→导出→逐表对比）和
`scripts/verify_real_plan.py`（和原件附表2 自报的数字对账）。

**还需要人记的只剩一件事：** 学校的附表格式出现新写法时，要把新样本加进
用例集（`make corpus f=新方案.docx`）并同步到前端。用例集没覆盖到的写法，
两边怎么处理都不会有人报错。这比"两份解析器全靠人盯"窄得多，但不是零。

## 导出依赖

`app/export/templates/` 下四个 .docx 是学校的原始模板，导出直接套它们的格式，
不要用 Word 重新保存（会丢掉一些 XML 结构）。导入 `.doc` 需要机器上有 libreoffice：

```bash
apt-get install -y libreoffice-writer
```

没有也能跑，只是 `.doc` 传上来会提示请另存为 `.docx`。

## 测试

```bash
pytest          # 278 个（另有 8 个 roundtrip 需要样本文件，见下）
make ci         # 干净 venv + 按 requirements.txt 装 + 测试 + 迁移
```

`make ci` 和 `.github/workflows/ci.yml` 跑的是同一套。它和 `pytest` 的区别是
**从干净环境按钉死的版本重装一遍**——开发机上装的版本常常比 requirements.txt
里写的新，本地全绿不代表别人 clone 下来能跑。改了依赖就跑一次这个。

单元测试之外还有一个整体校验脚本，拿一份真实方案走完整流程
（导入 → 传材料 → 替换 → 核查 → 对账 → 批量导出 → 检查归档 zip）：

```bash
python3 scripts/verify_real_plan.py 某专业人才培养方案.doc [配套材料.docx]
```

它最关键的一步是**对账**：把系统算出来的总学分、总学时、实践/公共/选修
占比，和原件附表2「主要数据」里学校自己写的数逐项比。对不上就退出码非零。
改了导入、导出或规则之后跑一次，比看单元测试绿灯更能说明问题。
脚本里的 EXPECT 是环境监测技术 2026 级那份的数，换文件要跟着改。

8 个 roundtrip 测试默认跳过，它们需要 `tests/fixtures/sample-plan.docx`——
就是学校的真实方案文件，涉及真实人名没放进仓库。把文件放进去就会自动跑：
导入真实方案 → 导出 → 逐表对比，是防止导出格式跑偏的主要手段。

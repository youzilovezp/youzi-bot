<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-header-dark.svg">
    <img src="docs/assets/readme-header-light.svg" alt="you.zi — 把研发过程度量说清楚" width="720">
  </picture>
</p>

<p align="center">
  <a href="#快速开始"><img alt="快速开始" src="https://img.shields.io/badge/快速开始-docker%20compose-3A78FF?style=for-the-badge&labelColor=0B0B0C"></a>
  <a href="docs/11-caliber-v1.md"><img alt="指标口径 v1" src="https://img.shields.io/badge/口径表-11%20条冻结-D43DD0?style=for-the-badge&labelColor=0B0B0C"></a>
  <a href="docs/README.md"><img alt="文档" src="https://img.shields.io/badge/文档-16%20篇-7A4DFF?style=for-the-badge&labelColor=0B0B0C"></a>
  <a href="#验证"><img alt="测试" src="https://img.shields.io/badge/测试-470%20passed-0E9FD8?style=for-the-badge&labelColor=0B0B0C"></a>
</p>

**一个把研发过程度量说清楚的小团队工具。**

you.zi 管四件事：**项目进展**、**验收打回**、**快速跟进**、**研发过程度量**。
它不替人做判断，只把「谁在哪个项目上、这一轮验收被打回了几次、返工率是多少」这些本来散在群聊里的事实，
落成可追溯、可纠错、可对账的记录。

**它写的是事实，不是评价。** 个人层只出可下钻的事实清单，**不出比率、不排名**；
比率只在团队层出，且口径冻结在 [`docs/11-caliber-v1.md`](docs/11-caliber-v1.md)，看板显示口径版本与计算时间。
责任归属填错一条就是一次误判，所以业绩字段的写入走原子命令并留审计，不走通用 CRUD。

[快速开始](#快速开始) · [产品形态](#产品形态) · [度量口径](#度量口径) · [文档](#文档) · [验证](#验证)

> **状态：团队内部试运行。** 飞书自建应用已开通、机器人能力已生效、消息权限已批，
> **真实私聊已验证发出**（2026-12-19）。通知只发私聊给指定的同事，不发群消息。
> 没凭据时通知只落库不真发。
> 其余已知缺口见 [docs/README.md](docs/README.md) 的「已知限制」，那份文档对每一项都标了「已实现 / 部分实现 / 缺口」，
> 不把设计过的东西写成实现了。

## 快速开始

三分钟起一套完整环境（PostgreSQL + 后端 + 前端）：

```bash
cp .env.example .env        # 端口/密码可改；飞书凭据留空也行（默认 mock）
docker compose up -d        # 起 PostgreSQL + 后端 + 前端
docker compose ps           # 三个容器都要 healthy
```

| 入口 | 地址 |
|---|---|
| 前端页面 | http://localhost:18080 |
| 后端直连（调试用） | http://localhost:18000 |
| 健康检查 | http://localhost:18080/api/health |

**登录方式：飞书 OAuth（默认）**，扫一次飞书即可；账号密码作为备用
（登录页点「改用账号密码登录」展开）。

飞书 OAuth 是白名单制：`users.feishu_open_id` 里没预录的 open_id 会被拒
（403），不自动建号。**其余成员由 PM 预先建号并录入 open_id，没有注册入口。**

账号密码备用路径：默认账号 **`admin` / `admin`**（角色 `lead`），
迁移 `b5c8d1f2a7e4` 自动创建。**首次登录请立刻改掉。**

开发模式：

```bash
# 后端
cd src && pip install -e .. && uvicorn pmtool.api.app:app --port 18000

# 前端
cd frontend && npm install && npm run dev   # 5173
```

数据库迁移：

```bash
DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:5433/pmtool_dev \
  alembic upgrade head
```

> 端口为什么是 18080 / 18000 / 55433：本机其它服务占了 8080 和 5432，默认全部错开（见 `docs/12-deploy-backup.md`）。

## 产品形态

```
主导航（一级）
├── 项目          项目列表 + 项目详情页
├── 验收          待我验收 / 全部轮次
├── 快速跟进      工单列表（看板 + 表格双视图，默认看板；卡片直出主操作；搜索/筛选/排序；可按负责人/严重度/来源分组）
├── 度量          团队趋势看板 + 个人记录（独立页 /personal/:userId）
└── 设置          人员管理、通知订阅、飞书接入

项目详情页（5 个 Tab）
├── 概览          阶段、里程碑、阻塞、健康度信号
├── 需求文档      索引 + 外链 + 版本快照（在线预览 / 版本 diff）
├── 验收轮次      轮次 + 打回 + 问题 + 测试次数
├── 快速跟进      该项目下的问题工单
└── 进展流水      只增不改的时间线
```

### 一条闭环

```
研发自测完成 → 提交验收 → 验收人判通过 / 判打回
                              ↓
                        判打回（带问题清单、问题级责任归属与严重度）
                              ↓
                        快速跟进工单 → 开始处理 → 提交复验 → 通过 / 不通过
                                                                        ↓
                                                            不通过 → 下一轮验收（round_no + 1）
```

**「这个问题被打回几次」不是存的，是派生的。** `reopen_count` 实时数 `follow_up_event` 里的「复验不通过」事件，
所以不会出现计数器与事件流对不上的情况。

**「测试了几次」有明确双口径**：`test_run` 登记每一次测试执行（可挂到某个验收轮次，也可独立），
`test_round` 是验收轮次（一次提交-判定的循环）。两个数不一样，这是刻意的。

**改记录走链，不覆盖。** 管理员改「该谁负责」、严重度、修好/验收时间、打回时间时，**理由必填**：
原记录保留并标作废，新记录通过 `superseded_by` / `supersedes_id` 形成纠错链。谁在什么时候改了什么，永远查得到。
界面上这一页叫「改记录」—— 用户点进去前就知道能改什么。

## 度量口径

团队层指标（口径 v1 冻结 11 条，全部实现）：

| 指标 | 公式 | 窗口 |
|---|---|---|
| 接手数 | `count(dev_assignment)` | 事件队列（`assigned_at`） |
| 一次通过率 | `round_no=1 且通过的项目数 ÷ 有 round_no=1 的项目数` | 项目队列（首次提交日） |
| 平均验收轮次 | `avg(最终通过那轮的 round_no)`，只统计已通过项目 | 项目队列 |
| 返工率 | `打回轮次 ÷ 验收总轮次`（**轮次维度**，≠ 1 − 一次通过率） | 轮次队列 |
| N 次内通过率 | `最终通过且 round_no ≤ N 的项目数 ÷ 期内已通过项目数`（N=2、N=3） | 项目队列 |
| 在手项目数 | 期末仍在手的接手记录数 | 时点值（期末） |
| 被打回轮次 | `count(rejection)` | 事件队列（`rejected_at`） |
| 打回问题数 | `count(follow_up where rejection_id not null)`，按 severity 分列 | 事件队列（`rejected_at`） |
| 研发被打回次数 | `count(follow_up where responsibility=研发)`，按 `origin_assignment_id` 归人 | 事件队列（`rejected_at`） |
| 修复时长 | `median / P90(resolved_at − created_at)`，按 severity 分列 | 期内关闭（`resolved_at`） |
| 返工周期 | `median(下一轮 submitted_at − rejected_at)` | 事件队列（`rejected_at`） |

个人层**只出事实清单，不出比率、不排名**。归属看 `origin_assignment_id`：
转手后接手人**不背**前任的轮次。

> 口径表是铁律：`11-caliber-v1.md` 里的手算对账是看板的验收基准，两者必须逐项一致。
> 口径变更必须升版本并记录原因。

## 通知

飞书**只做通知**，不做数据底座、不做审批流。

通知 outbox 提供幂等、重试、限频与降级；订阅粒度是**「人 × 事件类型」**；每次发送都有记录，失败原因可见。
共 10 种可订阅事件类型：提交验收、验收打回、验收通过、验收超时、提交复验、复验不通过、工单关闭、指派研发、新增阻塞、阻塞解除。
另有 1 种系统告警（投递失败通知 lead），不可订阅。

通知正文是**人话**（`services/notification_text.py` 渲染），不是原始 JSON：标题是中文事件名，
正文带项目名、工单标题、问题条数与负责人姓名。

没配飞书凭据时走 mock 后端，通知只落库不真发，**不会静默失败**。

## 品牌

<p align="center">
  <img src="docs/assets/logo-wordmark.svg" alt="you.zi" width="260">
  &nbsp;&nbsp;
  <img src="docs/assets/logo-symbol.svg" alt="you.zi 标志" width="72">
</p>

字标是 **Cookie**（SIL OFL）转曲的连笔体，配一支同色系渐变；
图形文件在 [`docs/assets/`](docs/assets/)，字体许可与选型依据见
[`docs/assets/FONT-LICENSES.md`](docs/assets/FONT-LICENSES.md)。

| 文件 | 用途 |
|---|---|
| `docs/assets/logo-wordmark.svg` | 字标「you.zi」，墨色 |
| `docs/assets/logo-wordmark-ink.svg` / `-white.svg` | 单色版本（深底/浅底） |
| `docs/assets/logo-symbol.svg` | 标志「y」，渐变 |
| `docs/assets/logo-symbol-mono.svg` / `-white.svg` | 单色版本 |
| `docs/assets/readme-header-light.svg` / `-dark.svg` | README 头图（亮/暗） |

完整使用规范（颜色、留白、最小尺寸、禁忌）见 [`docs/assets/BRAND-GUIDELINES.md`](docs/assets/BRAND-GUIDELINES.md)。

## 文档

| 文件 | 内容 | 读者 |
|---|---|---|
| [`docs/README.md`](docs/README.md) | **总入口**：需求 → 实现状态对照表、已知限制、代码结构 | 全员 |
| [`docs/11-caliber-v1.md`](docs/11-caliber-v1.md) | **指标口径表 v1**：核心指标 + 11 条口径冻结 + 手算对账 | 全员 |
| [`docs/13-trial-run-guide.md`](docs/13-trial-run-guide.md) | 试运行启动与录入说明 | 用户 |
| [`docs/01-solution-v2.md`](docs/01-solution-v2.md) | 方案 v2.3：七步答题、数据模型、失败模式、上线回滚 | 全员 |
| [`docs/02-opensource.md`](docs/02-opensource.md) | 开源调研结论（32 个产品实测，含 fork 实测与事实更正） | 决策者 |
| [`docs/03-tasks.md`](docs/03-tasks.md) | 任务清单：验收标准与人天 | 实施者 |
| [`docs/06-ui-reference.md`](docs/06-ui-reference.md) | UI 参考与信息架构 | 设计与实施 |
| [`docs/07-tech-stack.md`](docs/07-tech-stack.md) | 技术方案与选型 | 实施者 |
| [`docs/12-deploy-backup.md`](docs/12-deploy-backup.md) | 部署与备份恢复演练记录 | 运维 |

其余文档索引见 [`docs/README.md`](docs/README.md) 的「文档导航」。

### 需求来源（原文，不改意图）

1. 项目管理工具，管项目进展：项目是什么、需求文档在哪、测试出现什么问题、**测试了几次**、现在进度是什么、研发谁接手。
2. 看研发过程度量（原话「研发业绩」）。
3. 流程：研发自测完成 → 交产品验收/测试 → 发现问题打回；记录每次打回的问题、**打回多少次**。
4. 「缺陷管理」更名为「快速跟进」，管理日常发现的问题。
5. 结合飞书，**飞书只做通知给指定的同事**（不做数据底座、不做审批流）。
6. 开源优先：看 GitHub 高 star、活跃、完全免费的项目；优先看自有 fork 有无可整合的。

第 6 条已调研完毕，结论见 `docs/02-opensource.md`：**自建为主，不直接二开**（kaneo fork ahead 0 / behind 1 且无自研提交）。

## 验证

```bash
# 后端单测（500 条）
.venv/bin/python -m pytest -q

# 两套真实浏览器回归（Playwright + 真实 Chromium）
bash scripts/ui_full_reset.sh && python3 scripts/ui_full_regression.py   # 127 项
bash scripts/ui_reset.sh     && python3 scripts/ui_regression.py          #  35 项

# 分阶段回归（每个阶段一个脚本，各自重建库）
python3 scripts/ui_stage1_users.py        # 31 项  人员管理
python3 scripts/ui_stage2_testruns.py     # 22 项  测试了几次
python3 scripts/ui_stage3_notify.py       # 34 项  通知订阅与发送记录
python3 scripts/ui_stage4_correct.py      # 29 项  管理员改记录
python3 scripts/ui_stage5_metrics.py      # 22 项  返工率 + N 次内通过率
python3 scripts/ui_stage8b_undo.py        # 18 项  看板移动可逆（撤销）
python3 scripts/ui_requirement_regression.py  # 需求驱动回归（每条断言标注需求出处）
```

回归脚本会消耗种子数据，**每次跑之前必须重建数据库**（各脚本里的 `reset_db()` 会做这件事）。

### 隔离验证（不占用标准端口）

标准栈（18000/5173）被别的验证占着时，用隔离启动器另起一套冷端口跑，互不干扰。
冷端口是**自动挑的空闲端口**（UI 从 5273 起、API 从 5800 起，各在 200 个端口内找），
所以实际拿到的端口不一定是这两个数：

```bash
bash scripts/ui_verify_isolated.sh                          # 全量 UI 回归
bash scripts/ui_verify_isolated.sh ui_stage5_metrics.py     # 单个脚本
```

隔离库是 `pmtool_verify_iso_<API端口>`（独立于 `pmtool_dev`），跑完自动删除。
库名由端口派生，所以两套并行跑不会撞库。

:::note 隔离库名的约定
隔离启动器会导出 `PMTOOL_DB_NAME` / `PMTOOL_API_PORT` / `PMTOOL_UI_PORT`，
`scripts/ui_full_reset.sh` 按这些变量重建**同一个**库、起在**同一组**端口上。
所以隔离模式下跑阶段脚本，脚本内部那次 `reset_db()` 不会误重建 `pmtool_dev`，
也不会打到标准栈的服务上。
:::

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.13 · FastAPI · SQLAlchemy 2 · Alembic · Pydantic v2 |
| 前端 | Vue 3 · Vite · naive-ui · vxe-table · Pinia |
| 数据库 | PostgreSQL 18 |
| 状态机 | `python-statemachine`（项目阶段 / 轮次结论 / 工单状态） |
| 通知 | `lark-oapi` + APScheduler outbox |
| 鉴权 | 服务端签发的会话（PBKDF2-HMAC-SHA256 密码哈希 + 会话 Cookie/Bearer） |

**鉴权收口**：只有服务端签发的会话凭证算数（Bearer 或 Cookie）。
曾经存在的 `X-User-Id` 旁路已彻底删除，并有测试锁死（`tests/test_t17_no_x_user_id_bypass.py`）。

## 代码结构

```
src/pmtool/
  models.py            领域模型（项目/轮次/工单/事件/审计…）
  models_ext.py        扩展模型（通知订阅等）
  db.py                引擎与会话工厂
  state_machines.py    三个状态机
  immutability.py      不可变时间戳触发器
  services/            业务逻辑（命令、权限、审计、指标、通知、纠错、密码…）
  api/                 HTTP 层（app + 7 个 router 文件）
frontend/src/
  views/               页面（项目/验收/快速跟进/度量/通知/人员/改记录/设置）
  components/          弹窗与复用组件
  api/index.js         API 客户端（会话凭证）
alembic/versions/      迁移
scripts/               种子、回归、运维脚本
tests/                 pytest
docs/                  文档
```

## 许可

本项目以 [Apache-2.0](LICENSE) 授权。
README 头部图案为本项目自绘；字体素材来自 SIL Open Font License 字体族，详见 `docs/assets/FONT-LICENSES.md`。

---

<p align="center"><sub>由 you.zi 维护 · 这份文档只写跑得起来的东西</sub></p>

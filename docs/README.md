# 项目管理 + 验收打回 + 快速跟进 + 研发过程度量

**you.zi**：面向小团队的研发过程管理工具。代码在 `src/pmtool/`（后端）与 `frontend/`（前端），
数据库用 PostgreSQL，鉴权走服务端签发的会话（登录页默认用飞书 OAuth，账号密码作为备用）。

面向外部读者的介绍（品牌、玩法、快速开始）见仓库根目录的 [`../README.md`](../README.md)；
本页是**内部分析与状态台账**，说真话的那一份。

> **这份文档说真话。** 下面每一条状态都由可运行的证据支撑（pytest 用例、真实浏览器回归脚本、
> 口径表手算对账）。没做的、只做了一半的、只在文档里设计过的，都写明「缺口」，
> 不写成「已实现」。

## 原始需求 → 实现状态

用户的 6 条原始需求（原文见 `01-solution-v2.md` 与本页下方「需求来源」）：

| # | 原始需求 | 实现状态 | 证据 | 缺口 |
|---|---|---|---|---|
| 1 | **项目管理工具，管项目进展**：项目是什么、需求文档在哪、测试出现什么问题、**测试了几次**、现在进度是什么、研发谁接手 | 已实现 | 项目列表（含健康度派生列）、项目详情 2 个 Tab（概览 / 需求，默认落在概览）；看板是干活入口（`/board`，筛选条按空间 / 项目 / 负责人过滤），侧栏「项目」是管理入口（建项目、项目台账、项目详情）；需求文档支持**上传文件**（≤5MB，存 `requirement_docs.file_content`）与**贴链接**两种登记方式，`POST /api/projects/{id}/docs/upload`、`GET .../docs/{doc_id}/file`；**需求文档版本快照**（`requirement_doc_versions`）：登记文档即写初始快照、`POST .../docs/{doc_id}/versions` 追加新版本、`GET .../versions` 版本历史、`GET .../versions/{vid}` 正文快照、`GET .../diff` 字段 + 正文按行 diff（**这两个界面已去掉**，见下方 2026-12-25 简化）；需求行「版本」按钮开「版本历史」弹窗（登记新版本 + 版本列表） | 正文仍在外部系统（飞书文档 / GitHub）；**2026-12-25 简化**：版本历史弹窗只做「登记新版本 + 版本列表」，去掉正文快照 / 在线预览 / 版本 diff（小团队不会把正文贴第二遍，后端接口仍在）；外部改文档不自动同步，需手动登记新版本。**「测试了几次」按验收轮次算**（2026-12-24 决定）：项目概览点「提交验收」→ 验收页每行显示该轮结论与测试次数，`test_counts` 直接挂在轮次上。**不做 `test_runs` 的登记入口** —— 那是更细的一层（一次执行记录，可挂 Undine run id / GitHub issue），小团队日常用不上；有登记入口就得天天维护，维护不动就会造出新的不可信数字。表与接口留着（历史数据在），但不再往前端加入口，详见 `16-data-relations.md` §6.1 |
| 2 | **看任务统计**（原话「统计页要像板栗看板那样」） | 已实现（看板式任务统计） | 看板式统计页 `/metrics` 有三个页签：**需求**（`GET /api/metrics/requirements`：需求总数 / 平均处理时长 / 打回次数与率 / 打回问题数）+ **快速跟进**（`GET /api/metrics/tasks`：任务总数 / 已完成 / 未来 1 天内到期 / 已逾期四张卡 + 任务完成情况 + 近 N 日累积完成趋势（手写 SVG 柱+折线）+ 各列表未完成 + 各成员任务统计；全员可见；到期/逾期数 `follow_ups.due_at`（负责人或 admin/qa/product 可在工单详情改，走 `set-follow-up-due` 命令并写审计）；没定日期的条数在页面上单独列出）+ **团队**（`GET /api/metrics/team`：口径表 v1 冻结的 11 条团队层指标，**2026-12-24 角色改造后只有 product / admin 可见**，其他角色连页签都不出现） | 口径表 v1 冻结的指标全部实现：接手数、一次通过率、平均验收轮次、返工率、N 次内通过率（N=2/N=3）、在手项目数、被打回轮次、打回问题数（按 severity）、研发被打回次数、修复时长（median/P90，按 severity）、返工周期；个人层只出可下钻事实清单（不出比率、不排名），独立页 `/personal/:userId`：接手记录（含轮次摘要，点行展开轮次明细）+ 归属打回明细 | 无（口径表之外的「一次通过率的项目数明细」「跟进工单数」未做） |
| 3 | **流程**：研发自测完成 → 交产品验收/测试 → 发现问题打回；记录每次打回的问题、**打回多少次** | 已实现 | **界面闭环（2026-12-24 恢复）**：研发在项目概览点「提交验收」→ 验收人在「验收」页（`/acceptance`）看到待验收轮次 → 点「判打回」（弹窗填摘要 + 原因分类 + n 条问题，每条带严重度 / 责任归属 / 负责人）→ 每条问题自动生成一张卡片 → 或点「判通过」；研发侧栏看不到「验收」入口（后端 `assert_can_verdict` 只放 qa/lead），直接访问 `/acceptance` 看到「没有验收权限」说明。后端命令 `POST /api/commands/submit-acceptance` / `reject-round` / `pass-round/{id}`；`GET /api/rounds` 返回每轮结论与每轮测试次数（`test_counts`，验收页直接显示）；「这个问题被打回几次」= `reopen_count`（派生自 `follow_up_event` 的「复验不通过」事件，不落库）；**验收 SLA**：待验收超过 `ACCEPTANCE_SLA_HOURS`（默认 24h）只标 `is_overdue`，页面显示「已超时」，**不再发通知**（2026-12 收敛后通知只在指派时发） | 无（2026-12-23 曾移除验收界面导致这条需求只剩 API 没入口，2026-12-24 已恢复并补上浏览器回归 `scripts/ui_acceptance_flow_test.py`） |
| 4 | **「缺陷管理」更名为「快速跟进」**，管理日常发现的问题 | 已实现 | `/follow-ups` 列表 + 看板双视图、**新建工单**（日常 / 线上 / 客户来源，`POST /api/commands/create-follow-up`，写初始状态事件与业绩审计，责任归属留空）、拖拽改状态、开始处理 / 提交复验 / 通过 / 不通过（看板卡片与表格直出主操作，不再折叠进「改状态…」下拉）、**搜索/筛选/排序**（项目 / 状态 / 负责人 / 严重度 / 来源 + 关键词，默认严重度优先，全部写 URL）、**来源轮次回跳项目验收轮次**（列表接口返回 `round_no`/`rejected_at`）、优先级与责任归属、跟进事件时间线、**拖错了可撤销**（`POST /api/commands/undo-follow-up/{id}`，理由必填、留审计）；**自定义泳道**：看板按负责人 / 严重度 / 来源 / 优先级分组（`?lane=assignee|severity|source|priority`），泳道内拖拽改状态、跨泳道不可拖 | 无 |
| 5 | **结合飞书，只在指派时私聊被指派的人**（不做数据底座、不做审批流） | **代码完成，飞书应用已开通并真发验证** | 通知 outbox（幂等 / 重试 / 限频 / 降级）、**只有 2 种业务事件**：指派项目负责人 / 指派工单负责人（收件人 = 被指派本人，不广播），流程事件（提交验收/打回/通过/超时/关闭/阻塞）一条都不发；订阅表、订阅接口与 12×3 订阅矩阵整块删掉；通知页是**个人账号的通知记录**（`/notifications` 调 `/api/notification/outbox?mine=1`，只列收件人是本人的记录，不显示「通知谁」列）、正文是可读文案（中文标题 + 项目名/工单标题/负责人）、**真实私聊已验证发出**（2026-12-19，message_id `om_x100b7d5e14b3c8a0c2bd1dd149a4b4b`） | 投递失败只落库告警，未接 IM 之外的告警渠道 |
| 6 | **开源优先**：看 GitHub 高 star、活跃、完全免费的项目；优先看自有 fork 有无可整合的 | 调研完成（不是代码任务） | `02-opensource.md`：32 个开源产品实测；结论是「自建为主，不直接二开」；`15-oss-strategy.md` 给出判据（业务模型映射不上 + 扩展点做不到 + fork 无自研提交）与分层边界；kaneo fork ahead 0 / behind 3，无自研提交，mantis fork 实为 google/mantis | 无（这条是决策类需求，产出是结论不是代码） |

### 需求之外补的能力（为支撑上面 6 条）

| 能力 | 状态 | 说明 |
|---|---|---|
| 账号密码登录 | 已实现 | 默认方式。PBKDF2-HMAC-SHA256、20 万次迭代、随机 salt、常量时间比较；密码哈希存储，库里没有明文。首次部署初始化四个账号（见下「默认账号」） |
| 人员管理 | 已实现 | 建号 / 改角色 / 停用启用 / 重置密码 / **设或取消管理员** / **飞书 open_id 绑定与解绑**（人员表「飞书」列显示已绑定 / 未绑定），**仅管理员可操作**。管理员是 `users.is_admin` 独立标记（`services/permissions.py::is_admin` = `role=='admin' or is_admin`）：**任何角色成员都可以被设为管理员**，被设的人流程角色不变（谁能提交验收 / 判打回照旧看 role）。不能取消自己的管理员；非 lead 取消时要求还有别的启用管理员。侧栏「人员 / 空间管理」对非管理员连入口都不显示（「改记录」独立页与菜单已删，纠错按钮在工单详情弹窗里，同样仅管理员可见） |
| 管理员纠错 | 已实现 | 改责任归属、严重度、修复/验证时间、打回时间。**理由必填、不覆盖原值**：原记录保留并标作废，新记录通过 `superseded_by` / `supersedes_id` 形成纠错链 |
| 看板移动可逆 | 已实现 | **拖错了能退回去**：`POST /api/commands/undo-follow-up/{id}` 退回上一次移动前的状态。理由必填、留审计 + 时间线「撤销」事件；执行者本人或管理员可撤。目标状态只来自真实轨迹（从审计找），不能凭空指定。详见 `14-ui-review.md` |
| 审计与事件 | 已实现 | `audit_log`（字段级前后值）+ `follow_up_event`（工单时间线）+ 不可变时间戳触发器 |
| 看板工作台（双视图） | 已实现 | `/board` 是工单唯一入口（原「快速跟进工单」页已并进来，`/follow-ups` 带参跳转）：看板 / 表格 两个页签（原第四页「统计」与 `?view=stats`、原「概览」页签与 `?view=overview` 已按用户要求移除，老链接均回落到看板视图；任务统计在度量页 `/metrics`，项目信息与健康度在项目详情「概览」），筛选条与「我的工作」两个视图共用：**只支持【空间】【项目】【负责人】三类过滤 + 关键词搜索**（2026-12-24 收窄，严重度与来源筛选撤掉；严重度排序仍在表格工具条里）。空间与项目来自 `GET /api/spaces/mine`（普通成员也能调，只返回我所属的空间与里面的看板），**默认空间 = 我所属的第一个空间、默认项目 = 该空间的第一个项目、负责人默认全部**；原顶部「全部项目」范围下拉、刷新按钮、面包屑已删。空间 / 项目 / 负责人 / 视图都落 URL query。纠错（「修改记录 / 修改打回时间」）挪进工单详情弹窗底部，仅管理员可见（role='lead' 或 users.is_admin）；`/corrections` 重定向到 `/board`。撤销（卡片 + 表格行）复用 `UndoFollowUpModal`。双视图读同一批 `/api/follow-ups`，状态流转复用 `followUpState.js` 一张转移表；拖拽与卡片 hover 动作区（键盘可达）走同一条命令接口。新增卡片时「所属项目 / 负责人 / 所属需求」必选，建好工单不自动弹详情弹窗、也不自动推进状态，卡片直接落在「待处理」。配色是独立一套 `--bl-*` token（`styles/banli.css`），不影响既有页面。参考图上被红笔划掉的部分（主题色、AI 写作、侧栏三个入口、收件箱「审批消息」）没做，`scripts/ui_board_kanban_test.py` 有断言盯着。**缺口**：`FollowUps.vue` 的泳道分组与状态筛选未并进来（文件保留未删）；19 个 UI 回归脚本的选择器待迁；板栗模板的进度% / 子卡片需要新列或新表，尚未做（到期日已补：`follow_ups.due_at`，工单详情可改，度量页数它） |
| 空间管理（我的团队） | 已实现 | 新增 `/spaces` 页，复刻板栗看板的「我的团队」，**仅管理员可见**（菜单入口 + 接口 `services/spaces.py::_assert_admin` 双门禁）。空间 = 一组看板 + 一组人：建 / 改名 / 删（有看板时 400，先把看板挪走）/ 成员增删（创建者移不出去）；看板可挪进 / 挪出空间，概览里的「所属空间」就是它（界面原字段「所属团队及分组」按要求改名，`users.team` 列名不变）。**看板负责人由空间创建者关联**（`can_set_board_owner` = 管理员或 `space.created_by`），创建者不一定是管理员。迁移 `d4e5f6a7b8c9`：`users.is_admin`、`spaces`、`space_members`、`projects.space_id`、`projects.board_status`，并把已有项目回填进「默认空间」。**缺口**：暂无「删除空间时连带迁走看板」的批量操作 |
| 保存视图 | 已实现 | 看板工具条「保存视图」：`components/SavedViews.vue`，存的是**筛选条件**（关键词 / 负责人 / 空间 / 项目 / 我的工作 / 视图形态）而不是筛出哪几行；私有视图只有自己看得到，共享视图给成员看（后端按 `shared` 过滤）；只有 owner 能删（后端 403）；`saved_views` 表存 `config` JSONB。证据：`scripts/ui_saved_views_test.py` |
| 需求与需求文档（1:1） | 已实现 | **需求 : 需求文档 = 1 : 1**（`requirements.doc_id` UNIQUE + `ON DELETE CASCADE`，迁移 `e1f2a3b4c5d6` 收敛存量无主文档并强制唯一；删需求连带删它专属的需求文档与版本快照，旗下卡片与缺陷不删）。需求文档是需求自带的字段：在「需求」Tab 直接贴链接或传文件、点「版本」看版本历史，项目详情不再单独设「需求文档」Tab。兼容旧 `/projects/{id}/docs` 接口，但自动绑定到对应需求下不产生游离文档。证据：`tests/test_t39_requirement_doc_1to1.py` + `scripts/ui_fresh_lifecycle_test.py` |
| 缺陷管理 | 已实现 | 独立页 `/defects`：层级 **空间 1:N 项目 1:N 需求 1:N 缺陷**（需求为 `requirements` 实体，与需求文档 1:1）。缺陷表 `defects` 只保留核心字段：需求（`requirement_id`）/ 标题 / 详情 / 严重度（P0–P3）/ 状态（待处理 / 处理中 / 已关闭）/ 负责人 / 创建人 / 创建时间；项目与空间从需求反查，不冗余。接口：`GET/POST /api/defects`、`POST /api/defects/{id}/update`、`GET /api/projects/{id}/board`；登录成员可登记与更新，字段改动留审计。证据：`tests/test_t33_defects.py` + `scripts/ui_defects_test.py`（46 项）。自 `project_health_v2` 起，未关 P0/P1 缺陷与未关 P0/P1 工单合并计入项目健康度「高优先级问题没关」（存储与流转仍是两套，互不混用）。**不做评论 / 附件 / 通知 / 撤销**（2026-12-24 决定，见 `16-data-relations.md` §6.2） |
| 新手引导 | 已实现 | 首次登录自动弹出 5 步聚光灯引导（欢迎 / 导航 / 当前页面 / 用法说明 / 结束），设置页有「新手引导」开关与「重新播放引导」（所有角色都能用，不区分管理员）；开关与「是否看过」分两个 localStorage 键记（`pmtool_onboarding_*`）。目标不可见时（窄屏侧栏收起）退回居中卡片。证据：`scripts/ui_onboarding_test.py`；**缺口**：状态存浏览器，不跟账号跨设备同步，引导也不跳页 |
| 鉴权收口 | 已实现 | **只有服务端签发的会话凭证算数**（Bearer 或 Cookie）。曾经存在的 `X-User-Id` 旁路已彻底删除，并有测试锁死（`tests/test_t17_no_x_user_id_bypass.py`） |

## 怎么跑

```bash
# 后端（开发模式）
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m uvicorn pmtool.api.app:app --app-dir src --port 18000

# 前端（需要 Node ^20.19 || >=22.12）
cd frontend && npm install && npm run dev   # 5173
```

### 数据库迁移

连接串按 `DATABASE_URL` > `PMTOOL_DB_*` 分量 > 默认值的顺序解析，
默认指向 `127.0.0.1:5433`（**5433 不是通用约定**，是本机基建的映射端口）。
换端口改 `.env` 里的 `PMTOOL_DB_PORT`，或设 `DATABASE_URL` 覆盖整条。

```bash
.venv/bin/python -m alembic upgrade head
```

### 默认账号（首次部署初始化，只初始化一次）

`alembic upgrade head` 时由迁移 `e7f8a9b0c1d2` 建好这四个可登录账号：

| 账号 | 密码 | 角色 |
|---|---|---|
| `admin` | `admin` | admin（管理员；默认已绑定飞书 open_id `ou_6d68f4dfa2431c75d3322242f2ca81db`，迁移 `c9d0e1f2a3b4`） |
| `sunhuaxiu` | `admin` | product（产品） |
| `zhaoyuchun` | `admin` | qa（测试） |
| `xiaoquer` | `admin` | dev（研发） |

除 `admin` 外其余三人不是管理员（`is_admin=false`）；首次登录后请改密码。`admin` 的飞书 open_id 由迁移 `c9d0e1f2a3b4` 默认写入（仅当 `admin` 尚未绑定其他 open_id、且该默认 open_id 未被第三方账号占用时写入；若旧迁移曾把同一默认 open_id 写到 `sunhuaxiu`，会自动挪到 `admin` 名下）。

> 2026-12-24 角色改造：角色只有 `dev`（研发）/ `qa`（测试）/ `product`（产品）/ `admin`（管理员）四个。
> 旧的 `pm` 迁为 `product`、`lead` 迁为 `admin`（迁移 `b5c6d7e8f9a0`）。

上面这张表是**新库部署**的初始化数据。回归脚本的种子 `scripts/ui_full_seed.py`
另外会建 `zhangmin` / `lisi` / `wangwu` / `wangfang` / `lizong` 等**开发测试账号**，
只在跑回归/演示时存在，新库部署不带它们。

### 默认示例数据（首次启动自动写入，空库才写一次）

`python -m pmtool`（docker compose 的后端启动命令）**首次启动**时，如果库里还没有任何业务数据，
会自动写入一套能看懂的示例（实现：`services/sample_data.py` 的 `seed_sample_data`，
全部走正式服务，审计/状态机口径与真人操作一致）：

| 示例 | 内容 |
|---|---|
| 空间 | 「示例空间」：四个默认账号都是成员 |
| 项目 | 「官网改版（示例）」：负责人 sunhuaxiu，看板状态「正常进度」；自动配好 1:1 看板与 1:1 表格；指派 xiaoquer（研发）主责 |
| 需求 | 2 条且各带自己的需求文档（1:1）：「首页改版」「登录与注册」（v1.0） |
| 缺陷 | 3 条：待处理 / 处理中 / 已关闭 各一 |
| 看板卡片 | 4 张：「待处理 / 处理中 / 待确认 / 已关闭」四列各一，各自挂在需求上 |
| 里程碑 | 2 个：「需求评审」已完成、「首次上线」未开始 |

已有任何业务数据（空间/项目/需求/工单/缺陷）时不会写（不覆盖真实数据）；
`PMTOOL_SEED_SAMPLE=0` 可关掉自动写入。手动对某个空库补写：
`.venv/bin/python scripts/seed_sample_data.py`。

### 试运行

见 `13-trial-run-guide.md`：建号、录入闭环、权限速查、自测命令。

## 验证怎么做

```bash
# 后端单测（599 条）
.venv/bin/python -m pytest -q

# 两套真实浏览器回归（Playwright + 真实 Chromium）
bash scripts/ui_full_reset.sh && python3 scripts/ui_full_regression.py   # 123 项
bash scripts/ui_reset.sh     && python3 scripts/ui_regression.py          #  35 项

# 分阶段回归（每个阶段一个脚本，各自重建库）
python3 scripts/ui_stage1_users.py        # 31 项  人员管理
python3 scripts/ui_stage3_notify.py       # 指派通知与发送记录（订阅接口已 404）
python3 scripts/ui_stage4_correct.py      # 29 项  管理员改记录
python3 scripts/ui_stage5_metrics.py      # 需求口径时效统计（到期/逾期/趋势/成员）+ 弹窗所属需求与截止日期
python3 scripts/ui_stage8b_undo.py        # 18 项  看板移动可逆（撤销）
python3 scripts/ui_board_kanban_test.py   # 看板工作台（看板 / 表格 双视图）
python3 scripts/ui_requirement_regression.py  # 需求驱动回归（每条断言标注需求出处）
```

**已删掉的脚本**（测的界面本轮下线，留着是假覆盖）：
`ui_stage2_testruns.py`（测试执行记录 Tab）、`ui_test_d2.py` / `ui_board_card_test.py` /
`ui_test_p1.py` / `ui_test_p2_c5.py` / `ui_test_mywork.py` / `ui_test_swimlanes.py`
（旧 Plane 版看板的排版 / 卡片 / 拖拽补间 / 空列压窄 / 泳道；新看板是 `.bl-*`）。
`ui_design_audit.py` 仍覆盖字号 rem、对比度、命中区、焦点、横向溢出这些通用项。

回归脚本会消耗种子数据，**每次跑之前必须重建数据库**（各脚本里的 `reset_db()` 会做这件事）。

### 隔离验证（不占用标准端口）

标准栈（18000/5173）被别的验证占着时，用隔离启动器另起一套冷端口跑
（冷端口自动挑空闲端口：UI 从 5273 起、API 从 5800 起，各在 200 个端口内找）：

```bash
bash scripts/ui_verify_isolated.sh                          # 全量 UI 回归
bash scripts/ui_verify_isolated.sh ui_stage5_metrics.py     # 单个脚本
```

隔离库是 `pmtool_verify_iso_<API端口>`（独立于 `pmtool_dev`），跑完自动删除。

## 指标口径

`11-caliber-v1.md` 是口径的唯一来源（版本 v1）。看板接口返回 `caliber_version` 与计算时间。

已实现的团队层指标（口径表 v1 冻结的全部口径）：

| 指标 | 公式 | 窗口 |
|---|---|---|
| 接手数 | `count(dev_assignment)` | 事件队列（`assigned_at`） |
| 一次通过率 | `round_no=1 且通过的项目数 ÷ 有 round_no=1 的项目数` | 项目队列（首次提交日） |
| 平均验收轮次 | `avg(最终通过那轮的 round_no)`，只统计已通过项目 | 项目队列 |
| 返工率 | `打回轮次 ÷ 验收总轮次`（**轮次维度**，≠ 1 − 一次通过率） | 轮次队列 |
| N 次内通过率 | `最终通过且 round_no ≤ N 的项目数 ÷ 期内已通过项目数`（N=2、N=3） | 项目队列 |
| 在手项目数 | `期末仍在手的接手记录数`（`assigned_at < end` 且 `ended_at is null 或 ended_at > end`） | 时点值（期末） |
| 被打回轮次 | `count(rejection)` | 事件队列（`rejected_at`） |
| 打回问题数 | `count(follow_up where rejection_id not null)`，按 severity 分列 | 事件队列（`rejected_at`） |
| 研发被打回次数 | `count(follow_up where responsibility=研发)`，按 `origin_assignment_id` 归人 | 事件队列（`rejected_at`） |
| 修复时长 | `median / P90(resolved_at − created_at)`，按 severity 分列 | 期内关闭（`resolved_at`） |
| 返工周期 | `median(下一轮 submitted_at − rejected_at)` | 事件队列（`rejected_at`） |

实现约定：修复时长的 P90 用线性插值（与 Postgres `percentile_cont` 同定义）；
「期内关闭」= `status='已关闭'` 且 `resolved_at` 落在窗口内；已作废行（`superseded_by` 非空）一概不计。

个人层**只出事实清单，不出比率、不排名**（口径表铁律）。归属看 `origin_assignment_id`：
转手后接手人**不背**前任的轮次。

### 度量页的两个页签（2026-12-24）

| 页签 | 接口 | 统计对象 | 回答什么 |
|---|---|---|---|
| **需求**（默认） | `GET /api/metrics/requirements` | 需求 | 需求从建到完用了多久、测试打回了几次、打回几个问题 |
| **快速跟进** | `GET /api/metrics/tasks` | 需求（不是卡片！） | 手上还剩多少活、哪些到期了、谁压了多少、多久没接受 |

两个页签的统计对象都是**需求**（卡片就是需求在看板上的那张脸，需求 : 卡片 = 1 : 1），
但口径不同：需求页签看的是「做得好不好」，快速跟进页签看的是「还剩多少活」。

验收打回生成的卡片没有需求（打回针对的是一轮验收），它们继续在看板上流转，
但不计入任何按需求的数字 —— 快速跟进页签里写明了这个例外。

口径细节见 `11-caliber-v1.md` 第 6 节。

## 已知限制

- 飞书通知**只做私聊**（给指定的同事），不做群消息、不做群内 @ 人 —— 这是产品决策，不是没做完。
- 投递失败只落库告警（`system.notify_failed` 事件 → lead），没有接 IM 之外的告警渠道。
- 需求文档正文仍在外部系统（飞书文档 / GitHub）；系统只存索引 + 版本记录（版本号 / 链接 / 变更说明），不是实时拉外部文档。
  **版本历史弹窗只做「登记新版本 + 版本列表」**（2026-12-25 简化：去掉正文快照 / 在线预览 / 版本 diff —— 日常小团队不会把正文贴第二遍）；
  后端的 `versions/{vid}`、`diff` 接口仍在，需要时再加回界面。
- 移动端未适配（桌面端内部系统）。
- 通知只在「指派」时发（收件人 = 被指派本人）；流程事件不发通知，订阅矩阵已删。
- 度量页不做按项目统计 —— 数的是团队手上正在干的工单，不是项目排名。
- 没有飞书审批流、没有多维表格数据底座（都是明确不做的，不是遗漏）。

## 文档导航

| 文件 | 内容 | 读者 |
|---|---|---|
| `01-solution-v2.md` | 方案 v2.1：七步答题、数据模型、指标口径、失败模式、上线回滚 | 全员 |
| `02-opensource.md` | 开源调研结论（含 fork 实测、事实更正、飞书能力实测） | 决策者 |
| `03-tasks.md` | 可执行任务清单：9 项核心 + T9 镜像模块，带验收标准与人天 | 实施者 |
| `04-review.md` | v1 复审结论 | 追溯用 |
| `05-open-questions.md` | 待确认问题清单（v2.1 已确认，含 Q18 镜像需求） | 用户 |
| `06-ui-reference.md` | UI 参考与信息架构 | 设计与实施 |
| `07-tech-stack.md` | 技术方案与选型 | 实施者 |
| `08-review-v2.md` | 需求+技术二次评审 | 决策者 |
| `09-v2-feishu-oauth.md` | 飞书 OAuth 登录可行性验证报告 | 实施者 |
| `10-v1-ui-spike.md` | V1 UI 叠层验证报告（含 3 个阻塞级坑） | 实施者 |
| `11-caliber-v1.md` | **指标口径表 v1**：核心指标 + 11 个口径冻结 + 手算对账 | 全员 |
| `12-deploy-backup.md` | 部署与备份恢复演练记录 | 运维 |
| `13-trial-run-guide.md` | **试运行启动与录入说明** | 用户 |
| [`14-ui-review.md`](14-ui-review.md) | UI 复查报告：逐维度结论与遗留清单 | 设计与实施 |
| [`15-oss-strategy.md`](15-oss-strategy.md) | **开源使用策略**：为什么自建、自建边界、实际复用清单（含文档与代码的出入） | 决策者 |
| [`16-data-relations.md`](16-data-relations.md) | **数据关系全景**：26 张表的实体关系、外键与级联行为、靠数据库保证的铁律 | 审计者 / 实施者 |
| [`../CLAUDE.md`](../CLAUDE.md) | **agent 协作约定**：提交推送工作流、验证命令、各层改动前的检查项 | 实施者（写代码的 agent） |
| [`assets/BRAND-GUIDELINES.md`](assets/BRAND-GUIDELINES.md) | **品牌使用指南**：颜色、留白、最小尺寸、禁忌 | 全员 |
| [`assets/FONT-LICENSES.md`](assets/FONT-LICENSES.md) | 字体素材来源与许可（OFL） | 全员 |

## 需求来源（原文，不要改动这个意图）

1. 项目管理工具，管项目进展：项目是什么、需求文档在哪、测试出现什么问题、
   测试了几次、现在进度是什么、研发谁接手。
2. 看研发过程度量（原话「研发业绩」）。
3. 流程：研发自测完成 → 交产品验收/测试 → 发现问题打回；记录每次打回的问题、打回多少次。
4. 「缺陷管理」更名为「快速跟进」，管理日常发现的问题。
5. 结合飞书，**飞书只做通知给指定的同事**（不做数据底座、不做审批流）。
6. 开源优先：看 GitHub 高 star、活跃、完全免费的项目；优先看自有 fork
   有无可整合的。

## 代码结构

```
src/pmtool/
  models.py            领域模型（项目/轮次/工单/事件/审计…）
  models_ext.py        扩展模型（会话、保存视图等）
  db.py                引擎与会话工厂
  state_machines.py    三个状态机（项目阶段 / 轮次结论 / 工单状态）
  immutability.py      不可变时间戳触发器
  services/            业务逻辑（命令、权限、审计、指标、通知、纠错、密码…）
  api/                 HTTP 层（app + 7 个 router 文件）
frontend/src/
  views/               页面（看板/项目/验收/度量/通知/人员/空间/设置）
  components/          弹窗与复用组件
  api/index.js         API 客户端（会话凭证）
alembic/versions/      迁移
scripts/               种子、回归、运维脚本
tests/                 pytest
docs/                  本目录
```

## 2026-12-24 角色模型改造（dev / qa / product / admin）

**为什么改**：旧模型是 `dev / pm / qa / lead`。实际用下来两个问题 ——
「负责人（PM）」这个角色在小团队里跟产品是一份活，
而「lead」这个名字在业务上根本不是一种岗位。
用户口径：**只有研发、测试、产品、管理员四个角色**。

- **迁移** `b5c6d7e8f9a0`：`users.role` 约束改为 `dev/qa/product/admin`，
  存量 `pm → product`、`lead → admin`（downgrade 反向）。
- **菜单矩阵**（用户给定，产品口径写在 `frontend/src/menuMatrix.js`）：

  | 角色 | 侧栏 |
  |---|---|
  | 研发 dev | 看板、项目、缺陷、设置、通知 |
  | 测试 qa | 项目、缺陷、验收、设置、通知 |
  | 产品 product | 项目、缺陷、验收、设置、通知、空间、度量 |
  | 管理员 admin | 全部 |

- **A2（测试/产品没有看板，工单谁来复验？）**：复验入口（待确认 → 已关闭）
  原来只在看板卡片上。测试与产品都没有看板菜单 —— 工单会永远卡在「待确认」。
  所以在**验收页新增「待复验工单」区块**，那里本来就是验收人的工作台。
  看板上的复验入口保留，两边共用 `VerifyFollowUpModal`。
- **B1（去掉 PM 后谁来建项目、指派研发？）**：**只有管理员**。
  「指定负责人」仍然可以是任何启用成员 —— 负责人不再是一种角色。
- **「我的工作」恒为 0 也显示**：入口本身表达「当前没有待处理内容」，
  不该随数据有无消失。
- **产品对空间只读可见**：能看到空间列表，不能加人删空间。
  前端也要真给这个视图 —— 后端放开权限但页面按 `isAdmin` 整页拦的话，
  菜单入口就是个死路。
- **项目级角色另存 `project_members`**：全局角色说「你是谁」，
  项目级角色说「**在这个项目里**你是什么身份」—— 权限随项目走。
  建项目时按各人全局角色自动初始化（负责人 + 建项目的人）；
  管理员之后可以在项目成员里改某人的角色或加人移人
  （`POST /api/project-members/{project_id}` 系列）。
  不复用 `dev_assignments` —— 后者专指研发指派与业绩归属。
- **项目级角色覆盖全局角色（不是取并集）**：标成项目内测试 → 在这个项目里
  能判结论；标成项目内研发 → 只能动自己负责的卡。不是本项目成员才回落全局角色。
  取并集等于全局角色永远赢，这个设置就完全无效。
- **项目成员要有界面**：4 个接口只有后端没有入口 = 等于没做。
  入口在项目概览底部的「项目成员」区块。
- **管理员标记与角色分开**：`is_admin` 只给「管人、管空间、纠错」的权限，
  **不**给流程里的位置。被设为管理员的研发仍然不能判结论、看不到团队指标
  （同 `can_verdict` / `can_view_team_metrics` 的口径）。
- **管理员标记前后端按同一份口径对齐**：标记只额外解锁「人员」「空间」
  两个菜单入口 —— 前端多给一个入口就是多给一个必然 403 的入口
  （判结论、团队指标都是角色的位置）。
- **「提交验收」按钮交给后端算**：overview 接口每条接手记录带 `can_submit`，
  前端不再自己重写一遍规则 —— 复制到前端的权限规则一定会漂移。
- **验证**：`pytest tests` 607 passed / 1 skipped；
  `scripts/ui_role_matrix_test.py`（四角色菜单矩阵 + 越权拦截 +
  验收页真实复验一张卡 + 产品的空间只读视图 + 项目级角色真改权限 +
  项目成员界面 + 管理员标记的前后端一致 + 「提交验收」按后端算，58/0）。

## 2026-12-24 需求与卡片一对一

- **卡片不再是任务**：一条需求有且仅有一张卡片，卡片是需求在看板上的那张脸。
  数据库用部分唯一索引 `uq_follow_ups_requirement_active` 保证
  （`follow_ups.requirement_id` WHERE `superseded_by IS NULL`）——
  用部分索引是因为纠错写的新行与旧行同属一条需求，普通 UNIQUE 会让纠错直接失败。
- **建需求自动带卡**（`requirement_cards.ensure_card`），**删需求连带删卡**
  （外键改 `ON DELETE CASCADE`），**卡片关掉 → 需求标「已完成」并记 `completed_at`**。
- **存量收敛**（迁移 `a4b5c6d7e8f9`）：一条需求挂多张卡片的，保留最新一张，
  其余各自升格为独立需求（不丢历史）。没有卡片的历史需求不自动补卡，
  由需求 Tab 的「生成卡片」按钮补。
- **例外**：验收打回生成的卡片没有需求（打回针对的是一轮验收），
  继续在看板上流转，但不纳入按需求的统计。
- **度量**：两个页签都按需求统计（`requirement_stats_v1` / `task_stats_v3`）；
  卡片带「缺陷 N」徽标，点它跳到缺陷页并按该需求筛选。
- **验证**：`pytest tests` 599 passed / 1 skipped；
  `ui_requirement_stats_test.py` 53/0、`ui_card_defect_entry_test.py` 19/0、
  `ui_full_regression.py` 125/0、`ui_e2e_click_master.py` 33/0。

## 2026-12-24 缺陷管理与四层级关系

- **缺陷管理重新加回，这次是独立数据**：老版本（2026-12-22 删掉的那个）读的是
  快速跟进工单 `/api/follow-ups`，和看板同一批数据；这次新增 `defects` 表，
  每条缺陷挂在一条需求（`requirement_docs`）下，与快速跟进工单互不混用。
- **四层级关系落到库上**：空间 1:N 项目（`projects.space_id`，已有）、
  项目 1:N 需求（`requirement_docs.project_id`，已有）、需求 1:N 缺陷
  （`defects.requirement_id` FK → `requirement_docs.id`）、项目 1:1 看板
  （新表 `boards`，`project_id` 唯一约束；新建项目自动配一块，迁移 `f1a2b3c4d5e6` 回填老项目）。
- **核心字段克制**：所属需求 / 标题 / 详情 / 严重度 / 状态 / 负责人 / 创建人 / 创建时间；
  状态三档（待处理 → 处理中 → 已关闭），不另做评论、附件、通知、撤销。项目与空间从需求反查。
- **前端**：侧栏业务组加「缺陷管理」（`/defects`），筛选条按 空间 / 项目 / 需求（随项目联动）/
  状态过滤并写 URL；`DefectModal` 登记/编辑，项目详情「打开看板」带上项目参数（项目 1:1 看板）。
- **验证**：`pytest tests -q` 565 passed / 1 skipped（新增 `tests/test_t33_defects.py` 4 例）；
  `scripts/ui_defects_test.py` 46 项全过；`scripts/ui_full_regression.py` 118 项全过；
  `ui_requirement_regression.py` 66/66、`ui_board_kanban_test.py` 57/57、`ui_stage5_metrics.py` 29/29、
  `ui_roles_test.py`、`ui_copy_audit.py` 均通过（顺带修了既有回归脚本里因界面改版而失效的选择器/文案断言）。
- 详见 `14-ui-review.md`「缺陷管理与层级关系」一节。

## 2026-12-24 新手引导与设置页开关

- **首次登录自动导一次**：`frontend/src/components/OnboardingTour.vue` +
  `frontend/src/onboarding.js`，5 步聚光灯（欢迎 → 导航 → 当前页面 → 用法说明/设置 → 结束），
  目标不可见（窄屏侧栏收起）自动退回居中卡片；Esc / ← → / Tab 循环与焦点管理齐备。
- **设置页开关不分角色**：`Settings.vue` 增加「新手引导」卡片（`role=switch` 的开关 +
  「重新播放引导」），非管理员与管理员看到的是同一份；关掉后不再自动弹，打开时立刻播放。
- **测试兼容**：`ui_testkit.suppress_onboarding()` 以及自建上下文的登录入口写
  `pmtool_onboarding_seen=1`，不让引导盖住既有 UI 回归的页面。
- 证据：新增 `scripts/ui_onboarding_test.py`（隔离栈真实 Chromium）；`ui_copy_audit.py` 全过；
  `frontend && npm run build` 通过。详见 `14-ui-review.md` 的「新手引导」一节。

## 2026-12-22 人员管理入口与登录回归的竞态

- **人员管理仅 lead 可见可用**：`frontend/src/App.vue` 对非 lead 隐藏侧栏「人员」入口；
  `frontend/src/views/Users.vue` 对直接敲地址进来的非 lead 只显示权限提示，
  不再渲染建号表单，也不拉人员列表。后端写接口仍然独立校验 lead，
  PM 绕过界面直连建号仍是 403。菜单顺序保持「度量 / 通知 / 人员 / 空间 / 设置」不变，
  业务组是「看板 / 项目 / 缺陷」，另加「验收」（2026-12-24 恢复，仅 qa / lead 可见）。
- **登录回归的偶发失败不是产品功能坏了**：`ui_testkit._login_in_page` 里
  `page.request.post(logout)` 与 `Login.vue` 的 `resolveAuth(true)` 存在竞态，
  logout 后到时会拿到旧会话并被路由弹走，登录表单根本不渲染。
  现在显式清 cookie、清 localStorage/sessionStorage，并等 `#login-username` 出现后再填表。
- **人员回归跟着新权限行为改**：`ui_stage1_users.py` 不再让 PM 点开已经不存在的
  「新建账号」按钮；改为断言 PM 侧栏无入口、人员页无按钮，再直连建号接口确认 403。
  同时修掉 Cookie 头重复写 `pmtool_session=` 的测试 bug（会把 403 测成 401）。

证据：`ui_roles_test.py` 连跑两轮均 130/0；`ui_test_d5.py` 19/0；
`ui_stage1_users.py` 34/0；全量 `ui_full_regression.py` 127/0；
`ui_login_flow_test.py` 通过；`frontend && npm run build` 通过。

## 原始调研材料

`/tmp/pm-research/`：`result-a.md`（32 个开源产品实测）、
`pm-quality-metrics-research.md`（数据模型草稿）、`doc-fetch/`（飞书官方文档抓取件 60+ 份）。

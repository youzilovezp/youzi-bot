# 开源使用策略：为什么自建，以及自建到什么程度

> 这份文档回答一个问题：**本项目的技术策略是「不基于开源项目二次定制，而是自建」，
> 这个判断的依据是什么，自建的边界在哪里，哪些东西确实在用开源。**
>
> 事实来源分两级，文档里逐条标注：
> - **今天实测（2026-12-19）**：本文写作当天用 `gh api` 现场取的值。
> - **12-17 快照**：`02-opensource.md` 当时记录的值。星数、许可证、活跃度会漂，
>   两级数据不要混着引用。
>
> 关联文档：`02-opensource.md`（候选池实测）、`07-tech-stack.md`（组件选型）、
> `08-review-v2.md`（选型评审）。本文件是这三份的**策略层结论**，不重复展开组件对比。

---

## 0. 一句话策略

**业务模型自研，基础设施全量用开源，业务外壳借鉴范式而不是搬代码，指标层自研。**

「自建」不等于「从零造轮子」。本项目后端 7182 行（`src/`）、前端 5774 行
（视图 + 组件 + API 客户端）、测试 7409 行，其中**所有基础设施能力都来自开源库，
没有一行自研的框架代码**。
自研的是验收轮次、责任归属、纠错链、指标口径、撤销，这些是本项目的全部价值，
也是任何开源产品都不提供的部分。

---

## 1. 判据：为什么不是二次定制

「二开一个开源 PM 产品」要成立，需要同时满足三条。**本项目一条都不满足。**

| 判据 | 要求 | 实测结果 | 结论 |
|---|---|---|---|
| **D1 业务模型可直接映射** | 上游有「验收轮次」「问题级责任归属」实体 | 所有候选都只有 task/issue/board-column 语义，无「一轮验收 + 问题级归属 + 轮次不可逆」 | 映射不上 |
| **D2 扩展点允许拦截与约束** | 插件/扩展能阻止非法状态转移、能存关系型数据 | Kaneo 官方文档原文：「Events report changes that already happened and **cannot change or block them**」（`apps/docs/core/plugins/reference.mdx:195`）；插件存储是按 workspace 隔离的 JSON KV（`apps/api/src/plugin-host/context/storage.ts`，`MAX_KEY_LENGTH = 512`） | 核心约束做不到 |
| **D3 fork 里有可继承的资产** | 自有 fork 有自研提交 | 实测 `ahead 0 / behind 3`，**无自研提交**；另外 4 个 fork（openproject / plane / mantis / superset）同样 0 提交 | 无 fork 优势 |

D2 是最硬的一条：验收轮次的「终态不可逆 + 只能经命令转移 + 非法转移要拒绝」
这个语义，在 Kaneo 的插件模型里落不了地。硬塞进去等于**在 JSON KV 里重造一套关系模型**，
比自建更贵。这不是「懒」，是扩展点能力的上限。

### 1.1 硬塞进插件的代价（具体算）

若走 Kaneo 插件路线，以下三件事都得在 KV 上手搓：

| 要实现的能力 | 在关系型库里 | 在 Kaneo 插件 KV 里 |
|---|---|---|
| 轮次状态机强校验 | 一个 `StateChart` 声明 + 外键约束 | 每次读 KV 手工判断 + 无并发保护 |
| 问题级责任归属 | 一张 `follow_up` 表 + `origin_assignment_id` 外键 | KV 里塞 JSON 数组，聚合靠全量扫 |
| 12 条指标口径 | SQL 视图 + 版本号 | **跑不通**：口径表依赖窗口期聚合与队列语义，KV 无查询能力 |

第三行是决定性的。`docs/11-caliber-v1.md` 里的「返工率」「N 次内通过率」
都要求按事件队列做窗口聚合，这不是 KV 能承载的查询形状。

### 1.2 fork 实测（今天）

| fork | parent | 许可证 | 自研提交 | 今天状态 |
|---|---|---|---|---|
| `<owner>`/kaneo | usekaneo/kaneo | MIT | **0**（ahead 0 / behind 3） | 上游一天多更一次，同步成本要单算 |
| `<owner>`/openproject | opf/openproject | GPL-3.0 | 0 | — |
| `<owner>`/plane | makeplane/plane | AGPL-3.0 | 0 | 近三个月未同步上游 |
| `<owner>`/mantis | **google/mantis** | Apache-2.0 | 0 | **不是缺陷跟踪系统**，是 Google 的 Mantis |
| `<owner>`/superset | apache/superset | Apache-2.0 | 0 | BI 工具，可作展示层，不作主系统 |

> 归属统一用 `<owner>` 占位：fork 是调研阶段在临时 owner 名下拉的，
> 写死具体 owner 会指向不存在的仓库，复现命令按原样跑会踩空。

**含义**：5 个 fork 里只有 3 个是项目管理产品，且**没有一个有自研提交**。
「优先整合自有 fork」这条路径在本场景不成立，等价于从上游选型，而上游没有可用资产。

---

## 2. 分层策略：自建到哪里为止

| 层 | 内容 | 策略 | 理由 |
|---|---|---|---|
| **L1 数据底座 / 业务模型** | 验收轮次、责任归属、纠错链、指标口径、撤销 | **全部自研** | 判据 D1/D2：上游模型映射不上，扩展点做不到 |
| **L2 基础设施** | 框架、ORM、迁移、鉴权、表格、拖拽、状态机库、飞书 SDK、权限、定时 | **全量用开源** | 这层的开源替代品成熟且许可证干净，造轮子纯属浪费 |
| **L3 业务外壳（UI/交互）** | 看板卡片、表格列、弹窗、视图 | **自研页面，复用内部实现** | 可复用的是组件与范式，不可复用整套产品 |
| **L4 指标层** | 口径计算与展示 | **自研 SQL 视图** | 本期 5 个指标，SQL 视图够；BI 是过度 |

### 2.1 L3 借鉴什么、不借鉴什么

借鉴的是**范式**，不是代码。Kaneo 的 plugin-host 架构、
`admin/webhooks` 的投递审计（签名密钥轮换、重试、投递记录）、
`activity` 操作流水表，这三处的**设计**被抄进了 `notification_outbox`、
`audit_log`、`follow_up_event`。代码不搬：它用 Drizzle + PG，我们用 SQLAlchemy + PG，
搬过来是负债不是资产。

### 2.2 L2 明确不引入的（以及为什么）

| 不引入 | 为什么不 |
|---|---|
| `apache/superset`（76,019★）、`metabase` | BI 展示层。本期 5 个指标、数据量小，SQL 视图够；引入 BI 多一套运维面。留着做二期 |
| `cube-js/cube` | 指标语义层，同样过度。口径用 SQL 视图 + 版本号即可 |
| `apache/devlake`（3,226★，Apache-2.0，活跃） | 研发效能平台，但它是**从 GitHub/Jira/GitLab 抽数**的插件体系，不接自建业务表；场景不匹配 |
| `n8n`（214,632★） | 自动化编排。通知是业务事件驱动，多一个运行时与运维面 |
| `fastapi-admin/fastapi-admin`（3,828★，Apache-2.0） | **2025-04-05 后未更新**；且低代码后台的字段与口径自由度失控，与「口径版本化 + 业绩字段不可行内改」直接冲突 |
| `amisadmin/fastapi-amis-admin`（1,572★） | 活跃度偏低（2025-12-15），引入 baidu/amis 低代码运行时，同上 |
| `apache/casbin`（20,557★） | 权限需求是**固定的角色×动作矩阵**，策略引擎是过度设计。表驱动实现更省。保留为升级路径 |
| `pytransitions/transitions`（6,613★） | stars 比 `python-statemachine`（1,348★）高，但 **2025-09-11 后未更新**，核心逻辑不押在停更库上 |
| `larksuite/oapi-sdk-nodejs`（81★） | **已归档**（`archived=true`，最后 push 2023-05-20）。选 Python 栈的实测支撑之一 |

---

## 3. 自建 ≠ 不用开源：实际复用清单（带代码证据）

下面是**代码里确实在用**的开源依赖，都能在仓库里指到具体文件。

### 3.1 后端

| 依赖 | 版本（实测） | 用在哪 | 替代了什么 |
|---|---|---|---|
| `fastapi` | 0.168.1 | `src/pmtool/api/app.py` + 8 个 router 文件（9 个文件引用） | 自写 HTTP 路由与参数校验 |
| `pydantic` | 2.14.4 | 请求体模型（9 个文件） | 自写 schema 校验 |
| `sqlalchemy` | 2.1.10 | `src/pmtool/db.py`、`models.py`（src 内 31 个文件引用） | 自写 ORM 与查询 |
| `alembic` | 1.20.1 | `alembic/versions/` 8 个迁移 | 手写建表脚本 |
| `python-statemachine` | 3.2.2 | `src/pmtool/state_machines.py`（3 个状态机） | 自写转移表与守卫 |
| `lark-oapi` | 1.9.0 | `services/notify.py`、`services/feishu_auth.py` | 手写飞书鉴权/Token 缓存/端点封装 |
| `apscheduler` | 3.11.3 | `services/outbox_worker.py`（outbox 定时消费） | 自写调度循环 |
| `pytest` | ≥8.3 | `tests/` 25 个文件、7409 行 | — |

> `httpx` 在 `pyproject.toml` 里是显式声明，但**代码里没有直接 import**：
> 飞书登录与通知都改走官方 SDK（`lark_oapi`）之后，它只剩传递依赖身份
> （`lark-oapi` 依赖 `httpx>=0.24`；`fastapi[standard]` 也依赖它）。
> 声明保留是因为它是官方 SDK 的必需底座，不是我们自己调它。

### 3.2 前端

| 依赖 | 版本 | 用在哪 | 替代了什么 |
|---|---|---|---|
| `vue` | 3.5.47 | 全部 10 个视图 + 5 个组件 | — |
| `vite` | ^8.4.4 | `frontend/vite.config.js` | 自写构建 |
| `pinia` | ^2.3.0 | `frontend/src/main.js` | 自写状态管理 |
| `naive-ui` | 2.45.3 | 按需 import（`src/naive.js`） | 自写 UI 组件库 |
| `vxe-table` | 4.24.16 + `@vxe-ui/core` 4.5.18 | `views/FollowUps.vue`、`main.js` | **表格列配置、虚拟滚动、可编辑行** |
| `vue-draggable-plus` | 0.6.1 | `views/FollowUps.vue`（底层 SortableJS） | **看板拖拽改状态** |
| `@fontsource-variable/inter` | 5.3.2 | `main.js` | 自托管字体 |

### 3.3 复用省下了什么

| 不用开源就要写 | 复用后 | 省 |
|---|---|---|
| 飞书 API 的鉴权/Token 缓存/重试/端点封装 | `lark-oapi` | 1–2 人天 |
| 表格列配置、虚拟滚动、可编辑行 | `vxe-table` | 1–2 人天 |
| 看板拖拽 | `vue-draggable-plus` + SortableJS | 0.5 人天 |
| 状态机转移表与校验骨架 | `python-statemachine` | 0.5 人天 |
| 定时任务调度 | `apscheduler` | 0.5 人天 |
| webhook 投递审计/重试的**设计** | 照抄 Kaneo `admin/webhooks` | 设计时间 |
| 构建、ORM、迁移、校验、UI 组件 | 一整套成熟库 | 不可估 |

**净省约 2–4 人天**（不是 4–6，已扣掉引入与学习成本，见 `08-review-v2.md` M4）。

**但核心业务模型（验收轮次、责任归属、纠错链、指标口径）一字不能省**，
那是这个系统的全部价值，也是判据 D1/D2 说的「开源给不了」的部分。

---

## 4. 自研的部分：不可替代的部分

这七件事是本项目自研的，任何开源 PM 产品都不提供。它们是 L1。

| 自研件 | 为什么不能复用 |
|---|---|
| `test_round` / `test_run` 双口径 | 「测试了几次」要区分验收轮次与测试登记，两套计数语义在候选产品里都没有 |
| `follow_up.responsibility` 问题级责任归属 | 候选产品只有 issue 级 assignee，没有「这条打回问题归谁」 |
| `origin_assignment_id` 转手不背前任轮次 | 这是归属口径的细节，与指标口径耦合，无法外挂 |
| `superseded_by` / `supersedes_id` 纠错链 | 业绩字段不可行内改 + 原记录留痕标作废，这是硬需求，不是审计偏好 |
| 指标口径表 12 条（`docs/11-caliber-v1.md`） | 口径是本项目的**产品资产**，不是功能；版本化与手算对账是铁律 |
| 撤销命令（`POST /api/commands/undo-follow-up/{id}`） | 目标状态只能从真实轨迹取，不能凭空指定，通用 CRUD 给不了这个约束 |
| 通知订阅模型（人 × 事件类型） | 飞书只做通知，「谁在什么事件上被 @」是业务规则，不是 IM 能力 |

---

## 5. 文档与代码的出入（诚实标注）

复核时发现的偏差。**不是错误，是文档口径没跟上代码**，但既然这份文档讲事实，就写出来。

| 项 | `07-tech-stack.md` 写的 | 代码实际 | 处置 |
|---|---|---|---|
| 登录方式 | 「飞书 OAuth（推荐）+ 白名单建号制」，待 T0 确认 | **默认账号密码登录**（PBKDF2-HMAC-SHA256）；飞书 OAuth 代码在 `api/app.py` 但未启用为默认 | 文档已过时，以代码为准；`08-review-v2.md` M2 的决策被后续实现覆盖 |
| `fastapi-users` | 列为鉴权选型 | **未引入**。会话是自己实现的 `UserSession` 表 + `secrets.token_urlsafe`（`services/sessions.py`），可吊销、有 TTL | 未引入是合理取舍（少一个依赖）；选型文档该更新 |
| 前端语言 | 「Vue 3 + **TypeScript**」 | **纯 JavaScript**：`frontend/src` 下 12 个 `.js`、**0 个 `.ts`** | 文档写错了，以代码为准 |
| `httpx` | 列为「HTTP 客户端」直接使用 | 代码里**无直接 import**，只作传递依赖 | `pyproject.toml` 保留声明（官方 SDK 需要），但不应算作「我们直接用」 |
| `python-multipart` | 依赖清单里有 | 无 `Form()` / `UploadFile` 使用 | 无害，但可以从依赖里去掉 |
| `vxe-table` 版本锁 4.24.16 | 理由是「npm 无 4.24.17」 | **今天 npm 上已有 4.24.17** | 版本锁继续用 4.24.16（已验证可用的组合），但「npm 没有 4.24.17」这句话已过期 |
| 口径表条数 | `README.md` 与 `docs/README.md` 写「冻结 12 条」 | `11-caliber-v1.md` 实际是 **3 个核心指标（第 2 节）+ 8 条其余口径（第 3 节）= 11 条** | 既有文档的「12 条」是笔误。已实现的 5 个指标不受影响（接手数/一次通过率/平均验收轮次在第 2 节，返工率与 N 次内通过率在第 3 节）。后续（2026-12-20，`2c733be`）已把其余口径全部实现，见 `docs/README.md` 的对照表 |

---

## 6. 复核命令

```sh
# 候选池元数据（stars / 活跃度 / 许可证 / 是否归档）
for r in usekaneo/kaneo opf/openproject makeplane/plane easysoft/zentaopms redmine/redmine \
         kanboard/kanboard wekan/wekan Leantime/leantime; do
  gh api "repos/$r" --jq '[.full_name,.stargazers_count,.pushed_at,(.license.spdx_id//"NOASSERTION"),(.archived|tostring)]|@tsv'
done

# fork 实测：parent / 自研提交数
gh api "repos/<owner>/kaneo" --jq '{fork:.fork,parent:.parent.full_name,license:.license.spdx_id}'
gh api "repos/<owner>/kaneo/compare/usekaneo:main...<owner>:main" --jq '{ahead:.ahead_by,behind:.behind_by}'
gh api "repos/<owner>/mantis" --jq '.parent.full_name'   # → google/mantis

# 许可证正文（API 判 NOASSERTION 时）
gh api repos/<r>/license --jq '.content' | tr -d '\n' | base64 -D | head -22

# 判据 D2 的两处源码证据
gh api "repos/usekaneo/kaneo/contents/apps/docs/core/plugins/reference.mdx" --jq '.content' \
  | base64 -D | grep -n "cannot change or block"
gh api "repos/usekaneo/kaneo/contents/apps/api/src/plugin-host/context/storage.ts" --jq '.content' \
  | base64 -D | grep -n "MAX_KEY_LENGTH"

# 禅道付费门控点（12-17 快照的复核点，今天仍成立）
gh api "repos/easysoft/zentaopms/contents/module/common/model.php" --jq '.content' \
  | base64 -D | grep -n "edition == 'open'"      # → 376

# 本仓库实际依赖与版本
.venv/bin/python -c "import importlib.metadata as m; print(m.version('lark-oapi'))"
grep -rn "import" src/pmtool/state_machines.py | head
```

**事实分级**（沿用 `02-opensource.md` 的口径）：
- **API 可复现**：stars、pushed_at、license.spdx_id、fork/parent、compare ahead/behind、archived。
- **许可证正文**：NocoDB（Sustainable Use License 1.0，2026-01-29 起）、
  Directus（MSCL-1.0-GPL）、禅道（ZPL-1.2 或 AGPL-3.0 双许可）、Redmine（GPL-2.0）。
- **源码正文**：Kaneo 事件不可阻断、插件存储是 KV、禅道付费门控。
- **估算非事实**：各产品二开工作量、部署资源占用、复用省下的具体人天。
- **未验证**：禅道开源版 vs 专业版完整功能差异表、Plane 自托管版是否有功能/人数限制、
  MantisBT 许可证状态。

---

## 7. 如果将来要改这条策略

推翻「自建」需要满足的**充分条件**（今天均不满足）：

1. 出现一个**原生带「验收轮次 + 问题级责任归属」模型**的开源产品，且许可证允许我们的用法；
2. 它的扩展点**能阻止非法状态转移**、能存关系型数据做窗口聚合；
3. 二开量**小于**剩余自研量（当前口径表还冻结了 7 个指标没实现，L1 还远没封顶）；
4. 它的许可证允许我们要走的商业路径（AGPL 对外提供 SaaS 是硬门槛）。

**只要第 1 条不成立，改策略就没意义。** 在此之前，本文结论不变：
**L1 自研，L2 全量用开源，L3 借鉴范式，L4 本期自研。**

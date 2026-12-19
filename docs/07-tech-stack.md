# 技术方案与技术选型（v2.2）

> 依据用户要求：**必须充分调研 GitHub 开源项目，尽可能最大化借助开源之力做深度定制或复用**。
> 本文件所有仓库数字均为 2026-12-17 GitHub API 实测值（`gh api repos/<full_name>`），
> 许可证取自 API 的 `license.spdx_id`。复现命令见第 8 节。

---

## 0. 结论：复用分四层，不是「自建 vs 二开」二选一

上一版结论只回答了「哪个开源 PM 产品能整体替代」，答案是没有，所以推荐自建。
这个判断没有错，但**它把「借助开源」这件事问窄了**。真正的问题是：每一层能复用什么。

| 层 | 能复用什么 | 自研量 |
|---|---|---|
| **L1 数据底座 / 业务模型** | 没有可用的。验收轮次、责任归属、指标口径是本场景特有 | 全部自研 |
| **L2 基础设施** | 几乎全部复用：框架、ORM、迁移、鉴权、表格、拖拽、状态机库、飞书 SDK、权限引擎 | 只写胶水 |
| **L3 业务外壳（UI/交互）** | 可复用组件与范式（看板/表格/仪表盘/表单），**不可复用整套产品** | 自研页面，复用内部实现 |
| **L4 指标层** | 可复用 BI 展示层，但本期不需要（量级小，SQL 视图够） | 自研 SQL 视图 |

**一句话**：**在 L1 自研，在 L2 全量用开源，在 L3 借鉴范式，L4 本期自研**。
真正省人天的不是「找个产品改」，而是**不在 L2 造轮子**。

---

## 1. L1：为什么业务模型不能复用别人的

我把 Kaneo 的 plugin SDK 读完了（`packages/plugin-sdk`、`apps/api/src/plugin-host`），
它的扩展点比我上一版判断的强得多，但**强在集成，弱在正是本场景最核心的地方**：

| Kaneo 能力 | 实测事实 | 对我们是阻塞吗 |
|---|---|---|
| plugin SDK | `defineServer()` 提供 routes / webhooks / guards / events / storage / settings / **scheduled jobs** / logger | 强烈可用 |
| 事件模型 | 官方文档：**「Events report changes that already happened and cannot change or block them」** | **无法拦截非法状态转移** |
| 插件存储 | `storage(workspaceId)` 是**按 workspace 隔离的 JSON KV 存储**（`plugin-host/context/storage.ts`） | 装不下关系型指标视图 |
| workflow_rule 表 | 只有 `integrationType / eventType / columnId`，**是外部集成钩子，不是状态机规则** | 与我们的状态机语义不同 |
| 已有模型 | `task / column / comment / taskRelation / customField / timeEntry / activity / 多 webhook 投递审计` | 注意：概念是「任务/看板列」，不是「验收轮次」 |

**结论**：
- Kaneo 的 **plugin host 架构**（server routes + events + scheduled jobs + web 视图 + 权限 guard）
  是**成熟可抄的架构范本**，但它要求插件存储走 KV，跑不了关系型聚合。
- 我们的三个核心需求，**状态机强校验（不可逆、只能经命令）、问题级责任归属、
  关系型指标视图**，恰好都是 Kaneo 插件模型做不到的。
  **如果硬塞进插件，等于在 KV 里重造一套关系模型，比自建更贵。**

**所以 L1 自研不变**，但「自建」的含义要说清：**不是从零写，是 L2 全量用开源**。

---

## 2. L2：基础设施选型（全部实测，含许可证与活跃度）

### 2.1 后端

| 组件 | 选型 | Stars | 最近 push | 许可证 | 为什么是它 |
|---|---|---|---|---|---|
| Web 框架 | `fastapi/fastapi` | 105,493 | 2026-12-17 | MIT | OpenAPI 自动生成、依赖注入适合做命令接口；Pydantic 校验 |
| 数据校验 | `pydantic/pydantic` | 29,959 | 2026-12-17 | MIT | FastAPI 原生，状态机守卫的输入校验放这里 |
| ORM | `sqlalchemy/alembic` | 4,511 | 2026-12-15 | MIT | 迁移可审查；配合只读视图算指标 |
| HTTP 客户端 | `encode/httpx` | 16,029 | 2026-11-26 | BSD-3-Clause | 飞书 API 异步调用 |
| 测试 | `pytest-dev/pytest` | 14,902 | 2026-12-17 | MIT | 状态机/权限/口径对账的测试底座 |
| 状态机 | `fgmacedo/python-statemachine` | 1,348 | 2026-10-23 | MIT | `StateChart` 声明式 + `before_*` 守卫（非法转移被拒的落点）。**不用 `pytransitions`**：它 stars 更高（6,612）但 **2025-09 后 15 个月未更新**，核心逻辑不押在停更库上（详见 `08-review-v2.md` M1） |
| 鉴权/登录 | `fastapi-users/fastapi-users` | 6,266 | 2026-11-18 | MIT | 会话/JWT 管理。**飞书 OAuth 走官方 SDK 的 `authen.v1`，不引入 `httpx-oauth`**（V2 验证，见 `09`） |
| 权限引擎 | `apache/casbin` | 20,559 | 2026-12-15 | Apache-2.0 | RBAC + 数据范围（谁能看谁的业绩）用策略表达；**注意**：单机小团队也可先用表驱动的简单矩阵，casbin 是可选升级 |
| 审计版本 | `sqlalchemy-continuum` | 645 | 2026-12-07 | BSD-3-Clause | 可选：整行版本化。**本期不用**（业务要求的是「业绩字段写入后不可改 + 纠错留痕」，自写 supersede 更贴需求，且 continuum 的整行快照会与「不可变」语义打架） |

> 注意：**fastapi-admin / amis 那条线没有选**：`fastapi-admin/fastapi-admin` 3,827★ 但
> **2025-04-05 后未更新**；`amisadmin/fastapi-amis-admin` 1,571★、Apache-2.0、push 2025-12-15，
> 活跃度偏低且引入 baidu/amis 的低代码运行时，与我们「字段与口径受控」的原则冲突。

### 2.2 前端

| 组件 | 选型 | Stars | 最近 push | 许可证 | 为什么是它 |
|---|---|---|---|---|---|
| 框架 | `vuejs/core` | 55,213 | 2026-12-17 | MIT | 团队熟悉度优先；与 Naive UI 同生态 |
| 构建 | `vitejs/vite` | 84,525 | 2026-12-17 | MIT | — |
| 状态 | `vuejs/pinia` | 14,785 | 2026-12-16 | MIT | — |
| UI 库 | `tusen-ai/naive-ui` | 18,644 | 2026-11-14 | MIT | 表格/表单/弹窗组件齐全，TS 友好 |
| 表格 | `x-extends/vxe-table` | 8,632 | 2026-12-17 | MIT | **表格是本系统的组件底座**（列配置/虚拟滚动/可编辑行比手写省很多），用在项目列表、验收轮次、快速跟进的表格视图。**快速跟进页默认是看板**（2026-12-20 定）。**锁 4.24.16**（npm 无 4.24.17），且必须显式装 `@vxe-ui/core`（它未声明依赖）。**不要同时 app.use `vxe-pc-ui`**（页面死循环，见 `10-v1-ui-spike.md`） |
| 拖拽 | `Alfred-Skyblue/vue-draggable-plus` | 4,011 | 2026-03-13 | MIT | 看板拖拽改状态（Vue 3 原生，包 SortableJS） |
| 拖拽底层 | `SortableJS/Sortable` | 31,202 | 2026-03-24 | MIT | 上面的底层依赖 |

**拖拽选型的修正说明**：`dnd-kit` 是 React 生态的，我们前端是 Vue 3，**不选它**。
Vue 侧已实测：`vue-draggable-plus`（4,011★，MIT，2026-03-13）+ `SortableJS/Sortable`
（31,202★，MIT，2026-03-24）。注意一个信号：两者最近 push 都在 2026-03，**半年无更新但未归档**，
属低频维护；许可证干净、底层 SortableJS 极其稳定，接受。

**表格选型**：`vxe-table`（带 UI，8,632★）vs `TanStack/table`（headless，28,732★）→ 选 **vxe-table**，
因为列表/表格是主界面，带列配置与虚拟滚动能直接省前端工作量。

### 2.3 飞书 SDK（关键：别自己写 HTTP）

| 组件 | 选型 | Stars | 最近 push | 许可证 | 结论 |
|---|---|---|---|---|---|
| Python SDK | `larksuite/oapi-sdk-python` | 580 | 2026-12-14 | MIT | **采用**。官方维护、含消息/多维表格/通讯录全部 API |
| Go SDK | `larksuite/oapi-sdk-go` | 628 | 2026-12-14 | MIT | 本期不用（选了 Python） |
| Node SDK | `larksuite/oapi-sdk-nodejs` | 81 | **2023-05-20** | MIT | **已归档 3 年没动**（`archived=true`），**不要选它**，这是本次调研的净收益之一 |

**含义**：如果当初选 Node 技术栈，飞书官方 SDK 是停更的；选 Python 有在维护的官方 SDK。
这是我们选 Python 栈的一个**实测支撑**，不是拍脑袋。

| 定时任务 | `agronholm/apscheduler` | 7,771 | 2026-11-21 | MIT | 每日批量同步（T9）与逾期扫描；Kaneo 的 plugin-jobs 是绑定其上下文的内部实现，当范本不直接引 |

### 2.4 明确不引入的 L2 组件

| 组件 | 为什么不 |
|---|---|
| `apache/superset`（75,996★）、`metabase` | BI 展示层。本期数据量与指标数（3 个）不值得引入一套 BI。留着做二期 |
| `cube-js/cube`（21,441★） | 指标语义层，同样过度。口径用 SQL 视图 + 版本号即可 |
| `apache/devlake`（3,226★，Apache-2.0，活跃） | 研发效能数据平台，但它是**从 GitHub/Jira/GitLab 抽数**的插件体系，不接自建业务表；场景不匹配 |
| `n8n`（214,432★） | 自动化编排。通知是我们的业务事件驱动，引入 n8n 多一个运行时与运维面 |
| `sqlalchemy-continuum` | 见 2.1 说明，整行版本化与「不可变字段」语义冲突 |

---

## 3. L3：可复用的业务外壳（借鉴范式，不复用整产品）

上一版只看了「产品能不能整体替代」。这轮补充**「哪些内部实现值得照抄」**：

| 来源 | 可借鉴的实现 | 许可证 | 我们怎么用 |
|---|---|---|---|
| `usekaneo/kaneo` | `plugin-host`（server routes / events / scheduled jobs / guards / storage） | MIT | **直接抄架构**：scheduled jobs 正好是我们「每日批量同步」的载体；guards 的分层可对应我们的权限矩阵 |
| `usekaneo/kaneo` | `admin/webhooks` 的投递审计（签名密钥轮换、重试、投递记录） | MIT | 照抄到 `notification_outbox` 的设计（幂等键 + attempts + 重试） |
| `usekaneo/kaneo` | `activity` 表（操作流水） | MIT | 对应我们的 `progress_entry` / `audit_log` |
| `usekaneo/kaneo` | `custom-field` / `task-relation` / `comment` / `time-entry` 的数据形状 | MIT | 参考字段设计，代码不直接搬（它用 Drizzle+PG，我们用 SQLAlchemy+PG） |
| `usekaneo/kaneo` | 已有 Discord / Slack / Telegram / Gitea / GitLab 集成的 plugin 写法 | MIT | 写飞书通知插件时的**结构范本**（事件订阅 + 客户端 + 配置） |
| `fastapi-users` | 会话/JWT | MIT | 直接用（登录入口是飞书 OAuth） |
| `larksuite/oapi-sdk-python` | `authen.v1` 登录四步 + 消息 + 多维表格 | MIT | 直接用 |
| `vxe-table` | 表格视图、列配置、可编辑行 | MIT | 直接用 |

**Kaneo 的 fork 状态**（上一轮已核实，本轮复核）：kaneo fork ahead 0 / behind 1，
**无自研提交**：所以「我们的 fork」里没有资产，只能从上游拿。

---

## 4. 最终技术栈（决策表）

```
前端   Vue 3 + TypeScript + Vite + Naive UI + vxe-table + vue-draggable-plus + Pinia
       （naive-ui 必须按需 import；vxe-table 需额外装 @vxe-ui/core；不用 vxe-pc-ui）
后端   Python 3.12 + FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Alembic
       + httpx + larksuite/oapi-sdk-python（官方飞书 SDK）
状态   python-statemachine v3.2.2（声明转移表 + before_* 守卫）
权限   fastapi-users（会话/JWT）+ 飞书 OAuth（官方 SDK authen.v1）+ 自建角色矩阵
       casbin 暂不引（见 `08` V3）
定时   apscheduler（每日批量同步与逾期扫描）
数据   PostgreSQL 16（单机 Docker Compose）
测试   pytest（状态机 / 权限 / 口径对账）
部署   Docker Compose 单机，镜像指定 tag 便于回滚

**版本锁（实测 tag / npm registry）**：fastapi 0.168.1 / vue 3.5.47 / naive-ui 2.45.3 /
vxe-table **4.24.16**（GitHub 有 4.24.17 tag 但 npm 未发）/ @vxe-ui/core 4.5.18 /
vue-draggable-plus 0.6.1 / python-statemachine v3.2.2 / larksuite/oapi-sdk-python v1.9.0。

> 注意：**锁版本必须以 npm registry 为准，GitHub tag ≠ 已发布版本**（V1 实测踩过）。

**登录方式**：**飞书 OAuth 优先**（2026-12-20 定，扫码为主路径），
账号密码作为备用（登录页折叠入口）。详见 `01-solution-v2.md` §2.9。
```

**没有引入**：Redis（本期无队列需求，outbox 用 PG 表即可）、Celery（定时任务用 apscheduler）、
任意 BI、任意低代码平台。

---

## 5. 「最大化借助开源」具体省下了什么

| 不用开源就要写的 | 复用后 | 大约省 |
|---|---|---|
| 飞书 API 的鉴权/Token 缓存/重试/各端点封装 | `larksuite/oapi-sdk-python` | 1–2 人天 |
| 登录（会话/JWT） | `fastapi-users` | 0.5–1 人天 |
| 飞书登录四步 | `larksuite/oapi-sdk-python` 的 `authen.v1` | 0.25 人天（不自写 provider） |
| 表格列配置、虚拟滚动、可编辑行 | `vxe-table` | 1–2 人天 |
| 看板拖拽 | `vue-draggable-plus` + `SortableJS` | 0.5 人天 |
| 状态机转移表与校验骨架 | `python-statemachine` | 0.5 人天 |
| webhook 投递审计/重试的**设计** | 照抄 Kaneo `admin/webhooks` | 设计时间 |
| 定时任务调度 | `apscheduler`（Kaneo `plugin-jobs` 的租约 renewal 当思路） | 0.5 人天 |

**合计约省 4–6 人天**，主要来自飞书 SDK 与表格/拖拽组件。
但**核心的业务模型（验收轮次、责任归属、指标口径）一字不能省**，那是这个系统的全部价值。

---

## 6. 待验证项（我不确定的，标出来不装懂）

1. ~~Vue 3 拖拽库的活跃度~~ → **已验证**（见 2.2）：`vue-draggable-plus` 4,011★ MIT，
   `SortableJS/Sortable` 31,202★ MIT，两者 2026-03 后未更新（低频维护，未归档，接受）。
2. ~~Kaneo plugin-jobs 能否直接抽出复用~~ → **已定论：不抽出，只当范本**。它是绑定
   Kaneo plugin host 上下文的内部实现，抽出成本高于收益 → 改用 `apscheduler`（7,771★，MIT，
   2026-11-21 活跃），并参考 Kaneo 的租约 renewal 思路写每日批量的幂等。
3. **casbin 是否必要**：小团队（5–15 人单组）下，一张角色×动作矩阵表可能比引入 casbin 更省。
   建议先不引，等 Q1 人数确认后再定。
4. **改哪些选型会破坏「口径受控」**：若强上 amis/低代码后台，字段与口径自由度会失控。
   这是我明确不建议的路径。

---

## 7. 与 v2.1 方案的差异

| 项 | v2.1 | v2.2（本文件） |
|---|---|---|
| 开源定位 | 「自建不二开」一句话 | 分 L1–L4 四层，明确每层复用什么 |
| 飞书接入 | 「调飞书 API」 | 用 `larksuite/oapi-sdk-python`（官方、活跃）；**Node SDK 已归档，别选** |
| 状态机 | 自写 | `python-statemachine` 声明转移表 + 守卫 |
| 登录 | 未指定 | 飞书 OAuth + 白名单建号制（官方 SDK `authen.v1`，不需通讯录权限，见 `09`） |
| 表格/看板 | Naive UI 自带 | + `vxe-table`（主界面是表格）+ `vue-draggable-plus` |
| 定时任务 | 未定 | `apscheduler`（Kaneo plugin-jobs 当范本） |
| 架构范本 | 无 | Kaneo `plugin-host` / `admin/webhooks` / `plugin-jobs` 三处可抄 |
| 明确不引入 | 未写 | Superset / Metabase / Cube / DevLake / n8n / FastAPI-admin / amis |

---

## 8. 复现命令（全部实测数据可复核）

```sh
# 逐个核实候选（stars / 活跃度 / 许可证）
for r in larksuite/oapi-sdk-python larksuite/oapi-sdk-nodejs fgmacedo/python-statemachine \
  TanStack/table clauderic/dnd-kit apache/casbin fastapi-users/fastapi-users \
  sqlalchemy-continuum/sqlalchemy-continuum apache/superset cube-js/cube \
  tusen-ai/naive-ui vbenjs/vue-vben-admin soybeanjs/soybean-admin \
  pure-admin/vue-pure-admin vuejs/pinia x-extends/vxe-table baidu/amis \
  fastapi-admin/fastapi-admin amisadmin/fastapi-amis-admin apache/devlake n8n-io/n8n; do
  gh api "repos/$r" --jq '[.full_name,.stargazers_count,.pushed_at,(.license.spdx_id//"NOASSERTION"),(.archived|tostring)]|@tsv'
done

# Kaneo 扩展点核查
gh api "repos/usekaneo/kaneo/git/trees/main?recursive=1" --jq '.tree[].path' | grep -E '^apps/api/src/(plugin-host|plugins)/'
gh api "repos/usekaneo/kaneo/contents/packages/plugin-sdk/README.md" --jq '.content' | base64 -D
gh api "repos/usekaneo/kaneo/contents/apps/api/src/plugin-host/context/storage.ts" --jq '.content' | base64 -D
gh api "repos/usekaneo/kaneo/contents/apps/api/src/database/schema.ts" --jq '.content' | base64 -D | grep -n 'pgTable'
```

**关键事实出处**：
- Kaneo 事件不能阻止状态转移 → `apps/docs/core/plugins/reference.mdx`（「Events report changes
  that already happened and cannot change or block them」）。
- Kaneo 插件存储是 JSON KV → `apps/api/src/plugin-host/context/storage.ts`（`pluginStorageTable`
  + `key/value` 语义，`MAX_KEY_LENGTH = 512`）。
- Node SDK 已归档 → `archived=true`, `pushed_at=2023-05-20`。
- `fastapi-admin` 停更 → `pushed_at=2025-04-05`。

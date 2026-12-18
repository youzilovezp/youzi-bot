# 项目管理 + 验收打回 + 快速跟进 + 研发过程度量

面向小团队的研发过程管理工具。**T0–T8 已全部实现并自测通过**，
可直接 `docker compose up -d` 起环境试运行（见 `13-trial-run-guide.md`）。

## 需求来源

用户原始需求（不要改动这个意图）：

1. 项目管理工具，管项目进展：项目是什么、需求文档在哪、测试出现什么问题、
   测试了几次、现在进度是什么、研发谁接手。
2. 看研发过程度量（原话「研发业绩」）。
3. 流程：研发自测完成 → 交产品验收/测试 → 发现问题打回；记录每次打回的问题、打回多少次。
4. 「缺陷管理」更名为「快速跟进」，管理日常发现的问题。
5. 结合飞书，**飞书只做通知给指定的同事**（不做数据底座、不做审批流）。
6. 开源优先：看 GitHub 高 star、活跃、完全免费的项目；优先看自有 fork
   有无可整合的。

## 文档导航

| 文件 | 内容 | 读者 |
|---|---|---|
| `01-solution-v2.md` | 方案 v2.1：七步答题、数据模型、指标口径、失败模式、上线回滚、需求台账镜像 | 全员 |
| `02-opensource.md` | 开源调研结论（含 fork 实测、事实更正、飞书能力实测） | 决策者 |
| `03-tasks.md` | 可执行任务清单：9 项核心 + T9 镜像模块，带验收标准与人天 | 实施者 |
| `04-review.md` | v1 复审结论（必须改 10 / 建议改 11 / 可保留 10） | 追溯用 |
| `05-open-questions.md` | 待确认问题清单（v2.1 已确认，含 Q18 镜像需求） | 用户 |
| `06-ui-reference.md` | UI 参考与信息架构（对齐飞书多维表格视图模型） | 设计与实施 |
| `07-tech-stack.md` | 技术方案与选型（四层复用、实测开源调研、技术栈决策） | 实施者 |
| `08-review-v2.md` | 需求+技术二次评审（4 条必须修、3 条待验证、开工 checklist） | 决策者 |
| `09-v2-feishu-oauth.md` | V2 验证报告：飞书 OAuth 登录可行，官方 SDK 自带、不需通讯录权限 | 实施者 |
| `10-v1-ui-spike.md` | V1 验证报告：UI 叠层兼容通过，但发现 3 个阻塞级坑 | 实施者 |
| `11-caliber-v1.md` | **指标口径表 v1**：三个核心指标 + 其余口径冻结 + 3 个项目手算对账 | 全员 |
| `12-deploy-backup.md` | 部署与备份恢复演练记录（compose 一键起、备份校验、恢复比对） | 运维/用户 |
| `13-trial-run-guide.md` | **试运行启动与录入说明**：建号、录入闭环、权限速查、自测命令 | 用户 |

## 实现状态（T0–T8 已完成）

| 任务 | 产出 | 验证 |
|---|---|---|
| T0 口径冻结 | `docs/11-caliber-v1.md` | 3 个项目手算对账 |
| T1 数据模型 | 18 张表 + 不可变触发器 + 三个状态机 | `tests/test_t1_model.py` |
| T2 审计与事件 | `follow_up_event` / `audit_log` / `superseded_by` | `tests/test_t2_audit.py` |
| T3 命令与登录 | 4 个命令 + 权限矩阵 + 飞书 OAuth(mock) + 前端骨架 | `tests/test_t3_*.py` |
| T4 飞书通知 | outbox 幂等/重试/限频/降级 + 可配路由 | `tests/test_t4_notify.py` |
| T5 看板 v1 | 三指标 + 个人事实清单（无比率）+ 保存视图 | `tests/test_t5_*.py` |
| T6 权限矩阵 | 6 动作×4 角色逐格越权被拒 | `tests/test_t6_*.py` |
| T7 部署备份 | `docker compose` + `scripts/backup.sh` / `restore.sh` | `docs/12-deploy-backup.md` |
| T8 自测交付 | `scripts/e2e_selftest.py` + 试运行说明 | 257 pytest + vite build + e2e |

**代码结构**：`src/pmtool/{models,db,state_machines,immutability}.py` +
`services/{commands,permissions,audit,metrics,notify,feishu_auth,outbox_worker}.py` +
`api/{app,routes,routes_dashboard}.py`；前端 `frontend/src/`；`alembic/` 迁移；`scripts/` 运维脚本。

**未做**：T0b 飞书自建应用提审（用户暂缓，凭据填 `.env` 即开箱可用）、
T9 需求台账镜像（低优先级）、T8 真实业务数据试运行（留给用户）。

## 当前结论（一页）

- **自建为主，不直接二开**：没有开源产品原生支持「验收打回轮次 + 责任归属 + 研发过程度量」。
- **fork 无可复用资产**：`<owner>/kaneo` ahead 0 / behind 1，无自研提交；
  `<owner>/mantis` 实为 google/mantis（非缺陷工具）。
- **指标分两层**：个人层只出可下钻事实清单（不出比率、不排名），团队层出比率与趋势。
- **飞书只做通知**：推荐自建应用发消息（@ 人也需要自建应用，自定义机器人拿不到 open_id）。
- **工作量**：MVP 约 16.5 人天（区间 16–18）+ 飞书审核等待 + 1 周试运行，日历 4–5 周。
  T9 需求台账镜像为低优先级（用户已确认），不进本期，后续另计。
- **二次评审已过**（`08-review-v2.md`）：状态机库换为 `python-statemachine`、
  补上登录方式缺口、人天重核，开工 checklist 已列。
- **V2 验证已完成**（`09-v2-feishu-oauth.md`）：飞书 OAuth 登录可行，
  官方 SDK 自带 `authen.v1`（不自写 provider）、**不需通讯录权限**，
  T0b 只需申请 `im:message:send_as_bot`；MVP 从 17 降到 16.5 人天。
- **V1 验证已完成**（`10-v1-ui-spike.md`）：表格+弹窗+拖拽叠层兼容通过，
  **但发现 3 个阻塞级坑**（npm 无 vxe-table 4.24.17 / 缺 `@vxe-ui/core` 依赖 /
  接入 `VxeTooltip` 会让页面死循环）。绕过方案：`show-overflow="title"`，
  不引入 `vxe-pc-ui`。
- **不做多维表格数据底座**（用户已确认）；多维表格仅作需求台账的**单向只读镜像**（低优先级），
  用于离职/弃用时数据不丢失。

## v2.1 用户决策（2026-12-17）

- 需求复述已获用户评审通过。
- Q11：暂不使用多维表格做数据底座，v0 试点路径关闭。
- 其余待确认项全部按默认假设接受。
- 新增需求：需求台账单向镜像到飞书多维表格（Q18），仅需求台账层、单向、每日批量。
  **优先级：低，不进本期 MVP，仅留方案记录。**
- UI 参考飞书多维表格看板：导航、列表/看板双视图、视图保存等交互向其对齐，
  详见 `06-ui-reference.md`（双视图与视图保存各加约 0.5 人天，已计入 T3/T5）。
- 技术选型（2026-12-17 调研）：分 L1–L4 四层复用；L1 业务模型自研，L2 全量用开源
  （FastAPI + SQLAlchemy + python-statemachine + fastapi-users + vxe-table +
  vue-draggable-plus + **larksuite/oapi-sdk-python** + apscheduler），
  L3 借鉴 Kaneo 后台架构，L4 本期自研。详见 `07-tech-stack.md`。

## 下一步

实现已完成（T0–T8）。剩下用户侧动作：

1. 按 `13-trial-run-guide.md` 起环境、白名单建号、走一遍录入闭环；
2. 用 2–3 个真实项目试运行，与手算对账；
3. 需要真实通知/登录时，按 `09-v2-feishu-oauth.md` 提审并填凭据。

T9 需求台账镜像为低优先级，不进本期，后续有资源再做。

## 原始调研材料

`/tmp/pm-research/`：`result-a.md`（32 个开源产品实测）、
`pm-quality-metrics-research.md`（数据模型草稿）、`doc-fetch/`（飞书官方文档抓取件 60+ 份）。
注：子代理 B（飞书调研）、C（三套方案对比）未产出，`result-b.md` / `result-c.md` 为 0 字节。

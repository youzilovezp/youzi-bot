# 指标口径表 v1 + 手算对账

> T0 产出。口径版本 `caliber_version = "v1"`。
> 本文件是 T5（看板）的验收基准：看板 SQL 的输出必须与这里的手算结果逐项一致。
> 依据：`01-solution-v2.md` 第 5 节（指标口径）、5.2（归属与防钻空子）、5.3（指标分层）。

---

## 1. 口径总则

1. **口径版本**：`v1`。任何公式变更必须升版本并记录原因；看板显示版本号与计算时间。
2. **两层分离**：个人层只出事实清单（可下钻），**不出比率、不排名**；比率只在团队层出。
3. **责任分类先行**：`responsibility ≠ 研发` 的问题不进研发打回统计，单列。
4. **归属看引入人**：`follow_up.origin_assignment_id` 记录的接手人承担该问题；
   转手后接手人**不背**前任的轮次。
5. **窗口两种**：
   - **项目队列**：按项目**首次提交日**分队列（一次通过率、N 次内通过率）。
   - **事件队列**：按事件发生时间入窗（接手数、被打回轮次、打回问题数、修复时长）。
   两者不可混用，看板必须标注用的是哪种。

---

## 2. 三个核心指标（T5 看板 v1 只做这三个）

| 指标 | 公式 | 窗口 | 分母/门槛 |
|---|---|---|---|
| **接手数** | `count(dev_assignment)` | 事件队列：`assigned_at` 落在期内 | 无 |
| **一次通过率** | `round_no=1 且 result=通过 的项目数 ÷ 有 round_no=1 的项目数` | 项目队列：首次提交日（`round_no=1` 的 `submitted_at`）落在期内 | 分母为 0 时不出值，显示「—」 |
| **平均验收轮次** | `avg(最终通过项目的 round_no)` | 已通过项目（`result=通过` 的轮次存在） | 只统计已通过项目；在验中的项目**排除** |

### 2.1 补充说明

- **接手数**按 `dev_assignment` 行计数，含转手产生的新记录（一个项目转手一次 = 2 条）。
- **一次通过率**的分子是「第一轮就通过」的项目数，不是「第一轮通过的轮次数」。
- **平均验收轮次**取项目**最终通过那轮的 `round_no`**；打回轮次不计入平均值的样本。
- **在验中的项目**（还没有任何 `result=通过` 的轮次）不进一次通过率分母、不进平均验收轮次。
- **「轮次」= 一次提交，不是一轮完整交付**。提交验收不设前置校验，见 §3.2。

---

## 3. 其余口径（不在 T5 v1 看板，但口径先冻结，T5 v2 直接用）

| 指标 | 公式 | 窗口 |
|---|---|---|
| 在手项目数 | `count(assignment where ended_at is null)` | 时点值（期末） |
| 被打回轮次 | `count(test_round where result=打回)` | 事件队列：`rejection.rejected_at` |
| 打回问题数 | `count(follow_up where rejection_id not null)`，按 `severity` 分列 | 事件队列：`rejection.rejected_at` |
| N 次内通过率 | `最终通过且 round_no ≤ N 的项目数 ÷ 期内已通过项目数` | 项目队列（首次提交日）。N 取 2 与 3 |
| 返工率 | `打回轮次 ÷ 验收总轮次`（轮次维度，**≠ 1 − 一次通过率**） | 事件队列 |
| 研发被打回次数 | `count(follow_up where responsibility=研发 且 origin_assignment_id 属于该研发)` | 事件队列 |
| 修复时长 | `median 与 P90(follow_up.resolved_at − follow_up.created_at)`，**按 severity 分列** | 期内关闭的问题 |
| 返工周期 | `median(下一轮 submitted_at − rejection.rejected_at)` | 研发侧返工耗时 |

### 3.1 两个「打回次数」必须分开

| 用户问法 | 口径 | 数据来源 |
|---|---|---|
| 这个项目被打回几轮 | 结果为打回的 `test_round` 数 | `test_round` + `rejection` |
| 这个问题被打回几次 | 该 `follow_up` 的「复验不通过」事件数 | `follow_up_event` 计数（派生，不落库） |
| 某研发被打回几次 | 责任=研发 且 引入人=该研发 的问题数 | `follow_up.responsibility` + `origin_assignment_id` |

`follow_up.reopen_count` **不落库**，只作为派生值出现在视图里。

### 3.2 小样本规则

个人期内项目数 `< 5` 时只给原始计数、不出比率。团队层不受此限。

### 3.3 提交验收不设前置校验（2026-12-24 确认）

**决定**：`POST /api/commands/submit-acceptance` 只判权限（`permissions.can_submit_acceptance`：
研发仅自己 assignment / 测试 / 产品 / 管理员）和「同一项目当前没有待验收轮次」，
**不校验**未关缺陷、未完成需求、里程碑。修完一个 bug、做完一个小需求都可以提交一轮。
唯一硬约束是「一轮未出结论不能再开新轮」（`commands.py` 409）。

**为什么不做校验**：轮次的定义就是「一次提交」，不是「一轮完整交付」。
加「需求全完成才能提交」这类门禁，会把小步提测挡在门外 ——
而小步提测本来就是这套工具要记的事实。

**对口径的影响（不是 bug，是定义的必然结果）**：

| 指标 | 频繁提交的后果 |
|---|---|
| 一次通过率 | 修一个 bug 提交一轮且第 1 轮就过 → 该项目算「一次通过」，偏高 |
| 平均验收轮次 | `round_no` 随提交次数递增，数出来是**提交次数**而不是返工轮数 |
| 返工率 | 提交次数越多分母越大，返回值被稀释偏低 |

项目阶段 `stage` 由轮次派生（见 `progress.py`），频繁提交会让它在
「验收中」与「验收通过」之间来回跳，同属定义使然。

**如果将来要「一轮完整交付」的指标**：启用一直预留的 `test_round.scope_id`
（交付批次 / 需求分批），见 `05-open-questions.md` Q8；不启用就不出这类数。

公式本身未改，`caliber_version` 仍为 `v1`；本节记的是提交入口的判定规则
与它的口径后果，不是新指标。

---

## 4. 手算对账（3 个示例项目）

**统计期**：2026-Q1（`2026-01-01` ~ `2026-03-31`）
**人员**：张敏（PM）、李四（研发）、张三（研发）、王五（研发）、王芳（验收人/qa）

### 4.1 项目 A「官网改版」— 一次通过

| 事实 | 值 |
|---|---|
| PM | 张敏 |
| assignment A1 | 李四（主责），assigned 2026-01-05，ended 2026-01-20 |
| test_round A-r1 | round_no=1，submitted 2026-01-08，assignment=A1，tester=王芳，result=通过 |

无 rejection，无 follow_up。

### 4.2 项目 B「订单系统重构」— 打回 1 次（研发责任）+ 中途转手

| 事实 | 值 |
|---|---|
| PM | 张敏 |
| assignment B1 | 张三（主责），assigned 2026-02-01，ended 2026-02-20 |
| assignment B2 | 李四（主责），assigned 2026-02-20，ended **null**（在办） |
| test_round B-r1 | round_no=1，submitted 2026-02-15，assignment=**B1**，result=打回 |
| rejection RB1 | rejected_at 2026-02-16，rejected_by 王芳，reason_category=功能缺陷 |
| follow_up FB1 | **rejection_id=RB1**，origin_assignment=**B1**，responsibility=**研发**，severity=P0，created 02-16，resolved 02-18，verified 02-19，已关闭 |
| follow_up FB2 | **rejection_id=RB1**，origin_assignment=**B1**，responsibility=**需求**，severity=P2，created 02-16，resolved 02-17，verified 02-18，已关闭 |
| test_round B-r2 | round_no=2，submitted 2026-02-25，assignment=**B2**，result=通过 |

### 4.3 项目 C「数据看板」— 打回 2 次，第 3 轮通过

| 事实 | 值 |
|---|---|
| PM | 张敏 |
| assignment C1 | 王五（主责），assigned 2026-03-01，ended **null**（在办） |
| test_round C-r1 | round_no=1，submitted 2026-03-02，assignment=C1，result=打回 |
| rejection RC1 | rejected_at 2026-03-03，reason_category=功能缺陷 |
| follow_up FC1 | **rejection_id=RC1**，origin=C1，responsibility=**研发**，severity=P1，created 03-03，resolved 03-06 |
| test_round C-r2 | round_no=2，submitted 2026-03-10，assignment=C1，result=打回 |
| rejection RC2 | rejected_at 2026-03-11，reason_category=环境问题 |
| follow_up FC2 | **rejection_id=RC2**，origin=C1，responsibility=**环境**，severity=P1，created 03-11，resolved 03-12 |
| test_round C-r3 | round_no=3，submitted 2026-03-20，assignment=C1，result=通过 |

### 4.4 手算结果（团队层，2026-Q1）

| 指标 | 手算过程 | 期望值 |
|---|---|---|
| 接手数 | A1 + B1 + B2 + C1 | **4** |
| ├ 按人 | 李四 2（A1、B2）／张三 1（B1）／王五 1（C1） | 2 / 1 / 1 |
| 在手项目数（期末） | B2、C1 的 `ended_at is null` | **2** |
| 被打回轮次 | B-r1、C-r1、C-r2 | **3** |
| 一次通过率 | round_no=1 通过：A=1；有 round_no=1 的项目：A、B、C=3 → 1÷3 | **33.3%** |
| 平均验收轮次 | 最终通过：A=1、B=2、C=3 → (1+2+3)÷3 | **2.0** |
| N 次内通过率 N=2 | 最终通过且 ≤2：A、B=2；已通过 3 → 2÷3 | **66.7%** |
| N 次内通过率 N=3 | A、B、C=3 ÷ 3 | **100%** |
| 返工率 | 打回 3 ÷ 总轮次 6（1+2+3） | **50%** |
| 研发被打回次数 | FB1(研发,B1→张三)=1；FC1(研发,C1→王五)=1；FB2 是需求、FC2 是环境 → 不计 | 张三 **1**／王五 **1**／李四 **0** |
| 打回问题数（分 severity） | P0: FB1=1；P1: FC1+FC2=2；P2: FB2=1 | P0 **1**／P1 **2**／P2 **1**，共 **4** |
| 修复时长（按 severity，median） | P0: FB1 2d；P1: FC1 3d、FC2 1d → median 2d；P2: FB2 1d | P0 **2d**／P1 **2d**／P2 **1d** |

### 4.5 个人层事实清单（以李四为例，演示「不出比率」）

李四在 2026-Q1 的**事实清单**：

| 接手记录 | 项目 | 轮次事实 | 打回归属 |
|---|---|---|---|
| A1 | 项目 A | 1 轮，第 1 轮通过 | 无 |
| B2 | 项目 B | 接手第 2 轮（前任张三第 1 轮被打回） | **不归李四**（origin=B1=张三） |

- **李四被打回次数 = 0**（FB1 的 origin 是 B1，顺着 B1 归张三）。
- **李四的一次通过率：不出**（没有 `round_no=1` 属于李四的项目；且个人样本 < 5）。
- 个人层**不出现任何比率、不出现同侪排名**。

> 这条正是方案 5.2「转手后接手人不再背前任轮次」的具象化：如果按「当轮 assignment」
> 归属，B 的打回会被错算到李四头上，且李四永远拿不到一次通过率（round_no=1 属于张三）。
> v1 口径用 `origin_assignment_id` 修正了这一点。

### 4.6 边界：在验中的项目怎么算

若某项目在期内提交过但**尚未有任何 `result=通过` 的轮次**：

| 指标 | 是否计入 |
|---|---|
| 一次通过率分母 | **计入**（只要有 `round_no=1`，即使还没通过） |
| 一次通过率分子 | 不计入（未通过） |
| 平均验收轮次 | **排除**（只统计已通过项目） |
| 被打回轮次 | 计入（`rejected_at` 落在期内就算） |

本期的 A/B/C 都已在期内通过，故上表不影响 4.4 的手算结果。
T1 的测试需另造一个在验中的项目覆盖这条边界。

---

## 5. 项目健康度口径（列表页 / 项目概览 / 看板概览）与版本记录

### 5.1 三个健康度信号（`project_health_caliber_version`）

| 信号 | 计算公式 | 维护入口（前端） |
|---|---|---|
| **高优先级问题没关** (`open_high_severity`) | 该项目下 `severity IN ('P0','P1')` 且 `status != '已关闭'` 且 `superseded_by IS NULL` 的 `follow_ups` 数 **＋** 该项目需求（`requirement_docs.project_id = 项目`）下 `severity IN ('P0','P1')` 且 `status != '已关闭'` 的 `defects` 数 | 工单：看板「＋ 添加卡片」或验收判打回（选 P0/P1 并挂项目）；缺陷：缺陷管理「登记缺陷」（选项目、需求、P0/P1）。关闭或作废后即时减 1 |
| **逾期里程碑** (`overdue_milestones`) | 该项目 `status != '已完成'` 且 `planned_at IS NOT NULL` 且 `planned_at < 今天` 的 `milestones` 数（含状态为「已延期」且计划日期已过者） | 项目详情 → 概览 → 里程碑（默认展开，日期选择器选计划日期；支持 开始 / 完成 / 延期 / 恢复） |
| **停留天数** (`stay_days`) | `now() - max(最近一次轮次 submitted_at, 最近一条进展 created_at, 项目 created_at)` 的整天数（向下取整）；`> 14` 天为停滞 | 写一条「进展流水」或提交一轮验收即刷新为 0 |

实现唯一入口：`src/pmtool/services/project_health.py`。列表接口（`project_list.py`）
与概览接口（`routes_ledger.py` 的 `health`）都调它，不再各写一份。

### 5.2 两个「状态」字段必须分清

- **看板状态 `board_status`**：存库的人工四档表态（`暂无状态` / `正常进度` / `存在风险` / `偏离进度`），
  默认「暂无状态」。由负责人本人、空间创建者或管理员在项目概览、看板概览、空间页就地修改；不参与任何计算。
- **当前阶段 `stage`**：由验收轮次派生（无轮次 → `研发中`；有待验收 → `验收中`；最近一轮打回 → `返工中`；
  最近一轮通过且有已完成里程碑 → `已验收`，否则 `验收通过`）。不能手工改。

项目列表现在同时列出「看板状态」与「当前阶段」两列，空间页也分别标注展示。

### 5.3 项目负责人规则

- 数据库字段仍是 `projects.pm_id`（不迁字段名），界面统一叫「负责人」，不再叫「PM」。
- 候选不限角色（研发 / 验收人 / PM / 管理员均可），但必须是在职启用用户。
- **不选时默认创建人自己**（不再只对 `role='pm'` 兜底）；修改负责人接口传空也回落为当前操作人自己，不留空负责人。
- 负责人对自己负责的项目有台账维护权（里程碑、进展流水、需求文档、阻塞项、里程碑状态流转），按 `pm_id == actor.id` 判定，不要求本人角色是 `pm`。
- 存量 `pm_id IS NULL` 的项目由迁移 `a7b8c9d0e1f2` 回填（优先建项目审计创建人，其次空间创建者，再次管理员）。

### 5.4 版本记录

团队层指标 `caliber_version` 仍为 `v1`（公式未动，历史快照不受影响）；
项目健康度有独立的 `project_health_caliber_version`（接口字段 `health_caliber_version` / `health.caliber_version`）。

| 版本 | 日期 | 范围 | 变更与原因 |
|---|---|---|---|
| v1 | 2026-12-17 | 团队层指标 + 项目健康度 | 初版：三个核心指标 + 其余口径 + 手算对账；健康度仅算 `follow_ups` |
| `project_health_v2` | 2026-12-23 | 仅项目健康度 | 「高优先级问题没关」并入缺陷管理里的未关 P0/P1 缺陷（原口径漏掉 `defects` 表，导致建了缺陷项目风险数仍为 0）；列表与概览合并为同一份实现；负责人改为默认创建人、不限角色。团队层指标仍为 v1 |

**变更规则**：改口径必须升版本，并在本表记录原因；看板显示 `caliber_version` 与计算时间；历史快照按旧版本保留。

---

## 6. 需求与卡片的一对一（2026-12-24）

### 6.1 模型口径（`requirement_card_caliber_version`）

用户口径：**「需求和卡片是一对一的关系，卡片不再是任务，卡片只是需求的另一种展示形式。」**

| 事项 | 口径 | 落点 |
|---|---|---|
| 一条需求有几张卡片 | **有且仅有一张活跃卡片**（纠错链上的旧行不算活跃） | 部分唯一索引 `uq_follow_ups_requirement_active`（`follow_ups.requirement_id` WHERE `superseded_by IS NULL`）。用部分索引而不是普通 UNIQUE：纠错写新行并把旧行标作废，新旧两行同属一条需求，普通 UNIQUE 会让纠错直接失败 |
| 需求有没有卡片 | 建需求时**自动生成**一张「待处理」的卡片；看板立刻能看到，不用再单独建一次 | `requirements.py::create_requirement` → `requirement_cards.py::ensure_card` → `follow_up_create.create_follow_up`（走正式命令，带短码、初始状态事件与审计） |
| 删需求会怎样 | **连带删它那张卡片**（外键 `ON DELETE CASCADE`）。卡片就是需求的两张皮，不留一条没有主人的卡片 | 迁移 `a4b5c6d7e8f9` 把 `fk_follow_ups_requirement` 从 `SET NULL` 改成 `CASCADE` |
| 存量数据 | 一条需求挂多张活跃卡片的：**保留最新一张，其余各自升格为独立需求**（补一条 `requirements` 行并改挂），不丢任何卡片历史 | 迁移 `a4b5c6d7e8f9`（先收敛数据再建唯一索引，顺序反了索引建在重复数据上会直接报错） |
| 没有卡片的历史需求 | **不自动补卡**（那会让存量用户的看板突然多出几十张卡片）。由需求 Tab 的「生成卡片」按钮补 | `POST /api/requirements/{id}/card` |
| 卡片状态 vs 需求状态 | 卡片走四档（待处理 / 处理中 / 待确认 / 已关闭）；**卡片关掉时它那条需求自动标「已完成」并记 `completed_at`**，被打回（回到处理中）时需求回到「进行中」并清空 `completed_at` | `commands.py::verify_follow_up` → `_sync_requirement_status` |
| 建卡片的权限 | 项目负责人 / 空间成员 / 被指派到该项目的研发 / 管理员 | `permissions.py::can_create_card`。不能用需求的 PM-only 口径：看板卡片一直是登录成员都能登记的（日常 / 线上 / 客户），沿用 PM-only 就把「＋ 添加卡片」堵死了 |

### 6.2 验收打回卡片是例外

验收打回生成的卡片**没有需求**：打回针对的是一轮验收，不是一条需求。它们继续在看板上流转，
但**不纳入任何按需求的统计**（度量页两个页签都算不到），页面在快速跟进页签写明了这个例外。

### 6.3 度量口径升级（统计对象从卡片改成需求）

| 口径 | 版本 | 变更与原因 |
|---|---|---|
| 需求统计 | `requirement_stats_v1` | 处理时长 = `completed_at − created_at`；提交复验次数 = 卡片「状态转移」事件里 `to == 待确认` 的次数；测试打回次数 = 「复验不通过」事件数；打回率 = 打回次数 ÷ 提交复验次数；打回问题数 = 被打回过的卡片数（跨纠错链去重）；均值 = 打回问题数 ÷ 需求总数 |
| 快速跟进时效统计 | `task_stats_v3` | 统计对象从卡片改成需求（原 `v2` 数的是卡片）：一条需求改标题、卡片跟着变，卡片计数会莫名其妙地跳。总数 / 已完成 / 到期 / 逾期 / 四类状态分布 / 各月量 / 成员统计 / 未接受挂起全部按需求算，耗时从**需求的创建时间**起算 |
| 需求完成时间 | `requirements.completed_at` | 新建即「已完成」时记；状态改成「已完成」时记；改回「进行中」清空；重复保存同一状态不重置（否则每保存一次处理时长就被洗短）。存量从 `audit_logs` 里最后一次 `entity='requirement' AND field='status' AND new_value='已完成'` 回填 |

### 6.4 卡片上的缺陷入口

卡片显示「缺陷 N」徽标（`defect_count` 来自它那条需求的缺陷数），点击跳到
`/defects?requirement=<需求 id>`，缺陷页自动按该需求筛选。没挂需求的卡片（验收打回生成的）
不显示徽标 —— 它没有需求可筛。

需求列表行上的「缺陷 N」是同一个入口。

---

## 7. T5 验收时怎么用这份文件

1. 用 4.1–4.3 的示例数据灌库（T1 的 seed）。
2. 调看板接口，逐项对比 4.4 的期望值（容差：百分数 ±0.1 个百分点，中位数精确）。
3. 检查 4.5：个人层接口**不返回**任何比率字段；返回打回次数时李四为 0。
4. 检查 4.6：另造在验中项目，验证它进一次通过率分母、不进平均轮次。

对不上任何一项 → T5 不通过。

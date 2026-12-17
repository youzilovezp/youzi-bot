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

## 5. 口径版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1 | 2026-12-17 | 初版：三个核心指标 + 其余口径 + 手算对账 |

**变更规则**：改口径必须升版本（v2、v3…），并在本表记录原因；
看板显示 `caliber_version` 与计算时间；历史快照按旧版本保留。

---

## 6. T5 验收时怎么用这份文件

1. 用 4.1–4.3 的示例数据灌库（T1 的 seed）。
2. 调看板接口，逐项对比 4.4 的期望值（容差：百分数 ±0.1 个百分点，中位数精确）。
3. 检查 4.5：个人层接口**不返回**任何比率字段；返回打回次数时李四为 0。
4. 检查 4.6：另造在验中项目，验证它进一次通过率分母、不进平均轮次。

对不上任何一项 → T5 不通过。

# 数据关系全景（2026-12-24）

> 这份文档回答一个问题：**这个系统里一条数据从哪来、跟谁连着、删了会怎样。**
>
> 事实来源是数据库本身（`pmtool_dev` 库的 `pg_constraint` / `pg_indexes` / `information_schema`），
> 不是模型代码 —— 模型代码写错了，库里的约束才是真的。
> 核对方式：`psql -h 127.0.0.1 -p 5433 -U postgres -d pmtool_dev` 后跑文末的核对 SQL。
>
> **26 张表**（不含 `alembic_version`）。本文档写的是**当前真实结构**，
> 不是 `docs/01-solution-v2.md` 里 2026-12-17 那版方案（那份说「13 张表 + 2 张可选」，
> 实际落地时多加了几张，也有几张方案里的表被合并了 —— 对不上的地方本文档说了算）。

---

## 0. 一张图看全貌

```
                        ┌──────────┐
                        │  spaces  │  空间（团队/业务线）
                        └────┬─────┘
                             │ 1:N
                    ┌────────┴─────────┐
                    │ space_members    │  N:M（空间 ↔ 人）
                    └────────┬─────────┘
                             │ 1:N
                    ┌────────┴─────────┐
              ┌─────│     projects    │─────┐
              │     └────────┬────────┘     │
              │ 1:N           │ 1:N        │ 1:1
      ┌───────┴────┐   ┌──────┴──────┐  ┌──┴──────────┐
      │ dev_assign │   │ requirements │  │   boards    │──1:1──┐
      │  接手记录   │   │    需求      │  │  项目看板    │       │
      └───────┬────┘   └──────┬──────┘  └─────────────┘  ┌────┴─────┐
              │ 1:N           │ 1:1                     │board_tables│
      ┌───────┴────┐   ┌──────┴──────┐                  │ 表格配置  │
      │test_rounds │   │requirement_ │                  └──────────┘
      │  验收轮次   │   │   docs      │
      └───────┬────┘   │ 需求文档     │
              │ 1:1    └──────┬──────┘
      ┌───────┴────┐          │ 1:N
      │ rejections │   ┌──────┴──────────┐
      │  打回结论   │   │requirement_doc_ │
      └───────┬────┘   │  versions      │
              │ 1:N     │  文档版本快照   │
      ┌───────┴─────┐  └─────────────────┘
      │ follow_ups  │◄──────────┐
      │   卡片/工单  │           │
      └───────┬─────┘     1:N（需求 → 卡片，严格一对一）
              │ 1:N
   ┌──────────┼──────────┐
   │          │          │
┌──┴───┐ ┌────┴────┐ ┌──┴──────────┐
│events│ │ comments │ │attachments  │
│事件流 │ │  评论    │ │  附件       │
└──────┘ └─────────┘ └─────────────┘

        ┌──────────────┐        ┌───────────────────┐
        │   defects    │        │ notification_outbox│
        │  缺陷（挂需求）│        │  通知（幂等键唯一） │
        └──────┬───────┘        └───────────────────┘
               │ 1:N（需求 → 缺陷）
```

**所有表都直接或间接挂在 `users` 上**：`users` 是唯一的「人」实体，
其他表用 `*_id` 外键指向它（`projects.pm_id`、`follow_ups.assignee_id`、
`dev_assignments.dev_id` …）。

---

## 1. 按业务域分组

### 1.1 组织与权限（5 张）

| 表 | 一行代表什么 | 关键字段 | 约束 |
|---|---|---|---|
| `users` | 一个账号 | `name`, `username`, `password_hash`, `feishu_open_id`, `role`, `is_admin`, `active` | `username` 唯一、`feishu_open_id` 唯一 |
| `spaces` | 一个空间 | `name` | `name` 唯一（`uq_space_name`） |
| `space_members` | 一个人在空间里 | `space_id`, `user_id`, `joined_at` | `(space_id, user_id)` 唯一（`uq_space_member`） |
| `user_sessions` | 一个登录会话 | `token`, `user_id`, `expires_at`, `revoked_at` | `token` 唯一；删用户级联删会话 |
| `saved_views` | 一份保存的视图 | `owner_id`, `name`, `scope`, `config`(JSONB), `shared` | `(owner_id, name)` 唯一（`uq_saved_view_owner_name`） |

**空间与人是 N:M**：一个空间有多人，一个人也在多个空间。
`space_members` 是中间表，`(space_id, user_id)` 唯一保证不重复加入。

**角色**：`role` 取 `dev` / `qa` / `product` / `admin`（2026-12-24 角色改造：
去掉 `pm`，`lead` 迁为 `admin`）；`is_admin` 是**独立于 role 的管理员标记**
（任何角色的人都可以被设为管理员，见 `users.is_admin`）。这两条别混：
权限判断同时看 `role` 和 `is_admin`。

**项目级角色**在 `project_members` 表里（见 1.2）：全局角色说「你是谁」，
项目级角色说「**在这个项目里**你是什么身份」——权限随项目走。
两者不冲突：项目成员身份决定「能不能进这个项目干活」，
全局角色决定「在这个项目里能干什么」。

### 1.2 项目台账（7 张）

| 表 | 一行代表什么 | 关键字段 | 约束 |
|---|---|---|---|
| `projects` | 一个项目 | `name`, `pm_id`, `space_id`, `board_status`, `start_date`, `end_date` | `pm_id → users`；`space_id → spaces ON DELETE SET NULL` |
| `dev_assignments` | 一次「谁接手」 | `project_id`, `dev_id`, `role`, `assigned_at`, `ended_at` | 删项目级联删 |
| `project_members` | 一个人在项目里是什么身份 | `project_id`, `user_id`, `role` | `(project_id, user_id)` 唯一（`uq_project_member`）；`role` 限 `dev/qa/product/admin`；删项目级联删 |
| `milestones` | 一个里程碑 | `project_id`, `name`, `planned_at`, `actual_at`, `status` | 删项目级联删 |
| `blockers` | 一个阻塞/风险 | `project_id`, `title`, `level`, `owner_id`, `raised_at`, `cleared_at` | 删项目级联删 |
| `progress_entries` | 一条进展流水 | `project_id`, `author_id`, `body`, `created_at` | 删项目级联删；只增不改 |
| `boards` | 项目的看板配置 | `project_id`, `table_id` | `project_id` 唯一（**项目 : 看板 = 1:1**）；`table_id` 唯一 |
| `board_tables` | 表格视图的列/排序配置 | `group_by`, `sort_by`, `fields`(JSONB), `compact` | `boards.table_id → board_tables ON DELETE CASCADE` |

**`board_status` 是项目唯一保留的状态**（四档：暂无状态 / 正常进度 / 存在风险 / 偏离进度），
由负责人手工维护、写审计。原来的「当前阶段」已删除 —— 它靠验收轮次派生，
轮次界面移除后永远停在「研发中」，是个不闭环的假字段。

**项目 : 看板 = 1:1**：`boards.project_id` 上的唯一约束保证一个项目只有一块看板。

### 1.3 需求与文档（3 张）

| 表 | 一行代表什么 | 关键字段 | 约束 |
|---|---|---|---|
| `requirement_docs` | 一份需求文档 | `project_id`, `title`, `url`, `version`, `owner_id`, `file_*` | 删项目级联删 |
| `requirements` | 一条需求 | `project_id`, `title`, `doc_id`, `status`, `created_by`, `completed_at` | `doc_id` 唯一（**需求 : 文档 = 1:1**）；`doc_id → requirement_docs ON DELETE CASCADE` |
| `requirement_doc_versions` | 文档的一个版本快照 | `doc_id`, `version`, `url`, `content`, `created_by` | 删文档级联删 |

**需求 : 需求文档 = 严格 1:1**（`uq_requirements_doc`）。
文档是需求的字段，不是独立的文档池。删文档连带删需求。

`requirements.status` 取 `进行中` / `已完成`；`completed_at` 是可空的
timezone-aware 时间戳 —— 卡片关掉时写上，打回时清空。

### 1.4 验收与打回（3 张）

| 表 | 一行代表什么 | 关键字段 | 约束 |
|---|---|---|---|
| `test_rounds` | 一轮验收 | `project_id`, `assignment_id`, `round_no`, `submitted_at`, `tester_id`, `result`, `doc_version` | `(project_id, round_no)` 唯一（`uq_test_round_project_round`）；删项目级联删 |
| `rejections` | 一轮的打回结论 | `test_round_id`, `rejected_at`, `rejected_by`, `reason_category`, `summary` | `test_round_id` 唯一（`uq_rejection_round`）—— **一轮一条结论** |
| `test_runs` | 一次测试执行 | `round_id`, `type`, `runner_id`, `at`, `result`, `evidence_url`, `external_ref` | `round_id` 必填 —— **测试执行必须挂到某个验收轮次** |

**`test_rounds.result`** 取 `待验收` / `通过` / `打回`。
`通过` 是终态（不可逆），重测必须开新轮（`round_no` 递增）。

**责任归属在问题级，不在轮次级**：一轮打回可以同时含研发问题与需求问题，
所以 `rejections` 表上没有 `responsibility` 字段 —— 它在 `follow_ups.responsibility` 上。

### 1.5 卡片（工单）与它的附属物（5 张）

| 表 | 一行代表什么 | 关键字段 | 约束 |
|---|---|---|---|
| `follow_ups` | 一张卡片 | `title`, `source`, `project_id`, `rejection_id`, `severity`, `priority`, `status`, `assignee_id`, `verifier_id`, `responsibility`, `origin_assignment_id`, `resolved_at`, `verified_at`, `due_at`, `code`, `requirement_id`, `superseded_by`, `supersedes_id` | `code` 唯一；见下面两个特殊约束 |
| `follow_up_events` | 卡片上的一次动作 | `follow_up_id`, `type`, `actor_id`, `at`, `payload`(JSONB) | 删卡片级联删；**只增不改** |
| `comments` | 一条评论 | `follow_up_id`, `author_id`, `body` | 删卡片级联删 |
| `attachments` | 一个附件 | `follow_up_id`, `name`, `url` | 删卡片级联删 |

**卡片状态机**：`待处理 → 处理中 → 待确认 → 已关闭`，
其中「待确认 → 处理中」是复验不通过的回退。所有转移走命令接口，服务端强校验。

**两个特殊约束**（本次需求与卡片一对一的核心）：

```sql
-- 同一个需求最多一张「活跃」卡片
CREATE UNIQUE INDEX uq_follow_ups_requirement_active
  ON follow_ups (requirement_id)
  WHERE superseded_by IS NULL AND requirement_id IS NOT NULL;

-- 需求 : 卡片 = 1:1 的另一头：删需求连带删卡片
FOREIGN KEY (requirement_id) REFERENCES requirements(id) ON DELETE CASCADE
```

**为什么索引是「部分」的**：纠错链上，新旧两行共享同一个 `requirement_id`
（`supersedes_id` 指向被纠错的那条）。如果索引不带条件，
纠错时插入新行会撞唯一约束。所以条件是 `superseded_by IS NULL` ——
只有「活跃的」那一张算数，被作废的旧行不算。

**`follow_ups.requirement_id` 可空**：验收打回生成的卡片是明确例外
（它没有需求，继续在看板上流转，但不计入任何按需求统计）。

**`superseded_by` / `supersedes_id` 是纠错链**：
lead 纠错不覆盖原记录，而是把原记录标作废（写 `superseded_by`）、
插入新记录（写 `supersedes_id`）。原记录保留，指标按口径版本重算。

### 1.6 缺陷与通知（2 张）

| 表 | 一行代表什么 | 关键字段 | 约束 |
|---|---|---|---|
| `defects` | 一个缺陷 | `requirement_id`, `title`, `detail`, `severity`, `status`, `assignee_id`, `created_by` | `requirement_id` **不可空**；删需求级联删 |
| `notification_outbox` | 一条待发通知 | `event_type`, `idempotency_key`, `payload`, `status`, `attempts`, `sent_at`, `feishu_message_id`, `last_error` | `idempotency_key` 唯一（`uq_outbox_idempotency`）—— **不丢不重** |

**缺陷必须挂需求**（`requirement_id` NOT NULL）。
「卡片 → 缺陷页按需求筛选」走的就是这条外键。

**通知幂等键** = 事件类型 + 实体 id + 序号。重试不会重复发。

### 1.7 审计（1 张）

| 表 | 一行代表什么 | 关键字段 | 约束 |
|---|---|---|---|
| `audit_logs` | 一次字段级改动 | `entity`, `entity_id`, `field`, `old_value`, `new_value`, `actor_id`, `at` | 无外键（`entity_id` 是多态引用）；**只增不改** |

`entity` 取 `project` / `follow_up` / `requirement` / `board_status` 等。
审计表**故意不加外键**：纠错链上的作废行也要留痕，
加外键会在删对象时把审计历史一起抹掉。

---

## 2. 删东西会怎样（级联规则速查）

| 你删了 | 会连带删掉 | 不会删掉 / 会报错 |
|---|---|---|
| 空间 | 成员关系；它下面的项目 `space_id` 置空（项目保留） | — |
| 项目 | 接手记录、里程碑、阻塞、进展流水、看板、表格配置、验收轮次、需求、需求文档 | 需求文档的**版本快照**跟着文档走 |
| 需求 | 它的卡片（`follow_ups`）、它挂的缺陷 | 需求文档（文档独立存在） |
| 需求文档 | 它的那条需求（1:1）、全部版本快照 | — |
| 验收轮次 | 打回结论、测试执行记录 | **会报错**：轮次有打回结论、结论有卡片时，删轮次被 `follow_ups.rejection_id` 外键拦住 |
| 卡片 | 它的事件流、评论、附件 | 缺陷（缺陷挂需求，不挂卡片） |
| 用户 | 他的会话、保存的视图 | 他负责的项目（`pm_id` 无级联）、他的卡片 |

**三个「看起来该级联但没级联」的地方**（有意为之，不是漏了）：

1. `follow_ups.rejection_id → rejections(id)` **没有 ON DELETE CASCADE**。
   工单是已经发生的事实，不该因为结论记录被删就消失。
   代价：**删验收轮次会被这个外键拦住**（`rejections.test_round_id` 有 CASCADE，
   但删轮次 → 删打回结论 → 卡片还指着它 → 报错）。
   实测（事务里验证）：
   ```
   ERROR: update or delete on table "rejections" violates foreign key constraint
          "follow_ups_rejection_id_fkey" on table "follow_ups"
   DETAIL: Key (id)=(t_rej) is still referenced from table "follow_ups".
   ```
   这是**安全的方向**：宁可不许删，也不静默把工单抽走。
2. `follow_ups.origin_assignment_id → dev_assignments(id)` **没有级联**。
   接手记录结束（`ended_at` 置值）不算删除，所以卡片还指着它。
3. `follow_ups.project_id → projects(id)` **没有级联**。
   删项目会先删轮次，轮次删不掉（有卡片）→ 整条删除被拦住。

**`ON DELETE SET NULL` 只有一处**：`projects.space_id`。
删空间不该连带删项目 —— 项目是更重要的实体，只是「没家了」。

---

## 3. 「不靠自觉、靠数据库保证」的六条铁律

这几条是**唯一索引 / 外键 / 触发器**层面的，不是应用层的检查。
应用层可以写错，数据库不会。

| # | 规则 | 机制 | 违反时 |
|---|---|---|---|
| 1 | 需求 : 卡片 = 1:1 | `uq_follow_ups_requirement_active`（部分唯一索引） | 插入第二张活跃卡 → `UniqueViolation` |
| 2 | 需求 : 需求文档 = 1:1 | `uq_requirements_doc` | 建第二条需求挂同一文档 → `UniqueViolation` |
| 3 | 一轮一条打回结论 | `uq_rejection_round` | 重复判打回 → `UniqueViolation` |
| 4 | 同一项目轮次号不重复 | `uq_test_round_project_round` | 重复轮次号 → `UniqueViolation` |
| 5 | 通知不重发 | `uq_outbox_idempotency` | 同一事件重入 → `UniqueViolation` |
| 6 | 项目 : 看板 = 1:1 | `uq_boards_project` | 同一项目建第二块看板 → `UniqueViolation` |
| 7 | 业绩字段不可直接改 | 数据库触发器 | 直接 UPDATE → 抛异常 |
| 8 | 纠错链不能分叉 | 数据库触发器 | 一个旧行插两个新行 → 抛异常 |

第 7、8 条的实现是**触发器**，不在 `pg_constraint` 里，所以上面几条 SQL 查不到。
库里实际有三个触发器：

| 触发器 | 表 | 拦什么 |
|---|---|---|
| `trg_rejections_immutable` | `rejections` | 改 `rejected_at` |
| `trg_follow_ups_immutable` | `follow_ups` | 改 `resolved_at` / `verified_at` |
| `trg_follow_ups_no_fork` | `follow_ups` | 纠错链分叉（旧行插出两个新行） |

它们共用两个函数：`pmtool_block_immutable_timestamp()`、`pmtool_block_chain_fork()`。

---

## 4. 关系的「多对一」归属（审计时容易搞错的地方）

| 表 | 它在回答谁的问题 | 通过哪一列 |
|---|---|---|
| `rejections` | 这一轮为什么打回 | `test_round_id` |
| `follow_ups` | 这些问题谁要修 | `rejection_id`（打回生成）/ `requirement_id`（需求生成） |
| `follow_ups.responsibility` | 这一条算谁头上 | 枚举：`研发` / `需求` / `环境` / `第三方` |
| `follow_ups.origin_assignment_id` | 引入人是谁 | 指向 `dev_assignments` —— **转手后接手人不背前任的轮次** |
| `dev_reject_counts` 指标 | 按人分列打回次数 | `responsibility='研发'` **且** 经 `origin_assignment_id` 找研发 |

**为什么打回卡片默认归给「本轮被验收的那个研发」**：
打回的意思是「这版你没做好，改了再交」—— 那个研发正是要动手的人。
不指定就存空，于是这张卡谁都动不了（权限是「只有负责人能开始处理」），
验收人打完回单子就躺在那儿没人能推进。

---

## 5. 怎么自己核对这份文档

```bash
# 外键与级联规则
PGPASSWORD=postgres psql -h 127.0.0.1 -p 5433 -U postgres -d pmtool_dev -t -A -F'|' -c "
SELECT c.relname, a.attname, pg_get_constraintdef(d.oid)
FROM pg_constraint d
JOIN pg_class c ON c.oid = d.conrelid
JOIN pg_attribute a ON a.attrelid = d.conrelid AND a.attnum = ANY(d.conkey)
WHERE d.contype = 'f' AND c.relnamespace='public'::regnamespace
ORDER BY c.relname, a.attname;"

# 唯一约束（含部分唯一索引）
PGPASSWORD=postgres psql -h 127.0.0.1 -p 5433 -U postgres -d pmtool_dev -t -A -F'|' -c "
SELECT tablename, indexname, indexdef FROM pg_indexes
WHERE schemaname='public' AND indexdef LIKE '%UNIQUE%' ORDER BY tablename;"

# 全部表与列
PGPASSWORD=postgres psql -h 127.0.0.1 -p 5433 -U postgres -d pmtool_dev -t -A -F'|' -c "
SELECT table_name, string_agg(column_name, ', ' ORDER BY ordinal_position)
FROM information_schema.columns WHERE table_schema='public'
GROUP BY table_name ORDER BY table_name;"

# 触发器（第 6 条铁律）
PGPASSWORD=postgres psql -h 127.0.0.1 -p 5433 -U postgres -d pmtool_dev -t -A -F'|' -c "
SELECT c.relname, t.tgname, pg_get_triggerdef(t.oid)
FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
WHERE NOT t.tgisinternal AND c.relnamespace='public'::regnamespace;"
```

---

## 6. 已知的数据模型缺口

写清楚，免得审计时当成「漏做」：

| 缺口 | 现状 | 影响 | 决定 |
|---|---|---|---|
| `comments` / `attachments` 表存在但**代码零引用** | 表建了、约束齐了，服务层没有读写它们的代码 | 快速跟进没有评论和附件功能 | **不做**。见下方说明 |
| `metric_snapshot` 表**不存在** | 团队指标每次实时算 | 没有历史趋势 | 不做。`docs/03-tasks.md` 把它列在「明确不含项」 |
| `feishu_sync_state` 表**不存在** | T9 需求台账飞书镜像未开工 | 需求台账没法单向镜像到飞书多维表格 | 待排期。见下方说明 |
| `test_runs` 有表有接口，但**前端无入口** | `POST /api/test-runs` 可用 | 「测试了几次」的执行口径只能看 API，看不到界面 | **不做这个字段的统计**（2026-12-24 决定）。见下方说明 |
| `follow_ups.requirement_id` 可空 | 验收打回卡是例外 | 已在页面与文档写明例外规则 | 保留。这是刻意的例外 |
| 缺陷没有评论/附件/通知/撤销 | 核心功能有，协作功能没有 | 缺陷页比快速跟进功能少 | 不做 |

### 6.1 为什么 `test_runs` 不做登记入口（2026-12-24 决定）

原始需求 1 里「**测试了几次**」有两个口径：

| 口径 | 是什么 | 现状 |
|---|---|---|
| **验收轮次** | 需求交了几版、每版被判什么 | ✅ 有界面（项目概览的「提交验收」+ 验收页） |
| **测试执行次数** | 每次跑了什么测试（自测 / 验收 / 自动化） | ❌ 只剩 API |

**决定：不做测试执行登记这个字段。**

理由：

1. **验收轮次已经回答了原始需求**。用户问「这个需求测了几次」，看到的是「第 2 轮通过」——
   这是业务意义上的「测了几次」。`test_runs` 是更细的一层（一次执行记录，
   可以挂 Undine run id 或 GitHub issue），那是测试团队的工作流，
   小团队日常用不上。
2. **有登记入口就有维护成本**。每次跑一次测试都要手填一条记录，
   不填就会让「测试了几次」与真实执行对不上 —— 反而制造了新的不可信数字。
   宁可这个数字不存在，也不要一个需要人天天维护的数字。
3. **轮次口径与执行口径混用会失真**。`docs/11-caliber-v1.md` 里的指标全部按轮次算，
   突然多一个按执行次数算的口径，同一个「测了几次」有两个答案。

**保留不删**：`test_runs` 表与接口留着（历史数据在，删了会毁数据），
但**不再往前端加入口**，页面上的「测试了几次」一律指验收轮次。

### 6.2 为什么 `comments` / `attachments` 不做

- **不是原始需求**。用户的 6 条原始需求里没有一条提「评论」或「附件」。
  它来自 `docs/01-solution-v2.md` §2.4 —— 那是 2026-12-17 方案作者在列
  快速跟进字段时补的（§3.6 自己也写着「v1 功能模块提到但表清单漏了」）。
- **表建了但没人用**。`4e0edb5`（T1 数据模型）一次建了 16 张表，
  `comments` / `attachments` 就在里面，但**服务层从来没写过它们** ——
  建表时按方案抄了一遍，然后就没人管了。
- **要做就是完整的协作层**，不是加两个输入框：谁能评论（现在权限矩阵里没有这一格）、
  @谁（`mentions[]` 字段设计过但没实现）、附件存哪（本地文件系统还是对象存储）、
  附件有没有大小与类型限制、评论能不能删、删了留不留审计。
  这是一个功能，不是一个字段。

**决定：不做。** 表留着（删表要迁移，收益为零），但服务层与前端都不接。

### 6.3 T9 飞书多维表格镜像：方向与现状

**方向：you.zi → 飞书多维表格，单向。**

```
you.zi 的需求台账  ────upsert────▶  飞书多维表格
                                   （你自己看 / 管文档）
      ▲                                  │
      └──────────  不回流  ──────────────┘
```

- **不是**从多维表格同步回 you.zi。你已经明确「飞书不做数据底座」
  （`docs/03-tasks.md` 的「明确不含项」里，~~飞书多维表格 v0 试点~~ 被划掉了）。
- 背景是「离职 / 弃用时数据不丢失」：你在飞书多维表格里有一份自己看得懂、
  能直接管文档的副本，但**你.zi 才是唯一真相源**。
- 同步内容（方案里定的）：需求标题 / 文档链接 / 版本 / 所属项目 /
  主责研发 / 当前阶段 / 创建人 / 创建时间。
- **明确不做**：双向同步；打回 / bug 明细的镜像。
- 机制：新建或更新需求后，**次日批量任务** upsert 到多维表格；
  按 `last_hash` 判断变更，没变不重复写；多维表格不可用时主流程不受影响，
  记失败并重试。
- 需要 `bitable:app` 权限 + 目标多维表格的编辑权限。

**现状：未开工。** `feishu_sync_state` 表不存在，
`bitable:app` 权限也没申请（当前只批了 `im:message:send_as_bot`）。

**前置条件**（要做的话）：
1. 在飞书后台申请 `bitable:app` 权限并提审；
2. 确定目标多维表格（app_token / table_id）；
3. 决定「当前阶段」怎么映射 —— 现在项目的「阶段」字段已删除，
   得想清楚镜像过去对应哪个字段（看板状态？里程碑？）。

---

## 7. 关联文档

- `docs/01-solution-v2.md` §3：2026-12-17 的方案版数据模型（**与本文档有出入，以本文档为准**）
- `docs/11-caliber-v1.md`：指标口径（哪些列进统计、哪些不进）
- `docs/14-ui-review.md`：界面复查与遗留清单
- `alembic/versions/`：迁移链，每条约束变更都在那里有出处

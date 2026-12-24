<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-header-dark.svg">
    <img src="docs/assets/readme-header-light.svg" alt="you.zi — 把研发过程度量说清楚" width="720">
  </picture>
</p>

<p align="center">
  <b>把小团队的研发过程记清楚。</b><br>
  <sub>项目进展 · 验收打回 · 快速跟进 · 过程度量 &nbsp;|&nbsp; 只写事实，不给人打分排名</sub>
</p>

<p align="center">
  <a href="#快速开始"><img alt="快速开始" src="https://img.shields.io/badge/快速开始-docker%20compose%20up-3A78FF?style=for-the-badge&labelColor=0B0B0C"></a>
  <a href="docs/11-caliber-v1.md"><img alt="指标口径" src="https://img.shields.io/badge/指标口径-11%20条冻结-D43DD0?style=for-the-badge&labelColor=0B0B0C"></a>
  <a href="#技术栈"><img alt="技术栈" src="https://img.shields.io/badge/后端-FastAPI%20%2B%20Vue%203-0E9FD8?style=for-the-badge&labelColor=0B0B0C"></a>
  <a href="#验证"><img alt="测试" src="https://img.shields.io/badge/测试-592%20passed-7A4DFF?style=for-the-badge&labelColor=0B0B0C"></a>
  <a href="LICENSE"><img alt="许可" src="https://img.shields.io/badge/许可-Apache--2.0-FF8A2A?style=for-the-badge&labelColor=0B0B0C"></a>
</p>

<p align="center">
  <a href="#它解决什么问题">解决什么问题</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#界面">界面</a> ·
  <a href="#工作原理">工作原理</a> ·
  <a href="#度量口径">度量口径</a> ·
  <a href="#开发">开发</a> ·
  <a href="#验证">验证</a> ·
  <a href="#文档">文档</a>
</p>

---

## 它解决什么问题

研发过程里的事实散在群聊里：谁在接哪个项目、这一版验收为什么被打回、这个问题返工了几次、返工率是多少。
问一圈没人说得清，记下来又对不上账。

**you.zi 把这些事实落成可追溯、可纠错、可对账的记录。** 它管四件事：

| | 做什么 | 具体说 |
|---|---|---|
| 📁 **项目进展** | 项目是什么、卡在哪 | 阶段、里程碑、阻塞、健康度信号、需求文档（可上传文件或贴链接）与版本快照 |
| 🔍 **验收打回** | 这一版为什么被打回 | 每轮验收的结论、问题清单、问题级责任归属与严重度、**打回了几次** |
| 🛠️ **快速跟进** | 日常发现的问题怎么闭环 | 看板 / 表格双视图、拖拽改状态、搜索筛选排序、**拖错了能撤销** |
| 📊 **任务统计**（度量） | 手上有多少活、哪些要到期、谁压了多少 | 任务总数 / 已完成 / 未来 1 天内到期 / 已逾期；完成情况、近 N 日累积完成趋势、各列表未完成、各成员统计。看着像看板的统计页，不是项目排名 |

### 三条不打折的原则

**① 它写的是事实，不是评价。**
个人层只出可下钻的事实清单，**不出比率、不排名**。比率只在团队层出，且口径冻结在
[`docs/11-caliber-v1.md`](docs/11-caliber-v1.md)，每条指标都写清了分子分母与统计窗口。

**② 改记录走链，不覆盖。**
管理员修改责任归属、严重度、修复时间、验收通过时间、打回时间时**理由必填**：
原记录保留并标作废，新记录通过 `superseded_by` / `supersedes_id` 形成纠错链。
谁在什么时候改了什么，永远查得到。入口在**工单详情弹窗**底部的「修改记录 / 修改打回时间」（仅管理员可见；独立的「改记录」页已删）。

**③ 派生值不落库。**
「这个问题被打回几次」不是存的，是实时数 `follow_up_event` 里的「复验不通过」事件。
所以不存在计数器与事件流对不上的情况。

> **状态：团队内部试运行。** 飞书自建应用已开通、机器人能力已生效、消息权限已批，
> **真实私聊已验证发出**（2026-12-19）。其余已知缺口见
> [docs/README.md](docs/README.md) 的「已知限制」—— 那份文档对每一项都标了
> 「已实现 / 部分实现 / 缺口」，不把设计过的东西写成实现了。

---

## 快速开始

三分钟起一套完整环境（PostgreSQL + 后端 + 前端）：

```bash
git clone ssh://git@youzi/youzilovezp/youzi-bot.git
cd youzi-bot
cp .env.example .env        # 端口/密码可改；飞书凭据留空也行（默认走 mock 登录）
docker compose up -d        # 起 PostgreSQL + 后端 + 前端
docker compose ps           # 三个容器都要 healthy
```

| 入口 | 地址 |
|---|---|
| 前端页面 | http://localhost:18080 |
| 后端直连（调试用） | http://localhost:18000 |
| 健康检查 | http://localhost:18080/api/health |

打开 http://localhost:18080 ，用 **`admin` / `admin`** 登录（角色 `lead`，迁移自动创建）。
**首次登录请立刻改掉。**

新库首次启动会自动写入一套**示例数据**（空间「示例空间」、项目「官网改版（示例）」、
看板四列卡片、两条带需求文档的需求、三条缺陷），打开就能看懂每个页面是干什么的；
已有业务数据时不会写，`PMTOOL_SEED_SAMPLE=0` 可关。

### 登录方式

**飞书 OAuth 是默认登录方式**，扫一次飞书即可；账号密码作为备用
（登录页点「改用账号密码登录」展开）。

飞书 OAuth 是**白名单制**：`users.feishu_open_id` 里没预录的 open_id 会被拒（403），**不自动建号**。
其余成员由管理员预先建号并录入 open_id，**没有注册入口**。

默认配置（`FEISHU_MOCK=1`）下飞书登录走本地 mock：不需要真凭据，点「用飞书登录」
就以 `admin` 的身份进（可加 `?as_user=<open_id 或用户名>` 指定别人）。
配了真实凭据但忘了把 `FEISHU_MOCK` 改成 `0`，登录页会明确提示
「飞书登录未就绪：服务端没配飞书应用凭据」并让你改用账号密码 —— 不会出现「点了没反应」。

### 想改成真实飞书登录

在 `.env` 里填上自建应用的凭据，并把 mock 关掉：

```bash
FEISHU_MOCK=0
FEISHU_APP_ID=cli_xxx
FEISHU_APP_SECRET=xxx
FEISHU_REDIRECT_URI=http://localhost:18080/api/auth/feishu/callback
```

> 重定向地址要先在飞书后台登记。没登记会跳回一个错误页，不是配置问题。
> 凭据只从环境变量读，**`.env` 不入库**。

---

## 界面

不想看文字的话，先看这段一分四十秒的主流程演示（真实界面录屏，中文讲解；换角色的登录过程已快进处理）：
[`docs/assets/demo-walkthrough.mp4`](docs/assets/demo-walkthrough.mp4)

四个角色串起一条闭环：产品 PM 张敏建项目、指派研发 → 研发李四提交验收 →
验收人王芳打回并生成工单 → 研发修复、提交复验 → 王芳复验、判第二轮通过 →
负责人李总看度量、在工单详情里改记录。

<p align="center">
  <img src="docs/assets/shots/projects.png" alt="项目列表：每个项目卡在哪、风险是什么" width="100%">
</p>

**项目列表** —— 一屏看清每个项目卡在哪：负责人（不选时默认创建人自己，不限角色）、看板状态（人工四档表态）、当前阶段（随验收轮次自动变化）分开显示。高优先级问题没关（该项目未关的 P0/P1 工单 + P0/P1 缺陷）、逾期里程碑、停留天数都是自动算的，维护入口在项目详情「概览」（里程碑面板默认展开，进展流水可直接写一条）。详见 `docs/11-caliber-v1.md` §5。

<p align="center">
  <img src="docs/assets/shots/acceptance.png" alt="验收轮次：待验收 / 全部轮次，判通过或判打回" width="100%">
</p>

**验收轮次** —— 研发交完一版就能提交验收，验收人判「通过」或「打回」。
判打回时要登记问题清单、每个问题的责任归属与严重度。
提交入口在项目详情的「概览」里：被指派的研发、该项目内的测试/产品/管理员点「提交验收」。
能不能点由**后端算**（每行带 `can_submit`）—— 前端不自己判，两边规则不一样就会给一个
点了必定 403 的按钮。

<p align="center">
  <img src="docs/assets/shots/follow-ups.png" alt="快速跟进工单：看板视图，拖动卡片改状态" width="100%">
</p>

**快速跟进工单** —— 看板是主视图（拖动卡片改状态），表格是看明细、对账的辅助视图。
卡片上直接出主操作，不藏在下拉菜单里。**拖错了能撤销**，理由必填、留审计。

**新手引导** —— 第一次登录后自动弹出，5 步带新同事认一遍主要入口（导航、当前页面、用法说明）。
看完或跳过一次就不再自动弹；在「设置」里可以随时关掉或重新播放（不区分管理员与普通成员，每人自己控制）。

**看板** —— 卡片的唯一入口，分两个页签：
看板（四列拖拽改状态）、表格（分组、字段设置、导出 CSV）。（原「概览」「统计」页签已移除，项目信息与健康度在项目详情页看。）
卡片上直接出主操作，不藏在下拉菜单里。**拖错了能撤销**（卡片与表格行都有撤销按钮），
理由必填、留审计。筛选条（空间 / 项目 / 负责人 + 关键词搜索）两个视图共用，
视图、项目范围、筛选和「我的工作」都写在 URL 里，可分享、可后退；
拖不动的状态转移不会发给服务端，直接说清为什么。

> 老的「快速跟进工单」页（`/follow-ups`）已并进这里：那条 URL 会带参跳到 `/board`，
> 书签与旧链接不用改。

<p align="center">
  <img src="docs/assets/shots/metrics.png" alt="度量：团队层指标卡片，每条都说清是什么和往哪个方向好" width="100%">
</p>

**度量** —— 分三个页签：
- **需求**（默认）：需求从建到完用了多久、测试打回了几次、打回几个问题（处理时长 / 打回次数 / 打回率 / 打回问题数与均值）。
- **快速跟进**：团队手上还剩多少活 —— 需求总数、已完成、未来 1 天内到期、已逾期，
  配上完成情况、近 N 日累积完成趋势、各列表未完成、各成员需求统计，
  以及「研发响应与完成时效」（未接受 / 平均接受耗时 / 平均完成耗时 / 未接受挂起时长）。
- **团队**（pm / qa / lead 可见）：口径表 v1 冻结的 11 条团队层指标 ——
  接手数、一次通过率、平均验收轮次、返工率、N 次内通过率、在手项目数、
  被打回轮次、打回问题数、研发被打回次数、修复时长（median / P90）、返工周期。
  页面显示口径版本与计算时间，统计区间可选（默认本季度）。

**到期/逾期只数定了截止日期的那些**，没定日期的条数在页面上单独写出来 ——
不然「已逾期 0」会被读成一切正常。验收打回生成的卡片没有需求（打回针对的是一轮验收），
它们在看板上继续流转，但不计入任何按需求的数字，页面上写明了这个例外。

**需求与需求文档（1:1）** —— 层级是 空间 → 项目 → 需求，需求自带它唯一的一份需求文档（`requirements.doc_id` 唯一约束）；需求下挂缺陷，需求同时**自带它那唯一的一张卡片**（`follow_ups.requirement_id` 部分唯一索引 `uq_follow_ups_requirement_active` 保证一条需求最多一张活跃卡片）。建需求时卡片自动生成，看板上立刻能看到；卡片就是需求在看板上的那张脸，不再是另一个任务。项目详情只有「概览 / 需求」两个 Tab，需求文档在「需求」Tab 里直接填写链接或上传文件，也能在需求行点「版本」看版本历史与对比，不再单独建一个文档池去关联。

**验收与打回** —— 研发在项目概览点「提交验收」，验收人在侧栏「验收」页看到待验收轮次，
点「判打回」（填摘要、原因分类，以及 n 条问题，每条带严重度、责任归属、负责人）
或点「判通过」。每条打回的问题自动生成一张待处理卡片，责任默认归给本轮被验收的研发
（不然那张卡谁都动不了）。研发看不到「验收」入口 ——
后端只放测试、产品与管理员判结论（项目级角色优先：在这个项目里被标成测试的人也能判）。
**一轮一条结论**、**通过是终态**（要重测就开新一轮），
都由数据库唯一约束与状态机兜底，不靠界面自觉。

**缺陷**（独立页面 `/defects`）—— 缺陷挂在需求下，需求属于项目、项目属于空间：
每条缺陷挂在一条需求下，项目与需求一对多、需求与缺陷一对多（需求与需求文档一对一）。
项目与看板一对一（`GET /api/projects/{id}/board`，项目详情「打开看板」直接打开这个项目的看板）。
缺陷只保留核心字段：所属需求 / 标题 / 详情 / 严重度 / 状态 / 负责人 / 创建时间；
它和看板卡片在存储与流转上是两套数据，缺陷不参与卡片的流转；
但在项目健康度的「高优先级问题没关」里，两者的未关闭 P0/P1 会合并计数（口径版本 `project_health_v2`）。

**卡片上的缺陷入口** —— 看板卡片带一个「缺陷 N」徽标（N 是它那条需求的缺陷数），
点它跳到缺陷页并自动按该需求筛选。需求列表行上的「缺陷 N」是同一个入口。
验收打回生成的卡片没有需求，不显示这个徽标。

---

## 工作原理

### 一条闭环

```
研发自测完成 → 项目详情「概览」点「提交验收」 → 验收人判通过 / 判打回
                              ↓
                        判打回（带问题清单、问题级责任归属与严重度）
                              ↓
                        快速跟进工单 → 开始处理 → 提交复验 → 通过 / 不通过
                                                                        ↓
                                                            不通过 → 下一轮验收（round_no + 1）
```

### 界面怎么组织的

```
主导航（两组）
├── 业务
│   ├── 看板          干活的唯一入口：看板 / 表格 双视图（原「统计」「概览」页签已移除）；筛选条按空间 / 项目 / 负责人过滤
│   ├── 项目          项目列表、新建项目、进项目详情（验收轮次在项目详情的 Tab 里）
│   └── 缺陷          按 空间 → 项目 → 需求 筛选；登记 / 编辑缺陷（挂需求，需求 1:N 缺陷）
└── 管理
    ├── 度量          看板式任务统计（总数/已完成/到期/逾期 + 趋势 + 各成员）；全员可见
    ├── 通知          我个人收到的通知记录（指派时私聊本人，只看收件人是我的）
    ├── 人员          仅管理员：建号/改角色/停用启用/重置密码/绑定飞书
    ├── 空间管理      仅管理员：空间、成员与看板归属
    └── 设置          账号与使用偏好：登录状态 + 新手引导开关（所有角色都能用）

项目详情页（3 个 Tab，默认落在「概览」）
├── 概览          阶段、健康度信号、谁在负责；里程碑与阻塞项默认收起（度量口径的输入，需要时展开）
├── 需求文档      传文件 或 贴链接 两种登记方式 + 版本快照（在线预览 / 版本 diff）
└── 验收轮次      轮次 + 结论 + 判通过/判打回

（看板顶部不再放范围下拉与面包屑；验收轮次进项目详情的「验收轮次」Tab，纠错在工单详情弹窗里）
```

> 项目详情页不再挂「看板」Tab：看板是体系里**唯一**的活儿入口（侧栏「看板」 +
> 页面里按项目筛选范围），项目详情只放项目自己的资料与度量，两处不再各长一块看板。
> 侧栏「项目」进项目列表与新建项目；「验收」是独立页面（2026-12-24 恢复），
> 「改记录」纠错在工单详情弹窗里。
> 登录后的默认首页是 `/board`。

> **角色矩阵（2026-12-24 改造后）**：只有研发 `dev` / 测试 `qa` / 产品 `product` /
> 管理员 `admin` 四个角色，没有「PM」了。
>   研发 —— 看板、项目、缺陷、设置、通知
>   测试 —— 项目、缺陷、验收、设置、通知
>   产品 —— 项目、缺陷、验收、设置、通知、空间、度量
>   管理员 —— 全部
> 「我的工作」恒为 0 也显示（入口本身表达「当前没有待处理内容」）。
> 测试与产品没有看板菜单，工单复验（待确认 → 已关闭）在**验收页的「待复验工单」**里做。
> 建项目与指派研发只有管理员能做；产品对空间只读可见（能看列表与成员，改不动）。
> 项目级角色存在 `project_members` 表里 —— 权限随项目走：
> 管理员在**项目概览 → 项目成员**里把某人的项目内身份改成测试/研发，
> 他在**这个项目**里的权限就跟着变（改全局角色会连其他项目一起改）。
> 项目级角色**覆盖**全局角色，不是取并集 —— 全局角色永远赢的话这个设置就等于没用。

> 「人员」「空间管理」只有管理员看得到（`users.is_admin` 或 `role=admin`），接口后端再判一次；
> 「修改记录」纠错按钮也只在管理员打开工单弹窗时出现（理由必填、原记录保留）。
> 管理员标记**只**解锁「人员」「空间」与纠错，**不解锁**流程能力（判结论、团队指标）——
> 那些是角色的权限。后端只看 role，前端就不能多给入口：给一个必然 403 的入口
> 比不给更让人困惑。
> 度量页（`/api/metrics/tasks`）与「通知」页所有角色都能看 —— 通知页只显示**收件人是你自己**的
> 指派记录（`/api/notification/outbox?mine=1`）；`GET /api/metrics/team` 只有产品与管理员能看，
> 其他人返回 `403`。

### 几个刻意的设计

**「测试了几次」只按验收轮次算。**
`test_round` 是验收轮次（一次提交-判定的循环）—— 需求交了几版、每版判了什么，
这就是业务意义上的「测了几次」，验收页每行直接显示。
`test_run`（一次具体的测试执行，可挂 Undine run id / GitHub issue）**没有登记入口**：
它是测试团队的工作流，小团队日常用不上；有入口就得天天维护，
维护不动就会造出一个新的不可信数字。表与接口留着（历史数据在），不再往前端加。
详见 [`docs/16-data-relations.md`](docs/16-data-relations.md) §6.1。

**「打回率」和「一次通过率」不能互相推算。**
前者按轮次算，后者按项目算。团队里同时看这两个数时经常觉得「对不上」——
其实口径本就不同，度量页上每个指标都写了这一点。

**状态流转走状态机，不手写判断表。**
三个状态机（项目阶段 / 轮次结论 / 工单状态）都在 `src/pmtool/state_machines.py`，
非法转移在服务层就被拦住，不会发给后端。

**鉴权只有一条路。**
只有服务端签发的会话凭证（Bearer 或 Cookie）算数。
曾经存在的 `X-User-Id` 旁路已彻底删除，并有测试锁死
（[`tests/test_t17_no_x_user_id_bypass.py`](tests/test_t17_no_x_user_id_bypass.py)）。

### 飞书只做通知

飞书**只做通知**，不做数据底座、不做审批流。

- 通知 outbox 提供幂等、重试、限频与降级
- **只在「指派」时发**，收件人就是被指派的那个人（自己派给自己不发）：
  指派项目负责人（`dev.assigned`）、指派工单负责人（`follow_up.assigned`）
- 提交验收 / 打回 / 通过 / 超时 / 关闭 / 阻塞这些流程事件**一条都不发** ——
  要看进展就去通知页的发送记录或工单处理记录，不靠私聊刷
- 另有 **1 种系统告警**（投递失败通知管理员）
- 没有订阅矩阵：曾经的「人 × 事件类型 × 三态」整块删掉了（订阅表、接口、页面一起）
- 通知正文是**人话**（`services/notification_text.py` 渲染），不是原始 JSON：
  标题是中文事件名，正文带项目名、工单标题、问题条数与负责人姓名
- 没配飞书凭据时走 mock 后端，通知只落库不真发，**不会静默失败**

---

## 度量口径

口径表是**铁律**：[`docs/11-caliber-v1.md`](docs/11-caliber-v1.md) 里的手算对账是看板的验收基准，
两者必须逐项一致。口径变更必须升版本并记录原因。

### 页面与接口的关系（2026-12）

度量页（`/metrics`）现在展示的是**看板式任务统计**（`GET /api/metrics/tasks`，全员可见）：
数快速跟进工单的总数 / 已完成 / 未来 1 天内到期 / 已逾期、完成情况、近 N 日累积完成趋势、
各列表未完成、各成员任务统计。到期与逾期数的是工单的 `due_at`（负责人、pm/qa/lead 可在
工单详情里设），没定日期的条数单独列出。

v1 口径的团队层指标仍在后端（`GET /api/metrics/team`，`dev` 仍 `403`），
但**页面上不再有那 11 张卡** —— 这是缺口，不算「已实现」。
个人事实清单独立页 `/personal/:userId` 仍在，入口改成度量页「各成员任务统计」点成员名字。

口径表本身没变，下面是仍在生效的 v1 定义。

| 指标 | 公式 | 窗口 |
|---|---|---|
| 接手次数 | `count(dev_assignment)` | 事件队列（`assigned_at`） |
| 一次就验收通过 | `round_no=1 且通过的项目数 ÷ 有 round_no=1 的项目数` | 项目队列（首次提交日） |
| 平均验收几轮 | `avg(最终通过那轮的 round_no)`，只统计已通过项目 | 项目队列 |
| 返工率 | `打回轮次 ÷ 验收总轮次`（**轮次维度**，≠ 1 − 一次通过率） | 轮次队列 |
| 几次内验收通过 | `最终通过且 round_no ≤ N 的项目数 ÷ 期内已通过项目数`（N=2、N=3） | 项目队列 |
| 还在做的项目 | 期末仍在手的接手记录数 | 时点值（期末） |
| 被打回的轮次 | `count(rejection)` | 事件队列（`rejected_at`） |
| 打回的问题数 | `count(follow_up where rejection_id not null)`，按严重度分列 | 事件队列（`rejected_at`） |
| 研发被打回次数 | `count(follow_up where responsibility=研发)`，按 `origin_assignment_id` 归人 | 事件队列（`rejected_at`） |
| 修复时长 | `median / P90(resolved_at − created_at)`，按严重度分列 | 期内关闭（`resolved_at`） |
| 返工要等多久 | `median(下一轮 submitted_at − rejected_at)` | 事件队列（`rejected_at`） |

### 个人层

**只出事实清单，不出比率、不排名。** 归属看 `origin_assignment_id`：
转手后接手人**不背**前任的轮次 —— 上一任被打回的那一轮不记在接手人头上。
清单只有独立页 `/personal/:userId` 一处（度量页不再有「个人层」Tab）：
在度量页的「各成员任务统计」里点成员名字进去，看接手记录与归属打回明细。

> **小样本规则**：个人期内项目数 `< 5` 时只给原始计数，不出比率。团队层不受此限。
>
> 上表的指标名是白话版，对应口径表里的正式名：接手数、一次通过率、平均验收轮次、
> N 次内通过率、在手项目数、被打回轮次、打回问题数、研发被打回次数、修复时长、返工周期。

---

## 开发

### 本地跑（不用 Docker）

```bash
# 1. Python 环境
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"        # 或 uv pip install -e ".[dev]"

# 2. 前端依赖（需要 Node ^20.19 || >=22.12，见 frontend/.nvmrc）
cd frontend && npm install && cd ..

# 3. 数据库：按你自己的 PostgreSQL 改端口/密码
cp .env.example .env
#    编辑 .env 里的 PMTOOL_DB_PORT / PMTOOL_DB_PASSWORD 等
createdb -h 127.0.0.1 -p 5433 pmtool_dev    # 端口按你的 PG 改
.venv/bin/python -m alembic upgrade head

# 4. 起后端（默认监听 8000；换端口用 PORT=18000）
.venv/bin/python -m pmtool

# 5. 起前端
cd frontend && npm run dev                    # :5173
```

**数据库连不上时**：连接串按 `DATABASE_URL` > `PMTOOL_DB_*` 分量 > 默认值的顺序解析，
默认指向 `127.0.0.1:5433`（**5433 不是通用约定**，是本机基建的映射端口）。
换端口改 `.env` 里的 `PMTOOL_DB_PORT`，或直接设 `DATABASE_URL` 覆盖整条：

```bash
export PMTOOL_DB_PORT=5432
export DATABASE_URL="postgresql+psycopg://postgres:postgres@127.0.0.1:5432/pmtool_dev"
```

前端 dev server 会把 `/api` 代理到 `http://127.0.0.1:18000`（后端不在 18000 时用
`VITE_API_TARGET` 覆盖）。

### 代码结构

```
src/pmtool/
  models.py            领域模型（项目/轮次/工单/事件/审计…）
  models_ext.py        扩展模型（会话、保存视图）
  db.py                引擎与会话工厂
  dsn.py               连接串解析（DATABASE_URL > PMTOOL_DB_* > 默认值）
  config.py            .env 加载（所有启动路径统一读这里）
  state_machines.py    三个状态机
  immutability.py      不可变时间戳触发器
  services/            业务逻辑（命令、权限、审计、指标、通知、纠错、密码…）
  api/                 HTTP 层（app + 8 个 router 文件）
frontend/src/
  views/               页面（看板/项目/验收/度量/通知/人员/改记录/设置）
  views/tabs/          项目详情的 3 个 Tab（概览 / 需求文档）
  components/          弹窗与复用组件
  api/index.js         API 客户端（只认会话凭证）
alembic/versions/      迁移
scripts/               种子、回归、运维脚本
tests/                 pytest
docs/                  文档
```

### 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.13 · FastAPI · SQLAlchemy 2 · Alembic · Pydantic v2 |
| 前端 | Vue 3 · Vite · naive-ui · vxe-table · Pinia |
| 数据库 | PostgreSQL 18 |
| 状态机 | `python-statemachine`（项目阶段 / 轮次结论 / 工单状态） |
| 通知 | `lark-oapi` + APScheduler outbox |
| 鉴权 | 服务端签发的会话（PBKDF2-HMAC-SHA256 密码哈希 + 会话 Cookie/Bearer） |

### 改了之后怎么验

| 要验证什么 | 命令 |
|---|---|
| 后端单测 | 见下 |
| 前端构建 | `cd frontend && npm run build` |
| 单个 UI 脚本 | `python3 scripts/ui_stageN_*.py`（**跑之前必须重建库**） |
| 全量 UI 回归 | `bash scripts/ui_full_reset.sh && python3 scripts/ui_full_regression.py` |
| 隔离验证（不抢标准端口） | `bash scripts/ui_verify_isolated.sh [脚本名]` |

---

## 验证

README 上每个数字都有能跑的证据。

```bash
# 后端单测（529 条）
PMTOOL_TEST_DSN="postgresql+psycopg://postgres:postgres@127.0.0.1:5433/pmtool_test_$$" \
  .venv/bin/python -m pytest tests -q

# UI 回归需要真实浏览器（playwright 装在 dev 依赖里，浏览器要单独下）
.venv/bin/python -m playwright install chromium

# 两套真实浏览器回归（Playwright + 真实 Chromium）
bash scripts/ui_full_reset.sh && python3 scripts/ui_full_regression.py   # 全功能
bash scripts/ui_reset.sh     && python3 scripts/ui_regression.py          # 基础链路

# 分阶段回归（每个阶段一个脚本，各自重建库）
python3 scripts/ui_stage1_users.py        # 人员管理
python3 scripts/ui_stage3_notify.py       # 指派通知与发送记录（全员可见）
python3 scripts/ui_stage4_correct.py      # 管理员改记录
python3 scripts/ui_stage5_metrics.py      # 返工率 + 几次内通过率
python3 scripts/ui_stage8b_undo.py        # 看板移动可逆（撤销）
python3 scripts/ui_requirement_regression.py  # 需求驱动回归（每条断言标注需求出处）
python3 scripts/ui_roles_test.py           # 多角色权限（每个角色各走一遍）
python3 scripts/ui_onboarding_test.py      # 新手引导：自动弹出 / 开关 / 重播 / 窄屏回退
python3 scripts/ui_defects_test.py         # 缺陷管理：层级筛选 / 登记 / 编辑 / 项目 1:1 看板

# 默认示例数据（首次启动自动写入的那份）：用同一个种子跑浏览器回归
PMTOOL_SEED_SCRIPT=seed_sample_data.py bash scripts/ui_verify_isolated.sh ui_sample_data_test.py

# 零业务数据回归：不用种子预造任何项目/需求/里程碑/工单/缺陷/轮次，全部用浏览器界面从空库建起
PMTOOL_SEED_SCRIPT=ui_zero_seed.py bash scripts/ui_verify_isolated.sh ui_fresh_lifecycle_test.py
```

回归脚本会消耗种子数据，**每次跑之前必须重建数据库**（各脚本里的 `reset_db()` 会做这件事）。

### 多角色回归

`ui_roles_test.py` 拿种子里的六个账号（PM、研发、研发二、验收、管理员、admin）各走一遍：
真的用账号密码登录、真的点侧栏和按钮，再回读后端确认是落库了还是被拒了。
最近一次跑完是 130 条断言全过。

它盯的是「这个角色能不能用」，不是「功能在不在」：

| 角色 | 顺带验到的事实 |
|---|---|
| 研发 | 看团队层度量 403；判结论 403；没被指派就不能提交验收、不能开始处理别人的工单 |
| PM | 能看团队层度量；能建工单并指派；判结论 403 |
| 验收 | 能判通过和打回；判过的轮次再打回是 409（终态不可逆） |
| 管理员 | 改记录要填理由（不填 422）；建号只有他能做；侧栏多「改记录」「人员」入口 |
| 所有人 | 个人记录只看得到自己的，看别人的 403 |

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

> **别把测试库指向开发库。** `PMTOOL_TEST_DSN` 指向 `pmtool_dev` 会让 pytest
> 第一次就 `DROP SCHEMA`，连同种子数据一起清空。

---

## 文档

| 文件 | 内容 | 读者 |
|---|---|---|
| [`docs/README.md`](docs/README.md) | **总入口**：需求 → 实现状态对照表、已知限制、代码结构 | 全员 |
| [`docs/11-caliber-v1.md`](docs/11-caliber-v1.md) | **指标口径表 v1**：核心指标 + 11 条口径冻结 + 手算对账 | 全员 |
| [`docs/13-trial-run-guide.md`](docs/13-trial-run-guide.md) | 试运行启动与录入说明 | 用户 |
| [`docs/01-solution-v2.md`](docs/01-solution-v2.md) | 方案 v2.3：七步答题、数据模型、失败模式、上线回滚 | 全员 |
| [`docs/02-opensource.md`](docs/02-opensource.md) | 开源调研结论（32 个产品实测，含 fork 实测与事实更正） | 决策者 |
| [`docs/15-oss-strategy.md`](docs/15-oss-strategy.md) | 开源使用策略：为什么自建、自建边界、实际复用清单 | 决策者 |
| [`docs/06-ui-reference.md`](docs/06-ui-reference.md) | UI 参考与信息架构 | 设计与实施 |
| [`docs/14-ui-review.md`](docs/14-ui-review.md) | UI 复查报告：逐维度结论与遗留清单 | 设计与实施 |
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

第 6 条已调研完毕，结论见 [`docs/02-opensource.md`](docs/02-opensource.md)：
**自建为主，不直接二开**（32 个开源产品实测，结论是核心工作量在「验收打回轮次 + 责任归属 +
研发过程度量」这三块，任何现成产品都映射不上；自有 fork 也没有可复用的自研资产）。

---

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

完整使用规范（颜色、留白、最小尺寸、禁忌）见
[`docs/assets/BRAND-GUIDELINES.md`](docs/assets/BRAND-GUIDELINES.md)。

---

## 许可

本项目以 [Apache-2.0](LICENSE) 授权。
README 头部图案为本项目自绘；字体素材来自 SIL Open Font License 字体族，
详见 [`docs/assets/FONT-LICENSES.md`](docs/assets/FONT-LICENSES.md)。

---

<p align="center"><sub>由 you.zi 维护 · 这份文档只写跑得起来的东西</sub></p>

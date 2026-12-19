# 开源调研结论（v2，含事实更正）

> 数据来源：GitHub REST/GraphQL API 实测（账号 youzilovezp，2026-12-17 快照）、
> 各仓库 LICENSE 正文、源码树路径扫描、飞书开放平台官方文档抓取件。
> 原始报告见 `/tmp/pm-research/result-a.md`（223 行，含原始值留档）。
> 本文件修正 v1 的事实错误，并重排候选口径。

---

## 1. 结论先行

**没有任何开源项目管理产品原生支持「验收打回轮次 + 责任归属 + 研发过程度量」这套组合。**
这三块是二开的核心工作量，不是选型能解决的。因此推荐自建，不直接二开。

但 v1 的排除理由有两处不够硬，需要补验证：
- **禅道**不该只凭一个付费门控点排除，建议实际试用（见第 5 节）。
- **飞书多维表格 v0** 和「只做指标层」两条路 v1 完全没评估（子代理 B 未产出），见第 6 节。

---

## 2. fork 仓库实测（修正 v1 表述）

用户要求优先看自有 fork。实测结果：**5 个相关 fork，只有 3 个是项目管理产品，
且没有一个有自研提交。**

> 表中 fork 归属统一以 `<owner>` 占位表示，实际复核命令见第 8 节。

| fork | parent | 许可证 | pushed_at | 实测结论 |
|---|---|---|---|---|
| `<owner>`/kaneo | usekaneo/kaneo | MIT | 2026-12-16 | **compare: ahead 0 / behind 1**。fork 里没有任何自研提交，二开等价于从上游起步；上游一天多更一次，同步成本要单算 |
| `<owner>`/openproject | opf/openproject | GPL-3.0 | 2026-12-16 | 无自研提交。GPL 内部使用无开源义务 |
| `<owner>`/plane | makeplane/plane | AGPL-3.0 | **2026-09-22** | 近三个月未同步上游。AGPL 对外提供 SaaS 须开源修改，内部自用不受影响 |
| `<owner>`/mantis | **google/mantis** | Apache-2.0 | 2026-12-06 | **不是 mantisbt 缺陷跟踪系统**，是 Google 的 Mantis。当缺陷工具候选是错的 |
| `<owner>`/superset | apache/superset | Apache-2.0 | 2026-10-08 | **BI 报表工具**，不是项目管理。可作指标展示层，不作主系统 |

**含义**：fork 里没有可复用的自研资产。「优先整合 fork」这条路径在本场景不成立，
等价于从上游选型。

---

## 3. 候选池口径更正

v1 写「调研了 32 个候选」。实际 `result-a.md` 是 29 个编号候选 + Focalboard +
2 个排除项（squash-tm 404、taiga 停更）= 32 行。**其中真正的项目管理/任务跟踪产品约 11 个。**

| 类别 | 数量 | 成员 |
|---|---|---|
| 项目管理 / 任务跟踪 | 11 | 禅道、OpenProject、Plane、Kaneo、Redmine、Leantime、Huly、Vikunja、Kanboard、Wekan、Taiga |
| 测试 / 缺陷专项 | 3 | Kiwi TCMS、TestLink、MantisBT |
| 低代码平台 | 5 | Appsmith、ToolJet、Budibase、NocoBase、Baserow |
| 多维表格 / 数据 API | 3 | Teable、NocoDB、Directus |
| BI 报表 | 2 | Superset、Metabase |
| CRM / 客服工单 | 4 | Twenty、erxes、Chatwoot、Zammad |
| 知识协作 | 1 | Tracim |
| 已停维护 / 无法核实 | 3 | Focalboard（停更）、squash-tm（GitHub 404）、Taiga 旧仓（停更） |

把低代码、BI、CRM 计入「项目管理候选」会误导选型，v2 按上表分类对待。

---

## 4. Top 候选对比（仅真正的 PM 产品）

| 产品 | Stars | 许可证 | 完全免费？ | 对本场景的适配点 | 缺口 | 二开量（估算） |
|---|---|---|---|---|---|---|
| **禅道** easysoft/zentaopms | 1739 | ZPL-1.2 **或** AGPL-3.0 双许可 | 开源版免费，代码按 `$config->edition` 门控 | 唯一原生覆盖「需求→任务→测试用例→测试任务→缺陷→版本」全链；`module/score` 内置积分对应业绩；**唯一原生飞书 API 客户端**（`lib/feishuapi/feishuapi.class.php`） | 无「打回轮次」概念；工作流规则锁付费版（`module/common/model.php:376`）；界面老 | 2–4 人周 |
| **OpenProject** opf/openproject | 18390 | GPL-3.0 | 社区版免费 | 自定义字段/webhook/API v3/Gantt/工时全在社区版；许可证最安全 | **计算字段属 Enterprise**，业绩统计要自己写；无打回轮次、无飞书 | 4–6 人周 |
| **Plane** makeplane/plane | 64343 | AGPL-3.0 | 自托管社区版免费 | 体验最好；Cycles/Modules/Gantt/自定义字段/API/webhook 齐备；AIO 单容器 | AGPL 是硬门槛（对外 SaaS）；无测试/验收概念、无打回轮次、无飞书 | 4–6 人周 |
| **Kaneo** usekaneo/kaneo | 10093 | **MIT** | 全免费无付费层 | 许可证最干净；看板/列表/日历/Gantt、自定义字段、工时、REST API、webhook、MCP；Docker 单机最轻 | **无迭代/里程碑、无测试用例/缺陷/验收模型、无报表**；飞书要自己接 | 6–10 人周 |
| **Redmine** redmine/redmine | 6115 | GPL-2.0-or-later | 全免费 | 20 年稳定；自定义字段/timelog/webhook/Gantt/REST API；插件生态成熟 | 无迭代概念（要插件）、无测试/验收、无原生报表、界面老 | 5–8 人周 |

> 二开量为估算，非仓库数据（`result-a.md` 第 4 节已声明）。

---

## 5. 排除与保留建议

### 明确排除

- **NocoDB**：2026-01-29 起改 Sustainable Use License 1.0，仅限内部/非商业，**已不是开源**。65k stars 有误导性。
- **Directus**：MSCL-1.0-GPL，非 OSI，禁止 Competing Use。源可用 ≠ 开源。
- **Focalboard**：README 明写「currently not maintained」，最后 push 2026-05-18。
- **squash-tm**：GitHub 官方仓库 404（项目在 GitLab）。
- **Taiga**：`taigaio/taiga` 重定向到 2023-12 停更旧仓；现役拆分 taiga-back(MPL-2.0) + taiga-front(AGPL-3.0)，官方镜像 2025-10 后未更新。
- **Kiwi / TestLink / MantisBT**：纯测试或纯缺陷工具，无项目管理骨架。MantisBT 仓库无 LICENSE 文件，许可状态需向官方确认。
- **Appsmith / ToolJet / Budibase / NocoBase**：低代码平台，不是项目管理。要在上面造打回轮次 + 业绩统计等于从零建模，还背上 AGPL/GPL。
- **Twenty / erxes / Chatwoot / Zammad**：CRM / 客服工单，场景不匹配。

### 需要补验证再定

- **禅道**：v1 以「工作流规则锁付费版」排除，但打回轮次可用自定义字段 + 动作日志绕过，
  那这就不是阻塞项。**建议实际装开源版跑一遍**，验证自定义字段 + 动作日志能否支撑
  「轮次 + 责任归属 + 统计」，再定是否排除。它是唯一原生带飞书 API 的候选。

### 可作展示层，不作主系统

- **Superset（Apache-2.0）**：可做业绩统计展示层，配合任一项目管理工具使用。
  不建议用它替代主系统。

---

## 6. v1 漏评的两条路

### 6.1 飞书多维表格 v0（子代理 B 未产出，`result-b.md` 0 字节）

形态：4 张表（项目/需求/验收轮次/快速跟进）+ 关联字段 + 仪表盘 + 自动化通知。
- 优点：0 部署、当天可用、飞书内闭环、权限沿用飞书、**能先把口径试出来**。
- 缺点：无法强制状态机与不可变字段、复杂指标靠公式字段、历史留痕靠操作记录（不可靠）、
  部分接口单应用 3 QPS、跨表统计受限。
- 定位：**v0 验证手段，跑 2–4 周冻结口径再决定自建投入**。用户已明确飞书只做通知，
  所以这是可选验证，不是终态。

### 6.2 只做指标层

录入仍在禅道 / Kaneo / 多维表格，自建只读 ETL + 指标服务。
- 优点：避开录入 UI（占一半以上工作量）、口径集中一处。
- 缺点：依赖上游 API / 导出能力。

---

## 7. 飞书能力实测（官方文档）

| 能力 | 接口 / 方式 | 关键限制 |
|---|---|---|
| 群自定义机器人 Webhook | HTTP POST | 无需管理员审核，只能发到所在群；**自身拿不到 open_id** |
| 企业自建应用发消息 | `POST /open-apis/im/v1/messages` | `receive_id_type` 支持 open_id/user_id/email/chat_id，可私聊指定同事；需 `im:message:send_as_bot` 权限并发布版本 |
| 限频 | — | 同一用户 5 QPS、群内机器人共享 5 QPS、自定义机器人单租户 100 次/分 + 5 次/秒、部分接口单应用 3 QPS |

**关键更正（v1 掩盖了这层依赖）**：官方文档明写「自定义机器人本身不能调用接口获取用户的
open_id，或直接通过邮箱、手机号 @ 人」，必须另建应用、通过版本审核后用
`contact-v3/user/batch_get_id` 反查。**所以「群 Webhook @ 人」实际隐藏依赖一个自建应用**，
不是与私聊并列的零成本选项。

**含义**：既然 @ 人也要自建应用，两条通道的审核成本相同，**推荐直接用自建应用发消息**，
可同时满足私聊与群内 @ 指定同事，且能拿到 message_id 做通知追踪。

---

## 8. 证据与可复现命令

```sh
# fork 实测
gh api "repos/<owner>/kaneo" --jq '{fork:.fork,parent:.parent.full_name,license:.license.spdx_id,stars:.stargazers_count,pushed:.pushed_at}'
gh api "repos/<owner>/kaneo/compare/usekaneo:main...<owner>:main" --jq '{ahead:.ahead_by,behind:.behind_by,status:.status}'
gh api "repos/<owner>/mantis" --jq '.parent.full_name'   # → google/mantis

# 元数据批量
gh api "repos/<owner>/<repo>" --jq '[.full_name,.stargazers_count,.pushed_at,(.license.spdx_id//"NOASSERTION")]|@tsv'

# 许可证正文（API 判 NOASSERTION 时）
gh api repos/<r>/license --jq '.content' | tr -d '\n' | base64 -D | head -22

# 源码树功能扫描（量级参考，非精确计数）
gh api "repos/<r>/git/trees/HEAD?recursive=1" --jq '.tree[].path' | grep -oiE 'custom[-_]?field|webhook|gantt|...'
```

**事实分级**：
- 来自 API（可复现）：stars、pushed_at、license.spdx_id、fork/parent、compare ahead/behind。
- 来自 LICENSE 正文：NocoDB、Directus、NocoBase、Teable、Baserow、Chatwoot、Metabase、
  Twenty、禅道、Tracim、Focalboard、Redmine、Budibase。
- 来自源码正文（可定位行）：禅道 `module/common/model.php:376` 付费门控、
  `lib/feishuapi/feishuapi.class.php` 飞书客户端。
- 来自 README 推断：Leantime「所有功能都在 OSS 版」、Focalboard 停更、Kaneo 功能清单、
  Huly 最低 2vCPU/8GB。
- **估算非事实**：各产品二开工作量、部署资源占用。
- **未验证**：禅道开源版 vs 专业版完整功能差异表（官方对比页不在仓库内）、
  Plane 自托管社区版是否有功能/人数限制、MantisBT 许可证。

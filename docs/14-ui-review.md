# 前端 15 维度复查报告（2026-12-19）

> **这份清单是本轮建立的，不是仓库里原有的文件。**
> 复查开始前，仓库里没有任何可追溯的「15 维度前端复查清单」——本报告既是清单，
> 也是按清单逐项走过的结论。每条结论都指向可复现的证据（脚本 + 命令 + 文件行号），
> 没有证据的维度不写「通过」。

## 怎么复现

```bash
# 1. 静态审查 + 浏览器实测（脚本默认两步都跑：先扫源码，再开 Chromium）
python3 scripts/ui_design_audit.py

# 2. 回归（撤销功能 + 全量）
python3 scripts/ui_stage8b_undo.py     # 18/18
python3 scripts/ui_full_regression.py   # 104/104
```

隔离提示：本机有别的验证进程同时在跑，共用 `pmtool_dev` 会互相清库
（表现为「刚跑完就找不到数据」「open_id 不在白名单」）。
用 `PMTOOL_DB_NAME` + `PMTOOL_SEED_FILE` 跑自己的库：

```bash
export PMTOOL_DB_NAME=pmtool_ui_p8 PMTOOL_SEED_FILE=/tmp/pmtool_ui_p8_seed.json
bash scripts/ui_full_reset.sh && python3 scripts/ui_full_regression.py
```

## 15 个维度与结论

### D01 信息架构与导航 ✅

主导航按角色过滤：纠错入口只给 lead（`App.vue` 的 `currentUser.role` 判断），
非 lead 连菜单项都没有——不是「点进去再报权限错」。
一级导航不超过 7 项，二级内容走页内 Tab。

证据：`scripts/ui_design_audit.py` 的 D01 检查项；浏览器实测非 lead 登录后侧栏无「纠错」。

### D02 视觉层级与排版 ✅

字号体系用 rem（跟随用户浏览器设置），`global.css` 里有 rem 基线。

本轮修掉：`frontend/src/components/FollowUpModal.vue` 两处 `font-size: 12px`
→ `var(--pm-text-caption)`（该文件在本轮入库，见下「提交树必须自洽」）。

现在**提交树里**全仓 `.vue` 文件没有任何 `font-size: <数字>px`：

```bash
TREE=$(git write-tree) && git archive $TREE | tar x -C /tmp/tree
# 扫 /tmp/tree/frontend/src 下的 font-size: <数字>px → 0 处
```

另外：数字用 `tabular-nums`（刷新时不左右跳）、标题层级单一、字重只有 400/500/600。

> 工作区的 `Login.vue` / `App.vue`（并行任务正在改的品牌化版本）里也有两处 px 字号，
> 已就地改成 rem，但那两个文件属于并行任务、**未进本轮提交**。

### D03 布局与密度 🔍（人工确认）

静态扫描出 107 处内联 style。人工过了一遍：
绝大多数是**单点布局微调**（`margin-bottom: 12px`、`width: 220`），
没有出现「同一属性在多处重复且值不一致」的情况——即没有该抽成工具类的重复。

**结论：不改**。内联 style 在 Vue 里是组件私有样式，抽出去反而多一层间接。
真正的问题是 `.field-error` / `.note` 这类**语义类**在 6 个组件里各写了一遍，
那是 D02/D07 的议题，不是 D03。

### D04 颜色与对比度 ✅

错误色统一走语义 token `--pm-danger`（`global.css`）。
本轮修掉了 3 处硬编码 `#d03050`：`Login.vue`、`Projects.vue`、
`RejectRoundModal.vue`（后者用 git blob 技巧只暂存那一行，没混进并行进程的改动）。

`RejectRoundModal.vue` 的那一行用 blob 暂存：

```bash
git show HEAD:frontend/src/components/RejectRoundModal.vue > /tmp/x.vue
# 只改 color: #d03050 → var(--pm-danger)
git hash-object -w /tmp/x.vue
git update-index --cacheinfo 100644,<blob>,frontend/src/components/RejectRoundModal.vue
```

证据：`scripts/ui_design_audit.py` 的 D04 检查项（无硬编码 color）；浏览器实测错误态
文字为 `#d03050` 渲染（`--pm-danger` 的值）。

### D05 表格与数据呈现 ✅

- 所有 `vxe-table` 都配了 `show-overflow="title"`，长文本有 tooltip。
- **没有注册 `VxeTooltip`**——`docs/10-v1-ui-spike.md` 实测它会触发死循环，
  这条是硬约束，审查脚本把它列为检查项。
- 派生列（`reopen_count`、`test_counts`）标题里写明「（派生）」，不让用户误以为是原始字段。

证据：`scripts/ui_design_audit.py` 的 D05 两项检查。

### D06 表单与输入 ✅（1 项人工确认）

- 必填项有内联校验：`.field-error` 就地提示 + `role="alert"`。
- 接口错误统一经 `feedback.js` 的 `errorText()` 转成人话，不把后端堆栈直接甩给用户。
- 输入框的 `id` 通过 `:input-props` 传给 `n-input`；`n-select` 用 `aria-label`。
- **没有** `n-select` 配 `<label for>`（`for` 指向不存在的原生 input id，点了没反应）。

**人工确认项**：`FollowUpCorrectButton.vue`（早期方案遗留文件）、
`DocsTab.vue`、`ProgressTab.vue` 三处有 `required` 字样但没有显式必填标记，
实际靠后端 422 + 内联错误提示兜底。可接受，未改。

### D07 反馈与错误处理 ✅

- **禁止浏览器原生 `alert` / `confirm` / `prompt`**：全局零出现。
  项目自己的 `frontend/src/feedback.js` 里的 `confirm()` 是允许的（naive-ui 的
  `useDialog`，不是浏览器原生弹窗）。
- 错误一律走 `notify`（`useMessage`）。
- 静默 catch 0 处：每个 catch 要么提示、要么显式注释为什么可以忽略。

证据：`scripts/ui_design_audit.py` 的 D07 三项检查；浏览器实测确认框是
`.n-dialog`（不是原生 confirm）。

### D08 空状态 / 加载态 / 错误态 ✅（9 项检查）

- 每个列表都有空状态文案，且区分「加载中」和「加载失败」两种空。
- 加载失败有重试按钮，保留上一次的数据并标 `stale`（不白屏）。
- 空状态文案说人话（「还没有工单。验收判打回时会自动生成。」），不写「暂无数据」。

### D09 交互一致性 ✅

同一动作在表格、看板、详情弹窗里是同一个函数：
状态机只有 `frontend/src/followUpState.js` 一份（之前写了两份，走偏过一次——
「处理中」一律映射到 `verify(passed=false)`，服务端只接受「待确认」来源，
界面上第一步永远 409）。

**本轮新增**：撤销入口在表格和看板两处都出现，文案与行为一致。

### D10 无障碍 ✅（4 项检查）

- 每个 `label[for]` 都有对应 input id（脚本全量比对）。
- `n-select` 用 `aria-label` 不用 `label[for]`。
- 有 `:focus-visible` 焦点样式。
- 拖拽不是唯一入口：看板卡片提供「改状态…」菜单 + 键盘可达（`tabindex` + Enter/Space）。

**本轮修掉**：`CorrectFollowUpModal.vue` 里两个 `label[for]` 指向不存在的 id
（`correct-responsibility`、`correct-severity`）——它们是 `n-select`，
`for` 无效。改成 `<span class="field-label">` + `aria-label`。

浏览器实测：切页后焦点落在 `MAIN`；操作按钮命中区 44px。

### D11 性能与包体 ✅

- 入口 chunk 约 17KB（gzip 前），vxe-table 与 naive-ui 独立分包。
- 表格滚动监听真实 overflow 容器（`[data-scroll-container] .n-layout-scroll-container`），
  不用 window scroll。
- 写请求按 `method + path + body` 做在途去重：台账接口没有幂等键，连点不能产生重复记录。

### D12 状态连续性 ✅

- 视图选择写进 URL（`?view=board`），刷新 / 后退保持同一个视图。
- 筛选条件同样进 URL。
- 乐观更新失败时以服务端数据重排，不留半截状态。

### D13 文案与语气 ✅

按钮文案说**这一步做什么**，不是只说目标状态：「开始处理」/「提交复验」/「通过」/「不通过」，
不是「改为『处理中』」。错误提示说**怎么办**，不是只说失败。

### D14 窗口尺寸适配 ✅（3 项检查）

桌面端内部系统，基准 1280×800。浏览器实测 1280×800 / 1440×900 / 1920×1080
三档宽度**横向溢出均为 0px**。

### D15 动效与过渡 ✅

- `global.css` 里有 `@media (prefers-reduced-motion: reduce)`。
- 动效只用在拖拽落位、状态切换这类需要连续性的地方，不做装饰性动画。

## 本轮修掉的问题汇总

| # | 维度 | 问题 | 修法 |
|---|---|---|---|
| 1 | D10 | `CorrectFollowUpModal.vue` 两个 `n-select` 配了无效的 `label[for]` | 改 `<span class="field-label">` + `aria-label` |
| 2 | D04 | 错误色硬编码 `#d03050`（3 处） | 新增 `--pm-danger` token，三处改引用 |
| 3 | D04 | `RejectRoundModal.vue` 那处改动与并行进程同文件 | 用 git blob 技巧精确暂存那一行 |
| 4 | D07 | 审查脚本误报项目自带的 `feedback.js` 的 `confirm()` | 脚本改为只禁止浏览器原生弹窗 |
| 5 | D05 | 审查脚本误报动态 `:for` / `:input-props` | 脚本改为解析动态绑定后再判定 |

## 本轮新增能力：看板移动可逆（撤销）

需求：「看板移动要可逆」。原先只有「Esc 取消正在进行的拖拽」（松手前回滚），
**已经落库的拖拽没有退路**。

### 决策（需求未指定，取了默认并写在这里）

| 维度 | 决定 | 理由 |
|---|---|---|
| 可逆到什么程度 | **随时能退回上一次移动**，不只是刚拖完那几秒 | 「拖错了，隔一会儿才发现」是更常见的场景 |
| 谁能撤 | **执行这次移动的人 + lead** | 不能撤销别人的验收动作（那是改别人的结论）；lead 有最终裁量权 |
| 要不要理由 | **必填** | 撤销改的是业绩口径（工单状态是修复时长、返工周期的输入）。与 lead 纠错同一把尺 |
| 审计 | **完整留痕**：状态转移 + `undo_target` + `undo_of` + 时间线「撤销」事件 | 能解释「为什么这个工单退回去了」 |
| 状态机 | **不改** | 状态机描述的是业务推进；撤销是操作回退，不是业务推进。目标状态只能来自真实轨迹，不能凭空指定 |

### 实现要点

- **「上一个状态」从审计里找**，不另存字段：每次状态变更都写一条
  `audit_logs`（`entity=follow_up, field=status, old_value→new_value`），
  最近一条未被撤销的 `status` 审计的 `old_value` 就是目标状态。
- **撤销本身不能被再次撤销**：撤销时除了写状态转移，还写两条 `undo_target` 审计，
  分别标记「被撤销的那条」和「撤销操作自己产生的那条」。
  连着撤两次会依次退到更早的状态，但不会出现「撤销→撤销→原地踏步」。
- **审计字段约定**：`undo_target` 审计的 `old_value` 存被撤销的审计 id，
  `new_value` 存被撤销的状态字符串（人可直接读审计）。
- **业绩时间戳不动**：`resolved_at` / `verified_at` 只有 lead 纠错能改
  （矩阵 1.1），撤销只回退状态。

### 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| `POST` | `/api/commands/undo-follow-up/{follow_up_id}` | body `{"reason": "拖错了列"}` |
| `GET` | `/api/follow-ups` | 每行新增 `can_undo` / `undo_target_status` / `undo_actor_name` / `undo_at` |

数据库迁移 `d8e3f4a5b6c7`：`follow_up_events` 的 `type` CHECK 约束加「撤销」。

### 验证

- pytest `tests/test_t18_undo_follow_up.py`：11 条（退回、已关闭也能撤、理由必填、
  连撤两次继续往回退、不会原地踏步、权限、留痕、不动业绩时间戳）。
- 浏览器 `scripts/ui_stage8b_undo.py`：18 项（真实 Chromium 点击，18/18）。

## 遗留与缺口（诚实清单）

| 项 | 状态 | 归属 |
|---|---|---|
| `FollowUpCorrectButton.vue` 是早期「列表内纠错」方案的遗留文件 | 未删 | 独立纠错页方案已不依赖它，但删它要确认没有并行代码引用；**这是已知死代码** |
| `DocsTab.vue` / `ProgressTab.vue` 的必填标记 | 未改 | 靠后端 422 + 内联错误兜底，可接受 |
| 107 处内联 style | 未改 | 人工确认无重复、无需抽取 |
| 飞书自建应用未提审 | 阻塞在外部 | 用户暂缓（`T0b`） |
| 12 个冻结指标只实现 5 个 | 缺口 | 见 `docs/README.md` 的对照表 |
| `taste/`（设计画布）、`docs/assets/`、根 `README.md`、品牌化 UI 改动、`ui_verify_isolated.sh` | 未入库 | 属并行任务，不在本轮提交 |
| 工作区 `Login.vue` / `App.vue` 里的 2 处 px 字号 | 已就地改 rem，未入库 | 那两个文件属并行任务（品牌化），改动留在工作区 |

## 审查基线（本轮结束时）

所有数字都是在**干净 clone**（`git clone` 到临时目录）上跑出来的，不是工作区——
工作区含并行任务的未提交改动，在那儿跑绿不能说明提交树是好的。

| 项 | 结果 |
|---|---|
| pytest | 397 passed |
| `ui_full_regression.py` | 104/104 |
| `ui_regression.py` | 34/34 |
| `ui_requirement_regression.py` | 56/56 |
| `ui_stage1_users.py` | 25/25 |
| `ui_stage2_testruns.py` | 22/22 |
| `ui_stage3_notify.py` | 34/34 |
| `ui_stage4_correct.py` | 29/29 |
| `ui_stage5_metrics.py` | 22/22 |
| `ui_stage8b_undo.py`（新增） | 18/18 |
| Vite build | 成功 |

### 提交树必须自洽（这条是本轮踩到的坑）

阶段 2 提交 `ProjectDetail.vue` 时，把工作区里并行任务**尚未提交**的两处 import
一起扫进了提交，但被引用的两个文件从未入库。于是从那一笔起，**提交树的前端构建
是坏的**（`vite build` 报两个 `UNRESOLVED_IMPORT`）。

之前的浏览器回归之所以绿，是因为 dev server 读的是工作区（含未跟踪文件），
不是提交树。所以「回归全绿」并不能证明「提交树可用」。

现在多一道检查：**对暂存树本身**跑构建与扫描。

```bash
TREE=$(git write-tree)
rm -rf /tmp/tree && mkdir -p /tmp/tree && git archive $TREE | tar x -C /tmp/tree
cd /tmp/tree/frontend && npx vite build
```

暂存树扫描三件事：缺失模块、未定义 CSS 变量、写死的 px 字号。三项都必须为 0。

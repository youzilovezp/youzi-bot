---
target: Board.vue 看板页
total_score: 25
max_score: 40
na_heuristics: 
p0_count: 0
p1_count: 4
target_identity: "file:/Users/zhangpeng/workspace/liaohe/youzi-bot/frontend/src/views/Board.vue"
target_fingerprint: "sha256:a6470d2bb618c00f28d86f40e0e042cb539ac3ef06495c0dc8bc5a359dd91683"
target_path: /Users/zhangpeng/workspace/liaohe/youzi-bot/frontend/src/views/Board.vue
timestamp: 2026-12-22T12-25-48Z
slug: frontend-src-views-board-vue
---
Method: dual-agent (A: reviewer f8272d76 · B: worker 848cc74c)

# Critique — you.zi 看板页（`frontend/src/views/Board.vue` + `components/banli/*`）

> Run notes：Assessment A 的子会话没有浏览器工具，全部结论来自源码与样式；Assessment B 用 Playwright 脚本补了真浏览器证据（1440×900，三视图）。开发库当前 `/api/follow-ups` 与 `/api/projects` 都是空的，所以 B 的三张截图全是空态——卡片填充态、拖拽、详情弹窗都没有拿到浏览器证据。

## Design Health Score

| # | Heuristic | Score | Key Issue |
|---|-----------|-------|-----------|
| 1 | Visibility of System Status | 3 | 换项目时旧卡片原地留着、不变灰不骨架（`Board.vue:115` 的 `!rows.length` 条件）；列内重排静默弹回原位 |
| 2 | Match System / Real World | 2 | 概览把「项目」叫「看板名称 / 看板动态 / 关联看板负责人」；同一对象四种叫法：工单 / 任务 / 卡片 / 行 |
| 3 | User Control and Freedom | 2 | 视图/筛选全用 `router.replace`，浏览器后退直接退出看板（与文件头注释「可后退」相反）；「只看这一列」的入口是 `⋯` |
| 4 | Consistency and Standards | 2 | 术语不统一（同上）；表格行 `tr tabindex=0` 无 role 告知；tablist 无 tabpanel/aria-controls；`banli.css:43` 硬编码 hex |
| 5 | Error Prevention | 2 | 「不通过」与「通过」同排同权重、点了就执行、不能写原因；「已关闭」列「＋ 添加卡片」会给新工单补 3 次状态转移 + 一次 verify-pass |
| 6 | Recognition Rather Than Recall | 3 | 「我的工作」为什么是「没人认领」只在 `title` 里；命中 0 时入口整个不渲染；表格字段/排序/紧凑配置不持久 |
| 7 | Flexibility and Efficiency | 3 | 表格无多选/批量、无表头排序；排序下拉 `aria-label="默认排序"` 选完后名称就不对了；导出含折叠分组里的行 |
| 8 | Aesthetic and Minimalist Design | 3 | 概览里 5 条实心强调色进度/分布条，超出「一屏三处」；「任务完成率」与「工单分布」说的是同一件事 |
| 9 | Error Recovery | 3 | 卡片级错误就地贴着、Toast 保留 6 秒；但整块 error 分支把 `useAsyncList` 保留的旧数据全扔掉，服务端报错没有按卡片重试 |
| 10 | Help and Documentation | 2 | 看板页没有页头说明句（`.bl-head-desc` 定义了没用）；帮助全是 `title` 悬停，键盘/触屏读不到 |
| **Total** | | **25/40** | **Acceptable — 需要明显改进** |

## Design Specificity Verdict

**LLM assessment**：主体是为这个产品长出来的。四列就是状态机本身（`followUpState.js`），卡片动作说的是「这一步做什么」（开始处理 / 提交复验 / 通过 / 不通过），「重开 N 次」由「复验不通过」事件派生，非法拖拽会告诉你「可先点卡片上的『通过』逐步推进」，撤销要填理由并回放上一步——这些换个产品都搬不走。三处通用件稀释了它：概览双栏是板栗看板的字段表（连名词都没换干净）、表格工具条是通用 B2B 模板件（排序/分组/紧凑/字段设置/导出）、概览的进度条 + 分布条是通用 dashboard 形状。

**Deterministic scan**：`impeccable detect --json frontend/src/views/Board.vue frontend/src/components/banli` → 0 findings（exit 0）。注意 detector 自己提示：.vue 只用正则规则扫，tiny-text / low-contrast 这类需要解析渲染的规则没跑。活体 overlay 补上：注入 `detect.js` 后 console 唯一一条 impeccable 消息是 `No anti-patterns found.`。检测器活性已验证（拿别的 HTML 扫能吐 `low-contrast`）。

**Visual overlays**：overlay 注入成功（live-server 8400 → `inject_status: loaded`），页面无任何角标绘制；live-server 已停（`--keep-inject`，仓库零副作用）。但活体 DOM 是空态，卡片级标记没进扫描。

**Detector 没抓、浏览器抓到的一条**：console 每次进 /board 都有 `[Vue warn]: Invalid prop: type check failed for prop "title". Expected String | Function, got Boolean with false`，根因 `frontend/src/components/FollowUpModal.vue:11` 的 `:title="false"`。

## Overall Impression

这页正在往「台账」的方向走，但它同时背着三个没写完的壳：概览是板栗的字段表（名词还没换干净）、看板是状态机的主舞台（最重的「打回」没有留痕、「已关闭」列能伪造验收轨迹）、表格是通用后台（批量/持久化/导出边界有欠账）。最大的一个机会：把「打回」做成这页真正的仪式——它是产品成功标准里唯一写着要回答的问题，现在却是最轻的一次点击。

## What's Working

1. **状态机语义收敛到一个文件，文案说「做什么」而不是「改成什么」**：`actionsFor / nextTransitions / transitionLabel / terminalNote` 在卡片、表格、弹窗、拖拽判定四处共用，词汇不会在入口之间漂。
2. **空列是被设计过的**：1px 虚线框写「把卡片拖到这里，或点下方『添加卡片』」，同时给两条路径；表格侧有共享 EmptyState。
3. **「我的工作」按角色分叉**：研发「我负责的」/ 验收人「等我确认」/ PM·管理员「没人认领」，计数故意不受筛选影响并写明了理由，命中为 0 时不露、已打开时不隐藏。

## Priority Issues

### [P1] 「不通过」一键打回，且无处写打回原因
- **Where**：`BanliCard.vue:66-79`（逐条渲染 `actionsFor().primary`，不读 `a.tone`）；`followUpState.js:98-113`；`src/pmtool/services/commands.py:194-234`（`verify_follow_up` 没有 reason 参数）。
- **Why it matters**：产品成功标准原文是「说清这一轮为什么被打回、被打回了几次」；现在次数有（派生自事件），原因永远写不进。`FollowUpModal.vue:404` 的 `原因：${p.reason}` 分支形同虚设。误触代价最高（卡片立刻跳走 + 重开次数 +1，派生自事件退不回去），却是同排同款的普通按钮。
- **Fix**：① `不通过` 单独 danger 语气（`--pm-tag-error-fg` 文字 + `--pm-tag-error-bg` 浅底）；② 复用 Undo 弹窗的最小形态做打回确认，原因必填；③ 后端 `verify_follow_up` 增加 `reason`，`passed=False` 时写进「复验不通过」事件 payload。
- **Suggested command**: `/impeccable harden` + `/impeccable clarify`

### [P1] 「全部项目」会逃出「空间」的范围，界面不提示
- **Where**：`Board.vue:459-470`（`projectOptions` 第一项恒为「全部项目」）；`Board.vue:274-277`（`scopeId==='all'` 时请求 `api.followUps({})` = 全部空间）；`Board.vue:496`（跨项目概览用全库项目）。
- **Why it matters**：页头显示「空间=空间A、项目=全部项目」，看板里滚动的是空间 A、B、C 所有工单，概览写「汇总 N 个项目」的 N 是全库。台账工具最不能犯的错是「我在看的和我以为在看的不是一回事」。
- **Fix**：三个方向选一个说清楚——(a) 选中空间时项目下拉改为「本空间全部项目」+ 请求带 `space_id`（推荐，改动只在 `projectOptions` + 请求参数 + 后端列表加 `space_id` 过滤）；(b) 选「全部项目」时把空间清成「全部空间」；(c) 把「全部空间」做成可选值，与「全部项目」同层级。
- **Suggested command**: `/impeccable polish`

### [P1] 在「已关闭」列点「＋ 添加卡片」会给新工单伪造一条验收链路
- **Where**：`Board.vue:586-604`：`path = { 已关闭: ['处理中','待确认','已关闭'] }`，循环 `runTransition`，中途还会打到 verify-pass，`verified_at` 被写上（`commands.py:230-231`）。
- **Why it matters**：一张刚登记的日常问题凭空获得 3 条状态转移事件 + 1 条复验通过，「测试了几次 / 修复时长 / 返工周期」这类口径全被污染——直接违背产品原则 1「事实可核对」。
- **Fix**：终态列的「添加卡片」要么不提供、要么给显式说明「新工单不能直接建成已关闭」；处理中/待确认列保留逐级推进，但新建弹窗里明写落点；更稳的做法是新建命令直接接 `status`（只允许 待处理/处理中），服务端一次写事件，别用多次 transfer 拼。
- **Suggested command**: `/impeccable harden`

### [P1] 概览把「项目」叫成「看板」，同一对象四种叫法
- **Where**：`BanliOverview.vue:16`「看板名称」、`:128`「看板动态」、`:26`「可关联看板负责人」、`:72` `aria-label="关联看板负责人…"`；对照 `Board.vue:497-512` 灌进去的是 `p.name / p.space_name / p.pm_id`。四种叫法：`BanliTable.vue:182`「这个看板范围内还没有任务」、`:92`「共 N 行」、`BanliBoard.vue:65`「＋ 添加卡片」、`BanliOverview.vue:85`「全部 N 张工单」。
- **Why it matters**：上一轮用户已经因为术语亲自红框纠正过 `Spaces.vue`（看板 → 项目）。概览是照抄板栗参考图带进来的回退。同一个对象四个词，读的人会以为「任务」「卡片」「工单」是三种东西。
- **Fix**：概览里「看板名称→项目名称」「看板动态→项目动态」「可关联看板负责人→可关联项目负责人」，`aria-label` 同步；全页对象一律叫「工单」，表头列名「任务」→「工单」；「卡片」只作为视图单位的量词保留（「＋ 添加卡片」确实是在加一张卡），计数统一用「张」；「共 N 行」保留在表格。
- **Suggested command**: `/impeccable clarify`

### [P2] 「只看这一列」把四列格子留在原地，右侧空掉四分之三；换项目时旧卡片原地保留
- **Where**：B 实测（`/tmp/imp_board2_onlycol.png`）：点列头 `⋯` 后 `.bl-board` 仍是 `grid-template-columns: 279px ×4`，单列只占 279px，右侧 873px 空白（`banli.css:165` + `BanliBoard.vue` 的 `shownColumns`）。另 `Board.vue:115` 的 `v-else-if="loading && !rows.length"` 让换空间/项目时旧项目的卡片原地留着、不变灰、不骨架，而页头下拉已经是新项目。
- **Why it matters**：前者看起来像坏了；后者会让 PM 按错项目报进展（台账里的错位）。
- **Fix**：单列时把 `.bl-board` 切到 `grid-template-columns: minmax(0, 1fr)`（或给单列加 `.bl-board--single`）；换范围时只要有在途请求就置灰/压暗旧内容 + `aria-busy`，不要等 `!rows.length`。
- **Suggested command**: `/impeccable polish`

## Persona Red Flags

**Alex（权力用户 / PM·管理员）**：切换「项目」下拉后页头立刻是新项目、卡片还是旧项目的（无过渡态）；表格无多选、无批量、无表头排序（要在工具条开 5 项下拉，且 `aria-label="默认排序"` 选完就名不副实）；导出 CSV 用 `visibleRows`，折叠分组里的行也会被导出，文件名不含空间/项目范围；跨项目看板没有泳道，看不出「哪个项目卡住」。

**Sam（无障碍依赖者）**：`<tr tabindex="0" @click>`（`BanliTable.vue:120-133`）角色仍是 row，读屏不会提示能按 Enter；「我的工作」的说明只在 `:title`；卡片 `role="group" aria-label="code · title · status"` 里又有一个标题按钮，同一张卡被念 3 遍；「字段设置」浮层无 `role="dialog"`、打开不移动焦点；列内重排弹回的提示走 naive-ui message，无 `aria-live`。

**Riley（压力测试者 / 坏数据）**：0 张工单时四列各自写「把卡片拖到这里」且没有页级空态；拖拽路径没有在途保护（`pending` 只改 opacity 与 disable 按钮，`group` 仍可拖）；整块 error 分支把 `useAsyncList` 保留的旧数据扔掉了。

## Minor Observations

1. `Board.vue:7-8` 注释说刷新按钮「都删了」，筛选条末尾还有一个 `刷新`。
2. `BanliCard.vue:2-4` 注释说动作区「只在 hover / 键盘聚焦时出现」，与实现（常驻）和 DESIGN.md 相反。
3. `BanliStats.vue` 全仓无引用，是死组件；其 `.bl-due-note` 用 `--pm-status-pending-bg` 铺了一整块底色（违反 No Color Field Rule）。
4. `banli.css:43` `--bl-st-off: #b42318` 硬编码 hex（`--pm-danger-strong` 同值）。
5. 默认视图回落 `'board'`，但 TABS 顺序是 概览/看板/表格——落页时活跃页签不在第一位。
6. tablist 没有 `aria-controls`，`.bl-body` 没有 `role="tabpanel"`。
7. 「只看「X」· 显示全部列」状态条出现/消失会让看板上下跳约 40px。
8. 单列时 `共 N 张` 与眼前可见张数不一致。
9. 表格没有 `<caption>` / `aria-label`（`BanliStats.vue:107` 反而有 `caption class="sr-only"`）。
10. 分组头里的 `＋ 添加卡片` 在「不分组」模式传 `'__all__'`，`openCreate` 拿不到合法列名、静默落回「待处理」。
11. 表格空态写「切到看板视图…建一个」，表格里本来就能就地新建。
12. 筛选条 `role="search"` 里混着 `清空筛选`、`刷新` 两个动作按钮。
13. `.bl-cards--empty::after` 的文案是 CSS `content`，读屏读不到、自动化断言不到。
14. `.bl-face` 卡片/表格每行都是 accent 字（20 张卡 = 20 处蓝）。
15. 概览 `停留天数` 没写基准（项目列表页写了「停滞 > 14 天」）。
16. `App.vue:291` `isFlushPage` 定义后从未使用。
17. 切空间时会丢 `project`（刻意设计并写了注释），但用户只是想看「空间 B 有什么」时项目被悄悄换掉。

## Questions to Consider

1. 「看板」这一层是不是多余的？`/board` 同时是「项目档案（概览）」「工单流转（看板）」「工单对账（表格）」，每件事只做到 70%。
2. 如果「为什么被打回」必须写下来，为什么「通过」不需要？撤销必须写理由、打回不用写、通过不用写——这三条是不是说反了。
3. 四列等宽是「流程可视化」还是「浪费三分之二屏幕」？状态机是线性的（待处理 → 处理中 → 待确认 → 已关闭），不是并行的。
4. 这张页会不会正在变成两个产品？参考图（板栗）和产品原则（事实、留痕、口径冻结）冲突时谁说了算——要不要在 DESIGN.md 写死一条「参考图只借布局，不借名词」。

---
name: you.zi
description: 研发过程管理 —— 把散在群聊里的研发事实，落成可追溯、可纠错、可对账的台账
colors:
  canvas: "#f4f5f7"
  ground: "#ffffff"
  surface: "#f9fafb"
  layer: "#f1f2f4"
  line-soft: "#f0f1f4"
  line: "#e8eaed"
  line-strong: "#d5d7d9"
  ink: "#16181d"
  ink-soft: "#313435"
  ink-faint: "#525659"
  ink-ghost: "#656a6d"
  accent: "#006b9e"
  accent-hover: "#005a86"
  accent-subtle: "#ebf6fc"
  accent-soft: "#cfe8f4"
  state-idle: "#8b8b8b"
  state-active: "#4f5fd6"
  state-pending: "#b26b00"
  state-done: "#3c8c4e"
  state-danger: "#de3131"
  status-idle-fg: "#475467"
  status-idle-bg: "#f0f2f5"
  status-active-fg: "#3f4bbb"
  status-active-bg: "#eef0fd"
  status-pending-fg: "#975b00"
  status-pending-bg: "#fbf1e1"
  status-done-fg: "#2f7a3f"
  status-done-bg: "#e9f4ec"
  danger: "#d03050"
  danger-strong: "#b42318"
  danger-soft: "#fef3f2"
  warning: "#975b00"
  success: "#2f7a3f"
  tag-warning-fg: "#975b00"
  tag-warning-bg: "rgba(178, 107, 0, 0.15)"
  tag-error-fg: "#b91c3c"
  tag-error-bg: "rgba(208, 48, 80, 0.12)"
  tag-success-fg: "#347a44"
  tag-success-bg: "rgba(60, 140, 78, 0.12)"
  tag-info-fg: "#006b9e"
  tag-info-bg: "rgba(0, 107, 158, 0.12)"
  tag-default-fg: "#313435"
  tag-default-bg: "rgba(60, 63, 64, 0.08)"
typography:
  page-title:
    fontFamily: "'Inter Variable', 'Inter', ui-sans-serif, system-ui, 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: "1.25rem"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "-0.02em"
  kpi-value:
    fontFamily: "'Inter Variable', 'Inter', ui-sans-serif, system-ui, 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: "1.5rem"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "-0.02em"
    fontFeature: "'tnum'"
  section-title:
    fontFamily: "'Inter Variable', 'Inter', ui-sans-serif, system-ui, 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 600
    lineHeight: 1.4
  body:
    fontFamily: "'Inter Variable', 'Inter', ui-sans-serif, system-ui, 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: "0.875rem"
    fontWeight: 450
    lineHeight: 1.5
  label:
    fontFamily: "'Inter Variable', 'Inter', ui-sans-serif, system-ui, 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 500
    lineHeight: 1.4
  caption:
    fontFamily: "'Inter Variable', 'Inter', ui-sans-serif, system-ui, 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.5
  micro:
    fontFamily: "'Inter Variable', 'Inter', ui-sans-serif, system-ui, 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: "0.6875rem"
    fontWeight: 600
    lineHeight: 1.4
  mono:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: "0.01em"
rounded:
  control: "6px"
  panel: "8px"
  card: "10px"
  pill: "999px"
spacing:
  gap-4: "0.25rem"
  gap-6: "0.375rem"
  gap-8: "0.5rem"
  gap-10: "0.625rem"
  gap-12: "0.75rem"
  gap-14: "0.875rem"
  gap-16: "1rem"
  gap-18: "1.125rem"
  gap-20: "1.25rem"
  gap-24: "1.5rem"
  gap-32: "2rem"
  gap-40: "2.5rem"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.ground}"
    rounded: "{rounded.control}"
    height: "1.75rem"
    padding: "0 0.75rem"
    typography: "{typography.label}"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
    textColor: "{colors.ground}"
    rounded: "{rounded.control}"
    height: "1.75rem"
    padding: "0 0.75rem"
    typography: "{typography.label}"
  button-secondary:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "1.75rem"
    padding: "0 0.75rem"
    typography: "{typography.label}"
  button-secondary-hover:
    backgroundColor: "{colors.layer}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "1.75rem"
    padding: "0 0.75rem"
    typography: "{typography.label}"
  button-ghost:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink-soft}"
    rounded: "{rounded.control}"
    height: "1.75rem"
    padding: "0 0.5rem"
    typography: "{typography.label}"
  input:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "1.75rem"
    padding: "0 0.5rem"
    typography: "{typography.label}"
  card:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "1rem 1.25rem"
  board-card:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "0.75rem"
  status-pill-done:
    backgroundColor: "{colors.status-done-bg}"
    textColor: "{colors.status-done-fg}"
    rounded: "{rounded.pill}"
    height: "22px"
    padding: "0 9px"
    typography: "{typography.caption}"
  segment-active:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink}"
    rounded: "5px"
    height: "24px"
    padding: "0 9px"
    typography: "{typography.label}"
  nav-item-active:
    backgroundColor: "{colors.layer}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "32px"
    padding: "0 8px"
    typography: "{typography.label}"
  kpi:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "0.75rem 0.875rem"
---

# Design System: you.zi

## Overview

**Creative North Star: "安静的台账"（The Quiet Ledger）**

这是一个记账的地方，不是仪表盘。白纸落在冷灰桌面上，发丝线把层次分开，阴影薄到几乎看不见——所有视觉预算都留给文字本身：谁的、什么时候、第几轮、被打回几次。界面不替人下结论，长得也不该替人下结论。

颜色只有两处出声。一个是唯一的冷蓝强调色，给主操作、选中项和焦点环；另一个是状态色，只由 6px 小圆点和 22px 高的浅底药丸承载，从不铺成大色块。剩下的全是灰：四级墨色写正文，三级线色分层次，四层地面（画布 / 白纸 / 浅面 / 层）承担全部的空间关系。

密度按桌面工具来：控件 28px 高，正文 14px，表格行高 40px，看板四列等宽铺满可视区。字号、间距、控件高度全部走 rem，用户把浏览器字号调大时整页跟着长，不会把字裁掉。中文优先，数字一律等宽（tabular-nums），刷新时不会左右跳。

**Key Characteristics:**
- 四层地面：冷灰画布之上是白纸，白纸之上是浅面与层；层次靠 1px 发丝线，不靠阴影
- 唯一强调色（冷蓝），一屏露面不超过三处
- 状态只由小圆点、浅底药丸、1px 边框承载，不铺大面
- 控件 28px、正文 14px、表格行高 40px；全部 rem，随用户字号缩放
- 等宽数字、等宽编号、四级墨色文字；从不使用纯黑
- 圆角克制：控件 6px、面板与弹窗 8px、卡片与看板分区 10px
- 动效 150–200ms 的强 ease-out，只改颜色/透明度与 ≤2px 位移

## Colors

冷灰地面上只有一支冷蓝；其余全是灰阶与三组状态色。

### Primary
- **Nocturne Blue（深海蓝）** accent: 主按钮的实心底、当前页签的下划线、输入框聚焦边框、键盘焦点环、强调的 KPI 数字、看板卡标题 hover。
- **Nocturne Deep** accent-hover: 主按钮 hover 与按压。比 accent 深一档，不换色相。
- **Nocturne Mist** accent-subtle / **Nocturne Veil** accent-soft: 说明条底色与边框、头像底色、看板工具按钮的「已开启」态、下拉选中项底色。

### Neutral
- **Carbon Ink（墨）** ink: 页面标题、卡片标题、正文主色、选中态文字。
- **Slate Ink** ink-soft: 次要文字、侧栏未选中项、表单控件默认文字、面板说明。
- **Ash Ink** ink-faint: 三级文字、页签未选中态、表格列头文字。
- **Stone Ink** ink-ghost: 元信息、时间戳、计数、占位符、空状态说明。它是可读性的下限——四级墨色里最浅的一个，仍满足 4.5:1。
- **Paper White** ground: 卡片、面板、弹窗、输入框、侧栏的底。
- **Cool Canvas** canvas: 整页的地面，也是侧栏之外所有空隙的颜色。
- **Faint Surface** surface: 表行 hover 底、空状态图标底。
- **Mist Layer** layer: 看板列的底、分段控件的底、行内代码底、头像底。
- **Hairline** line / **Hairline Strong** line-strong / **Hairline Soft** line-soft: 三级线。line 用于卡片、面板、表格行；line-strong 用于控件描边与可拖拽提示；line-soft 用于看板列边界与弹窗头底分隔。

### Tertiary
- **Idle Grey, Active Indigo, Pending Amber, Done Green, Alert Red** state-*: 只做 6px 圆点，不用作正文色。
- **Status Pill 四组** status-*-fg / status-*-bg: 状态药丸的文字与浅底，四组各自 ≥4.5:1。
- **Tag 五组** tag-warning / tag-error / tag-success / tag-info / tag-default: 优先级、严重度、提示条的浅底 + 深字 + 1px 同色系边框。

### Named Rules
**The One Voice Rule（单声部）.** 一屏之内强调色露面不超过三处：一个主操作、一个选中态、一个焦点环。第二处蓝色出现时，先问它是不是真的在主操作。

**The No Color Field Rule（不铺色块）.** 状态色永远不铺满容器。它只出现在 6px 圆点、22px 药丸、1px 边框与图标底色里。整列变红是禁止的，红色只用来数数。

**The Two Greys Rule（不并两套灰）.** 墨色只有四级、线色只有三级。需要新的一档灰时，先确认现有四档是不是没被用对——同屏出现两套相近的灰就是 bug。

## Typography

**Display Font:** Inter Variable（回退 ui-sans-serif / system-ui / PingFang SC / Microsoft YaHei）
**Body Font:** 同 Display（中文字形落到 PingFang SC / 微软雅黑）
**Label/Mono Font:** ui-monospace, SFMono-Regular, Menlo

**Character:** 克制的无衬线单一家族。Inter 变量字重 450 让中文回退时字重不至于太粗；标题收紧字距（-0.02em）把一屏幕文字压住，正文靠行高（1.5）喘气。

所有字号都以 rem 写，16px 基准下：11 / 12 / 13 / 14 / 15 / 20 / 24 / 26。

### Hierarchy
- **Page Title**（page-title，20px / 600 / 1.3 / 字距 -0.02em）：每页页头一句，落在一行，右边是操作区。
- **KPI Value**（kpi-value，24px / 600 / 1.25 / 等宽数字）：页面顶部数字概览条里的数。
- **Section Title**（section-title，15px / 600 / 1.4）：Tab 内小节、弹窗标题、卡片标题。
- **Body**（body，14px / 450 / 1.5）：表格正文、弹窗正文、看板卡片标题与正文。
- **Label**（label，13px / 500）：侧栏导航、按钮、输入框文字、看板列头、页签。
- **Caption**（caption，12px / 400 / 1.5）：说明、时间戳、药丸文字、字段标签、空状态说明。
- **Micro**（micro，11px / 600）：头像首字母、编号徽标、来源图标的角标、分组标题。
- **Mono**（mono，12px / 字距 0.01em）：编号、会话 Cookie 名、字段名等行内代码。

### Named Rules
**The Rem Rule（rem 写到底）.** 字号、间距、控件高度都写 rem。只有两样东西写 px：44px 命中区、24px 关闭按钮——它们是物理尺寸，不随字号缩放。

**The Tabular Rule（数字等宽）.** 任何会变的数字加 tabular-nums：KPI、计数、编号、时间、列里的数。

## Layout

桌面工具布局：左侧 240px 白色侧栏（品牌区 52px + 导航 + 底部身份行），右侧是冷灰画布上的内容区。侧栏与内容同用白底，靠 1px 发丝线分开。

页面内容一律以**页头**开头：20px 标题 + 12px 一句说明在左，操作区在右，底部一条发丝线（sub 与标题间距 4px，页头下间距 20px）。页头之下是内容：数字概览条 → 筛选条 → 表格 / 看板。

间距刻度 2px 步进，常用档位 4 / 6 / 8 / 10 / 12 / 14 / 16 / 18 / 20 / 24 / 32 / 40。同一视觉单元全站只用一个档（筛选与表单条统一 12，卡片内边距统一 16–20，弹窗内边距 16×20）。

看板：四列等宽网格（列间 12px），宽度不够（≤1180px）时退回横向滚动的 flex，每列固定 264px。列底是 Mist Layer，卡片是白纸，列内卡片间 8px。

表格：白面板（10px 圆角 + 发丝线），行高 40px，单元格左右 12px、上下 10px，表头 12px 灰字配底部发丝线。表格贴边，不留内衬。

断点：760px 以下页头折行；1180px 以下看板横滚；640px 以下工具条控件各自占满一行；560px 以下弹窗两列表单落成单列。

## Elevation & Depth

**扁平为底，浮层才抬。** 层次主要靠四层地面 + 1px 发丝线，而不是阴影。白纸面板上只挂一层极浅的两段阴影（3–5% 的黑），肉眼几乎看不见，作用是把白纸从冷灰画布上「贴」起来。

真正的抬升只发生在两种状态：卡片 hover（换成更宽的影子）、弹窗与下拉（大的体量阴影）。弹窗背后用 42% 的墨色蒙层，不用模糊。

### Shadow Vocabulary
- **Panel**：面板、白卡、看板卡片的静态阴影（两层、3–5% 墨色）
- **Card Hover**：看板卡片、可点卡片 hover 时（更宽一点、仍极浅）
- **Popover**：弹窗、下拉、被拖起的卡片
- **Segment**：分段控件里被选中的那一格（1px 深度的硬边阴影）
- **Focus Ring**：输入框与选择器的聚焦光晕（3px 强调色 16%）

### Named Rules
**The Flat-By-Default Rule（默认不抬）.** 静态内容不靠阴影分层。阴影只在 hover、浮层、聚焦三种状态下出现；除此之外加阴影，说明层次没用线分清楚。

## Shapes

圆角克制，按「体量」分档：控件 6px（按钮、输入、下拉、菜单项、行内代码），面板与弹窗 8px（卡片面板、下拉面板、分段控件外框），卡片与看板分区 10px（KPI 卡、表格面板、白卡、看板列、看板卡片），药丸 999px（状态、优先级、计数徽标、头像）。

描边一律 1px。可点区域的描边用 Hairline Strong，非交互容器的描边用 Hairline。虚线（1px）只用于「把卡片拖到这里」这类占位提示。

命中区与视觉尺寸分离：视觉上仍是 28px 的按钮、16px 的勾选框、18px 的关闭按钮，可点范围由伪元素撑到 ≥44×44（关闭按钮与勾选框 24×24）。视觉尺寸不为了命中区变形。

## Components

### Buttons
- **Shape:** 6px 圆角，28px 高，最小宽 48px，13px/500 字。
- **Primary:** 实心强调色 + 白字，全屏唯一的实心色块。
- **Secondary:** 白底 + Hairline Strong 描边 + 主墨色文字；hover 底变 Mist Layer，不换描边色。
- **Ghost / Text:** 无底无框，Hairline 上一档的灰字，hover 才出浅底。
- **Hover / Focus:** 150ms ease-out 只改颜色与描边；focus-visible 出 2px 强调色 outline（offset 2px）；按压时 scale(0.98)，不位移。

### Inputs / Fields
- **Style:** 白底、1px Hairline Strong、6px 圆角、28px 高、13px 字。
- **Focus:** 边框换成强调色 + 3px 强调色 16% 光晕。
- **Error:** 边框换错误色 + 3px 错误色 14% 光晕，字段下方 12px 错误提示（深红字）。
- **Label:** 12px 灰字在控件上方 4px；必填用标签后红星，可选写「（可选）」后缀——两者都不进占位符。

### Chips / Pills
- **Status Pill:** 999px 药丸，22px 高，左右 9px，12px/500；浅色底 + 同色系深字，四组状态各一对。
- **Priority Pill:** 同尺寸，5 组浅底 + 深字 + 1px 同色系边框；P0 红 / P1 橙 / P2 蓝 / P3 灰。
- **Count Badge:** 999px，最小 26px 宽、22px 高，等宽数字；计数为 0 时用灰底灰字，有风险才换语义色。

### Cards / Containers
- **Corner Style:** 卡片与看板列 10px，面板 8px。
- **Background:** 一律白纸；看板列是 Mist Layer。
- **Shadow Strategy:** 见 Elevation——静态只有 Panel 一层极浅影。
- **Border:** 1px Hairline。
- **Internal Padding:** 白卡 16×20，看板卡片 12，KPI 卡 12×14。

### Navigation
- **侧栏:** 240px 白底，右侧 1px Hairline；品牌区 52px 高（28px 图标 + 两行字）。
- **菜单项:** 32px 高，左右 8px 外边距，6px 圆角，13px/500；选中态是中性浅底 + 主墨色文字（不是蓝底也不是左侧蓝条），hover 是更浅的中性底。
- **组标题:** 11px/500，字距 0.06em，Stone Ink。
- **底部身份行:** 28px 圆形头像 + 姓名/角色两行；下方一行 ghost 小按钮（用法说明 / 退出登录）。
- **页签:** 13px/500，未选中 Ash Ink，选中强调色 + 2px 底部强调条。

### Segmented Control
- 外层 Mist Layer 底 + 6px 圆角 + 1px Hairline，内边距 1px；选中格白纸 + 硬边浅阴影；每格 24px 高。

### KPI Strip
- `auto-fit` 网格，最小列宽 148px，间距 12px。每格白纸 + 发丝线 + 10px 圆角：12px 灰标签、24px 等宽数字、12px 灰副说明。

### Board Card
- 白纸 + 1px Hairline + 10px 圆角 + 12px 内边距，卡片间 8px。头部一行 12px 灰元信息（编号用等宽字），标题 14px/600，下面是 12px 元信息行与常驻可见的动作按钮（不 hover 才浮出）。动作按钮 26px 高、12px 字，hover 变强调色浅底。

### Page Head
- 见 Layout。它取代了旧版 26px 大标题 hero——工具页的顶栏不是落地页的首屏。

### Table Panel
- 白面板包一张表：行高 40px、行 hover 换 Faint Surface、组行用 Mist Layer 底 + 上下发丝线。单元格里的副信息 11px 灰字占第二行。

## Do's and Don'ts

### Do:
- **Do** 用 `--pm-*` 的 CSS 变量取色、取圆角、取间距；`plane.css` 是唯一 token 出处，新值先定义成 token 再用。
- **Do** 让状态同时有颜色和文字：圆点/药丸旁边永远有状态名，颜色不单独传意。
- **Do** 把数字设为等宽（tabular-nums）。
- **Do** 让所有可点元素在键盘焦点下看得见（2px 强调色 outline，offset 2px）。
- **Do** 用 `.pm-page-head` 的页头结构收住每页的第一屏：标题 + 一句说明 + 右侧操作 + 底部发丝线。
- **Do** 命中区靠伪元素撑大，视觉尺寸不动。

### Don't:
- **Don't** 铺大色块：整列、整卡、整行不铺状态色或强调色。
- **Don't** 在 `.vue` 里写色值——静态检查（`scripts/ui_design_audit.py` D04）会拒绝。
- **Don't** 造第二套灰、第二套圆角、第二套阴影；同一视觉单元在全站只用一档间距。
- **Don't** 用 26px 大标题 + 一大块留白做页面头（那是旧后台模板的 hero）。
- **Don't** 让动作只在 hover 时出现（触屏点不到，鼠标用户也多点一次心智）。
- **Don't** 把字号、间距、控件高度写死 px（除了 44px 命中区与 24px 关闭按钮这两个物理尺寸）。
- **Don't** 给静态内容加阴影来分层。
- **Don't** 用纯黑，用 Carbon Ink。

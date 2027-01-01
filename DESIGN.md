---
name: you.zi
description: 研发过程管理 —— 把散在群聊里的研发事实，落成可追溯、可纠错、可对账的台账
colors:
  base: "#f3f5f9"
  panel: "#fafbfd"
  card: "#ffffff"
  raised: "#ffffff"
  well: "#e9edf4"
  hover: "#e6ebf3"
  active: "#d9e1ee"
  sunken: "#dfe5ee"
  ink: "#0c1017"
  ink-soft: "#2a313c"
  ink-faint: "#4d5765"
  ink-ghost: "#5a6575"
  line: "#dfe4ec"
  line-strong: "#c6cfdb"
  line-subtle: "#eaeef4"
  line-emphasis: "#9aa8ba"
  accent: "#1a56f0"
  accent-hover: "#1347d0"
  accent-tint: "#e8efff"
  accent-tint-strong: "#d3e0ff"
  accent-on-tint: "#1347d0"
  on-accent: "#ffffff"
  state-idle: "#8b95a3"
  state-active: "#3d4fe0"
  state-pending: "#c26a00"
  state-done: "#2a8a45"
  state-danger: "#d92d4b"
  danger: "#c81e3f"
  danger-strong: "#a81937"
  danger-tint: "#fdecef"
  warning: "#8a4b00"
  warning-tint: "#fdf1df"
  success: "#1f6a33"
  success-tint: "#e5f5ea"
  brand-1: "#0d1b3e"
  brand-2: "#132a66"
  brand-3: "#1a3f9c"
  brand-4: "#2456d6"
  brand-warm: "#ff8a2a"
  brand-rose: "#ff4d8d"
  brand-violet: "#7a4dff"
  sider-bg: "#0d1b3e"
  sider-fg: "#ffffff"
  sider-fg-soft: "#c9d8f7"
  sider-fg-faint: "#93a4c9"
  sider-line: "rgb(255 255 255 / 0.09)"
typography:
  page-title:
    fontFamily: "'Geist Variable', 'Geist', ui-sans-serif, system-ui, 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: "1.625rem"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "-0.025em"
  stat-lg:
    fontFamily: "'Geist Variable', ui-sans-serif, system-ui, 'PingFang SC', sans-serif"
    fontSize: "2.125rem"
    fontWeight: 600
    lineHeight: 1.15
    letterSpacing: "-0.02em"
    fontFeature: "'tnum'"
  stat:
    fontFamily: "'Geist Variable', ui-sans-serif, system-ui, 'PingFang SC', sans-serif"
    fontSize: "1.5rem"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-0.02em"
    fontFeature: "'tnum'"
  card-title:
    fontFamily: "'Geist Variable', ui-sans-serif, system-ui, 'PingFang SC', sans-serif"
    fontSize: "1rem"
    fontWeight: 600
    lineHeight: 1.4
  body:
    fontFamily: "'Geist Variable', ui-sans-serif, system-ui, 'PingFang SC', sans-serif"
    fontSize: "0.875rem"
    fontWeight: 450
    lineHeight: 1.5
  label:
    fontFamily: "'Geist Variable', ui-sans-serif, system-ui, 'PingFang SC', sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 500
    lineHeight: 1.45
  caption:
    fontFamily: "'Geist Variable', ui-sans-serif, system-ui, 'PingFang SC', sans-serif"
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.5
  micro:
    fontFamily: "'Geist Variable', ui-sans-serif, system-ui, 'PingFang SC', sans-serif"
    fontSize: "0.6875rem"
    fontWeight: 600
    lineHeight: 1.4
  mono:
    fontFamily: "'Geist Mono Variable', ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: "0.01em"
rounded:
  control: "0.5rem"
  card: "0.75rem"
  panel: "1rem"
  pill: "999px"
spacing:
  scale: "Tailwind 的 rem 刻度（p-4 = 1rem，随用户字号缩放）；tokens.css 不另定义间距变量"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
    rounded: "{rounded.control}"
    height: "1.75rem"
    padding: "0 0.75rem"
    typography: "{typography.label}"
  button-secondary:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "1.75rem"
    padding: "0 0.75rem"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.ink-soft}"
    rounded: "{rounded.control}"
    height: "1.75rem"
    padding: "0 0.5rem"
  button-danger:
    backgroundColor: "{colors.danger}"
    textColor: "{colors.on-danger}"
    rounded: "{rounded.control}"
    height: "1.75rem"
    padding: "0 0.75rem"
  input:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "1.75rem"
    padding: "0 0.625rem"
    typography: "{typography.label}"
  card:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "1rem 1.25rem"
  kpi:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "0.875rem 1rem"
  filter-bar:
    layout: "flex + wrap；竖排形态标签在上控件在下，compact 形态标签在左控件在右"
    gap: "0.75rem 1rem（compact 0.5rem 0.625rem）"
    labelColor: "{colors.ink-ghost}"
    labelSize: "{typography.label}"
  page-head-title:
    textColor: "{colors.ink}"
    typography: "{typography.page-title}"
    marker: "左侧 3px 品牌色竖条（brand-warm → brand-rose → brand-violet）"
---

# Design System: you.zi

## Overview

**Creative North Star: 「Bold 台账」—— 光是状态，不是装饰**

这个产品记的是**事实**：谁的、什么时候、第几轮、被打回几次。所以界面的主体永远是密集的行与表格，
不是卡片堆叠。上一版（「安静的台账」）把这条做对了，但做过头成了「平」：整屏没有一处有纵深或光，
干净得像一张没渲染完的稿子。

这一版换的是**分层模型 + 光感 + 品牌色**，不是换几个色值：

- 表面按「离用户多远」分八档，**越靠近用户越亮**；中性层靠底色深浅分层，不靠阴影。
- 唯一强调色是电光蓝（亮 `#1a56f0` / 暗 `#6ea0ff`），只给主操作、选中项、焦点与光。
- **光是状态，不是装饰**：聚光与描边辉光只在指针经过时出现，落在卡片与指标上，**不落数据行**。
- 品牌五色（橙 → 粉 → 紫 → 蓝，取自 logo）只给**没有数据的画面**（登录页、空状态、404），
  不进控件、不进表格。

密度按桌面工具来：控件 28px 高，正文 14px，表格行高 40px。字号、间距、控件高度全部走 rem，
用户把浏览器字号调大时整页跟着长。中文优先，数字一律等宽（tabular-nums），刷新时不会左右跳。

**Key Characteristics:**
- 八档表面，靠底色深浅分层；阴影只在 hover / 浮层 / 聚焦出现
- 唯一强调色（电光蓝），一屏露面不超过三处
- 状态色只由 6px 圆点与 22px 药丸承载，从不铺成大色块
- 聚光 + 描边辉光是状态；玻璃只给 chrome，数据表面必须不透明
- 控件 28px、正文 14px、表格行高 40px；全部 rem
- 等宽数字；从不使用纯黑
- 圆角：控件 8px、卡片 12px、面板与浮层 16px
- 动效 120–220ms 的强 ease-out，只改 transform / opacity

## Colors

### Primary
- **Electric Blue** accent: 主按钮的实心底、当前页签的下划线、输入框聚焦边框、键盘焦点环、
  选中态、聚光与描边辉光的色源。
- **Electric Deep** accent-hover: 主按钮 hover 与按压。比 accent 深一档，不换色相。
- **Electric Mist** accent-tint / **Electric Veil** accent-tint-strong: 说明条底色、头像底色、
  下拉选中项底色、侧栏选中项底色。

**为什么有 accent-on-tint**：accent 压自己的浅底（tint）只有 4.66:1，不到 AA。
单独一档加深同色相（`#1347d0`）：压 tint 6.42:1、压 tint-strong 5.59:1、压白 7.39:1。
**不是**把 accent 改深 —— 主按钮与焦点环要保持鲜亮。

### Neutral
- **Ink / Ink Soft / Ink Faint / Ink Ghost**：四级墨色，从不纯黑。ghost 在最深的 sunken 上仍 4.67:1。
- **八档表面** base → panel → card → raised → well → hover → active → sunken。
- **四级线** line / line-strong / line-subtle / line-emphasis。line 系列是分隔线（不要求 3:1），
  emphasis 用于控件描边。

### Tertiary
- **Idle / Active / Pending / Done / Danger** state-*: 只做 6px 圆点，不做正文色。
- **Pill 五组** pill-{idle,active,pending,done,danger}-{fg,bg}: 文字压自己的浅底全部 ≥5.6:1。

### Brand
- **brand-1 … brand-4**（深蓝渐变）+ **brand-warm / brand-rose / brand-violet**（logo 的暖色三档）：
  只给登录页品牌面、空状态、404。品牌面是**深底浅字**，两个主题下都是（它是一块独立的品牌面，
  不跟页面的明暗）；最浅一档 `#2456d6` 上白字 6.22:1。

### Named Rules
**The One Voice Rule（单声部）.** 一屏之内强调色露面不超过三处：一个主操作、一个选中态、一个焦点环。

**The No Color Field Rule（不铺色块）.** 状态色永远不铺满容器。它只出现在 6px 圆点、22px 药丸、
1px 边框与图标底色里。整列变红是禁止的，红色只用来数数。

**The Glass Boundary Rule（玻璃边界）.** 背后有几百行字的表面（表格、列表、看板列、统计卡）
**必须不透明**；玻璃与动效背景只给控件层（侧栏、顶栏、浮层、筛选器）。
`backdrop-filter` 铺在滚动容器上会持续重绘。

**The Light Is State Rule（光是状态）.** 聚光与描边辉光只在指针经过时出现，落在卡片与指标上。
它们表达「你在这里」，不是给静止的界面加装饰。不落数据行 —— 一屏 500 行时每帧代价 ×500。

## Typography

**Display / Body:** Geist Variable（回退 ui-sans-serif / system-ui / PingFang SC / Microsoft YaHei）
**Mono:** Geist Mono Variable（编号、代码）

**Character:** 单一无衬线家族。`font-synthesis: none` —— PingFang SC 只有 Regular/Medium/Semibold，
合成出来的粗体会糊。标题收紧字距（-0.025em），正文靠行高 1.5 喘气。

所有字号都以 rem 写，16px 基准下：11 / 12 / 13 / 14 / 15 / 16 / 18 / 24 / 26 / 34。

### Hierarchy
- **Page Title**（26px / 600 / 1.25 / -0.025em）：每页页头一句。
- **Stat Large**（34px / 600 / 1.15 / 等宽）：Bento 主指标。
- **Stat**（24px / 600 / 1.2 / 等宽）：KPI 卡的数字。
- **Card Title**（16px / 600 / 1.4）：Tab 内小节、弹窗标题、卡片标题。
- **Body**（14px / 450 / 1.5）：表格正文、弹窗正文、看板卡片标题与正文。
- **Label**（13px / 500 / 1.45）：侧栏导航、按钮、输入框文字、看板列头、页签。
- **Caption**（12px / 400 / 1.5）：说明、时间戳、药丸文字、字段标签、空状态说明。
- **Micro**（11px / 600 / 1.4）：头像首字母、编号徽标、分组标题。
- **Mono**（12px）：编号、会话 Cookie 名、字段名等行内代码。

### Named Rules
**The Rem Rule（rem 写到底）.** 字号、间距、控件高度都写 rem。只有两样东西写 px：
44px 命中区、24px 关闭按钮 —— 它们是物理尺寸，不随字号缩放。

**The Tabular Rule（数字等宽）.** 任何会变的数字加 tabular-nums：KPI、计数、编号、时间、列里的数。

## Layout

桌面工具布局：左侧 15rem 侧栏（玻璃 chrome + 顶部一束品牌光）+ 右侧内容区（页面地 + 环境光）。

页面内容一律以**页头**开头（`.yz-page-head`）：标题 + 一句说明在左，操作区在右。页头之下是内容：
数字概览条 → 筛选条 → 表格 / 看板。

**间距只有一套**：Tailwind 的 rem 刻度（`p-4` = 1rem）。tokens.css **不**定义 `--yz-gap-*` ——
两套间距刻度迟早会漂。

看板：四列等宽网格（列间 12px），宽度不够（≤1180px）时退回横向滚动的 flex，每列固定 264px。
表格：卡片面板（12px 圆角 + 发丝线），行高 40px，单元格左右 12px、上下 10px，表头 12px 灰字。

断点：900px 以下侧栏收成抽屉；760px 以下页头折行；1180px 以下看板横滚；640px 以下工具条控件各自占满一行；
560px 以下弹窗两列表单落成单列。

## Elevation & Depth

**扁平为底，浮层才抬。** 层次主要靠八档表面 + 1px 发丝线，而不是阴影。

真正的抬升只发生在三种状态：卡片 hover（换成更宽的影子 + 1px 位移）、弹窗与下拉（大体量阴影）、
输入框聚焦（3px 强调色光晕）。弹窗背后用 46% 的墨色蒙层，不用模糊。

### Shadow Vocabulary
- **Card**：卡片、面板、表格面板的静态阴影（两层、4–7% 墨色）
- **Card Hover**：可点卡片 hover 时（更宽一点）
- **Popover**：弹窗、下拉、被拖起的卡片、吐司
- **Glow**：主按钮自带的强调色辉光（`0 8px 24px -8px`）
- **Focus Ring**：输入框与选择器的聚焦光晕（3px 强调色 20%）

## Shapes

圆角按「体量」分档：控件 8px（按钮、输入、下拉、菜单项），卡片 12px（KPI 卡、表格面板、看板卡片、
看板列），面板与浮层 16px（弹窗、登录外壳），药丸 999px（状态、优先级、计数徽标、头像）。

描边一律 1px。可点区域的描边用 line-strong，非交互容器的描边用 line。

命中区与视觉尺寸分离：视觉上仍是 28px 的按钮、16px 的勾选框、24px 的关闭按钮，
可点范围由伪元素撑到 ≥44×44（关闭按钮与勾选框 24×24）。视觉尺寸不为了命中区变形。

## Components

### Buttons
- **Shape:** 8px 圆角，28px 高，最小宽 48px，13px/500 字。
- **Primary:** 实心强调色 + 强调色之上的文字色 + 一层辉光阴影，全屏唯一的实心色块。
- **Secondary:** 卡片底 + line-strong 描边 + 主墨色文字；hover 底变 hover 档，描边换 emphasis。
- **Ghost:** 无底无框，ink-soft 字，hover 才出浅底。
- **次级入口的做法**：不是加一个「介于 primary 与 secondary 之间的按钮变体」，而是**用 ghost
  + 品牌色文字**，悬停才浮出淡品牌底。登录页的飞书登录就是这么做的：静默时只有飞书标识 +
  品牌色文字，悬停才出淡底。常驻色块（哪怕是淡底 + 描边）在亮色下仍是一整块「色」，
  而面板里唯一的实心按钮应该是展开后的「登录」—— 那个才是主操作。
- **Danger:** 危险实底 + `--yz-on-danger`（深色下是深色字：亮底上白字只有 3.15:1）。
- **Hover / Focus:** 160ms ease-out 只改颜色与描边；focus-visible 出 2px 强调色 outline；
  按压时 `translateY(0.5px)`。

### Inputs / Fields
- **Style:** 卡片底、1px line-strong、8px 圆角、28px 高、13px 字。
- **Focus:** 边框换成强调色 + 3px 强调色 20% 光晕（`focus-within`，容器聚焦即亮）。
- **Error:** 边框换危险色 + 3px 危险色光晕；`aria-invalid` + `aria-describedby` 指向字段下方的错误文案。
- **Label:** 12px 灰字在控件上方；必填用标签后红星（`::after`，不进占位符）。
- **可访问名**：`aria-label` 挂在**真正的 input/textarea 上**，不是外层 div。

### Filter Bar（YzFilterBar）
筛选区是每页都有的东西，必须长得一样。骨架统一走 `YzFilterBar` + `.yz-filter-item`
（标签在上、控件在下），两种形态：

- **竖排（默认）**：标签在上、控件在下。控件少、要让人看清「筛的是什么」。
  用在项目列表、缺陷、个人记录。
- **Compact：** 标签在左、控件在右，同一行。控件多时要省垂直空间 ——
  用在看板上（筛选 + 计数 + 保存视图 + 刷新挤在一起）与通知页的卡片头内筛选。

两种形态在窄屏（<900px）都退化成竖排，控件占满一行。
**Don't** 让各页自己写筛选区 —— 推倒重做之前，看板、项目、缺陷、个人记录各写各的，
标签在上还是在下、间距多大、窄屏怎么换行都不一样，页面之间就没有「一个系统」的感觉。

### Page Head
页面头是每页的第一眼。标题左侧压一道 **3px 品牌色竖条**（橙→粉→紫渐变），
与看板列的序号徽章同一套语言。纯文字标题在一堆面板里认不出来。

**Don't** 把页面头做成 hero（大标题 + 大留白）—— 那是落地页的活。
页面头只负责说清「这是哪一页」和给出本页的主要动作。

### Select
- 不可筛选走 Reka `Select`，可筛选走 `Combobox`（自带按文本过滤，中文按 base sensitivity 匹配）。
- 触发器是原生 `role="combobox"`；**清除按钮是触发器的兄弟**（`<button>` 不能嵌 `<button>`）。
- 触发器上显示的 label 自己算 —— Reka 的 `SelectValue` 从 `optionsSet` 读，而 `optionsSet`
  由未挂载的 Portal 里的 `SelectItem` 注册，首次渲染是空的。
- value 为空字符串的选项映射成内部哨兵再还原（Reka 禁止空字符串 value）。

### Chips / Pills
- **Status Pill:** 999px 药丸，22px 高，12px/500；浅色底 + 同色系深字，五组状态各一对。
- **Priority Pill:** 同尺寸，P0 红 / P1 橙 / P2 蓝 / P3 灰。

### Cards / Containers
- **Corner Style:** 卡片与看板列 12px，弹窗与浮层 16px。
- **Background:** 卡片是 card 档；看板列是 panel 档。
- **Shadow Strategy:** 见 Elevation —— 静态只有 Card 一层极浅影。
- **Border:** 1px line。

### Tables
- **表面:** vxe-table 套在 `.yz-table-panel`（card 底 + 1px line）里，表格自己不画外框。
- **表头:** well 底 + 底边 + 12px/600 ink-soft。表头和数据行同白底时，表格读起来是一块没有层次的平面。
- **操作列固定右侧:** 列宽放不下时，操作列用 `fixed="right"` —— 就地操作入口必须一直可达，
  不该被横向裁在屏幕外。固定列要**不透明底 + 左边缘阴影**（数据表里标准的「下面还有内容」信号）。
- **⚠ 更好的办法是让列放得下:** vxe 的横向滚动条在 fixed 列下出不来
  （CSS 层修 `.vxe-body--x-space` 会让表头与表体错位 —— vxe 的表头同步依赖它自己的滚动元素）。
  所以列宽要按「最常见视口下能全放下」来定：
  可压缩的列用 `min-width`（vxe 在视口变窄时按比例收缩），固定宽度的列按内容长度收窄。
  缺陷表 10 列合计 1272→1038px，通知表 8 列 1172→984px —— 用户不用滚就能看到所有列。
- **⚠ vxe 固定列会把行渲染两份**（主表一份、固定区一份，同一个 `rowid`）：
  按文字筛行会命中 2 份，按 `.vxe-body--row` 计数会翻倍。
  回归脚本用 `ui_testkit.row_action()` / `ui_testkit.row_count()`（都按 rowid 去重）。
- **长文本单行 + 省略号 + 悬浮 title:** vxe 4.x 不支持自适应行高
  （`rowConfig` 只有 `keyField`），行高是 JS 写的 inline `height`，两行内容必被裁。
  全站一个行为，别给某一列开特例。
- **表格里的长文本给「短版 + 完整版」两档:** 短版进格子，完整版进 title。
  通知表的「失败原因」原本存的是 46 字长版，180px 的列装不下，尾部又被固定列盖住
  —— 用户既读不到问题，也点不到「重试」。短版由**服务端**算（`last_error_short`，
  错误码表在服务端，前端不复制一份），长版一个字没删，留在悬浮 title 里。
  不是所有非飞书错误都能这样压：`short_error_hint` 只对带「发送失败」标记的才抽码，
  别的原因（缺接收人、缺 open_id、任意异常）原样给出 —— 那些文本里的数字
  （用户 id、端口号）会被误当成错误码，把真正的失败原因丢掉。

### Navigation
- **侧栏:** 15rem 宽，**深色品牌面**（`--yz-sider-bg` = brand-1 + 三条 radial aurora）——
  侧栏是 chrome 不是数据表面，深色不违反 Glass Boundary Rule，
  而且它把「产品品牌」放到每一屏左边，画面立刻有了锚点。
  两个主题下都是深底浅字（品牌面不跟页面明暗走）：
  白字 6.9:1、次要文字 5.4:1，与登录页品牌栏同一套值。
- **菜单项:** 32px 高，8px 圆角，13px/500；选中态是白 16% 底 + 左侧 2px 品牌暖色竖条。
- **组标题:** 11px/500，字距 0.06em，ink-ghost。
- **底部身份行:** 28px 圆形头像 + 姓名/角色两行；下方一行 ghost 小按钮（用法说明 / 主题 / 退出登录）。
- **页签:** 13px/500，未选中 ink-faint，选中强调色 + 2px 底部强调条（Reka `TabsIndicator` 自带滑动）。

### KPI / Bento
- `auto-fit` 网格（4 张卡含 1 张跨 2 列共 5 格，写死 4 列会排成「3+1」留三格空白）。
- 主指标跨两列、数字用 stat-lg；次指标小卡、用 stat。
- 每格挂聚光与描边辉光（`yz-spotlight` + `yz-glow-edge`），指针位置是状态。
- **数据表面不透明**：卡背后是表格，不用玻璃。
- **顶线是状态的载体**：静态时是一条从强调色淡出的 2px 线（品牌蓝 → 透明），
  悬停 / 选中时才烧成品牌三色渐变（橙 → 粉 → 紫）。
  每张卡都顶着一条彩色渐变会变成一排彩色便利贴（实测很吵）——
  品牌力留给交互瞬间，静态页面保持干净。
  顶线画在 `background-image` 上，不占伪元素：
  `.yz-spotlight` 占了 `::before`、`.yz-glow-edge` 占了 `::after`，
  品牌线再占一个就会把聚光或描边辉光顶掉。
- **数字会滚**：`useRollingNumber` 在值变化时从旧值滚到新值，
  滚动中短暂提亮（`.is-rolling`）。首次不滚 —— 从 0 滚起来像还在加载。
  为什么不引 odometer 库（`@number-flow/vue` 装了但没启用）：
  number-flow 用 shadow DOM 渲染数字，shadow 里的文本不进 `innerText`，
  回归脚本读 KPI 数字会读到空串。

### Board Card
- 卡片底 + 1px line + 12px 圆角 + 12px 内边距，卡片间 8px。
- 头部一行 12px 灰元信息（编号用等宽字），标题 14px/600，下面是元信息行与动作按钮。
- 状态脊线改圆角渐隐；卡片挂聚光与描边辉光。
- **列头序号徽章染状态色**（待处理灰 / 处理中蓝 / 待确认橙 / 已关闭绿）：
  列头一排「1 2 3 4」本来只是序号，上了状态色就变成一条状态光谱 ——
  扫一眼列头就知道这一列是什么状态，和卡片左缘那道脊线是同一套语义。
  状态色只用在徽章（面积小、有边框），不用在列名文字上：
  idle（`#8b95a3`）压白底只有 3.2:1，当标题文字不达 4.5:1。

### Table Panel
- 卡片面板包一张表：行高 40px、行 hover 换 hover 档、组行用 well 底。
- 单元格里的副信息 11px 灰字占第二行。
- 操作列的命中区与视觉尺寸分离（按钮 28px 视觉 / 44px 命中）。

### Motion
- 一条进场曲线 `cubic-bezier(0.16, 1, 0.3, 1)` + 三档时长（120 / 160 / 220ms）；退场单独一条。
- 主体只走 transform / opacity。**列表行与表格行不做逐项入场编排**（一屏 500 行时每帧代价 ×500）。
- 浮层进场用 transition + keyframes，退场**必须**用 keyframes —— Reka 的 Presence 靠
  `animationName` + `animationend` 判定何时卸载，只写 transition 退场动画播不出来。
- `prefers-reduced-motion` 下更少更温和，不是零：颜色 / 透明度反馈保留，位移与缩放去掉。
- **路由切换有交叉淡入**：Vue 的 `<Transition name="yz-page">` 包住 `router-view`，
  旧页 90ms 淡出上移 8px，新页 220ms 淡入下移 10px。
  - `key` 用 `route.path` 不用 `fullPath`：同页改 query（切筛选、切 tab）
    是「同一张页面换了内容」，不该重挂组件（重挂会丢状态并重新拉数据）。
  - **不用 `mode="out-in"`**：那会让旧页完全退场后才装新页，中间有 90ms 空窗 ——
    屏幕上是空白，回归脚本也抓到了（pathname 已变但 `#page-title` 还不存在）。
    默认模式下两页同时在场，新页在上层且不透明，盖住正在淡出的旧页。
  - 为什么不用原生 View Transitions（`document.startViewTransition`）：
    它要求在同一个同步回调里拍到「改之前」「改之后」两个快照，
    而 Vue Router 的页面是动态 import 的，DOM 更新在异步微任务里 ——
    回调返回时新页还没挂上，拍到的「改之后」还是旧页，过渡等于没播。
  - 位移一律用 `translate` 属性而不是 `transform`：transform 会建立新的包含块，
    里面的 `position: sticky` 会相对它而不是滚动区吸顶（看板列头靠 sticky）。
- **不做滚动入场**：区块随滚动淡入对数据表是反模式 —— 用户扫数据时不该等动画。
- **滚动还原等路由过渡结束**：`afterEach` 只记「要还原到哪个视图」，
  真正写 `scrollTop` 的时机是 `<Transition>` 的 `@after-enter`。
  过渡期间新旧两页同时在场（退场页脱离文档流），页面结构是「半成品」，
  这时候算锚点必然算错（实测 top 526 → 停在 246）。

### Overlay
- **浮层在弹窗里要挂进弹窗、按弹窗定位**：portal 到 body 的 fixed 层即使坐标落在弹窗内，
  仍然盖在弹窗内容上（层级更高）。弹窗内的浮层 teleport 到弹窗本体，
  定位策略用 `absolute`（相对弹窗）而不是 `fixed`（相对视口）。
  - 碰撞边界换成弹窗：Reka 的 available-width 按边界算，不换的话面板在弹窗里
    会被撑成整个屏幕的宽（真实发生过）。
  - 边界内缩（`collisionPadding`）只在**溢出**时起作用；面板贴边是 `shift` 的行为，
    要额外用 `margin-top` 往下挪（写在 popper 的 wrapper 上，写在面板上无效 ——
    Reka 的定位 transform 在 wrapper 上）。
  - 面板限高按「触发器到弹窗上下边界里更近的那条」算：面板总在触发器一侧展开，
    按更近的那条算，两种展开方向都不伸出弹窗。内容超高时**日历网格自己滚** ——
    既不伸出弹窗，也不裁掉日格（百分比 `max-height: 100%` 在这里解析不出来，
    面板的包含块高度由内容决定；Reka 的 `size` middleware 还会写 inline
    `max-height`，所以走 CSS 变量 + `!important` 才压得住）。
- **浮层的宽度不跟触发器走**：Reka 的 `--reka-popover-content-available-width`
  在弹窗内取到的是「视口宽」（弹窗是 fixed 全屏容器），`.yz-pop` 的
  `min-width` 会被撑成整屏。日历面板自己定 `width: 19rem`。
- **同 path 不同 query 也要还原**：fullPath 的本意就是「同一 path 下不同 query
  是不同视图」，各自记各自的位置。同 path 时组件不重挂、没有过渡，
  所以在 `afterEach` 里立即还原。
- **带交互元素的入场只淡入不位移**：`enterList` 的 `rise` 选项设为 0 时只有透明度变化。
  元素在动的时候点击会落空 —— 自动化点不到，人手也容易点空。登录页用它。

### Onboarding
- **引导讲流程，不讲按钮在哪**。「左边是导航」这类界面地图是帮助文档的活；
  引导该回答的是「一件事怎么流转、我在里面干什么」。
- 四步：全局模型 → 工单流转 → 你的角色 → 这些活在哪儿干。后两步随登录者角色变。
- **入口列表只列这个角色要先用的几个**，不是把可见菜单抄一遍。管理员能看九个入口，
  列一屏没人看的字等于没列。每个角色在 `onboardingFlow.js` 里声明 `entries`，
  标签与说明仍然取自真实数据（`menuMatrix.js` 的可见性矩阵 + `navigation.js` 的标签）——
  **只列该角色真的看得到的**，列一个菜单里没有的入口等于教用户去找死路。
- **第 3 步的任务落点必须在第 4 步的入口清单里**：任务说「去看板干」，入口清单里就得有看板。
  两步自洽，改一处两处都变。`tests/onboardingFlow.test.js` 断言这件事。
- 聚光只用在最后一步（指向一个导航项），前 3 步是居中卡片：信息量大时聚光会打断阅读。
- **引导说的权限必须与后端代码一致**：写「建项目」之前先看 `services/ledger.py` 的
  `create_project` / `assign_dev`（都是 `perm.is_admin`）。引导说错权限比不说更糟 ——
  用户照着做才发现没权限，比没这段引导更挫败。

## Do's and Don'ts

### Do:
- **Do** 用 `--yz-*` 的 CSS 变量或 Tailwind 的 `@theme inline` 映射类取色；`tokens.css` 是唯一颜色出处。
- **Do** 让状态同时有颜色和文字：圆点/药丸旁边永远有状态名，颜色不单独传意。
- **Do** 把数字设为等宽（tabular-nums）。
- **Do** 让所有可点元素在键盘焦点下看得见（2px 强调色 outline，offset 2px）。
- **Do** 用 `.yz-page-head` 的页头结构收住每页的第一屏：标题 + 一句说明 + 右侧操作。
- **Do** 命中区靠伪元素撑大，视觉尺寸不动。
- **Do** 让光是状态：聚光与描边辉光只在指针经过时出现。
- **Do** 把品牌力留给交互瞬间：静态页面干净，品牌色在悬停 / 选中时才爆发。
- **Do** 让状态色同时出现在两个地方（看板列头徽章 + 卡片脊线），形成可扫读的语义。

### Don't:
- **Don't** 铺大色块：整列、整卡、整行不铺状态色或强调色。
- **Don't** 给每张卡都挂一条彩色顶线 —— 那是一排彩色便利贴，不是品牌感。
- **Don't** 在 `.vue` 里写色值 —— 静态检查（`scripts/ui_design_audit.py` D04）会拒绝。
- **Don't** 造第二套灰、第二套圆角、第二套阴影；间距只用 Tailwind 的 rem 刻度。
- **Don't** 用 26px 大标题 + 一大块留白做页面头（那是旧后台模板的 hero）。
- **Don't** 让动作只在 hover 时出现（触屏点不到，鼠标用户也多点一次心智）。
- **Don't** 把字号、间距、控件高度写死 px（除了 44px 命中区与 24px 关闭按钮这两个物理尺寸）。
- **Don't** 给静态内容加阴影来分层。
- **Don't** 用纯黑，用 Ink。
- **Don't** 把玻璃或动效背景铺在数据表面上（表格、列表、看板列、统计卡）。
- **Don't** 引第二个动效库（GSAP 许可不干净且与 motion-v 手感冲突）。
- **Don't** 把品牌五色用进控件或表格 —— 它只给没有数据的画面。

/**
 * naive-ui 主题覆盖：把 Plane 画布的值灌进组件库。
 *
 * 覆盖的是 naive-ui 的主题变量（不是写死样式），所以按钮/输入框/菜单
 * 仍是库原生的行为（焦点环、禁用态、键盘导航），只是长得像 Plane。
 *
 * 值的唯一出处是 styles/plane.css 的 :root，这里**不抄第二份**：
 * 运行时从 documentElement 读 CSS 变量的实际计算值。
 * 之前这里是手抄的常量，注释写着「JS 里拿不到 CSS 变量，只能再写一份」；
 * 那是不去读的理由，不是读不到的证据，改了 plane.css 不会改这里，
 * 两份值迟早对不上（跟 FollowUps.vue 里另抄一份状态色是同一类问题）。
 *
 * naive-ui 2.45.3 全库没有对主题值做颜色运算（不 mix、不转 RGB），
 * 主题值原样写进 CSS 变量，所以传真实色值与传字面量渲染结果一致。
 */

/**
 * 一次读齐 plane.css 的 :root 变量，避免每个值都触发一次样式计算。
 *
 * 必须在样式已加载后调用（main.js 里 plane.css 的 import 在 App 之前，
 * 顺序是安全的）。读不到就抛错，宁可启动失败，也不要静默退回硬编码色值，
 * 那正是这份文件要消灭的东西。
 *
 * 换行要压成空格：CSS 变量里可以换行（--pm-font 就分了两行），
 * 但 getPropertyValue 会把换行原样带回来，直接塞进 naive-ui 的字体栈
 * 会让值与手写常量不再逐字相等。
 */
function tokens(names) {
  const cs = getComputedStyle(document.documentElement)
  const out = {}
  for (const name of names) {
    const value = cs.getPropertyValue(name).replace(/\s+/g, ' ').trim()
    if (!value) {
      throw new Error(`plane.css 没定义 ${name}：检查 styles/plane.css 是否已加载`)
    }
    out[name] = value
  }
  return out
}

/**
 * 当前主题下重新读一遍 token 并重建 naive-ui 覆盖值。
 *
 * 之前这些值是模块级常量：进程启动时读一次，之后不再变。
 * 深色模式来了以后这就坏了 —— CSS 变量换了值，但 naive-ui 的组件
 * （按钮、输入框、菜单、弹窗）还拿着启动时的亮色值，
 * 于是深色下有一半控件是亮底黑字。
 *
 * 所以改成函数：主题一变就重算。返回的对象结构不变，
 * App.vue 里用 computed 包一层就能跟着切。
 */
export function buildThemeOverrides() {
  const T = tokens(TOKEN_NAMES)
  return buildOverrides(T)
}

const TOKEN_NAMES = [
  '--pm-ground',
  '--pm-canvas',
  '--pm-layer',
  '--pm-sidebar',
  '--pm-ink',
  '--pm-ink-soft',
  '--pm-ink-faint',
  '--pm-ink-ghost',
  '--pm-line',
  '--pm-line-strong',
  '--pm-accent',
  '--pm-accent-hover',
  '--pm-accent-subtle',
  '--pm-on-accent',
  // 错误语义色（global.css 的 --pm-danger），不是严重度状态色
  // --pm-state-danger —— 后者只给 P0 圆点用。之前这里读的是状态色，
  // 两个语义共用一个值，改一个另一个跟着变。
  '--pm-danger',
  '--pm-radius',
  '--pm-radius-lg',
  '--pm-font',
  '--pm-font-mono',
  '--pm-control-h',
  '--pm-text-caption',
  '--pm-text-sm',
  '--pm-text-body',
  '--pm-text-title',
  '--pm-text-card-title',
  '--pm-tag-warning-fg',
  '--pm-tag-warning-bg',
  '--pm-tag-warning-border',
  '--pm-tag-error-fg',
  '--pm-tag-error-bg',
  '--pm-tag-error-border',
  '--pm-tag-success-fg',
  '--pm-tag-success-bg',
  '--pm-tag-success-border',
  '--pm-tag-info-fg',
  '--pm-tag-info-bg',
  '--pm-tag-info-border',
  '--pm-tag-default-fg',
  '--pm-tag-default-bg',
  '--pm-tag-default-border',
  '--pm-warning',
  '--pm-success',
  '--pm-danger-soft',
  // 禁用态的底色与文字色：naive-ui 的 common.inputColorDisabled 是**写死的
  // 亮色** rgb(250,250,252)（见 node_modules/naive-ui/es/_styles/common/light.mjs:150），
  // 它不跟我们的 .dark class 走 —— 深色下禁用态的 n-select / n-input 会是一块白板
  // （实测 rgb(250,250,252)，亮度 0.95，远超深色残块阈值 0.35）。
  // 所以禁用态必须显式覆盖成自己的 token。
  '--pm-surface-well',
  '--pm-shadow-popover',
  '--pm-shadow-focus',
  '--pm-shadow-focus-error',
  '--pm-nav-active-bg',
  '--pm-nav-hover-bg',
]

/**
 * naive-ui 的组件覆盖值。
 *
 * 值的唯一出处是 styles/plane.css 的 :root —— 这里**不抄第二份**：
 * 运行时从 documentElement 读 CSS 变量的实际计算值。
 */
function buildOverrides(T) {
  const GROUND = T['--pm-ground']
  const CANVAS = T['--pm-canvas']
  const LAYER = T['--pm-layer']
  const SIDEBAR = T['--pm-sidebar']
  const INK = T['--pm-ink']
  const INK_SOFT = T['--pm-ink-soft']
  const INK_FAINT = T['--pm-ink-faint']
  const INK_GHOST = T['--pm-ink-ghost']
  const LINE = T['--pm-line']
  const LINE_STRONG = T['--pm-line-strong']
  const ACCENT = T['--pm-accent']
  const ACCENT_HOVER = T['--pm-accent-hover']
  const ACCENT_SUBTLE = T['--pm-accent-subtle']
  const ON_ACCENT = T['--pm-on-accent']
  const DANGER = T['--pm-danger']
  const RADIUS = T['--pm-radius']
  const RADIUS_LG = T['--pm-radius-lg']
  const FONT = T['--pm-font']
  const FONT_MONO = T['--pm-font-mono']
  const CONTROL_H = T['--pm-control-h']
  const TEXT_CAPTION = T['--pm-text-caption']
  const TEXT_SM = T['--pm-text-sm']
  const TEXT_BODY = T['--pm-text-body']
  const TEXT_TITLE = T['--pm-text-title']
  const TEXT_CARD_TITLE = T['--pm-text-card-title']
  const SHADOW_POPOVER = T['--pm-shadow-popover']
  const SHADOW_FOCUS = T['--pm-shadow-focus']
  const NAV_ACTIVE = T['--pm-nav-active-bg']
  const NAV_HOVER = T['--pm-nav-hover-bg']
  /**
   * 禁用态底色：凹槽档（比卡片沉一档）。
   *
   * 必须覆盖：naive-ui 的 `common.inputColorDisabled` 是写死的亮色
   * `rgb(250,250,252)`，它不跟 .dark 走。深色下不覆盖就是一块白板。
   * 用 well 而不是 canvas：禁用控件仍然要在卡片上「凹进去」，不是融进页面地。
   */
  const WELL = T['--pm-surface-well']
  /** 错误态焦点环（与强调色焦点环同一档形状，颜色跟错误语义走） */
  const DANGER_RING = T['--pm-shadow-focus-error']

  /**
   * 控件按钮（默认/次要）：白底、发丝线、6px 圆角、28px 高。
   *
   * naive-ui 的 secondary 默认是灰底（--n-color），Plane 的次要按钮是描边的。
   *
   * 高度来自 --pm-control-h（rem）：字阶已经换成 rem，控件高度跟着走，
   * 用户把字号调大时按钮会一起长高，字不会被 28px 的固定高裁掉。
   */
  const controlCommon = {
    fontSizeMedium: TEXT_SM,
    fontSizeSmall: TEXT_CAPTION,
    heightMedium: CONTROL_H,
    heightSmall: CONTROL_H,
    borderRadiusMedium: RADIUS,
    borderRadiusSmall: RADIUS,
    borderRadiusLarge: RADIUS,
    fontWeight: '500',
  }

  return {
    common: {
      primaryColor: ACCENT,
      primaryColorHover: ACCENT_HOVER,
      primaryColorPressed: ACCENT,
      primaryColorSuppl: ACCENT,
      fontFamily: FONT,
      fontFamilyMono: FONT_MONO,
      fontSize: TEXT_BODY,
      fontWeight: '450',
      borderRadius: RADIUS,
      textColorBase: INK,
      textColor1: INK,
      textColor2: INK_SOFT,
      textColor3: INK_FAINT,
      textColor4: INK_GHOST,
      dividerColor: LINE,
      bodyColor: GROUND,
      cardColor: GROUND,
      modalColor: GROUND,
      popoverColor: GROUND,
      tableColor: GROUND,
      inputColor: GROUND,
      hoverColor: LAYER,
      borderColor: LINE,
      successColor: T['--pm-success'],
      warningColor: T['--pm-warning'],
      errorColor: DANGER,
      infoColor: ACCENT,
      borderRadiusSmall: RADIUS,
      borderRadiusMedium: RADIUS,
      borderRadiusLarge: RADIUS_LG,
      hoverColorDisabled: LAYER,
      // 禁用态：naive-ui 的 common.inputColorDisabled 是写死的亮色
      // rgb(250,250,252)，不跟 .dark 走（深色下是一块白板）。
      // textColorDisabled / placeholderColorDisabled / iconColorDisabled 是
      // 半透明叠加色，在深色下会变成「浅灰压深底」—— 一并换成实色 token。
      inputColorDisabled: WELL,
      textColorDisabled: INK_GHOST,
      placeholderColorDisabled: INK_GHOST,
      iconColorDisabled: INK_GHOST,
      borderColorDisabled: LINE,
      opacityDisabled: '1',
    },
    Card: {
      borderRadius: RADIUS_LG,
      color: GROUND,
      borderColor: LINE,
      titleTextColor: INK,
      titleFontSizeMedium: TEXT_TITLE,
      titleFontWeight: '600',
      paddingMedium: '16px',
      fontSizeMedium: TEXT_BODY,
      actionColor: INK_GHOST,
      closeColorHover: INK_SOFT,
      closeBorderRadius: RADIUS,
    },
    Modal: {
      color: GROUND,
      borderRadius: RADIUS_LG,
      boxShadow: SHADOW_POPOVER,
    },
    Button: {
      ...controlCommon,
      textColor: INK,
      textColorHover: INK,
      textColorPressed: INK_SOFT,
      textColorFocus: INK,
      textColorDisabled: INK_GHOST,
      textColorText: INK,
      textColorTextHover: INK,
      textColorTextPressed: INK_SOFT,
      textColorTextDisabled: INK_GHOST,
      textColorGhost: INK_SOFT,
      textColorGhostHover: INK,
      textColorGhostPressed: INK,
      border: `1px solid ${LINE_STRONG}`,
      borderHover: `1px solid ${LINE_STRONG}`,
      borderPressed: `1px solid ${LINE_STRONG}`,
      borderFocus: `1px solid ${ACCENT}`,
      borderDisabled: `1px solid ${LINE}`,
      // 主按钮的文字色：强调色之上的对比色，不是「地面色」。
      // 亮色下两者都是白；深色下 --pm-ground 是深色卡片色，
      // 拿来当按钮文字就变成深底压深字（实测对比度 1.00:1）。
      textColorPrimary: ON_ACCENT,
      textColorHoverPrimary: ON_ACCENT,
      textColorPressedPrimary: ON_ACCENT,
      textColorFocusPrimary: ON_ACCENT,
      borderPrimary: `1px solid ${ACCENT}`,
      borderHoverPrimary: `1px solid ${ACCENT_HOVER}`,
      borderPressedPrimary: `1px solid ${ACCENT_HOVER}`,
      borderFocusPrimary: `1px solid ${ACCENT}`,
      color: GROUND,
      colorHover: LAYER,
      colorPressed: CANVAS,
      // 聚焦态用强调色本身（Plane 的规则：焦点是「选中」，不是更深一档的蓝）。
      // naive-ui 把 colorFocusPrimary 写死成 primaryColorHover，这里显式覆盖。
      colorFocus: ACCENT_SUBTLE,
      colorFocusPrimary: ACCENT,
      colorHoverPrimary: ACCENT_HOVER,
      colorPressedPrimary: ACCENT_HOVER,
      colorDisabled: GROUND,
      // 次要按钮：白底描边，不填灰
      colorSecondary: GROUND,
      colorSecondaryHover: LAYER,
      colorSecondaryPressed: CANVAS,
      colorTertiary: GROUND,
      colorTertiaryHover: LAYER,
      colorTertiaryPressed: CANVAS,
      opacityDisabled: '0.5',
    },
    Input: {
      borderRadius: RADIUS,
      heightMedium: CONTROL_H,
      heightLarge: CONTROL_H,
      heightSmall: CONTROL_H,
      fontSizeMedium: TEXT_SM,
      fontSizeSmall: TEXT_CAPTION,
      color: GROUND,
      colorFocus: GROUND,
      border: `1px solid ${LINE_STRONG}`,
      borderHover: `1px solid ${LINE_STRONG}`,
      borderFocus: `1px solid ${ACCENT}`,
      borderError: `1px solid ${DANGER}`,
      borderFocusError: `1px solid ${DANGER}`,
      boxShadowFocusError: DANGER_RING,
      boxShadowFocus: SHADOW_FOCUS,
      placeholderColor: INK_GHOST,
      textColor: INK,
      caretColor: ACCENT,
      // 禁用态（见 common 的说明：naive-ui 的默认值不跟 .dark 走）
      colorDisabled: WELL,
      borderDisabled: `1px solid ${LINE}`,
      textColorDisabled: INK_GHOST,
      placeholderColorDisabled: INK_GHOST,
      iconColorDisabled: INK_GHOST,
    },
    InternalSelection: {
      borderRadius: RADIUS,
      heightMedium: CONTROL_H,
      heightSmall: CONTROL_H,
      fontSizeMedium: TEXT_SM,
      fontSizeSmall: TEXT_CAPTION,
      color: GROUND,
      colorActive: GROUND,
      border: `1px solid ${LINE_STRONG}`,
      borderHover: `1px solid ${LINE_STRONG}`,
      borderActive: `1px solid ${ACCENT}`,
      borderFocus: `1px solid ${ACCENT}`,
      boxShadowActive: SHADOW_FOCUS,
      boxShadowFocus: SHADOW_FOCUS,
      boxShadowHover: 'none',
      textColor: INK,
      textColorActive: INK,
      placeholderColor: INK_GHOST,
      // 禁用态：这里没有 borderDisabled 这个键（Selection 不读它），
      // 边框靠 common.borderColorDisabled 走；底色与文字必须自己给。
      colorDisabled: WELL,
      textColorDisabled: INK_GHOST,
      placeholderColorDisabled: INK_GHOST,
      arrowColorDisabled: INK_GHOST,
    },
    Dropdown: {
      borderRadius: RADIUS_LG,
      color: GROUND,
      optionTextColor: INK_SOFT,
      optionTextColorActive: INK,
      optionTextColorHover: INK,
      optionColorActive: ACCENT_SUBTLE,
      optionColorHover: LAYER,
      optionFontSizeMedium: TEXT_SM,
      paddingMedium: '4px',
      itemMargin: '2px',
    },
    Tag: {
      borderRadius: RADIUS,
      fontSizeSmall: TEXT_CAPTION,
      fontSizeMedium: TEXT_CAPTION,
      heightMedium: '20px',
      heightSmall: '20px',
      // 状态色的文字与底色：naive-ui 默认给的是橙字配 12% 橙底，
      // 实测对比度只有 1.97:1（状态色当正文用，达不到 WCAG AA 的 4.5:1）。
      // 这里换成 plane.css 里算好的一对，文字是状态色加深版，≥4.5:1。
      textColorWarning: T['--pm-tag-warning-fg'],
      colorWarning: T['--pm-tag-warning-bg'],
      colorBorderedWarning: T['--pm-tag-warning-bg'],
      borderWarning: `1px solid ${T['--pm-tag-warning-border']}`,

      textColorError: T['--pm-tag-error-fg'],
      colorError: T['--pm-tag-error-bg'],
      colorBorderedError: T['--pm-tag-error-bg'],
      borderError: `1px solid ${T['--pm-tag-error-border']}`,

      textColorSuccess: T['--pm-tag-success-fg'],
      colorSuccess: T['--pm-tag-success-bg'],
      colorBorderedSuccess: T['--pm-tag-success-bg'],
      borderSuccess: `1px solid ${T['--pm-tag-success-border']}`,

      textColorInfo: T['--pm-tag-info-fg'],
      colorInfo: T['--pm-tag-info-bg'],
      colorBorderedInfo: T['--pm-tag-info-bg'],
      borderInfo: `1px solid ${T['--pm-tag-info-border']}`,

      textColorDefault: T['--pm-tag-default-fg'],
      colorDefault: T['--pm-tag-default-bg'],
      colorBorderedDefault: T['--pm-tag-default-bg'],
      borderDefault: `1px solid ${T['--pm-tag-default-border']}`,
    },
    Timeline: {
      dotSize: '8px',
      lineWidth: '1px',
      titleFontSize: TEXT_BODY,
      contentFontSize: TEXT_CAPTION,
    },
    TimelineItem: {
      paddingBottom: '12px',
    },
    Empty: {
      color: GROUND,
      textColor: INK_GHOST,
      iconSize: '48px',
      fontSize: TEXT_BODY,
    },
    Tabs: {
      tabFontSizeMedium: TEXT_SM,
      tabFontSizeLarge: TEXT_TITLE,
      tabTextColorLine: INK_FAINT,
      tabTextColorActiveLine: ACCENT,
      tabTextColorHoverLine: INK,
      barColor: ACCENT,
      tabPadding: '0 0 10px',
      tabGap: '20px',
    },
    Spin: {
      color: ACCENT,
      sizeSmall: '14px',
      sizeMedium: '16px',
    },
    Alert: {
      borderRadius: RADIUS,
      fontSize: TEXT_BODY,
    },
    Layout: {
      color: CANVAS,
      siderColor: SIDEBAR,
      siderBorderColor: LINE,
      headerColor: GROUND,
      headerBorderColor: LINE,
      footerColor: GROUND,
      footerBorderColor: LINE,
    },
    Menu: {
      itemHeight: '32px',
      borderRadius: RADIUS,
      fontSize: TEXT_SM,
      itemColorHover: NAV_HOVER,
      itemColorActive: NAV_ACTIVE,
      itemColorActiveHover: NAV_ACTIVE,
      itemTextColor: INK_SOFT,
      itemTextColorHover: INK,
      itemTextColorActive: INK,
      itemTextColorActiveHover: INK,
      itemIconColor: INK_GHOST,
      itemIconColorHover: INK_SOFT,
      itemIconColorActive: INK,
      itemIconColorActiveHover: INK,
      groupTextColor: INK_GHOST,
    },
  }
}

/**
 * naive-ui 主题覆盖：把 Plane 画布的值灌进组件库。
 *
 * 覆盖的是 naive-ui 的主题变量（不是写死样式），所以按钮/输入框/菜单
 * 仍是库原生的行为（焦点环、禁用态、键盘导航），只是长得像 Plane。
 *
 * 值全部来自 taste/plane/index.html 的 :root：
 *   控件高 28px、圆角 6px、字 13px；主色 #006b9e；线 #ebeced / #d7d9db。
 */
import { computed } from 'vue'

/** 与 styles/plane.css 里的值一致（JS 里拿不到 CSS 变量，只能再写一份） */
const INK = '#1c1c1c'
const INK_SOFT = '#3c3f40'
const INK_FAINT = '#525659'
const INK_GHOST = '#656a6d'
const LINE = '#ebeced'
const LINE_STRONG = '#d7d9db'
const ACCENT = '#006b9e'
const ACCENT_HOVER = '#005f8b'
const ACCENT_SUBTLE = '#ecf8ff'
const GROUND = '#ffffff'
const LAYER = '#f9f9f9'
const CANVAS = '#f3f3f4'

/**
 * 控件按钮（默认/次要）：白底、发丝线、6px 圆角、28px 高。
 * naive-ui 的 secondary 默认是灰底（--n-color），Plane 的次要按钮是描边的。
 */
const controlCommon = {
  fontSizeMedium: '13px',
  fontSizeSmall: '12px',
  heightMedium: '28px',
  heightSmall: '28px',
  borderRadiusMedium: '6px',
  borderRadiusSmall: '6px',
  borderRadiusLarge: '6px',
  fontWeight: '450',
}

/**
 * 主按钮：唯一的实心强调色。
 * naive-ui 的 primary 用 --n-color + 白色文字，这里换成 Plane 的冷蓝。
 */
export function planeThemeOverrides() {
  return {
    common: {
      primaryColor: ACCENT,
      primaryColorHover: ACCENT_HOVER,
      primaryColorPressed: ACCENT,
      primaryColorSuppl: ACCENT,
      fontFamily: "'Inter Variable', 'Inter', ui-sans-serif, system-ui, 'PingFang SC', 'Microsoft YaHei', sans-serif",
      fontFamilyMono: "ui-monospace, SFMono-Regular, Menlo, monospace",
      fontSize: '13px',
      fontWeight: '450',
      borderRadius: '6px',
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
      borderRadiusSmall: '6px',
      borderRadiusMedium: '6px',
      borderRadiusLarge: '8px',
      hoverColorDisabled: LAYER,
    },
    Card: {
      borderRadius: '8px',
      color: GROUND,
      borderColor: LINE,
      titleTextColor: INK,
      titleFontSizeMedium: '15px',
      titleFontWeight: '600',
      paddingMedium: '16px',
      fontSizeMedium: '13px',
      actionColor: INK_GHOST,
      closeColorHover: INK_SOFT,
      closeBorderRadius: '6px',
    },
    Modal: {
      color: GROUND,
      borderRadius: '8px',
      boxShadow: '0 12px 32px rgb(28 28 28 / 0.12)',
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
      color: GROUND,
      colorHover: LAYER,
      colorPressed: CANVAS,
      // 聚焦态用强调色本身（Plane 的规则：焦点是「选中」，不是更深一档的蓝）。
      // naive-ui 把 colorFocusPrimary 写死成 primaryColorHover，这里显式覆盖。
      colorFocus: LAYER,
      colorFocusPrimary: ACCENT,
      colorDisabled: GROUND,
      // 次要按钮：白底描边，不填灰
      colorSecondary: GROUND,
      colorSecondaryHover: LAYER,
      colorSecondaryPressed: CANVAS,
      colorTertiary: GROUND,
      colorTertiaryHover: LAYER,
      colorTertiaryPressed: CANVAS,
      opacityDisabled: '0.45',
    },
    Input: {
      borderRadius: '6px',
      heightMedium: '28px',
      heightLarge: '28px',
      heightSmall: '28px',
      fontSizeMedium: '13px',
      fontSizeSmall: '12px',
      color: GROUND,
      colorFocus: GROUND,
      border: `1px solid ${LINE_STRONG}`,
      borderHover: `1px solid ${LINE_STRONG}`,
      borderFocus: `1px solid ${ACCENT}`,
      borderError: '1px solid #d03050',
      boxShadowFocus: `0 0 0 2px ${ACCENT_SUBTLE}`,
      placeholderColor: INK_GHOST,
      textColor: INK,
      caretColor: ACCENT,
    },
    InternalSelection: {
      borderRadius: '6px',
      heightMedium: '28px',
      heightSmall: '28px',
      fontSizeMedium: '13px',
      fontSizeSmall: '12px',
      color: GROUND,
      colorActive: GROUND,
      border: `1px solid ${LINE_STRONG}`,
      borderHover: `1px solid ${LINE_STRONG}`,
      borderActive: `1px solid ${ACCENT}`,
      borderFocus: `1px solid ${ACCENT}`,
      boxShadowActive: `0 0 0 2px ${ACCENT_SUBTLE}`,
      boxShadowFocus: `0 0 0 2px ${ACCENT_SUBTLE}`,
      textColor: INK,
      textColorActive: INK,
      placeholderColor: INK_GHOST,
    },
    Dropdown: {
      borderRadius: '8px',
      color: GROUND,
      optionTextColor: INK_SOFT,
      optionTextColorActive: INK,
      optionTextColorHover: INK,
      optionColorActive: ACCENT_SUBTLE,
      optionColorHover: LAYER,
      optionFontSizeMedium: '13px',
      paddingMedium: '4px',
      itemMargin: '2px',
    },
    Tag: {
      borderRadius: '6px',
      fontSizeSmall: '12px',
      fontSizeMedium: '12px',
      heightMedium: '20px',
      heightSmall: '20px',
    },
    Timeline: {
      dotSize: '8px',
      lineWidth: '1px',
      titleFontSize: '13px',
      contentFontSize: '12px',
    },
    TimelineItem: {
      paddingBottom: '12px',
    },
    Empty: {
      color: GROUND,
      textColor: INK_GHOST,
      iconSize: '48px',
      fontSize: '13px',
    },
    Tabs: {
      tabFontSizeMedium: '13px',
      tabFontSizeLarge: '14px',
      tabTextColorLine: INK_FAINT,
      tabTextColorActiveLine: INK,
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
      borderRadius: '6px',
      fontSize: '13px',
    },
  }
}

/** 供组件里读取强调色（比如自定义图标的填充色） */
export const planeAccent = computed(() => ACCENT)
export const planeInk = computed(() => INK)

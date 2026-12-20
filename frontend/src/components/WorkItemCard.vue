<template>
  <!-- 工作项卡片：把 taste/plane 画布的签名件（signature + layout 两个 piece）搬进前端。
       画布的值与规则是唯一依据：
         - 卡片白底、1px #ebeced 发丝线、圆角 8、内边距 12
         - 标识行：22px 圆角方块图标 + 12px/500 灰色编号
         - 标题：14px/22 500
         - meta 行：优先级条 / 状态虚线圈 / 日历 + 日期 / 负责人头像
       状态与严重度只由小圆点承载，颜色不铺面（画布规则：唯一强调色只给主操作）。
       负责人头像只用首字，不铺底色（底色分不清人，还会暗示「颜色 = 身份」）。
       责任归属（研发/需求/环境/第三方）没有对应图形语义，不硬凑图标。 -->
  <div
    class="wi-card card"
    :class="{ 'card-pending': pending, 'card-chosen': chosen }"
    :data-fid="item.id"
    :data-status="item.status"
    :aria-busy="pending ? 'true' : undefined"
    :aria-label="cardLabel"
    role="group"
    tabindex="0"
    @click="onClick"
    @keydown="onKeydown"
  >
    <div class="wi-head">
      <span class="wi-glyph" :class="`pm-src--${sourceKey}`" aria-hidden="true">
        <svg viewBox="0 0 16 16" width="14" height="14">
          <path
            d="M8 1.6 13.6 4.4v6.1L8 13.3 2.4 10.5V4.4z"
            fill="none"
            stroke="currentColor"
            stroke-width="1.3"
            stroke-linejoin="round"
          />
          <path
            d="M2.4 4.4 8 7.2l5.6-2.8M8 7.2v6.1"
            fill="none"
            stroke="currentColor"
            stroke-width="1.3"
            stroke-linejoin="round"
          />
        </svg>
      </span>
      <span class="wi-id">{{ shortId }}</span>
    </div>

    <!-- 标题是真按钮：「打开详情」要有一个原生可聚焦、可 Enter/Space 激活的控件。
         原来这个语义挂在卡片根的 role="button" 上（见上方注释），导致内层
         「改状态…」「撤销」的 keydown 冒泡到卡片根抢先触发打开详情，
         撤销路径对键盘用户完全不可达。 -->
    <button type="button" class="wi-title card-title" @click.stop="emit('open', item)">
      {{ item.title }}
    </button>

    <div class="wi-meta">
      <!-- 优先级：三根递增的条 + P 级文字。
           画布原型的 meta 就是这个形态（只有条，没有 P 级文字）；
           这里补上文字，因为条本身只表示「有优先级」，读不出是 P0 还是 P3。

           原来这里有两个 chip：一个三根条（优先级）+ 一个圆点（严重度），
           两个都写着 P1。用户会问「这俩不一样吗」。
           实际它们几乎总是同一个值：打回表单只采集 severity，
           priority 留空，后端取 `issue.priority or issue.severity`
           （services/commands_reject.py:116），于是两者必然相等。
           画布原型也没有严重度点。合并成一个，形状承载优先级，文字承载级数。 -->
      <span class="wi-chip" :title="`优先级 ${level}`">
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
          <rect x="3" y="9" width="2.6" height="4" rx="1" fill="currentColor" />
          <rect x="7.2" y="6" width="2.6" height="7" rx="1" fill="currentColor" />
          <rect x="11.4" y="3" width="2.6" height="10" rx="1" fill="currentColor" />
        </svg>
        {{ level }}
      </span>

      <!-- 状态：虚线圈，与画布 column-header 的状态标记一致 -->
      <span class="wi-chip">
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
          <circle
            cx="8"
            cy="8"
            r="5.25"
            fill="none"
            stroke="currentColor"
            stroke-width="1.4"
            stroke-dasharray="1.6 1.7"
          />
        </svg>
        {{ item.status }}
      </span>

      <!-- 负责人头像：纯首字，不铺底色。
           底色本来靠「名字散列 → 6 色」，但 22px 的淡色圆点上两色几乎分不开
           （现有 6 色里青↔蓝距离 0.41、橙↔米 0.43），5 个人以上必然重复；
           而首字的区分力强得多（两个随机人首字相同的概率只有 1%）。
           底色还会误导——暗示「颜色 = 身份」，实际它并不承载这个信息。
           Plane 自己靠真人照片区分人；我们没有头像字段，首字是最强的载体。

           位置：紧跟状态（都是短的），让日期单独换行。
           原来放在最后，加上 margin-left:auto 会「粘」在行尾：
           日期挤不上第一行时头像留在第一行、日期掉到第二行 ——
           同一屏里卡片高度出现两种（实测 158 / 188，取决于日期字符数）。
           现在头像跟着状态，日期是唯一可能换行的那项，换行点稳定。 -->
      <span v-if="item.assignee_name" class="wi-faces">
        <i class="wi-face" :title="item.assignee_name">{{ avatarInitial(item.assignee_name) }}</i>
      </span>

      <!-- 创建日期：画布签名件里是日历 + 日期 -->
      <span v-if="item.created_at" class="wi-chip wi-chip-date">
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
          <rect
            x="2.5"
            y="3"
            width="11"
            height="10.5"
            rx="1.5"
            fill="none"
            stroke="currentColor"
            stroke-width="1.4"
          />
          <path
            d="M5 1.8v2.4M11 1.8v2.4M2.5 6.5h11"
            fill="none"
            stroke="currentColor"
            stroke-width="1.4"
            stroke-linecap="round"
          />
        </svg>
        {{ formatDateCompact(item.created_at) }}
      </span>
    </div>

    <!-- 内联错误：命令失败时贴在卡上，说明「这张卡没改成，为什么」。
         role="alert" 让读屏用户也能听到，不必盯着屏幕顶上的 toast。 -->
    <p v-if="error" class="wi-error" role="alert">{{ error }}</p>

    <!-- 动作区：点它不触发卡片本身（卡片点击 = 打开详情）。
         keydown 要在这里停：keydown 从内层按钮冒泡到卡片根时，卡片根的
         处理器会抢先吃掉 Enter/Space（并 preventDefault 掉按钮自己的
         激活），于是「撤销」「改状态…」在键盘下走不通。
         只停 Enter/Space 这两个键——其余键（Tab、方向键）要放行，
         否则动作区里的控件会收不到。 -->
    <div class="wi-actions" @click.stop @keydown="onActionsKeydown">
      <slot name="actions" />
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { formatDateCompact } from '../utils/format.js'

const props = defineProps({
  /** 工单对象（列表接口的形状） */
  item: { type: Object, required: true },
  /** 乐观更新中：降低对比度并禁止交互 */
  pending: { type: Boolean, default: false },
  /**
   * 命令失败时内联显示的错误文案。
   *
   * 为什么放在卡上而不是只靠 toast：toast 挂在屏幕顶部居中，
   * 实测离这张卡 356px —— 卡片在第四列而用户在看第一列时，
   * 提示在视野外，用户只看到卡片跳回去却不知道为什么。
   */
  error: { type: String, default: '' },
  /** 拖拽中（vuedraggable 的 chosen-class） */
  chosen: { type: Boolean, default: false },
})
const emit = defineEmits(['open'])

/**
 * 编号：后端给的业务短码（"BUG 001"）。
 * 之前是工单 id 前 8 位——够短够唯一，但不承载业务含义（看不出工单来源）。
 * 短码与画布的 "ENA 14" 同形态：前缀带含义，序号按前缀分别递增。
 * 后端没给短码时退回 id 片段（老数据或接口异常，不至于显示空白）。
 */
const shortId = computed(() => {
  const code = String(props.item.code || '').trim()
  if (code) return code
  return String(props.item.id || '').replace(/-/g, '').slice(0, 8)
})

/**
 * 优先级级数：P0/P1/P2/P3。
 *
 * 之前卡上有两个 chip：一个三根条（优先级）、一个圆点（严重度），
 * 两个都写着同一个 P 级。用户会问「这俩不一样吗」——
 * 它们确实总是同一个值：打回表单只采集 severity，priority 留空，
 * 后端取 `issue.priority or issue.severity`
 * （services/commands_reject.py:116），两者必然相等。
 *
 * 现在只留一个 chip：形状（三根条）表示「有优先级」，文字（P 级）表示是几级。
 */
const level = computed(() => {
  const v = String(props.item.priority || props.item.severity || '').trim()
  return v || '—'
})

/**
 * 卡片的无障碍名：编号 + 标题 + 状态。
 * 卡片根是 role="group"，需要自己的名字，读屏才知道这一组是什么。
 */
const cardLabel = computed(
  () => `工单 ${shortId.value} ${props.item.title || ''}，状态 ${props.item.status || '未知'}`
)

/**
 * 来源 → CSS 类后缀。颜色在 plane.css 的 --pm-src-* token 里，
 * JS 这边不写色值——之前这里硬编码了 8 个十六进制，改 CSS 不会改 JS。
 * 未知来源归到「日常」。
 */
const sourceKey = computed(() => {
  const known = { 验收打回: 'reject', 日常: 'daily', 线上: 'live', 客户: 'client' }
  return known[props.item.source] || 'daily'
})

/** 头像首字：中文取姓的第一个字，英文取首字母 */
function avatarInitial(name) {
  return String(name || '?').trim().charAt(0)
}

function onClick(e) {
  // 点了动作区（改状态/撤销）不打开详情
  if (e?.target?.closest('.wi-actions')) return
  emit('open', props.item)
}

/**
 * 卡片根的键盘处理：只在「焦点就在卡片根上」时才响应 Enter/Space。
 *
 * 为什么加这道判断：卡片根是 role="group"，聚焦它是为了让键盘用户
 * 能到达这张卡；但如果无条件处理 Enter/Space，内层按钮（「撤销」
 * 「改状态…」）的 keydown 冒泡上来就会被卡片根抢走 —— 按钮自己的
 * 激活被 preventDefault 掉，用户想撤销却打开了详情弹窗。
 * e.target !== e.currentTarget 说明事件来自内层控件，交给它自己处理。
 */
function onKeydown(e) {
  if (e.target !== e.currentTarget) return
  if (e.key !== 'Enter' && e.key !== ' ') return
  e.preventDefault()
  emit('open', props.item)
}

/**
 * 动作区的键盘处理：只把 Enter/Space 停在这里，其余键放行。
 *
 * @keydown.stop 只能整体停冒泡，那会让动作区里的控件收不到方向键、
 * Tab 之类的键——所以这里改用手动判断，只停那两个会触发卡片打开的键。
 */
function onActionsKeydown(e) {
  if (e.key === 'Enter' || e.key === ' ') e.stopPropagation()
}
</script>

<style scoped>
.wi-card {
  background: var(--pm-ground);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-lg);
  padding: var(--pm-gap-12);
  cursor: grab;
  transition: border-color var(--pm-dur) var(--pm-ease);
}
.wi-card:hover {
  border-color: var(--pm-line-strong);
}
.wi-card:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
}
.wi-card--chosen,
.card-chosen {
  cursor: grabbing;
  border-color: var(--pm-accent);
}
.wi-card--pending,
.card-pending {
  /* 不用整体 opacity。
   *
   * 整体 opacity 会把正文一起压暗：13px 正文在 0.6 下对白底只有约 2.78:1，
   * 编号那行更低（约 2.45:1）—— 低于 WCAG AA 正文的 4.5:1。
   * 而这恰恰是用户盯着卡片确认「操作生效了」的那几秒，
   * 是最不该看不清的时候。
   *
   * 改成只降装饰层（边框、背景、图标），文字保持满对比度。
   * pending 的语义由 aria-busy 与图标上的等待态承载，不靠压暗文字。 */
  background: var(--pm-layer);
  border-color: var(--pm-line);
  pointer-events: none;
}

/* pending 时的装饰层降饱和：图标与状态点淡一点，文字不动 */
.card-pending .wi-glyph,
.card-pending .wi-meta,
.card-pending .status-dot {
  opacity: 0.65;
}

/* 内联错误：贴在卡上，不是屏幕顶上那条 toast */
.wi-error {
  margin: var(--pm-gap-8) 0 0;
  font-size: var(--pm-text-caption);
  line-height: 1.5;
  color: var(--pm-danger);
}

/* 标识行 */
.wi-head {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
}
.wi-glyph {
  width: 22px;
  height: 22px;
  border-radius: 4px;
  display: grid;
  place-items: center;
  flex: none;
}
.wi-glyph svg {
  display: block;
}
.wi-id {
  font-size: var(--pm-text-caption);
  font-weight: 500;
  line-height: 14px;
  color: var(--pm-ink-ghost);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 标题：真按钮（打开详情）。
   浏览器给 button 的默认外观要清干净：底色、边框、字号、字体继承。
   padding 0 + text-align left 才能和原来的 <p> 占位一致。 */
.wi-title {
  display: block;
  width: 100%;
  margin: var(--pm-gap-12) 0 0;
  padding: 0;
  border: 0;
  background: none;
  font-family: inherit;
  font-size: var(--pm-text-title);
  font-weight: 500;
  line-height: 22px;
  color: var(--pm-ink);
  text-align: left;
  word-break: break-word;
  cursor: pointer;
}
.wi-title:hover {
  color: var(--pm-accent);
}

/* 日期：等宽数字。
   日期是定长的 YYYY-MM-DD，但比例字体里数字 1 是窄字形，
   「2026-10-25」比「2026-11-10」窄 4px。差这 4px 就决定了
   头像挤不挤得上第一行 —— 同一屏里卡片高度出现 158 与 188 两种。
   等宽数字让所有日期等宽，换行点一致。 */
.wi-chip-date {
  font-variant-numeric: tabular-nums;
}

/* meta 行 */
.wi-meta {
  margin-top: var(--pm-gap-12);
  display: flex;
  align-items: center;
  gap: var(--pm-gap-10);
  flex-wrap: wrap;
}
.wi-chip {
  display: inline-flex;
  align-items: center;
  gap: var(--pm-gap-6);
  font-size: var(--pm-text-body);
  font-weight: 450;
  line-height: 20px;
  color: var(--pm-ink-faint);
  white-space: nowrap;
}
.wi-chip svg {
  display: block;
  flex: none;
}
.wi-sr {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

/* 头像：纯首字，不铺底色。
   底色原本靠名字散列到 6 个淡色，但 22px 圆点上两色几乎分不开，
   5 个人以上必然重复；首字的区分力强得多（两个随机人首字相同的概率 1%）。
   去掉底色后不再暗示「颜色 = 身份」——那个信息本来就不成立。

   这里不要用画布那个 `margin-left: auto`：
   画布的 meta 是一行，auto 只是把头像推到行尾；
   而我们的 meta 会换行，auto 会让头像「粘」在行尾，
   日期长一点挤不上第一行时，头像就留在第一行、日期掉到第二行 ——
   同一屏里卡片高度出现两种（实测 158 / 188，取决于日期字符数）。
   去掉 auto，头像紧跟日期，走同一套换行规则。 */
.wi-faces {
  display: flex;
}
.wi-face {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  /* 2px 与画布 .faces i 一致（content-box：总外径 26）。 */
  border: 2px solid var(--pm-line-strong);
  background: var(--pm-layer);
  display: grid;
  place-items: center;
  font-size: var(--pm-text-micro);
  font-weight: 500;
  line-height: 1;
  color: var(--pm-ink-soft);
  font-style: normal;
}

/* 动作区 */
.wi-actions {
  margin-top: var(--pm-gap-10);
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--pm-gap-6);
  min-height: 24px;
}
</style>

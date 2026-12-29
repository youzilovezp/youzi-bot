/**
 * 登录页的背景动效层：一张自包含的 2D canvas。
 *
 * 画什么：一片缓慢漂移的**光点连线网格** —— 与「研发过程度量」的语义一致
 * （节点是事件，连线是它们之间的因果与时序）。刻意的克制：
 *   - 低对比（线与点都用 token 的低透明度档），不与表单抢注意力；
 *   - 慢（一个完整周期 ≥ 40s），盯着看也不会晕；
 *   - 只画在登录页背景，登录后就不存在了。
 *
 * 为什么不引 WebGL / three / ogl：
 *   登录页是首屏，着色器库会让入口包多几十 KB 起步（three 的 npm 包**没有 min 构建**，
 *   675 kB + 1.5 MB 原始体积），而这张背景只需要几十个点和几十条线 ——
 *   2D canvas 足够，且零依赖、零学习成本。
 *
 * 三个必须守住的边界（少一条就是拿可用性换动效）：
 *   1. `prefers-reduced-motion` 下**只画一帧静帧**，不循环；
 *   2. 页面不可见（`document.hidden`）时暂停，不空烧 CPU；
 *   3. 组件卸载时 `cancelAnimationFrame` + 解绑 `resize`。
 *
 * DPR 上限 2：4K / Retina 屏上按设备像素比铺满会翻四倍像素，
 * 画布填充率成为瓶颈，而这张背景是虚的，看不出差别。
 */
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { prefersReducedMotion } from './useReducedMotion.js'

/** 节点数：够密才像网格，太多就成噪点。 */
const NODE_COUNT = 46
/** 连线距离上限（按 1440 宽归一化后的比例）。 */
const LINK_DIST = 0.17
/** 一次完整漂移的周期（秒）。≥ 20s 才不会显得躁动。 */
const DRIFT_PERIOD = 48
/** DPR 上限 */
const MAX_DPR = 2

export function useLoginBackdrop(canvasRef) {
  const supported = ref(true)
  let raf = 0
  let cleanup = null

  onMounted(() => {
    const canvas = canvasRef.value
    if (!canvas) {
      supported.value = false
      return
    }
    let ctx = null
    try {
      ctx = canvas.getContext('2d')
    } catch {
      ctx = null
    }
    if (!ctx) {
      // 画不出来不能挡住表单：只是没有背景动效，页面照常可用
      supported.value = false
      return
    }

    let width = 0
    let height = 0
    let dpr = 1

    /**
     * 节点：位置用 0..1 的归一化坐标存，尺寸变化时不用重算。
     * 每个节点有自己的漂移相位与速度（围绕一个中心点做缓慢的椭圆运动），
     * 所以整体看起来是「呼吸」而不是「整体平移」。
     */
    const nodes = Array.from({ length: NODE_COUNT }, (_, i) => {
      // 用确定性伪随机（黄金比例散列），每次进来布局一致，不闪
      const h1 = (i * 0.61803398875) % 1
      const h2 = (i * 0.75487766625) % 1
      const h3 = (i * 0.56984029099) % 1
      return {
        cx: h1,
        cy: h2,
        radius: 0.03 + h3 * 0.06,
        phase: h3 * Math.PI * 2,
        speed: 0.6 + h1 * 0.8,
        size: 1 + h2 * 1.4,
      }
    })

    /**
     * 从 CSS 变量读颜色：canvas 画布上不能写色值字面量（与 .vue 同一条规则）。
     *
     * 读不到就返回 null，调用方跳过那一层 —— 主题 token 一定存在
     * （plane.css 是入口样式），但真读不到时画一个「缺色」的东西
     * 比不画更糟。
     */
    function tokenColor(name) {
      return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || null
    }

    function resize() {
      const rect = canvas.getBoundingClientRect()
      width = Math.max(1, Math.round(rect.width))
      height = Math.max(1, Math.round(rect.height))
      dpr = Math.min(MAX_DPR, window.devicePixelRatio || 1)
      canvas.width = Math.round(width * dpr)
      canvas.height = Math.round(height * dpr)
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    }

    function draw(t) {
      const accent = tokenColor('--pm-accent')
      if (!accent) return
      ctx.clearRect(0, 0, width, height)

      const progress = (t / (DRIFT_PERIOD * 1000)) * Math.PI * 2

      // 节点当前位置（归一化 → 像素）
      const pts = nodes.map((n) => {
        const a = progress * n.speed + n.phase
        return {
          x: (n.cx + Math.cos(a) * n.radius) * width,
          y: (n.cy + Math.sin(a * 0.8) * n.radius) * height,
          size: n.size,
        }
      })

      // 连线：距离越近越实，超过 LINK_DIST 就不画
      const maxDist = LINK_DIST * Math.max(width, height)
      ctx.lineWidth = 1
      for (let i = 0; i < pts.length; i += 1) {
        for (let j = i + 1; j < pts.length; j += 1) {
          const dx = pts[i].x - pts[j].x
          const dy = pts[i].y - pts[j].y
          const d = Math.hypot(dx, dy)
          if (d > maxDist) continue
          const alpha = (1 - d / maxDist) * 0.16
          ctx.strokeStyle = accent
          ctx.globalAlpha = alpha
          ctx.beginPath()
          ctx.moveTo(pts[i].x, pts[i].y)
          ctx.lineTo(pts[j].x, pts[j].y)
          ctx.stroke()
        }
      }

      // 节点：强调色小圆点，落在连线之上
      ctx.fillStyle = accent
      for (const p of pts) {
        ctx.globalAlpha = 0.34
        ctx.beginPath()
        ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2)
        ctx.fill()
      }

      // 中心一圈很淡的光晕：把视线往表单方向引
      ctx.globalAlpha = 1
      const glowColor = tokenColor('--pm-glow-accent')
      if (glowColor) {
        const glow = ctx.createRadialGradient(
          width * 0.5,
          height * 0.46,
          0,
          width * 0.5,
          height * 0.46,
          Math.max(width, height) * 0.55,
        )
        glow.addColorStop(0, glowColor)
        glow.addColorStop(1, 'transparent')
        ctx.fillStyle = glow
        ctx.fillRect(0, 0, width, height)
      }
    }

    let start = 0
    let last = 0
    function loop(now) {
      if (!start) start = now
      // 不可见时跳过绘制（rAF 本身在后台标签页会被节流，这里只是不空烧）
      if (!document.hidden) {
        // 掉帧保护：两次绘制间隔超过 250ms 就当成切回前台，重置起点避免跳变
        if (last && now - last > 250) start = now - (last - start)
        last = now
        draw(now - start)
      }
      raf = requestAnimationFrame(loop)
    }

    resize()

    if (prefersReducedMotion()) {
      // 减少动态效果：只画一帧静帧，不循环
      draw(0)
      const onResizeStatic = () => {
        resize()
        draw(0)
      }
      window.addEventListener('resize', onResizeStatic)
      cleanup = () => window.removeEventListener('resize', onResizeStatic)
      return
    }

    draw(0)
    raf = requestAnimationFrame(loop)
    const onResize = () => resize()
    window.addEventListener('resize', onResize)
    cleanup = () => window.removeEventListener('resize', onResize)
  })

  onBeforeUnmount(() => {
    if (raf) cancelAnimationFrame(raf)
    raf = 0
    cleanup?.()
    cleanup = null
  })

  return { supported }
}

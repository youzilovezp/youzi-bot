<template>
  <!--
    登录页左侧的品牌栏：纯展示，无 props、无事件。

    拆出来的原因只是 Login.vue 超了 500 行守则；**DOM 结构必须原样保留** ——
    回归脚本锚在 `.login-aside`（底色不透明 + 有渐变层）、`.login-aside-name`、
    `.login-aside-lead`、`.login-aside-list li` 上，入场编排也按
    `.login-aside > *` 取直接子元素（见 views/Login.vue 的 enterList）。
    所以这里每个元素都必须是 `.login-aside` 的直接子节点，不能再套一层容器。
  -->
  <aside class="login-aside">
    <!-- 品牌栏顶部的一道流动光：沿上缘缓慢扫过（reduced-motion 下静止） -->
    <span class="login-aside-beam" aria-hidden="true"></span>

    <div class="login-aside-brand">
      <img
        src="/favicon.svg"
        alt=""
        width="40"
        height="40"
        class="login-aside-mark"
      />
      <div>
        <div class="login-aside-name">you.zi</div>
        <div class="login-aside-sub">研发过程管理</div>
      </div>
    </div>
    <p class="login-aside-lead">把小团队的研发过程记清楚。</p>
    <ul class="login-aside-list">
      <li>
        <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M2.5 4.5h11M2.5 8h11M2.5 11.5h7" />
        </svg>
        项目、验收、快速跟进问题，一条链路看全
      </li>
      <li>
        <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M3 13V8.5M8 13V3.5M13 13V6.5" />
        </svg>
        只看事实，不给人打分排名
      </li>
      <li>
        <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M3 8.2 6.2 11.4 13 4.6" />
        </svg>
        登记错了能改，改了什么查得到
      </li>
    </ul>
    <div class="login-aside-foot">you.zi · 研发过程管理</div>
  </aside>
</template>

<style scoped>
/* 品牌栏：**必须有一个不透明的 background-color**（深/浅色回归读的是
 * getComputedStyle(...).backgroundColor，透明会被判成「没画底色」而漏检）；
 * 渐变与网格纹理都叠在 background-image 上。 */
.login-aside {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-16);
  padding: var(--pm-gap-32) var(--pm-gap-28);
  background-color: var(--pm-login-aside-solid);
  /* 图层顺序：CSS 里**第一层画在最上面**。网格纹理必须在渐变之前写，
   * 否则它被不透明的渐变盖住、整块看不见（2026-12-29 实测：纹理写反了，
   * 品牌栏是一片纯色）。 */
  background-image:
    repeating-linear-gradient(
      90deg,
      var(--pm-login-grid) 0 1px,
      transparent 1px 28px
    ),
    repeating-linear-gradient(
      0deg,
      var(--pm-login-grid) 0 1px,
      transparent 1px 28px
    ),
    var(--pm-login-aside-bg);
  color: var(--pm-login-aside-fg);
  overflow: hidden;
}
/* 右下角一团柔光：把视线往表单方向带 */
.login-aside::after {
  content: '';
  position: absolute;
  right: -90px;
  bottom: -120px;
  width: 300px;
  height: 300px;
  border-radius: 50%;
  background: radial-gradient(circle, var(--pm-login-glow), transparent 68%);
  pointer-events: none;
}
.login-aside > * {
  position: relative;
  z-index: 1;
}

/* 沿上缘流动的一道光：24s 一个周期，只在 brand 栏内扫过 */
.login-aside-beam {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 2px;
  background: linear-gradient(90deg, transparent, var(--pm-login-beam), transparent);
  background-size: 200% 100%;
  animation: login-beam 24s linear infinite;
  pointer-events: none;
}
@keyframes login-beam {
  from {
    background-position: 200% 0;
  }
  to {
    background-position: -200% 0;
  }
}

.login-aside-brand {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-10);
}
.login-aside-mark {
  flex: none;
  padding: 4px;
  background: var(--pm-surface-card);
  border-radius: var(--pm-radius-lg);
  box-sizing: border-box;
}
.login-aside-name {
  font-size: var(--pm-text-brand);
  font-weight: 600;
  line-height: 1.1;
  letter-spacing: -0.01em;
}
.login-aside-sub {
  font-size: var(--pm-text-caption);
  color: var(--pm-login-aside-sub);
}
.login-aside-lead {
  margin: var(--pm-gap-10) 0 0;
  font-size: var(--pm-text-title);
  font-weight: 500;
  line-height: 1.65;
}
.login-aside-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-10);
  font-size: var(--pm-text-caption);
  line-height: 1.6;
  color: var(--pm-login-aside-fg);
}
.login-aside-list li {
  display: flex;
  align-items: flex-start;
  gap: var(--pm-gap-8);
}
.login-aside-list svg {
  flex: none;
  margin-top: 3px;
  color: var(--pm-login-aside-sub);
}
.login-aside-foot {
  margin-top: auto;
  font-size: var(--pm-text-micro);
  letter-spacing: 0.08em;
  color: var(--pm-login-aside-sub);
  text-transform: uppercase;
}

/* 窄屏：品牌栏整个不显示（表单是唯一的主角）。
 * 这条原本在 Login.vue 的媒体查询里，跟着 DOM 搬过来了 —— 但 `.login-page`
 * 的窄屏 padding 仍归 Login.vue 管，两处各管自己那一层。 */
@media (max-width: 760px) {
  .login-aside {
    display: none;
  }
}

/* reduced-motion：流动光停在原位（全局媒体查询已把动画压到 0.01ms，
 * 但无限动画压到 1 次后仍会停在终态 —— 这里显式停掉更确定）。 */
@media (prefers-reduced-motion: reduce) {
  .login-aside-beam {
    animation: none;
  }
}
</style>

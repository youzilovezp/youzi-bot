<script setup>
/**
 * 登录页左侧的品牌栏：纯展示，无 props、无事件。
 *
 * 拆出来的原因只是 Login.vue 超了 500 行守则。
 *
 * 2026-12-30 重做：底色从「深蓝渐变」换成品牌五色 aurora（取自 logo 的
 * 橙 → 粉 → 紫 → 蓝），仍然是**深底浅字** —— 最浅一档（brand-4）上白字 6.22:1；
 * 次要文字压最浅档只有 4.34:1 不达标，所以次要文字只出现在深段
 * （正文区落在 brand-2 附近，≥9:1）。对比度实算见 styles/tokens.css 的注释。
 */
import { Check, ListChecks, LucidePencil, TrendingUp } from '@lucide/vue'
</script>

<template>
  <aside class="login-aside">
    <div class="login-aside__brand">
      <img src="/favicon.svg" alt="" width="40" height="40" class="login-aside__mark" />
      <div>
        <div class="login-aside__name">you.zi</div>
        <div class="login-aside__sub">研发过程管理</div>
      </div>
    </div>

    <p class="login-aside__lead">把小团队的研发过程记清楚。</p>

    <ul class="login-aside__list">
      <li>
        <ListChecks :size="14" aria-hidden="true" />
        项目、验收、快速跟进问题，一条链路看全
      </li>
      <li>
        <TrendingUp :size="14" aria-hidden="true" />
        只看事实，不给人打分排名
      </li>
      <li>
        <LucidePencil :size="14" aria-hidden="true" />
        登记错了能改，改了什么查得到
      </li>
    </ul>

    <div class="login-aside__foot">
      <Check :size="12" aria-hidden="true" />
      you.zi · 研发过程管理
    </div>
  </aside>
</template>

<style scoped>
.login-aside {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 1rem;
  padding: 2rem 1.75rem;
  background-color: var(--yz-brand-1);
  /* 图层顺序：CSS 里第一层画在最上面。网格纹理必须在 aurora 之前写，
   * 否则被不透明的渐变盖住、整块看不见（2026-12-29 实测踩过）。 */
  background-image:
    repeating-linear-gradient(90deg, var(--yz-login-grid) 0 1px, transparent 1px 28px),
    repeating-linear-gradient(0deg, var(--yz-login-grid) 0 1px, transparent 1px 28px),
    /* 文字区衬底（画在网格之下、aurora 之上）：给白字一个不随视口变化的对比度地板。
     * 只压中段（34%–76%）—— 从 30% 一路压到 100% 会把下半张 aurora 压死，
     * 品牌五色就显不出来了（实测下半张糊成深蓝灰）。 */
    linear-gradient(
      180deg,
      transparent 34%,
      var(--yz-login-scrim) 52%,
      var(--yz-login-scrim) 76%,
      transparent 92%
    ),
    /* 整块暗蒙版（画在最下面，压在 aurora 之上）：aurora 的亮斑会正好落在
     * 副标题（12px）和底部行（11px）这些小字上，实测只有 4.25:1 / 3.15:1。
     * 逐处垫深色方块能解决对比度，但看上去像 bug（两个突兀的矩形）；
     * 均匀压暗整块更干净：品牌面本来就该是深的，五色仍然看得见。
     * 0.30：底部行改成白字后，11px 小字有 6.2:1，副标题有 5.8:1，
     * 都过了 4.5:1 的线（蒙版 0.34 时底部行只有 4.05:1）。 */
    linear-gradient(var(--yz-login-aside-scrim), var(--yz-login-aside-scrim)),
    var(--yz-login-aside-aurora);
  color: var(--yz-login-aside-fg);
  overflow: hidden;
}
.login-aside::after {
  content: '';
  position: absolute;
  right: -5.5rem;
  bottom: -7.5rem;
  width: 19rem;
  height: 19rem;
  border-radius: 50%;
  background: radial-gradient(circle, var(--yz-login-glow), transparent 68%);
  pointer-events: none;
}
.login-aside > * {
  position: relative;
  z-index: 1;
}

.login-aside__brand {
  display: flex;
  align-items: center;
  gap: 0.625rem;
}
.login-aside__mark {
  flex: none;
  padding: 0.25rem;
  background: var(--yz-card);
  border-radius: var(--yz-radius-control);
  box-sizing: border-box;
}
.login-aside__name {
  font-size: 1.375rem;
  font-weight: 600;
  line-height: 1.1;
  letter-spacing: -0.01em;
}
.login-aside__sub {
  font-size: var(--yz-text-caption);
  color: var(--yz-login-aside-sub);
}
.login-aside__lead {
  margin: 0.625rem 0 0;
  font-size: var(--yz-text-title);
  font-weight: 500;
  line-height: 1.65;
}
.login-aside__list {
  display: flex;
  flex-direction: column;
  gap: 0.625rem;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: var(--yz-text-caption);
  line-height: 1.6;
}
.login-aside__list li {
  display: flex;
  align-items: flex-start;
  gap: 0.5rem;
}
.login-aside__list svg {
  flex: none;
  margin-top: 3px;
  color: var(--yz-login-aside-sub);
}
.login-aside__foot {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  margin-top: auto;
  font-size: var(--yz-text-micro);
  letter-spacing: 0.08em;
  text-transform: uppercase;
  /* 白色而不是次要色：这一行落在品牌渐变的浅蓝段上，
   * #c9d8f7 只有 4.31:1（11px 小字要 ≥4.5:1），
   * 纯白是 6.24:1。品牌署名用白字也更像落款。 */
  color: var(--yz-login-aside-fg);
}

/* 窄屏：品牌栏整个不显示（表单是唯一的主角） */
@media (max-width: 760px) {
  .login-aside {
    display: none;
  }
}
</style>

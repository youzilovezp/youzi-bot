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
    <p class="login-aside__note">
      项目、验收、快速跟进问题在一条链路上跟到底；只看事实，不给人打分排名；登记错了能改，改了什么查得到。
    </p>

    <ul class="login-aside__list">
      <li class="login-aside__item">
        <span class="login-aside__no" aria-hidden="true">01</span>
        <ListChecks :size="16" aria-hidden="true" />
        <span class="login-aside__item-title">一条链路看全</span>
      </li>
      <li class="login-aside__item">
        <span class="login-aside__no" aria-hidden="true">02</span>
        <TrendingUp :size="16" aria-hidden="true" />
        <span class="login-aside__item-title">只记事实</span>
      </li>
      <li class="login-aside__item">
        <span class="login-aside__no" aria-hidden="true">03</span>
        <LucidePencil :size="16" aria-hidden="true" />
        <span class="login-aside__item-title">错了能改</span>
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
  /* 内容比容器高时可滚：品牌栏高度跟着视口走，内容超高时（矮视口）
   * 底部落款会被 overflow:hidden 裁掉（实测 1440×900 时 scrollHeight 607
   * > clientHeight 487）。改成 auto —— 背景是 background-image，不随内容滚，
   * 所以滚动时 aurora 留在原地。 */
  overflow-y: auto;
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
  border-radius: var(--yz-radius-control);
  box-sizing: border-box;
  /* 不垫白底：品牌面里放一个白色方块很跳。logo 自己是深底 + 五色渐变，
   * 直接放反而更像图标。 */
  box-shadow: var(--yz-login-aside-mark-shadow);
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
  margin: 1.5rem 0 0;
  /* 主张是这块的视觉重心：以前用 --yz-text-title（16px），跟下面正文一个量级，
   * 整个品牌栏读起来就是一列等重的文字。放大到 1.5rem 并给字重。 */
  font-size: 1.5rem;
  font-weight: 600;
  line-height: 1.35;
  letter-spacing: -0.015em;
  text-wrap: balance;
}
.login-aside__note {
  margin: 0.5rem 0 0;
  font-size: var(--yz-text-caption);
  line-height: 1.65;
  color: var(--yz-login-aside-sub);
}
.login-aside__list {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin: 1.25rem 0 0;
  padding: 0;
  list-style: none;
}
.login-aside__item {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  padding: 0.6875rem 0.875rem;
  /* 半透明卡片：给每条一点形状，底下的 aurora 透上来（不实色，
   * 保持品牌面的通透感）。描边带一点暖调，和 aurora 的橙呼应。 */
  background: var(--yz-login-aside-card-bg);
  border: 1px solid var(--yz-login-aside-card-line);
  border-radius: var(--yz-radius-control);
  font-size: var(--yz-text-caption);
  line-height: 1.55;
}
.login-aside__no {
  flex: none;
  font-size: var(--yz-text-micro);
  font-weight: 600;
  letter-spacing: 0.06em;
  /* 序号用品牌橙（--yz-brand-warm #ff8a2a）：压深底约 8:1，
   * 且把五色里最暖的一色引到内容里来。
   * 之前用的 --yz-brand-3 是 #1a3f9c（深蓝），在深底上几乎看不见。 */
  color: var(--yz-brand-warm);
  padding-top: 0.1rem;
}
.login-aside__item svg {
  flex: none;
  margin-top: 0.1rem;
  /* 图标跟序号同色（品牌橙）—— 两处暖色把视线引到卡片左上角，
   * 和 aurora 的橙色光斑连成一条线。 */
  color: var(--yz-brand-warm);
}
.login-aside__item-title {
  font-size: var(--yz-text-body);
  font-weight: 600;
  color: var(--yz-login-aside-fg);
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

/* 矮视口：内容放不下时先收紧间距，再不够才滚。
 * 900×900 实测 scrollHeight 607 > clientHeight 487 —— 底部落款被裁。
 * 这里把纵向留白压掉 ~110px，1440×900 这档就不用滚了。 */
@media (max-height: 900px) {
  .login-aside {
    gap: 0.75rem;
    padding: 1.5rem 1.75rem;
  }
  .login-aside__lead {
    margin-top: 1rem;
  }
  .login-aside__list {
    gap: 0.375rem;
    margin-top: 0.875rem;
  }
  .login-aside__item {
    padding: 0.625rem 0.75rem;
  }
}
</style>

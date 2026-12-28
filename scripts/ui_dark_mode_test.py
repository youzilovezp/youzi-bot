#!/usr/bin/env python3
"""深色模式回归：主题切换能用、深色下没有浅色残块、文字对比度够。

为什么需要这个脚本：
2026-12-28 引入深色模式之前，全仓零处提到 dark / color-scheme ——
深色是**完全没有回归保护**的领域。而深色最容易出的三类错是肉眼才看得见的：

  1. **浅色残块**：某个组件的底色写死成白/浅灰，在深底上变成一块白板。
     实测踩过：vxe-table 的数据行底色来自 `--vxe-ui-layout-background-color`
     （默认 #ffffff），不覆盖它的话整张表在深色下是一条白带。
  2. **文字看不清**：底色换了但文字色没换（深底上压深字）。
  3. **切换不生效**：CSS 变量换了，但组件库的覆盖值还是启动时那份
     （naive-ui 的主题覆盖是启动时读一次 CSS 变量的计算值）。

所以这个脚本断言的是「可测的性质」，不是「某个具体色值」：
浅色残块用亮度阈值判、文字用对比度算、切换用实际点击验。

用法：
    bash scripts/ui_verify_isolated.sh ui_dark_mode_test.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from playwright.sync_api import sync_playwright  # noqa: E402
from ui_browser import launch_browser  # noqa: E402

import ui_testkit as M  # noqa: E402

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")

# 深色底上不该出现的浅色残块：亮度阈值。
# 页面底是 #0d141d（亮度约 0.08），白底卡片是 #18222f（约 0.14）。
# 阈值取 0.35：比卡片亮得多、又没到纯白的东西才算「残块」。
# 强调色按钮（#4aa8d8，亮度约 0.55）是有意的，不算残块 —— 所以只查
# 「大面积浅底」（表格行、面板、页面底），不查按钮。
LIGHT_BLOCK_MAX_L = 0.35

# 文字对比度下限：WCAG AA 正文 4.5:1。
MIN_CONTRAST = 4.5


def rgb_to_luminance(rgb):
    """sRGB 相对亮度（WCAG 定义）。"""
    parts = [c / 255 for c in rgb]
    adjusted = [
        p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts
    ]
    r, g, b = adjusted
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def parse_rgb(value):
    """'rgb(24, 34, 47)' → (24, 34, 47)。非 rgb() 返回 None。"""
    v = (value or "").strip()
    if not v.startswith("rgb("):
        return None
    nums = v[v.index("(") + 1 : v.index(")")].split(",")
    try:
        return tuple(int(float(n.strip())) for n in nums[:3])
    except (ValueError, IndexError):
        return None


def contrast(fg, bg):
    """WCAG 对比度。fg/bg 是 0-255 的 RGB 三元组。"""
    l1 = rgb_to_luminance(fg)
    l2 = rgb_to_luminance(bg)
    if l1 < l2:
        l1, l2 = l2, l1
    return (l1 + 0.05) / (l2 + 0.05)


def main():
    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text[:120]) if m.type == "error" else None)

        # ------------------------------------------------------------------
        # 1. 主题按钮存在，点击能切到深色
        # ------------------------------------------------------------------
        M.as_user(pg, "admin", "/projects")
        pg.wait_for_timeout(900)

        theme_btn = pg.locator(".sider-theme")
        M.ok(theme_btn.count() == 1, "侧栏有主题切换按钮")

        # 三态循环：跟随系统 → 亮色 → 深色。
        # 从「跟随系统」点两次到深色（第一次到亮色，第二次到深色）。
        # 不能假设起点：清掉存储后默认是 system，所以点两次到 dark。
        pg.evaluate("() => localStorage.removeItem('youzi.theme')")
        pg.reload()
        pg.wait_for_timeout(1200)
        M.as_user(pg, "admin", "/projects")
        pg.wait_for_timeout(900)

        theme_btn.click()
        pg.wait_for_timeout(500)
        theme_btn.click()
        pg.wait_for_timeout(900)

        html_class = pg.evaluate("() => document.documentElement.className")
        M.ok(
            "dark" in html_class,
            f"点两次后进入深色（html.class={html_class!r}）",
        )

        stored = pg.evaluate("() => localStorage.getItem('youzi.theme')")
        M.ok(stored == "dark", f"主题偏好已持久化（{stored!r}）")

        # ------------------------------------------------------------------
        # 2. 关键页面上没有浅色残块
        # ------------------------------------------------------------------
        pages = ["/projects", "/board?view=board", "/metrics", "/notifications"]
        for path in pages:
            pg.goto(f"{UI}{path}")
            pg.wait_for_timeout(1600)

            # 页面底色本身要暗
            body_bg = parse_rgb(
                pg.evaluate("() => getComputedStyle(document.body).backgroundColor")
            )
            M.ok(
                body_bg is not None and rgb_to_luminance(body_bg) < LIGHT_BLOCK_MAX_L,
                f"{path} 页面底是深色（{body_bg}）",
            )

            # 表格数据行不能是白带。
            # 注意：vxe 的行底色可能是透明的（继承表格容器的底色），
            # 透明**不是**残块 —— 它说明行本身没画底色，靠容器统一。
            # 所以这里只在拿到具体色值时判定。
            row_bg = pg.evaluate(
                """() => {
                    const row = document.querySelector('.vxe-body--row');
                    if (!row) return null;
                    return getComputedStyle(row).backgroundColor;
                }"""
            )
            if row_bg and row_bg not in ("rgba(0, 0, 0, 0)", "transparent"):
                rgb = parse_rgb(row_bg)
                M.ok(
                    rgb is not None and rgb_to_luminance(rgb) < LIGHT_BLOCK_MAX_L,
                    f"{path} 表格数据行不是浅色残块（{row_bg}）",
                )

            # 看板卡片不能是白块
            card_bg = pg.evaluate(
                """() => {
                    const card = document.querySelector('.bl-card');
                    if (!card) return null;
                    return getComputedStyle(card).backgroundColor;
                }"""
            )
            if card_bg and card_bg not in ("rgba(0, 0, 0, 0)", "transparent"):
                rgb = parse_rgb(card_bg)
                M.ok(
                    rgb is not None and rgb_to_luminance(rgb) < LIGHT_BLOCK_MAX_L,
                    f"{path} 看板卡片不是浅色残块（{card_bg}）",
                )

        # ------------------------------------------------------------------
        # 3. 深色下正文文字对比度够
        # ------------------------------------------------------------------
        pg.goto(f"{UI}/projects")
        pg.wait_for_timeout(1600)
        samples = pg.evaluate(
            """() => {
                const out = [];
                const pick = (sel, label) => {
                    const el = document.querySelector(sel);
                    if (!el) return;
                    const cs = getComputedStyle(el);
                    // 往上找第一个不透明背景当文字底色
                    let bgEl = el, bg = 'rgba(0, 0, 0, 0)';
                    while (bgEl && (bg === 'rgba(0, 0, 0, 0)' || bg === 'transparent')) {
                        bg = getComputedStyle(bgEl).backgroundColor;
                        if (bg === 'rgba(0, 0, 0, 0)' || bg === 'transparent') bgEl = bgEl.parentElement;
                    }
                    out.push({ label, color: cs.color, bg, size: cs.fontSize });
                };
                pick('.kpi-value', 'KPI 数字');
                pick('.kpi-label', 'KPI 标签');
                pick('.note', '说明文字');
                pick('.pm-page-head h2', '页面标题');
                return out;
            }"""
        )
        M.ok(len(samples) > 0, f"取到 {len(samples)} 个文字样本")
        for s in samples:
            fg = parse_rgb(s["color"])
            bg = parse_rgb(s["bg"])
            if fg is None or bg is None:
                M.ok(False, f"{s['label']} 的颜色可解析（fg={s['color']} bg={s['bg']}）")
                continue
            ratio = contrast(fg, bg)
            M.ok(
                ratio >= MIN_CONTRAST,
                f"{s['label']} 对比度 {ratio:.2f}:1 ≥ {MIN_CONTRAST}",
            )

        # ------------------------------------------------------------------
        # 4. 切回亮色能恢复
        # ------------------------------------------------------------------
        theme_btn.click()
        pg.wait_for_timeout(700)
        html_class = pg.evaluate("() => document.documentElement.className")
        M.ok(
            "dark" not in html_class,
            f"再点一次回到亮色（html.class={html_class!r}）",
        )
        body_bg = parse_rgb(
            pg.evaluate("() => getComputedStyle(document.body).backgroundColor")
        )
        M.ok(
            body_bg is not None and rgb_to_luminance(body_bg) > LIGHT_BLOCK_MAX_L,
            f"亮色下页面底是浅色（{body_bg}）",
        )

        # 恢复默认偏好，别影响别的验证
        pg.evaluate("() => localStorage.removeItem('youzi.theme')")

        # 401/403 是首屏还没设 localStorage 的时序（登录前 /api/auth/me），不算运行时错误
        real_errors = [e for e in errs if "401" not in e and "403" not in e]
        M.ok(not real_errors, f"全程无 JS 异常（{real_errors[:3]}）")

        ctx.close()
        b.close()

    print(f"\n通过 {len(M.passed)} 项，失败 {len(M.failed)} 项")
    for x in M.failed:
        print("  -", x)
    return 1 if M.failed else 0


if __name__ == "__main__":
    sys.exit(main())

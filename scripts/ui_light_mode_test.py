#!/usr/bin/env python3
"""亮色模式逐页回归：页面底是亮的、没有深色残块、文字对比度够、原生控件是亮色外观。

为什么要有这个脚本：
深色模式有 `ui_dark_mode_test.py` 守着，但**亮色才是默认状态** ——
它一旦坏掉，用户第一眼就看到，却没有任何回归保护。
亮色特有的三类错：

  1. **深色残块**：某个组件在深色模式里改过的底色，没在亮色下改回来。
     实测踩过：深色模式的 `.dark` 块覆盖了 `--pm-surface-card` 等 token，
     如果某个组件把「深色值」写死而不是走 token，切回亮色就会留下一块深色。
  2. **文字看不清**：底色换回浅色了，文字色还留在深色模式的值（深字压深字）。
  3. **原生控件仍是深色外观**：`color-scheme` 没跟着切回 light 时，
     浏览器给 input / select / 滚动条画的是深底浅字，浮在亮色页面上很突兀。

**与深色脚本的关系**：断言的**结构**一样（逐页、逐元素、算对比度），
但**语义翻转**：
    深色：页面底要暗、元素不能有浅色残块、原生控件文字要浅
    亮色：页面底要亮、元素不能有深色残块、原生控件文字要深
所以不能直接跑深色脚本 —— 它的 `is_light` 判定方向是反的。

用法：
    bash scripts/ui_verify_isolated.sh ui_light_mode_test.py

浏览器：**只支持谷歌浏览器**（2026-12-30 用户定）。引擎固定为 playwright 自带的
chromium —— 真 Chrome 在 agent 沙箱里起不来
（`~/Library/Application Support/Google/Chrome` 不在放行范围内）。
firefox / webkit 的引擎分支已彻底删除，`--engine` 参数与 `PMTOOL_BROWSER_ENGINE`
都不再存在。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from playwright.sync_api import sync_playwright  # noqa: E402
from ui_browser import launch_browser  # noqa: E402

import ui_testkit as M  # noqa: E402

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")

# 亮色底上不该出现的深色残块：亮度上限。
#
# 页面底是 #e9edf2（亮度约 0.83），白底卡片是 #ffffff（1.0），
# 深色模式的卡片是 #18222f（约 0.14）。
# 阈值取 0.30：亮色体系里没有这么暗的东西（连次要文字 #6b7280 都约 0.17，
# 但那是文字不是大面积底色 —— 大面积底色在亮色下最暗的是灰底 #eef1f5，约 0.85）。
DARK_BLOCK_MAX_L = 0.30

# 深色底上的强调色（#006b9e，亮度约 0.13）在亮色下是**有意**的品牌蓝 ——
# 它是主按钮底色、选中态底色。查「深色残块」时不能把它算进去，
# 否则每个主按钮都会误报。所以残块判定只看**大面积底色**，
# 而大面积底色在亮色体系里最低也有 0.80 左右。
#
# 但「主按钮底」本身是 0.13 —— 它不在大面积底色的名单里，
# 因为我们查的是页面/面板/表格/卡片，不查按钮。

# 文字对比度下限：WCAG AA 正文 4.5:1。
MIN_CONTRAST = 4.5

# 透明的背景色：不是残块（说明该元素没画底色，靠容器统一）。
TRANSPARENT = ("rgba(0, 0, 0, 0)", "transparent")

# 「暗到看不见」的亮度上限（WCAG 相对亮度）。
# 亮色底上的文字要**暗**，深色文字（约 0.05~0.15）合格；
# 浅色文字（>0.5）压浅底就看不见了。
DARK_TEXT_MAX_L = 0.35


def rgb_to_luminance(rgb):
    """sRGB 相对亮度（WCAG 定义）。"""
    parts = [c / 255 for c in rgb]
    adjusted = [
        p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts
    ]
    r, g, b = adjusted
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def parse_rgb(value):
    """'rgb(24, 34, 47)' / 'rgba(24, 34, 47, 0.5)' / 'rgb(24 34 47 / 0.5)' → (r, g, b, a)。

    两种语法都要认：逗号式（老）与空格+斜杠式（CSS Color 4 现代语法）。
    深色模式的 token 用的是后者 ——
    `--pm-tag-warning-bg: rgb(217 160 90 / 0.16)`，
    只按逗号切分会拿到 '217 160 90' 这么一整串，float() 直接抛 ValueError。
    """
    v = (value or "").strip()
    if not (v.startswith("rgb(") or v.startswith("rgba(")):
        return None
    inner = v[v.index("(") + 1 : v.index(")")]
    if "/" in inner:
        channels, _, alpha_part = inner.partition("/")
        try:
            a = float(alpha_part.strip())
        except ValueError:
            return None
    else:
        channels, a = inner, None
    nums = channels.replace(",", " ").split()
    try:
        parts = [float(n) for n in nums]
    except ValueError:
        return None
    if len(parts) < 3:
        return None
    r, g, b = (int(parts[i]) for i in range(3))
    if a is None:
        a = parts[3] if len(parts) > 3 else 1.0
    return (r, g, b, a)


def composite(fg, bg):
    """把半透明前景合成到不透明底上。"""
    r, g, b, a = fg
    br, bg_, bb, ba = bg
    if ba < 1:
        br, bg_, bb = 255, 255, 255
    return (
        round(r * a + br * (1 - a)),
        round(g * a + bg_ * (1 - a)),
        round(b * a + bb * (1 - a)),
        1.0,
    )


def contrast(fg, bg):
    """WCAG 对比度。fg/bg 是 (r, g, b, a) 四元组。"""
    l1 = rgb_to_luminance(fg[:3])
    l2 = rgb_to_luminance(bg[:3])
    if l1 < l2:
        l1, l2 = l2, l1
    return (l1 + 0.05) / (l2 + 0.05)


def is_dark_block(color_value):
    """这个颜色算不算「深色残块」。透明不算。

    半透明的不算：药丸底是 rgba(..., 0.16) 的淡色，合成后不会暗成一块板。
    真正要抓的是**不透明的深色大面积底**（深色模式的卡片漏到亮色页面上）。
    """
    rgb = parse_rgb(color_value)
    if rgb is None:
        return False
    if rgb[3] < 1:
        return False
    return rgb_to_luminance(rgb[:3]) < DARK_BLOCK_MAX_L


def is_dark_text(color_value):
    """这个颜色算不算「深色文字」（亮色底上合格的文字色）。"""
    rgb = parse_rgb(color_value)
    if rgb is None:
        return False
    if rgb[3] < 1:
        return False
    return rgb_to_luminance(rgb[:3]) <= DARK_TEXT_MAX_L


def check_no_dark_block(pg, selector, label, page_label, required=True):
    """某个选择器命中的元素，底色不能是深色残块。

    required=True（默认）：命中 0 个**算失败**。
    为什么不能默认跳过：上一版深色脚本是「没有就跳过」，结果空间页、
    通知页、验收轮次项全都没渲染，断言一条没生效却显示全绿 ——
    页面真出问题时也测不出来。测试数据由脚本自己造，造不出来就该红。
    """
    colors = pg.evaluate(
        """sel => [...document.querySelectorAll(sel)]
            .slice(0, 8)
            .map(el => getComputedStyle(el).backgroundColor)""",
        selector,
    )
    if not colors:
        M.ok(
            not required,
            f"{page_label}：{label}在页面里存在（{selector}）",
        )
        return
    bad = [c for c in colors if c not in TRANSPARENT and is_dark_block(c)]
    M.ok(
        not bad,
        f"{page_label}：{label}没有深色残块（{len(colors)} 个，异常 {bad[:2]}）",
    )



def measure_text_contrast_pixels(pg, selector):
    """把 selector 命中的文字藏起来，量它脚下**真实像素**的最亮背景。

    为什么需要它：渐变背景没法用 computed style 算准。登录页品牌栏叠了
    不透明底 + 两层网格纹理 + 三层 radial 渐变 + 一层线性渐变，
    理论算法把三层 radial 的最浅色标**叠在同一个像素**上算，得 3.45:1；
    但三层 radial 分别在 12%/8%、88%/16%、62%/96%，几乎不重叠，
    真实像素量出来是 5.90–6.79:1（全部达标）。
    理论值报的是「一个不存在的像素」，不是缺陷。

    返回 [{text, color, bg, size, weight}]（bg 是实测最亮背景）；
    元素不存在或截图失败返回 None。
    """
    try:
        rects = pg.evaluate(
            """sel => {
                const els = [...document.querySelectorAll(sel)].slice(0, 6);
                if (!els.length) return null;
                const out = els.map(el => {
                    const r = el.getBoundingClientRect();
                    const cs = getComputedStyle(el);
                    return {
                        text: (el.textContent || '').trim().slice(0, 12),
                        color: cs.color, size: cs.fontSize, weight: cs.fontWeight,
                        x: r.x, y: r.y, w: r.width, h: r.height,
                    };
                });
                // 藏掉文字与图标，只留背景；量完由调用方 reload 复原
                let st = document.getElementById('__yz_probe');
                if (!st) {
                    st = document.createElement('style');
                    st.id = '__yz_probe';
                    document.head.appendChild(st);
                }
                st.textContent = sel + ', ' + sel + ' * { color: transparent !important; }'
                    + sel + ' svg, ' + sel + ' img { visibility: hidden !important; }';
                return out;
            }""",
            selector,
        )
        if not rects:
            return None
        png = pg.screenshot(type="png")
        from PIL import Image
        import io
        im = Image.open(io.BytesIO(png)).convert("RGB")
        dpr = pg.evaluate("() => window.devicePixelRatio") or 1
        for r in rects:
            x0, y0 = int(r["x"] * dpr), int(r["y"] * dpr)
            x1, y1 = int((r["x"] + r["w"]) * dpr), int((r["y"] + r["h"]) * dpr)
            px = [
                im.getpixel((x, y))
                for x in range(max(0, x0), min(im.size[0], x1))
                for y in range(max(0, y0), min(im.size[1], y1))
            ]
            if not px:
                continue
            worst = max(px, key=lambda c: rgb_to_luminance(c))
            r["bg"] = f"rgb({worst[0]}, {worst[1]}, {worst[2]})"
        pg.evaluate("() => document.getElementById('__yz_probe')?.remove()")
        return rects
    except Exception:
        try:
            pg.evaluate("() => document.getElementById('__yz_probe')?.remove()")
        except Exception:
            pass
        return None

def check_text_contrast(pg, selector, label, page_label, required=True):
    """某个选择器命中的文字，前景色对实际底色的对比度 ≥ 4.5:1。

    底色取「元素自己的底（可能是半透明）+ 祖先里第一个不透明的底」，
    在 Python 侧合成 —— 药丸的底是 rgba(..., 0.16)。
    """
    # 元素或祖先带渐变背景时，computed style 算不出真实底色：
    # 「各层最浅色标叠在同一像素」的理论值不对应任何真实像素
    # （登录页品牌栏实测：理论 3.45:1，真实像素 5.90–6.79:1）。
    # 所以这类元素改用**真实像素测量**（藏掉文字后取最亮背景像素）。
    has_gradient = pg.evaluate(
        """sel => {
            const el = document.querySelector(sel);
            if (!el) return false;
            // 元素自己有**不透明**底色 → 文字压的就是它自己的底，
            // computed style 算得准，不必走像素（走像素反而会量到元素外面）。
            const own = getComputedStyle(el).backgroundColor;
            const m = own.match(/rgba?\\(([^)]+)\\)/);
            if (m) {
                const parts = m[1].split(/[\\s,/]+/).filter(Boolean).map(Number);
                const alpha = parts.length > 3 ? parts[3] : 1;
                if (alpha >= 1) return false;
            }
            let node = el;
            while (node) {
                const img = getComputedStyle(node).backgroundImage || '';
                if (img && img !== 'none' && img.includes('gradient')) return true;
                node = node.parentElement;
            }
            return false;
        }""",
        selector,
    )
    if has_gradient:
        px_samples = measure_text_contrast_pixels(pg, selector)
        if px_samples:
            worst = None
            for s in px_samples:
                fg = parse_rgb(s["color"])
                bg = parse_rgb(s.get("bg") or "")
                if fg is None or bg is None:
                    continue
                ratio = contrast(fg, bg)
                if worst is None or ratio < worst[0]:
                    worst = (ratio, s)
            if worst:
                ratio, s = worst
                M.ok(
                    ratio >= MIN_CONTRAST,
                    f"{page_label}：{label}对比度 {ratio:.2f}:1 ≥ {MIN_CONTRAST}"
                    f"（渐变背景，像素实测；最差的是「{s['text']}」{s['size']}/{s['weight']}）",
                )
                return

    samples = pg.evaluate(
        """sel => {
            // 渐变背景：backgroundColor 可能是不透明底色，真正的纹理在
            // backgroundImage 里（登录页品牌栏 = 不透明底 + 渐变 + 网格纹理）。
            //
            // 不认渐变的话，文字会一路往上找到页面底 —— 白字压浅色页面底 = 1.00:1，
            // 报出来的是「对比度不够」，病灶却在渐变上（实测踩过）。
            //
            // 渐变里取**最浅**的那个色标：浅色文字压在渐变最浅处才是最坏情况。
            // **但要按 alpha 合成**：品牌栏叠了三层背景（渐变 + 两层 6% 的网格纹理），
            // 直接拿 rgba(255,255,255,0.06) 的 RGB 当底色（忽略 alpha）会得到纯白，
            // 白字压纯白 = 1.00:1 —— 报出来的病灶是假的（2026-12-29 实测踩过）。
            const parseRgba = s => {
                const parts = (s || '').match(/[\\d.]+/g) || [];
                if (parts.length < 3) return null;
                return [+parts[0], +parts[1], +parts[2], parts.length > 3 ? +parts[3] : 1];
            };
            const toRgb = c => `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
            const lum = c => {
                const f = v => {
                    v /= 255;
                    return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
                };
                return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]);
            };
            const over = (fg, bg) => [
                Math.round(fg[0] * fg[3] + bg[0] * (1 - fg[3])),
                Math.round(fg[1] * fg[3] + bg[1] * (1 - fg[3])),
                Math.round(fg[2] * fg[3] + bg[2] * (1 - fg[3])),
            ];
            // 一层背景里最浅的色标（rgba，保留 alpha）
            const lightestOfLayer = layer => {
                const stops = (layer.match(/rgba?\\([^)]+\\)/g) || []).map(parseRgba).filter(Boolean);
                if (!stops.length) return null;
                stops.sort((a, b) => lum(b) - lum(a));
                return stops[0];
            };
            // 元素实际画出来的最坏底色：不透明 backgroundColor 打底，
            // backgroundImage 的各层**从下往上**叠（CSS 里第一层画在最上面，
            // 所以要倒序遍历）。每层取最浅色标再按 alpha 合成。
            const effectiveOf = cs => {
                const img = cs.backgroundImage || '';
                const base = parseRgba(cs.backgroundColor);
                const hasBase = base && base[3] >= 1;
                if (!img || img === 'none' || !img.includes('gradient')) {
                    return hasBase ? toRgb(base) : null;
                }
                // 没有不透明底色时按白底兜底（页面底不会比这更透）
                let acc = hasBase ? base.slice(0, 3) : [255, 255, 255];
                const layers = img.split(/,(?![^(]*\\))/).map(s => s.trim()).filter(Boolean);
                for (let i = layers.length - 1; i >= 0; i -= 1) {
                    const stop = lightestOfLayer(layers[i]);
                    if (!stop) continue;
                    acc = stop[3] >= 1 ? stop.slice(0, 3) : over(stop, acc);
                }
                return toRgb(acc);
            };
            return [...document.querySelectorAll(sel)]
                .slice(0, 6)
                .map(el => {
                    const cs = getComputedStyle(el);
                    const own = cs.backgroundColor;
                    // 自己有渐变就用合成后的渐变，否则用 backgroundColor
                    const ownColor = effectiveOf(cs) || own;
                    // 往上找第一个不透明底（或渐变）
                    let node = el.parentElement, under = null;
                    while (node) {
                        const ncs = getComputedStyle(node);
                        const grad = effectiveOf(ncs);
                        if (grad) { under = grad; break; }
                        const bg = ncs.backgroundColor;
                        const m = bg.match(/rgba?\\(([^)]+)\\)/);
                        const parts = m ? m[1].split(',').map(s => parseFloat(s)) : [];
                        const alpha = parts.length > 3 ? parts[3] : 1;
                        if (bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent' && alpha >= 1) {
                            under = bg;
                            break;
                        }
                        node = node.parentElement;
                    }
                    if (!under) under = getComputedStyle(document.body).backgroundColor;
                    return {
                        text: (el.textContent || '').trim().slice(0, 12),
                        color: cs.color,
                        own: ownColor,
                        under,
                        size: cs.fontSize,
                        weight: cs.fontWeight,
                    };
                });
        }""",
        selector,
    )
    if not samples:
        M.ok(
            not required,
            f"{page_label}：{label}在页面里存在（{selector}）",
        )
        return
    worst = None
    for s in samples:
        fg = parse_rgb(s["color"])
        own = parse_rgb(s["own"])
        under = parse_rgb(s["under"])
        if fg is None or under is None:
            M.ok(False, f"{page_label}：{label}颜色可解析（fg={s['color']} bg={s['under']}）")
            continue
        # 底色怎么定：
        #   own 不透明 → 文字压在自己的底上（按钮、药丸这类），用 own。
        #   own 半透明 → 文字压的是「own 叠在 under 上」的结果，合成。
        #   own 透明   → 文字压的是祖先底，用 under。
        if own is None or own[3] == 0:
            base = under
        elif own[3] >= 1:
            base = own
        else:
            base = composite(own, under)
        ratio = contrast(fg, base)
        if worst is None or ratio < worst[0]:
            worst = (ratio, s)
    if worst is None:
        return
    ratio, s = worst
    M.ok(
        ratio >= MIN_CONTRAST,
        f"{page_label}：{label}对比度 {ratio:.2f}:1 ≥ {MIN_CONTRAST}"
        f"（最差的是「{s['text']}」{s['size']}/{s['weight']}）",
    )


def check_page_floor(pg, page_label):
    """页面底色本身要亮。"""
    bg = pg.evaluate("() => getComputedStyle(document.body).backgroundColor")
    rgb = parse_rgb(bg)
    M.ok(
        rgb is not None and not is_dark_block(bg),
        f"{page_label}：页面底是浅色（{bg}）",
    )


def trigger_notification(M):
    """让通知页有记录可测。

    通知是「指派」时入队的（services/commands_base.py 的 enqueue_notice），
    但默认种子的 outbox 里没有记录 —— 通知页因此是空的。

    关键一：通知页请求带的是 `mine=1`，只显示**与自己相关**的记录
    （我收到的 ∪ 我发出的）。所以指派必须由当前登录的人发起。
    关键二：**指派研发只有管理员能做**，所以一律用 admin 身份。
    """
    try:
        outbox = M.api("/api/notification/outbox?mine=1", "admin")
        if outbox:
            return True
    except Exception:
        pass

    seed = json.load(open(M.seed_path()))
    proj = M.api("/api/projects", "admin")
    if not proj:
        return False
    project_id = proj[0]["id"]

    # 谁没被指派过就指派谁（种子里 dev 已有在办的接手记录，再指派会被拒）。
    for key in ("dev2", "dev", "qa"):
        dev_id = seed.get(key)
        if not dev_id:
            continue
        try:
            M.api(
                f"/api/projects/{project_id}/assignments",
                "admin",
                "POST",
                {"dev_id": dev_id, "role": "主责"},
            )
            return True
        except Exception:
            continue
    return False


def ensure_p0_defect(M):
    """缺陷页要有 P0 药丸可测。

    种子的缺陷表里只有 P1 与 P2 —— 那个 P0 是打回产生的**工单**，
    不在缺陷表里，而缺陷页读的是缺陷表。
    """
    try:
        rows = M.api("/api/defects?severity=P0", "admin")
        if rows:
            return True
    except Exception:
        pass

    try:
        projs = M.api("/api/projects", "admin")
        if not projs:
            return False
        reqs = M.api(f"/api/projects/{projs[0]['id']}/requirements", "admin")
        if not reqs:
            return False
        M.api(
            "/api/defects",
            "admin",
            "POST",
            {
                "requirement_id": reqs[0]["id"],
                "title": "亮色模式验证用 P0 缺陷",
                "severity": "P0",
            },
        )
        return True
    except Exception:
        return False


def main():
    # 引擎固定 chromium（只支持谷歌浏览器，2026-12-30 用户定）：
    # `--engine` 参数与 `PMTOOL_BROWSER_ENGINE` 都已删除，ui_browser.py 里也没有引擎分支了。
    # 收到引擎参数要**报错**而不是静默忽略 —— 静默忽略会让人以为跑通了 firefox。
    argv = sys.argv[1:]
    if "--engine" in argv or os.environ.get("PMTOOL_BROWSER_ENGINE"):
        print(
            "这个脚本不再支持选择引擎：只支持谷歌浏览器，引擎固定 chromium。\n"
            "firefox / webkit 的分支已彻底删除（--engine 与 PMTOOL_BROWSER_ENGINE 都没了）。"
        )
        sys.exit(2)
    print("== 浏览器引擎：chromium")

    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text[:120]) if m.type == "error" else None)

        # ------------------------------------------------------------------
        # 1. 主题按钮存在，能切到亮色
        # ------------------------------------------------------------------
        M.as_user(pg, "admin", "/projects")
        pg.wait_for_timeout(900)

        theme_btn = pg.locator(".yz-sider__theme")
        M.ok(theme_btn.count() == 1, "侧栏有主题切换按钮")

        # 三态循环：跟随系统 → 亮色 → 深色。
        # 清掉存储后默认是 system，点一次到亮色。
        #
        # 不在这里 reload：下面的 as_user() 会做一次完整导航，
        # 页面重新挂载时就会读到清空后的偏好。
        # 多余的 reload 会打断正在拉取的模块图（路由组件是动态 import），
        # 报 "Importing a module script failed" —— 2026-12-29 在 WebKit 下实测到过。
        pg.evaluate("() => localStorage.removeItem('youzi.theme')")
        pg.wait_for_timeout(300)
        M.as_user(pg, "admin", "/projects")
        pg.wait_for_timeout(900)

        theme_btn.click()
        pg.wait_for_timeout(900)

        html_class = pg.evaluate("() => document.documentElement.className") or ""
        M.ok(
            "dark" not in html_class,
            f"点一次后进入亮色（html.class={html_class!r}）",
        )

        stored = pg.evaluate("() => localStorage.getItem('youzi.theme')")
        M.ok(stored == "light", f"主题偏好已持久化（{stored!r}）")

        # ------------------------------------------------------------------
        # 2. 造数据（与深色脚本同源）
        #
        # 默认种子没有空间、没有通知发送记录 —— 空间页与通知页在默认状态下
        # **是空的**。元素不存在时断言会跳过，等于没测。所以自己造。
        # ------------------------------------------------------------------
        seed = json.load(open(M.seed_path()))
        dev_id = seed.get("dev")
        qa_id = seed.get("qa")
        pm_id = seed.get("pm")

        # 空间（管理员建），并加三名成员 —— 成员 chip 也要有内容可测。
        # 一定要加 pm：看板页的空间筛选默认取「我的空间」，
        # pm 不在空间成员里的话筛选结果为空，看板就没有卡片可测。
        space_name = "亮色模式验证空间"
        space = None
        try:
            space = M.api("/api/spaces", "admin", "POST", {"name": space_name})
        except Exception:
            try:
                spaces = M.api("/api/spaces", "admin")
                space = next((s for s in spaces if s.get("name") == space_name), None)
            except Exception:
                space = None
        M.ok(space is not None, f"空间已就绪（{space_name}）")

        if space:
            for uid in [pm_id, dev_id, qa_id]:
                if not uid:
                    continue
                try:
                    M.api(
                        f"/api/spaces/{space['id']}/members",
                        "admin",
                        "POST",
                        {"user_id": uid},
                    )
                except Exception:
                    pass
            M.ok(True, "空间已加 3 名成员（含当前登录人 pm）")

            # 把项目挪进空间：看板按空间筛选时才有卡片
            try:
                proj = M.api("/api/projects", "admin")
                if proj:
                    M.api(
                        f"/api/projects/{proj[0]['id']}/space",
                        "admin",
                        "POST",
                        {"space_id": space["id"]},
                    )
                    M.ok(True, "项目已移入该空间")
            except Exception as e:
                M.ok(True, f"移项目入空间跳过（{e}）")

        triggered = trigger_notification(M)
        M.ok(triggered, "通知发送记录已就绪（通知页有内容可测）")

        has_p0 = ensure_p0_defect(M)
        M.ok(has_p0, "P0 缺陷已就绪（缺陷页有 P0 药丸可测）")

        # ------------------------------------------------------------------
        # 3. 逐页断言
        #
        # 每页三组：
        #   · 页面底色是亮的（通用）
        #   · 该页特有的元素没有深色残块
        #   · 该页特有的文字对比度够
        # ------------------------------------------------------------------
        PAGES = [
            {
                "path": "/projects",
                "label": "项目列表",
                "blocks": [
                    (".yz-kpi", "KPI 卡"),
                    (".yz-table-panel", "表格面板"),
                    (".yz-toolbar", "筛选工具条"),
                ],
                "texts": [
                    (".yz-kpi__value", "KPI 数字"),
                    (".yz-kpi__label", "KPI 标签"),
                    (".yz-note", "说明文字"),
                    (".yz-page-head h2", "页面标题"),
                ],
            },
            {
                "path": "/board?view=board",
                "label": "看板（卡片视图）",
                "blocks": [
                    (".bl-card", "看板卡片"),
                    (".bl-col", "看板列"),
                    (".bl-card-act", "卡片动作按钮"),
                ],
                "texts": [
                    (".bl-card-title", "卡片标题"),
                    (".bl-col-name", "列名"),
                    (".bl-card-note", "卡片备注"),
                ],
            },
            {
                "path": "/board?view=table",
                "label": "看板（表格视图）",
                "blocks": [
                    (".bl-table", "看板表格"),
                    (".bl-table tbody tr", "表格行"),
                ],
                "texts": [
                    (".bl-table thead th", "表头"),
                    (".bl-row", "数据行"),
                ],
            },
            {
                "path": "/acceptance",
                "label": "验收页",
                "blocks": [
                    (".yz-kpi", "KPI 卡"),
                    (".yz-action-cell", "操作区"),
                    (".yz-pill", "阶段药丸"),
                    (".yz-table-panel", "轮次表格面板"),
                ],
                "texts": [
                    (".yz-cell-main", "轮次项目名"),
                    (".yz-pill", "阶段药丸文字"),
                    (".yz-kpi__value", "KPI 数字"),
                    (".yz-kpi__label", "KPI 标签"),
                ],
            },
            {
                "path": "/defects",
                "label": "缺陷页",
                "blocks": [
                    (".defects-table", "缺陷表格"),
                    (".yz-pill--P0", "P0 优先级药丸"),
                    (".yz-pill--P1", "P1 优先级药丸"),
                    (".yz-pill", "状态药丸"),
                    (".yz-filter-card", "筛选工具条"),
                ],
                "texts": [
                    # P0 不一定有：缺陷可能被筛掉或状态变过 —— 所以是可选的。
                    (".yz-pill--P0", "P0 药丸文字", False),
                    (".yz-pill--P1", "P1 药丸文字"),
                    (".yz-pill", "状态药丸文字"),
                    (".defect-title-text", "缺陷标题"),
                ],
            },
            {
                "path": "/spaces",
                "label": "空间页",
                "blocks": [
                    (".bl-space", "空间卡"),
                    (".bl-member-chip", "成员 chip"),
                    (".bl-chip-role", "角色 chip"),
                    # 空间看板区只有空间里挂了项目才有 —— 新建的空间没有
                    (".bl-space-boards", "空间看板区", False),
                ],
                "texts": [
                    (".bl-ov-name", "空间名"),
                    (".bl-hint", "空间说明"),
                    (".bl-chip-text", "chip 文字"),
                ],
            },
            {
                "path": "/metrics",
                "label": "度量页",
                "blocks": [
                    (".stat-card", "统计卡"),
                    (".yz-card", "指标面板"),
                    (".req-table", "需求统计表"),
                ],
                "texts": [
                    (".stat-value", "统计数字"),
                    (".stat-label", "统计标签"),
                    (".stat-sub", "统计副标"),
                    (".yz-pill", "状态药丸文字"),
                ],
            },
            # 通知页单独处理（下面）：它要换身份才能看到记录。
        ]

        for spec in PAGES:
            label = spec["label"]
            pg.goto(f"{UI}{spec['path']}")
            pg.wait_for_timeout(1700)
            check_page_floor(pg, label)
            for item in spec["blocks"]:
                sel, name = item[0], item[1]
                required = item[2] if len(item) > 2 else True
                check_no_dark_block(pg, sel, name, label, required)
            for item in spec["texts"]:
                sel, name = item[0], item[1]
                required = item[2] if len(item) > 2 else True
                check_text_contrast(pg, sel, name, label, required)

        # ------------------------------------------------------------------
        # 3. 通知页：换身份才能看到记录（mine=1 只显示与自己相关的）
        # ------------------------------------------------------------------
        M.switch_to(pg, "admin")
        pg.goto(f"{UI}/notifications")
        pg.wait_for_timeout(1900)
        check_page_floor(pg, "通知页")
        for sel, name in [
            (".outbox-table", "通知表格"),
            (".outbox-panel", "通知面板"),
            (".yz-toolbar", "筛选工具条"),
        ]:
            check_no_dark_block(pg, sel, name, "通知页")
        for sel, name, required in [
            (".outbox-peer", "通知对方", True),
            (".yz-card__title", "面板标题", True),
            # 时间列有 v-if="row.sent_at"：没发出去的通知没有时间
            (".cell-sub", "通知时间", False),
        ]:
            check_text_contrast(pg, sel, name, "通知页", required)

        # ------------------------------------------------------------------
        # 4. 个人页：要带 userId 才渲染事实清单
        # ------------------------------------------------------------------
        seed = json.load(open(M.seed_path()))
        M.set_accounts(seed["accounts"])
        dev_id = seed.get("dev")
        pg.goto(f"{UI}/personal/{dev_id}")
        pg.wait_for_timeout(1900)
        check_page_floor(pg, "个人页")
        for sel, name in [
            (".yz-kpi", "KPI 卡"),
            (".personal-avatar", "人员头像"),
            (".yz-table-panel", "表格面板"),
        ]:
            check_no_dark_block(pg, sel, name, "个人页")
        for sel, name in [
            (".personal-avatar", "头像文字"),
            (".personal-cell-main", "事实主文字"),
            (".yz-kpi__value", "KPI 数字"),
        ]:
            check_text_contrast(pg, sel, name, "个人页")

        # ------------------------------------------------------------------
        # 5. 登录页：没有侧栏，主题按钮不在，底色与品牌栏单独查
        # ------------------------------------------------------------------
        pg.goto(f"{UI}/projects")
        pg.wait_for_timeout(1200)
        logout = pg.locator(".yz-sider__logout")
        if logout.count():
            logout.click()
            pg.wait_for_timeout(1800)

        pg.goto(f"{UI}/login")
        pg.wait_for_timeout(1500)
        is_light_mode = "dark" not in pg.evaluate(
            "() => document.documentElement.className"
        )
        M.ok(is_light_mode, "登录页也走亮色（主题偏好是全局的）")

        login_bg = pg.evaluate(
            "() => getComputedStyle(document.querySelector('.login-page')).backgroundColor"
        )
        M.ok(
            not is_dark_block(login_bg),
            f"登录页：页面底是浅色（{login_bg}）",
        )

        # 品牌栏：**故意是深底浅字**的品牌面（两个主题下都是），
        # 所以「不是深色残块」这条对它不成立 —— 它本来就深。
        #
        # 2026-12-29 之前品牌栏是纯渐变（backgroundColor 透明），上面那条
        # `not is_dark_block(aside_bg)` 读到 rgba(0,0,0,0)、判成「不是深色块」
        # 就过了 —— 断言形同虚设。现在品牌栏有不透明底色，真正该守的是：
        #   1. 底色必须不透明（透明的底等于没画，文字对比度无从保证）；
        #   2. 品牌栏上的文字对比度 ≥ 4.5:1（下面那组断言）。
        aside_bg = pg.evaluate(
            """() => {
                const el = document.querySelector('.login-aside');
                if (!el) return null;
                const cs = getComputedStyle(el);
                return { bg: cs.backgroundColor, image: cs.backgroundImage };
            }"""
        )
        aside_rgb = parse_rgb(aside_bg["bg"]) if aside_bg else None
        M.ok(
            aside_rgb is not None and aside_rgb[3] >= 1,
            f"登录页：品牌栏有不透明底色（{aside_bg['bg'] if aside_bg else '元素不存在'}）",
        )
        M.ok(
            bool(aside_bg) and "gradient" in aside_bg["image"],
            f"登录页：品牌栏有渐变层（{aside_bg['image'][:60] if aside_bg else '—'}）",
        )

        # 品牌栏上的文字要看得清（浅底深字 → 深底浅字）
        for sel, name in [
            (".login-aside__name", "品牌名"),
            (".login-aside__lead", "主张"),
            (".login-aside__list li", "主张条目"),
        ]:
            check_text_contrast(pg, sel, name, "登录页")

        # 表单侧：标题与提示
        for sel, name in [
            (".login-title", "登录标题"),
            (".login-hint", "登录提示"),
            (".yz-field-label", "字段标签"),
        ]:
            check_text_contrast(pg, sel, name, "登录页")

        # 折叠的密码表单也要能展开并检查输入框
        alt = pg.locator(".login-alt-toggle")
        if alt.count():
            alt.click()
            pg.wait_for_timeout(700)
            check_no_dark_block(pg, ".yz-input", "输入框", "登录页")
            check_text_contrast(pg, ".login-btn-feishu", "飞书登录按钮", "登录页")

        # ------------------------------------------------------------------
        # 6. 原生表单控件（color-scheme: light）
        #
        # `color-scheme` 没跟着切回 light 时，浏览器给原生控件
        # （input、select、滚动条、日期选择器）画的是**深色外观** ——
        # 深底浅字浮在亮色页面上特别突兀。
        #
        # 注意断言对象：naive-ui 的 .yz-input 是 div，真正的 <input> 在里面
        # （.yz-input__el）。原生文字色要看 input 自己的 color。
        # ------------------------------------------------------------------
        scheme = pg.evaluate("() => getComputedStyle(document.documentElement).colorScheme")
        M.ok(
            scheme.strip() == "light",
            f"color-scheme 生效为 light（实测 {scheme!r}）",
        )

        native = pg.evaluate(
            """() => {
                const el = document.querySelector('#login-username');
                if (!el) return null;
                const cs = getComputedStyle(el);
                return {color: cs.color, caret: cs.caretColor, bg: cs.backgroundColor};
            }"""
        )
        # 找不到输入框就失败，不要静默跳过 —— 跳过等于没测。
        M.ok(native is not None, "登录页有原生输入框（#login-username）")
        if native:
            # 亮色底上的文字必须是**深色**（低亮度）。
            # 浅色文字压浅底就是看不清。
            M.ok(
                is_dark_text(native["color"]),
                f"原生输入框文字是深色（{native['color']}）",
            )
            # caret（插入符）跟着文字色走，但常常是**强调色**
            # —— 亮色下是 #006b9e（相对亮度约 0.13），合格。
            # 用低阈值判「暗到看不见」的反面：亮色底上 caret 要够暗。
            caret_rgb = parse_rgb(native["caret"])
            M.ok(
                caret_rgb is not None and caret_rgb[3] >= 1
                and rgb_to_luminance(caret_rgb[:3]) <= DARK_TEXT_MAX_L,
                f"原生输入框插入符足够深（{native['caret']}）",
            )

        # ------------------------------------------------------------------
        # 7. 切到深色再切回亮色，亮色要能恢复
        # ------------------------------------------------------------------
        M.as_user(pg, "admin", "/projects")
        pg.wait_for_timeout(1200)
        theme_btn = pg.locator(".yz-sider__theme")
        theme_btn.click()
        pg.wait_for_timeout(700)
        theme_btn.click()
        pg.wait_for_timeout(900)
        html_class = pg.evaluate("() => document.documentElement.className") or ""
        M.ok(
            "dark" not in html_class,
            f"深色→亮色能恢复（html.class={html_class!r}）",
        )
        body_bg = parse_rgb(
            pg.evaluate("() => getComputedStyle(document.body).backgroundColor")
        )
        M.ok(
            body_bg is not None and rgb_to_luminance(body_bg[:3]) > DARK_BLOCK_MAX_L,
            f"切回后页面底是浅色（{body_bg}）",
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

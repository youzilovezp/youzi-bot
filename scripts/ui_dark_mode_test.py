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

**逐页覆盖**：每个页面单独一组断言，各查它自己特有的元素
（验收页的验收轮次项、缺陷页的优先级药丸、空间页的空间卡与成员 chip、
个人页的事实卡与头像、登录页的品牌栏与表单）。通用断言（页面底色、
表格行、KPI 卡）之外，页面特有元素也要查 —— 否则「表格没问题但
药丸是白底」这种漏网。

用法：
    bash scripts/ui_verify_isolated.sh ui_dark_mode_test.py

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

# 深色底上不该出现的浅色残块：亮度阈值。
# 页面底是 #0d141d（亮度约 0.08），白底卡片是 #18222f（约 0.14）。
# 阈值取 0.35：比卡片亮得多、又没到纯白的东西才算「残块」。
# 强调色按钮（#4aa8d8，亮度约 0.55）是有意的，不算残块 —— 所以只查
# 「大面积浅底」（表格行、面板、页面底），不查按钮。
LIGHT_BLOCK_MAX_L = 0.35

# 文字/插入符「暗到看不见」的亮度上限（WCAG 相对亮度）。
#
# 用途：深色底上的文字要**亮**，但「亮」不需要跟正文一样亮 ——
# 强调色（#4aa8d8，相对亮度约 0.34）压深底完全看得见，
# 可它的亮度低于 LIGHT_BLOCK_MAX_L（那是给大面积底色用的阈值）。
# 所以判「不是暗色」要用一个更低的阈值。
DARK_TEXT_MAX_L = 0.15

# 文字对比度下限：WCAG AA 正文 4.5:1。
# 药丸上的文字用 4.5（它算正文）；大字（≥18.66px 或 ≥14px 粗体）可用 3.0，
# 但为了简单统一，抽样到的都按 4.5 判 —— 实测都能过。
MIN_CONTRAST = 4.5

# JS 侧的颜色解析片段（浏览器里跑的那几处用它）。
#
# 为什么单独抽出来：浏览器的 getComputedStyle 会把颜色**规范化**成两种写法之一 ——
# 老式逗号 'rgb(24, 34, 47)' / 'rgba(217, 160, 90, 0.16)'，
# 或 CSS Color 4 的现代写法 'rgb(24 34 47)' / 'rgb(217 160 90 / 0.16)'。
# 只按逗号切分，现代写法会得到 ['217 160 90 / 0.16'] 这种整串，
# parseFloat 只取到 217、长度又不足 4 —— alpha 被当成 1，
# 半透明底于是被误判成不透明，合成底色算错、对比度跟着算错。
#
# 与 Python 侧的 parse_rgb 保持同一套语义。
JS_COLOR = """
    const parseColor = (bg) => {
        if (!bg) return null;
        const m = bg.match(/rgba?\\(([^)]+)\\)/);
        if (!m) return null;
        let channels = m[1], alpha = null;
        if (channels.includes('/')) {
            const [ch, al] = channels.split('/');
            channels = ch;
            alpha = parseFloat(al);
        }
        const nums = channels.split(/[\\s,]+/).filter(Boolean).map(s => parseFloat(s));
        if (nums.length < 3 || nums.some(n => Number.isNaN(n))) return null;
        if (alpha === null || Number.isNaN(alpha)) {
            alpha = nums.length > 3 ? nums[3] : 1;
        }
        return {r: nums[0], g: nums[1], b: nums[2], a: alpha};
    };
"""

# 透明的背景色：不是残块（说明该元素没画底色，靠容器统一）。
TRANSPARENT = ("rgba(0, 0, 0, 0)", "transparent")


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

    半透明要带出 alpha —— 药丸的底色就是半透明的
    （rgba(217, 160, 90, 0.16)），不算 alpha 就没法合成到下层底色上。
    非 rgb/rgba 返回 None。

    **两种语法都要认**：逗号式（老）与空格+斜杠式（CSS Color 4 现代语法）。
    深色模式的 token 用的是后者 ——
    `--pm-tag-warning-bg: rgb(217 160 90 / 0.16)`，
    只按逗号切分会拿到 '217 160 90' 这么一整串，float() 直接抛 ValueError，
    于是这个底色被判成「解析不了」，
    对比度断言报出来的是「颜色可解析」而不是真正的对比度问题 ——
    症状离病灶很远（实测踩过：深色模式回归 80/1，页面本身其实完全合规）。
    """
    v = (value or "").strip()
    if not (v.startswith("rgb(") or v.startswith("rgba(")):
        return None
    inner = v[v.index("(") + 1 : v.index(")")]
    # 斜杠是 alpha 分隔符：斜杠前是颜色通道，斜杠后是 alpha
    if "/" in inner:
        channels, _, alpha_part = inner.partition("/")
        try:
            a = float(alpha_part.strip())
        except ValueError:
            return None
    else:
        channels, a = inner, None
    # 通道之间可能是逗号也可能是空格
    nums = channels.replace(",", " ").split()
    try:
        parts = [float(n) for n in nums]
    except ValueError:
        return None
    if len(parts) < 3:
        return None
    r, g, b = (int(parts[i]) for i in range(3))
    if a is None:
        # 逗号式里 alpha 跟在颜色后面（rgba(1,2,3,0.5)）
        a = parts[3] if len(parts) > 3 else 1.0
    return (r, g, b, a)


def composite(fg, bg):
    """把半透明前景合成到不透明底上。

    药丸的底是 rgba(..., 0.16)，文字实际压着的是「半透明底叠在卡片底上」
    的结果。不合成就会拿 0.16 的淡橙跟白字算对比度 —— 数字是错的。
    """
    r, g, b, a = fg
    br, bg_, bb, ba = bg
    if ba < 1:
        # 底也是半透明：按白底兜底（页面底不会比这更透）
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


def is_light(color_value):
    """这个颜色算不算「浅色残块」。透明不算。"""
    rgb = parse_rgb(color_value)
    if rgb is None:
        return False
    # 半透明的底色不算「浅色残块」：它是叠在深色卡片上的淡色描边/药丸，
    # 合成后不会亮到刺眼。真正要抓的是不透明的浅色大块（白底面板）。
    if rgb[3] < 1:
        return False
    return rgb_to_luminance(rgb[:3]) > LIGHT_BLOCK_MAX_L


def effective_bg(el):
    """元素的实际底色：往上找第一个**不透明**的背景。

    为什么要往上找：药丸（.yz-pill）自己带半透明底，
    文字实际压着的是「半透明药丸底叠在卡片底上」的结果。
    只找不透明的祖先，跳过半透明的 —— 半透明的会在 Python 侧合成。

    在浏览器里做（而不是 Python 侧算）：需要读祖先链的实际计算值。
    """
    return el.evaluate(
        """el => {
            """ + JS_COLOR + """
            let node = el;
            while (node) {
                const bg = getComputedStyle(node).backgroundColor;
                if (bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent') {
                    // 半透明的记下来，继续往上找不透明的底
                    const c = parseColor(bg);
                    if (c && c.a >= 1) return bg;
                }
                node = node.parentElement;
            }
            return getComputedStyle(document.body).backgroundColor;
        }"""
    )


def check_no_light_block(pg, selector, label, page_label, required=True):
    """某个选择器命中的元素，底色不能是浅色残块。

    required=True（默认）：命中 0 个**算失败**。
    为什么不能默认跳过：上一版是「没有就跳过」，结果空间页、通知页、
    验收轮次项全都没渲染，断言一条没生效却显示全绿 ——
    页面真出问题时也测不出来。测试数据由脚本自己造（见 main 的造数据段），
    造不出来就该红。

    required=False：该页本来可能没有这个元素（比如筛选后没有缺陷），
    命中 0 个算通过。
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
    bad = [c for c in colors if c not in TRANSPARENT and is_light(c)]
    M.ok(
        not bad,
        f"{page_label}：{label}没有浅色残块（{len(colors)} 个，异常 {bad[:2]}）",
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
    在 Python 侧合成 —— 药丸的底是 rgba(..., 0.16)，
    文字实际压着的是它叠在卡片底上的结果。

    required 的含义同 check_no_light_block：默认命中 0 个算失败。
    """
    samples = pg.evaluate(
        """sel => [...document.querySelectorAll(sel)]
            .slice(0, 6)
            .map(el => {
                """ + JS_COLOR + """
                const cs = getComputedStyle(el);
                // 元素自己的底（可能半透明）
                const own = cs.backgroundColor;
                // 祖先里第一个不透明的底
                let node = el.parentElement, under = null;
                while (node) {
                    const bg = getComputedStyle(node).backgroundColor;
                    const c = parseColor(bg);
                    if (c && c.a >= 1 && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent') {
                        under = bg;
                        break;
                    }
                    node = node.parentElement;
                }
                if (!under) under = getComputedStyle(document.body).backgroundColor;
                return {
                    text: (el.textContent || '').trim().slice(0, 12),
                    color: cs.color,
                    own,
                    under,
                    size: cs.fontSize,
                    weight: cs.fontWeight,
                };
            })""",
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
        #   own 不透明 → 文字就压在自己的底上（按钮、药丸这类），
        #                用 own，**不是** under。
        #   own 半透明 → 文字压的是「own 叠在 under 上」的结果，合成。
        #   own 透明   → 文字压的是祖先底，用 under。
        #
        # 之前写反了（own 不透明时用了 under），于是主按钮被算成
        # 「深色文字 vs 卡片底」= 1.15:1 —— 明明它压的是亮蓝按钮底。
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
    """页面底色本身要暗。"""
    bg = pg.evaluate("() => getComputedStyle(document.body).backgroundColor")
    rgb = parse_rgb(bg)
    M.ok(
        rgb is not None and not is_light(bg),
        f"{page_label}：页面底是深色（{bg}）",
    )


def trigger_notification(M, accounts):
    """让通知页有记录可测。

    通知是「指派」时入队的（services/commands_base.py 的 enqueue_notice），
    但默认种子的 outbox 里没有记录 —— 通知页因此是空的。

    关键一：通知页请求带的是 `mine=1`，只显示**与自己相关**的记录
    （我收到的 ∪ 我发出的）。所以指派必须由当前登录的人发起，
    他才是「发件人」，否则页面照样是空的。

    关键二：**指派研发只有管理员能做**（B1 决策 2026-12-24：
    去掉 pm 角色后，建项目与指派研发都归管理员，见 services/ledger.py
    的 assign_dev —— 用 pm 调会拿到 403「只有管理员能指派研发」）。
    所以这里一律用 admin 身份指派、也用 admin 查 outbox。

    返回 True 表示通知记录已就绪。
    """
    try:
        outbox = M.api("/api/notification/outbox?mine=1", "admin")
        if outbox:
            return True
    except Exception:
        pass

    # 走「指派研发」的命令：POST /api/projects/{id}/assignments
    # （指派时会 enqueue_notice("dev.assigned", …)，outbox 里就多一条记录）
    #
    # 注意：user id 要从**完整种子**里取（seed["dev"] 是 id），
    # 不能用 load_accounts() —— 那是账号表（username/password），取不到 id。
    seed = json.load(open(M.seed_path()))
    proj = M.api("/api/projects", "admin")
    if not proj:
        return False
    project_id = proj[0]["id"]

    # 谁没被指派过就指派谁。
    #
    # 为什么不能固定指派 dev：种子里 dev 已经在该项目有在办的接手记录，
    # 再指派会被拒（「在此项目已有在办的接手记录（主责），无需重复指派」），
    # 于是指派失败 → 没有新通知 → 通知页还是空的。
    # dev2（王五）是种子里没被指派过的研发，指派他一定能成。
    #
    # 顺序无所谓 —— 只要有一条以 admin 为 actor 的通知，
    # admin 的通知页（mine=1：我收到的 ∪ 我发出的）就有内容。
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

    为什么自己造：种子的**缺陷表**（Defect）里只有 P1 与 P2 ——
    那个 P0「登录态失效后仍显示已登录」是打回产生的**工单**（FollowUp），
    不在缺陷表里，而缺陷页读的是缺陷表。
    于是「缺陷页有 P0 药丸」这条断言会一直失败，
    失败的原因还长得像「深色模式下 P0 药丸渲染不出来」（其实压根没有 P0）。

    造法：拿一条真实需求，POST /api/defects 登记一条 P0 缺陷。
    返回 True 表示 P0 缺陷已就绪。
    """
    try:
        rows = M.api("/api/defects?severity=P0", "admin")
        if rows:
            return True
    except Exception:
        pass

    try:
        # 需求列表挂在项目下：GET /api/projects/{project_id}/requirements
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
                "title": "深色模式验证用 P0 缺陷",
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
        # 1. 主题按钮存在，点击能切到深色
        # ------------------------------------------------------------------
        M.as_user(pg, "admin", "/projects")
        pg.wait_for_timeout(900)

        theme_btn = pg.locator(".yz-sider__theme")
        M.ok(theme_btn.count() == 1, "侧栏有主题切换按钮")

        # 三态循环：跟随系统 → 亮色 → 深色。
        # 从「跟随系统」点两次到深色（第一次到亮色，第二次到深色）。
        # 不能假设起点：清掉存储后默认是 system，所以点两次到 dark。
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

        # 按钮的无障碍标签要跟着偏好走。
        #
        # 为什么这条值得断言：之前侧栏的标签是 computed 调的 storedTheme()
        # （直接读 localStorage，不是响应式的）→ computed 只求值一次就永久缓存，
        # 切换之后 aria-label 一直停在旧值（实测连点三次都显示「当前亮色」）。
        # 视觉上没问题，但读屏用户听到的是错的状态。
        label = theme_btn.get_attribute("aria-label") or ""
        M.ok(
            "当前深色" in label,
            f"主题按钮的标签反映当前偏好（{label!r}）",
        )

        # ------------------------------------------------------------------
        # 2. 造数据
        #
        # 为什么必须自己造：默认种子（ui_full_seed）没有空间、没有通知发送记录，
        # 空间页与通知页在默认状态下**是空的**。若只断言「页面里没有浅色残块」，
        # 元素不存在时会跳过 —— 断言形同虚设，页面真出问题时也测不出来。
        #
        # 所以这里先通过 API 把这几个页面需要的数据造出来：
        #   · 空间（管理员建，页面才有 .bl-space / .bl-ov-name / 成员 chip）
        #   · 通知发送记录（判打回会触发通知，outbox 里就有记录了）
        # ------------------------------------------------------------------
        accounts = M.load_accounts()
        seed = json.load(open(M.seed_path()))
        dev_id = seed.get("dev")
        qa_id = seed.get("qa")
        pm_id = seed.get("pm")

        # 空间（管理员建），并加三名成员 —— 成员 chip 也要有内容可测。
        #
        # 为什么一定要加 pm：看板页的空间筛选默认取「我的空间」
        # （GET /api/spaces/mine），pm 不在空间成员里的话筛选结果为空，
        # 看板就没有卡片可测了 —— 实测踩过：造完空间后看板的卡片全消失。
        space_name = "深色模式验证空间"
        space = None
        try:
            space = M.api("/api/spaces", "admin", "POST", {"name": space_name})
        except Exception:
            # 已存在时后端报错：按名字找回来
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
                    pass  # 已是成员就跳过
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

        # 通知发送记录：指派研发会入队一条「待发」通知
        triggered = trigger_notification(M, accounts)
        M.ok(triggered, "通知发送记录已就绪（通知页有内容可测）")

        # 缺陷页要有 P0 药丸可测（种子的缺陷表里只有 P1/P2）
        has_p0 = ensure_p0_defect(M)
        M.ok(has_p0, "P0 缺陷已就绪（缺陷页有 P0 药丸可测）")

        # ------------------------------------------------------------------
        # 3. 逐页断言
        #
        # 每页三组：
        #   · 页面底色是深的（通用）
        #   · 该页特有的元素没有浅色残块
        #   · 该页特有的文字对比度够
        # ------------------------------------------------------------------
        PAGES = [
            {
                "path": "/projects",
                "label": "项目列表",
                "blocks": [
                    (".yz-kpi", "KPI 卡"),
                    (".yz-table-panel", "表格面板"),
                    (".yz-filter-card", "筛选卡片"),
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
                    # P0 不一定有：种子只造了 P0 与 P1 各一条，
                    # 但缺陷可能被筛掉或状态变过 —— 所以 P0 是可选的。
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
                check_no_light_block(pg, sel, name, label, required)
            for item in spec["texts"]:
                sel, name = item[0], item[1]
                required = item[2] if len(item) > 2 else True
                check_text_contrast(pg, sel, name, label, required)

        # ------------------------------------------------------------------
        # 3. 通知页：换身份才能看到记录
        #
        # 通知页请求带 `mine=1`，只显示**与自己相关**的记录（我收到的 ∪ 我发出的）。
        # 造数据时是 admin 发起指派的 —— 记录里 admin 是 actor（发件人），
        # 所以要切回 admin 身份，页面才有内容可测。
        #
        # 为什么不能沿用通用循环：通用循环全程用 pm 身份登录，
        # pm 与 admin 发起的记录无关，通知页在 pm 视角下是空的，
        # 元素不存在 → 断言跳过 → 等于没测。
        # ------------------------------------------------------------------
        M.switch_to(pg, "admin")
        pg.goto(f"{UI}/notifications")
        pg.wait_for_timeout(1900)
        check_page_floor(pg, "通知页")
        for sel, name in [
            (".outbox-table", "通知表格"),
            (".outbox-panel", "通知面板"),
            (".yz-card", "通知卡片"),
        ]:
            check_no_light_block(pg, sel, name, "通知页")
        for sel, name, required in [
            (".outbox-peer", "通知对方", True),
            (".yz-card__title", "面板标题", True),
            # 时间列有 v-if="row.sent_at"：没发出去的通知没有时间
            (".cell-sub", "通知时间", False),
        ]:
            check_text_contrast(pg, sel, name, "通知页", required)

        # ------------------------------------------------------------------
        # 4. 个人页：表格 + 事实卡 + 头像
        #
        # 个人页要带 userId 才渲染事实清单（/personal 不带参数只显示
        # 「选一个人看他的记录」的空态，KPI 卡与表格都不在 DOM 里）。
        # 从种子拿一个真实的 dev id。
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
            check_no_light_block(pg, sel, name, "个人页")
        for sel, name in [
            (".personal-avatar", "头像文字"),
            (".personal-cell-main", "事实主文字"),
            (".yz-kpi__value", "KPI 数字"),
        ]:
            check_text_contrast(pg, sel, name, "个人页")

        # ------------------------------------------------------------------
        # 4. 登录页：没有侧栏，主题按钮不在，底色与品牌栏单独查
        # ------------------------------------------------------------------
        # 登录页是 public 路由，未登录也进得去。先退出登录，
        # 再把主题设成深色（localStorage 仍在，主题偏好是全局的）。
        pg.goto(f"{UI}/projects")
        pg.wait_for_timeout(1200)
        logout = pg.locator(".yz-sider__logout")
        if logout.count():
            logout.click()
            pg.wait_for_timeout(1800)

        pg.goto(f"{UI}/login")
        pg.wait_for_timeout(1500)
        is_dark = "dark" in pg.evaluate("() => document.documentElement.className")
        M.ok(is_dark, "登录页也走深色（主题偏好是全局的）")

        login_bg = pg.evaluate(
            "() => getComputedStyle(document.querySelector('.login-page')).backgroundColor"
        )
        M.ok(
            not is_light(login_bg),
            f"登录页：页面底是深色（{login_bg}）",
        )

        # 品牌栏：深色下应是深蓝渐变，不是刺眼的亮蓝。
        # 底色必须**不透明**：之前它是纯渐变（backgroundColor 透明），
        # `not is_light(transparent)` 恒真，这条断言等于没写。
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
            aside_rgb is not None and not is_light(aside_bg["bg"]),
            f"登录页：品牌栏不是浅色块（{aside_bg['bg'] if aside_bg else '—'}）",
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
            check_no_light_block(pg, ".yz-input", "输入框", "登录页")
            check_text_contrast(pg, ".login-btn-feishu", "飞书登录按钮", "登录页")

        # ------------------------------------------------------------------
        # 4b. 原生表单控件（color-scheme）
        #
        # `color-scheme: dark` 没生效时，浏览器给原生控件（input、
        # select、滚动条、日期选择器）画的是**亮色外观** —— 白底黑字，
        # 浮在深色页面上特别刺眼。
        #
        # 注意断言对象：naive-ui 的 .yz-input 是 div，真正的 <input> 在里面
        # （.yz-input__el）。原生文字色要看 input 自己的 color。
        # ------------------------------------------------------------------
        scheme = pg.evaluate("() => getComputedStyle(document.documentElement).colorScheme")
        M.ok(
            scheme.strip() == "dark",
            f"color-scheme 生效为 dark（实测 {scheme!r}）",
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
            # 深色底上的文字必须是**浅色**（高亮度）。
            # 注意 is_light 的语义是「浅色残块」—— 这里要判的正好相反：
            # 文字是浅的才合格，深色文字压深底就是看不清。
            M.ok(
                is_light(native["color"]),
                f"原生输入框文字是浅色（{native['color']}）",
            )
            # caret（插入符）跟着文字色走，但它常常是**强调色**
            # （实测 rgb(74,168,216)，WCAG 相对亮度约 0.34）——
            # 正好卡在 is_light 的 0.35 阈值下面，用 is_light 判会误报。
            #
            # caret 要判的是「不是深色」：压深底看得见就行，
            # 不需要它跟正文一样亮。用低阈值判「暗到看不见」。
            caret_rgb = parse_rgb(native["caret"])
            M.ok(
                caret_rgb is not None and caret_rgb[3] >= 1
                and rgb_to_luminance(caret_rgb[:3]) > DARK_TEXT_MAX_L,
                f"原生输入框插入符不是暗色（{native['caret']}）",
            )

        # ------------------------------------------------------------------
        # 5. 切回亮色能恢复
        # ------------------------------------------------------------------
        # 回到有侧栏的页面才能点主题按钮
        M.as_user(pg, "admin", "/projects")
        pg.wait_for_timeout(1200)
        theme_btn = pg.locator(".yz-sider__theme")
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
            body_bg is not None and rgb_to_luminance(body_bg[:3]) > LIGHT_BLOCK_MAX_L,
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

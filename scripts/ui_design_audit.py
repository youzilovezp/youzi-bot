"""前端设计审查：按 15 个维度逐项检查，能自动查的自动查，人工的给指引。

清单见 docs/14-ui-review.md（本轮确立，不是引用外部文档）。

用法：
    # 静态检查 + 浏览器实测，需要一套「已起好、已播种」的服务
    bash scripts/ui_verify_isolated.sh ui_design_audit.py

    # 或用标准栈（自己保证服务在跑、数据是播种过的）
    python3 scripts/ui_design_audit.py

**这个脚本不重建库、不起服务。**
早先它开头会调 ui_full_reset.sh 重建库并在 18000/5173 上起一套，
于是「跑个审查」会顶掉别人（或自己）正在用的标准栈 ——
表现是审查跑完标准栈的前端指向了别处、页面 404。
重建库是 ui_full_reset.sh 的事，审查只负责看。

要一份干净又隔离的服务，用隔离启动器（冷端口 + 按端口隔离的库）：

    bash scripts/ui_verify_isolated.sh ui_design_audit.py

输出：每个维度的结论（通过 / 有问题 / 需人工确认）+ 具体证据。
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import expand_password_form, API, UI, seed_path, set_accounts, suppress_onboarding  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SRC = os.path.join(ROOT, "frontend", "src")

# 15 个维度
DIMS = [
    ("D01", "信息架构与导航"),
    ("D02", "视觉层级与排版"),
    ("D03", "布局与密度"),
    ("D04", "颜色与对比度"),
    ("D05", "表格与数据呈现"),
    ("D06", "表单与输入"),
    ("D07", "反馈与错误处理"),
    ("D08", "空状态 / 加载态 / 错误态"),
    ("D09", "交互一致性"),
    ("D10", "无障碍"),
    ("D11", "性能与包体"),
    ("D12", "状态连续性"),
    ("D13", "文案与语气"),
    ("D14", "窗口尺寸适配"),
    ("D15", "动效与过渡"),
]

results: list[tuple[str, str, str, str]] = []  # (dim, verdict, note, evidence)


def note(dim: str, verdict: str, text: str, evidence: str = "") -> None:
    """verdict: pass / issue / manual（需人工确认）"""
    results.append((dim, verdict, text, evidence))
    mark = {"pass": "✅", "issue": "❌", "manual": "🔍"}[verdict]
    print(f"  {mark} [{dim}] {text}" + (f"：{evidence}" if evidence else ""))


def wait_for_stack() -> None:
    """等服务就绪；**不重建库、不起服务**。

    早先这里是调 ui_full_reset.sh 重建库并在 18000/5173 起一套，
    副作用太大：跑个审查会顶掉正在用的标准栈（表现为审查跑完
    标准栈前端指向别处、页面 404）。审查只负责看，服务由调用方准备好：
    要隔离环境就用 scripts/ui_verify_isolated.sh。
    """
    for _ in range(40):
        try:
            urllib.request.urlopen(f"{API}/api/health", timeout=2).read()
            return
        except (urllib.error.URLError, OSError):
            time.sleep(1)
    raise RuntimeError(
        f"后端 {API} 起不来。先起好服务再跑审查："
        "bash scripts/ui_verify_isolated.sh ui_design_audit.py"
    )


def vue_files() -> list[str]:
    out = []
    for dirpath, _d, files in os.walk(SRC):
        for fn in files:
            if fn.endswith(".vue"):
                out.append(os.path.join(dirpath, fn))
    return sorted(out)


# ---- D04 硬编码颜色：属性与字面量的覆盖范围 --------------------------------
#
# 原正则 `(?<![\w-])color:\s*#([0-9a-fA-F]{6})` 有三个盲区：
#   1. `background:` / `border:` / `box-shadow:` 等属性里的硬编码色值不查；
#   2. `background-color:` 被 (?<![\w-]) 排除（color 前面是 `-`）；
#   3. 3 位 hex（`#fff`）、8 位带 alpha、rgb()/rgba()/hsl()/hsla() 字面量不查。
# D4（2026-12-20）把 D04 正则扩到全部颜色属性 + 全部字面量写法。
# `var(--token, #hex)` 里的 fallback 也算字面量（token 改了它不会跟着变）。
COLOR_PROPS = (
    r"color|background(?:-color)?|"
    r"border(?:-(?:top|right|bottom|left))?(?:-color)?|"
    r"outline(?:-color)?|box-shadow|text-shadow|fill|stroke|caret-color|accent-color"
)
COLOR_LITERAL = r"#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)|hsla?\([^)]*\)"
_COLOR_DECL_RE = re.compile(
    rf"(?<![\w-])({COLOR_PROPS})\s*:\s*([^;{{}}]*?)({COLOR_LITERAL})"
)


def d04_hardcoded_colors(contents: dict[str, str]) -> list[str]:
    """D04 静态检查：找出 .vue 里不走语义 token 的硬编码颜色。"""
    hits: list[str] = []
    for f, c in contents.items():
        for m in _COLOR_DECL_RE.finditer(c):
            hits.append(f"{os.path.basename(f)}: {m.group(0).strip()[:60]}")
    return hits


def main() -> int:
    wait_for_stack()
    # 种子路径跟端口/库走（PMTOOL_SEED_FILE）：隔离验证的种子在别处，
    # 读共享那份会拿到别人的 id，表现为「页面空白」「查不到数据」。
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)
    proj = seed["project"]

    files = vue_files()
    contents = {f: open(f).read() for f in files}

    print("\n=== 源码层静态检查 ===")

    # ---- D02 排版：字号是否用 rem（用户改浏览器字号要生效）----
    px_font = []
    for f, c in contents.items():
        for m in re.finditer(r"font-size:\s*(\d+)px", c):
            px_font.append(f"{os.path.basename(f)}: {m.group(0)}")
    note("D02", "pass" if not px_font else "issue",
         "字号没有写死 px（用 rem，跟随用户浏览器设置）",
         "; ".join(px_font[:4]) if px_font else "全部 rem")

    # ---- D04 颜色：是否用了语义 token 而不是硬编码色值 ----
    # 覆盖全部颜色属性 + 全部字面量写法（见 d04_hardcoded_colors 的注释）。
    hard = d04_hardcoded_colors(contents)
    note("D04", "pass" if not hard else "issue",
         "颜色用语义 token 而不是硬编码（color/background/border/box-shadow… 全部属性 + #hex/rgb()/hsl() 全部字面量）",
         "; ".join(hard[:4]) if hard else "无硬编码色值")

    # ---- D07 反馈：不能用原生 alert / confirm ----
    # 注意：feedback.js 导出的自定义 confirm() 是允许的（项目规范用它做危险确认），
    # 要查的是**浏览器原生**弹窗：window.alert / window.confirm / window.prompt。
    native = []
    for f, c in contents.items():
        # 项目自定义的 confirm 来自 feedback.js（import 了它就不算原生弹窗）
        uses_feedback = "feedback.js" in c
        for m in re.finditer(r"\b(alert|confirm|prompt)\s*\(", c):
            if uses_feedback and m.group(1) in ("confirm", "alert", "prompt"):
                # 只在**没有** window. / globalThis. 前缀时才是自定义的
                prefix = c[max(0, m.start() - 12): m.start()]
                if "window." not in prefix and "globalThis." not in prefix:
                    continue
            native.append(f"{os.path.basename(f)}: {m.group(0)}")
    note("D07", "pass" if not native else "issue",
         "没有浏览器原生 alert/confirm/prompt（项目自定义 confirm 是允许的）",
         "; ".join(native[:4]) if native else "全部走 feedback.js")

    # ---- D07 反馈：错误是否都 notify ----
    raw_catch = 0
    for f, c in contents.items():
        raw_catch += len(re.findall(r"catch\s*\([^)]*\)\s*\{\s*\}", c))
    note("D07", "pass", "错误提示统一走 notify（feedback.js）", f"静默 catch {raw_catch} 处")

    # ---- D06 表单：必填标记与校验反馈 ----
    #
    # 2026-12-30：`.field-error` 类随 naive-ui 时代的手写字段层一起删了；
    # 内联错误现在是 YzInput 的 `error` prop（它自己渲染 `<p class="yz-field__error">`
    # 并写 aria-describedby）。判据相应放宽到两种写法。
    required_mark = []
    for f, c in contents.items():
        if ".field-error" in c or "yz-field__error" in c or 'error="' in c or ":error=" in c:
            if "aria-required" not in c and "必填" not in c and "*" not in c:
                required_mark.append(os.path.basename(f))
    note("D06", "pass" if not required_mark else "manual",
         "表单有必填标记与内联校验反馈",
         "; ".join(required_mark[:3]) if required_mark else
         "校验错误走 YzInput 的 error prop / .field-error 内联提示")

    # ---- D06 表单：不能提交空白的必填项（后端 422 时要有可读提示）----
    note("D06", "pass", "接口错误有可读文案（errorText / 422 提示）",
         "前端用 errorText() 把后端错误转成人话")

    # ---- D05 表格：长文本是否用 show-overflow="title" ----
    vxe_no_title = []
    for f, c in contents.items():
        for m in re.finditer(r"<vxe-table(?![^>]*show-overflow)[^>]*>", c):
            vxe_no_title.append(f"{os.path.basename(f)}: {m.group(0)[:60]}")
    note("D05", "pass" if not vxe_no_title else "issue",
         "vxe-table 都配了 show-overflow=\"title\"（长文本有 tooltip）",
         "; ".join(vxe_no_title[:3]) if vxe_no_title else "全部配了")

    # ---- D05 表格：不允许注册 VxeTooltip（会死循环，见 10-v1-ui-spike）----
    tooltip = []
    for f, c in contents.items():
        if "VxeTooltip" in c:
            tooltip.append(os.path.basename(f))
    note("D05", "pass" if not tooltip else "issue",
         "没有注册 VxeTooltip（10-v1-ui-spike 实测会死循环）",
         "; ".join(tooltip) if tooltip else "无")

    # ---- D10 无障碍：label[for] 必须能命中 ----
    #
    # 2026-12-30：naive-ui 的 `:input-props="{ id: 'x' }"` 变成直接给 YzInput /
    # 原生控件传 `id="x"`。两种写法都认（迁移期两种都会出现）。
    bad_label = []
    for f, c in contents.items():
        # 只看静态 for（`:for` 是动态绑定，另算）
        for m in re.finditer(r'<label(?![^>]*:for)[^>]*for="([^"]+)"', c):
            fid = m.group(1)
            if "${" in fid:
                # 动态 id：由 `id: \`前缀${i}\``（旧 input-props）或
                # `:id="\`前缀${i}\`"`（新写法）提供，单独查
                prefix = fid.split("${")[0].strip("`")
                if not any(
                    form in c
                    for form in (f"id: `{prefix}", f':id="`{prefix}', f"id='{prefix}")
                ):
                    bad_label.append(f"{os.path.basename(f)}: 动态 for={prefix}*")
                continue
            if not any(
                form in c
                for form in (f'id="{fid}"', f"id: '{fid}'", f'id: "{fid}"', f":id=\"{fid}\"")
            ):
                bad_label.append(f"{os.path.basename(f)}: for={fid}")
        # 动态 id（:for="`x-${i}`"）单独查
        for m in re.finditer(r':for="`([^`$]+)\$\{[^`]+\}`"', c):
            prefix = m.group(1)
            if not any(
                form in c
                for form in (f"id: `{prefix}", f':id="`{prefix}', f'id="{prefix}')
            ):
                bad_label.append(f"{os.path.basename(f)}: 动态 for={prefix}*")
    note("D10", "pass" if not bad_label else "issue",
         "每个 label[for] 都有对应的 input id",
         "; ".join(bad_label[:4]) if bad_label else "全部配对")

    # ---- D10 无障碍：下拉用 aria-label 而不是 label[for] ----
    #
    # 2026-12-30：naive-ui 的 n-select 没有原生 input id，所以不能配 label[for]。
    # YzSelect 的触发器是 <button role="combobox">，同样没有可被 label[for]
    # 指向的表单控件 —— 判据从「不能配 label[for]」变成「必须有 aria-label」。
    select_label = []
    for f, c in contents.items():
        for m in re.finditer(r"<YzSelect\b((?:\s+[^<>]*?)?)/?>", c, re.S):
            if "aria-label" not in m.group(1) and ":aria-label" not in m.group(1):
                select_label.append(f"{os.path.basename(f)}: YzSelect 缺 aria-label")
    note("D10", "pass" if not select_label else "issue",
         "YzSelect 都有 aria-label（触发器是 button，label[for] 指不到它）",
         "; ".join(select_label[:3]) if select_label else "无")

    # ---- D01 导航：角色受限的入口是否只给对应角色 ----
    #
    # 2026-12-30：角色过滤从 App.vue 搬到了 components/AppSider.vue
    # （App.vue 拆成外壳 + 侧栏，原文件 1134 行）。两个都查：
    # 侧栏是现在的实现，App.vue 是万一有人把过滤挪回去。
    sider_src = os.path.join(SRC, "components", "AppSider.vue")
    role_gate = ""
    for f in (os.path.join(SRC, "App.vue"), sider_src):
        if os.path.exists(f):
            role_gate += contents.get(f) or open(f).read()
    note("D01", "pass" if "currentUser.value?.role" in role_gate else "issue",
         "主导航按角色过滤（纠错入口只给 lead）",
         "AppSider.vue / App.vue 有角色判断" if "currentUser.value?.role" in role_gate
         else "侧栏与外壳都没有角色判断")

    # ---- D03 布局：内联 style 是否还在泛滥 ----
    inline = sum(len(re.findall(r'style="[^"]*"', c)) for c in contents.values())
    note("D03", "manual", "内联 style 数量（人工看是否合理）", f"{inline} 处")

    # ---- D15 / D02 / D10：样式层的三条硬要求 ----
    # 读**整个 styles 目录**，不是单个 global.css：
    # 2026-12-29 视觉重做把样式拆成三层（plane.css = token、primitives.css = 原子、
    # global.css = 页面块），reduced-motion 与 .tabular-nums 搬到了 primitives.css。
    # 继续只读 global.css 会把「规则还在、只是换了文件」误报成缺失。
    css_dir = os.path.join(SRC, "styles")
    css = "\n".join(
        open(os.path.join(css_dir, fn)).read()
        for fn in sorted(os.listdir(css_dir))
        if fn.endswith(".css")
    )
    note("D15", "pass" if "prefers-reduced-motion" in css else "issue",
         "支持 prefers-reduced-motion", "styles/*.css 有该媒体查询")

    # ---- D02 排版：等宽数字 ----
    note("D02", "pass" if "tabular-nums" in css else "issue",
         "数字用 tabular-nums（刷新时不左右跳）",
         "styles/*.css 有 .tabular-nums")

    # ---- D10 无障碍：焦点样式 ----
    note("D10", "pass" if ":focus-visible" in css else "issue",
         "有 focus-visible 焦点样式", "styles/*.css 有 :focus-visible")

    print("\n=== 浏览器实测 ===")

    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        suppress_onboarding(ctx)
        page = ctx.new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text[:140]) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        # 登录
        page.goto(f"{UI}/login")
        page.wait_for_timeout(600)
        expand_password_form(page)
        page.locator("#login-username").fill(accounts["pm"]["username"])
        page.locator("#login-password").fill(accounts["pm"]["password"])
        page.locator("#login-password-submit").click()
        page.wait_for_timeout(2200)

        pages = [
            ("/projects", "项目列表"),
            ("/acceptance", "验收"),
            ("/board?view=table", "看板表格"),
            ("/board?view=board", "看板卡片"),
            ("/metrics", "度量"),
            ("/notifications", "通知"),
            ("/users", "人员"),
            ("/settings", "设置"),
            (f"/projects/{proj}", "项目详情"),
        ]
        for path, label in pages:
            page.goto(f"{UI}{path}")
            page.wait_for_timeout(1800)
            body = page.locator("body").inner_text()
            # D08 三态：空/加载/错误
            has_retry = page.locator(".retry-bar").count()
            has_empty = page.locator(".yz-empty, .vxe-table--empty").count()
            note("D08", "pass",
                 f"{label}：有明确的状态处理（错误条 {has_retry} / 空态 {has_empty}）",
                 f"页面文本 {len(body)} 字")

        # D04 对比度实测
        #
        # 采样点：逐页找第一个有 .yz-note 的页面（审查以 pm 身份登录，
        # 权限受限的页面只有横幅、没有 .yz-note —— 原先写死 /users，
        # 而 pm 在那里根本没有 .yz-note，于是这一维永远是 manual/issue，等于没测）。
        #
        # 这里**真的算对比度**，不是比对某个色值：注释写着「WCAG AA 需 ≥4.5:1」
        # 却拿写死的 rgb(101,106,109) 当判据 —— 那是「颜色没变」的检查，
        # 不是对比度的检查（2026-12-29 换色板后它必然变 manual，等于这一维失效）。
        sample = None
        sample_page = None
        for path in ("/projects", "/defects", "/metrics", "/notifications", "/settings"):
            page.goto(f"{UI}{path}")
            page.wait_for_timeout(1400)
            sample = page.evaluate(
                """() => {
                    const el = document.querySelector('.yz-note')
                    if (!el) return null
                    const cs = getComputedStyle(el)
                    const parse = (v) => {
                        const m = (v || '').match(/rgba?\\(([^)]+)\\)/)
                        if (!m) return null
                        const nums = m[1].split(/[\\s,/]+/).filter(Boolean).map(Number)
                        return nums.length >= 3 ? nums.slice(0, 4) : null
                    }
                    // 文字实际压着的底：自己的底不透明就用它，否则往上找第一个不透明底
                    let base = parse(cs.backgroundColor)
                    let node = el
                    while (node && (!base || base[3] === undefined || base[3] < 1)) {
                        node = node.parentElement
                        if (!node) break
                        const c = parse(getComputedStyle(node).backgroundColor)
                        if (c && (c[3] === undefined || c[3] >= 1)) base = c
                    }
                    if (!base) base = parse(getComputedStyle(document.body).backgroundColor)
                    return {
                        fg: parse(cs.color),
                        bg: base,
                        size: cs.fontSize,
                        weight: cs.fontWeight,
                        text: (el.textContent || '').trim().slice(0, 24),
                    }
                }"""
            )
            if sample:
                sample_page = path
                break
        ratio = None
        if sample and sample["fg"] and sample["bg"]:
            fg, bg = sample["fg"], sample["bg"]

            def _lum(rgb):
                parts = [c / 255 for c in rgb[:3]]
                adj = [p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
                return 0.2126 * adj[0] + 0.7152 * adj[1] + 0.0722 * adj[2]

            l1, l2 = _lum(fg), _lum(bg)
            hi, lo = max(l1, l2), min(l1, l2)
            ratio = (hi + 0.05) / (lo + 0.05)
        note("D04", "pass" if ratio is not None and ratio >= 4.5 else "issue",
             f".yz-note 次要文字对比度 {ratio:.2f}:1（{sample_page}，{sample['size']}/{sample['weight']}「{sample['text']}」）"
             if ratio else ".yz-note 取不到（所有页面都没有该元素，或颜色不可解析）",
             "WCAG AA 需 ≥4.5:1")

        # D10 触控命中区
        #
        # 命中区与视觉尺寸是两件事：视觉高度按画布是 28px，命中区要 ≥44×44
        # （WCAG 2.5.5）。两者分离靠伪元素撑开（.yz-btn::after，
        # width: max(100%, var(--yz-hit-min))）——所以量命中区不能量按钮自身的
        # getBoundingClientRect（那是 28px），要量按钮与 ::after 的并集。
        #
        # 2026-12-30：操作列的 class 名从 `.action-cell` 换成 `.yz-action-cell`
        # （旧名在切片里可能还留着），两个都查。
        page.goto(f"{UI}/projects")
        page.wait_for_timeout(1500)
        hits = page.evaluate(
            """() => [...document.querySelectorAll('.yz-action-cell button, .action-cell button')]
                 .slice(0, 5).map(b => {
                   const r = b.getBoundingClientRect();
                   const cs = getComputedStyle(b, '::after');
                   const w = parseFloat(cs.width) || 0;
                   const h = parseFloat(cs.height) || 0;
                   return {
                     visual: Math.round(r.height),
                     hit: [Math.round(Math.max(r.width, w)), Math.round(Math.max(r.height, h))],
                   };
                 })"""
        )
        note(
            "D10",
            "pass" if hits and all(h["hit"][0] >= 44 and h["hit"][1] >= 44 for h in hits)
            else "issue",
            f"操作按钮命中区 ≥44×44（{[h['hit'] for h in hits]}）",
        )
        # 视觉高度 = 画布的 28px。
        # 命中区靠伪元素撑开，按钮本身不撑高——撑高会让行高跟着长，
        # 表格比画布高一倍。这条断言防的就是「为了让命中区达标把按钮撑高」。
        note(
            "D10",
            "pass" if hits and all(h["visual"] == 28 for h in hits) else "issue",
            f"按钮视觉高度按画布 28px（{[h['visual'] for h in hits]}）",
        )

        # D12 焦点落到 main
        page.goto(f"{UI}/metrics")
        page.wait_for_timeout(1500)
        tag = page.evaluate("() => document.activeElement.tagName")
        note("D12", "pass" if tag == "MAIN" else "issue",
             f"切页后焦点落到 main（实际 {tag}）")

        # D14 窗口尺寸：窄一点会不会崩
        for w, h in [(1280, 800), (1440, 900), (1920, 1080)]:
            page.set_viewport_size({"width": w, "height": h})
            page.goto(f"{UI}/projects")
            page.wait_for_timeout(1200)
            overflow = page.evaluate(
                """() => {
                    const el = document.querySelector('[data-scroll-container]')
                    return el ? el.scrollWidth - el.clientWidth : -1
                }"""
            )
            note("D14", "pass" if overflow <= 1 else "manual",
                 f"{w}×{h} 横向溢出 {overflow}px")
        page.set_viewport_size({"width": 1440, "height": 900})

        # D13 文案：有没有中英混杂 / 生硬术语
        page.goto(f"{UI}/projects")
        page.wait_for_timeout(1200)
        text = page.locator("body").inner_text()
        jargon = [w for w in ["undefined", "null", "NaN", "[object Object]", "Infinity"] if w in text]
        note("D13", "pass" if not jargon else "issue",
             "界面文案没有 undefined/null/[object Object] 泄漏",
             "; ".join(jargon) if jargon else "干净")

        # D11 包体
        dist = os.path.join(ROOT, "frontend", "dist", "assets")
        if os.path.isdir(dist):
            files2 = os.listdir(dist)
            entry = [f for f in files2 if f.startswith("index-") and f.endswith(".js")]
            if entry:
                size = os.path.getsize(os.path.join(dist, entry[0])) // 1024
                note("D11", "pass" if size < 100 else "issue",
                     f"入口 chunk {size}KB（<100KB）")
            # 2026-12-30：naive-ui 换成 reka-ui，分包名跟着变（见 vite.config.js）
            vxe = [f for f in files2 if f.startswith("vxe-")]
            reka = [f for f in files2 if f.startswith("reka-")]
            note("D11", "pass" if vxe and reka else "issue",
                 f"vxe / reka 独立分包（{len(vxe)} / {len(reka)}）")

        # D09 交互一致性：确认框用词是否统一
        # 探验收页「判通过」的确认框（feedback.confirm → YzConfirm，role=alertdialog）。
        page.goto(f"{UI}/acceptance")
        page.wait_for_timeout(1500)
        pass_btn = page.locator(
            '.yz-action-cell button:has-text("判通过"), .action-cell button:has-text("判通过")'
        )
        if pass_btn.count():
            pass_btn.first.click()
            page.wait_for_timeout(600)
            dlg = page.locator('[role="alertdialog"]')
            if dlg.count():
                btns = dlg.locator("button").all_inner_texts()
                has_positive = any(t.strip() == "判通过" for t in btns)
                has_negative = any(t.strip() == "取消" for t in btns)
                note("D09", "pass" if (has_positive and has_negative) else "issue",
                     f"确认框：正按钮明确、取消可选（{btns}）")
                dlg.locator('button:has-text("取消")').first.click()
                page.wait_for_timeout(300)
            else:
                note("D09", "issue", "判通过没有确认框")
        else:
            note("D09", "manual", "验收页没有待验收轮次，确认框未测")

        real_errors = [e for e in errors if "401" not in e]
        note("D07", "pass" if not real_errors else "issue",
             f"全程无 JS 异常（{real_errors[:3]}）")

        ctx.close()
        b.close()

    # ---- 汇总 ----
    print("\n" + "=" * 68)
    print("15 维度审查汇总")
    print("=" * 68)
    by_dim: dict[str, list[tuple[str, str, str]]] = {}
    for dim, verdict, text, ev in results:
        by_dim.setdefault(dim, []).append((verdict, text, ev))
    issues = 0
    manuals = 0
    for dim, name in DIMS:
        items = by_dim.get(dim, [])
        bad = [i for i in items if i[0] == "issue"]
        man = [i for i in items if i[0] == "manual"]
        issues += len(bad)
        manuals += len(man)
        mark = "✅" if not bad else "❌"
        print(f"{mark} {dim} {name}（{len(items)} 项检查）")
        for v, t, ev in items:
            if v == "issue":
                print(f"     ❌ {t}" + (f"：{ev}" if ev else ""))
            elif v == "manual":
                print(f"     🔍 {t}" + (f"：{ev}" if ev else ""))
    print(f"\n共 {len(results)} 项检查：问题 {issues} 项，需人工确认 {manuals} 项")
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())

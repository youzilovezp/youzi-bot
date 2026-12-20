#!/usr/bin/env python3
"""看板卡片回归：Plane 画布签名件搬进前端后的真实浏览器验证。

覆盖：
  - 卡片结构（标识行 / 标题 / meta 行）
  - 画布的排版数值（字号、字重、行高、圆角、内边距、边距）
  - 状态与严重度只由小圆点承载，不铺面
  - 键盘可达（tabindex / 焦点态可见）
  - 点卡片打开详情、点动作区不打开
  - 拖拽改状态仍然可用
"""

import os
import re
import sys

from playwright.sync_api import sync_playwright

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")
API = os.environ.get("PMTOOL_API", "http://127.0.0.1:5800")

FAILS = []
PASSES = 0


def ok(cond, msg):
    global PASSES
    if cond:
        PASSES += 1
        print(f"  ✅ {msg}")
    else:
        FAILS.append(msg)
        print(f"  ❌ {msg}")


def px(v):
    """取 px 数值：接受 '8px' 或 8.0 两种形式。"""
    if isinstance(v, str):
        v = v.removesuffix("px")
    return round(float(v), 1)


def main():
    global PASSES
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        # 登录
        page.goto(f"{UI}/login", wait_until="networkidle")
        # 登录页默认走飞书，账号密码折叠在备用入口后面（v-show）：
        # 输入框存在但不可见，要先展开才能填。
        if not page.locator("#login-username").is_visible():
            page.locator(".login-alt-toggle").click()
            page.wait_for_timeout(500)
        page.fill('input[placeholder*="账号"]', "admin")
        page.fill('input[type="password"]', "admin")
        # 精确点账号密码那个提交按钮：页面上还有「用飞书登录」也是 primary，
        # 用文本匹配会命中两个（strict mode violation）。
        page.click("#login-password-submit")
        page.wait_for_url(re.compile(r"/(projects|followups)"), timeout=15000)

        # 看板视图
        page.goto(f"{UI}/follow-ups?view=board", wait_until="networkidle")
        page.wait_for_selector(".card", timeout=15000)

        cards = page.locator(".card")
        n = cards.count()
        ok(n >= 1, f"看板有卡片（{n}）")

        # 卡片结构：标识行 / 标题 / meta
        ok(cards.first.locator(".wi-glyph").count() == 1, "卡片有标识图标块")
        ok(cards.first.locator(".card-title").count() == 1, "卡片有标题")
        ok(cards.first.locator(".wi-meta").count() == 1, "卡片有 meta 行")
        ok(cards.first.locator(".wi-id").count() == 1, "卡片有编号")

        # 标识图标块 22×22，圆角 4
        box = cards.first.locator(".wi-glyph").bounding_box()
        ok(px(box["width"]) == 22.0, f"图标块宽 22（实测 {px(box['width'])}）")
        ok(px(box["height"]) == 22.0, f"图标块高 22（实测 {px(box['height'])}）")

        # 卡片：白底、1px 发丝线、圆角 8、内边距 12
        style = cards.first.evaluate(
            "el => { const s = getComputedStyle(el); return {"
            "bg: s.backgroundColor, border: s.borderTopWidth + ' ' + s.borderTopStyle, "
            "radius: s.borderTopLeftRadius, pad: s.paddingTop } }"
        )
        ok(style["bg"] == "rgb(255, 255, 255)", f"卡片白底（{style['bg']}）")
        ok(style["border"].startswith("1px"), f"卡片 1px 边（{style['border']}）")
        ok(px(style["radius"]) == 8.0, f"卡片圆角 8（实测 {px(style['radius'])}）")
        ok(px(style["pad"]) == 12.0, f"卡片内边距 12（实测 {px(style['pad'])}）")

        # 标题 14/22 500
        title_style = cards.first.locator(".card-title").evaluate(
            "el => { const s = getComputedStyle(el); return {"
            "size: s.fontSize, weight: s.fontWeight, lh: s.lineHeight } }"
        )
        ok(title_style["size"] == "14px", f"标题 14px（{title_style['size']}）")
        ok(title_style["weight"] == "500", f"标题 500（{title_style['weight']}）")
        ok(title_style["lh"] == "22px", f"标题行高 22（{title_style['lh']}）")

        # 编号 12px 500 灰
        id_style = cards.first.locator(".wi-id").evaluate(
            "el => { const s = getComputedStyle(el); return {"
            "size: s.fontSize, weight: s.fontWeight, color: s.color } }"
        )
        ok(id_style["size"] == "12px", f"编号 12px（{id_style['size']}）")
        ok(id_style["weight"] == "500", f"编号 500（{id_style['weight']}）")
        ok(id_style["color"] == "rgb(101, 106, 109)", f"编号灰色 #656a6d（{id_style['color']}）")

        # meta 文字 13px
        meta_style = cards.first.locator(".wi-chip").first.evaluate(
            "el => { const s = getComputedStyle(el); return {size: s.fontSize, lh: s.lineHeight} }"
        )
        ok(meta_style["size"] == "13px", f"meta 13px（{meta_style['size']}）")
        ok(meta_style["lh"] == "20px", f"meta 行高 20（{meta_style['lh']}）")

        # 标题与标识行的间距 12，meta 与标题的间距 12
        gap_head = cards.first.evaluate(
            "el => { const t = el.querySelector('.card-title'); "
            "return parseFloat(getComputedStyle(t).marginTop) }"
        )
        ok(px(gap_head) == 12.0, f"标题上间距 12（实测 {px(gap_head)}）")
        gap_meta = cards.first.evaluate(
            "el => { const m = el.querySelector('.wi-meta'); "
            "return parseFloat(getComputedStyle(m).marginTop) }"
        )
        ok(px(gap_meta) == 12.0, f"meta 上间距 12（实测 {px(gap_meta)}）")

        # 状态只用小圆点/虚线圈承载，不铺面：meta 里不能有大面积底色
        painted = cards.first.evaluate(
            "el => Array.from(el.querySelectorAll('.wi-chip')).filter(c => { "
            "const bg = getComputedStyle(c).backgroundColor; "
            "return bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent' }).length"
        )
        ok(painted == 0, f"meta 元素没有铺面底色（实测 {painted} 个有底色）")

        # 优先级：三根条 + P 级文字（严重度点已合并进来，见 WorkItemCard 的注释）。
        # 原来这里有两个 chip（三根条=优先级、圆点=严重度），两个都写着同一个 P 级；
        # 实际两者必然相等（打回表单只采集 severity，后端取 priority or severity）。
        meta_text = cards.first.locator(".wi-meta").inner_text()
        ok(
            re.search(r"\bP[0-3]\b", meta_text) is not None,
            f"优先级级数在 meta 里可见（实测 {meta_text!r}）",
        )
        ok(
            cards.first.locator(".wi-meta .pm-dot").count() == 0,
            "meta 里没有重复的严重度圆点",
        )

        # 状态虚线圈
        ok(
            cards.first.locator('.wi-chip svg circle[stroke-dasharray]').count() >= 1,
            "状态是虚线圈（画布 column-header 的画法）",
        )

        # 同一屏里卡片高度一致：meta 换行点统一。
        # 之前头像用 margin-left:auto 粘在行尾，日期长一点挤不上第一行时
        # 头像留在第一行、日期掉到第二行 —— 同一屏出现 158 与 188 两种高度。
        # 现在头像紧跟状态、日期用紧凑格式，四项一行放得下。
        heights = page.evaluate(
            "() => [...new Set([...document.querySelectorAll('.wi-card')]"
            ".map(c => Math.round(c.getBoundingClientRect().height)))]"
        )
        ok(len(heights) == 1, f"卡片高度一致（实测 {heights}）")

        # 终态说明不许换行：动作区只剩约 150px（「撤销」占一块），
        # 终态说明一换行就把卡片撑高，同一屏出现两种高度（实测 158 / 177）。
        # 文案因此必须短 —— 见 followUpState.js 的 terminalNote。
        terminal_note = page.evaluate(
            """() => {
              const n = document.querySelector('.action-terminal')
              if (!n) return null
              const r = n.getBoundingClientRect()
              const lh = parseFloat(getComputedStyle(n).lineHeight) || 20
              return { w: Math.round(r.width), h: Math.round(r.height), lh: Math.round(lh) }
            }"""
        )
        if terminal_note:
            ok(
                terminal_note["h"] <= terminal_note["lh"] + 2,
                f"终态说明一行放得下（不撑高卡片，实测 {terminal_note}）",
            )

        # 头像：22px 圆 + 2px 描边（画布里量到的填色直径是 22，外框 26）
        face = cards.first.locator(".wi-face")
        if face.count():
            fb = face.bounding_box()
            fcss = face.evaluate(
                "el => { const s = getComputedStyle(el); return {border: s.borderTopWidth} }"
            )
            fill = px(fb["width"]) - 2 * px(fcss["border"])
            ok(fill == 22.0, f"头像填色直径 22（实测 {fill}）")
            radius = face.evaluate("el => getComputedStyle(el).borderRadius")
            ok("50%" in radius or radius == "11px", f"头像圆形（{radius}）")

        # 头像不铺身份色：底色统一，所有人的头像底色一样，区分靠首字。
        # 之前是「名字散列 → 6 个淡色」，22px 圆点上那 6 色几乎分不开
        # （青↔蓝 0.41、橙↔米 0.43），5 个人以上必然重复；
        # 底色还会误导——暗示「颜色 = 身份」，实际它不承载这个信息。
        face_style = page.evaluate(
            """() => {
              const faces = [...document.querySelectorAll('.wi-face')];
              const cs = getComputedStyle(document.documentElement);
              const token = (n) => cs.getPropertyValue(n).replace(/\\s+/g, ' ').trim();
              return {
                count: faces.length,
                bgs: [...new Set(faces.map(f => getComputedStyle(f).backgroundColor))],
                layer: token('--pm-layer'),
                colors: [...new Set(faces.map(f => getComputedStyle(f).color))],
                inkSoft: token('--pm-ink-soft'),
                initials: faces.map(f => f.textContent.trim()),
                // 描边颜色
                borders: [...new Set(faces.map(f => getComputedStyle(f).borderTopColor))],
                lineStrong: token('--pm-line-strong'),
                titles: faces.map(f => f.getAttribute('title')),
              };
            }"""
        )
        if face_style["count"]:
            ok(len(face_style["bgs"]) == 1,
               f"头像底色统一不承载身份（实测 {len(face_style['bgs'])} 种：{face_style['bgs']}）")
            ok(len(face_style["colors"]) == 1,
               f"头像首字色统一（实测 {face_style['colors']}）")
            ok(len(face_style["borders"]) == 1,
               f"头像描边色统一（实测 {face_style['borders']}）")
            # 首字必须真的可见：不能是空、不能是占位符
            ok(
                all(ch and ch != "?" for ch in face_style["initials"]),
                f"头像首字可见（{face_style['initials']}）",
            )
            # title 给出完整名字（首字只有 1 个字，悬停应见全名）
            ok(
                all(t and t.strip() for t in face_style["titles"]),
                f"头像有完整名字的 title（{face_style['titles']}）",
            )

        # 来源标识色走 plane.css 的 --pm-src-* token，JS 里不抄一份。
        # 这里核对：卡片上的来源块用的是类名，且类名对应 CSS 里的 token。
        src_check = page.evaluate(
            """() => {
              const g = document.querySelector('.wi-glyph');
              if (!g) return null;
              const cs = getComputedStyle(document.documentElement);
              // token 是 hex，计算样式是 rgb() —— 统一转成 rgb 再比。
              const toRgb = (v) => {
                const d = document.createElement('div');
                d.style.color = v; document.body.appendChild(d);
                const c = getComputedStyle(d).color; d.remove(); return c;
              };
              const token = (n) => toRgb(cs.getPropertyValue(n).replace(/\\s+/g, ' ').trim());
              const s = getComputedStyle(g);
              return {
                cls: g.className,
                bg: s.backgroundColor,
                fg: s.color,
                bgs: {
                  reject: token('--pm-src-reject-bg'), daily: token('--pm-src-daily-bg'),
                  live: token('--pm-src-live-bg'), client: token('--pm-src-client-bg'),
                },
                fgs: {
                  reject: token('--pm-src-reject-fg'), daily: token('--pm-src-daily-fg'),
                  live: token('--pm-src-live-fg'), client: token('--pm-src-client-fg'),
                },
              };
            }"""
        )
        if src_check:
            ok(
                "pm-src--" in src_check["cls"],
                f"来源标识用 pm-src--* 类（{src_check['cls']}）",
            )
            key = next(
                (k for k in ("reject", "daily", "live", "client")
                 if f"pm-src--{k}" in src_check["cls"]),
                None,
            )
            if key:
                ok(
                    src_check["bg"] == src_check["bgs"][key],
                    f"来源底色走 --pm-src-{key}-bg（{src_check['bg']}）",
                )
                ok(
                    src_check["fg"] == src_check["fgs"][key],
                    f"来源图标色走 --pm-src-{key}-fg（{src_check['fg']}）",
                )

        # 列头：状态点 + 名字 + 计数
        ok(page.locator(".col h3 .col-state").count() == 4, "四个列头都有状态点")
        col_style = page.locator(".col h3").first.evaluate(
            "el => { const s = getComputedStyle(el); return {size: s.fontSize, weight: s.fontWeight} }"
        )
        ok(col_style["size"] == "13px", f"列头 13px（{col_style['size']}）")
        ok(col_style["weight"] == "500", f"列头 500（{col_style['weight']}）")

        # 状态色必须与 token 一致：列头状态点与卡片 meta 状态点读同一组值。
        # 之前 JS 里另抄了一份色值，改 CSS 不会改 JS，这里锁住两边一致。
        #
        # 一次 evaluate 算完：浏览器那边不能把函数传回 Python 侧调用。
        state_colors = page.evaluate(
            """() => {
              const cs = getComputedStyle(document.documentElement);
              const names = ['--pm-state-idle', '--pm-state-active',
                             '--pm-state-pending', '--pm-state-done',
                             '--pm-state-danger'];
              const toRgb = (hex) => {
                const d = document.createElement('div');
                d.style.color = hex; document.body.appendChild(d);
                const c = getComputedStyle(d).color; d.remove(); return c;
              };
              const out = {};
              for (const n of names) out[n] = toRgb(cs.getPropertyValue(n).trim());
              out['__cols__'] = [...document.querySelectorAll('.col h3 .col-state')]
                .map(el => getComputedStyle(el).color);
              const dot = document.querySelector('.wi-meta .pm-dot');
              out['__meta__'] = dot ? getComputedStyle(dot).backgroundColor : null;
              const sev = document.querySelector('.wi-meta .pm-dot');
              out['__sev__'] = sev ? sev.className : null;
              return out;
            }"""
        )
        state_key = {"待处理": "idle", "处理中": "active",
                     "待确认": "pending", "已关闭": "done"}
        cols = state_colors.pop("__cols__")
        meta_color = state_colors.pop("__meta__")
        sev_class = state_colors.pop("__sev__") or ""
        for idx, status in enumerate(["待处理", "处理中", "待确认", "已关闭"]):
            want = state_colors[f"--pm-state-{state_key[status]}"]
            got = cols[idx] if idx < len(cols) else "(缺)"
            ok(got == want, f"列头「{status}」状态点用 token 色（{got}）")

        # D1：状态色与强调色/错误色分层。
        # 画布规则「One accent #006b9e, only on the primary action and the
        # selected item」—— 之前 --pm-state-active 就是 #006b9e（= --pm-accent），
        # 同一屏里主按钮、侧栏选中、当前 Tab、状态点全是一个蓝，看到蓝点
        # 分不清是「状态」「严重度」还是「可点」。--pm-state-danger 又与
        # --pm-danger 同值（错误红 vs P0 红，用户无法区分）。
        layer = page.evaluate(
            """() => {
              const cs = getComputedStyle(document.documentElement);
              const hex = (n) => cs.getPropertyValue(n).trim().toLowerCase();
              return {
                accent: hex('--pm-accent'),
                stateActive: hex('--pm-state-active'),
                danger: hex('--pm-danger'),
                stateDanger: hex('--pm-state-danger'),
              };
            }"""
        )
        ok(layer["stateActive"] != layer["accent"],
           f"状态色 active 与强调色不同色相（{layer['stateActive']} ≠ {layer['accent']}）")
        ok(layer["stateDanger"] != layer["danger"],
           f"状态色 danger 与错误色拆成两个语义（{layer['stateDanger']} ≠ {layer['danger']}）")

        # 卡片 meta 里的圆点是**严重度**（状态走虚线圈，不是圆点）：
        # 严重度点必须落在自己的 token 上，不能蹭状态色。
        sev_key = {"P0": "danger", "P1": "pending", "P2": "active", "P3": "idle"}
        sev_name = (sev_class.split() or [""])[-1].replace("pm-dot--", "")
        if sev_name in sev_key:
            want = state_colors[f"--pm-state-{sev_key[sev_name]}"]
            ok(
                meta_color == want,
                f"卡片严重度点 {sev_name} 用严重度 token（{meta_color}）",
            )

        # 状态图例：画布 column-header 件的 .states 形态（色点 + 状态名）。
        # 画布规则「颜色只由点承载」，点就得有名字可查，否则色觉障碍用户
        # 分不清「待处理」和「已关闭」。这里锁住：四项、名字与列头一致、
        # **形状与列头一致**（虚线圈，不是实心圆点）、颜色与列头状态点同色。
        legend = page.evaluate(
            """() => {
              const lg = document.querySelector('.state-legend');
              if (!lg) return null;
              const ringOf = (el) => {
                if (!el) return null;
                const r = el.getBoundingClientRect();
                const s = getComputedStyle(el);
                return {
                  w: Math.round(r.width),
                  h: Math.round(r.height),
                  borderStyle: s.borderTopStyle,
                  borderWidth: s.borderTopWidth,
                };
              };
              const items = [...lg.querySelectorAll('.legend-item')].map(el => {
                const host = el.querySelector('.col-state');
                const ring = host ? host.querySelector('i') : null;
                const cs = getComputedStyle(el);
                return {
                  text: el.textContent.replace(/\\s+/g, ' ').trim(),
                  hasColState: !!host,
                  color: host ? getComputedStyle(host).color : null,
                  ring: ringOf(ring),
                  font: cs.font,
                };
              });
              const label = lg.querySelector('.legend-label');
              return {
                items,
                headerRing: ringOf(document.querySelector('.col h3 .col-state i')),
                label: label ? label.textContent.trim() : null,
                labelColor: label ? getComputedStyle(label).color : null,
                legendGap: getComputedStyle(lg).gap,
              };
            }"""
        )
        ok(legend is not None, "看板有状态图例")
        if legend:
            ok(len(legend["items"]) == 4, f"图例四项（实测 {len(legend['items'])}）")
            # 图例的圈必须与对应列头状态点同色、同形：图例是状态的对照表，
            # 形状不同（原来图例是实心圆、列头是虚线圈）用户会把同一件事
            # 当成两类标记，列头那个圈就成了无图例可查的图形。
            for idx, status in enumerate(["待处理", "处理中", "待确认", "已关闭"]):
                item = legend["items"][idx] if idx < len(legend["items"]) else None
                if not item:
                    ok(False, f"图例缺「{status}」")
                    continue
                ok(item["text"] == status, f"图例第 {idx + 1} 项是「{status}」（{item['text']}）")
                ok(
                    item["hasColState"] and item["ring"] is not None,
                    f"图例「{status}」用与列头同形状的虚线圈（不是实心点）",
                )
                ok(
                    item["ring"]
                    and legend["headerRing"]
                    and item["ring"]["borderStyle"] == legend["headerRing"]["borderStyle"] == "dashed",
                    f"图例「{status}」圆环是虚线（{item['ring']}）",
                )
                ok(
                    item["ring"]
                    and legend["headerRing"]
                    and item["ring"]["w"] == legend["headerRing"]["w"]
                    and item["ring"]["h"] == legend["headerRing"]["h"],
                    f"图例「{status}」圆环尺寸与列头一致（{item['ring']} vs {legend['headerRing']}）",
                )
                want = state_colors[f"--pm-state-{state_key[status]}"]
                ok(item["color"] == want,
                   f"图例「{status}」色与列头状态点同色（{item['color']}）")
            # 文字样式照画布：450 12px/14px
            if legend["items"]:
                f0 = legend["items"][0]["font"]
                ok(f0.startswith("450 12px"), f"图例文字 450 12px（{f0}）")
            ok(legend["legendGap"] == "14px", f"图例项间距 14px（{legend['legendGap']}）")

        # 列是「井」：f3f3f4
        col_bg = page.locator(".col").first.evaluate("el => getComputedStyle(el).backgroundColor")
        ok(col_bg == "rgb(243, 243, 244)", f"列底色 #f3f3f4（{col_bg}）")

        # 卡片间距 8
        gap = page.locator(".list").first.evaluate("el => getComputedStyle(el).gap")
        ok(gap == "8px", f"卡片间距 8（{gap}）")

        # 键盘可达：卡片可聚焦
        first_id = cards.first.get_attribute("data-fid")
        page.locator(f".card[data-fid='{first_id}']").focus()
        focused = page.evaluate("document.activeElement?.className || ''")
        ok("wi-card" in focused, f"卡片可聚焦（activeElement={focused[:40]}）")

        # 点标题打开详情；点动作区不打开
        page.locator(".card .card-title").first.click()
        page.wait_for_selector(".fu-modal", timeout=8000)
        ok(True, "点卡片标题打开工单详情弹窗")
        # 弹窗里有来源/优先级字段
        ok(page.locator(".fu-modal").get_by_text("来源").count() >= 1, "弹窗有来源字段")
        ok(page.locator(".fu-modal").get_by_text("优先级").count() >= 1, "弹窗有优先级字段")
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)

        # 点动作区不打开详情
        page.locator(".card").first.locator('button:has-text("改状态")').click()
        page.wait_for_timeout(600)
        ok(page.locator(".fu-modal").count() == 0, "点「改状态」不打开详情弹窗")
        ok(page.locator(".n-dropdown-option").count() >= 1, "「改状态」菜单有合法目标")
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)

        # 拖拽改状态仍然可用
        src = page.locator('[data-col="待处理"] .card')
        dst = page.locator('[data-col="处理中"]')
        if src.count() and dst.count():
            a = src.first.bounding_box()
            b = dst.bounding_box()
            page.mouse.move(a["x"] + a["width"] / 2, a["y"] + 12)
            page.mouse.down()
            page.mouse.move(b["x"] + b["width"] / 2, b["y"] + 60, steps=22)
            page.mouse.up()
            page.wait_for_timeout(1200)
            moved = page.locator('[data-col="处理中"] .card').count()
            ok(moved >= 1, f"拖拽后工单进了「处理中」列（{moved} 张）")

            # 拖完不能出现同一张卡两份。
            #
            # 这条锁的是真修过的 bug：SortableJS 直接搬 DOM 节点，Vue 的 vdom
            # 不知道它被搬了 —— 乐观更新把那张卡挪到新列后，Vue 在新列画一张
            # 新的，而 SortableJS 搬过去的旧节点还留在原列。
            # 实测同一 fid 两个 DOM 节点，列计数也多一个（15/16 而不是 14/15）。
            dup = page.evaluate(
                """() => {
                  const seen = {};
                  const dups = [];
                  document.querySelectorAll('.card').forEach(c => {
                    const f = c.dataset.fid;
                    if (!f) return;
                    if (seen[f]) dups.push(f);
                    seen[f] = true;
                  });
                  return dups;
                }"""
            )
            ok(len(dup) == 0, f"拖完没有重复卡片（实测重复 {dup}）")

            # 列计数要跟卡片实际数一致（之前乐观块被跳过时 15/16 对不上）
            counts = page.evaluate(
                """() => {
                  const out = {};
                  document.querySelectorAll('.col').forEach(c => {
                    const head = c.querySelector('.count');
                    const shown = head ? parseInt(head.textContent, 10) : null;
                    const actual = c.querySelectorAll('.card').length;
                    out[c.dataset.col] = {shown, actual};
                  });
                  return out;
                }"""
            )
            mismatch = {k: v for k, v in counts.items() if v["shown"] != v["actual"]}
            ok(
                len(mismatch) == 0,
                f"列头计数与实际卡片数一致（实测 {mismatch}）",
            )

        # 拖拽中按 Esc：必须取消并回滚，不向服务端发命令
        #
        # 这条锁的是真修过的 bug：原生 HTML5 拖拽进行时浏览器**不派发 keydown**，
        # 所以原先靠 keydown 判取消的实现永远收不到「已取消」，拖拽照常落库。
        # 现在改看 dragend 的 dropEffect（取消='none'、正常松手='move'）。
        #
        # 断言两件事：服务端状态没变、DOM 回到拖前布局（不多不少一张卡）。
        src2 = page.locator('.col[data-col="处理中"] .card')
        dst2 = page.locator('.col[data-col="待确认"]')
        if src2.count() and dst2.count():
            snap = """() => { const m = {}; document.querySelectorAll('.col').forEach(c => {
                m[c.dataset.col] = [...c.querySelectorAll('.card')].map(k => k.dataset.fid.slice(0, 8));
            }); return m; }"""
            srv = """async () => { const r = await fetch('/api/follow-ups', {credentials: 'include'});
                const j = await r.json(); return j.map(x => x.id.slice(0, 8) + ':' + x.status).sort(); }"""
            dom_before = page.evaluate(snap)
            srv_before = page.evaluate(srv)
            a = src2.first.bounding_box()
            b = dst2.bounding_box()
            page.mouse.move(a["x"] + a["width"] / 2, a["y"] + 20)
            page.mouse.down()
            for i in range(1, 25):
                page.mouse.move(
                    a["x"] + a["width"] / 2
                    + (b["x"] + b["width"] / 2 - a["x"] - a["width"] / 2) * i / 24,
                    a["y"] + 20,
                )
                page.wait_for_timeout(20)
            page.wait_for_timeout(300)
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
            page.mouse.up()
            page.wait_for_timeout(2500)
            srv_after = page.evaluate(srv)
            dom_after = page.evaluate(snap)
            ok(
                srv_before == srv_after,
                f"Esc 取消后服务端状态未变（{srv_before} → {srv_after}）",
            )
            ok(
                dom_before == dom_after,
                f"Esc 取消后 DOM 回到拖前布局（{dom_before} → {dom_after}）",
            )

        # ---- 「减少动态效果」：拖拽落位不该有补间 ----
        #
        # 这条锁的是真缺口：CSS 的 @media (prefers-reduced-motion: reduce)
        # 只压 CSS 动画与过渡，压不住 JS 驱动的动画 —— 看板拖拽用的
        # FLIP 补间（Web Animations API 的 el.animate()）与 SortableJS 的
        # 让位补间都不在 CSS 那条媒体查询的管辖范围内。
        # 结果是：开了「减少动态效果」的用户拖拽时照样看到卡片滑过去，
        # 而 CSS 里那条规则给了「已经处理好了」的错觉。
        #
        # 做法：新开一个 page，用 Playwright 的 emulate_media 模拟这个偏好，
        # 拖一张卡，采样卡片上有没有正在跑的 Web Animation。
        #
        # 两条一起断言（reduced 与默认各一条），是为了防止这条断言写成永真：
        # 只测 reduced 那侧，读者无法判断「没动画」是实现对还是根本没动画。
        def flip_animations(reduced):
            """拖一张卡，返回落位期间卡片上的 Web Animation 数量。

            拖拽用的是原生 HTML5 DnD：极少数情况下 drop 没被目标列接住，
            卡片留在原列（`to === from`，applyCommand 直接 return）——
            那次压根没有「落位」可言，谈不上补间，不是产品缺陷。
            所以拖完先确认卡片真的到了目标列；没到就重拖一次，
            只有「确实移了」那一趟的采样才作数。
            """
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            if reduced:
                pg.emulate_media(reduced_motion="reduce")
            else:
                pg.emulate_media(reduced_motion="no-preference")
            pg.goto(f"{UI}/login", wait_until="networkidle")
            # 登录页默认走飞书，账号密码折叠在备用入口后面（v-show）：
            # 输入框存在但不可见，要先展开才能填。
            if not pg.locator("#login-username").is_visible():
                pg.locator(".login-alt-toggle").click()
                pg.wait_for_timeout(500)
            pg.fill('input[placeholder*="账号"]', "admin")
            pg.fill('input[type="password"]', "admin")
            pg.click("#login-password-submit")
            pg.wait_for_url(lambda u: "/login" not in u, timeout=15000)
            pg.goto(f"{UI}/follow-ups?view=board", wait_until="networkidle")
            pg.wait_for_selector(".board .card", timeout=15000)

            # 状态机的合法下一状态（与 followUpState.js 的 TRANSITIONS 一致）
            NEXT = {"待处理": "处理中", "处理中": "待确认", "待确认": "已关闭"}

            def drag_once():
                # 源列和目标列必须**不同**，否则是同列排序，不触发跨列补间。
                #
                # 也不能固定取「第一列 → 第二列」：前面的断言可能已经把第一列
                # 搬空了（实测「待处理」列拖完是空的），那样取到的第一张卡
                # 反而在第二列，于是「源列 = 第二列 = 目标列」，永远测不到补间。
                # 所以按实际卡片数挑：源列取第一张卡所在的列，目标列取另一个有列位的。
                #
                # 目标列还必须是**状态机允许的下一状态**那一列：转移表是
                # 待处理→处理中、处理中→待确认、待确认→已关闭/处理中。
                # 拖到不允许的列会被 applyCommand 直接挡掉（卡片压根没动），
                # 自然也没有补间 —— 那就白测了。实测「处理中 → 待处理」
                # 就是这样：拿不到任何补间。
                cols3 = pg.locator(".board .col")
                col_info = pg.evaluate(
                    """()=>Array.from(document.querySelectorAll('.board .col')).map((c,i)=>({
                        i, col:c.dataset.col||'', cards:c.querySelectorAll('.card').length,
                        r:c.getBoundingClientRect().toJSON()}))"""
                )
                src_col = next((c for c in col_info if c["cards"] > 0), None)
                assert src_col, f"看板上没有任何卡片：{col_info}"
                want = NEXT.get(src_col["col"])
                dst_col = next(
                    (c for c in col_info if c["col"] == want and c["r"]["width"] > 0),
                    None,
                )
                assert dst_col, f"看板没有「{want}」列（源在「{src_col['col']}」）：{col_info}"
                src3 = pg.locator(
                    f".board .col[data-col='{src_col['col']}'] .card"
                ).first
                dst3 = cols3.nth(dst_col["i"])
                fid3 = src3.get_attribute("data-fid")
                a3 = src3.bounding_box()
                b3 = dst3.bounding_box()
                pg.mouse.move(a3["x"] + a3["width"] / 2, a3["y"] + 20)
                pg.mouse.down()
                for i in range(1, 25):
                    pg.mouse.move(
                        a3["x"] + a3["width"] / 2
                        + (b3["x"] + b3["width"] / 2 - a3["x"] - a3["width"] / 2) * i / 24,
                        a3["y"] + 20,
                    )
                    pg.wait_for_timeout(20)
                # 采样器**在松手之前**就装进页面。
                #
                # 为什么不能松手后再用 pg.evaluate 轮询：补间只有 150ms
                # （FLIP 的 DURATION_MS），而每次 evaluate 往返有十几毫秒开销，
                # 头两次采样就把它错过了 —— 实测松手后轮询拿到的是 0，
                # 而装在页面里采样能稳定拿到 4（持续约 18 个 8ms 采样点）。
                #
                # 只数 Web Animations API 建的补间（el.animate 产生的
                # Animation），要排掉 CSSTransition —— 它是 Animation 的子类，
                # instanceof 挡不住。鼠标划过卡片会触发四条 border-color 过渡，
                # 数进来的话这条断言就变成「有没有 hover 到卡片」，测不到 FLIP。
                pg.evaluate(
                    """(fid)=>{
                      window.__anims = [];
                      const timer = setInterval(() => {
                        const el = document.querySelector(`.card[data-fid='${fid}']`);
                        window.__anims.push(el
                          ? el.getAnimations().filter(
                              a => a.constructor.name === 'Animation').length
                          : -1);
                      }, 8);
                      setTimeout(() => clearInterval(timer), 1500);
                    }""",
                    fid3,
                )
                pg.mouse.up()
                pg.wait_for_timeout(1500)
                seq = pg.evaluate("window.__anims")
                peak = max(seq) if seq else 0
                landed = pg.evaluate(
                    """(fid)=>{
                      const el = document.querySelector(`.card[data-fid='${fid}']`);
                      return el ? (el.closest('.col')?.dataset?.col || '') : '';
                    }""",
                    fid3,
                )
                return peak, want, landed

            peak, want, landed = drag_once()
            if landed != want:
                # 没落地：重拖一次（复用同一页，状态没变）
                peak, want, landed = drag_once()
            pg.close()
            if landed != want:
                raise AssertionError(
                    f"拖拽后卡片没落到目标列（期望 {want}，实际 {landed or '不在 DOM'}）"
                )
            return peak

        anim_default = flip_animations(False)
        ok(
            anim_default > 0,
            f"默认偏好下拖拽落位有补间（实测 {anim_default} 个动画）",
        )
        anim_reduced = flip_animations(True)
        ok(
            anim_reduced == 0,
            f"「减少动态效果」下拖拽落位无补间（实测 {anim_reduced} 个动画）",
        )

        real_errors = [e for e in errors if "401" not in e and "Failed to load resource" not in e]
        ok(not real_errors, f"没有 console 错误（{real_errors[:2]}）")

        page.screenshot(path="/tmp/shot_board_plane.png", full_page=False)
        browser.close()

    print()
    print(f"通过 {PASSES} 项，失败 {len(FAILS)} 项")
    if FAILS:
        for f in FAILS:
            print(f"  ❌ {f}")
        sys.exit(1)
    print("✅ 看板卡片（Plane 画布签名件）回归通过")


if __name__ == "__main__":
    main()

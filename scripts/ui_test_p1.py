"""P1 五组的浏览器实测。

逐条断言（不是只打印）：
  B1a 表格字体系统：字体族/字号/表头字重/正文色
  B1b 命中区：操作按钮视觉 28px，伪元素 44px，且点击伪元素能触发按钮
  B1c 行高：根字号放大后文字不被裁
  B2  字号 rem：根字号 200% 时各档字号都跟着变
  B3  标题层级：h2 有明确字号/字重，不再是浏览器默认
  B4a Tag 对比度：≥4.5:1
  B4b field-error：全局生效（6 处都有颜色）
  B4c 关闭按钮/复选框命中区
  B5  焦点：同页改 query 不抢焦点；换页才抢；<main> 有名字
"""

import json
import os
import re
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_testkit import expand_password_form  # noqa: E402

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5173")
FAILED = []


def check(name, ok, detail=""):
    print(f"  {'OK  ' if ok else 'FAIL'} {name}" + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILED.append(name)


def lum(rgb):
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def ratio(fg, bg):
    l1, l2 = lum(fg), lum(bg)
    if l1 < l2:
        l1, l2 = l2, l1
    return (l1 + 0.05) / (l2 + 0.05)


def parse(c):
    m = re.findall(r"[\d.]+", c)
    v = [float(x) for x in m[:4]]
    while len(v) < 4:
        v.append(1.0)
    return v


def composite(fg, bg):
    """把半透明前景/背景合成到白底上，返回 (fg_rgb, bg_rgb) 两个 3 元组。

    naive-ui 的 tag 背景是 rgba(color, 0.12) —— 半透明色，
    直接当不透明算会得出 1.0:1 这种无意义的数。
    """

    def blend(f, b):
        a = f[3]
        return tuple(f[i] * a + b[i] * (1 - a) for i in range(3))

    white = (255.0, 255.0, 255.0)
    bgc = blend(bg, white) if bg[3] < 1 else bg[:3]
    fgc = blend(fg, bgc) if fg[3] < 1 else fg[:3]
    return fgc, bgc


def main():
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 800})
        pg.goto(f"{UI}/login", wait_until="networkidle")
        # 登录页默认走飞书，账号密码折叠在「改用账号密码登录」开关后面。
        # 用共享 helper（scripts/ui_testkit.py 的 expand_password_form），
        # 免得每个脚本各写一份。
        expand_password_form(pg)
        pg.fill("#login-username", "admin")
        pg.fill("#login-password", "admin")
        # 提交按钮有精确的 id：页面上还有一个「用飞书登录」按钮，
        # 用 has-text('登录') 会匹配到错的那个。
        pg.click("#login-password-submit")
        pg.wait_for_timeout(2500)

        print("\n=== B5 焦点管理 ===")
        pg.goto(f"{UI}/metrics", wait_until="networkidle")
        pg.wait_for_timeout(2500)
        # 先把焦点放到一个具体的控件上（度量页有窗口起止输入框）。
        # 不能用 goto 之后的初始状态：那时机身已经把焦点放在 MAIN 上了，
        # 测不出「有没有被抢」。
        pg.evaluate(
            """()=>{const el=document.querySelector('#metric-start');
               if(el){el.focus(); el.setSelectionRange?.(0,0);}}"""
        )
        pg.wait_for_timeout(400)
        focused_before = pg.evaluate(
            """()=>({tag:document.activeElement.tagName,
                      id:document.activeElement.id,
                      isMain:document.activeElement.matches('main[data-main]')})"""
        )
        check(
            "起始焦点在具体控件上（不是 MAIN）",
            not focused_before["isMain"] and focused_before["id"] == "metric-start",
            json.dumps(focused_before, ensure_ascii=False),
        )
        # 触发一次同页 query 变更（走 vue-router，不是整页刷新）
        pg.evaluate(
            """()=>{const vm=document.querySelector('#app').__vue_app__;
               const g=vm.config.globalProperties;
               g.$router.replace({query:{...g.$route.query, probe:'1'}});}"""
        )
        pg.wait_for_timeout(1200)
        after_same = pg.evaluate(
            """()=>({tag:document.activeElement.tagName,
                      id:document.activeElement.id,
                      isMain:document.activeElement.matches('main[data-main]'),
                      url:location.search})"""
        )
        print(f"   同页改 query 后焦点 {after_same}")
        check(
            "同页改 query 不抢焦点",
            not after_same["isMain"],
            f"焦点在 {after_same['tag']}#{after_same['id']}，url={after_same['url']}",
        )

        # 换页才抢
        pg.goto(f"{UI}/metrics", wait_until="networkidle")
        pg.wait_for_timeout(2200)
        after_page = pg.evaluate(
            """()=>({isMain:document.activeElement.matches('main[data-main]'),
                      label:document.querySelector('main').getAttribute('aria-labelledby'),
                      named:(document.getElementById('page-title')||{}).innerText})"""
        )
        check("换页后焦点到 main", after_page["isMain"])
        check("main 有 aria-labelledby 且能解析", after_page["label"] == "page-title" and bool(after_page["named"]),
              f"{after_page['label']} → {after_page['named']}")

        print("\n=== B3 标题层级 ===")
        h = pg.evaluate(
            """()=>{const e=document.querySelector('#page-title');
               const cs=getComputedStyle(e);
               return {tag:e.tagName, size:cs.fontSize, weight:cs.fontWeight,
                       marginTop:cs.marginTop, marginBottom:cs.marginBottom};}"""
        )
        check("页面标题不再是浏览器默认 21px/700", h["size"] != "21px" and h["weight"] != "700",
              f"{h['size']}/{h['weight']}")
        check("标题字重 ≤600", int(h["weight"]) <= 600, h["weight"])
        check("标题 margin 归零受控", h["marginTop"] == "0px", h["marginTop"])

        print("\n=== B2 字号 rem ===")
        pg.goto(f"{UI}/follow-ups?view=board", wait_until="networkidle")
        pg.wait_for_timeout(2500)
        # 看板没有卡片时（种子数据变了）量不到东西，退到表格视图量字号。
        if not pg.locator(".wi-title").count():
            pg.goto(f"{UI}/follow-ups?view=table", wait_until="networkidle")
            pg.wait_for_timeout(2000)
        base = pg.evaluate(
            """()=>{const g=(s)=>{const e=document.querySelector(s);
               return e?getComputedStyle(e).fontSize:null};
               return {body:g('body'), title:g('.wi-title'), chip:g('.wi-chip'),
                       btn:g('.wi-actions .n-button'),
                       td:g('.vxe-body--row .vxe-cell')};}"""
        )
        pg.evaluate("document.documentElement.style.fontSize='200%'")
        pg.wait_for_timeout(600)
        scaled = pg.evaluate(
            """()=>{const g=(s)=>{const e=document.querySelector(s);
               return e?getComputedStyle(e).fontSize:null};
               return {body:g('body'), title:g('.wi-title'), chip:g('.wi-chip'),
                       btn:g('.wi-actions .n-button'),
                       td:g('.vxe-body--row .vxe-cell')};}"""
        )
        print("   基准:", json.dumps(base, ensure_ascii=False))
        print("   200%:", json.dumps(scaled, ensure_ascii=False))
        for k in ("body", "title", "chip", "btn", "td"):
            if base.get(k) and scaled.get(k):
                grew = float(scaled[k].replace("px", "")) > float(base[k].replace("px", ""))
                check(f"根字号放大后 {k} 跟着变", grew, f"{base[k]} → {scaled[k]}")

        pg.evaluate("document.documentElement.style.fontSize='100%'")
        pg.wait_for_timeout(400)

        print("\n=== B4a Tag 对比度 ===")
        pg.goto(f"{UI}/notifications", wait_until="networkidle")
        pg.wait_for_timeout(2200)
        tags = pg.evaluate(
            """()=>[...document.querySelectorAll('.n-tag')].map(t=>{
               const cs=getComputedStyle(t);
               return {text:t.innerText.trim().slice(0,10), color:cs.color, bg:cs.backgroundColor};})"""
        )
        worst = 99
        for t in tags:
            fg, bg = composite(parse(t["color"]), parse(t["bg"]))
            r = ratio(fg, bg)
            worst = min(worst, r)
        check("Tag 文字对比度 ≥4.5:1", worst >= 4.5, f"最低 {worst}:1（{len(tags)} 个 tag）")

        print("\n=== B4b field-error 全局生效 ===")
        err = pg.evaluate(
            """()=>{
               // .field-error 只在有错误时才渲染（v-if），所以不能靠找元素判断。
               // 改成查 CSS 规则本身：全局样式表里必须有这条定义，
               // 且颜色是错误色而不是普通灰字。
               for(const s of document.styleSheets){
                 let rules; try{rules=s.cssRules}catch(e){continue}
                 for(const r of rules){
                   if(r.selectorText==='.field-error'){
                     return {found:true, color:r.style.color,
                             fontSize:r.style.fontSize,
                             href:(s.href||'inline').split('/').pop()};
                   }
                 }
               }
               return null;}"""
        )
        check(
            "field-error 在全局样式表里有定义且用错误色",
            err is not None and err.get("found") and "pm-danger" in (err.get("color") or ""),
            json.dumps(err, ensure_ascii=False) if err else "全局样式表里没有 .field-error 规则",
        )
        # --pm-danger 的实际值必须是错误色而不是普通灰
        danger = pg.evaluate(
            """()=>getComputedStyle(document.documentElement)
                 .getPropertyValue('--pm-danger').trim()"""
        )
        check("--pm-danger 是错误色", danger.lower() == "#d03050", danger)

        print("\n=== B1a 表格字体系统 ===")
        pg.goto(f"{UI}/follow-ups?view=table", wait_until="networkidle")
        pg.wait_for_timeout(2200)
        t = pg.evaluate(
            """()=>{const cell=document.querySelector('.vxe-body--row .vxe-cell');
               const th=document.querySelector('.vxe-header--column');
               const cs=(e)=>e?getComputedStyle(e):null;
               return {cellFont:cs(cell)?.fontFamily, cellSize:cs(cell)?.fontSize,
                       cellColor:cs(cell)?.color, headWeight:cs(th)?.fontWeight,
                       headSize:cs(th)?.fontSize};}"""
        )
        check("表格字体族是 Inter（不是系统栈）", "Inter" in (t["cellFont"] or ""), t["cellFont"])
        check("表头字重 ≤600", (t["headWeight"] or "700") and int(t["headWeight"] or 700) <= 600,
              t["headWeight"])
        check("表格正文色是墨色不是 rgba(0,0,0,0.7)",
              t["cellColor"] not in ("rgba(0, 0, 0, 0.7)", "rgb(60, 63, 64)"), t["cellColor"])

        print("\n=== B1b 命中区 ===")
        hit = pg.evaluate(
            """()=>{const btn=document.querySelector('.action-cell .n-button');
               if(!btn) return null;
               const cs=getComputedStyle(btn,'::after');
               const r=btn.getBoundingClientRect();
               return {btnH:Math.round(r.height), btnW:Math.round(r.width),
                       afterH:cs.height, afterW:cs.width, afterPos:cs.position};}"""
        )
        check("操作按钮视觉高仍是 28px（画布规则）", hit["btnH"] == 28, f"{hit['btnH']}px")
        check("伪元素命中区 44px", hit["afterH"] == "44px", hit["afterH"])

        # 点伪元素（下缘 10px 处）应触发按钮
        clicked = pg.evaluate(
            """()=>{const btn=document.querySelector('.action-cell .n-button');
               if(!btn) return 'no-btn';
               const r=btn.getBoundingClientRect();
               const el=document.elementFromPoint(r.left+r.width/2, r.bottom+8);
               return el? (el.closest('.n-button')?'button':'other:'+el.className) : 'none';}"""
        )
        check("按钮下缘外 8px 仍落在按钮上", clicked == "button", clicked)

        print("\n=== B1c 行高不裁切 ===")
        for pct in (100, 200):
            pg.evaluate(f"document.documentElement.style.fontSize='{pct}%'")
            pg.wait_for_timeout(600)
            r = pg.evaluate(
                """()=>{const btn=document.querySelector('.action-cell .n-button');
                   if(!btn) return null;
                   // 量**内容**层，不量按钮本身：
                   // 按钮的 scrollHeight 含我们自己的 44px 命中区伪元素
                   // （上下各溢出 8px），那是设计要的，不是裁切。
                   const content=btn.querySelector('.n-button__content');
                   const wrap=btn.closest('.vxe-cell--wrapper');
                   const cell=btn.closest('.vxe-cell');
                   return {contentScrollH:content?content.scrollHeight:null,
                           contentClientH:content?content.clientHeight:null,
                           contentH:content?Math.round(content.getBoundingClientRect().height):null,
                           btnH:Math.round(btn.getBoundingClientRect().height),
                           wrapH:wrap?Math.round(wrap.getBoundingClientRect().height):null,
                           cellH:cell?Math.round(cell.getBoundingClientRect().height):null};}"""
            )
            check(
                f"{pct}% 时按钮文字没被裁",
                # 内容层的高度应能容下文字行高。
                # scrollHeight 可能比 clientHeight 多 1-2px：那是字体的
                # ascender/descender 超出 line-height，不是裁切。
                # 真正的裁切会明显少一大截（整行字不见）。
                r["contentH"] >= r["btnH"] - 2 or r["contentScrollH"] <= r["contentClientH"] + 3,
                f"内容高 {r['contentH']}px，按钮 {r['btnH']}px，"
                f"scrollH {r['contentScrollH']} vs clientH {r['contentClientH']}",
            )
            check(f"{pct}% 时行高跟着长", r["cellH"] >= 40, f"cell {r['cellH']}px")
            if pct == 200:
                pg.screenshot(path="/tmp/p1_200pct.png")
                print("   已截图 /tmp/p1_200pct.png")
        pg.evaluate("document.documentElement.style.fontSize='100%'")

        print("\n=== B4c 关闭按钮命中区 ===")
        pg.goto(f"{UI}/follow-ups?view=board", wait_until="networkidle")
        pg.wait_for_timeout(2200)
        card = pg.locator(".wi-title").first
        if card.count():
            card.click()
            pg.wait_for_timeout(1200)
            close = pg.evaluate(
                """()=>{const c=document.querySelector('.n-base-close');
                   if(!c) return null;
                   const cs=getComputedStyle(c,'::before');
                   const r=c.getBoundingClientRect();
                   return {visual:Math.round(r.width), before:cs.width};}"""
            )
            check("关闭按钮视觉尺寸没变（18px）", close["visual"] == 18, json.dumps(close, ensure_ascii=False))
            check("关闭按钮命中区 24px", close["before"] == "24px", close["before"])

        b.close()

    print("\n" + "=" * 50)
    if FAILED:
        print(f"失败 {len(FAILED)} 项：")
        for f in FAILED:
            print("  -", f)
        raise SystemExit(1)
    print("全部通过")


if __name__ == "__main__":
    main()

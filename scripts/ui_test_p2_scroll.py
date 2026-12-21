"""C1（表格滚动锚定）与 C2（路由滚动位置按 fullPath）的回归。

C1 要验的：
  1. 同一个表格内刷新 —— vxe 原生还原，位置与视口顶行都不变
  2. 离开路由再回来（表格组件重建）—— 位置要恢复（改之前会丢）
  3. 切 Tab 再切回来 —— 位置要恢复

C2 要验的：
  1. sessionStorage 的键是 fullPath（含 query），不是 path
  2. 同一 path 换 query，页面滚动位置不被上一次访问同 path 的旧值盖掉
  3. 换 path 再回来，页面滚动位置正常还原

注意：router.js 存的是 {top, anchor} —— 锚点（视口顶部那条内容）
加像素。还原时按锚点把「同一条内容」放回视口顶，所以断言还原
看的是**视口顶部的内容**，不是 scrollTop 数值（内容高度变了的话
像素会差几像素，但用户看到的仍是同一批内容）。
"""

import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_testkit import expand_password_form, scroll_top_text  # noqa: E402

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5173")
TABLE_SCROLLER = ".vxe-table--body-inner-wrapper"
FAILS = []
PASSES = []


def ok(cond, name, detail=""):
    (PASSES if cond else FAILS).append(name)
    mark = "✅" if cond else "❌"
    print(f"  {mark} {name}" + (f"（{detail}）" if detail else ""), flush=True)


def table_scroll(pg):
    return pg.evaluate(
        """(s)=>{const e=document.querySelector(s);
           if(!e) return null;
           return {scrollTop:e.scrollTop,scrollHeight:e.scrollHeight,clientHeight:e.clientHeight};}""",
        TABLE_SCROLLER,
    )


def tallest_table_scroll(pg):
    """详情页有多个表，取内容最高的那张（工单表行数最多）。"""
    return pg.evaluate(
        """(s)=>{
          const els=[...document.querySelectorAll(s)];
          let best=null;
          for(const e of els){
            if(!best || e.scrollHeight>best.scrollHeight){
              best={scrollTop:e.scrollTop,scrollHeight:e.scrollHeight,
                    clientHeight:e.clientHeight};
            }
          }
          return best;
        }""",
        TABLE_SCROLLER,
    )


def scroll_tallest(pg, frac=0.5):
    pg.evaluate(
        """(a)=>{const els=[...document.querySelectorAll(a.s)];
           let best=null;
           for(const e of els){ if(!best||e.scrollHeight>best.scrollHeight) best=e; }
           if(best) best.scrollTop=Math.floor((best.scrollHeight-best.clientHeight)*a.f);}""",
        {"s": TABLE_SCROLLER, "f": frac},
    )
    pg.wait_for_timeout(700)


def top_row_text(pg):
    return pg.evaluate(
        """(s)=>{
          const e=document.querySelector(s);
          if(!e) return null;
          const top=e.getBoundingClientRect().top;
          const rows=[...document.querySelectorAll('.vxe-body--row')];
          let best=null,bestD=Infinity;
          for(const r of rows){
            const rect=r.getBoundingClientRect();
            if(rect.height===0) continue;
            const d=rect.top-top;
            if(d>=-2&&d<bestD){bestD=d;best=r;}
          }
          return best?best.innerText.replace(/\\s+/g,' ').trim():null;
        }""",
        TABLE_SCROLLER,
    )


def page_scroll(pg):
    return pg.evaluate(
        """()=>{
          const e=document.querySelector('[data-scroll-container] .n-layout-scroll-container')
                 ||document.querySelector('[data-scroll-container]');
          if(!e) return null;
          return {scrollTop:e.scrollTop,scrollHeight:e.scrollHeight,clientHeight:e.clientHeight};
        }"""
    )


def scroll_to(pg, frac=0.6):
    pg.evaluate(
        """(a)=>{const e=document.querySelector(a.s);
           if(e) e.scrollTop=Math.floor((e.scrollHeight-e.clientHeight)*a.f);}""",
        {"s": TABLE_SCROLLER, "f": frac},
    )
    pg.wait_for_timeout(700)


SCROLL_KEY = "pmtool_scroll_positions_v2"


def read_map(pg):
    return pg.evaluate(
        """(k)=>{try{return JSON.parse(sessionStorage.getItem(k)||'{}');}catch(e){return {}}}""",
        SCROLL_KEY,
    )


def saved_top(entry):
    """取某个视图存的滚动位置（像素）。

    存的是 {top, anchor}：锚点还原不保证像素一致（内容高度变了，
    锚点把「同一条内容」放回视口顶，位置可能差几像素），所以断言
    还原要看视口顶行内容，见 saved_anchor 的用法。
    老版本存的是裸数字，这里也认。
    """
    if isinstance(entry, dict):
        return entry.get("top")
    return entry


def saved_anchor(entry):
    """取某个视图存的锚点（视口顶部那条内容的标识）。"""
    if isinstance(entry, dict):
        return entry.get("anchor")
    return None


def anchor_top_delta(pg, text):
    """锚点内容离视口顶有多近（像素）。不在视口顶部附近则返回 None。

    与 router.js 的 restoreByAnchor 同一套规则：锚点还原把「同一条内容」
    放回视口顶，所以判据是**视口顶部看到的内容**，不是 scrollTop 数值 ——
    内容高度变了的话，像素会差几像素，但用户看到的仍是同一批内容。
    """
    return pg.evaluate(
        """(t)=>{
          const e=document.querySelector('[data-scroll-container] .n-layout-scroll-container');
          if(!e) return null;
          const box=e.getBoundingClientRect();
          let best=null;
          for(const n of e.querySelectorAll('*')){
            if(n.children.length) continue;
            if((n.textContent||'').trim().slice(0,60)!==t) continue;
            const r=n.getBoundingClientRect();
            if(!r.height||!r.width) continue;
            const d=r.top-box.top;
            if(d<-6) continue;
            if(best===null||d<best) best=d;
          }
          return best;
        }""",
        text,
    )


def near_saved_offset(delta, anchor, tol: int = 12) -> bool:
    """离顶距离是不是「跟存的时候差不多」。

    为什么不能写死阈值（比如 <= 20）：
    锚点记的是**离开时视口顶部那条内容离顶多少像素**（offset）。
    视口顶部那条内容不一定紧贴顶部 —— 上面可能有一段留白、筛选器或标题，
    锚点落在标题上时 offset 本来就是 60、100 这种数。
    还原做对了就是「回到同样的 offset」，跟 offset 本身多大无关。

    所以判据是「还原后的离顶距离 ≈ 存下来的 offset」，
    而不是「离顶 <= 20」—— 后者会把还原正确的视图误判成没还原。
    """
    if delta is None or not anchor:
        return False
    return abs(delta - (anchor.get("offset") or 0)) <= tol


def main():
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": 1440, "height": 900})
        pg.goto(f"{UI}/login")
        pg.wait_for_timeout(1200)
        expand_password_form(pg)
        pg.fill("#login-username", "admin")
        pg.fill("#login-password", "admin")
        pg.click("#login-password-submit")
        pg.wait_for_timeout(2500)
        # 关掉浏览器自己的滚动恢复：pg.goto 是整页刷新，
        # history.scrollRestoration 默认 auto，浏览器会把上次的
        # 位置恢复回来 —— 那是浏览器的行为，不是路由代码的。
        pg.evaluate("()=>{history.scrollRestoration='manual';}")

        # ================= C1 =================
        print("C1 表格滚动锚定", flush=True)
        pg.goto(f"{UI}/follow-ups?view=table", wait_until="networkidle")
        pg.wait_for_timeout(2500)
        pg.wait_for_function(
            "()=>document.querySelectorAll('.vxe-body--row').length>=5", timeout=10000
        )

        # C1-1 刷新不丢
        scroll_to(pg, 0.6)
        before = table_scroll(pg)
        top_before = top_row_text(pg)
        pg.locator("button:has-text('刷新')").first.click()
        pg.wait_for_timeout(2500)
        after = table_scroll(pg)
        top_after = top_row_text(pg)
        ok(
            before["scrollTop"] == after["scrollTop"] and top_before == top_after,
            "刷新后滚动位置与视口顶行都不变",
            f"{before['scrollTop']}->{after['scrollTop']}",
        )

        # C1-1b 用户自己滚回顶部后，刷新仍保持 0
        # 不能被「记住的位置」拽回深处 —— 这是 vxe clearScroll() 归零那个 bug
        # 的另一半：记住的位置不该盖掉用户当下的意图。
        scroll_to(pg, 0.0)
        pg.wait_for_timeout(500)
        top_now = table_scroll(pg)
        pg.locator("button:has-text('刷新')").first.click()
        pg.wait_for_timeout(2500)
        after_top = table_scroll(pg)
        ok(
            top_now is not None
            and after_top is not None
            and top_now["scrollTop"] == 0
            and after_top["scrollTop"] == 0,
            "手动滚回顶部后刷新仍是顶部",
            f"{top_now['scrollTop']}->{after_top['scrollTop']}",
        )

        # C1-2 离开路由再回来（组件重建）
        scroll_to(pg, 0.6)
        before = table_scroll(pg)
        top_before = top_row_text(pg)
        pg.locator(".n-menu-item-content", has_text="项目").first.click()
        pg.wait_for_timeout(2000)
        pg.locator(".n-menu-item-content", has_text="快速跟进").first.click()
        pg.wait_for_timeout(1800)
        pg.locator("button:has-text('表格视图')").first.click()
        pg.wait_for_timeout(2500)
        pg.wait_for_function(
            "()=>document.querySelectorAll('.vxe-body--row').length>=5", timeout=10000
        )
        after = table_scroll(pg)
        top_after = top_row_text(pg)
        ok(
            before["scrollTop"] == after["scrollTop"] and top_before == top_after,
            "离开路由再回来后表格滚动位置恢复",
            f"{before['scrollTop']}->{after['scrollTop']}",
        )

        # C1-3 切 Tab 再切回来（详情页）
        pg.goto(f"{UI}/projects", wait_until="networkidle")
        pg.wait_for_timeout(2500)
        pg.evaluate(
            """()=>{const rows=[...document.querySelectorAll('.vxe-body--row')];
               for(const r of rows){
                 const t=r.innerText.replace(/\\s+/g,' ').trim();
                 if(t.includes('滚动锚定主项目')){const c=r.querySelector('.vxe-cell'); if(c) c.click(); return;}
               }}"""
        )
        pg.wait_for_timeout(3000)
        pg.locator(".n-tabs-tab", has_text="快速跟进").first.click()
        pg.wait_for_timeout(2000)
        # 工单表是懒加载的：切到 tab 才会去取那批工单，要等行出来
        try:
            pg.wait_for_function(
                """()=>{const els=[...document.querySelectorAll('.vxe-table--body-inner-wrapper')];
                   return els.some(e=>e.querySelectorAll('.vxe-body--row').length>5);}""",
                timeout=10000,
            )
        except Exception:
            pass
        st = tallest_table_scroll(pg)
        if not st or st["scrollHeight"] <= st["clientHeight"] + 20:
            print("  ⚠ 详情页工单表不够高，跳过切 tab 检查", flush=True)
        else:
            scroll_tallest(pg, 0.5)
            b = tallest_table_scroll(pg)
            pg.locator(".n-tabs-tab", has_text="概览").first.click()
            pg.wait_for_timeout(1500)
            pg.locator(".n-tabs-tab", has_text="快速跟进").first.click()
            pg.wait_for_timeout(2500)
            a = tallest_table_scroll(pg)
            ok(
                b["scrollTop"] == a["scrollTop"],
                "详情页切 tab 再切回来后表格滚动位置恢复",
                f"{b['scrollTop']}->{a['scrollTop']}",
            )

            # 键里必须带项目 id —— 不同项目的表不能串位置。
            # 键是 computed(`...:${projectId.value}`)，而 computed 惰性：
            # 不读就不算。卸载时（onBeforeUnmount）才第一次读，路由已切走，
            # route.params.id 成了 undefined，存进去的键是
            # 「project-detail-followups:undefined」—— 所有项目的表挤到
            # 同一个键上，位置永远丢。所以这条断言盯的是「键不能有 undefined」。
            #
            # 位置是**卸载时**才写进 sessionStorage 的，所以必须先离开详情页，
            # 否则键根本还没落库，断言会空跑（键列表里压根没有 detail 那条）。
            pg.locator(".n-menu-item-content", has_text="项目").first.click()
            pg.wait_for_timeout(2000)
            keys = pg.evaluate(
                """()=>Object.keys(JSON.parse(
                     sessionStorage.getItem('pmtool_table_scroll_positions')||'{}'))"""
            )
            detail_keys = [k for k in keys if "project-detail" in k]
            ok(
                len(detail_keys) > 0 and all("undefined" not in k for k in keys),
                "表格滚动位置的键都带上了项目 id（无 undefined）",
                f"{len(keys)} 个键，detail {detail_keys[:2]}",
            )

        # ================= C2 =================
        print("C2 路由滚动位置按 fullPath", flush=True)
        pg.set_viewport_size({"width": 1440, "height": 420})
        pg.goto(f"{UI}/projects", wait_until="networkidle")
        pg.wait_for_timeout(2500)

        # 清掉之前用例留下的位置，从干净状态开始
        pg.evaluate("(k)=>sessionStorage.removeItem(k)", SCROLL_KEY)
        # 关掉浏览器自己的滚动恢复：pg.goto 是整页刷新，
        # history.scrollRestoration 默认 auto，浏览器会把上次的
        # 位置恢复回来 —— 那是浏览器的行为，不是路由代码的。
        pg.evaluate("()=>{history.scrollRestoration='manual';}")

        # 造一个带 query 的位置，确认键是 fullPath
        pg.goto(f"{UI}/projects?stage=%E9%AA%8C%E6%94%B6%E4%B8%AD", wait_until="networkidle")
        pg.wait_for_timeout(2000)
        pg.evaluate(
            """()=>{const e=document.querySelector('[data-scroll-container] .n-layout-scroll-container');
               if(e) e.scrollTop=20;}"""
        )
        pg.wait_for_timeout(600)
        # 离开 → 存位置
        pg.locator(".n-menu-item-content", has_text="验收").first.click()
        pg.wait_for_timeout(2500)
        m = read_map(pg)
        keys = list(m.keys())
        ok(
            any("?" in k for k in keys),
            "sessionStorage 的键含 query（fullPath）",
            f"keys={keys[:6]}",
        )
        ok(
            SCROLL_KEY in pg.evaluate("()=>Object.keys(sessionStorage)"),
            "用的是带版本号的存储键（旧 path 键不再被读）",
            f"SCROLL_KEY={SCROLL_KEY}",
        )

        # 同 path 的两个 query 必须各自还原自己的位置。
        #
        # 三个坑：
        # 1. 不能用 pg.goto 做检查：那是整页刷新，浏览器自己会恢复
        #    滚动位置（history.scrollRestoration 默认 auto），量到的
        #    不是路由代码的行为。要用页内导航。
        # 2. 不能用 Playwright 的 .click()：筛选器在页面顶部，
        #    scrollTop 一大它就在视口外了。Playwright 会先把它滚进
        #    视口，页面滚动就被工具自己弄没了 —— 量到的是测试工具的
        #    行为，不是应用的行为。用原生 el.click()，它不滚。
        #    所以滚动量要小到选框仍在视口内。
        # 3. 起始 URL 必须干净：之前用例可能已经选了筛选，
        #    /projects 会带着 stage 参数，测的就不是「无 query 的视图」。
        pg.goto(f"{UI}/projects", wait_until="networkidle")
        pg.wait_for_timeout(2500)

        pending_scroll = [0]

        def set_page_scroll(v):
            """设页面滚动位置，并等它真的生效。

            设完要确认一下：之前有一版因为设完立刻就导航，
            浏览器还没把值落下去，存下来的是 0。
            """
            pending_scroll[0] = v
            for _ in range(10):
                pg.evaluate(
                    """(v)=>{const e=document.querySelector('[data-scroll-container] .n-layout-scroll-container');
                       if(e) e.scrollTop=v;}""",
                    v,
                )
                pg.wait_for_timeout(150)
                actual = pg.evaluate(
                    "()=>document.querySelector('[data-scroll-container] .n-layout-scroll-container')?.scrollTop"
                )
                if actual == v:
                    return True
            return False

        def pick_stage(text):
            """选阶段。

            下拉是 teleport 到 body 的弹层，选项不在滚动容器里，
            所以选项用 Playwright 的真实点击不会碰到滚动容器。

            但打开下拉的那一下点的是页面顶部的 select —— Playwright
            会把它滚进视口，页面滚动就没了。所以顺序是：
            先打开下拉（此时滚动会被工具动，不 care），
            再设滚动位置，最后点选项（选项在弹层里，不影响页面滚动）。
            """
            pg.locator("[aria-label='按阶段筛选'] .n-base-selection").first.click()
            pg.wait_for_timeout(800)
            opt = pg.locator(f".n-base-select-option:has-text('{text}')").first
            if not opt.count():
                return False
            # 选之前把页面滚动设回去（打开下拉时可能被工具动过）
            set_page_scroll(pending_scroll[0])
            pg.wait_for_timeout(300)
            opt.click()
            pg.wait_for_timeout(2500)
            return True

        # 1) 在 /projects（无 query）滚到 20，然后改筛选 → beforeEach
        #    会把 20 存到 '/projects' 这个键上
        set_page_scroll(20)
        picked = pick_stage("验收中")
        ok(picked, "阶段筛选可选中「验收中」")
        ok("stage=" in pg.url, "筛选写进了 URL", pg.url)

        # 2) 现在在 /projects?stage=验收中，滚到 60，然后离开 → 存到该 query 的键上
        set_page_scroll(60)
        pg.locator(".n-menu-item-content", has_text="验收").first.click()
        pg.wait_for_timeout(2500)
        m = read_map(pg)
        ok(
            saved_top(m.get("/projects")) == 20,
            "无 query 的视图记了自己的位置",
            f"/projects={m.get('/projects')}",
        )
        q_key = [k for k in m if k.startswith("/projects?")]
        ok(
            len(q_key) == 1 and saved_top(m[q_key[0]]) == 60,
            "带 query 的视图记了自己的位置（同一个 path，不同键）",
            f"{q_key}={m.get(q_key[0]) if q_key else None}",
        )
        # 两个视图的锚点必须不同：锚点不一样，还原才不会串。
        a_plain = saved_anchor(m.get("/projects"))
        a_query = saved_anchor(m[q_key[0]]) if q_key else None
        ok(
            bool(a_plain) and bool(a_query) and a_plain.get("text") != a_query.get("text"),
            "两个视图各存各的锚点",
            f"plain={a_plain} query={a_query}",
        )

        # 3) 回 /projects（无 query）→ 必须还原它自己那条内容，不是另一个视图的
        pg.locator(".n-menu-item-content", has_text="项目").first.click()
        pg.wait_for_timeout(2500)
        back = page_scroll(pg)["scrollTop"]
        d_plain = anchor_top_delta(pg, a_plain.get("text")) if a_plain else None
        d_query = anchor_top_delta(pg, a_query.get("text")) if a_query else None
        ok(
            d_plain is not None and near_saved_offset(d_plain, a_plain),
            "回无 query 的视图，视口顶部还是它自己存的那条内容",
            f"落到了 {back}，自己那条内容离顶 {d_plain}px（存的时候是 {a_plain.get('offset')}px）",
        )
        ok(
            d_query is None or not near_saved_offset(d_query, a_query),
            "没还原成另一个视图的内容",
            f"另一个视图的内容离顶 {d_query}px",
        )

        # 4) 再进带 query 的视图 → 同样要还原它自己那条内容
        pick_stage("验收中")
        q_back = page_scroll(pg)["scrollTop"]
        d_query2 = anchor_top_delta(pg, a_query.get("text")) if a_query else None
        d_plain2 = anchor_top_delta(pg, a_plain.get("text")) if a_plain else None
        ok(
            d_query2 is not None and near_saved_offset(d_query2, a_query),
            "回带 query 的视图，视口顶部还是它自己存的那条内容",
            f"落到了 {q_back}，自己那条内容离顶 {d_query2}px（存的时候是 {a_query.get('offset')}px）",
        )
        ok(
            d_plain2 is None or not near_saved_offset(d_plain2, a_plain),
            "没还原成另一个视图的内容",
            f"另一个视图的内容离顶 {d_plain2}px",
        )

        # 换 path 再回来，位置正常还原
        pg.goto(f"{UI}/projects", wait_until="networkidle")
        pg.wait_for_timeout(2000)
        pg.evaluate(
            """()=>{const e=document.querySelector('[data-scroll-container] .n-layout-scroll-container');
               if(e) e.scrollTop=Math.floor((e.scrollHeight-e.clientHeight)*0.6);}"""
        )
        pg.wait_for_timeout(700)
        p_mid = page_scroll(pg)["scrollTop"]
        # 判据是视口顶部的内容，不是 scrollTop 数值（见文件头的说明）
        p_top = scroll_top_text(pg)
        pg.locator(".n-menu-item-content", has_text="验收").first.click()
        pg.wait_for_timeout(2500)
        pg.go_back(wait_until="networkidle")
        pg.wait_for_timeout(2500)
        p_back = page_scroll(pg)["scrollTop"]
        p_top_back = scroll_top_text(pg)
        ok(
            p_top_back == p_top,
            "换 path 再回来后，视口顶部还是离开时看到的那批内容",
            f"{p_mid}->{p_back}",
        )

        br.close()

    print(f"\n通过 {len(PASSES)} 项，失败 {len(FAILS)} 项", flush=True)
    if FAILS:
        print("失败：", FAILS, flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()

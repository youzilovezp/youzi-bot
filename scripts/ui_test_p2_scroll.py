"""路由滚动位置按 fullPath 记忆（C2）。

（原来的 C1「vxe 表格内滚动锚定」随旧版快速跟进页一起下线了 —— 新版看板
的表格是页面级滚动，vxe 的内层滚动容器已经不在。）

C2 要验的：
  1. sessionStorage 的键是 fullPath（含 query），不是 path
  2. 同一 path 换 query，页面滚动位置不被上一次访问同 path 的旧值盖掉
  3. 换 path 再回来，页面滚动位置正常还原

注意：router.js 存的是 {top, anchor} —— 锚点（视口顶部那条内容）
加像素。还原时按锚点把「同一条内容」放回视口顶，所以断言还原
看的是**视口顶部的内容**，不是 scrollTop 数值（内容高度变了的话
像素会差几像素，但用户看到的仍是同一批内容）。

用法（必须通过隔离启动器跑，避免清别人的库）：
    PMTOOL_SEED_SCRIPT=ui_scroll_seed.py bash scripts/ui_verify_isolated.sh ui_test_p2_scroll.py

PMTOOL_SEED_SCRIPT=ui_scroll_seed.py
"""

import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import (  # noqa: E402
    admin_alias,
    expand_password_form,
    load_accounts,
    scroll_top_text,
    suppress_onboarding,
)

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5173")
FAILS = []
PASSES = []


def ok(cond, name, detail=""):
    (PASSES if cond else FAILS).append(name)
    mark = "✅" if cond else "❌"
    print(f"  {mark} {name}" + (f"（{detail}）" if detail else ""), flush=True)


def page_scroll(pg):
    return pg.evaluate(
        """()=>{
          const e=document.querySelector('[data-scroll-container]')
                 ||document.querySelector('[data-scroll-container]');
          if(!e) return null;
          return {scrollTop:e.scrollTop,scrollHeight:e.scrollHeight,clientHeight:e.clientHeight};
        }"""
    )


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
          const e=document.querySelector('[data-scroll-container]');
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


def goto_projects(pg):
    """经 看板 → 侧栏「项目」进项目列表（页内导航，不整页刷新）。

    看板面包屑 2026-12-24 已随顶部范围栏一起删掉，改走侧栏。
    """
    pg.locator(".yz-nav-item", has_text="看板").first.click()
    pg.wait_for_timeout(1500)
    pg.locator(".yz-nav-item", has_text="项目").first.click()
    pg.wait_for_timeout(1500)


def goto_acceptance(pg):
    """回「验收」页（页内导航，不整页刷新 —— 整页刷新会丢掉滚动位置）。

    用侧栏「项目」→ 再「验收」两步，避开直接 goto：
    直接 goto 是整页刷新，浏览器自己会做滚动还原，跟路由的还原打架。
    """
    pg.locator(".yz-nav-item", has_text="项目").first.click()
    pg.wait_for_timeout(1500)
    pg.locator(".yz-nav-item", has_text="验收").first.click()
    pg.wait_for_timeout(1500)


def main():
    with sync_playwright() as pw:
        br = launch_browser(pw)
        pg = br.new_page(viewport={"width": 1440, "height": 900})
        suppress_onboarding(pg)
        # 关掉浏览器自己的滚动恢复：pg.goto / pg.go_back 是 history 导航，
        # history.scrollRestoration 默认 auto，浏览器会把上次的
        # 位置恢复回来 —— 那是浏览器的行为，不是路由代码的。
        # 不关掉就跟路由的还原抢，量到的是浏览器那一手的结果（时好时坏）。
        # add_init_script 每次导航都生效，不用担心某个 goto 把设置冲掉。
        pg.add_init_script("()=>{try{history.scrollRestoration='manual';}catch(e){}}")
        pg.goto(f"{UI}/login")
        pg.wait_for_timeout(1200)
        expand_password_form(pg)
        # 账号从种子文件读，不写死 admin/admin ——
        # 这个脚本跑在 ui_scroll_seed.py 的库上，那个种子的管理员叫 lizong。
        # 写死 admin 会登录失败，然后脚本卡在「找不到侧栏项」（实测）。
        accounts = load_accounts()
        who = admin_alias(accounts)
        acc = accounts[who]
        pg.fill("#login-username", acc["username"])
        pg.fill("#login-password", acc["password"])
        pg.click("#login-password-submit")
        pg.wait_for_timeout(2500)

        # ================= C2 =================
        print("C2 路由滚动位置按 fullPath", flush=True)
        pg.set_viewport_size({"width": 1440, "height": 420})
        # 用「验收」页而不是「项目」页：
        # 项目列表是定高表格（tableHeight），只有 2 行，页面只比视口高 7px，
        # 滚到 20/60 根本设不上去 —— 那条用例从 22280cb 起就一直是坏的。
        # 验收页行数多、页面够高，而且它有 filter 查询参数（待验收 / 全部轮次），
        # 正好用来测「同一 path、不同 query 的滚动位置分开存」。
        pg.goto(f"{UI}/acceptance", wait_until="networkidle")
        pg.wait_for_timeout(2500)

        # 清掉之前用例留下的位置，从干净状态开始
        pg.evaluate("(k)=>sessionStorage.removeItem(k)", SCROLL_KEY)

        # 造一个带 query 的位置，确认键是 fullPath
        pg.goto(f"{UI}/acceptance?filter=all", wait_until="networkidle")
        pg.wait_for_timeout(2000)
        pg.evaluate(
            """()=>{const e=document.querySelector('[data-scroll-container]');
               if(e) e.scrollTop=20;}"""
        )
        pg.wait_for_timeout(600)
        # 离开 → 存位置
        pg.locator(".yz-nav-item", has_text="验收").first.click()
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
        #    /acceptance 会带着 filter 参数，测的就不是「无 query 的视图」。
        pg.goto(f"{UI}/acceptance", wait_until="networkidle")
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
                    """(v)=>{const e=document.querySelector('[data-scroll-container]');
                       if(e) e.scrollTop=v;}""",
                    v,
                )
                pg.wait_for_timeout(150)
                actual = pg.evaluate(
                    "()=>document.querySelector('[data-scroll-container]')?.scrollTop"
                )
                if actual == v:
                    return True
            return False

        def pick_status(text):
            """把筛选条件写进 URL（页内导航，不刷新）。

            筛选条现在只有 项目名称 / 负责人 / 空间 三项，阶段不再是下拉；
            这个用例要的是「同一 path、不同 query 的滚动位置分开存」，
            所以用页内导航改 query 即可（下拉点击本身还会把页面滚走）。

            用的是验收页的 filter（待验收 / 全部轮次）。
            """
            pg.evaluate(
                """(v)=>{const app=document.querySelector('#app').__vue_app__;
                   app.config.globalProperties.$router.push(
                     '/acceptance?filter='+encodeURIComponent(v));}""",
                text,
            )
            pg.wait_for_timeout(2500)
            return "filter=" in pg.url

        # 1) 在 /acceptance（无 query）滚到 20，然后改筛选 → beforeEach
        #    会把 20 存到 '/acceptance' 这个键上
        set_page_scroll(20)
        picked = pick_status("all")
        ok(picked, "筛选条件可写进 URL（filter=all）")
        ok("filter=" in pg.url, "筛选写进了 URL", pg.url)

        # 2) 现在在 /acceptance?filter=all，滚到 60，然后离开 → 存到该 query 的键上
        set_page_scroll(60)
        pg.locator(".yz-nav-item", has_text="验收").first.click()
        pg.wait_for_timeout(2500)
        m = read_map(pg)
        ok(
            saved_top(m.get("/acceptance")) == 20,
            "无 query 的视图记了自己的位置",
            f"/acceptance={m.get('/acceptance')}",
        )
        q_key = [k for k in m if k.startswith("/acceptance?")]
        ok(
            len(q_key) == 1 and saved_top(m[q_key[0]]) == 60,
            "带 query 的视图记了自己的位置（同一个 path，不同键）",
            f"{q_key}={m.get(q_key[0]) if q_key else None}",
        )
        # 两个视图的锚点必须不同：锚点不一样，还原才不会串。
        a_plain = saved_anchor(m.get("/acceptance"))
        a_query = saved_anchor(m[q_key[0]]) if q_key else None
        ok(
            bool(a_plain) and bool(a_query) and a_plain.get("text") != a_query.get("text"),
            "两个视图各存各的锚点",
            f"plain={a_plain} query={a_query}",
        )

        # 3) 回 /acceptance（无 query）→ 必须还原它自己那条内容，不是另一个视图的
        # 用页内导航回去（直接 goto 是整页刷新，浏览器的滚动还原会跟路由打架）
        goto_acceptance(pg)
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
        # 用跟存的时候一样的 query（filter=all），否则根本不是同一个视图
        pick_status("all")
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
        pg.goto(f"{UI}/acceptance", wait_until="networkidle")
        pg.wait_for_timeout(2000)
        pg.evaluate(
            """()=>{const e=document.querySelector('[data-scroll-container]');
               if(e) e.scrollTop=Math.floor((e.scrollHeight-e.clientHeight)*0.6);}"""
        )
        pg.wait_for_timeout(700)
        p_mid = page_scroll(pg)["scrollTop"]
        # 判据是视口顶部的内容，不是 scrollTop 数值（见文件头的说明）
        p_top = scroll_top_text(pg)
        # 换到**别的** path 再回来（原来点的是「验收」，
        # 而这一段本来就在验收页上，点它等于没换 path，
        # go_back 也就不是「换 path 再回来」了）。
        pg.locator(".yz-nav-item", has_text="看板").first.click()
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

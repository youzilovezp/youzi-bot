#!/usr/bin/env python3
"""表格滚动锚定回归：刷新 / 离开再回来，滚动位置都不该丢。

背景（真实 bug，都是实测出来的）：
  1. **键算错**：项目详情页的键是 computed(`...:${projectId.value}`)，
     而 computed 是惰性的 —— 不读就不算。卸载时（onBeforeUnmount）才第一次读，
     路由已经切走，`route.params.id` 成了 undefined，
     存进去的键是「project-detail-followups:undefined」，
     所有项目的表挤到同一个键上，位置永远丢。
  2. **数据刷新丢位**：vxe 换数据时会 clearScroll() 把容器清到顶部，
     它自己的 lastScrollTop 还原路径要求那个值非 0，
     于是 restoreScrollLocation 拿到 0 又调 clearScroll，位置彻底归零。
     实测滚到 480 → 点「开始处理」刷新 → 0。

覆盖：
  A. 数据刷新后位置保持（滚到深处 → 点动作触发刷新）
  B. 用户自己滚回顶部后，刷新仍保持 0（不能被「记住的位置」拽回去）
  C. 离开路由再回来，位置恢复（组件重建）

跑法：
    bash scripts/ui_verify_isolated.sh ui_scroll_anchor_test.py
"""

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_testkit import expand_password_form  # noqa: E402

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")
API = os.environ.get("PMTOOL_API", "http://127.0.0.1:5800")
SCROLLER = ".vxe-table--body-inner-wrapper"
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


def scroll_top(pg):
    """当前可见那张表的 scrollTop（取有内容可滚的那张）。"""
    return pg.evaluate(
        """(s)=>{for(const t of document.querySelectorAll('.vxe-table')){
             if(t.getBoundingClientRect().width===0) continue;
             const w=t.querySelector(s);
             if(w && w.scrollHeight-w.clientHeight>2) return w.scrollTop;}
           return null;}""",
        SCROLLER,
    )


def scroll_box(pg):
    """可见可滚表格的中心点（滚轮要落在它上面）。"""
    return pg.evaluate(
        """(s)=>{for(const t of document.querySelectorAll('.vxe-table')){
             if(t.getBoundingClientRect().width===0) continue;
             const w=t.querySelector(s);
             if(w && w.scrollHeight-w.clientHeight>2){
               const r=w.getBoundingClientRect();
               return {x:Math.round(r.x+r.width/2), y:Math.round(r.y+r.height/2)};
             }}
           return null;}""",
        SCROLLER,
    )


def wheel(pg, box, ticks, delta=60):
    """用真鼠标滚轮滚 —— 可信事件，代码设 scrollTop 造不出这个效果。"""
    pg.mouse.move(box["x"], box["y"])
    for _ in range(ticks):
        pg.mouse.wheel(0, delta)
    pg.wait_for_timeout(900)


def ensure_rows(proj, dev_id):
    """表格要够高才滚得动。补足工单（隔离库，随便造）。"""
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
    sys.path.insert(0, src)
    from pmtool.db import make_engine, make_session_factory, session_scope
    from pmtool.models import FollowUp

    fac = make_session_factory(make_engine(os.environ["DATABASE_URL"]))
    with session_scope(fac) as s:
        n = s.query(FollowUp).filter(FollowUp.project_id == proj).count()
        if n >= 16:
            return n
        for i in range(n, 16):
            s.add(
                FollowUp(
                    title=f"滚动锚定测试工单 {i:02d}",
                    project_id=proj,
                    severity="P2",
                    responsibility="研发",
                    status="待处理",
                    assignee_id=dev_id,
                    source="日常",
                    priority="P2",
                )
            )
    return 16


def main():
    global PASSES
    seed = json.load(open(os.environ["PMTOOL_SEED_FILE"]))
    proj, dev_id = seed["project"], seed["dev"]

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(f"{UI}/login")
        page.wait_for_timeout(1200)
        expand_password_form(page)
        page.fill("#login-username", "admin")
        page.fill("#login-password", "admin")
        page.click("#login-password-submit")
        page.wait_for_timeout(2500)
        page.evaluate("() => sessionStorage.clear()")

        ensure_rows(proj, dev_id)

        # 项目详情页的「快速跟进」Tab —— 那里有一张固定高度（360px）的工单表
        page.goto(f"{UI}/projects/{proj}?tab=followups", wait_until="networkidle")
        page.wait_for_timeout(4000)

        box = scroll_box(page)
        if not box:
            print("  ⚠️ 没有可滚动的表格（内容不够高），跳过")
            browser.close()
            print()
            print(f"通过 {PASSES} 项，失败 {len(FAILS)} 项")
            return 0

        # ------------------------------------------------------------------
        print("\n== A. 数据刷新后滚动位置保持 ==")
        wheel(page, box, 12)
        deep = scroll_top(page)
        ok(deep is not None and deep > 0, f"滚到深处（{deep}）")
        page.locator('button:has-text("开始处理")').first.click()
        page.wait_for_timeout(3000)
        after = scroll_top(page)
        ok(
            after is not None and deep is not None and after >= deep - 5,
            f"数据刷新后位置保持（{deep} → {after}）",
        )

        # ------------------------------------------------------------------
        print("\n== B. 用户自己滚回顶部后，刷新仍保持 0 ==")
        wheel(page, box, 20, delta=-60)
        top = scroll_top(page)
        ok(top == 0, f"手动滚回顶部（{top}）")
        page.locator('button:has-text("开始处理")').first.click()
        page.wait_for_timeout(3000)
        after = scroll_top(page)
        ok(after == 0, f"滚顶后刷新仍是顶部（{after}）")

        # ------------------------------------------------------------------
        print("\n== C. 离开路由再回来，位置恢复 ==")
        wheel(page, box, 12)
        deep = scroll_top(page)
        ok(deep is not None and deep > 0, f"再滚到深处（{deep}）")
        page.locator('.n-menu-item:has-text("项目")').first.click()
        page.wait_for_timeout(2500)
        page.go_back()
        page.wait_for_timeout(4000)
        after = scroll_top(page)
        ok(
            after is not None and deep is not None and after >= deep - 5,
            f"离开再回来位置恢复（{deep} → {after}）",
        )

        # 键里必须带项目 id：不同项目的表不能串位置
        keys = page.evaluate(
            "() => Object.keys(JSON.parse(sessionStorage.getItem('pmtool_table_scroll_positions') || '{}'))"
        )
        ok(
            all("undefined" not in k for k in keys),
            f"滚动位置的键都带上了项目 id（{len(keys)} 个键，无 undefined）",
        )

        browser.close()

    print()
    print(f"通过 {PASSES} 项，失败 {len(FAILS)} 项")
    if FAILS:
        for f in FAILS:
            print(f"  ❌ {f}")
        sys.exit(1)
    print("✅ 表格滚动锚定回归通过")


if __name__ == "__main__":
    main()

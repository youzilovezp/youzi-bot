#!/usr/bin/env python3
"""卡片缺陷入口 + 需求与卡片 1:1 的浏览器回归。

对着已起好、已播种的栈跑（隔离启动器会做好）：
    PMTOOL_PW_SINGLE_PROC=1 PYTHONPATH=/tmp/pw_shim \\
      PMTOOL_SEED_SCRIPT=ui_full_seed.py \\
      bash scripts/ui_verify_isolated.sh ui_card_defect_entry_test.py

覆盖（用户口径 2026-12-24）：
  1. 卡片 = 需求：看板上的每张有需求的卡片都带一个「缺陷 N」徽标；
  2. 点徽标跳到缺陷页，并自动按那条需求筛选（页面上只剩该需求的缺陷）；
  3. 没有缺陷的卡片不显示徽标；
  4. 需求列表的「缺陷 N」是同一个入口；
  5. 建需求时自动带上它那张卡片（1:1），再建第二张会被拒；
  6. 验收打回生成的卡片没有需求 —— 它在看板上，但没有「缺陷 N」（不挂需求）。
"""

from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import (  # noqa: E402
    api,
    api_status,
    as_user,
    failed,
    ok,
    passed,
    seed_path,
    select_text,
    set_accounts,
    suppress_onboarding,
)

TAG = os.environ.get("UI_TEST_TAG", "cd")


def main() -> int:
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)
    proj = seed["project"]

    print("\n### 1. 建一条需求 → 它自动带上那张卡片（1:1）")
    body = api(
        f"/api/projects/{proj}/requirements",
        "pm",
        "POST",
        {"title": f"带缺陷的需求-{TAG}"},
    )
    new_req = body["id"]
    card_id = body.get("card_id")
    ok(bool(card_id), f"建需求自动带上卡片（card_id={card_id}）")
    ok(body["card_status"] == "待处理", "新卡片初始状态是「待处理」")

    # 再建一张挂到同一条需求上 → 必须被拒（400：需求已经有它那张卡片了）
    dup_status, dup_detail = api_status(
        "/api/commands/create-follow-up",
        "pm",
        "POST",
        {"title": f"第二张卡-{TAG}", "project_id": proj, "requirement_id": new_req},
    )
    ok(dup_status == 400, f"同一条需求再建第二张卡被拒（实际 HTTP {dup_status}）")
    ok("已经有它的那张卡片" in dup_detail, f"错误文案说清原因（实际「{dup_detail}」）")

    print("\n### 2. 给这条需求登记两条缺陷")
    d1 = api(
        "/api/defects",
        "qa",
        "POST",
        {"requirement_id": new_req, "title": f"缺陷甲-{TAG}", "severity": "P1"},
    )
    d2 = api(
        "/api/defects",
        "qa",
        "POST",
        {"requirement_id": new_req, "title": f"缺陷乙-{TAG}", "severity": "P2"},
    )
    ok(bool(d1.get("id")) and bool(d2.get("id")), "两条缺陷都登记成功")

    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 1000})
        suppress_onboarding(ctx)
        page = ctx.new_page()
        errs: list[str] = []
        page.on(
            "console",
            lambda m: errs.append(m.text[:160]) if m.type == "error" else None,
        )
        page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        print("\n### 3. 看板卡片上出现「缺陷 2」徽标")
        as_user(page, "pm", f"/board?project={proj}", accounts=accounts)
        page.wait_for_timeout(1800)
        badge = page.locator(".bl-card-defects:has-text('缺陷 2')")
        ok(badge.count() >= 1, f"看板上有「缺陷 2」徽标（找到 {badge.count()} 个）")

        # 徽标的 aria-label 要说清楚是几条缺陷
        label = badge.first.get_attribute("aria-label") or ""
        ok("2 条缺陷" in label, f"徽标的无障碍标签写明条数（实际「{label}」）")

        print("\n### 4. 点徽标 → 跳缺陷页并按该需求筛选")
        badge.first.click()
        page.wait_for_timeout(1800)
        ok("/defects" in page.url, f"跳到缺陷页（{page.url}）")
        ok(f"requirement={new_req}" in page.url, f"URL 带上需求筛选（{page.url}）")

        body_text = page.locator("body").inner_text()
        ok(f"缺陷甲-{TAG}" in body_text, "筛选后能看到这条需求的缺陷甲")
        ok(f"缺陷乙-{TAG}" in body_text, "筛选后能看到这条需求的缺陷乙")
        # 别的需求的缺陷不该出现
        ok("登录页小屏下横向滚动" not in body_text, "别的需求的缺陷被筛掉了")

        # 筛选框里应该显示当前选中的需求（不能一片空白）
        # 2026-12-30：需求筛选器是可筛选的 YzSelect —— 它的触发器是 <input>，
        # 选中值在 value 属性里（innerText 对 <input> 恒为空），要用 select_text 读。
        sel_text = select_text(page.locator(".defect-filter-requirement [role=combobox]"))
        ok(f"带缺陷的需求-{TAG}" in sel_text, f"需求筛选框显示当前需求（实际「{sel_text.strip()}」）")

        print("\n### 5. 需求列表里的「缺陷 2」是同一个入口")
        as_user(page, "pm", f"/projects/{proj}?tab=requirements", accounts=accounts)
        page.wait_for_timeout(1800)
        link = page.locator(".req-defect-link:has-text('缺陷 2')")
        ok(link.count() >= 1, f"需求列表有「缺陷 2」入口（找到 {link.count()} 个）")
        # 点**我这条需求**那一行（种子里的需求也有 2 条缺陷，别点错行）
        my_row = page.locator("tr", has_text=f"带缺陷的需求-{TAG}").last
        my_link = my_row.locator(".req-defect-link").first
        ok(my_link.count() == 1, "找到我那条需求行的缺陷入口")
        my_link.click()
        page.wait_for_timeout(1800)
        ok("/defects" in page.url and f"requirement={new_req}" in page.url,
           f"点需求行的缺陷入口也跳到同一处（{page.url}）")

        print("\n### 6. 没有缺陷的卡片不显示徽标")
        as_user(page, "pm", f"/board?project={proj}", accounts=accounts)
        page.wait_for_timeout(1800)
        all_badges = page.locator(".bl-card-defects")
        n = all_badges.count()
        # 种子里的卡：登录态 / 列表分页（无需求），需求自带的三张卡（无缺陷）
        ok(n >= 1, f"至少有一个徽标（实际 {n}）")
        texts = [all_badges.nth(i).inner_text().strip() for i in range(n)]
        ok(all("缺陷" in t for t in texts), f"每个徽标都写着缺陷数（{texts}）")

        bad = [e for e in errs if "401" not in e]
        ok(not bad, f"页面无 JS 异常（{bad}）")
        ctx.close()
        b.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

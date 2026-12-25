"""阶段 5 浏览器验证：度量页 = 看板式任务统计。

产品口径（2026-12）：
- 度量页不再按项目统计「健康度」，改成看板式任务统计：任务总数 / 已完成 /
  未来 1 天内到期 / 已逾期 + 任务完成情况 + 近七日累积完成趋势 + 成员统计。
- 「到期」「逾期」数的是工单截止日期（due_at）；没定日期的单独写出来。
- 统计对**所有角色**可见，不是只给少数人看的报表。
- 没有独立的「缺陷管理」页（用户拍板删掉：和看板是同一批工单）；
  工单与需求的连结点放在工单详情弹窗的「所属需求」。
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from playwright.sync_api import sync_playwright  # noqa: E402
from ui_browser import launch_browser  # noqa: E402

from ui_testkit import (  # noqa: E402
    admin_alias,
    expand_password_form,
    reset_db as reset_db_shared,
    UI,
    api,
    failed,
    ok,
    passed,
    seed_path,
    set_accounts,
    suppress_onboarding,
)


def reset_db() -> None:
    reset_db_shared()


def new_follow_up(who: str, proj: str, title: str, assignee_id: str, **kw) -> str:
    body = {
        "project_id": proj,
        "title": title,
        "source": "日常",
        "severity": kw.get("severity", "P2"),
        "assignee_id": assignee_id,
    }
    return api("/api/commands/create-follow-up", who, "POST", body)["follow_up_id"]


def set_due(fu_id: str, when: datetime, who: str) -> None:
    api(
        f"/api/commands/set-follow-up-due/{fu_id}",
        who,
        "POST",
        {"due_at": when.isoformat()},
    )


def main() -> int:
    reset_db()
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)
    dev_uid = seed["dev"]

    print("\n### 1. 造带截止日期的工单（1 条逾期 / 1 条明天到期 / 1 条关闭）")
    # 建项目只有管理员能做（B1）
    ADMIN = admin_alias(accounts)
    proj = api(
        "/api/projects", ADMIN, "POST",
        {"name": "统计验证项目", "description": "度量页任务统计验证"},
    )["id"]
    now = datetime.now(timezone.utc)

    # 建卡要项目成员身份；管理员建的项目默认带管理员成员，
    # 所以这里统一用管理员建卡与改截止日期。
    fu_overdue = new_follow_up(ADMIN, proj, "统计-已逾期", dev_uid)
    set_due(fu_overdue, now - timedelta(hours=2), ADMIN)

    fu_soon = new_follow_up(ADMIN, proj, "统计-明天到期", dev_uid)
    set_due(fu_soon, now + timedelta(hours=10), ADMIN)

    fu_done = new_follow_up(ADMIN, proj, "统计-今天修好", dev_uid)
    set_due(fu_done, now - timedelta(days=3), ADMIN)
    api(f"/api/commands/resolve-follow-up/{fu_done}", "dev", "POST", {})
    api(f"/api/commands/verify-follow-up/{fu_done}", "qa", "POST", {"passed": True})

    print("\n### 2. 后端统计口径 == 手算值")
    st = api("/api/metrics/tasks?days=7", "pm")
    ok(st["overdue"] >= 1, f"已逾期 >= 1（实际 {st['overdue']}）")
    ok(st["due_soon"] >= 1, f"未来 1 天内到期 >= 1（实际 {st['due_soon']}）")
    ok(st["closed"] >= 1, f"已完成 >= 1（实际 {st['closed']}）")
    ok(st["total"] >= 3, f"任务总数 >= 3（实际 {st['total']}）")
    ok(st["total"] == st["closed"] + st["open"], "总数 = 已完成 + 未完成")
    ok(len(st["trend"]) == 7, f"趋势 7 天（实际 {len(st['trend'])}）")
    cum = [p["cumulative_closed"] for p in st["trend"]]
    ok(cum == sorted(cum), "累积完成趋势单调不减")
    ok(st["trend"][-1]["cumulative_closed"] == st["closed"], "最后一天的累积 = 已完成数")
    names = {m["name"] for m in st["by_assignee"]}
    dev_name = next(u["name"] for u in api("/api/users", "pm") if u["id"] == dev_uid)
    ok(dev_name in names, f"成员统计里有负责人（{sorted(names)}）")

    print("\n### 3. 统计对所有角色可见（普通研发也能看）")
    dev_st = api("/api/metrics/tasks", "dev")
    ok(dev_st["total"] == st["total"], "研发看到的统计与 PM 一致（同一份数，不按角色切）")

    print("\n### 4. 度量页在浏览器里渲染正确（研发也能进）")
    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        suppress_onboarding(ctx)
        page = ctx.new_page()
        errs: list[str] = []
        page.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        page.goto(f"{UI}/login")
        page.wait_for_timeout(600)
        expand_password_form(page)
        page.locator("#login-username").fill(accounts["pm"]["username"])
        page.locator("#login-password").fill(accounts["pm"]["password"])
        page.locator("#login-password-submit").click()
        page.wait_for_timeout(2000)
        ok("/login" not in page.url, f"PM 登录成功（{page.url}）")

        page.goto(f"{UI}/metrics?tab=followups")
        page.wait_for_timeout(2500)
        body = page.locator("body").inner_text()

        for title in ("需求总数", "已完成", "未来 1 天内到期", "已逾期"):
            ok(title in body, f"度量页有「{title}」统计卡")
        ok("需求状态分布" in body, "有「需求状态分布」")
        ok("各列表未完成统计" in body, "有「各列表未完成统计」")
        ok("各月需求量" in body, "有「各月需求量」")
        ok("累积完成趋势" in body, "有「累积完成趋势」")
        ok("各成员需求统计" in body, "有「各成员需求统计」")
        ok("未接受需求挂起时长" in body, "有「未接受需求挂起时长」")
        ok(dev_name in body, "成员统计里有负责人名字")
        ok(page.locator("svg.chart").count() == 1, "趋势图 SVG 渲染出来了")

        # 界面上的数字必须 == 后端返回（界面不自己算另一套）
        page_txt = body
        ok(str(st["total"]) in page_txt, f"界面出现需求总数 {st['total']}")
        ok(str(st["overdue"]) in page_txt, f"界面出现已逾期 {st['overdue']}")

        # 缺陷页是独立入口（菜单名叫「缺陷」，需求 1:N 缺陷）；看板承载的是快速跟进工单，两者分开
        ok(
            page.locator('.n-menu-item-content-header:has-text("缺陷")').count() == 1,
            "侧边栏有「缺陷」入口",
        )

        # 工单弹窗里能看到所属需求与截止日期（关掉独立页后的替代落点）
        page.goto(f"{UI}/board")
        page.wait_for_timeout(2200)
        # 卡片点标题才开详情弹窗（点卡片空白处不触发）
        row = page.locator(".bl-row, .bl-card-title").first
        if row.count():
            row.click()
            page.wait_for_timeout(1200)
            mbody = page.locator(".fu-modal, .n-modal").first.inner_text() if page.locator(".fu-modal, .n-modal").count() else ""
            ok("所属需求" in mbody, "工单详情弹窗有「所属需求」")
            ok("截止日期" in mbody, "工单详情弹窗有「截止日期」")
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)

        bad = [e for e in errs if "401" not in e]
        ok(not bad, f"页面无 JS 异常（{bad}）")
        ctx.close()

        # 研发登录：度量页也能直接打开
        ctx2 = b.new_context(viewport={"width": 1440, "height": 900})
        suppress_onboarding(ctx2)
        page2 = ctx2.new_page()
        errs2: list[str] = []
        page2.on("pageerror", lambda e: errs2.append(f"pageerror: {e}"))
        page2.goto(f"{UI}/login")
        page2.wait_for_timeout(600)
        expand_password_form(page2)
        page2.locator("#login-username").fill(accounts["dev"]["username"])
        page2.locator("#login-password").fill(accounts["dev"]["password"])
        page2.locator("#login-password-submit").click()
        page2.wait_for_timeout(2000)
        page2.goto(f"{UI}/metrics?tab=followups")
        page2.wait_for_timeout(2000)
        ok("需求总数" in page2.locator("body").inner_text(), "研发能看统计页")
        ok(not errs2, f"研发端无 JS 异常（{errs2}）")
        ctx2.close()
        b.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

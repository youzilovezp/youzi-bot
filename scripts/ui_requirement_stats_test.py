#!/usr/bin/env python3
"""度量页两页签的真实浏览器回归：需求统计 + 快速跟进（响应与完成时效）。

用户口径（2026-12-23）：
- 度量页拆成两个页签，两份数据不能混在一页：
  · 需求：研发处理需求的时长、测试打回次数/率、打回问题数/均值；
  · 快速跟进：任务总数/已完成/到期/逾期 + 「研发响应与完成时效」看板
    （未接受 / 平均接受耗时 / 平均完成耗时 / 平均未接受挂起 / 任务状态分布 /
    各月任务量 / 各接受人平均完成耗时 / 未接受任务挂起时长按任务）。
- 截图里的「接受」在本系统里对应「开始处理」（待处理 → 处理中），「完成」= 已关闭。

用法（隔离启动器，自带 ui_full_seed 种子）：
    bash scripts/ui_verify_isolated.sh ui_requirement_stats_test.py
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
    as_user,
    failed,
    ok,
    passed,
    reset_db as reset_db_shared,
    seed_path,
    admin_alias,
    set_accounts,
    suppress_onboarding,
)


def new_card(proj: str, req: str, dev_uid: str, title: str) -> str:
    """建需求并拿它自带的卡片（需求 : 卡片 = 1 : 1，不另外建卡）。"""
    body = api(
        f"/api/projects/{proj}/requirements", "pm", "POST",
        {"title": title, "assignee_id": dev_uid},
    )
    return body["card_id"]


def main() -> int:
    reset_db_shared()
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)
    # 建项目只有管理员能做（B1）：种子里的 "pm" 是产品角色，建不了项目
    ADMIN = admin_alias(accounts)
    dev_uid = seed["dev"]

    print("\n### 1. 造需求与卡片：一条需求打完（1 次打回）/ 一条还没开始")
    proj = api(
        "/api/projects", ADMIN, "POST", {"name": "度量验证项目", "description": "统计验证"}
    )["id"]
    # 管理员建的项目默认只有管理员和项目负责人是成员。
    # 需求归产品管，所以把产品加进项目（这正是 B1 之后的新流程：
    # 管理员立项 → 把相关人加进项目 → 各人在项目里按自己的角色干活）。
    pm_uid = api("/api/auth/me", "pm").get("user_id")
    api(f"/api/project-members/{proj}", ADMIN, "POST",
        {"user_id": pm_uid, "role": "product"})

    def mk_req(title: str) -> tuple[str, str]:
        """建需求并拿它自带的卡片 id（需求 : 卡片 = 1 : 1）。"""
        body = api(
            f"/api/projects/{proj}/requirements", "pm", "POST",
            {"title": title, "assignee_id": dev_uid},
        )
        assert body.get("card_id"), f"需求「{title}」建完没带上卡片"
        return body["id"], body["card_id"]

    req_a, card_a = mk_req("度量需求A")
    req_b, card_b = mk_req("度量需求B")

    # 需求 A：提交 2 次、打回 1 次、最后通过
    api(f"/api/commands/start-follow-up/{card_a}", "dev", "POST", {})
    api(f"/api/commands/resolve-follow-up/{card_a}", "dev", "POST", {})
    api(
        f"/api/commands/verify-follow-up/{card_a}", "qa", "POST",
        {"passed": False, "reason": "再改改"},
    )
    api(f"/api/commands/resolve-follow-up/{card_a}", "dev", "POST", {})
    api(f"/api/commands/verify-follow-up/{card_a}", "qa", "POST", {"passed": True})

    # 需求 A2：提交 1 次、不打回（还在「待确认」）
    req_a2, card_a2 = mk_req("度量需求A2")
    api(f"/api/commands/start-follow-up/{card_a2}", "dev", "POST", {})
    api(f"/api/commands/resolve-follow-up/{card_a2}", "dev", "POST", {})

    # 需求 B：还没开始
    api(f"/api/requirements/{req_a}/update", "pm", "POST", {"status": "已完成"})

    print("\n### 2. 需求统计接口 == 手算（含种子里的需求）")
    rq = api("/api/metrics/requirements", "pm")
    ok(rq["version"] == "requirement_stats_v1", "需求统计带版本号")
    ok(rq["total"] == 7, f"需求总数 = 种子 4 + 新建 3（实际 {rq['total']}）")
    # 需求 A 的卡关了 → 需求 A 也标「已完成」（卡片就是需求）；
    # 种子里那张直接关掉的卡也把它那条需求标成已完成
    ok(rq["done"] == 2 and rq["doing"] == 5, f"2 条已完成（实际 done={rq['done']} doing={rq['doing']}）")
    ok(rq["reject_count"] == 1, f"测试打回 1 次（实际 {rq['reject_count']}）")
    ok(rq["submit_count"] == 4, f"提交复验 4 次（实际 {rq['submit_count']}）")
    ok(abs(rq["reject_rate"] - 1 / 4) < 1e-3, f"打回率 25%（实际 {rq['reject_rate']}）")
    ok(rq["rejected_issue_count"] == 1, "打回问题 1 个（同一张卡只算一次）")
    ok(abs(rq["avg_rejected_issues"] - 1 / 7) < 0.01, "均值 = 1 个 ÷ 7 条需求")
    row_a = next(r for r in rq["by_requirement"] if r["id"] == req_a)
    ok(row_a["status"] == "已完成" and row_a["handle_days"] is not None, "需求 A 有处理时长")
    ok(row_a["reject_count"] == 1 and row_a["rejected_issue_count"] == 1, "需求 A 的打回数对")

    print("\n### 3. 快速跟进时效接口 == 手算（统计对象是需求）")
    st = api("/api/metrics/tasks?days=7", "pm")
    ok(st["version"] == "task_stats_v3", "任务统计带版本号")
    ok(st["total"] == 7, f"需求总数 = 种子 4 + 新建 3（实际 {st['total']}）")
    ok(st["unaccepted"] == 3, f"未接受 3 条（种子无卡需求 + 待处理卡 + 没开始的需求B，实际 {st['unaccepted']}）")
    states = {s["state"]: s["count"] for s in st["accept_states"]}
    ok(states.get("已完成") == 1, "已完成（接受过）1 条（需求 A）")
    ok(states.get("已接受未完成") == 2, "已接受未完成 2 条（种子「处理中」那张 + 需求 A2）")
    ok(states.get("已完成(未标记接受)") == 1, "已完成(未标记接受) 1 条（种子里直接关掉的）")
    ok(states.get("未接受") == 3, "未接受 3 条")
    ok(sum(states.values()) == st["total"], "四类加起来 = 需求总数")
    ok(st["avg_accept_hours"] is not None, "平均接受耗时有值")
    ok(st["avg_complete_hours"] is not None, "平均完成耗时有值")
    ok(st["avg_unaccepted_pending_hours"] is not None, "平均未接受挂起有值")
    ok(len(st["monthly"]) >= 1, "各月需求量有数据")
    ok(any(t["title"] == "度量需求B" for t in st["unaccepted_tasks"]), "未接受列表里有没开始的需求B")
    dev_row = next(m for m in st["by_assignee"] if m["user_id"] == dev_uid)
    ok("avg_complete_hours" in dev_row, "成员统计里带平均完成耗时")

    print("\n### 4. 浏览器：/metrics 默认落「需求」页签")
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

        as_user(page, "pm", "/metrics", accounts=accounts)
        page.wait_for_timeout(1600)
        body = page.locator("body").inner_text()

        for title in ("需求总数", "平均处理时长", "测试打回", "打回问题", "各需求统计"):
            ok(title in body, f"需求页签有「{title}」")
        ok("度量需求A" in body and "度量需求B" in body, "需求统计表列出两条需求")
        ok(str(rq["total"]) in body, f"界面需求总数 = 接口值（{rq['total']}）")
        ok("25%" in body, "打回率 25% 显示出来了")
        ok("平均接受耗时" not in body, "需求页签不混入快速跟进的时效统计")

        print("\n### 5. 点「快速跟进」页签：时效统计与接口一致")
        page.locator('.yz-tabs__trigger:has-text("快速跟进")').click()
        page.wait_for_timeout(1600)
        ok("tab=followups" in page.url, f"页签写进 URL（{page.url}）")
        body = page.locator("body").inner_text()
        for title in (
            "需求总数",
            "已完成",
            "未接受",
            "平均接受耗时",
            "平均完成耗时",
            "平均未接受挂起",
            "需求状态分布",
            "各月需求量",
            "各成员需求统计",
            "未接受需求挂起时长",
        ):
            ok(title in body, f"快速跟进页签有「{title}」")
        ok("度量需求A" not in body, "快速跟进页签里没有需求统计的内容")
        ok(str(st["total"]) in body, f"界面需求总数 = 接口值（{st['total']}）")
        ok(str(st["unaccepted"]) in body, f"界面未接受 = 接口值（{st['unaccepted']}）")
        ok("度量需求B" in body, "未接受需求列表里有「度量需求B」")
        ok("已接受未完成" in body and "已完成(未标记接受)" in body, "需求状态分布四类都在")
        ok("验收打回" in body, "页签写明了验收打回卡片不计入的例外")

        print("\n### 6. 刷新后还停在同一个页签")
        page.reload()
        page.wait_for_timeout(1600)
        ok("需求总数" in page.locator("body").inner_text(), "刷新后仍在快速跟进页签")
        ok("tab=followups" in page.url, "URL 里的页签参数保留")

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

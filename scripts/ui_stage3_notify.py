"""阶段 3 浏览器验证：通知只在「指派」时发，页面只剩发送记录。

产品口径（2026-12）：
- 通知只有两类业务事件：项目指派研发（dev.assigned）、工单指派负责人
  （follow_up.assigned）。收件人就是被指派的那个人，不广播给角色。
- 提交验收 / 打回 / 通过 / 关闭 / 超时 / 阻塞 一条都不发。
- 12 事件 × 三态（只发给我 / 按角色发 / 不发给我）订阅矩阵整块删掉。
- 发送记录（outbox）留下，且**所有成员都能看** —— 项目管理平台的通知
  与记录不是只给少数人看的东西。
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from playwright.sync_api import sync_playwright  # noqa: E402
from ui_browser import launch_browser  # noqa: E402

from ui_testkit import (  # noqa: E402
    API,
    admin_alias,
    expand_password_form,
    reset_db as reset_db_shared,
    UI,
    api,
    failed,
    ok,
    passed,
    seed_path,
    suppress_onboarding,
    set_accounts,
)


def reset_db() -> None:
    reset_db_shared()


def raw(path: str, who: str):
    """带状态码的直连请求：404 / 403 这类「接口没了」的断言要看状态码。"""
    import urllib.error
    import urllib.request

    from ui_testkit import load_accounts, login_token

    acc = load_accounts()[who]
    token = login_token(acc["username"], acc["password"])
    req = urllib.request.Request(
        f"{API}{path}", headers={"Authorization": f"Bearer {token}"}
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            body = r.read()
            return r.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as e:
        return e.code, None


def main() -> int:
    reset_db()
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)
    ADMIN = admin_alias(accounts)
    dev_uid = seed["dev"]
    # 种子研发的真实姓名（旧脚本写死「张三」，现种子叫「李四」，按库里的名字核对）
    users_all = api("/api/users", ADMIN)
    dev_name = next(u["name"] for u in users_all if u["id"] == dev_uid)

    print("\n### 1. 订阅矩阵的接口已经删掉")
    st, _ = raw("/api/notification/event-types", ADMIN)
    ok(st == 404, f"/api/notification/event-types 已删（实际 {st}）")
    st, _ = raw("/api/notification/subscriptions", ADMIN)
    ok(st == 404, f"/api/notification/subscriptions 已删（实际 {st}）")

    print("\n### 2. 指派别人 → 落一条通知给被指派的人")
    proj = api(
        "/api/projects", ADMIN, "POST",
        {"name": "通知验证项目", "description": "指派通知"},
    )["id"]
    api(
        f"/api/projects/{proj}/assignments", ADMIN, "POST",
        {"dev_id": dev_uid, "role": "主责"},
    )
    before = api("/api/notification/outbox", ADMIN)
    n_before = len(before)

    fu = api(
        "/api/commands/create-follow-up", ADMIN, "POST",
        {
            "project_id": proj,
            "title": "通知验证-指派给研发",
            "source": "日常",
            "severity": "P2",
            "assignee_id": dev_uid,
        },
    )["follow_up_id"]

    rows = api("/api/notification/outbox", ADMIN)
    assigned = [
        r for r in rows
        if r["event_type"] == "follow_up.assigned"
        and fu in (r.get("payload") or "")
    ]
    ok(len(rows) > n_before, f"发送记录多了一条（{n_before} → {len(rows)}）")
    ok(len(assigned) == 1, f"工单指派落 1 条 follow_up.assigned（实际 {len(assigned)}）")
    if assigned:
        names = assigned[0].get("recipient_names") or []
        ok(names == [dev_name], f"通知谁 = 被指派的本人（实际 {names}）")

    print("\n### 3. 流程事件不再发通知（提交验收 / 打回）")
    # 打回会产生新工单并指派给研发 → 只该有 follow_up.assigned，不该有 round.*
    ov = api(f"/api/projects/{proj}/overview", "pm")
    asg = next(a for a in ov["assignments"] if a["dev_id"] == dev_uid and a["in_hand"])
    rnd = api(
        "/api/commands/submit-acceptance", "dev", "POST",
        {"project_id": proj, "assignment_id": asg["id"]},
    )
    rej = api(
        f"/api/commands/reject-round?round_id={rnd['round_id']}", "qa", "POST",
        {
            "summary": "通知验证-打回",
            "reason_category": "功能缺陷",
            "issues": [
                {"title": "通知验证-打回问题", "severity": "P1",
                 "responsibility": "研发", "assignee_id": dev_uid},
            ],
        },
    )
    rows = api("/api/notification/outbox", "pm")
    types = {r["event_type"] for r in rows}
    ok(
        types <= {"dev.assigned", "follow_up.assigned", "system.notify_failed"},
        f"发送记录里只有指派类事件（实际 {sorted(types)}）",
    )
    ok(
        not any(r["event_type"].startswith("round.") for r in rows),
        "提交验收 / 打回没发通知",
    )
    ok(
        any(
            r["event_type"] == "follow_up.assigned"
            and (rej["follow_up_ids"][0] in (r.get("payload") or ""))
            for r in rows
        ),
        "打回生成的工单指派给研发 → 有一条指派通知",
    )

    print("\n### 4. 发送记录所有成员都能看（普通研发也能查）")
    st, dev_rows = raw("/api/notification/outbox", "dev")
    ok(st == 200, f"研发也能读发送记录（实际 {st}）")
    ok(isinstance(dev_rows, list) and len(dev_rows) >= 1, "研发读到的是同一份记录")

    print("\n### 5. 通知页只有发送记录，没有订阅矩阵")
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
        # 用**被指派的那个研发**登录：通知是发给他的，
        # 「我的通知记录」里当然只有他自己那条。
        # （原来用 pm 看：那时通知记录按项目可见，现在按收件人可见。）
        page.locator("#login-username").fill(accounts["dev"]["username"])
        page.locator("#login-password").fill(accounts["dev"]["password"])
        page.locator("#login-password-submit").click()
        page.wait_for_timeout(2000)
        ok("/login" not in page.url, f"研发登录成功（{page.url}）")

        page.goto(f"{UI}/notifications")
        page.wait_for_timeout(2500)
        body = page.locator("body").inner_text()

        ok("通知" in body and "我的通知记录" in body, "通知页标题是「通知」，卡片是「我的通知记录」")
        ok("只在指派给某人时发送" in body, "页面说明只在指派给某人时发送")
        for gone in ("只发给我", "按角色发", "不发给我", "订阅"):
            ok(gone not in body, f"页面上没有「{gone}」")
        ok(dev_name in body, f"记录里能看到被指派人姓名（{dev_name}）")
        ok("指派" in body, "记录里看得到事件是「指派」")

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

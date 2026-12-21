"""验收 SLA 超时升级：接口超时标记 + UI 超时标签 + 手动触发升级 + outbox 通知。

隔离跑时需要 API 带 ACCEPTANCE_SLA_HOURS=0（否则刚提交的待验收轮次不到 24h，
不会超时）。scripts/ui_verify_isolated.sh 见到本脚本会自动注入这个值，
直接跑即可：

    bash scripts/ui_verify_isolated.sh ui_test_sla.py

手工起 API 时才需要自己加：ACCEPTANCE_SLA_HOURS=0 ...
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from playwright.sync_api import sync_playwright  # noqa: E402

from ui_testkit import (  # noqa: E402
    UI,
    api,
    as_user,
    failed,
    ok,
    passed,
    seed_path,
    set_accounts,
)


def main() -> int:
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)
    project_id = seed["project"]
    round_pending = seed["round_pending"]

    print("\n### 1. 接口：超时标记")
    rounds = api("/api/rounds?filter=pending", "qa")
    pending = next((r for r in rounds if r["id"] == round_pending), None)
    ok(pending is not None, "待验收轮次在 /api/rounds 里")
    ok(
        bool(pending and pending.get("is_overdue")),
        f"待验收轮次带 is_overdue=True（实际 {pending and pending.get('is_overdue')}）",
    )
    proj_rounds = api(f"/api/projects/{project_id}/rounds", "qa")
    pr = next((r for r in proj_rounds if r["id"] == round_pending), None)
    ok(bool(pr and pr.get("is_overdue")), "项目轮次接口也带 is_overdue=True")
    # 终态轮次不算超时
    terminal = [r for r in proj_rounds if r["result"] != "待验收"]
    ok(
        all(r.get("is_overdue") is False for r in terminal),
        "终态轮次 is_overdue=False（不催已判完的轮次）",
    )

    print("\n### 2. 事件目录：新增「验收超时」可订阅")
    types = api("/api/notification/event-types", "qa")
    spec = next((t for t in types if t["key"] == "round.sla_overdue"), None)
    ok(spec is not None, "event-types 里有 round.sla_overdue")
    ok(bool(spec and spec.get("label")) and bool(spec and spec.get("description")),
       "验收超时事件有中文名与说明")

    print("\n### 3. 手动触发升级（仅 lead）+ 幂等")
    r = api("/api/commands/escalate-overdue", "lead", "POST")
    ok(r.get("count", 0) >= 1, f"lead 触发升级成功（count={r.get('count')}）")
    ok(round_pending in (r.get("escalated") or []), "被升级的轮次里包含待验收轮次")
    r2 = api("/api/commands/escalate-overdue", "lead", "POST")
    ok(r2.get("count") == 0, f"再点一次不重复升级（count={r2.get('count')}）")

    outbox = api("/api/notification/outbox?event_type=round.sla_overdue", "lead")
    ok(len(outbox) >= 1, f"outbox 有 round.sla_overdue 记录（{len(outbox)} 条）")
    first = outbox[0] if outbox else {}
    ok(first.get("event_label") == "验收超时", f"outbox 事件中文名（{first.get('event_label')}）")
    body = first.get("body") or ""
    ok("第" in body and "轮" in body, f"通知正文说清轮次：{body[:60]!r}")

    print("\n### 4. UI：验收页与项目详情的待验收行显示「已超时」")
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errs: list[str] = []
        page.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        as_user(page, "qa", "/acceptance")
        page.wait_for_timeout(1200)
        row = page.locator(".vxe-body--row").filter(has_text="待验收").first
        ok(row.count() >= 1, "验收页有待验收行")
        ok("已超时" in row.inner_text(), "待验收行显示「已超时」标签")

        page.goto(f"{UI}/projects/{project_id}?tab=rounds")
        page.wait_for_timeout(1500)
        prow = page.locator(".vxe-body--row").filter(has_text="待验收").first
        ok(prow.count() >= 1, "项目详情轮次表有待验收行")
        ok("已超时" in prow.inner_text(), "项目详情轮次表的待验收行也显示「已超时」")

        ok(not [e for e in errs if "401" not in e],
           f"页面无 JS 异常（{[e for e in errs if '401' not in e]}）")
        ctx.close()
        b.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

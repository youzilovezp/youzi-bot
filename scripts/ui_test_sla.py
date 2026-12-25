"""验收 SLA 超时标记：接口 is_overdue + UI「已超时」标签。

（2026-12：超时不再升级成通知，通知只在指派时发给被指派的人，
所以手动触发升级与 outbox 那两段已删。）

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
from ui_browser import launch_browser  # noqa: E402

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

    print("\n### 2. UI：验收页与项目详情的待验收行显示「已超时」")
    with sync_playwright() as p:
        b = launch_browser(p)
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

        # 项目详情里的「验收轮次」Tab 已经移除了（项目详情只剩概览与需求两个 Tab），
        # 轮次表在「验收」页 —— 上面已经验过那一页显示「已超时」。
        # 这里改成验「老链接会归一到概览」，不再找一个已经不存在的 Tab。
        page.goto(f"{UI}/projects/{project_id}?tab=rounds")
        page.wait_for_timeout(1500)
        ok("tab=overview" in page.url,
           f"项目详情的老链接 ?tab=rounds 归一到概览（{page.url}）")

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

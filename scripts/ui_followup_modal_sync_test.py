"""回归：弹窗里执行状态流转后，弹窗状态与动作必须立刻刷新。

修的是 P1-1：之前 FollowUpModal.act() 成功后只 emit('changed')，
父级 reload 列表但不更新 currentItem —— 弹窗里的状态药丸和动作按钮仍是旧值，
用户以为没生效再点一次，触发服务端 409。
"""

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import api, as_user, failed, ok, passed, seed_path, set_accounts  # noqa: E402


def main() -> int:
    seed = json.load(open(seed_path()))
    set_accounts(seed["accounts"])

    rows = api("/api/follow-ups", "lead") or []
    target = next((r for r in rows if r["status"] == "处理中"), None)
    if not target:
        print("跳过：种子里没有「处理中」工单")
        return 0

    with sync_playwright() as p:
        browser = launch_browser(p)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "console",
            lambda m: errors.append(m.text[:160])
            if m.type == "error" and "401" not in m.text
            else None,
        )

        as_user(page, "dev", "/board?view=board")
        card = page.locator(f'.bl-card[data-fid="{target["id"]}"]')
        page.wait_for_selector(f'.bl-card[data-fid="{target["id"]}"]', timeout=15000)
        ok(card.count() == 1, "看板找到处理中工单卡片")

        card.locator(".bl-card-title").click()
        page.wait_for_selector(".fu-modal", timeout=8000)
        ok("处理中" in page.locator(".fu-status").inner_text(), "弹窗打开时状态为「处理中」")
        before_events = page.locator(".fu-event").count()

        page.locator('.fu-foot button:has-text("提交复验")').click()
        page.wait_for_function(
            """() => (document.querySelector('.fu-status')?.innerText || '').includes('待确认')""",
            timeout=8000,
        )
        ok("待确认" in page.locator(".fu-status").inner_text(), "弹窗状态药丸刷新为「待确认」")

        btns = [t.strip() for t in page.locator(".fu-foot button").all_inner_texts()]
        ok(
            any("通过" in t for t in btns) and any("不通过" in t for t in btns),
            f"弹窗动作按钮刷新为通过/不通过（{btns}）",
        )
        ok(not any("提交复验" in t for t in btns), "弹窗不再停留在旧的「提交复验」按钮")

        page.wait_for_timeout(500)
        after_events = page.locator(".fu-event").count()
        ok(after_events > before_events, f"时间线刷新出流转事件（{before_events} → {after_events}）")
        ok(not errors, f"无控制台错误（{errors[:2]}）")

        try:
            api(
                f"/api/commands/undo-follow-up/{target['id']}",
                "lead",
                method="POST",
                body={"reason": "弹窗同步回归后恢复种子状态"},
            )
        except Exception:
            pass
        browser.close()

    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for name in failed:
        print(f"  - {name}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

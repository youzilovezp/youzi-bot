#!/usr/bin/env python3
"""阶段 8 补充验证：看板移动可逆（撤销上一次状态变更）。

对应补充需求「看板移动要可逆」。断言：
- 列表接口给出 can_undo / undo_target_status / undo_actor_name
- 界面上有「撤销」按钮（执行者本人能看到）
- 理由必填（不填不能提交）
- 撤销真的把状态退回去（后端也确认，不只看界面）
- 撤销留痕：时间线有「撤销」事件
- 别人看不到自己的撤销按钮（不能撤销别人的动作）
- lead 能撤销别人的

真实浏览器（Chromium）点击，不用接口代替。
"""

from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ui_testkit import api, as_user, load_accounts, ok as check, seed_path  # noqa: E402


def seed_ids() -> dict:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    import json

    with open(seed_path()) as f:
        return json.load(f)


def main() -> int:
    data = seed_ids()
    accounts = load_accounts()
    fu_pending = data["followups"]["pending"]
    fu_in_progress = data["followups"]["in_progress"]

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---------------------------------------------------------- 列表字段
        print("\n== 1. 列表接口给出撤销信息 ==")
        rows = api("/api/follow-ups", "pm")
        row = next((r for r in rows if r["id"] == fu_pending), None)
        check(row is not None, "种子工单在列表里")
        if row:
            check("can_undo" in row, "列表返回 can_undo 字段")
            check("undo_target_status" in row, "列表返回 undo_target_status 字段")
            check("undo_actor_name" in row, "列表返回 undo_actor_name 字段")

        # ---------------------------------------------------------- 研发视角
        print("\n== 2. 研发能看到「撤销」按钮 ==")
        # 种子里那几条工单是直接造的，没有状态审计可撤销。
        # 先让研发真的动一次（开始处理），才有「上一次移动」可撤。
        moved = api(
            f"/api/commands/start-follow-up/{fu_pending}", "dev", method="POST", body={}
        )
        check(bool(moved), f"研发先做了一次移动（开始处理）")

        as_user(page, "dev", "/board?view=board")
        page.wait_for_timeout(1200)
        card = page.locator(f'.bl-card[data-fid="{fu_pending}"]')
        check(card.count() > 0, f"看板上找到工单卡片（{fu_pending[:8]}）")
        undo_btn = card.locator("button", has_text="撤销")
        check(undo_btn.count() > 0, "卡片上有「撤销」按钮（研发本人做的移动）")

        # ---------------------------------------------------------- 理由必填
        print("\n== 3. 撤销必须填理由 ==")
        undo_btn.first.click()
        page.wait_for_timeout(600)
        modal = page.locator(".n-modal", has_text="撤销上一次移动")
        check(modal.count() > 0, "打开撤销弹窗")
        check(page.locator("#undo-reason").count() > 0, "弹窗有理由输入框")
        # 直接点确认（不填理由）
        page.locator(".n-modal button", has_text="确认撤销").first.click()
        page.wait_for_timeout(700)
        err = page.locator(".n-modal .field-error")
        check(
            err.count() > 0
            and (
                "理由" in err.first.inner_text()
                or "原因" in err.first.inner_text()
                or "为什么" in err.first.inner_text()
                or "必填" in err.first.inner_text()
            ),
            "不填理由报错",
        )

        # ---------------------------------------------------------- 真的撤销
        print("\n== 4. 撤销真的退回原状态 ==")
        before = api("/api/follow-ups", "pm")
        before_status = next(r["status"] for r in before if r["id"] == fu_pending)
        page.locator("#undo-reason").fill("浏览器回归：拖错了列")
        page.locator(".n-modal button", has_text="确认撤销").first.click()
        page.wait_for_timeout(1500)
        after = api("/api/follow-ups", "pm")
        after_row = next(r for r in after if r["id"] == fu_pending)
        check(
            after_row["status"] != before_status,
            f"撤销后状态真的退了：{before_status} → {after_row['status']}",
        )
        # 撤销后卡片应该换列：找不到「撤销」按钮了（因为那是刚被撤掉的那次）
        page.wait_for_timeout(800)
        card2 = page.locator(f'.bl-card[data-fid="{fu_pending}"]')
        check(card2.count() > 0, "撤销后卡片仍在看板上")

        # ---------------------------------------------------------- 留痕
        print("\n== 5. 撤销留痕 ==")
        evs = api(f"/api/follow-ups/{fu_pending}/events", "pm")
        undo_events = [e for e in evs if e["type"] == "撤销"]
        check(len(undo_events) >= 1, f"时间线有「撤销」事件（{len(undo_events)} 条）")
        check(
            any("浏览器回归" in (e.get("payload") or "") for e in undo_events),
            "撤销事件里带上了理由",
        )

        # ---------------------------------------------------------- 别人不能撤
        print("\n== 6. 别人看不到撤销按钮 ==")
        as_user(page, "qa", "/board?view=board")
        page.wait_for_timeout(1200)
        qa_card = page.locator(f'.bl-card[data-fid="{fu_in_progress}"]')
        if qa_card.count() > 0:
            qa_undo = qa_card.locator("button", has_text="撤销")
            check(qa_undo.count() == 0, "非执行者看不到「撤销」按钮")
        else:
            check(False, "找到 in_progress 工单卡片")

        # ---------------------------------------------------------- lead 能撤别人的
        print("\n== 7. lead 能撤销别人的 ==")
        as_user(page, "lead", "/board?view=board")
        page.wait_for_timeout(1200)
        lead_card = page.locator(f'.bl-card[data-fid="{fu_in_progress}"]')
        lead_undo = lead_card.locator("button", has_text="撤销")
        check(lead_undo.count() > 0, "lead 能看到别人的「撤销」按钮")
        if lead_undo.count() > 0:
            lead_undo.first.click()
            page.wait_for_timeout(600)
            page.locator("#undo-reason").fill("lead 撤销：状态填错了")
            page.locator(".n-modal button", has_text="确认撤销").first.click()
            page.wait_for_timeout(1500)
            after2 = api("/api/follow-ups", "pm")
            st = next(r["status"] for r in after2 if r["id"] == fu_in_progress)
            check(st != "处理中", f"lead 撤销后状态变了（现在是「{st}」）")

        check(not errors, f"页面无 JS 异常（{errors}）")

        browser.close()

    import ui_testkit

    print("\n" + "=" * 60)
    print(f"通过 {len(ui_testkit.passed)} / 失败 {len(ui_testkit.failed)}")
    for f in ui_testkit.failed:
        print(f"  ❌ {f}")
    return 1 if ui_testkit.failed else 0


if __name__ == "__main__":
    sys.exit(main())

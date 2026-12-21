"""快速跟进看板：自定义泳道（按负责人 / 严重度 / 来源分组）。

验证：
- 默认不分组（4 列）；选「按严重度」→ 每档一条泳道、每条泳道 4 列、写进 URL
- 泳道内拖拽改状态生效（接口状态随之变）
- 跨泳道不能拖（状态不变）
- 切回不分组 / 刷新后泳道保持
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from playwright.sync_api import sync_playwright  # noqa: E402

from ui_testkit import (  # noqa: E402

    api,
    as_user,
    failed,
    ok,
    passed,
    seed_path,
    set_accounts,
)


def pick_lane(page, label: str) -> None:
    page.locator(
        '[aria-label="按泳道分组"], [aria-label="分组方式"], [aria-label="看板分组方式"]'
    ).click()
    page.wait_for_timeout(350)
    page.locator(".n-base-select-option", has_text=label).first.click()
    page.wait_for_timeout(800)


def drag_card(page, lane: str, src_col: str, dst_col: str):
    """把某条泳道里 src_col 列的第一张卡拖到该泳道 dst_col 列。"""
    src = page.locator(f'[data-lane="{lane}"] [data-col="{src_col}"] .card').first
    if src.count() == 0:
        return None
    fid = src.get_attribute("data-fid")
    a = src.bounding_box()
    b = page.locator(f'[data-lane="{lane}"] [data-col="{dst_col}"]').bounding_box()
    if not a or not b:
        return None
    sy = a["y"] + min(20, a["height"] / 2)
    page.mouse.move(a["x"] + a["width"] / 2, sy)
    page.mouse.down()
    for i in range(1, 25):
        page.mouse.move(
            a["x"] + a["width"] / 2
            + (b["x"] + b["width"] / 2 - a["x"] - a["width"] / 2) * i / 24,
            sy,
        )
        page.wait_for_timeout(20)
    page.mouse.up()
    return fid


def main() -> int:
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)

    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errs: list[str] = []
        page.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        print("\n### 1. 默认不分组")
        as_user(page, "admin", "/follow-ups?view=board")
        page.wait_for_timeout(1200)
        ok(page.locator("[data-col]").count() == 4, "默认不分组：4 列")
        ok(page.locator("[data-lane]").count() == 0, "默认没有泳道分组")

        print("\n### 2. 按严重度分泳道")
        pick_lane(page, "按严重度")
        ok("lane=severity" in page.url, f"泳道写进 URL（{page.url}）")
        lanes = page.locator("[data-lane]").evaluate_all(
            "els => els.map(e => e.dataset.lane)"
        )
        ok(lanes == ["P0", "P1", "P2"], f"按严重度分 3 条泳道且按 P0→P2 排（{lanes}）")
        ok(page.locator("[data-col]").count() == 12, "3 条泳道 × 4 列 = 12 列")
        ok(
            page.locator('[data-lane="P0"] [data-col="待处理"] .card').count() == 1,
            "P0 泳道待处理有 1 张卡",
        )
        ok(
            page.locator('[data-lane="P1"] [data-col="已关闭"] .card').count() >= 1,
            "P1 泳道已关闭有卡",
        )
        ok(
            page.locator('[data-lane="P2"] [data-col="处理中"] .card').count() >= 1,
            "P2 泳道处理中有卡",
        )

        print("\n### 3. 泳道内拖拽改状态")
        fid = drag_card(page, "P0", "待处理", "处理中")
        ok(fid is not None, "P0 泳道待处理有卡可拖")
        page.wait_for_timeout(1500)
        rows = api("/api/follow-ups", "admin")
        item = next((r for r in rows if r["id"] == fid), None)
        ok(item is not None and item["status"] == "处理中", f"拖拽改状态成功（{item and item['status']}）")
        lane_after = page.evaluate(
            """(fid) => document.querySelector(`.card[data-fid='${fid}']`)?.closest('[data-lane]')?.dataset?.lane || ''""",
            fid,
        )
        ok(lane_after == "P0", f"拖后仍在 P0 泳道（{lane_after}）")

        print("\n### 4. 跨泳道不可拖")
        fid2 = page.locator('[data-lane="P0"] [data-col="处理中"] .card').first.get_attribute("data-fid")
        src = page.locator(f'[data-lane="P0"] [data-col="处理中"] .card').first
        a = src.bounding_box()
        b2 = page.locator('[data-lane="P1"] [data-col="待处理"]').bounding_box()
        sy = a["y"] + min(20, a["height"] / 2)
        page.mouse.move(a["x"] + a["width"] / 2, sy)
        page.mouse.down()
        for i in range(1, 25):
            page.mouse.move(
                a["x"] + a["width"] / 2
                + (b2["x"] + b2["width"] / 2 - a["x"] - a["width"] / 2) * i / 24,
                a["y"] + (b2["y"] + 40 - a["y"]) * i / 24,
            )
            page.wait_for_timeout(20)
        page.mouse.up()
        page.wait_for_timeout(1200)
        rows2 = api("/api/follow-ups", "admin")
        item2 = next((r for r in rows2 if r["id"] == fid2), None)
        ok(item2 is not None and item2["status"] == "处理中", "跨泳道拖拽不生效（状态没被改）")
        lane2 = page.evaluate(
            """(fid) => document.querySelector(`.card[data-fid='${fid}']`)?.closest('[data-lane]')?.dataset?.lane || ''""",
            fid2,
        )
        ok(lane2 == "P0", f"卡片仍在原泳道（{lane2}）")
        # 拒绝时必须说清楚为什么：否则卡片「弹回去」，用户只当是系统抽风。
        toast_txt = " ".join(
            page.locator(".n-message, .n-notification").all_inner_texts()
        )
        ok(
            "不能" in toast_txt and ("拖动" in toast_txt or "拖" in toast_txt),
            f"跨泳道被拒时给出提示（实际 {toast_txt!r}）",
        )

        print("\n### 5. 刷新保持 / 切回不分组")
        page.reload()
        page.wait_for_timeout(1500)
        lanes_after_reload = page.locator("[data-lane]").evaluate_all(
            "els => els.map(e => e.dataset.lane)"
        )
        ok(lanes_after_reload == ["P0", "P1", "P2"], "刷新后仍是按严重度泳道")
        pick_lane(page, "不分组")
        ok("lane=" not in page.url or "lane=severity" not in page.url, f"切回不分组后 URL 去掉 lane（{page.url}）")
        ok(page.locator("[data-col]").count() == 4, "切回不分组：4 列")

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

#!/usr/bin/env python3
"""看板新建卡片：日常来源创建 → 不弹窗直接落看板 → 后端落库可核对。

用法（隔离栈）：
    bash scripts/ui_verify_isolated.sh ui_create_follow_up_test.py
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from playwright.sync_api import sync_playwright  # noqa: E402
from ui_browser import launch_browser  # noqa: E402

from ui_testkit import api, as_user, failed, ok, passed, select_text  # noqa: E402


def toast_text(page) -> str:
    return " | ".join(m.inner_text().replace("\n", " ") for m in page.locator("li.yz-toast").all())


def main() -> int:
    title = f"新建日常工单-{int(time.time()) % 100000}"
    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errs: list[str] = []
        page.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        # 看板列底部的「＋ 添加卡片」是建工单入口（工单页已并进 /board）
        as_user(page, "lead", "/board")
        page.locator("button", has_text="添加卡片").first.click()
        page.wait_for_timeout(500)
        ok(page.locator('[role=dialog]').count() >= 1, "点「添加卡片」打开弹窗")
        ok("新建卡片" in page.locator('[role=dialog]').inner_text(), "弹窗标题正确")

        # 需求标题 / 所属项目 / 负责人三项必选。
        # 2026-12-24 需求与卡片 1:1 之后不再有「所属需求」这一项 ——
        # 填的标题就是需求标题，建卡时自动生成它那张卡片。
        req_labels = [
            t.strip() for t in page.locator('[role=dialog] .yz-field-label--required').all_inner_texts()
        ]
        for must in ("需求标题", "所属项目", "负责人"):
            ok(must in req_labels, f"「{must}」标为必选")
        ok(
            "所属需求" not in req_labels,
            "不再有「所属需求」必选项（卡片就是需求本身）",
        )
        ok("（可选）" not in page.locator('[role=dialog]').inner_text(), "弹窗不再有（可选）字样")
        assignee_text = select_text(page.locator('[role="combobox"][aria-label="新建卡片负责人"]'))
        ok("李总" in assignee_text, f"负责人默认是当前登录人自己（{assignee_text.strip()}）")

        # 空标题校验
        page.locator('[role=dialog] button', has_text="建好卡片").first.click()
        page.wait_for_timeout(300)
        ok("标题不能为空" in page.locator('[role=dialog]').inner_text(), "空标题就地提示错误")

        page.locator("#create-fu-title").fill(title)
        page.locator("#create-fu-detail").fill("UI 新建链路验证")
        page.locator('[role=dialog] button', has_text="建好卡片").first.click()
        page.wait_for_timeout(1800)

        ok("已创建卡片" in toast_text(page), f"创建成功提示（{toast_text(page)}）")
        ok(
            page.locator(".fu-modal:visible").count() == 0,
            "建好卡片后不自动弹详情弹窗",
        )
        ok(
            page.locator(".bl-card", has_text=title).count() >= 1,
            "新卡片直接落在看板上",
        )

        rows = api("/api/follow-ups", "lead") or []
        got = next((r for r in rows if r["title"] == title), None)
        ok(got is not None, "新工单出现在后端列表")
        if got:
            ok(got["code"].startswith("TSK "), f"日常来源短码前缀 TSK（{got['code']}）")
            ok(got["status"] == "待处理", "初始状态为待处理")
            ok(got["source"] == "日常", "来源记录为日常")
            ok(got["responsibility"] is None, "日常入口不填业绩责任归属")
            events = api(f"/api/follow-ups/{got['id']}/events", "lead") or []
            ok(
                any(e.get("type") == "状态转移" for e in events),
                "写入初始状态转移事件",
            )

        ok(not [e for e in errs if "401" not in e], f"页面无 JS 异常（{[e for e in errs if '401' not in e]}）")
        ctx.close()
        b.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""截止日期与逾期判定回归（复现：选今天也显示逾期 / 日历英文 / 徽标竖排）。

复现场景：
  1. 之前选「今天」当截止日期存的是 00:00，到了中午就已经算逾期 →「一直显示逾期」；
  2. 日期选择器是英文（Dec 2026 / Su Mo Tu），用户容易误点过去日期；
  3. 选过去日期不确认直接存库；「已逾期」三个字被挤成竖排两行。

用法（隔离栈）：
    bash scripts/ui_verify_isolated.sh ui_due_date_test.py
"""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from playwright.sync_api import sync_playwright  # noqa: E402
from ui_browser import launch_browser  # noqa: E402

from ui_testkit import (  # noqa: E402
    UI,
    api,
    as_user,
    failed,
    admin_alias,
    load_accounts,
    ok,
    passed,
    set_accounts,
    suppress_onboarding,
)


def open_first_detail(page, project_id: str) -> None:
    page.goto(f"{UI}/board?project={project_id}&view=board")
    page.wait_for_timeout(2000)
    page.locator(".bl-card .bl-card-title").first.click()
    page.wait_for_selector(".fu-modal", timeout=8000)
    page.wait_for_timeout(800)


def pick_day(page, day: int) -> None:
    """在打开的日期面板里点当月某一天。

    2026-12-30：naive-ui 的日期格换成 Reka 的 CalendarCellTrigger
    （`[data-reka-calendar-cell-trigger]`，带 `data-value='YYYY-MM-DD'`）。
    相邻月的天带 `data-outside-view`，要排除掉，否则点 1 号可能点到上个月的 1 号。
    """
    cells = page.locator(
        "[data-reka-calendar-cell-trigger]:not([data-outside-view])"
    )
    for i in range(cells.count()):
        txt = (cells.nth(i).inner_text() or "").strip()
        if txt == str(day):
            cells.nth(i).click()
            return
    raise RuntimeError(f"日期面板里找不到 {day} 号")


def main() -> int:
    accounts = load_accounts()
    set_accounts(accounts)
    ADMIN = admin_alias(accounts)
    suffix = str(int(time.time()))[-6:]

    pid = api("/api/projects", ADMIN, "POST", {"name": f"截止日期回归项目-{suffix}"})["id"]
    # 建卡用管理员：项目是管理员建的，管理员是项目成员。
    fu = api(
        "/api/commands/create-follow-up",
        ADMIN,
        "POST",
        {"title": "测试截止日", "project_id": pid},
    )["follow_up_id"]

    now = datetime.now()
    today_day = now.day
    past_day = today_day - 2 if today_day > 2 else None

    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        suppress_onboarding(page)
        errs: list[str] = []
        page.on(
            "console",
            lambda m: errs.append(m.text[:160])
            if m.type == "error" and "401" not in m.text
            else None,
        )
        page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        as_user(page, "pm", f"/board?project={pid}&view=board", accounts=accounts)
        open_first_detail(page, pid)

        # ---- 1. 日历是中文 ----
        print("\n### 1. 截止日期面板是中文，不是英文")
        page.locator(".fu-due .yz-date__trigger").click()
        page.wait_for_timeout(600)
        panel = page.locator(".yz-date__pop").first
        ptext = panel.inner_text()
        ok("年" in ptext and "月" in ptext, f"日历标题是中文年月（{ptext.splitlines()[0] if ptext else ''}）")
        ok("Clear" not in ptext and "Now" not in ptext and "Dec " not in ptext, "日历里没有 Clear/Now/Dec 英文")

        # ---- 1b. 面板有自己的宽度，不铺满视口 ----
        # 之前 Reka 的 --reka-popover-content-available-width 在弹窗内取到的是「视口宽」
        # （弹窗是 fixed 全屏容器），.yz-pop 的 min-width 被撑成整屏，日历盖住整个页面。
        print("\n### 1b. 日历面板有独立宽度，不铺满视口")
        box = panel.bounding_box() or {}
        vw = page.viewport_size["width"]
        ok(0 < box.get("width", 0) <= vw * 0.6,
           f"日历面板宽度是视口的一半以内（{box.get('width')} / {vw}）")
        ok(box.get("x", 0) >= -2 and box.get("x", 0) + box.get("width", 0) <= vw + 2,
           "日历面板完整落在视口内")

        # ---- 1c. 面板收在弹窗里，不伸出去，也不压标题 ----
        # 日历在工单详情弹窗里展开：浮层默认 portal 到 body 是 fixed 的，
        # 会盖住弹窗标题和字段。现在 teleport 进弹窗并按弹窗定位，
        # 面板完整落在弹窗内，且不压弹窗标题区。
        print("\n### 1c. 日历面板收在弹窗内，不盖弹窗标题")
        modal = page.locator(".yz-modal").first
        mbox = modal.bounding_box() or {}
        head = page.locator(".yz-modal .yz-modal__head").first
        hbox = head.bounding_box() if head.count() else None
        ok(
            mbox.get("x", 0) - 2 <= box.get("x", 0)
            and box.get("x", 0) + box.get("width", 0) <= mbox.get("x", 0) + mbox.get("width", 0) + 2,
            "日历面板左右都在弹窗内",
        )
        ok(
            box.get("y", 0) + box.get("height", 0) <= mbox.get("y", 0) + mbox.get("height", 0) + 2,
            "日历面板底边不超过弹窗底边",
        )
        ok(
            not hbox or box.get("y", 0) >= hbox.get("y", 0) + hbox.get("height", 0) - 2,
            "日历面板不压弹窗标题区",
        )
        # 位置对还不够：浮层 portal 到 body 时是 fixed 的，即使坐标碰巧落在弹窗内，
        # 它仍然盖在弹窗内容上（层级更高）。真正的「挂在弹窗里」是它按弹窗定位 ——
        # 定位策略是 absolute（相对弹窗）而不是 fixed（相对视口）。
        in_modal = page.evaluate(
            """() => {
  const panel = document.querySelector('.yz-date__pop');
  const wrapper = panel?.closest('[data-reka-popper-content-wrapper]');
  if (!panel || !wrapper) return { inDom: false, position: null };
  // 判「挂在弹窗里」要看**真弹窗**（.yz-modal）。不能用 [role=dialog]：
  // Reka 的 popover 在 modal 模式下自己也带 role=dialog，closest 会命中自己。
  return {
    inDom: !!panel.closest('.yz-modal'),
    position: getComputedStyle(wrapper).position,
  };
}"""
        )
        ok(in_modal["inDom"], "日历面板挂在弹窗的 DOM 内（不是浮在上面的 fixed 层）")
        # 弹窗里的日历是**就地展开**的：面板 position 是 static（参与文档流，
        # 撑开弹窗内容区），或者 absolute（相对弹窗）。只有 fixed 是错的 ——
        # fixed 是相对视口定位的，会盖住弹窗内容。
        ok(
            in_modal["position"] in ("static", "absolute"),
            f"日历面板按弹窗定位而不是视口（position={in_modal['position']}）",
        )

        # ---- 2. 选「今天」→ 不应立即逾期，存当天 23:59 ----
        print("\n### 2. 选「今天」当截止日期，今天一整天都不算逾期")
        pick_day(page, today_day)
        page.wait_for_timeout(1500)
        row = next(r for r in api(f"/api/follow-ups?project_id={pid}", "pm") if r["id"] == fu)
        ok(row["due_at"] is not None, "截止日期已落库")
        due_utc = datetime.fromisoformat(row["due_at"].replace("Z", "+00:00"))
        # 判据是「存的是**今天**的末尾，不是今天 0 点」。
        #
        # 原来写成 `due_utc > now_utc + 2 小时`，那是**墙钟依赖**：本地 22:00 之后
        # 跑，选「今天」落到当天 23:59:59，距当时只剩不到 2 小时 → 必红。
        # 意图（当天末尾 vs 0 点）与「距现在多久」无关，改成直接比对当天末尾。
        #
        # 基准必须是**今天**（now），不能拿落库时刻自己推 —— 后者等于
        # 「落库是某个 23:59:59 就放过」，存成昨天末尾也会通过。
        due_local = due_utc.astimezone()
        # now 是本地 naive 时间，due_local 是 aware —— 基准要取 now 的日期，
        # 但时区对齐到 due_local 所在的本地时区，否则相减会抛
        # "can't subtract offset-naive and offset-aware datetimes"。
        end_of_today = now.replace(
            hour=23, minute=59, second=59, microsecond=0, tzinfo=due_local.tzinfo
        )
        ok(
            abs((due_local - end_of_today).total_seconds()) <= 5,
            f"落库截止时间是当天末尾而不是 0 点（本地 {due_local.isoformat()}，期望 {end_of_today.isoformat()}）",
        )
        # 直接重新打开一次详情（模拟用户关掉后重新点开），避免 Escape 连弹窗一起关掉
        open_first_detail(page, pid)
        due_box_text = page.locator(".fu-due").inner_text()
        ok("已逾期" not in due_box_text, "今天设置的截止日期不显示「已逾期」标记")
        # 触发器上没有 input 了（YzDatePicker 的触发器是 <button>，里面是
        # <span class="yz-date__text"> 显示格式化后的日期）。
        shown_val = page.locator(".fu-due .yz-date__text").first.inner_text().strip()
        ok(shown_val.startswith(now.strftime("%Y-%m")), f"日期框显示的是 {now.strftime('%Y-%m')} 当月日期（{shown_val}）")

        # 后端度量页「已逾期」口径也一致（不同步出现页面说不逾期、度量说逾期）
        st = api("/api/metrics/tasks?days=7", "pm")
        ok(st["overdue"] == 0, f"度量页已逾期数也为 0（{st['overdue']}）")

        # ---- 3. 徽标不竖排（把 due 设到昨天，服务端写，然后看样式） ----
        print("\n### 3. 选过去的日期要二次确认，且「已逾期」不折成竖排")
        open_first_detail(page, pid)
        if past_day is not None:
            page.locator(".fu-due .yz-date__trigger").click()
            page.wait_for_timeout(500)
            pick_day(page, past_day)
            page.wait_for_timeout(600)
            # 弹出了确认框（naive-ui n-dialog）
            ok(page.locator('[role=alertdialog]').count() >= 1, "选了过去的日期弹出二次确认框")
            # 点「重新选」→ 不改库
            page.locator('[role=alertdialog] button', has_text="重新选").first.click()
            page.wait_for_timeout(600)
            row2 = next(r for r in api(f"/api/follow-ups?project_id={pid}", "pm") if r["id"] == fu)
            ok(row2["due_at"] == row["due_at"], "点「重新选」后数据库里的截止日期没变")

            # 再选一次并点「确定设过去日期」
            page.locator(".fu-due .yz-date__trigger").click()
            page.wait_for_timeout(500)
            pick_day(page, past_day)
            page.wait_for_timeout(600)
            page.locator('[role=alertdialog] button', has_text="确定设过去日期").first.click()
            page.wait_for_timeout(1800)
            row3 = next(r for r in api(f"/api/follow-ups?project_id={pid}", "pm") if r["id"] == fu)
            ok(row3["due_at"] != row["due_at"], "确认后过去日期已保存")

            badge = page.locator(".fu-due-overdue")
            ok(badge.count() == 1, "出现「已逾期」提示")
            bb = badge.first.bounding_box()
            ok(bb is not None and bb["height"] <= 24, f"「已逾期」单行显示不竖排（高度 {bb['height'] if bb else -1}px）")

        # ---- 4. 空空间明确提示（避免误以为卡片没了） ----
        sp = api("/api/spaces", "admin", "POST", {"name": f"空空间-{suffix}"})
        page.goto(f"{UI}/board?space={sp['id']}")
        page.wait_for_timeout(2000)
        note = page.locator(".bl-empty-space-note")
        ok(note.count() == 1 and "还没有项目" in note.inner_text(), "空空间上方明确说明「里还没有项目」而不是像卡片丢了")

        ok(not errs, f"页面无 JS 异常（{errs[:3]}）")
        ctx.close()
        b.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

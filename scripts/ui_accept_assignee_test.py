#!/usr/bin/env python3
"""验收页判打回弹窗：负责人下拉可用。

覆盖 Acceptance.vue → RejectRoundModal 的负责人候选链路：
  页面挂载时拉 api.users('dev') → 传给弹窗 → 每条问题上出现「负责人」下拉
  → 下拉有候选项 → 选中后回填 → 提交后负责人真的落库。

用法：python3 scripts/ui_accept_assignee_test.py
"""

from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(__file__))
from ui_testkit import expand_password_form, API, UI, api, ok, suppress_onboarding  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
# 种子文件可覆盖（隔离验证跑在自己的库上，id 与共享库不同）
SEED = os.environ.get(
    "PMTOOL_SEED_FILE", os.path.join(ROOT, "backups", "ui_full_seed.json")
)

seed = json.load(open(SEED))
ACCOUNTS = seed["accounts"]


def login(page) -> None:
    """账号密码登录。已登录时直接跳过：重复登录会让页面在点击瞬间跳走。"""
    page.goto(f"{UI}/login")
    page.wait_for_timeout(600)
    if "/login" not in page.url:
        return
    expand_password_form(page)
    page.locator("#login-username").fill(ACCOUNTS["lead"]["username"])
    page.locator("#login-password").fill(ACCOUNTS["lead"]["password"])
    page.locator("#login-password-submit").click()
    page.wait_for_timeout(1500)


def main() -> int:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1440, "height": 960})
        suppress_onboarding(ctx)
        page = ctx.new_page()
        page.goto(f"{UI}/login", wait_until="networkidle")
        login(page)
        page.evaluate("() => localStorage.removeItem('pmtool_user_id')")

        # 验收页
        page.goto(f"{UI}/acceptance", wait_until="networkidle")
        page.wait_for_timeout(1500)

        btn = page.locator('button:has-text("判打回")').first
        ok(btn.count() > 0, "验收页有判打回按钮")
        if btn.count() == 0:
            b.close()
            return 1

        btn.click()
        page.wait_for_timeout(900)
        ok(page.locator(".n-modal").count() > 0, "打回弹窗已打开")

        # 负责人下拉（v-if="assigneeOptions.length"）
        # aria-label 用两个候选：界面文案改过人话（「负责人」→「谁来做」），
        # 绑死一句会让文案一改整段红，而功能其实没坏。
        sel = page.locator('[aria-label="谁来做"], [aria-label="负责人"]')
        ok(sel.count() > 0, "弹窗里有负责人下拉")
        if sel.count() == 0:
            b.close()
            return 1

        sel.first.click()
        page.wait_for_timeout(600)
        opts = page.locator(".n-base-select-option")
        n = opts.count()
        ok(n > 0, "负责人下拉有候选项")
        if n == 0:
            b.close()
            return 1

        label = opts.first.inner_text().strip()
        ok(bool(label), "候选项是人的名字")

        # 候选应包含所有角色（不再只限 dev）：把下拉里的名字全取出来比对
        names = [o.inner_text().strip() for o in opts.all()]
        all_users = api("/api/users", "lead") or []
        expected = {u["name"] for u in all_users}
        ok(
            expected.issubset(set(names)),
            f"候选包含全部成员（不限角色）：期望 {sorted(expected)} 实得 {sorted(names)}",
        )
        # 非 dev 也要能选：挑一个 pm/qa/lead 当负责人
        non_dev = next(
            (u for u in all_users if u["role"] != "dev" and u["name"] in names), None
        )
        ok(non_dev is not None, "候选里能找到一个非 dev 的人")
        target = non_dev["name"] if non_dev else names[0]
        page.locator(".n-base-select-option", has_text=target).first.click()
        page.wait_for_timeout(600)
        shown = sel.first.inner_text().strip()
        ok(target in shown, f"选中后显示该负责人（{target}）")

        page.screenshot(path="/tmp/shot_accept_assignee.png")

        # 提交链路：负责人应随问题一起落库
        # 标题输入框用 id 定位（issue-title-0 起），别绑 placeholder：
        # placeholder 是文案，会跟着去术语化改；id 是契约。
        title = page.locator("#issue-title-0")
        ok(title.count() > 0, "有问题标题输入框")
        if title.count():
            title.fill("负责人下拉验证问题")
        ta = page.locator("textarea").first
        if ta.count():
            ta.fill("补充验收意见")

        submit = page.locator('.n-modal button:has-text("打回并生成工单"), .n-modal button:has-text("提交打回")').first
        ok(submit.count() > 0, "有提交打回按钮")
        if submit.count():
            submit.click()
            page.wait_for_timeout(2000)

        # 落库校验：把刚提交的 follow_up 找出来，看 assignee_id 有没有
        all_users = api("/api/users", "lead")
        user_ids = {u["id"] for u in (all_users or [])}
        fu = api(f"/api/follow-ups?project_id={seed['project']}", "lead") or []
        mine = [f for f in fu if f.get("title") == "负责人下拉验证问题"]
        ok(len(mine) == 1, "打回生成了 follow_up")
        if mine:
            aid = mine[0].get("assignee_id")
            ok(aid in user_ids, "负责人已落到 follow_up.assignee_id")
            ok(aid is not None, "负责人不是空的")

        b.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())

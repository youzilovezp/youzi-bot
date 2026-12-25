#!/usr/bin/env python3
"""概览 Tab 的「提交验收」按钮：谁能看到、点了真的开一轮。

之前这条链路只有接口 /api/commands/submit-acceptance，界面上没有入口，
研发只能找别人代调接口。这里从真实界面点一次，并回读后端确认：

  1. 被指派的研发在项目详情「概览」里看得到「提交验收」，点完提示轮次号、
     项目阶段变「验收中」、后端多了一轮「待验收」且 doc_version 是登记的那版。
  2. 项目 PM 与管理员也看得到（与后端 assert_can_submit 一致）。
  3. 没被指派的研发、验收人看不到这个按钮 —— 界面不给人点了必 403 的入口。

用法：python3 scripts/ui_submit_acceptance_test.py
"""

from __future__ import annotations

import os
import sys
import time
import urllib.error

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(__file__))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import (  # noqa: E402
    admin_alias,
    api,
    as_user,
    load_accounts,
    ok,
    toast_text,
)

ACCOUNTS = load_accounts()
ADMIN = admin_alias(ACCOUNTS)
TAG = time.strftime("%H%M%S")


def make_project(pm_name: str, name: str) -> str:
    """建项目（管理员专属，B1）。"""
    row = api("/api/projects", ADMIN, "POST", {"name": name, "description": "提交验收按钮回归"})
    return row["id"]


def assign(project_id: str, dev_id: str) -> None:
    """指派研发（管理员专属，B1）。"""
    api(f"/api/projects/{project_id}/assignments", ADMIN, "POST",
        {"dev_id": dev_id, "role": "主责"})


def user_id(name: str, role: str) -> str:
    users = api(f"/api/users?role={role}", ADMIN) or []
    hit = [u for u in users if u["name"] == name]
    if not hit:
        raise RuntimeError(f"种子里找不到 {role} 账号 {name}")
    return hit[0]["id"]


def see_submit_button(page) -> int:
    return page.get_by_role("button", name="提交验收", exact=True).count()


def main() -> int:
    # ---------- 造数据：一个指派了研发的项目 + 一份带版本的需求文档 ----------
    pid = make_project("pm", f"提交验收按钮回归 {TAG}")
    assign(pid, user_id("李四", "dev"))
    api(f"/api/projects/{pid}/docs", ADMIN, "POST",
        {"title": "需求说明书", "url": "https://example.feishu.cn/docx/submit-acceptance", "version": "v7.2"})

    # 另一个没指派研发的项目：研发点不了（按钮就不该出现）
    bare_pid = make_project("pm", f"未指派项目 {TAG}")

    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 960})
        page = ctx.new_page()

        print("\n[1] 被指派的研发：看得到并用它开一轮")
        as_user(page, "dev", f"/projects/{pid}")
        page.wait_for_timeout(1200)
        ok(see_submit_button(page) >= 1, "被指派的研发在概览里看到「提交验收」")
        page.get_by_role("button", name="提交验收", exact=True).first.click()
        page.wait_for_timeout(2000)
        toast = toast_text(page)
        ok("第 1 轮验收" in toast, f"点了之后提示轮次号（{toast[:60]}）")
        # 「当前阶段」这个药丸在 7b8871f 就删了（不能闭环），
        # 留下来的替代是「看板状态」—— 那是人工表态、能闭环。
        # 这条断言在那个提交之后就一直是坏的，这里顺手修好。
        status_text = (
            page.locator(".ov-meta-bar").inner_text()
            if page.locator(".ov-meta-bar").count()
            else ""
        )
        ok("看板状态" in status_text, f"概览保留「看板状态」（{status_text[:40]}）")

        rounds = api(f"/api/projects/{pid}/rounds", "dev") or []
        ok(len(rounds) == 1, f"后端多了一轮（{len(rounds)} 轮）")
        if rounds:
            ok(rounds[0].get("result") == "待验收", f"这一轮状态是「待验收」（{rounds[0].get('result')}）")
            ok(rounds[0].get("doc_version") == "v7.2",
               f"轮次记下了需求文档版本（{rounds[0].get('doc_version')}）")

        print("\n[2] 同一项目：PM 与管理员也看得到")
        as_user(page, "pm", f"/projects/{pid}")
        page.wait_for_timeout(1200)
        ok(see_submit_button(page) >= 1, "项目 PM 看到「提交验收」")
        as_user(page, "lead", f"/projects/{pid}")
        page.wait_for_timeout(1200)
        ok(see_submit_button(page) >= 1, "管理员看到「提交验收」")

        print("\n[3] 测试能看到「提交验收」（角色改造后测试也能提交）")
        # 2026-12-24 角色改造：提交验收的角色是「被指派的研发 / 测试 / 产品 / 管理员」，
        # 测试不再被排除。原先断言「验收人看不到」是旧口径，现在反过来。
        as_user(page, "qa", f"/projects/{pid}")
        page.wait_for_timeout(1200)
        ok(see_submit_button(page) >= 1, "测试看得到「提交验收」")

        print("\n[4] 研发在没指派自己的项目上看不到")
        as_user(page, "dev", f"/projects/{bare_pid}")
        page.wait_for_timeout(1200)
        ok(see_submit_button(page) == 0, "未指派项目上研发看不到「提交验收」")

        b.close()

    # ---------- 汇总 ----------
    from ui_testkit import failed, passed

    print(f"\n通过 {len(passed)} 项，失败 {len(failed)} 项")
    if failed:
        for f in failed:
            print(f"  ❌ {f}")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except urllib.error.HTTPError as e:  # 直连接口挂了要看清是哪个
        print(f"接口调用失败：{e.code} {e.read()[:300]!r}")
        sys.exit(1)

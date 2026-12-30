#!/usr/bin/env python3
"""保存视图的浏览器回归。

对着已起好、已播种的栈跑：
    PMTOOL_PW_SINGLE_PROC=1 PYTHONPATH=/tmp/pw_shim \\
      PMTOOL_SEED_SCRIPT=ui_full_seed.py \\
      bash scripts/ui_verify_isolated.sh ui_saved_views_test.py

覆盖：
  1. 看板工具条有「保存视图」入口，点开是面板；
  2. 填名字保存 → 视图出现在列表里，且**真的落库**（回读接口确认）；
  3. 保存的视图记录的是「怎么筛」，不是「筛出哪几行」；
  4. 改筛选后再点视图 → 筛选被回填成视图存的那一套；
  5. 共享视图别人看得到，私有视图别人看不到；
  6. 只有 owner 能删自己的视图（删别人的被拒）；
  7. 刷新页面视图还在（不是内存态）。
"""

from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import (  # noqa: E402
    api,
    api_status,
    as_user,
    failed,
    ok,
    passed,
    seed_path,
    set_accounts,
    suppress_onboarding,
)

TAG = os.environ.get("UI_TEST_TAG", "sv")


def main() -> int:
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)

    with sync_playwright() as p:
        b = launch_browser(p)
        page = b.new_page(viewport={"width": 1440, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---------------------------------------------------------------
        print("\n### 1. 看板有「保存视图」入口")
        # ---------------------------------------------------------------
        as_user(page, "pm", "/board")
        suppress_onboarding(page)

        trigger = page.locator(".sv-trigger")
        ok(trigger.count() > 0, "看板工具条有「保存视图」按钮")
        if not trigger.count():
            b.close()
            print("\n没有「保存视图」入口，后面的步骤没法做。")
            return 1

        # ---------------------------------------------------------------
        print("\n### 2. 填关键词 + 保存")
        # ---------------------------------------------------------------
        # 顺序是「先调筛选，再开面板存」—— 真实用户就是这么做的。
        # 2026-12-30 换 Reka 后 popover 的 DismissableLayer 在 focusout 时就会关：
        # 先开面板再去填看板搜索框，焦点一动面板就没了（旧 naive popover 只认
        # clickoutside，Playwright 的 fill() 不派发点击所以侥幸没关）。
        search = page.locator('input[aria-label="搜索卡片"]')
        ok(search.count() > 0, "看板有搜索框")
        keyword = f"关键词{TAG}"
        search.first.fill(keyword)
        page.wait_for_timeout(900)

        trigger.first.click()
        page.wait_for_timeout(1000)
        ok(page.locator(".sv-panel").count() > 0, "面板打开了")

        name_input = page.locator('input[aria-label="保存视图名称"]')
        ok(name_input.count() > 0, "面板里有视图名称输入框")
        view_name = f"我的视图-{TAG}"
        name_input.first.fill(view_name)

        save_btn = page.locator(".sv-save button", has_text="保存")
        ok(save_btn.count() > 0, "面板里有保存按钮")
        save_btn.first.click()
        page.wait_for_timeout(1800)

        # 回读后端：真的落库了
        views = api("/api/saved-views?scope=follow_up", "pm")
        mine = [v for v in views if v["name"] == view_name]
        ok(len(mine) == 1, f"视图已落库（接口返回 {len(mine)} 条同名）")
        if mine:
            v = mine[0]
            ok(v["owner_id"] == api("/api/auth/me", "pm").get("user_id"), "视图属于当前用户")
            ok(v["config"].get("q") == keyword, f"视图记住的是筛选条件（q={v['config'].get('q')!r}）")
            ok(v["config"].get("view") is not None, "视图也记了当前视图形态")

        ok(
            page.locator(".sv-item", has_text=view_name).count() > 0,
            "面板列表里出现这个视图",
        )

        # ---------------------------------------------------------------
        print("\n### 3. 改筛选 → 点视图 → 筛选被回填")
        # ---------------------------------------------------------------
        search.first.fill("")
        page.wait_for_timeout(900)
        ok(
            page.locator('input[aria-label="搜索卡片"]').first.input_value() == "",
            "先清空搜索词",
        )
        # 清搜索框时焦点离开面板 → popover 收起（同第 2 步：Reka 的
        # DismissableLayer 在 focusout 就关）。改完筛选再重新打开面板点视图。
        if page.locator(".sv-panel").count() == 0:
            page.locator(".sv-trigger").first.click()
            page.wait_for_timeout(1000)

        apply_btn = page.locator(".sv-item", has_text=view_name).locator(".sv-apply")
        ok(apply_btn.count() > 0, "视图有可点击的应用按钮")
        apply_btn.first.click()
        page.wait_for_timeout(1500)

        val = page.locator('input[aria-label="搜索卡片"]').first.input_value()
        ok(val == keyword, f"点视图后搜索框回到视图存的关键词（实际「{val}」）")

        # ---------------------------------------------------------------
        print("\n### 4. 共享视图别人看得到")
        # ---------------------------------------------------------------
        # 点完视图后 popover 会自动收起（点外面就关），所以重新打开再操作。
        # 用 Esc 关的不会留「已开」状态，直接点 trigger 会 toggle 关掉，所以先看开没开。
        if page.locator(".sv-panel").count() == 0:
            page.locator(".sv-trigger").first.click()
            page.wait_for_timeout(1000)
        else:
            # 面板还开着，直接用
            page.wait_for_timeout(300)
        name_input = page.locator('input[aria-label="保存视图名称"]')
        ok(name_input.count() > 0, "重新打开后面板里有视图名称输入框")
        if name_input.count() == 0:
            print("面板没打开，后续步骤跳过")
            b.close()
            return 1
        shared_name = f"共享视图-{TAG}"
        name_input.first.fill(shared_name)
        cb = page.locator(".sv-save .yz-check")
        if cb.count():
            cb.first.click()
            page.wait_for_timeout(300)
        save_btn = page.locator(".sv-save button", has_text="保存")
        save_btn.first.click()
        page.wait_for_timeout(1800)

        views_qa = api("/api/saved-views?scope=follow_up", "qa")
        shared_hit = [v for v in views_qa if v["name"] == shared_name]
        ok(len(shared_hit) == 1, f"共享视图对 qa 可见（{len(shared_hit)} 条）")
        if shared_hit:
            ok(shared_hit[0]["shared"] is True, "它标记为共享")

        # 私有视图别人看不到
        private_hit = [v for v in views_qa if v["name"] == view_name]
        ok(len(private_hit) == 0, f"私有视图对 qa 不可见（{len(private_hit)} 条）")

        # qa 界面里能看到共享的那个
        as_user(page, "qa", "/board")
        suppress_onboarding(page)
        page.locator(".sv-trigger").first.click()
        page.wait_for_timeout(1200)
        ok(
            page.locator(".sv-item", has_text=shared_name).count() > 0,
            "qa 的面板里能看到共享视图",
        )
        ok(
            page.locator(".sv-item", has_text=view_name).count() == 0,
            "qa 的面板里看不到别人的私有视图",
        )

        # ---------------------------------------------------------------
        print("\n### 5. 只有 owner 能删")
        # ---------------------------------------------------------------
        if shared_hit:
            v_id = shared_hit[0]["id"]
            st, _ = api_status(f"/api/saved-views/{v_id}", "dev", "DELETE")
            ok(st == 403, f"非 owner 删除被拒（HTTP {st}）")

            st2, _ = api_status(f"/api/saved-views/{v_id}", "pm", "DELETE")
            ok(st2 == 204, f"owner 删除成功（HTTP {st2}）")

        # ---------------------------------------------------------------
        print("\n### 6. 刷新后视图还在")
        # ---------------------------------------------------------------
        as_user(page, "pm", "/board")
        suppress_onboarding(page)
        page.reload()
        page.wait_for_timeout(1500)
        page.locator(".sv-trigger").first.click()
        page.wait_for_timeout(1200)
        ok(
            page.locator(".sv-item", has_text=view_name).count() > 0,
            "刷新后视图还在（不是内存态）",
        )
        # ---------------------------------------------------------------
        print("\n### 7. 没有 JS 异常")
        # ---------------------------------------------------------------
        ok(not errors, f"全程无 JS 异常（{errors[:2]}）")

        b.close()

    print(f"\n通过 {len(passed)} / 失败 {len(failed)}")
    if failed:
        print("失败项：")
        for f in failed:
            print(f"  ❌ {f}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

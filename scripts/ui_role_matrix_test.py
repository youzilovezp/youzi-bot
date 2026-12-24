#!/usr/bin/env python3
"""角色矩阵回归：四个角色各自的菜单、权限，以及验收页的复验闭环。

为什么要有这个脚本（2026-12-24 角色改造）：
    角色模型从 dev/pm/qa/lead 换成 dev/qa/product/admin 之后，
    「菜单矩阵」和「A2 复验入口」这两件事必须有人盯着，
    否则后端改了权限、前端菜单忘改，回归照样全绿 ——
    之前就踩过这个坑（验收界面被删掉，脚本直接调接口绕过去，界面没了测试还绿）。

所以这个脚本盯三件��：
    1. 菜单矩阵：每个角色登录后侧栏**只**出现该有的入口；
    2. 直接访问越权页面会被挡住（不是空白页）；
    3. A2：测试/产品没有看板菜单，但能在「验收」页真的复验一张卡
       （待确认 → 已关闭），真的点，不是调接口。

跑法（要一套已在跑的隔离栈）：
    PMTOOL_PW_SINGLE_PROC=1 PYTHONPATH=/tmp/pw_shim \
      PMTOOL_SEED_SCRIPT=ui_full_seed.py \
      bash scripts/ui_verify_isolated.sh ui_role_matrix_test.py
"""
from __future__ import annotations

import os
import sys
import time

import re

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_testkit import (  # noqa: E402
    UI,
    admin_alias,
    api,
    api_status,
    as_user,
    failed,
    load_accounts,
    ok,
    passed,
    set_accounts,
    suppress_onboarding,
)

# ---------------------------------------------------------------------------
# 用户给定的菜单矩阵（产品口径，与 frontend/src/menuMatrix.js 一致）
# 侧栏显示的是「人话」，不是路径，所以这里按显示名断言
# ---------------------------------------------------------------------------
MENU_BY_ROLE = {
    "dev": {"看板", "项目", "缺陷", "设置", "通知"},
    "qa": {"项目", "缺陷", "验收", "设置", "通知"},
    "product": {"项目", "缺陷", "验收", "设置", "通知", "空间", "度量"},
    "admin": {
        "看板", "项目", "缺陷", "验收", "设置", "通知", "空间", "度量", "人员",
    },
}

# 谁是哪个角色（种子里账号名 → 角色）
ROLE_OF = {
    "dev": "dev",
    "dev2": "dev",
    "qa": "qa",
    "pm": "product",
    "lead": "admin",
    "admin": "admin",
}


def sidebar_labels(page) -> set[str]:
    """侧栏里所有一级菜单的显示名。

    侧栏是 naive-ui 的 n-menu，一级项的类名是 .n-menu-item-content
    （分组标题不带这个类名，所以自然被过滤掉）。
    """
    labels = set()
    items = page.locator(".app-menu .n-menu-item-content")
    for i in range(items.count()):
        text = (items.nth(i).inner_text() or "").strip()
        if text:
            labels.add(text.split("\n")[0].strip())
    return labels


def card_status(card_id: str, who: str) -> str:
    """回读一张卡的状态。

    没有 /api/follow-ups/{id} 这个接口，只有列表接口 ——
    所以按 id 在列表里找，找到才算数，找不到说明卡不见了。
    """
    rows = api("/api/follow-ups", who)
    for row in rows:
        if row.get("id") == card_id:
            return row.get("status") or ""
    return ""


def main() -> int:
    accounts = load_accounts()
    set_accounts(accounts)
    ADMIN = admin_alias(accounts)
    tag = str(int(time.time()))[-6:]

    # 建一个专用项目 + 一张待确认的卡（待复验）
    proj = api("/api/projects", ADMIN, "POST", {"name": f"角色矩阵验证项目-{tag}"})["id"]
    dev_me = api("/api/auth/me", "dev")
    dev_id = dev_me.get("user_id") or dev_me.get("id")
    api(f"/api/projects/{proj}/assignments", ADMIN, "POST",
        {"dev_id": dev_id, "role": "主责"})

    # 负责人必须是被指派的那个研发：
    # 只有「这张工单的负责人」能开始处理 / 提交复验，
    # 建卡的人是管理员 → 负责人默认是管理员 → 研发点不动。
    card = api("/api/commands/create-follow-up", ADMIN, "POST", {
        "project_id": proj,
        "title": f"待复验工单-{tag}",
        "source": "日常",
        "severity": "P2",
        "detail": "角色矩阵回归用",
        "assignee_id": dev_id,
    })
    card_id = card.get("follow_up_id") or card.get("id")
    ok(bool(card_id), "造好一张待复验的卡")

    # 推到「待确认」：开始处理 → 提交复验
    api(f"/api/commands/start-follow-up/{card_id}", "dev", "POST", {})
    # 研发「提交复验」是 resolve-follow-up（待确认）；
    # verify-follow-up 是验收人的「复验」（待确认→已关闭），研发调它会 403。
    api(f"/api/commands/resolve-follow-up/{card_id}", "dev", "POST", {})
    st = card_status(card_id, ADMIN)
    ok(st == "待确认", f"卡已推到「待确认」（实际 {st}）")

    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        suppress_onboarding(page)
        errs: list[str] = []
        page.on("pageerror", lambda e: errs.append(str(e)))

        # ---------------------------------------------------------------
        print("\n### 1. 四个角色各自的侧栏菜单")
        # ---------------------------------------------------------------
        for who, role in ROLE_OF.items():
            if who not in accounts:
                print(f"  （跳过 {who}：种子里没有这个账号）")
                continue
            as_user(page, who, "/projects")
            page.wait_for_timeout(1200)
            got = sidebar_labels(page)
            want = MENU_BY_ROLE[role]
            missing = want - got
            extra = got - want
            ok(
                not missing and not extra,
                f"{role} 侧栏菜单正确（缺 {sorted(missing) or '无'}，多 {sorted(extra) or '无'}）",
            )

        # ---------------------------------------------------------------
        print("\n### 2. 越权访问被挡住（不是空白页）")
        # ---------------------------------------------------------------
        as_user(page, "dev", "/acceptance")
        page.wait_for_timeout(1200)
        ok(
            page.locator(".notice-banner").count() > 0,
            "研发访问 /acceptance 看到权限说明",
        )

        as_user(page, "qa", "/metrics")
        page.wait_for_timeout(1500)
        # 测试没有「度量」菜单，但直接敲 URL 进来时：
        # 个人层的「需求 / 快速跟进」是全员可见的事实（研发在看板的统计条
        # 看的是同一份数据），所以页面能打开；
        # 但「团队」页签属于产品与管理员，测试不该看到。
        ok(
            page.locator(".metrics-tabs .n-tabs-tab", has_text="团队").count() == 0,
            "测试访问 /metrics 看不到「团队」页签",
        )
        ok(
            page.locator(".metrics-tabs .n-tabs-tab", has_text="需求").count() > 0,
            "测试访问 /metrics 能看到个人层「需求」页签",
        )
        # 后端也要拦住：不能靠前端藏页签就算数
        st, _ = api_status("/api/metrics/team", "qa")
        ok(st == 403, f"测试直连 /api/metrics/team 被后端拒绝（实际 {st}）")

        as_user(page, "dev", "/users")
        page.wait_for_timeout(1200)
        ok(
            page.locator(".notice-banner").count() > 0,
            "研发访问 /users 看到权限说明",
        )

        # ---------------------------------------------------------------
        print("\n### 3. A2：测试在验收页真的复验一张卡")
        # ---------------------------------------------------------------
        as_user(page, "qa", "/acceptance")
        page.wait_for_timeout(1800)
        section = page.locator(".pm-verify-section")
        ok(section.count() > 0, "验收页有「待复验工单」区块")
        ok(
            section.locator(".pm-verify-item").count() > 0,
            "待复验工单区块列出了那张卡",
        )

        # 点「通过」→ 弹窗 → 确认通过
        item = section.locator(".pm-verify-item").filter(
            has_text=f"待复验工单-{tag}"
        ).first
        ok(item.count() > 0, "找到目标卡")
        # 精确匹配 + 忽略首尾空白：
        # 「通过」不能写成子串匹配 —— 不通过也算含「通过」，first 会点错（实测过）；
        # 而 naive-ui 的按钮文本带空格（" 通过 "），^通过$ 匹配不上，得先 strip。
        item.locator("button").filter(
            has_text=re.compile(r"^\s*通过\s*$")
        ).first.click()
        page.wait_for_timeout(700)
        # 用组件自己的类名判断弹窗开没开：
        # naive-ui 的 n-modal 标题在 .n-modal-title 里，
        # 但不同版本类名会变，用内容类名更稳。
        ok(
            page.locator(".vf-title").count() > 0,
            "点了「通过」弹出复验确认框",
        )
        page.locator(".vf-actions button").filter(
            has_text=re.compile(r"^\s*确认通过\s*$")
        ).first.click()
        page.wait_for_timeout(1800)

        final = card_status(card_id, ADMIN)
        ok(
            final == "已关闭",
            f"复验通过后卡变成「已关闭」（实际 {final}）",
        )
        ok(
            page.locator(".pm-verify-item", has_text=f"待复验工单-{tag}").count() == 0,
            "已复验的卡从待复验列表里消失了",
        )

        # ---------------------------------------------------------------
        print("\n### 4. 产品也能复验（同样没看板菜单）")
        # ---------------------------------------------------------------
        card2 = api("/api/commands/create-follow-up", ADMIN, "POST", {
            "project_id": proj,
            "title": f"产品复验-{tag}",
            "source": "日常",
            "severity": "P2",
            "assignee_id": dev_id,
        })
        cid2 = card2.get("follow_up_id") or card2.get("id")
        api(f"/api/commands/start-follow-up/{cid2}", "dev", "POST", {})
        api(f"/api/commands/resolve-follow-up/{cid2}", "dev", "POST", {})

        as_user(page, "pm", "/acceptance")
        page.wait_for_timeout(1800)
        sec2 = page.locator(".pm-verify-section")
        ok(sec2.count() > 0, "产品账号在验收页也看到待复验区块")
        it2 = sec2.locator(".pm-verify-item").filter(has_text=f"产品复验-{tag}").first
        ok(it2.count() > 0, "产品账号看到目标卡")
        it2.locator("button").filter(
            has_text=re.compile(r"^\s*不通过\s*$")
        ).first.click()
        page.wait_for_timeout(700)
        # 不通过必须填原因，否则按钮是禁用的
        submit = page.locator(".vf-actions button").filter(
            has_text=re.compile(r"^\s*打回研发\s*$")
        ).first
        ok(submit.is_disabled(), "不通过时没填原因不能提交")
        # naive-ui 的 n-input 把 id 挂在最外层 div 上，真正的输入框是里面的 textarea
        page.locator("#vf-reason textarea, textarea#vf-reason").first.fill(
            "还是有问题，再改改"
        )
        page.wait_for_timeout(300)
        ok(not submit.is_disabled(), "填了原因可以提交")
        submit.click()
        page.wait_for_timeout(1800)
        final2 = card_status(cid2, ADMIN)
        ok(
            final2 == "处理中",
            f"不通过后卡回到「处理中」（实际 {final2}）",
        )

        # ---------------------------------------------------------------
        print("\n### 5. 研发没有看板以外的入口，但有「我的工作」")
        # ---------------------------------------------------------------
        as_user(page, "dev", "/board")
        page.wait_for_timeout(1600)
        ok(
            page.locator(".notice-banner").count() == 0,
            "研发访问 /board 正常打开（看板是研发的入口）",
        )

        # ---------------------------------------------------------------
        print("\n### 6. 没有 JS 异常")
        # ---------------------------------------------------------------
        ok(not errs, f"全程无 JS 异常（{errs}）")

    print(f"\n通过 {len(passed)} / 失败 {len(failed)}")
    if failed:
        print("失败项：")
        for f in failed:
            print(f"  ❌ {f}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

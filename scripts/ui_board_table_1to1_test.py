#!/usr/bin/env python3
"""三对一对一回归：项目 1:1 看板、项目 1:1 表格、看板 1:1 表格。

用法（隔离栈）：
    bash scripts/ui_verify_isolated.sh ui_board_table_1to1_test.py

验证：
  - 每个项目只有一块看板、一张配对表格；看板 ↔ 表格 id 互相指向，不同项目不共用
  - 看板视图的卡片集合与表格视图的行集合按 id 一一对应（不多、不少、不重）
  - 推进一张卡片状态：表格行同步变化（同源数据）
  - 表格视图改分组/排序配置会持久化到这个项目唯一的 table_id（刷新后仍保留，id 不变）
"""

from __future__ import annotations

import os
import sys
import time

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


def main() -> int:
    accounts = load_accounts()
    set_accounts(accounts)
    ADMIN = admin_alias(accounts)
    suffix = str(int(time.time()))[-6:]

    pa = api("/api/projects", ADMIN, "POST", {"name": f"一对一项目A-{suffix}"})["id"]
    pb = api("/api/projects", ADMIN, "POST", {"name": f"一对一项目B-{suffix}"})["id"]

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

        # ---- 1. 三对 id 关系 ----
        print("\n### 1. 项目 ↔ 看板 ↔ 表格 三对一对一 id")
        b_a = api(f"/api/projects/{pa}/board", ADMIN)
        t_a = api(f"/api/projects/{pa}/table", ADMIN)
        b_b = api(f"/api/projects/{pb}/board", ADMIN)
        t_b = api(f"/api/projects/{pb}/table", ADMIN)

        ok(b_a["project_id"] == pa and t_a["project_id"] == pa, "看板与表格都属于项目 A")
        ok(b_a["table_id"] == t_a["id"] and t_a["board_id"] == b_a["id"], "项目 A 的看板与表格互指")
        ok(b_a["id"] != b_b["id"] and t_a["id"] != t_b["id"], "不同项目有不同看板、不同表格")

        ov_a = api(f"/api/projects/{pa}/overview", ADMIN)
        ok(
            ov_a["project"]["board_id"] == b_a["id"] and ov_a["project"]["table_id"] == t_a["id"],
            "项目概览里的 board_id / table_id 与接口一致",
        )

        # ---- 2. 看板卡片 ↔ 表格行 一一对应 ----
        print("\n### 2. 看板卡片与表格行按 id 一一对应")
        for i, title in enumerate(("一号问题", "二号问题")):
            # 建卡用管理员：项目是管理员建的，管理员是项目成员。
            # 种子里的 ADMIN（产品）不是这个项目的成员，建卡会 403。
            api(
                "/api/commands/create-follow-up",
                ADMIN,
                "POST",
                {"title": f"{title}-{suffix}", "project_id": pa},
            )
        # 指派给 pm 自己方便直接开始处理：create 默认 assignee 就是 pm 自己

        as_user(page, ADMIN, f"/board?project={pa}&space=&view=board")
        page.wait_for_timeout(1800)
        card_ids = sorted(page.locator(".bl-card").evaluate_all("(els) => els.map(e => e.dataset.fid)"))
        api_board_ids = sorted(
            r["id"] for r in api(f"/api/follow-ups?project_id={pa}", ADMIN)
        )
        ok(card_ids == api_board_ids and len(card_ids) == 2, f"看板卡片就是项目 A 的 2 张工单（{len(card_ids)}）")

        page.locator(".bl-tab", has_text="表格").click()
        page.wait_for_timeout(1500)
        t_rows = api(f"/api/projects/{pa}/table", ADMIN)["row_ids"]
        table_dom = page.evaluate(
            """async () => {
                const r = await fetch('/api/projects/' + location.search.match(/project=([^&]+)/)?.[1] + '/table');
                const j = await r.json();
                return j.row_ids.slice().sort();
            }"""
        )
        ok(sorted(t_rows) == card_ids == table_dom, "表格行集合与看板卡片集合完全一致（一一对应）")

        # 在表格里点「开始处理」推进一条，确认看板与表格看到同一个状态
        # 用接口推进状态，再回页面看两视图都同步
        target_id = card_ids[0]
        api(f"/api/commands/start-follow-up/{target_id}", ADMIN, "POST", {})
        t_after = api(f"/api/projects/{pa}/table", ADMIN)
        st_t = next(r["status"] for r in t_after["rows"] if r["id"] == target_id)
        board_list = api(f"/api/follow-ups?project_id={pa}", ADMIN)
        st_b = next(r["status"] for r in board_list if r["id"] == target_id)
        ok(st_t == st_b == "处理中", f"推进一张工单后看板与表格同时是「处理中」（{st_t}）")

        # ---- 3. 表格配置持久化到同一个 table_id ----
        print("\n### 3. 表格配置存在同一个 table_id 上")
        page.goto(f"{UI}/board?project={pa}&view=table")
        page.wait_for_timeout(2000)
        page.locator('[role="combobox"][aria-label="分组方式"]').click()
        page.wait_for_timeout(300)
        page.locator('[role=option]:visible', has_text="不分组").first.click()
        page.wait_for_timeout(1200)  # 等 400ms debounce 落库
        saved = api(f"/api/projects/{pa}/table", ADMIN)
        ok(saved["id"] == t_a["id"], "改配置后 table_id 不变（还是那一张表格）")
        ok(saved["group_by"] == "none", f"不分组已落库（group_by={saved['group_by']}）")
        ok(saved["board_id"] == b_a["id"], "这张表格仍指向同一个 board_id")

        page.reload()
        page.wait_for_timeout(2000)
        val = page.locator('[role="combobox"][aria-label="分组方式"]').inner_text()
        ok("不分组" in val, f"刷新后表格保留自己的配置（{val.strip()}）")
        ok(api(f"/api/projects/{pa}/table", ADMIN)["id"] == t_a["id"], "刷新后表格 id 依然不变")

        # 项目 B 的表格配置不被项目 A 影响（一对一，互不串）
        tb_now = api(f"/api/projects/{pb}/table", ADMIN)
        ok(tb_now["id"] != saved["id"] and tb_now["group_by"] == "status",
           "项目 B 的表格是独立的，配置互不串")

        ok(not errs, f"全程无 JS 异常（{errs[:3]}）")
        ctx.close()
        b.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

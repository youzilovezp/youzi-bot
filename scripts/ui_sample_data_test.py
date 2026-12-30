#!/usr/bin/env python3
"""首次使用的示例数据回归：默认示例数据在界面上能看懂、各页都看得到。

种子用 `scripts/seed_sample_data.py`（它调 pmtool.services.sample_data.seed_sample_data，
与 python -m pmtool 首次启动自动写的示例数据是同一份）。

用法（隔离栈）：
    PMTOOL_SEED_SCRIPT=seed_sample_data.py bash scripts/ui_verify_isolated.sh ui_sample_data_test.py

覆盖：
  - /projects 能看见示例项目「官网改版（示例）」，负责人是 sunhuaxiu，看板状态「正常进度」
  - /spaces 里示例空间有 4 个成员、项目挂在空间下
  - 项目详情的「需求」Tab 看得到 2 条需求，各带需求文档（打开原文 + 版本）
  - /defects 看得到 3 条示例缺陷（待处理/处理中/已关闭）
  - /board 看板视图 4 列各有一张卡片；表格视图与看板行数一致（1:1）
  - 项目概览：看板状态、健康度、里程碑 2 个（需求评审已完成 / 首次上线未开始）
"""

from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
import ui_testkit as M  # noqa: E402
from ui_testkit import api, as_user, ok  # noqa: E402

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")


def main() -> int:
    seed = json.load(open(M.seed_path()))
    accounts = seed["accounts"]
    M.set_accounts(accounts)
    sample = seed.get("sample") or {}
    proj_name = sample.get("project") or "官网改版（示例）"
    space_name = sample.get("space") or "示例空间"

    projects = api("/api/projects", "admin") or []
    proj = next((p for p in projects if p["name"] == proj_name), None)
    ok(proj is not None, f"接口：示例项目存在（{proj_name}）")
    if proj is None:
        print("示例项目不存在，无法继续")
        return 1
    pid = proj["id"]

    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errs: list[str] = []
        page.on(
            "console",
            lambda m: errs.append(m.text[:160])
            if m.type == "error" and "401" not in m.text
            else None,
        )
        page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        # ---- 1. 项目列表 ----
        print("\n### 1. 项目列表看得到示例项目")
        as_user(page, "admin", "/projects")
        page.wait_for_timeout(1200)
        row = page.locator(".vxe-body--row", has_text=proj_name).first
        ok(row.count() == 1, f"项目列表出现「{proj_name}」")
        rtext = row.inner_text()
        ok("sunhuaxiu" in rtext, "负责人列显示 sunhuaxiu")
        ok("正常进度" in rtext, "看板状态显示「正常进度」")

        # ---- 2. 空间页 ----
        print("\n### 2. 空间页看得到示例空间与其中的项目")
        page.goto(f"{UI}/spaces")
        page.wait_for_timeout(1200)
        sp = page.locator("section.bl-space", has_text=space_name).first
        sp_text = sp.inner_text() if sp.count() else ""
        ok(sp.count() == 1, f"空间页有「{space_name}」")
        ok(proj_name in sp_text, "示例空间下列出了示例项目")
        ok("sunhuaxiu" in sp_text and "xiaoquer" in sp_text and "zhaoyuchun" in sp_text,
           "空间页能看到 3 个成员（PM / 研发 / 验收）")

        # ---- 3. 项目详情 → 需求 Tab ----
        # 需求 : 卡片 = 1 : 1，所以示例数据是 6 条需求（2 条带文档 + 4 条为了看板四种状态），
        # 每条需求自带一张卡片。
        print("\n### 3. 需求 Tab：6 条需求，各带需求文档（1:1）")
        page.goto(f"{UI}/projects/{pid}?tab=requirements")
        page.wait_for_timeout(1500)
        req_rows = page.locator(".vxe-body--row")
        ok(req_rows.count() == 6, f"需求列表 6 行（实际 {req_rows.count()}）")
        req_text = page.locator(".yz-table-panel").inner_text()
        ok("首页改版" in req_text and "登录与注册" in req_text, "两条示例需求都在")
        ok("打开原文" in req_text and "v1.0" in req_text, "需求文档链接与版本显示出来")
        # 每条需求都有卡片（列显示卡片状态）
        ok(req_text.count("待处理") + req_text.count("处理中")
           + req_text.count("待确认") + req_text.count("已关闭") >= 6,
           "每条需求都显示自己那张卡片的状态")

        # ---- 4. 项目概览：看板状态 / 健康度 / 里程碑 ----
        print("\n### 4. 项目概览：看板状态、健康度与里程碑")
        page.goto(f"{UI}/projects/{pid}?tab=overview")
        page.wait_for_timeout(1500)
        ov_text = page.locator(".ov-root").inner_text()
        ok("正常进度" in ov_text, "概览显示看板状态「正常进度」")
        ok("需求评审" in ov_text and "首次上线" in ov_text, "概览列出 2 个里程碑")
        ok("高优先级问题没关" in ov_text, "健康度区块在")

        # ---- 5. 缺陷页 ----
        print("\n### 5. 缺陷页：3 条示例缺陷")
        page.goto(f"{UI}/defects")
        page.wait_for_timeout(1300)
        dtext = page.locator(".yz-table-panel").inner_text()
        ok("手机端首页轮播图被裁切" in dtext, "缺陷：手机端首页轮播图被裁切")
        ok("验证码 60 秒后无法重新获取" in dtext, "缺陷：验证码 60 秒后无法重新获取")
        ok("注册成功提示有错别字" in dtext, "缺陷：注册成功提示有错别字")
        ok("待处理" in dtext and "处理中" in dtext and "已关闭" in dtext,
           "三种状态的缺陷都出现")

        # ---- 6. 看板：4 列各有 1 张卡片 ----
        print("\n### 6. 看板：四列各有一张示例卡片")
        page.goto(f"{UI}/board?project={pid}&view=board")
        page.wait_for_timeout(1800)
        cols = page.locator(".bl-col")
        ok(cols.count() == 4, f"看板 4 列（实际 {cols.count()}）")
        counts = {}
        for i in range(cols.count()):
            name = cols.nth(i).locator(".bl-col-name").inner_text().strip()
            counts[name] = cols.nth(i).locator(".bl-card").count()
        ok(all(counts.get(s, 0) >= 1 for s in ("待处理", "处理中", "待确认", "已关闭")),
           f"四列都至少有一张卡片（{counts}）")
        card_text = page.locator(".bl-card").all_inner_texts()
        joined = "\n".join(card_text)
        ok("首页大图加载很慢" in joined, "待处理卡片：首页大图加载很慢")
        ok("导航栏在 1366 宽度下折行" in joined, "处理中卡片：导航栏在 1366 宽度下折行")
        ok("联系表单在 Safari 下点不动" in joined, "待确认卡片：联系表单在 Safari 下点不动")
        ok("页脚版权年份写错了" in joined, "已关闭卡片：页脚版权年份写错了")

        # ---- 7. 表格视图与看板 1:1 ----
        print("\n### 7. 表格视图：行数 = 看板卡片数")
        page.locator(".bl-tab", has_text="表格").click()
        page.wait_for_timeout(1200)
        rows = page.locator(".bl-row").count()
        ok(rows == 6, f"表格行数 = 看板卡片数 6（实际 {rows}）")
        ok(page.locator(".bl-tab").all_inner_texts() == ["看板", "表格"],
           "只有「看板 / 表格」两个页签")

        ok(not errs, f"全程无控制台报错（{errs[:3]}）")
        ctx.close()
        b.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(M.passed)} / 失败 {len(M.failed)}")
    for f in M.failed:
        print(f"  - {f}")
    return 1 if M.failed else 0


if __name__ == "__main__":
    sys.exit(main())

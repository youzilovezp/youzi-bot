#!/usr/bin/env python3
"""缺陷管理回归：空间 → 项目 → 需求 → 缺陷（1:N）+ 项目 1:1 看板。

对着已起好、已播种的栈跑（隔离启动器会做好）：
    bash scripts/ui_verify_isolated.sh ui_defects_test.py

覆盖：
  - 侧栏有「缺陷管理」入口，页面能打开
  - 种子缺陷可见，带所属空间 / 项目 / 需求 / 严重度 / 状态 / 负责人
  - 按空间 / 项目 / 需求筛选（需求随项目联动），清除筛选
  - 登记缺陷：先选项目再选需求（需求来自该项目的需求文档）；必填校验；
    登记成功后落库，缺陷挂在选中的需求下
  - 同一需求下可建多条缺陷（需求 1:N 缺陷）
  - 编辑缺陷：改状态 / 严重度 / 负责人并落库
  - 项目详情「打开看板」带上 project 参数（项目 1:1 看板），看板接口与概览一致
  - 全程无 JS 异常
"""

from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import (  # noqa: E402
    UI,
    api,
    as_user,
    failed,
    ok,
    passed,
    row_action,
    row_count,
    seed_path,
    set_accounts,
    suppress_onboarding,
)


def pick(page, aria_label: str, text: str, wait_ms: int = 450) -> None:
    """在指定 aria-label 的下拉里选含 text 的选项。

    2026-12-30：naive-ui 的 `.yz-select__trigger` / `[role="option"]` 换成 Reka 的
    `[role="combobox"]`（触发器）/ `[role="option"]`（选项）。aria-label 落在
    触发器上（YzSelect 把它挂在 .yz-select__trigger / .yz-select__search）。
    """
    page.locator(f'[role="combobox"][aria-label="{aria_label}"]').first.click()
    page.wait_for_timeout(250)
    page.locator('[role="option"]:visible', has_text=text).first.click()
    page.wait_for_timeout(wait_ms)


def row_texts(page) -> list[str]:
    """表格里各数据行的文字（按 rowid 去重）。

    缺陷表的操作列是 fixed="right"，vxe 会把行渲染两份（主表 + 固定区，
    同一个 rowid）—— 不去重的话每行被数两次，行数断言全错。
    """
    rows = page.locator(".vxe-body--row")
    out: list[str] = []
    seen: set[str] = set()
    for i in range(rows.count()):
        row = rows.nth(i)
        key = row.get_attribute("rowid") or f"#{i}"
        if key in seen:
            continue
        seen.add(key)
        out.append(row.inner_text().strip())
    return out


def main() -> int:
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)
    proj_id = seed["project"]

    # ---- 准备层级数据：建空间并把项目放进去；给项目加第二条需求 ----
    space = api("/api/spaces", "admin", "POST", {"name": "缺陷测试空间"})
    api(f"/api/projects/{proj_id}/space", "admin", "POST", {"space_id": space["id"]})
    # 1:1：直接新建带自己专属文档的需求（不再先建文档再抢绑）
    req_export = api(
        f"/api/projects/{proj_id}/requirements",
        "pm",
        "POST",
        {"title": "导出模块", "doc_url": "https://example.com/export", "doc_version": "v1.0"},
    )
    req_id = req_export["id"]
    projects = api("/api/projects", "pm")
    proj = next(p for p in projects if p["id"] == proj_id)
    proj_name = proj["name"]

    with sync_playwright() as p:
        browser = launch_browser(p)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        suppress_onboarding(page)
        errors: list[str] = []
        page.on(
            "console",
            lambda m: errors.append(m.text[:180])
            if m.type == "error" and "401" not in m.text
            else None,
        )
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        # ---- 1. 入口与列表 ----
        print("\n### 1. 缺陷管理入口与缺陷列表")
        as_user(page, "pm", "/defects")
        page.wait_for_selector(".vxe-body--row", timeout=15000)
        ok(page.locator("#page-title").inner_text().strip() == "缺陷", "页面标题是「缺陷」")
        nav_text = page.locator(".yz-sider__nav").inner_text()
        ok("缺陷" in nav_text and "缺陷管理" not in nav_text, "侧栏导航里是「缺陷」（不再叫「缺陷管理」）")
        ok(
            page.locator("#app-sider .yz-nav-item--active", has_text="缺陷").count() == 1,
            "侧栏高亮「缺陷」",
        )
        rows = row_texts(page)
        joined = "\n".join(rows)
        ok("登录页小屏下横向滚动" in joined, "列表里有种子缺陷（登录页小屏下横向滚动）")
        ok("导出 CSV 少一列" in joined, "列表里有种子缺陷（导出 CSV 少一列）")
        ok("登录与权限需求" in joined, "每行显示所属需求（登录与权限需求）")
        ok(proj_name in joined, f"每行显示所属项目（{proj_name}）")
        ok("缺陷测试空间" in joined, "每行显示所属空间（缺陷测试空间）")
        ok("待处理" in joined and "已关闭" in joined, "状态列显示待处理 / 已关闭")
        ok("李四" in joined, "负责人列显示负责人姓名")

        # ---- 2. 筛选：空间 / 项目 / 需求（联动）/ 清除 ----
        print("\n### 2. 层级筛选")
        pick(page, "按空间筛选", "缺陷测试空间")
        nodes = row_count(page)
        ok(nodes >= 2, f"按空间筛选后仍有缺陷（{nodes} 条）")
        pick(page, "按项目筛选", proj_name)
        ok(row_count(page) >= 2, "按项目筛选后仍有缺陷")
        # 先建一条无缺陷的需求「支付模块」，用来验证筛选到 0 条的空态
        api(f"/api/projects/{proj_id}/requirements", "pm", "POST", {"title": "支付模块"})
        page.reload()
        page.wait_for_timeout(1500)
        pick(page, "按项目筛选", proj_name)
        pick(page, "按需求筛选", "支付模块")
        ok(row_count(page) == 0, "选了没有缺陷的需求 → 当前筛选下 0 条")
        ok("当前筛选下没有缺陷" in page.locator("body").inner_text(), "空态说明是「当前筛选下没有缺陷」")
        page.locator("button", has_text="清除筛选").click()
        page.wait_for_timeout(700)
        ok(row_count(page) >= 2, "清除筛选后恢复全部缺陷")

        # ---- 3. 登记缺陷（项目 → 需求两级联动 + 校验） ----
        print("\n### 3. 登记缺陷")
        page.locator(".yz-page-head__actions button", has_text="登记缺陷").click()
        page.wait_for_selector('[role="dialog"]', timeout=6000)
        modal = page.locator('[role="dialog"]').first
        ok("登记缺陷" in modal.inner_text(), "打开了登记缺陷弹窗")
        # 不选项目直接提交 → 客户端校验拦住
        modal.locator(".yz-btn--primary").click()
        page.wait_for_timeout(300)
        ok("请先选择所属项目" in modal.inner_text(), "未选项目时提示「请先选择所属项目」")

        modal.locator('[role="combobox"][aria-label="所属项目"]').click()
        page.wait_for_timeout(300)
        page.locator('[role="option"]:visible', has_text=proj_name).first.click()
        page.wait_for_timeout(800)  # 等需求文档加载
        modal.locator('[role="combobox"][aria-label="所属需求"]').click()
        page.wait_for_timeout(300)
        opts = page.locator('[role="option"]:visible').all_inner_texts()
        opts_joined = "\n".join(opts)
        ok("登录与权限需求" in opts_joined, f"需求下拉列出项目第一条需求（{opts}）")
        ok(any("导出模块" in t for t in opts), "需求下拉列出项目第二条需求（导出模块）")
        page.locator('[role="option"]:visible', has_text="导出模块").first.click()
        page.wait_for_timeout(250)

        title_new = "导出按钮点了没反应"
        page.fill("#defect-title", title_new)
        page.fill("#defect-detail", "点导出无响应，控制台报错 500")
        # 负责人必选：没选负责人直接提交 → 客户端校验拦住
        modal.locator(".yz-btn--primary").click()
        page.wait_for_timeout(300)
        ok("请选择负责人" in modal.inner_text(), "未选负责人时提示「请选择负责人」")
        modal.locator('[role="combobox"][aria-label="缺陷严重度"]').click()
        page.wait_for_timeout(250)
        page.locator('[role="option"]:visible', has_text="P1").first.click()
        page.wait_for_timeout(250)
        modal.locator('[role="combobox"][aria-label="缺陷负责人"]').click()
        page.wait_for_timeout(250)
        page.locator('[role="option"]:visible', has_text="李四").first.click()
        page.wait_for_timeout(250)
        modal.locator(".yz-btn--primary").click()
        page.wait_for_selector('[role=dialog]', state="hidden", timeout=8000)
        page.wait_for_timeout(900)
        ok("已登记缺陷" in page.locator("body").inner_text(), "登记成功后有提示")
        rows = "\n".join(row_texts(page))
        ok(title_new in rows, "新缺陷出现在列表里")
        ok("导出模块" in rows, "新缺陷显示挂在「导出模块」需求下")

        saved = api(f"/api/defects?requirement_id={req_id}", "pm")
        ok(len(saved) == 1, f"接口确认：第二条需求下有 1 条缺陷（{len(saved)}）")
        d = saved[0]
        ok(d["title"] == title_new, "落库标题一致")
        ok(d["severity"] == "P1" and d["status"] == "待处理", "落库严重度 P1 / 状态 待处理")
        ok(d["assignee_name"] == "李四", "落库负责人是李四")
        ok(d["project_id"] == proj_id and d["space_id"] == space["id"], "缺陷按需求反查到项目与空间")
        ok(d["created_by_name"] == "张敏", "记录创建人")
        defect_id = d["id"]

        # ---- 4. 需求 1:N 缺陷 ----
        print("\n### 4. 需求与缺陷一对多")
        title_second = "导出文件名为空"
        api(
            "/api/defects",
            "qa",
            "POST",
            {"requirement_id": req_id, "title": title_second, "severity": "P2"},
        )
        page.locator(".yz-page-head__actions button", has_text="刷新").click()
        page.wait_for_timeout(900)
        pick(page, "按项目筛选", proj_name)
        pick(page, "按需求筛选", "导出模块")
        page.wait_for_timeout(500)
        texts = row_texts(page)
        ok(len(texts) == 2, f"同一条需求下有 2 条缺陷（{len(texts)} 条）")
        ok(title_new in "\n".join(texts) and title_second in "\n".join(texts), "两条缺陷都列出来了")
        page.locator("button", has_text="清除筛选").click()
        page.wait_for_timeout(700)

        # ---- 5. 编辑缺陷：状态 / 严重度 / 负责人 ----
        print("\n### 5. 编辑缺陷")
        # 缺陷表的操作列是 fixed="right"：vxe 把行渲染两份（主表 + 固定区，
        # 同一个 rowid），「编辑」按钮只在固定区那份里 ——
        # 直觉写法 row.locator("button", has_text="编辑") 会一直等到超时。
        row_action(page, title_new, "编辑").click()
        page.wait_for_selector('[role="dialog"]', timeout=6000)
        modal = page.locator('[role="dialog"]').first
        ok("编辑缺陷" in modal.inner_text(), "打开了编辑缺陷弹窗")
        ok(proj_name in modal.inner_text(), "编辑时展示所属项目")
        modal.locator('[role="combobox"][aria-label="缺陷状态"]').click()
        page.wait_for_timeout(250)
        page.locator('[role="option"]:visible', has_text="处理中").first.click()
        page.wait_for_timeout(250)
        modal.locator('[role="combobox"][aria-label="缺陷严重度"]').click()
        page.wait_for_timeout(250)
        page.locator('[role="option"]:visible', has_text="P0").first.click()
        page.wait_for_timeout(250)
        modal.locator('[role="combobox"][aria-label="缺陷负责人"]').click()
        page.wait_for_timeout(250)
        page.locator('[role="option"]:visible', has_text="王芳").first.click()
        page.wait_for_timeout(250)
        modal.locator(".yz-btn--primary").click()
        page.wait_for_selector('[role=dialog]', state="hidden", timeout=8000)
        page.wait_for_timeout(900)
        ok("已保存" in page.locator("body").inner_text(), "保存后有提示")
        row = page.locator(".vxe-body--row", has_text=title_new).first.inner_text()
        ok("处理中" in row, "列表里状态变成处理中")
        ok("P0" in row, "列表里严重度变成 P0")
        ok("王芳" in row, "列表里负责人变成王芳")
        after = api(f"/api/defects?requirement_id={req_id}", "pm")
        hit = next(x for x in after if x["id"] == defect_id)
        ok(hit["status"] == "处理中" and hit["severity"] == "P0", "接口确认状态与严重度已更新")
        ok(hit["assignee_name"] == "王芳", "接口确认负责人已更新")

        # ---- 6. 项目 1:1 看板 ----
        print("\n### 6. 项目与看板一对一")
        board = api(f"/api/projects/{proj_id}/board", "pm")
        overview = api(f"/api/projects/{proj_id}/overview", "pm")
        ok(board["project_id"] == proj_id, "看板接口返回这个项目的看板")
        ok(overview["project"]["board_id"] == board["id"], "概览里的 board_id 与看板接口一致")
        b2 = api(f"/api/projects/{proj_id}/board", "pm")
        ok(b2["id"] == board["id"], "重复查询还是同一块看板（一对一，不会新建第二块）")

        page.goto(f"{UI}/projects/{proj_id}")
        page.wait_for_timeout(1400)
        page.locator("button", has_text="打开看板").first.click()
        page.wait_for_function("() => location.pathname === '/board'", timeout=8000)
        page.wait_for_timeout(700)
        ok(f"project={proj_id}" in page.url, f"项目详情「打开看板」打开的是这个项目的看板（{page.url}）")

        # 收尾：确认缺陷列表接口整体也带需求/项目/空间
        final = api(f"/api/defects?project_id={proj_id}", "pm")
        ok(len(final) >= 4, f"项目下缺陷总数 >= 4（{len(final)}）")
        ok(all(x["requirement_id"] and x["project_id"] == proj_id for x in final), "每条缺陷都有所属需求与项目")
        ok({x["space_id"] for x in final} == {space["id"]}, "缺陷都能按需求反查到同一个空间")

        ok(not errors, f"全程无 JS 异常（{errors[:3]}）")
        ctx.close()
        browser.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

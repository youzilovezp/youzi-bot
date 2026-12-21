"""ui_full_regression.py 的分段实现：设置页、度量页。

单独放一个文件是因为 ui_full_regression.py 已经 500+ 行
（工作守则：文件控制在 500 行以内）。

每个函数接收一个 `Ctx`（页面 + 身份切换 + 接口直连 + 断言记账），
返回值不用，断言直接进 ui_testkit 的全局 passed/failed 列表。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ui_testkit import api as _api
from ui_testkit import ok


@dataclass
class Ctx:
    """分段函数需要的上下文。"""

    page: object
    api: Callable
    as_user: Callable
    toast_text: Callable
    accounts: dict
    pm: str = "pm"
    lead: str = "lead"
    # 飞书 mock 登录用的 open_id（在 accounts 里）
    pm_open_id: str = ""


def check_settings(c: Ctx) -> None:
    """设置页：登录态 / 无本地验证身份 / 飞书 mock 登录 / 登出。"""
    page = c.page
    c.as_user(c.pm, "/settings")
    ok(page.locator("text=已登录").count() >= 1, "设置页能识别当前登录态")
    ok("张敏" in page.locator("body").inner_text(), "显示登录人姓名与角色")

    ok(
        page.locator("#local-user-id").count() == 0,
        "设置页不再有「本地验证身份」（X-User-Id 旁路已删）",
    )

    page.locator('button:has-text("刷新登录态")').click()
    page.wait_for_timeout(800)
    ok("张敏" in page.locator("body").inner_text(), "刷新登录态仍正确")

    # 飞书 mock 登录（整页跳转，回来带 ?login=ok）→ 登出
    page.locator("#mock-open-id").fill(c.pm_open_id)
    page.locator('button:has-text("用飞书登录")').click()
    page.wait_for_timeout(2800)
    ok(
        page.url.endswith("/settings") or "/settings" in page.url,
        f"飞书 mock 登录回到设置页（{page.url}）",
    )
    ok("张敏" in page.locator("body").inner_text(), "mock 登录后显示登录人")
    ok(
        "pmtool_session" in [x["name"] for x in page.context.cookies()],
        "登录后种了 pmtool_session Cookie",
    )
    page.locator('button:has-text("登出")').click()
    page.wait_for_timeout(2000)
    ok("/login" in page.url, f"登出后跳登录页（{page.url}）")
    ok(page.locator("text=已登出").count() >= 1, "登出后有提示")
    ok(
        "pmtool_session" not in [x["name"] for x in page.context.cookies()],
        "登出后 Cookie 已清",
    )


def check_metrics(c: Ctx) -> None:
    """度量页：口径版本 / 指标卡 / 保存视图 / 应用视图 / 删除视图。"""
    page = c.page
    # 视图是按 owner 存的，本段全程用 pm 身份，和后面对 api 的查询身份对齐
    c.as_user(c.pm, "/metrics")
    # 口径版本/计算时间这行已被去掉术语，改成「统计时间范围」。
    # 断言按语义锚点：不要求出现「口径版本」这几个字，但要求页面说清
    # 统计的是哪段时间 —— 这是度量页真正要对用户讲清的事。
    body_txt = page.locator("body").inner_text()
    ok(
        "口径版本" in body_txt or "统计时间范围" in body_txt or "时间范围" in body_txt,
        "度量页说清统计口径与时间范围",
    )
    ok(page.locator(".stat-value, .big").count() >= 3, "团队层三张指标卡")
    # 指标卡的标题改成白话（「一次就验收通过」而不是「一次通过率」）。
    # 按语义锚点找，别绑死整句文案。
    ok("一次就验收通过" in page.locator("body").inner_text(), "有「一次就验收通过」")
    ok("返工率" in page.locator("body").inner_text(), "有「返工率」")
    ok("几次内验收通过" in page.locator("body").inner_text(), "有「几次内验收通过」")

    # docs/11 §3 其余口径的 6 张卡：卡片在，且卡上的数字 = 接口值（界面不另算一套）
    body_text = page.locator("body").inner_text()
    tm = c.api("/api/metrics/team", c.pm)
    for title in (
        "还在做的项目",
        "被打回的轮次",
        "打回的问题数",
        "研发被退回次数",
        "修复时长",
        "返工要等多久",
    ):
        ok(title in body_text, f"有「{title}」卡片")
    for title, expect in (
        ("还在做的项目", tm["in_hand_projects"]["value"]),
        ("被打回的轮次", tm["blocked_rounds_count"]["value"]),
        ("打回的问题数", sum((tm["reject_issue_counts"] or {}).values())),
        ("研发被退回次数", tm["dev_reject_counts"]["value"]),
    ):
        card = page.locator(".n-card", has_text=title).first
        ok(str(expect) in card.inner_text(), f"「{title}」卡上的数字 = 接口值（{expect}）")

    # 保存视图
    page.locator("#view-name").fill("点击验证-我的视图")
    page.locator('button:has-text("保存当前视图")').click()
    page.wait_for_timeout(1500)
    views = c.api("/api/saved-views?scope=metric", c.pm)
    ok(any(v["name"] == "点击验证-我的视图" for v in views), "保存视图落库")
    ok("点击验证-我的视图" in page.locator("body").inner_text(), "保存后出现在列表")

    # 应用视图（切到个人层）
    page.locator('button:has-text("个人层")').click()
    page.wait_for_timeout(800)
    ok(page.locator('[aria-label="选成员"]').count() == 1, "个人层有成员选择器")
    page.locator('[aria-label="选成员"]').click()
    page.wait_for_timeout(400)
    page.locator(".n-base-select-option", has_text="李四").first.click()
    page.wait_for_timeout(300)
    # 按钮文案去术语化后叫「看他的记录」，按语义锚点找，别绑死整句。
    page.locator('button:has-text("看他的记录"), button:has-text("查看事实清单")').first.click()
    page.wait_for_timeout(1500)
    ok("接手过" in page.locator("body").inner_text(), "个人层显示接手计数")

    # 团队层：应用已存视图（它存的是 tab=team）
    page.locator('button:has-text("团队层")').click()
    page.wait_for_timeout(800)
    page.locator(".saved-view button:has-text('点击验证-我的视图')").click()
    page.wait_for_timeout(900)
    ok("已切到视图" in c.toast_text(), "点已存视图可还原")

    # 删除视图
    page.locator(".saved-view").filter(has_text="点击验证-我的视图").locator(
        'button:has-text("删除")'
    ).click()
    page.wait_for_timeout(500)
    ok(page.locator(".n-dialog").count() == 1, "删视图弹确认框")
    page.locator('.n-dialog button:has-text("删除")').last.click()
    page.wait_for_timeout(1500)
    views = c.api("/api/saved-views?scope=metric", c.pm)
    ok(not any(v["name"] == "点击验证-我的视图" for v in views), "删除视图后落库")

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
    """设置页：登录态 / 无本地验证身份 / 不再露登录动作与 Cookie 细节 / 登出。

    2026-12-24（用户按截图红框）：设置页只剩「登录状态 + 登出」与登录方式说明，
    「用飞书登录」「刷新登录态」两个按钮与 pmtool_session Cookie 的说明/行都删了——
    登录入口统一在登录页，Cookie 名是内部实现，不该露给用户。
    这里同时盯着它们没有回来。
    """
    page = c.page
    c.as_user(c.pm, "/settings")
    ok(page.locator("text=已登录").count() >= 1, "设置页能识别当前登录态")
    ok("张敏" in page.locator("body").inner_text(), "显示登录人姓名与角色")

    ok(
        page.locator("#local-user-id").count() == 0,
        "设置页不再有「本地验证身份」（X-User-Id 旁路已删）",
    )

    main = page.locator("main[data-main]")
    ok(
        main.locator('button:has-text("用飞书登录")').count() == 0,
        "设置页没有红框圈掉的「用飞书登录」按钮（登录入口在登录页）",
    )
    ok(
        main.locator('button:has-text("刷新登录态")').count() == 0,
        "设置页没有红框圈掉的「刷新登录态」按钮",
    )
    body_text = page.locator("body").inner_text()
    ok("pmtool_session" not in body_text, "设置页不再露出 pmtool_session Cookie 字样")

    # 登出：清服务端会话 + Cookie，回登录页（设置页仍保留这个动作）
    ok(main.locator('button:has-text("登出")').count() >= 1, "设置页保留「登出」按钮")
    page.locator('button:has-text("登出")').click()
    page.wait_for_timeout(2000)
    ok("/login" in page.url, f"登出后跳登录页（{page.url}）")
    ok(page.locator("text=已登出").count() >= 1, "登出后有提示")
    ok(
        "pmtool_session" not in [x["name"] for x in page.context.cookies()],
        "登出后 Cookie 已清",
    )


def check_metrics(c: Ctx) -> None:
    """度量页 = 两个页签：需求（处理时长/打回）+ 快速跟进（任务统计/时效）。

    两份数据不混在一页：需求按需求聚合，快速跟进按工单聚合。
    """
    page = c.page
    c.as_user(c.pm, "/metrics")
    body = page.locator("body").inner_text()
    rq = c.api("/api/metrics/requirements", c.pm)

    # ---- 页签 1：需求（默认） ----
    for title in ("需求总数", "平均处理时长", "测试打回", "打回问题"):
        ok(title in body, f"度量页「需求」页签有「{title}」统计卡")
    ok(page.locator(".stat-value").count() >= 4, "需求页签的四张统计卡都渲染了")
    ok(str(rq["total"]) in body, f"界面需求总数 = 接口值（{rq['total']}）")
    ok("各需求统计" in body, "有「各需求统计」表")
    ok("平均接受耗时" not in body, "「需求」页签不混入快速跟进的时效统计")

    # ---- 页签 2：快速跟进 ----
    page.locator('.n-tabs-tab:has-text("快速跟进")').click()
    page.wait_for_timeout(1400)
    body = page.locator("body").inner_text()
    st = c.api("/api/metrics/tasks?days=7", c.pm)

    # 四张数：总数 / 已完成 / 未来 1 天内到期 / 已逾期
    # 统计对象是需求（卡片就是需求，1:1），所以标题写「需求总数」
    for title in ("需求总数", "已完成", "未来 1 天内到期", "已逾期"):
        ok(title in body, f"快速跟进页签有「{title}」统计卡")
    ok(page.locator(".stat-value").count() >= 8, "需求概览 + 时效卡都渲染了")
    ok(str(st["total"]) in body, f"界面需求总数 = 接口值（{st['total']}）")
    ok(str(st["closed"]) in body, f"界面已完成 = 接口值（{st['closed']}）")

    # 响应与完成时效（研发响应与完成时效看板）
    for title in ("未接受", "平均接受耗时", "平均完成耗时", "平均未接受挂起"):
        ok(title in body, f"快速跟进页签有「{title}」时效卡")
    for title in (
        "需求状态分布",
        "各列表未完成统计",
        "各月需求量",
        "各成员需求统计",
        "未接受需求挂起时长",
    ):
        ok(title in body, f"有「{title}」")
    ok(str(st["unaccepted"]) in body, f"界面未接受 = 接口值（{st['unaccepted']}）")
    ok("累积完成趋势" in body, "有「近 7 日累积完成趋势」")
    ok(page.locator("svg.chart").count() == 1, "趋势图渲染出来了")

    # 没定截止日期的要单独说明 —— 不然「已逾期 0」会被误读成一切正常
    if st["no_due"] > 0:
        ok("没定截止日期" in body, "写明了有多少条没定截止日期")

    # 换区间：天数切到 14 天，趋势长度跟着变
    page.locator('[aria-label="趋势区间"]').click()
    page.wait_for_timeout(400)
    page.locator('.n-base-select-option:has-text("近 14 日")').first.click()
    page.wait_for_timeout(1200)
    ok("近 14 日累积完成趋势" in page.locator("body").inner_text(), "切到近 14 日")

    # 原来这里还有一段「缺陷管理页」的断言（/defects 独立页）。那个页面已删：
    # 它列的就是 follow-ups 同一批数据，和看板是同一回事（用户拍板彻底删除）。
    # 表的列（编号/标题/项目/所属需求/负责人/截止日期）看板的卡片与弹窗都看得到。

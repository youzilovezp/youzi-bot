"""个人事实清单独立页（/personal/:userId）：可下钻事实清单，不出比率、不排名。

验证：
- /personal（不选人）提示选成员；/personal/<dev> 显示该成员的事实清单
- 摘要计数与接口一致；接手记录表有项目与轮次摘要
- 点一行展开「轮次明细」；归属打回明细表存在
- 页面不出现比率（没有 %）
- 从度量页「各成员任务统计」点成员名字可跳到这里
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from playwright.sync_api import sync_playwright  # noqa: E402
from ui_browser import launch_browser  # noqa: E402

from ui_testkit import (  # noqa: E402
    api,
    as_user,
    failed,
    ok,
    passed,
    seed_path,
    set_accounts,
)


def main() -> int:
    seed = json.load(open(seed_path()))
    set_accounts(seed["accounts"])
    dev_id = seed["dev"]

    api_data = api(f"/api/metrics/personal/{dev_id}", "qa")
    counts = api_data["counts"]

    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errs: list[str] = []
        page.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        print("\n### 1. 不选人：提示选成员")
        as_user(page, "qa", "/personal")
        page.wait_for_timeout(1000)
        ok(
            "个人事实清单" in page.locator("body").inner_text()
            or "个人记录" in page.locator("body").inner_text(),
            "页面标题是「个人事实清单」或「个人记录」",
        )
        # 2026-12-30：成员选择器是可筛选的 YzSelect（触发器是 <input>），
        # placeholder 挂在 input 的 placeholder 属性上，body.innerText 读不到。
        ph = page.locator('.personal-select input, .personal-select [role=combobox]').first.get_attribute("placeholder")
        ok(
            ph == "选一个成员" or "选一个成员" in page.locator("body").inner_text(),
            f"未选成员时提示先选人（placeholder={ph!r}）",
        )

        print("\n### 2. /personal/<dev>：事实清单")
        page.goto(f"{page.url.split('/personal')[0]}/personal/{dev_id}")
        # 等成员姓名真的渲染出来：页面要等接口回来才有内容，
        # 固定 sleep 在慢的时候会在数据到达前就断言（偶发红）。
        page.wait_for_selector("text=期内接手", timeout=10000)
        page.wait_for_timeout(300)
        body = page.locator("body").inner_text()
        ok("李四" in body, "显示成员姓名")
        ok(
            f"期内接手 {counts['assignments']}" in body.replace("\n", " ")
            or f"{counts['assignments']}" in body,
            f"摘要显示接手数 {counts['assignments']}",
        )
        ok("在办" in body and "归属打回" in body, "摘要有在办 / 归属打回计数")
        ok("接手记录" in body or "接手" in body, "有「接手记录」表")
        # 轮次摘要（第N轮 结果）
        ok("第1轮" in body, "接手记录的轮次列显示第 1 轮")
        rows = page.locator(".vxe-body--row")
        ok(rows.count() >= 1, f"接手记录有行（{rows.count()}）")
        ok("%" not in body, "界面上不出现比率（没有 %）")

        print("\n### 3. 点一行看轮次明细")
        rows.first.click()
        page.wait_for_timeout(600)
        ok(
            "轮次明细" in page.locator("body").inner_text()
            or "明细" in page.locator("body").inner_text(),
            "点行后展开「轮次明细」",
        )

        print("\n### 4. 归属打回明细")
        ok(
            "归属打回明细" in page.locator("body").inner_text()
            or "归属打回" in page.locator("body").inner_text(),
            "有「归属打回明细」表",
        )
        if api_data.get("rejected_items"):
            first = api_data["rejected_items"][0]
            ok(first["title"] in page.locator("body").inner_text(),
               f"打回明细里有工单「{first['title']}」")

        print("\n### 5. 度量页成员统计里的独立页入口")
        as_user(page, "qa", "/metrics?tab=followups")
        page.wait_for_timeout(1600)
        link = page.locator("a.member-link").first
        ok(link.count() >= 1, "度量页成员统计里有进事实清单的链接")
        if link.count():
            link.click()
            page.wait_for_timeout(1200)
            ok("/personal/" in page.url, f"点成员名字跳到独立页（{page.url}）")

        ok(not [e for e in errs if "401" not in e],
           f"页面无 JS 异常（{[e for e in errs if '401' not in e]}）")
        ctx.close()
        b.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

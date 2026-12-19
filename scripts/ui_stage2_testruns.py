#!/usr/bin/env python3
"""阶段 2 验证：测试执行记录（test_run），「测试了几次」。

对应 stage2-testruns 的契约：
    能登记一次测试并查回；验收轮次 Tab 能看到每轮测试次数；pytest + 浏览器双验

口径依据：docs/01-solution-v2.md 3.4「测试了几次」双口径
    验收口径 = test_round 数（轮次）
    执行口径 = test_run 数，按 type 分列

登录走真实账号密码。
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

from ui_testkit import expand_password_form  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402


def seed_path() -> str:
    """种子文件路径（可用 PMTOOL_SEED_FILE 覆盖，便于隔离验证）。"""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.environ.get(
        "PMTOOL_SEED_FILE", os.path.join(root, "backups", "ui_full_seed.json")
    )


# 端口可覆盖：本机可能有别的验证占着 18000/5173，抢端口会让它把自己的后端
# 顶掉（表现为 401 / 「open_id 不在白名单」）。
UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5173")
API = os.environ.get("PMTOOL_API", "http://127.0.0.1:18000")

passed: list[str] = []
failed: list[str] = []


def ok(cond: bool, msg: str) -> None:
    if cond:
        passed.append(msg)
        print(f"  ✅ {msg}")
    else:
        failed.append(msg)
        print(f"  ❌ {msg}")


def api(path: str, cookie: str | None = None, method: str = "GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(f"{API}{path}", data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=10) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def session_cookie(page) -> str:
    return "; ".join(f"{c['name']}={c['value']}" for c in page.context.cookies())


def login(page, username: str, password: str) -> None:
    page.goto(f"{UI}/login")
    expand_password_form(page)
    page.locator("#login-username").fill(username)
    page.locator("#login-password").fill(password)
    page.locator("#login-password-submit").click()
    page.wait_for_timeout(1200)


def pick_round(page, round_no: int) -> None:
    """在「所属轮次」下拉里选第 N 轮。

    不能用 .first：轮次下拉的文案是「第 N 轮（待验收）」，而选项里
    「验收」二字会和「测试类型」下拉撞车，必须按轮次号精确定位。
    """
    page.locator('[aria-label="所属轮次"]').click()
    page.wait_for_timeout(400)
    page.locator(".n-base-select-option:visible").filter(
        has_text=f"第 {round_no} 轮"
    ).first.click()
    page.wait_for_timeout(300)


def pick_type(page, type_name: str) -> None:
    """在「测试类型」下拉里选指定类型。

    必须用 :visible 过滤：页面上可能有多个下拉面板残留（隐藏的也算
    .n-base-select-option），不筛会点到看不见的元素上。
    """
    page.locator('[aria-label="测试类型"]').click()
    page.wait_for_timeout(400)
    page.locator(".n-base-select-option:visible").filter(
        has_text=type_name
    ).first.click()
    page.wait_for_timeout(300)


def toast_text(page) -> str:
    return " | ".join(
        m.inner_text().replace("\n", " ") for m in page.locator(".n-message").all()
    )


def reset_db() -> None:
    """重建数据库，让脚本可重复跑。

    上一轮脚本留下的 test_run 会让「查到 N 条」这类断言飘。
    回归脚本的约定就是每次执行前重建（scripts/ui_full_reset.sh）。
    """
    import subprocess
    import time
    import urllib.error

    subprocess.run(
        ["bash", os.path.join(ROOT, "scripts", "ui_full_reset.sh")],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    # reset 脚本会重启后端，等它真的能应答再开浏览器
    for _ in range(30):
        try:
            urllib.request.urlopen(f"{API}/api/health", timeout=2).read()
            return
        except (urllib.error.URLError, OSError):
            time.sleep(1)
    raise RuntimeError("后端 18000 起不来")


def main() -> int:
    seed_file = seed_path()
    reset_db()
    with open(seed_file) as f:
        seed = json.load(f)
    accounts = seed["accounts"]
    project_id = seed["project"]
    round_pending = seed["round_pending"]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 950})
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---------------------------------------------------------------
        print("\n[1] 研发登录，进项目详情的验收轮次 Tab")
        login(page, accounts["dev"]["username"], accounts["dev"]["password"])
        ok("/login" not in page.url, "研发登录成功")

        page.goto(f"{UI}/projects/{project_id}?tab=rounds")
        page.wait_for_timeout(1500)
        ok(page.locator("h3", has_text="验收轮次").count() >= 1, "验收轮次 Tab 有内容")
        ok(
            page.locator("h3", has_text="测试执行记录").count() >= 1,
            "有「测试执行记录」区块",
        )
        ok(
            page.locator("th", has_text="测试次数").count() >= 1,
            "轮次表格有「测试次数」列",
        )

        # ---------------------------------------------------------------
        print("\n[2] 研发登记一次自测")
        cookie = session_cookie(page)
        pick_round(page, 2)
        page.locator("#run-result").fill("自测通过")
        page.locator("button", has_text="登记这次测试").click()
        page.wait_for_timeout(1500)

        ok("已登记一次测试" in toast_text(page), f"登记成功提示（{toast_text(page)}）")

        # 落库确认
        runs = api(f"/api/rounds/{round_pending}/runs", cookie)
        ok(len(runs) >= 1, f"后端查到测试记录（{len(runs)} 条）")
        mine = [r for r in runs if r["result"] == "自测通过"]
        ok(len(mine) >= 1, f"记录内容对（{len(mine)} 条同名）")
        ok(mine and mine[0]["type"] == "自测", "类型是自测")
        ok(mine and mine[0]["runner_name"], f"执行人带出名字（{mine and mine[0]['runner_name']}）")

        # 表格里能看到
        ok(
            page.locator("td", has_text="自测通过").count() >= 1,
            "明细表里能看到刚登记的记录",
        )

        # ---------------------------------------------------------------
        print("\n[3] 轮次表的「测试次数」同步更新")
        counts = api(f"/api/projects/{project_id}/test-counts", cookie)
        ok(counts["runs_total"] >= 1, f"执行口径统计 = {counts['runs_total']}")
        ok(counts["rounds_total"] >= 1, f"验收口径统计 = {counts['rounds_total']}")
        ok(
            counts["runs_by_type"].get("自测", 0) >= 1,
            f"按类型分列（{counts['runs_by_type']}）",
        )
        ok(
            page.locator("td", has_text="次").count() >= 1,
            "轮次行显示「N 次」",
        )

        # ---------------------------------------------------------------
        print("\n[4] 研发登记「验收」类型被拒（不能虚增验收执行次数）")
        pick_type(page, "验收")
        page.locator("#run-result").fill("想虚增验收次数")
        page.locator("button", has_text="登记这次测试").click()
        page.wait_for_selector(".field-error", timeout=8000)
        err = page.locator(".field-error").first
        ok(err.count() >= 1 and "验收" in err.inner_text(), f"给出拒绝原因（{err.inner_text() if err.count() else '无'}）")
        runs2 = api(f"/api/rounds/{round_pending}/runs", cookie)
        ok(
            len([r for r in runs2 if r["result"] == "想虚增验收次数"]) == 0,
            "没落库",
        )

        # ---------------------------------------------------------------
        print("\n[5] 验收人可登记验收与自动化类型")
        ctx2 = browser.new_context(viewport={"width": 1440, "height": 950})
        page2 = ctx2.new_page()
        login(page2, accounts["qa"]["username"], accounts["qa"]["password"])
        qa_cookie = session_cookie(page2)
        page2.goto(f"{UI}/projects/{project_id}?tab=rounds")
        page2.wait_for_timeout(1500)

        pick_round(page2, 2)
        pick_type(page2, "自动化")
        page2.locator("#run-result").fill("CI 全绿")
        page2.locator("#run-ref").fill("CI-2024-0099")
        page2.locator("button", has_text="登记这次测试").click()
        page2.wait_for_timeout(1500)

        ok("已登记一次测试" in toast_text(page2), f"验收人登记成功（{toast_text(page2)}）")
        runs3 = api(f"/api/rounds/{round_pending}/runs", qa_cookie)
        auto = [r for r in runs3 if r["type"] == "自动化"]
        ok(len(auto) == 1, "自动化类型落库")
        ok(auto and auto[0]["external_ref"] == "CI-2024-0099", "外部引用存对")

        counts2 = api(f"/api/projects/{project_id}/test-counts", qa_cookie)
        ok(
            counts2["runs_by_type"].get("自动化", 0) == 1,
            f"按类型分列含自动化（{counts2['runs_by_type']}）",
        )
        ctx2.close()

        # ---------------------------------------------------------------
        print("\n[6] 证据链接是安全的 http(s)")
        ctx3 = browser.new_context(viewport={"width": 1440, "height": 950})
        page3 = ctx3.new_page()
        login(page3, accounts["qa"]["username"], accounts["qa"]["password"])
        qa_cookie3 = session_cookie(page3)
        page3.goto(f"{UI}/projects/{project_id}?tab=rounds")
        page3.wait_for_timeout(1500)
        pick_round(page3, 2)
        page3.locator("#run-evidence").fill("javascript:alert(1)")
        page3.locator("button", has_text="登记这次测试").click()
        page3.wait_for_selector(".field-error", timeout=8000)
        err3 = page3.locator(".field-error").first
        ok(err3.count() >= 1 and "http" in err3.inner_text(), f"拒绝非 http 链接（{err3.inner_text() if err3.count() else '无'}）")
        ctx3.close()

        # ---------------------------------------------------------------
        print("\n[7] 无 JS 报错")
        ok(not errors, f"页面无 JS 异常（{errors[:3]}）")

        browser.close()

    print(f"\n通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  ❌ {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

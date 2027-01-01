#!/usr/bin/env python3
"""阶段 4 验证：lead 纠错界面（工单详情弹窗里的「改这条记录」）。

对应 stage4-correct 的契约：lead 能在界面改责任归属与时间戳，必须填原因；
非 lead 看不到入口；浏览器实测。

2026-12-24 起「改记录」不再有独立页（侧栏入口也删了）：纠错动作长在
看板 → 工单详情弹窗的「改这条记录 / 改打回时间」两个按钮上，仅管理员可见。

要点：
- 只有管理员能看到「改这条记录 / 改打回时间」（非管理员连按钮都不该有）
- 理由必须填（不填不能提交）
- 纠错不覆盖原值：原记录保留，新记录 supersedes 原记录
- 改打回时间写 rejections.rejected_at
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request

from ui_testkit import (  # noqa: E402
    expand_password_form,
    pick_datetime,
    reset_db as reset_db_shared,
    suppress_onboarding,
)

from playwright.sync_api import sync_playwright
from ui_browser import launch_browser  # noqa: E402


def seed_path() -> str:
    """种子文件路径（可用 PMTOOL_SEED_FILE 覆盖，便于隔离验证）。"""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.environ.get(
        "PMTOOL_SEED_FILE", os.path.join(root, "backups", "ui_full_seed.json")
    )


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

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
    suppress_onboarding(page)
    page.goto(f"{UI}/login")
    expand_password_form(page)
    page.locator("#login-username").fill(username)
    page.locator("#login-password").fill(password)
    page.locator("#login-password-submit").click()
    # 等真的离开登录页，而不是固定睡 1500ms：串行回归里机器忙的时候
    # 登录跳转没走完，下一句「lead 登录成功」就误判成失败（实测偶发）。
    # 但**登录失败也要能返回**（脚本后面故意用停用账号/旧密码登录，断言「登录被拒」），
    # 所以两个条件谁先到算谁：跳走 = 成功，页面上出现错误提示 = 失败。
    page.wait_for_function(
        """() => !location.pathname.startsWith('/login')
                 || !!document.querySelector('.login-error, .yz-input--error')""",
        timeout=20000,
    )


def toast_text(page) -> str:
    return " | ".join(
        m.inner_text().replace("\n", " ") for m in page.locator("li.yz-toast").all()
    )


def reset_db() -> None:
    reset_db_shared()


def open_card(page, code: str) -> None:
    """在「全部项目 + 表格视图」里按下编号打开那张工单的详情弹窗。"""
    page.goto(f"{UI}/board?view=table&project=all")
    page.wait_for_selector(".bl-row", timeout=15000)
    page.locator(".bl-row", has_text=code).first.click()
    page.wait_for_timeout(1200)


def main() -> int:
    reset_db()
    seed_file = seed_path()
    with open(seed_file) as f:
        seed = json.load(f)
    accounts = seed["accounts"]

    with sync_playwright() as p:
        browser = launch_browser(p)

        # ---------------------------------------------------------------
        print("\n[1] lead 登录，工单详情弹窗里有「改这条记录」")
        ctx = browser.new_context(viewport={"width": 1440, "height": 950})
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        login(page, accounts["lead"]["username"], accounts["lead"]["password"])
        ok("/login" not in page.url, "lead 登录成功")
        cookie = session_cookie(page)

        fus_before = api("/api/follow-ups", cookie)
        target = next((f for f in fus_before if f["title"].startswith("登录态")), None)
        ok(target is not None, "种子里有「登录态…」那张工单")
        if target is None:
            return 1

        ok(
            page.locator(".yz-nav-item", has_text="改记录").count() == 0,
            "侧栏没有「改记录」入口了",
        )
        open_card(page, target["code"])
        ok(page.locator('[role=dialog]').count() >= 1, "工单详情弹窗打开")
        ok(
            page.locator("button", has_text="修改记录").count() >= 1,
            "lead 看得到「修改记录」",
        )
        ok(
            page.locator("button", has_text="修改打回时间").count() >= 1,
            "打回生成的工单上还有「修改打回时间」（lead）",
        )

        # ---------------------------------------------------------------
        print("\n[2] 非管理员看不到这两个入口")
        for who in ("dev", "qa"):
            ctx2 = browser.new_context(viewport={"width": 1440, "height": 950})
            page2 = ctx2.new_page()
            login(page2, accounts[who]["username"], accounts[who]["password"])
            ok(
                page2.locator(".yz-nav-item", has_text="改记录").count() == 0,
                f"{who} 的侧栏没有「改记录」入口",
            )
            open_card(page2, target["code"])
            ok(
                page2.locator("button", has_text="修改记录").count() == 0,
                f"{who} 在工单弹窗里看不到「修改记录」",
            )
            ok(
                page2.locator("button", has_text="修改打回时间").count() == 0,
                f"{who} 在工单弹窗里看不到「修改打回时间」",
            )
            ctx2.close()

        # ---------------------------------------------------------------
        print("\n[3] 打开修改记录弹窗")
        page.locator("button", has_text="修改记录").first.click()
        page.wait_for_timeout(700)
        corr = page.locator(".yz-modal:has(#correct-reason)")
        ok(corr.count() >= 1, "修改记录弹窗打开")
        ok(
            "修改原因" in (corr.first.inner_text() if corr.count() else ""),
            "弹窗里有必填的修改原因字段",
        )

        # ---------------------------------------------------------------
        print("\n[4] 不填理由不能提交")
        corr.locator("[aria-label='修改责任归属']").click()
        page.wait_for_timeout(300)
        corr.locator("[aria-label='新的责任归属']").click()
        page.wait_for_timeout(400)
        page.locator('[role=option]:visible', has_text="需求").first.click()
        page.wait_for_timeout(300)
        corr.locator("button", has_text="保存修改").click()
        page.wait_for_timeout(600)
        err = corr.locator(".yz-field__error")
        ok(err.count() >= 1, "不填理由被拦住")
        ok(
            "修改原因" in (err.first.inner_text() if err.count() else ""),
            f"提示内容对（{err.first.inner_text() if err.count() else '无'}）",
        )

        # ---------------------------------------------------------------
        print("\n[5] 填理由 + 提交")
        corr.locator("#correct-reason").fill("责任归属填错了，实际是需求方的问题")
        corr.locator("button", has_text="保存修改").click()
        page.wait_for_timeout(1800)

        ok(
            ("已修改" in toast_text(page) or "纠错已记录" in toast_text(page)),
            f"纠错成功提示（{toast_text(page)}）",
        )

        # 落库确认：原行仍在（superseded_by 非空），新行生效
        fus_after = api("/api/follow-ups", cookie)
        old = next((f for f in fus_after if f["id"] == target["id"]), None)
        ok(old is None, "原工单不再出现在活跃列表（已作废）")

        # 审计里有这次纠错
        events = api(f"/api/follow-ups/{target['id']}/events", cookie)
        ok(len(events) >= 1, f"原工单留下了纠错链（{len(events)} 条事件）")

        # ---------------------------------------------------------------
        print("\n[6] 纠错写新记录，不覆盖原值")
        chk = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys;sys.path.insert(0,'src');"
                    "import os;os.environ['DATABASE_URL']=os.environ.get('DATABASE_URL') or ("
                    "'postgresql+psycopg://%s:%s@%s:%s/%s' % ("
                    "os.environ.get('PMTOOL_DB_USER') or os.environ.get('POSTGRES_USER') or 'postgres',"
                    "os.environ.get('PMTOOL_DB_PASSWORD') or os.environ.get('POSTGRES_PASSWORD') or 'postgres',"
                    "os.environ.get('PMTOOL_DB_HOST','127.0.0.1'),"
                    "os.environ.get('PMTOOL_DB_PORT','5433'),"
                    "os.environ.get('PMTOOL_DB_NAME','pmtool_dev')));"
                    "from pmtool.db import make_engine,make_session_factory;"
                    "from pmtool.models import FollowUp;"
                    "f=make_session_factory(make_engine(os.environ['DATABASE_URL']));"
                    "sess=f();"
                    "rows=sess.query(FollowUp).filter(FollowUp.title.like('登录态%')).all();"
                    "print('ROWS', len(rows));"
                    "[print('ROW', r.responsibility, 'sup_by=', r.superseded_by, "
                    "'supes=', r.supersedes_id) for r in rows];"
                    "sess.close()"
                ),
            ],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        chain = chk.stdout.strip()
        ok("ROWS 2" in chain, f"原行与新行都在库里（{chain or chk.stderr[:200]}）")
        ok("sup_by= None" in chain, "新行没有被作废（它是当前有效行）")
        ok(
            chain.count("supes= None") == 1,
            "原行被标了作废、新行指回原行（supersedes_id 链完整）",
        )

        # ---------------------------------------------------------------
        print("\n[7] 改打回时间（工单弹窗里的「改打回时间」）")
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
        page.goto(f"{UI}/board?view=table&project=all")
        page.wait_for_selector(".bl-row", timeout=15000)
        # 挑一张「验收打回生成」的工单（有 rejection_id）打开
        rej_fu = api("/api/follow-ups", cookie)
        rej_target = next((f for f in rej_fu if f.get("rejection_id")), None)
        ok(rej_target is not None, "列表里有打回生成的工单")
        if rej_target is not None:
            page.locator(".bl-row", has_text=rej_target["code"]).first.click()
            page.wait_for_timeout(1200)
            page.locator("button", has_text="修改打回时间").first.click()
            page.wait_for_timeout(700)
            rej_modal = page.locator(".yz-modal:has(#rejection-reason)")
            ok(rej_modal.count() >= 1, "修改打回时间弹窗打开")

            before_rej = api("/api/rejections", cookie)
            ok(len(before_rej) >= 1, f"打回记录有 {len(before_rej)} 条")
            rej_before = before_rej[0]["rejected_at"]

            # 不填理由
            rej_modal.locator("button", has_text="保存修改").click()
            page.wait_for_timeout(600)
            ok(rej_modal.locator(".yz-field__error").count() >= 1, "不填理由被拦")

            # 填理由并改时间（datetime 模式：面板里选日期 + 填时分 + 点「确定」）
            pick_datetime(page, rej_modal.locator(".corr-datetime .yz-date__trigger"), "2026-12-18 09:15")
            page.wait_for_timeout(300)
            rej_modal.locator("#rejection-reason").fill("打回时间录错了")
            rej_modal.locator("button", has_text="保存修改").click()
            page.wait_for_timeout(1800)
            ok(
                "已修改" in toast_text(page),
                f"改打回时间成功（{toast_text(page)}）",
            )

            after_rej = api("/api/rejections", cookie)
            changed = next(
                (r for r in after_rej if r["id"] == before_rej[0]["id"]), None
            )
            ok(changed is not None, "还能查到这条打回记录")
            ok(
                changed and changed["rejected_at"] != rej_before,
                f"打回时间已变（{rej_before} → {changed and changed['rejected_at']}）",
            )

        # ---------------------------------------------------------------
        print("\n[8] 无 JS 报错")
        ok(not errors, f"页面无 JS 异常（{errors[:3]}）")

        browser.close()

    print(f"\n通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  ❌ {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

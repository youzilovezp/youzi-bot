#!/usr/bin/env python3
"""阶段 4 验证：lead 纠错界面。

对应 stage4-correct 的契约：
    lead 能在界面改责任归属与时间戳，必须填原因；非 lead 看不到入口；浏览器实测

要点：
- 只有 lead 能看到「纠错」入口（非 lead 连按钮都不该有）
- 理由必须填（不填不能提交）
- 纠错不覆盖原值：原记录保留，新记录 supersedes 原记录
- 纠打回时间改 rejections.rejected_at
"""

from __future__ import annotations

import json
import re
import os
import sys
import urllib.error
import urllib.request

from ui_testkit import expand_password_form, reset_db as reset_db_shared  # noqa: E402

from playwright.sync_api import sync_playwright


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
    page.goto(f"{UI}/login")
    expand_password_form(page)
    page.locator("#login-username").fill(username)
    page.locator("#login-password").fill(password)
    page.locator("#login-password-submit").click()
    page.wait_for_timeout(1500)


def toast_text(page) -> str:
    return " | ".join(
        m.inner_text().replace("\n", " ") for m in page.locator(".n-message").all()
    )


def reset_db() -> None:
    reset_db_shared()


def main() -> int:
    reset_db()
    seed_file = seed_path()
    with open(seed_file) as f:
        seed = json.load(f)
    accounts = seed["accounts"]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ---------------------------------------------------------------
        print("\n[1] lead 登录，快速跟进页有「纠错」入口")
        ctx = browser.new_context(viewport={"width": 1440, "height": 950})
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        login(page, accounts["lead"]["username"], accounts["lead"]["password"])
        page.goto(f"{UI}/corrections")
        page.wait_for_timeout(1800)
        cookie = session_cookie(page)
        ok("/login" not in page.url, "lead 登录成功")
        ok("/corrections" in page.url, "能打开 /corrections")

        corr_btns = page.locator("button", has_text=re.compile("纠错|改记录|改这条"))
        ok(corr_btns.count() >= 1, f"有「纠错」按钮（{corr_btns.count()} 个）")
        ok(
            page.locator(".n-menu-item-content", has_text=re.compile("纠错|改记录|改这条")).count() >= 1,
            "主导航有「纠错」入口（lead 可见）",
        )

        # ---------------------------------------------------------------
        print("\n[2] 非 lead 看不到纠错入口")
        ctx2 = browser.new_context(viewport={"width": 1440, "height": 950})
        page2 = ctx2.new_page()
        login(page2, accounts["dev"]["username"], accounts["dev"]["password"])
        page2.goto(f"{UI}/corrections")
        page2.wait_for_timeout(1800)
        ok(
            page2.locator("button", has_text=re.compile("纠错|改记录|改这条")).count() == 0,
            "研发在纠错页看不到「纠错」按钮",
        )
        ok(
            page2.locator(".n-menu-item-content", has_text=re.compile("纠错|改记录|改这条")).count() == 0,
            "研发的主导航没有「纠错」入口",
        )
        ctx3 = browser.new_context(viewport={"width": 1440, "height": 950})
        page3 = ctx3.new_page()
        login(page3, accounts["qa"]["username"], accounts["qa"]["password"])
        page3.goto(f"{UI}/corrections")
        page3.wait_for_timeout(1800)
        ok(
            page3.locator("button", has_text=re.compile("纠错|改记录|改这条")).count() == 0,
            "验收人在纠错页看不到「纠错」按钮",
        )
        ok(
            page3.locator(".n-menu-item-content", has_text=re.compile("纠错|改记录|改这条")).count() == 0,
            "验收人的主导航没有「纠错」入口",
        )
        ctx2.close()
        ctx3.close()

        # ---------------------------------------------------------------
        print("\n[3] 打开纠错弹窗")
        page.locator("button", has_text=re.compile("纠错|改记录|改这条")).first.click()
        page.wait_for_timeout(700)
        ok(page.locator(".n-modal").count() >= 1, "纠错弹窗打开")
        ok(
            page.locator(".n-modal").inner_text().find("理由") >= 0
            or page.locator(".n-modal").inner_text().find("为什么改") >= 0,
            "弹窗里有必填的修改原因字段",
        )

        # 记录纠错前的状态
        fus_before = api("/api/follow-ups", cookie)
        target = fus_before[0]

        # ---------------------------------------------------------------
        print("\n[4] 不填理由不能提交")
        page.locator('[aria-label="纠错责任归属"], [aria-label="修改问题出在谁身上"]').click()
        page.wait_for_timeout(300)
        page.locator(".n-modal button", has_text=re.compile("提交纠错|确认修改")).click()
        page.wait_for_timeout(600)
        err = page.locator(".n-modal .field-error")
        ok(err.count() >= 1, "给出「要填理由」的提示")
        ok(
            ("理由" in (err.first.inner_text() if err.count() else "")
             or "为什么改" in (err.first.inner_text() if err.count() else "")),
            f"提示内容对（{err.first.inner_text() if err.count() else '无'}）",
        )

        # ---------------------------------------------------------------
        print("\n[5] 选字段 + 填理由 + 提交")
        # 责任归属改成「需求」
        page.locator(
            ".n-modal [aria-label='新的责任归属'], .n-modal [aria-label='改成谁负责']"
        ).click()
        page.wait_for_timeout(400)
        page.locator(".n-base-select-option:visible", has_text="需求").first.click()
        page.wait_for_timeout(300)
        page.locator("#correct-reason").fill("责任归属填错了，实际是需求方的问题")
        page.locator(".n-modal button", has_text=re.compile("提交纠错|确认修改")).click()
        page.wait_for_timeout(1800)

        ok(
            ("纠错已记录" in toast_text(page) or "已修改" in toast_text(page)),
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
        import subprocess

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
        print("\n[7] 纠错页的打回时间 Tab + 纠时间")
        page.goto(f"{UI}/corrections")
        page.wait_for_timeout(1800)
        # 切到「打回时间纠错」Tab
        page.locator(".n-tabs-tab", has_text=re.compile("打回时间纠错|打回时间")).click()
        page.wait_for_timeout(1200)
        ok(
            page.locator("button", has_text=re.compile("纠时间|改时间")).count() >= 1,
            "有「纠时间」按钮",
        )

        before_rej = api("/api/rejections", cookie)
        ok(len(before_rej) >= 1, f"打回记录有 {len(before_rej)} 条")
        rej_before = before_rej[0]["rejected_at"]

        page.locator("button", has_text=re.compile("纠时间|改时间")).first.click()
        page.wait_for_timeout(700)
        ok(page.locator(".n-modal").count() >= 1, "纠打回时间弹窗打开")

        # 不填理由
        page.locator(".n-modal button", has_text=re.compile("提交纠错|确认修改")).click()
        page.wait_for_timeout(600)
        ok(
            page.locator(".n-modal .field-error").count() >= 1,
            "不填理由被拦",
        )

        # 填理由并改时间
        page.locator("#rejection-time").fill("2026-12-18 09:15")
        page.locator("#rejection-reason").fill("打回时间录错了")
        page.locator(".n-modal button", has_text=re.compile("提交纠错|确认修改")).click()
        page.wait_for_timeout(1800)
        ok(
            ("打回时间已纠错" in toast_text(page) or "已改好" in toast_text(page)),
            f"纠时间成功（{toast_text(page)}）",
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
        print("\n[8] 非 lead 在纠错页看不到任何纠错按钮")
        ctx4 = browser.new_context(viewport={"width": 1440, "height": 950})
        page4 = ctx4.new_page()
        login(page4, accounts["qa"]["username"], accounts["qa"]["password"])
        page4.goto(f"{UI}/corrections")
        page4.wait_for_timeout(1800)
        ok(
            page4.locator("button", has_text=re.compile("纠错|改记录|改这条")).count() == 0,
            "验收人看不到「纠错」按钮",
        )
        ok(
            page4.locator("button", has_text=re.compile("纠时间|改时间")).count() == 0,
            "验收人看不到「纠时间」按钮",
        )
        ok(
            ("lead" in page4.locator("main").inner_text()
             or "管理员" in page4.locator("main").inner_text()),
            "并明确提示非 lead 不能纠错",
        )
        ctx4.close()

        # ---------------------------------------------------------------
        print("\n[9] 无 JS 报错")
        ok(not errors, f"页面无 JS 异常（{errors[:3]}）")

        browser.close()

    print(f"\n通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  ❌ {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

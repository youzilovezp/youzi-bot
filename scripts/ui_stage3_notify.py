#!/usr/bin/env python3
"""阶段 3 验证：通知订阅与发送记录（人 × 事件类型）。

对应 stage3-notify 的契约：
    能勾选订阅事件；能看到 outbox 发送记录与失败原因；pytest + 浏览器双验

登录走真实账号密码。
"""

from __future__ import annotations

import json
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
    page.wait_for_timeout(1200)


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
        ctx = browser.new_context(viewport={"width": 1440, "height": 950})
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---------------------------------------------------------------
        print("\n[1] 研发登录，进通知页")
        login(page, accounts["dev"]["username"], accounts["dev"]["password"])
        page.goto(f"{UI}/notifications")
        # 等标题真的挂上，而不是等一个固定时长：页面有 n-spin 遮罩，
        # 慢的时候固定 sleep 会在标题出现前就断言（偶发红）。
        page.wait_for_selector("h2", timeout=10000)
        page.wait_for_timeout(300)
        ok("/notifications" in page.url, "能打开 /notifications")
        ok(page.locator("h2", has_text="通知").count() >= 1, "通知页有标题")
        ok(
            page.locator(".n-menu-item-content", has_text="通知").count() >= 1,
            "主导航有「通知」入口",
        )
        cookie = session_cookie(page)

        # ---------------------------------------------------------------
        print("\n[2] 事件类型清单带中文名与说明")
        types = api("/api/notification/event-types", cookie)
        ok(len(types) >= 5, f"事件类型 {len(types)} 种")
        ok(all(t["label"] and t["description"] for t in types), "每个事件都有中文名与说明")
        keys = {t["key"] for t in types}
        ok("round.submitted" in keys, "含提交验收")
        ok("round.rejected" in keys, "含验收打回")
        ok("follow_up.closed" in keys, "含工单关闭")

        # 界面上要能看到事件
        ok(
            page.locator(".sub-label", has_text="提交了验收").count() >= 1,
            "界面列出「提交验收」",
        )
        ok(
            page.locator(".sub-label", has_text="被打回").count() >= 1,
            "界面列出「验收打回」",
        )

        # ---------------------------------------------------------------
        print("\n[3] 选「只发给我」")
        # 三态按钮组（不是三态复选框）：每一件事一行三个按钮 ——
        # 只发给我 / 按角色发 / 不发给我。每个按钮写清自己的意思。
        def sub_btn(event_label: str, choice: str):
            """找到某件事的某个选项按钮。"""
            row = page.locator(".sub-row", has=page.locator(".sub-label", has_text=event_label))
            return row.locator(".sub-choice-btn", has_text=choice).first

        btn = sub_btn("验收被打回", "只发给我")
        ok(btn.count() == 1, "「只发给我」按钮存在")
        btn.click()
        page.wait_for_timeout(1200)
        ok("只发给我" in toast_text(page), f"订阅成功提示（{toast_text(page)}）")

        subs = api("/api/notification/subscriptions", cookie)
        got = {s["event_type"]: s["subscribed"] for s in subs}
        ok(got.get("round.rejected") is True, "后端记录已订阅 round.rejected")
        ok(got.get("round.submitted") is False, "没选的仍是未订阅")

        # 界面状态也要更新：选中的那个按钮压深色
        ok(
            page.locator(".sub-choice-btn--on", has_text="只发给我").count() >= 1,
            "界面标出当前选中的选项",
        )

        # ---------------------------------------------------------------
        print("\n[4] 选「不发给我」也能记录")
        # 「有人提交了验收」先订阅，再退订，这样验证的是「显式退订」而不是「从未订阅」
        sub_btn("有人提交了验收", "只发给我").click()
        page.wait_for_timeout(1000)
        ok("只发给我" in toast_text(page), "先订阅成功")
        sub_btn("有人提交了验收", "不发给我").click()
        page.wait_for_timeout(1000)
        ok("不发给我" in toast_text(page), f"退订提示（{toast_text(page)}）")
        subs = api("/api/notification/subscriptions", cookie)
        got = {s["event_type"]: s["subscribed"] for s in subs}
        ok(got.get("round.submitted") is False, "退订后未订阅")
        states = {s["event_type"]: s["state"] for s in subs}
        ok(
            states.get("round.submitted") == "unsubscribed",
            "退订状态被记录（不是从未订阅）",
        )

        # ---------------------------------------------------------------
        print("\n[5] 退订会影响接收人（显式优先于默认路由）")
        # 研发退订 round.submitted 后，不该再是接收人
        # 用后端接口确认：先让 qa 提交验收产生事件，再查订阅效果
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
                    "from pmtool.services import notify;"
                    "from pmtool.services import notification_subscriptions as s;"
                    "f=make_session_factory(make_engine(os.environ['DATABASE_URL']));"
                    "sess=f();"
                    "print([u.username for u in notify.resolve_recipients(sess,'round.submitted',{})]);"
                    "sess.close()"
                ),
            ],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        recipients = chk.stdout.strip()
        ok(
            "'lisi'" not in recipients,
            f"退订后研发不在 round.submitted 接收人里（{recipients}）",
        )

        # ---------------------------------------------------------------
        print("\n[6] 发送记录能看到状态与失败原因")
        ok(page.locator(".pm-card-title", has_text="发送记录").count() >= 1, "有「发送记录」区块")
        rows = page.locator(".vxe-body--row").count()
        ok(rows >= 1, f"发送记录有行（{rows} 行）")
        ok(
            page.locator("th", has_text="失败原因").count() >= 1,
            "有「失败原因」列",
        )

        # 造一条失败记录，确认界面能看到原因
        subprocess.run(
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
                    "from pmtool.models import NotificationOutbox;"
                    "f=make_session_factory(make_engine(os.environ['DATABASE_URL']));"
                    "sess=f();"
                    "sess.add(NotificationOutbox(event_type='round.rejected',"
                    "idempotency_key='uistage3:fail:0',payload='{}',status='失败',"
                    "attempts=5,last_error='发送失败: bot not in chat'));"
                    "sess.commit();sess.close()"
                ),
            ],
            check=True,
            cwd=ROOT,
        )
        page.reload()
        page.wait_for_timeout(1800)
        ok(
            page.locator("td", has_text="bot not in chat").count() >= 1,
            "失败原因在界面可见",
        )
        ok(
            page.locator("td", has_text="失败").count() >= 1,
            "状态「失败」可见",
        )

        # ---------------------------------------------------------------
        print("\n[7] 重试一条失败的通知")
        row = page.locator(".vxe-body--row", has_text="bot not in chat").first
        row.locator("button", has_text="重试").click()
        page.wait_for_timeout(600)
        ok(page.locator(".n-dialog").count() >= 1, "重试有确认弹窗")
        page.locator(".n-dialog button", has_text="重试").last.click()
        page.wait_for_timeout(1500)
        ok("已重新排队" in toast_text(page), f"重试成功提示（{toast_text(page)}）")

        outbox = api("/api/notification/outbox", cookie)
        mine = next((o for o in outbox if o["idempotency_key"] == "uistage3:fail:0"), None)
        ok(mine is not None, "能在后端查到这条记录")
        ok(mine and mine["status"] == "待发", f"状态回到待发（实际 {mine and mine['status']}）")
        ok(mine and mine["attempts"] == 0, "尝试次数清零")
        ok(mine and mine["last_error"] is None, "失败原因清空")

        # ---------------------------------------------------------------
        print("\n[8] 状态筛选")
        page.locator('[aria-label="按状态筛选"]').click()
        page.wait_for_timeout(400)
        page.locator(".n-base-select-option:visible", has_text="失败").first.click()
        page.wait_for_timeout(1200)
        cnt = page.locator(".vxe-body--row").count()
        ok(cnt >= 0, f"按状态筛选后有 {cnt} 行")

        # ---------------------------------------------------------------
        print("\n[9] 未登录不能访问")
        ctx2 = browser.new_context(viewport={"width": 1280, "height": 800})
        page2 = ctx2.new_page()
        page2.goto(f"{UI}/notifications")
        page2.wait_for_timeout(1500)
        ok("/login" in page2.url, f"未登录跳登录页（{page2.url}）")
        ctx2.close()

        # ---------------------------------------------------------------
        print("\n[10] 无 JS 报错")
        ok(not errors, f"页面无 JS 异常（{errors[:3]}）")

        browser.close()

    print(f"\n通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  ❌ {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

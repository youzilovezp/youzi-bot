#!/usr/bin/env python3
"""多角色全功能回归：每个角色都真的登录、真的点、真的回读。

为什么要有这个脚本：
现有脚本大多只测一个角色。「功能能不能用」和「这个角色能不能用」是两件事：
入口在不在、按钮点得动吗、点了会不会被后端拒、拒了给不给得住的理由，
都要拿每个角色各走一遍才算数。

覆盖的角色（种子里的五个账号，密码各自不同）：
    pm    张敏  项目 PM，管台账、建项目、指派研发、提交验收
    dev   李四  研发，只提交自己的验收、开始处理自己接手的工单
    dev2  王五  研发，没被指派，验证「没份的人真的不行」
    qa    王芳  验收，判通过 / 判打回、填责任归属与严重度
    lead  李总  管理员，改记录（在工单弹窗里）、管人、撤销
    admin admin  迁移自动建的默认管理员

判据分两类，两类都要：
    界面 —— 真的点进去看得到吗（菜单、按钮、表单）
    数据 —— 直连后端回读，确认操作真的落库，或真的被拒（403/400）

跑法（要一套已在跑的隔离栈）：
    PMTOOL_UI=http://127.0.0.1:5321 PMTOOL_API=http://127.0.0.1:5921 \
        .venv/bin/python scripts/ui_roles_test.py
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_testkit import (  # noqa: E402
    API,
    UI,
    as_user,
    failed,
    load_accounts,
    ok,
    passed,
    seed_path,
    set_accounts,
)


def login(page, username: str, password: str) -> None:
    """真的走账号密码登录（不是塞 token、不是改 localStorage）。

    登出后要等登录表单真的出现：logout 请求与页面 onMounted 里的
    resolveAuth 谁先落地是不定的（logout 后落地时，resolveAuth 拿到旧会话，
    Login.vue 直接弹去业务页，表单根本不渲染 —— 表现为「偶发」）。
    详见 ui_testkit._login_in_page 的说明。
    """
    from ui_testkit import _login_in_page
    _login_in_page(page, username, password)


def api_raw(path: str, who: str, method: str, body=None, accounts=None):
    """直连后端。返回 (status, payload)：status 用来断言「被拒」。

    ui_testkit.api() 只在成功时返回，403 会抛异常 —— 这里要断言「被拒」，
    所以自己发一遍，把状态码带出来。

    **method 没有默认值**：漏写会发成 GET，后端对只有 POST 的路由回 405，
    而 405 看起来像「接口不存在」，很容易被误读成产品缺功能。
    """
    accounts = accounts or load_accounts()
    acc = accounts[who]
    token = api_token(acc["username"], acc["password"])
    body_json = json.dumps(body).encode() if body is not None else None
    last = (0, None)
    for attempt in range(4):
        req = urllib.request.Request(
            f"{API}{path}", data=body_json, method=method,
            headers={"Authorization": f"Bearer {token}"},
        )
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                payload = json.loads(raw)
            except Exception:
                payload = raw.decode("utf-8", "replace")
            last = (e.code, payload)
            return last
    return last


_tokens: dict[str, str] = {}


def api_token(username: str, password: str) -> str:
    if username in _tokens:
        return _tokens[username]
    body = json.dumps({"username": username, "password": password}).encode()
    req = urllib.request.Request(
        f"{API}/api/auth/login", data=body, method="POST",
    )
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=10) as r:
        _tokens[username] = json.loads(r.read())["token"]
    return _tokens[username]


def menu_labels(page) -> list[str]:
    """侧栏里可见的一级菜单名。"""
    return [
        e.text_content().strip()
        for e in page.locator(".n-menu-item-content").all()
        if e.is_visible()
    ]


def body_text(page) -> str:
    return page.locator("body").inner_text()


def visible(page, selector: str) -> bool:
    """元素存在且可见。"""
    loc = page.locator(selector)
    return loc.count() > 0 and loc.first.is_visible()


def main() -> int:
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)
    proj = seed["project"]
    proj2 = seed["project2"]
    round_pending = seed["round_pending"]

    with sync_playwright() as p:
        br = p.chromium.launch()
        ctx = br.new_context(viewport={"width": 1440, "height": 950})
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        # 先确认后端是这一套栈：端口写错时所有断言都会变成「接口不存在」，
        # 看起来像产品有问题，其实是打到了别的进程上。
        st, _ = api_raw("/api/health", "pm", "GET")
        ok(st == 200, f"后端可达（{API}）")
        if st != 200:
            print(f"  ⚠ 后端 {API} 不对，先别看后面的断言")
            br.close()
            return 1
        # 端口必须跟隔离栈给的一致：ui_testkit 的 API 默认是 18000，
        # 隔离栈跑在别的端口上时 PMTOOL_API 没传进来就会打到主栈。
        want_port = os.environ.get("PMTOOL_API_PORT")
        if want_port:
            ok(API.endswith(f":{want_port}"),
               f"脚本连的是隔离栈的 API（{API}，期望端口 {want_port}）")

        # ================================================================
        # 1. 登录与身份
        # ================================================================
        print("\n=== 1. 五个角色各自登录 ===")
        for who, acc in accounts.items():
            login(page, acc["username"], acc["password"])
            ok("/login" not in page.url, f"{who} 登录成功（{acc['username']}）")
            ok("未登录" not in body_text(page), f"{who} 登录态生效")

        # 登出
        login(page, accounts["pm"]["username"], accounts["pm"]["password"])
        page.goto(f"{UI}/settings")
        page.wait_for_timeout(1200)
        if visible(page, "button:has-text('退出登录')"):
            page.locator("button:has-text('退出登录')").first.click()
            page.wait_for_timeout(1500)
        ok("/login" in page.url, "退出登录后回到登录页")

        # ================================================================
        # 2. 侧栏入口按角色显隐
        # ================================================================
        print("\n=== 2. 侧栏入口按角色显隐 ===")
        for who in ("pm", "dev", "qa", "lead"):
            login(page, accounts[who]["username"], accounts[who]["password"])
            page.goto(f"{UI}/projects")
            page.wait_for_timeout(1400)
            menu = menu_labels(page)
            # 「改记录」没有独立页了（2026-12-24）：谁都不该在侧栏看到它
            ok("改记录" not in menu, f"{who} 侧栏没有「改记录」入口（已并进工单弹窗）")
            if who == "lead":
                ok("人员" in menu, "lead 看得到「人员」入口")
            else:
                ok("人员" not in menu, f"{who} 看不到「人员」入口（管理员专属）")
            # 老链接 /corrections 回看板，不再是一页
            if who != "lead":
                page.goto(f"{UI}/corrections")
                page.wait_for_timeout(1500)
                ok(
                    "/board" in page.url,
                    f"{who} 打开老链接 /corrections 被送回看板（{page.url}）",
                )
                page.goto(f"{UI}/users")
                page.wait_for_timeout(1500)
                body = body_text(page)
                ok(
                    "没有这个权限" in body or "只有管理员" in body,
                    f"{who} 直接访问 /users 被挡住",
                )

        # ================================================================
        # 3. 度量：团队层只有产品与管理员看得到
        # ================================================================
        print("\n=== 3. 度量团队层权限 ===")
        # 2026-12-24 角色改造：团队层比率归产品与管理员，
        # 测试（qa）不再能看 —— 旧口径里 qa 是「验收人」所以能看。
        for who in ("dev", "qa"):
            st, _ = api_raw("/api/metrics/team", who, "GET")
            ok(st == 403, f"{who} 看团队层度量被拒（实际 {st}）")
        for who in ("pm", "lead"):
            st, _ = api_raw("/api/metrics/team", who, "GET")
            ok(st == 200, f"{who} 能看团队层度量（实际 {st}）")

        # ================================================================
        # 4. 判通过 / 判打回：测试、产品与管理员
        # ================================================================
        print("\n=== 4. 判结论的权限 ===")
        # 2026-12-24 角色改造：判结论的是测试 / 产品 / 管理员，
        # 研发不行。旧口径里「pm」是产品所以能判，现在 pm 也是产品 —— 能判。
        st, _ = api_raw(f"/api/commands/pass-round/{round_pending}", "dev", "POST")
        ok(st == 403, f"dev 判通过被拒（实际 {st}）")
        st, _ = api_raw(f"/api/commands/pass-round/{round_pending}", "pm", "POST")
        ok(st == 200, f"产品判通过成功（实际 {st}）")
        st, rounds = api_raw(f"/api/projects/{proj}/rounds", "qa", "GET")
        done = [r for r in rounds if r["id"] == round_pending]
        ok(done and done[0]["result"] == "通过",
           f"qa 判的结论落库了（{done[0]['result'] if done else '没找到轮次'}）")

        # 终态不可逆：已通过的那轮再判打回要 409
        # round_id 是 **query 参数**（不是 path、也不是 body）
        st, _ = api_raw(
            f"/api/commands/reject-round?round_id={round_pending}", "qa", "POST",
            body={"issues": [{"title": "试试", "severity": "P1",
                              "responsibility": "研发"}],
                  "reason_category": "功能缺陷", "summary": "再打回一次试试"},
        )
        ok(st in (400, 409), f"已判通过的轮次不能再打回（实际 {st}）")

        # ================================================================
        # 5. 提交验收：dev 只能提交自己被指派的项目
        # ================================================================
        print("\n=== 5. 提交验收的归属限制 ===")
        # dev2（王五）没被指派任何项目 → 不能提交
        st, _ = api_raw(
            "/api/commands/submit-acceptance", "dev2", "POST",
            body={"project_id": proj, "assignment_id": seed["assignment"]},
        )
        ok(st == 403, f"没被指派的 dev2 不能提交验收（实际 {st}）")
        # 被指派的 dev（李四）能提交 proj2（他在 proj2 上是主责，assignment=asg2）
        st, _ = api_raw(
            "/api/commands/submit-acceptance", "dev", "POST",
            body={"project_id": proj2, "assignment_id": seed["assignment2"]},
        )
        ok(st == 201, f"被指派的 dev 能提交自己项目的验收（实际 {st}）")

        # ================================================================
        # 6. 工单流转：开始处理只能被指派的负责人
        # ================================================================
        print("\n=== 6. 工单权限 ===")
        fu_pending = seed["followups"]["pending"]
        # 工单开始处理：只能负责人做，无关的人 403。
        # 自己建一张干净的工单（指派给 dev），不依赖种子里那条的状态 ——
        # 种子那条可能已经被前面的用例动过（那就测不出「开始处理」了）。
        st, created = api_raw(
            "/api/commands/create-follow-up", "pm", "POST",
            body={"title": "角色测试专用工单", "severity": "P2",
                  "source": "日常", "project_id": proj,
                  "assignee_id": seed["dev"], "detail": "多角色回归用"},
        )
        ok(st == 201, f"PM 建了一张指派给 dev 的工单（实际 {st} {created}）")
        fu_new = created.get("follow_up_id") if isinstance(created, dict) else None
        if not fu_new:
            br.close()
            return 1
        # 负责人能开始处理
        st, body = api_raw(f"/api/commands/start-follow-up/{fu_new}", "dev", "POST")
        ok(st == 200, f"dev 开始处理自己的工单（实际 {st} {body}）")
        # 无关的人不行
        st, body = api_raw(f"/api/commands/start-follow-up/{fu_new}", "dev2", "POST")
        ok(st == 403, f"没被指派的 dev2 不能开始处理（实际 {st} {body}）")

        # ================================================================
        # 7. 改记录：只有 lead
        # ================================================================
        print("\n=== 7. 改记录的权限 ===")
        fu_closed = seed["followups"]["closed"]
        for who in ("dev", "pm", "qa"):
            st, _ = api_raw(
                f"/api/commands/correct-follow-up/{fu_closed}", who, "POST",
                body={"corrected_fields": {"severity": "P1"}, "reason": "试试"},
            )
            ok(st == 403, f"{who} 不能改记录（实际 {st}）")
        # lead 能改，但要填理由
        st, _ = api_raw(
            f"/api/commands/correct-follow-up/{fu_closed}", "lead", "POST",
            body={"corrected_fields": {"severity": "P1"}},
        )
        ok(st in (400, 422), f"lead 改记录不填理由被拒（实际 {st}）")
        st, _ = api_raw(
            f"/api/commands/correct-follow-up/{fu_closed}", "lead", "POST",
            body={"corrected_fields": {"severity": "P1"}, "reason": "严重度填错了"},
        )
        ok(st == 200, f"lead 改记录成功（实际 {st}）")
        # 回读：审计里能看到
        st, audit = api_raw(f"/api/audit?entity=follow_up&entity_id={fu_closed}", "lead", "GET")
        ok(st == 200 and audit, f"改记录留了审计（{len(audit) if audit else 0} 条）")

        # ================================================================
        # 8. 管人：只有 lead 能建号
        # ================================================================
        print("\n=== 8. 人员管理的权限 ===")
        for who in ("dev", "pm", "qa"):
            st, _ = api_raw(
                "/api/admin/users", who, "POST",
                body={"name": "测试", "username": f"t_{who}", "password": "test123",
                      "role": "dev"},
            )
            ok(st == 403, f"{who} 不能建号（实际 {st}）")
        st, _ = api_raw(
            "/api/admin/users", "lead", "POST",
            body={"name": "临时账号", "username": "tmp_role_check", "password": "test123",
                  "role": "dev"},
        )
        ok(st == 201, f"lead 能建号（实际 {st}）")

        # ================================================================
        # 9. 界面上：每个角色看到的东西不一样
        # ================================================================
        print("\n=== 9. 界面按角色显隐 ===")
        # 改记录（纠错）长在工单详情弹窗里：只有管理员看得到那个按钮
        for who in ("qa", "lead"):
            login(page, accounts[who]["username"], accounts[who]["password"])
            page.goto(f"{UI}/board?view=table")
            page.wait_for_selector(".bl-row", timeout=15000)
            page.locator(".bl-row").first.click()
            page.wait_for_timeout(1200)
            modal = page.locator(".n-modal")
            ok(modal.count() >= 1, f"{who} 能打开工单详情弹窗")
            if who == "lead":
                ok(visible(page, "button:has-text('修改记录')"),
                   "lead 在工单弹窗里看得到「修改记录」")
            else:
                ok(not visible(page, "button:has-text('修改记录')"),
                   f"{who} 在工单弹窗里看不到「修改记录」")
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)

        # 通知记录：每个角色都能看（不是给少数人看的报表）
        print("\n=== 10. 通知记录按角色 ===")
        for who in ("dev", "pm", "qa", "lead"):
            login(page, accounts[who]["username"], accounts[who]["password"])
            page.goto(f"{UI}/notifications")
            page.wait_for_timeout(1800)
            ok(visible(page, "text=通知记录"), f"{who} 能看通知记录")
            ok(not visible(page, "text=我的订阅"), f"{who} 不再有订阅矩阵")

        # ================================================================
        # 11. 研发的个人页只看得到自己
        # ================================================================
        print("\n=== 11. 个人记录的归属 ===")
        st, personal = api_raw(f"/api/metrics/personal/{seed['dev']}", "dev", "GET")
        ok(st == 200, f"dev 能看自己的记录（实际 {st}）")
        st, _ = api_raw(f"/api/metrics/personal/{seed['dev2']}", "dev", "GET")
        ok(st in (403, 404), f"dev 看别人的记录被拒（实际 {st}）")

        # ================================================================
        # 12. 每个角色跑一遍主页面，控制台不能有错
        # ================================================================
        print("\n=== 12. 每个角色走一遍所有页面 ===")
        PAGES = ["/projects", "/acceptance", "/board", "/metrics",
                 "/notifications", "/users", "/settings"]
        for who in ("pm", "dev", "qa", "lead"):
            login(page, accounts[who]["username"], accounts[who]["password"])
            for path in PAGES:
                errors.clear()
                page.goto(f"{UI}{path}")
                page.wait_for_timeout(1500)
                body = body_text(page)
                ok("页面不存在" not in body, f"{who} 打开 {path} 不是 404 页")
                ok(
                    not [e for e in errors if "401" not in e],
                    f"{who} 打开 {path} 无 JS 错误",
                )

        br.close()

    print(f"\n通过 {len(passed)} 项，失败 {len(failed)} 项")
    if failed:
        print("失败：", failed)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

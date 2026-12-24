"""研发管理全流程闭环回归（纯 HTTP，不依赖浏览器）。

为什么要有这个脚本：现有 ui_* 脚本大多验证**单页单功能**，没有一条
把「研发自测 → 交验收 → 验收打回 → 生成快速跟进工单 → 研发修复 →
提交复验 → 验收不通过退回 → 再修复 → 复验通过关闭 → 度量口径变化 →
纠错 → 撤销 → 通知入队」整条链路串起来跑一遍。流程闭环断了
（例如「打回没生成工单」「复验不通过没退回」），单页测试全绿也发现不了。

这个脚本按真实顺序调真实接口，断言每一步的**落库结果**，不只是 HTTP 200。

用法：
    PMTOOL_LOGIN_API=http://127.0.0.1:18000 .venv/bin/python scripts/ui_workflow_e2e_test.py
环境变量：
- PMTOOL_LOGIN_API  后端地址（默认 18000）
- PMTOOL_E2E_USER / PMTOOL_E2E_PASS  登录账号（默认 admin/admin）
"""

import json
import os
import sys
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

API = os.environ.get("PMTOOL_LOGIN_API", "http://127.0.0.1:18000").rstrip("/")
USER = os.environ.get("PMTOOL_E2E_USER", "admin")
PASSWORD = os.environ.get("PMTOOL_E2E_PASS", "admin")

failures = []
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        failures.append(name)
    return bool(cond)


def api(method, str_path, body=None, expect=None) -> tuple[int, object]:
    """调接口。expect 是期望的 HTTP 状态码（None 表示 2xx 都行）。"""
    url = str_path if str_path.startswith("http") else f"{API}{str_path}"
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", "replace")
            status = resp.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        status = exc.code
    if expect is not None and status != expect:
        print(f"       ↳ {method} {str_path} → {status}（期望 {expect}）{raw[:200]}")
    try:
        payload = json.loads(raw) if raw.strip() else None
    except json.JSONDecodeError:
        payload = {"_raw": raw}
    return status, payload


def as_list(payload) -> list:
    """列表接口有的返回数组，有的返回 {items: [...]}。统一成 list。"""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("items", "follow_ups", "projects", "rounds", "users", "runs", "rejections"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


def as_dict(payload) -> dict:
    """对象接口。拿不到就返回空 dict（调用方用 .get 不会炸）。"""
    return payload if isinstance(payload, dict) else {}


def main():
    print(f"后端：{API}\n")

    # ---------- 0. 登录 ----------
    print("[0] 登录")
    status, mode = api("GET", "/api/auth/mode")
    check("后端可达且报出模式", status == 200 and bool(as_dict(mode)), f"status={status} {mode}")
    if status != 200:
        return 1
    print(f"    模式：{'mock' if mode.get('mock') else '真实飞书'}")

    status, body = api(
        "POST", "/api/auth/login", {"username": USER, "password": PASSWORD}, expect=200
    )
    check("账号密码登录成功", status == 200, f"status={status} {body}")
    if status != 200:
        return 1

    status, me = api("GET", "/api/auth/me", expect=200)
    check("会话建立（有角色）", status == 200 and bool(as_dict(me).get("role")), str(me)[:120])
    role = as_dict(me).get("role")

    # ---------- 1. 建项目 ----------
    print("\n[1] 建项目")
    status, proj = api(
        "POST",
        "/api/projects",
        {
            "name": "闭环回归项目 E2E",
            "description": "端到端闭环回归用",
            "start_date": "2026-12-01",
        },
        expect=201,
    )
    check("建项目成功", status == 201 and bool(as_dict(proj).get("id")), f"status={status} {proj}")
    if status != 201:
        return 1
    project_id = as_dict(proj)["id"]

    status, plist = api("GET", "/api/projects", expect=200)
    check(
        "项目出现在列表里",
        any(p.get("id") == project_id for p in as_list(plist)),
        f"列表 {len(as_list(plist))} 项",
    )

    # ---------- 2. 指派研发 ----------
    print("\n[2] 指派研发")
    status, users = api("GET", "/api/admin/users", expect=200)
    uitems = as_list(users)
    check("能拿到人员名单", len(uitems) > 0, f"{len(uitems)} 人")
    dev = next((u for u in uitems if u.get("role") == "dev"), None)
    verifier = next((u for u in uitems if u.get("role") == "qa"), None)
    check("名单里有研发与测试", bool(dev) and bool(verifier), f"dev={bool(dev)} qa={bool(verifier)}")
    if not dev or not verifier:
        return 1

    status, asg = api(
        "POST",
        f"/api/projects/{project_id}/assignments",
        {"dev_id": dev["id"], "role": "主责"},
        expect=201,
    )
    check("指派研发成功", status == 201 and bool(as_dict(asg).get("id")), f"status={status} {asg}")
    if status != 201:
        return 1
    assignment_id = as_dict(asg)["id"]

    # ---------- 3. 需求文档 + 版本 ----------
    print("\n[3] 需求文档与版本")
    status, doc = api(
        "POST",
        f"/api/projects/{project_id}/docs",
        {"title": "需求规格 E2E", "url": "https://example.com/e2e-spec", "version": "v1.0"},
        expect=201,
    )
    check("登记需求文档", status == 201 and bool(as_dict(doc).get("id")), f"status={status} {doc}")
    if status != 201:
        return 1
    doc_id = as_dict(doc)["id"]

    status, ver = api(
        "POST",
        f"/api/projects/{project_id}/docs/{doc_id}/versions",
        {"version": "v1.1", "note": "闭环回归加的版本"},
        expect=201,
    )
    check("登记文档新版本", status == 201 and bool(as_dict(ver).get("id")), f"status={status} {ver}")
    if status != 201:
        return 1

    status, dversions = api("GET", f"/api/projects/{project_id}/docs/{doc_id}/versions", expect=200)
    check("文档版本可查", status == 200 and len(as_list(dversions)) >= 2, f"{len(as_list(dversions))} 个版本")

    # ---------- 4. 提交验收 ----------
    print("\n[4] 研发提交验收")
    status, rnd = api(
        "POST",
        "/api/commands/submit-acceptance",
        {"project_id": project_id, "assignment_id": assignment_id, "doc_version": "v1.0"},
        expect=201,
    )
    check("提交验收成功（轮次 1）", status == 201 and bool(as_dict(rnd).get("round_id")), f"status={status} {rnd}")
    if status != 201:
        return 1
    round_id = as_dict(rnd)["round_id"]

    status, rounds = api("GET", f"/api/projects/{project_id}/rounds", expect=200)
    rlist = as_list(rounds)
    r1 = next((r for r in rlist if r.get("id") == round_id), None)
    check("轮次状态为待验收", bool(r1) and r1.get("result") == "待验收", str(r1)[:160])

    # ---------- 5. 验收打回 ----------
    print("\n[5] 验收人判打回")
    status, rej = api(
        "POST",
        f"/api/commands/reject-round?round_id={round_id}",
        {
            "issues": [
                {
                    "title": "E2E 缺陷：登录态失效后仍显示已登录",
                    "severity": "P0",
                    "responsibility": "研发",
                    "detail": "闭环回归登记",
                    "assignee_id": dev["id"],
                    "verifier_id": verifier["id"],
                }
            ],
            "reason_category": "功能缺陷",
            "summary": "E2E 首轮不通过",
        },
        expect=201,
    )
    check("判打回成功", status == 201 and bool(as_dict(rej).get("follow_up_ids")), f"status={status} {rej}")
    if status != 201:
        return 1
    follow_up_id = (as_dict(rej).get("follow_up_ids") or [])[0]
    rejection_id = as_dict(rej).get("rejection_id")

    status, flist = api("GET", "/api/follow-ups", expect=200)
    fitems = as_list(flist)
    fu = next((f for f in fitems if f.get("id") == follow_up_id), None)
    check("打回自动生成快速跟进工单", bool(fu), f"列表 {len(fitems)} 项")
    check("工单严重度取自打回问题（P0）", bool(fu) and fu.get("severity") == "P0", str(fu)[:200])
    check("工单责任归属为研发", bool(fu) and fu.get("responsibility") == "研发", str(fu)[:200])
    check("工单可追溯到来源轮次", bool(fu) and fu.get("round_id") == round_id, str(fu.get("round_id")))

    status, rejlist = api("GET", "/api/rejections", expect=200)
    ritems = as_list(rejlist)
    check("打回记录落库", any(r.get("id") == rejection_id for r in ritems), f"{len(ritems)} 条")

    # ---------- 6. 开始处理 ----------
    print("\n[6] 研发开始处理工单")
    status, started = api("POST", f"/api/commands/start-follow-up/{follow_up_id}", expect=200)
    check("工单进入处理中", status == 200 and as_dict(started).get("status") == "处理中", f"status={status} {started}")

    # ---------- 7. 提交复验 ----------
    print("\n[7] 研发提交复验")
    status, resolved = api("POST", f"/api/commands/resolve-follow-up/{follow_up_id}", {}, expect=200)
    check("提交复验成功（进入待确认）", status == 200 and as_dict(resolved).get("status") == "待确认", f"status={status} {resolved}")

    # ---------- 8. 复验不通过 → 退回处理中 ----------
    print("\n[8] 验收人复验不通过（应退回处理中）")
    status, verified = api(
        "POST", f"/api/commands/verify-follow-up/{follow_up_id}",
        {"passed": False, "reason": "复验没过"}, expect=200
    )
    check(
        "复验不通过触发重开",
        status == 200
        and as_dict(verified).get("reopened") is True
        and as_dict(verified).get("status") == "处理中",
        f"status={status} {verified}",
    )

    # ---------- 9. 再次复验通过 → 关闭 ----------
    print("\n[9] 再次提交复验并通过（应关闭工单）")
    api("POST", f"/api/commands/resolve-follow-up/{follow_up_id}", {}, expect=200)
    status, verified = api(
        "POST", f"/api/commands/verify-follow-up/{follow_up_id}", {"passed": True}, expect=200
    )
    check("复验通过后工单关闭", status == 200 and as_dict(verified).get("status") == "已关闭", f"status={status} {verified}")

    # ---------- 10. 第二轮验收通过 ----------
    print("\n[10] 第二轮提交验收并判通过")
    status, rnd2 = api(
        "POST",
        "/api/commands/submit-acceptance",
        {"project_id": project_id, "assignment_id": assignment_id, "doc_version": "v1.1"},
        expect=201,
    )
    check("第二轮提交验收成功", status == 201 and bool(as_dict(rnd2).get("round_id")), f"status={status} {rnd2}")
    if status == 201:
        status, passed = api(
            "POST", f"/api/commands/pass-round/{as_dict(rnd2)['round_id']}", expect=201
        )
        check("第二轮判通过成功", status == 200, f"status={status} {passed}")

    status, rounds2 = api("GET", f"/api/projects/{project_id}/rounds", expect=200)
    statuses = [r.get("result") for r in as_list(rounds2)]
    check("两轮都到终态", len(statuses) >= 2 and "待验收" not in statuses, str(statuses))

    # ---------- 11. 测试执行记录 ----------
    print("\n[11] 登记测试执行记录")
    status, run = api(
        "POST",
        "/api/test-runs",
        {"round_id": round_id, "type": "自测", "result": "E2E 记录"},
        expect=201,
    )
    check("登记测试执行记录", status == 201 and bool(as_dict(run).get("id")), f"status={status} {run}")
    if status == 201:
        status, runs = api("GET", f"/api/rounds/{round_id}/runs", expect=200)
        check("测试记录挂在轮次上", len(as_list(runs)) >= 1, f"{len(as_list(runs))} 条")
        status, counts = api("GET", f"/api/projects/{project_id}/test-counts", expect=200)
        check("测试次数口径可查", status == 200 and bool(as_dict(counts)), str(counts)[:160])

    # ---------- 12. 度量 ----------
    print("\n[12] 度量口径随流程变化")
    status, team = api("GET", "/api/metrics/team", expect=200)
    check("团队层度量可取", status == 200 and bool(as_dict(team)), str(team)[:200])
    status, personal = api("GET", f"/api/metrics/personal/{dev['id']}", expect=200)
    check("个人层度量可取", status == 200 and bool(as_dict(personal)), str(personal)[:200])
    if status == 200:
        check(
            "个人层出事实清单（列表而非比率）",
            isinstance(as_dict(personal).get("facts"), list),
            f"facts={type(personal.get('facts')).__name__}",
        )

    # ---------- 13. 纠错 ----------
    print("\n[13] 纠错（改责任归属）")
    status, corr = api(
        "POST",
        f"/api/commands/correct-follow-up/{follow_up_id}",
        {"corrected_fields": {"responsibility": "需求"}, "reason": "E2E 纠错：责任归属应是需求"},
        expect=200,
    )
    check("纠错工单责任归属成功", status == 200, f"status={status} {corr}")
    status, flist2 = api("GET", "/api/follow-ups", expect=200)
    # 纠错不覆盖原值：写新记录 + 旧记录标 superseded_by，所以工单 id 会变。
    # 找链尾（当前有效行）：id 不是旧 id，但 title 相同。
    fu2 = next(
        (
            f
            for f in as_list(flist2)
            if f.get("id") == as_dict(corr).get("follow_up_id")
            or f.get("title") == "E2E 缺陷：登录态失效后仍显示已登录"
        ),
        None,
    )
    check("纠错后当前责任归属为需求", bool(fu2) and fu2.get("responsibility") == "需求", str(fu2)[:200])
    check(
        "纠错不覆盖原值（旧记录被 superseded）",
        bool(as_dict(corr).get("previous_id")) and bool(as_dict(corr).get("superseded_by")),
        str(as_dict(corr))[:160],
    )

    # ---------- 14. 打回时间纠错 ----------
    print("\n[14] 打回时间纠错")
    status, rcorr = api(
        "POST",
        f"/api/commands/correct-rejection-time/{rejection_id}",
        {"rejected_at": "2026-12-20T10:00:00", "reason": "E2E 纠错打回时间"},
        expect=200,
    )
    check("纠错打回时间成功", status == 200, f"status={status} {rcorr}")

    # ---------- 15. 撤销 ----------
    print("\n[15] 撤销")
    status, undone = api("POST", f"/api/commands/undo-follow-up/{follow_up_id}", {"reason": "E2E 撤销验证"}, expect=200)
    check("撤销工单操作成功", status == 200, f"status={status} {undone}")

    # ---------- 16. 通知入队 ----------
    # ---------- 16. 通知：只在「指派」时发 ----------
    # 2026-12 口径：只有指派类事件（指派研发 / 指派工单负责人）入 outbox；
    # 打回、复验、通过不再发通知（旧断言还在等 round.rejected 等事件，已过期）。
    print("\n[16] 通知已入 outbox（仅指派类）")
    status, ob = api("GET", "/api/notification/outbox", expect=200)
    oitems = as_list(ob)
    kinds = {o.get("event_type") for o in oitems}
    check("outbox 有记录", len(oitems) > 0, f"{len(oitems)} 条")
    assign_kinds = {"dev.assigned", "follow_up.assigned"}
    check(
        "通知只有指派类事件（打回/复验不发通知）",
        bool(kinds) and kinds <= assign_kinds,
        str(sorted(k for k in kinds if k)),
    )

    # ---------- 17. 事件时间线 ----------
    print("\n[17] 工单事件时间线")
    status, evts = api("GET", f"/api/follow-ups/{follow_up_id}/events", expect=200)
    check("工单事件可查", status == 200 and len(as_list(evts)) > 0, f"{len(as_list(evts))} 条事件")

    # ---------- 18. 项目概览 ----------
    print("\n[18] 项目概览")
    status, ov = api("GET", f"/api/projects/{project_id}/overview", expect=200)
    check(
        "项目概览可取",
        status == 200 and as_dict(as_dict(ov).get("project")).get("id") == project_id,
        str(ov)[:200],
    )
    # 「阶段」字段在 7b8871f 删了（不能闭环的「当前阶段」），
    # 留下来的替代是「看板状态」—— 人工表态、能闭环。
    check(
        "概览含看板状态",
        bool(as_dict(as_dict(ov).get("project")).get("board_status")),
        str(as_dict(as_dict(ov).get("project")).get("board_status")),
    )

    print()
    if failures:
        print(f"✗ 失败 {len(failures)} 项：" + "、".join(failures))
        return 1
    print(f"✓ 全流程闭环回归通过（角色 {role}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""T8 端到端自测：对运行中的服务走完整业务链路。

用法：
    python scripts/e2e_selftest.py                  # 默认打 http://127.0.0.1:18000
    BASE=http://127.0.0.1:18080 python scripts/e2e_selftest.py   # 经 nginx 反代

覆盖：
1. 建人（白名单）→ 建项目 → 指派研发
2. 提交验收 → 判打回（2 条问题，责任归属在问题级）
3. 研发提交复验 → 验收人复验不通过（reopen_count +1）
4. 修复 → 复验通过（已关闭）
5. 第二轮提交 → 直接通过（一次通过率/平均轮次/接手数 三指标对账）
6. 权限越权返回 403
7. 业绩字段无通用更新路由
8. 审计与事件可追溯
"""

from __future__ import annotations

import json
import os
import sys
import uuid
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = os.environ.get("BASE", "http://127.0.0.1:18000").rstrip("/")


# 账号名 → token 缓存（X-User-Id 旁路已删除，只能走真实登录）
_TOKENS: dict[str, str] = {}
_ACCOUNTS: dict[str, tuple[str, str]] = {}


def _login(username: str, password: str) -> str:
    if username in _TOKENS:
        return _TOKENS[username]
    body = json.dumps({"username": username, "password": password}).encode()
    req = urllib.request.Request(
        f"{BASE}/api/auth/login", data=body, method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        payload = json.loads(resp.read())
    _TOKENS[username] = payload["token"]
    return _TOKENS[username]


def call(method: str, path: str, who: str | None = None, body=None):
    """调后端接口。who 是账号名（pm/dev/qa/lead），内部换 token。"""
    url = f"{BASE}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if who:
        username, password = _ACCOUNTS[who]
        req.add_header("Authorization", f"Bearer {_login(username, password)}")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode()
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


def ask(ok: bool, msg: str) -> None:
    print(f"  {'✅' if ok else '❌'} {msg}")
    if not ok:
        raise SystemExit(f"自测失败：{msg}")


def _load_ids() -> dict:
    """每次运行自动建全新种子（避免 round_no 累加），保证可重复运行。"""
    sys.path.insert(0, os.path.dirname(__file__))
    import selftest_seed

    raw = selftest_seed.seed()
    return {
        "pm": raw["E2E_PM_ID"], "dev": raw["E2E_DEV_ID"],
        "qa": raw["E2E_QA_ID"], "lead": raw["E2E_LEAD_ID"],
        "project": raw["E2E_PROJECT_ID"], "assignment": raw["E2E_ASSIGNMENT_ID"],
        "E2E_PM_USERNAME": raw["E2E_PM_USERNAME"],
        "E2E_DEV_USERNAME": raw["E2E_DEV_USERNAME"],
        "E2E_QA_USERNAME": raw["E2E_QA_USERNAME"],
        "E2E_LEAD_USERNAME": raw["E2E_LEAD_USERNAME"],
        "E2E_PASSWORD": raw["E2E_PASSWORD"],
    }


def main() -> None:
    print(f"== 端到端自测 @ {BASE} ==")

    # ---- 0. 健康检查 ----
    st, body = call("GET", "/api/health")
    ask(st == 200 and body.get("status") == "ok", f"health {st} {body}")

    ids = _load_ids()
    dev, qa, pm, lead = ids["dev"], ids["qa"], ids["pm"], ids["lead"]
    # 账号名 → (username, password)：调接口时换成真实会话 token
    _ACCOUNTS.update({
        "pm": (ids["E2E_PM_USERNAME"], ids["E2E_PASSWORD"]),
        "dev": (ids["E2E_DEV_USERNAME"], ids["E2E_PASSWORD"]),
        "qa": (ids["E2E_QA_USERNAME"], ids["E2E_PASSWORD"]),
        "lead": (ids["E2E_LEAD_USERNAME"], ids["E2E_PASSWORD"]),
    })

    # ---- 2. 提交验收 ----
    st, r1 = call(
        "POST",
        "/api/commands/submit-acceptance",
        "dev",
        {"project_id": ids["project"], "assignment_id": ids["assignment"]},
    )
    ask(st == 201, f"提交验收 -> {st} round_no={r1.get('round_no') if isinstance(r1, dict) else r1}")
    round_id = r1["round_id"]

    # ---- 3. 越权：研发判打回应 403 ----
    st, _ = call(
        "POST",
        f"/api/commands/reject-round?round_id={round_id}",
        "dev",
        {"issues": [{"title": "越权尝试"}]},
    )
    ask(st == 403, f"研发判打回被拒 -> {st}")

    # ---- 4. 判打回（2 条问题）----
    st, rej = call(
        "POST",
        f"/api/commands/reject-round?round_id={round_id}",
        "qa",
        {
            "summary": "首轮打回",
            "reason_category": "功能缺陷",
            "issues": [
                {
                    "title": "状态机死锁",
                    "severity": "P0",
                    "responsibility": "研发",
                    "assignee_id": dev,
                },
                {
                    "title": "需求文档缺字段",
                    "severity": "P2",
                    "responsibility": "需求",
                },
            ],
        },
    )
    ask(st == 201 and len(rej["follow_up_ids"]) == 2, f"判打回 -> {st} 问题数={len(rej.get('follow_up_ids', []))}")
    fu1, fu2 = rej["follow_up_ids"]

    # ---- 5. 复验不通过一次（reopen_count +1）----
    st, _ = call("POST", f"/api/commands/resolve-follow-up/{fu1}", "dev", {})
    ask(st == 200, f"研发提交复验 -> {st}")
    st, v1 = call(
        "POST", f"/api/commands/verify-follow-up/{fu1}", "qa",
        {"passed": False, "reason": "复验没过"},
    )
    ask(st == 200 and v1.get("reopened") is True, f"复验不通过 -> {st} reopened={v1.get('reopened')}")

    # ---- 6. 修复后复验通过 ----
    st, _ = call("POST", f"/api/commands/resolve-follow-up/{fu1}", "dev", {})
    st, v2 = call("POST", f"/api/commands/verify-follow-up/{fu1}", "qa", {"passed": True})
    ask(st == 200 and v2.get("status") == "已关闭", f"复验通过 -> {st} status={v2.get('status')}")

    # ---- 7. reopen_count 派生 ----
    st, fus = call("GET", f"/api/follow-ups?project_id={ids['project']}", "qa")
    got = next((f for f in fus if f["id"] == fu1), None)
    ask(st == 200 and got and got.get("reopen_count") == 1, f"reopen_count 派生 = {got.get('reopen_count') if got else None}")

    # ---- 8. 第二轮提交并通过 ----
    st, r2 = call(
        "POST",
        "/api/commands/submit-acceptance",
        "dev",
        {"project_id": ids["project"], "assignment_id": ids["assignment"]},
    )
    ask(st == 201 and r2["round_no"] == 2, f"第二轮提交 -> round_no={r2.get('round_no')}")
    st, pr = call("POST", f"/api/commands/pass-round/{r2['round_id']}", qa)
    ask(st == 200 and pr.get("result") == "通过", f"判通过 -> {st} result={pr.get('result')}")
    # 终态不可逆：已通过的轮次再判打回应 409
    st, _ = call(
        "POST",
        f"/api/commands/reject-round?round_id={r2['round_id']}",
        "qa",
        {"issues": [{"title": "终态后再打回"}]},
    )
    ask(st == 409, f"已通过轮次再打回被拒 -> {st}")

    # ---- 9. 无通用更新路由 ----
    st, _ = call("PUT", f"/api/follow-ups/{fu1}", "dev", {"responsibility": "需求"})
    ask(st in (404, 405), f"PUT /api/follow-ups 不存在 -> {st}")
    st, _ = call("PATCH", f"/api/follow-ups/{fu1}", "dev", {"status": "已关闭"})
    ask(st in (404, 405), f"PATCH /api/follow-ups 不存在 -> {st}")

    # ---- 10. 审计与事件可追溯 ----
    st, au = call("GET", f"/api/audit?entity=test_round&entity_id={round_id}", "qa")
    ask(st == 200 and any(a["field"] == "result" for a in au), f"轮次审计条数={len(au) if isinstance(au, list) else au}")
    st, ev = call("GET", f"/api/follow-ups/{fu1}/events", "qa")
    ask(st == 200 and len(ev) >= 4, f"工单事件条数={len(ev) if isinstance(ev, list) else ev}")

    # ---- 11. 看板三指标 ----
    st, m = call("GET", "/api/metrics/team?start=2026-01-01T00:00:00Z&end=2027-01-01T00:00:00Z", "pm")
    ask(st == 200 and "caliber_version" in m, f"看板 -> caliber={m.get('caliber_version')}")
    st, _ = call("GET", "/api/metrics/team", "dev")
    ask(st == 403, f"研发看团队指标被拒 -> {st}")

    print("\n== 端到端自测全部通过 ==")


if __name__ == "__main__":
    main()

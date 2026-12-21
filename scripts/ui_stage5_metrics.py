"""阶段 5 浏览器验证：返工率 + N 次内通过率。

严格按 docs/11-caliber-v1.md §3/§4 的口径，用真实 UI 造出 A/B/C 三个项目
（A 一次通过、B 打回 1 次、C 打回 2 次），然后在度量页核对界面上的数字
与后端返回值、与 docs/11 §4.4 的手算期望值三者一致。

手算期望（docs/11 §4.4）：
    返工率            = 打回 3 ÷ 总轮次 6 = 50%
    N=2 次内通过率    = 2 ÷ 3 = 66.7%
    N=3 次内通过率    = 3 ÷ 3 = 100%
    一次通过率        = 1 ÷ 3 = 33.3%（对照：返工率 ≠ 1 − 一次通过率）
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from playwright.sync_api import sync_playwright  # noqa: E402

from ui_testkit import (  # noqa: E402
    expand_password_form,
    reset_db as reset_db_shared,
    UI,
    api,
    failed,
    ok,
    passed,
    seed_path,
    set_accounts,
)

ROOT = os.path.join(os.path.dirname(__file__), "..")


def reset_db() -> None:
    """重建数据库并等后端健康检查通过（回归脚本会消耗种子数据）。"""
    reset_db_shared()


def seed_abc(who_pm: str, who_dev: str, who_qa: str, dev_uid: str) -> dict:
    """造出 docs/11 §4.1–4.3 的 A/B/C 三个项目。

    A：第 1 轮通过
    B：第 1 轮打回 → 第 2 轮通过
    C：第 1、2 轮打回 → 第 3 轮通过
    """
    projects = {}
    for key, name in (("A", "度量A-一次通过"), ("B", "度量B-打回一次"), ("C", "度量C-打回两次")):
        pid = api("/api/projects", who_pm, "POST", {"name": name, "description": "度量验证"})["id"]
        aids = api(
            f"/api/projects/{pid}/assignments", who_pm, "POST",
            {"dev_id": dev_uid, "role": "主责"},
        )
        projects[key] = {"id": pid, "assignment_id": aids["id"]}

    # A：直接通过
    a = projects["A"]
    r = api(
        "/api/commands/submit-acceptance", who_dev, "POST",
        {"project_id": a["id"], "assignment_id": a["assignment_id"], "doc_version": "v1.0"},
    )
    api(f"/api/commands/pass-round/{r['round_id']}", who_qa, "POST", {})

    # B：打回 1 次（第 1 轮）→ 第 2 轮通过
    b = projects["B"]
    r = api(
        "/api/commands/submit-acceptance", who_dev, "POST",
        {"project_id": b["id"], "assignment_id": b["assignment_id"], "doc_version": "v1.0"},
    )
    api(
        f"/api/commands/reject-round?round_id={r['round_id']}", who_qa, "POST",
        {
            "issues": [{
                "title": "度量验证问题",
                "detail": "第一轮打回",
                "severity": "P1",
                "responsibility": "研发",
                "assignee_id": dev_uid,
            }],
            "reason_category": "功能缺陷",
            "summary": "度量验证",
        },
    )
    r = api(
        "/api/commands/submit-acceptance", who_dev, "POST",
        {"project_id": b["id"], "assignment_id": b["assignment_id"], "doc_version": "v1.1"},
    )
    api(f"/api/commands/pass-round/{r['round_id']}", who_qa, "POST", {})

    # C：打回 2 次 → 第 3 轮通过
    c = projects["C"]
    for i in (1, 2):
        r = api(
            "/api/commands/submit-acceptance", who_dev, "POST",
            {"project_id": c["id"], "assignment_id": c["assignment_id"], "doc_version": f"v1.{i}"},
        )
        api(
            f"/api/commands/reject-round?round_id={r['round_id']}", who_qa, "POST",
            {
                "issues": [{
                    "title": f"度量验证问题{i}",
                    "detail": "打回",
                    "severity": "P1",
                    "responsibility": "研发",
                    "assignee_id": dev_uid,
                }],
                "reason_category": "功能缺陷",
                "summary": "度量验证",
            },
        )
    r = api(
        "/api/commands/submit-acceptance", who_dev, "POST",
        {"project_id": c["id"], "assignment_id": c["assignment_id"], "doc_version": "v1.3"},
    )
    api(f"/api/commands/pass-round/{r['round_id']}", who_qa, "POST", {})

    return projects


def main() -> int:
    reset_db()
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)
    dev_uid = seed["dev"]

    print("\n### 1. 造 A/B/C 三个项目（A 一次通过 / B 打回 1 次 / C 打回 2 次）")
    # 种子本身已有轮次（主项目 1 打回 + 1 待验收，第二个项目 1 轮），
    # 所以断言用**增量**：造数据前后各读一次，比差值。
    base = api("/api/metrics/team", "pm")
    base_rework = (base["rework_rate"]["numerator"], base["rework_rate"]["denominator"])
    base_n2 = (
        base["within_n_pass_rate"]["n2"]["numerator"],
        base["within_n_pass_rate"]["n2"]["denominator"],
    )
    base_n3 = (
        base["within_n_pass_rate"]["n3"]["numerator"],
        base["within_n_pass_rate"]["n3"]["denominator"],
    )
    print(f"  基线：返工率 {base_rework[0]}/{base_rework[1]}、"
          f"N2 {base_n2[0]}/{base_n2[1]}、N3 {base_n3[0]}/{base_n3[1]}")

    seed_abc("pm", "dev", "qa", dev_uid)
    rounds = api("/api/rounds", "pm")
    rejected = sum(1 for r in rounds if r["result"] == "打回")
    passed_rounds = sum(1 for r in rounds if r["result"] == "通过")
    ok(rejected - base_rework[0] == 3, f"新增 3 个打回轮次（增量 {rejected - base_rework[0]}）")
    ok(passed_rounds - base_n3[1] == 3, f"新增 3 个通过轮次（增量 {passed_rounds - base_n3[1]}）")

    print("\n### 2. 后端指标值 == docs/11 §4.4 手算值（增量）")
    m = api("/api/metrics/team", "pm")
    ok(m["rework_rate"]["numerator"] - base_rework[0] == 3,
       f"返工率分子增量 = 打回轮次 3（实际 {m['rework_rate']['numerator'] - base_rework[0]}）")
    ok(m["rework_rate"]["denominator"] - base_rework[1] == 6,
       f"返工率分母增量 = 总轮次 6（实际 {m['rework_rate']['denominator'] - base_rework[1]}）")
    ok(abs(m["rework_rate"]["value"] - (m["rework_rate"]["numerator"] / m["rework_rate"]["denominator"])) < 0.001,
       f"返工率 = 分子 ÷ 分母（实际 {m['rework_rate']['value']}）")
    ok(m["within_n_pass_rate"]["n2"]["numerator"] - base_n2[0] == 2,
       f"N=2 分子增量 = 2（实际 {m['within_n_pass_rate']['n2']['numerator'] - base_n2[0]}）")
    ok(m["within_n_pass_rate"]["n2"]["denominator"] - base_n2[1] == 3,
       f"N=2 分母增量 = 已通过 3（实际 {m['within_n_pass_rate']['n2']['denominator'] - base_n2[1]}）")
    ok(abs(m["within_n_pass_rate"]["n2"]["value"] - 2 / 3) < 0.002,
       f"N=2 通过率 = 66.7%（实际 {m['within_n_pass_rate']['n2']['value']}）")
    ok(abs(m["within_n_pass_rate"]["n3"]["value"] - 1.0) < 0.001,
       f"N=3 通过率 = 100%（实际 {m['within_n_pass_rate']['n3']['value']}）")
    ok(m["caliber_version"] == "v1", f"口径版本 v1（实际 {m['caliber_version']}）")
    # 返工率是轮次维度，不等于 1 − 一次通过率
    ok(
        abs(m["rework_rate"]["value"] - (1 - m["first_pass_rate"]["value"])) > 0.01,
        "返工率 ≠ 1 − 一次通过率（轮次维度 vs 项目维度）",
    )

    print("\n### 3. 度量页界面上能看到这两个指标，且数字与后端一致")
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errs: list[str] = []
        page.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        page.goto(f"{UI}/login")
        page.wait_for_timeout(600)
        expand_password_form(page)
        page.locator("#login-username").fill(accounts["pm"]["username"])
        page.locator("#login-password").fill(accounts["pm"]["password"])
        page.locator("#login-password-submit").click()
        page.wait_for_timeout(2000)
        ok("/login" not in page.url, f"PM 登录成功（{page.url}）")

        page.goto(f"{UI}/metrics")
        page.wait_for_timeout(2500)
        body = page.locator("body").inner_text()

        # 指标卡标题已去术语化（「一次就验收通过」而不是「一次通过率」）。
        # 按语义锚点找，别绑死整句文案。
        ok("返工率" in body, "度量页有「返工率」卡片")
        ok(
            "几次内验收通过" in body or "N 次内通过率" in body,
            "度量页有「N 次内通过率」卡片",
        )
        # 界面上的数字必须 == 后端返回的绝对值（界面没自己算一套）。
        # 分子分母的写法会随设计变（「0 ÷ 11」→「4 轮被打回，共验收了 8 轮」），
        # 所以按数字分别断言，不按整句 —— 措辞变一次就红一次的断言不该有。
        rw_n, rw_d = m["rework_rate"]["numerator"], m["rework_rate"]["denominator"]
        ok(
            f"{rw_n} 轮被打回" in body and f"共验收了 {rw_d} 轮" in body,
            f"界面返工率分子分母 = 后端（{rw_n} ÷ {rw_d}）",
        )
        n2 = m["within_n_pass_rate"]["n2"]
        ok(
            f"2 轮内 {n2['numerator']} 个" in body and f"共 {n2['denominator']} 个" in body,
            "界面 N=2 分子分母 = 后端",
        )
        n3 = m["within_n_pass_rate"]["n3"]
        ok(
            f"{n3['numerator']} 个，共" in body and f"{n3['denominator']} 个" in body,
            "界面 N=3 分子分母 = 后端",
        )
        ok(
            "跟「一次就验收通过」不是一回事" in body
            or "跟「一次通过率」不是一回事" in body
            or "轮次维度，不等于 1 − 一次通过率" in body
            or "按验收轮次算" in body,
            "返工率卡片写明了它是轮次维度",
        )

        # 三个核心指标还在（不能被新增指标挤掉）。
        # 标题措辞来回改过（「接手次数」→「接手数」），所以两种都认：
        # 断言要钉的是「这个指标还在」，不是「它现在叫什么」。
        ok("接手数" in body or "接手次数" in body, "「接手数」还在")
        ok(
            "一次通过率" in body or "一次就验收通过" in body,
            "「一次通过率」还在",
        )
        ok(
            "平均验收轮次" in body or "平均验收几轮" in body,
            "「平均验收轮次」还在",
        )

        ok(not [e for e in errs if "401" not in e], f"页面无 JS 异常（{[e for e in errs if '401' not in e]}）")
        ctx.close()
        b.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


def _snip(text: str, key: str) -> str:
    i = text.find(key)
    if i < 0:
        return "(没找到)"
    return text[i : i + 120].replace("\n", " | ")


if __name__ == "__main__":
    sys.exit(main())

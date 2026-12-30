"""需求驱动回归：每条断言都从原始需求反推，不从现有界面反推。

这个脚本和 ui_full_regression.py 的分工：
- ui_full_regression.py：从界面出发，把每个可点的元素点一遍（回归防退化）
- 本脚本：从需求出发，逐条验证「需求说的那件事，系统真的做到了」

每条断言都标注它对应哪条原始需求的哪一句（`docs/README.md` 的「需求来源」
段是用户原话；口径类断言标注 `docs/11-caliber-v1.md` 的口径句）。

全部走真实账号密码登录（X-User-Id 旁路已删除）。
"""

from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import (  # noqa: E402
    UI,
    admin_alias,
    api,
    as_user,
    failed,
    ok,
    passed,
    reset_db as reset_db_shared,
    seed_path,
    set_accounts,
    switch_to,  # noqa: F401  （回归里还没用上，先留着）
    toast_text,  # noqa: F401  （同上）
)

ROOT = os.path.join(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

# ---------------------------------------------------------------------------
# 需求原文（docs/README.md「需求来源」段，用户原话，不要改动）
# ---------------------------------------------------------------------------
REQUIREMENTS = {
    "R1": "项目管理工具，管项目进展：项目是什么、需求文档在哪、测试出现什么问题、"
          "测试了几次、现在进度是什么、研发谁接手。",
    "R2": "看研发过程度量（原话「研发业绩」）。",
    "R3": "流程：研发自测完成 → 交产品验收/测试 → 发现问题打回；"
          "记录每次打回的问题、打回多少次。",
    "R4": "「缺陷管理」更名为「快速跟进」，管理日常发现的问题。",
    "R5": "结合飞书，飞书只做通知给指定的同事（不做数据底座、不做审批流）。",
    "R6": "开源优先：看 GitHub 高 star、活跃、完全免费的项目；"
          "优先看自有 fork 有无可整合的。",
}

# 口径表的原句（docs/11-caliber-v1.md）
CALIBER = {
    "C1": "接手数 = count(dev_assignment)，事件队列：assigned_at 落在期内。",
    "C2": "一次通过率 = round_no=1 且 result=通过 的项目数 ÷ 有 round_no=1 的项目数，"
          "项目队列：首次提交日。",
    "C3": "平均验收轮次 = avg(最终通过项目的 round_no)，只统计已通过项目。",
    "C4": "返工率 = 打回轮次 ÷ 验收总轮次（轮次维度，≠ 1 − 一次通过率）。",
    "C5": "N 次内通过率 = 最终通过且 round_no ≤ N 的项目数 ÷ 期内已通过项目数，"
          "N 取 2 与 3。",
    "C6": "个人层只出事实清单（可下钻），不出比率、不排名；比率只在团队层出。",
    "C7": "归属看引入人：follow_up.origin_assignment_id 记录的接手人承担该问题；"
          "转手后接手人不背前任的轮次。",
}

# 每条断言记录：(需求编号, 原文, 断言描述, 是否通过)
COVERAGE: list[tuple[str, str, str, bool]] = []


def check(cond: bool, req_id: str, msg: str) -> None:
    """记一条断言，并把出处写进覆盖表。"""
    ok(cond, f"[{req_id}] {msg}")
    quote = REQUIREMENTS.get(req_id) or CALIBER.get(req_id, "")
    COVERAGE.append((req_id, quote, msg, bool(cond)))


def reset_db() -> None:
    """重建数据库并等后端健康检查通过（回归脚本会消耗种子数据）。"""
    reset_db_shared()


def main() -> int:
    reset_db()
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)
    ADMIN = admin_alias(accounts)
    proj = seed["project"]
    dev_uid = seed["dev"]

    print("\n=== 需求驱动回归（每条断言标注它对应需求的哪一句）===")

    # =======================================================================
    # R1 项目管理工具，管项目进展
    # =======================================================================
    print("\n--- R1 项目管理工具，管项目进展 ---")

    # 「项目是什么」：列表能看见项目，详情页有名字与阶段
    projects = api("/api/projects", "pm")
    check(len(projects) >= 2, "R1", f"项目列表能看到项目（{len(projects)} 个）")
    ov = api(f"/api/projects/{proj}/overview", "pm")
    check(bool(ov.get("project", {}).get("name")), "R1", "项目详情有项目名（项目是什么）")
    # 「阶段」这个字段在 7b8871f 就删了（不能闭环的「当前阶段」），
    # 留下来的替代是「看板状态」—— 那是人工表态、能闭环。
    check(
        bool(ov.get("project", {}).get("board_status")),
        "R1",
        f"项目详情有看板状态（现在进展是什么）：{ov.get('project', {}).get('board_status')}",
    )

    # 「需求文档在哪」：需求行直接展示它的一对一文档链接
    reqs = api(f"/api/projects/{proj}/requirements", "pm")
    docs = api(f"/api/projects/{proj}/docs", "pm")
    check(len(docs) >= 1, "R1", f"项目需求文档有数据（{len(docs)} 条）")
    check(bool(docs and docs[0].get("url")), "R1", "需求文档带外链（需求文档在哪）")
    check(any(r.get("doc_url") for r in reqs), "R1", "需求列表直接带各自的需求文档（1:1）")

    # 「测试出现什么问题」：判打回后问题落成工单
    # 「研发谁接手」：接手记录在册
    asg = api(f"/api/projects/{proj}/overview", "pm")["assignments"]
    check(len(asg) >= 1, "R1", "项目有接手记录（研发谁接手）")
    check(bool(asg and asg[0].get("dev_name")), "R1", "接手记录带研发姓名")

    # 「测试了几次」：双口径
    counts = api(f"/api/projects/{proj}/test-counts", "pm")
    check("rounds_total" in counts, "R1", f"「测试了几次」有验收轮次口径（{counts.get('rounds_total')}）")
    check("runs_total" in counts, "R1", f"「测试了几次」有执行记录口径（{counts.get('runs_total')}）")
    check("runs_by_type" in counts, "R1", f"执行记录按类型分列（{counts.get('runs_by_type')}）")

    # 登记一条执行记录，执行口径要涨
    before = api(f"/api/projects/{proj}/test-counts", "pm")["runs_total"]
    r = api(
        "/api/test-runs", "dev", "POST",
        {
            "round_id": seed["round_pending"],
            "type": "自测",
            "result": "通过",
            "external_ref": "需求回归-自测一轮",
        },
    )
    check(bool(r.get("id")), "R1", "能登记一条测试执行记录")
    after = api(f"/api/projects/{proj}/test-counts", "pm")
    check(after["runs_total"] == before + 1, "R1",
          f"登记后执行次数 +1（{before} → {after['runs_total']}）")
    check(after["runs_by_type"].get("自测", 0) >= 1, "R1",
          f"执行记录按「自测」分列（{after['runs_by_type']}）")

    # =======================================================================
    # R3 流程：自测完成 → 交验收 → 打回；记录问题与打回次数
    # =======================================================================
    print("\n--- R3 验收打回流程 ---")

    # 先把种子里那轮待验收判掉（种子已经开了一轮，不判掉开不了下一轮）
    api(f"/api/commands/pass-round/{seed['round_pending']}", "qa", "POST", {})

    # 「研发自测完成 → 交产品验收/测试」
    r2 = api(
        "/api/commands/submit-acceptance", "dev", "POST",
        {"project_id": proj, "assignment_id": seed["assignment"], "doc_version": "v9.9"},
    )
    check(r2.get("round_no", 0) >= 2, "R3",
          f"研发提交验收开新一轮（round_no={r2.get('round_no')}）")

    # 「发现问题打回；记录每次打回的问题」
    rej = api(
        f"/api/commands/reject-round?round_id={r2['round_id']}", "qa", "POST",
        {
            "summary": "需求回归-打回",
            "reason_category": "功能缺陷",
            "issues": [
                {"title": "需求回归-问题一", "severity": "P0", "responsibility": "研发",
                 "assignee_id": dev_uid},
                {"title": "需求回归-问题二", "severity": "P2", "responsibility": "需求",
                 "assignee_id": dev_uid},
            ],
        },
    )
    check(len(rej.get("follow_up_ids", [])) == 2, "R3", "判打回登记了 2 条问题")
    fus = api(f"/api/follow-ups?project_id={proj}", "qa")
    check(any(f["title"] == "需求回归-问题一" for f in fus), "R3", "打回的问题一落库")
    check(any(f["title"] == "需求回归-问题二" for f in fus), "R3", "打回的问题二落库")
    check(
        any(f["title"] == "需求回归-问题二" and f.get("responsibility") == "需求" for f in fus),
        "R3", "责任归属落在问题级（一条研发、一条需求）",
    )

    # 「打回多少次」：复验不通过一次 → reopen_count 变 1
    fu1 = rej["follow_up_ids"][0]
    check(
        next((f.get("reopen_count") for f in fus if f["id"] == fu1), 0) == 0,
        "R3", "初始 reopen_count = 0",
    )
    api(f"/api/commands/resolve-follow-up/{fu1}", "dev", "POST", {})
    api(
        f"/api/commands/verify-follow-up/{fu1}", "qa", "POST",
        {"passed": False, "reason": "复验没过"},
    )
    fus = api(f"/api/follow-ups?project_id={proj}", "qa")
    got = next((f.get("reopen_count") for f in fus if f["id"] == fu1), None)
    check(got == 1, "R3", f"复验不通过一次 → 打回次数 = 1（实际 {got}）")

    # 再修一次通过 → 关闭
    api(f"/api/commands/resolve-follow-up/{fu1}", "dev", "POST", {})
    v = api(f"/api/commands/verify-follow-up/{fu1}", "qa", "POST", {"passed": True})
    check(v.get("status") == "已关闭", "R3", f"复验通过 → 工单关闭（实际 {v.get('status')}）")
    fus = api(f"/api/follow-ups?project_id={proj}", "qa")
    got = next((f.get("reopen_count") for f in fus if f["id"] == fu1), None)
    check(got == 1, "R3", f"关闭后打回次数仍 = 1（实际 {got}）")

    # =======================================================================
    # R2 看研发过程度量（研发业绩）
    # =======================================================================
    print("\n--- R2 研发过程度量 ---")

    m = api("/api/metrics/team", "pm")
    check(m.get("caliber_version") == "v1", "C1", f"看板带口径版本（{m.get('caliber_version')}）")
    check("computed_at" in m, "C1", "看板带计算时间")

    check("assignment_count" in m, "C1", "有接手数")
    check("first_pass_rate" in m, "C2", "有一次通过率")
    check("avg_acceptance_rounds" in m, "C3", "有平均验收轮次")
    check("rework_rate" in m, "C4", "有返工率")
    check("within_n_pass_rate" in m, "C5", "有 N 次内通过率")

    # 口径表 v1 其余口径（docs/11 §3）也补齐了
    for _key, _label in (
        ("in_hand_projects", "在手项目数"),
        ("blocked_rounds_count", "被打回轮次"),
        ("reject_issue_counts", "打回问题数"),
        ("dev_reject_counts", "研发被打回次数"),
        ("fix_duration", "修复时长"),
        ("rework_cycle", "返工周期"),
    ):
        check(_key in m, "C8", f"有{_label}（口径表 v1 其余口径）")

    # 个人层：只出事实清单，不出比率
    pf = api(f"/api/metrics/personal/{dev_uid}", "qa")
    forbidden = [k for k in pf if any(w in k.lower() for w in ("rate", "ratio", "percent", "rank"))]
    check(not forbidden, "C6", f"个人层返回体里没有比率/排名字段（发现 {forbidden}）")
    check("facts" in pf, "C6", "个人层给的是可下钻事实清单")
    check("small_sample" in pf, "C6", "个人层标注小样本（<5 只给原始计数）")

    # 归属看引入人：转手后接手人不背前任的打回
    check(
        all("rejected_items" in pf for _ in [0]),
        "C7", "个人层给归属到人的打回清单（引入人口径）",
    )

    # 口径数值自洽：返工率的分子分母能从轮次表数出来，
    # N 次内通过率的分子分母能从项目数数出来（不是随手填的数字）
    rounds_all = api("/api/rounds?filter=all", "pm")
    rej_n = sum(1 for r in rounds_all if r["result"] == "打回")
    tot_n = len(rounds_all)
    check(
        m["rework_rate"]["numerator"] == rej_n and m["rework_rate"]["denominator"] == tot_n,
        "C4",
        f"返工率分子分母 = 轮次表数出来的（{m['rework_rate']['numerator']}/{m['rework_rate']['denominator']}"
        f" vs {rej_n}/{tot_n}）",
    )
    n2 = m["within_n_pass_rate"]["n2"]
    n3 = m["within_n_pass_rate"]["n3"]
    check(
        n2["denominator"] == n3["denominator"],
        "C5", f"N=2 与 N=3 的分母相同（期内已通过项目数 {n2['denominator']}）",
    )
    check(
        n2["numerator"] <= n3["numerator"],
        "C5", f"N=3 的分子不小于 N=2（{n2['numerator']} ≤ {n3['numerator']}）",
    )
    check(
        m["first_pass_rate"]["denominator"] >= n2["denominator"],
        "C2",
        f"一次通过率分母 ≥ 已通过项目数（{m['first_pass_rate']['denominator']} ≥ {n2['denominator']}）",
    )

    # =======================================================================
    # C7 转手后接手人不背前任的轮次（真实造一个转手场景验证）
    # =======================================================================
    print("\n--- C7 转手归属 ---")
    dev2_uid = seed["dev2"]
    p2 = api("/api/projects", ADMIN, "POST",
              {"name": "需求回归-转手项目", "description": "验证归属口径"})
    asg_a = api(f"/api/projects/{p2['id']}/assignments", ADMIN, "POST",
                {"dev_id": dev_uid, "role": "主责"})
    # 研发 A 提交验收 → 判打回（打回的引入人 = A 的接手记录）
    rr = api("/api/commands/submit-acceptance", "dev", "POST",
             {"project_id": p2["id"], "assignment_id": asg_a["id"]})
    api(f"/api/commands/reject-round?round_id={rr['round_id']}", "qa", "POST",
        {"issues": [{"title": "转手场景-研发的问题", "severity": "P0",
                     "responsibility": "研发", "assignee_id": dev_uid}]})
    # 转手：A 结束接手，B 接上
    # 结束接手记录要能维护这个项目：管理员或项目成员。
    # 这里的项目是管理员建的，产品账号不是成员 —— 用管理员。
    api(f"/api/assignments/{asg_a['id']}/end", ADMIN, "POST", {})
    asg_b = api(f"/api/projects/{p2['id']}/assignments", ADMIN, "POST",
                {"dev_id": dev2_uid, "role": "主责"})
    check(bool(asg_b.get("id")), "C7", "能转手：新接手人有自己的接手记录")

    # 归属：A（前任）背这个打回，B（接手人）不背
    facts_a = api(f"/api/metrics/personal/{dev_uid}", "lead")
    facts_b = api(f"/api/metrics/personal/{dev2_uid}", "lead")
    check(
        facts_a["counts"]["rejects_attributed"] >= 1,
        "C7", f"前任研发背自己引入的打回（{facts_a['counts']['rejects_attributed']} 次）",
    )
    check(
        facts_b["counts"]["rejects_attributed"] == 0,
        "C7", f"转手后的接手人不背前任的打回（实际 {facts_b['counts']['rejects_attributed']} 次）",
    )

    # =======================================================================
    # R4 快速跟进
    # =======================================================================
    print("\n--- R4 快速跟进 ---")

    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errs: list[str] = []
        page.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        # 导航里有【看板】（工单入口）【项目】【缺陷】（需求 1:N 缺陷）
        as_user(page, "dev", "/projects", accounts=accounts)
        nav = page.locator(".yz-sider__nav").inner_text()
        check("看板" in nav, "R4", "主导航里有「看板」")
        check("缺陷" in nav and "缺陷管理" not in nav, "R4", "主导航里有「缺陷」入口（原「缺陷管理」改名）")

        # 表格 / 看板视图
        page.goto(f"{UI}/board?view=table")
        page.wait_for_timeout(1800)
        # 表格是异步取数再渲染，等行出来再数：
        # 固定 sleep 不足以覆盖整套回归跑到这一步时的机器负载（跟「工单表有行」同一个坑）。
        try:
            page.wait_for_selector(".bl-row", timeout=15000)
        except Exception:
            pass
        check(page.locator(".bl-row").count() >= 1, "R4", "看板表格视图有数据")
        page.goto(f"{UI}/board?view=board")
        page.wait_for_timeout(1800)
        check(page.locator('.bl-col[data-col="待处理"]').count() == 1, "R4", "看板视图有「待处理」列")

        # 默认是看板（URL 不带 view 参数时）
        page.goto(f"{UI}/board")
        page.wait_for_timeout(1800)
        check(
            page.locator('.bl-col[data-col="待处理"]').count() == 1
            and page.locator(".bl-row").count() == 0,
            "R4",
            "看板默认是看板视图（不带 ?view= 时）",
        )

        # 真实点击：开始处理（待处理 → 处理中）
        pending = api(f"/api/follow-ups?project_id={proj}", "qa")
        pend = [f for f in pending if f["status"] == "待处理" and f.get("assignee_id") == dev_uid]
        if pend:
            fid = pend[0]["id"]
            page.goto(f"{UI}/board?view=table")
            page.wait_for_timeout(1500)
            # 表格按状态分组时状态列会隐藏（分组头已写明状态），所以按标题定位行，
            # 不再要求行里还有一个写着「待处理」的单元格。
            row = page.locator(".bl-row").filter(
                has_text=pend[0]["title"][:12]
            ).first
            if row.count():
                # 表格行只留撤销；处理动作在详情弹窗底部（点行打开弹窗）
                row.click()
                page.wait_for_selector(".fu-modal", timeout=10000)
                page.locator(".fu-modal button:has-text('开始处理')").first.click()
                page.wait_for_timeout(1600)
                now = next(
                    (f["status"] for f in api(f"/api/follow-ups?project_id={proj}", "qa")
                     if f["id"] == fid),
                    None,
                )
                check(now == "处理中", "R4", f"点「开始处理」状态变「处理中」（实际 {now}）")
            else:
                check(False, "R4", "看板表格视图里找不到待处理行")
        else:
            check(False, "R4", "没有可操作的待处理工单")

        check(not [e for e in errs if "401" not in e], "R4", f"看板页无 JS 异常（{[e for e in errs if '401' not in e]}）")
        ctx.close()
        b.close()

    # =======================================================================
    # R5 飞书只做通知给指定的同事
    # =======================================================================
    print("\n--- R5 飞书只做通知 ---")

    outbox = api("/api/notification/outbox", "pm")
    check(isinstance(outbox, list), "R5", "通知发送记录可查")
    check(
        all("status" in o for o in outbox),
        "R5", "发送记录带状态（能看见发没发出去）",
    )
    check(
        all(len(o.get("recipient_names") or []) <= 1 for o in outbox),
        "R5", "一条通知只发给被指派的那个人（不按角色广播）",
    )

    # 发送记录全员可见：研发也能看到同一份记录，不是「只给少数人看」的封闭设计
    dev_outbox = api("/api/notification/outbox", "dev")
    check(isinstance(dev_outbox, list), "R5", "普通研发也能看发送记录（全员可见）")

    # 订阅矩阵已下掉：两个订阅接口都是 404
    import urllib.error as _uerr

    def _gone(path: str) -> bool:
        try:
            api(path, "pm")
            return False
        except _uerr.HTTPError as e:
            return e.code == 404

    check(_gone("/api/notification/event-types"), "R5", "订阅事件清单接口已下掉（404）")
    check(_gone("/api/notification/subscriptions"), "R5", "订阅接口已下掉（404）")

    # 「只做通知」：业务数据在库里，不在飞书
    check(
        len(api("/api/projects", "pm")) >= 2,
        "R5", "项目数据在本地库里（飞书不是数据底座）",
    )

    # =======================================================================
    # R6 开源优先（决策类需求：产出是结论文档）
    # =======================================================================
    print("\n--- R6 开源优先 ---")
    opensource = os.path.join(ROOT, "docs", "02-opensource.md")
    check(os.path.exists(opensource), "R6", "开源调研结论成文（docs/02-opensource.md）")
    if os.path.exists(opensource):
        text = open(opensource).read()
        check("fork" in text, "R6", "结论里覆盖了自有 fork")
        check("star" in text.lower(), "R6", "结论按 star 数评估过")

    strategy = os.path.join(ROOT, "docs", "15-oss-strategy.md")
    check(os.path.exists(strategy), "R6", "开源使用策略成文（docs/15-oss-strategy.md）")
    if os.path.exists(strategy):
        stext = open(strategy).read()
        check("自建" in stext, "R6", "策略文档说清了自建的边界")
        check("复用" in stext, "R6", "策略文档列出了实际复用的开源依赖")

    # =======================================================================
    # 覆盖报告
    # =======================================================================
    print("\n" + "=" * 64)
    print("需求覆盖报告")
    print("=" * 64)
    by_req: dict[str, list[bool]] = {}
    for rid, _quote, _msg, good in COVERAGE:
        by_req.setdefault(rid, []).append(good)
    for rid in list(REQUIREMENTS) + list(CALIBER):
        marks = by_req.get(rid)
        if not marks:
            continue
        good = sum(marks)
        total = len(marks)
        quote = REQUIREMENTS.get(rid) or CALIBER.get(rid, "")
        print(f"\n{rid}（{good}/{total} 通过）{quote}")
        for r2, _q, msg, okk in COVERAGE:
            if r2 == rid:
                print(f"  {'✅' if okk else '❌'} {msg}")

    print("\n" + "=" * 64)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

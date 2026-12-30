"""播种：造够多的行，让表格能滚动，滚动锚定才测得出来。

ui_full_seed 造的行数太少（工单 2 条），表格内容不够高，
滚不动就没法测「刷新后位置保住了吗」。

账号表跟 ui_full_seed 一样写进 backups/ui_scroll_seed.json，
回归脚本用 load_accounts() 读 —— 写死「admin/admin」会在换种子时
静默登录失败（这个种子里管理员叫 lizong，不叫 admin）。
"""

import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from pmtool.db import get_database_url, make_engine, make_session_factory  # noqa: E402
from pmtool.models import (  # noqa: E402
    DevAssignment,
    FollowUp,
    Milestone,
    Project,
    Rejection,
    TestRound,
    User,
)
from pmtool.services.passwords import hash_password  # noqa: E402

# PMTOOL_TEST_DSN 优先是刻意的：滚动回归有时直接跑在测试库上。
# 两个都没给时退回默认连接串（按 PMTOOL_DB_* 分量拼装），不要传 None ——
# make_engine(None) 会当成「用默认」再解析一次，但 make_engine(DSN) 传 None
# 与不传语义不同，容易踩坑。
DSN = os.environ.get("PMTOOL_TEST_DSN") or get_database_url()

COUNT = int(os.environ.get("PMTOOL_SCROLL_ROWS", "60"))
PROJECT_COUNT = int(os.environ.get("PMTOOL_SCROLL_PROJECTS", "40"))


def main() -> None:
    factory = make_session_factory(make_engine(DSN))
    s = factory()
    tag = uuid.uuid4().hex[:6]

    pm = User(feishu_open_id=f"ou_scroll_pm_{tag}", name="张敏", role="product",
              username="zhangmin", password_hash=hash_password("pm123456"))
    dev = User(feishu_open_id=f"ou_scroll_dev_{tag}", name="李四", role="dev",
               username="lisi", password_hash=hash_password("dev123456"))
    qa = User(feishu_open_id=f"ou_scroll_qa_{tag}", name="王芳", role="qa",
              username="wangfang", password_hash=hash_password("qa123456"))
    lead = User(feishu_open_id=f"ou_scroll_lead_{tag}", name="李总", role="admin",
                username="lizong", password_hash=hash_password("lead123456"))
    s.add_all([pm, dev, qa, lead])
    s.flush()

    # 项目也要多：项目台账表按项目列，一两个项目撑不起可滚动高度
    projects = [
        Project(name=f"滚动锚定主项目 {tag}", description="造多行测滚动", pm_id=pm.id),
        Project(name=f"第二个项目 {tag}", description="筛选排序用", pm_id=pm.id),
    ]
    for i in range(PROJECT_COUNT):
        projects.append(
            Project(
                name=f"批量项目 {i + 1:03d} {tag}",
                description="撑高项目台账",
                pm_id=pm.id if i % 2 else dev.id,
            )
        )
    s.add_all(projects)
    s.flush()

    proj = projects[0]
    proj2 = projects[1]

    s.add(DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责"))
    s.add(DevAssignment(project_id=proj2.id, dev_id=dev.id, role="主责"))
    s.flush()

    # 阶段由「轮次 + 里程碑」派生（progress.derive_project_stage）：
    # 有待验收轮次 → 验收中；最近一轮打回 → 返工中；通过且有已完成里程碑 → 已验收。
    # 没有轮次的话所有项目都是「研发中」，阶段筛选就永远筛不出东西。
    today = datetime.now(timezone.utc).date()
    milestone_states = ["进行中", "未开始", "已完成"]
    for i, p in enumerate(projects):
        s.add(
            Milestone(
                project_id=p.id,
                name=f"里程碑 {i + 1}",
                planned_at=today - timedelta(days=i % 10),
                status=milestone_states[i % 3],
            )
        )
    s.flush()

    # 每种阶段造几个项目，阶段筛选才有东西可筛
    round_results = [("待验收", 1), ("打回", 2), ("通过", 3)]
    for i, p in enumerate(projects):
        asg = DevAssignment(project_id=p.id, dev_id=dev.id, role="主责")
        s.add(asg)
        s.flush()
        result, round_no = round_results[i % 3]
        s.add(
            TestRound(
                project_id=p.id,
                assignment_id=asg.id,
                round_no=round_no,
                tester_id=qa.id,
                result=result,
                doc_version="v1",
            )
        )
    s.flush()

    # 状态轮着来，四个列都有行
    statuses = ["待处理", "处理中", "待确认", "已关闭"]
    severities = ["P0", "P1", "P2", "P3"]
    rows = []
    # 工单主要挂在 proj/proj2 上：项目详情页按项目过滤，
    # 挂到第三个项目以后详情页的工单表就是空的，测不了。
    for i in range(COUNT):
        rows.append(
            FollowUp(
                title=f"滚动锚定测试工单第 {i + 1} 号",
                detail="用来把表格撑到能滚动的高度",
                source=["验收打回", "日常", "线上", "客户"][i % 4],
                project_id=proj.id if i % 2 else proj2.id,
                severity=severities[i % 4],
                priority=severities[i % 4],
                status=statuses[i % 4],
                assignee_id=dev.id if i % 2 else qa.id,
                responsibility=["研发", "需求", "环境", "第三方"][i % 4],
                created_at=datetime.now(timezone.utc) - timedelta(days=i),
            )
        )
    s.add_all(rows)
    s.flush()

    # 「验收打回」的工单要挂上**真的**打回记录。
    #
    # 之前这些工单只写了 source="验收打回"，rejection_id 是空的 ——
    # 于是详情弹窗里「哪一轮验收打的」永远是「—」，用户从工单跳不回
    # 那一轮验收。**种子数据在骗人**：界面上说「验收打回」，实际没有打回。
    # 演示与回归都建立在这个假前提上。
    #
    # 现在给每个项目造一条真的打回轮次 + rejection，工单通过
    # rejection_id 关联回去。
    rejected_fus = [f for f in rows if f.source == "验收打回"]
    by_project: dict[str, list[FollowUp]] = {}
    for f in rejected_fus:
        by_project.setdefault(f.project_id, []).append(f)

    for pid, fus in by_project.items():
        asg = (
            s.query(DevAssignment)
            .filter(DevAssignment.project_id == pid)
            .first()
        )
        if asg is None:
            continue
        # 用 max+1 而不是 count+1：轮次号可能有缺口（count+1 会撞唯一约束
        # uq_test_round_project_round）
        max_no = (
            s.query(TestRound)
            .filter(TestRound.project_id == pid)
            .order_by(TestRound.round_no.desc())
            .first()
        )
        round_no = (max_no.round_no + 1) if max_no else 1
        rnd = TestRound(
            project_id=pid,
            assignment_id=asg.id,
            round_no=round_no,
            tester_id=qa.id,
            result="打回",
            doc_version="v1",
        )
        s.add(rnd)
        s.flush()
        rej = Rejection(
            test_round_id=rnd.id,
            rejected_by=qa.id,
            reason_category="功能缺陷",
            summary=f"第 {rnd.round_no} 轮验收未通过",
        )
        s.add(rej)
        s.flush()
        for f in fus:
            f.rejection_id = rej.id

    s.commit()

    # 账号表写进 JSON：回归脚本用 load_accounts() 读它，
    # 不用在脚本里写死用户名 —— 写死会在换种子时静默登录失败。
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    seed_file = os.environ.get(
        "PMTOOL_SEED_FILE", os.path.join(root, "backups", "ui_scroll_seed.json")
    )
    os.makedirs(os.path.dirname(seed_file), exist_ok=True)
    with open(seed_file, "w") as f:
        json.dump(
            {
                "accounts": {
                    "pm": {"username": pm.username, "password": "pm123456"},
                    "dev": {"username": dev.username, "password": "dev123456"},
                    "qa": {"username": qa.username, "password": "qa123456"},
                    "lead": {"username": lead.username, "password": "lead123456"},
                },
                "note": (
                    f"滚动锚定专用种子：{COUNT} 条工单 / {PROJECT_COUNT} 个项目。"
                    "管理员账号别名是 lead（不是 admin）。"
                ),
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    print(
        f"滚动锚定种子完成：{COUNT} 条工单，两个项目（含验收打回关联）；"
        f"账号表写入 {seed_file}"
    )


if __name__ == "__main__":
    main()

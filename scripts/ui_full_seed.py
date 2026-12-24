#!/usr/bin/env python3
"""全功能回归种子：把四种角色、四类工单状态、里程碑/阻塞/文档/流水都铺满。

给 scripts/ui_full_regression.py 用（每个功能点都要有数据可点）。
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))

from pmtool.db import get_database_url, make_engine, make_session_factory  # noqa: E402

# 连接串由 pmtool.dsn 统一解析（DATABASE_URL 优先，否则按 PMTOOL_DB_* 分量拼装），
# 不写死 127.0.0.1:5433 —— 那是本机基建的映射端口，别人 clone 后未必一样。
DSN = get_database_url()
from pmtool.models import (  # noqa: E402
    Blocker,
    Defect,
    DevAssignment,
    FollowUp,
    FollowUpEvent,
    Milestone,
    ProgressEntry,
    Project,
    Requirement,
    Rejection,
    TestRound,
    User,
)
from pmtool.services import commands as cmd  # noqa: E402
from pmtool.services import audit as audit_svc  # noqa: E402
from pmtool.services import follow_up_codes as codes_svc  # noqa: E402
from pmtool.services import progress as progress_svc  # noqa: E402
from pmtool.services import ledger as ledger_svc  # noqa: E402
from pmtool.services.passwords import hash_password  # noqa: E402


def main() -> None:
    factory = make_session_factory(make_engine(DSN))
    s = factory()
    tag = uuid.uuid4().hex[:6]

    pm = User(feishu_open_id=f"ou_full_pm_{tag}", name="张敏", role="product",
              username="zhangmin", password_hash=hash_password("pm123456"))
    dev = User(feishu_open_id=f"ou_full_dev_{tag}", name="李四", role="dev",
               username="lisi", password_hash=hash_password("dev123456"))
    dev2 = User(feishu_open_id=f"ou_full_dev2_{tag}", name="王五", role="dev",
                username="wangwu", password_hash=hash_password("dev123456"))
    qa = User(feishu_open_id=f"ou_full_qa_{tag}", name="王芳", role="qa",
              username="wangfang", password_hash=hash_password("qa123456"))
    lead = User(feishu_open_id=f"ou_full_lead_{tag}", name="李总", role="admin",
                username="lizong", password_hash=hash_password("lead123456"))
    s.add_all([pm, dev, dev2, qa, lead])
    s.flush()

    # 本地 mock 飞书登录（FEISHU_MOCK=1）不带 as_user 时，登录身份由后端从库里
    # 解析（优先取迁移预置的 admin 账号，按 users.id 落位）。
    # 早先这里把 admin 的 feishu_open_id 改写成 "mock-open-id" 来对齐后端的
    # 硬编码常量 —— 那个耦合一断（重建库、跑别的 seed）登录就 403，
    # 本仓库已因此复发多次。身份解析现在不依赖任何 open_id 字面量，
    # 所以这里什么都不用做。
    admin = s.query(User).filter(User.username == "admin").one_or_none()
    if admin is not None and not admin.feishu_open_id:
        # 预置 admin 本来就没有 open_id（它用账号密码登录）。
        # 留一个可辨识的占位值，通知外发的收件人映射才有 key。
        admin.feishu_open_id = f"ou_local_admin_{tag}"

    # 两个项目：主项目铺满状态，第二个用来验证列表多行/筛选/排序
    proj = Project(name=f"全功能主项目 {tag}", description="回归用", pm_id=pm.id)
    proj2 = Project(name=f"第二个项目 {tag}", description="筛选排序用", pm_id=pm.id)
    s.add_all([proj, proj2])
    s.flush()

    asg = DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责")
    s.add(asg)
    s.flush()
    asg2 = DevAssignment(project_id=proj2.id, dev_id=dev.id, role="主责")
    s.add(asg2)
    s.flush()

    # 里程碑：一个逾期（进行中）、一个已完成、一个未开始
    today = datetime.now(timezone.utc).date()
    ms_overdue = Milestone(
        project_id=proj.id, name="接口联调", planned_at=today - timedelta(days=3), status="进行中"
    )
    ms_todo = Milestone(
        project_id=proj.id, name="UAT 通过", planned_at=today + timedelta(days=10), status="未开始"
    )
    ms_done = Milestone(
        project_id=proj.id, name="需求冻结", planned_at=today - timedelta(days=30),
        actual_at=today - timedelta(days=28), status="已完成",
    )
    s.add_all([ms_overdue, ms_todo, ms_done])
    s.flush()

    # 阻塞项：一个未解除、一个已解除
    blk_open = Blocker(project_id=proj.id, title="测试环境没准备好", level="高", owner_id=dev.id)
    blk_done = Blocker(
        project_id=proj.id, title="依赖的第三方接口限流", level="中", cleared_at=datetime.now(timezone.utc)
    )
    s.add_all([blk_open, blk_done])
    s.flush()

    # 需求实体（需求与需求文档 1:1）：先建需求，再把它的专属需求文档生成在这条需求名下
    req_primary = Requirement(
        project_id=proj.id,
        title="登录与权限需求",
        status="进行中",
        created_by=pm.id,
    )
    s.add(req_primary)
    s.flush()
    # 卡片就是需求（需求 : 卡片 = 1 : 1）：下面再建两条需求，各自带一张卡片，
    # 让看板有「待处理 / 处理中 / 待确认 / 已关闭」四种状态可点。
    req_pending = Requirement(
        project_id=proj.id, title="待处理的需求", status="进行中", created_by=pm.id
    )
    req_doing = Requirement(
        project_id=proj.id, title="处理中的需求", status="进行中", created_by=pm.id
    )
    req_closed = Requirement(
        project_id=proj.id, title="已关闭的需求", status="进行中", created_by=pm.id
    )
    s.add_all([req_pending, req_doing, req_closed])
    s.flush()
    doc_primary = ledger_svc.add_requirement_doc(
        s, pm, proj.id, req_primary.title, "https://example.com/doc",
        version="v1.0", owner_id=pm.id,
        content="第一版需求：登录、项目台账、验收轮次。",
        bind_requirement_id=req_primary.id,
    )
    # 缺陷管理：需求 1:N 缺陷（挂在需求下）
    def_open = Defect(
        requirement_id=req_primary.id,
        title="登录页小屏下横向滚动",
        detail="宽 390 时登录按钮被挤出屏幕",
        severity="P1",
        status="待处理",
        assignee_id=dev.id,
        created_by=qa.id,
    )
    def_closed = Defect(
        requirement_id=req_primary.id,
        title="导出 CSV 少一列",
        detail="缺「负责人」列",
        severity="P2",
        status="已关闭",
        assignee_id=dev.id,
        created_by=pm.id,
    )
    s.add_all([def_open, def_closed])
    s.flush()
    # 进展流水
    s.add(ProgressEntry(project_id=proj.id, author_id=dev.id, body="完成登录模块开发"))
    s.add(ProgressEntry(project_id=proj.id, author_id=pm.id, body="确认了验收标准"))
    s.flush()

    # 第一轮：打过回 → 产生工单（供看板/表格四种状态）
    r_rejected = cmd.submit_acceptance(s, dev, proj.id, asg.id, doc_version="v1.0")
    cmd.reject_round(
        s,
        qa,
        r_rejected.round_id,
        [
            cmd.IssueInput(
                title="登录态失效后仍显示已登录",
                severity="P0",
                responsibility="研发",
                assignee_id=dev.id,
            ),
            cmd.IssueInput(
                title="列表分页文案写错",
                severity="P2",
                responsibility="研发",
                assignee_id=dev.id,
            ),
        ],
        summary="首轮验收不通过",
    )
    s.flush()
    # 第二轮：待验收（同一项目同时只允许一轮待验收）
    r_pending = cmd.submit_acceptance(s, dev, proj.id, asg.id, doc_version="v1.1")

    fus = s.query(FollowUp).filter(FollowUp.project_id == proj.id).all()
    f_pending = next(f for f in fus if f.title.startswith("登录态"))
    f_inprog = next(f for f in fus if f.title.startswith("列表分页"))

    # 推一条到「处理中」、一条到「待确认」，再补一条「已关闭」
    from pmtool.services.follow_up_start import start_follow_up

    start_follow_up(s, dev, f_inprog.id)  # 待处理 → 处理中

    # 需求自带的三张卡（需求 : 卡片 = 1 : 1）：待处理 / 处理中 / 已关闭
    # 短码要跟平时发号一样（TSK + 空格 + 三位数字），所以走发号服务，
    # 手拼字母数字会被编号解析器当序号解析而报错。
    card_codes = codes_svc.reserve_codes(s, "日常", 3)
    card_pending = FollowUp(
        code=card_codes[0], title="待处理的卡片", project_id=proj.id,
        requirement_id=req_pending.id, severity="P2", status="待处理", assignee_id=dev.id,
        source="日常",
    )
    card_doing = FollowUp(
        code=card_codes[1], title="处理中的卡片", project_id=proj.id,
        requirement_id=req_doing.id, severity="P2", status="处理中", assignee_id=dev.id,
        source="日常",
    )
    card_closed = FollowUp(
        code=card_codes[2], title="已关闭的卡片", project_id=proj.id,
        requirement_id=req_closed.id, severity="P2", status="待确认", assignee_id=dev.id,
        source="日常",
    )
    s.add_all([card_pending, card_doing, card_closed])
    s.flush()
    # 「处理中」那张卡补一条初始状态事件（直接改 status 不会写事件，
    # 那样「接受时间」（待处理→处理中）就找不到，度量页算不出接受耗时）
    audit_svc.add_event(
        s, card_doing.id, "状态转移", actor_id=dev.id,
        payload=json.dumps({"from": "待处理", "to": "处理中"}, ensure_ascii=False),
    )
    # 「已关闭」那张卡：待处理 → 待确认 → 已关闭，两段事件都要有
    audit_svc.add_event(
        s, card_closed.id, "状态转移", actor_id=dev.id,
        payload=json.dumps({"from": "待处理", "to": "待确认"}, ensure_ascii=False),
    )
    s.flush()
    cmd.verify_follow_up(s, qa, card_closed.id, passed=True)  # 待确认 → 已关闭

    s.commit()
    out = {
        "pm_open_id": pm.feishu_open_id,
        "pm": pm.id,
        "dev": dev.id,
        "dev2": dev2.id,
        "qa": qa.id,
        "lead": lead.id,
        # 账号密码（人工复查用；密码见各自后缀）
        "accounts": {
            "pm": {"username": "zhangmin", "password": "pm123456"},
            "dev": {"username": "lisi", "password": "dev123456"},
            "dev2": {"username": "wangwu", "password": "dev123456"},
            "qa": {"username": "wangfang", "password": "qa123456"},
            "lead": {"username": "lizong", "password": "lead123456"},
            "admin": {"username": "admin", "password": "admin"},
        },
        "project": proj.id,
        "project2": proj2.id,
        "requirement_doc": doc_primary.id,
        "requirement": req_primary.id,
        "requirements": {
            "primary": req_primary.id,
            "pending": req_pending.id,
            "doing": req_doing.id,
            "closed": req_closed.id,
        },
        "defects": {"open": def_open.id, "closed": def_closed.id},
        "assignment": asg.id,
        "assignment2": asg2.id,
        "round_pending": r_pending.round_id,
        "round_rejected": r_rejected.round_id,
        "followups": {
            "pending": f_pending.id,
            "in_progress": f_inprog.id,
            "closed": card_closed.id,
            "card_pending": card_pending.id,
            "card_doing": card_doing.id,
        },
    }
    # 种子文件路径可覆盖：隔离验证跑在自己的库/id 上，不能覆盖共享的那份
    # （否则和别处正在跑的验证互相抢 id，表现为「刚跑完就找不到数据」）。
    seed_path = os.environ.get(
        "PMTOOL_SEED_FILE", os.path.join(ROOT, "backups", "ui_full_seed.json")
    )
    os.makedirs(os.path.dirname(seed_path), exist_ok=True)
    with open(seed_path, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""浏览器回归种子：在 pmtool_dev 里建一套完整的演示数据。

给前端回归用（判打回 → 复验 → 通过整条链路能在界面上点一遍）：
pm / dev / qa / lead 四个用户 + 一个项目 + 一条已指派 + 一轮待验收。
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
    DevAssignment,
    FollowUp,
    Milestone,
    Project,
    Requirement,
    RequirementDoc,
    TestRound,
    User,
)
from pmtool.services import commands as cmd  # noqa: E402
from pmtool.services.passwords import hash_password  # noqa: E402


def main() -> None:
    factory = make_session_factory(make_engine(DSN))
    s = factory()
    tag = uuid.uuid4().hex[:6]

    # 账号密码：回归脚本不再用 X-User-Id 旁路（已删除），只能走真实登录。
    pm = User(feishu_open_id=f"ou_ui_pm_{tag}", name="张敏", role="product",
              username="uipm", password_hash=hash_password("pm123456"))
    dev = User(feishu_open_id=f"ou_ui_dev_{tag}", name="李四", role="dev",
               username="uidev", password_hash=hash_password("dev123456"))
    qa = User(feishu_open_id=f"ou_ui_qa_{tag}", name="王芳", role="qa",
              username="uiqa", password_hash=hash_password("qa123456"))
    lead = User(feishu_open_id=f"ou_ui_lead_{tag}", name="李总", role="admin",
                username="uilead", password_hash=hash_password("lead123456"))
    s.add_all([pm, dev, qa, lead])
    s.flush()

    proj = Project(
        name=f"UI 回归项目 {tag}",
        description="浏览器回归用",
        pm_id=pm.id,
        start_date=datetime.now(timezone.utc).date(),
    )
    s.add(proj)
    s.flush()
    asg = DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责")
    s.add(asg)
    s.flush()

    # 逾期里程碑 + 正常里程碑（列表健康度列要有数）
    s.add(
        Milestone(
            project_id=proj.id,
            name="接口联调",
            planned_at=datetime.now(timezone.utc).date() - timedelta(days=2),
            status="进行中",
        )
    )
    s.add(
        Milestone(
            project_id=proj.id,
            name="UAT 通过",
            planned_at=datetime.now(timezone.utc).date() + timedelta(days=10),
            status="未开始",
        )
    )
    doc = RequirementDoc(
        project_id=proj.id,
        title="需求规格 v1",
        url="https://example.feishu.cn/docx/demo",
        version="v1.0",
        owner_id=pm.id,
    )
    s.add(doc)
    s.flush()
    # 需求与需求文档 1:1：同步建一条专属需求指向它
    s.add(
        Requirement(
            project_id=proj.id,
            title=doc.title,
            doc_id=doc.id,
            status="进行中",
            created_by=pm.id,
        )
    )
    s.flush()

    # 一轮待验收（走命令，审计/事件才齐全）
    res = cmd.submit_acceptance(
        s, dev, proj.id, asg.id, doc_version="v1.0"
    )
    # 判打回 → 产生 2 条工单（让看板有卡可拖）
    cmd.reject_round(
        s,
        qa,
        res.round_id,
        [
            cmd.IssueInput(title="登录态失效后仍显示已登录", severity="P0", responsibility="研发", assignee_id=dev.id),
            cmd.IssueInput(title="列表分页文案写错", severity="P2", responsibility="研发", assignee_id=dev.id),
        ],
        summary="首轮验收不通过",
    )
    # 第二轮待验收（再判一次用）
    cmd.submit_acceptance(s, dev, proj.id, asg.id, doc_version="v1.1")
    s.commit()

    fus = (
        s.query(FollowUp)
        .filter(FollowUp.project_id == proj.id)
        .all()
    )
    out = {
        "pm": pm.id,
        "dev": dev.id,
        "qa": qa.id,
        "lead": lead.id,
        "project": proj.id,
        "assignment": asg.id,
        "round1": res.round_id,
        "followups": [{"id": f.id, "status": f.status, "title": f.title} for f in fus],
        "accounts": {
            "pm": {"username": "uipm", "password": "pm123456"},
            "dev": {"username": "uidev", "password": "dev123456"},
            "qa": {"username": "uiqa", "password": "qa123456"},
            "lead": {"username": "uilead", "password": "lead123456"},
        },
    }
    print(json.dumps(out, ensure_ascii=False, indent=1))
    # 种子文件路径可覆盖：隔离验证跑在自己的库/id 上，不能覆盖共享的那份
    seed_path = os.environ.get(
        "PMTOOL_SEED_FILE", os.path.join(ROOT, "backups", "ui_seed.json")
    )
    os.makedirs(os.path.dirname(seed_path), exist_ok=True)
    with open(seed_path, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()

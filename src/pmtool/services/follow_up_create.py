"""命令：create_follow_up，新建日常 / 线上 / 客户来源的快速跟进工单。

为什么需要这个命令：
- 需求 4「快速跟进管理日常发现的问题」需要有入口；
- 业绩字段（严重度、状态）的首次写入必须走命令并留审计
  （docs/01-solution-v2 4.2），不能走通用 CRUD。

与验收打回的分工：
- 「验收打回」来源只能由 reject_round 命令生成（自动带轮次、责任归属、引入人）；
- 这里只允许「日常 / 线上 / 客户」。责任归属先留空，由 lead 走纠错页补；
  这样不会让非验收人通过日常入口填写业绩归属。
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from sqlalchemy.orm import Session

from pmtool.models import FollowUp, Project, Requirement, User
from pmtool.services import audit as audit_svc
from pmtool.services import follow_up_codes as codes_svc
from pmtool.services import notify as notify_svc
from pmtool.services.commands_base import CommandError, NotFound

CREATABLE_SOURCES = ("日常", "线上", "客户")
VALID_SEVERITIES = ("P0", "P1", "P2", "P3")


@dataclass(frozen=True)
class CreateFollowUpResult:
    follow_up_id: str
    code: str
    status: str


def create_follow_up(
    session: Session,
    actor: User,
    *,
    title: str,
    detail: str | None = None,
    source: str = "日常",
    severity: str = "P2",
    project_id: str | None = None,
    assignee_id: str | None = None,
    requirement_id: str | None = None,
) -> CreateFollowUpResult:
    """新建一张快速跟进工单（登录成员都可登记日常问题）。"""
    title = (title or "").strip()
    if not title:
        raise CommandError("问题标题不能为空")
    if len(title) > 200:
        raise CommandError(f"问题标题过长（{len(title)} 字，上限 200）")
    if source not in CREATABLE_SOURCES:
        raise CommandError("来源只能是日常 / 线上 / 客户")
    if severity not in VALID_SEVERITIES:
        raise CommandError(f"严重度只能是 {'/'.join(VALID_SEVERITIES)}，收到的是 {severity}")

    detail_text = (detail or "").strip() or None
    if detail_text and len(detail_text) > 5000:
        raise CommandError("详情过长（上限 5000 字）")

    if project_id:
        if session.get(Project, project_id) is None:
            raise NotFound(f"项目不存在: {project_id}")
    else:
        project_id = None

    # 卡片定位 = 需求下的任务：关联了需求则需求必须属于该项目的真实需求；
    # 给了 requirement_id 没给 project_id 时，由需求反查补上项目，避免卡片又落空间外。
    if requirement_id:
        req = session.get(Requirement, requirement_id)
        if req is None:
            raise CommandError("所属需求不存在")
        if project_id and req.project_id != project_id:
            raise CommandError("所选需求不属于该项目，请选这个项目下的需求")
        if not project_id:
            project_id = req.project_id

    if assignee_id:
        if session.get(User, assignee_id) is None:
            raise CommandError("负责人不存在")
    else:
        # 没指定负责人时，**默认就是创建人自己**。
        #
        # 之前这里是 None（不指派），结果是一张**谁都动不了**的工单：
        # 权限规则是「只有这张工单的负责人能开始处理 / 提交复验」，
        # 而负责人是空的，于是连创建人自己都点不动 —— 用户建完单就卡住，
        # 只能去改数据库或者另找管理员。
        #
        # 建了就是自己的事，要转手再改负责人（跟所有任务系统一个逻辑）。
        assignee_id = actor.id

    code = codes_svc.reserve_codes(session, source, 1)[0]
    fu = FollowUp(
        code=code,
        title=title,
        detail=detail_text,
        source=source,
        project_id=project_id,
        requirement_id=requirement_id or None,
        severity=severity,
        priority=severity,
        status="待处理",
        assignee_id=assignee_id,
        responsibility=None,
    )
    session.add(fu)
    session.flush()

    audit_svc.add_event(
        session,
        fu.id,
        "状态转移",
        actor_id=actor.id,
        payload=json.dumps({"from": None, "to": "待处理"}, ensure_ascii=False),
    )
    audit_svc.record_changes(
        session,
        "follow_up",
        fu.id,
        {
            "severity": (None, fu.severity),
            "status": (None, fu.status),
        },
        actor.id,
    )
    # 指派给别人才通知；自己给自己建的单子不用通知自己
    notify_svc.enqueue_follow_up_assigned(session, fu, actor.id)
    return CreateFollowUpResult(
        follow_up_id=fu.id, code=fu.code, status=fu.status
    )


__all__ = ["CREATABLE_SOURCES", "VALID_SEVERITIES", "CreateFollowUpResult", "create_follow_up"]

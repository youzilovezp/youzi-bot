"""首次部署示例数据：让第一次打开的人能看懂每个页面是什么。

为什么要有：`alembic upgrade head` 之后库里只有四个默认账号
（admin / sunhuaxiu / zhaoyuchun / xiaoquer），所有列表都是空的 ——
第一次用的人不知道「空间 / 项目 / 需求 / 看板 / 表格 / 缺陷」这些页面
是干什么的、互相怎么串起来。

这里在**空库**首次启动（`python -m pmtool`，也就是 docker compose 后端的
启动命令）时，走正式服务写入一套可读的示例数据；库里已有任何业务数据
（空间 / 项目 / 需求 / 工单 / 缺陷）就跳过，不覆盖真实数据。

写入的内容（全部走服务，审计、事件与状态机口径和真人操作一致）：
- 空间「示例空间」：四个默认账号都是成员
- 项目「官网改版（示例）」：负责人 sunhuaxiu（产品）、看板状态「正常进度」、
  指派 xiaoquer（研发）主责；看板与表格由 项目 1:1 自动配好
- 需求 6 条（各带 1 篇需求文档，1:1）：「首页改版」「登录与注册」+ 4 条带卡片的
- 缺陷 3 条：待处理 / 处理中 / 已关闭 各一
- 看板卡片 4 张（需求自带的那张）：「待处理 / 处理中 / 待确认 / 已关闭」各一
- 里程碑 2 个：「需求评审」已完成、「首次上线」未开始

入口：
- `python -m pmtool` 启动时自动调用 `seed_sample_data()`（`PMTOOL_SEED_SAMPLE=0` 可关）
- `scripts/seed_sample_data.py`（手动 / 隔离回归的种子脚本）
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from pmtool.models import Defect, FollowUp, Project, Requirement, Space, User
from pmtool.services import commands as cmd_svc
from pmtool.services import defects as defects_svc
from pmtool.services import follow_up_create as fu_create_svc
from pmtool.services import follow_up_start as fu_start_svc
from pmtool.services import ledger as ledger_svc
from pmtool.services import progress as progress_svc
from pmtool.services import requirements as req_svc
from pmtool.services import spaces as space_svc

# 迁移 e7f8a9b0c1d2 首次部署建好的四个默认账号（密码都是 admin）
DEFAULT_USERNAMES = ("admin", "sunhuaxiu", "zhaoyuchun", "xiaoquer")

SAMPLE_SPACE_NAME = "示例空间"
SAMPLE_PROJECT_NAME = "官网改版（示例）"


def _has_any_business_data(session: Session) -> bool:
    """库里有没有业务数据。只看这五张表：它们是「业务内容」的最小集合。"""
    for model in (Space, Project, Requirement, FollowUp, Defect):
        if session.query(model).first() is not None:
            return True
    return False


def _card(session: Session, req: dict) -> fu_create_svc.CreateFollowUpResult:
    """需求自带的那张卡片（需求 : 卡片 = 1 : 1）。

    建需求时卡片就自动生成了，这里只是把它取出来给后续推进用。
    """
    card_id = req.get("card_id")
    if not card_id:
        raise RuntimeError(f"需求「{req.get('title')}」没有自动带上卡片")
    card = session.get(FollowUp, card_id)
    if card is None:
        raise RuntimeError(f"需求「{req.get('title')}」的卡片找不到")
    return fu_create_svc.CreateFollowUpResult(
        follow_up_id=card.id, code=card.code, status=card.status
    )


def seed_sample_data(session: Session) -> dict | None:
    """空库时写入一套示例数据；已有业务数据或缺默认账号时返回 None（什么都不写）。"""
    if _has_any_business_data(session):
        return None

    users = {
        u.username: u
        for u in session.query(User).filter(User.username.in_(DEFAULT_USERNAMES))
    }
    if len(users) != len(DEFAULT_USERNAMES):
        return None
    admin, product, qa, dev = (
        users["admin"],
        users["sunhuaxiu"],
        users["zhaoyuchun"],
        users["xiaoquer"],
    )

    today = date.today()

    # 1) 空间：四个默认账号都是成员（创建者 admin 由 create_space 自动加入）
    space = space_svc.create_space(session, admin, SAMPLE_SPACE_NAME)
    space_id = space["id"]
    for member in (product, qa, dev):
        space_svc.add_member(session, admin, space_id, member.id)

    # 2) 项目：建在示例空间里；看板与表格由 项目 1:1 钩子自动配好
    #
    # 建项目与指派研发都只有管理员能做（B1 决策：去掉 pm 角色后归管理员），
    # 所以这里由 admin 出手，负责人仍然是 sunhuaxiu（产品）。
    project = ledger_svc.create_project(
        session,
        admin,
        SAMPLE_PROJECT_NAME,
        description=(
            "示例项目：把公司官网重新设计一版。"
            "用它熟悉空间 → 需求（带需求文档）→ 看板卡片 / 缺陷 的关系，"
            "可以直接修改或删除。"
        ),
        pm_id=product.id,
        start_date=today - timedelta(days=7),
        end_date=today + timedelta(days=21),
        space_id=space_id,
    )
    pid = project.id
    space_svc.set_board_status(session, admin, pid, "正常进度")
    ledger_svc.assign_dev(session, admin, pid, dev.id, role="主责")

    # 3) 里程碑：一个已完成、一个未开始
    ms_done = ledger_svc.add_milestone(
        session, admin, pid, "需求评审", planned_at=today - timedelta(days=5)
    )
    progress_svc.transition_milestone(session, admin, ms_done.id, "进行中")
    progress_svc.transition_milestone(session, admin, ms_done.id, "已完成")
    ledger_svc.add_milestone(
        session, admin, pid, "首次上线", planned_at=today + timedelta(days=14)
    )

    # 4) 需求：每条需求自带它唯一的需求文档（1:1）+ 它自己那张卡片
    #
    # 卡片就是需求的另一种展示（需求 : 卡片 = 1 : 1），所以下面每建一条需求，
    # 它那张卡片就自动有了；卡片的状态（待处理 / 处理中 / 待确认 / 已关闭）
    # 由这条需求自己那张卡推进。
    req_home = req_svc.create_requirement(
        session,
        product,
        project_id=pid,
        title="首页改版",
        doc_url="https://example.com/docs/homepage",
        doc_version="v1.0",
        assignee_id=dev.id,
        severity="P2",
    )
    req_login = req_svc.create_requirement(
        session,
        product,
        project_id=pid,
        title="登录与注册",
        doc_url="https://example.com/docs/login",
        doc_version="v1.0",
        assignee_id=dev.id,
        severity="P2",
    )
    req_pending = req_svc.create_requirement(
        session,
        product,
        project_id=pid,
        title="首页大图加载很慢",
        detail="首屏大图 3MB，要 5 秒才出来",
        assignee_id=dev.id,
        severity="P2",
        source="线上",
    )
    req_doing = req_svc.create_requirement(
        session,
        product,
        project_id=pid,
        title="导航栏在 1366 宽度下折行",
        detail="笔记本常见宽度下菜单掉到第二行",
        assignee_id=dev.id,
        severity="P2",
    )
    req_checking = req_svc.create_requirement(
        session,
        product,
        project_id=pid,
        title="联系表单在 Safari 下点不动",
        detail="Safari 浏览器里提交按钮没有响应",
        assignee_id=dev.id,
        severity="P1",
        source="客户",
    )
    req_closed = req_svc.create_requirement(
        session,
        product,
        project_id=pid,
        title="页脚版权年份写错了",
        detail="页脚还是去年的年份",
        assignee_id=dev.id,
        severity="P3",
    )

    # 5) 缺陷：待处理 / 处理中 / 已关闭 各一
    d_open = defects_svc.create_defect(
        session,
        qa,
        requirement_id=req_home["id"],
        title="手机端首页轮播图被裁切",
        detail="宽度 390 时右侧按钮被挤掉一半",
        severity="P2",
        assignee_id=dev.id,
    )
    d_doing = defects_svc.create_defect(
        session,
        qa,
        requirement_id=req_login["id"],
        title="验证码 60 秒后无法重新获取",
        detail="点击「重新获取」没有反应",
        severity="P2",
        assignee_id=dev.id,
    )
    defects_svc.update_defect(session, qa, d_doing["id"], {"status": "处理中"})
    d_closed = defects_svc.create_defect(
        session,
        qa,
        requirement_id=req_login["id"],
        title="注册成功提示有错别字",
        detail="「注册成功」写成了「注册成攻」",
        severity="P3",
        assignee_id=dev.id,
    )
    defects_svc.update_defect(session, qa, d_closed["id"], {"status": "已关闭"})

    # 6) 看板卡片：需求自带的那张卡片推进到四种状态各一
    f_pending = _card(session, req_pending)
    f_doing = _card(session, req_doing)
    fu_start_svc.start_follow_up(session, dev, f_doing.follow_up_id)

    f_checking = _card(session, req_checking)
    fu_start_svc.start_follow_up(session, dev, f_checking.follow_up_id)
    cmd_svc.resolve_follow_up(session, dev, f_checking.follow_up_id)

    f_closed = _card(session, req_closed)
    fu_start_svc.start_follow_up(session, dev, f_closed.follow_up_id)
    cmd_svc.resolve_follow_up(session, dev, f_closed.follow_up_id)
    cmd_svc.verify_follow_up(session, qa, f_closed.follow_up_id, passed=True)

    session.flush()
    return {
        "space": space["name"],
        "space_id": space_id,
        "project": SAMPLE_PROJECT_NAME,
        "project_id": pid,
        "requirements": ["首页改版", "登录与注册"],
        "defects": ["手机端首页轮播图被裁切", "验证码 60 秒后无法重新获取", "注册成功提示有错别字"],
        "follow_ups": [
            f_pending.code,
            f_doing.code,
            f_checking.code,
            f_closed.code,
        ],
        "milestones": ["需求评审", "首次上线"],
    }


def seed_sample_data_if_empty(session: Session) -> dict | None:
    """语义同 seed_sample_data（保留旧入口名，便于调用方按「首次」语义阅读）。"""
    return seed_sample_data(session)


__all__ = [
    "DEFAULT_USERNAMES",
    "SAMPLE_SPACE_NAME",
    "SAMPLE_PROJECT_NAME",
    "seed_sample_data",
    "seed_sample_data_if_empty",
]

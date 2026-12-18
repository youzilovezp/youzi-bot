"""列表接口的公共小工具：批量 id → 名字。

为什么单独一个模块：项目详情、验收、快速跟进几个列表都要显示
「负责人名字」「项目名字」，但列表接口只给 id。让前端再查一次 users/projects
是 N+1 请求，后端一次性查出来更好。

放在 services 而不是 api 层：api/routes_corrections.py 与 api/routes.py
都要用，而后者又被前者 import（取 get_current_user），放 api 层会循环导入。
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from pmtool.models import Project, User


def user_name_map(session: Session, ids: list[str]) -> dict[str, str]:
    """一批 user id → 名字。"""
    uniq = {i for i in ids if i}
    if not uniq:
        return {}
    rows = session.query(User).filter(User.id.in_(uniq)).all()
    return {u.id: u.name for u in rows}


def project_name_map(session: Session, ids: list[str]) -> dict[str, str]:
    """一批 project id → 名字。"""
    uniq = {i for i in ids if i}
    if not uniq:
        return {}
    rows = session.query(Project).filter(Project.id.in_(uniq)).all()
    return {p.id: p.name for p in rows}


__all__ = ["user_name_map", "project_name_map"]

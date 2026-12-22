"""看板服务：项目与看板一对一（一个项目一块看板）。

表 boards 只把一对一变成数据库约束（project_id 唯一），字段留在项目上。
新建项目由 models.py 的 before_flush 钩子自动配一块看板；
读接口遇到老数据缺看板时顺手补一块（幂等，不抛错）。
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from pmtool.models import Board, Project


def board_for_project(session: Session, project: Project) -> Board:
    """取项目的看板；缺了就补一块（老数据/直接写库的兜底）。"""
    board = (
        session.query(Board).filter(Board.project_id == project.id).one_or_none()
    )
    if board is None:
        board = Board(project_id=project.id)
        session.add(board)
        session.flush()
    return board


def board_payload(session: Session, project: Project) -> dict:
    board = board_for_project(session, project)
    return {
        "id": board.id,
        "project_id": project.id,
        "name": project.name,
        "space_id": project.space_id,
        "created_at": board.created_at.isoformat() if board.created_at else None,
    }


__all__ = ["board_for_project", "board_payload"]

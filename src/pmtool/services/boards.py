"""看板与表格：项目 1:1 看板、项目 1:1 表格、看板 1:1 表格。

数据库约束保证三对一对一：
- boards.project_id UNIQUE → 一个项目只有一块看板；
- boards.table_id   UNIQUE → 一块看板只有一张表格（FK → board_tables.id）；
- 两个唯一约束合起来：不同项目不可能共用同一个 table_id（同一 table_id 在
  boards 里最多一行），所以 项目 1:1 表格 也严格成立。

新建项目由 models.py 的 before_flush 钩子自动配好「一块看板 + 一张配对表格」；
读接口遇到老数据缺看板或缺表格时顺手补齐（幂等）。

表格内容 = 这块看板上的同一批工单（同一 project_id），行与卡片按 id 一一对应；
表格只额外持久化自己的视图配置（分组 / 排序 / 紧凑模式 / 列显隐）。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from pmtool.models import Board, BoardTable, Project

VALID_GROUP_BY = ("status", "none")
VALID_SORT_BY = ("default", "severity", "created_desc", "created_asc", "title")


class BoardError(Exception):
    """看板/表格操作错误（API 层转 400）。"""


def table_for_board(session: Session, board: Board) -> BoardTable:
    """取这块看板唯一配对的表格；缺了就补一张（老数据兜底）。"""
    table = session.get(BoardTable, board.table_id) if board.table_id else None
    if table is None:
        table = BoardTable()
        session.add(table)
        session.flush()
        board.table_id = table.id
        session.flush()
    return table


def board_for_project(session: Session, project: Project) -> Board:
    """取项目唯一的那块看板（同时保证它已配好唯一的那张表格）。"""
    board = (
        session.query(Board).filter(Board.project_id == project.id).one_or_none()
    )
    if board is None:
        board = Board(project_id=project.id, table=BoardTable())
        session.add(board)
        session.flush()
    else:
        table_for_board(session, board)
    return board


def board_payload(session: Session, project: Project) -> dict:
    board = board_for_project(session, project)
    table = table_for_board(session, board)
    return {
        "id": board.id,
        "project_id": project.id,
        "table_id": table.id,
        "name": project.name,
        "space_id": project.space_id,
        "created_at": board.created_at.isoformat() if board.created_at else None,
    }


def table_payload(session: Session, project: Project) -> dict:
    board = board_for_project(session, project)
    table = table_for_board(session, board)
    fields = None
    if table.fields:
        try:
            fields = json.loads(table.fields)
        except ValueError:
            fields = None
    return {
        "id": table.id,
        "board_id": board.id,
        "project_id": project.id,
        "name": f"{project.name} - 表格",
        "group_by": table.group_by,
        "sort_by": table.sort_by,
        "compact": bool(table.compact),
        "fields": fields,
        "updated_at": table.updated_at.isoformat() if table.updated_at else None,
    }


def update_table_config(
    session: Session, project: Project, changes: dict
) -> dict:
    """更新项目唯一那张表格的配置（只改配置，不动工单数据）。"""
    board = board_for_project(session, project)
    table = table_for_board(session, board)
    if "group_by" in changes and changes["group_by"] is not None:
        if changes["group_by"] not in VALID_GROUP_BY:
            raise BoardError(
                f"分组方式只能是 {' / '.join(VALID_GROUP_BY)}，收到的是 {changes['group_by']}"
            )
        table.group_by = changes["group_by"]
    if "sort_by" in changes and changes["sort_by"] is not None:
        if changes["sort_by"] not in VALID_SORT_BY:
            raise BoardError(
                f"排序方式不支持: {changes['sort_by']}"
            )
        table.sort_by = changes["sort_by"]
    if "compact" in changes and changes["compact"] is not None:
        table.compact = bool(changes["compact"])
    if "fields" in changes and changes["fields"] is not None:
        table.fields = json.dumps(changes["fields"], ensure_ascii=False)
    table.updated_at = datetime.now(timezone.utc)
    session.flush()
    return table_payload(session, project)


__all__ = [
    "BoardError",
    "board_for_project",
    "board_payload",
    "table_for_board",
    "table_payload",
    "update_table_config",
]

"""看板移动可逆：撤销上一次状态变更的 HTTP 端点。

单独放一个文件是因为 routes.py 已经接近 500 行上限。

端点：
  POST /api/commands/undo-follow-up/{follow_up_id}
    body: {"reason": "拖错了，不是这个状态"}
    把工单退回上一个状态。理由必填；执行者本人或 lead 可撤。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session
from pmtool.models import User
from pmtool.services import commands as cmd
from pmtool.services import commands_undo as undo_svc
from pmtool.services import permissions as perm
from pmtool.services.commands_base import CommandError, NotFound

router = APIRouter(prefix="/api", tags=["undo"])

SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


class UndoFollowUpIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.post("/commands/undo-follow-up/{follow_up_id}")
def api_undo_follow_up(
    follow_up_id: str,
    body: UndoFollowUpIn,
    session: SessionDep,
    user: UserDep,
):
    """撤销上一次状态变更（看板拖错了要能退回去）。"""
    try:
        res = undo_svc.undo_follow_up(
            session, user, follow_up_id, reason=body.reason
        )
    except NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except CommandError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "follow_up_id": res.follow_up_id,
        "status": res.status,
        "previous_status": res.previous_status,
        "undone_actor_name": res.undone_actor_name,
        "reason": res.reason,
    }

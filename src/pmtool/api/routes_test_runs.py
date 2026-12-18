"""测试执行记录（test_run）的 HTTP 端点：登记一次测试、查每轮执行记录。

对应 docs/01-solution-v2.md 2.5「测试执行记录」与 3.4「测试了几次」双口径。

接口：
    POST /api/test-runs                        登记一次测试执行
    GET  /api/rounds/{round_id}/runs           某轮的全部执行记录
    GET  /api/projects/{project_id}/test-counts 项目级双口径统计
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session
from pmtool.models import User
from pmtool.services import permissions as perm
from pmtool.services import test_runs as tr_svc

router = APIRouter(prefix="/api", tags=["test-runs"])

SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


class RecordTestRunIn(BaseModel):
    round_id: str
    type: str = Field(pattern="^(自测|验收|自动化)$")
    result: str | None = None
    evidence_url: str | None = None
    external_ref: str | None = None


def _payload(t: tr_svc.TestRunResult) -> dict:
    return {
        "id": t.id,
        "round_id": t.round_id,
        "type": t.type,
        "runner_id": t.runner_id,
        "at": t.at.isoformat() if t.at else None,
        "result": t.result,
        "evidence_url": t.evidence_url,
        "external_ref": t.external_ref,
    }


@router.post("/test-runs", status_code=201)
def api_record_test_run(body: RecordTestRunIn, session: SessionDep, user: UserDep):
    """登记一次测试执行。"""
    try:
        res = tr_svc.record_test_run(
            session,
            user,
            round_id=body.round_id,
            run_type=body.type,
            result=body.result,
            evidence_url=body.evidence_url,
            external_ref=body.external_ref,
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except tr_svc.TestRunNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except tr_svc.TestRunError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _payload(res)


@router.get("/rounds/{round_id}/runs")
def api_round_runs(round_id: str, session: SessionDep, user: UserDep):
    """某轮验收下的全部测试执行记录。"""
    return tr_svc.list_round_runs(session, round_id)


@router.get("/projects/{project_id}/test-counts")
def api_project_test_counts(project_id: str, session: SessionDep, user: UserDep):
    """项目级「测试了几次」双口径统计。"""
    c = tr_svc.project_test_counts(session, project_id)
    return {
        "rounds_total": c.rounds_total,
        "runs_total": c.runs_total,
        "runs_by_type": c.runs_by_type,
    }

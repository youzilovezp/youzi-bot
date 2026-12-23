"""T36 项目负责人默认值 / 空间页就地维护 / 健康度口径统一（project_health_v2）。

针对用户在界面上实际看到的三类问题：
1. 管理员建项目不选负责人 → pm_id 落 NULL，项目列表 PM 列显示「—」，空间页显示「未指定」。
   契约：任何建项目的人不选负责人时都默认自己；负责人不限角色（dev/qa/pm/lead 均可）；
   负责人不是 pm 角色时，也能维护自己负责项目的里程碑与进展（按项目归属授权，不看角色名）。
2. 「暂无状态」与「研发中」两个数字看起来打架：
   契约：board_status（看板状态，人工四档）与 stage（当前阶段，轮次派生）是两个独立字段，
   空间接口与项目列表同时返回两者，改一个不会误改另一个。
3. 「高优先级问题没关」原来只算 FollowUp，不算缺陷管理里的 Defect，且列表与概览各写一份计算。
   契约：统一由 project_health 计算 = 该项目未关闭未作废的 P0/P1 FollowUp + 该项目需求下未关闭的 P0/P1 Defect；
   不关联项目的工单不计入任何项目；列表接口与概览接口数值完全一致。
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import Defect, FollowUp, Project, Requirement, RequirementDoc, Space, User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


def _u(tag: str) -> str:
    return f"{tag}_{uuid.uuid4().hex[:8]}"


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    lead = User(feishu_open_id=_u("ou_lead"), name="管理员", role="lead", username=_u("t36l"))
    pm = User(feishu_open_id=_u("ou_pm"), name="张敏", role="pm", username=_u("t36p"))
    dev = User(feishu_open_id=_u("ou_dev"), name="李四", role="dev", username=_u("t36d"))
    qa = User(feishu_open_id=_u("ou_qa"), name="王芳", role="qa", username=_u("t36q"))
    session.add_all([lead, pm, dev, qa])
    session.flush()
    sp = Space(name=_u("空间"), created_by=lead.id)
    session.add(sp)
    session.commit()
    attach_tokens(session, [lead, pm, dev, qa])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    w = {"lead": lead, "pm": pm, "dev": dev, "qa": qa, "space": sp, "session": session}
    try:
        yield c, w
    finally:
        uids = [w["lead"].id, w["pm"].id, w["dev"].id, w["qa"].id]
        sids = [w["space"].id]
        with engine.begin() as conn:
            pids = [
                r[0]
                for r in conn.execute(
                    text("SELECT id FROM projects WHERE pm_id = ANY(:ids)"), {"ids": uids}
                ).all()
            ]
            req_ids = [
                r[0]
                for r in conn.execute(
                    text("SELECT id FROM requirements WHERE project_id = ANY(:ids)"),
                    {"ids": pids or [""]},
                ).all()
            ]
            rids = [
                r[0]
                for r in conn.execute(
                    text("SELECT id FROM requirement_docs WHERE project_id = ANY(:ids)"),
                    {"ids": pids or [""]},
                ).all()
            ]
            if req_ids:
                conn.execute(text("DELETE FROM defects WHERE requirement_id = ANY(:ids)"), {"ids": req_ids})
            if pids:
                for t in (
                    "follow_ups",
                    "milestones",
                    "progress_entries",
                    "requirements",
                    "test_rounds",
                    "dev_assignments",
                    "blockers",
                    "boards",
                ):
                    conn.execute(text(f"DELETE FROM {t} WHERE project_id = ANY(:ids)"), {"ids": pids})
                if rids:
                    conn.execute(text("DELETE FROM requirement_doc_versions WHERE doc_id = ANY(:ids)"), {"ids": rids})
                conn.execute(text("DELETE FROM requirement_docs WHERE project_id = ANY(:ids)"), {"ids": pids})
                conn.execute(text("DELETE FROM projects WHERE id = ANY(:ids)"), {"ids": pids})
            conn.execute(
                text(
                    "DELETE FROM audit_logs WHERE actor_id = ANY(:ids) OR entity_id = ANY(:eids)"
                ),
                {"ids": uids, "eids": (pids + rids + sids) or [""]},
            )
            conn.execute(text("DELETE FROM spaces WHERE id = ANY(:ids)"), {"ids": sids})
            conn.execute(text("DELETE FROM users WHERE id = ANY(:ids)"), {"ids": uids})
        session.close()


def test_lead_create_project_without_pm_defaults_to_self(client):
    c, w = client
    r = c.post("/api/projects", headers=auth_headers(w["lead"]), json={"name": _u("无负责人项目")})
    assert r.status_code == 201, r.text
    assert r.json()["pm_id"] == w["lead"].id

    row = next(
        p for p in c.get("/api/projects", headers=auth_headers(w["lead"])).json()
        if p["id"] == r.json()["id"]
    )
    assert row["pm_name"] == "管理员"
    # 默认字段：看板状态「暂无状态」、当前阶段「研发中」，两个字段都在
    assert row["board_status"] == "暂无状态"
    assert row["stage"] == "研发中"


def test_create_project_with_non_pm_owner_can_maintain_own_project(client):
    """管理员指定研发李四当负责人 → 李四能加里程碑/改里程碑/写进展，别人不能。"""
    c, w = client
    r = c.post(
        "/api/projects",
        headers=auth_headers(w["lead"]),
        json={"name": _u("研发负责"), "pm_id": w["dev"].id, "space_id": w["space"].id},
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]

    # 里程碑：新建 + 开始 + 延期 + 恢复 + 完成
    ms = c.post(
        f"/api/projects/{pid}/milestones",
        headers=auth_headers(w["dev"]),
        json={"name": "联调完成", "planned_at": (date.today() - timedelta(days=2)).isoformat()},
    )
    assert ms.status_code == 201, ms.text
    mid = ms.json()["id"]
    for target in ("进行中", "已延期", "进行中", "已完成"):
        tr = c.post(
            f"/api/commands/milestone/{mid}",
            headers=auth_headers(w["dev"]),
            json={"target": target},
        )
        assert tr.status_code == 200, f"里程碑转到 {target} 失败：{tr.text}"

    # 进展流水：负责人（研发角色）可以写，另一个非负责人研发/PM 不能写
    pr = c.post(
        f"/api/projects/{pid}/progress",
        headers=auth_headers(w["dev"]),
        json={"body": "联调完成，准备提测"},
    )
    assert pr.status_code == 201, pr.text

    denied = c.post(
        f"/api/projects/{pid}/progress",
        headers=auth_headers(w["pm"]),
        json={"body": "越权写进展"},
    )
    assert denied.status_code == 403

    # 空间接口现在同时返回 board_status 与 stage；改看板状态不影响阶段
    b = c.post(
        f"/api/projects/{pid}/board-status",
        headers=auth_headers(w["dev"]),  # 负责人本人可以改看板状态
        json={"status": "正常进度"},
    )
    assert b.status_code == 200, b.text
    spaces = c.get("/api/spaces", headers=auth_headers(w["lead"])).json()
    sp_proj = next(
        p for sp in spaces if sp["id"] == w["space"].id for p in sp["projects"] if p["id"] == pid
    )
    assert sp_proj["board_status"] == "正常进度"
    assert sp_proj["stage"] == "研发中"  # 还没提交验收，阶段仍是研发中


def test_board_owner_null_defaults_to_actor(client):
    c, w = client
    r = c.post(
        "/api/projects",
        headers=auth_headers(w["lead"]),
        json={"name": _u("改负责人"), "pm_id": w["pm"].id},
    )
    pid = r.json()["id"]
    # 传 None → 默认当前操作人（管理员自己），不再是清空为 NULL
    b = c.post(
        f"/api/projects/{pid}/owner",
        headers=auth_headers(w["lead"]),
        json={"pm_id": None},
    )
    assert b.status_code == 200, b.text
    assert b.json()["pm_id"] == w["lead"].id


def test_open_high_severity_combines_followups_and_defects_consistently(client):
    c, w = client
    session = w["session"]
    pid = c.post(
        "/api/projects",
        headers=auth_headers(w["lead"]),
        json={"name": _u("健康度对账"), "pm_id": w["pm"].id},
    ).json()["id"]
    other_pid = c.post(
        "/api/projects",
        headers=auth_headers(w["lead"]),
        json={"name": _u("别的项目"), "pm_id": w["pm"].id},
    ).json()["id"]

    # 工单：1 条 P1 未关（+1），P2 不算、已关 P0 不算、作废 P0 不算、无项目 P0 不算
    session.add_all([
        FollowUp(code=_u("BUG")[:10], title="P1 未关", project_id=pid, severity="P1", status="待处理"),
        FollowUp(code=_u("BUG")[:10], title="P2 未关", project_id=pid, severity="P2", status="待处理"),
        FollowUp(code=_u("BUG")[:10], title="P0 已关", project_id=pid, severity="P0", status="已关闭"),
        FollowUp(code=_u("BUG")[:10], title="P0 作废", project_id=pid, severity="P0", status="待处理", superseded_by="new"),
        FollowUp(code=_u("OPS")[:10], title="没挂项目的 P0", project_id=None, severity="P0", status="待处理"),
    ])
    # 需求与缺陷：P0 待处理（+1）+ P1 处理中（+1）= 2；P2 和已关不算；别的项目的 P1 不算
    doc1 = RequirementDoc(project_id=pid, title="需求1", url="https://example.com/1")
    doc2 = RequirementDoc(project_id=pid, title="需求2", url="https://example.com/2")
    other_doc = RequirementDoc(project_id=other_pid, title="别的需求", url="https://example.com/3")
    session.add_all([doc1, doc2, other_doc])
    session.flush()
    rq1 = Requirement(project_id=pid, title="需求1", doc_id=doc1.id)
    rq2 = Requirement(project_id=pid, title="需求2", doc_id=doc2.id)
    rq3 = Requirement(project_id=other_pid, title="别的需求", doc_id=other_doc.id)
    session.add_all([rq1, rq2, rq3])
    session.flush()
    session.add_all([
        Defect(requirement_id=rq1.id, title="D1", severity="P0", status="待处理"),
        Defect(requirement_id=rq2.id, title="D2", severity="P1", status="处理中"),
        Defect(requirement_id=rq1.id, title="D3 P2", severity="P2", status="待处理"),
        Defect(requirement_id=rq1.id, title="D4 已关", severity="P1", status="已关闭"),
        Defect(requirement_id=rq3.id, title="别的项目 P0", severity="P0", status="待处理"),
    ])
    session.commit()

    # 手算：FollowUp 1（P1 未关）+ Defect 2（D1 P0、D2 P1）= 3
    projects = c.get("/api/projects", headers=auth_headers(w["pm"])).json()
    row = next(p for p in projects if p["id"] == pid)
    ov = c.get(f"/api/projects/{pid}/overview", headers=auth_headers(w["pm"])).json()
    assert row["open_high_severity"] == 3
    assert ov["health"]["open_high_severity"] == 3
    assert row["health_caliber_version"] == "project_health_v2"
    assert ov["health"]["caliber_version"] == "project_health_v2"

    # 关闭其中一条缺陷 → 列表与概览同步变成 2
    d2 = session.query(Defect).filter(Defect.title == "D2").one()
    d2.status = "已关闭"
    session.commit()
    row2 = next(
        p for p in c.get("/api/projects", headers=auth_headers(w["pm"])).json() if p["id"] == pid
    )
    ov2 = c.get(f"/api/projects/{pid}/overview", headers=auth_headers(w["pm"])).json()
    assert row2["open_high_severity"] == 2
    assert ov2["health"]["open_high_severity"] == 2


def test_migration_backfills_null_project_owner(monkeypatch):
    """在独立的临时库里验证 a7b8c9d0e1f2 迁移回填存量 NULL 负责人（不碰共享测试库）。

    注意 alembic/env.py 的 _url() 只读 get_database_url()（环境变量 DATABASE_URL），
    不读 cfg 的 sqlalchemy.url；因此这里必须用 monkeypatch 显式改 DATABASE_URL，
    跑完自动还原，绝不能让它回落到默认库。
    """
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from conftest import default_test_dsn

    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    db_name = f"pmtool_mig_test_{uuid.uuid4().hex[:8]}"
    admin_url = make_url(default_test_dsn()).set(database="postgres")
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    dsn = make_url(default_test_dsn()).set(database=db_name).render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setenv("PMTOOL_DB_URL", dsn)
    monkeypatch.setenv("PMTOOL_DB_NAME", db_name)
    cfg = Config(os.path.join(root, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(root, "alembic"))

    eng = create_engine(dsn)
    try:
        command.upgrade(cfg, "f2b3c4d5e6f7")
        with eng.begin() as conn:
            uid = str(uuid.uuid4())
            conn.execute(
                text("INSERT INTO users (id, name, role, active) VALUES (:id, '创建者A', 'lead', true)"),
                {"id": uid},
            )
            conn.execute(
                text("INSERT INTO spaces (id, name, created_by) VALUES (:id, '迁移测试空间', :uid)"),
                {"id": "sp-mig-1", "uid": uid},
            )
            p1, p2 = str(uuid.uuid4()), str(uuid.uuid4())
            conn.execute(
                text("INSERT INTO projects (id, name, pm_id, space_id, board_status) VALUES (:id, '老项目', NULL, 'sp-mig-1', '暂无状态')"),
                {"id": p1},
            )
            conn.execute(
                text("INSERT INTO projects (id, name, pm_id, board_status) VALUES (:id, '无空间老项目', NULL, '暂无状态')"),
                {"id": p2},
            )
            # p1 有建项目审计，应回填审计里的创建者；p2 无审计，应回填管理员
            conn.execute(
                text("INSERT INTO audit_logs (entity, entity_id, field, old_value, new_value, actor_id) VALUES ('project', :pid, 'name', NULL, '老项目', :uid)"),
                {"pid": p1, "uid": uid},
            )

        command.upgrade(cfg, "a7b8c9d0e1f2")
        with eng.connect() as conn:
            owners = dict(conn.execute(text("SELECT name, pm_id FROM projects")).all())
            # 预置管理员账号 id（e7f8a9b0c1d2 迁移建入的 admin）
            admin_uid = conn.execute(
                text("SELECT id FROM users WHERE username = 'admin' ORDER BY created_at ASC LIMIT 1")
            ).scalar()
            assert owners["老项目"] == uid
            assert owners["无空间老项目"] == admin_uid
            assert conn.execute(text("SELECT count(*) FROM projects WHERE pm_id IS NULL")).scalar() == 0
    finally:
        eng.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
        admin.dispose()

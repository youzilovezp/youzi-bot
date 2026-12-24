"""T31 多角色主流程闭环 + 管理员身份与权限边界回归。

为什么要有这一条：单页/单接口各有测试，但没有一条把
「PM 建项目 → 指派研发 → 研发交验收 → 验收打回提问题 → 生成工单 → 研发修 →
复验不通过 → 再修 → 复验通过 → 验收轮次通过 → 度量/看板对账」整条主流程
按角色串起来跑一遍；也没有锁住「被设为管理员的非 lead（users.is_admin）」
与「流程角色」的边界。

锁住的行为（全部走真实接口与会话凭证）：
1. 主流程闭环：每个角色的合法动作成功、越权动作 403、指派通知只发给本人。
2. 管理员身份（is_admin）：
   - 被设为管理员的研发能「改记录 / 改打回时间 / 撤销别人的状态变更」
     （perm.can_correct_* 与 undo 都按 is_admin，不是只看 role='admin'）；
   - 他的流程角色不变：仍不能判通过 / 打回（can_verdict 看 role）；
   - 非管理员（pm / qa）仍不能改记录。
3. 纠错不丢字段：改责任归属后，截止日期（due_at）继承到新有效行，
   度量页的「未来 1 天内到期」数不变。
4. 停用账号只有管理员能看：非管理员带 include_inactive=true 也看不到。
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import FollowUpEvent, User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


def _u(tag: str) -> str:
    return f"{tag}_{uuid.uuid4().hex[:8]}"


@pytest.fixture()
def world(engine):
    factory = make_session_factory(engine)
    session = factory()
    lead = User(feishu_open_id=_u("ou_t31_lead"), name="李总", role="admin")
    pm = User(feishu_open_id=_u("ou_t31_pm"), name="张敏", role="product")
    dev = User(feishu_open_id=_u("ou_t31_dev"), name="李四", role="dev")
    qa = User(feishu_open_id=_u("ou_t31_qa"), name="王芳", role="qa")
    dev2 = User(feishu_open_id=_u("ou_t31_dev2"), name="王五", role="dev")
    session.add_all([lead, pm, dev, qa, dev2])
    session.commit()
    attach_tokens(session, [lead, pm, dev, qa, dev2])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {
            "lead": lead, "pm": pm, "dev": dev, "qa": qa, "dev2": dev2,
            "factory": factory,
        }
    finally:
        with engine.begin() as conn:
            for t in (
                "saved_views",
                "follow_up_events",
                "follow_ups",
                "rejections",
                "test_rounds",
                "notification_outbox",
                "audit_logs",
                "dev_assignments",
                "space_members",
                "projects",
                "spaces",
                "users",
            ):
                conn.execute(text(f"DELETE FROM {t}"))
        session.close()


def _h(w, who: str) -> dict:
    return auth_headers(w[who])


# ---------------------------------------------------------------------------
# 1. 主流程闭环（四个角色各干各的）
# ---------------------------------------------------------------------------
def test_main_loop_closed_across_roles(world):
    c, w = world

    # PM 建项目
    r = c.post("/api/projects", headers=_h(w, "lead"), json={"name": "T31 闭环项目", "pm_id": w["pm"].id})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]

    # PM 指派研发 → 研发收到「指派」通知（通知页是个人口径：只看收件人是我的）
    r = c.post(
        f"/api/projects/{pid}/assignments",
        headers=_h(w, "lead"),
        json={"dev_id": w["dev"].id, "role": "主责"},
    )
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    dev_out = c.get("/api/notification/outbox?mine=1", headers=_h(w, "dev"))
    assert dev_out.status_code == 200
    assert any(x["event_type"] == "dev.assigned" for x in dev_out.json())
    qa_out = c.get("/api/notification/outbox?mine=1", headers=_h(w, "qa")).json()
    assert all(x["event_type"] != "dev.assigned" for x in qa_out), (
        "不是收件人的人不该在「我的通知」里看到别人的指派"
    )

    # 研发提交验收：没被指派的 dev2 被拒，被指派的 dev 成功
    body = {"project_id": pid, "assignment_id": aid}
    assert c.post("/api/commands/submit-acceptance", headers=_h(w, "dev2"), json=body).status_code == 403
    r = c.post("/api/commands/submit-acceptance", headers=_h(w, "dev"), json=body)
    assert r.status_code == 201, r.text
    round_id = r.json()["round_id"]

    # 验收人打回并提 2 个问题 → 生成 2 张工单（指派给研发）→ 研发收到工单指派通知
    r = c.post(
        f"/api/commands/reject-round?round_id={round_id}",
        headers=_h(w, "qa"),
        json={
            "issues": [
                {"title": "登录后头像不显示", "severity": "P1",
                 "responsibility": "研发", "assignee_id": w["dev"].id},
                {"title": "列表分页文案写错", "severity": "P2",
                 "responsibility": "研发", "assignee_id": w["dev"].id},
            ],
            "reason_category": "功能缺陷",
            "summary": "首轮不通过",
        },
    )
    assert r.status_code == 201, r.text
    fids = r.json()["follow_up_ids"]
    assert len(fids) == 2
    fid = fids[0]

    dev_out = c.get("/api/notification/outbox?mine=1", headers=_h(w, "dev")).json()
    assert any(x["event_type"] == "follow_up.assigned" for x in dev_out)
    pm_out = c.get("/api/notification/outbox?mine=1", headers=_h(w, "pm")).json()
    assert all(x["event_type"] != "follow_up.assigned" for x in pm_out)

    # 工单流转：无关的人（PM / 没被指派的 dev2）不能开始处理
    assert c.post(f"/api/commands/start-follow-up/{fid}", headers=_h(w, "pm")).status_code == 403
    assert c.post(f"/api/commands/start-follow-up/{fid}", headers=_h(w, "dev2")).status_code == 403
    r = c.post(f"/api/commands/start-follow-up/{fid}", headers=_h(w, "dev"))
    assert r.status_code == 200 and r.json()["status"] == "处理中", r.text
    r = c.post(f"/api/commands/resolve-follow-up/{fid}", headers=_h(w, "dev"), json={})
    assert r.status_code == 200 and r.json()["status"] == "待确认", r.text

    # 判复验只有验收人能做的动作；研发不行
    r = c.post(
        f"/api/commands/verify-follow-up/{fid}",
        headers=_h(w, "dev"),
        json={"passed": True},
    )
    assert r.status_code == 403, "研发不能判通过"

    # 复验不通过 → 退回处理中（reopen 记一次）；再修 → 复验通过 → 已关闭
    r = c.post(
        f"/api/commands/verify-follow-up/{fid}",
        headers=_h(w, "qa"),
        json={"passed": False, "reason": "复验没过"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "处理中" and r.json()["reopened"] is True
    r = c.post(f"/api/commands/resolve-follow-up/{fid}", headers=_h(w, "dev"), json={})
    assert r.status_code == 200, r.text
    r = c.post(
        f"/api/commands/verify-follow-up/{fid}",
        headers=_h(w, "qa"),
        json={"passed": True},
    )
    assert r.status_code == 200 and r.json()["status"] == "已关闭", r.text

    # 验收轮次收口：第二轮提交 → 验收人判通过
    r = c.post("/api/commands/submit-acceptance", headers=_h(w, "dev"), json=body)
    assert r.status_code == 201, r.text
    round2 = r.json()["round_id"]
    r = c.post(f"/api/commands/pass-round/{round2}", headers=_h(w, "qa"))
    assert r.status_code == 200 and r.json()["result"] == "通过", r.text

    # 度量 / 看板读的是同一批数据。
    #
    # 2026-12-24 起度量按需求计数（卡片就是需求，1:1）：
    # 验收打回生成的那两张卡没有需求（打回针对的是一轮验收，不是某条需求），
    # 它们继续流转但不计入需求统计 —— 所以这里另建一条需求来验证统计口径。
    r = c.post(
        f"/api/projects/{pid}/requirements",
        headers=_h(w, "pm"),
        json={"title": "T31 需求：头像不显示", "assignee_id": w["dev"].id},
    )
    assert r.status_code == 201, r.text
    req_id = r.json()["id"]
    req_card = r.json()["card_id"]
    assert req_card, "建需求必须自动带上它那张卡片"

    st = c.get(f"/api/metrics/tasks?days=7&project_id={pid}", headers=_h(w, "dev"))
    assert st.status_code == 200
    stats = st.json()
    assert stats["total"] == 1, stats
    assert stats["closed"] == 0, stats
    rows = c.get(f"/api/follow-ups?project_id={pid}", headers=_h(w, "dev")).json()
    row = next(x for x in rows if x["id"] == fid)
    assert row["status"] == "已关闭" and row["reopen_count"] == 1, row
    # 打回生成的两张卡没需求，不进需求统计（但仍在看板上）
    assert all(x["requirement_id"] is None for x in rows if x["id"] in fids), rows


# ---------------------------------------------------------------------------
# 2. 被设为管理员的非 lead（users.is_admin）：扩权但不改流程角色
# ---------------------------------------------------------------------------
def test_flagged_admin_gets_admin_powers_without_changing_role(world):
    c, w = world
    r = c.post(
        f"/api/admin/users/{w['dev'].id}/admin",
        headers=_h(w, "lead"),
        json={"is_admin": True},
    )
    assert r.status_code == 200 and r.json()["role"] == "dev", r.text
    me = c.get("/api/auth/me", headers=_h(w, "dev")).json()
    assert me["is_admin"] is True and me["role"] == "dev"

    pid = c.post("/api/projects", headers=_h(w, "lead"), json={"name": "T31 管理员项目", "pm_id": w["pm"].id}).json()["id"]
    aid = c.post(
        f"/api/projects/{pid}/assignments",
        headers=_h(w, "lead"),
        json={"dev_id": w["dev"].id, "role": "主责"},
    ).json()["id"]
    rid = c.post(
        "/api/commands/submit-acceptance",
        headers=_h(w, "dev"),
        json={"project_id": pid, "assignment_id": aid},
    ).json()["round_id"]
    rej = c.post(
        f"/api/commands/reject-round?round_id={rid}",
        headers=_h(w, "qa"),
        json={
            "issues": [
                {"title": "管理员权限验证工单", "severity": "P2",
                 "responsibility": "研发", "assignee_id": w["dev"].id}
            ],
            "reason_category": "功能缺陷",
            "summary": "打回",
        },
    ).json()
    fid, rej_id = rej["follow_up_ids"][0], rej["rejection_id"]

    # 流程角色不变：被设为管理员的研发仍不能判通过 / 打回
    assert c.post(
        f"/api/commands/verify-follow-up/{fid}",
        headers=_h(w, "dev"),
        json={"passed": True},
    ).status_code == 403

    # 管理员权限：改记录（前端「改这条记录」按 is_admin 显隐，后端不能再 403）
    r = c.post(
        f"/api/commands/correct-follow-up/{fid}",
        headers=_h(w, "dev"),
        json={"corrected_fields": {"severity": "P1"}, "reason": "严重度填错了"},
    )
    assert r.status_code == 200, r.text
    new_id = r.json()["follow_up_id"]
    assert new_id != fid

    # 管理员权限：改打回时间
    r = c.post(
        f"/api/commands/correct-rejection-time/{rej_id}",
        headers=_h(w, "dev"),
        json={"rejected_at": "2026-12-20T10:00:00+00:00", "reason": "打回时间填错了"},
    )
    assert r.status_code == 200, r.text

    # 管理员权限：撤销别人的状态变更（can_undo 对 is_admin 为真）
    fu2 = c.post(
        "/api/commands/create-follow-up",
        headers=_h(w, "pm"),
        json={"title": "待撤销工单", "project_id": pid, "source": "日常", "severity": "P2"},
    ).json()["follow_up_id"]
    assert c.post(f"/api/commands/start-follow-up/{fu2}", headers=_h(w, "qa")).status_code == 200
    rows = c.get(f"/api/follow-ups?project_id={pid}", headers=_h(w, "dev")).json()
    row = next(x for x in rows if x["id"] == fu2)
    assert row["can_undo"] is True
    r = c.post(
        f"/api/commands/undo-follow-up/{fu2}",
        headers=_h(w, "dev"),
        json={"reason": "别人移动过，管理员撤销"},
    )
    assert r.status_code == 200 and r.json()["status"] == "待处理", r.text

    # 非管理员（pm / qa）依旧不能改记录
    for who in ("pm", "qa"):
        r = c.post(
            f"/api/commands/correct-follow-up/{new_id}",
            headers=_h(w, who),
            json={"corrected_fields": {"severity": "P3"}, "reason": "试试"},
        )
        assert r.status_code == 403, f"{who} 应该被拒"


# ---------------------------------------------------------------------------
# 3. 纠错不丢字段：due_at 跟着新有效行继承
# ---------------------------------------------------------------------------
def test_correction_preserves_due_at_and_due_stats(world):
    c, w = world
    pid = c.post("/api/projects", headers=_h(w, "lead"), json={"name": "T31 到期保留项目", "pm_id": w["pm"].id}).json()["id"]
    fu = c.post(
        "/api/commands/create-follow-up",
        headers=_h(w, "pm"),
        json={"title": "带截止日期的工单", "project_id": pid, "source": "日常",
              "severity": "P2", "assignee_id": w["dev"].id},
    ).json()["follow_up_id"]
    due = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
    r = c.post(f"/api/commands/set-follow-up-due/{fu}", headers=_h(w, "pm"), json={"due_at": due})
    assert r.status_code == 200, r.text

    before = c.get(f"/api/metrics/tasks?days=7&project_id={pid}", headers=_h(w, "dev")).json()
    assert before["due_soon"] == 1, before

    r = c.post(
        f"/api/commands/correct-follow-up/{fu}",
        headers=_h(w, "lead"),
        json={"corrected_fields": {"responsibility": "需求"}, "reason": "责任归属填错了"},
    )
    assert r.status_code == 200, r.text
    new_id = r.json()["follow_up_id"]

    rows = c.get(f"/api/follow-ups?project_id={pid}", headers=_h(w, "lead")).json()
    live = [x for x in rows if x["id"] == new_id]
    assert len(live) == 1 and live[0]["due_at"], "纠错后的新行必须继承截止日期"
    assert all(x["id"] != fu for x in rows), "已作废的旧行不该出现在列表里"

    after = c.get(f"/api/metrics/tasks?days=7&project_id={pid}", headers=_h(w, "dev")).json()
    assert after["total"] == before["total"]
    assert after["due_soon"] == 1 and after["overdue"] == before["overdue"], (
        f"改一次责任归属不能把到期统计改掉（before={before} after={after}）"
    )


# ---------------------------------------------------------------------------
# 4. 停用账号只有管理员能看（include_inactive 不是自助开关）
# ---------------------------------------------------------------------------
def test_inactive_users_only_visible_to_admin(world):
    c, w = world
    r = c.post(f"/api/admin/users/{w['dev2'].id}/deactivate", headers=_h(w, "lead"))
    assert r.status_code == 200, r.text

    rows = c.get("/api/admin/users?include_inactive=true", headers=_h(w, "lead")).json()
    assert w["dev2"].id in {u["id"] for u in rows}

    # 非管理员带 include_inactive=true 也看不到停用账号
    rows = c.get("/api/admin/users?include_inactive=true", headers=_h(w, "pm")).json()
    assert w["dev2"].id not in {u["id"] for u in rows}

    # 被设为管理员的非 lead 用同一道判据（管理员两种来源等价）
    c.post(
        f"/api/admin/users/{w['dev'].id}/admin",
        headers=_h(w, "lead"),
        json={"is_admin": True},
    )
    rows = c.get("/api/admin/users?include_inactive=true", headers=_h(w, "dev")).json()
    assert w["dev2"].id in {u["id"] for u in rows}


# ---------------------------------------------------------------------------
# 5. 修改记录的事件 payload 是合法 JSON；旧 Python repr 也能展开
# ---------------------------------------------------------------------------
def test_correction_event_payload_valid_json_and_legacy_normalized(world):
    c, w = world
    pid = c.post(
        "/api/projects", headers=_h(w, "lead"), json={"name": "T31 事件 payload 项目", "pm_id": w["pm"].id}
    ).json()["id"]
    fid = c.post(
        "/api/commands/create-follow-up",
        headers=_h(w, "pm"),
        json={"title": "payload 验证工单", "project_id": pid,
              "source": "日常", "severity": "P2"},
    ).json()["follow_up_id"]
    r = c.post(
        f"/api/commands/correct-follow-up/{fid}",
        headers=_h(w, "lead"),
        json={"corrected_fields": {"severity": "P1"}, "reason": "严重度填错了"},
    )
    assert r.status_code == 200, r.text
    new_id = r.json()["follow_up_id"]

    events = c.get(f"/api/follow-ups/{new_id}/events", headers=_h(w, "lead")).json()
    corr = [e for e in events if e["type"] == "纠错"]
    assert corr, events
    payload = json.loads(corr[-1]["payload"])
    assert payload["reason"] == "严重度填错了"
    assert payload["corrected_fields"]["severity"] == "P1"

    # 旧数据：早期 _to_text 把 dict 用 str() 存成了 Python repr（单引号）。
    # 接口要把这种字面量归一化成合法 JSON，前端才能展开修改明细。
    session = w["factory"]()
    try:
        session.add(
            FollowUpEvent(
                follow_up_id=new_id,
                type="纠错",
                actor_id=w["lead"].id,
                payload="{'reason': '旧数据', 'corrected_fields': {'severity': 'P2'}}",
            )
        )
        session.commit()
        events = c.get(f"/api/follow-ups/{new_id}/events", headers=_h(w, "lead")).json()
        legacy = [
            e for e in events
            if e["type"] == "纠错" and "旧数据" in (e.get("payload") or "")
        ]
        assert legacy, events
        parsed = json.loads(legacy[-1]["payload"])
        assert parsed["reason"] == "旧数据"
        assert parsed["corrected_fields"]["severity"] == "P2"
    finally:
        session.close()

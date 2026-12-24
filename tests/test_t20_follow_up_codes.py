"""T20 工单业务短码：格式、流水、唯一性、接口返回。

覆盖契约：
- 短码形如 "BUG 001"（前缀 + 空格 + 三位序号），前缀按来源分
- 序号按前缀分别递增：BUG 与 OPS 各走各的流水
- 一次打回写 n 条，拿到的号连续且不重复
- 唯一约束生效：同号写不进去
- 接口返回 code 字段
- 序号越过 999 后仍正确递增（不能用字符串 max 比大小）
"""

from __future__ import annotations

import os
import re
import sys
import uuid

import pytest
from sqlalchemy import text

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import FollowUp, Project, User  # noqa: E402
from pmtool.services import follow_up_codes as codes_svc  # noqa: E402

CODE_RE = re.compile(r"^(BUG|TSK|OPS|REQ) (\d{3,})$")


def _uid() -> str:
    return str(uuid.uuid4())


def _mk_follow_up(db, title: str, source: str = "日常", code: str | None = None):
    fu = FollowUp(title=title, source=source)
    if code is not None:
        fu.code = code
    db.add(fu)
    return fu


# ---------------------------------------------------------------------------
# 格式与前缀映射
# ---------------------------------------------------------------------------
def test_code_format_three_digits(db):
    fu = _mk_follow_up(db, "格式测试")
    db.flush()
    assert CODE_RE.match(fu.code), f"短码格式不对：{fu.code!r}"
    assert fu.code.startswith("TSK "), f"日常工单该是 TSK 前缀：{fu.code!r}"
    assert fu.code.endswith(" 001"), f"第一条该是 001：{fu.code!r}"


def test_prefix_per_source(db):
    """前缀按来源分：验收打回 BUG / 日常 TSK / 线上 OPS / 客户 REQ。"""
    got = {}
    for source in ("验收打回", "日常", "线上", "客户"):
        fu = _mk_follow_up(db, f"前缀-{source}", source=source)
        db.flush()
        got[source] = fu.code.split()[0]
    assert got == {
        "验收打回": "BUG",
        "日常": "TSK",
        "线上": "OPS",
        "客户": "REQ",
    }, f"前缀映射不对：{got}"


def test_prefix_length_uniform(db):
    """前缀长度一致：卡片标识行的编号列宽才不因来源不同而跳动。"""
    lengths = {len(p) for p in codes_svc.SOURCE_PREFIX.values()}
    assert len(lengths) == 1, f"前缀长度不一致：{codes_svc.SOURCE_PREFIX}"


def test_unknown_source_falls_back(db):
    """未知来源（理论上进不来，source 有 CHECK 约束）也要有短码。"""
    assert codes_svc.prefix_for("不存在") == codes_svc.FALLBACK_PREFIX
    assert codes_svc.prefix_for(None) == codes_svc.FALLBACK_PREFIX


# ---------------------------------------------------------------------------
# 流水：按前缀分别递增
# ---------------------------------------------------------------------------
def test_sequence_per_prefix(db):
    """BUG 与 OPS 各走各的流水，不共用一个计数器。"""
    a = _mk_follow_up(db, "验收1", source="验收打回")
    b = _mk_follow_up(db, "线上1", source="线上")
    c = _mk_follow_up(db, "验收2", source="验收打回")
    d = _mk_follow_up(db, "线上2", source="线上")
    db.flush()
    assert a.code == "BUG 001", a.code
    assert b.code == "OPS 001", b.code
    assert c.code == "BUG 002", c.code
    assert d.code == "OPS 002", d.code


def test_batch_gets_distinct_sequential_codes(db):
    """同一次 flush 里多条要拿到不重复且连续的号。

    这是钩子选型的关键：before_insert 逐条触发会让同批都拿到 001。
    """
    fus = [_mk_follow_up(db, f"批量{i}") for i in range(5)]
    db.flush()
    codes = [fu.code for fu in fus]
    assert codes == ["TSK 001", "TSK 002", "TSK 003", "TSK 004", "TSK 005"], codes


def test_reserve_codes_returns_distinct(db):
    """reserve_codes 显式预留：一批拿到的号不重复。"""
    codes = codes_svc.reserve_codes(db, "验收打回", 4)
    assert len(set(codes)) == 4, codes
    assert codes == ["BUG 001", "BUG 002", "BUG 003", "BUG 004"], codes


def test_explicit_code_not_overwritten(db):
    """显式给了 code 的（命令路径）不被钩子改写。"""
    fu = _mk_follow_up(db, "显式", source="验收打回", code="BUG 042")
    db.flush()
    assert fu.code == "BUG 042", fu.code


# ---------------------------------------------------------------------------
# 序号越过 999
# ---------------------------------------------------------------------------
def test_sequence_beyond_999(db):
    """序号越过 999 后仍要正确递增。

    短码是零填充定长，但超过 999 后长度会变：
    "BUG 1000" 与 "BUG 999" 的字典序是 "1000" < "999"（'1' < '9'），
    所以不能用字符串 max() 取最大值——那会取到 "BUG 999"，于是重复发号。
    """
    db.execute(
        text(
            "INSERT INTO follow_ups (id, code, title, source, severity, priority, "
            "status, created_at) VALUES (:id, 'BUG 999', '临界', '验收打回', "
            "'P2', 'P2', '待处理', now())"
        ),
        {"id": _uid()},
    )
    db.flush()
    fu = _mk_follow_up(db, "过千", source="验收打回")
    db.flush()
    assert fu.code == "BUG 1000", f"应接着 999 发号：{fu.code}"


def test_sequence_beyond_999_batch(db):
    """批量预留也要越过 999 正确发号。"""
    db.execute(
        text(
            "INSERT INTO follow_ups (id, code, title, source, severity, priority, "
            "status, created_at) VALUES (:id, 'OPS 998', '临界', '线上', "
            "'P2', 'P2', '待处理', now())"
        ),
        {"id": _uid()},
    )
    db.flush()
    codes = codes_svc.reserve_codes(db, "线上", 3)
    assert codes == ["OPS 999", "OPS 1000", "OPS 1001"], codes


# ---------------------------------------------------------------------------
# 唯一性
# ---------------------------------------------------------------------------
def test_unique_constraint_rejects_duplicate(db):
    """同号写不进去——唯一约束兜底并发撞号。"""
    fu = _mk_follow_up(db, "唯一1", source="验收打回")
    db.flush()
    first = fu.code
    with pytest.raises(Exception):
        db.execute(
            text(
                "INSERT INTO follow_ups (id, code, title, source, severity, priority, "
                "status, created_at) VALUES (:id, :code, '重复', '验收打回', "
                "'P2', 'P2', '待处理', now())"
            ),
            {"id": _uid(), "code": first},
        )


# ---------------------------------------------------------------------------
# 接口
# ---------------------------------------------------------------------------
def test_api_returns_code(engine):
    """GET /api/follow-ups 返回 code 字段（前端卡片靠它显示编号）。"""
    from fastapi.testclient import TestClient

    from pmtool.api.app import create_app
    from pmtool.services import feishu_auth, passwords as pwd

    factory = make_session_factory(engine)
    session = factory()
    user = User(
        name="短码用户", username=f"code_{_uid()[:8]}",
        password_hash=pwd.hash_password("code123456"), role="admin", active=True,
    )
    session.add(user)
    session.flush()
    proj = Project(name="短码项目")
    session.add(proj)
    fu = _mk_follow_up(session, "接口工单", source="线上")
    fu.project_id = proj.id
    session.flush()
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    r = client.post(
        "/api/auth/login",
        json={"username": user.username, "password": "code123456"},
    )
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    resp = client.get("/api/follow-ups", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.text
    rows = resp.json()
    assert rows, "应有工单"
    for row in rows:
        assert CODE_RE.match(row["code"]), f"接口没给出合法短码：{row.get('code')!r}"

    session.execute(text("DELETE FROM follow_ups WHERE project_id = :p"), {"p": proj.id})
    session.execute(text("DELETE FROM projects WHERE id = :p"), {"p": proj.id})
    session.execute(text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": user.id})
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": user.id})
    session.commit()
    session.close()


def test_migration_backfilled_codes_sequential(db):
    """迁移回填的短码：同来源连续、跨来源独立。

    迁移脚本用 row_number() OVER (PARTITION BY source) 回填，
    这里验证语义一致。
    """
    rows = db.execute(
        text(
            "SELECT source, code FROM follow_ups ORDER BY source, code"
        )
    ).all()
    by_source: dict[str, list[int]] = {}
    for source, code in rows:
        prefix, num = code.split()
        by_source.setdefault(source, []).append(int(num))
    for source, nums in by_source.items():
        assert nums == list(range(1, len(nums) + 1)), f"{source} 的序号不连续：{nums}"


# ---------------------------------------------------------------------------
# 命令路径：判打回一次写 n 条问题
# ---------------------------------------------------------------------------
# 上面那些用例走的是 before_flush 钩子（绕过命令直接建单）。
# 生产上工单只有一个创建入口：判打回命令。它一次写 n 条问题，
# 短码必须连号且互不相同——这正是当初 before_insert 逐条发号会炸的地方。
@pytest.fixture()
def reject_world(db):
    """造一套能判打回的世界：PM / 研发 / 验收人 + 项目 + 接手记录。"""
    from pmtool.models import DevAssignment

    pm = User(id=_uid(), name="张敏", role="product")
    dev = User(id=_uid(), name="张三", role="dev")
    qa = User(id=_uid(), name="王芳", role="qa")
    db.add_all([pm, dev, qa])
    db.flush()
    proj = Project(id=_uid(), name="短码测试项目", pm_id=pm.id)
    db.add(proj)
    db.flush()
    asg = DevAssignment(id=_uid(), project_id=proj.id, dev_id=dev.id, role="主责")
    db.add(asg)
    db.flush()
    return {"pm": pm, "dev": dev, "qa": qa, "project": proj, "assignment": asg}


def test_reject_round_assigns_consecutive_bug_codes(db, reject_world):
    """一次打回写 3 条问题 → BUG 001/002/003，连号且不撞。

    批内撞号会撞 uq_follow_ups_code 唯一约束，整个打回命令失败。
    """
    from pmtool.services import commands as cmd

    rnd = cmd.submit_acceptance(
        db, reject_world["dev"], reject_world["project"].id, reject_world["assignment"].id
    )
    db.flush()
    res = cmd.reject_round(
        db,
        reject_world["qa"],
        rnd.round_id,
        [
            cmd.IssueInput(title="登录按钮错位"),
            cmd.IssueInput(title="需求文档缺字段"),
            cmd.IssueInput(title="偶发超时"),
        ],
    )
    db.flush()
    codes = [db.get(FollowUp, fid).code for fid in res.follow_up_ids]
    assert sorted(codes) == ["BUG 001", "BUG 002", "BUG 003"], codes
    assert len(set(codes)) == 3, f"打回一批撞号了：{codes}"


def test_reject_round_codes_continue_across_rounds(db, reject_world):
    """第二次打回接着往下发，不从 BUG 001 重来。"""
    from pmtool.services import commands as cmd

    rnd = cmd.submit_acceptance(
        db, reject_world["dev"], reject_world["project"].id, reject_world["assignment"].id
    )
    db.flush()
    first = cmd.reject_round(
        db, reject_world["qa"], rnd.round_id, [cmd.IssueInput(title="问题1")]
    )
    db.flush()
    assert db.get(FollowUp, first.follow_up_ids[0]).code == "BUG 001"

    # 第一轮已打回 → 研发提交下一轮 → 再打回
    rnd2 = cmd.submit_acceptance(
        db, reject_world["dev"], reject_world["project"].id, reject_world["assignment"].id
    )
    db.flush()
    second = cmd.reject_round(
        db, reject_world["qa"], rnd2.round_id, [cmd.IssueInput(title="问题2")]
    )
    db.flush()
    assert db.get(FollowUp, second.follow_up_ids[0]).code == "BUG 002"


def test_reject_round_codes_are_not_renumbered_by_the_hook(db, reject_world):
    """命令路径显式发的号，钩子不得改写。

    命令一次预留整批；钩子若插手会重新发号，导致同一批里出现两组号。
    """
    from pmtool.services import commands as cmd

    rnd = cmd.submit_acceptance(
        db, reject_world["dev"], reject_world["project"].id, reject_world["assignment"].id
    )
    db.flush()
    res = cmd.reject_round(
        db,
        reject_world["qa"],
        rnd.round_id,
        [cmd.IssueInput(title="问题1"), cmd.IssueInput(title="问题2")],
    )
    db.flush()
    codes = [db.get(FollowUp, fid).code for fid in res.follow_up_ids]
    assert codes == ["BUG 001", "BUG 002"], codes

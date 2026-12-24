"""数据模型：13 张核心表 + audit_log / comment / attachment。

对应 docs/01-solution-v2.md 第 3 节（v2，13 张表 + 2 张可选 + saved_views + user_sessions = 18 张）。

约束要点：
- rejection.test_round_id UNIQUE（一轮一条打回结论）
- test_round(project_id, round_no) UNIQUE
- test_run.round_id -> test_round（「测试了几次」双口径的关联）
- follow_up.responsibility 在问题级（不在轮次级）
- follow_up.origin_assignment_id 记录问题引入人
- follow_up.reopen_count 不落库（派生值，见 services/metrics.py）
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    text,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
)


def _uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# user
# ---------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    # 飞书 open_id：通知接收人映射（可选）。不再是登录凭据。
    feishu_open_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    # 账号密码登录：username 唯一，password_hash 存 PBKDF2 派生值（非明文）
    username: Mapped[str | None] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # dev/qa/product/admin
    # 管理员标记独立于角色：任何角色（研发/测试/产品）都能被设为管理员，
    # 但管理员只是「能进人员管理与空间管理」的额外权限，不改他在流程里的角色
    # （谁能提交验收、谁能判打回仍看 role）。
    is_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    team: Mapped[str | None] = mapped_column(String(64))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("role IN ('dev','qa','product','admin')", name="ck_user_role"),
    )


# ---------------------------------------------------------------------------
# space / space_member（空间：看板的分组，复刻板栗看板「我的团队」）
# ---------------------------------------------------------------------------
class Space(Base):
    """空间 = 一组看板（项目）+ 一组人。

    板栗看板里叫「团队」，这里叫「空间」（看板上的字段名是「所属空间」）。
    创建者固定记在 created_by：**看板的「负责人」由空间创建者关联**，
    这是产品口径里的权限来源，不随成员增删变动。
    """

    __tablename__ = "spaces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("name", name="uq_space_name"),)


class SpaceMember(Base):
    """空间成员。创建者是成员之一（不允许把创建者移出空间）。"""

    __tablename__ = "space_members"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    space_id: Mapped[str] = mapped_column(
        ForeignKey("spaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("space_id", "user_id", name="uq_space_member"),
        Index("ix_space_member_space", "space_id"),
    )


# ---------------------------------------------------------------------------
# project
# ---------------------------------------------------------------------------
class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # 项目阶段由 milestone + 轮次派生，禁止手工维护（01-solution-v2 3.1）
    pm_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    # 看板「所属空间」（可空：还没归到任何空间的看板）
    space_id: Mapped[str | None] = mapped_column(
        ForeignKey("spaces.id", ondelete="SET NULL")
    )
    # 看板「状态」：板栗看板的四个手工取值。它**不是**项目阶段（阶段仍由轮次派生），
    # 是看板负责人对进度的一句人工表态，不参与任何口径计算。
    board_status: Mapped[str | None] = mapped_column(
        String(16), nullable=False, server_default=text("'暂无状态'"), default="暂无状态"
    )
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    milestones: Mapped[list["Milestone"]] = relationship(back_populates="project")
    assignments: Mapped[list["DevAssignment"]] = relationship(back_populates="project")
    rounds: Mapped[list["TestRound"]] = relationship(back_populates="project")
    members: Mapped[list["ProjectMember"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    # 项目与看板一对一：每个项目有一块看板（boards.project_id 唯一）
    board: Mapped["Board | None"] = relationship(
        back_populates="project", uselist=False, cascade="all, delete-orphan"
    )


# ---------------------------------------------------------------------------
# project_member（项目级成员与角色：权限随项目走）
# ---------------------------------------------------------------------------
class ProjectMember(Base):
    """项目里的成员与他在本项目中的角色。

    为什么全局角色不够用：
        全局角色只说「你是谁」（研发/测试/产品/管理员），
        项目级角色说「**在这个项目里**你是什么身份」。
        同一个人在 A 项目是主责研发、在 B 项目是验收人 —— 只有全局角色表达不了，
        权限就只能全局一刀切，换个项目就得换个人。这在小团队里不成立。

    建项目时按各人的全局角色自动初始化，之后管理员可以在项目里单独调角色。
    (project_id, user_id) 唯一：一个人在项目里只有一个角色，不会两条记录打架。
    """

    __tablename__ = "project_members"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    project: Mapped["Project"] = relationship(back_populates="members")
    user: Mapped["User"] = relationship()

    __table_args__ = (
        CheckConstraint(
            "role IN ('dev','qa','product','admin')", name="ck_project_member_role"
        ),
        UniqueConstraint("project_id", "user_id", name="uq_project_member"),
        Index("ix_project_members_project", "project_id"),
        Index("ix_project_members_user", "user_id"),
    )


# ---------------------------------------------------------------------------
# board_table（表格：项目 1:1 表格、看板 1:1 表格，由 boards.table_id 唯一约束保证）
# ---------------------------------------------------------------------------
class BoardTable(Base):
    """表格：与看板一对一配对的表格实体。

    存表格自己的视图配置（分组 / 排序 / 紧凑模式 / 列显隐），
    与 boards.table_id（UNIQUE）配对：一块看板只有一张表格，
    一个项目也只有这一张表格（因为 boards.project_id 同时 UNIQUE）。
    表格里的行就是这张看板上的工单（按 id 一一对应）。
    """

    __tablename__ = "board_tables"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    group_by: Mapped[str] = mapped_column(
        String(16), nullable=False, default="status", server_default=text("'status'")
    )
    sort_by: Mapped[str] = mapped_column(
        String(32), nullable=False, default="default", server_default=text("'default'")
    )
    compact: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # 列显隐/顺序快照：JSON 文本 [{key, on}]，None 用前端默认列
    fields: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "group_by IN ('status', 'none')", name="ck_board_table_group_by"
        ),
    )


# ---------------------------------------------------------------------------
# board（项目 1:1 看板）
# ---------------------------------------------------------------------------
class Board(Base):
    """看板：与项目一对一、与表格一对一。

    - project_id UNIQUE → 项目 1:1 看板（一个项目只有这一块看板）
    - table_id   UNIQUE → 看板 1:1 表格（一块看板只配这一张表格）
    两个唯一约束合起来：不同项目映射到不同 table_id，因此 项目 1:1 表格 也成立。
    """

    __tablename__ = "boards"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    table_id: Mapped[str | None] = mapped_column(
        ForeignKey("board_tables.id", ondelete="CASCADE"), unique=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    project: Mapped["Project"] = relationship(back_populates="board")
    table: Mapped["BoardTable | None"] = relationship(foreign_keys=[table_id])

    __table_args__ = (UniqueConstraint("project_id", name="uq_boards_project"),)


# ---------------------------------------------------------------------------
# requirement（需求：项目 1:N 需求；需求下的任务卡片与缺陷都挂在需求上）
# ---------------------------------------------------------------------------
class Requirement(Base):
    """需求：项目里要做的一件事，与它的需求文档严格一对一（1:1）。

    - 需求是主实体：挂在项目下（空间 1:N 项目 1:N 需求），下挂任务卡片（follow_ups）与缺陷（defects）；
    - 需求文档（requirement_docs）是这条需求自带的资料字段：
      `requirements.doc_id` 有 UNIQUE 约束，一份文档只能属于一条需求，一条需求最多一份文档（也可暂未填文档）；
      删掉需求时级联删掉它专属的那份文档与版本快照（ON DELETE CASCADE），不留游离文档。
    """

    __tablename__ = "requirements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    doc_id: Mapped[str | None] = mapped_column(
        ForeignKey("requirement_docs.id", ondelete="CASCADE"), unique=True
    )
    # 进行中 / 已完成（轻量状态，不做复杂流程）
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="进行中", server_default=text("'进行中'")
    )
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # 需求被标成「已完成」的时间（需求统计的「处理时长 = completed_at − created_at」）；
    # 状态改回「进行中」会清空。只有已完成的需求才有值。
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("status IN ('进行中','已完成')", name="ck_requirement_status"),
        Index("ix_requirements_project", "project_id"),
    )


# ---------------------------------------------------------------------------
# requirement_doc
# ---------------------------------------------------------------------------
class RequirementDoc(Base):
    __tablename__ = "requirement_docs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    version: Mapped[str | None] = mapped_column(String(64))
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    # 上传的需求文档文件（贴链接的文档这四列为 NULL）。
    # 字节直接存库（上限 5MB）：不依赖宿主机的挂载目录，容器/测试库行为一致。
    file_name: Mapped[str | None] = mapped_column(String(255))
    file_content_type: Mapped[str | None] = mapped_column(String(128))
    file_size: Mapped[int | None] = mapped_column(Integer)
    file_content: Mapped[bytes | None] = mapped_column(LargeBinary)
    # 由系统在录入/变更版本时写入，不靠手填
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_requirement_docs_project", "project_id"),)


# ---------------------------------------------------------------------------
# requirement_doc_versions（需求文档版本快照：在线预览 + 版本 diff）
# ---------------------------------------------------------------------------
class RequirementDocVersion(Base):
    """需求文档的版本快照。

    正文在外部系统（飞书文档 / GitHub），本系统存「某个版本长什么样」的快照：
    标题 / 链接 / 版本号 + 可选的正文快照（纯文本）/ 变更说明。
    每次登记新版本追加一行，旧行不覆盖 —— 旧轮次仍指向旧版本快照（docs/01 1.3）。
    """

    __tablename__ = "requirement_doc_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    doc_id: Mapped[str] = mapped_column(
        ForeignKey("requirement_docs.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    # 可选：纯文本正文快照（在线预览 / 版本 diff 的输入）
    content: Mapped[str | None] = mapped_column(Text)
    # 变更说明（这版改了什么，可选）
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_requirement_doc_versions_doc", "doc_id"),
    )


# ---------------------------------------------------------------------------
# milestone / blocker / progress_entry（「现在进度是什么」的三张载体）
# ---------------------------------------------------------------------------
class Milestone(Base):
    __tablename__ = "milestones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    planned_at: Mapped[date | None] = mapped_column(Date)
    actual_at: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="未开始")

    project: Mapped["Project"] = relationship(back_populates="milestones")

    __table_args__ = (
        CheckConstraint(
            "status IN ('未开始','进行中','已完成','已延期')", name="ck_milestone_status"
        ),
        Index("ix_milestones_project", "project_id"),
    )


class Blocker(Base):
    __tablename__ = "blockers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False, default="中")
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    raised_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("level IN ('高','中','低')", name="ck_blocker_level"),
        Index("ix_blockers_project", "project_id"),
    )


class ProgressEntry(Base):
    """进展流水：只增不改。"""

    __tablename__ = "progress_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_progress_entries_project", "project_id"),)


# ---------------------------------------------------------------------------
# dev_assignment（业绩归属单元）
# ---------------------------------------------------------------------------
class DevAssignment(Base):
    __tablename__ = "dev_assignments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    dev_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="主责")
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    project: Mapped["Project"] = relationship(back_populates="assignments")

    __table_args__ = (
        CheckConstraint("role IN ('主责','协作')", name="ck_assignment_role"),
        Index("ix_dev_assignments_project", "project_id"),
        Index("ix_dev_assignments_dev", "dev_id"),
    )


# ---------------------------------------------------------------------------
# test_round（验收了几次）
# ---------------------------------------------------------------------------
class TestRound(Base):
    __tablename__ = "test_rounds"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    assignment_id: Mapped[str] = mapped_column(
        ForeignKey("dev_assignments.id"), nullable=False
    )
    round_no: Mapped[int] = mapped_column(Integer, nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    tester_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    # 待验收 -> 通过 | 打回（终态不可逆）
    result: Mapped[str] = mapped_column(String(16), nullable=False, default="待验收")
    # 验收依据的文档版本快照（需求变更打回可举证）
    doc_version: Mapped[str | None] = mapped_column(String(64))

    project: Mapped["Project"] = relationship(back_populates="rounds")

    __table_args__ = (
        UniqueConstraint("project_id", "round_no", name="uq_test_round_project_round"),
        CheckConstraint(
            "result IN ('待验收','通过','打回')", name="ck_test_round_result"
        ),
        Index("ix_test_rounds_project", "project_id"),
    )


# ---------------------------------------------------------------------------
# rejection（一轮一条打回结论）
# ---------------------------------------------------------------------------
class Rejection(Base):
    __tablename__ = "rejections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    test_round_id: Mapped[str] = mapped_column(
        ForeignKey("test_rounds.id", ondelete="CASCADE"), nullable=False
    )
    rejected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    rejected_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reason_category: Mapped[str | None] = mapped_column(String(64))
    summary: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        # 一轮一条打回结论（01-solution-v2 3.3）
        UniqueConstraint("test_round_id", name="uq_rejection_round"),
    )


# ---------------------------------------------------------------------------
# defect（缺陷管理：需求（requirement_docs）1:N 缺陷）
# ---------------------------------------------------------------------------
class Defect(Base):
    """缺陷：只保留核心字段。

    层级：空间 1:N 项目 1:N 需求（requirement_docs）1:N 缺陷。
    缺陷只记所属需求，项目与空间从需求反查，不冗余落库（改归属只改一处）。
    """

    __tablename__ = "defects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    requirement_id: Mapped[str] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(
        String(8), nullable=False, default="P2", server_default=text("'P2'")
    )
    # 待处理 -> 处理中 -> 已关闭
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="待处理", server_default=text("'待处理'")
    )
    assignee_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "severity IN ('P0','P1','P2','P3')", name="ck_defect_severity"
        ),
        CheckConstraint(
            "status IN ('待处理','处理中','已关闭')", name="ck_defect_status"
        ),
        Index("ix_defects_requirement", "requirement_id"),
        Index("ix_defects_assignee", "assignee_id"),
    )


# ---------------------------------------------------------------------------
# follow_up（快速跟进工单）
# ---------------------------------------------------------------------------
class FollowUp(Base):
    __tablename__ = "follow_ups"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    # 业务短码：前缀（来源）+ 空格 + 三位序号，如 "BUG 001"。
    # 与画布的 "ENA 14" 同形态（卡片标识行那个位置的编号）。
    # 之前前端拿 id 前 8 位凑数——不承载业务含义，看编号猜不出工单来源。
    # 序号按前缀分别递增（BUG 001 与 OPS 012 各走各的流水）。
    # 没显式给 code 时由 before_insert 钩子发号（见文件末尾）。
    code: Mapped[str] = mapped_column(String(12), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)
    # 验收打回 / 日常 / 线上 / 客户
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="日常")
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"))
    # 看板上的卡片 = 需求本身的另一种展示形式：一条需求最多一张活跃卡片
    # （一对一由 uq_follow_ups_requirement_active 部分唯一索引保证；
    # 纠错写的新行与旧行同属一条需求，所以索引只管活跃行）。
    # 删需求连带删卡片：需求与卡片是同一个东西的两个面，不留半截。
    requirement_id: Mapped[str | None] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE")
    )
    rejection_id: Mapped[str | None] = mapped_column(ForeignKey("rejections.id"))
    severity: Mapped[str] = mapped_column(String(8), nullable=False, default="P2")
    priority: Mapped[str] = mapped_column(String(8), nullable=False, default="P2")
    # 待处理 -> 处理中 -> 待确认 -> 已关闭（待确认可回处理中=复验不通过）
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="待处理")
    assignee_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    verifier_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # 业绩关键字段：责任归属在问题级，且只能经命令或 lead 纠错写入
    responsibility: Mapped[str | None] = mapped_column(String(16))
    # 问题引入人：转手后接手人不背前任的轮次
    origin_assignment_id: Mapped[str | None] = mapped_column(
        ForeignKey("dev_assignments.id")
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 截止日期（谁负责谁定）：度量页的「未来 1 天内到期 / 已逾期」直接数它。
    # 可空 —— 老工单没有截止日期，不该被硬编一个假的。
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 纠错：不覆盖原值，新记录指向被取代的记录
    superseded_by: Mapped[str | None] = mapped_column(String(36))
    # 反向指针：纠错产生的新记录指向被它取代的旧记录（追溯链用）
    supersedes_id: Mapped[str | None] = mapped_column(String(36))
    # 注意：reopen_count 不落库（派生值，见 services/metrics.py）

    __table_args__ = (
        CheckConstraint(
            "source IN ('验收打回','日常','线上','客户')", name="ck_follow_up_source"
        ),
        CheckConstraint(
            "status IN ('待处理','处理中','待确认','已关闭')",
            name="ck_follow_up_status",
        ),
        CheckConstraint(
            "severity IN ('P0','P1','P2','P3')", name="ck_follow_up_severity"
        ),
        CheckConstraint(
            "responsibility IS NULL OR responsibility IN ('研发','需求','环境','第三方')",
            name="ck_follow_up_responsibility",
        ),
        Index("ix_follow_ups_project", "project_id"),
        Index("ix_follow_ups_requirement", "requirement_id"),
        Index("ix_follow_ups_rejection", "rejection_id"),
        Index("ix_follow_ups_assignee", "assignee_id"),
        # 短码全局唯一：同一前缀下序号不得重复
        UniqueConstraint("code", name="uq_follow_ups_code"),
    )


# ---------------------------------------------------------------------------
# follow_up_event（每次复验/打回事实，只增不改）
# ---------------------------------------------------------------------------
class FollowUpEvent(Base):
    __tablename__ = "follow_up_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    follow_up_id: Mapped[str] = mapped_column(
        ForeignKey("follow_ups.id", ondelete="CASCADE"), nullable=False
    )
    # 状态转移 / 复验不通过 / 重开 / 纠错
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    payload: Mapped[str | None] = mapped_column(Text)  # JSON 文本

    __table_args__ = (
        CheckConstraint(
            "type IN ('状态转移','复验不通过','重开','纠错')", name="ck_event_type"
        ),
        Index("ix_follow_up_events_follow_up", "follow_up_id"),
    )


# ---------------------------------------------------------------------------
# test_run（测试执行记录，挂到某个验收轮次）
# ---------------------------------------------------------------------------
class TestRun(Base):
    __tablename__ = "test_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    # 必须挂到某个验收轮次（「测试了几次」双口径的关联键）
    round_id: Mapped[str] = mapped_column(
        ForeignKey("test_rounds.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(16), nullable=False, default="验收")
    runner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    result: Mapped[str | None] = mapped_column(String(32))
    evidence_url: Mapped[str | None] = mapped_column(String(500))
    # 接 Undine run id 或 GitHub issue
    external_ref: Mapped[str | None] = mapped_column(String(200))

    __table_args__ = (
        CheckConstraint(
            "type IN ('自测','验收','自动化')", name="ck_test_run_type"
        ),
        Index("ix_test_runs_round", "round_id"),
    )


# ---------------------------------------------------------------------------
# notification_outbox（通知发没发）
# ---------------------------------------------------------------------------
class NotificationOutbox(Base):
    __tablename__ = "notification_outbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    # 幂等键 = 事件类型 + 实体 id + 序号
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="待发")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    feishu_message_id: Mapped[str | None] = mapped_column(String(200))
    last_error: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_outbox_idempotency"),
        CheckConstraint(
            "status IN ('待发','已发','失败','已跳过')", name="ck_outbox_status"
        ),
        Index("ix_outbox_status", "status"),
    )


# ---------------------------------------------------------------------------
# audit_log（谁改了什么）
# ---------------------------------------------------------------------------
class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entity: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    field: Mapped[str] = mapped_column(String(64), nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[str | None] = mapped_column(String(36))
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_audit_entity", "entity", "entity_id"),
    )


# ---------------------------------------------------------------------------
# comment / attachment（工单协作）
# ---------------------------------------------------------------------------
class Comment(Base):
    __tablename__ = "comments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    follow_up_id: Mapped[str] = mapped_column(
        ForeignKey("follow_ups.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_comments_follow_up", "follow_up_id"),)


class Attachment(Base):
    __tablename__ = "attachments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    follow_up_id: Mapped[str] = mapped_column(
        ForeignKey("follow_ups.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_attachments_follow_up", "follow_up_id"),)


# ---------------------------------------------------------------------------
# 辅助表（saved_views / user_sessions）拆到 models_ext.py，这里再导出
# 必须在文件末尾导入（models_ext 依赖上面的 Base），否则循环导入
# ---------------------------------------------------------------------------
from pmtool.models_ext import SavedView, UserSession  # noqa: E402,F401

# ---------------------------------------------------------------------------
# follow_up 短码发号（before_flush 钩子）
# ---------------------------------------------------------------------------
# 生产上工单只有一个创建路径（services/commands_reject.py），那里会显式预留
# 一整批连续短码，不走这个钩子。钩子是给「绕过命令直接建单」的场景兜底
# （主要是测试）——那条路径拿不到业务流水，但也必须有唯一短码，
# 否则 code NOT NULL 会直接卡住。
#
# 为什么用 before_flush 而不是 column default：
# - column default 是 Python 端回调，拿不到 session，查不了「当前最大序号」
# - before_insert 逐条触发：同一次 flush 里的多条会拿到同一个号
#   （每条都查到「库里还没写入」，于是都取 TSK 001）
# before_flush 能拿到 session.new 整批，一次发号，正好解决这个。
#
# 延迟导入 services.follow_up_codes：那边要 import models，
# 在模块顶层 import 会成环。
#
# 并发下两个事务可能拿到同一个号 → code 上的唯一约束会让事务失败
# （不静默写重号）。撞了就重试。
@event.listens_for(Session, "before_flush")
def _assign_follow_up_codes(session, flush_context, instances) -> None:
    """给这次 flush 里所有没指定 code 的 follow_up 发号。

    按来源分组，同来源的拿连续号（跟命令路径的批量预留一致）。
    """
    pending = [
        obj
        for obj in session.new
        if isinstance(obj, FollowUp) and not getattr(obj, "code", None)
    ]
    if not pending:
        return
    from pmtool.services import follow_up_codes as codes_svc

    # 按来源分组，逐组预留
    by_source: dict[str, list[FollowUp]] = {}
    for obj in pending:
        by_source.setdefault(obj.source or "日常", []).append(obj)
    for source, objs in by_source.items():
        codes = codes_svc.reserve_codes(session, source, len(objs))
        for obj, code in zip(objs, codes, strict=True):
            obj.code = code


__all__ = [name for name in dir() if not name.startswith("_")]


# ---------------------------------------------------------------------------
# project 1:1 board：新建项目时自动配一块看板（唯一约束兜底，不会出现第二块）
# ---------------------------------------------------------------------------
@event.listens_for(Session, "before_flush")
def _ensure_project_board(session, flush_context, instances) -> None:
    for obj in list(session.new):
        if isinstance(obj, Project) and obj.board is None:
            obj.board = Board()
    # 新建看板还没配表格时，一并配上它唯一的那张表格（看板 1:1 表格）
    for obj in list(session.new):
        if isinstance(obj, Board) and obj.table is None and not obj.table_id:
            obj.table = BoardTable()

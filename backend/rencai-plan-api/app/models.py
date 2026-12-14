"""14 张核心表，对应落地方案第三节。

核心是 `plan`（方案版本）和 `plan_course`（教学进程行），其余都围绕它们。
枚举一律以字符串入库（`values_callable`），方便直接读库和对账。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .enums import Category, IssueLevel, IssueTab, MaterialKind, Nature, PlanStatus, Role


def _enum(py_enum: type) -> Enum:
    """以枚举的「值」入库，而不是成员名。"""
    return Enum(py_enum, values_callable=lambda e: [m.value for m in e], native_enum=False)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


# --------------------------------------------------------------------------
# 1–3. 组织结构：学院 / 专业群 / 专业
# --------------------------------------------------------------------------


class College(Base):
    """学院。"""

    __tablename__ = "college"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, default="")

    groups: Mapped[list["MajorGroup"]] = relationship(back_populates="college")


class MajorGroup(Base):
    """专业群，挂在学院下面。"""

    __tablename__ = "major_group"

    id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("college.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False, default="")

    college: Mapped[College] = relationship(back_populates="groups")
    majors: Mapped[list["Major"]] = relationship(back_populates="group")


class Major(Base):
    """专业。"""

    __tablename__ = "major"

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("major_group.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    #: 和 user.major_id 互为外键，建表时会成环。标 use_alter 让约束在建完表之后
    #: 单独 ALTER 上去，否则 PostgreSQL 直接建不出来。
    lead_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("user.id", use_alter=True, name="fk_major_lead_user")
    )

    group: Mapped[MajorGroup] = relationship(back_populates="majors")
    plans: Mapped[list["Plan"]] = relationship(back_populates="major")

    @property
    def college_id(self) -> int | None:
        return self.group.college_id if self.group else None


# --------------------------------------------------------------------------
# 4. 账号
# --------------------------------------------------------------------------


class User(Base):
    """账号。密码存 hash，绝不存明文。"""

    __tablename__ = "user"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    role: Mapped[Role] = mapped_column(_enum(Role), nullable=False)
    college_id: Mapped[int | None] = mapped_column(ForeignKey("college.id"))
    major_id: Mapped[int | None] = mapped_column(ForeignKey("major.id"))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    #: 会话代次。改密码、停用、管理员重置密码时 +1，已签发的 token 立刻作废。
    #: token 里带着签发时的代次，对不上就当过期——这是 token 的吊销手段。
    session_epoch: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


# --------------------------------------------------------------------------
# 5–6. 课程库 / 证书库
# --------------------------------------------------------------------------


class Course(Base):
    """课程库。公共课由教务处维护并锁定，专业端只能引用。"""

    __tablename__ = "course"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[Category] = mapped_column(_enum(Category), nullable=False)
    nature: Mapped[Nature] = mapped_column(_enum(Nature), nullable=False)
    credits: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    theory_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    practice_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    exam: Mapped[str] = mapped_column(String(32), nullable=False, default="")

    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_group: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("major_group.id"))

    #: 按学院区分的开课学期 {college_id: semester}，键是字符串化的学院 id
    semester_by_college: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False, default=dict)

    def semester_for(self, college_id: int | None, fallback: int) -> int:
        if college_id is None:
            return fallback
        value = (self.semester_by_college or {}).get(str(college_id))
        return int(value) if value is not None else fallback

    @property
    def locked(self) -> bool:
        """公共课和群课在专业端不可改。"""
        return self.is_public or self.is_group


class Certificate(Base):
    """证书库。"""

    __tablename__ = "certificate"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    type: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    level: Mapped[str] = mapped_column(String(32), nullable=False, default="")


# --------------------------------------------------------------------------
# 7. 规则集 —— 规则引擎的配置来源
# --------------------------------------------------------------------------


class RuleSet(Base):
    """按年级配置的规则。

    这张表是规则引擎表驱动的关键：阈值（`params`）、级别（`level`）、
    是否启用（`enabled`）全部可以由教务处在界面上改，不需要改代码重部署。
    """

    __tablename__ = "rule_set"
    __table_args__ = (UniqueConstraint("year", "rule_code", name="uq_rule_set_year_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    year: Mapped[str] = mapped_column(String(8), nullable=False)
    rule_code: Mapped[str] = mapped_column(String(16), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    level: Mapped[IssueLevel] = mapped_column(_enum(IssueLevel), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")


# --------------------------------------------------------------------------
# 8. 方案版本
# --------------------------------------------------------------------------


class Plan(Base):
    """方案版本。十个章节正文存 JSON，附表由 plan_course 等子表生成。"""

    __tablename__ = "plan"
    __table_args__ = (
        UniqueConstraint("major_id", "grade_year", "version", name="uq_plan_major_year_version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    major_id: Mapped[int] = mapped_column(ForeignKey("major.id"), nullable=False)
    grade_year: Mapped[str] = mapped_column(String(8), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[PlanStatus] = mapped_column(
        _enum(PlanStatus), nullable=False, default=PlanStatus.DRAFT
    )

    #: 十个章节正文，键见 app/chapters.py
    chapters: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)

    #: 选修组的**计划值**，按课程类别存。
    #:
    #: 附表1 里选修组的小计不是所列课程的总和——学校列出一批选修课，
    #: 写明「不少于 N 学分」，小计填的是学生实际要修够的数，比列出的少。
    #: 样本里公共基础选修列了 14 门 24.5 学分，小计写的是 6 门 12.5 学分。
    #: 自动求和会让附表1、附表2 和主要数据三处同时偏大。
    #:
    #: 结构：{"公共基础": {"min_credits": 8, "count": 6, "credits": 12.5,
    #:                  "theory_hours": 164, "practice_hours": 36}}
    #: 没配的类别就按所列课程求和。
    elective_quotas: Mapped[dict[str, dict]] = mapped_column(JSON, nullable=False, default=dict)
    return_comment: Mapped[str] = mapped_column(Text, nullable=False, default="")

    parent_id: Mapped[int | None] = mapped_column(ForeignKey("plan.id"))
    change_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    major: Mapped[Major] = relationship(back_populates="plans")
    courses: Mapped[list["PlanCourse"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", order_by="PlanCourse.sort_order"
    )
    abilities: Mapped[list["PlanAbility"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan"
    )
    certs: Mapped[list["PlanCert"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan"
    )
    files: Mapped[list["PlanFile"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan"
    )
    check_results: Mapped[list["CheckResult"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", order_by="AuditLog.id.desc()"
    )
    annotations: Mapped[list["PlanAnnotation"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", order_by="PlanAnnotation.id.asc()"
    )

    def chapter(self, key: str) -> str:
        return (self.chapters or {}).get(key, "") or ""


# --------------------------------------------------------------------------
# 9. 教学进程行
# --------------------------------------------------------------------------


class PlanCourse(Base):
    """教学进程表的一行（附表1 的一行）。

    排课不在这张表里：真实附表允许一门课横跨多个学期、每学期周学时和
    周次都不同（大学体育横跨四个学期），所以排课拆到 `plan_course_schedule`。
    """

    __tablename__ = "plan_course"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan.id"), nullable=False)
    #: 引用课程库；为空表示专业自行新增的课
    course_id: Mapped[int | None] = mapped_column(ForeignKey("course.id"))

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    category: Mapped[Category] = mapped_column(_enum(Category), nullable=False)
    nature: Mapped[Nature] = mapped_column(_enum(Nature), nullable=False)
    #: 学分可以是 0.5 的倍数（样本里有 3.5、4.5）
    credits: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    theory_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    practice_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    exam: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    #: 附表1 最后一列。装「限选」「群课」这类标注
    remark: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # 课程描述
    goal: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    requirement: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: template = 系统/模板生成的占位文字；authored = 老师真写的。R24 据此判断
    description_source: Mapped[str] = mapped_column(String(16), nullable=False, default="template")

    plan: Mapped[Plan] = relationship(back_populates="courses")
    course: Mapped[Course | None] = relationship()
    schedules: Mapped[list["PlanCourseSchedule"]] = relationship(
        back_populates="plan_course",
        cascade="all, delete-orphan",
        order_by="PlanCourseSchedule.semester",
    )

    @property
    def total_hours(self) -> int:
        return (self.theory_hours or 0) + (self.practice_hours or 0)

    @property
    def semesters(self) -> list[int]:
        """这门课在哪些学期有安排。"""
        return sorted({s.semester for s in self.schedules})

    @property
    def first_semester(self) -> int | None:
        """开课学期。和课程库比对开课学期时用这个。"""
        return self.semesters[0] if self.schedules else None

    @property
    def marks(self) -> str:
        """这门课用到的全部符号，去重后按学校图例的顺序。"""
        from .schedule import MARKS

        used = {char for s in self.schedules for char in (s.marks or "")}
        return "".join(mark for mark in MARKS if mark in used)

    @property
    def is_online(self) -> bool:
        """带「※ 网络课程」。这类课的周学时合计小于总学时是正常的。"""
        return "※" in self.marks

    @property
    def is_group_course(self) -> bool:
        """专业群课程在备注栏标注「群课」（见附表1 注 2）。"""
        return "群课" in self.remark


class PlanCourseSchedule(Base):
    """一门课在某一个学期的排课。

    对应附表1 「教学周及周学时分配」里的一个单元格，例如 `2+※（2-19）`
    解析成：semester=1, weekly_hours=2, marks='※', start_week=2, end_week=19。
    解析与回写见 `app/schedule.py`。
    """

    __tablename__ = "plan_course_schedule"
    __table_args__ = (
        UniqueConstraint("plan_course_id", "semester", name="uq_schedule_course_semester"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_course_id: Mapped[int] = mapped_column(ForeignKey("plan_course.id"), nullable=False)
    #: 1–6，对应一到六学期
    semester: Mapped[int] = mapped_column(Integer, nullable=False)
    #: 周学时；纯符号或集中实践的单元格为空。可以是 0.5
    weekly_hours: Mapped[float | None] = mapped_column(Float)
    #: 符号，可能多个。含义见学校图例，不是通用约定
    marks: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    start_week: Mapped[int | None] = mapped_column(Integer)
    end_week: Mapped[int | None] = mapped_column(Integer)
    #: 集中实践行里单元格是个纯数字，表示周数
    weeks: Mapped[int | None] = mapped_column(Integer)
    #: 导入时的原文，解析存疑时留给人工核对
    raw_text: Mapped[str] = mapped_column(String(64), nullable=False, default="")

    plan_course: Mapped[PlanCourse] = relationship(back_populates="schedules")

    @property
    def week_count(self) -> int:
        if self.weeks is not None:
            return self.weeks
        if self.start_week is None:
            return 0
        return (self.end_week or self.start_week) - self.start_week + 1

    @property
    def computed_hours(self) -> float:
        """周学时 × 周数。网络课程的线上部分不在这里面。"""
        return (self.weekly_hours or 0) * self.week_count


# --------------------------------------------------------------------------
# 10–12. 能力链 / 证书置换 / 配套材料
# --------------------------------------------------------------------------


class PlanAbility(Base):
    """职业能力链：岗位 → 任务 → 素质/知识/能力 → 课程。

    模板的表3 要「职业岗位（群）+ 典型工作任务」，表4 要同一条任务对应的
    「核心素质 / 主要知识 / 关键能力」三列，所以拆开存，不能揉成一个字段。
    """

    __tablename__ = "plan_ability"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan.id"), nullable=False)
    post: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    task: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    #: 表4 的三列
    quality: Mapped[str] = mapped_column(Text, nullable=False, default="")
    knowledge: Mapped[str] = mapped_column(Text, nullable=False, default="")
    ability: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: 培养规格条目，正文里用
    spec: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: 关联的课程名列表
    course_names: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    plan: Mapped[Plan] = relationship(back_populates="abilities")


class PlanCert(Base):
    """证书置换。"""

    __tablename__ = "plan_cert"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan.id"), nullable=False)
    certificate_id: Mapped[int | None] = mapped_column(ForeignKey("certificate.id"))
    credits: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    #: 可免修课程，以顿号/逗号分隔
    exempt: Mapped[str] = mapped_column(Text, nullable=False, default="")

    plan: Mapped[Plan] = relationship(back_populates="certs")
    certificate: Mapped[Certificate | None] = relationship()


class PlanFile(Base):
    """配套材料。文件本体落盘，这里存路径和大小——空文件不算已上传。"""

    __tablename__ = "plan_file"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan.id"), nullable=False)
    kind: Mapped[MaterialKind] = mapped_column(_enum(MaterialKind), nullable=False)
    #: 课程标准对应的课程名；其余两类为空
    course_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    plan: Mapped[Plan] = relationship(back_populates="files")

    @property
    def counts(self) -> bool:
        """空文件不算数。"""
        return (self.size_bytes or 0) > 0


# --------------------------------------------------------------------------
# 13–14. 变更记录 / 核查结果
# --------------------------------------------------------------------------


class PlanChange(Base):
    """变更记录，用于自动填写变更登记表。"""

    __tablename__ = "plan_change"

    id: Mapped[int] = mapped_column(primary_key=True)
    major_id: Mapped[int] = mapped_column(ForeignKey("major.id"), nullable=False)
    old_plan_id: Mapped[int] = mapped_column(ForeignKey("plan.id"), nullable=False)
    new_plan_id: Mapped[int] = mapped_column(ForeignKey("plan.id"), nullable=False)
    from_version: Mapped[int] = mapped_column(Integer, nullable=False)
    to_version: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("user.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CheckResult(Base):
    """一次核查产生的一条问题。每次核查前先清掉该方案的旧结果。"""

    __tablename__ = "check_result"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan.id"), nullable=False)
    rule_code: Mapped[str] = mapped_column(String(16), nullable=False)
    level: Mapped[IssueLevel] = mapped_column(_enum(IssueLevel), nullable=False)
    tab: Mapped[IssueTab] = mapped_column(_enum(IssueTab), nullable=False)
    #: 人能看懂的定位，如课程名或章节名
    location: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    #: 机器定位：出问题的那一行 plan_course.id（若适用）
    plan_course_id: Mapped[int | None] = mapped_column(ForeignKey("plan_course.id"))
    message: Mapped[str] = mapped_column(Text, nullable=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    plan: Mapped[Plan] = relationship(back_populates="check_results")


class Setting(Base):
    """键值配置。校名、文号这类全校唯一、偶尔要改的东西。

    新校名启用是落地方案里点名的待定项，所以做成配置而不是写死。
    """

    __tablename__ = "setting"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    @classmethod
    def get(cls, db, key: str, default: str = "") -> str:
        row = db.get(cls, key)
        return row.value if row is not None else default

    @classmethod
    def put(cls, db, key: str, value: str) -> None:
        row = db.get(cls, key)
        if row is None:
            db.add(cls(key=key, value=value))
        else:
            row.value = value
        db.flush()


class AuditLog(Base):
    """方案操作审计日志与审批流转记录。"""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plan.id"), nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id"), nullable=True)
    user_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)

    plan: Mapped[Plan | None] = relationship(back_populates="audit_logs")


class PlanAnnotation(Base):
    """专家在线论证与协同批注。"""

    __tablename__ = "plan_annotation"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan.id"), nullable=False, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id"), nullable=True)
    user_name: Mapped[str] = mapped_column(String(100), nullable=False, default="评审专家")
    user_role: Mapped[str] = mapped_column(String(32), nullable=False, default="expert")
    section: Mapped[str] = mapped_column(String(64), nullable=False, default="general")
    quote: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")  # open, resolved, rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(100), nullable=True)

    plan: Mapped[Plan] = relationship(back_populates="annotations")



"""测试夹具：内存库 + 建方案的小工具。

每个测试拿一个干净的内存 SQLite，互不干扰。
"""

from __future__ import annotations

import os

# bcrypt 成本因子在模块导入时读取。测试里不需要生产的 12 轮——
# 41 个用例会因此多跑一分半。必须在 import app.* 之前设好。
os.environ.setdefault("BCRYPT_ROUNDS", "4")


from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app import chapters as ch
from app.db import enable_sqlite_foreign_keys
from app.enums import Category, MaterialKind, Nature, PlanStatus, Role
from app.models import (
    Base,
    Certificate,
    College,
    Course,
    Major,
    MajorGroup,
    Plan,
    PlanAbility,
    PlanCert,
    PlanCourse,
    PlanCourseSchedule,
    PlanFile,
    User,
)
from app.rules import sync_rule_set

YEAR = "2026"


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    # 和生产同一套外键行为，否则测试验证的是另一个数据库
    enable_sqlite_foreign_keys(engine)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def org(db: Session) -> dict[str, Any]:
    """一所学校的最小组织结构。"""
    college = College(name="生态环境学院", code="ECO")
    db.add(college)
    db.flush()

    group = MajorGroup(college_id=college.id, name="环境监测与治理专业群", code="ENVG")
    db.add(group)
    db.flush()

    lead = User(username="chenmo", name="陈默", role=Role.MAJOR, college_id=college.id)
    db.add(lead)
    db.flush()

    major = Major(group_id=group.id, name="环境监测技术", code="520801", lead_user_id=lead.id)
    db.add(major)
    db.flush()
    lead.major_id = major.id

    sync_rule_set(db, YEAR)
    db.commit()
    return {"college": college, "group": group, "major": major, "lead": lead}


def make_course(
    *,
    semester: int | None = 1,
    weekly_hours: float | None = 2,
    start_week: int | None = 2,
    end_week: int | None = 17,
    marks: str = "",
    schedules: list[PlanCourseSchedule] | None = None,
    **kw: Any,
) -> PlanCourse:
    """一行合规的进程表记录，测试里按需改字段。

    排课默认给一条（第 1 学期、2 周学时）。要跨学期就传 `schedules`，
    要完全不排课就传 `semester=None`。
    """
    defaults: dict[str, Any] = {
        "name": "课程",
        "code": "",
        "category": Category.BASIC,
        "nature": Nature.REQUIRED,
        "credits": 2,
        "theory_hours": 16,
        "practice_hours": 16,
        "exam": "考查",
        "remark": "",
        "locked": False,
        "goal": "",
        "content": "",
        "requirement": "",
        "description_source": "template",
    }
    defaults.update(kw)
    course = PlanCourse(**defaults)
    if schedules is not None:
        course.schedules = schedules
    elif semester is not None:
        course.schedules = [
            PlanCourseSchedule(
                semester=semester,
                weekly_hours=weekly_hours,
                marks=marks,
                start_week=start_week,
                end_week=end_week,
            )
        ]
    return course


def slot(
    semester: int,
    weekly_hours: float | None = 2,
    *,
    marks: str = "",
    start_week: int | None = 2,
    end_week: int | None = 17,
    weeks: int | None = None,
) -> PlanCourseSchedule:
    """造一条排课。"""
    return PlanCourseSchedule(
        semester=semester,
        weekly_hours=weekly_hours,
        marks=marks,
        start_week=start_week,
        end_week=end_week,
        weeks=weeks,
    )


def core_course(name: str, *, authored: bool = True, **kw: Any) -> PlanCourse:
    """一门描述完整的专业核心课（默认能通过 R24）。"""
    base: dict[str, Any] = {
        "name": name,
        "category": Category.CORE,
        "goal": f"能按标准完成{name}的典型任务并判断结果是否合格。",
        "content": f"{name}的适用标准、仪器试剂、操作步骤与数据处理。",
        "requirement": f"独立完成{name}实训，原始记录完整，结果可复核。",
        "description_source": "authored" if authored else "template",
    }
    base.update(kw)
    return make_course(**base)


def full_chapters() -> dict[str, str]:
    """所有章节都填好的正文，用来做「不命中」的基线。"""
    text = ch.empty()
    text.update(
        {
            ch.ENTRY: "普通高中毕业或具备同等学力。",
            ch.YEARS: "三年。",
            ch.AWARD: "专科。",
            ch.INDUSTRY: "面向生态环境监测相关行业。",
            ch.POSTS: "环境监测员、化验员、环保设施运行管理员。",
            ch.GOAL: "培养德智体美劳全面发展，掌握环境监测基本理论与技能的高素质技术技能人才。",
            ch.SPEC_QUALITY: "具备良好的职业道德与安全意识。",
            ch.SPEC_KNOWLEDGE: "掌握分析化学与环境监测基础知识。",
            ch.SPEC_ABILITY: "能独立完成常规监测项目的采样与分析。",
            ch.CURRICULUM: "按公共基础、专业基础、专业核心、专业拓展、综合实践五类设置。",
            ch.SCHEDULE_NOTE: "六个学期，第六学期岗位实习。",
            ch.FACULTY: "专任教师 18 人，双师比例 70%。",
            ch.FACILITY: "建有水质分析实训室、大气监测实训室。",
            ch.RESOURCE: "配套在线课程与国家标准文本。",
            ch.QA: "建立课程诊改与毕业生跟踪机制。",
            ch.GRADUATION: "修满规定学分、完成岗位实习并取得相应证书。",
            ch.CERT_NOTE: "可用化学检验员证书置换部分学分。",
            ch.APPENDIX: "附表1、附表2、附表3。",
        }
    )
    return text


def make_plan(
    db: Session,
    org: dict[str, Any],
    *,
    courses: list[PlanCourse] | None = None,
    chapters: dict[str, str] | None = None,
    files: list[PlanFile] | None = None,
    abilities: list[PlanAbility] | None = None,
    certs: list[PlanCert] | None = None,
    year: str = YEAR,
) -> Plan:
    plan = Plan(
        major_id=org["major"].id,
        grade_year=year,
        version=1,
        status=PlanStatus.DRAFT,
        chapters=chapters if chapters is not None else full_chapters(),
    )
    db.add(plan)
    db.flush()

    for index, course in enumerate(courses or []):
        course.plan_id = plan.id
        course.sort_order = index
        db.add(course)
    for item in files or []:
        item.plan_id = plan.id
        db.add(item)
    for item in abilities or []:
        item.plan_id = plan.id
        db.add(item)
    for item in certs or []:
        item.plan_id = plan.id
        db.add(item)

    db.flush()
    db.refresh(plan)
    return plan


def material(kind: MaterialKind, course_name: str = "", size: int = 2048) -> PlanFile:
    return PlanFile(
        kind=kind,
        course_name=course_name,
        file_name=f"{course_name or kind.value}.docx",
        storage_path=f"/tmp/{kind.value}.docx",
        size_bytes=size,
    )


def all_materials(core_names: list[str]) -> list[PlanFile]:
    """编制说明 + 调研报告 + 每门核心课的课程标准。"""
    files = [material(MaterialKind.NOTE), material(MaterialKind.RESEARCH)]
    files += [material(MaterialKind.STANDARD, name) for name in core_names]
    return files


def codes_of(issues) -> list[str]:
    return [issue.code for issue in issues]


def find(issues, code: str):
    return [issue for issue in issues if issue.code == code]


def make_certificate(db: Session, name: str = "化学检验员") -> Certificate:
    cert = Certificate(name=name, type="职业技能等级", level="中级")
    db.add(cert)
    db.flush()
    return cert


def make_lib_course(db: Session, **kw: Any) -> Course:
    defaults: dict[str, Any] = {
        "code": "PUB-05",
        "name": "大学英语",
        "category": Category.PUBLIC,
        "nature": Nature.REQUIRED,
        "credits": 4,
        "theory_hours": 64,
        "practice_hours": 0,
        "exam": "考试",
        "is_public": True,
        "is_group": False,
        "semester_by_college": {},
    }
    defaults.update(kw)
    course = Course(**defaults)
    db.add(course)
    db.flush()
    return course

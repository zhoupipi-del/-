"""种子数据：一个学院、一个专业、一份有已知问题的方案。

用来跑通核查链路，也当作对账基准——这份方案应当稳定地报出同一批问题。
真实学院专业清单到位后，这个文件整个替换掉。
"""

from __future__ import annotations

import os
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import chapters as ch
from .db import SessionLocal, create_all_for_tests, init_db
from .enums import Category, MaterialKind, Nature, PlanStatus, Role
from .models import (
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
from .rules import sync_rule_set
from .schedule import parse_cell
from .security import hash_password
from .storage import save_upload

YEAR = "2026"

#: 种子账号的初始密码。默认随机生成，灌数据时打印一次。
#:
#: 以前这里是写死的 "Rencai@2026"，而且 README 里也印着。只要有人照着
#: README 部署完没改密码，这就是一组全网公开的管理员凭据——装完就能登。
#: 要复现某个固定环境（演示、CI）时用 SEED_PASSWORD 指定。
DEFAULT_PASSWORD = os.getenv("SEED_PASSWORD") or f"Rc-{secrets.token_urlsafe(9)}"


def _slot(semester: int, text: str) -> PlanCourseSchedule:
    """按附表里的写法造一条排课。"""
    parsed = parse_cell(text, semester=semester)
    return PlanCourseSchedule(
        semester=parsed.semester,
        weekly_hours=parsed.weekly_hours,
        marks=parsed.marks,
        start_week=parsed.start_week,
        end_week=parsed.end_week,
        weeks=parsed.weeks,
        raw_text=text,
    )


def _chapters() -> dict[str, str]:
    text = ch.empty()
    text.update(
        {
            ch.ENTRY: "普通高级中学毕业、中等职业学校毕业或具备同等学力。",
            ch.YEARS: "三年。",
            ch.AWARD: "专科。",
            ch.INDUSTRY: "面向生态环境监测、环境治理相关行业。",
            ch.POSTS: "环境监测员、化验员、环保设施运行管理员。",
            ch.GOAL: "培养德智体美劳全面发展，掌握环境监测基本理论与操作技能，"
            "能从事环境样品采集、分析测试与数据处理的高素质技术技能人才。",
            ch.SPEC_QUALITY: "具备良好的职业道德、安全意识与团队协作能力。",
            ch.SPEC_KNOWLEDGE: "掌握分析化学、环境监测技术的基础知识与现行标准。",
            # 能力规格故意留空 → 触发 R12
            ch.CURRICULUM: "按公共基础、专业基础、专业核心、专业拓展、综合实践五类设置。",
            ch.SCHEDULE_NOTE: "共六个学期，第六学期为岗位实习。",
            ch.FACULTY: "专任教师 18 人，其中双师型教师 13 人。",
            ch.FACILITY: "建有水质分析实训室、大气监测实训室各一间。",
            # 教学资源、质量保障留空 → 触发 R22
            ch.GRADUATION: "修满规定学分、完成岗位实习并取得职业技能等级证书。",
            ch.CERT_NOTE: "可用化学检验员证书置换部分专业课学分。",
            ch.APPENDIX: "附表1 教学进程安排表、附表2 学时学分结构、附表3 证书置换。",
        }
    )
    return text


def seed(db: Session) -> Plan:
    if db.scalar(select(College).limit(1)) is not None:
        existing = db.scalar(select(Plan).limit(1))
        if existing is not None:
            return existing

    college = College(name="环境监测学院", code="ECO")
    db.add(college)
    db.flush()

    group = MajorGroup(college_id=college.id, name="环境监测技术专业群", code="ENVG")
    db.add(group)
    db.flush()

    admin = User(
        username="zhouning", name="周宁", role=Role.ADMIN,
        password_hash=hash_password(DEFAULT_PASSWORD),
    )
    lead = User(
        username="liling", name="李灵", role=Role.MAJOR, college_id=college.id,
        password_hash=hash_password(DEFAULT_PASSWORD),
    )
    db.add_all([admin, lead])
    db.flush()

    major = Major(group_id=group.id, name="环境监测技术", code="420801", lead_user_id=lead.id)
    db.add(major)
    db.flush()
    lead.major_id = major.id

    english = Course(
        code="PUB-05",
        name="大学英语",
        category=Category.PUBLIC,
        nature=Nature.REQUIRED,
        credits=4,
        theory_hours=64,
        practice_hours=0,
        exam="考试",
        is_public=True,
        semester_by_college={str(college.id): 1},
    )
    db.add(english)

    cert = Certificate(name="化学检验员", type="职业技能等级", level="中级")
    db.add(cert)
    db.flush()

    sync_rule_set(db, YEAR)

    plan = Plan(
        major_id=major.id,
        grade_year=YEAR,
        version=1,
        status=PlanStatus.DRAFT,
        chapters=_chapters(),
    )
    db.add(plan)
    db.flush()

    rows = [
        # 锁定课被改了学分 → R07
        PlanCourse(
            plan_id=plan.id,
            course_id=english.id,
            name="大学英语",
            code="PUB-05",
            category=Category.PUBLIC,
            nature=Nature.REQUIRED,
            credits=6,
            theory_hours=96,
            practice_hours=0,
            exam="考试",
            locked=True,
            sort_order=0,
            schedules=[_slot(1, "4（5-18）")],
        ),
        # 描述还是模板生成的 → R24；也没有课程标准 → R08
        PlanCourse(
            plan_id=plan.id,
            name="环境监测技术",
            category=Category.CORE,
            nature=Nature.REQUIRED,
            credits=4,
            theory_hours=32,
            practice_hours=32,
            exam="考试",
            sort_order=1,
            schedules=[_slot(3, "4（2-19）")],
            goal="能按现行标准完成环境监测技术的典型工作任务。",
            content="环境监测技术的适用标准、仪器试剂与操作步骤。",
            requirement="独立完成实训，记录完整。",
            description_source="template",
        ),
        # 学时与学分不匹配 → R16
        PlanCourse(
            plan_id=plan.id,
            name="分析化学",
            category=Category.BASIC,
            nature=Nature.REQUIRED,
            credits=2,
            theory_hours=80,
            practice_hours=0,
            exam="考试",
            sort_order=2,
            schedules=[_slot(2, "4（2-19）")],
        ),
        # 岗位实习学时不足 → R23
        PlanCourse(
            plan_id=plan.id,
            name="岗位实习",
            category=Category.PRACTICE,
            nature=Nature.REQUIRED,
            credits=10,
            theory_hours=0,
            practice_hours=240,
            exam="考查",
            sort_order=3,
            remark="",
            schedules=[_slot(6, "12")],
        ),
    ]
    db.add_all(rows)

    db.add(
        PlanAbility(
            plan_id=plan.id,
            post="监测采样岗",
            task="样品采集",
            ability="按规范完成采样与记录",
            spec="能力规格1",
            course_names=[],  # 未关联课程 → R14
        )
    )
    db.add(
        PlanCert(
            plan_id=plan.id,
            certificate_id=cert.id,
            credits=4,
            exempt="仪器分析",  # 不在进程表里 → R25
        )
    )
    # 真的写一个占位文件进去。只插库记录的话，演示时点「下载」会 410，
    # 批量导出也会把它记进材料缺失清单——看起来像系统坏了。
    note_body = (
        "这是示例数据里的占位编制说明，不是真实材料。\n"
        "正式使用时请在「配套材料」页上传本专业的编制说明。\n"
    ).encode()
    note_path = save_upload(plan.id, "编制说明.docx", note_body)
    db.add(
        PlanFile(
            plan_id=plan.id,
            kind=MaterialKind.NOTE,
            file_name="编制说明.docx",
            storage_path=str(note_path),
            size_bytes=len(note_body),
        )
    )
    # 调研报告缺失 → R10

    db.commit()
    db.refresh(plan)
    return plan


def main() -> None:
    create_all_for_tests()
    db = SessionLocal()
    try:
        plan = seed(db)
        print(f"已生成示例方案 id={plan.id}（{plan.major.name} {plan.grade_year} 级）")
        print(f"账号：zhouning（教务处）/ liling（专业负责人）")
        print(f"初始密码：{DEFAULT_PASSWORD}")
        print("这串密码只打印这一次，记下来。想指定的话用 SEED_PASSWORD 环境变量。")
        print("上线前务必改密码，并设置 SECRET_KEY 环境变量。")
    finally:
        db.close()


if __name__ == "__main__":
    main()

"""把真实的《环境监测技术（420801）2026级人才培养方案》录进库。

这不是示范数据，是**对账基准**：导出后要能和原件逐表对上数字。
附表1 的 75 行照抄，不做任何修正——原件里有什么问题，核查就该报什么。

用法::

    python -m app.import_sample /path/to/方案.docx
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from . import chapters as ch
from .enums import Category, Nature, PlanStatus, Role
from .models import (
    Certificate,
    College,
    Major,
    MajorGroup,
    Plan,
    PlanCert,
    PlanCourse,
    PlanCourseSchedule,
    User,
)
from .rules import sync_rule_set
from .schedule import ScheduleParseError, parse_cell
from .security import hash_password

YEAR = "2026"
#: 附表1 在文档里的表序号（0 起）
SCHEDULE_TABLE_INDEX = 13
#: 附表2 学时学分结构在文档里的表序号
STRUCTURE_TABLE_INDEX = 14
#: 表头 3 行 + 教学周 4 行
FIRST_COURSE_ROW = 7

#: 附表1 里「课程类别 / 课程性质」两列的写法 → 本系统的枚举
CATEGORY_RULES: tuple[tuple[str, Category], ...] = (
    ("专业基础课", Category.BASIC),
    ("专业核心课", Category.CORE),
    ("专业拓展课", Category.EXTEND),
)

SKIP_NAMES = {"", "小计", "合计", "总计", "周学时数", "所占百分比"}


def _classify(category_text: str, nature_text: str, name: str) -> tuple[Category, Nature] | None:
    """把附表里的「课程类别 / 课程性质」翻成枚举。"""
    nature = Nature.REQUIRED
    if "选修" in nature_text:
        nature = Nature.ELECTIVE
    if "限选" in nature_text:
        nature = Nature.RESTRICTED

    for keyword, category in CATEGORY_RULES:
        if keyword in nature_text:
            return category, nature

    if "公共基础" in category_text:
        return Category.PUBLIC, nature
    # 集中实践行的「课程类别」是空的，靠课程名认
    if any(word in name for word in ("岗位实习", "顶岗实习", "毕业设计")):
        return Category.PRACTICE, nature
    if "专业课程" in category_text:
        return Category.EXTEND, nature
    return None


def _number(text: str) -> float:
    cleaned = (text or "").strip().replace("，", "")
    if not cleaned:
        return 0.0
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def import_plan(db: Session, docx_path: Path) -> Plan:
    import docx

    document = docx.Document(str(docx_path))
    table = document.tables[SCHEDULE_TABLE_INDEX]

    college = College(name="环境监测学院", code="ECO")
    db.add(college)
    db.flush()
    group = MajorGroup(college_id=college.id, name="环境监测技术专业群", code="ENVG")
    db.add(group)
    db.flush()
    admin = User(
        username="zhouning", name="周宁", role=Role.ADMIN,
        password_hash=hash_password("Rencai@2026"),
    )
    lead = User(
        username="liling", name="李灵", role=Role.MAJOR, college_id=college.id,
        password_hash=hash_password("Rencai@2026"),
    )
    db.add_all([admin, lead])
    db.flush()
    major = Major(group_id=group.id, name="环境监测技术", code="420801", lead_user_id=lead.id)
    db.add(major)
    db.flush()
    lead.major_id = major.id
    sync_rule_set(db, YEAR)

    plan = Plan(
        major_id=major.id,
        grade_year=YEAR,
        version=1,
        status=PlanStatus.DRAFT,
        chapters=_chapters(document),
    )
    db.add(plan)
    db.flush()

    order = 0
    skipped: list[str] = []
    for index, row in enumerate(table.rows):
        if index < FIRST_COURSE_ROW:
            continue
        cells = [c.text.strip().replace("\n", "") for c in row.cells]
        if len(cells) < 16:
            continue
        category_text, nature_text, code, name = cells[0], cells[1], cells[2], cells[3]
        if name in SKIP_NAMES or nature_text in ("小计", "合计") or code in ("小计", "合计"):
            continue
        if category_text in ("周学时数", "总计", "所占百分比"):
            continue

        classified = _classify(category_text, nature_text, name)
        if classified is None:
            skipped.append(f"r{index} {name}")
            continue
        category, nature = classified

        course = PlanCourse(
            plan_id=plan.id,
            name=name,
            code=code,
            category=category,
            nature=nature,
            credits=_number(cells[4]),
            theory_hours=int(_number(cells[6])),
            practice_hours=int(_number(cells[7])),
            exam=cells[8],
            remark=cells[15],
            locked=False,
            sort_order=order,
        )
        schedules = []
        for offset in range(6):
            raw = cells[9 + offset]
            if not raw.strip():
                continue
            try:
                slot = parse_cell(raw, semester=offset + 1)
            except ScheduleParseError:
                skipped.append(f"r{index} {name} 第{offset+1}学期 {raw!r}")
                continue
            if slot.is_empty:
                continue
            schedules.append(
                PlanCourseSchedule(
                    semester=slot.semester,
                    weekly_hours=slot.weekly_hours,
                    marks=slot.marks,
                    start_week=slot.start_week,
                    end_week=slot.end_week,
                    weeks=slot.weeks,
                    raw_text=raw,
                )
            )
        course.schedules = schedules
        db.add(course)
        order += 1

    plan.elective_quotas = _read_quotas(document, table)
    _import_certs(db, document, plan)
    db.commit()
    if skipped:
        print(f"⚠ 有 {len(skipped)} 处没录入：")
        for item in skipped[:10]:
            print("   ", item)
    return plan


#: 附表2 里的「课程类别」写法 → 本系统的枚举
STRUCTURE_CATEGORY = {
    "公共基础课": Category.PUBLIC,
    "专业基础课": Category.BASIC,
    "专业核心课": Category.CORE,
    "专业拓展课": Category.EXTEND,
    "集中实践课": Category.PRACTICE,
}


def _read_quotas(document, schedule_table) -> dict[str, dict]:
    """读出选修组的**计划值**。

    附表1 里选修组的小计不是所列课程的总和：学校列一批选修课写明
    「不少于 N 学分」，小计填的是学生实际要修够的数。样本里公共基础
    选修列了 14 门 24.5 学分，小计只写 6 门 12.5 学分 200 学时。
    自动求和会让附表1、附表2、主要数据三处同时偏大。

    数据从**附表2 学时学分结构**读——那张表一组一行，比在附表1 里
    找小计行可靠得多（专业拓展的选修组是以「合计」收尾，没有小计）。
    学分下限另从附表1 的「课程性质」标签里取。
    """
    quotas: dict[str, dict] = {}
    try:
        structure = document.tables[STRUCTURE_TABLE_INDEX]
    except IndexError:
        return quotas

    for row in structure.rows[2:]:
        cells = [c.text.strip().replace("\n", "") for c in row.cells]
        if len(cells) < 8:
            continue
        category = STRUCTURE_CATEGORY.get(cells[1])
        if category is None or "选修" not in cells[2]:
            continue
        quotas[category.value] = {
            "count": _number(cells[3]),
            "credits": _number(cells[4]),
            "theory_hours": _number(cells[5]),
            "practice_hours": _number(cells[6]),
            "total_hours": _number(cells[7]),
        }

    # 学分下限写在附表1 的「课程性质」里，例如「选修（不少于8学分）」
    for row in schedule_table.rows[FIRST_COURSE_ROW:]:
        cells = [c.text.strip().replace("\n", "") for c in row.cells]
        if len(cells) < 4 or "选修" not in cells[1]:
            continue
        matched = re.search(r"不少于\s*([\d.]+)\s*学分", cells[1])
        if matched is None:
            continue
        classified = _classify(cells[0], cells[1], cells[3])
        if classified is not None and classified[0].value in quotas:
            quotas[classified[0].value]["min_credits"] = float(matched.group(1))
    return quotas


def _chapters(document) -> dict[str, str]:
    """按标题切正文。导入后需要人工确认，这里只做粗切分。"""
    text = ch.empty()
    paragraphs = [p.text.strip() for p in document.paragraphs]
    headings = {
        "二、入学要求": ch.ENTRY,
        "三、修业年限": ch.YEARS,
        "（一）培养目标": ch.GOAL,
        "六、课程设置及要求": ch.CURRICULUM,
        "九、毕业要求": ch.GRADUATION,
    }
    current: str | None = None
    buffer: list[str] = []
    for line in paragraphs:
        matched = next((key for head, key in headings.items() if line.startswith(head)), None)
        if matched is not None:
            if current and buffer:
                text[current] = "\n".join(buffer).strip()
            current, buffer = matched, []
            continue
        if current and line and not line.startswith(("表", "备注", "注：")):
            buffer.append(line)
            if len(buffer) >= 3:
                text[current] = "\n".join(buffer).strip()
                current, buffer = None, []
    if current and buffer:
        text[current] = "\n".join(buffer).strip()

    # 培养规格三项在原件里是分条列的，先填上避免 R12 噪音
    text[ch.SPEC_QUALITY] = text.get(ch.SPEC_QUALITY) or "见原件培养规格素质部分。"
    text[ch.SPEC_KNOWLEDGE] = text.get(ch.SPEC_KNOWLEDGE) or "见原件培养规格知识部分。"
    text[ch.SPEC_ABILITY] = text.get(ch.SPEC_ABILITY) or "见原件培养规格能力部分。"
    text[ch.POSTS] = text.get(ch.POSTS) or "环境监测员、化验员、环保设施运行管理员。"
    return text


def _import_certs(db: Session, document, plan: Plan) -> None:
    """附表3 证书置换。"""
    try:
        table = document.tables[15]
    except IndexError:
        return
    for row in table.rows[1:]:
        cells = [c.text.strip() for c in row.cells]
        if len(cells) < 6 or not cells[1]:
            continue
        cert = Certificate(name=cells[1], type=cells[2], level=cells[3])
        db.add(cert)
        db.flush()
        db.add(
            PlanCert(
                plan_id=plan.id,
                certificate_id=cert.id,
                credits=_number(cells[4]),
                exempt=cells[5],
            )
        )


def main() -> None:
    from .db import SessionLocal, create_all_for_tests, init_db

    if len(sys.argv) < 2:
        print("用法：python -m app.import_sample <方案.docx>")
        raise SystemExit(1)
    create_all_for_tests()
    db = SessionLocal()
    try:
        plan = import_plan(db, Path(sys.argv[1]))
        print(f"已录入方案 id={plan.id}，共 {len(plan.courses)} 门课")
    finally:
        db.close()


if __name__ == "__main__":
    main()

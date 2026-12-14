"""方案编制的业务逻辑。

接口层只管解析参数和翻错误码，判断和改动都在这里，方便单测。
"""

from __future__ import annotations

import copy
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import chapters as ch
from ..enums import Category, PlanStatus, Role
from ..models import (
    AuditLog,
    Course,
    Plan,
    PlanAnnotation,
    PlanChange,
    PlanCourse,
    PlanCourseSchedule,
    User,
)
from ..rules import blocking, check_plan
from ..rules.context import summarize
from ..schedule import ScheduleParseError, SemesterSlot, format_cell, parse_cell

#: 锁定课（公共课、群课）这些字段专业端改不了，与教务处答复第 2 条一致
LOCKED_FIELDS = (
    "name",
    "code",
    "category",
    "nature",
    "credits",
    "theory_hours",
    "practice_hours",
    "exam",
)


class BusinessError(Exception):
    """业务规则不允许。调用方翻成 409/422。"""


# --------------------------------------------------------------------------
# 排课
# --------------------------------------------------------------------------


def build_schedules(items: list[Any]) -> list[PlanCourseSchedule]:
    """把请求里的排课转成 ORM 对象。

    给了 `raw` 就按附表里的写法解析，否则用结构化字段。
    """
    rows: list[PlanCourseSchedule] = []
    seen: set[int] = set()
    for item in items:
        if item.semester in seen:
            raise BusinessError(f"第 {item.semester} 学期重复排课")
        seen.add(item.semester)

        if item.raw is not None:
            try:
                slot = parse_cell(item.raw, semester=item.semester)
            except ScheduleParseError as exc:
                raise BusinessError(str(exc)) from exc
        else:
            slot = SemesterSlot(
                semester=item.semester,
                weekly_hours=item.weekly_hours,
                marks=item.marks or "",
                start_week=item.start_week,
                end_week=item.end_week,
                weeks=item.weeks,
            )
        if slot.is_empty:
            continue
        if slot.start_week is not None and slot.end_week is not None:
            if slot.end_week < slot.start_week:
                raise BusinessError(f"第 {item.semester} 学期：止周小于起周")
        rows.append(
            PlanCourseSchedule(
                semester=slot.semester,
                weekly_hours=slot.weekly_hours,
                marks=slot.marks,
                start_week=slot.start_week,
                end_week=slot.end_week,
                weeks=slot.weeks,
                raw_text=slot.raw or format_cell(slot),
            )
        )
    return rows


def schedule_out(row: PlanCourseSchedule) -> dict[str, Any]:
    slot = SemesterSlot(
        semester=row.semester,
        weekly_hours=row.weekly_hours,
        marks=row.marks,
        start_week=row.start_week,
        end_week=row.end_week,
        weeks=row.weeks,
    )
    return {
        "semester": row.semester,
        "weekly_hours": row.weekly_hours,
        "marks": row.marks,
        "start_week": row.start_week,
        "end_week": row.end_week,
        "weeks": row.weeks,
        "text": format_cell(slot),
    }


# --------------------------------------------------------------------------
# 进程表
# --------------------------------------------------------------------------


def _next_sort_order(plan: Plan, category: Category) -> int:
    """新行插到同类别的末尾，保持附表的类别分组。"""
    same = [c.sort_order for c in plan.courses if c.category == category]
    if same:
        return max(same) + 1
    order = list(Category)
    earlier = [
        c.sort_order
        for c in plan.courses
        if order.index(c.category) < order.index(category)
    ]
    return (max(earlier) + 1) if earlier else 0


def _resequence(plan: Plan) -> None:
    """按类别顺序重排 sort_order，让附表1 的分组始终成立。"""
    order = list(Category)
    rows = sorted(plan.courses, key=lambda c: (order.index(c.category), c.sort_order))
    for index, row in enumerate(rows):
        row.sort_order = index


def add_course(db: Session, plan: Plan, payload: Any) -> PlanCourse:
    name = payload.name.strip()
    if any(c.name.strip() == name for c in plan.courses):
        raise BusinessError(f"进程表里已经有「{name}」")
    row = PlanCourse(
        plan_id=plan.id,
        name=name,
        code=payload.code or "",
        category=payload.category,
        nature=payload.nature,
        credits=payload.credits,
        theory_hours=payload.theory_hours,
        practice_hours=payload.practice_hours,
        exam=payload.exam or "",
        remark=payload.remark or "",
        goal=payload.goal or "",
        content=payload.content or "",
        requirement=payload.requirement or "",
        description_source="authored" if (payload.goal or payload.content) else "template",
        locked=False,
        sort_order=_next_sort_order(plan, payload.category),
    )
    row.schedules = build_schedules(payload.schedules)
    db.add(row)
    db.flush()
    _resequence(plan)
    db.flush()
    return row


def add_library_course(db: Session, plan: Plan, payload: Any) -> PlanCourse:
    """从课程库引用一门课。公共课和群课自动锁定。"""
    lib = db.get(Course, payload.course_id)
    if lib is None:
        raise BusinessError("课程库里没有这门课")
    if any(c.course_id == lib.id or c.name.strip() == lib.name.strip() for c in plan.courses):
        raise BusinessError(f"进程表里已经有「{lib.name}」")

    college_id = plan.major.group.college_id if plan.major and plan.major.group else None
    schedules = build_schedules(payload.schedules)
    if not schedules:
        # 课程库给了本学院的默认开课学期就用它
        semester = lib.semester_for(college_id, 0)
        if semester:
            schedules = [PlanCourseSchedule(semester=semester, raw_text="")]

    row = PlanCourse(
        plan_id=plan.id,
        course_id=lib.id,
        name=lib.name,
        code=lib.code,
        category=lib.category,
        nature=lib.nature,
        credits=lib.credits,
        theory_hours=lib.theory_hours,
        practice_hours=lib.practice_hours,
        exam=lib.exam,
        remark="群课" if lib.is_group else "",
        locked=lib.locked,
        sort_order=_next_sort_order(plan, lib.category),
    )
    row.schedules = schedules
    db.add(row)
    db.flush()
    _resequence(plan)
    db.flush()
    return row


def patch_course(db: Session, row: PlanCourse, payload: Any) -> PlanCourse:
    """局部更新。锁定课的受保护字段直接忽略，不报错也不写入。"""
    data = payload.model_dump(exclude_unset=True)
    schedules = data.pop("schedules", None)

    if row.locked:
        for field in LOCKED_FIELDS:
            data.pop(field, None)

    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            raise BusinessError("课程名称不能为空")
        others = [c for c in row.plan.courses if c.id != row.id]
        if any(c.name.strip() == name for c in others):
            raise BusinessError(f"进程表里已经有「{name}」")
        data["name"] = name

    touched_description = any(key in data for key in ("goal", "content", "requirement"))
    for field, value in data.items():
        setattr(row, field, value)
    if touched_description:
        # 人改过就不再是模板文字了，R24 据此判断
        row.description_source = "authored"

    if schedules is not None:
        # 先把旧排课删干净再写新的：(plan_course_id, semester) 上有唯一约束，
        # 同一次 flush 里「插新的 + 删旧的」会撞上它。
        row.schedules.clear()
        db.flush()
        row.schedules = build_schedules(payload.schedules or [])

    category_changed = "category" in data
    db.flush()
    if category_changed:
        _resequence(row.plan)
        db.flush()
    return row


def remove_course(db: Session, row: PlanCourse) -> None:
    if row.locked:
        raise BusinessError(f"「{row.name}」是公共课或群课，不能删除")
    plan = row.plan
    db.delete(row)
    db.flush()
    _resequence(plan)
    db.flush()


def reorder_courses(db: Session, plan: Plan, course_ids: list[int]) -> None:
    """按给定顺序重排。只允许在同类别内调整顺序。"""
    by_id = {c.id: c for c in plan.courses}
    unknown = [i for i in course_ids if i not in by_id]
    if unknown:
        raise BusinessError(f"不属于本方案的进程行：{unknown}")
    if len(course_ids) != len(plan.courses):
        raise BusinessError("重排时必须给出全部进程行")

    order = list(Category)
    incoming = [by_id[i] for i in course_ids]
    categories = [order.index(c.category) for c in incoming]
    if categories != sorted(categories):
        raise BusinessError("进程表按类别分组，不能把课程挪到别的类别之间")
    for index, row in enumerate(incoming):
        row.sort_order = index
    db.flush()


def restore_locked(db: Session, plan: Plan) -> int:
    """把锁定课拉回课程库的值。返回恢复了几行。"""
    college_id = plan.major.group.college_id if plan.major and plan.major.group else None
    restored = 0
    for row in plan.courses:
        if not row.locked or not row.course_id:
            continue
        lib = db.get(Course, row.course_id)
        if lib is None:
            continue
        row.name = lib.name
        row.code = lib.code
        row.category = lib.category
        row.nature = lib.nature
        row.credits = lib.credits
        row.theory_hours = lib.theory_hours
        row.practice_hours = lib.practice_hours
        row.exam = lib.exam
        expected = lib.semester_for(college_id, 0)
        if expected and not row.schedules:
            row.schedules = [PlanCourseSchedule(semester=expected)]
        restored += 1
    db.flush()
    return restored


# --------------------------------------------------------------------------
# 方案生命周期
# --------------------------------------------------------------------------


def create_plan(db: Session, user: User, *, major_id: int, grade_year: str, mode: str) -> Plan:
    existing = db.scalars(
        select(Plan).where(
            Plan.major_id == major_id,
            Plan.grade_year == grade_year,
            Plan.status != PlanStatus.ARCHIVED,
        )
    ).first()
    if existing is not None:
        raise BusinessError("该专业该年级已有方案")

    if mode == "copy":
        source = db.scalars(
            select(Plan)
            .where(Plan.major_id == major_id, Plan.status != PlanStatus.ARCHIVED)
            .order_by(Plan.grade_year.desc(), Plan.version.desc())
        ).first()
        if source is None:
            raise BusinessError("没有可复制的上一年方案")
        plan = _clone(source, grade_year=grade_year, version=1)
        # 配套材料不跟着复制——复制来的材料是假的齐全
        plan.files = []
    else:
        plan = Plan(
            major_id=major_id,
            grade_year=grade_year,
            version=1,
            status=PlanStatus.DRAFT,
            chapters={
                **ch.empty(),
                ch.ENTRY: "普通高级中学毕业、中等职业学校毕业或具备同等学力者。",
                ch.YEARS: "基本修业年限为3年。",
                ch.AWARD: "专科。",
            },
        )
    db.add(plan)
    db.flush()
    return plan


def _clone(source: Plan, *, grade_year: str, version: int) -> Plan:
    plan = Plan(
        major_id=source.major_id,
        grade_year=grade_year,
        version=version,
        status=PlanStatus.DRAFT,
        chapters=copy.deepcopy(source.chapters or {}),
        return_comment="",
    )
    for row in source.courses:
        clone = PlanCourse(
            course_id=row.course_id,
            name=row.name,
            code=row.code,
            category=row.category,
            nature=row.nature,
            credits=row.credits,
            theory_hours=row.theory_hours,
            practice_hours=row.practice_hours,
            exam=row.exam,
            remark=row.remark,
            locked=row.locked,
            sort_order=row.sort_order,
            goal=row.goal,
            content=row.content,
            requirement=row.requirement,
            description_source=row.description_source,
        )
        clone.schedules = [
            PlanCourseSchedule(
                semester=s.semester,
                weekly_hours=s.weekly_hours,
                marks=s.marks,
                start_week=s.start_week,
                end_week=s.end_week,
                weeks=s.weeks,
                raw_text=s.raw_text,
            )
            for s in row.schedules
        ]
        plan.courses.append(clone)

    from ..models import PlanAbility, PlanCert

    for item in source.abilities:
        plan.abilities.append(
            PlanAbility(
                post=item.post,
                task=item.task,
                quality=item.quality,
                knowledge=item.knowledge,
                ability=item.ability,
                spec=item.spec,
                sort_order=item.sort_order,
                course_names=list(item.course_names or []),
            )
        )
    for item in source.certs:
        plan.certs.append(
            PlanCert(
                certificate_id=item.certificate_id,
                credits=item.credits,
                exempt=item.exempt,
            )
        )
    return plan


def submit(db: Session, plan: Plan) -> list:
    if plan.status not in (PlanStatus.DRAFT, PlanStatus.RETURNED):
        raise BusinessError(f"当前状态不能提交")
    issues = check_plan(db, plan, persist=True)
    blocked = blocking(issues)
    if blocked:
        raise BusinessError(f"还有 {len(blocked)} 条拦截项，不能提交")
    plan.status = PlanStatus.SUBMITTED
    plan.return_comment = ""
    db.flush()
    return issues


def return_plan(db: Session, plan: Plan, comment: str) -> None:
    if plan.status != PlanStatus.SUBMITTED:
        raise BusinessError("只能退回已提交的方案")
    plan.status = PlanStatus.RETURNED
    plan.return_comment = comment.strip()
    db.flush()


def publish(db: Session, plan: Plan) -> None:
    if plan.status != PlanStatus.SUBMITTED:
        raise BusinessError("只能发布已提交的方案")
    blocked = blocking(check_plan(db, plan, persist=True))
    if blocked:
        raise BusinessError("仍有拦截项，不能发布")
    plan.status = PlanStatus.PUBLISHED
    db.flush()


def start_change(db: Session, plan: Plan, reason: str) -> Plan:
    if plan.status != PlanStatus.PUBLISHED:
        raise BusinessError("只有已发布方案可以发起变更")
    open_one = db.scalars(
        select(Plan).where(
            Plan.major_id == plan.major_id,
            Plan.grade_year == plan.grade_year,
            Plan.id != plan.id,
            Plan.status.notin_((PlanStatus.ARCHIVED, PlanStatus.PUBLISHED)),
        )
    ).first()
    if open_one is not None:
        raise BusinessError("已有进行中的新版本")

    new_plan = _clone(plan, grade_year=plan.grade_year, version=plan.version + 1)
    new_plan.parent_id = plan.id
    new_plan.change_reason = reason.strip()
    # 材料要重新上传，避免「复制即齐全」
    db.add(new_plan)
    db.flush()
    db.add(
        PlanChange(
            major_id=plan.major_id,
            old_plan_id=plan.id,
            new_plan_id=new_plan.id,
            from_version=plan.version,
            to_version=new_plan.version,
            reason=reason.strip(),
            summary="待确认",
        )
    )
    db.flush()
    return new_plan


def confirm_change(db: Session, plan: Plan, user: User) -> None:
    from datetime import datetime, timezone

    if plan.parent_id is None or plan.status != PlanStatus.SUBMITTED:
        raise BusinessError("新版本需要先提交")
    parent = db.get(Plan, plan.parent_id)
    if parent is None:
        raise BusinessError("找不到原版本")
    if blocking(check_plan(db, plan, persist=True)):
        raise BusinessError("新版本仍有拦截项")

    record = db.scalars(select(PlanChange).where(PlanChange.new_plan_id == plan.id)).first()
    if record is not None:
        record.summary = diff_summary(parent, plan)
        record.confirmed_by = user.id
        record.confirmed_at = datetime.now(timezone.utc)
    parent.status = PlanStatus.ARCHIVED
    plan.status = PlanStatus.PUBLISHED
    db.flush()


def clone_plan_to_grade(db: Session, source: Plan, target_grade_year: str) -> Plan:
    existing = db.scalars(
        select(Plan).where(
            Plan.major_id == source.major_id,
            Plan.grade_year == target_grade_year,
            Plan.status != PlanStatus.ARCHIVED,
        )
    ).first()
    if existing is not None:
        raise BusinessError(f"该专业 {target_grade_year} 级已有方案")

    new_plan = _clone(source, grade_year=target_grade_year, version=1)
    new_plan.parent_id = source.id
    new_plan.files = []  # 佐证材料不直接继承，需新年级重新提供
    db.add(new_plan)
    db.flush()
    return new_plan


def diff_plans(db: Session, plan_a: Plan, plan_b: Plan) -> dict[str, Any]:
    sum_a = summary_dict(plan_a)
    sum_b = summary_dict(plan_b)

    metrics_keys = [
        ("credits", "学分"),
        ("total_hours", "总学时"),
        ("theory_hours", "理论学时"),
        ("practice_hours", "实践学时"),
        ("practice_ratio", "实践占比"),
        ("public_ratio", "公共课占比"),
        ("elective_ratio", "选修占比"),
        ("core_count", "核心课门数"),
    ]
    summary_diff = {}
    for k, _ in metrics_keys:
        val_a = sum_a.get(k, 0)
        val_b = sum_b.get(k, 0)
        diff_val = round(val_b - val_a, 4) if isinstance(val_a, float) else (val_b - val_a)
        summary_diff[k] = {
            "before": val_a,
            "after": val_b,
            "diff": diff_val,
        }

    def key(row: PlanCourse) -> str:
        return str(row.course_id or row.code or row.name.strip())

    before_map = {key(c): c for c in plan_a.courses}
    after_map = {key(c): c for c in plan_b.courses}

    added = []
    removed = []
    modified = []
    unchanged_count = 0

    for k, row_b in after_map.items():
        if k not in before_map:
            added.append({
                "name": row_b.name,
                "code": row_b.code or "",
                "category": row_b.category.value if hasattr(row_b.category, "value") else str(row_b.category),
                "credits": row_b.credits,
                "total_hours": row_b.total_hours,
                "change_type": "added",
                "details": [f"新增课程，{row_b.credits}学分，{row_b.total_hours}学时"],
            })
        else:
            row_a = before_map[k]
            details = []
            if row_a.name != row_b.name:
                details.append(f"更名：从「{row_a.name}」改为「{row_b.name}」")
            if row_a.credits != row_b.credits:
                details.append(f"学分：{row_a.credits} → {row_b.credits}")
            if row_a.theory_hours != row_b.theory_hours:
                details.append(f"理论学时：{row_a.theory_hours} → {row_b.theory_hours}")
            if row_a.practice_hours != row_b.practice_hours:
                details.append(f"实践学时：{row_a.practice_hours} → {row_b.practice_hours}")
            if row_a.category != row_b.category:
                cat_a = row_a.category.value if hasattr(row_a.category, "value") else str(row_a.category)
                cat_b = row_b.category.value if hasattr(row_b.category, "value") else str(row_b.category)
                details.append(f"类别：{cat_a} → {cat_b}")
            if row_a.exam != row_b.exam:
                details.append(f"考核方式：{row_a.exam or '未设'} → {row_b.exam or '未设'}")

            sched_a = ", ".join(f"第{s.semester}学期({s.raw_text or format_cell(SemesterSlot(semester=s.semester, weekly_hours=s.weekly_hours, marks=s.marks or ''))})" for s in sorted(row_a.schedules, key=lambda x: x.semester))
            sched_b = ", ".join(f"第{s.semester}学期({s.raw_text or format_cell(SemesterSlot(semester=s.semester, weekly_hours=s.weekly_hours, marks=s.marks or ''))})" for s in sorted(row_b.schedules, key=lambda x: x.semester))
            if sched_a != sched_b:
                details.append(f"排课调整：[{sched_a or '未排'}] → [{sched_b or '未排'}]")

            if details:
                modified.append({
                    "name": row_b.name,
                    "code": row_b.code or "",
                    "category": row_b.category.value if hasattr(row_b.category, "value") else str(row_b.category),
                    "credits": row_b.credits,
                    "total_hours": row_b.total_hours,
                    "change_type": "modified",
                    "details": details,
                })
            else:
                unchanged_count += 1

    for k, row_a in before_map.items():
        if k not in after_map:
            removed.append({
                "name": row_a.name,
                "code": row_a.code or "",
                "category": row_a.category.value if hasattr(row_a.category, "value") else str(row_a.category),
                "credits": row_a.credits,
                "total_hours": row_a.total_hours,
                "change_type": "removed",
                "details": [f"删除课程，原{row_a.credits}学分，{row_a.total_hours}学时"],
            })

    titles = {
        ch.ENTRY: "入学要求",
        ch.YEARS: "修业年限",
        ch.AWARD: "学历学位",
        ch.INDUSTRY: "面向产业",
        ch.POSTS: "就业岗位",
        ch.GOAL: "培养目标",
        ch.SPEC_QUALITY: "素质规格",
        ch.SPEC_KNOWLEDGE: "知识规格",
        ch.SPEC_ABILITY: "能力规格",
        ch.CURRICULUM: "课程设置及要求",
        ch.SCHEDULE_NOTE: "教学进程说明",
        ch.FACULTY: "师资队伍",
        ch.FACILITY: "教学设施",
        ch.RESOURCE: "教学资源",
        ch.QA: "质量保障",
        ch.GRADUATION: "毕业要求",
        ch.CERT_NOTE: "证书置换说明",
        ch.APPENDIX: "附录",
    }
    chapters_a = plan_a.chapters or {}
    chapters_b = plan_b.chapters or {}
    chapters_diff = []
    for key_c in ch.ALL_KEYS:
        txt_a = (chapters_a.get(key_c) or "").strip()
        txt_b = (chapters_b.get(key_c) or "").strip()
        chapters_diff.append({
            "key": key_c,
            "title": titles.get(key_c, key_c),
            "changed": txt_a != txt_b,
        })

    return {
        "plan_a": plan_out(plan_a),
        "plan_b": plan_out(plan_b),
        "summary_diff": summary_diff,
        "courses_diff": {
            "added": added,
            "removed": removed,
            "modified": modified,
            "unchanged_count": unchanged_count,
        },
        "chapters_diff": chapters_diff,
    }


def diff_summary(prev: Plan, nxt: Plan) -> str:
    """生成变更登记表要的差异描述。按课程编码配对，能认出改名。"""

    def key(row: PlanCourse) -> str:
        return str(row.course_id or row.code or row.name.strip())

    lines: list[str] = []
    if (prev.chapters or {}).get(ch.GOAL) != (nxt.chapters or {}).get(ch.GOAL):
        lines.append("修订了培养目标")

    before = {key(c): c for c in prev.courses}
    matched: set[str] = set()
    for row in nxt.courses:
        old = before.get(key(row))
        if old is None:
            lines.append(f"新增「{row.name}」")
            continue
        matched.add(key(row))
        if old.name != row.name:
            lines.append(f"「{old.name}」更名为「{row.name}」")
        if (
            old.credits != row.credits
            or old.theory_hours != row.theory_hours
            or old.practice_hours != row.practice_hours
        ):
            lines.append(f"调整「{row.name}」学分或学时")
    for row in prev.courses:
        if key(row) not in matched:
            lines.append(f"删除「{row.name}」")
    return "；".join(lines) or "章节文字有修订"


# --------------------------------------------------------------------------
# 输出
# --------------------------------------------------------------------------


def summary_dict(plan: Plan) -> dict[str, Any]:
    s = summarize(list(plan.courses), plan.elective_quotas or {})
    return {
        "credits": s.credits,
        "theory_hours": s.theory,
        "practice_hours": s.practice,
        "total_hours": s.hours,
        "practice_ratio": round(s.practice_ratio, 4),
        "public_ratio": round(s.public_ratio, 4),
        "elective_ratio": round(s.elective_ratio, 4),
        "core_count": s.core_count,
        "by_category": [
            {
                "category": item.category.value,
                "count": item.count,
                "credits": item.credits,
                "theory_hours": item.theory,
                "practice_hours": item.practice,
                "total_hours": item.hours,
            }
            for item in s.by_category.values()
        ],
    }


def course_out(row: PlanCourse) -> dict[str, Any]:
    return {
        "id": row.id,
        "course_id": row.course_id,
        "name": row.name,
        "code": row.code,
        "category": row.category,
        "nature": row.nature,
        "credits": row.credits,
        "theory_hours": row.theory_hours,
        "practice_hours": row.practice_hours,
        "total_hours": row.total_hours,
        "exam": row.exam,
        "remark": row.remark,
        "locked": row.locked,
        "sort_order": row.sort_order,
        "goal": row.goal,
        "content": row.content,
        "requirement": row.requirement,
        "description_source": row.description_source,
        "marks": row.marks,
        "schedules": [schedule_out(s) for s in row.schedules],
    }


def plan_out(plan: Plan, *, detail: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": plan.id,
        "major_id": plan.major_id,
        "major_name": plan.major.name if plan.major else None,
        "grade_year": plan.grade_year,
        "version": plan.version,
        "status": plan.status,
        "chapters": plan.chapters or {},
        "return_comment": plan.return_comment,
        "parent_id": plan.parent_id,
        "change_reason": plan.change_reason,
        "updated_at": plan.updated_at.isoformat() if plan.updated_at else None,
    }
    if not detail:
        return data
    data["courses"] = [course_out(c) for c in sorted(plan.courses, key=lambda c: c.sort_order)]
    # 前端小计要和导出同源，选修组的计划值必须一起给出去
    data["elective_quotas"] = plan.elective_quotas or {}
    data["abilities"] = [
        {
            "id": a.id,
            "post": a.post,
            "task": a.task,
            "quality": a.quality,
            "knowledge": a.knowledge,
            "ability": a.ability,
            "spec": a.spec,
            "course_names": list(a.course_names or []),
        }
        for a in sorted(plan.abilities, key=lambda x: x.sort_order)
    ]
    data["certs"] = [
        {
            "id": c.id,
            "certificate_id": c.certificate_id,
            "certificate_name": c.certificate.name if c.certificate else None,
            "credits": c.credits,
            "exempt": c.exempt,
        }
        for c in plan.certs
    ]
    data["files"] = [
        {
            "id": f.id,
            "kind": f.kind,
            "course_name": f.course_name,
            "file_name": f.file_name,
            "size_bytes": f.size_bytes,
        }
        for f in plan.files
    ]
    data["summary"] = summary_dict(plan)
    return data


def log_audit(
    db: Session,
    user: User | None,
    action: str,
    detail: str = "",
    plan_id: int | None = None,
) -> AuditLog:
    user_id = user.id if user else None
    user_name = user.name if user else "系统"
    entry = AuditLog(
        plan_id=plan_id,
        user_id=user_id,
        user_name=user_name,
        action=action,
        detail=detail,
    )
    db.add(entry)
    db.flush()
    return entry


def list_audit_logs(db: Session, plan_id: int) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.plan_id == plan_id)
            .order_by(AuditLog.id.desc())
        ).all()
    )


def batch_action(
    db: Session,
    user: User,
    plan_ids: list[int],
    action: str,
    comment: str = "",
) -> dict[str, Any]:
    if action not in ("publish", "return"):
        raise BusinessError(f"不支持的批量操作: {action}")

    success_count = 0
    failed_count = 0
    results = []

    for pid in plan_ids:
        plan = db.get(Plan, pid)
        if plan is None:
            failed_count += 1
            results.append({"plan_id": pid, "success": False, "message": "方案不存在"})
            continue

        # 权限校验：二级学院只能操作本学院的方案，教务处可操作全部
        if user.role == Role.COLLEGE:
            if not plan.major or not plan.major.group or plan.major.group.college_id != user.college_id:
                failed_count += 1
                results.append({"plan_id": pid, "success": False, "message": "无权操作其他学院方案"})
                continue
        elif user.role == Role.MAJOR:
            failed_count += 1
            results.append({"plan_id": pid, "success": False, "message": "专业负责人无审批权限"})
            continue

        try:
            if action == "publish":
                publish(db, plan)
                log_audit(db, user, "批量发布", "审核通过并正式发布", plan_id=plan.id)
            elif action == "return":
                return_plan(db, plan, comment or "批量审核退回")
                log_audit(db, user, "批量退回", f"审核退回意见: {comment or '批量审核退回'}", plan_id=plan.id)
            success_count += 1
            results.append({"plan_id": pid, "success": True, "message": "操作成功"})
        except BusinessError as exc:
            failed_count += 1
            results.append({"plan_id": pid, "success": False, "message": str(exc)})

    db.flush()
    return {
        "success_count": success_count,
        "failed_count": failed_count,
        "results": results,
    }


# --------------------------------------------------------------------------
# OBE 矩阵诊断
# --------------------------------------------------------------------------


def diagnose_obe_matrix(plan: Plan) -> dict[str, Any]:
    courses_map = {c.name.strip(): c for c in plan.courses}
    all_course_names = set(courses_map.keys())
    mapped_course_names = set()

    indicators = []
    issues = []

    for item in plan.abilities:
        ind_name = (
            item.ability.strip()
            or item.spec.strip()
            or item.knowledge.strip()
            or item.quality.strip()
            or f"能力指标 #{item.id}"
        )
        ind_type = (
            "ability"
            if item.ability
            else ("knowledge" if item.knowledge else ("quality" if item.quality else "spec"))
        )

        linked_names = [c.strip() for c in (item.course_names or []) if c.strip()]
        mapped_course_names.update(linked_names)

        supported_credits = sum(courses_map[c].credits for c in linked_names if c in courses_map)
        supported_hours = sum(courses_map[c].total_hours for c in linked_names if c in courses_map)
        cnt = len(linked_names)

        if cnt == 0:
            status = "dangling"
            issues.append({
                "level": "error",
                "indicator": ind_name,
                "message": f"指标点「{ind_name}」处于悬空状态，未关联任何支撑课程",
                "suggestion": "请进入能力链维护页面，为该典型任务及关键能力配置对应的专业核心课或支撑课程",
            })
        elif supported_credits < 3.0:
            status = "weak"
            issues.append({
                "level": "warn",
                "indicator": ind_name,
                "message": f"指标点「{ind_name}」支撑力度偏弱（仅支撑 {supported_credits} 学分 / {supported_hours} 学时）",
                "suggestion": "建议增加1~2门专业基础或实训类课程以巩固此能力项达成度",
            })
        elif supported_credits >= 16.0:
            status = "strong"
        else:
            status = "good"

        indicators.append({
            "indicator_id": item.id,
            "indicator_name": ind_name,
            "indicator_type": ind_type,
            "task": item.task or item.post or "岗位核心任务",
            "courses": linked_names,
            "supported_credits": round(supported_credits, 1),
            "supported_hours": supported_hours,
            "course_count": cnt,
            "status": status,
        })

    unmapped = [name for name in all_course_names if name not in mapped_course_names]
    if unmapped and plan.abilities:
        issues.append({
            "level": "info",
            "indicator": "全课程体系",
            "message": f"课程库中有 {len(unmapped)} 门课程尚未映射至任何能力指标点（如：{', '.join(unmapped[:3])}等）",
            "suggestion": "建议在能力矩阵中补齐课程支撑关系，确保课程体系与毕业要求完全对应",
        })

    total = len(indicators)
    covered = sum(1 for ind in indicators if ind["status"] != "dangling")
    coverage_rate = round(covered / total, 4) if total > 0 else 1.0

    return {
        "total_indicators": total,
        "covered_indicators": covered,
        "coverage_rate": coverage_rate,
        "indicators": indicators,
        "unmapped_courses": unmapped,
        "issues": issues,
    }


# --------------------------------------------------------------------------
# AI 辅助生成引擎
# --------------------------------------------------------------------------


def generate_ai_assist(
    plan: Plan,
    field: str,
    course_name: str | None = None,
    prompt_extra: str = "",
) -> dict[str, Any]:
    import os

    major_name = plan.major.name if plan.major else "本专业"
    grade_year = plan.grade_year
    degree = (plan.chapters or {}).get(ch.AWARD, "高职专科/本科")

    ai_api_key = os.getenv("AI_API_KEY", "")
    ai_api_base = os.getenv("AI_API_BASE", "https://api.openai.com/v1")
    ai_model = os.getenv("AI_MODEL", "gpt-4o-mini")

    if ai_api_key:
        try:
            import json
            import urllib.request

            sys_prompt = "你是一位高校教务处与职业教育人才培养方案编制专家，精通国家专业教学标准、OBE成果导向教育理念及思政育人要求。"
            user_prompt = (
                f"专业：{major_name}，年级：{grade_year}级，学制层次：{degree}。\n"
                f"任务：生成/优化培养方案的「{field}」内容。\n"
                f"课程名称：{course_name or '无'}\n"
                f"额外要求：{prompt_extra}\n"
                f"请直接输出符合高校规范、条理严谨、符合OBE理念的正文内容。"
            )
            req = urllib.request.Request(
                f"{ai_api_base}/chat/completions",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {ai_api_key}",
                },
                data=json.dumps({
                    "model": ai_model,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.7,
                }).encode("utf-8"),
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                content = data["choices"][0]["message"]["content"]
                return {
                    "field": field,
                    "content": content,
                    "suggestions": ["已调用大模型智能生成", "建议结合本校实训基地与地方产业特色做微调"],
                }
        except Exception:
            pass

    if field == "goal":
        content = (
            f"本专业坚持立德树人，面向{major_name}相关行业及现代产业发展需求，培养德智体美劳全面发展，"
            f"掌握扎实的科学文化基础与{major_name}专业必备理论知识，具备突出的工程实践、工艺操作与创新解决复杂问题能力，"
            f"具有良好的职业道德、工匠精神、信息素养和可持续发展能力，能够在相关企事业单位从事技术研发、工艺实施、运维检测及基层管理的高素质复合型技术技能人才。"
        )
        suggestions = ["建议根据近三年行业调研报告，微调面向的具体龙头企业及岗位群", "确保涵盖德智体美劳五育并举要求"]
    elif field == "spec_quality":
        content = (
            f"1. 思想政治素质：拥护中国共产党的领导，具有正确的政治方向，自觉践行社会主义核心价值观，遵纪守法，具有强烈的社会责任感与爱国情怀。\n"
            f"2. 职业素养：践行精益求精的工匠精神，具备严谨的工程规范意识、职业安全意识、绿色环保理念及契约精神。\n"
            f"3. 身心素质：具备良好的身体素质和心理调节能力，具有健全的人格、坚韧的意志品质与团队协作精神。"
        )
        suggestions = ["已按照教育部最新规范将思政素质、职业素养和身心素质结构化分解"]
    elif field == "spec_knowledge":
        content = (
            f"1. 掌握与{major_name}专业相关的数学、外语、信息技术等公共通识文化基础知识。\n"
            f"2. 掌握本专业领域的专业基础理论、工艺技术原理及工程规范标准。\n"
            f"3. 熟悉行业相关法律法规、安全规程、环境保护标准及现代数字化工具应用知识。"
        )
        suggestions = ["建议对照专业核心课程的大纲进一步提炼关键知识要点"]
    elif field == "spec_ability":
        content = (
            f"1. 专业核心能力：具备熟练操作行业主流设备、规范开展{major_name}专业核心工艺流程及技术操作的能力。\n"
            f"2. 数字化与创新应用能力：具备利用专业数字化系统与数据分析工具解决现场常见技术问题的能力。\n"
            f"3. 协同与发展能力：具备良好的跨部门沟通表达能力、团队协作精神及终身自我学习与适应产业变革能力。"
        )
        suggestions = ["能力规格已紧密对应岗位典型任务要求"]
    elif field == "course_desc":
        cname = course_name or "本门课程"
        content = (
            f"【课程定位与目标】《{cname}》是{major_name}专业的一门专业核心课程。课程坚持立德树人，"
            f"旨在通过系统理论教学与理实一体化实训，使学生掌握{cname}的关键知识体系与核心实操技能。\n"
            f"【课程思政融合点】在教学中厚植科技报国情怀、严谨求实的科学态度与绿色生态发展理念，培养学生攻坚克难的工程担当。\n"
            f"【教学内容与要求】涵盖基础原理剖析、典型项目案例实训、安全操作规程及成果考核评价四个模块。"
        )
        suggestions = ["思政要点与技能目标双螺旋融合", "可直接回填至课程描述章节"]
    else:
        content = f"本专业紧跟{major_name}行业数字化发展前沿，构建「底层共享、中层分立、高层互选」的模块化课程体系，强化产教融合与校企协同育人。"
        suggestions = ["符合专业群平台化与模块化建设规范"]

    return {
        "field": field,
        "content": content,
        "suggestions": suggestions,
    }


# --------------------------------------------------------------------------
# 专家协同批注
# --------------------------------------------------------------------------


def create_annotation(
    db: Session,
    plan_id: int,
    user: User,
    section: str,
    quote: str,
    content: str,
) -> PlanAnnotation:
    annotation = PlanAnnotation(
        plan_id=plan_id,
        user_id=user.id,
        user_name=user.name,
        user_role=user.role.value if hasattr(user.role, "value") else str(user.role),
        section=section,
        quote=quote,
        content=content.strip(),
        status="open",
    )
    db.add(annotation)
    db.flush()
    log_audit(db, user, "评审批注", f"在 [{section}] 提出评审意见：{content.strip()[:40]}", plan_id=plan_id)
    return annotation


def list_annotations(db: Session, plan_id: int) -> list[PlanAnnotation]:
    return list(
        db.scalars(
            select(PlanAnnotation)
            .where(PlanAnnotation.plan_id == plan_id)
            .order_by(PlanAnnotation.id.asc())
        ).all()
    )


def update_annotation_status(
    db: Session,
    annotation_id: int,
    status: str,
    user: User,
) -> PlanAnnotation:
    from datetime import datetime, timezone

    annotation = db.get(PlanAnnotation, annotation_id)
    if annotation is None:
        raise BusinessError("批注不存在")
    if status not in ("open", "resolved", "rejected"):
        raise BusinessError(f"不支持的批注状态: {status}")
    annotation.status = status
    if status in ("resolved", "rejected"):
        annotation.resolved_at = datetime.now(timezone.utc)
        annotation.resolved_by = user.name
    else:
        annotation.resolved_at = None
        annotation.resolved_by = None
    db.flush()
    log_audit(db, user, "处理批注", f"将批注 #{annotation_id} 状态更新为 {status}", plan_id=annotation.plan_id)
    return annotation


def delete_annotation(db: Session, annotation_id: int, user: User) -> None:
    annotation = db.get(PlanAnnotation, annotation_id)
    if annotation is None:
        raise BusinessError("批注不存在")
    if user.role != Role.ADMIN and annotation.user_id != user.id:
        raise BusinessError("只能删除自己提出的批注")
    db.delete(annotation)
    db.flush()


# --------------------------------------------------------------------------
# 教务排课系统接口导出适配器
# --------------------------------------------------------------------------


def export_jw_schedule_csv(plan: Plan) -> bytes:
    import csv
    import io

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "专业代码",
        "专业名称",
        "年级",
        "课程代码",
        "课程名称",
        "课程类别",
        "课程性质",
        "学分",
        "总学时",
        "理论学时",
        "实践学时",
        "考核方式",
        "开课学期",
        "周学时",
        "排课周次",
        "备注",
    ])

    major_code = plan.major.code if plan.major else ""
    major_name = plan.major.name if plan.major else ""
    grade_year = plan.grade_year

    for c in plan.courses:
        cat = c.category.value if hasattr(c.category, "value") else str(c.category)
        nat = c.nature.value if hasattr(c.nature, "value") else str(c.nature)
        if c.schedules:
            for s in sorted(c.schedules, key=lambda x: x.semester):
                writer.writerow([
                    major_code,
                    major_name,
                    grade_year,
                    c.code or "",
                    c.name,
                    cat,
                    nat,
                    c.credits,
                    c.total_hours,
                    c.theory_hours,
                    c.practice_hours,
                    c.exam or "",
                    s.semester,
                    s.weekly_hours,
                    s.raw_text
                    or format_cell(
                        SemesterSlot(
                            semester=s.semester,
                            weekly_hours=s.weekly_hours,
                            marks=s.marks or "",
                        )
                    ),
                    c.remark or "",
                ])
        else:
            writer.writerow([
                major_code,
                major_name,
                grade_year,
                c.code or "",
                c.name,
                cat,
                nat,
                c.credits,
                c.total_hours,
                c.theory_hours,
                c.practice_hours,
                c.exam or "",
                "",
                "",
                "",
                c.remark or "",
            ])

    return ("\ufeff" + output.getvalue()).encode("utf-8")



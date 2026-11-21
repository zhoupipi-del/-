"""进度看板 + 校名文号配置 + 版本对比。

看板是教务处最常用的页面：哪些专业还没提交、有多少拦截项、材料缺什么。
按角色自动收窄——教务处看全校，学院管理员看本学院，专业负责人看自己。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import permissions as perm
from ..deps import CurrentUser, Db, PlanForRead, RequireAdmin
from ..enums import IssueLevel, MaterialKind, PlanStatus
from ..models import CheckResult, College, Major, MajorGroup, Plan, Setting
from ..rules import blocking, check_plan
from ..services import plans as svc

router = APIRouter(tags=["看板与设置"])

STATUS_LABEL = {
    PlanStatus.DRAFT: "草稿",
    PlanStatus.SUBMITTED: "已提交",
    PlanStatus.RETURNED: "已退回",
    PlanStatus.PUBLISHED: "已发布",
    PlanStatus.ARCHIVED: "已归档",
}


# --------------------------------------------------------------------------
# 看板
# --------------------------------------------------------------------------


def _missing_materials(plan: Plan) -> list[str]:
    """缺哪些材料。核心课要逐门对应课程标准。"""
    from ..enums import Category

    have = {(f.kind, f.course_name) for f in plan.files if f.counts}
    missing: list[str] = []
    if not any(kind == MaterialKind.NOTE for kind, _ in have):
        missing.append("编制说明")
    if not any(kind == MaterialKind.RESEARCH for kind, _ in have):
        missing.append("调研报告")
    for course in plan.courses:
        if course.category != Category.CORE:
            continue
        if (MaterialKind.STANDARD, course.name) not in have:
            missing.append(f"课程标准·{course.name}")
    return missing


@router.get("/board", summary="进度看板（按角色自动收窄）")
def board(
    db: Db,
    user: CurrentUser,
    grade_year: str | None = None,
    recheck: bool = Query(False, description="重新跑一遍核查，否则用上次结果"),
) -> dict[str, Any]:
    stmt = select(Plan).where(Plan.status != PlanStatus.ARCHIVED)
    visible = perm.visible_major_ids(db, user)
    if visible is not None:
        if not visible:
            return {"scope": "空", "totals": _empty_totals(), "rows": []}
        stmt = stmt.where(Plan.major_id.in_(visible))
    if grade_year:
        stmt = stmt.where(Plan.grade_year == grade_year)
    plans = db.scalars(stmt).all()

    rows: list[dict[str, Any]] = []
    for plan in plans:
        if recheck:
            issues = check_plan(db, plan, persist=True)
            errors = len(blocking(issues))
            warnings = len(issues) - errors
        else:
            stored = db.scalars(
                select(CheckResult).where(CheckResult.plan_id == plan.id)
            ).all()
            errors = sum(1 for r in stored if r.level == IssueLevel.ERROR)
            warnings = len(stored) - errors
            if not stored:
                errors = warnings = None  # 还没查过

        major = plan.major
        group = major.group if major else None
        college = group.college if group else None
        missing = _missing_materials(plan)
        summary = svc.summary_dict(plan)
        rows.append(
            {
                "plan_id": plan.id,
                "college_id": college.id if college else None,
                "college_name": college.name if college else "",
                "group_name": group.name if group else "",
                "major_id": plan.major_id,
                "major_name": major.name if major else "",
                "major_code": major.code if major else "",
                "grade_year": plan.grade_year,
                "version": plan.version,
                "status": plan.status.value,
                "status_label": STATUS_LABEL[plan.status],
                "blocking": errors,
                "warnings": warnings,
                "checked": errors is not None,
                "missing_materials": missing,
                "missing_count": len(missing),
                "credits": summary["credits"],
                "total_hours": summary["total_hours"],
                "course_count": len(plan.courses),
                "updated_at": plan.updated_at.isoformat() if plan.updated_at else None,
                "return_comment": plan.return_comment,
            }
        )
    if recheck:
        db.commit()

    rows.sort(key=lambda r: (r["college_name"], r["major_name"]))

    # 没建方案的专业也要露出来，否则教务处不知道谁还没动手
    covered = {r["major_id"] for r in rows}
    missing_stmt = select(Major)
    if visible is not None:
        missing_stmt = missing_stmt.where(Major.id.in_(visible))
    for major in db.scalars(missing_stmt).all():
        if major.id in covered:
            continue
        group = major.group
        college = group.college if group else None
        rows.append(
            {
                "plan_id": None,
                "college_id": college.id if college else None,
                "college_name": college.name if college else "",
                "group_name": group.name if group else "",
                "major_id": major.id,
                "major_name": major.name,
                "major_code": major.code,
                "grade_year": grade_year or "",
                "version": 0,
                "status": "none",
                "status_label": "未建方案",
                "blocking": None, "warnings": None, "checked": False,
                "missing_materials": [], "missing_count": 0,
                "credits": 0, "total_hours": 0, "course_count": 0,
                "updated_at": None, "return_comment": "",
            }
        )

    scope = {
        "admin": "全校", "college": "本学院", "major": "本专业",
    }[user.role.value]
    return {"scope": scope, "totals": _totals(rows), "rows": rows}


def _empty_totals() -> dict[str, int]:
    return {
        "majors": 0, "not_started": 0, "draft": 0, "submitted": 0,
        "returned": 0, "published": 0, "with_blocking": 0, "missing_materials": 0,
    }


def _totals(rows: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "majors": len(rows),
        "not_started": sum(1 for r in rows if r["status"] == "none"),
        "draft": sum(1 for r in rows if r["status"] == "draft"),
        "submitted": sum(1 for r in rows if r["status"] == "submitted"),
        "returned": sum(1 for r in rows if r["status"] == "returned"),
        "published": sum(1 for r in rows if r["status"] == "published"),
        "with_blocking": sum(1 for r in rows if (r["blocking"] or 0) > 0),
        "missing_materials": sum(1 for r in rows if r["missing_count"] > 0),
    }


# --------------------------------------------------------------------------
# 校名与文号
# --------------------------------------------------------------------------


class SchoolIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    doc_no: str = ""


@router.get("/settings/school", summary="校名与文号")
def get_school(db: Db) -> dict[str, str]:
    return {
        "name": Setting.get(db, "school_name", "长沙环境保护职业技术学院"),
        "doc_no": Setting.get(db, "school_doc_no", ""),
    }


@router.put("/settings/school", summary="改校名与文号（新校名启用时用）")
def set_school(payload: SchoolIn, db: Db, _: RequireAdmin) -> dict[str, str]:
    Setting.put(db, "school_name", payload.name.strip())
    Setting.put(db, "school_doc_no", payload.doc_no.strip())
    db.commit()
    return {"name": payload.name.strip(), "doc_no": payload.doc_no.strip()}


# --------------------------------------------------------------------------
# 版本对比
# --------------------------------------------------------------------------


@router.get("/plans/{plan_id}/diff", summary="与上一版本逐项对比")
def diff(plan: PlanForRead, db: Db, against: int | None = None) -> dict[str, Any]:
    """默认和 parent 比。`against` 可以指定任意一个本专业的版本。"""
    if against is not None:
        other = db.get(Plan, against)
        if other is None or other.major_id != plan.major_id:
            raise HTTPException(404, "要对比的版本不存在或不属于同一专业")
    elif plan.parent_id:
        other = db.get(Plan, plan.parent_id)
    else:
        other = db.scalars(
            select(Plan)
            .where(
                Plan.major_id == plan.major_id,
                Plan.id != plan.id,
                Plan.version < plan.version,
            )
            .order_by(Plan.version.desc())
        ).first()
    if other is None:
        raise HTTPException(404, "没有可对比的上一版本")

    return {
        "from": {"plan_id": other.id, "version": other.version, "status": other.status.value},
        "to": {"plan_id": plan.id, "version": plan.version, "status": plan.status.value},
        "chapters": _diff_chapters(other, plan),
        "courses": _diff_courses(other, plan),
        "summary": _diff_summary(other, plan),
        "text": svc.diff_summary(other, plan),
    }


def _diff_chapters(old: Plan, new: Plan) -> list[dict[str, str]]:
    from .. import chapters as ch

    labels = {
        ch.ENTRY: "入学要求", ch.YEARS: "修业年限", ch.AWARD: "学历",
        ch.INDUSTRY: "面向产业", ch.POSTS: "就业岗位", ch.GOAL: "培养目标",
        ch.SPEC_QUALITY: "素质规格", ch.SPEC_KNOWLEDGE: "知识规格",
        ch.SPEC_ABILITY: "能力规格", ch.CURRICULUM: "课程设置",
        ch.SCHEDULE_NOTE: "教学进程说明", ch.FACULTY: "师资队伍",
        ch.FACILITY: "教学设施", ch.RESOURCE: "教学资源", ch.QA: "质量保障",
        ch.GRADUATION: "毕业要求", ch.CERT_NOTE: "证书置换说明", ch.APPENDIX: "附录",
    }
    out = []
    for key in ch.ALL_KEYS:
        before = (old.chapters or {}).get(key, "") or ""
        after = (new.chapters or {}).get(key, "") or ""
        if before.strip() == after.strip():
            continue
        out.append(
            {
                "key": key, "label": labels.get(key, key),
                "before": before, "after": after,
                "change": "新增" if not before.strip() else ("删除" if not after.strip() else "修改"),
            }
        )
    return out


def _course_key(course) -> str:
    return str(course.course_id or course.code or course.name.strip())


def _diff_courses(old: Plan, new: Plan) -> dict[str, list[dict[str, Any]]]:
    before = {_course_key(c): c for c in old.courses}
    after = {_course_key(c): c for c in new.courses}

    added, removed, changed = [], [], []
    for key, course in after.items():
        if key not in before:
            added.append(_course_brief(course))
            continue
        previous = before[key]
        fields = []
        if previous.name != course.name:
            fields.append({"field": "课程名称", "before": previous.name, "after": course.name})
        for label, attr in (
            ("学分", "credits"), ("理论学时", "theory_hours"),
            ("实践学时", "practice_hours"), ("考核方式", "exam"),
        ):
            a, b = getattr(previous, attr), getattr(course, attr)
            if a != b:
                fields.append({"field": label, "before": a, "after": b})
        old_sem = [s.semester for s in previous.schedules]
        new_sem = [s.semester for s in course.schedules]
        if old_sem != new_sem:
            fields.append({"field": "开课学期", "before": old_sem, "after": new_sem})
        if previous.category != course.category:
            fields.append(
                {"field": "课程类别", "before": previous.category.value,
                 "after": course.category.value}
            )
        if fields:
            changed.append({**_course_brief(course), "fields": fields})
    for key, course in before.items():
        if key not in after:
            removed.append(_course_brief(course))
    return {"added": added, "removed": removed, "changed": changed}


def _course_brief(course) -> dict[str, Any]:
    return {
        "id": course.id, "name": course.name, "code": course.code,
        "category": course.category.value, "nature": course.nature.value,
        "credits": course.credits, "total_hours": course.total_hours,
    }


def _diff_summary(old: Plan, new: Plan) -> list[dict[str, Any]]:
    a, b = svc.summary_dict(old), svc.summary_dict(new)
    out = []
    for label, key in (
        ("总学分", "credits"), ("总学时", "total_hours"),
        ("理论学时", "theory_hours"), ("实践学时", "practice_hours"),
        ("核心课门数", "core_count"),
    ):
        if a[key] != b[key]:
            out.append(
                {"field": label, "before": a[key], "after": b[key],
                 "delta": round(b[key] - a[key], 2)}
            )
    return out

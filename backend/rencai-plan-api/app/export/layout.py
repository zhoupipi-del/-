"""附表1 的行布局。

分组方式照抄真实样本（环境监测技术 420801）附表1 的行顺序::

    公共基础 / 必修                      课程行…  小计
    公共基础 / 选修（不少于N学分）         课程行…  小计
    公共基础 / 合计
    专业课程 / 专业基础课（必修）          课程行…  合计
    专业课程 / 专业核心课（必修）          课程行…  合计
    专业课程 / 专业拓展课（必修）          课程行…
    专业课程 / 专业拓展课（选修、不少于N学分） 课程行…  合计
    周学时数
    （空）  / 必修                       毕业设计、岗位实习  合计
    总计
    所占百分比

「课程类别」和「课程性质」两列在组内纵向合并，所以这里要给出每行属于
哪一组，由 exporter 负责设 vMerge。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from ..enums import Category, Nature
from ..models import PlanCourse
from ..schedule import SemesterSlot, format_cell

SEMESTER_COUNT = 6


class RowKind(str, Enum):
    COURSE = "course"
    SUBTOTAL = "subtotal"  # 小计
    TOTAL = "total"  # 合计
    WEEKLY = "weekly"  # 周学时数
    GRAND = "grand"  # 总计
    PERCENT = "percent"  # 所占百分比


@dataclass
class SheetRow:
    """附表1 的一行（16 列）。"""

    kind: RowKind
    category: str = ""
    nature: str = ""
    code: str = ""
    name: str = ""
    credits: str = ""
    total_hours: str = ""
    theory_hours: str = ""
    practice_hours: str = ""
    exam: str = ""
    semesters: list[str] = field(default_factory=lambda: [""] * SEMESTER_COUNT)
    remark: str = ""
    #: 分组键，相同的连续行在「课程类别」「课程性质」列上纵向合并
    category_group: str = ""
    nature_group: str = ""


def _num(value: float) -> str:
    if value is None:
        return ""
    return str(int(value)) if float(value).is_integer() else str(round(float(value), 2))


def _semester_cells(course: PlanCourse) -> list[str]:
    cells = [""] * SEMESTER_COUNT
    for item in course.schedules:
        if not 1 <= item.semester <= SEMESTER_COUNT:
            continue
        cells[item.semester - 1] = format_cell(
            SemesterSlot(
                semester=item.semester,
                weekly_hours=item.weekly_hours,
                marks=item.marks,
                start_week=item.start_week,
                end_week=item.end_week,
                weeks=item.weeks,
            )
        )
    return cells


def _weekly_by_semester(courses: list[PlanCourse]) -> list[float]:
    totals = [0.0] * SEMESTER_COUNT
    for course in courses:
        for item in course.schedules:
            if item.weekly_hours and 1 <= item.semester <= SEMESTER_COUNT:
                totals[item.semester - 1] += item.weekly_hours
    return totals


def totals_of(courses: list[PlanCourse], quota: dict | None = None) -> dict[str, float]:
    """一组课的学分学时。

    `quota` 是选修组的计划值——学校列出一批选修课写明「不少于 N 学分」，
    小计填的是学生实际修够的数，不是所列课程的总和。给了就用它。
    """
    if quota:
        theory = float(quota.get("theory_hours", 0))
        practice = float(quota.get("practice_hours", 0))
        return {
            "count": float(quota.get("count", len(courses))),
            "credits": float(quota.get("credits", 0)),
            "theory": theory,
            "practice": practice,
            "total": float(quota.get("total_hours", theory + practice)),
        }
    theory = sum(c.theory_hours or 0 for c in courses)
    practice = sum(c.practice_hours or 0 for c in courses)
    return {
        "count": float(len(courses)),
        "credits": sum(c.credits or 0 for c in courses),
        "theory": float(theory),
        "practice": float(practice),
        "total": float(theory + practice),
    }


def _sum_row(
    courses: list[PlanCourse],
    *,
    kind: RowKind,
    label: str,
    category: str,
    category_group: str,
    nature_group: str,
    quota: dict | None = None,
) -> SheetRow:
    """小计 / 合计行。"""
    weekly = _weekly_by_semester(courses)
    figures = totals_of(courses, quota)
    return SheetRow(
        kind=kind,
        category=category,
        nature=label,
        credits=_num(figures["credits"]),
        total_hours=_num(figures["total"]),
        theory_hours=_num(figures["theory"]),
        practice_hours=_num(figures["practice"]),
        semesters=[_num(value) if value else "0" for value in weekly],
        category_group=category_group,
        nature_group=nature_group,
    )


def _course_row(
    course: PlanCourse, *, category: str, nature: str, category_group: str, nature_group: str
) -> SheetRow:
    return SheetRow(
        kind=RowKind.COURSE,
        category=category,
        nature=nature,
        code=course.code or "",
        name=course.name,
        credits=_num(course.credits),
        total_hours=_num(course.total_hours),
        theory_hours=_num(course.theory_hours),
        practice_hours=_num(course.practice_hours),
        exam=course.exam or "",
        semesters=_semester_cells(course),
        remark=course.remark or "",
        category_group=category_group,
        nature_group=nature_group,
    )


def _quota_label(
    prefix: str, courses: list[PlanCourse], quota: dict | None, suffix: str = "）"
) -> str:
    """选修组的性质标签，带学分下限。

    下限取 `min_credits`，没配就退回计划学分，再没有才用所列课程求和。
    """
    if quota:
        floor = quota.get("min_credits") or quota.get("credits") or 0
    else:
        floor = sum(c.credits or 0 for c in courses)
    if not floor:
        return prefix.rstrip("（、")
    head = prefix if prefix.endswith(("（", "、")) else f"{prefix}（"
    return f"{head}不少于{_num(float(floor))}学分{suffix}"


def _group_total(
    parts: list[tuple[list[PlanCourse], dict | None]],
    *,
    category: str,
    category_group: str,
    nature_group: str,
    courses_for_weekly: list[PlanCourse],
) -> SheetRow:
    """一个大类的合计 = 各子组（必修求和 + 选修用计划值）相加。"""
    credits = theory = practice = total = 0.0
    for courses, quota in parts:
        if not courses:
            continue
        figures = totals_of(courses, quota)
        credits += figures["credits"]
        theory += figures["theory"]
        practice += figures["practice"]
        total += figures["total"]
    weekly = _weekly_by_semester(courses_for_weekly)
    return SheetRow(
        kind=RowKind.TOTAL,
        category=category,
        nature="合计",
        credits=_num(credits),
        total_hours=_num(total),
        theory_hours=_num(theory),
        practice_hours=_num(practice),
        semesters=[_num(v) if v else "0" for v in weekly],
        category_group=category_group,
        nature_group=nature_group,
    )


def grand_totals(courses: list[PlanCourse], quotas: dict[str, dict] | None = None) -> dict:
    """全方案总计。选修组按计划值，其余求和。"""
    quotas = quotas or {}
    credits = theory = practice = total = count = 0.0
    for category in Category:
        rows = [c for c in courses if c.category == category]
        if not rows:
            continue
        required = [c for c in rows if c.nature == Nature.REQUIRED]
        elective = [c for c in rows if c.nature != Nature.REQUIRED]
        for group, quota in ((required, None), (elective, quotas.get(category.value))):
            if not group:
                continue
            figures = totals_of(group, quota)
            credits += figures["credits"]
            theory += figures["theory"]
            practice += figures["practice"]
            total += figures["total"]
            count += figures["count"]
    return {
        "credits": credits, "theory": theory, "practice": practice,
        "total": total, "count": count,
    }


def build_rows(
    courses: list[PlanCourse], quotas: dict[str, dict] | None = None
) -> list[SheetRow]:
    """把进程表按学校的分组方式摊成附表1 的行。

    `quotas` 见 `Plan.elective_quotas`：选修组的小计用计划值，不是求和。
    """
    quotas = quotas or {}
    ordered = sorted(courses, key=lambda c: c.sort_order)

    def pick(category: Category, electives: bool | None = None) -> list[PlanCourse]:
        rows = [c for c in ordered if c.category == category]
        if electives is None:
            return rows
        if electives:
            return [c for c in rows if c.nature in (Nature.ELECTIVE, Nature.RESTRICTED)]
        return [c for c in rows if c.nature == Nature.REQUIRED]

    out: list[SheetRow] = []

    # ---------------- 公共基础 ----------------
    pub_req = pick(Category.PUBLIC, electives=False)
    pub_ele = pick(Category.PUBLIC, electives=True)
    pub_all = pub_req + pub_ele

    if pub_req:
        for course in pub_req:
            out.append(
                _course_row(
                    course, category="公共基础", nature="必修",
                    category_group="公共基础", nature_group="公共基础/必修",
                )
            )
        out.append(
            _sum_row(
                pub_req, kind=RowKind.SUBTOTAL, label="小计", category="公共基础",
                category_group="公共基础", nature_group="公共基础/必修",
            )
        )
    pub_quota = quotas.get(Category.PUBLIC.value)
    if pub_ele:
        label = _quota_label("选修", pub_ele, pub_quota)
        for course in pub_ele:
            out.append(
                _course_row(
                    course, category="公共基础", nature=label,
                    category_group="公共基础", nature_group="公共基础/选修",
                )
            )
        out.append(
            _sum_row(
                pub_ele, kind=RowKind.SUBTOTAL, label="小计", category="公共基础",
                category_group="公共基础", nature_group="公共基础/选修",
                quota=pub_quota,
            )
        )
    if pub_all:
        out.append(
            _group_total(
                [(pub_req, None), (pub_ele, pub_quota)],
                category="公共基础", category_group="公共基础",
                nature_group="公共基础/合计", courses_for_weekly=pub_all,
            )
        )

    # ---------------- 专业课程 ----------------
    specs: list[tuple[Category, str]] = [
        (Category.BASIC, "专业基础课"),
        (Category.CORE, "专业核心课"),
        (Category.EXTEND, "专业拓展课"),
    ]
    for category, title in specs:
        required = pick(category, electives=False)
        elective = pick(category, electives=True)
        if not required and not elective:
            continue
        for course in required:
            out.append(
                _course_row(
                    course, category="专业课程", nature=f"{title}（必修）",
                    category_group="专业课程", nature_group=f"{title}/必修",
                )
            )
        quota = quotas.get(category.value)
        if elective:
            label = _quota_label(f"{title}（选修、", elective, quota, suffix="）")
            for course in elective:
                out.append(
                    _course_row(
                        course, category="专业课程", nature=label,
                        category_group="专业课程", nature_group=f"{title}/选修",
                    )
                )
        out.append(
            _group_total(
                [(required, None), (elective, quota)],
                category="专业课程", category_group="专业课程",
                nature_group=f"{title}/合计", courses_for_weekly=required + elective,
            )
        )

    # ---------------- 周学时数 ----------------
    non_practice = [c for c in ordered if c.category != Category.PRACTICE]
    weekly = _weekly_by_semester(non_practice)
    out.append(
        SheetRow(
            kind=RowKind.WEEKLY,
            category="周学时数",
            semesters=[_num(v) if v else "0" for v in weekly],
            category_group="周学时数",
            nature_group="周学时数",
        )
    )

    # ---------------- 集中实践 ----------------
    practice = pick(Category.PRACTICE)
    if practice:
        for course in practice:
            out.append(
                _course_row(
                    course, category="", nature="必修",
                    category_group="集中实践", nature_group="集中实践/必修",
                )
            )
        out.append(
            _sum_row(
                practice, kind=RowKind.TOTAL, label="合计", category="",
                category_group="集中实践", nature_group="集中实践/合计",
            )
        )

    # ---------------- 总计与百分比 ----------------
    grand = grand_totals(ordered, quotas)
    theory, practice_hours = grand["theory"], grand["practice"]
    total = grand["total"]
    out.append(
        SheetRow(
            kind=RowKind.GRAND,
            category="总计",
            credits=_num(grand["credits"]),
            total_hours=_num(total),
            theory_hours=_num(theory),
            practice_hours=_num(practice_hours),
            category_group="总计",
            nature_group="总计",
        )
    )
    out.append(
        SheetRow(
            kind=RowKind.PERCENT,
            category="所占百分比",
            theory_hours=f"{theory / total * 100:.2f}%" if total else "",
            practice_hours=f"{practice_hours / total * 100:.2f}%" if total else "",
            category_group="所占百分比",
            nature_group="所占百分比",
        )
    )
    return out


# --------------------------------------------------------------------------
# 附表2 学时学分结构
# --------------------------------------------------------------------------


@dataclass
class StructureRow:
    index: str
    category: str
    nature: str
    count: str
    credits: str
    theory: str
    practice: str
    total: str


#: 附表2 固定的 7 行，顺序与模板一致
STRUCTURE_ROWS: tuple[tuple[str, Category, bool], ...] = (
    ("公共基础课", Category.PUBLIC, False),
    ("公共基础课", Category.PUBLIC, True),
    ("专业基础课", Category.BASIC, False),
    ("专业核心课", Category.CORE, False),
    ("专业拓展课", Category.EXTEND, False),
    ("专业拓展课", Category.EXTEND, True),
    ("集中实践课", Category.PRACTICE, False),
)


def build_structure(
    courses: list[PlanCourse], quotas: dict[str, dict] | None = None
) -> list[StructureRow]:
    """附表2。和附表1 用同一套算法，保证两张表不打架。"""
    quotas = quotas or {}
    rows: list[StructureRow] = []
    for index, (title, category, elective) in enumerate(STRUCTURE_ROWS, start=1):
        picked = [
            c
            for c in courses
            if c.category == category
            and ((c.nature in (Nature.ELECTIVE, Nature.RESTRICTED)) is elective)
        ]
        figures = totals_of(picked, quotas.get(category.value) if elective else None)
        rows.append(
            StructureRow(
                index=str(index),
                category=title,
                nature="选修" if elective else "必修",
                count=_num(figures["count"]),
                credits=_num(figures["credits"]),
                theory=_num(figures["theory"]),
                practice=_num(figures["practice"]),
                total=_num(figures["total"]),
            )
        )
    grand = grand_totals(courses, quotas)
    rows.append(
        StructureRow(
            index="总    计",
            category="总    计",
            nature="总    计",
            count=_num(grand["count"]),
            credits=_num(grand["credits"]),
            theory=_num(grand["theory"]),
            practice=_num(grand["practice"]),
            total=_num(grand["total"]),
        )
    )
    return rows


def structure_remark(courses: list[PlanCourse], quotas: dict[str, dict] | None = None) -> str:
    quotas = quotas or {}
    required = sum(1 for c in courses if c.nature == Nature.REQUIRED)
    elective = 0.0
    for category in Category:
        rows = [c for c in courses if c.category == category and c.nature != Nature.REQUIRED]
        if rows:
            elective += totals_of(rows, quotas.get(category.value))["count"]
    return f"必修课 {required} 门，选修课 {_num(elective)} 门"


# --------------------------------------------------------------------------
# 主要数据
# --------------------------------------------------------------------------


def build_key_figures(
    courses: list[PlanCourse], major_name: str, quotas: dict[str, dict] | None = None
) -> dict[str, str]:
    """模板最后那张「专业人才培养方案主要数据」。

    与附表1、附表2 同源，选修一律用计划值——三处数字必须一致，
    验收标准里「正文与附表数字无矛盾」卡的就是这个。
    """
    quotas = quotas or {}
    grand = grand_totals(courses, quotas)
    theory, practice, total = grand["theory"], grand["practice"], grand["total"]

    def group_total(category: Category) -> float:
        rows = [c for c in courses if c.category == category]
        req = [c for c in rows if c.nature == Nature.REQUIRED]
        ele = [c for c in rows if c.nature != Nature.REQUIRED]
        return (
            totals_of(req)["total"]
            + (totals_of(ele, quotas.get(category.value))["total"] if ele else 0.0)
        )

    public_hours = group_total(Category.PUBLIC)
    elective_hours = 0.0
    elective_count = 0.0
    for category in Category:
        ele = [c for c in courses if c.category == category and c.nature != Nature.REQUIRED]
        if ele:
            figures = totals_of(ele, quotas.get(category.value))
            elective_hours += figures["total"]
            elective_count += figures["count"]
    required = sum(1 for c in courses if c.nature == Nature.REQUIRED)

    def ratio(part: float) -> str:
        return f"{part / total * 100:.2f}" if total else ""

    def weeks(keyword: str) -> str:
        total_weeks = 0
        for course in courses:
            if keyword not in course.name:
                continue
            for item in course.schedules:
                total_weeks += item.week_count
        return str(total_weeks) if total_weeks else ""

    intern_weeks = weeks("岗位实习")
    return {
        "专业名称": major_name,
        "课程总门数": _num(grand["count"]),
        "专业基础课程门数": str(sum(1 for c in courses if c.category == Category.BASIC)),
        "专业核心课程门数": str(sum(1 for c in courses if c.category == Category.CORE)),
        "专业群选修课门数": _num(
            totals_of(
                [
                    c
                    for c in courses
                    if c.category == Category.EXTEND and c.nature != Nature.REQUIRED
                ],
                quotas.get(Category.EXTEND.value),
            )["count"]
        ),
        "必修课门数": str(required),
        "选修课门数": _num(elective_count),
        "总学时": _num(total),
        "总学分": _num(grand["credits"]),
        "实践学时": _num(practice),
        "实践学时占比": ratio(practice),
        "公共基础课程学时": _num(public_hours),
        "公共基础课程学时占比": ratio(public_hours),
        "选修课学时": _num(elective_hours),
        "选修课学时占比": ratio(elective_hours),
        "毕业设计周": weeks("毕业设计"),
        "岗位实习周": f"{intern_weeks}/{int(int(intern_weeks) / 4)}" if intern_weeks else "",
    }

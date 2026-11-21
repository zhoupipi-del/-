"""核查上下文。

把一次核查要用的东西**算一次**存起来：汇总数字、学院 id、课程库索引。
前端那版的毛病是每条规则各自遍历一遍课程数组，这里统一在入口算好。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property

from ..enums import Category, MaterialKind, Nature
from ..models import Course, Plan, PlanCourse


@dataclass
class CategorySummary:
    category: Category
    count: int = 0
    credits: float = 0.0
    hours: int = 0
    theory: int = 0
    practice: int = 0


@dataclass
class Summary:
    """附表2 的学时学分结构，也是 R01–R06 的输入。"""

    credits: float = 0.0
    theory: int = 0
    practice: int = 0
    hours: int = 0
    practice_ratio: float = 0.0
    public_ratio: float = 0.0
    elective_ratio: float = 0.0
    core_count: int = 0
    by_category: dict[Category, CategorySummary] = field(default_factory=dict)


def _is_elective(course: PlanCourse) -> bool:
    """选修含限选——教学标准里的「选修课」包括限选和任选。"""
    return course.nature in (Nature.ELECTIVE, Nature.RESTRICTED)


def _group_figures(
    courses: list[PlanCourse], quota: dict | None
) -> tuple[float, float, float, float]:
    """一组课的 (学分, 理论, 实践, 门数)。

    选修组给了计划值就用计划值——学校列一批选修课写明「不少于 N 学分」，
    学生实际修够的数比列出的少。拿所列课程求和会让占比全都算错。
    """
    if quota:
        return (
            float(quota.get("credits", 0)),
            float(quota.get("theory_hours", 0)),
            float(quota.get("practice_hours", 0)),
            float(quota.get("count", len(courses))),
        )
    return (
        sum(c.credits or 0 for c in courses),
        float(sum(c.theory_hours or 0 for c in courses)),
        float(sum(c.practice_hours or 0 for c in courses)),
        float(len(courses)),
    )


def summarize(
    courses: list[PlanCourse], quotas: dict[str, dict] | None = None
) -> Summary:
    """汇总教学进程表。

    `quotas` 见 `Plan.elective_quotas`。必须和 Word 导出用同一套算法，
    否则核查报告和附表上的数字会对不上——那正是这套系统要消灭的问题。
    """
    quotas = quotas or {}
    total_credits = theory = practice = 0.0
    public_hours = elective_hours = 0.0

    for category in Category:
        rows = [c for c in courses if c.category == category]
        if not rows:
            continue
        required = [c for c in rows if not _is_elective(c)]
        elective = [c for c in rows if _is_elective(c)]
        for group, quota in ((required, None), (elective, quotas.get(category.value))):
            if not group:
                continue
            credits, group_theory, group_practice, _ = _group_figures(group, quota)
            total_credits += credits
            theory += group_theory
            practice += group_practice
            if category == Category.PUBLIC:
                public_hours += group_theory + group_practice
            if group is elective:
                elective_hours += group_theory + group_practice

    hours = theory + practice

    by_category: dict[Category, CategorySummary] = {}
    for category in Category:
        rows = [c for c in courses if c.category == category]
        required = [c for c in rows if not _is_elective(c)]
        elective = [c for c in rows if _is_elective(c)]
        credits = group_theory = group_practice = count = 0.0
        for group, quota in ((required, None), (elective, quotas.get(category.value))):
            if not group:
                continue
            a, b, d, n = _group_figures(group, quota)
            credits += a
            group_theory += b
            group_practice += d
            count += n
        by_category[category] = CategorySummary(
            category=category,
            count=int(count),
            credits=credits,
            hours=int(group_theory + group_practice),
            theory=int(group_theory),
            practice=int(group_practice),
        )

    return Summary(
        credits=total_credits,
        theory=int(theory),
        practice=int(practice),
        hours=int(hours),
        practice_ratio=(practice / hours) if hours else 0.0,
        public_ratio=(public_hours / hours) if hours else 0.0,
        elective_ratio=(elective_hours / hours) if hours else 0.0,
        core_count=sum(1 for c in courses if c.category == Category.CORE),
        by_category=by_category,
    )


@dataclass
class PlanContext:
    """一次核查的全部输入，规则函数只读它。"""

    plan: Plan
    courses: list[PlanCourse]
    library: dict[int, Course]
    college_id: int | None

    @cached_property
    def summary(self) -> Summary:
        return summarize(self.courses, self.plan.elective_quotas or {})

    @cached_property
    def core_courses(self) -> list[PlanCourse]:
        return [c for c in self.courses if c.category == Category.CORE]

    @cached_property
    def weekly_by_semester(self) -> dict[int, float]:
        """每学期的周学时合计。一门课跨几个学期就在几个学期里各计一次。

        注意这是**粗口径**：把整个学期所有课的周学时直接加起来。用它判断
        学生的实际负担会虚高，原因见 `peak_weekly_by_semester`。展示用可以，
        判上限不要用它。
        """
        totals: dict[int, float] = {}
        for course in self.courses:
            for item in course.schedules:
                if item.weekly_hours is None:
                    continue
                totals[item.semester] = totals.get(item.semester, 0.0) + item.weekly_hours
        return totals

    @cached_property
    def peak_weekly_by_semester(self) -> dict[int, float]:
        """每学期**单周**的最高周学时，只算必修。

        粗口径加总会虚高两次：

        1. 选修课是列一堆让学生挑几门，不是每门都上。学生实际只修其中
           几门，全加进去等于按"全都选"算。
        2. 同一学期的课常常排在不重叠的周段里——真实方案里「固体废物监测
           （2-10 周）」和「物理性污染监测（11-19 周）」是前后接力，学生任何
           一周都不会同时上这两门，加起来却算成了 8 周学时。

        所以按周铺开，取各周的最大值，没写周段的按整学期算。
        """
        #: 学期 → {周次 → 该周的周学时合计}
        by_week: dict[int, dict[int, float]] = {}
        for course in self.courses:
            if course.nature != Nature.REQUIRED:
                continue
            for item in course.schedules:
                if item.weekly_hours is None:
                    continue
                start = item.start_week or 1
                # 没写周段的按整学期铺（学校的学期是 20 周）
                end = item.end_week or (start if item.start_week else 20)
                weeks = by_week.setdefault(item.semester, {})
                for week in range(start, end + 1):
                    weeks[week] = weeks.get(week, 0.0) + item.weekly_hours
        return {
            semester: max(weeks.values()) if weeks else 0.0
            for semester, weeks in by_week.items()
        }

    @cached_property
    def courses_by_name(self) -> dict[str, PlanCourse]:
        return {c.name.strip(): c for c in self.courses if c.name.strip()}

    def chapter(self, key: str) -> str:
        return self.plan.chapter(key).strip()

    def has_material(self, kind: MaterialKind, course_name: str | None = None) -> bool:
        """材料存在且非空才算数。"""
        for item in self.plan.files:
            if item.kind != kind or not item.counts:
                continue
            if course_name is None or item.course_name == course_name:
                return True
        return False

    @classmethod
    def build(cls, plan: Plan, library: list[Course] | None = None) -> "PlanContext":
        college_id = None
        if plan.major is not None and plan.major.group is not None:
            college_id = plan.major.group.college_id
        lib = {c.id: c for c in (library or [])}
        # 课程库没单独给时，从进程行反查引用到的课
        for row in plan.courses:
            if row.course_id and row.course_id not in lib and row.course is not None:
                lib[row.course_id] = row.course
        return cls(plan=plan, courses=list(plan.courses), library=lib, college_id=college_id)

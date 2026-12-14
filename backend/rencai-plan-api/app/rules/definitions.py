"""R01–R25 的实现。每条规则一个函数，阈值全部从 params 读。

对照来源：前端 `src/lib/model.ts` 的 `checkPlan`。移植时修正了两处，
并把一处「靠正则认套话」的权宜做法换成了按来源字段判断（见 R24）。
"""

from __future__ import annotations

from typing import Any

from .. import chapters as ch
from ..enums import Category, IssueLevel, IssueTab, MaterialKind, Nature
from ..schedule import MARKS
from .context import PlanContext
from .registry import Issue, rule

E = IssueLevel.ERROR
W = IssueLevel.WARNING


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _num(value: float) -> str:
    """学分可能是 2 或 2.5，别显示成 2.0。"""
    return str(int(value)) if float(value).is_integer() else str(value)


# ==========================================================================
# 一、总量与结构（R01–R06）
# ==========================================================================


@rule("R01", title="总学分下限", level=E, tab=IssueTab.TABLE, params={"min_credits": 140})
def r01_total_credits(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """总学分不得低于阈值。"""
    minimum = params["min_credits"]
    actual = ctx.summary.credits
    if actual >= minimum:
        return []
    return [
        Issue(
            code="R01",
            level=E,
            tab=IssueTab.TABLE,
            location="教学进程表",
            message=f"总学分 {_num(actual)} 低于 {_num(minimum)}",
            suggestion=f"请在教学进程表中增设课程或调增学分，使总学分达到至少 {_num(minimum)} 学分。",
        )
    ]


@rule("R02", title="总学时下限", level=E, tab=IssueTab.TABLE, params={"min_hours": 2500})
def r02_total_hours(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """总学时不得低于阈值。"""
    minimum = params["min_hours"]
    actual = ctx.summary.hours
    if actual >= minimum:
        return []
    return [
        Issue(
            code="R02",
            level=E,
            tab=IssueTab.TABLE,
            location="教学进程表",
            message=f"总学时 {actual} 低于 {minimum}",
            suggestion=f"请在教学进程表中调整各门课程总学时或周学时安排，使总学时达到至少 {minimum} 学时。",
        )
    ]


@rule(
    "R03",
    title="实践学时占比",
    level=E,
    tab=IssueTab.TABLE,
    params={"min_practice_ratio": 0.5},
)
def r03_practice_ratio(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """实践学时占总学时的比例不得低于阈值。"""
    minimum = params["min_practice_ratio"]
    actual = ctx.summary.practice_ratio
    if actual >= minimum:
        return []
    return [
        Issue(
            code="R03",
            level=E,
            tab=IssueTab.TABLE,
            location="学时结构",
            message=f"实践学时占比 {_pct(actual)} 低于 {minimum * 100:.0f}%",
            suggestion=f"请增加专业课或实践环节的实践学时，确保实践学时占比不低于 {minimum * 100:.0f}%。",
        )
    ]


@rule(
    "R04",
    title="公共基础课占比",
    level=E,
    tab=IssueTab.TABLE,
    params={"min_public_ratio": 0.25},
)
def r04_public_ratio(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """公共基础课学时占比不得低于阈值。"""
    minimum = params["min_public_ratio"]
    actual = ctx.summary.public_ratio
    if actual >= minimum:
        return []
    return [
        Issue(
            code="R04",
            level=E,
            tab=IssueTab.TABLE,
            location="公共基础课",
            message=f"公共基础课学时占比 {_pct(actual)} 低于 {minimum * 100:.0f}%",
            suggestion=f"请核查公共基础课学时设置，确保公共基础课学时占总学时比例不低于 {minimum * 100:.0f}%。",
        )
    ]


@rule(
    "R05",
    title="选修课占比",
    level=W,
    tab=IssueTab.TABLE,
    params={"min_elective_ratio": 0.1},
)
def r05_elective_ratio(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """选修课（含限选）学时占比不得低于阈值。"""
    minimum = params["min_elective_ratio"]
    actual = ctx.summary.elective_ratio
    if actual >= minimum:
        return []
    return [
        Issue(
            code="R05",
            level=W,
            tab=IssueTab.TABLE,
            location="选修课",
            message=f"选修课（含限选）学时占比 {_pct(actual)} 低于 {minimum * 100:.0f}%",
            suggestion=f"请在进程表中设置适当门数的限选或任选课程，确保选修课学时占比不低于 {minimum * 100:.0f}%。",
        )
    ]


@rule(
    "R06",
    title="专业核心课门数",
    level=E,
    tab=IssueTab.TABLE,
    params={"min_core_courses": 6},
)
def r06_core_count(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """专业核心课门数不得少于阈值。"""
    minimum = params["min_core_courses"]
    actual = ctx.summary.core_count
    if actual >= minimum:
        return []
    return [
        Issue(
            code="R06",
            level=E,
            tab=IssueTab.TABLE,
            location="专业核心课",
            message=f"专业核心课 {actual} 门，少于 {minimum} 门",
            suggestion=f"请将至少 {minimum} 门专业课程标记为「专业核心课」（当前仅 {actual} 门）。",
        )
    ]


# ==========================================================================
# 二、公共课锁定（R07）
# ==========================================================================


@rule("R07", title="锁定课与课程库一致", level=E, tab=IssueTab.TABLE)
def r07_locked_drift(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """锁定课（公共课、群课）的学分学时考核学期必须与课程库一致。"""
    issues: list[Issue] = []
    for row in ctx.courses:
        if not row.locked or not row.course_id:
            continue
        lib = ctx.library.get(row.course_id)
        if lib is None:
            continue
        opened = row.first_semester
        expected_semester = lib.semester_for(ctx.college_id, opened or 0)
        drifted = (
            row.credits != lib.credits
            or row.theory_hours != lib.theory_hours
            or row.practice_hours != lib.practice_hours
            or row.exam != lib.exam
            or (opened is not None and opened != expected_semester)
        )
        if not drifted:
            continue
        issues.append(
            Issue(
                code="R07",
                level=E,
                tab=IssueTab.TABLE,
                location=row.name,
                message=(
                    f"锁定课「{row.name}」与课程库不一致"
                    f"（学分 {_num(row.credits)}/{_num(lib.credits)}，"
                    f"学时 {row.theory_hours}+{row.practice_hours}/"
                    f"{lib.theory_hours}+{lib.practice_hours}）"
                ),
                plan_course_id=row.id,
                suggestion=f"请将「{row.name}」的学分、学时及开课学期改回与全校课程库一致（学分 {_num(lib.credits)}，学时 {lib.theory_hours}+{lib.practice_hours}）。",
            )
        )
    return issues


# ==========================================================================
# 三、配套材料（R08–R10）
# ==========================================================================


@rule("R08", title="核心课课程标准齐全", level=E, tab=IssueTab.FILES)
def r08_course_standards(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """每门专业核心课都要有对应的课程标准。"""
    issues: list[Issue] = []
    for row in ctx.core_courses:
        if ctx.has_material(MaterialKind.STANDARD, row.name):
            continue
        issues.append(
            Issue(
                code="R08",
                level=E,
                tab=IssueTab.FILES,
                location=f"课程标准·{row.name}",
                message=f"课程标准·{row.name} 未上传",
                plan_course_id=row.id,
                suggestion=f"请前往配套材料管理页面，上传「{row.name}」对应的课程标准附件。",
            )
        )
    return issues


@rule("R09", title="编制说明", level=E, tab=IssueTab.FILES)
def r09_note(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """必须上传编制说明。"""
    if ctx.has_material(MaterialKind.NOTE):
        return []
    return [
        Issue(
            code="R09",
            level=E,
            tab=IssueTab.FILES,
            location="编制说明",
            message="缺少编制说明",
            suggestion="请前往配套材料管理页面，上传本专业人才培养方案编制说明文档。",
        )
    ]


@rule("R10", title="专业调研报告", level=E, tab=IssueTab.FILES)
def r10_research(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """必须上传专业调研报告。"""
    if ctx.has_material(MaterialKind.RESEARCH):
        return []
    return [
        Issue(
            code="R10",
            level=E,
            tab=IssueTab.FILES,
            location="调研报告",
            message="缺少专业调研报告",
            suggestion="请前往配套材料管理页面，上传本专业行业企业调研报告文档。",
        )
    ]


# ==========================================================================
# 四、章节正文（R11–R13、R21、R22）
# ==========================================================================


@rule("R11", title="培养目标", level=E, tab=IssueTab.CHAPTERS, params={"min_goal_length": 20})
def r11_goal(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """培养目标不能过短或未填。"""
    if len(ctx.chapter(ch.GOAL)) >= params["min_goal_length"]:
        return []
    return [
        Issue(
            code="R11",
            level=E,
            tab=IssueTab.CHAPTERS,
            location="培养目标",
            message="培养目标过短或未填",
            suggestion=f"请在正文管理中完善「培养目标」章节内容，至少填写 {params['min_goal_length']} 个字。",
        )
    ]


@rule("R12", title="培养规格三项齐全", level=E, tab=IssueTab.CHAPTERS)
def r12_spec(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """素质、知识、能力规格均需填写。"""
    missing = [
        label
        for label, key in (
            ("素质", ch.SPEC_QUALITY),
            ("知识", ch.SPEC_KNOWLEDGE),
            ("能力", ch.SPEC_ABILITY),
        )
        if not ctx.chapter(key)
    ]
    if not missing:
        return []
    return [
        Issue(
            code="R12",
            level=E,
            tab=IssueTab.CHAPTERS,
            location="培养规格",
            message="素质、知识、能力规格均需填写",
            suggestion="请在正文管理中补全培养规格下未填写的「" + "、".join(missing) + "」内容。",
        )
    ]


@rule("R13", title="职业面向", level=E, tab=IssueTab.CHAPTERS)
def r13_posts(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """职业面向必须写明岗位。"""
    if ctx.chapter(ch.POSTS):
        return []
    return [
        Issue(
            code="R13",
            level=E,
            tab=IssueTab.CHAPTERS,
            location="职业面向",
            message="职业面向未填写岗位",
            suggestion="请在正文管理「职业面向」章节中明确毕业生面向的职业岗位及主要岗位群。",
        )
    ]


@rule("R21", title="毕业要求", level=E, tab=IssueTab.CHAPTERS)
def r21_graduation(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """毕业要求必须填写。"""
    if ctx.chapter(ch.GRADUATION):
        return []
    return [
        Issue(
            code="R21",
            level=E,
            tab=IssueTab.CHAPTERS,
            location="毕业要求",
            message="毕业要求未填写",
            suggestion="请在正文管理「毕业要求」章节中补充毕业最低学分、应获证书及综合素养等具体要求。",
        )
    ]


@rule("R22", title="实施保障四项", level=W, tab=IssueTab.CHAPTERS)
def r22_support(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """师资队伍、教学设施、教学资源、质量保障都要写。"""
    missing = [label for label, key in ch.SUPPORT_FIELDS if not ctx.chapter(key)]
    if not missing:
        return []
    return [
        Issue(
            code="R22",
            level=W,
            tab=IssueTab.CHAPTERS,
            location="实施保障",
            message="实施保障未填写：" + "、".join(missing),
            suggestion="请在正文管理「实施保障」中补全：" + "、".join(missing) + "。",
        )
    ]


# ==========================================================================
# 五、能力链（R14）
# ==========================================================================


@rule("R14", title="能力链关联课程", level=W, tab=IssueTab.ABILITY)
def r14_ability_courses(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """能力链每一行都要关联到课程。"""
    issues: list[Issue] = []
    for row in ctx.plan.abilities:
        if row.course_names:
            continue
        label = (row.task or row.post or "").strip() or "（未命名）"
        issues.append(
            Issue(
                code="R14",
                level=W,
                tab=IssueTab.ABILITY,
                location=label,
                message=f"能力链「{label}」未关联课程",
                suggestion=f"请在能力链管理中为「{label}」至少关联一门支撑培养的专业课程。",
            )
        )
    return issues


# ==========================================================================
# 六、进程表逐行检查（R15–R20、R23）
# ==========================================================================


@rule("R15", title="周学时上限", level=W, tab=IssueTab.TABLE, params={"max_week_hours": 28})
def r15_weekly_hours(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """每学期单周的必修周学时不得超过上限。

    看的是"学生某一周最多要上多少节"，不是整个学期所有课直接相加——
    选修课学生只挑几门，排在不重叠周段里的课也不会同时上。详见
    `PlanContext.peak_weekly_by_semester`。
    """
    limit = params["max_week_hours"]
    issues: list[Issue] = []
    for semester in sorted(ctx.peak_weekly_by_semester):
        peak = ctx.peak_weekly_by_semester[semester]
        if peak <= limit:
            continue
        issues.append(
            Issue(
                code="R15",
                level=W,
                tab=IssueTab.TABLE,
                location=f"第 {semester} 学期",
                message=(
                    f"第 {semester} 学期必修课最忙的一周有 {_num(round(peak, 1))} "
                    f"周学时，超过 {limit}（选修课没算在内）"
                ),
                suggestion=f"请合理分散第 {semester} 学期的课程排课周次或调整周学时，降低单周必修学时峰值至 {limit} 节以内。",
            )
        )
    return issues


@rule(
    "R16",
    title="学时学分匹配",
    level=W,
    tab=IssueTab.TABLE,
    params={"credit_hour": 16, "hour_tolerance": 0.3},
)
def r16_credit_hour_match(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """学时应与学分匹配。公共基础课和集中实践不参与。"""
    credit_hour = params["credit_hour"]
    tolerance = params["hour_tolerance"]
    issues: list[Issue] = []
    for row in ctx.courses:
        if row.category in (Category.PUBLIC, Category.PRACTICE):
            continue
        expected = (row.credits or 0) * credit_hour
        if expected <= 0:
            continue
        if abs(row.total_hours - expected) / expected <= tolerance:
            continue
        issues.append(
            Issue(
                code="R16",
                level=W,
                tab=IssueTab.TABLE,
                location=row.name,
                message=(
                    f"「{row.name}」学时 {row.total_hours} 与 {_num(row.credits)} 学分不匹配"
                    f"（参照 {credit_hour} 学时/学分）"
                ),
                plan_course_id=row.id,
                suggestion=f"请核对「{row.name}」的学时与学分设置，按照约 {credit_hour} 学时/学分标准调整。",
            )
        )
    return issues


@rule("R17", title="考核方式", level=W, tab=IssueTab.TABLE)
def r17_exam(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """每门课都要填考核方式。"""
    return [
        Issue(
            code="R17",
            level=W,
            tab=IssueTab.TABLE,
            location=row.name,
            message=f"「{row.name}」未填考核方式",
            plan_course_id=row.id,
            suggestion=f"请在进程表中为「{row.name}」选择考核方式（考试或考查）。",
        )
        for row in ctx.courses
        if not row.exam.strip()
    ]


@rule("R18", title="学时非零", level=E, tab=IssueTab.TABLE)
def r18_zero_hours(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """课程学时不能为 0。"""
    return [
        Issue(
            code="R18",
            level=E,
            tab=IssueTab.TABLE,
            location=row.name,
            message=f"「{row.name}」学时为 0",
            plan_course_id=row.id,
            suggestion=f"请为「{row.name}」填写有效的理论学时或实践学时（总学时不能为0）。",
        )
        for row in ctx.courses
        if row.total_hours <= 0
    ]


@rule(
    "R19",
    title="标记符号合法",
    level=W,
    tab=IssueTab.TABLE,
    params={"allowed_marks": list(MARKS)},
)
def r19_marks(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """标记只能用 ※△◎•○。"""
    allowed = set(params["allowed_marks"])
    issues: list[Issue] = []
    for row in ctx.courses:
        used = {char for item in row.schedules for char in (item.marks or "")}
        if not used or used <= allowed:
            continue
        issues.append(
            Issue(
                code="R19",
                level=W,
                tab=IssueTab.TABLE,
                location=row.name,
                message=f"「{row.name}」标记不在 {''.join(MARKS)} 内",
                plan_course_id=row.id,
                suggestion=f"请修改「{row.name}」中的非法排课标记，仅使用标准符号：{''.join(MARKS)}。",
            )
        )
    return issues


@rule("R20", title="课程不重复", level=E, tab=IssueTab.TABLE)
def r20_duplicate(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """同一门课不能在进程表里出现两次。"""
    seen: set[str] = set()
    issues: list[Issue] = []
    for row in ctx.courses:
        key = row.name.strip()
        if not key:
            continue
        if key in seen:
            issues.append(
                Issue(
                    code="R20",
                    level=E,
                    tab=IssueTab.TABLE,
                    location=key,
                    message=f"课程「{key}」重复",
                    plan_course_id=row.id,
                    suggestion=f"进程表中存在重复的课程「{key}」，请核实并删除冗余行或合并学时。",
                )
            )
        seen.add(key)
    return issues


@rule(
    "R23",
    title="岗位实习学时",
    level=W,
    tab=IssueTab.TABLE,
    params={"min_intern_hours": 480, "intern_keywords": ["岗位实习", "顶岗实习"]},
)
def r23_intern_hours(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """岗位实习的实践学时不得低于阈值。"""
    minimum = params["min_intern_hours"]
    keywords = params["intern_keywords"]
    total = sum(
        row.practice_hours or 0
        for row in ctx.courses
        if any(word in row.name for word in keywords)
    )
    if total >= minimum:
        return []
    return [
        Issue(
            code="R23",
            level=W,
            tab=IssueTab.TABLE,
            location="岗位实习",
            message=f"岗位实习实践学时 {total}，低于 {minimum}",
            suggestion=f"请调增岗位实习/顶岗实习课程的实践学时，使其达到至少 {minimum} 学时。",
        )
    ]


# ==========================================================================
# 七、课程描述与证书置换（R24、R25）
# ==========================================================================


@rule("R24", title="核心课描述完整", level=E, tab=IssueTab.DESC)
def r24_core_description(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """核心课的目标、内容、要求必须由人填写。

    前端那版靠三条正则去认模板套话，老师改一个字就失效。这里改成看
    `description_source` 字段：模板生成的文字入库时标 `template`，老师
    编辑过才变成 `authored`，规则只认后者。
    """
    issues: list[Issue] = []
    for row in ctx.core_courses:
        filled = bool(row.goal.strip() and row.content.strip() and row.requirement.strip())
        authored = row.description_source == "authored"
        if filled and authored:
            continue
        reason = "尚未填写" if not filled else "仍是模板生成的文字，需要本人改写"
        issues.append(
            Issue(
                code="R24",
                level=E,
                tab=IssueTab.DESC,
                location=row.name,
                message=f"核心课「{row.name}」的目标、内容或要求{reason}",
                plan_course_id=row.id,
                suggestion=f"请在核心课描述中人工编写「{row.name}」的课程目标、主要内容和教学要求（不能使用默认模板文字）。",
            )
        )
    return issues


@rule("R25", title="证书置换可兑现", level=W, tab=IssueTab.CHAPTERS)
def r25_cert_exchange(ctx: PlanContext, params: dict[str, Any]) -> list[Issue]:
    """免修课程必须在进程表里，且转换学分不超过可免修课程学分。"""
    issues: list[Issue] = []
    for cert in ctx.plan.certs:
        names = [part.strip() for part in cert.exempt.replace(",", "、").replace("，", "、").split("、")]
        names = [name for name in names if name]

        covered = 0.0
        missing: str | None = None
        for name in names:
            found = ctx.courses_by_name.get(name)
            if found is None:
                missing = name
            else:
                covered += found.credits or 0

        if missing is None and (cert.credits or 0) <= covered:
            continue

        message = (
            f"免修课程「{missing}」不在进程表中"
            if missing is not None
            else f"转换学分 {_num(cert.credits)} 超过可免修课程学分 {_num(covered)}"
        )
        issues.append(
            Issue(
                code="R25",
                level=W,
                tab=IssueTab.CHAPTERS,
                location="证书置换",
                message=message,
                suggestion="请核实证书免修课程名称是否与进程表一致，或调整置换学分上限。",
            )
        )
    return issues

"""把方案填进学校官方模板导出 Word。

做法是**打开模板的副本改内容**，不是从零生成文档。模板里的字体、
页边距、页眉页脚、横向节、表格边框和列宽全部原样保留，只替换文字和
表格数据——这是验收标准「导出的 Word 与学校模板格式一致」的唯一可行路径。

模板位置可以用环境变量 `PLAN_TEMPLATE` 覆盖。学校给了正式 .docx 之后
直接替换掉 `templates/plan_template.docx` 即可，代码不用动。
"""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from .. import chapters as ch
from ..models import Plan, PlanCourse
from .docx_utils import (
    append_row,
    clone_row,
    drop_blue_notes,
    drop_row,
    get_tc_text,
    replace_everywhere,
    row_cells,
    set_tc_text,
    set_vmerge,
)
from .layout import (
    SEMESTER_COUNT,
    RowKind,
    SheetRow,
    build_key_figures,
    build_rows,
    build_structure,
    structure_remark,
)

DEFAULT_TEMPLATE = Path(__file__).parent / "templates" / "plan_template.docx"

#: 模板里各张表的下标（0 起）。换模板时只需要改这里。
TABLE_POSTS = 2       # 表3 职业岗位（群）典型工作任务
TABLE_ABILITY = 3     # 表4 典型工作任务对应的职业能力分析
#: 表5-9 课程目标表，按课程类别一张
TABLE_COURSE_GOALS: dict[str, int] = {
    "公共基础": 4, "专业基础": 5, "专业核心": 6, "专业拓展": 7, "集中实践": 8,
}
TABLE_SCHEDULE = 10  # 附表1 教学进程表
TABLE_STRUCTURE = 11  # 附表2 学时学分结构
TABLE_CERTS = 12  # 附表3 证书置换
TABLE_KEY_FIGURES = 14  # 专业人才培养方案主要数据
TABLE_CHANGE_LOG = 16   # 调整变更内容描述（变更登记表）

#: 附表1 里前 7 行是表头和教学周，课程行从第 8 行开始
SCHEDULE_HEADER_ROWS = 3
SCHEDULE_WEEK_ROWS = 4
SCHEDULE_FIRST_COURSE_ROW = SCHEDULE_HEADER_ROWS + SCHEDULE_WEEK_ROWS


class TemplateError(RuntimeError):
    """模板结构和预期对不上。宁可报错，也不要导出一份错位的方案。"""


@dataclass
class TeachingWeeks:
    """附表1 顶部那四行教学周。暂时没有建模，先用学校的常用值。"""

    total: tuple[int, ...] = (20, 20, 20, 20, 20, 20)
    preparation: tuple[int, ...] = (1, 1, 1, 1, 1, 1)
    assessment: tuple[int, ...] = (1, 1, 1, 1, 1, 1)
    classroom: tuple[int, ...] = (15, 18, 18, 18, 10, 0)


def template_path() -> Path:
    return Path(os.getenv("PLAN_TEMPLATE", str(DEFAULT_TEMPLATE)))


# --------------------------------------------------------------------------
# 封面与章节
# --------------------------------------------------------------------------


def _fill_cover(doc, plan: Plan) -> None:
    """封面那几行是带制表位的段落，按标签前缀定位。"""
    major = plan.major
    group = major.group if major else None
    college = group.college if group else None

    values = {
        "专业名称及代码": f"{major.name}（{major.code}）" if major else "",
        "二  级  学  院": college.name if college else "",
        "专 业 负 责 人": _lead_name(plan),
        "适  用  年  级": f"{plan.grade_year}级",
        "制（修）订时间": _revision_time(plan),
    }
    for paragraph in doc.paragraphs[:30]:
        text = paragraph.text
        for label, value in values.items():
            if text.strip().startswith(label.strip().replace(" ", "")[:4]) and value:
                # 保留原来的制表位对齐，只接上值
                from .docx_utils import set_paragraph_text

                set_paragraph_text(paragraph, f"{label}    {value}")
                break


def _lead_name(plan: Plan) -> str:
    major = plan.major
    if major is None or major.lead_user_id is None:
        return ""
    from sqlalchemy.orm import object_session

    from ..models import User

    session = object_session(plan)
    if session is None:
        return ""
    user = session.get(User, major.lead_user_id)
    return user.name if user else ""


def _revision_time(plan: Plan) -> str:
    stamp = plan.updated_at or plan.created_at
    return f"{stamp.year}年{stamp.month}月" if stamp else ""


#: 章节键 → 模板正文里的标题，用来定位插入点
CHAPTER_HEADINGS: tuple[tuple[str, str], ...] = (
    (ch.ENTRY, "二、入学要求"),
    (ch.YEARS, "三、修业年限"),
    (ch.GOAL, "（一）培养目标"),
    (ch.CURRICULUM, "六、课程设置及要求"),
    (ch.SCHEDULE_NOTE, "七、教学进程总体安排"),
    (ch.GRADUATION, "九、毕业要求"),
)


def _fill_placeholders(doc, plan: Plan, courses: list[PlanCourse]) -> None:
    """替换模板正文里能自动算出来的占位符。

    模板用 `***` 占位。专业名称、年级、必修选修门数是能算的，
    企业名称、教研室、师生比这些只有专业负责人知道，留着不动。
    """
    from ..enums import Nature

    from .layout import grand_totals, totals_of

    major = plan.major
    major_name = major.name if major else ""
    quotas = plan.elective_quotas or {}
    required = sum(1 for c in courses if c.nature == Nature.REQUIRED)
    # 选修门数按计划值算，和附表2、主要数据保持一致
    elective = 0.0
    for category in {c.category for c in courses}:
        rows = [c for c in courses if c.category == category and c.nature != Nature.REQUIRED]
        if rows:
            elective += totals_of(rows, quotas.get(category.value))["count"]
    elective_text = str(int(elective)) if float(elective).is_integer() else str(elective)

    mapping = {
        "***专业": f"{major_name}专业",
        "***级专业人才培养方案": f"{plan.grade_year}级专业人才培养方案",
        "必修课***门、选修课***门": f"必修课{required}门、选修课{elective_text}门",
    }
    replace_everywhere(doc, mapping)


def _fill_chapters(doc, plan: Plan) -> int:
    """把章节正文写到对应标题的下一段。

    模板里每个标题后面跟着一段蓝色的填写提示，正好拿来当落点。
    """
    chapters = plan.chapters or {}
    paragraphs = list(doc.paragraphs)
    filled = 0
    for key, heading in CHAPTER_HEADINGS:
        text = (chapters.get(key) or "").strip()
        if not text:
            continue
        for index, paragraph in enumerate(paragraphs):
            if paragraph.text.strip().startswith(heading):
                target = paragraphs[index + 1] if index + 1 < len(paragraphs) else None
                if target is not None:
                    from .docx_utils import set_paragraph_text

                    set_paragraph_text(target, text)
                    filled += 1
                break
    return filled


# --------------------------------------------------------------------------
# 附表1 教学进程表
# --------------------------------------------------------------------------


#: 模板里「课程编码」列比学校实际用的窄 81 twips，8 位课程编码会折行。
#: 把差额从「课程名称」列匀过来，总宽不变。
CODE_COLUMN_INDEX = 2
NAME_COLUMN_INDEX = 3
CODE_COLUMN_WIDTH = 984  # 取自真实样本


def _widen_code_column(table) -> None:
    """加宽课程编码列，让 8 位编码能排在一行。"""
    grid = table._tbl.find(qn("w:tblGrid"))
    if grid is None:
        return
    cols = grid.findall(qn("w:gridCol"))
    if len(cols) <= NAME_COLUMN_INDEX:
        return
    current = int(cols[CODE_COLUMN_INDEX].get(qn("w:w")))
    delta = CODE_COLUMN_WIDTH - current
    if delta <= 0:
        return
    name_width = int(cols[NAME_COLUMN_INDEX].get(qn("w:w")))
    cols[CODE_COLUMN_INDEX].set(qn("w:w"), str(CODE_COLUMN_WIDTH))
    cols[NAME_COLUMN_INDEX].set(qn("w:w"), str(name_width - delta))

    # 单元格自己也记了宽度，只改 tblGrid 的话 Word 会按单元格的来
    for row in table.rows:
        cells = row_cells(row._tr)
        if len(cells) != 16:  # 只动完整的课程行，合并行的宽度是加总的
            continue
        for index, width in (
            (CODE_COLUMN_INDEX, CODE_COLUMN_WIDTH),
            (NAME_COLUMN_INDEX, name_width - delta),
        ):
            tcPr = cells[index].find(qn("w:tcPr"))
            if tcPr is None:
                continue
            tcW = tcPr.find(qn("w:tcW"))
            if tcW is not None:
                tcW.set(qn("w:w"), str(width))


def _fill_week_rows(table, weeks: TeachingWeeks) -> None:
    """表头下面那四行教学周。每行是「标签(跨9列) + 6个学期 + 备注」。"""
    data = (weeks.total, weeks.preparation, weeks.assessment, weeks.classroom)
    for offset, values in enumerate(data):
        tr = table.rows[SCHEDULE_HEADER_ROWS + offset]._tr
        cells = row_cells(tr)
        if len(cells) < 1 + SEMESTER_COUNT:
            continue
        for index in range(SEMESTER_COUNT):
            set_tc_text(cells[1 + index], str(values[index]))


def _write_cells(tr, values: list[str]) -> None:
    cells = row_cells(tr)
    if len(cells) != len(values):
        raise TemplateError(f"行有 {len(cells)} 格，要写 {len(values)} 个值")
    for cell, value in zip(cells, values):
        set_tc_text(cell, value)


def _write_row(tr, row: SheetRow) -> None:
    """按行的种类写数据。

    附表1 共五种行形状，格数不同是合并单元格造成的：

        16 格  课程行
        15 格  小计（「小计」横跨 2 列）
        14 格  合计（「合计」横跨 3 列）
        13 格  总计 / 所占百分比（标签横跨 4 列）
         8 格  教学周 / 周学时数（标签横跨 9 列）
    """
    sem = row.semesters
    if row.kind is RowKind.COURSE:
        _write_cells(tr, [
            row.category, row.nature, row.code, row.name, row.credits,
            row.total_hours, row.theory_hours, row.practice_hours, row.exam,
            *sem, row.remark,
        ])
    elif row.kind is RowKind.SUBTOTAL:
        _write_cells(tr, [
            row.category, row.nature, "小计", row.credits, row.total_hours,
            row.theory_hours, row.practice_hours, "", *sem, row.remark,
        ])
    elif row.kind is RowKind.TOTAL:
        _write_cells(tr, [
            row.category, "合计", row.credits, row.total_hours,
            row.theory_hours, row.practice_hours, "", *sem, row.remark,
        ])
    elif row.kind in (RowKind.GRAND, RowKind.PERCENT):
        _write_cells(tr, [
            row.category, row.credits, row.total_hours, row.theory_hours,
            row.practice_hours, "", *sem, row.remark,
        ])
    elif row.kind is RowKind.WEEKLY:
        _write_cells(tr, [row.category, *sem, row.remark])
    else:  # pragma: no cover
        raise TemplateError(f"不认识的行类型 {row.kind}")


#: 行种类 → 这种行有几格
ROW_WIDTH: dict[RowKind, int] = {
    RowKind.COURSE: 16,
    RowKind.SUBTOTAL: 15,
    RowKind.TOTAL: 14,
    RowKind.GRAND: 13,
    RowKind.PERCENT: 13,
    RowKind.WEEKLY: 8,
}


def _collect_models(table) -> dict[int, object]:
    """从模板里按格数各挑一行当模子，边框字体列宽原样保留。"""
    models: dict[int, object] = {}
    for row in table.rows[SCHEDULE_FIRST_COURSE_ROW:]:
        models.setdefault(len(row_cells(row._tr)), clone_row(row._tr))
    # 周学时数是 8 格，和表头下面的教学周行同形，可以借用
    if 8 not in models:
        models[8] = clone_row(table.rows[SCHEDULE_HEADER_ROWS]._tr)
    missing = sorted(set(ROW_WIDTH.values()) - set(models))
    if missing:
        raise TemplateError(f"模板附表1 里没有 {missing} 格的行，套不了版")
    return models


def _fill_schedule(
    doc,
    courses: list[PlanCourse],
    weeks: TeachingWeeks,
    quotas: dict[str, dict] | None = None,
) -> int:
    table = doc.tables[TABLE_SCHEDULE]
    header = row_cells(table.rows[0]._tr)
    if get_tc_text(header[0]) != "课程类别":
        raise TemplateError("附表1 的表头对不上，模板可能换了")

    _widen_code_column(table)
    _fill_week_rows(table, weeks)
    models = _collect_models(table)

    # 清掉模板自带的示例行
    for row in list(table.rows[SCHEDULE_FIRST_COURSE_ROW:]):
        drop_row(row._tr)

    rows = build_rows(courses, quotas)
    prev_category = prev_nature = None
    for item in rows:
        tr = clone_row(models[ROW_WIDTH[item.kind]])
        _write_row(tr, item)
        cells = row_cells(tr)

        # 「课程类别」在组内纵向合并，延续行不写字
        same_category = item.category_group == prev_category
        set_vmerge(cells[0], "continue" if same_category else "restart")
        if same_category:
            set_tc_text(cells[0], "")

        # 只有课程行和小计行有独立的「课程性质」格，合计行已经把它并掉了
        if item.kind in (RowKind.COURSE, RowKind.SUBTOTAL):
            same_nature = item.nature_group == prev_nature
            set_vmerge(cells[1], "continue" if same_nature else "restart")
            if same_nature:
                set_tc_text(cells[1], "")

        prev_category = item.category_group
        prev_nature = item.nature_group
        append_row(table, tr)
    return len(rows)


# --------------------------------------------------------------------------
# 附表2 / 附表3 / 主要数据
# --------------------------------------------------------------------------


def _fill_structure(
    doc, courses: list[PlanCourse], quotas: dict[str, dict] | None = None
) -> None:
    table = doc.tables[TABLE_STRUCTURE]
    rows = build_structure(courses, quotas)
    remark = structure_remark(courses, quotas)
    for data, row in zip(rows, table.rows[2:]):  # 前两行是表头
        cells = row_cells(row._tr)
        values = [
            data.index, data.category, data.nature, data.count,
            data.credits, data.theory, data.practice, data.total, remark,
        ]
        if len(cells) == len(values):
            for cell, value in zip(cells, values):
                set_tc_text(cell, value)
            continue
        # 总计行把前几格并成一格，少几格就从后往前对齐
        offset = len(values) - len(cells)
        for cell, value in zip(cells, values[offset:]):
            set_tc_text(cell, value)


def _fill_certs(doc, plan: Plan) -> None:
    table = doc.tables[TABLE_CERTS]
    model = clone_row(table.rows[1]._tr) if len(table.rows) > 1 else None
    for row in list(table.rows[1:]):
        drop_row(row._tr)
    if model is None:
        return
    for index, cert in enumerate(plan.certs, start=1):
        tr = clone_row(model)
        cells = row_cells(tr)
        info = cert.certificate
        values = [
            str(index),
            info.name if info else "",
            info.type if info else "",
            info.level if info else "",
            str(int(cert.credits)) if float(cert.credits).is_integer() else str(cert.credits),
            cert.exempt or "",
            "",
        ]
        for cell, value in zip(cells, values):
            set_tc_text(cell, value)
        append_row(table, tr)


def _fill_key_figures(
    doc, plan: Plan, courses: list[PlanCourse], quotas: dict[str, dict] | None = None
) -> None:
    table = doc.tables[TABLE_KEY_FIGURES]
    major_name = plan.major.name if plan.major else ""
    figures = build_key_figures(courses, major_name, quotas)
    #: (行, 值所在格, 取哪个数) —— 模板是「标签|值|标签|值」的两列布局
    plan_rows: list[tuple[int, list[tuple[int, str]]]] = [
        (0, [(2, "专业名称")]),
        (1, [(2, "课程总门数"), (4, "专业基础课程门数")]),
        (2, [(2, "专业核心课程门数"), (4, "专业群选修课门数")]),
        (3, [(2, "必修课门数"), (4, "选修课门数")]),
        (4, [(2, "总学时"), (4, "总学分")]),
        (5, [(2, "实践学时"), (4, "实践学时占比")]),
        (6, [(2, "公共基础课程学时"), (4, "公共基础课程学时占比")]),
        (7, [(2, "选修课学时"), (4, "选修课学时占比")]),
        (8, [(2, "毕业设计周"), (4, "岗位实习周")]),
    ]
    for row_index, targets in plan_rows:
        if row_index >= len(table.rows):
            break
        cells = row_cells(table.rows[row_index]._tr)
        for cell_index, key in targets:
            if cell_index < len(cells):
                set_tc_text(cells[cell_index], figures.get(key, ""))


def _fill_rows(table, rows: list[list[str]], *, header_rows: int = 1) -> None:
    """用数据行替换掉模板里的空行/示例行。

    模板给的行数是固定的（七八行），实际课程可能二三十门，所以要按
    需要克隆行；数据少于模板行数时把多余的删掉，免得留下一堆空行。
    """
    body = list(table.rows[header_rows:])
    if not body:
        return
    model = clone_row(body[0]._tr)
    width = len(row_cells(model))
    for row in body:
        drop_row(row._tr)
    for values in rows:
        tr = clone_row(model)
        cells = row_cells(tr)
        for cell, value in zip(cells, list(values)[:width]):
            set_tc_text(cell, value)
        # 数据列比模板少时，把剩下的格子清空
        for cell in cells[len(values):]:
            set_tc_text(cell, "")
        append_row(table, tr)


#: 正文里「包括……等N门必修课程。」那几句所在的小标题
COURSE_LIST_SECTIONS: tuple[tuple[str, str, bool], ...] = (
    ("（一）公共基础课程", "公共基础", True),
    ("1.专业基础课", "专业基础", False),
    ("2.专业核心课", "专业核心", False),
    ("3.专业拓展课", "专业拓展", False),
    ("4.集中实践课", "集中实践", False),
)

#: 一句话里最多点几门课，再多就省略
COURSE_LIST_LIMIT = 6


def _course_sentence(names: list[str], count: float, nature_word: str) -> str:
    """造一句「包括 A、B、C、……等 N 门必修课程。」"""
    shown = names[:COURSE_LIST_LIMIT]
    body = "、".join(shown)
    if len(names) > len(shown):
        body += "、……"
    total = int(count) if float(count).is_integer() else count
    tail = "门必修课程或教学环节。" if nature_word == "实践" else f"门{nature_word}课程。"
    return f"包括{body}等{total}{tail}"


def _fill_course_lists(doc, courses: list[PlanCourse], quotas: dict[str, dict]) -> None:
    """把正文里「包括***、……等***门」的句子换成真实课程名。

    模板用 `***` 占位，定稿时要手填。课程名和门数系统都有，没必要让
    专业负责人再抄一遍——抄的过程正是正文和附表对不上的来源。

    定位方式是**从头线性扫一遍、记住当前小节**，不能按标题文字建索引：
    模板前面有目录，目录项和正文标题同名，按文字找会落到目录上。
    """
    from ..enums import Category, Nature

    from .docx_utils import set_paragraph_text
    from .layout import totals_of

    headings = {heading: value for heading, value, _ in COURSE_LIST_SECTIONS}
    current: Category | None = None

    for paragraph in doc.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue

        matched = headings.get(text)
        if matched is not None:
            current = Category(matched)
            continue
        # 碰到别的编号标题就离开当前小节，免得往下串
        if current is not None and text.startswith(("（", "一、", "二、", "七、", "八、")):
            current = None
        if current is None or not text.startswith("包括") or "门" not in text:
            continue
        if "设置及要求" in text:
            current = None
            continue

        rows = [c for c in courses if c.category == current]
        required = [c for c in rows if c.nature == Nature.REQUIRED]
        elective = [c for c in rows if c.nature != Nature.REQUIRED]

        if "选修" in text:
            if not elective:
                continue
            figures = totals_of(elective, quotas.get(current.value))
            sentence = _course_sentence(
                [c.name for c in elective], figures["count"], "选修"
            )
        else:
            if not required:
                continue
            word = "实践" if current is Category.PRACTICE else "必修"
            sentence = _course_sentence(
                [c.name for c in required], float(len(required)), word
            )
        set_paragraph_text(paragraph, sentence)


def _fill_course_goals(doc, courses: list[PlanCourse]) -> int:
    """表5-9：按课程类别分别列出每门课的目标、内容、要求。"""
    from ..enums import Category

    filled = 0
    for category in Category:
        index = TABLE_COURSE_GOALS.get(category.value)
        if index is None or index >= len(doc.tables):
            continue
        picked = [c for c in courses if c.category == category]
        rows = [
            [
                str(order),
                course.name,
                course.goal or "",
                course.content or "",
                course.requirement or "",
            ]
            for order, course in enumerate(picked, start=1)
        ]
        if not rows:
            # 一门课都没有时留一行空的，保持表格结构
            rows = [["", "", "", "", ""]]
        _fill_rows(doc.tables[index], rows)
        filled += len(picked)
    return filled


def _fill_ability_tables(doc, plan: Plan) -> None:
    """表3 岗位与典型工作任务，表4 任务对应的素质/知识/能力。"""
    abilities = sorted(plan.abilities, key=lambda a: a.sort_order)

    # 表3：同一岗位下的多条任务合并成一行，避免岗位重复列
    grouped: dict[str, list[str]] = {}
    for item in abilities:
        post = (item.post or "").strip() or "（未填写）"
        task = (item.task or "").strip()
        if task:
            grouped.setdefault(post, []).append(task)
        else:
            grouped.setdefault(post, [])
    posts = [
        [str(order), post, "；".join(tasks)]
        for order, (post, tasks) in enumerate(grouped.items(), start=1)
    ] or [["", "", ""]]
    if TABLE_POSTS < len(doc.tables):
        _fill_rows(doc.tables[TABLE_POSTS], posts)

    rows = [
        [
            str(order),
            item.task or "",
            item.quality or "",
            item.knowledge or "",
            item.ability or "",
        ]
        for order, item in enumerate(abilities, start=1)
    ] or [["", "", "", "", ""]]
    if TABLE_ABILITY < len(doc.tables):
        _fill_rows(doc.tables[TABLE_ABILITY], rows)


def _fill_change_log(doc, plan: Plan) -> None:
    """表17 变更登记表。

    验收标准点名要求「变更登记表自动填写」。表是「标签 | 内容」两列，
    只填第一行的变更内容描述，后面的审核签字栏留给人工。
    """
    if TABLE_CHANGE_LOG >= len(doc.tables):
        return
    from sqlalchemy.orm import object_session

    from ..models import PlanChange, User

    if plan.parent_id is None and not plan.change_reason:
        return

    session = object_session(plan)
    record = None
    if session is not None:
        record = (
            session.query(PlanChange).filter(PlanChange.new_plan_id == plan.id).first()
        )

    parts = [f"变更理由：{plan.change_reason or (record.reason if record else '')}"]
    if record is not None:
        parts.append(f"变更内容：{record.summary or '待确认'}")
        parts.append(f"版本：v{record.from_version} → v{record.to_version}")
        if record.confirmed_by and session is not None:
            confirmer = session.get(User, record.confirmed_by)
            when = record.confirmed_at.strftime("%Y年%m月%d日") if record.confirmed_at else ""
            parts.append(f"教务处确认：{confirmer.name if confirmer else ''} {when}".strip())
    table = doc.tables[TABLE_CHANGE_LOG]
    cells = row_cells(table.rows[0]._tr)
    if len(cells) >= 2:
        set_tc_text(cells[1], "\n".join(parts))


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------


def render_plan(
    plan: Plan,
    *,
    weeks: TeachingWeeks | None = None,
    clean_notes: bool = True,
) -> bytes:
    """导出一份方案的 Word，返回文件字节。

    `clean_notes` 对应模板里那句「最后定稿的版本应当将蓝色字体的备注
    说明删除」。
    """
    path = template_path()
    if not path.exists():
        raise TemplateError(f"找不到模板文件：{path}")

    doc = Document(str(path))
    courses = sorted(plan.courses, key=lambda c: c.sort_order)
    quotas = plan.elective_quotas or {}

    _fill_cover(doc, plan)
    _fill_placeholders(doc, plan, courses)
    _fill_chapters(doc, plan)
    _fill_ability_tables(doc, plan)
    _fill_course_lists(doc, courses, quotas)
    _fill_course_goals(doc, courses)
    _fill_schedule(doc, courses, weeks or TeachingWeeks(), quotas)
    _fill_structure(doc, courses, quotas)
    _fill_certs(doc, plan)
    _fill_key_figures(doc, plan, courses, quotas)
    _fill_change_log(doc, plan)
    if clean_notes:
        drop_blue_notes(doc)

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def plan_filename(plan: Plan) -> str:
    major = plan.major.name if plan.major else "方案"
    safe = "".join(char for char in major if char not in '\\/:*?"<>|')
    return f"{safe}专业人才培养方案_{plan.grade_year}级_v{plan.version}.docx"

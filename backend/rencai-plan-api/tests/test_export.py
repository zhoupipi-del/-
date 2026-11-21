"""Word 导出。

核心断言是**结构和数字都要对得上学校模板**：附表1 必须是 16 列、
表头三行合并、课程类别纵向合并、小计行格数正确；附表1、附表2、
主要数据三处的数字必须同源，不能互相矛盾。
"""

from __future__ import annotations

import io

import docx
import pytest
from docx.oxml.ns import qn

from app.enums import Category, Nature
from app.export.exporter import TABLE_KEY_FIGURES, TABLE_SCHEDULE, TABLE_STRUCTURE
from app.export.exporter import plan_filename, render_plan
from app.export.layout import RowKind, build_rows
from tests.conftest import core_course, make_course, make_plan, slot


def _render(plan) -> docx.Document:
    return docx.Document(io.BytesIO(render_plan(plan)))


def _tcs(table, index):
    return table.rows[index]._tr.findall(qn("w:tc"))


def _vmerge(tc) -> str | None:
    tcPr = tc.find(qn("w:tcPr"))
    if tcPr is None:
        return None
    node = tcPr.find(qn("w:vMerge"))
    if node is None:
        return None
    return node.get(qn("w:val")) or "continue"


@pytest.fixture()
def sample_plan(db, org):
    """一份小而全的方案：五个类别都有课，公共基础还有选修。"""
    courses = [
        make_course(
            name="思想道德与法治", code="010037", category=Category.PUBLIC,
            credits=3, theory_hours=40, practice_hours=8, exam="考试",
            schedules=[slot(1, 2, start_week=6, end_week=15), slot(2, 2, start_week=2, end_week=15)],
        ),
        make_course(
            name="大学英语", code="08203471", category=Category.PUBLIC,
            credits=8, theory_hours=128, practice_hours=0, exam="考试",
            schedules=[slot(1, 4, start_week=5, end_week=18)],
        ),
        make_course(
            name="高等数学", code="05203467", category=Category.PUBLIC, nature=Nature.RESTRICTED,
            credits=3.5, theory_hours=56, practice_hours=0, exam="考查", remark="限选",
            schedules=[slot(1, 4, start_week=5, end_week=18)],
        ),
        make_course(
            name="无机化学", code="10444204", category=Category.BASIC,
            credits=3, theory_hours=37, practice_hours=8, exam="考试", remark="群课",
            schedules=[slot(1, 3, start_week=5, end_week=19)],
        ),
        core_course(
            "水环境监测", code="10430106", credits=4.5, theory_hours=36,
            practice_hours=36, exam="考试", remark="◎",
            schedules=[slot(3, 4, marks="◎", start_week=2, end_week=19)],
        ),
        make_course(
            name="碳排放监测", code="03043953", category=Category.EXTEND, nature=Nature.ELECTIVE,
            credits=4.5, theory_hours=36, practice_hours=36, exam="考查",
            schedules=[slot(5, 8, start_week=2, end_week=10)],
        ),
        make_course(
            name="岗位实习", code="90583302", category=Category.PRACTICE,
            credits=24, theory_hours=0, practice_hours=480, exam="考查",
            schedules=[slot(5, None, weeks=8), slot(6, None, weeks=16)],
        ),
    ]
    return make_plan(db, org, courses=courses)


# ==========================================================================
# 结构
# ==========================================================================


def test_导出的是有效docx(sample_plan):
    payload = render_plan(sample_plan)
    assert payload[:2] == b"PK"  # docx 是 zip
    doc = docx.Document(io.BytesIO(payload))
    assert len(doc.tables) >= 15


def test_附表1是十六列(sample_plan):
    table = _render(sample_plan).tables[TABLE_SCHEDULE]
    assert len(table.columns) == 16


def test_附表1表头三行合并没被破坏(sample_plan):
    table = _render(sample_plan).tables[TABLE_SCHEDULE]
    assert table.rows[0].cells[0].text.strip() == "课程类别"
    # 第 1 行是「学时」跨 3 列、「教学周及周学时分配」跨 6 列
    header = _tcs(table, 0)
    spans = []
    for tc in header:
        tcPr = tc.find(qn("w:tcPr"))
        node = tcPr.find(qn("w:gridSpan")) if tcPr is not None else None
        spans.append(int(node.get(qn("w:val"))) if node is not None else 1)
    assert 3 in spans and 6 in spans
    # 第 3 行是六个学期
    assert [c.text.strip() for c in table.rows[2].cells][9:15] == [
        "一学期", "二学期", "三学期", "四学期", "五学期", "六学期"
    ]


def test_教学周四行保留(sample_plan):
    table = _render(sample_plan).tables[TABLE_SCHEDULE]
    labels = [table.rows[i].cells[0].text.strip() for i in range(3, 7)]
    assert labels == ["全部教学活动（周）", "教学准备（周）", "考核总结（周）", "课堂教学（周）"]


def test_课程类别纵向合并(sample_plan):
    """同一类别的连续行，第一行 restart，后续 continue。"""
    table = _render(sample_plan).tables[TABLE_SCHEDULE]
    modes = [_vmerge(_tcs(table, i)[0]) for i in range(7, 10)]
    assert modes[0] == "restart"
    assert modes[1:] == ["continue", "continue"]


def test_小计行是十五格合计行是十四格(sample_plan):
    """格数不对就说明合并单元格没套上，表会错位。"""
    table = _render(sample_plan).tables[TABLE_SCHEDULE]
    counts = {len(_tcs(table, i)) for i in range(7, len(table.rows))}
    assert 16 in counts, "缺课程行"
    assert 15 in counts, "缺小计行"
    assert 14 in counts, "缺合计行"
    assert 13 in counts, "缺总计行"


def test_数字用西文字体(sample_plan):
    """宋体的数字是全角的，8 位课程编码会撑出格，必须用 Times New Roman。"""
    table = _render(sample_plan).tables[TABLE_SCHEDULE]
    for tc in _tcs(table, 7):
        for run in tc.iter(qn("w:r")):
            fonts = run.find(qn("w:rPr"))
            if fonts is None:
                continue
            node = fonts.find(qn("w:rFonts"))
            if node is not None and node.get(qn("w:ascii")):
                assert node.get(qn("w:ascii")) == "Times New Roman"
                return
    pytest.fail("没有设置西文字体")


# ==========================================================================
# 内容
# ==========================================================================


def test_课程按类别顺序排(sample_plan):
    table = _render(sample_plan).tables[TABLE_SCHEDULE]
    names = []
    for row in table.rows[7:]:
        cells = [c.text.strip() for c in row.cells]
        if len(cells) >= 16 and cells[3] and cells[3] not in ("小计", "合计"):
            if cells[1] in ("小计", "合计") or cells[0] in ("总计", "所占百分比", "周学时数"):
                continue
            names.append(cells[3])
    assert names.index("思想道德与法治") < names.index("无机化学") < names.index("水环境监测")
    assert names[-1] == "岗位实习"


def test_排课按附表写法回写(sample_plan):
    table = _render(sample_plan).tables[TABLE_SCHEDULE]
    for row in table.rows[7:]:
        cells = [c.text.strip() for c in row.cells]
        if len(cells) >= 16 and cells[3] == "思想道德与法治":
            assert cells[9] == "2（6-15）"
            assert cells[10] == "2（2-15）"
            return
    pytest.fail("没找到思想道德与法治")


def test_带符号的排课(db, org):
    row = make_course(name="专业课", schedules=[slot(1, 0.5, marks="※", start_week=2, end_week=19)])
    plan = make_plan(db, org, courses=[row])
    table = _render(plan).tables[TABLE_SCHEDULE]
    texts = [c.text.strip() for c in table.rows[7].cells]
    assert texts[9] == "0.5+※（2-19）"


def test_标题替换成专业名(sample_plan):
    """模板用 `***` 占位，导出时要换成真实专业名。"""
    doc = _render(sample_plan)
    titles = [
        p.text
        for p in doc.paragraphs
        if p.text.strip().startswith("附表") and "教学计划进程表" in p.text
    ]
    assert titles, "没找到附表1 的标题"
    assert "***" not in titles[0]
    assert "环境监测技术" in titles[0]


def test_没填的占位符保持原样(sample_plan):
    """企业名称、教研室这些只有专业负责人知道，不能瞎编。"""
    doc = _render(sample_plan)
    body = "\n".join(p.text for p in doc.paragraphs)
    assert "（企业名称）" in body


def test_封面填了专业和年级(sample_plan):
    doc = _render(sample_plan)
    head = "\n".join(p.text for p in doc.paragraphs[:25])
    assert "环境监测技术（520801）" in head
    assert "2026级" in head


# ==========================================================================
# 数字一致性 —— 验收标准「正文与附表数字无矛盾」
# ==========================================================================


def _grand_row(table):
    for row in table.rows[7:]:
        cells = [c.text.strip() for c in row.cells]
        if cells and cells[0] == "总计":
            return cells
    raise AssertionError("附表1 没有总计行")


def test_附表1总计等于各课相加(sample_plan):
    table = _render(sample_plan).tables[TABLE_SCHEDULE]
    cells = _grand_row(table)
    expected_theory = sum(c.theory_hours for c in sample_plan.courses)
    expected_practice = sum(c.practice_hours for c in sample_plan.courses)
    assert cells[6] == str(expected_theory)
    assert cells[7] == str(expected_practice)
    assert cells[5] == str(expected_theory + expected_practice)


def test_附表2总计与附表1一致(sample_plan):
    doc = _render(sample_plan)
    schedule = _grand_row(doc.tables[TABLE_SCHEDULE])
    structure = [c.text.strip() for c in doc.tables[TABLE_STRUCTURE].rows[-1].cells]
    # 附表2 最后一行：… 门数 学分 理论 实践 合计
    assert structure[-5] == schedule[4], "学分对不上"
    assert structure[-4] == schedule[6], "理论学时对不上"
    assert structure[-3] == schedule[7], "实践学时对不上"
    assert structure[-2] == schedule[5], "总学时对不上"


def test_主要数据与附表1一致(sample_plan):
    doc = _render(sample_plan)
    schedule = _grand_row(doc.tables[TABLE_SCHEDULE])
    figures = {}
    for row in doc.tables[TABLE_KEY_FIGURES].rows:
        cells = [c.text.strip() for c in row.cells]
        if len(cells) < 5:
            continue
        for label, value in ((1, 2), (3, 4)):
            if cells[label] and cells[label] != cells[value]:
                figures[cells[label]] = cells[value]
    assert figures["总学时"] == schedule[5]
    assert figures["总学分"] == schedule[4]
    assert figures["实践学时"] == schedule[7]


def test_百分比行加起来是一百(sample_plan):
    table = _render(sample_plan).tables[TABLE_SCHEDULE]
    for row in table.rows[7:]:
        cells = [c.text.strip() for c in row.cells]
        if cells and cells[0] == "所占百分比":
            theory = float(cells[6].rstrip("%"))
            practice = float(cells[7].rstrip("%"))
            assert abs(theory + practice - 100) < 0.05
            return
    pytest.fail("没有所占百分比行")


# ==========================================================================
# 选修组计划值
# ==========================================================================


def test_选修组小计用计划值而不是求和(db, org):
    """学校列一批选修课写明「不少于N学分」，小计填的是学生实际修够的数。"""
    courses = [
        make_course(
            name=f"选修{i}", category=Category.PUBLIC, nature=Nature.ELECTIVE,
            credits=2, theory_hours=32, practice_hours=0,
        )
        for i in range(5)
    ]
    plan = make_plan(db, org, courses=courses)
    plan.elective_quotas = {
        "公共基础": {
            "min_credits": 4, "count": 2, "credits": 4,
            "theory_hours": 64, "practice_hours": 0, "total_hours": 64,
        }
    }
    db.flush()

    table = _render(plan).tables[TABLE_SCHEDULE]
    subtotal = None
    for row in table.rows[7:]:
        cells = [c.text.strip() for c in row.cells]
        if len(cells) >= 16 and cells[2] == "小计":
            subtotal = cells
            break
    assert subtotal is not None
    # 列出的 5 门共 10 学分 160 学时，小计应当是计划值 4 学分 64 学时
    assert subtotal[4] == "4"
    assert subtotal[5] == "64"


def test_选修组标签带学分下限(db, org):
    courses = [
        make_course(
            name="选修课", category=Category.PUBLIC, nature=Nature.ELECTIVE,
            credits=2, theory_hours=32, practice_hours=0,
        )
    ]
    plan = make_plan(db, org, courses=courses)
    plan.elective_quotas = {"公共基础": {"min_credits": 8, "credits": 8, "theory_hours": 128, "practice_hours": 0}}
    db.flush()
    table = _render(plan).tables[TABLE_SCHEDULE]
    labels = [c.text.strip() for row in table.rows[7:] for c in row.cells[1:2]]
    assert any("不少于8学分" in label for label in labels)


def test_没配计划值时退回求和(db, org):
    courses = [
        make_course(
            name="选修课", category=Category.PUBLIC, nature=Nature.ELECTIVE,
            credits=2, theory_hours=32, practice_hours=0,
        )
    ]
    plan = make_plan(db, org, courses=courses)
    table = _render(plan).tables[TABLE_SCHEDULE]
    for row in table.rows[7:]:
        cells = [c.text.strip() for c in row.cells]
        if len(cells) >= 16 and cells[2] == "小计":
            assert cells[4] == "2"
            return
    pytest.fail("没有小计行")


# ==========================================================================
# 杂项
# ==========================================================================


def test_空方案也能导出(db, org):
    """一门课都没有时不能崩，教务处可能就想看个空壳。"""
    plan = make_plan(db, org, courses=[])
    doc = _render(plan)
    assert len(doc.tables[TABLE_SCHEDULE].columns) == 16


def test_文件名带专业和年级(sample_plan):
    name = plan_filename(sample_plan)
    assert "环境监测技术" in name
    assert "2026" in name
    assert name.endswith(".docx")
    assert "/" not in name and "\\" not in name


def test_模板缺失时报错而不是生成空文档(sample_plan, monkeypatch):
    from app.export import exporter

    monkeypatch.setenv("PLAN_TEMPLATE", "/nowhere/missing.docx")
    with pytest.raises(exporter.TemplateError, match="找不到模板"):
        render_plan(sample_plan)


def test_行数随课程数增长(db, org):
    few = make_plan(db, org, courses=[make_course(name="课A")])
    rows_few = len(_render(few).tables[TABLE_SCHEDULE].rows)
    more = make_plan(
        db, org, year="2027",
        courses=[make_course(name=f"课{i}") for i in range(10)],
    )
    rows_more = len(_render(more).tables[TABLE_SCHEDULE].rows)
    assert rows_more > rows_few


# ==========================================================================
# 核查与导出必须同源
# ==========================================================================


def test_核查的汇总和导出的附表数字一致(db, org):
    """两边算法不一致的话，教务处会看到核查说不合格、附表却显示合格。

    选修组的计划值是最容易出分歧的地方：导出按计划值，核查要是按
    所列课程求和，实践占比能差好几个百分点。
    """
    from app.rules.context import summarize

    courses = [
        make_course(
            name=f"选修{i}", category=Category.PUBLIC, nature=Nature.ELECTIVE,
            credits=2, theory_hours=32, practice_hours=0,
        )
        for i in range(5)
    ] + [
        make_course(
            name="实训课", category=Category.PRACTICE,
            credits=10, theory_hours=0, practice_hours=200,
        )
    ]
    plan = make_plan(db, org, courses=courses)
    plan.elective_quotas = {
        "公共基础": {
            "count": 2, "credits": 4, "theory_hours": 64,
            "practice_hours": 0, "total_hours": 64,
        }
    }
    db.flush()

    summary = summarize(list(plan.courses), plan.elective_quotas)
    schedule = _grand_row(_render(plan).tables[TABLE_SCHEDULE])

    assert str(summary.credits).rstrip("0").rstrip(".") == schedule[4]
    assert str(summary.theory) == schedule[6]
    assert str(summary.practice) == schedule[7]
    assert str(summary.hours) == schedule[5]


def test_核查的占比按计划值算(db, org):
    """列出 5 门选修共 160 学时，计划只修 64 学时，占比要按 64 算。"""
    from app.rules.context import summarize

    courses = [
        make_course(
            name=f"选修{i}", category=Category.PUBLIC, nature=Nature.ELECTIVE,
            credits=2, theory_hours=32, practice_hours=0,
        )
        for i in range(5)
    ] + [
        make_course(
            name="实训", category=Category.PRACTICE,
            credits=4, theory_hours=0, practice_hours=64,
        )
    ]
    plan = make_plan(db, org, courses=courses)
    plan.elective_quotas = {
        "公共基础": {"count": 2, "credits": 4, "theory_hours": 64,
                   "practice_hours": 0, "total_hours": 64}
    }
    db.flush()
    summary = summarize(list(plan.courses), plan.elective_quotas)
    # 64 理论 + 64 实践 = 128，实践占一半；不按计划值的话是 64/224≈29%
    assert summary.hours == 128
    assert summary.practice_ratio == 0.5


# ==========================================================================
# 课程目标表、职业面向、变更登记表
# ==========================================================================

TABLE_POSTS = 2
TABLE_ABILITY = 3
TABLE_GOALS = {"公共基础": 4, "专业基础": 5, "专业核心": 6, "专业拓展": 7, "集中实践": 8}
TABLE_CHANGE_LOG = 16


def _table_rows(table, header_rows: int = 1) -> list[list[str]]:
    return [
        [c.text.strip() for c in row.cells] for row in table.rows[header_rows:]
    ]


def test_课程目标表按类别分开填(sample_plan):
    doc = _render(sample_plan)
    public = _table_rows(doc.tables[TABLE_GOALS["公共基础"]])
    names = [r[1] for r in public if r[1]]
    assert "思想道德与法治" in names
    assert "大学英语" in names
    # 专业核心课只出现在核心课那张表里
    core = [r[1] for r in _table_rows(doc.tables[TABLE_GOALS["专业核心"]]) if r[1]]
    assert core == ["水环境监测"]
    assert "水环境监测" not in names


def test_课程目标表写进目标内容要求(sample_plan):
    doc = _render(sample_plan)
    rows = _table_rows(doc.tables[TABLE_GOALS["专业核心"]])
    row = next(r for r in rows if r[1] == "水环境监测")
    assert row[2], "课程目标没填进去"
    assert row[3], "主要内容没填进去"
    assert row[4], "教学要求没填进去"


def test_课程目标表行数随课程数增长(db, org):
    courses = [
        make_course(name=f"基础课{i}", category=Category.BASIC) for i in range(12)
    ]
    plan = make_plan(db, org, courses=courses)
    rows = _table_rows(_render(plan).tables[TABLE_GOALS["专业基础"]])
    assert len([r for r in rows if r[1]]) == 12


def test_没有某类课时表格不会残留示例行(db, org):
    """模板自带示例文字，一门课都没有时必须清掉。"""
    plan = make_plan(db, org, courses=[make_course(name="只有一门基础课")])
    rows = _table_rows(_render(plan).tables[TABLE_GOALS["专业核心"]])
    assert all(not r[1] for r in rows), f"核心课表残留了内容：{rows}"


def test_职业面向表合并同一岗位的多条任务(db, org):
    from app.models import PlanAbility

    plan = make_plan(db, org, courses=[make_course(name="课A")])
    plan.abilities = [
        PlanAbility(post="环境监测员", task="地表水采样", quality="严谨",
                    knowledge="水质标准", ability="独立完成采样", sort_order=0),
        PlanAbility(post="环境监测员", task="大气采样", quality="规范",
                    knowledge="大气标准", ability="完成例行监测", sort_order=1),
        PlanAbility(post="运维员", task="设备运维", quality="责任心",
                    knowledge="系统原理", ability="排查故障", sort_order=2),
    ]
    db.flush()
    doc = _render(plan)

    posts = [r for r in _table_rows(doc.tables[TABLE_POSTS]) if r[1]]
    assert len(posts) == 2, "同一岗位应该合并成一行"
    assert posts[0][2] == "地表水采样；大气采样"

    # 表4 是一条任务一行，不合并
    abilities = [r for r in _table_rows(doc.tables[TABLE_ABILITY]) if r[1]]
    assert len(abilities) == 3
    assert abilities[0][1] == "地表水采样"
    assert abilities[0][2] == "严谨"
    assert abilities[0][3] == "水质标准"
    assert abilities[0][4] == "独立完成采样"


def test_变更登记表自动填写(db, org):
    """验收标准点名要求的：已发布方案变更后，登记表自动填上。"""
    from app.models import PlanChange

    plan = make_plan(db, org, courses=[make_course(name="课A")])
    plan.parent_id = plan.id
    plan.change_reason = "按新指导意见调整"
    db.add(
        PlanChange(
            major_id=plan.major_id, old_plan_id=plan.id, new_plan_id=plan.id,
            from_version=1, to_version=2, reason=plan.change_reason,
            summary="新增「碳排放监测」",
        )
    )
    db.flush()

    text = _render(plan).tables[TABLE_CHANGE_LOG].rows[0].cells[1].text
    assert "按新指导意见调整" in text
    assert "新增「碳排放监测」" in text
    assert "v1 → v2" in text


def test_没变更时登记表留空(sample_plan):
    """首版方案不该凭空冒出变更记录。"""
    text = _render(sample_plan).tables[TABLE_CHANGE_LOG].rows[0].cells[1].text
    assert not text.strip()


# ==========================================================================
# 正文里的课程清单句
# ==========================================================================


def _body(doc) -> list[str]:
    return [p.text.strip() for p in doc.paragraphs]


def test_正文课程清单句自动填课程名(sample_plan):
    """模板写的是「包括***、***、……等***门必修课程。」，让老师再抄一遍
    正是正文和附表对不上的来源。"""
    lines = _body(_render(sample_plan))
    basics = [t for t in lines if t.startswith("包括") and "无机化学" in t]
    assert basics, "专业基础课的清单句没被填"
    assert "***" not in basics[0]
    # 公共基础那句也要填上真实课程
    publics = [t for t in lines if t.startswith("包括") and "大学英语" in t]
    assert publics and "***" not in publics[0]


def test_课程清单句的门数与附表一致(db, org):
    courses = [
        make_course(name=f"基础课{i}", category=Category.BASIC) for i in range(3)
    ] + [
        core_course(f"核心课{i}") for i in range(4)
    ]
    plan = make_plan(db, org, courses=courses)
    doc = _render(plan)
    lines = _body(doc)
    assert any("等3门必修课程" in t for t in lines), "专业基础课门数不对"
    assert any("等4门必修课程" in t for t in lines), "专业核心课门数不对"


def test_课程多时只点前几门再省略(db, org):
    courses = [make_course(name=f"基础课{i}", category=Category.BASIC) for i in range(12)]
    plan = make_plan(db, org, courses=courses)
    line = next(t for t in _body(_render(plan)) if "基础课0" in t)
    assert "……" in line
    assert "等12门必修课程" in line
    # 只点 6 门，不是把 12 门全列出来
    assert line.count("、") <= 6


def test_选修门数按计划值填(db, org):
    """列了 5 门选修但计划只修 2 门，正文要写 2 门。"""
    courses = [
        make_course(
            name=f"选修{i}", category=Category.EXTEND, nature=Nature.ELECTIVE,
            credits=2, theory_hours=32, practice_hours=0,
        )
        for i in range(5)
    ]
    plan = make_plan(db, org, courses=courses)
    plan.elective_quotas = {
        "专业拓展": {"count": 2, "credits": 4, "theory_hours": 64,
                   "practice_hours": 0, "total_hours": 64}
    }
    db.flush()
    lines = _body(_render(plan))
    assert any("等2门选修课程" in t for t in lines)


def test_必修选修总门数与计划值一致(db, org):
    courses = [make_course(name="必修课", category=Category.BASIC)] + [
        make_course(
            name=f"选修{i}", category=Category.EXTEND, nature=Nature.ELECTIVE,
            credits=2, theory_hours=32, practice_hours=0,
        )
        for i in range(5)
    ]
    plan = make_plan(db, org, courses=courses)
    plan.elective_quotas = {
        "专业拓展": {"count": 2, "credits": 4, "theory_hours": 64,
                   "practice_hours": 0, "total_hours": 64}
    }
    db.flush()
    lines = _body(_render(plan))
    assert any("必修课1门、选修课2门" in t for t in lines)


def test_只有人知道的占位符不乱填(sample_plan):
    """企业名称、师生比这些系统不知道，宁可留着让人填，也不能编。"""
    lines = _body(_render(sample_plan))
    joined = "\n".join(lines)
    assert "（企业名称）" in joined
    assert any("***:***" in t for t in lines), "师生比占位被动过"

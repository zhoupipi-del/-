"""学期单元格解析器。

测试数据全部来自真实样本（环境监测技术 420801，2026级）附表1 里
出现过的 52 种写法，不是编的。
"""

from __future__ import annotations

import pytest

from app.schedule import (
    MARK_MEANINGS,
    ScheduleParseError,
    SemesterSlot,
    format_cell,
    parse_cell,
    parse_row,
)

#: 样本里出现过的全部不重复写法，照抄
REAL_CELLS = [
    "△", "2（2-19）", "2（2-17）", "4（2-19）", "2（16-19）", "1（2-17）",
    "2（5-12）", "2（6-13）", "4（5-18）", "8（2-10）", "※（2-9）", "0",
    "0.5+※（10-17）", "0.5+※（2-17）", "0.5+※（2-19）", "1  （2-17）",
    "1+※（5-19）", "16", "1（2-19）", "2", "2+※（2-19）", "2+※（2-6）",
    "2+※（5-7）", "2+△（2-10）", "2+△（2-9）", "22", "23", "24", "25",
    "29", "2※（2-19）", "2（12-19）", "2（15-18）", "2（2-11）", "2（2-15）",
    "2（2-18）", "2（2-7）", "2（5-18）", "2（5-19）", "2（6-15）",
    "3（2-18）", "3（5-19）", "4（11-19）", "4（2-10）", "4（2-11）",
    "6（2-11）", "8", "※（10-17）", "※（2-5）", "※（5-12）", "（2-3）", "（4）",
]


def test_样本里的每一种写法都能解析(  ):
    for cell in REAL_CELLS:
        slot = parse_cell(cell, semester=1)
        assert slot.raw == cell
        assert not slot.is_empty, f"{cell!r} 被当成空单元格了"


@pytest.mark.parametrize(
    ("cell", "weekly", "marks", "start", "end"),
    [
        ("2（2-19）", 2.0, "", 2, 19),
        ("4（5-18）", 4.0, "", 5, 18),
        ("3（2-18）", 3.0, "", 2, 18),
        ("1（2-17）", 1.0, "", 2, 17),
        ("8（2-10）", 8.0, "", 2, 10),
    ],
)
def test_周学时加周次(cell, weekly, marks, start, end):
    slot = parse_cell(cell, semester=2)
    assert slot.semester == 2
    assert slot.weekly_hours == weekly
    assert slot.marks == marks
    assert (slot.start_week, slot.end_week) == (start, end)


@pytest.mark.parametrize(
    ("cell", "weekly", "marks", "start", "end"),
    [
        ("0.5+※（10-17）", 0.5, "※", 10, 17),
        ("1+※（5-19）", 1.0, "※", 5, 19),
        ("2+※（2-6）", 2.0, "※", 2, 6),
        ("2+△（2-9）", 2.0, "△", 2, 9),
        ("2+△（2-10）", 2.0, "△", 2, 10),
        # 省掉加号的变体，样本里确实有
        ("2※（2-19）", 2.0, "※", 2, 19),
    ],
)
def test_带符号的周学时(cell, weekly, marks, start, end):
    slot = parse_cell(cell, semester=1)
    assert slot.weekly_hours == weekly
    assert slot.marks == marks
    assert (slot.start_week, slot.end_week) == (start, end)


def test_半学时能解析():
    """0.5 周学时是真实存在的，不能当整数处理。"""
    slot = parse_cell("0.5+※（2-19）", semester=1)
    assert slot.weekly_hours == 0.5


@pytest.mark.parametrize("cell,marks,start,end", [
    ("※（2-9）", "※", 2, 9),
    ("※（10-17）", "※", 10, 17),
    ("※（5-12）", "※", 5, 12),
    ("※（2-5）", "※", 2, 5),
])
def test_只有符号和周次不占周学时(cell, marks, start, end):
    slot = parse_cell(cell, semester=5)
    assert slot.weekly_hours is None
    assert slot.marks == marks
    assert (slot.start_week, slot.end_week) == (start, end)


def test_只有符号贯穿整学期():
    """△ 单独出现，表示集中辅教或课外实践活动，没有具体周次。"""
    slot = parse_cell("△", semester=3)
    assert slot.marks == "△"
    assert slot.weekly_hours is None
    assert slot.start_week is None
    assert not slot.is_empty


@pytest.mark.parametrize(("cell", "start", "end"), [("（2-3）", 2, 3), ("（4）", 4, 4)])
def test_只有周次的集中实践(cell, start, end):
    slot = parse_cell(cell, semester=1)
    assert slot.weekly_hours is None
    assert (slot.start_week, slot.end_week) == (start, end)


@pytest.mark.parametrize(("cell", "weeks"), [("16", 16), ("8", 8), ("2", 2), ("0", 0)])
def test_纯数字是集中实践的周数(cell, weeks):
    """岗位实习那几行，单元格装的是周数不是周学时。"""
    slot = parse_cell(cell, semester=6)
    assert slot.weeks == weeks
    assert slot.weekly_hours is None


def test_多余空格不影响解析():
    """样本里有「1  （2-17）」这种。"""
    slot = parse_cell("1  （2-17）", semester=2)
    assert slot.weekly_hours == 1.0
    assert (slot.start_week, slot.end_week) == (2, 17)


def test_半角括号也能解析():
    assert parse_cell("2(2-19)", semester=1).start_week == 2


def test_空单元格():
    for cell in ("", "   ", "　"):
        assert parse_cell(cell, semester=1).is_empty


def test_看不懂的内容要报错而不是猜():
    """导入时宁可让人工确认，也不要编一个数出来。"""
    for bad in ("随堂", "2（abc）", "见备注"):
        with pytest.raises(ScheduleParseError):
            parse_cell(bad, semester=1)


def test_止周小于起周要报错():
    with pytest.raises(ScheduleParseError):
        parse_cell("2（19-2）", semester=1)


# ---------------------------------------------------------------- 整行


def test_解析一整行只返回非空学期():
    """思想道德与法治：一、二学期各有安排，其余四个学期空着。"""
    slots = parse_row(["2（6-15）", "2（2-15）", "", "", "", ""])
    assert [s.semester for s in slots] == [1, 2]
    assert slots[0].weekly_hours == 2.0
    assert slots[1].start_week == 2


def test_大学体育横跨四个学期():
    slots = parse_row(["2（5-18）", "2（2-18）", "2（2-17）", "1（2-19）", "", ""])
    assert [s.semester for s in slots] == [1, 2, 3, 4]
    assert [s.weekly_hours for s in slots] == [2.0, 2.0, 2.0, 1.0]


# ---------------------------------------------------------------- 回写


@pytest.mark.parametrize("cell", [
    "2（2-19）", "0.5+※（10-17）", "2+△（2-9）", "※（2-9）", "△", "（2-3）", "16",
])
def test_解析再回写保持一致(cell):
    """导出要写回 Word，格式必须和模板一致。"""
    slot = parse_cell(cell, semester=1)
    assert format_cell(slot) == cell


def test_回写单周不写成区间():
    slot = parse_cell("（4）", semester=1)
    assert format_cell(slot) == "（4）"


def test_回写省略加号的变体会规范化():
    """2※（2-19） 回写成规范的 2+※（2-19），语义不变。"""
    slot = parse_cell("2※（2-19）", semester=1)
    assert format_cell(slot) == "2+※（2-19）"


def test_空slot回写成空串():
    assert format_cell(SemesterSlot(semester=1)) == ""


# ---------------------------------------------------------------- 派生计算


def test_按周次算学时():
    """2 周学时 × 第 2–19 周（18 周）= 36 学时，对得上样本里的总学时。"""
    slot = parse_cell("2（2-19）", semester=1)
    assert slot.week_count == 18
    assert slot.computed_hours == 36.0


def test_纯符号不产生学时():
    assert parse_cell("△", semester=1).computed_hours == 0.0


# ---------------------------------------------------------------- 图例


def test_符号含义按学校的约定():
    """这套含义来自方案附表1 注 3，不是通用约定——前端那版写反了。"""
    assert MARK_MEANINGS["△"] == "集中辅教或课外实践活动"
    assert MARK_MEANINGS["※"] == "网络课程"
    assert MARK_MEANINGS["◎"] == "校企课程"
    assert MARK_MEANINGS["●"] == "企业课程"
    assert MARK_MEANINGS["○"] == "学校课程"


def test_圆点别名按企业课程处理():
    """历史数据里有用「•」的，学校模板用的是「●」。"""
    assert parse_cell("•（2-9）", semester=1).marks == "●"


def test_周次越界被拒():
    """和前端 schedule.ts 对齐——前端输不进去的，API 直调也不该能写进来。"""
    import pytest

    from app.schedule import MAX_WEEK, ScheduleParseError, parse_cell

    for bad in ("2（0-19）", f"2（2-{MAX_WEEK + 1}）", "2（0）"):
        with pytest.raises(ScheduleParseError, match="周次要在"):
            parse_cell(bad, semester=1)


def test_边界周次仍然接受():
    from app.schedule import MAX_WEEK, MIN_WEEK, parse_cell

    slot = parse_cell(f"2（{MIN_WEEK}-{MAX_WEEK}）", semester=1)
    assert slot.start_week == MIN_WEEK
    assert slot.end_week == MAX_WEEK

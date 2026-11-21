"""教学进程表里「教学周及周学时分配」单元格的解析与回写。

真实格式取自长沙环境保护职业技术学院《环境监测技术（420801）2026级
人才培养方案》附表1（75 行 × 16 列），样本里 52 种不同写法全部覆盖。

单元格语法::

    [周学时][+符号]（起周-止周）

实际出现过的形态::

    2（2-19）        周学时 2，第 2–19 周
    0.5+※（10-17）   周学时 0.5，网络课程，第 10–17 周
    2+△（2-9）       周学时 2，集中辅教，第 2–9 周
    2※（2-19）       同上，省掉了加号
    ※（2-9）         只有符号和周次，不占周学时
    △               只有符号，贯穿整个学期
    （2-3）          只有周次，集中实践用
    （4）            单周
    16              纯数字，集中实践行里表示「周数」

符号含义见方案附表1 的注 3，**不是**通用约定：

    △ 集中辅教或课外实践活动    ※ 网络课程      ○ 学校课程
    ◎ 校企课程                 ● 企业课程
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# 下面两条标记之间的内容由 shared/schedule-spec.json 生成，不要手改。
# 改常量请改 spec，然后跑 `make sync-schedule`。
# GENERATED-BEGIN schedule-spec
#: 学校在附表1 注 3 里定义的符号。
MARK_MEANINGS: dict[str, str] = {
    '△': '集中辅教或课外实践活动',
    '※': '网络课程',
    '○': '学校课程',
    '◎': '校企课程',
    '●': '企业课程',
}

MARKS: tuple[str, ...] = tuple(MARK_MEANINGS)

#: 全角转半角，外加几种常见的波折号写法
_NORMALIZE = {
    '（': '(',
    '）': ')',
    '－': '-',
    '–': '-',
    '—': '-',
    '~': '-',
    '～': '-',
    '\u3000': ' ',
    '／': '/',
    '．': '.',
    '＋': '+',
}

#: 历史数据里出现过的等价写法
_MARK_ALIASES = {
    '•': '●',
    '·': '●',
    '▲': '△',
}

#: 周次的合法范围。学校的学期是 20 周，留到 30 是给集中实践的长周段余地
MIN_WEEK = 1
MAX_WEEK = 30
# GENERATED-END schedule-spec

_PAREN = re.compile(r"\(([^)]*)\)")
_WEEK_RANGE = re.compile(r"^\s*(\d+)\s*(?:-\s*(\d+))?\s*$")


class ScheduleParseError(ValueError):
    """单元格看不懂。导入时应当把原文留给人工确认，而不是猜。"""


def _normalize(text: str) -> str:
    out = []
    for char in text:
        out.append(_NORMALIZE.get(char, _MARK_ALIASES.get(char, char)))
    return "".join(out).strip()


@dataclass(frozen=True)
class SemesterSlot:
    """一门课在某个学期的排课安排。"""

    semester: int
    #: 周学时；集中实践或纯符号单元格为 None
    weekly_hours: float | None = None
    #: 符号，可能多个，按出现顺序
    marks: str = ""
    start_week: int | None = None
    end_week: int | None = None
    #: 集中实践行里的「周数」（单元格是个纯数字时）
    weeks: int | None = None
    #: 原文，解析不确定时留着给人看
    raw: str = ""

    @property
    def is_empty(self) -> bool:
        return (
            self.weekly_hours is None
            and not self.marks
            and self.start_week is None
            and self.weeks is None
        )

    @property
    def week_count(self) -> int:
        """这门课这学期实际占几周。"""
        if self.weeks is not None:
            return self.weeks
        if self.start_week is None:
            return 0
        return (self.end_week or self.start_week) - self.start_week + 1

    @property
    def computed_hours(self) -> float:
        """周学时 × 周数，用来和总学时对账。"""
        if self.weekly_hours is None:
            return 0.0
        return self.weekly_hours * self.week_count


def parse_cell(text: str, semester: int) -> SemesterSlot:
    """解析一个学期单元格。空单元格返回空 slot。"""
    raw = text or ""
    body = _normalize(raw)
    if not body:
        return SemesterSlot(semester=semester, raw=raw)

    # 1. 先摘出括号里的周次
    start_week: int | None = None
    end_week: int | None = None
    paren = _PAREN.search(body)
    if paren is not None:
        inner = paren.group(1).strip()
        matched = _WEEK_RANGE.match(inner)
        if matched is None:
            raise ScheduleParseError(f"看不懂的周次：{raw!r}")
        start_week = int(matched.group(1))
        end_week = int(matched.group(2)) if matched.group(2) else start_week
        if end_week < start_week:
            raise ScheduleParseError(f"止周小于起周：{raw!r}")
        # 和前端 schedule.ts 保持一致：前端输不进去的，后端也不该收。
        # 否则 API 直调或导入老文件能写进来一个界面上改不了的值。
        if start_week < MIN_WEEK or end_week > MAX_WEEK:
            raise ScheduleParseError(
                f"周次要在 {MIN_WEEK}–{MAX_WEEK} 之间：{raw!r}"
            )
        body = body[: paren.start()] + body[paren.end() :]

    # 2. 剩下的部分里摘符号
    marks = "".join(char for char in body if char in MARK_MEANINGS)
    for char in marks:
        body = body.replace(char, "")

    # 3. 还剩数字的话就是周学时（或集中实践的周数）
    body = body.replace("+", " ").replace("/", " ").strip()
    weekly_hours: float | None = None
    weeks: int | None = None
    if body:
        try:
            value = float(body)
        except ValueError as exc:
            raise ScheduleParseError(f"看不懂的单元格：{raw!r}") from exc
        if start_week is None and not marks:
            # 没有周次也没有符号的纯数字 —— 集中实践行里的「周数」
            weeks = int(value)
        else:
            weekly_hours = value

    return SemesterSlot(
        semester=semester,
        weekly_hours=weekly_hours,
        marks=marks,
        start_week=start_week,
        end_week=end_week,
        weeks=weeks,
        raw=raw,
    )


def parse_row(cells: list[str], *, first_semester: int = 1) -> list[SemesterSlot]:
    """解析一整行的 6 个学期单元格，只返回非空的。"""
    slots = []
    for index, cell in enumerate(cells):
        slot = parse_cell(cell, semester=first_semester + index)
        if not slot.is_empty:
            slots.append(slot)
    return slots


def format_cell(slot: SemesterSlot) -> str:
    """回写成 Word 里的样子。导出时用，要和模板里的写法一致。"""
    if slot.is_empty:
        return ""
    if slot.weeks is not None:
        return str(slot.weeks)

    head = ""
    if slot.weekly_hours is not None:
        head = _trim_number(slot.weekly_hours)
    if slot.marks:
        head = f"{head}+{slot.marks}" if head else slot.marks

    if slot.start_week is None:
        return head
    span = (
        str(slot.start_week)
        if slot.end_week in (None, slot.start_week)
        else f"{slot.start_week}-{slot.end_week}"
    )
    return f"{head}（{span}）"


def _trim_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def describe_marks() -> list[dict[str, str]]:
    """图例，给前端和模板用。"""
    return [{"mark": mark, "meaning": meaning} for mark, meaning in MARK_MEANINGS.items()]

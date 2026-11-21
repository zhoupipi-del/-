"""进程表解析器的契约用例集（后端这一半）。

前端有一份对应的 `src/lib/schedule.contract.test.ts` 读同一个文件。
CI 还会把两边跑出来的结果逐条 diff（见 .github/workflows/ci.yml 的
「前后端解析器一致性」那步），所以任何一边改了行为、另一边没跟上，
构建就会红。

用例集的期望值是拿当时的后端实现跑出来的。它**不证明解析得对**，
只保证两件事：前后端不走偏、改动不悄悄改掉已有行为。
"正确性"由 roundtrip 测试和 scripts/verify_real_plan.py 的对账负责。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.schedule import ScheduleParseError, format_cell, parse_cell

CORPUS = Path(__file__).resolve().parent.parent / "shared" / "schedule-corpus.json"
CASES = json.loads(CORPUS.read_text(encoding="utf-8"))["cases"]

VALID = [c for c in CASES if not c["error"]]
INVALID = [c for c in CASES if c["error"]]


def _label(case: dict) -> str:
    return repr(case["input"])


@pytest.mark.parametrize("case", VALID, ids=[_label(c) for c in VALID])
def test_解析结果与用例集一致(case):
    slot = parse_cell(case["input"], semester=1)
    want = case["parsed"]
    assert slot.weekly_hours == want["weeklyHours"]
    assert slot.marks == want["marks"]
    assert slot.start_week == want["startWeek"]
    assert slot.end_week == want["endWeek"]
    assert slot.weeks == want["weeks"]
    assert slot.week_count == want["weekCount"]
    assert slot.computed_hours == pytest.approx(want["computedHours"])
    assert slot.is_empty == want["isEmpty"]


@pytest.mark.parametrize("case", VALID, ids=[_label(c) for c in VALID])
def test_回写结果与用例集一致(case):
    assert format_cell(parse_cell(case["input"], semester=1)) == case["formatted"]


@pytest.mark.parametrize("case", INVALID, ids=[_label(c) for c in INVALID])
def test_该报错的稳定报错(case):
    """错的要一直错。某天悄悄变成能解析，等于校验失效了。"""
    with pytest.raises(ScheduleParseError):
        parse_cell(case["input"], semester=1)


def test_用例集覆盖了真实方案的所有写法():
    real = [c for c in CASES if c["real"]]
    assert len(real) >= 60, f"真实写法只有 {len(real)} 种，是不是用例集没重新生成？"


def test_常量与_spec_一致():
    """常量是从 spec 生成的，这里再确认一次运行时的值对得上。"""
    import app.schedule as mod

    spec = json.loads(
        (CORPUS.parent / "schedule-spec.json").read_text(encoding="utf-8")
    )
    marks = {k: v for k, v in spec["markMeanings"].items() if not k.startswith("$")}
    assert mod.MARK_MEANINGS == marks
    assert mod.MIN_WEEK == spec["weekBounds"]["min"]
    assert mod.MAX_WEEK == spec["weekBounds"]["max"]

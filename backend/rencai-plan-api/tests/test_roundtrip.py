"""真实样本的往返回归。

把《环境监测技术（420801）2026级人才培养方案》录进库再导出，逐表
对账。这是验收标准「导出的 Word 与学校模板格式一致，正文与附表数字
无矛盾」的可执行版本。

样本文件不在仓库里（学校内部资料）。放到 `SAMPLE_PLAN` 指向的路径后
这组测试才会跑，否则跳过。
"""

from __future__ import annotations

import io
import os
from pathlib import Path

import docx
import pytest
from sqlalchemy import create_engine

from app.db import enable_sqlite_foreign_keys
from sqlalchemy.orm import sessionmaker

from app.export.exporter import render_plan
from app.models import Base

SAMPLE = Path(os.getenv("SAMPLE_PLAN", "tests/fixtures/sample-plan.docx"))

pytestmark = pytest.mark.skipif(
    not SAMPLE.exists(), reason=f"没有样本文件 {SAMPLE}，跳过往返对账"
)


@pytest.fixture(scope="module")
def pair():
    """录入样本再导出，返回 (原件, 导出件)。"""
    from app.import_sample import import_plan

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})

    enable_sqlite_foreign_keys(engine)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False)()
    try:
        plan = import_plan(db, SAMPLE)
        exported = docx.Document(io.BytesIO(render_plan(plan)))
        yield docx.Document(str(SAMPLE)), exported, plan
    finally:
        db.close()


def _rows(table, start=7):
    """附表1 的课程行，按课程名索引。"""
    out = {}
    for row in table.rows[start:]:
        cells = [c.text.strip().replace("\n", "") for c in row.cells]
        if len(cells) < 16:
            continue
        name = cells[3]
        if not name or name in ("小计", "合计", "总计", "周学时数", "所占百分比"):
            continue
        if cells[1] in ("小计", "合计"):
            continue
        out[name] = cells
    return out


def _sum_rows(table, start=7):
    out = []
    for row in table.rows[start:]:
        c = [x.text.strip().replace("\n", "") for x in row.cells]
        if len(c) < 16:
            continue
        if c[2] in ("小计", "合计") or c[1] in ("小计", "合计") or c[0] in (
            "总计", "所占百分比",
        ):
            out.append(c[4:8])
    return out


def test_附表1行列数一致(pair):
    original, exported, _ = pair
    a, b = original.tables[13], exported.tables[10]
    assert (len(a.rows), len(a.columns)) == (len(b.rows), len(b.columns))


def test_每门课的学分学时都对得上(pair):
    original, exported, _ = pair
    a, b = _rows(original.tables[13]), _rows(exported.tables[10])
    assert set(a) == set(b), f"课程对不上：缺 {set(a)-set(b)}，多 {set(b)-set(a)}"
    mismatched = {
        name: (a[name][4:8], b[name][4:8]) for name in a if a[name][4:8] != b[name][4:8]
    }
    assert not mismatched, f"数字不一致：{mismatched}"


def test_课程编码都对得上(pair):
    original, exported, _ = pair
    a, b = _rows(original.tables[13]), _rows(exported.tables[10])
    bad = {n: (a[n][2], b[n][2]) for n in a if a[n][2] != b[n][2]}
    assert not bad, f"课程编码不一致：{bad}"


def test_排课单元格原样还原(pair):
    original, exported, _ = pair
    a, b = _rows(original.tables[13]), _rows(exported.tables[10])
    bad = {}
    for name in a:
        for index in range(9, 15):
            left = a[name][index].replace(" ", "")
            right = b[name][index].replace(" ", "")
            # 省略加号的写法会规范化，语义不变
            if left.replace("+", "") != right.replace("+", ""):
                bad[f"{name}/第{index-8}学期"] = (left, right)
    assert not bad, f"排课对不上：{bad}"


def test_小计合计总计全部一致(pair):
    original, exported, _ = pair
    a, b = _sum_rows(original.tables[13]), _sum_rows(exported.tables[10])
    assert len(a) == len(b)
    bad = [(i, x, y) for i, (x, y) in enumerate(zip(a, b)) if x != y]
    assert not bad, f"汇总行不一致：{bad}"


def test_附表2学时学分结构一致(pair):
    original, exported, _ = pair
    for ro, rn in zip(original.tables[14].rows[2:], exported.tables[11].rows[2:]):
        co = [c.text.strip() for c in ro.cells[:8]]
        cn = [c.text.strip() for c in rn.cells[:8]]
        assert co[3:8] == cn[3:8], f"{co[1]}/{co[2]} 对不上：{co[3:8]} vs {cn[3:8]}"


def test_主要数据一致(pair):
    """毕业设计周数除外——原件自己和附表1 矛盾（附表1 写 2 周，这里写 4 周）。"""
    original, exported, _ = pair
    known_inconsistent = {"毕业设计（周）"}
    bad = []
    for ro, rn in zip(original.tables[17].rows, exported.tables[14].rows):
        co = [c.text.strip() for c in ro.cells[:5]]
        cn = [c.text.strip() for c in rn.cells[:5]]
        if len(co) < 5:
            continue
        for label, value in ((1, 2), (3, 4)):
            key = co[label]
            if not key or key == co[value] or key in known_inconsistent:
                continue
            if co[value] != cn[value]:
                bad.append((key, co[value], cn[value]))
    assert not bad, f"主要数据不一致：{bad}"


def test_原件的毕业设计周数自相矛盾(pair):
    """原件附表1 写 2 周、主要数据写 4 周。导出按附表1 算，所以两处必然一致。

    这正是系统的价值：数字只有一个来源，不可能再打架。
    """
    original, exported, _ = pair
    figures = {}
    for row in original.tables[17].rows:
        cells = [c.text.strip() for c in row.cells[:5]]
        if len(cells) >= 5 and cells[1]:
            figures[cells[1]] = cells[2]
    assert figures.get("毕业设计（周）") == "4"

    rows = _rows(original.tables[13])
    assert rows["毕业设计（周）"][14] == "2"

"""引擎本身：表驱动是否真的生效。

这组测试才是把规则从「硬编码」改成「可配置」的意义所在——
教务处改表就能调阈值、改级别、停用规则，不必改代码重部署。
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.enums import IssueLevel
from app.models import CheckResult, RuleSet
from app.rules import (
    all_rules,
    blocking,
    check_plan,
    codes,
    copy_rule_set,
    describe_rules,
    resolve_rules,
    sync_rule_set,
)
from app.rules.registry import rule as register_rule
from tests.conftest import YEAR, find, make_course, make_plan


def _rule_row(db, code: str, year: str = YEAR) -> RuleSet:
    return db.scalars(
        select(RuleSet).where(RuleSet.year == year, RuleSet.rule_code == code)
    ).one()


def test_二十五条规则全部注册(db):
    assert len(codes()) == 25
    assert codes() == [f"R{i:02d}" for i in range(1, 26)]


def test_每条规则都有标题和定位(db):
    for spec in all_rules():
        assert spec.title, f"{spec.code} 缺标题"
        assert spec.tab is not None, f"{spec.code} 缺 tab"


def test_sync_rule_set_是幂等的(db, org):
    # org 夹具已经同步过一次
    before = db.scalars(select(RuleSet).where(RuleSet.year == YEAR)).all()
    assert len(before) == 25
    added = sync_rule_set(db, YEAR)
    assert added == 0


# ---------------------------------------------------------------- 改阈值


def test_改阈值立刻生效(db, org):
    plan = make_plan(db, org, courses=[make_course(name="一门课", credits=10)])
    assert find(check_plan(db, plan, persist=False), "R01")

    row = _rule_row(db, "R01")
    row.params = {"min_credits": 5}
    db.flush()

    assert not find(check_plan(db, plan, persist=False), "R01")


def test_表里只配一个键时其余走默认值(db, org):
    """R16 有两个参数，表里只改容差，credit_hour 应当仍取默认的 16。"""
    row = _rule_row(db, "R16")
    row.params = {"hour_tolerance": 0.0}
    db.flush()

    resolved = {item.spec.code: item for item in resolve_rules(db, YEAR)}
    assert resolved["R16"].params == {"credit_hour": 16, "hour_tolerance": 0.0}


# ---------------------------------------------------------------- 改级别


def test_把提示改成拦截(db, org):
    """教务处要求 R16 从提示升为拦截——改表即可。"""
    plan = make_plan(
        db, org, courses=[make_course(name="分析化学", credits=2, theory_hours=80, practice_hours=0)]
    )

    issues = find(check_plan(db, plan, persist=False), "R16")
    assert issues[0].level == IssueLevel.WARNING
    assert not blocking(issues)

    row = _rule_row(db, "R16")
    row.level = IssueLevel.ERROR
    db.flush()

    issues = find(check_plan(db, plan, persist=False), "R16")
    assert issues[0].level == IssueLevel.ERROR
    assert blocking(issues)


def test_把拦截降成提示(db, org):
    plan = make_plan(db, org, courses=[make_course(name="一门课", credits=10)])
    row = _rule_row(db, "R01")
    row.level = IssueLevel.WARNING
    db.flush()

    issues = find(check_plan(db, plan, persist=False), "R01")
    assert issues[0].level == IssueLevel.WARNING


# ---------------------------------------------------------------- 停用


def test_停用规则后不再命中(db, org):
    plan = make_plan(db, org, courses=[make_course(name="一门课", credits=10)])
    assert find(check_plan(db, plan, persist=False), "R01")

    row = _rule_row(db, "R01")
    row.enabled = False
    db.flush()

    assert not find(check_plan(db, plan, persist=False), "R01")


def test_表里没配的规则按默认启用(db, org):
    """代码里新增规则后，不必等教务处配一遍才生效。"""
    db.query(RuleSet).filter(RuleSet.rule_code == "R01", RuleSet.year == YEAR).delete()
    db.flush()

    plan = make_plan(db, org, courses=[make_course(name="一门课", credits=10)])
    assert find(check_plan(db, plan, persist=False), "R01")


# ---------------------------------------------------------------- 年级隔离


def test_不同年级用各自的阈值(db, org):
    sync_rule_set(db, "2027")
    row = _rule_row(db, "R01", year="2027")
    row.params = {"min_credits": 5}
    db.flush()

    plan_2026 = make_plan(db, org, courses=[make_course(name="课A", credits=10)], year="2026")
    plan_2027 = make_plan(db, org, courses=[make_course(name="课B", credits=10)], year="2027")

    assert find(check_plan(db, plan_2026, persist=False), "R01")
    assert not find(check_plan(db, plan_2027, persist=False), "R01")


def test_从上一年复制规则(db, org):
    row = _rule_row(db, "R01")
    row.params = {"min_credits": 135}
    row.level = IssueLevel.WARNING
    db.flush()

    copied = copy_rule_set(db, "2026", "2027")
    assert copied == 25

    new_row = _rule_row(db, "R01", year="2027")
    assert new_row.params == {"min_credits": 135}
    assert new_row.level == IssueLevel.WARNING


def test_复制时不覆盖目标年级已有配置(db, org):
    sync_rule_set(db, "2027")
    target = _rule_row(db, "R01", year="2027")
    target.params = {"min_credits": 999}
    db.flush()

    copy_rule_set(db, "2026", "2027")
    assert _rule_row(db, "R01", year="2027").params == {"min_credits": 999}


# ---------------------------------------------------------------- 落库


def test_核查结果写入_check_result(db, org):
    plan = make_plan(db, org, courses=[make_course(name="一门课", credits=10)])
    issues = check_plan(db, plan, persist=True)

    rows = db.scalars(select(CheckResult).where(CheckResult.plan_id == plan.id)).all()
    assert len(rows) == len(issues)
    assert {r.rule_code for r in rows} == {i.code for i in issues}


def test_重复核查会清掉旧结果(db, org):
    """改好问题再核查一次，旧的问题记录必须消失，而不是越堆越多。"""
    plan = make_plan(db, org, courses=[make_course(name="一门课", credits=10)])
    check_plan(db, plan, persist=True)
    first = db.scalars(select(CheckResult).where(CheckResult.plan_id == plan.id)).all()
    assert "R01" in {r.rule_code for r in first}

    # 把总学分阈值调低，R01 不该再命中
    row = _rule_row(db, "R01")
    row.params = {"min_credits": 5}
    db.flush()

    check_plan(db, plan, persist=True)
    second = db.scalars(select(CheckResult).where(CheckResult.plan_id == plan.id)).all()
    assert "R01" not in {r.rule_code for r in second}
    assert len(second) < len(first)


def test_问题能定位到具体课程行(db, org):
    row = make_course(name="空课", theory_hours=0, practice_hours=0)
    plan = make_plan(db, org, courses=[row])
    issues = find(check_plan(db, plan, persist=False), "R18")
    assert issues[0].plan_course_id == row.id


# ---------------------------------------------------------------- 容错


def test_单条规则抛异常不影响其余规则(db, org, monkeypatch):
    """一条规则炸了，教务处仍应看到其余 24 条的结果。"""
    from app.rules import engine, registry

    def boom(ctx, params):
        raise RuntimeError("故意炸的")

    spec = registry.get("R02")
    # RuleSpec 是 frozen 的，所以整条替换注册表项，而不是改它的字段
    monkeypatch.setitem(
        registry._REGISTRY,
        "R02",
        registry.RuleSpec(
            code="R02",
            title=spec.title,
            fn=boom,
            default_level=spec.default_level,
            tab=spec.tab,
            default_params=spec.default_params,
        ),
    )

    plan = make_plan(db, org, courses=[make_course(name="一门课", credits=10)])
    issues = check_plan(db, plan, persist=False)

    assert find(issues, "R01"), "其余规则应当照常执行"
    failed = find(issues, "R02")
    assert len(failed) == 1
    assert "执行失败" in failed[0].message


def test_规则清单可以给配置页用(db):
    items = describe_rules()
    assert len(items) == 25
    r01 = next(item for item in items if item["code"] == "R01")
    assert r01["title"] == "总学分下限"
    assert r01["default_params"] == {"min_credits": 140}
    assert r01["default_level"] == "error"


def test_规则编号不能重复注册():
    with pytest.raises(ValueError, match="重复注册"):

        @register_rule("R01", title="重复", level=IssueLevel.ERROR, tab=None)  # type: ignore[arg-type]
        def _dup(ctx, params):
            return []

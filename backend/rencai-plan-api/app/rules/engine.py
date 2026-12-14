"""规则引擎。

流程：读 rule_set（该年级启用的规则）→ 合并参数 → 逐条调用 → 写 check_result。

两条原则：
1. **表优先**。阈值、级别、是否启用都以 rule_set 为准，注册时的默认值
   只在表里没配时兜底。
2. **规则之间互不影响**。单条规则抛异常不会让整次核查失败，记一条
   系统级问题继续跑——否则一个边界 bug 会让教务处什么都看不到。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..enums import IssueLevel, IssueTab
from ..models import CheckResult, Course, Plan, RuleSet
from . import definitions  # noqa: F401  —— 导入即完成注册
from .context import PlanContext
from .registry import Issue, RuleSpec, all_rules, get

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResolvedRule:
    """注册表定义 + rule_set 配置合并后的结果。"""

    spec: RuleSpec
    level: IssueLevel
    params: dict[str, Any]


def resolve_rules(db: Session, year: str) -> list[ResolvedRule]:
    """取该年级实际生效的规则。

    表里没有某条规则的配置时，按注册默认值启用——新增规则不必等教务处
    先去配一遍才生效。表里显式 `enabled=False` 的则跳过。
    """
    rows = db.scalars(select(RuleSet).where(RuleSet.year == year)).all()
    configured = {row.rule_code: row for row in rows}

    resolved: list[ResolvedRule] = []
    for spec in all_rules():
        row = configured.get(spec.code)
        if row is not None and not row.enabled:
            continue
        params = dict(spec.default_params)
        if row is not None:
            params.update(row.params or {})
        resolved.append(
            ResolvedRule(
                spec=spec,
                level=row.level if row is not None else spec.default_level,
                params=params,
            )
        )
    return resolved


def run_rules(ctx: PlanContext, rules: list[ResolvedRule]) -> list[Issue]:
    """跑一组规则，返回问题列表。不碰数据库，方便单测。"""
    issues: list[Issue] = []
    for item in rules:
        try:
            produced = item.spec.fn(ctx, item.params)
        except Exception:  # noqa: BLE001 —— 单条规则失败不能拖垮整次核查
            logger.exception("规则 %s 执行失败", item.spec.code)
            issues.append(
                Issue(
                    code=item.spec.code,
                    level=IssueLevel.WARNING,
                    tab=IssueTab.TABLE,
                    location="系统",
                    message=f"规则 {item.spec.code}（{item.spec.title}）执行失败，请联系管理员",
                )
            )
            continue
        # 级别以配置为准：规则函数里填的只是默认值
        for issue in produced:
            issues.append(
                Issue(
                    code=issue.code,
                    level=item.level,
                    tab=issue.tab,
                    location=issue.location,
                    message=issue.message,
                    plan_course_id=issue.plan_course_id,
                    suggestion=issue.suggestion,
                )
            )
    return issues


def check_plan(db: Session, plan: Plan, *, persist: bool = True) -> list[Issue]:
    """核查一份方案。

    `persist=True` 时把结果写入 check_result（先清旧结果）。
    """
    library = db.scalars(select(Course)).all()
    ctx = PlanContext.build(plan, list(library))
    rules = resolve_rules(db, plan.grade_year)
    issues = run_rules(ctx, rules)

    if persist:
        db.execute(delete(CheckResult).where(CheckResult.plan_id == plan.id))
        db.add_all(
            CheckResult(
                plan_id=plan.id,
                rule_code=issue.code,
                level=issue.level,
                tab=issue.tab,
                location=issue.location,
                plan_course_id=issue.plan_course_id,
                message=issue.message,
            )
            for issue in issues
        )
        db.flush()

    return issues


def blocking(issues: list[Issue]) -> list[Issue]:
    """拦截级问题。有则不能提交，也不能发布。"""
    return [issue for issue in issues if issue.level == IssueLevel.ERROR]


def sync_rule_set(db: Session, year: str) -> int:
    """把注册表里的规则补进 rule_set（已存在的不动）。

    新年级开规则、或代码里新增了规则时调用。返回新增条数。
    """
    existing = set(
        db.scalars(select(RuleSet.rule_code).where(RuleSet.year == year)).all()
    )
    added = 0
    for spec in all_rules():
        if spec.code in existing:
            continue
        db.add(
            RuleSet(
                year=year,
                rule_code=spec.code,
                params=dict(spec.default_params),
                level=spec.default_level,
                enabled=True,
                note=spec.title,
            )
        )
        added += 1
    db.flush()
    return added


def copy_rule_set(db: Session, from_year: str, to_year: str) -> int:
    """从上一年复制规则配置。目标年级已有的规则不覆盖。"""
    source = db.scalars(select(RuleSet).where(RuleSet.year == from_year)).all()
    existing = set(db.scalars(select(RuleSet.rule_code).where(RuleSet.year == to_year)).all())
    copied = 0
    for row in source:
        if row.rule_code in existing:
            continue
        db.add(
            RuleSet(
                year=to_year,
                rule_code=row.rule_code,
                params=dict(row.params or {}),
                level=row.level,
                enabled=row.enabled,
                note=row.note,
            )
        )
        copied += 1
    db.flush()
    return copied


def describe_rules() -> list[dict[str, Any]]:
    """规则清单，给规则配置页用。"""
    return [
        {
            "code": spec.code,
            "title": spec.title,
            "description": spec.description,
            "default_level": spec.default_level.value,
            "tab": spec.tab.value,
            "default_params": spec.default_params,
        }
        for spec in all_rules()
    ]


__all__ = [
    "ResolvedRule",
    "blocking",
    "check_plan",
    "copy_rule_set",
    "describe_rules",
    "resolve_rules",
    "run_rules",
    "sync_rule_set",
    "get",
]

"""规则引擎。

对外只暴露 engine 里的入口，definitions 导入即完成注册。
"""

from .context import PlanContext, Summary, summarize
from .engine import (
    blocking,
    check_plan,
    copy_rule_set,
    describe_rules,
    resolve_rules,
    run_rules,
    sync_rule_set,
)
from .registry import Issue, RuleSpec, all_rules, codes

__all__ = [
    "Issue",
    "PlanContext",
    "RuleSpec",
    "Summary",
    "all_rules",
    "blocking",
    "check_plan",
    "codes",
    "copy_rule_set",
    "describe_rules",
    "resolve_rules",
    "run_rules",
    "summarize",
    "sync_rule_set",
]

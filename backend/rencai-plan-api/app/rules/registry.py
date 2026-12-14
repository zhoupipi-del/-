"""规则注册表。

每条规则一个函数，用 `@rule(...)` 注册。注册时声明的 `level` 和 `params`
只是**默认值**——运行时以 `rule_set` 表里的配置为准。教务处要把 R16 从
提示改成拦截，或者把总学分阈值从 140 调到 135，改表即可，不动代码。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..enums import IssueLevel, IssueTab

if TYPE_CHECKING:  # pragma: no cover
    from .context import PlanContext


@dataclass(frozen=True)
class Issue:
    """一条核查结果。"""

    code: str
    level: IssueLevel
    tab: IssueTab
    location: str
    message: str
    #: 出问题的那一行进程表，前端据此高亮
    plan_course_id: int | None = None
    #: 修复指引与改进建议
    suggestion: str = ""


#: 规则函数签名：拿到上下文和参数，返回 0..N 条问题。
#: 返回的 Issue 里 level 会被引擎按 rule_set 配置覆盖，函数内可以随便填。
RuleFn = Callable[["PlanContext", dict[str, Any]], list[Issue]]


@dataclass(frozen=True)
class RuleSpec:
    """一条规则的静态定义。"""

    code: str
    title: str
    fn: RuleFn
    default_level: IssueLevel
    tab: IssueTab
    default_params: dict[str, Any] = field(default_factory=dict)
    description: str = ""


_REGISTRY: dict[str, RuleSpec] = {}


def rule(
    code: str,
    *,
    title: str,
    level: IssueLevel,
    tab: IssueTab,
    params: dict[str, Any] | None = None,
    description: str = "",
) -> Callable[[RuleFn], RuleFn]:
    """把一个函数注册成规则。"""

    def decorator(fn: RuleFn) -> RuleFn:
        if code in _REGISTRY:
            raise ValueError(f"规则 {code} 重复注册")
        _REGISTRY[code] = RuleSpec(
            code=code,
            title=title,
            fn=fn,
            default_level=level,
            tab=tab,
            default_params=dict(params or {}),
            description=description or (fn.__doc__ or "").strip(),
        )
        return fn

    return decorator


def get(code: str) -> RuleSpec | None:
    return _REGISTRY.get(code)


def all_rules() -> list[RuleSpec]:
    """按规则编号排序返回全部已注册规则。"""
    return [_REGISTRY[code] for code in sorted(_REGISTRY)]


def codes() -> list[str]:
    return sorted(_REGISTRY)

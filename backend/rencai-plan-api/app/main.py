"""应用入口。

一期后端：登录与权限、方案编制、规则核查。Word 导入导出待学校模板
改造完成后接入。
"""

from __future__ import annotations

import logging

from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select

from .db import check_dangling_rows, get_db, init_db
from .security import require_secret_key
from .deps import CurrentUser, Db, RequireAdmin
from .enums import IssueLevel
from .permissions import PermissionDenied
from .models import RuleSet
from .routers import auth as auth_router
from .routers import basedata as basedata_router
from .routers import board as board_router
from .routers import exports as exports_router
from .routers import plans as plans_router
from .rules import copy_rule_set, describe_rules, sync_rule_set
from .schedule import describe_marks
from .settings import ALLOWED_ORIGINS, require_safe_cors

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(_: FastAPI):
    require_secret_key()
    require_safe_cors()
    init_db()
    dangling = check_dangling_rows()
    if dangling:
        logger.warning(
            "发现 %d 条悬空外键（外键约束是后来才打开的，之前写进去的脏数据）：%s",
            len(dangling),
            dangling[:5],
        )
    yield


app = FastAPI(title="人才培养方案管理系统 API", version="0.2.0", lifespan=lifespan)

# 只放行配置里列出的来源。不要用 ["*"] 配 allow_credentials。
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    # 认证走 Authorization: Bearer，不用 cookie，所以不需要凭证模式。
    # 开着它的风险在于：一旦有人把 ALLOWED_ORIGINS 配成 "*"，Starlette 会把
    # 请求的 Origin 原样回显并带上 allow-credentials: true——任意站点都能
    # 带着凭证跨域打进来。关掉之后这个组合根本构不成问题。
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    # 前端要从这个头里取导出文件名；跨域时不显式放行就读不到，
    # 文件名会退化成前端写死的兜底名。
    expose_headers=["content-disposition"],
)

app.include_router(auth_router.router)
app.include_router(basedata_router.router)
app.include_router(board_router.router)
app.include_router(exports_router.router)
app.include_router(plans_router.router)


@app.exception_handler(PermissionDenied)
async def _permission_denied(request, exc: PermissionDenied):
    """权限判断抛的异常统一翻成 403，而不是冒成 500。"""
    return JSONResponse(status_code=403, content={"detail": str(exc)})


@app.get("/health", tags=["运维"], summary="健康检查")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/marks", tags=["元数据"], summary="进程表符号图例")
def marks() -> list[dict[str, str]]:
    """符号含义按学校附表1 注 3，不是通用约定。"""
    return describe_marks()


# --------------------------------------------------------------------------
# 规则配置（仅教务处）
# --------------------------------------------------------------------------


@app.get("/rules", tags=["规则"], summary="规则清单")
def list_rules(user: CurrentUser) -> list[dict[str, Any]]:
    return describe_rules()


@app.get("/rules/{year}", tags=["规则"], summary="某年级的规则配置")
def rules_for_year(year: str, db: Db, _: RequireAdmin) -> list[dict[str, Any]]:
    sync_rule_set(db, year)
    db.commit()
    rows = db.scalars(
        select(RuleSet).where(RuleSet.year == year).order_by(RuleSet.rule_code)
    ).all()
    titles = {item["code"]: item["title"] for item in describe_rules()}
    return [
        {
            "year": r.year,
            "rule_code": r.rule_code,
            "title": titles.get(r.rule_code, r.note),
            "params": r.params or {},
            "level": r.level.value,
            "enabled": r.enabled,
        }
        for r in rows
    ]


@app.patch("/rules/{year}/{rule_code}", tags=["规则"], summary="改阈值/级别/启停")
def patch_rule(
    year: str,
    rule_code: str,
    payload: dict[str, Any],
    db: Db,
    _: RequireAdmin,
) -> dict[str, Any]:
    row = db.scalars(
        select(RuleSet).where(RuleSet.year == year, RuleSet.rule_code == rule_code)
    ).one_or_none()
    if row is None:
        raise HTTPException(404, f"{year} 年级没有规则 {rule_code}")
    if "params" in payload:
        row.params = {**(row.params or {}), **(payload["params"] or {})}
    if "level" in payload:
        row.level = IssueLevel(payload["level"])
    if "enabled" in payload:
        row.enabled = bool(payload["enabled"])
    db.commit()
    return {
        "year": row.year,
        "rule_code": row.rule_code,
        "params": row.params,
        "level": row.level.value,
        "enabled": row.enabled,
    }


@app.post("/rules/copy", tags=["规则"], summary="从上一年复制规则")
def copy_rules(payload: dict[str, str], db: Db, _: RequireAdmin) -> dict[str, Any]:
    copied = copy_rule_set(db, payload["from_year"], payload["to_year"])
    db.commit()
    return {"copied": copied, **payload}

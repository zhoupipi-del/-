"""FastAPI 依赖：当前用户、角色要求、方案取用与权限校验。

接口里不要自己写权限判断，用这里的依赖，免得漏掉一处就是个洞。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Path, status
from sqlalchemy.orm import Session

from . import permissions as perm
from .db import get_db
from .enums import Role
from .models import Plan, User
from .security import read_token


def current_user(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> User:
    """从 `Authorization: Bearer <token>` 解出当前用户。"""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "请先登录")
    claims = read_token(authorization[7:].strip())
    if claims is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "登录已过期，请重新登录")
    user_id, epoch = claims
    user = db.get(User, user_id)
    if user is None or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "账号不存在或已停用")
    # 改过密码或被停用过，代次就对不上了，旧 token 当场失效
    if epoch != user.session_epoch:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "登录状态已失效（密码已修改），请重新登录"
        )
    return user


CurrentUser = Annotated[User, Depends(current_user)]
Db = Annotated[Session, Depends(get_db)]


def require_roles(*roles: Role):
    """要求当前用户是指定角色之一。"""

    def dependency(user: CurrentUser) -> User:
        if user.role not in roles:
            names = "、".join(
                {
                    Role.ADMIN: "教务处管理员",
                    Role.COLLEGE: "二级学院管理员",
                    Role.MAJOR: "专业负责人",
                }[r]
                for r in roles
            )
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"该操作仅限：{names}")
        return user

    return dependency


RequireAdmin = Annotated[User, Depends(require_roles(Role.ADMIN))]


def get_plan_for_read(
    plan_id: Annotated[int, Path()], db: Db, user: CurrentUser
) -> Plan:
    """取方案并校验可见性。看不到的方案一律当作不存在，不泄露其存在性。"""
    plan = db.get(Plan, plan_id)
    if plan is None or not perm.can_view_plan(db, user, plan):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "方案不存在")
    return plan


def get_plan_for_write(
    plan: Annotated[Plan, Depends(get_plan_for_read)], db: Db, user: CurrentUser
) -> Plan:
    """取方案并校验可编辑。"""
    if not perm.can_edit_plan(db, user, plan):
        from .enums import PlanStatus

        if plan.status in perm.FROZEN_STATUSES:
            label = {
                PlanStatus.SUBMITTED: "已提交",
                PlanStatus.PUBLISHED: "已发布",
                PlanStatus.ARCHIVED: "已归档",
            }[plan.status]
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"方案{label}，不能直接修改。请先退回，或对已发布方案发起变更。",
            )
        raise HTTPException(status.HTTP_403_FORBIDDEN, "只能编制本专业的方案")
    return plan


PlanForRead = Annotated[Plan, Depends(get_plan_for_read)]
PlanForWrite = Annotated[Plan, Depends(get_plan_for_write)]

"""权限判断。

语义照搬前端 `src/lib/model.ts` 的 `canEditPlan` / `visibleMajors`——
那套角色逻辑本身是对的，问题只在于它跑在浏览器里。搬到服务端后，
它才真正成为权限，而不只是 UI 提示。

落地方案第二节的三个角色：

- 教务处管理员：维护基础数据、看全部方案、退回/发布/确认变更
- 二级学院管理员：看本学院方案和进度、维护本学院专业群的群课
- 专业负责人：编制本专业方案、上传材料、提交、发起变更
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .enums import PlanStatus, Role
from .models import Major, MajorGroup, Plan, User


class PermissionDenied(Exception):
    """没权限。调用方负责翻成 403。"""


#: 这几个状态下方案是只读的，谁都不能改内容
FROZEN_STATUSES = (PlanStatus.SUBMITTED, PlanStatus.PUBLISHED, PlanStatus.ARCHIVED)


def college_of_major(db: Session, major_id: int) -> int | None:
    return db.scalar(
        select(MajorGroup.college_id).join(Major, Major.group_id == MajorGroup.id).where(
            Major.id == major_id
        )
    )


def visible_major_ids(db: Session, user: User) -> list[int] | None:
    """这个人能看到哪些专业。返回 None 表示「全部」（教务处）。"""
    if user.role == Role.ADMIN:
        return None
    if user.role == Role.COLLEGE:
        if user.college_id is None:
            return []
        return list(
            db.scalars(
                select(Major.id)
                .join(MajorGroup, Major.group_id == MajorGroup.id)
                .where(MajorGroup.college_id == user.college_id)
            ).all()
        )
    return [user.major_id] if user.major_id is not None else []


def can_view_plan(db: Session, user: User, plan: Plan) -> bool:
    visible = visible_major_ids(db, user)
    return visible is None or plan.major_id in visible


def can_edit_plan(db: Session, user: User, plan: Plan) -> bool:
    """能不能改方案内容。

    和前端一致：已提交、已发布、已归档一律不能改——教务处也不行，
    要改得先退回或发起变更。这条是流程的闸门，不是权限的例外。
    """
    if plan.status in FROZEN_STATUSES:
        return False
    if user.role == Role.ADMIN:
        return True
    return user.role == Role.MAJOR and user.major_id == plan.major_id


def can_submit_plan(user: User, plan: Plan) -> bool:
    """只有本专业负责人能提交。"""
    return user.role == Role.MAJOR and user.major_id == plan.major_id


def can_review_plan(user: User) -> bool:
    """退回、发布、确认变更，都只有教务处能做。"""
    return user.role == Role.ADMIN


def can_create_plan(user: User, major_id: int) -> bool:
    if user.role == Role.ADMIN:
        return True
    if user.role == Role.COLLEGE:
        return False  # 学院管理员不编制方案
    return user.major_id == major_id


def can_edit_library_course(
    db: Session, user: User, *, is_public: bool, is_group: bool, group_id: int | None
) -> bool:
    """课程库的维护权限。

    公共课只有教务处能动（教务处答复第 2 条）；群课由对应学院维护；
    专业课库归教务处。专业负责人一律不能改课程库。
    """
    if user.role == Role.MAJOR:
        return False
    if user.role == Role.ADMIN:
        return True
    # 二级学院管理员：只能维护本学院专业群的群课
    if not is_group or is_public or group_id is None:
        return False
    owner = db.scalar(select(MajorGroup.college_id).where(MajorGroup.id == group_id))
    return owner is not None and owner == user.college_id


def ensure(condition: bool, message: str) -> None:
    if not condition:
        raise PermissionDenied(message)

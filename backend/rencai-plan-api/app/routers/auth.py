"""登录与当前用户。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status

from .. import ratelimit
from ..deps import CurrentUser, Db
from ..models import User
from ..schemas import ChangePasswordIn, LoginIn, LoginOut, UserOut
from ..security import (
    hash_password,
    issue_token,
    needs_rehash,
    verify_password,
    verify_password_constant_time,
)

router = APIRouter(tags=["登录"])


@router.post("/login", response_model=LoginOut, summary="登录")
def login(payload: LoginIn, db: Db, request: Request) -> LoginOut:
    # 和 create_user 存的形式对齐（那边存小写）。不统一的话：MySQL 默认
    # 不区分大小写能匹配上、SQLite 不能，同一套代码换个库行为就变；而且
    # "Liling" 和 "liling" 会各占一个限流 key，等于把阈值翻倍。
    username = payload.username.strip().lower()
    # 按「用户名 + 来源 IP」限流：既挡撞单个账号，也挡一个 IP 轮着试一堆账号
    client = request.client.host if request.client else "unknown"
    keys = (f"user:{username}", f"ip:{client}")
    for key in keys:
        locked = ratelimit.check(key)
        if locked:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"失败次数过多，请 {locked // 60 + 1} 分钟后再试",
            )

    user = db.query(User).filter(User.username == username).one_or_none()
    # 用户名不存在和密码错误给同一个提示，而且都要跑一次 bcrypt——
    # 只统一文案不够，耗时差一样能拿来枚举用户名。
    if not verify_password_constant_time(
        payload.password, user.password_hash if user else None
    ):
        for key in keys:
            ratelimit.record_failure(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户名或密码不对")
    assert user is not None  # 上面验过了，这里只是给类型检查看
    if not user.active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "账号已停用，请联系教务处")
    for key in keys:
        ratelimit.reset(key)

    # bcrypt 轮数升级后顺手把 hash 换新的
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        db.commit()

    return LoginOut(
        token=issue_token(user.id, user.session_epoch),
        user=UserOut.model_validate(user),
    )


@router.get("/me", response_model=UserOut, summary="当前登录用户")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/me/password", summary="改密码")
def change_password(payload: ChangePasswordIn, user: CurrentUser, db: Db) -> dict[str, str]:
    if not verify_password(payload.old_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "原密码不对")
    if payload.old_password == payload.new_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "新密码不能和原密码相同")
    user.password_hash = hash_password(payload.new_password)
    # 代次 +1，把这个人所有已签发的 token 作废——包括可能被别人拿走的那个。
    # 改密码的常见动机就是"怀疑密码泄露了"，旧会话还活着等于没改。
    user.session_epoch += 1
    db.commit()
    return {"message": "密码已更新，其他设备上的登录已失效，请用新密码重新登录"}

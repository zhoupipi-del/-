"""密码与会话。

密码用 bcrypt 存 hash，绝不存明文。会话用签名 token，不用 JWT——
一期是单机部署，没有跨服务验签的需求，签名 token 更短。

吊销靠 `User.session_epoch`：token 里带签发时的代次，改密码或停用时
把库里的代次 +1，已签发的 token 立刻失效。不带这个字段的话，改完密码
旧 token 还能再用满一个 TTL——这正是早期版本的问题。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode

import bcrypt

logger = logging.getLogger(__name__)

#: bcrypt 的成本因子。12 在现代服务器上约 0.25 秒，够慢也不至于拖垮登录。
BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", "12"))

#: 会话有效期，默认 12 小时（够一个工作日，过夜要重登）
SESSION_TTL_SECONDS = int(os.getenv("SESSION_TTL_SECONDS", str(12 * 3600)))


def require_secret_key() -> None:
    """生产启动时的硬检查，由 `main.lifespan` 调用。

    光在文档里写"必须设"不够——漏设了系统照常起来，每次重启把全校踢下线，
    而且没人会把这个现象和一个没设的环境变量联系起来。
    `APP_ENV=dev`（默认）时只警告，别挡住本地开发。
    """
    if os.getenv("SECRET_KEY"):
        return
    if os.getenv("APP_ENV", "dev").lower() in ("prod", "production"):
        raise RuntimeError(
            "APP_ENV=prod 必须设置 SECRET_KEY，否则每次重启所有人都要重新登录。"
            "生成一个：openssl rand -hex 32"
        )
    logger.warning(
        "没有设置 SECRET_KEY，本次使用临时密钥——进程重启后所有会话失效。"
        "生产部署务必设置，并把 APP_ENV 设为 prod。"
    )


def _secret() -> bytes:
    """签名密钥。

    生产必须设 `SECRET_KEY`。没设时每次启动随机生成——进程重启后旧会话
    全部失效，开发够用，但绝不能当成生产配置。
    """
    key = os.getenv("SECRET_KEY")
    if key:
        return key.encode()
    global _EPHEMERAL
    if _EPHEMERAL is None:
        _EPHEMERAL = secrets.token_bytes(32)
    return _EPHEMERAL


_EPHEMERAL: bytes | None = None


def _prepare(raw: str) -> bytes:
    """把密码压成定长再交给 bcrypt。

    bcrypt 只看前 72 字节，超长的部分被悄悄丢掉——中文密码按 UTF-8
    算，24 个汉字就到上限了。先做一次 SHA-256 再 base64，长度固定
    44 字节，既不截断也不会把不同密码撞到一起。
    """
    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    return base64.b64encode(digest)


def hash_password(raw: str) -> str:
    if not raw:
        raise ValueError("密码不能为空")
    return bcrypt.hashpw(_prepare(raw), bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode()


def verify_password(raw: str, hashed: str) -> bool:
    if not raw or not hashed:
        return False
    try:
        return bcrypt.checkpw(_prepare(raw), hashed.encode())
    except (ValueError, TypeError):
        # hash 格式不对（旧数据、空串），当作验证失败而不是抛异常
        return False


#: 用户不存在时拿来比对的假 hash，让耗时和"用户存在但密码错"一样。
#: 不这么做的话，`user is None or verify_password(...)` 会短路掉 bcrypt，
#: 存在与否差出两个数量级（实测 3ms vs 290ms），等于把用户名枚举接口
#: 白送出去。值在模块加载时算一次。
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def verify_password_constant_time(raw: str, hashed: str | None) -> bool:
    """`hashed` 为 None（用户不存在）时照样跑一次 bcrypt，再返回 False。"""
    if hashed is None:
        verify_password(raw, _DUMMY_HASH)
        return False
    return verify_password(raw, hashed)


def needs_rehash(hashed: str) -> bool:
    """成本因子调高后，登录时顺手把旧 hash 换成新的。"""
    try:
        rounds = int(hashed.split("$")[2])
    except (IndexError, ValueError):
        return True
    return rounds < BCRYPT_ROUNDS


def _sign(payload: bytes) -> str:
    digest = hmac.new(_secret(), payload, hashlib.sha256).digest()
    return urlsafe_b64encode(digest).decode().rstrip("=")


def _b64(data: bytes) -> str:
    return urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue_token(user_id: int, session_epoch: int = 0, *, ttl: int | None = None) -> str:
    """签发会话 token：`用户id.代次.过期时间` 加签名。

    代次来自 `User.session_epoch`，验证时要和库里的当前值对上。
    """
    expires = int(time.time()) + (ttl if ttl is not None else SESSION_TTL_SECONDS)
    payload = f"{user_id}.{session_epoch}.{expires}".encode()
    return f"{_b64(payload)}.{_sign(payload)}"


def read_token(token: str) -> tuple[int, int] | None:
    """验签并返回 `(用户id, 代次)`。签名不对或已过期返回 None。

    代次要不要认，由调用方拿库里的值比——这里只负责把它原样解出来。
    """
    if not token or token.count(".") != 1:
        return None
    body, signature = token.split(".", 1)
    try:
        payload = _unb64(body)
    except Exception:  # noqa: BLE001 —— 任何解码错误都当作无效 token
        return None
    # 定时比较，避免靠响应时间猜签名
    if not hmac.compare_digest(signature, _sign(payload)):
        return None
    try:
        user_id_text, epoch_text, expires_text = payload.decode().split(".")
        user_id, epoch, expires = int(user_id_text), int(epoch_text), int(expires_text)
    except ValueError:
        return None
    if expires < time.time():
        return None
    return user_id, epoch

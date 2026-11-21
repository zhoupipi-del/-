"""配置。全部走环境变量，不要把值写死在代码里。"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

#: 允许的前端来源。默认只放行本地开发端口；生产必须设成真实域名。
#: 不要用 `*`——见 `require_safe_cors` 的说明。
ALLOWED_ORIGINS: list[str] = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]


def require_safe_cors() -> None:
    """生产启动时的硬检查，由 `main.lifespan` 调用。

    `*` 本身在本项目里危害有限（认证走 Authorization 头，不是 cookie，
    而且 `allow_credentials` 已经关了）。但它意味着任何站点的页面都能
    直接调这套接口——配合一个被钓到的 token 就能在受害者不知情的情况下
    读写方案。生产没有任何理由开 `*`：前端域名是确定的。

    `APP_ENV=prod` 时直接拒绝启动；开发环境只警告。
    """
    if "*" not in ALLOWED_ORIGINS:
        return
    if os.getenv("APP_ENV", "dev").lower() in ("prod", "production"):
        raise RuntimeError(
            "APP_ENV=prod 时 ALLOWED_ORIGINS 不能包含 *，请填前端的真实域名，"
            "例如 ALLOWED_ORIGINS=https://rencai.hnhbxy.edu.cn"
        )
    logger.warning(
        "ALLOWED_ORIGINS 里有 *，任何站点的页面都能调这套接口。"
        "生产部署请填真实域名，并把 APP_ENV 设为 prod。"
    )

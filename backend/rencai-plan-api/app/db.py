"""数据库会话。

开发用 SQLite，生产设 DATABASE_URL 指向 PostgreSQL，代码不用改。
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger(__name__)

from .models import Base

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./rencai_plan.db")

engine_kwargs: dict = {
    "pool_pre_ping": True,
}
if DATABASE_URL.startswith("sqlite"):
    engine_kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30.0}
else:
    # 生产 PostgreSQL / MySQL 高并发连接池参数
    engine_kwargs.update({
        "pool_size": int(os.getenv("DB_POOL_SIZE", "20")),
        "max_overflow": int(os.getenv("DB_MAX_OVERFLOW", "10")),
        "pool_timeout": int(os.getenv("DB_POOL_TIMEOUT", "30")),
        "pool_recycle": int(os.getenv("DB_POOL_RECYCLE", "1800")),
    })

engine = create_engine(DATABASE_URL, **engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def enable_sqlite_foreign_keys(target) -> None:
    """给 SQLite engine 挂上「开外键约束」和「WAL/超时保护」监听器。"""

    @event.listens_for(target, "connect")
    def _enforce(dbapi_connection, _record) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()



if DATABASE_URL.startswith("sqlite"):
    enable_sqlite_foreign_keys(engine)


def init_db() -> None:
    """建表。

    生产走 Alembic（`alembic upgrade head`），这里只负责在表还没建时
    提醒一句；测试和本地开发可以用 `create_all=True` 直接建。
    """
    from sqlalchemy import inspect

    if inspect(engine).has_table("alembic_version"):
        return
    if os.getenv("AUTO_CREATE_TABLES", "").lower() in ("1", "true", "yes"):
        Base.metadata.create_all(bind=engine)
        return
    if not inspect(engine).has_table("plan"):
        raise RuntimeError(
            "数据库还没建表。请先跑 `alembic upgrade head`；"
            "本地开发想跳过迁移可以设 AUTO_CREATE_TABLES=1。"
        )


def check_dangling_rows() -> list[tuple]:
    """SQLite 专用：找出外键指向不存在行的记录。

    外键 pragma 是后来才打开的，之前写进去的悬空行不会自动消失，而且
    开启后它们会在某次删除或更新时才突然报错。启动时扫一遍，有问题
    先告诉运维，别等用户撞上。空库和干净库上这个查询几乎不耗时。
    """
    if not DATABASE_URL.startswith("sqlite"):
        return []
    with engine.connect() as conn:
        return list(conn.execute(text("PRAGMA foreign_key_check")).fetchall())


def create_all_for_tests() -> None:
    """测试专用：直接按模型建表，不走迁移。"""
    Base.metadata.create_all(bind=engine)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

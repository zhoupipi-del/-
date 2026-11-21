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

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
    pool_pre_ping=not DATABASE_URL.startswith("sqlite"),
)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def enable_sqlite_foreign_keys(target) -> None:
    """给一个 SQLite engine 挂上「每条连接都开外键」的监听器。

    SQLite 默认不强制外键，每条连接都要显式打开。不开的话，模型里那一堆
    ForeignKey 在 SQLite 上纯属注释——删掉一个学院，底下的专业会变成指向
    不存在行的悬空引用，删除那一刻不报错，等到某个页面去取
    `major.group.college.name` 才炸。

    抽成函数是为了让测试引擎用同一套：测试如果跑在没开外键的引擎上，
    等于一直在验证一个和生产不一样的数据库。

    应用层的存在性预检（见 routers/basedata.py）挡的是「给出友好报错」，
    挡不住绕过那些接口的写入；这条 pragma 才是最后一道。
    """

    @event.listens_for(target, "connect")
    def _enforce(dbapi_connection, _record) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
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

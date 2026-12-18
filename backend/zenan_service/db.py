"""数据库连接与会话管理。MySQL 不可用时可降级到本地 SQLite 便于自测。"""
from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from backend.zenan_service.config import Settings
from backend.zenan_service.models import Base

logger = logging.getLogger("zenan.db")


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.engine: Optional[Engine] = None
        self.SessionLocal = None
        self.url_used: str = ""
        self.fallback_used: bool = False
        self._initialized: bool = False

    def init(self) -> Engine:
        if self._initialized and self.engine is not None:
            return self.engine
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        url = (self.settings.database_url or "").strip()
        connect_args: dict = {}
        engine_kwargs: dict = {"pool_pre_ping": True, "future": True}
        if url.startswith("sqlite"):
            connect_args = {"check_same_thread": False}
        try:
            if not url:
                raise RuntimeError("未配置数据库连接（DB_DSN / MYSQL_* 均为空）")
            engine = create_engine(url, connect_args=connect_args, **engine_kwargs)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            self.engine = engine
            self.url_used = url
        except Exception as exc:  # noqa: BLE001
            logger.warning("主数据库连接失败：%s", exc)
            if not self.settings.db_fallback_to_sqlite:
                raise
            sqlite_path = self.settings.data_dir / "zenan_dev.db"
            fallback_url = f"sqlite:///{sqlite_path.as_posix()}"
            engine = create_engine(
                fallback_url,
                connect_args={"check_same_thread": False},
                future=True,
            )
            self.engine = engine
            self.url_used = fallback_url
            self.fallback_used = True
            logger.warning("已降级到本地 SQLite：%s", sqlite_path)
        self.SessionLocal = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False, future=True
        )
        # MySQL 模式下 DDL 由 sql/zenan_ddl.sql 管理，不自动建表；SQLite 自测库自动建表。
        if self.is_sqlite():
            Base.metadata.create_all(self.engine)
        self._initialized = True
        return self.engine

    def session(self):
        if self.SessionLocal is None:
            self.init()
        return self.SessionLocal()

    def is_sqlite(self) -> bool:
        return self.url_used.startswith("sqlite")

    def close(self) -> None:
        if self.engine is not None:
            self.engine.dispose()
        self._initialized = False
        self.engine = None
        self.SessionLocal = None

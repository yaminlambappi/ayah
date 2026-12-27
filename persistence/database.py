"""SQLAlchemy 2.x MySQL database engine, session factory, and health utilities."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Generator

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from ayah.config import Settings, get_settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for all Ayah Studio persistent entities."""

    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }


_ENGINE: Engine | None = None
_SESSION_FACTORY: sessionmaker[Session] | None = None


def get_engine(settings: Settings | None = None) -> Engine:
    global _ENGINE
    if _ENGINE is None:
        cfg = settings or get_settings()
        if int(cfg.DB_PORT) == 3307:
            try:
                from ayah.scripts.ensure_isolated_mysql import ensure_isolated_mysql

                ensure_isolated_mysql(cfg.DB_USERNAME, cfg.DB_PASSWORD)
            except Exception:
                pass
        _ENGINE = create_engine(
            cfg.sqlalchemy_database_uri,
            pool_size=cfg.DB_POOL_SIZE,
            max_overflow=cfg.DB_MAX_OVERFLOW,
            pool_recycle=cfg.DB_POOL_RECYCLE_SECONDS,
            pool_pre_ping=True,
            future=True,
        )
    return _ENGINE


def reset_engine() -> None:
    global _ENGINE, _SESSION_FACTORY
    if _ENGINE is not None:
        _ENGINE.dispose()
    _ENGINE = None
    _SESSION_FACTORY = None


def get_session_factory(settings: Settings | None = None) -> sessionmaker[Session]:
    global _SESSION_FACTORY
    if _SESSION_FACTORY is None:
        engine = get_engine(settings)
        _SESSION_FACTORY = sessionmaker(
            bind=engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
    return _SESSION_FACTORY


@contextmanager
def session_scope(settings: Settings | None = None) -> Generator[Session, None, None]:
    """Transactional session scope with automatic commit/rollback."""
    factory = get_session_factory(settings)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database_health(settings: Settings | None = None) -> dict[str, Any]:
    """Executes diagnostic queries against MySQL and returns structured health status."""
    cfg = settings or get_settings()
    try:
        engine = get_engine(cfg)
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT DATABASE() AS db, CURRENT_USER() AS usr, "
                    "VERSION() AS ver, @@character_set_database AS cs, "
                    "@@collation_database AS coll"
                )
            ).mappings().one()
            tables = [
                r[0]
                for r in conn.execute(text("SHOW TABLES")).fetchall()
            ]
        return {
            "ok": True,
            "database": row["db"],
            "user": row["usr"],
            "version": row["ver"],
            "charset": row["cs"],
            "collation": row["coll"],
            "table_count": len(tables),
            "tables": tables,
            "uri": cfg.redacted_database_uri,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
            "uri": cfg.redacted_database_uri,
        }

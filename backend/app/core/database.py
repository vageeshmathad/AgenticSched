"""SQLAlchemy engine, session factory, and health check utilities."""

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def _build_engine(database_url: str) -> Engine:
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args, future=True)


engine = _build_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(target_engine: Engine | None = None) -> None:
    """Create database tables if they do not exist."""
    from app.models import (  # noqa: F401
        agent,
        execution,
        forecasting,
        interference,
        monitoring,
        optimization,
        orchestration,
        platform,
        scheduling,
        workload,
    )

    Base.metadata.create_all(bind=target_engine or engine)


def get_db() -> Generator[Session]:
    """Yield a managed database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_db_health(db: Session) -> tuple[bool, str | None]:
    """Execute a lightweight query to verify relational DB connectivity."""
    try:
        db.execute(text("SELECT 1"))
        return True, None
    except Exception as exc:
        return False, str(exc)

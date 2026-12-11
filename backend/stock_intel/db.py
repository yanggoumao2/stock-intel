from collections.abc import Iterator
from datetime import datetime, timezone

from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


def localnow() -> datetime:
    """Server local time (Asia/Shanghai on the workstation); used for timestamps people read."""
    return datetime.now().replace(microsecond=0)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def make_engine(url: str) -> Engine:
    connect_args = {"check_same_thread": False, "timeout": 30} if url.startswith("sqlite") else {}
    engine = create_engine(url, connect_args=connect_args)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # WAL: web readers don't block the fetch worker
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    return engine


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def init_db(url: str | None = None) -> Engine:
    global _engine, _SessionLocal
    from . import models  # noqa: F401  (register tables)

    _engine = make_engine(url or get_settings().db_url)
    _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    try:
        Base.metadata.create_all(_engine)
    except OperationalError as e:
        # web and worker start together; if the other process created a new table first, just re-check
        if "already exists" not in str(e):
            raise
        Base.metadata.create_all(_engine)
    return _engine


def db_ready() -> bool:
    return _SessionLocal is not None


def get_session() -> Iterator[Session]:
    if _SessionLocal is None:
        init_db()
    assert _SessionLocal is not None
    with _SessionLocal() as s:
        yield s


def session_scope() -> Session:
    if _SessionLocal is None:
        init_db()
    assert _SessionLocal is not None
    return _SessionLocal()

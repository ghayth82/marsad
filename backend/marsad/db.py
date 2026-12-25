"""قاعدة البيانات: محرك واحد وجلسات لكل طلب."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Iterator

from sqlalchemy import DateTime, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """تاريخ ووقت بتوقيت UTC دائمًا، في PostgreSQL وSQLite على السواء."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)  # SQLite يُسقط فرق التوقيت: نحوّل إلى UTC قبل الحفظ

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    pass


_engine: Engine | None = None
_SessionLocal: sessionmaker | None = None


def default_database_url() -> str:
    from marsad.core.paths import ensure_storage

    root = ensure_storage().root
    return f"sqlite:///{(root / 'marsad-dev.db').as_posix()}"


def init_engine(url: str | None = None) -> Engine:
    global _engine, _SessionLocal
    from marsad.config import get_settings

    url = url or get_settings().database_url or default_database_url()
    kwargs = {"future": True, "pool_pre_ping": True}
    pool = os.environ.get("MARSAD_DB_POOL", "")
    if pool.isdigit() and not url.startswith("sqlite"):
        # «جهاز متواضع» (ذاكرة أقل من 12 غيغابايت أو قرص HDD): اتصالات أقل بالقاعدة
        kwargs.update(pool_size=max(1, int(pool)), max_overflow=max(1, int(pool)))
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    _engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(_engine, "connect")
        def _fk_on(dbapi_conn, _):  # فرض المفاتيح الأجنبية في SQLite، وتمكين SAVEPOINT
            dbapi_conn.isolation_level = None
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
            # طلبات متزامنة (الرصد والواجهة معًا): القارئ لا ينتظر الكاتب، والكاتب ينتظر دوره حتى 30 ثانية بدل «database is locked»
            dbapi_conn.execute("PRAGMA busy_timeout=30000")
            if ":memory:" not in url and "mode=memory" not in url:
                try:
                    dbapi_conn.execute("PRAGMA journal_mode=WAL")
                except Exception:  # noqa: BLE001 — قرص لا يدعم WAL (مجلد شبكة): يبقى الوضع العادي
                    pass

        @event.listens_for(_engine, "begin")
        def _begin(conn):
            raw = conn.connection.dbapi_connection
            if getattr(raw, "in_transaction", False):
                # اتصال بقيت فيه معاملة مفتوحة من خطأ سابق: تُلغى بدل «cannot start a transaction within a transaction»
                raw.execute("ROLLBACK")
            conn.exec_driver_sql("BEGIN")

        @event.listens_for(_engine, "reset")
        def _reset(dbapi_conn, record, reset_state=None):
            if getattr(dbapi_conn, "in_transaction", False):
                try:
                    dbapi_conn.execute("ROLLBACK")
                except Exception:  # noqa: BLE001
                    pass
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    return _engine


def get_engine() -> Engine:
    return _engine or init_engine()


def get_db() -> Iterator[Session]:
    if _SessionLocal is None:
        init_engine()
    db = _SessionLocal()
    try:
        yield db
    finally:
        db.close()


MIGRATE_LOCK = 0x6D61727361640001  # «marsad» + 1: قفل استشاري واحد للترحيل في PostgreSQL


def migrate() -> None:
    """يطبّق الترحيلات حتى آخر إصدار. يُستدعى عند بدء كل خدمة.

    على الخادم يبدأ الخادم والعامل معًا: قفل استشاري في PostgreSQL يجعل واحدًا فقط يأخذ نسخة الأمان ويرحّل،
    والآخر ينتظر ثم يجد القاعدة محدّثة فلا ينسخ ولا يرحّل مرة ثانية."""
    from marsad.migrate import upgrade
    from marsad.transfer import backup_before_migrate

    from marsad.ops import startup

    eng = get_engine()
    if eng.dialect.name != "postgresql":
        backup_before_migrate(eng)  # ترحيل معلّق على قاعدة فيها بيانات: نسخة أمان أولًا
        startup.phase("migrate", "ترقية قاعدة البيانات…", beat=True)
        try:
            upgrade(eng)
        finally:
            startup.end("migrate")
        return
    with eng.connect() as lock:
        lock.exec_driver_sql(f"SELECT pg_advisory_lock({MIGRATE_LOCK})")
        lock.commit()
        try:
            backup_before_migrate(eng)
            startup.phase("migrate", "ترقية قاعدة البيانات… لا تطفئ الجهاز.", beat=True)
            try:
                upgrade(eng)
            finally:
                startup.end("migrate")
        finally:
            lock.exec_driver_sql(f"SELECT pg_advisory_unlock({MIGRATE_LOCK})")
            lock.commit()

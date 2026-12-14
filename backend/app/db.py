from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .core.config import DATA_DIR, settings

DATA_DIR.mkdir(parents=True, exist_ok=True)

if settings.resolved_database_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
else:
    connect_args = {}

engine = create_engine(settings.resolved_database_url, connect_args=connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


if settings.resolved_database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _connection_record):  # pragma: no cover - driver hook
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def _migrate_sqlite_auth_schema() -> None:
    """Add auth columns to an existing SQLite database without deleting it."""
    if not settings.resolved_database_url.startswith("sqlite"):
        return
    with engine.begin() as connection:
        columns = {
            row[1]
            for row in connection.exec_driver_sql("PRAGMA table_info(users)").fetchall()
        }
        if columns:
            additions = {
                "email": "VARCHAR(255)",
                "password_hash": "VARCHAR(255)",
                "is_active": "BOOLEAN NOT NULL DEFAULT 1",
                "must_change_password": "BOOLEAN NOT NULL DEFAULT 0",
                "last_login_at": "DATETIME",
            }
            for name, ddl in additions.items():
                if name not in columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE users ADD COLUMN {name} {ddl}"
                    )
            connection.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users(email)"
            )
            connection.exec_driver_sql(
                "UPDATE users SET role = 'admin' WHERE role = 'manager'"
            )

            tables = {
                row[0]
                for row in connection.exec_driver_sql(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            if "traces" in tables:
                trace_columns = {
                    row[1]
                    for row in connection.exec_driver_sql("PRAGMA table_info(traces)").fetchall()
                }
                trace_additions = {
                    "source": "VARCHAR(32) NOT NULL DEFAULT 'internal'",
                    "topic_classification": "VARCHAR(16) NOT NULL DEFAULT 'hr'",
                    "topic_confidence": "FLOAT NOT NULL DEFAULT 0",
                    "topic_reason": "TEXT NOT NULL DEFAULT ''",
                    "guardrail_action": "VARCHAR(24) NOT NULL DEFAULT 'allow'",
                    "security_flags": "JSON NOT NULL DEFAULT '[]'",
                    "conversation_id": "VARCHAR(36)",
                    "message_id": "VARCHAR(36)",
                }
                for name, ddl in trace_additions.items():
                    if name not in trace_columns:
                        connection.exec_driver_sql(
                            f"ALTER TABLE traces ADD COLUMN {name} {ddl}"
                        )
                connection.exec_driver_sql(
                    "CREATE INDEX IF NOT EXISTS ix_traces_conversation_id ON traces(conversation_id)"
                )
            if "documents" in tables:
                connection.exec_driver_sql(
                    "UPDATE documents SET access_role = 'admin' "
                    "WHERE access_role = 'manager'"
                )


def init_db() -> None:
    from . import models  # noqa: F401  (register mappers)

    Base.metadata.create_all(bind=engine)
    _migrate_sqlite_auth_schema()


def reset_db() -> None:
    """Drop and recreate every table. Used by tests and the eval harness."""
    from . import models  # noqa: F401

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

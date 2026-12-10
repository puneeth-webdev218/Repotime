"""SQLAlchemy database engine, session management, and pgvector bootstrap."""

from typing import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Base ORM class for all database models."""


def _build_engine(database_url: str):
    connect_args = {}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    engine = create_engine(
        database_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )
    if database_url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return engine


settings = get_settings()
engine = _build_engine(settings.database_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a transactional database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Initialize pgvector extension on PostgreSQL, ensure tables exist, and apply safe SQLite column upgrades."""
    if settings.database_url.startswith("postgresql"):
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    # Import all models so metadata is populated before create_all
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=engine)

    # Ensure pre-existing local SQLite databases gain newly added columns non-destructively
    if settings.database_url.startswith("sqlite"):
        _ensure_sqlite_columns()


def _ensure_sqlite_columns() -> None:
    column_migrations = {
        "repositories": [
            ("detected_frameworks_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("total_source_files", "INTEGER NOT NULL DEFAULT 0"),
            ("total_code_chunks", "INTEGER NOT NULL DEFAULT 0"),
            ("total_endpoints", "INTEGER NOT NULL DEFAULT 0"),
            ("total_db_models", "INTEGER NOT NULL DEFAULT 0"),
            ("execution_flows_json", "TEXT NOT NULL DEFAULT '[]'"),
        ],
        "chat_messages": [
            ("question_type", "VARCHAR(50)"),
            ("code_references_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("execution_flow_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("retrieved_files_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("follow_up_questions_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("related_symbols_json", "TEXT NOT NULL DEFAULT '[]'"),
        ],
        "code_embeddings": [
            ("code_chunk_id", "VARCHAR(36)"),
        ],
    }
    with engine.begin() as conn:
        for table, cols in column_migrations.items():
            existing = {
                row[1] for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
            }
            if not existing:
                continue
            for col_name, col_def in cols:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}"))

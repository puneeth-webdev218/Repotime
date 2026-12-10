"""Pytest configuration and shared isolated database/client fixtures."""

import os
from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

# Ensure tests run isolated from local .env keys and databases
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["LLM_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-repotime-unit-tests-64chars-long")
os.environ.setdefault("RATE_LIMIT_REQUESTS_PER_MINUTE", "5000")

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app import models  # noqa: E402, F401
from tests.fixtures.sample_repo_factory import create_evolving_sample_repo  # noqa: E402


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    db_file = tmp_path / "test_repotime.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session, tmp_path: Path, monkeypatch) -> Generator[TestClient, None, None]:
    from app.config import get_settings

    settings = get_settings()
    clone_dir = tmp_path / "clones"
    clone_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "temp_clone_dir", str(clone_dir))
    monkeypatch.setattr(settings, "allow_local_repo_paths", True)
    monkeypatch.setattr(settings, "llm_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    # Also ensure background worker uses the same test SessionLocal & skip real init_db
    import app.main as main_mod
    import app.workers.ingestion_worker as iw
    TestingSession = sessionmaker(bind=db_session.get_bind(), autocommit=False, autoflush=False, future=True)
    monkeypatch.setattr(iw, "SessionLocal", TestingSession)
    monkeypatch.setattr(main_mod, "init_db", lambda: None)

    with TestClient(app) as tc:
        yield tc

    app.dependency_overrides.clear()


@pytest.fixture()
def sample_git_repo(tmp_path: Path) -> tuple[Path, list[str]]:
    return create_evolving_sample_repo(tmp_path)

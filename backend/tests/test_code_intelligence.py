"""Tests for AST source code parsing, secret redaction, code graph, execution flows, hybrid RAG, and evolution story."""

from pathlib import Path

import git


def _create_fullstack_test_repo(base_dir: Path) -> Path:
    repo_dir = base_dir / "fullstack-app"
    repo_dir.mkdir(parents=True, exist_ok=True)
    repo = git.Repo.init(str(repo_dir))
    with repo.config_writer() as cw:
        cw.set_value("user", "name", "Repo Architect")
        cw.set_value("user", "email", "architect@example.com")

    files = {
        "requirements.txt": "fastapi==0.115.0\nsqlalchemy==2.0.35\npyjwt==2.9.0\n",
        "backend/app/database.py": (
            "from sqlalchemy import create_engine\n"
            "from sqlalchemy.orm import DeclarativeBase, sessionmaker\n"
            "DATABASE_URL = 'postgresql+psycopg://app:pass@localhost:5432/app'\n"
            "class Base(DeclarativeBase):\n    pass\n"
            "engine = create_engine(DATABASE_URL)\n"
            "SessionLocal = sessionmaker(bind=engine)\n"
        ),
        "backend/app/models.py": (
            "from sqlalchemy import ForeignKey, String\n"
            "from sqlalchemy.orm import Mapped, mapped_column, relationship\n"
            "from backend.app.database import Base\n\n"
            "class User(Base):\n"
            "    __tablename__ = 'users'\n"
            "    id: Mapped[str] = mapped_column(String(36), primary_key=True)\n"
            "    email: Mapped[str] = mapped_column(String(255), unique=True)\n"
            "    password_hash: Mapped[str] = mapped_column(String(255))\n"
            "    orders = relationship('Order', back_populates='owner')\n\n"
            "class Order(Base):\n"
            "    __tablename__ = 'orders'\n"
            "    id: Mapped[str] = mapped_column(String(36), primary_key=True)\n"
            "    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'))\n"
            "    owner = relationship('User', back_populates='orders')\n"
        ),
        "backend/app/security.py": (
            "import jwt\n"
            "SECRET_KEY = 'sk-testsecretvalue1234567890abcdef'\n\n"
            "def verify_password(plain: str, hashed: str) -> bool:\n"
            "    return plain == hashed\n\n"
            "def create_access_token(user_id: str) -> str:\n"
            "    return jwt.encode({'sub': user_id}, SECRET_KEY, algorithm='HS256')\n"
        ),
        "backend/app/auth_service.py": (
            "from sqlalchemy import select\n"
            "from backend.app.models import User\n"
            "from backend.app.security import create_access_token, verify_password\n\n"
            "def authenticate_user(db, email: str, password: str) -> str:\n"
            "    user = db.scalar(select(User).where(User.email == email))\n"
            "    if not user or not verify_password(password, user.password_hash):\n"
            "        raise ValueError('Invalid credentials')\n"
            "    return create_access_token(user.id)\n"
        ),
        "backend/app/routers/auth.py": (
            "from fastapi import APIRouter, Depends\n"
            "from backend.app.auth_service import authenticate_user\n"
            "router = APIRouter(prefix='/api/auth')\n\n"
            "@router.post('/login')\n"
            "def login(email: str, password: str, db=Depends()):\n"
            "    token = authenticate_user(db, email, password)\n"
            "    return {'access_token': token}\n"
        ),
        "frontend/src/LoginPage.tsx": (
            "export function LoginPage() {\n"
            "  async function submit() {\n"
            "    await fetch('/api/auth/login');\n"
            "  }\n"
            "  return null;\n"
            "}\n"
        ),
        "node_modules/ignored/index.js": "console.log('should be excluded');\n",
    }

    for rel, content in files.items():
        full = repo_dir / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(content, encoding="utf-8")

    repo.index.add(list(files.keys()))
    repo.index.commit("feat: initial fullstack application with FastAPI auth and SQLAlchemy models")

    # Second commit modifying auth_service to test cross-commit relationships
    auth_svc = repo_dir / "backend/app/auth_service.py"
    auth_svc.write_text(
        auth_svc.read_text(encoding="utf-8") + "\n# Added extra validation check\n",
        encoding="utf-8",
    )
    repo.index.add(["backend/app/auth_service.py"])
    repo.index.commit("refactor: update authenticate_user validation")

    return repo_dir


def _auth_headers(client) -> dict[str, str]:
    resp = client.post(
        "/api/auth/register",
        json={
            "email": "codeintel@test.io",
            "username": "codeintel",
            "full_name": "Code Intel",
            "password": "Password123!",
        },
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_full_codebase_understanding_and_hybrid_rag(client, tmp_path: Path):
    repo_dir = _create_fullstack_test_repo(tmp_path)
    headers = _auth_headers(client)

    create_resp = client.post(
        "/api/repositories",
        headers=headers,
        json={
            "source_type": "local",
            "source_url": str(repo_dir),
            "name": "Fullstack Code Intel App",
            "auto_analyze": True,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    repo_id = create_resp.json()["id"]

    # 1. Verify Code Overview & Detected Frameworks
    overview = client.get(f"/api/repositories/{repo_id}/code/overview", headers=headers)
    assert overview.status_code == 200
    ov_data = overview.json()
    assert "FastAPI" in ov_data["detected_frameworks"]
    assert "SQLAlchemy" in ov_data["detected_frameworks"]
    assert "JWT Auth" in ov_data["detected_frameworks"]
    assert ov_data["total_endpoints"] >= 1
    assert ov_data["total_db_models"] >= 2
    assert ov_data["total_relationships"] >= 4
    assert len(ov_data["execution_flows"]) >= 1

    # 2. Verify node_modules excluded and secrets redacted in indexed file content
    files_resp = client.get(f"/api/repositories/{repo_id}/code/files", headers=headers)
    assert files_resp.status_code == 200
    file_paths = {f["file_path"] for f in files_resp.json()}
    assert "node_modules/ignored/index.js" not in file_paths
    assert "backend/app/security.py" in file_paths

    sec_detail = client.get(
        f"/api/repositories/{repo_id}/code/files/content?path=backend/app/security.py",
        headers=headers,
    )
    assert sec_detail.status_code == 200
    assert "sk-testsecretvalue" not in sec_detail.json()["content_text"]
    assert "[REDACTED_SECRET]" in sec_detail.json()["content_text"]
    assert len(sec_detail.json()["chunks"]) >= 2

    # 3. Verify API Endpoints & Database Models extraction
    eps = client.get(f"/api/repositories/{repo_id}/code/endpoints", headers=headers).json()
    login_eps = [e for e in eps if e["path"] == "/api/auth/login" and e["method"] == "POST"]
    assert len(login_eps) == 1
    assert login_eps[0]["handler_name"] == "login"
    assert "User" in login_eps[0]["model_accesses"]

    models = client.get(f"/api/repositories/{repo_id}/code/models", headers=headers).json()
    model_names = {m["model_name"] for m in models}
    assert {"User", "Order"}.issubset(model_names)

    # 4. Verify Code Relationships & Execution Flow
    rels = client.get(f"/api/repositories/{repo_id}/code/relationships", headers=headers).json()
    rel_types = {r["relationship_type"] for r in rels}
    assert "exposes_endpoint" in rel_types
    assert "accesses_model" in rel_types
    assert "model_relationship" in rel_types
    assert "frontend_calls_api" in rel_types

    # 5. Verify Cross-Commit Relationships & Evolution Story
    story = client.get(f"/api/repositories/{repo_id}/evolution-story", headers=headers)
    assert story.status_code == 200
    assert len(story.json()) >= 1

    commit_rels = client.get(f"/api/repositories/{repo_id}/commit-relationships", headers=headers)
    assert commit_rels.status_code == 200
    assert len(commit_rels.json()) >= 1

    # 6. Verify Hybrid RAG Question Routing & Source-Based Citations
    q1 = client.post(
        f"/api/repositories/{repo_id}/chat",
        headers=headers,
        json={"question": "How does login work internally?"},
    )
    assert q1.status_code == 200
    a1 = q1.json()["assistant_message"]
    assert a1["question_type"] == "authentication"
    ref_paths = {r["file_path"] for r in a1["code_references"]}
    assert any("auth" in p or "security" in p for p in ref_paths)
    assert len(a1["execution_flow"]) >= 2

    q2 = client.post(
        f"/api/repositories/{repo_id}/chat",
        headers=headers,
        json={"question": "Which database models and tables are used?"},
    )
    assert q2.status_code == 200
    a2 = q2.json()["assistant_message"]
    assert a2["question_type"] == "database"
    assert any("models.py" in r["file_path"] or "database.py" in r["file_path"] for r in a2["code_references"])

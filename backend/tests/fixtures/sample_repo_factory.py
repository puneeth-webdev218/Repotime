"""Factory creating a deterministic 7-commit sample Git repository for testing architectural evolution."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import git


def create_evolving_sample_repo(base_dir: Path) -> tuple[Path, list[str]]:
    """
    Create a local Git repository with 7 sequential commits demonstrating architectural evolution:
      1. Initial monolithic application
      2. Introduce REST APIs
      3. Add JWT authentication
      4. Introduce Redis caching
      5. Separate a service into a microservice
      6. Introduce gRPC communication
      7. Add Docker deployment
    Returns (repo_path, commit_hashes_oldest_to_newest).
    """
    repo_dir = base_dir / "sample-evolving-app"
    repo_dir.mkdir(parents=True, exist_ok=True)
    repo = git.Repo.init(str(repo_dir))

    with repo.config_writer() as cw:
        cw.set_value("user", "name", "Alice Architect")
        cw.set_value("user", "email", "alice@example.com")

    base_time = datetime(2025, 6, 1, 10, 0, 0, tzinfo=timezone.utc)
    hashes: list[str] = []

    def _commit(step: int, files: dict[str, str], message: str, author_name: str = "Alice Architect", author_email: str = "alice@example.com", tag: str | None = None):
        for rel_path, content in files.items():
            full = repo_dir / rel_path
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(content, encoding="utf-8")
        repo.index.add(list(files.keys()))
        dt = base_time + timedelta(days=step * 7)
        actor = git.Actor(author_name, author_email)
        c = repo.index.commit(
            message,
            author=actor,
            committer=actor,
            author_date=dt,
            commit_date=dt,
        )
        if tag:
            repo.create_tag(tag, ref=c)
        hashes.append(c.hexsha)
        return c

    # Commit 1: Initial monolithic application
    _commit(
        0,
        {
            "README.md": "# Sample Evolving App\nMonolithic order processing app.\n",
            "requirements.txt": "click==8.1.7\n",
            "app/main.py": "def run_monolith():\n    return 'running monolith'\n",
            "app/models.py": "class Order:\n    pass\n",
        },
        "feat: initial monolithic application setup",
        tag="v0.1.0",
    )

    # Commit 2: Introduce REST APIs
    _commit(
        1,
        {
            "requirements.txt": "click==8.1.7\nfastapi==0.115.0\nuvicorn==0.32.0\n",
            "app/api/routes.py": "from fastapi import APIRouter\nrouter = APIRouter()\n@router.get('/orders')\ndef list_orders():\n    return []\n",
            "app/main.py": "from fastapi import FastAPI\nfrom app.api.routes import router\napp = FastAPI()\napp.include_router(router)\n",
        },
        "feat: introduce REST APIs using FastAPI",
    )

    # Commit 3: Add JWT authentication
    _commit(
        2,
        {
            "requirements.txt": "click==8.1.7\nfastapi==0.115.0\nuvicorn==0.32.0\npyjwt==2.9.0\n",
            "app/auth/jwt_handler.py": "import jwt\ndef verify_token(token: str):\n    return jwt.decode(token, 'secret', algorithms=['HS256'])\n",
            "app/api/routes.py": "from fastapi import APIRouter, Depends\nfrom app.auth.jwt_handler import verify_token\nrouter = APIRouter()\n@router.get('/orders')\ndef list_orders(user=Depends(verify_token)):\n    return []\n",
        },
        "feat: add JWT authentication to protect API endpoints",
        author_name="Bob Security",
        author_email="bob@example.com",
    )

    # Commit 4: Introduce Redis caching
    _commit(
        3,
        {
            "requirements.txt": "click==8.1.7\nfastapi==0.115.0\nuvicorn==0.32.0\npyjwt==2.9.0\nredis==5.1.1\n",
            "app/cache/redis_client.py": "import redis\nclient = redis.Redis(host='redis', port=6379)\n",
            "app/api/routes.py": "from app.cache.redis_client import client\n# Cache frequent order queries because repeated DB lookups slowed response time\n",
        },
        "perf: introduce Redis caching layer to reduce repeated database lookups",
        author_name="Bob Security",
        author_email="bob@example.com",
        tag="v0.2.0",
    )

    # Commit 5: Separate a service into a microservice
    _commit(
        4,
        {
            "services/billing/main.py": "def charge_customer(order_id: str):\n    return {'status': 'charged'}\n",
            "services/billing/models.py": "class Invoice:\n    pass\n",
            "app/main.py": "from fastapi import FastAPI\n# Billing moved to dedicated microservice\napp = FastAPI()\n",
        },
        "refactor: extract billing into a separate microservice",
    )

    # Commit 6: Introduce gRPC communication
    _commit(
        5,
        {
            "requirements.txt": "click==8.1.7\nfastapi==0.115.0\nuvicorn==0.32.0\npyjwt==2.9.0\nredis==5.1.1\ngrpcio==1.66.0\n",
            "proto/billing.proto": "syntax = \"proto3\";\nservice BillingService {\n  rpc Charge (ChargeRequest) returns (ChargeReply);\n}\n",
            "services/billing/grpc_server.py": "import grpc\nclass BillingServicer:\n    pass\n",
            "app/clients/billing_grpc_client.py": "import grpc\n# Replace REST communication with gRPC between services for strict contracts\n",
        },
        "feat: replace REST communication with gRPC between services",
    )

    # Commit 7: Add Docker deployment
    _commit(
        6,
        {
            "Dockerfile": "FROM python:3.12-slim\nWORKDIR /app\nCOPY requirements.txt .\nRUN pip install -r requirements.txt\nCOPY . .\n",
            "docker-compose.yml": "services:\n  api:\n    build: .\n  billing:\n    build: .\n  redis:\n    image: redis:7\n",
        },
        "chore: add Docker and docker-compose deployment configuration",
        tag="v1.0.0",
    )

    return repo_dir, hashes

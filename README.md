# RepoTime — AI-Powered Codebase Time Machine

RepoTime is a full-stack codebase intelligence platform that reconstructs **how and why** a software repository's architecture evolved over time using Git history, structural evidence, PostgreSQL + `pgvector` semantic search, and LLM-assisted reasoning.

## Key Features

- **Repository Ingestion Engine**: Safely clones public GitHub repos, private GitHub repos (via OAuth or PAT), HTTPS Git URLs, or local Git repositories into isolated temporary workspaces. Extracts commits, diffs, dependency shifts (`package.json`, `requirements.txt`, `pyproject.toml`, `go.mod`, `pom.xml`), and infrastructure changes.
- **Evidence-Grounded AI Commit Analysis**: Summarizes commits and explicitly distinguishes **documented** motivations (from commit messages / PRs) from **inferred** hypotheses and **unknown** motivations.
- **Architectural Evolution & React Flow Snapshots**: Multi-signal detection of milestones (monolith → REST API → auth → caching → microservices → gRPC → Docker/Kubernetes) rendered as interactive React Flow snapshots with added, modified, and removed component highlighting.
- **Interactive Codebase Timeline**: Filterable commit history with a chronological playback slider and expandable diff inspector.
- **RepoTime AI Chatbot (RAG)**: Semantic retrieval powered by `pgvector` + Git history supplementation, with verified commit/file citations and missing-evidence disclosures.
- **Architecture Decision Records (ADRs)**: Auto-drafted ADRs per milestone with inline editing, side-by-side comparison, and Markdown export.
- **Repository Analytics & Commit Comparison**: Live Recharts analytics and side-by-side comparison between any two commits or release tags.

---

## Tech Stack

- **Frontend**: React 18, Vite, TypeScript, Tailwind CSS, shadcn/ui, React Router, TanStack Query, Recharts, React Flow (`@xyflow/react`), Lucide icons
- **Backend**: Python 3.12, FastAPI, Pydantic, SQLAlchemy 2, Alembic, GitPython, PyJWT, bcrypt, Cryptography (Fernet)
- **Database**: PostgreSQL 16 + `pgvector`
- **AI**: Google Gemini API (or OpenAI-compatible provider) + configurable embeddings

---

## Quick Start with Docker Compose

1. Copy `.env.example` to `.env` and fill in your secrets (`SECRET_KEY`, optional `LLM_API_KEY`, optional GitHub OAuth keys):

   ```bash
   cp .env.example .env
   ```

2. Build and launch PostgreSQL (`pgvector`), FastAPI backend, and React frontend:

   ```bash
   docker compose up --build
   ```

3. Open the application:
   - Frontend: `http://localhost:5173`
   - Backend API docs: `http://localhost:8000/docs`

---

## Running Locally on Windows (Without Docker for App)

### 1. Start PostgreSQL + pgvector

Use Docker for PostgreSQL + pgvector:

```powershell
docker compose up -d db
```

Or point `DATABASE_URL` in `.env` to a local PostgreSQL instance with the `vector` extension enabled.

### 2. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend Setup

```powershell
cd frontend
npm install
npm run dev
```

Visit `http://localhost:5173`.

---

## Running Automated Tests

### Backend Tests (pytest)

Includes unit & integration tests covering Git cloning, 7-commit sample architecture evolution, diff extraction, duplicate commit handling, pgvector/cosine embeddings, RAG citation verification, authentication, authorization, analytics, ADRs, and commit comparison:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

### Frontend Typecheck & Production Build

```powershell
cd frontend
npm run build
```

---

## Security Practices

- JWT Bearer authentication (`HS256`) and `bcrypt` password hashing
- Fernet encryption at rest for stored GitHub tokens and user LLM API keys
- Strict HTTPS / local-path Git URL validation, `GIT_TERMINAL_PROMPT=0`, disabled symlinks/hooks, isolated temp clones with automatic cleanup
- Repository content sanitized and wrapped in `<UNTRUSTED_REPOSITORY_DATA>` tags to protect against prompt injection
- Never executes code from cloned repositories

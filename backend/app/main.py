"""RepoTime FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import analytics, architecture, auth, chatbot, codebase, commits, repositories, timeline
from app.config import get_settings
from app.database import init_db
from app.utils.logging_config import configure_logging
from app.utils.rate_limiter import rate_limit_dependency

settings = get_settings()
configure_logging(settings.debug)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Initializing RepoTime database schema...")
    init_db()
    yield
    logger.info("RepoTime shutting down.")


app = FastAPI(
    title="RepoTime - Codebase Time Machine API",
    version="1.0.0",
    description="Evidence-grounded codebase evolution, architecture reconstruction, and RAG intelligence API.",
    lifespan=lifespan,
    dependencies=[Depends(rate_limit_dependency)],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(repositories.router)
app.include_router(commits.router)
app.include_router(timeline.router)
app.include_router(architecture.router)
app.include_router(chatbot.router)
app.include_router(codebase.router)
app.include_router(analytics.router)


@app.get("/health", tags=["Health"])
def health_check():
    return {
        "status": "ok",
        "service": settings.app_name,
        "llm_configured": bool(settings.resolved_llm_api_key),
        "llm_provider": settings.llm_provider,
        "llm_model": settings.llm_model,
    }

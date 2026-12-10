"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "RepoTime"
    app_env: str = "development"
    debug: bool = False
    secret_key: str = Field(default="dev-insecure-secret-key-change-in-production-64chars")
    access_token_expire_minutes: int = 1440
    frontend_url: str = "http://localhost:5173"
    backend_cors_origins: str = "http://localhost:5173,http://localhost:3000"
    token_encryption_key: str = ""

    # Database
    database_url: str = "postgresql+psycopg://repotime:repotime@localhost:5432/repotime"

    # LLM & Embeddings
    llm_provider: str = "gemini"
    llm_api_key: str = ""
    groq_api_key: str = ""
    llm_model: str = "gemini-2.5-flash"
    llm_base_url: str = ""
    embedding_provider: str = "gemini"
    embedding_model: str = "text-embedding-004"
    embedding_dim: int = 768
    llm_timeout_seconds: int = 45
    llm_max_retries: int = 3

    # GitHub OAuth
    github_client_id: str = ""
    github_client_secret: str = ""
    github_redirect_uri: str = "http://localhost:5173/auth/github/callback"

    # Repository safety & limits
    temp_clone_dir: str = "./tmp_clones"
    max_repo_size_mb: int = 250
    max_commits_per_repo: int = 1000
    max_diff_chars_per_file: int = 6000
    clone_timeout_seconds: int = 120
    allow_local_repo_paths: bool = True
    rate_limit_requests_per_minute: int = 120

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.backend_cors_origins.split(",") if origin.strip()]

    @property
    def resolved_llm_api_key(self) -> str:
        if self.llm_api_key.strip():
            return self.llm_api_key.strip()
        if self.llm_provider.lower() == "groq" and self.groq_api_key.strip():
            return self.groq_api_key.strip()
        return ""

    @property
    def resolved_llm_base_url(self) -> str:
        if self.llm_base_url.strip():
            return self.llm_base_url.strip()
        if self.llm_provider.lower() == "groq":
            return "https://api.groq.com/openai/v1"
        return ""

    @property
    def clone_base_path(self) -> Path:
        path = Path(self.temp_clone_dir).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()

"""Authentication, user profile, GitHub OAuth, and user LLM settings schemas."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field


class UserRegisterRequest(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9_.-]+$")
    full_name: str = Field(default="", max_length=120)
    password: str = Field(min_length=8, max_length=128)


class UserLoginRequest(BaseModel):
    email_or_username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: str
    email: str
    username: str
    full_name: str
    github_connected: bool
    github_username: Optional[str] = None
    preferred_llm_provider: Optional[str] = None
    preferred_llm_model: Optional[str] = None
    has_custom_llm_key: bool = False
    created_at: datetime


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class GitHubConnectTokenRequest(BaseModel):
    personal_access_token: str = Field(min_length=10, max_length=300)


class GitHubOAuthCallbackRequest(BaseModel):
    code: str = Field(min_length=1, max_length=300)


class UserSettingsUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=120)
    preferred_llm_provider: Optional[str] = Field(default=None, max_length=50)
    preferred_llm_model: Optional[str] = Field(default=None, max_length=100)
    llm_api_key: Optional[str] = Field(default=None, max_length=400)
    disconnect_github: bool = False

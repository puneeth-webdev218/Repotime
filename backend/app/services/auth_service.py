"""Authentication, user management, and repository authorization helpers."""

from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.repository import Repository, RepositoryAccess
from app.models.user import User
from app.schemas.auth import (
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
    UserSettingsUpdateRequest,
)
from app.utils.security import (
    create_access_token,
    decrypt_secret,
    encrypt_secret,
    hash_password,
    verify_password,
)


def to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        username=user.username,
        full_name=user.full_name,
        github_connected=bool(user.github_token_encrypted),
        github_username=user.github_username,
        preferred_llm_provider=user.preferred_llm_provider,
        preferred_llm_model=user.preferred_llm_model,
        has_custom_llm_key=bool(user.llm_api_key_encrypted),
        created_at=user.created_at,
    )


def register_user(db: Session, payload: UserRegisterRequest) -> tuple[User, str]:
    existing = db.scalar(
        select(User).where(or_(User.email == payload.email.lower(), User.username == payload.username))
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email or username already exists.",
        )

    user = User(
        email=payload.email.lower(),
        username=payload.username,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(subject=user.id)
    return user, token


def authenticate_user(db: Session, payload: UserLoginRequest) -> tuple[User, str]:
    identifier = payload.email_or_username.strip()
    user = db.scalar(
        select(User).where(or_(User.email == identifier.lower(), User.username == identifier))
    )
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )
    token = create_access_token(subject=user.id)
    return user, token


def update_user_settings(db: Session, user: User, payload: UserSettingsUpdateRequest) -> User:
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.preferred_llm_provider is not None:
        user.preferred_llm_provider = payload.preferred_llm_provider.strip() or None
    if payload.preferred_llm_model is not None:
        user.preferred_llm_model = payload.preferred_llm_model.strip() or None
    if payload.llm_api_key is not None:
        cleaned = payload.llm_api_key.strip()
        user.llm_api_key_encrypted = encrypt_secret(cleaned) if cleaned else None
    if payload.disconnect_github:
        user.github_id = None
        user.github_username = None
        user.github_token_encrypted = None

    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_user_github_token(user: User) -> Optional[str]:
    if not user.github_token_encrypted:
        return None
    token = decrypt_secret(user.github_token_encrypted)
    return token or None


def get_user_llm_config(user: User) -> tuple[Optional[str], Optional[str], Optional[str]]:
    api_key = decrypt_secret(user.llm_api_key_encrypted) if user.llm_api_key_encrypted else None
    return user.preferred_llm_provider, user.preferred_llm_model, api_key or None


def require_repository_access(db: Session, repository_id: str, user_id: str) -> Repository:
    repo = db.get(Repository, repository_id)
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found.")
    if repo.owner_id == user_id:
        return repo
    access = db.scalar(
        select(RepositoryAccess).where(
            RepositoryAccess.repository_id == repository_id,
            RepositoryAccess.user_id == user_id,
        )
    )
    if not access:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this repository.")
    return repo

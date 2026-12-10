"""Authentication, GitHub OAuth, and user settings endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.auth import (
    AuthTokenResponse,
    GitHubConnectTokenRequest,
    GitHubOAuthCallbackRequest,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
    UserSettingsUpdateRequest,
)
from app.services.auth_service import (
    authenticate_user,
    register_user,
    to_user_response,
    update_user_settings,
)
from app.services.github_service import GitHubService
from app.utils.security import encrypt_secret

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegisterRequest, db: Session = Depends(get_db)):
    user, token = register_user(db, payload)
    return AuthTokenResponse(access_token=token, user=to_user_response(user))


@router.post("/login", response_model=AuthTokenResponse)
def login(payload: UserLoginRequest, db: Session = Depends(get_db)):
    user, token = authenticate_user(db, payload)
    return AuthTokenResponse(access_token=token, user=to_user_response(user))


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return to_user_response(current_user)


@router.put("/settings", response_model=UserResponse)
def update_settings(
    payload: UserSettingsUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    updated = update_user_settings(db, current_user, payload)
    return to_user_response(updated)


@router.get("/github/url")
def get_github_oauth_url(current_user: User = Depends(get_current_user)):
    gh = GitHubService()
    try:
        url = gh.get_oauth_authorize_url(state=current_user.id)
        return {"authorize_url": url}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/github/callback", response_model=UserResponse)
async def github_oauth_callback(
    payload: GitHubOAuthCallbackRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    gh = GitHubService()
    try:
        token = await gh.exchange_oauth_code(payload.code)
        gh_user = await gh.fetch_authenticated_user(token)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"GitHub OAuth failed: {exc}")

    current_user.github_id = str(gh_user.get("id") or "")
    current_user.github_username = gh_user.get("login")
    current_user.github_token_encrypted = encrypt_secret(token)
    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return to_user_response(current_user)


@router.post("/github/token", response_model=UserResponse)
async def connect_github_pat(
    payload: GitHubConnectTokenRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    gh = GitHubService()
    try:
        gh_user = await gh.fetch_authenticated_user(payload.personal_access_token.strip())
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid GitHub token or unable to verify with GitHub API.",
        )

    current_user.github_id = str(gh_user.get("id") or "")
    current_user.github_username = gh_user.get("login")
    current_user.github_token_encrypted = encrypt_secret(payload.personal_access_token.strip())
    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return to_user_response(current_user)

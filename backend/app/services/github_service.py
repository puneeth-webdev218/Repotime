"""GitHub REST API & OAuth integration service."""

import logging
from typing import Any, Dict, Optional

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class GitHubService:
    BASE_URL = "https://api.github.com"

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout

    def _headers(self, token: Optional[str] = None) -> Dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "RepoTime-Codebase-Time-Machine",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def get_oauth_authorize_url(self, state: str = "") -> str:
        settings = get_settings()
        if not settings.github_client_id:
            raise ValueError("GitHub OAuth is not configured on this server (missing GITHUB_CLIENT_ID).")
        params = (
            f"client_id={settings.github_client_id}"
            f"&redirect_uri={settings.github_redirect_uri}"
            f"&scope=repo,read:user"
        )
        if state:
            params += f"&state={state}"
        return f"https://github.com/login/oauth/authorize?{params}"

    async def exchange_oauth_code(self, code: str) -> str:
        settings = get_settings()
        if not settings.github_client_id or not settings.github_client_secret:
            raise ValueError("GitHub OAuth credentials are not configured.")
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": settings.github_client_id,
                    "client_secret": settings.github_client_secret,
                    "code": code,
                    "redirect_uri": settings.github_redirect_uri,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            token = data.get("access_token")
            if not token:
                raise ValueError(data.get("error_description") or "Failed to exchange GitHub OAuth code.")
            return token

    async def fetch_authenticated_user(self, token: str) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{self.BASE_URL}/user", headers=self._headers(token))
            resp.raise_for_status()
            return resp.json()

    async def fetch_repository_metadata(
        self, owner: str, repo: str, token: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.get(
                    f"{self.BASE_URL}/repos/{owner}/{repo}",
                    headers=self._headers(token),
                )
                if resp.status_code == 404:
                    return None
                resp.raise_for_status()
                return resp.json()
        except httpx.HTTPError as exc:
            logger.warning("GitHub metadata lookup failed for %s/%s: %s", owner, repo, type(exc).__name__)
            return None

    async def fetch_commit_pull_requests(
        self, owner: str, repo: str, commit_sha: str, token: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.get(
                    f"{self.BASE_URL}/repos/{owner}/{repo}/commits/{commit_sha}/pulls",
                    headers=self._headers(token),
                )
                if resp.status_code != 200:
                    return None
                pulls = resp.json()
                if not pulls:
                    return None
                top = pulls[0]
                return {
                    "number": top.get("number"),
                    "title": top.get("title"),
                    "state": top.get("state"),
                    "body": (top.get("body") or "")[:1500],
                    "html_url": top.get("html_url"),
                    "user": (top.get("user") or {}).get("login"),
                }
        except httpx.HTTPError:
            return None

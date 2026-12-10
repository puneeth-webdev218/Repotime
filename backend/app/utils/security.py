"""Security utilities: password hashing, JWT, token encryption, Git URL validation, and prompt-injection sanitization."""

import base64
import hashlib
import ipaddress
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import urlparse

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings

# Characters or patterns commonly used in prompt injection or Git protocol abuse
_GIT_DANGEROUS_SCHEMES = {"ext", "fd", "ssh+git", "git+ssh"}
_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s*:\s*", re.IGNORECASE),
    re.compile(r"</?untrusted[^>]*>", re.IGNORECASE),
    re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
]
_GITHUB_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_GENERIC_HTTPS_GIT_RE = re.compile(
    r"^https://[A-Za-z0-9.-]+(?::\d+)?/[A-Za-z0-9_./-]+(?:\.git)?/?$"
)


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(subject: str, expires_delta: Optional[timedelta] = None) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    payload = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": "access",
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> Optional[dict]:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
        if payload.get("type") != "access":
            return None
        return payload
    except jwt.PyJWTError:
        return None


def _get_fernet() -> Fernet:
    settings = get_settings()
    raw_key = settings.token_encryption_key.strip()
    if raw_key:
        try:
            return Fernet(raw_key.encode("utf-8"))
        except Exception:
            pass
    digest = hashlib.sha256(settings.secret_key.encode("utf-8")).digest()
    fernet_key = base64.urlsafe_b64encode(digest)
    return Fernet(fernet_key)


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return ""


def _is_blocked_host(hostname: str) -> bool:
    lower = hostname.lower().strip("[]")
    if lower in {"localhost", "127.0.0.1", "::1", "0.0.0.0", "169.254.169.254", "metadata.google.internal"}:
        return True
    try:
        ip = ipaddress.ip_address(lower)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
    except ValueError:
        return False


def validate_git_source(source_type: str, raw_url_or_path: str, allow_local: bool = True) -> Tuple[str, Optional[str], Optional[str]]:
    """
    Validate and normalize repository source.

    Returns (normalized_identifier, github_owner, github_repo).
    Raises ValueError on unsafe or malformed inputs.
    """
    value = (raw_url_or_path or "").strip()
    if not value:
        raise ValueError("Repository URL or path cannot be empty.")
    if any(ch in value for ch in ["\n", "\r", "\x00", ";", "|", "&", "`", "$("]):
        raise ValueError("Repository source contains disallowed characters.")
    if value.startswith("-"):
        raise ValueError("Repository source cannot start with '-'.")

    if source_type == "local":
        if not allow_local:
            raise ValueError("Local repository paths are disabled by server configuration.")
        resolved = Path(value).expanduser().resolve()
        if not resolved.exists() or not resolved.is_dir():
            raise ValueError("Local repository path does not exist or is not a directory.")
        if not (resolved / ".git").exists():
            raise ValueError("Local path is not a valid Git repository (missing .git directory).")
        return str(resolved), None, None

    if source_type == "upload":
        # Uploaded archive identifier validated separately
        return value, None, None

    # Normalize bare github.com/owner/repo inputs lacking scheme
    if value.lower().startswith(("github.com/", "www.github.com/")):
        value = f"https://{value}"

    parsed = urlparse(value)
    if parsed.scheme.lower() in _GIT_DANGEROUS_SCHEMES or parsed.scheme.lower() != "https":
        raise ValueError("Only HTTPS Git repository URLs are permitted.")
    if parsed.username or parsed.password:
        raise ValueError("Do not embed credentials in repository URLs. Connect GitHub OAuth instead.")
    if not parsed.hostname or _is_blocked_host(parsed.hostname):
        raise ValueError("Repository host is not permitted.")

    host = parsed.hostname.lower()
    if host in {"github.com", "www.github.com"}:
        segments = [seg for seg in parsed.path.split("/") if seg]
        if len(segments) < 2:
            raise ValueError(
                "That looks like a GitHub profile or root URL rather than a specific repository. "
                "Please enter a repository URL like https://github.com/<owner>/<repo>."
            )
        owner = segments[0]
        repo = segments[1][:-4] if segments[1].endswith(".git") else segments[1]
        if not owner or not repo or ".." in owner or ".." in repo:
            raise ValueError("Invalid GitHub repository owner or name.")
        if not _GITHUB_SEGMENT_RE.match(owner) or not _GITHUB_SEGMENT_RE.match(repo):
            raise ValueError("Invalid GitHub repository owner or name.")
        normalized = f"https://github.com/{owner}/{repo}"
        return normalized, owner, repo

    clean_https = f"https://{parsed.netloc}{parsed.path}".rstrip("/")
    if not _GENERIC_HTTPS_GIT_RE.match(clean_https) or ".." in parsed.path:
        raise ValueError("Invalid HTTPS Git repository URL format.")

    return clean_https, None, None


def safe_resolve_within(base_dir: Path, target_rel: str) -> Path:
    """Prevent path traversal outside base_dir."""
    base_resolved = base_dir.resolve()
    candidate = (base_resolved / target_rel).resolve()
    if candidate != base_resolved and base_resolved not in candidate.parents:
        raise ValueError(f"Path traversal detected: {target_rel}")
    return candidate


def sanitize_untrusted_text(text: str, max_len: int = 8000) -> str:
    """Neutralize prompt-injection markers inside repository commits, diffs, or comments."""
    if not text:
        return ""
    cleaned = text[:max_len]
    for pattern in _PROMPT_INJECTION_PATTERNS:
        cleaned = pattern.sub("[sanitized-directive]", cleaned)
    return cleaned


def redact_tokens(text: str) -> str:
    """Ensure GitHub/Bearer tokens never appear in logs or API errors."""
    if not text:
        return ""
    text = re.sub(r"x-access-token:[^@]+@", "x-access-token:[REDACTED]@", text)
    text = re.sub(r"gh[pousr]_[A-Za-z0-9_]+", "[REDACTED_GITHUB_TOKEN]", text)
    return text

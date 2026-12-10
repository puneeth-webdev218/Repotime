"""Safe Git repository cloning, history extraction, dependency parsing, and structural signal detection."""

import logging
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Generator, List, Optional, Set, Tuple

import git

from app.config import get_settings
from app.utils.security import redact_tokens, safe_resolve_within, sanitize_untrusted_text

logger = logging.getLogger(__name__)

DEPENDENCY_FILENAMES = {
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "requirements.txt",
    "pyproject.toml",
    "pipfile",
    "poetry.lock",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "go.mod",
    "cargo.toml",
    "gemfile",
    "composer.json",
}

CONFIG_INFRA_FILENAMES = {
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
    "nginx.conf",
    "alembic.ini",
    "makefile",
    ".env.example",
    "tsconfig.json",
    "vite.config.ts",
    "vite.config.js",
}

CONFIG_DIR_PREFIXES = (
    ".github/workflows/",
    "k8s/",
    "kubernetes/",
    "helm/",
    "terraform/",
    "infra/",
    "deploy/",
    "docker/",
    "proto/",
    "protos/",
    "migrations/",
    "alembic/",
)

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg", ".pdf",
    ".zip", ".tar", ".gz", ".jar", ".war", ".exe", ".dll", ".so",
    ".woff", ".woff2", ".ttf", ".eot", ".mp4", ".mp3", ".pyc", ".lockb",
}


@dataclass
class ExtractedFileChange:
    file_path: str
    old_path: Optional[str]
    change_type: str  # added, modified, deleted, renamed
    module_name: str
    is_binary: bool
    is_dependency_file: bool
    is_config_file: bool
    insertions: int
    deletions: int
    diff_excerpt: str


@dataclass
class ExtractedCommit:
    commit_hash: str
    short_hash: str
    parent_hashes: List[str]
    is_merge: bool
    author_name: str
    author_email: str
    committed_at: datetime
    sequence_index: int
    message: str
    subject: str
    branches: List[str] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    files_changed_count: int = 0
    insertions: int = 0
    deletions: int = 0
    category: str = "chore"
    is_architecturally_significant: bool = False
    dependency_changes: List[Dict[str, str]] = field(default_factory=list)
    structural_signals: List[str] = field(default_factory=list)
    diff_summary: str = ""
    changed_files: List[ExtractedFileChange] = field(default_factory=list)


@dataclass
class ExtractedRepositoryHistory:
    default_branch: str
    branches: List[str]
    tags: List[str]
    primary_language: Optional[str]
    commits: List[ExtractedCommit]


def derive_module_name(file_path: str) -> str:
    parts = [p for p in file_path.replace("\\", "/").split("/") if p]
    if len(parts) <= 1:
        return "root"
    if parts[0] in {"backend", "frontend", "services", "apps", "packages", "src"} and len(parts) >= 3:
        return f"{parts[0]}/{parts[1]}"
    return parts[0]


def is_dependency_file(file_path: str) -> bool:
    name = Path(file_path).name.lower()
    return name in DEPENDENCY_FILENAMES


def is_config_or_infra_file(file_path: str) -> bool:
    normalized = file_path.replace("\\", "/").lower()
    name = Path(normalized).name
    if name in CONFIG_INFRA_FILENAMES or name.startswith("dockerfile"):
        return True
    return any(normalized.startswith(prefix) for prefix in CONFIG_DIR_PREFIXES)


def _directory_size_mb(path: Path) -> float:
    total_bytes = 0
    for root, _dirs, files in os.walk(path):
        for fname in files:
            try:
                total_bytes += (Path(root) / fname).stat().st_size
            except OSError:
                pass
    return total_bytes / (1024 * 1024)


def _parse_dependency_diff(file_path: str, diff_text: str) -> List[Dict[str, str]]:
    """Extract added/removed package names from dependency file diffs."""
    changes: List[Dict[str, str]] = []
    name = Path(file_path).name.lower()
    seen: Set[Tuple[str, str]] = set()

    for line in diff_text.splitlines():
        if not line or line.startswith(("+++", "---", "@@")):
            continue
        action = None
        if line.startswith("+"):
            action = "added"
        elif line.startswith("-"):
            action = "removed"
        else:
            continue
        content = line[1:].strip()
        if not content or content.startswith("#"):
            continue

        pkg = None
        if name == "requirements.txt":
            m = re.match(r"^([A-Za-z0-9_.-]+)", content)
            if m:
                pkg = m.group(1)
        elif name == "package.json":
            m = re.match(r'^"([^"]+)"\s*:\s*"[^"]+"', content)
            if m and m.group(1) not in {"name", "version", "description", "main", "scripts", "type", "private"}:
                pkg = m.group(1)
        elif name in {"pyproject.toml", "cargo.toml"}:
            m = re.match(r'^"?([A-Za-z0-9_.-]+)"?\s*=', content)
            if m and m.group(1).lower() not in {"name", "version", "description", "requires-python", "edition"}:
                pkg = m.group(1)
        elif name == "go.mod":
            m = re.match(r"^(?:require\s+)?([A-Za-z0-9._/-]+)\s+v", content)
            if m:
                pkg = m.group(1)
        elif name == "pom.xml":
            m = re.search(r"<artifactId>([^<]+)</artifactId>", content)
            if m:
                pkg = m.group(1)

        if pkg and (pkg, action) not in seen:
            seen.add((pkg, action))
            changes.append({"name": pkg, "action": action, "source": file_path})

    return changes[:40]


def _detect_structural_signals(
    message: str,
    changed_files: List[ExtractedFileChange],
    dep_changes: List[Dict[str, str]],
) -> List[str]:
    """Detect concrete architectural & infrastructure signals from commit evidence."""
    signals: Set[str] = set()
    msg_lower = message.lower()
    paths_lower = [f.file_path.lower() for f in changed_files]
    added_deps = {d["name"].lower() for d in dep_changes if d["action"] == "added"}
    all_diff_text = "\n".join(f.diff_excerpt.lower() for f in changed_files)

    if any(p.endswith(".proto") or "/proto" in p or "grpc" in p for p in paths_lower) or any("grpc" in d for d in added_deps):
        signals.add("grpc_communication")

    if any("dockerfile" in Path(p).name or "docker-compose" in Path(p).name or "compose." in Path(p).name for p in paths_lower):
        signals.add("docker_containerization")

    if any(p.startswith(("k8s/", "kubernetes/", "helm/")) or "deployment.yaml" in p for p in paths_lower):
        signals.add("kubernetes_orchestration")

    if any(p.startswith(".github/workflows/") or p in {".gitlab-ci.yml", "jenkinsfile"} for p in paths_lower):
        signals.add("cicd_pipeline")

    if any("redis" in p or "cache" in p for p in paths_lower) or any("redis" in d for d in added_deps) or "redis" in all_diff_text:
        signals.add("caching_layer")

    if any(k in d for d in added_deps for k in ("kafka", "celery", "rabbitmq", "pika", "bullmq", "kombu")) or any(
        any(k in p for k in ("queue", "worker", "broker", "kafka", "celery", "rabbitmq")) for p in paths_lower
    ):
        signals.add("message_queue")

    if any(any(k in p for k in ("auth", "jwt", "oauth", "security")) for p in paths_lower) or any(
        k in d for d in added_deps for k in ("pyjwt", "python-jose", "jsonwebtoken", "passport", "authlib")
    ):
        signals.add("authentication_system")

    if any(any(k in p for k in ("alembic", "migrations", "schema.sql", "prisma/migrations")) for p in paths_lower) or any(
        k in d for d in added_deps for k in ("sqlalchemy", "psycopg", "psycopg2", "prisma", "typeorm", "mongoose", "alembic")
    ):
        signals.add("database_layer")

    if any(any(k in p for k in ("gateway", "proxy", "nginx", "traefik", "envoy")) for p in paths_lower):
        signals.add("api_gateway")

    if any(re.search(r"(^|/)(services|microservices)/[^/]+/", p) for p in paths_lower) or "microservice" in msg_lower:
        signals.add("service_decomposition")

    if any(any(k in p for k in ("routes", "router", "controllers", "api/", "endpoints")) for p in paths_lower) or any(
        k in d for d in added_deps for k in ("fastapi", "flask", "express", "nestjs", "@nestjs/core", "django")
    ):
        signals.add("rest_api_layer")

    if any(p.endswith((".tsx", ".jsx", ".vue", ".svelte")) for p in paths_lower) or any(
        k in d for d in added_deps for k in ("react", "vue", "next", "svelte", "@angular/core")
    ):
        signals.add("frontend_ui")

    if any(f.change_type == "renamed" for f in changed_files) or (
        len({f.module_name for f in changed_files}) >= 3 and any(k in msg_lower for k in ("refactor", "extract", "split", "restructure", "modular"))
    ):
        signals.add("major_refactoring")

    if dep_changes:
        signals.add("dependency_shift")

    return sorted(signals)


def _classify_commit(message: str, changed_files: List[ExtractedFileChange], signals: List[str]) -> Tuple[str, bool]:
    msg = message.lower()
    arch_signals = {
        "grpc_communication",
        "docker_containerization",
        "kubernetes_orchestration",
        "caching_layer",
        "message_queue",
        "authentication_system",
        "database_layer",
        "api_gateway",
        "service_decomposition",
        "rest_api_layer",
        "frontend_ui",
        "major_refactoring",
    }
    is_arch = bool(arch_signals.intersection(signals)) or any(
        k in msg for k in ("architect", "migrate", "microservice", "grpc", "redis", "docker", "kubernetes", "gateway", "jwt", "oauth")
    )

    if is_arch:
        return "architecture", True
    if any(k in msg for k in ("fix", "bug", "hotfix", "patch", "resolve", "crash")):
        return "bugfix", False
    if any(k in msg for k in ("refactor", "cleanup", "clean up", "reorganize", "rename")):
        return "refactor", len(changed_files) >= 5
    if changed_files and all(f.is_dependency_file for f in changed_files):
        return "dependency", False
    if changed_files and all(f.is_config_file for f in changed_files):
        return "infra", False
    if changed_files and all("test" in f.file_path.lower() for f in changed_files):
        return "test", False
    if changed_files and all(f.file_path.lower().endswith((".md", ".rst", ".txt")) for f in changed_files):
        return "docs", False
    if any(k in msg for k in ("feat", "add", "implement", "introduce", "support")):
        return "feature", False
    return "chore", False


def _detect_primary_language(paths: List[str]) -> Optional[str]:
    ext_map = {
        ".py": "Python",
        ".ts": "TypeScript",
        ".tsx": "TypeScript",
        ".js": "JavaScript",
        ".jsx": "JavaScript",
        ".go": "Go",
        ".rs": "Rust",
        ".java": "Java",
        ".cs": "C#",
        ".rb": "Ruby",
        ".php": "PHP",
    }
    counts: Dict[str, int] = {}
    for p in paths:
        ext = Path(p).suffix.lower()
        lang = ext_map.get(ext)
        if lang:
            counts[lang] = counts.get(lang, 0) + 1
    if not counts:
        return None
    return max(counts.items(), key=lambda item: item[1])[0]


class GitService:
    """Safe Git clone & history extraction service."""

    def __init__(self) -> None:
        self.settings = get_settings()

    @contextmanager
    def cloned_workspace(
        self,
        source_type: str,
        source_url: str,
        github_token: Optional[str] = None,
    ) -> Generator[Path, None, None]:
        """Clone repository into an isolated temporary directory and always clean up."""
        temp_dir = Path(tempfile.mkdtemp(prefix="repotime_", dir=str(self.settings.clone_base_path)))
        clone_target = temp_dir / "repo"

        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GIT_ASKPASS"] = "echo"
        env["GIT_ALLOW_PROTOCOL"] = "file" if source_type == "local" else "https"
        env["GIT_CONFIG_COUNT"] = "3"
        env["GIT_CONFIG_KEY_0"] = "core.symlinks"
        env["GIT_CONFIG_VALUE_0"] = "false"
        env["GIT_CONFIG_KEY_1"] = "protocol.ext.allow"
        env["GIT_CONFIG_VALUE_1"] = "never"
        env["GIT_CONFIG_KEY_2"] = "submodule.recurse"
        env["GIT_CONFIG_VALUE_2"] = "false"

        clone_url = source_url
        if source_type in {"github_public", "github_private"} and github_token and source_url.startswith("https://github.com/"):
            clone_url = source_url.replace("https://github.com/", f"https://x-access-token:{github_token}@github.com/", 1)

        try:
            clone_kwargs = {"env": env}
            if os.name != "nt":
                clone_kwargs["kill_after_timeout"] = self.settings.clone_timeout_seconds
            git.Repo.clone_from(
                clone_url,
                str(clone_target),
                **clone_kwargs,
            )
            size_mb = _directory_size_mb(clone_target)
            if size_mb > self.settings.max_repo_size_mb:
                raise ValueError(
                    f"Repository size ({size_mb:.1f} MB) exceeds limit ({self.settings.max_repo_size_mb} MB)."
                )
            yield clone_target
        except git.GitCommandError as exc:
            safe_msg = redact_tokens(str(exc))
            logger.error("Git clone failed for %s: %s", redact_tokens(source_url), safe_msg)
            raise ValueError(f"Unable to clone repository: {safe_msg}") from exc
        finally:
            def _handle_readonly(func, path, _exc_info):
                try:
                    os.chmod(path, 0o700)
                    func(path)
                except OSError:
                    pass

            shutil.rmtree(temp_dir, onexc=_handle_readonly)

    def extract_history(
        self,
        repo_path: Path,
        branch: Optional[str] = None,
        max_commits: Optional[int] = None,
    ) -> ExtractedRepositoryHistory:
        """Extract chronological commit metadata, file changes, diffs, and structural signals."""
        repo = git.Repo(str(repo_path))
        limit = max_commits or self.settings.max_commits_per_repo

        # Branches & tags
        branches: List[str] = []
        try:
            for ref in repo.references:
                name = ref.name
                if name.startswith("origin/"):
                    short = name[len("origin/"):]
                    if short != "HEAD" and short not in branches:
                        branches.append(short)
                elif not name.startswith("refs/") and name not in branches:
                    branches.append(name)
        except Exception:
            pass

        try:
            active_branch = branch or repo.active_branch.name
        except Exception:
            active_branch = branches[0] if branches else "main"

        commit_tags: Dict[str, List[str]] = {}
        tag_names: List[str] = []
        for tag in repo.tags:
            tag_names.append(tag.name)
            try:
                sha = tag.commit.hexsha
                commit_tags.setdefault(sha, []).append(tag.name)
            except Exception:
                pass

        # Collect commits oldest -> newest
        rev = branch if branch else "HEAD"
        try:
            raw_commits = list(repo.iter_commits(rev, max_count=limit))
        except git.GitCommandError:
            raw_commits = list(repo.iter_commits(max_count=limit))
        raw_commits.reverse()

        extracted_commits: List[ExtractedCommit] = []
        all_paths_seen: List[str] = []

        for idx, commit in enumerate(raw_commits):
            parent_hashes = [p.hexsha for p in commit.parents]
            is_merge = len(commit.parents) > 1
            committed_dt = datetime.fromtimestamp(commit.committed_date, tz=timezone.utc)
            raw_msg = commit.message or ""
            clean_msg = sanitize_untrusted_text(raw_msg.strip(), max_len=4000)
            subject = clean_msg.splitlines()[0][:480] if clean_msg else "(empty commit message)"

            is_root_commit = not commit.parents
            if commit.parents:
                diffs = commit.parents[0].diff(commit, create_patch=True)
            else:
                # GitPython diffs root commit against NULL_TREE as deletions; we invert below
                diffs = commit.diff(git.NULL_TREE, create_patch=True)

            changed_files: List[ExtractedFileChange] = []
            total_ins = 0
            total_del = 0
            dep_changes: List[Dict[str, str]] = []

            for d in diffs:
                new_path = d.b_path or d.a_path or ""
                old_path = d.a_path if d.renamed_file else None
                if not new_path:
                    continue
                # Guard against weird paths
                try:
                    safe_resolve_within(repo_path, new_path)
                except ValueError:
                    continue

                if is_root_commit or d.new_file:
                    ctype = "added"
                elif d.deleted_file:
                    ctype = "deleted"
                elif d.renamed_file:
                    ctype = "renamed"
                else:
                    ctype = "modified"

                ext = Path(new_path).suffix.lower()
                is_bin = ext in BINARY_EXTENSIONS
                diff_text = ""
                ins = 0
                dels = 0
                if not is_bin and d.diff is not None:
                    try:
                        raw_diff = d.diff.decode("utf-8", errors="replace") if isinstance(d.diff, bytes) else str(d.diff)
                        if "Binary files" in raw_diff[:200]:
                            is_bin = True
                        else:
                            fixed_lines = []
                            for line in raw_diff.splitlines():
                                if is_root_commit:
                                    if line.startswith("-") and not line.startswith("---"):
                                        line = "+" + line[1:]
                                    elif line.startswith("+") and not line.startswith("+++"):
                                        line = "-" + line[1:]
                                fixed_lines.append(line)
                                if line.startswith("+") and not line.startswith("+++"):
                                    ins += 1
                                elif line.startswith("-") and not line.startswith("---"):
                                    dels += 1
                            diff_text = sanitize_untrusted_text(
                                "\n".join(fixed_lines), max_len=self.settings.max_diff_chars_per_file
                            )
                    except Exception:
                        is_bin = True

                dep_flag = is_dependency_file(new_path)
                cfg_flag = is_config_or_infra_file(new_path)
                if dep_flag and diff_text:
                    dep_changes.extend(_parse_dependency_diff(new_path, diff_text))

                total_ins += ins
                total_del += dels
                all_paths_seen.append(new_path)

                changed_files.append(
                    ExtractedFileChange(
                        file_path=new_path.replace("\\", "/"),
                        old_path=old_path.replace("\\", "/") if old_path else None,
                        change_type=ctype,
                        module_name=derive_module_name(new_path),
                        is_binary=is_bin,
                        is_dependency_file=dep_flag,
                        is_config_file=cfg_flag,
                        insertions=ins,
                        deletions=dels,
                        diff_excerpt=diff_text,
                    )
                )

            signals = _detect_structural_signals(clean_msg, changed_files, dep_changes)
            category, is_arch = _classify_commit(clean_msg, changed_files, signals)

            file_list_preview = ", ".join(f.file_path for f in changed_files[:8])
            if len(changed_files) > 8:
                file_list_preview += f" (+{len(changed_files) - 8} more)"
            diff_summary = (
                f"Files ({len(changed_files)}): {file_list_preview or 'none'} | "
                f"+{total_ins}/-{total_del} | Signals: {', '.join(signals) if signals else 'none'}"
            )

            extracted_commits.append(
                ExtractedCommit(
                    commit_hash=commit.hexsha,
                    short_hash=commit.hexsha[:7],
                    parent_hashes=parent_hashes,
                    is_merge=is_merge,
                    author_name=(commit.author.name or "Unknown")[:190],
                    author_email=(commit.author.email or "unknown@example.com")[:250],
                    committed_at=committed_dt,
                    sequence_index=idx,
                    message=clean_msg,
                    subject=subject,
                    branches=[active_branch] if active_branch else [],
                    tags=commit_tags.get(commit.hexsha, []),
                    files_changed_count=len(changed_files),
                    insertions=total_ins,
                    deletions=total_del,
                    category=category,
                    is_architecturally_significant=is_arch,
                    dependency_changes=dep_changes,
                    structural_signals=signals,
                    diff_summary=diff_summary,
                    changed_files=changed_files,
                )
            )

        primary_language = _detect_primary_language(all_paths_seen)
        return ExtractedRepositoryHistory(
            default_branch=active_branch,
            branches=branches or [active_branch],
            tags=sorted(set(tag_names)),
            primary_language=primary_language,
            commits=extracted_commits,
        )

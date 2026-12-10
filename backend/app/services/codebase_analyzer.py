"""Language-aware codebase ingestion, AST parsing, secret redaction, and structural chunking."""

import ast
import fnmatch
import hashlib
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.codebase import CodeChunk, CodeDatabaseModel, CodeEndpoint, RepositoryFile
from app.models.repository import Repository
from app.services.git_service import BINARY_EXTENSIONS, derive_module_name
from app.utils.security import redact_tokens, safe_resolve_within

logger = logging.getLogger(__name__)

EXCLUDED_DIRS = {
    ".git",
    "node_modules",
    "dist",
    "build",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".next",
    ".nuxt",
    ".vite",
    "coverage",
    "htmlcov",
    "target",
    "out",
    ".idea",
    ".vscode",
}

EXCLUDED_FILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "cargo.lock",
    "composer.lock",
    ".ds_store",
}

MAX_FILE_BYTES = 350_000
MAX_FILES_PER_REPO = 600

EXT_LANGUAGE_MAP = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".sql": "SQL",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".json": "JSON",
    ".toml": "TOML",
    ".md": "Markdown",
    ".proto": "Protobuf",
    ".sh": "Shell",
    ".css": "CSS",
    ".html": "HTML",
}

_SECRET_LINE_RE = re.compile(
    r"(?i)^(\s*(?:export\s+)?[A-Z0-9_]*(?:SECRET|PASSWORD|PASSWD|TOKEN|API_KEY|PRIVATE_KEY|ACCESS_KEY|CREDENTIAL)[A-Z0-9_]*\s*[=:]\s*)(.+)$"
)
_INLINE_SECRET_RE = re.compile(
    r"(gh[pousr]_[A-Za-z0-9_]{12,}|gsk_[A-Za-z0-9]{12,}|sk-[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z\-_]{20,}|x-access-token:[^@\s]+@)"
)
_ENV_REF_RE = re.compile(
    r"""(?:os\.getenv|os\.environ\.get|process\.env\.|import\.meta\.env\.)\s*\(?["']?([A-Z0-9_]{2,})"""
)


def redact_sensitive_code(text: str) -> str:
    """Redact potential API keys, passwords, and tokens before indexing source code."""
    if not text:
        return ""
    cleaned = redact_tokens(text)
    cleaned = _INLINE_SECRET_RE.sub("[REDACTED_SECRET]", cleaned)
    out_lines = []
    for line in cleaned.splitlines():
        m = _SECRET_LINE_RE.match(line)
        if m and m.group(2).strip() not in {'""', "''", "None", "null", "True", "False", "os.getenv", ""}:
            val = m.group(2).strip()
            # Keep type annotations or code calls intact; redact literal quoted/raw secrets
            if val.startswith(('"', "'")) or (" " not in val and "(" not in val and "[" not in val):
                out_lines.append(f"{m.group(1)}[REDACTED_SECRET]")
                continue
        out_lines.append(line)
    return "\n".join(out_lines)


def _load_gitignore_patterns(repo_root: Path) -> List[str]:
    gi = repo_root / ".gitignore"
    if not gi.exists():
        return []
    patterns: List[str] = []
    try:
        for line in gi.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if s and not s.startswith("#") and not s.startswith("!"):
                patterns.append(s.rstrip("/"))
    except OSError:
        pass
    return patterns


def _is_ignored(rel_path: str, patterns: List[str]) -> bool:
    parts = rel_path.split("/")
    for pat in patterns:
        if pat in parts or fnmatch.fnmatch(rel_path, pat) or fnmatch.fnmatch(Path(rel_path).name, pat):
            return True
    return False


def _detect_file_role(rel_path: str, content: str, language: str) -> str:
    p = rel_path.lower()
    name = Path(p).name
    if "test" in p or name.startswith("test_") or ".spec." in p or ".test." in p:
        return "test"
    if name in {"dockerfile", "docker-compose.yml", "docker-compose.yaml", "nginx.conf"} or ".github/workflows" in p:
        return "infra"
    if name in {"package.json", "requirements.txt", "pyproject.toml", "alembic.ini", "tsconfig.json", "vite.config.ts"} or p.endswith((".yml", ".yaml", ".toml", ".env.example")):
        return "config"
    if p.endswith((".md", ".rst", ".txt")):
        return "doc"
    if any(k in p for k in ("router", "routes", "api/", "controller", "endpoint")):
        return "route"
    if any(k in p for k in ("model", "models/", "schema", "entities", "alembic", "migration")):
        return "model"
    if any(k in p for k in ("service", "services/", "worker", "workers/")):
        return "service"
    if any(k in p for k in ("auth", "security", "jwt", "oauth")):
        return "auth"
    if any(k in p for k in ("hook", "hooks/", "context", "store")):
        return "hook"
    if p.endswith((".tsx", ".jsx", ".vue", ".svelte")) or "component" in p or "pages/" in p:
        return "component"
    if "util" in p or "helper" in p or "lib/" in p:
        return "utility"
    if language == "Python" and "def " in content:
        return "module"
    return "module"


def _call_name(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _call_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return None


def _extract_python_ast(
    rel_path: str,
    content: str,
    module_name: str,
) -> Tuple[List[str], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Parse Python file using stdlib `ast`.
    Returns (imports, chunks, endpoints, db_models).
    """
    lines = content.splitlines()
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return [], _fallback_chunks(rel_path, content, "Python", module_name, []), [], []

    imports: List[str] = []
    router_prefixes: Dict[str, str] = {}

    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                imports.append(f"{mod}.{alias.name}" if mod else alias.name)
        elif isinstance(node, ast.Assign):
            # Detect router = APIRouter(prefix="/api/...")
            if isinstance(node.value, ast.Call):
                cname = _call_name(node.value.func) or ""
                if "APIRouter" in cname or "Blueprint" in cname:
                    prefix = ""
                    for kw in node.value.keywords:
                        if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            prefix = kw.value.value
                    for tgt in node.targets:
                        if isinstance(tgt, ast.Name):
                            router_prefixes[tgt.id] = prefix

    chunks: List[Dict[str, Any]] = []
    endpoints: List[Dict[str, Any]] = []
    db_models: List[Dict[str, Any]] = []

    def _slice_lines(start: int, end: int) -> str:
        s = max(1, start)
        e = min(len(lines), end)
        return "\n".join(lines[s - 1 : e])

    def _calls_in_node(fn_node: ast.AST) -> List[str]:
        calls: Set[str] = set()
        for sub in ast.walk(fn_node):
            if isinstance(sub, ast.Call):
                name = _call_name(sub.func)
                if name:
                    calls.add(name)
        return sorted(calls)[:40]

    def _extract_endpoint_decorator(fn_node: ast.FunctionDef | ast.AsyncFunctionDef, calls: List[str]) -> Optional[Dict[str, Any]]:
        http_methods = {"get", "post", "put", "patch", "delete", "options", "head", "route"}
        for dec in fn_node.decorator_list:
            if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                method_attr = dec.func.attr.lower()
                if method_attr in http_methods:
                    router_var = dec.func.value.id if isinstance(dec.func.value, ast.Name) else "app"
                    sub_path = ""
                    if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                        sub_path = dec.args[0].value
                    prefix = router_prefixes.get(router_var, "")
                    full_path = f"{prefix.rstrip('/')}/{sub_path.lstrip('/')}" if sub_path else (prefix or "/")
                    if not full_path.startswith("/"):
                        full_path = "/" + full_path
                    if full_path != "/" and full_path.endswith("/"):
                        full_path = full_path.rstrip("/")

                    arg_src = ast.get_source_segment(content, fn_node) or ""
                    auth_req = any(k in arg_src for k in ("get_current_user", "verify_token", "Depends(oauth2", "login_required", "HTTPBearer"))
                    deps = [arg.arg for arg in fn_node.args.args if arg.arg not in {"self", "cls"}]

                    return {
                        "method": method_attr.upper() if method_attr != "route" else "ANY",
                        "path": full_path,
                        "handler_name": fn_node.name,
                        "file_path": rel_path,
                        "start_line": fn_node.lineno,
                        "end_line": fn_node.end_lineno or fn_node.lineno,
                        "router_name": router_var,
                        "auth_required": auth_req,
                        "dependencies": deps,
                        "service_calls": calls,
                    }
        return None

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            calls = _calls_in_node(node)
            ep = _extract_endpoint_decorator(node, calls)
            if ep:
                endpoints.append(ep)
            sym_type = "endpoint" if ep else "function"
            args_str = ", ".join(a.arg for a in node.args.args)
            prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
            sig = f"{prefix} {node.name}({args_str})"
            chunks.append(
                {
                    "class_name": None,
                    "symbol_name": node.name,
                    "symbol_type": sym_type,
                    "start_line": node.lineno,
                    "end_line": node.end_lineno or node.lineno,
                    "signature": sig[:480],
                    "docstring": (ast.get_docstring(node) or "")[:1000],
                    "imports": imports[:30],
                    "calls": calls,
                    "content": _slice_lines(node.lineno, node.end_lineno or node.lineno),
                }
            )
        elif isinstance(node, ast.ClassDef):
            bases = [_call_name(b) or "" for b in node.bases]
            is_sqlalchemy_model = any("Base" in b or "Model" in b for b in bases)
            is_pydantic = any("BaseModel" in b or "BaseSettings" in b for b in bases)

            if is_sqlalchemy_model:
                table_name = ""
                fields: List[Dict[str, str]] = []
                rels: List[Dict[str, str]] = []
                for item in node.body:
                    if isinstance(item, ast.Assign):
                        for tgt in item.targets:
                            if isinstance(tgt, ast.Name) and tgt.id == "__tablename__" and isinstance(item.value, ast.Constant):
                                table_name = str(item.value.value)
                            elif isinstance(tgt, ast.Name) and isinstance(item.value, ast.Call):
                                cname = _call_name(item.value.func) or ""
                                if "relationship" in cname and item.value.args and isinstance(item.value.args[0], ast.Constant):
                                    rels.append({"field": tgt.id, "target": str(item.value.args[0].value)})
                                elif "mapped_column" in cname or "Column" in cname:
                                    seg = ast.get_source_segment(content, item.value) or ""
                                    fk = ""
                                    fk_m = re.search(r"""ForeignKey\(\s*["']([^"']+)["']""", seg)
                                    if fk_m:
                                        fk = fk_m.group(1)
                                    fields.append({"name": tgt.id, "foreign_key": fk})
                    elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                        seg = ast.get_source_segment(content, item) or ""
                        fk = ""
                        fk_m = re.search(r"""ForeignKey\(\s*["']([^"']+)["']""", seg)
                        if fk_m:
                            fk = fk_m.group(1)
                        ann = ast.get_source_segment(content, item.annotation) or ""
                        fields.append({"name": item.target.id, "type": ann[:60], "foreign_key": fk})

                if table_name or fields or rels:
                    db_models.append(
                        {
                            "model_name": node.name,
                            "table_name": table_name or node.name.lower(),
                            "orm_framework": "SQLAlchemy",
                            "file_path": rel_path,
                            "start_line": node.lineno,
                            "end_line": node.end_lineno or node.lineno,
                            "fields": fields[:40],
                            "relationships": rels[:20],
                        }
                    )

            class_sym_type = "db_model" if is_sqlalchemy_model else ("schema" if is_pydantic else "class")
            class_calls = _calls_in_node(node)
            chunks.append(
                {
                    "class_name": node.name,
                    "symbol_name": node.name,
                    "symbol_type": class_sym_type,
                    "start_line": node.lineno,
                    "end_line": node.end_lineno or node.lineno,
                    "signature": f"class {node.name}({', '.join(b for b in bases if b)})"[:480],
                    "docstring": (ast.get_docstring(node) or "")[:1000],
                    "imports": imports[:30],
                    "calls": class_calls,
                    "content": _slice_lines(node.lineno, min(node.end_lineno or node.lineno, node.lineno + 120)),
                }
            )

            # Also index individual methods inside larger classes
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    mcalls = _calls_in_node(item)
                    args_str = ", ".join(a.arg for a in item.args.args)
                    chunks.append(
                        {
                            "class_name": node.name,
                            "symbol_name": f"{node.name}.{item.name}",
                            "symbol_type": "method",
                            "start_line": item.lineno,
                            "end_line": item.end_lineno or item.lineno,
                            "signature": f"def {node.name}.{item.name}({args_str})"[:480],
                            "docstring": (ast.get_docstring(item) or "")[:800],
                            "imports": imports[:20],
                            "calls": mcalls,
                            "content": _slice_lines(item.lineno, item.end_lineno or item.lineno),
                        }
                    )

    if not chunks and content.strip():
        chunks = _fallback_chunks(rel_path, content, "Python", module_name, imports)

    return imports, chunks, endpoints, db_models


_JS_IMPORT_RE = re.compile(r"""import\s+(?:.+?\s+from\s+)?["']([^"']+)["']""")
_JS_FUNC_RE = re.compile(
    r"""^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z0-9_]+)\s*\(([^)]*)\)""",
    re.MULTILINE,
)
_JS_ARROW_RE = re.compile(
    r"""^\s*(?:export\s+)?const\s+([A-Za-z0-9_]+)\s*=\s*(?:async\s+)?\(([^)]*)\)\s*(?::[^=]+)?=>""",
    re.MULTILINE,
)
_JS_ROUTE_RE = re.compile(
    r"""\b(?:app|router)\.(get|post|put|patch|delete)\(\s*["']([^"']+)["']""",
    re.IGNORECASE,
)
_JS_API_CALL_RE = re.compile(
    r"""(?:fetch|axios\.(?:get|post|put|patch|delete)|request(?:<[^>]+>)?)\(\s*[`"']([^`"'\s$]+)"""
)


def _extract_js_ts(
    rel_path: str,
    content: str,
    language: str,
    module_name: str,
) -> Tuple[List[str], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Structural parser for TypeScript/JavaScript/React/Express files."""
    imports = _JS_IMPORT_RE.findall(content)
    lines = content.splitlines()
    chunks: List[Dict[str, Any]] = []
    endpoints: List[Dict[str, Any]] = []

    def _find_block_end(start_idx: int) -> int:
        depth = 0
        seen_brace = False
        for i in range(start_idx, min(len(lines), start_idx + 180)):
            line = lines[i]
            depth += line.count("{") - line.count("}")
            if "{" in line:
                seen_brace = True
            if seen_brace and depth <= 0:
                return i + 1
        return min(len(lines), start_idx + 40)

    # Express / Node routes
    for m in _JS_ROUTE_RE.finditer(content):
        ln = content[: m.start()].count("\n") + 1
        endpoints.append(
            {
                "method": m.group(1).upper(),
                "path": m.group(2),
                "handler_name": f"{Path(rel_path).stem}.{m.group(1).lower()}",
                "file_path": rel_path,
                "start_line": ln,
                "end_line": min(len(lines), ln + 20),
                "router_name": "router",
                "auth_required": "auth" in content.lower() or "jwt" in content.lower(),
                "dependencies": [],
                "service_calls": [],
            }
        )

    api_calls = _JS_API_CALL_RE.findall(content)

    seen_lines: Set[int] = set()
    for regex in (_JS_FUNC_RE, _JS_ARROW_RE):
        for m in regex.finditer(content):
            name = m.group(1)
            start_line = content[: m.start()].count("\n") + 1
            if start_line in seen_lines:
                continue
            seen_lines.add(start_line)
            end_line = _find_block_end(start_line - 1)
            snippet = "\n".join(lines[start_line - 1 : end_line])
            is_react = rel_path.endswith((".tsx", ".jsx")) and name[:1].isupper()
            is_hook = name.startswith("use") and len(name) > 3
            sym_type = "react_component" if is_react else ("hook" if is_hook else "function")
            calls = _JS_API_CALL_RE.findall(snippet)
            chunks.append(
                {
                    "class_name": None,
                    "symbol_name": name,
                    "symbol_type": sym_type,
                    "start_line": start_line,
                    "end_line": end_line,
                    "signature": lines[start_line - 1].strip()[:480],
                    "docstring": "",
                    "imports": imports[:30],
                    "calls": calls or api_calls[:15],
                    "content": snippet,
                }
            )

    if not chunks and content.strip():
        chunks = _fallback_chunks(rel_path, content, language, module_name, imports, calls=api_calls[:15])

    return imports, chunks, endpoints


def _fallback_chunks(
    rel_path: str,
    content: str,
    language: str,
    module_name: str,
    imports: List[str],
    calls: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    lines = content.splitlines()
    if not lines:
        return []
    chunks: List[Dict[str, Any]] = []
    step = 80
    sym_type = "config_block" if language in {"YAML", "JSON", "TOML"} or "dockerfile" in rel_path.lower() else "module_chunk"
    for i in range(0, min(len(lines), 400), step):
        start_line = i + 1
        end_line = min(len(lines), i + step)
        part = "\n".join(lines[i:end_line])
        if not part.strip():
            continue
        chunks.append(
            {
                "class_name": None,
                "symbol_name": f"{Path(rel_path).name}#L{start_line}",
                "symbol_type": sym_type,
                "start_line": start_line,
                "end_line": end_line,
                "signature": Path(rel_path).name,
                "docstring": "",
                "imports": imports[:20],
                "calls": calls or [],
                "content": part,
            }
        )
    return chunks


def _detect_frameworks(files_meta: List[Tuple[str, str, List[str]]]) -> List[str]:
    """Detect actual languages, frameworks, and infrastructure from files & imports."""
    detected: Set[str] = set()
    all_imports = " ".join(" ".join(imps) for _, _, imps in files_meta).lower()
    all_paths = [p.lower() for p, _, _ in files_meta]
    all_content_sample = "\n".join(c[:4000].lower() for p, c, _ in files_meta if p.endswith(("package.json", "requirements.txt", "pyproject.toml", "go.mod", "dockerfile", "docker-compose.yml")))

    checks = [
        ("FastAPI", "fastapi" in all_imports or "fastapi" in all_content_sample),
        ("Flask", "flask" in all_imports or "flask" in all_content_sample),
        ("Django", "django" in all_imports or "django" in all_content_sample),
        ("SQLAlchemy", "sqlalchemy" in all_imports or "sqlalchemy" in all_content_sample),
        ("Alembic", "alembic" in all_imports or any("alembic" in p for p in all_paths)),
        ("Pydantic", "pydantic" in all_imports or "pydantic" in all_content_sample),
        ("React", "react" in all_imports or '"react"' in all_content_sample),
        ("Vite", "vite" in all_content_sample or any("vite.config" in p for p in all_paths)),
        ("Tailwind CSS", "tailwindcss" in all_content_sample or any("tailwind.config" in p for p in all_paths)),
        ("Express", "express" in all_imports or '"express"' in all_content_sample),
        ("NestJS", "@nestjs" in all_imports or "@nestjs" in all_content_sample),
        ("PostgreSQL / pgvector", "psycopg" in all_imports or "pgvector" in all_imports or "pgvector" in all_content_sample or "postgres" in all_content_sample),
        ("Redis", "redis" in all_imports or "redis" in all_content_sample),
        ("gRPC", "grpc" in all_imports or any(p.endswith(".proto") for p in all_paths)),
        ("JWT Auth", "jwt" in all_imports or "pyjwt" in all_content_sample or "jsonwebtoken" in all_content_sample),
        ("Docker", any("dockerfile" in p or "docker-compose" in p for p in all_paths)),
        ("Kubernetes", any(p.startswith(("k8s/", "kubernetes/", "helm/")) for p in all_paths)),
        ("GitHub Actions", any(".github/workflows/" in p for p in all_paths)),
    ]
    for label, cond in checks:
        if cond:
            detected.add(label)
    return sorted(detected)


class CodebaseAnalyzer:
    """Indexes repository working tree into RepositoryFile, CodeChunk, CodeEndpoint, and CodeDatabaseModel."""

    def scan_directory(self, repo_path: Path) -> Dict[str, Any]:
        """Pure filesystem + AST scan (safe to run inside a background worker thread)."""
        gitignore_patterns = _load_gitignore_patterns(repo_path)
        scanned_files: List[Dict[str, Any]] = []
        files_meta_for_frameworks: List[Tuple[str, str, List[str]]] = []

        for root, dirs, files in os.walk(repo_path):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRS and not d.startswith(".git"))
            for fname in sorted(files):
                if len(scanned_files) >= MAX_FILES_PER_REPO:
                    break
                if fname.lower() in EXCLUDED_FILES:
                    continue
                full_path = Path(root) / fname
                try:
                    rel_path = full_path.relative_to(repo_path).as_posix()
                    safe_resolve_within(repo_path, rel_path)
                except ValueError:
                    continue

                if _is_ignored(rel_path, gitignore_patterns):
                    continue
                ext = full_path.suffix.lower()
                if ext in BINARY_EXTENSIONS:
                    continue
                try:
                    if full_path.stat().st_size > MAX_FILE_BYTES:
                        continue
                    raw_text = full_path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue

                if "\x00" in raw_text[:1000]:
                    continue

                redacted = redact_sensitive_code(raw_text)
                chash = hashlib.sha256(redacted.encode("utf-8")).hexdigest()
                language = EXT_LANGUAGE_MAP.get(ext, "Dockerfile" if "dockerfile" in fname.lower() else "Text")
                module_name = derive_module_name(rel_path)
                role = _detect_file_role(rel_path, redacted, language)
                env_vars = sorted(set(_ENV_REF_RE.findall(redacted)))

                imports: List[str] = []
                chunks_data: List[Dict[str, Any]] = []
                endpoints_data: List[Dict[str, Any]] = []
                models_data: List[Dict[str, Any]] = []

                if language == "Python":
                    imports, chunks_data, endpoints_data, models_data = _extract_python_ast(rel_path, redacted, module_name)
                elif language in {"TypeScript", "JavaScript"}:
                    imports, chunks_data, endpoints_data = _extract_js_ts(rel_path, redacted, language, module_name)
                else:
                    chunks_data = _fallback_chunks(rel_path, redacted, language, module_name, [])

                files_meta_for_frameworks.append((rel_path, redacted, imports))
                scanned_files.append(
                    {
                        "rel_path": rel_path,
                        "language": language,
                        "module_name": module_name,
                        "role": role,
                        "line_count": len(redacted.splitlines()),
                        "content_hash": chash,
                        "content_text": redacted[:40000],
                        "imports": imports[:60],
                        "env_vars": env_vars[:30],
                        "dependencies": sorted({imp.split(".")[0] for imp in imports if imp})[:40],
                        "chunks": chunks_data,
                        "endpoints": endpoints_data,
                        "models": models_data,
                    }
                )

        frameworks = _detect_frameworks(files_meta_for_frameworks)
        return {"files": scanned_files, "frameworks": frameworks}

    def persist_scan(
        self,
        db: Session,
        repository: Repository,
        scan_result: Dict[str, Any],
        force_reanalyze: bool = False,
    ) -> Dict[str, Any]:
        """Persist scanned files, AST chunks, endpoints, and DB models with incremental hashing."""
        existing_files = {
            rf.file_path: rf
            for rf in db.scalars(
                select(RepositoryFile).where(RepositoryFile.repository_id == repository.id)
            ).all()
        }

        db.execute(delete(CodeEndpoint).where(CodeEndpoint.repository_id == repository.id))
        db.execute(delete(CodeDatabaseModel).where(CodeDatabaseModel.repository_id == repository.id))
        db.flush()

        discovered_paths: Set[str] = set()
        changed_or_new_count = 0

        for item in scan_result["files"]:
            rel_path = item["rel_path"]
            discovered_paths.add(rel_path)

            for ep in item["endpoints"]:
                db.add(
                    CodeEndpoint(
                        repository_id=repository.id,
                        method=ep["method"],
                        path=ep["path"],
                        handler_name=ep["handler_name"],
                        file_path=ep["file_path"],
                        start_line=ep["start_line"],
                        end_line=ep["end_line"],
                        router_name=ep["router_name"],
                        auth_required=ep["auth_required"],
                        dependencies_json=ep["dependencies"],
                        service_calls_json=ep["service_calls"],
                        model_accesses_json=[],
                    )
                )

            for dm in item["models"]:
                db.add(
                    CodeDatabaseModel(
                        repository_id=repository.id,
                        model_name=dm["model_name"],
                        table_name=dm["table_name"],
                        orm_framework=dm["orm_framework"],
                        file_path=dm["file_path"],
                        start_line=dm["start_line"],
                        end_line=dm["end_line"],
                        fields_json=dm["fields"],
                        relationships_json=dm["relationships"],
                    )
                )

            existing = existing_files.get(rel_path)
            if existing and existing.content_hash == item["content_hash"] and not force_reanalyze:
                continue

            changed_or_new_count += 1
            if existing:
                db.execute(delete(CodeChunk).where(CodeChunk.file_id == existing.id))
                rf = existing
            else:
                rf = RepositoryFile(repository_id=repository.id, file_path=rel_path)
                db.add(rf)

            rf.language = item["language"]
            rf.module_name = item["module_name"]
            rf.role = item["role"]
            rf.line_count = item["line_count"]
            rf.content_hash = item["content_hash"]
            rf.content_text = item["content_text"]
            rf.imports_json = item["imports"]
            rf.env_vars_json = item["env_vars"]
            rf.dependencies_json = item["dependencies"]
            db.flush()

            for ch in item["chunks"]:
                chunk_text = ch["content"][:12000]
                chunk_hash = hashlib.sha256(
                    f"{rel_path}:{ch['symbol_name']}:{ch['start_line']}:{chunk_text}".encode("utf-8")
                ).hexdigest()
                db.add(
                    CodeChunk(
                        repository_id=repository.id,
                        file_id=rf.id,
                        file_path=rel_path,
                        language=item["language"],
                        module_name=item["module_name"],
                        class_name=ch["class_name"],
                        symbol_name=ch["symbol_name"][:250],
                        symbol_type=ch["symbol_type"],
                        start_line=ch["start_line"],
                        end_line=ch["end_line"],
                        signature=ch["signature"][:480],
                        docstring=ch["docstring"],
                        imports_json=ch["imports"],
                        dependencies_json=rf.dependencies_json,
                        calls_json=ch["calls"],
                        content=chunk_text,
                        content_hash=chunk_hash,
                    )
                )

        for old_path, old_rf in existing_files.items():
            if old_path not in discovered_paths:
                db.delete(old_rf)

        db.commit()

        frameworks = scan_result["frameworks"]
        all_chunks = list(db.scalars(select(CodeChunk).where(CodeChunk.repository_id == repository.id)).all())
        all_endpoints = list(db.scalars(select(CodeEndpoint).where(CodeEndpoint.repository_id == repository.id)).all())
        all_models = list(db.scalars(select(CodeDatabaseModel).where(CodeDatabaseModel.repository_id == repository.id)).all())

        repository.detected_frameworks_json = frameworks
        repository.total_source_files = len(discovered_paths)
        repository.total_code_chunks = len(all_chunks)
        repository.total_endpoints = len(all_endpoints)
        repository.total_db_models = len(all_models)
        db.add(repository)
        db.commit()

        return {
            "files_indexed": len(discovered_paths),
            "files_updated": changed_or_new_count,
            "chunks": len(all_chunks),
            "endpoints": len(all_endpoints),
            "db_models": len(all_models),
            "frameworks": frameworks,
        }

    def index_working_tree(
        self,
        db: Session,
        repository: Repository,
        repo_path: Path,
        force_reanalyze: bool = False,
    ) -> Dict[str, Any]:
        scan_result = self.scan_directory(repo_path)
        return self.persist_scan(db, repository, scan_result, force_reanalyze=force_reanalyze)

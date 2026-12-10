"""Builds static & inferred code relationship graph and traces end-to-end execution flows."""

import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.codebase import (
    CodeChunk,
    CodeDatabaseModel,
    CodeEndpoint,
    CodeRelationship,
    RepositoryFile,
)
from app.models.repository import Repository


def _resolve_import_to_file(imp: str, file_by_dotted: Dict[str, str], source_file: str) -> str:
    clean = imp.strip()
    if clean in file_by_dotted:
        return file_by_dotted[clean]
    # Try prefix match (e.g. app.services.auth_service.authenticate_user -> app.services.auth_service)
    parts = clean.split(".")
    for cut in range(len(parts), 0, -1):
        cand = ".".join(parts[:cut])
        if cand in file_by_dotted:
            return file_by_dotted[cand]
    # Relative JS/TS import e.g. @/services/api or ./utils
    if clean.startswith("@/"):
        target_part = clean[2:]
        for k, fp in file_by_dotted.items():
            if target_part in fp:
                return fp
    if clean.startswith("."):
        base_dir = Path(source_file).parent
        joined = (base_dir / clean).as_posix()
        for k, fp in file_by_dotted.items():
            if fp.startswith(joined):
                return fp
    return ""


class CodeGraphService:
    """Constructs CodeRelationship graph and traces endpoint-to-DB execution flows."""

    def build_graph_and_flows(self, db: Session, repository: Repository) -> Tuple[int, int]:
        db.execute(delete(CodeRelationship).where(CodeRelationship.repository_id == repository.id))
        db.flush()

        files = list(db.scalars(select(RepositoryFile).where(RepositoryFile.repository_id == repository.id)).all())
        chunks = list(db.scalars(select(CodeChunk).where(CodeChunk.repository_id == repository.id)).all())
        endpoints = list(db.scalars(select(CodeEndpoint).where(CodeEndpoint.repository_id == repository.id)).all())
        db_models = list(db.scalars(select(CodeDatabaseModel).where(CodeDatabaseModel.repository_id == repository.id)).all())

        # Lookup maps
        file_by_dotted: Dict[str, str] = {}
        for f in files:
            no_ext = re.sub(r"\.(py|ts|tsx|js|jsx)$", "", f.file_path)
            dotted = no_ext.replace("/", ".")
            file_by_dotted[dotted] = f.file_path
            file_by_dotted[f.file_path] = f.file_path
            # Handle backend/app/... -> app....
            for prefix in ("backend.", "src.", "app."):
                if dotted.startswith(prefix):
                    file_by_dotted[dotted[len(prefix) :]] = f.file_path
            if ".app." in dotted:
                file_by_dotted["app." + dotted.split(".app.", 1)[1]] = f.file_path

        chunks_by_symbol: Dict[str, List[CodeChunk]] = defaultdict(list)
        chunks_by_file_symbol: Dict[Tuple[str, str], CodeChunk] = {}
        for ch in chunks:
            short_sym = ch.symbol_name.split(".")[-1]
            chunks_by_symbol[ch.symbol_name].append(ch)
            chunks_by_symbol[short_sym].append(ch)
            chunks_by_file_symbol[(ch.file_path, ch.symbol_name)] = ch
            chunks_by_file_symbol[(ch.file_path, short_sym)] = ch

        models_by_name = {m.model_name: m for m in db_models}
        seen_edges: Set[Tuple[str, str, str, str, str]] = set()
        created_rels: List[CodeRelationship] = []

        def _add_rel(
            source_type: str,
            source_name: str,
            source_file: str,
            target_type: str,
            target_name: str,
            target_file: str,
            rel_type: str,
            verification: str = "statically_verified",
            line_number: int | None = None,
            meta: Dict[str, Any] | None = None,
        ) -> None:
            key = (source_file, source_name, target_file, target_name, rel_type)
            if key in seen_edges:
                return
            seen_edges.add(key)
            rel = CodeRelationship(
                repository_id=repository.id,
                source_type=source_type,
                source_name=source_name[:290],
                source_file=source_file,
                target_type=target_type,
                target_name=target_name[:290],
                target_file=target_file,
                relationship_type=rel_type,
                verification_status=verification,
                line_number=line_number,
                metadata_json=meta or {},
            )
            db.add(rel)
            created_rels.append(rel)

        # 1. File-to-file imports
        file_imports_targets: Dict[str, Set[str]] = defaultdict(set)
        for f in files:
            for imp in (f.imports_json or []):
                target_fp = _resolve_import_to_file(imp, file_by_dotted, f.file_path)
                if target_fp and target_fp != f.file_path:
                    file_imports_targets[f.file_path].add(target_fp)
                    _add_rel(
                        "module",
                        f.file_path,
                        f.file_path,
                        "module",
                        target_fp,
                        target_fp,
                        "imports",
                        "statically_verified",
                    )

        # 2. Chunk-level calls & DB model accesses
        chunk_calls_edges: Dict[str, List[CodeChunk]] = defaultdict(list)
        chunk_model_edges: Dict[str, List[CodeDatabaseModel]] = defaultdict(list)

        for ch in chunks:
            imported_files = file_imports_targets.get(ch.file_path, set())
            for call_expr in (ch.calls_json or []):
                base_call = call_expr.split(".")[-1]
                if base_call in {"len", "str", "int", "print", "dict", "list", "set", "get", "add", "commit", "flush", "refresh", "scalars", "scalar", "select"}:
                    continue

                # Check if call instantiates or references a DB model
                if base_call in models_by_name:
                    m = models_by_name[base_call]
                    chunk_model_edges[ch.id].append(m)
                    _add_rel(
                        ch.symbol_type,
                        ch.symbol_name,
                        ch.file_path,
                        "model",
                        m.model_name,
                        m.file_path,
                        "accesses_model",
                        "statically_verified" if m.file_path in imported_files or m.file_path == ch.file_path else "inferred",
                        ch.start_line,
                    )

                # Resolve called function/service symbol
                candidates = chunks_by_symbol.get(base_call) or []
                matched_chunk = None
                verification = "statically_verified"
                for cand in candidates:
                    if cand.id == ch.id:
                        continue
                    if cand.file_path in imported_files or cand.file_path == ch.file_path:
                        matched_chunk = cand
                        verification = "statically_verified"
                        break
                if matched_chunk is None and len(candidates) == 1 and candidates[0].id != ch.id:
                    matched_chunk = candidates[0]
                    verification = "inferred"

                if matched_chunk:
                    chunk_calls_edges[ch.id].append(matched_chunk)
                    rel_kind = "uses_service" if "service" in matched_chunk.file_path.lower() else "calls"
                    _add_rel(
                        ch.symbol_type,
                        ch.symbol_name,
                        ch.file_path,
                        matched_chunk.symbol_type,
                        matched_chunk.symbol_name,
                        matched_chunk.file_path,
                        rel_kind,
                        verification,
                        ch.start_line,
                    )

            # Check direct model references in chunk content (e.g. select(User), db.get(User, ...))
            for m_name, m_obj in models_by_name.items():
                if ch.file_path == m_obj.file_path:
                    continue
                if re.search(rf"\b{re.escape(m_name)}\b", ch.content):
                    chunk_model_edges[ch.id].append(m_obj)
                    _add_rel(
                        ch.symbol_type,
                        ch.symbol_name,
                        ch.file_path,
                        "model",
                        m_obj.model_name,
                        m_obj.file_path,
                        "accesses_model",
                        "statically_verified" if m_obj.file_path in imported_files else "inferred",
                        ch.start_line,
                    )

        # 3. DB model-to-model relationships (ForeignKey / relationship)
        for m in db_models:
            for r in (m.relationships_json or []):
                tgt_name = str(r.get("target") or "")
                tgt_model = models_by_name.get(tgt_name)
                _add_rel(
                    "model",
                    m.model_name,
                    m.file_path,
                    "model",
                    tgt_name,
                    tgt_model.file_path if tgt_model else "",
                    "model_relationship",
                    "statically_verified",
                    m.start_line,
                    {"field": r.get("field")},
                )

        # 4. Endpoints -> Handlers -> Services -> Models & Frontend API calls
        endpoint_by_path: Dict[str, CodeEndpoint] = {}
        for ep in endpoints:
            endpoint_label = f"{ep.method} {ep.path}"
            endpoint_by_path[ep.path] = ep
            _add_rel(
                "endpoint",
                endpoint_label,
                ep.file_path,
                "function",
                ep.handler_name,
                ep.file_path,
                "exposes_endpoint",
                "statically_verified",
                ep.start_line,
            )

            handler_chunk = chunks_by_file_symbol.get((ep.file_path, ep.handler_name))
            if handler_chunk:
                # Traverse up to 2 hops to populate service_calls_json and model_accesses_json on endpoint
                svc_names: Set[str] = set()
                model_names: Set[str] = set()
                visited: Set[str] = {handler_chunk.id}
                frontier = [handler_chunk]
                for _depth in range(3):
                    next_frontier: List[CodeChunk] = []
                    for cur in frontier:
                        for m in chunk_model_edges.get(cur.id, []):
                            model_names.add(m.model_name)
                        for nxt in chunk_calls_edges.get(cur.id, []):
                            svc_names.add(f"{nxt.file_path}:{nxt.symbol_name}")
                            if nxt.id not in visited:
                                visited.add(nxt.id)
                                next_frontier.append(nxt)
                    frontier = next_frontier
                ep.service_calls_json = sorted(svc_names)[:20]
                ep.model_accesses_json = sorted(model_names)[:15]
                db.add(ep)

        # Frontend -> Backend API calls
        for ch in chunks:
            if ch.symbol_type in {"react_component", "hook", "function"} and ch.file_path.endswith((".ts", ".tsx", ".js", ".jsx")):
                for call_str in (ch.calls_json or []):
                    if call_str.startswith("/api/") or "/api/" in call_str:
                        matched_ep = None
                        for ep in endpoints:
                            ep_base = re.sub(r"\{[^}]+\}", "", ep.path).rstrip("/")
                            if ep.path == call_str or (ep_base and ep_base in call_str):
                                matched_ep = ep
                                break
                        _add_rel(
                            ch.symbol_type,
                            ch.symbol_name,
                            ch.file_path,
                            "endpoint",
                            f"{matched_ep.method} {matched_ep.path}" if matched_ep else call_str,
                            matched_ep.file_path if matched_ep else "",
                            "frontend_calls_api",
                            "statically_verified" if matched_ep else "inferred",
                            ch.start_line,
                        )

        # 5. Trace execution flows for key endpoints
        flows: List[Dict[str, Any]] = []
        prioritized_eps = sorted(
            endpoints,
            key=lambda e: (
                0 if any(k in e.path.lower() for k in ("login", "register", "auth", "chat", "repos")) else 1,
                e.file_path,
                e.start_line,
            ),
        )[:15]

        for ep in prioritized_eps:
            steps: List[Dict[str, Any]] = []
            # Check frontend caller
            fe_callers = [
                r for r in created_rels
                if r.relationship_type == "frontend_calls_api"
                and (r.target_file == ep.file_path or ep.path in r.target_name)
            ]
            if fe_callers:
                fc = fe_callers[0]
                steps.append(
                    {
                        "stage": "Frontend Caller",
                        "symbol": fc.source_name,
                        "file_path": fc.source_file,
                        "line": fc.line_number,
                        "verification": fc.verification_status,
                    }
                )

            steps.append(
                {
                    "stage": "API Endpoint",
                    "symbol": f"{ep.method} {ep.path} ({ep.handler_name})",
                    "file_path": ep.file_path,
                    "line": ep.start_line,
                    "verification": "statically_verified",
                }
            )

            handler_chunk = chunks_by_file_symbol.get((ep.file_path, ep.handler_name))
            if handler_chunk:
                visited_ids: Set[str] = {handler_chunk.id}
                queue = [handler_chunk]
                models_added: Set[str] = set()
                for _hop in range(2):
                    nxt_q: List[CodeChunk] = []
                    for cur in queue:
                        for callee in chunk_calls_edges.get(cur.id, [])[:5]:
                            if callee.id not in visited_ids:
                                visited_ids.add(callee.id)
                                nxt_q.append(callee)
                                steps.append(
                                    {
                                        "stage": "Service / Utility" if "service" in callee.file_path.lower() or "util" in callee.file_path.lower() else "Called Function",
                                        "symbol": callee.symbol_name,
                                        "file_path": callee.file_path,
                                        "line": callee.start_line,
                                        "verification": "statically_verified",
                                    }
                                )
                        for m in chunk_model_edges.get(cur.id, []):
                            if m.model_name not in models_added:
                                models_added.add(m.model_name)
                                steps.append(
                                    {
                                        "stage": "Database Model",
                                        "symbol": f"{m.model_name} (table: {m.table_name})",
                                        "file_path": m.file_path,
                                        "line": m.start_line,
                                        "verification": "statically_verified",
                                    }
                                )
                    queue = nxt_q

            flows.append(
                {
                    "name": f"{ep.method} {ep.path}",
                    "handler": ep.handler_name,
                    "auth_required": ep.auth_required,
                    "steps": steps,
                }
            )

        repository.execution_flows_json = flows
        db.add(repository)
        db.commit()
        return len(created_rels), len(flows)

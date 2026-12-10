"""Source-first hybrid RAG pipeline, intelligent question routing, and grounded RepoTime AI chatbot."""

import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models.architecture import ArchitectureDecisionRecord, ArchitectureMilestone
from app.models.chat import ChatMessage, ChatSession
from app.models.codebase import (
    CodeChunk,
    CodeDatabaseModel,
    CodeEndpoint,
    CodeRelationship,
    CommitRelationship,
    EvolutionStage,
    RepositoryFile,
)
from app.models.commit import Commit
from app.models.repository import Repository
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMCallError, LLMNotConfiguredError, LLMService
from app.utils.prompts import RAG_QA_PROMPT
from app.utils.security import sanitize_untrusted_text

logger = logging.getLogger(__name__)

_QUERY_WORDS_RE = re.compile(r"[a-z0-9_./-]{2,}")
_STOP_WORDS = {
    "what", "why", "when", "who", "how", "which", "where", "the", "was", "were",
    "did", "does", "with", "from", "into", "that", "this", "have", "has", "about",
    "between", "before", "after", "explain", "show", "tell", "could", "would",
    "work", "works", "used", "using", "application", "project", "repository", "codebase",
}

_DOMAIN_EXPANSIONS: Dict[str, List[str]] = {
    "authentication": ["auth", "login", "register", "jwt", "token", "password", "bcrypt", "bearer", "oauth", "security", "get_current_user"],
    "authenticate": ["auth", "login", "register", "jwt", "token", "password", "bcrypt", "bearer", "security"],
    "login": ["authenticate", "auth", "token", "password", "verify_password", "create_access_token", "user"],
    "registration": ["register", "signup", "hash_password", "user", "auth"],
    "register": ["register_user", "hash_password", "user", "auth"],
    "database": ["db", "sqlalchemy", "postgres", "postgresql", "pgvector", "sqlite", "model", "session", "engine", "table", "alembic"],
    "frontend": ["react", "vite", "tsx", "component", "page", "context", "api", "fetch", "router", "hook"],
    "backend": ["fastapi", "router", "endpoint", "service", "uvicorn", "api", "app"],
    "cache": ["redis", "caching", "cache_ok"],
    "dependency": ["requirements", "package.json", "pyproject", "import", "library"],
    "dependencies": ["requirements", "package.json", "pyproject", "import", "library"],
}


def classify_question(question: str) -> str:
    """Route incoming question into one of 10 specialized retrieval categories."""
    q = question.lower()
    if any(w in q for w in ("compare", "difference between", "versus", "vs ", "between two")):
        return "comparative"
    if any(w in q for w in ("when was", "which commit", "who ", "evolved", "evolution", "changed over time", "history", "introduced", "replaced", "earlier implementation", "revert")):
        return "git_history"
    if any(w in q for w in ("auth", "login", "register", "registration", "password", "jwt", "token", "oauth", "permission")):
        return "authentication"
    if any(w in q for w in ("database", "postgres", "pgvector", "sqlite", "table", "model", "schema", "orm", "sqlalchemy", "query", "queries")):
        return "database"
    if any(w in q for w in ("frontend", "react", "component", "page", "ui", "state management", "vite", "tailwind")):
        return "frontend"
    if any(w in q for w in ("dependenc", "library", "libraries", "package", "requirements", "why is this particular library")):
        return "dependency"
    if any(w in q for w in ("line by line", "explain this function", "what happens if", "explain function", "explain class")):
        return "code_explanation"
    if any(w in q for w in ("flow", "trace", "end-to-end", "request is processed", "how does", "data flow", "endpoint", "api")):
        return "backend_execution_flow"
    if any(w in q for w in ("function", "class", "method", "symbol", "which files should i modify")):
        return "function_or_class"
    if any(w in q for w in ("architecture", "structured", "technologies", "main modules", "overview")):
        return "general_architecture"
    return "backend_execution_flow"


def _expand_terms(question: str) -> List[str]:
    base_terms = [
        t for t in _QUERY_WORDS_RE.findall(question.lower())
        if t not in _STOP_WORDS
    ]
    expanded: List[str] = list(base_terms)
    for t in base_terms:
        for key, syns in _DOMAIN_EXPANSIONS.items():
            if t == key or key in t:
                expanded.extend(syns)
    # Deduplicate preserving order
    seen: Set[str] = set()
    out: List[str] = []
    for t in expanded:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


class RAGService:
    """Hybrid source-code, graph-traversal, and Git-history RAG service."""

    def __init__(self, llm_service: LLMService) -> None:
        self.llm = llm_service
        self.embedder = EmbeddingService(llm_service)

    def _retrieve_code_chunks(
        self,
        db: Session,
        repository_id: str,
        terms: List[str],
        q_class: str,
        limit: int = 10,
    ) -> List[CodeChunk]:
        all_chunks = list(
            db.scalars(select(CodeChunk).where(CodeChunk.repository_id == repository_id)).all()
        )
        if not all_chunks:
            return []

        role_boost_map = {
            "authentication": ("auth", "security", "jwt", "login", "register", "user"),
            "database": ("model", "database", "db", "alembic", "schema"),
            "frontend": ("frontend", "pages", "components", "services/api", "context"),
            "backend_execution_flow": ("api", "router", "service", "endpoint"),
            "dependency": ("requirements", "package.json", "pyproject", "config"),
            "general_architecture": ("main", "app", "config", "database"),
        }
        boost_words = role_boost_map.get(q_class, ())

        scored: List[Tuple[int, CodeChunk]] = []
        for ch in all_chunks:
            sym_l = ch.symbol_name.lower()
            path_l = ch.file_path.lower()
            sig_l = ch.signature.lower()
            body_l = ch.content.lower()
            score = 0
            for t in terms:
                if t in sym_l:
                    score += 5
                if t in path_l:
                    score += 4
                if t in sig_l:
                    score += 3
                if t in body_l:
                    score += 1
            if any(bw in path_l or bw in sym_l for bw in boost_words):
                score += 2
            if ch.symbol_type in {"endpoint", "db_model", "react_component"}:
                score += 1
            if score > 0:
                scored.append((score, ch))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [ch for _s, ch in scored[:limit]]

    def _traverse_graph_neighbors(
        self,
        db: Session,
        repository_id: str,
        seed_chunks: List[CodeChunk],
        terms: List[str],
        limit: int = 8,
    ) -> Tuple[List[CodeRelationship], List[CodeChunk]]:
        all_rels = list(
            db.scalars(select(CodeRelationship).where(CodeRelationship.repository_id == repository_id)).all()
        )
        if not all_rels:
            return [], []

        seed_files = {ch.file_path for ch in seed_chunks}
        seed_syms = {ch.symbol_name.split(".")[-1].lower() for ch in seed_chunks}

        matched_rels: List[CodeRelationship] = []
        target_files: Set[str] = set()
        target_syms: Set[str] = set()

        for r in all_rels:
            s_match = r.source_file in seed_files or r.source_name.split(".")[-1].lower() in seed_syms
            t_match = r.target_file in seed_files or r.target_name.split(".")[-1].lower() in seed_syms
            term_match = any(t in r.source_name.lower() or t in r.target_name.lower() for t in terms[:8])
            if s_match or t_match or term_match:
                matched_rels.append(r)
                if r.target_file:
                    target_files.add(r.target_file)
                if r.source_file:
                    target_files.add(r.source_file)
                target_syms.add(r.target_name.split(".")[-1])

        neighbor_chunks: List[CodeChunk] = []
        if target_files or target_syms:
            repo_chunks = list(
                db.scalars(select(CodeChunk).where(CodeChunk.repository_id == repository_id)).all()
            )
            seen_ids = {ch.id for ch in seed_chunks}
            for ch in repo_chunks:
                if ch.id in seen_ids:
                    continue
                if ch.file_path in target_files and (
                    ch.symbol_name.split(".")[-1] in target_syms or ch.symbol_type in {"endpoint", "db_model", "function"}
                ):
                    neighbor_chunks.append(ch)
                    seen_ids.add(ch.id)
                    if len(neighbor_chunks) >= limit:
                        break

        return matched_rels[:25], neighbor_chunks

    def _keyword_supplement_commits(
        self,
        db: Session,
        repository_id: str,
        terms: List[str],
        limit: int = 6,
    ) -> List[Commit]:
        all_commits = list(
            db.scalars(
                select(Commit)
                .where(Commit.repository_id == repository_id)
                .order_by(Commit.sequence_index)
            ).all()
        )
        if not terms:
            return all_commits[-limit:]

        scored: List[Tuple[int, Commit]] = []
        for c in all_commits:
            haystack = " ".join(
                [
                    c.commit_hash.lower(),
                    c.short_hash.lower(),
                    c.message.lower(),
                    c.author_name.lower(),
                    " ".join(c.structural_signals_json or []).lower(),
                    " ".join(cf.file_path.lower() for cf in c.changed_files),
                    " ".join(cf.diff_excerpt.lower()[:500] for cf in c.changed_files[:4]),
                    str(c.dependency_changes_json).lower(),
                ]
            )
            score = sum(2 if t in c.message.lower() else 1 for t in terms if t in haystack)
            if c.is_architecturally_significant:
                score += 1
            if score > 0:
                scored.append((score, c))

        scored.sort(key=lambda x: (x[0], x[1].sequence_index), reverse=True)
        return [c for _s, c in scored[:limit]]

    def _verify_citations(
        self,
        db: Session,
        repository_id: str,
        raw_citations: List[Dict[str, Any]],
        fallback_commits: List[Commit],
    ) -> List[Dict[str, Any]]:
        commits = db.scalars(select(Commit).where(Commit.repository_id == repository_id)).all()
        by_hash: Dict[str, Commit] = {}
        valid_paths: Set[str] = set()
        for c in commits:
            by_hash[c.commit_hash] = c
            by_hash[c.short_hash] = c
            for cf in c.changed_files:
                valid_paths.add(cf.file_path)

        verified: List[Dict[str, Any]] = []
        seen_hashes: Set[str] = set()
        for cit in raw_citations or []:
            ch = str(cit.get("commit_hash") or "").strip()
            matched = by_hash.get(ch) or by_hash.get(ch[:7])
            if not matched:
                continue
            fp = cit.get("file_path")
            if fp and fp not in valid_paths:
                fp = matched.changed_files[0].file_path if matched.changed_files else None
            if matched.commit_hash in seen_hashes:
                continue
            seen_hashes.add(matched.commit_hash)
            verified.append(
                {
                    "commit_hash": matched.short_hash,
                    "file_path": fp,
                    "date": matched.committed_at.date().isoformat(),
                    "relevance": str(cit.get("relevance") or matched.subject)[:200],
                }
            )

        if not verified and fallback_commits:
            for c in fallback_commits[:3]:
                verified.append(
                    {
                        "commit_hash": c.short_hash,
                        "file_path": c.changed_files[0].file_path if c.changed_files else None,
                        "date": c.committed_at.date().isoformat(),
                        "relevance": c.subject[:200],
                    }
                )
        return verified

    def _verify_code_references(
        self,
        db: Session,
        repository_id: str,
        raw_refs: List[Dict[str, Any]],
        fallback_chunks: List[CodeChunk],
    ) -> List[Dict[str, Any]]:
        files = {
            rf.file_path: rf
            for rf in db.scalars(select(RepositoryFile).where(RepositoryFile.repository_id == repository_id)).all()
        }
        chunks_by_path: Dict[str, List[CodeChunk]] = {}
        for ch in db.scalars(select(CodeChunk).where(CodeChunk.repository_id == repository_id)).all():
            chunks_by_path.setdefault(ch.file_path, []).append(ch)

        verified: List[Dict[str, Any]] = []
        seen: Set[Tuple[str, int, int]] = set()
        for ref in raw_refs or []:
            fp = str(ref.get("file_path") or "").strip()
            rf = files.get(fp)
            if not rf:
                continue
            max_line = max(1, rf.line_count)
            s_line = max(1, min(max_line, int(ref.get("start_line") or 1)))
            e_line = max(s_line, min(max_line, int(ref.get("end_line") or s_line)))
            key = (fp, s_line, e_line)
            if key in seen:
                continue
            seen.add(key)
            lines = rf.content_text.splitlines()
            snippet = "\n".join(lines[s_line - 1 : min(e_line, s_line + 14)])
            verified.append(
                {
                    "file_path": fp,
                    "start_line": s_line,
                    "end_line": e_line,
                    "symbol_name": ref.get("symbol_name"),
                    "reason": str(ref.get("reason") or "Referenced source implementation")[:200],
                    "snippet": snippet,
                }
            )

        if not verified and fallback_chunks:
            for ch in fallback_chunks[:4]:
                key = (ch.file_path, ch.start_line, ch.end_line)
                if key in seen:
                    continue
                seen.add(key)
                verified.append(
                    {
                        "file_path": ch.file_path,
                        "start_line": ch.start_line,
                        "end_line": ch.end_line,
                        "symbol_name": ch.symbol_name,
                        "reason": f"{ch.symbol_type}: {ch.signature}"[:200],
                        "snippet": "\n".join(ch.content.splitlines()[:14]),
                    }
                )
        return verified[:8]

    def _deterministic_grounded_answer(
        self,
        question: str,
        q_class: str,
        code_chunks: List[CodeChunk],
        endpoints: List[CodeEndpoint],
        db_models: List[CodeDatabaseModel],
        matched_commits: List[Commit],
        matched_flows: List[Dict[str, Any]],
        frameworks: List[str],
    ) -> Dict[str, Any]:
        if not code_chunks and not matched_commits and not endpoints and not db_models:
            return {
                "answer": (
                    "The indexed repository does not contain sufficient matching source files or Git history "
                    "to answer this question. Verify that repository analysis has completed."
                ),
                "confidence": "low",
                "evidence_quality": "insufficient",
                "code_references": [],
                "citations": [],
                "execution_flow": [],
                "related_symbols": [],
                "follow_up_questions": [],
                "missing_evidence": ["No matching code chunks, endpoints, models, or commits found."],
            }

        lines: List[str] = []
        if frameworks:
            lines.append(f"Detected stack: {', '.join(frameworks)}.\n")

        if q_class in {"git_history", "comparative"} and matched_commits:
            lines.append("Grounded Git history findings (deterministic mode — configure an LLM key for deeper narrative synthesis):")
            for c in matched_commits[:5]:
                files_preview = ", ".join(cf.file_path for cf in c.changed_files[:4]) or "no file changes"
                lines.append(f"- Commit `{c.short_hash}` ({c.committed_at.date()} by {c.author_name}): **{c.subject}** — `{files_preview}`")
        else:
            lines.append(f"Based on the repository's indexed source code (`{q_class}`):")
            for ch in code_chunks[:5]:
                lines.append(
                    f"- `{ch.file_path}` (L{ch.start_line}-L{ch.end_line}) `{ch.symbol_name}` ({ch.symbol_type}): `{ch.signature}`"
                )
            if endpoints and q_class in {"backend_execution_flow", "authentication", "general_architecture"}:
                lines.append("\nRelevant API Endpoints:")
                for ep in endpoints[:5]:
                    lines.append(f"- `{ep.method} {ep.path}` -> `{ep.handler_name}` in `{ep.file_path}:{ep.start_line}`")
            if db_models and q_class in {"database", "general_architecture", "authentication"}:
                lines.append("\nDatabase Models:")
                for dm in db_models[:5]:
                    lines.append(f"- `{dm.model_name}` (table `{dm.table_name}`, {dm.orm_framework}) in `{dm.file_path}:{dm.start_line}`")

        flow_steps: List[str] = []
        if matched_flows:
            top_flow = matched_flows[0]
            flow_steps = [
                f"{st['stage']}: {st['symbol']} ({st['file_path']}:L{st.get('line', 1)})"
                for st in top_flow.get("steps", [])
            ]

        return {
            "answer": "\n".join(lines),
            "confidence": "high" if code_chunks else "medium",
            "evidence_quality": "documented",
            "code_references": [
                {
                    "file_path": ch.file_path,
                    "start_line": ch.start_line,
                    "end_line": ch.end_line,
                    "symbol_name": ch.symbol_name,
                    "reason": f"{ch.symbol_type}: {ch.signature}",
                }
                for ch in code_chunks[:5]
            ],
            "citations": [
                {
                    "commit_hash": c.short_hash,
                    "file_path": c.changed_files[0].file_path if c.changed_files else None,
                    "date": c.committed_at.date().isoformat(),
                    "relevance": c.subject[:180],
                }
                for c in matched_commits[:3]
            ],
            "execution_flow": flow_steps,
            "related_symbols": [ch.symbol_name for ch in code_chunks[:6]],
            "follow_up_questions": [
                "Which files implement error handling for this flow?",
                "How did this module evolve across commits?",
            ],
            "missing_evidence": [],
        }

    async def ask(
        self,
        db: Session,
        repository: Repository,
        user_id: str,
        question: str,
        session_id: Optional[str] = None,
    ) -> tuple[ChatSession, ChatMessage, ChatMessage]:
        clean_question = sanitize_untrusted_text(question.strip(), max_len=2000)

        session: Optional[ChatSession] = None
        if session_id:
            session = db.get(ChatSession, session_id)
            if not session or session.repository_id != repository.id or session.user_id != user_id:
                session = None

        if session is None:
            session = ChatSession(
                repository_id=repository.id,
                user_id=user_id,
                title=clean_question[:80],
            )
            db.add(session)
            db.flush()

        user_msg = ChatMessage(
            session_id=session.id,
            role="user",
            content=clean_question,
        )
        db.add(user_msg)
        db.flush()

        prior_msgs = db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id, ChatMessage.id != user_msg.id)
            .order_by(desc(ChatMessage.created_at))
            .limit(6)
        ).all()
        prior_msgs.reverse()
        history_text = "\n".join(f"{m.role.upper()}: {m.content[:400]}" for m in prior_msgs) or "None"

        q_class = classify_question(clean_question)
        terms = _expand_terms(clean_question)

        # 1. Semantic retrieval over source code chunks & Git history
        code_sem_hits = await self.embedder.semantic_search(
            db, repository.id, clean_question, top_k=6, source_types=["code_chunk"]
        )
        hist_sem_hits = await self.embedder.semantic_search(
            db, repository.id, clean_question, top_k=4, source_types=["commit", "milestone", "adr"]
        )

        # 2. Symbol / Keyword / Role-aware CodeChunk retrieval
        kw_chunks = self._retrieve_code_chunks(db, repository.id, terms, q_class, limit=8)

        # Combine semantic CodeChunks + keyword CodeChunks
        sem_chunk_ids = [emb.code_chunk_id for emb, _ in code_sem_hits if emb.code_chunk_id]
        sem_chunks = (
            list(db.scalars(select(CodeChunk).where(CodeChunk.id.in_(sem_chunk_ids))).all())
            if sem_chunk_ids
            else []
        )
        combined_chunks: List[CodeChunk] = []
        seen_chunk_ids: Set[str] = set()
        for ch in kw_chunks + sem_chunks:
            if ch.id not in seen_chunk_ids:
                seen_chunk_ids.add(ch.id)
                combined_chunks.append(ch)

        # 3. Graph traversal from matched code chunks
        graph_rels, neighbor_chunks = self._traverse_graph_neighbors(
            db, repository.id, combined_chunks[:6], terms, limit=6
        )
        for nch in neighbor_chunks:
            if nch.id not in seen_chunk_ids:
                seen_chunk_ids.add(nch.id)
                combined_chunks.append(nch)

        # 4. Structured endpoints, DB models, and traced execution flows
        all_endpoints = list(db.scalars(select(CodeEndpoint).where(CodeEndpoint.repository_id == repository.id)).all())
        all_models = list(db.scalars(select(CodeDatabaseModel).where(CodeDatabaseModel.repository_id == repository.id)).all())
        matching_flows = [
            fl for fl in (repository.execution_flows_json or [])
            if any(t in str(fl).lower() for t in terms[:8])
        ] or (repository.execution_flows_json or [])[:4]

        # 5. Git history & cross-commit relationships
        kw_commits = self._keyword_supplement_commits(db, repository.id, terms, limit=6)
        commit_rels = list(
            db.scalars(
                select(CommitRelationship)
                .where(CommitRelationship.repository_id == repository.id)
                .limit(15)
            ).all()
        )
        milestones = list(
            db.scalars(
                select(ArchitectureMilestone)
                .where(ArchitectureMilestone.repository_id == repository.id)
                .order_by(ArchitectureMilestone.sequence_order)
            ).all()
        )
        adrs = list(
            db.scalars(
                select(ArchitectureDecisionRecord)
                .where(ArchitectureDecisionRecord.repository_id == repository.id)
                .order_by(ArchitectureDecisionRecord.adr_number)
            ).all()
        )
        stages = list(
            db.scalars(
                select(EvolutionStage)
                .where(EvolutionStage.repository_id == repository.id)
                .order_by(EvolutionStage.stage_number)
            ).all()
        )

        # Build compact, token-efficient context
        context_blocks: List[str] = [
            f"Repository: {repository.name} | Primary Language: {repository.primary_language} | Frameworks: {repository.detected_frameworks_json}",
            f"Stats: {repository.total_source_files} source files, {repository.total_code_chunks} code chunks, {repository.total_endpoints} API endpoints, {repository.total_db_models} DB models, {repository.total_commits} commits.",
        ]

        if all_endpoints:
            ep_lines = [
                f"- {ep.method} {ep.path} -> {ep.handler_name} ({ep.file_path}:L{ep.start_line}) | Auth: {ep.auth_required} | Services: {ep.service_calls_json[:5]} | Models: {ep.model_accesses_json}"
                for ep in all_endpoints[:20]
            ]
            context_blocks.append("[Detected API Endpoints]\n" + "\n".join(ep_lines))

        if all_models:
            dm_lines = [
                f"- {dm.model_name} (table={dm.table_name}, orm={dm.orm_framework}) in {dm.file_path}:L{dm.start_line} | Fields: {[f.get('name') for f in (dm.fields_json or [])[:12]]} | Rels: {dm.relationships_json}"
                for dm in all_models[:15]
            ]
            context_blocks.append("[Detected Database Models]\n" + "\n".join(dm_lines))

        if matching_flows:
            flow_lines = []
            for fl in matching_flows[:5]:
                steps_str = " -> ".join(f"{s['stage']}:{s['symbol']}({s['file_path']}:L{s.get('line', 1)})" for s in fl.get("steps", []))
                flow_lines.append(f"- {fl['name']}: {steps_str}")
            context_blocks.append("[Traced Execution Flows]\n" + "\n".join(flow_lines))

        if graph_rels:
            rel_lines = [
                f"- [{r.verification_status}] {r.source_name} ({r.source_file}) --{r.relationship_type}--> {r.target_name} ({r.target_file})"
                for r in graph_rels[:18]
            ]
            context_blocks.append("[Code Relationship Graph]\n" + "\n".join(rel_lines))

        # Source code chunks
        for ch in combined_chunks[:10]:
            context_blocks.append(
                f"[Source Chunk: {ch.file_path} L{ch.start_line}-L{ch.end_line} | {ch.symbol_type} {ch.symbol_name}]\n"
                f"Signature: {ch.signature}\n"
                f"Imports: {', '.join((ch.imports_json or [])[:10])}\n"
                f"{ch.content[:2200]}"
            )

        # Git history & evolution context
        if q_class in {"git_history", "comparative", "general_architecture"} or hist_sem_hits or kw_commits:
            for c in kw_commits[:5]:
                files_preview = ", ".join(cf.file_path for cf in c.changed_files[:8])
                diff_snippet = "\n".join(cf.diff_excerpt[:450] for cf in c.changed_files[:2] if cf.diff_excerpt)
                context_blocks.append(
                    f"[Git Commit {c.commit_hash} ({c.short_hash}) | {c.committed_at.date()} | {c.author_name}]\n"
                    f"Message: {c.message}\n"
                    f"Files: {files_preview}\n"
                    + (f"Diff excerpt:\n{diff_snippet}" if diff_snippet else "")
                )

        if commit_rels and q_class in {"git_history", "comparative"}:
            cr_lines = [
                f"- {cr.source_commit_hash} --{cr.relationship_type}--> {cr.target_commit_hash}: {cr.evidence}"
                for cr in commit_rels[:10]
            ]
            context_blocks.append("[Cross-Commit Relationships]\n" + "\n".join(cr_lines))

        if milestones:
            context_blocks.append(
                "[Architecture Milestones]\n"
                + "\n".join(f"- {m.milestone_date.date()} [{m.commit_hash[:7]}] {m.title}: {m.description}" for m in milestones[:8])
            )

        if stages and q_class in {"git_history", "general_architecture"}:
            context_blocks.append(
                "[Evolution Story Stages]\n"
                + "\n".join(f"- {s.title}: {s.summary} (commits: {s.supporting_commits_json})" for s in stages[:8])
            )

        if adrs and q_class in {"git_history", "general_architecture"}:
            context_blocks.append(
                "[ADRs]\n"
                + "\n".join(f"- {a.adr_code}: {a.title} | Decision: {a.decision}" for a in adrs[:6])
            )

        retrieved_context = "\n\n".join(context_blocks)

        parsed: Optional[Dict[str, Any]] = None
        if self.llm.is_configured:
            try:
                prompt = RAG_QA_PROMPT.format(
                    question=clean_question,
                    question_type=q_class,
                    chat_history=history_text,
                    retrieved_context=retrieved_context[:20000],
                )
                parsed = await self.llm.generate_json(prompt)
            except (LLMNotConfiguredError, LLMCallError) as exc:
                logger.warning("RAG LLM generation failed; using grounded retrieval fallback: %s", exc)

        if parsed is None:
            parsed = self._deterministic_grounded_answer(
                clean_question,
                q_class,
                combined_chunks,
                all_endpoints,
                all_models,
                kw_commits,
                matching_flows,
                repository.detected_frameworks_json or [],
            )

        verified_citations = self._verify_citations(
            db, repository.id, parsed.get("citations") or [], kw_commits if q_class in {"git_history", "comparative"} else []
        )
        verified_code_refs = self._verify_code_references(
            db, repository.id, parsed.get("code_references") or [], combined_chunks
        )
        retrieved_files = sorted({ch.file_path for ch in combined_chunks[:12]})

        conf = str(parsed.get("confidence") or "medium").lower()
        if conf not in {"high", "medium", "low"}:
            conf = "medium"
        ev_qual = str(parsed.get("evidence_quality") or "documented").lower()
        if ev_qual not in {"documented", "inferred", "insufficient"}:
            ev_qual = "documented"

        assistant_msg = ChatMessage(
            session_id=session.id,
            role="assistant",
            content=str(parsed.get("answer") or "Unable to produce an answer from the indexed codebase."),
            confidence=conf,
            evidence_quality=ev_qual,
            question_type=q_class,
            citations_json=verified_citations,
            code_references_json=verified_code_refs,
            execution_flow_json=list(parsed.get("execution_flow") or []),
            retrieved_files_json=retrieved_files,
            follow_up_questions_json=list(parsed.get("follow_up_questions") or [])[:4],
            related_symbols_json=list(parsed.get("related_symbols") or [])[:10],
            missing_evidence_json=list(parsed.get("missing_evidence") or []),
        )
        db.add(assistant_msg)
        db.commit()
        db.refresh(session)
        db.refresh(user_msg)
        db.refresh(assistant_msg)
        return session, user_msg, assistant_msg

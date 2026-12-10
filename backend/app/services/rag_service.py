"""Grounded RAG pipeline and conversational RepoTime AI chatbot service."""

import logging
import re
from typing import Any, Dict, List, Optional, Set

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models.architecture import ArchitectureDecisionRecord, ArchitectureMilestone
from app.models.chat import ChatMessage, ChatSession
from app.models.commit import ChangedFile, Commit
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
}


def classify_question(question: str) -> str:
    q = question.lower()
    if any(w in q for w in ("why", "reason", "motiv")):
        return "why_decision"
    if any(w in q for w in ("when", "first", "date", "introduced")):
        return "when_introduced"
    if any(w in q for w in ("who", "author", "contributor")):
        return "who_changed"
    if any(w in q for w in ("revert", "break", "impact", "depend")):
        return "impact_analysis"
    if any(w in q for w in ("architect", "milestone", "snapshot", "evolv", "migration")):
        return "architecture_evolution"
    if any(w in q for w in ("refactor", "churn", "module", "most")):
        return "module_analytics"
    return "general"


class RAGService:
    """Retrieves grounded repository evidence and generates cited answers."""

    def __init__(self, llm_service: LLMService) -> None:
        self.llm = llm_service
        self.embedder = EmbeddingService(llm_service)

    def _keyword_supplement(
        self,
        db: Session,
        repository_id: str,
        question: str,
        limit: int = 8,
    ) -> List[Commit]:
        terms = [
            t for t in _QUERY_WORDS_RE.findall(question.lower())
            if t not in _STOP_WORDS
        ]
        all_commits = db.scalars(
            select(Commit)
            .where(Commit.repository_id == repository_id)
            .order_by(Commit.sequence_index)
        ).all()

        if not terms:
            return all_commits[-limit:]

        scored: List[tuple[int, Commit]] = []
        for c in all_commits:
            haystack = " ".join(
                [
                    c.commit_hash.lower(),
                    c.short_hash.lower(),
                    c.message.lower(),
                    c.author_name.lower(),
                    " ".join(c.structural_signals_json or []).lower(),
                    " ".join(cf.file_path.lower() for cf in c.changed_files),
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
        """Verify every cited commit hash and file path against real repository records."""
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
            for c in fallback_commits[:4]:
                verified.append(
                    {
                        "commit_hash": c.short_hash,
                        "file_path": c.changed_files[0].file_path if c.changed_files else None,
                        "date": c.committed_at.date().isoformat(),
                        "relevance": c.subject[:200],
                    }
                )
        return verified

    def _deterministic_grounded_answer(
        self,
        question: str,
        q_class: str,
        matched_commits: List[Commit],
        milestones: List[ArchitectureMilestone],
        adrs: List[ArchitectureDecisionRecord],
    ) -> Dict[str, Any]:
        """Strictly factual answer assembled from retrieved Git history when LLM key is absent."""
        if not matched_commits and not milestones:
            return {
                "answer": (
                    "No matching commits or architectural milestones were found in this repository's indexed history "
                    "for your question. Please verify that repository analysis has completed."
                ),
                "confidence": "low",
                "evidence_quality": "insufficient",
                "citations": [],
                "missing_evidence": ["No matching commits or milestones retrieved for the query terms."],
            }

        lines = [
            f"Based on the indexed Git history (category: `{q_class}`, deterministic retrieval mode — configure an LLM API key for deeper synthesis):"
        ]
        citations = []
        for c in matched_commits[:5]:
            files_preview = ", ".join(cf.file_path for cf in c.changed_files[:4]) or "no file changes"
            lines.append(
                f"- Commit `{c.short_hash}` ({c.committed_at.date()} by {c.author_name}): **{c.subject}** — modified `{files_preview}`."
            )
            citations.append(
                {
                    "commit_hash": c.short_hash,
                    "file_path": c.changed_files[0].file_path if c.changed_files else None,
                    "date": c.committed_at.date().isoformat(),
                    "relevance": c.subject[:180],
                }
            )

        if milestones and q_class in {"architecture_evolution", "why_decision", "when_introduced"}:
            lines.append("\nRelevant architectural milestones:")
            for m in milestones[:3]:
                lines.append(f"- `{m.commit_hash[:7]}` ({m.milestone_date.date()}): **{m.title}** — {m.description}")

        missing = [
            "Developer motivation beyond commit messages and PR metadata is not confirmed unless explicitly written in the commit/PR."
        ]
        return {
            "answer": "\n".join(lines),
            "confidence": "medium" if matched_commits else "low",
            "evidence_quality": "documented",
            "citations": citations,
            "missing_evidence": missing,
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

        # Store user message
        user_msg = ChatMessage(
            session_id=session.id,
            role="user",
            content=clean_question,
        )
        db.add(user_msg)
        db.flush()

        # Recent conversation history
        prior_msgs = db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id, ChatMessage.id != user_msg.id)
            .order_by(desc(ChatMessage.created_at))
            .limit(6)
        ).all()
        prior_msgs.reverse()
        history_text = "\n".join(f"{m.role.upper()}: {m.content[:500]}" for m in prior_msgs) or "None"

        q_class = classify_question(clean_question)

        # 1. Semantic retrieval
        semantic_hits = await self.embedder.semantic_search(db, repository.id, clean_question, top_k=8)
        # 2. Keyword/metadata retrieval
        kw_commits = self._keyword_supplement(db, repository.id, clean_question, limit=6)
        milestones = db.scalars(
            select(ArchitectureMilestone)
            .where(ArchitectureMilestone.repository_id == repository.id)
            .order_by(ArchitectureMilestone.sequence_order)
        ).all()
        adrs = db.scalars(
            select(ArchitectureDecisionRecord)
            .where(ArchitectureDecisionRecord.repository_id == repository.id)
            .order_by(ArchitectureDecisionRecord.adr_number)
        ).all()

        # Combine and deduplicate evidence for prompt
        context_blocks: List[str] = [
            f"Repository: {repository.name} | Total commits: {repository.total_commits} | Contributors: {repository.total_contributors}",
            f"Question Classification: {q_class}",
            f"Architecture Narrative: {repository.architecture_narrative}",
        ]

        seen_texts: Set[str] = set()
        for emb, score in semantic_hits:
            if emb.content_text not in seen_texts:
                seen_texts.add(emb.content_text)
                context_blocks.append(f"[Semantic Hit sim={score:.3f} type={emb.source_type}]\n{emb.content_text}")

        for c in kw_commits:
            files_preview = ", ".join(cf.file_path for cf in c.changed_files[:10])
            block = (
                f"[Commit {c.commit_hash} ({c.short_hash}) | {c.committed_at.date()} | {c.author_name}]\n"
                f"Message: {c.message}\n"
                f"Category: {c.category} | Signals: {c.structural_signals_json}\n"
                f"Deps: {c.dependency_changes_json}\n"
                f"Files: {files_preview}"
            )
            if block not in seen_texts:
                seen_texts.add(block)
                context_blocks.append(block)

        if milestones:
            ms_lines = [
                f"- {m.milestone_date.date()} [{m.commit_hash[:7]}] {m.title}: {m.description}"
                for m in milestones[:10]
            ]
            context_blocks.append("[Architecture Milestones]\n" + "\n".join(ms_lines))

        if adrs:
            adr_lines = [
                f"- {a.adr_code} ({a.status}): {a.title} | Commits: {a.supporting_commits_json} | Decision: {a.decision}"
                for a in adrs[:10]
            ]
            context_blocks.append("[ADRs]\n" + "\n".join(adr_lines))

        retrieved_context = "\n\n".join(context_blocks)

        parsed: Optional[Dict[str, Any]] = None
        if self.llm.is_configured:
            try:
                prompt = RAG_QA_PROMPT.format(
                    question=clean_question,
                    chat_history=history_text,
                    retrieved_context=retrieved_context[:18000],
                )
                parsed = await self.llm.generate_json(prompt)
            except (LLMNotConfiguredError, LLMCallError) as exc:
                logger.warning("RAG LLM generation failed; using grounded retrieval fallback: %s", exc)

        if parsed is None:
            parsed = self._deterministic_grounded_answer(clean_question, q_class, kw_commits, milestones, adrs)

        verified_citations = self._verify_citations(
            db, repository.id, parsed.get("citations") or [], kw_commits
        )
        conf = str(parsed.get("confidence") or "medium").lower()
        if conf not in {"high", "medium", "low"}:
            conf = "medium"
        ev_qual = str(parsed.get("evidence_quality") or "inferred").lower()
        if ev_qual not in {"documented", "inferred", "insufficient"}:
            ev_qual = "inferred"

        assistant_msg = ChatMessage(
            session_id=session.id,
            role="assistant",
            content=str(parsed.get("answer") or "Unable to produce an answer from available history."),
            confidence=conf,
            evidence_quality=ev_qual,
            citations_json=verified_citations,
            missing_evidence_json=list(parsed.get("missing_evidence") or []),
        )
        db.add(assistant_msg)
        db.commit()
        db.refresh(session)
        db.refresh(user_msg)
        db.refresh(assistant_msg)
        return session, user_msg, assistant_msg

"""Semantic embedding generation, caching, and pgvector/cosine similarity search."""

import hashlib
import logging
import math
import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.architecture import ArchitectureDecisionRecord, ArchitectureMilestone
from app.models.commit import Commit
from app.models.embedding import CodeEmbedding
from app.services.llm_service import LLMCallError, LLMNotConfiguredError, LLMService

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def deterministic_local_embedding(text: str, dim: int = 768) -> List[float]:
    """
    Deterministic L2-normalized feature-hashing vector over unigrams and bigrams.
    Used when an external embedding API key is not configured or unavailable.
    """
    vec = np.zeros(dim, dtype=np.float32)
    tokens = _TOKEN_RE.findall((text or "").lower())
    if not tokens:
        vec[0] = 1.0
        return vec.tolist()

    features = list(tokens) + [f"{tokens[i]}_{tokens[i+1]}" for i in range(len(tokens) - 1)]
    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest, "little")
        idx = h % dim
        sign = 1.0 if ((h >> 63) & 1) == 0 else -1.0
        vec[idx] += sign

    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec = vec / norm
    return vec.tolist()


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0.0:
        return 0.0
    return float(np.dot(va, vb) / denom)


class EmbeddingService:
    """Indexes repository commits, milestones, and ADRs into CodeEmbedding (pgvector)."""

    def __init__(self, llm_service: LLMService) -> None:
        self.llm = llm_service
        self.settings = get_settings()
        self.dim = self.settings.embedding_dim

    async def embed_batch(self, texts: List[str]) -> Tuple[List[List[float]], str]:
        if self.llm.is_configured and texts:
            try:
                vectors = await self.llm.embed_texts(texts)
                if len(vectors) == len(texts) and all(len(v) == self.dim for v in vectors):
                    return vectors, self.llm.embedding_model
            except (LLMNotConfiguredError, LLMCallError, Exception) as exc:
                logger.warning("External embedding API failed (%s); falling back to local vector projection.", type(exc).__name__)

        return [deterministic_local_embedding(t, self.dim) for t in texts], "local-hash-v1"

    async def index_repository(
        self,
        db: Session,
        repository_id: str,
        commits: List[Commit],
        milestones: List[ArchitectureMilestone],
        adrs: List[ArchitectureDecisionRecord],
    ) -> int:
        """Build and store embeddings with content-hash deduplication."""
        existing_hashes = set(
            db.scalars(
                select(CodeEmbedding.content_hash).where(CodeEmbedding.repository_id == repository_id)
            ).all()
        )

        candidates: List[Dict[str, Any]] = []

        for c in commits:
            files_str = ", ".join(cf.file_path for cf in c.changed_files[:15])
            analysis_summary = c.analysis.summary if c.analysis else c.subject
            motivation = c.analysis.possible_motivation if c.analysis else ""
            text = (
                f"Commit {c.commit_hash} ({c.short_hash}) on {c.committed_at.date()} by {c.author_name}\n"
                f"Category: {c.category} | Signals: {', '.join(c.structural_signals_json or [])}\n"
                f"Message: {c.message}\n"
                f"Summary: {analysis_summary}\n"
                f"Motivation: {motivation}\n"
                f"Dependencies: {c.dependency_changes_json}\n"
                f"Files: {files_str}"
            )
            chash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if chash not in existing_hashes:
                existing_hashes.add(chash)
                candidates.append(
                    {
                        "commit_id": c.id,
                        "source_type": "commit",
                        "source_ref_id": c.commit_hash,
                        "content_hash": chash,
                        "content_text": text,
                        "metadata_json": {
                            "commit_hash": c.commit_hash,
                            "short_hash": c.short_hash,
                            "date": c.committed_at.date().isoformat(),
                            "author": c.author_name,
                            "category": c.category,
                            "files": [cf.file_path for cf in c.changed_files[:15]],
                        },
                    }
                )

        for m in milestones:
            text = (
                f"Architecture Milestone: {m.title} ({m.milestone_type}) on {m.milestone_date.date()} "
                f"[Commit {m.commit_hash[:7]}]\n"
                f"Previous: {m.previous_architecture}\n"
                f"New: {m.new_architecture}\n"
                f"Description: {m.description}\n"
                f"Evidence: {'; '.join(m.evidence_json or [])}"
            )
            chash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if chash not in existing_hashes:
                existing_hashes.add(chash)
                candidates.append(
                    {
                        "commit_id": m.commit_id,
                        "source_type": "milestone",
                        "source_ref_id": m.id,
                        "content_hash": chash,
                        "content_text": text,
                        "metadata_json": {
                            "commit_hash": m.commit_hash,
                            "short_hash": m.commit_hash[:7],
                            "date": m.milestone_date.date().isoformat(),
                            "title": m.title,
                            "milestone_type": m.milestone_type,
                        },
                    }
                )

        for adr in adrs:
            text = (
                f"{adr.adr_code}: {adr.title} (Status: {adr.status}, Date: {adr.decision_date.date()})\n"
                f"Context: {adr.context}\n"
                f"Decision: {adr.decision}\n"
                f"Supporting Commits: {', '.join(adr.supporting_commits_json or [])}"
            )
            chash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if chash not in existing_hashes:
                existing_hashes.add(chash)
                candidates.append(
                    {
                        "commit_id": None,
                        "source_type": "adr",
                        "source_ref_id": adr.adr_code,
                        "content_hash": chash,
                        "content_text": text,
                        "metadata_json": {
                            "adr_code": adr.adr_code,
                            "date": adr.decision_date.date().isoformat(),
                            "supporting_commits": adr.supporting_commits_json or [],
                        },
                    }
                )

        created_count = 0
        batch_size = 25
        for i in range(0, len(candidates), batch_size):
            batch = candidates[i : i + batch_size]
            vectors, model_used = await self.embed_batch([b["content_text"] for b in batch])
            for item, vec in zip(batch, vectors):
                db.add(
                    CodeEmbedding(
                        repository_id=repository_id,
                        commit_id=item["commit_id"],
                        source_type=item["source_type"],
                        source_ref_id=item["source_ref_id"],
                        content_hash=item["content_hash"],
                        content_text=item["content_text"],
                        metadata_json=item["metadata_json"],
                        embedding_model=model_used,
                        embedding=vec,
                    )
                )
                created_count += 1
            db.commit()

        return created_count

    async def semantic_search(
        self,
        db: Session,
        repository_id: str,
        query: str,
        top_k: int = 8,
    ) -> List[Tuple[CodeEmbedding, float]]:
        """
        Retrieve top-k CodeEmbedding records using native pgvector cosine distance on PostgreSQL
        and exact cosine similarity fallback on SQLite.
        """
        vectors, _ = await self.embed_batch([query])
        query_vec = vectors[0]

        dialect = db.bind.dialect.name if db.bind else "sqlite"
        if dialect == "postgresql":
            dist_expr = CodeEmbedding.embedding.cosine_distance(query_vec)
            rows = db.execute(
                select(CodeEmbedding, (1.0 - dist_expr).label("similarity"))
                .where(CodeEmbedding.repository_id == repository_id)
                .order_by(dist_expr)
                .limit(top_k)
            ).all()
            return [(row[0], float(row[1] or 0.0)) for row in rows]

        # SQLite / generic fallback
        all_rows = db.scalars(
            select(CodeEmbedding).where(CodeEmbedding.repository_id == repository_id)
        ).all()
        scored = [(row, _cosine_similarity(query_vec, row.embedding)) for row in all_rows]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:top_k]

"""Commit analysis service combining LLM reasoning with deterministic Git evidence extraction."""

import logging
import re
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.commit import ChangedFile, Commit, CommitAnalysis
from app.services.llm_service import LLMCallError, LLMNotConfiguredError, LLMService
from app.utils.prompts import COMMIT_ANALYSIS_PROMPT
from app.utils.security import sanitize_untrusted_text

logger = logging.getLogger(__name__)

_REASON_HINT_RE = re.compile(r"\b(because|in order to|so that|to improve|to fix|to prevent|to support|due to)\b", re.IGNORECASE)


def _build_commit_context(commit: Commit, files: List[ChangedFile]) -> str:
    file_lines = []
    for f in files[:25]:
        excerpt = f.diff_excerpt[:900] if f.diff_excerpt else ""
        file_lines.append(
            f"- [{f.change_type}] {f.file_path} (module={f.module_name}, +{f.insertions}/-{f.deletions}, "
            f"dep={f.is_dependency_file}, cfg={f.is_config_file})\n"
            + (f"  diff_excerpt:\n{excerpt}" if excerpt else "")
        )
    if len(files) > 25:
        file_lines.append(f"... and {len(files) - 25} more files")

    pr_text = ""
    if commit.pr_metadata_json:
        pr = commit.pr_metadata_json
        pr_text = f"\nPull Request #{pr.get('number')}: {pr.get('title')}\nPR Body: {sanitize_untrusted_text(pr.get('body', ''), 800)}"

    return (
        f"Commit Hash: {commit.commit_hash}\n"
        f"Short Hash: {commit.short_hash}\n"
        f"Date: {commit.committed_at.isoformat()}\n"
        f"Author: {commit.author_name}\n"
        f"Is Merge: {commit.is_merge}\n"
        f"Detected Category: {commit.category}\n"
        f"Structural Signals: {', '.join(commit.structural_signals_json or []) or 'none'}\n"
        f"Dependency Changes: {commit.dependency_changes_json}\n"
        f"Commit Message:\n{commit.message}\n"
        f"{pr_text}\n"
        f"Changed Files:\n" + "\n".join(file_lines)
    )


def _find_related_commits(target: Commit, all_commits: List[Commit], target_modules: set[str]) -> tuple[List[str], List[str]]:
    prev_related: List[str] = []
    next_related: List[str] = []
    for c in all_commits:
        if c.id == target.id:
            continue
        c_modules = {cf.module_name for cf in c.changed_files}
        overlap = bool(target_modules.intersection(c_modules))
        sig_overlap = bool(set(target.structural_signals_json or []).intersection(set(c.structural_signals_json or [])))
        if overlap or sig_overlap:
            if c.sequence_index < target.sequence_index:
                prev_related.append(c.short_hash)
            else:
                next_related.append(c.short_hash)
    return prev_related[-3:], next_related[:3]


def _deterministic_evidence_analysis(commit: Commit, files: List[ChangedFile]) -> Dict[str, Any]:
    """Produce strictly factual, non-fabricated structural analysis when LLM is unavailable or skipped."""
    modules = sorted({f.module_name for f in files}) or ["root"]
    signals = commit.structural_signals_json or []
    deps = commit.dependency_changes_json or []

    tech_changes = []
    for f in files[:8]:
        tech_changes.append(f"{f.change_type.capitalize()} `{f.file_path}` (+{f.insertions}/-{f.deletions})")
    if deps:
        dep_summary = ", ".join(f"{d.get('action')} {d.get('name')}" for d in deps[:6])
        tech_changes.append(f"Dependency updates: {dep_summary}")

    implications = []
    signal_map = {
        "grpc_communication": "Introduces or modifies gRPC/Protobuf service contracts.",
        "docker_containerization": "Updates containerization or multi-service Docker orchestration.",
        "kubernetes_orchestration": "Modifies Kubernetes deployment manifests.",
        "caching_layer": "Touches caching configuration or Redis client integration.",
        "message_queue": "Touches asynchronous messaging or background worker infrastructure.",
        "authentication_system": "Modifies authentication, token validation, or security boundaries.",
        "database_layer": "Modifies database models, connections, or migrations.",
        "api_gateway": "Touches API gateway or reverse proxy routing.",
        "service_decomposition": "Changes service module boundaries.",
        "rest_api_layer": "Modifies HTTP/REST endpoint definitions.",
    }
    for s in signals:
        if s in signal_map:
            implications.append(signal_map[s])

    has_explicit_reason = bool(_REASON_HINT_RE.search(commit.message)) or bool(
        commit.pr_metadata_json and commit.pr_metadata_json.get("body")
    )
    if has_explicit_reason:
        motivation_type = "documented"
        motivation = f"Documented in commit text: {commit.subject}"
    else:
        motivation_type = "unknown"
        motivation = (
            "Motivation is not explicitly documented in the commit message or PR metadata "
            "(deterministic structural evidence mode; configure an LLM API key for deeper AI inference)."
        )

    evidence = [f"Commit {commit.short_hash}: {commit.subject}"] + [
        f"File ({f.change_type}): {f.file_path}" for f in files[:8]
    ]

    return {
        "summary": f"{commit.subject} (touches {len(files)} file(s) across {', '.join(modules[:4])}).",
        "purpose": f"Structural {commit.category} update in {', '.join(modules[:3])}.",
        "category": commit.category,
        "modules_affected": modules,
        "technical_changes": tech_changes or ["Metadata-only or empty commit."],
        "architectural_implications": implications,
        "dependencies_changed": deps,
        "motivation_type": motivation_type,
        "possible_motivation": motivation,
        "evidence": evidence,
        "confidence": "high" if has_explicit_reason else "medium",
        "is_architecturally_significant": commit.is_architecturally_significant,
        "analysis_source": "evidence_only",
    }


class CommitAnalyzer:
    """Analyzes extracted commits using LLM with caching and evidence-only fallback."""

    def __init__(self, llm_service: LLMService) -> None:
        self.llm = llm_service

    async def analyze_repository_commits(
        self,
        db: Session,
        commits: List[Commit],
        force: bool = False,
        progress_cb=None,
    ) -> str:
        """Analyze commits in batches; returns 'llm' if LLM was used, else 'evidence_only'."""
        used_llm = False
        total = len(commits)

        # Select commits worth sending to LLM (architecturally significant, dep shifts, or notable size; cap LLM calls for huge repos)
        llm_candidates = [
            c for c in commits
            if c.is_architecturally_significant
            or bool(c.dependency_changes_json)
            or bool(c.structural_signals_json)
            or c.files_changed_count >= 3
            or total <= 40
        ]
        llm_candidate_ids = {c.id for c in llm_candidates[:60]}

        for idx, commit in enumerate(commits):
            existing = db.scalar(select(CommitAnalysis).where(CommitAnalysis.commit_id == commit.id))
            if existing and not force:
                if existing.analysis_source == "llm":
                    used_llm = True
                if progress_cb:
                    progress_cb(idx + 1, total)
                continue

            files = list(commit.changed_files)
            modules = {f.module_name for f in files}
            prev_rel, next_rel = _find_related_commits(commit, commits, modules)

            parsed: Optional[Dict[str, Any]] = None
            source = "evidence_only"

            if self.llm.is_configured and commit.id in llm_candidate_ids:
                try:
                    ctx = _build_commit_context(commit, files)
                    prompt = COMMIT_ANALYSIS_PROMPT.format(commit_context=ctx)
                    parsed = await self.llm.generate_json(prompt)
                    source = "llm"
                    used_llm = True
                except (LLMNotConfiguredError, LLMCallError) as exc:
                    logger.warning("Falling back to evidence-only analysis for commit %s: %s", commit.short_hash, exc)
                    parsed = None

            if parsed is None:
                parsed = _deterministic_evidence_analysis(commit, files)
                source = parsed.get("analysis_source", "evidence_only")

            valid_categories = {"feature", "bugfix", "refactor", "architecture", "dependency", "infra", "docs", "test", "chore"}
            cat = str(parsed.get("category", commit.category)).lower()
            if cat in valid_categories:
                commit.category = cat

            if isinstance(parsed.get("is_architecturally_significant"), bool):
                commit.is_architecturally_significant = (
                    commit.is_architecturally_significant or parsed["is_architecturally_significant"]
                )

            if existing:
                analysis = existing
            else:
                analysis = CommitAnalysis(commit_id=commit.id)
                db.add(analysis)

            analysis.summary = str(parsed.get("summary") or commit.subject)
            analysis.purpose = str(parsed.get("purpose") or "")
            analysis.modules_affected_json = list(parsed.get("modules_affected") or sorted(modules))
            analysis.technical_changes_json = list(parsed.get("technical_changes") or [])
            analysis.architectural_implications_json = list(parsed.get("architectural_implications") or [])
            analysis.dependencies_changed_json = list(parsed.get("dependencies_changed") or commit.dependency_changes_json or [])
            mot_type = str(parsed.get("motivation_type") or "unknown").lower()
            analysis.motivation_type = mot_type if mot_type in {"documented", "inferred", "unknown"} else "unknown"
            analysis.possible_motivation = str(parsed.get("possible_motivation") or "")
            analysis.evidence_json = list(parsed.get("evidence") or [f"Commit {commit.short_hash}"])
            conf = str(parsed.get("confidence") or "medium").lower()
            analysis.confidence = conf if conf in {"high", "medium", "low"} else "medium"
            analysis.related_previous_commits_json = prev_rel
            analysis.related_subsequent_commits_json = next_rel
            analysis.analysis_source = source

            if (idx + 1) % 10 == 0 or idx + 1 == total:
                db.commit()
            if progress_cb:
                progress_cb(idx + 1, total)

        db.commit()
        return "llm" if used_llm else "evidence_only"

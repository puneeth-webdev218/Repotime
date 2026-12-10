"""Cross-commit relationship detection and chronological Evolution Story stage generation."""

import logging
from typing import Any, Dict, List, Set

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models.architecture import ArchitectureMilestone
from app.models.commit import Commit
from app.models.codebase import CommitRelationship, EvolutionStage
from app.models.repository import Repository
from app.services.llm_service import LLMCallError, LLMNotConfiguredError, LLMService

logger = logging.getLogger(__name__)


EVOLUTION_STORY_PROMPT = """Generate a structured chronological "Evolution Story" for this repository based STRICTLY on the milestones, cross-commit relationships, and actual files below.

<UNTRUSTED_REPOSITORY_DATA>
{story_context}
</UNTRUSTED_REPOSITORY_DATA>

Return strictly valid JSON with key "stages" as an array of objects:
- "stage_number": integer starting at 1
- "title": string (e.g. "Stage 1 – Initial Development")
- "summary": concise factual description of what was built or transformed in this stage
- "technical_implications": string explaining technical effect on the codebase
- "motivation_type": "documented" | "inferred" | "unknown"
- "motivation": string clearly stating if reason is documented in commits or inferred
- "supporting_commits": array of exact short commit hashes from evidence
- "relevant_files": array of exact file paths from evidence
- "confidence": "high" | "medium" | "low"
"""


class CommitRelationshipService:
    """Connects related commits across repository history and creates EvolutionStage narrative."""

    def __init__(self, llm_service: LLMService) -> None:
        self.llm = llm_service

    def detect_commit_relationships(
        self,
        db: Session,
        repository: Repository,
        commits: List[Commit],
    ) -> int:
        """
        Establish cross-commit relationships using file overlap, dependency overlap,
        structural signals, and action keywords (never temporal proximity alone).
        """
        db.execute(delete(CommitRelationship).where(CommitRelationship.repository_id == repository.id))
        db.flush()

        file_history: Dict[str, List[tuple[Commit, str]]] = {}
        module_intro: Dict[str, Commit] = {}
        created = 0
        seen_pairs: Set[tuple[str, str, str]] = set()

        for c in commits:
            c_msg_l = c.message.lower()
            c_signals = set(c.structural_signals_json or [])
            c_deps = {d.get("name", "").lower() for d in (c.dependency_changes_json or []) if d.get("name")}

            for cf in c.changed_files:
                if cf.module_name not in module_intro and cf.change_type == "added":
                    module_intro[cf.module_name] = c

                prior_list = file_history.get(cf.file_path, [])
                if prior_list:
                    prev_commit, _prev_ctype = prior_list[-1]
                    if prev_commit.id != c.id:
                        if cf.change_type == "deleted":
                            rel_type = "removed_by"
                        elif any(k in c_msg_l for k in ("replace", "migrat", "switch")):
                            rel_type = "replaced_by"
                        elif any(k in c_msg_l for k in ("refactor", "extract", "split", "restructure")):
                            rel_type = "refactored_by"
                        elif cf.change_type == "added":
                            rel_type = "introduced_by"
                        elif any(k in c_msg_l for k in ("extend", "add", "support", "introduc")):
                            rel_type = "extended_by"
                        else:
                            rel_type = "modified_by"

                        key = (prev_commit.short_hash, c.short_hash, rel_type)
                        if key not in seen_pairs:
                            seen_pairs.add(key)
                            shared = [
                                cf2.file_path
                                for cf2 in c.changed_files
                                if any(p_cf.file_path == cf2.file_path for p_cf in prev_commit.changed_files)
                            ]
                            shared_sigs = sorted(c_signals.intersection(set(prev_commit.structural_signals_json or [])))
                            conf = "high" if len(shared) >= 2 or shared_sigs else "medium"
                            db.add(
                                CommitRelationship(
                                    repository_id=repository.id,
                                    source_commit_hash=prev_commit.short_hash,
                                    target_commit_hash=c.short_hash,
                                    relationship_type=rel_type,
                                    shared_files_json=shared[:10] or [cf.file_path],
                                    shared_signals_json=shared_sigs,
                                    confidence=conf,
                                    evidence=f"{prev_commit.short_hash} -> {c.short_hash} via shared file(s): {', '.join((shared or [cf.file_path])[:4])}",
                                )
                            )
                            created += 1
                            if created >= 250:
                                break
                file_history.setdefault(cf.file_path, []).append((c, cf.change_type))

            # Dependency or architectural cross-commit linkage (e.g. REST -> gRPC, proto -> client)
            if c_signals or c_deps:
                for prev in reversed(commits[: c.sequence_index]):
                    prev_sigs = set(prev.structural_signals_json or [])
                    prev_deps = {d.get("name", "").lower() for d in (prev.dependency_changes_json or []) if d.get("name")}
                    if prev.id == c.id:
                        continue
                    rel_type = None
                    reason = ""
                    if "rest_api_layer" in prev_sigs and "grpc_communication" in c_signals:
                        rel_type = "replaced_by"
                        reason = "gRPC communication builds upon or replaces earlier REST API layer"
                    elif "service_decomposition" in prev_sigs and "grpc_communication" in c_signals:
                        rel_type = "depends_on"
                        reason = "gRPC contracts connect extracted service boundary"
                    elif prev_deps.intersection(c_deps):
                        rel_type = "depends_on"
                        reason = f"Shared dependency evolution: {', '.join(sorted(prev_deps.intersection(c_deps)))}"

                    if rel_type:
                        key = (prev.short_hash, c.short_hash, rel_type)
                        if key not in seen_pairs:
                            seen_pairs.add(key)
                            db.add(
                                CommitRelationship(
                                    repository_id=repository.id,
                                    source_commit_hash=prev.short_hash,
                                    target_commit_hash=c.short_hash,
                                    relationship_type=rel_type,
                                    shared_files_json=[],
                                    shared_signals_json=sorted(prev_sigs.union(c_signals))[:6],
                                    confidence="high",
                                    evidence=reason,
                                )
                            )
                            created += 1
                            break

            if created >= 250:
                break

        db.commit()
        return created

    async def generate_evolution_story(
        self,
        db: Session,
        repository: Repository,
        commits: List[Commit],
        milestones: List[ArchitectureMilestone],
    ) -> int:
        db.execute(delete(EvolutionStage).where(EvolutionStage.repository_id == repository.id))
        db.flush()

        if not commits:
            db.commit()
            return 0

        if self.llm.is_configured and milestones:
            try:
                lines = []
                for m in milestones[:15]:
                    c = next((cm for cm in commits if cm.commit_hash == m.commit_hash), None)
                    files = [cf.file_path for cf in c.changed_files[:8]] if c else []
                    lines.append(
                        f"Milestone v{m.sequence_order} ({m.milestone_date.date()}) [{m.commit_hash[:7]}]: {m.title}\n"
                        f"  Description: {m.description}\n"
                        f"  Previous: {m.previous_architecture} -> New: {m.new_architecture}\n"
                        f"  Files: {files}\n"
                        f"  Commit Message: {c.message if c else ''}"
                    )
                out = await self.llm.generate_json(
                    EVOLUTION_STORY_PROMPT.format(story_context="\n".join(lines))
                )
                stages = out.get("stages") or []
                if stages:
                    for idx, st in enumerate(stages, start=1):
                        mot_type = str(st.get("motivation_type") or "inferred").lower()
                        if mot_type not in {"documented", "inferred", "unknown"}:
                            mot_type = "inferred"
                        conf = str(st.get("confidence") or "medium").lower()
                        if conf not in {"high", "medium", "low"}:
                            conf = "medium"
                        db.add(
                            EvolutionStage(
                                repository_id=repository.id,
                                stage_number=int(st.get("stage_number") or idx),
                                title=str(st.get("title") or f"Stage {idx}")[:240],
                                summary=str(st.get("summary") or ""),
                                technical_implications=str(st.get("technical_implications") or ""),
                                motivation_type=mot_type,
                                motivation=str(st.get("motivation") or ""),
                                supporting_commits_json=list(st.get("supporting_commits") or []),
                                relevant_files_json=list(st.get("relevant_files") or []),
                                confidence=conf,
                            )
                        )
                    db.commit()
                    return len(stages)
            except (LLMNotConfiguredError, LLMCallError) as exc:
                logger.warning("Evolution story LLM synthesis failed; using grounded stage builder: %s", exc)

        # Deterministic evidence-grounded Evolution Story fallback
        source_items = milestones if milestones else commits[:6]
        created = 0
        for idx, item in enumerate(source_items, start=1):
            if isinstance(item, ArchitectureMilestone):
                c = next((cm for cm in commits if cm.commit_hash == item.commit_hash), None)
                files = [cf.file_path for cf in c.changed_files[:8]] if c else []
                mot_type = c.analysis.motivation_type if (c and c.analysis) else "unknown"
                mot = c.analysis.possible_motivation if (c and c.analysis) else "Motivation not explicitly documented."
                db.add(
                    EvolutionStage(
                        repository_id=repository.id,
                        stage_number=idx,
                        title=f"Stage {idx} – {item.title}",
                        summary=item.description,
                        technical_implications=f"Transitioned from {item.previous_architecture} to {item.new_architecture}.",
                        motivation_type=mot_type,
                        motivation=mot,
                        supporting_commits_json=[item.commit_hash[:7]],
                        relevant_files_json=files,
                        confidence=item.confidence,
                    )
                )
            else:
                files = [cf.file_path for cf in item.changed_files[:8]]
                db.add(
                    EvolutionStage(
                        repository_id=repository.id,
                        stage_number=idx,
                        title=f"Stage {idx} – {item.subject[:80]}",
                        summary=item.diff_summary,
                        technical_implications=f"Modified {item.files_changed_count} file(s) (+{item.insertions}/-{item.deletions}).",
                        motivation_type="documented" if item.analysis and item.analysis.motivation_type == "documented" else "unknown",
                        motivation=item.analysis.possible_motivation if item.analysis else item.subject,
                        supporting_commits_json=[item.short_hash],
                        relevant_files_json=files,
                        confidence="medium",
                    )
                )
            created += 1
        db.commit()
        return created

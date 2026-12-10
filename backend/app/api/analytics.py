"""Repository analytics dashboard and two-commit comparison endpoints."""

from collections import defaultdict
from typing import Any, Dict, List, Set

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.commits import to_commit_list_item
from app.api.deps import get_current_user
from app.database import get_db
from app.models.architecture import ArchitectureMilestone
from app.models.commit import Commit
from app.models.user import User
from app.schemas.analytics import (
    ActivityBucketItem,
    AnalyticsResponse,
    CategoryBreakdownItem,
    CommitComparisonResponse,
    ContributorActivityItem,
    ModuleChurnItem,
)
from app.services.auth_service import get_user_llm_config, require_repository_access
from app.services.llm_service import LLMCallError, LLMNotConfiguredError, LLMService
from app.utils.prompts import COMPARE_COMMITS_PROMPT

router = APIRouter(prefix="/api/repositories/{repository_id}", tags=["Analytics & Comparison"])


@router.get("/analytics", response_model=AnalyticsResponse)
def get_repository_analytics(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = require_repository_access(db, repository_id, current_user.id)
    commits = list(
        db.scalars(
            select(Commit)
            .where(Commit.repository_id == repository_id)
            .order_by(Commit.sequence_index)
        ).all()
    )
    milestones = list(
        db.scalars(
            select(ArchitectureMilestone).where(ArchitectureMilestone.repository_id == repository_id)
        ).all()
    )

    module_stats: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"commits": set(), "insertions": 0, "deletions": 0}
    )
    contributor_stats: Dict[tuple[str, str], Dict[str, int]] = defaultdict(
        lambda: {"commits": 0, "insertions": 0, "deletions": 0}
    )
    period_stats: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {"commits": 0, "insertions": 0, "deletions": 0}
    )
    cat_counts: Dict[str, int] = defaultdict(int)
    releases: List[Dict[str, Any]] = []
    unique_files: Set[str] = set()
    dep_changes_count = 0
    refactoring_count = 0
    total_insertions = 0
    total_deletions = 0

    for c in commits:
        total_insertions += c.insertions
        total_deletions += c.deletions
        cat_counts[c.category] += 1
        if c.category == "refactor":
            refactoring_count += 1
        dep_changes_count += len(c.dependency_changes_json or [])

        ckey = (c.author_name, c.author_email)
        contributor_stats[ckey]["commits"] += 1
        contributor_stats[ckey]["insertions"] += c.insertions
        contributor_stats[ckey]["deletions"] += c.deletions

        period = c.committed_at.strftime("%Y-%m")
        period_stats[period]["commits"] += 1
        period_stats[period]["insertions"] += c.insertions
        period_stats[period]["deletions"] += c.deletions

        if c.tags_json:
            for t in c.tags_json:
                releases.append(
                    {
                        "tag": t,
                        "commit_hash": c.short_hash,
                        "date": c.committed_at.date().isoformat(),
                        "subject": c.subject,
                    }
                )

        for cf in c.changed_files:
            unique_files.add(cf.file_path)
            ms = module_stats[cf.module_name]
            ms["commits"].add(c.id)
            ms["insertions"] += cf.insertions
            ms["deletions"] += cf.deletions

    most_changed_modules = [
        ModuleChurnItem(
            module=mod,
            commits_count=len(data["commits"]),
            insertions=data["insertions"],
            deletions=data["deletions"],
            churn=data["insertions"] + data["deletions"],
        )
        for mod, data in module_stats.items()
    ]
    most_changed_modules.sort(key=lambda x: (x.commits_count, x.churn), reverse=True)

    most_active_contributors = [
        ContributorActivityItem(
            author_name=name,
            author_email=email,
            commits_count=data["commits"],
            insertions=data["insertions"],
            deletions=data["deletions"],
        )
        for (name, email), data in contributor_stats.items()
    ]
    most_active_contributors.sort(key=lambda x: x.commits_count, reverse=True)

    activity_over_time = [
        ActivityBucketItem(
            period=period,
            commits=data["commits"],
            insertions=data["insertions"],
            deletions=data["deletions"],
        )
        for period, data in sorted(period_stats.items())
    ]

    category_breakdown = [
        CategoryBreakdownItem(category=cat, count=cnt)
        for cat, cnt in sorted(cat_counts.items(), key=lambda x: x[1], reverse=True)
    ]

    return AnalyticsResponse(
        repository_id=repository_id,
        total_commits=len(commits),
        total_contributors=len(contributor_stats),
        branches_count=len(repo.branches_json or []),
        tags_count=len(repo.tags_json or []),
        files_modified_total=len(unique_files),
        milestones_count=len(milestones),
        dependency_changes_count=dep_changes_count,
        refactoring_count=refactoring_count,
        total_insertions=total_insertions,
        total_deletions=total_deletions,
        most_changed_modules=most_changed_modules[:12],
        most_active_contributors=most_active_contributors[:12],
        commit_activity_over_time=activity_over_time,
        category_breakdown=category_breakdown,
        releases=releases,
        health_summary=repo.health_summary,
        health_observations=repo.health_observations_json or [],
    )


def _resolve_ref_commit(commits: List[Commit], ref: str) -> Commit:
    cleaned = ref.strip()
    for c in commits:
        if c.commit_hash == cleaned or c.short_hash == cleaned or c.commit_hash.startswith(cleaned):
            return c
        if cleaned in (c.tags_json or []):
            return c
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Could not resolve commit or release tag '{ref}' in this repository.",
    )


@router.get("/compare", response_model=CommitComparisonResponse)
async def compare_commits(
    repository_id: str,
    base: str = Query(..., min_length=1),
    target: str = Query(..., min_length=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    commits = list(
        db.scalars(
            select(Commit)
            .where(Commit.repository_id == repository_id)
            .order_by(Commit.sequence_index)
        ).all()
    )
    if not commits:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Repository has no commits to compare.")

    base_c = _resolve_ref_commit(commits, base)
    target_c = _resolve_ref_commit(commits, target)

    low_idx = min(base_c.sequence_index, target_c.sequence_index)
    high_idx = max(base_c.sequence_index, target_c.sequence_index)

    # Active files/modules at base vs target
    def _modules_at(seq_limit: int) -> Set[str]:
        active_files: Set[str] = set()
        for c in commits:
            if c.sequence_index > seq_limit:
                break
            for cf in c.changed_files:
                if cf.change_type == "deleted":
                    active_files.discard(cf.file_path)
                else:
                    active_files.add(cf.file_path)
        from app.services.git_service import derive_module_name
        return {derive_module_name(p) for p in active_files}

    base_modules = _modules_at(base_c.sequence_index)
    target_modules = _modules_at(target_c.sequence_index)
    added_modules = sorted(target_modules - base_modules)
    removed_modules = sorted(base_modules - target_modules)

    between = [c for c in commits if low_idx < c.sequence_index <= high_idx]
    if base_c.sequence_index == target_c.sequence_index:
        between = []

    file_agg: Dict[str, Dict[str, Any]] = {}
    dep_changes: List[Dict[str, Any]] = []
    signals_between: Set[str] = set()
    api_schema_changes: List[str] = []

    for c in between:
        for s in (c.structural_signals_json or []):
            signals_between.add(s)
        for d in (c.dependency_changes_json or []):
            dep_changes.append({**d, "commit": c.short_hash})
        for cf in c.changed_files:
            entry = file_agg.setdefault(
                cf.file_path,
                {
                    "file_path": cf.file_path,
                    "module": cf.module_name,
                    "change_types": set(),
                    "insertions": 0,
                    "deletions": 0,
                },
            )
            entry["change_types"].add(cf.change_type)
            entry["insertions"] += cf.insertions
            entry["deletions"] += cf.deletions

            pl = cf.file_path.lower()
            if any(k in pl for k in ("routes", "api/", "controller", ".proto", "schema", "models", "alembic", "migration")):
                api_schema_changes.append(f"[{cf.change_type}] {cf.file_path} (in {c.short_hash})")

    changed_files_list = [
        {
            "file_path": v["file_path"],
            "module": v["module"],
            "change_types": sorted(v["change_types"]),
            "insertions": v["insertions"],
            "deletions": v["deletions"],
        }
        for v in sorted(file_agg.values(), key=lambda x: x["insertions"] + x["deletions"], reverse=True)
    ]

    arch_diffs = sorted(signals_between)
    api_schema_unique = list(dict.fromkeys(api_schema_changes))[:20]

    provider, model, user_api_key = get_user_llm_config(current_user)
    llm_service = LLMService(provider=provider, model=model, api_key=user_api_key)

    ai_explanation = ""
    risk_notes: List[str] = []
    confidence = "medium"
    analysis_source = "evidence_only"

    if llm_service.is_configured and between:
        try:
            ctx = (
                f"Base Commit: {base_c.short_hash} ({base_c.committed_at.date()}) - {base_c.subject}\n"
                f"Target Commit: {target_c.short_hash} ({target_c.committed_at.date()}) - {target_c.subject}\n"
                f"Commits Between: {len(between)}\n"
                f"Added Modules: {added_modules}\n"
                f"Removed Modules: {removed_modules}\n"
                f"Structural Signals: {arch_diffs}\n"
                f"Dependency Changes: {dep_changes[:20]}\n"
                f"Top Changed Files: {changed_files_list[:20]}"
            )
            out = await llm_service.generate_json(COMPARE_COMMITS_PROMPT.format(compare_context=ctx))
            ai_explanation = str(out.get("summary") or "")
            if out.get("architectural_differences"):
                arch_diffs = list(out["architectural_differences"])
            if out.get("api_and_schema_changes"):
                api_schema_unique = list(out["api_and_schema_changes"])
            risk_notes = list(out.get("risk_or_impact_notes") or [])
            confidence = str(out.get("confidence") or "medium").lower()
            analysis_source = "llm"
        except (LLMNotConfiguredError, LLMCallError):
            pass

    if not ai_explanation:
        ai_explanation = (
            f"Between `{base_c.short_hash}` and `{target_c.short_hash}` ({len(between)} commit(s)), "
            f"{len(changed_files_list)} file(s) changed, {len(added_modules)} module(s) were added "
            f"({', '.join(added_modules) or 'none'}), and {len(dep_changes)} dependency update(s) occurred."
        )
        risk_notes = [
            f"Structural signals observed across range: {', '.join(arch_diffs) or 'none'}."
        ]

    return CommitComparisonResponse(
        repository_id=repository_id,
        base_commit=to_commit_list_item(base_c),
        target_commit=to_commit_list_item(target_c),
        commits_between_count=len(between),
        changed_files=changed_files_list[:150],
        added_modules=added_modules,
        removed_modules=removed_modules,
        dependency_changes=dep_changes,
        architectural_differences=arch_diffs,
        api_and_schema_changes=api_schema_unique,
        risk_or_impact_notes=risk_notes,
        ai_explanation=ai_explanation,
        confidence=confidence if confidence in {"high", "medium", "low"} else "medium",
        analysis_source=analysis_source,
    )

"""Background repository ingestion, analysis, architecture detection, and embedding pipeline."""

import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.architecture import ArchitectureDecisionRecord, ArchitectureMilestone
from app.models.codebase import CodeChunk
from app.models.commit import ChangedFile, Commit
from app.models.repository import Repository, RepositoryProcessingJob
from app.models.user import User
from app.services.architecture_analyzer import ArchitectureAnalyzer
from app.services.auth_service import get_user_github_token, get_user_llm_config
from app.services.code_graph_service import CodeGraphService
from app.services.codebase_analyzer import CodebaseAnalyzer
from app.services.commit_analyzer import CommitAnalyzer
from app.services.commit_relationship_service import CommitRelationshipService
from app.services.embedding_service import EmbeddingService
from app.services.git_service import GitService
from app.services.github_service import GitHubService
from app.services.llm_service import LLMCallError, LLMNotConfiguredError, LLMService
from app.utils.prompts import ANALYTICS_SUMMARY_PROMPT
from app.utils.security import redact_tokens

logger = logging.getLogger(__name__)


def _update_job(
    db: Session,
    job: RepositoryProcessingJob,
    *,
    status: Optional[str] = None,
    progress: Optional[int] = None,
    step: Optional[str] = None,
    processed_commits: Optional[int] = None,
    total_commits: Optional[int] = None,
    error_message: Optional[str] = None,
) -> None:
    if status is not None:
        job.status = status
    if progress is not None:
        job.progress_percent = max(0, min(100, progress))
    if step is not None:
        job.current_step = step[:250]
    if processed_commits is not None:
        job.processed_commits = processed_commits
    if total_commits is not None:
        job.total_commits = total_commits
    if error_message is not None:
        job.error_message = redact_tokens(error_message)
    db.add(job)
    db.commit()


async def run_repository_ingestion_job(
    repository_id: str,
    job_id: str,
    user_id: str,
    force_reanalyze: bool = False,
    max_commits: Optional[int] = None,
) -> None:
    """Execute full repository ingestion and AI analysis in the background."""
    db = SessionLocal()
    try:
        repo = db.get(Repository, repository_id)
        job = db.get(RepositoryProcessingJob, job_id)
        user = db.get(User, user_id)
        if not repo or not job or not user:
            return

        repo.status = "processing"
        db.add(repo)
        job.started_at = datetime.now(timezone.utc)
        _update_job(db, job, status="cloning", progress=5, step="Preparing isolated workspace and cloning repository...")

        github_token = get_user_github_token(user)
        provider, model, user_api_key = get_user_llm_config(user)
        llm_service = LLMService(provider=provider, model=model, api_key=user_api_key)
        git_service = GitService()
        github_service = GitHubService()

        # Optional GitHub metadata enrichment
        if repo.github_owner and repo.github_repo:
            gh_meta = await github_service.fetch_repository_metadata(
                repo.github_owner, repo.github_repo, token=github_token
            )
            if gh_meta:
                repo.description = (gh_meta.get("description") or repo.description or "")[:2000]
                repo.is_private = bool(gh_meta.get("private", repo.is_private))
                if gh_meta.get("default_branch"):
                    repo.default_branch = gh_meta["default_branch"]
                db.add(repo)
                db.commit()

        # Clone, extract Git history, and scan working-tree source code inside isolated workspace
        codebase_analyzer = CodebaseAnalyzer()

        def _clone_and_extract():
            with git_service.cloned_workspace(repo.source_type, repo.source_url, github_token=github_token) as work_dir:
                history = git_service.extract_history(
                    work_dir,
                    branch=repo.default_branch if repo.source_type != "local" else None,
                    max_commits=max_commits,
                )
                code_scan = codebase_analyzer.scan_directory(work_dir)
                return history, code_scan

        extracted, code_scan = await asyncio.to_thread(_clone_and_extract)
        total_extracted = len(extracted.commits)
        _update_job(
            db,
            job,
            status="extracting",
            progress=25,
            step=f"Extracted {total_extracted} commits and {len(code_scan['files'])} source files; storing in database...",
            total_commits=total_extracted,
        )

        repo.default_branch = extracted.default_branch
        repo.branches_json = extracted.branches
        repo.tags_json = extracted.tags
        repo.primary_language = extracted.primary_language

        existing_hashes = set(
            db.scalars(select(Commit.commit_hash).where(Commit.repository_id == repo.id)).all()
        )
        max_seq = (
            db.scalars(
                select(Commit.sequence_index)
                .where(Commit.repository_id == repo.id)
                .order_by(Commit.sequence_index.desc())
                .limit(1)
            ).first()
        )
        next_seq = (max_seq + 1) if max_seq is not None else 0

        # Enrich PR metadata for up to 15 notable commits if GitHub repo
        pr_enriched_count = 0
        for item in extracted.commits:
            if item.commit_hash in existing_hashes:
                continue

            pr_meta = None
            if (
                repo.github_owner
                and repo.github_repo
                and (item.is_merge or item.is_architecturally_significant)
                and pr_enriched_count < 15
            ):
                pr_meta = await github_service.fetch_commit_pull_requests(
                    repo.github_owner, repo.github_repo, item.commit_hash, token=github_token
                )
                if pr_meta:
                    pr_enriched_count += 1

            db_commit = Commit(
                repository_id=repo.id,
                commit_hash=item.commit_hash,
                short_hash=item.short_hash,
                parent_hashes_json=item.parent_hashes,
                is_merge=item.is_merge,
                author_name=item.author_name,
                author_email=item.author_email,
                committed_at=item.committed_at,
                sequence_index=next_seq,
                message=item.message,
                subject=item.subject,
                branches_json=item.branches,
                tags_json=item.tags,
                pr_metadata_json=pr_meta,
                files_changed_count=item.files_changed_count,
                insertions=item.insertions,
                deletions=item.deletions,
                category=item.category,
                is_architecturally_significant=item.is_architecturally_significant,
                dependency_changes_json=item.dependency_changes,
                structural_signals_json=item.structural_signals,
                diff_summary=item.diff_summary,
            )
            db.add(db_commit)
            db.flush()
            next_seq += 1

            for cf in item.changed_files:
                db.add(
                    ChangedFile(
                        commit_id=db_commit.id,
                        file_path=cf.file_path,
                        old_path=cf.old_path,
                        change_type=cf.change_type,
                        module_name=cf.module_name,
                        is_binary=cf.is_binary,
                        is_dependency_file=cf.is_dependency_file,
                        is_config_file=cf.is_config_file,
                        insertions=cf.insertions,
                        deletions=cf.deletions,
                        diff_excerpt=cf.diff_excerpt,
                    )
                )

        db.commit()

        all_commits = list(
            db.scalars(
                select(Commit)
                .where(Commit.repository_id == repo.id)
                .order_by(Commit.sequence_index)
            ).all()
        )
        contributors = {(c.author_name, c.author_email) for c in all_commits}
        unique_files = {cf.file_path for c in all_commits for cf in c.changed_files}
        repo.total_commits = len(all_commits)
        repo.total_contributors = len(contributors)
        repo.total_files_touched = len(unique_files)
        repo.last_analyzed_commit = all_commits[-1].commit_hash if all_commits else None
        db.add(repo)
        db.commit()

        # Persist source code files, AST chunks, endpoints, DB models & build code graph
        _update_job(
            db,
            job,
            status="indexing_code",
            progress=35,
            step="Parsing source code AST, API endpoints, database models, and call graph...",
        )
        codebase_analyzer.persist_scan(db, repo, code_scan, force_reanalyze=force_reanalyze)
        code_graph_service = CodeGraphService()
        code_graph_service.build_graph_and_flows(db, repo)

        # Commit analysis
        _update_job(
            db,
            job,
            status="analyzing_commits",
            progress=40,
            step="Analyzing commit changes and technical impacts...",
            total_commits=len(all_commits),
        )
        commit_analyzer = CommitAnalyzer(llm_service)

        def _commit_prog(done: int, total: int) -> None:
            pct = 40 + int(25 * (done / max(1, total)))
            job.processed_commits = done
            job.progress_percent = pct
            db.add(job)
            db.commit()

        analysis_mode = await commit_analyzer.analyze_repository_commits(
            db, all_commits, force=force_reanalyze, progress_cb=_commit_prog
        )
        repo.analysis_mode = analysis_mode

        # Architecture detection, cross-commit links, ADRs, and Evolution Story
        _update_job(
            db,
            job,
            status="detecting_architecture",
            progress=70,
            step="Detecting architectural milestones, commit links, evolution story, and ADRs...",
        )
        arch_analyzer = ArchitectureAnalyzer(llm_service)
        await arch_analyzer.analyze_architecture(db, repo, all_commits)

        commit_rel_service = CommitRelationshipService(llm_service)
        commit_rel_service.detect_commit_relationships(db, repo, all_commits)

        # Embeddings (Code chunks + Commits + Milestones + ADRs)
        _update_job(
            db,
            job,
            status="embedding",
            progress=85,
            step="Generating semantic embeddings for source code chunks and Git history...",
        )
        milestones = list(
            db.scalars(
                select(ArchitectureMilestone)
                .where(ArchitectureMilestone.repository_id == repo.id)
                .order_by(ArchitectureMilestone.sequence_order)
            ).all()
        )
        await commit_rel_service.generate_evolution_story(db, repo, all_commits, milestones)

        adrs = list(
            db.scalars(
                select(ArchitectureDecisionRecord)
                .where(ArchitectureDecisionRecord.repository_id == repo.id)
                .order_by(ArchitectureDecisionRecord.adr_number)
            ).all()
        )
        all_chunks = list(
            db.scalars(
                select(CodeChunk).where(CodeChunk.repository_id == repo.id)
            ).all()
        )
        embedder = EmbeddingService(llm_service)
        await embedder.index_repository(db, repo.id, all_commits, milestones, adrs, code_chunks=all_chunks)

        # Repository Health Summary
        await _generate_health_summary(db, repo, all_commits, milestones, llm_service)

        repo.status = "completed"
        repo.last_analyzed_at = datetime.now(timezone.utc)
        db.add(repo)
        job.completed_at = datetime.now(timezone.utc)
        _update_job(
            db,
            job,
            status="completed",
            progress=100,
            step="Repository analysis complete.",
            processed_commits=len(all_commits),
            total_commits=len(all_commits),
        )
    except Exception as exc:
        logger.exception("Ingestion failed for repository %s", repository_id)
        try:
            repo = db.get(Repository, repository_id)
            job = db.get(RepositoryProcessingJob, job_id)
            if repo:
                repo.status = "failed"
                db.add(repo)
            if job:
                job.completed_at = datetime.now(timezone.utc)
                _update_job(
                    db,
                    job,
                    status="failed",
                    step="Ingestion failed.",
                    error_message=str(exc),
                )
            db.commit()
        except Exception:
            pass
    finally:
        db.close()


async def _generate_health_summary(
    db: Session,
    repo: Repository,
    commits: list[Commit],
    milestones: list[ArchitectureMilestone],
    llm_service: LLMService,
) -> None:
    if not commits:
        repo.health_summary = "No commits found."
        repo.health_observations_json = []
        db.add(repo)
        db.commit()
        return

    arch_commits = sum(1 for c in commits if c.is_architecturally_significant)
    refactor_commits = sum(1 for c in commits if c.category == "refactor")
    dep_commits = sum(1 for c in commits if c.dependency_changes_json)

    module_counts: dict[str, int] = {}
    for c in commits:
        for cf in c.changed_files:
            module_counts[cf.module_name] = module_counts.get(cf.module_name, 0) + 1
    top_modules = sorted(module_counts.items(), key=lambda x: x[1], reverse=True)[:5]

    if llm_service.is_configured:
        try:
            ctx = (
                f"Repository: {repo.name}\n"
                f"Total Commits: {repo.total_commits}, Contributors: {repo.total_contributors}, "
                f"Files Touched: {repo.total_files_touched}\n"
                f"Architectural Commits: {arch_commits}, Refactors: {refactor_commits}, Dependency Changes: {dep_commits}\n"
                f"Top Changed Modules: {top_modules}\n"
                f"Milestones: {[m.title for m in milestones]}"
            )
            out = await llm_service.generate_json(ANALYTICS_SUMMARY_PROMPT.format(analytics_context=ctx))
            repo.health_summary = str(out.get("health_summary") or "")
            repo.health_observations_json = list(out.get("key_observations") or [])
            if repo.health_summary:
                db.add(repo)
                db.commit()
                return
        except (LLMNotConfiguredError, LLMCallError):
            pass

    top_mod_str = ", ".join(f"{m} ({cnt} file edits)" for m, cnt in top_modules[:3]) or "root"
    repo.health_summary = (
        f"{repo.name} spans {repo.total_commits} commits across {repo.total_contributors} contributor(s) "
        f"with {len(milestones)} detected architectural milestone(s)."
    )
    repo.health_observations_json = [
        f"Highest change concentration in: {top_mod_str}.",
        f"{arch_commits} commit(s) carry structural or architectural signals.",
        f"{refactor_commits} refactoring commit(s) and {dep_commits} dependency-changing commit(s) recorded.",
    ]
    db.add(repo)
    db.commit()

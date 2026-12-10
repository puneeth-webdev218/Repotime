"""Tests for architectural milestone detection, snapshots, embeddings, and RAG grounding."""

import asyncio
from datetime import datetime, timezone

from sqlalchemy import select

from app.models.architecture import ArchitectureDecisionRecord, ArchitectureMilestone, ArchitectureSnapshot
from app.models.commit import ChangedFile, Commit
from app.models.embedding import CodeEmbedding
from app.models.repository import Repository
from app.models.user import User
from app.services.architecture_analyzer import ArchitectureAnalyzer
from app.services.commit_analyzer import CommitAnalyzer
from app.services.embedding_service import EmbeddingService
from app.services.git_service import GitService
from app.services.llm_service import LLMService
from app.services.rag_service import RAGService
from app.utils.security import hash_password


def _seed_repo_from_git(db, sample_git_repo) -> tuple[User, Repository, list[Commit]]:
    repo_dir, _ = sample_git_repo
    user = User(
        email="arch@example.com",
        username="archuser",
        full_name="Arch User",
        password_hash=hash_password("SecretPass123!"),
    )
    db.add(user)
    db.flush()

    repo = Repository(
        owner_id=user.id,
        name="sample-evolving-app",
        source_type="local",
        source_url=str(repo_dir),
        canonical_identifier=str(repo_dir),
        default_branch="master",
        status="processing",
        analysis_mode="evidence_only",
    )
    db.add(repo)
    db.flush()

    gs = GitService()
    extracted = gs.extract_history(repo_dir)
    repo.tags_json = extracted.tags
    repo.branches_json = extracted.branches
    repo.total_commits = len(extracted.commits)
    repo.total_contributors = 2

    db_commits = []
    for item in extracted.commits:
        c = Commit(
            repository_id=repo.id,
            commit_hash=item.commit_hash,
            short_hash=item.short_hash,
            parent_hashes_json=item.parent_hashes,
            is_merge=item.is_merge,
            author_name=item.author_name,
            author_email=item.author_email,
            committed_at=item.committed_at,
            sequence_index=item.sequence_index,
            message=item.message,
            subject=item.subject,
            branches_json=item.branches,
            tags_json=item.tags,
            files_changed_count=item.files_changed_count,
            insertions=item.insertions,
            deletions=item.deletions,
            category=item.category,
            is_architecturally_significant=item.is_architecturally_significant,
            dependency_changes_json=item.dependency_changes,
            structural_signals_json=item.structural_signals,
            diff_summary=item.diff_summary,
        )
        db.add(c)
        db.flush()
        for cf in item.changed_files:
            db.add(
                ChangedFile(
                    commit_id=c.id,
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
        db_commits.append(c)

    db.commit()
    return user, repo, db_commits


def test_architecture_milestones_snapshots_and_rag(db_session, sample_git_repo):
    user, repo, commits = _seed_repo_from_git(db_session, sample_git_repo)
    llm = LLMService(api_key="")  # Deterministic offline mode

    async def _run():
        ca = CommitAnalyzer(llm)
        mode = await ca.analyze_repository_commits(db_session, commits)
        assert mode == "evidence_only"

        aa = ArchitectureAnalyzer(llm)
        await aa.analyze_architecture(db_session, repo, commits)

        milestones = db_session.scalars(
            select(ArchitectureMilestone)
            .where(ArchitectureMilestone.repository_id == repo.id)
            .order_by(ArchitectureMilestone.sequence_order)
        ).all()
        milestone_types = {m.milestone_type for m in milestones}
        assert "initial_baseline" in milestone_types
        assert "api_layer" in milestone_types
        assert "auth_introduction" in milestone_types
        assert "caching" in milestone_types
        assert "microservice_split" in milestone_types
        assert "grpc_migration" in milestone_types
        assert "containerization" in milestone_types

        snapshots = db_session.scalars(
            select(ArchitectureSnapshot)
            .where(ArchitectureSnapshot.repository_id == repo.id)
            .order_by(ArchitectureSnapshot.version_order)
        ).all()
        assert len(snapshots) == len(milestones)
        latest_comp_keys = {comp.component_key for comp in snapshots[-1].components}
        assert "backend" in latest_comp_keys
        assert "auth_service" in latest_comp_keys
        assert "cache" in latest_comp_keys
        assert "service_billing" in latest_comp_keys
        assert "infra" in latest_comp_keys

        # ADRs generated
        adrs = db_session.scalars(
            select(ArchitectureDecisionRecord).where(ArchitectureDecisionRecord.repository_id == repo.id)
        ).all()
        assert len(adrs) >= 5

        # Embeddings & deduplication
        embedder = EmbeddingService(llm)
        created_1 = await embedder.index_repository(db_session, repo.id, commits, milestones, adrs)
        created_2 = await embedder.index_repository(db_session, repo.id, commits, milestones, adrs)
        assert created_1 > 0
        assert created_2 == 0  # Reuses existing embeddings by content_hash

        hits = await embedder.semantic_search(db_session, repo.id, "Why did we introduce Redis caching?", top_k=5)
        assert len(hits) > 0

        # RAG chatbot grounded answer + citation verification
        rag = RAGService(llm)
        session, _umsg, amsg = await rag.ask(
            db_session, repo, user.id, "When and why was Redis introduced?"
        )
        assert session.id
        assert len(amsg.citations_json) >= 1
        real_short_hashes = {c.short_hash for c in commits}
        for cit in amsg.citations_json:
            assert cit["commit_hash"] in real_short_hashes

        # Citation verifier strips fabricated commit hashes
        verified = rag._verify_citations(
            db_session,
            repo.id,
            [{"commit_hash": "deadbeef1234", "file_path": "fake/file.py"}],
            [],
        )
        assert verified == []

    asyncio.run(_run())

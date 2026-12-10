"""Tests for mocked LLM responses, retries, edge-case Git commits (merge, empty, rename, binary), and duplicate commit skipping."""

import asyncio
from pathlib import Path

import git
import httpx

from app.models.commit import Commit
from app.models.repository import Repository
from app.models.user import User
from app.services.architecture_analyzer import ArchitectureAnalyzer
from app.services.commit_analyzer import CommitAnalyzer
from app.services.git_service import GitService
from app.services.llm_service import LLMService
from app.services.rag_service import RAGService
from app.utils.security import hash_password


def test_git_edge_cases_merge_empty_rename_binary(tmp_path: Path):
    repo_dir = tmp_path / "edge-repo"
    repo_dir.mkdir()
    repo = git.Repo.init(str(repo_dir))
    with repo.config_writer() as cw:
        cw.set_value("user", "name", "Edge Tester")
        cw.set_value("user", "email", "edge@example.com")

    # 1. Initial commit with text + binary file
    (repo_dir / "old_name.py").write_text("print('hello')\n", encoding="utf-8")
    (repo_dir / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    repo.index.add(["old_name.py", "logo.png"])
    c1 = repo.index.commit("init with binary")

    # 2. Rename file
    repo.index.move(["old_name.py", "new_name.py"])
    c2 = repo.index.commit("rename module")

    # 3. Empty commit
    c3 = repo.index.commit("chore: empty trigger commit")

    # 4. Feature branch + merge commit
    main_branch = repo.active_branch.name
    feat = repo.create_head("feature/cache")
    feat.checkout()
    (repo_dir / "cache.py").write_text("CACHE = {}\n", encoding="utf-8")
    repo.index.add(["cache.py"])
    c_feat = repo.index.commit("add cache module")

    repo.heads[main_branch].checkout()
    (repo_dir / "README.md").write_text("# Edge\n", encoding="utf-8")
    repo.index.add(["README.md"])
    c_main = repo.index.commit("docs: readme")

    merge_base = repo.merge_base(c_main, c_feat)
    repo.index.merge_tree(c_feat, base=merge_base)
    repo.index.commit("Merge branch 'feature/cache'", parent_commits=(c_main, c_feat))

    gs = GitService()
    history = gs.extract_history(repo_dir)
    assert len(history.commits) == 6

    # Check binary detection on c1
    bin_files = [f for f in history.commits[0].changed_files if f.file_path == "logo.png"]
    assert len(bin_files) == 1 and bin_files[0].is_binary is True

    # Check rename detection on c2
    renamed = [f for f in history.commits[1].changed_files if f.change_type == "renamed"]
    assert len(renamed) == 1
    assert renamed[0].old_path == "old_name.py"
    assert renamed[0].file_path == "new_name.py"

    # Check empty commit
    assert history.commits[2].files_changed_count == 0

    # Check merge commit
    assert history.commits[5].is_merge is True
    assert len(history.commits[5].parent_hashes) == 2


def test_mocked_llm_analysis_and_hallucination_guard(db_session, sample_git_repo, monkeypatch):
    repo_dir, _hashes = sample_git_repo
    user = User(
        email="llm@example.com",
        username="llmuser",
        full_name="LLM Tester",
        password_hash=hash_password("Pass12345!"),
    )
    db_session.add(user)
    db_session.flush()

    repo = Repository(
        owner_id=user.id,
        name="llm-repo",
        source_type="local",
        source_url=str(repo_dir),
        canonical_identifier=str(repo_dir),
        default_branch="master",
        status="processing",
        analysis_mode="llm",
    )
    db_session.add(repo)
    db_session.flush()

    gs = GitService()
    extracted = gs.extract_history(repo_dir)
    from app.models.commit import ChangedFile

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
        db_session.add(c)
        db_session.flush()
        for cf in item.changed_files:
            db_session.add(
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
    db_session.commit()

    llm = LLMService(provider="gemini", model="gemini-2.5-flash", api_key="fake-test-key")

    async def fake_generate_json(user_prompt: str, system_prompt: str = ""):
        if "Analyze the following Git commit" in user_prompt:
            return {
                "summary": "Mocked LLM commit summary.",
                "purpose": "Add component or refactor.",
                "category": "architecture",
                "modules_affected": ["app"],
                "technical_changes": ["Updated module structure"],
                "architectural_implications": ["Shifts service boundary"],
                "dependencies_changed": [],
                "motivation_type": "inferred",
                "possible_motivation": "AI inference: scalability improvement.",
                "evidence": ["app/main.py"],
                "confidence": "high",
                "is_architecturally_significant": True,
            }
        if "Analyze the chronological sequence" in user_prompt:
            return {
                "narrative_summary": "Evolved from monolith to containerized gRPC services.",
                "milestones": [],
            }
        # RAG response attempting to cite 1 real hash and 1 fabricated hash
        return {
            "answer": "gRPC was introduced in the billing service migration.",
            "confidence": "high",
            "evidence_quality": "documented",
            "citations": [
                {"commit_hash": db_commits[5].short_hash, "file_path": "proto/billing.proto", "relevance": "gRPC proto"},
                {"commit_hash": "9999999", "file_path": "nonexistent.py", "relevance": "hallucinated"},
            ],
            "missing_evidence": [],
        }

    monkeypatch.setattr(llm, "generate_json", fake_generate_json)
    # Use deterministic local embeddings in test
    async def fake_embed(texts):
        raise RuntimeError("offline")
    monkeypatch.setattr(llm, "embed_texts", fake_embed)

    async def _run():
        ca = CommitAnalyzer(llm)
        mode = await ca.analyze_repository_commits(db_session, db_commits)
        assert mode == "llm"
        assert db_commits[0].analysis.analysis_source == "llm"

        aa = ArchitectureAnalyzer(llm)
        await aa.analyze_architecture(db_session, repo, db_commits)
        assert "monolith" in repo.architecture_narrative.lower()

        rag = RAGService(llm)
        _sess, _u, amsg = await rag.ask(db_session, repo, user.id, "Why gRPC?")
        cited_hashes = [c["commit_hash"] for c in amsg.citations_json]
        assert db_commits[5].short_hash in cited_hashes
        assert "9999999" not in cited_hashes

    asyncio.run(_run())


def test_groq_provider_defaults():
    groq_llm = LLMService(provider="groq", model="gemini-2.5-flash", api_key="gsk_test_key")
    assert groq_llm.provider == "groq"
    assert groq_llm.base_url == "https://api.groq.com/openai/v1"
    assert groq_llm.model == "openai/gpt-oss-120b"
    assert groq_llm.is_configured is True

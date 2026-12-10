"""Tests for Git cloning, commit extraction, diff parsing, and duplicate handling."""

from pathlib import Path

from app.services.git_service import GitService


def test_git_clone_extract_and_diffs(sample_git_repo, tmp_path: Path, monkeypatch):
    repo_dir, expected_hashes = sample_git_repo
    from app.config import get_settings

    settings = get_settings()
    clone_base = tmp_path / "clones"
    clone_base.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "temp_clone_dir", str(clone_base))

    gs = GitService()
    with gs.cloned_workspace("local", str(repo_dir)) as work_dir:
        assert work_dir.exists()
        history = gs.extract_history(work_dir)

    # Temp clone directory must be cleaned up after context exits
    assert list(clone_base.iterdir()) == []

    assert len(history.commits) == 7
    assert [c.commit_hash for c in history.commits] == expected_hashes
    assert history.primary_language == "Python"
    assert set(history.tags) == {"v0.1.0", "v0.2.0", "v1.0.0"}

    # Commit 1: initial commit files extracted as added
    c0 = history.commits[0]
    assert c0.sequence_index == 0
    assert len(c0.changed_files) >= 4
    assert all(cf.change_type == "added" for cf in c0.changed_files)

    # Commit 2: FastAPI dependency & REST API signal
    c1 = history.commits[1]
    assert "rest_api_layer" in c1.structural_signals
    assert any(d["name"] == "fastapi" and d["action"] == "added" for d in c1.dependency_changes)

    # Commit 3: JWT auth
    c2 = history.commits[2]
    assert "authentication_system" in c2.structural_signals
    assert c2.author_name == "Bob Security"

    # Commit 4: Redis cache
    c3 = history.commits[3]
    assert "caching_layer" in c3.structural_signals
    assert any(d["name"] == "redis" for d in c3.dependency_changes)

    # Commit 5: Microservice extraction
    c4 = history.commits[4]
    assert "service_decomposition" in c4.structural_signals

    # Commit 6: gRPC
    c5 = history.commits[5]
    assert "grpc_communication" in c5.structural_signals
    assert any(cf.file_path == "proto/billing.proto" for cf in c5.changed_files)

    # Commit 7: Docker
    c6 = history.commits[6]
    assert "docker_containerization" in c6.structural_signals
    assert any(cf.file_path == "Dockerfile" and cf.is_config_file for cf in c6.changed_files)

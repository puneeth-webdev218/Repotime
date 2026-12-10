"""End-to-end API integration tests covering ingestion, authorization, timeline, ADRs, chat, analytics, and compare."""


def _register_and_headers(client, email: str, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "username": username,
            "full_name": username,
            "password": "Password123!",
        },
    )
    assert resp.status_code == 201
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_full_api_workflow_and_authorization(client, sample_git_repo):
    repo_dir, hashes = sample_git_repo
    headers_alice = _register_and_headers(client, "alice@test.io", "alice_t")
    headers_bob = _register_and_headers(client, "bob@test.io", "bob_t")

    # Add repository (TestClient executes FastAPI BackgroundTasks synchronously before returning)
    create_resp = client.post(
        "/api/repositories",
        headers=headers_alice,
        json={
            "source_type": "local",
            "source_url": str(repo_dir),
            "name": "Sample Evolving Repo",
            "auto_analyze": True,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    repo_id = create_resp.json()["id"]

    # Duplicate repository blocked
    dup_resp = client.post(
        "/api/repositories",
        headers=headers_alice,
        json={
            "source_type": "local",
            "source_url": str(repo_dir),
        },
    )
    assert dup_resp.status_code == 409

    # Bob cannot access Alice's repository
    forbidden = client.get(f"/api/repositories/{repo_id}", headers=headers_bob)
    assert forbidden.status_code == 403

    # Check status & completed metrics
    status_resp = client.get(f"/api/repositories/{repo_id}/status", headers=headers_alice)
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "completed"
    assert status_resp.json()["progress_percent"] == 100

    # Commits pagination & diff
    commits_resp = client.get(f"/api/repositories/{repo_id}/commits?page=1&page_size=5", headers=headers_alice)
    assert commits_resp.status_code == 200
    assert commits_resp.json()["total"] == 7
    assert len(commits_resp.json()["items"]) == 5

    detail_resp = client.get(f"/api/repositories/{repo_id}/commits/{hashes[5]}", headers=headers_alice)
    assert detail_resp.status_code == 200
    assert detail_resp.json()["analysis"] is not None

    diff_resp = client.get(f"/api/repositories/{repo_id}/commits/{hashes[5]}/diff", headers=headers_alice)
    assert diff_resp.status_code == 200
    assert any(f["file_path"] == "proto/billing.proto" for f in diff_resp.json()["files"])

    # Timeline & Architecture Snapshots
    tl_resp = client.get(f"/api/repositories/{repo_id}/timeline", headers=headers_alice)
    assert tl_resp.status_code == 200
    assert len(tl_resp.json()["commits"]) == 7
    assert len(tl_resp.json()["milestones"]) >= 5

    arch_resp = client.get(f"/api/repositories/{repo_id}/architecture", headers=headers_alice)
    assert arch_resp.status_code == 200
    assert arch_resp.json()["latest_snapshot"] is not None

    snaps_resp = client.get(f"/api/repositories/{repo_id}/architecture/snapshots", headers=headers_alice)
    assert snaps_resp.status_code == 200
    assert len(snaps_resp.json()) >= 5

    # ADRs list, edit, and markdown export
    adrs_resp = client.get(f"/api/repositories/{repo_id}/adrs", headers=headers_alice)
    assert adrs_resp.status_code == 200
    adrs = adrs_resp.json()
    assert len(adrs) >= 4
    first_adr_id = adrs[0]["id"]

    edit_adr = client.put(
        f"/api/repositories/{repo_id}/adrs/{first_adr_id}",
        headers=headers_alice,
        json={"status": "accepted", "decision": "Confirmed decision edited by architect."},
    )
    assert edit_adr.status_code == 200
    assert edit_adr.json()["is_user_edited"] is True

    export_adr = client.get(f"/api/repositories/{repo_id}/adrs/{first_adr_id}/export", headers=headers_alice)
    assert export_adr.status_code == 200
    assert "Confirmed decision edited by architect." in export_adr.text

    # Chat & session history
    chat_resp = client.post(
        f"/api/repositories/{repo_id}/chat",
        headers=headers_alice,
        json={"question": "Why did we switch to gRPC?"},
    )
    assert chat_resp.status_code == 200
    session_id = chat_resp.json()["session_id"]
    assert len(chat_resp.json()["assistant_message"]["citations"]) >= 1

    sessions_resp = client.get(f"/api/repositories/{repo_id}/chat/sessions", headers=headers_alice)
    assert sessions_resp.status_code == 200
    assert len(sessions_resp.json()) == 1

    sess_detail = client.get(f"/api/chat/sessions/{session_id}", headers=headers_alice)
    assert sess_detail.status_code == 200
    assert len(sess_detail.json()["messages"]) == 2

    # Bob cannot read Alice's chat session
    assert client.get(f"/api/chat/sessions/{session_id}", headers=headers_bob).status_code == 404

    # Analytics & Compare
    analytics_resp = client.get(f"/api/repositories/{repo_id}/analytics", headers=headers_alice)
    assert analytics_resp.status_code == 200
    assert analytics_resp.json()["total_commits"] == 7
    assert analytics_resp.json()["total_contributors"] == 2

    compare_resp = client.get(
        f"/api/repositories/{repo_id}/compare?base=v0.1.0&target=v1.0.0",
        headers=headers_alice,
    )
    assert compare_resp.status_code == 200
    cmp_data = compare_resp.json()
    assert cmp_data["commits_between_count"] == 6
    assert "services/billing" in cmp_data["added_modules"]
    assert len(cmp_data["dependency_changes"]) >= 3

    # Delete repository
    del_resp = client.delete(f"/api/repositories/{repo_id}", headers=headers_alice)
    assert del_resp.status_code == 204

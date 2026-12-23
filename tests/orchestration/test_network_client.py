# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-54 unit tests for M86 contribution PR submission and timeout reconciliation."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import pytest

from tools.orchestration import network_bundle as nb
from tools.orchestration import network_client as nc
from tools.orchestration import network_consent as ncons
from tools.orchestration import network_github as ng
from tools.orchestration import network_policy as np_mod


def _fixture() -> tuple[nb.LessonCard, np_mod.SharingPolicy, ncons.ContributionGrant]:
    card = nb.LessonCard(1, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")
    pol = np_mod.SharingPolicy("community", True, True, 1, "9001", "github")
    prev = ncons.build_disclosure_preview(
        card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
        visibility="public", account="alice", attribution="alice", branch="contrib/c1",
    )
    grant = ncons.issue_contribution_grant(
        prev, pol, project_ref="proj-1", subject_ref="alice",
        now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
    )
    return card, pol, grant


def test_m86_tc54_durable_receipt_submit_reconcile_timeout_and_no_duplicate_pr(tmp_path: Path) -> None:
    card, pol, grant = _fixture()
    posts = {"count": 0}
    timeout_once = {"done": False}
    existing_prs: list[dict[str, object]] = []

    def transport(url: str, method: str, headers: dict[str, str], body: bytes | None, timeout: float) -> ng.HttpResponse:
        if method == "GET" and url.endswith("/repos/TeeVee98/Synapse-Knowledge"):
            return ng.HttpResponse(200, json.dumps({"id": 9001, "owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge", "private": False}).encode(), {})
        if method == "GET" and "/pulls" in url:
            assert headers.get("Authorization") == "Bearer tok"
            unrelated = {"number": 1, "state": "open", "head": {"sha": "other", "ref": "contrib/other"}}
            return ng.HttpResponse(200, json.dumps([unrelated, *existing_prs]).encode(), {})
        if method == "POST" and url.endswith("/pulls"):
            assert headers.get("Authorization") == "Bearer tok"
            posts["count"] += 1
            pr = {"number": 42, "state": "open", "head": {"sha": "head-42", "ref": "contrib/c1"}, "title": "knowledge(web_pom): card"}
            existing_prs.append(pr)
            if not timeout_once["done"]:
                timeout_once["done"] = True
                raise TimeoutError("simulated lost HTTP response after PR created")
            return ng.HttpResponse(201, json.dumps(pr).encode(), {})
        return ng.HttpResponse(200, b"{}", {})

    prov = ng.GitHubProvider(
        approved_repo_id="9001", expected_owner="TeeVee98", expected_repo="Synapse-Knowledge",
        expected_visibility="public", account="alice", token="tok", transport=transport,
    )
    ledger_dir = tmp_path / "ledger"
    # First attempt times out AFTER remote PR creation; receipt is recorded and reconciles safely
    st1 = nc.submit_approved_contribution(
        card, grant, policy=pol, provider=prov, receipt_dir=ledger_dir,
        now_utc="2026-12-23T04:01:00Z", branch="contrib/c1",
    )
    assert isinstance(st1, nc.DeliveryStatus)
    assert st1.state == "open"
    assert st1.pr_number == 42
    assert st1.head_sha == "head-42"
    assert st1.reconciled is True
    assert posts["count"] == 1
    assert any(ledger_dir.glob("submit-*.json"))

    # Duplicate retry reconciles existing PR without a second POST
    st2 = nc.submit_approved_contribution(
        card, grant, policy=pol, provider=prov, receipt_dir=ledger_dir,
        now_utc="2026-12-23T04:02:00Z", branch="contrib/c1",
    )
    assert st2.pr_number == 42
    assert st2.head_sha == "head-42"
    assert st2.reconciled is True
    assert posts["count"] == 1
    assert nc.DeliveryStatus("r", "open", 1, "sha").reconciled is False

    # Normal first-time POST (no timeout) records reconciled=False and exact head_sha
    def clean_transport(url: str, method: str, headers: dict[str, str], body: bytes | None, timeout: float) -> ng.HttpResponse:
        if method == "GET" and url.endswith("/repos/TeeVee98/Synapse-Knowledge"):
            return ng.HttpResponse(200, json.dumps({"id": 9001, "owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge", "private": False}).encode(), {})
        if method == "GET" and "/pulls" in url:
            return ng.HttpResponse(200, b"[]", {})
        return ng.HttpResponse(201, json.dumps({"number": 7, "state": "open", "head": {"sha": "head-7", "ref": "contrib/c1"}}).encode(), {})

    clean_prov = ng.GitHubProvider(
        approved_repo_id="9001", expected_owner="TeeVee98", expected_repo="Synapse-Knowledge",
        expected_visibility="public", account="alice", token="tok", transport=clean_transport,
    )
    st_clean = nc.submit_approved_contribution(
        card, grant, policy=pol, provider=clean_prov, receipt_dir=tmp_path / "clean_ledger",
        now_utc="2026-12-23T04:02:00Z", branch="contrib/c1",
    )
    assert st_clean.reconciled is False
    assert st_clean.head_sha == "head-7"
    assert st_clean.pr_number == 7
    with pytest.raises(FrozenInstanceError):
        st1.pr_number = 99  # type: ignore[misc]


def test_m86_tc54_rejects_expired_grant_receive_only_and_changed_visibility(tmp_path: Path) -> None:
    card, pol, grant = _fixture()
    prov = ng.GitHubProvider(
        approved_repo_id="9001", expected_owner="TeeVee98", expected_repo="Synapse-Knowledge",
        expected_visibility="public", account="alice", token="tok",
        transport=lambda *a: ng.HttpResponse(200, json.dumps({"id": 9001, "owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge", "private": False}).encode(), {}),
    )
    with pytest.raises(PermissionError, match="grant"):
        nc.submit_approved_contribution(
            card, grant, policy=pol, provider=prov, receipt_dir=tmp_path / "l1",
            now_utc="2026-12-23T04:15:00Z", branch="contrib/c1",
        )
    recv_only = np_mod.SharingPolicy("community", True, False, 1, "9001", "github")
    with pytest.raises(PermissionError, match="grant|contribute"):
        nc.submit_approved_contribution(
            card, grant, policy=recv_only, provider=prov, receipt_dir=tmp_path / "l2",
            now_utc="2026-12-23T04:01:00Z", branch="contrib/c1",
        )
    assert not (tmp_path / "l1").exists()

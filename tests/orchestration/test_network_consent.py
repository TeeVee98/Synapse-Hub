# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-50 unit tests for M81 disclosure preview, ContributionGrant, and external receipt storage."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import pytest

from tools.orchestration import network_bundle as nb
from tools.orchestration import network_consent as nc
from tools.orchestration import network_policy as np_mod


def _card() -> nb.LessonCard:
    return nb.LessonCard(
        schema=1,
        domain="web_pom",
        trigger="after_list_refresh",
        check="repeat_permission_check",
        expected="forbidden_action_stays_denied",
        support_band="multiple",
    )


def _policy(mode: str = "community", *, contribute: bool = True, managed_disabled: bool = False) -> np_mod.SharingPolicy:
    return np_mod.SharingPolicy(
        mode=mode,
        receive=True,
        contribute=contribute,
        policy_epoch=3,
        audience_repo_id="repo-101",
        provider="github",
        managed_disabled=managed_disabled,
    )


def test_m81_tc50_preview_grant_authorize_and_external_receipt(tmp_path: Path) -> None:
    card = _card()
    pol = _policy()
    preview = nc.build_disclosure_preview(
        card,
        pol,
        repository_full_name="TeeVee98/Synapse-Knowledge",
        visibility="public",
        account="alice",
        attribution="alice <alice@users.noreply.github.com>",
        branch="contrib/card-1",
    )
    assert isinstance(preview, nc.DisclosurePreview)
    assert preview.canonical_json == nb.canonical_card_bytes(card).decode("utf-8")
    assert preview.endpoint_id == "repo-101"
    assert "public fork" in preview.visibility_warning.lower()
    assert "cannot guarantee erasure" in preview.persistence_notice.lower()
    assert preview.account == "alice"
    with pytest.raises(FrozenInstanceError):
        preview.account = "bob"  # type: ignore[misc]

    grant = nc.issue_contribution_grant(
        preview,
        pol,
        project_ref="proj-local-1",
        subject_ref="alice",
        now_utc="2026-12-23T04:00:00Z",
        interactive_confirmed=True,
    )
    assert isinstance(grant, nc.ContributionGrant)
    assert grant.digest == nb.card_digest(card)
    assert grant.policy_epoch == 3
    assert grant.expires_utc == "2026-12-23T04:10:00Z"
    assert nc.authorize_card(card, grant, "2026-12-23T04:05:00Z", used_digests=set(), policy=pol) is True
    with pytest.raises(FrozenInstanceError):
        grant.audience = "other"  # type: ignore[misc]

    # Store consent receipt outside repo root ONLY
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    outside_dir = tmp_path / "external_receipts"
    saved = nc.store_consent_receipt(grant, receipts_dir=outside_dir, repo_root=repo_root)
    assert saved.is_file()
    with pytest.raises(ValueError, match="outside"):
        nc.store_consent_receipt(grant, receipts_dir=repo_root / "inside", repo_root=repo_root)


def test_m81_tc50_denies_non_interactive_expired_replay_changed_fields_and_secrets() -> None:
    card = _card()
    pol = _policy()
    preview = nc.build_disclosure_preview(
        card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
        visibility="public", account="alice", attribution="alice", branch="contrib/card-1",
    )
    # Non-interactive confirmation refused (both explicit False and default)
    with pytest.raises(PermissionError, match="interactive"):
        nc.issue_contribution_grant(preview, pol, project_ref="p", subject_ref="alice", now_utc="2026-12-23T04:00:00Z")
    with pytest.raises(PermissionError, match="interactive"):
        nc.issue_contribution_grant(
            preview, pol, project_ref="p", subject_ref="alice",
            now_utc="2026-12-23T04:00:00Z", interactive_confirmed=False,
        )
    # Invalid ttl_seconds, empty preview field, invalid timestamp, and attribution secrets rejected
    with pytest.raises(ValueError, match="ttl_seconds"):
        nc.issue_contribution_grant(
            preview, pol, project_ref="p", subject_ref="alice",
            now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True, ttl_seconds=True,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="ttl_seconds"):
        nc.issue_contribution_grant(
            preview, pol, project_ref="p", subject_ref="alice",
            now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True, ttl_seconds=0,
        )
    with pytest.raises(ValueError, match="now_utc"):
        nc.issue_contribution_grant(
            preview, pol, project_ref="p", subject_ref="alice",
            now_utc="", interactive_confirmed=True,
        )
    with pytest.raises(ValueError, match="branch"):
        nc.build_disclosure_preview(
            card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
            visibility="public", account="alice", attribution="alice", branch="  ",
        )
    for bad_attr in ("CANARY_X", "CUSTOMER_DEMO_1", "sk-123", "ghp_123", "Bearer tok"):
        with pytest.raises(ValueError, match="protected"):
            nc.build_disclosure_preview(
                card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
                visibility="public", account="alice", attribution=bad_attr, branch="contrib/c",
            )
    # Receive-only cannot issue contribution grant
    with pytest.raises(PermissionError, match="contribute"):
        nc.issue_contribution_grant(
            preview, _policy(contribute=False), project_ref="p", subject_ref="alice",
            now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
        )
    # Managed policy disabled refuses
    with pytest.raises(PermissionError, match="contribute|disabled"):
        nc.issue_contribution_grant(
            preview, _policy(managed_disabled=True), project_ref="p", subject_ref="alice",
            now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
        )
    # Secret in metadata rejected
    with pytest.raises(ValueError, match="protected"):
        nc.build_disclosure_preview(
            card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
            visibility="public", account="CANARY_SECRET_1", attribution="alice", branch="contrib/card-1",
        )

    grant = nc.issue_contribution_grant(
        preview, pol, project_ref="p", subject_ref="alice",
        now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
    )
    # Expired grant denied
    assert nc.authorize_card(card, grant, "2026-12-23T04:10:01Z", policy=pol) is False
    # Replayed digest denied
    assert nc.authorize_card(card, grant, "2026-12-23T04:01:00Z", used_digests={grant.digest}, policy=pol) is False
    # Changed card bytes denied
    other_card = nb.LessonCard(
        schema=1, domain="api_contract", trigger="after_list_refresh",
        check="repeat_permission_check", expected="forbidden_action_stays_denied", support_band="single",
    )
    assert nc.authorize_card(other_card, grant, "2026-12-23T04:01:00Z", policy=pol) is False
    # Changed policy epoch denied
    new_pol = np_mod.SharingPolicy("community", True, True, 4, "repo-101", "github")
    assert nc.authorize_card(card, grant, "2026-12-23T04:01:00Z", policy=new_pol) is False
    # Changed account/visibility denied
    assert nc.authorize_card(card, grant, "2026-12-23T04:01:00Z", policy=pol, current_account="bob") is False
    assert nc.authorize_card(card, grant, "2026-12-23T04:01:00Z", policy=pol, current_visibility="private") is False


def test_w1_08_commit_message_sensitive_regex_and_endpoint_binding() -> None:
    """Positive, negative, boundary, and resilience checks for W1-08 (RC-073)."""
    card = _card()
    pol = _policy()

    # Benign attribution containing substring 'sk-' inside 'task-' must NOT be rejected
    preview = nc.build_disclosure_preview(
        card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
        visibility="public", account="alice", attribution="alice-task-1", branch="contrib/card-task",
    )
    assert preview.commit_message
    assert nb.card_digest(card)[:12] in preview.commit_message

    # Sensitive attribution like password= must be rejected
    with pytest.raises(ValueError, match="protected|secret|sensitive"):
        nc.build_disclosure_preview(
            card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
            visibility="public", account="alice", attribution="alice password=secret123", branch="contrib/c",
        )

    # Changed audience_repo_id vs grant.endpoint_id must fail authorization
    grant = nc.issue_contribution_grant(
        preview, pol, project_ref="p", subject_ref="alice",
        now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
    )
    other_repo_pol = np_mod.SharingPolicy("community", True, True, 3, "repo-999", "github")
    assert nc.authorize_card(card, grant, "2026-12-23T04:01:00Z", policy=pol) is True
    assert nc.authorize_card(card, grant, "2026-12-23T04:01:00Z", policy=other_repo_pol) is False


def _make_spy_provider():
    import json
    from tools.orchestration.network_github import GitHubBinding

    class _SpyProvider:
        expected_owner = "TeeVee98"
        expected_repo = "Synapse-Knowledge"

        def __init__(self) -> None:
            self.calls: list[tuple[str, str, int]] = []
            self.binding_calls = 0
            self.account_calls = 0

        def resolve_binding(self) -> GitHubBinding:
            self.binding_calls += 1
            return GitHubBinding("repo-101", "public", "alice", "TeeVee98", "Synapse-Knowledge")

        def resolve_authenticated_account(self) -> str:
            self.account_calls += 1
            return "alice"

        def request_bytes(self, url: str, *, method: str = "GET", body: bytes | None = None, send_auth: bool = False) -> bytes:
            self.calls.append((method, url, len(body or b"")))
            if url.endswith("/pulls?state=all"):
                return b"[]"
            if url.endswith("/forks"):
                return json.dumps({"owner": {"login": "alice"}}).encode("utf-8")
            if url.endswith("/git/ref/heads/main"):
                return json.dumps({"object": {"sha": "abc123"}}).encode("utf-8")
            if url.endswith("/git/refs") or "/contents/" in url:
                return b"{}"
            if url.endswith("/pulls") and method == "POST":
                return json.dumps({"state": "open", "number": 44, "head": {"sha": "def456"}}).encode("utf-8")
            return b"{}"

    return _SpyProvider()


def test_m44_positive_grant_check_and_guarded_submit(tmp_path: Path) -> None:
    """M44 positive: explicit grant authorizes exact redacted card and dispatches once."""
    from tools.orchestration import network_client as ncli

    card = _card()
    pol = _policy()
    preview = nc.build_disclosure_preview(
        card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
        visibility="public", account="alice", attribution="alice", branch="contrib/m44",
    )
    grant = nc.issue_contribution_grant(
        preview, pol, project_ref="proj-1", subject_ref="alice",
        now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
    )
    spy = _make_spy_provider()
    check, status = ncli.guarded_submit_contribution(
        card, grant, policy=pol, provider=spy, receipt_dir=tmp_path / "rcpt",
        now_utc="2026-12-23T04:05:00Z", branch="contrib/m44",
        candidate_sha="sha-44", evidence_digest="e" * 64,
        expected_destination="repo-101",
    )
    assert isinstance(check, nc.GrantCheck)
    with pytest.raises(FrozenInstanceError):
        check.authorized = False  # type: ignore[misc]
    assert check.authorized is True
    assert check.status == "authorized"
    assert check.candidate_sha == "sha-44"
    assert check.evidence_digest == "e" * 64
    assert check.card_digest == nb.card_digest(card)
    assert check.destination == "repo-101"
    assert status is not None
    assert status.pr_number == 44
    assert status.state == "open"
    assert len(spy.calls) > 0


def test_m44_negative_revoked_mutated_expired_wrong_dest_send_zero_bytes(tmp_path: Path) -> None:
    """M44 negative: revoked, mutated, expired, replayed, wrong-dest, and receive-only send zero bytes."""
    from tools.orchestration import network_client as ncli

    card = _card()
    pol = _policy()
    preview = nc.build_disclosure_preview(
        card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
        visibility="public", account="alice", attribution="alice", branch="contrib/m44",
    )
    grant = nc.issue_contribution_grant(
        preview, pol, project_ref="proj-1", subject_ref="alice",
        now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
    )
    mutated = nb.LessonCard(
        schema=1, domain="api_contract", trigger="after_list_refresh",
        check="repeat_permission_check", expected="forbidden_action_stays_denied", support_band="single",
    )
    cases = [
        ("revoked", card, grant, pol, "2026-12-23T04:05:00Z", "repo-101", None, {grant.digest}, None),
        ("replayed", card, grant, pol, "2026-12-23T04:05:00Z", "repo-101", {grant.digest}, None, None),
        ("digest_mismatch", mutated, grant, pol, "2026-12-23T04:05:00Z", "repo-101", None, None, None),
        ("expired", card, grant, pol, "2026-12-23T04:10:01Z", "repo-101", None, None, None),
        ("destination_mismatch", card, grant, pol, "2026-12-23T04:05:00Z", "repo-999", None, None, None),
        ("policy_denied", card, grant, _policy(contribute=False), "2026-12-23T04:05:00Z", "repo-101", None, None, None),
        ("policy_denied", card, grant, pol, "2026-12-23T04:05:00Z", "repo-101", None, None, "bob"),
        ("planned_write_mismatch", card, nc.ContributionGrant(**{**grant.__dict__, "planned_writes": ("knowledge/web_pom/other.json",)}), pol, "2026-12-23T04:05:00Z", "repo-101", None, None, None),
    ]
    for exp_status, c_arg, g_arg, p_arg, now_arg, dest_arg, used_arg, rev_arg, acct_arg in cases:
        spy = _make_spy_provider()
        check, status = ncli.guarded_submit_contribution(
            c_arg, g_arg, policy=p_arg, provider=spy, receipt_dir=tmp_path / "rcpt_neg",
            now_utc=now_arg, branch="contrib/m44",
            candidate_sha="sha-neg", evidence_digest="f" * 64,
            expected_destination=dest_arg,
            used_digests=used_arg, revoked_digests=rev_arg,
            current_account=acct_arg,
        )
        assert check.authorized is False, exp_status
        assert check.status == exp_status
        assert status is None
        assert spy.calls == []
        assert spy.binding_calls == 0
        assert spy.account_calls == 0


def test_m44_boundary_default_local_preview_and_exact_expiry(tmp_path: Path) -> None:
    """M44 boundary: missing grant defaults to local_preview_only; invalid/exact expiry handled."""
    from tools.orchestration import network_client as ncli

    card = _card()
    pol = _policy()
    spy = _make_spy_provider()
    chk_none, status_none = ncli.guarded_submit_contribution(
        card, None, policy=pol, provider=spy, receipt_dir=tmp_path / "rcpt_bnd",
        now_utc="2026-12-23T04:00:00Z", branch="contrib/m44",
        candidate_sha="sha-bnd", evidence_digest="0" * 64,
        expected_destination="repo-101",
    )
    assert chk_none.authorized is False
    assert chk_none.status == "local_preview_only"
    assert chk_none.reason == "no_explicit_grant"
    assert status_none is None
    assert spy.calls == []

    preview = nc.build_disclosure_preview(
        card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
        visibility="public", account="alice", attribution="alice", branch="contrib/m44",
    )
    grant = nc.issue_contribution_grant(
        preview, pol, project_ref="proj-1", subject_ref="alice",
        now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
    )
    # Invalid now_utc fails closed as expired
    bad_ts = nc.verify_contribution_grant(
        card, grant, policy=pol, now_utc="not-a-timestamp",
        candidate_sha="s", evidence_digest="d" * 64, expected_destination="repo-101",
    )
    assert bad_ts.authorized is False and bad_ts.status == "expired"
    # Exact expiry timestamp stays allowed (now_dt == exp_dt)
    at_exp = nc.verify_contribution_grant(
        card, grant, policy=pol, now_utc="2026-12-23T04:10:00Z",
        candidate_sha="s", evidence_digest="d" * 64, expected_destination="repo-101",
    )
    assert at_exp.authorized is True and at_exp.status == "authorized"
    # Independent receive-only stays allowed to receive while blocked from contributing
    ro_pol = _policy(contribute=False)
    assert np_mod.can_receive(ro_pol) is True
    assert np_mod.can_contribute(ro_pol) is False
    ro_chk = nc.verify_contribution_grant(
        card, grant, policy=ro_pol, now_utc="2026-12-23T04:05:00Z",
        candidate_sha="s", evidence_digest="d" * 64, expected_destination="repo-101",
    )
    assert ro_chk.authorized is False and ro_chk.status == "policy_denied"


def test_m44_resilience_offline_project_queries_own_lessons_and_visibility_mismatch(tmp_path: Path) -> None:
    """M44 resilience: offline project retains own lessons; visibility drift blocks send with zero bytes."""
    from tools.harness import experience_library as el
    from tools.orchestration import network_client as ncli

    card = _card()
    pol = _policy()
    preview = nc.build_disclosure_preview(
        card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
        visibility="public", account="alice", attribution="alice", branch="contrib/m44",
    )
    grant = nc.issue_contribution_grant(
        preview, pol, project_ref="proj-1", subject_ref="alice",
        now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
    )
    spy = _make_spy_provider()
    chk, st = ncli.guarded_submit_contribution(
        card, grant, policy=pol, provider=spy, receipt_dir=tmp_path / "rcpt_res",
        now_utc="2026-12-23T04:05:00Z", branch="contrib/m44",
        candidate_sha="sha-res", evidence_digest="1" * 64,
        expected_destination="repo-101",
        current_visibility="private",
    )
    assert chk.authorized is False and chk.status == "policy_denied"
    assert st is None and spy.calls == []

    # Offline private project queries local ExperienceLibrary without network access
    priv_pol = np_mod.resolve_sharing_policy(None)
    assert np_mod.can_contribute(priv_pol) is False
    lib = el.ExperienceLibrary(tmp_path / "offline_lib", loop_mode="agg")
    assert lib.network_refs_count() == 0
    assert lib.retain(10) == ()

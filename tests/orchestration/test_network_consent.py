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

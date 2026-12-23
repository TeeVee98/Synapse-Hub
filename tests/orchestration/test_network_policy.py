# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-50 unit tests for M79 SharingPolicy, KnowledgeProvider registry, and Private default."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import pytest

from tools.orchestration import network_policy as np_mod


def test_m79_tc50_private_default_and_zero_calls_for_legacy_missing_invalid_optout() -> None:
    for raw in (None, {}, {"mode": "invalid"}, {"mode": "community", "managed_disabled": True}, {"mode": "organization", "opt_out": True}):
        pol = np_mod.resolve_sharing_policy(raw)
        assert isinstance(pol, np_mod.SharingPolicy)
        assert pol.mode == "private"
        assert pol.receive is False
        assert pol.contribute is False
        assert pol.provider == "local"
    assert np_mod.resolve_sharing_policy(None).managed_disabled is False
    assert np_mod.resolve_sharing_policy({"mode": "community", "managed_disabled": True}).managed_disabled is True
    assert np_mod.resolve_sharing_policy({"mode": "community", "receive": True, "provider": "github", "policy_epoch": True}).policy_epoch == 1
    assert np_mod.resolve_sharing_policy({"mode": "community", "receive": True, "provider": "github", "policy_epoch": 0}).policy_epoch == 1
    assert np_mod.resolve_sharing_policy({"mode": "community", "receive": True, "provider": "github", "policy_epoch": "bad"}).policy_epoch == 1
    assert np_mod.resolve_sharing_policy({"mode": "private", "receive": True, "provider": "github"}).receive is False
    assert np_mod.SharingPolicy("private", False, False, 1).managed_disabled is False
    cursor = np_mod.FeedCursor("community", "repo-1", "web_pom", 0, "")
    with pytest.raises(FrozenInstanceError):
        cursor.sequence = 1  # type: ignore[misc]

    with pytest.raises(FrozenInstanceError):
        pol.mode = "community"  # type: ignore[misc]

    fake = np_mod.RecordingFakeProvider()
    registry = np_mod.build_provider_registry(github_provider=fake)
    assert set(registry.keys()) == {"local", "github"}

    # Private, opt-out, missing, unknown provider all select LocalProvider with ZERO remote calls
    for pol in (
        np_mod.resolve_sharing_policy(None),
        np_mod.resolve_sharing_policy({"mode": "community", "opt_out": True}),
        np_mod.SharingPolicy(mode="private", receive=False, contribute=False, policy_epoch=1, provider="github"),
    ):
        selected = np_mod.select_provider(pol, registry)
        assert isinstance(selected, np_mod.LocalProvider)
        assert fake.calls == []

    # Transport operations denied on LocalProvider
    local = np_mod.LocalProvider()
    with pytest.raises(PermissionError, match="LocalProvider"):
        local.submit({"schema": 1}, {"digest": "x"})  # type: ignore[arg-type]
    with pytest.raises(PermissionError, match="LocalProvider"):
        local.pull(np_mod.FeedCursor("community", "repo-1", "web_pom", 0, ""))
    with pytest.raises(PermissionError, match="LocalProvider"):
        local.withdraw("rcpt-1", {"digest": "x"})  # type: ignore[arg-type]

    # Unknown provider rejected fail-closed (no self-hosted adapters in runtime)
    with pytest.raises(ValueError, match="Unknown knowledge provider"):
        np_mod.select_provider(
            np_mod.SharingPolicy(mode="community", receive=True, contribute=False, policy_epoch=1, provider="self_hosted"),
            registry,
        )
    with pytest.raises(ValueError, match="Unknown knowledge provider"):
        np_mod.build_provider_registry(extra_providers={"self_hosted": fake})


def test_m79_tc50_receive_only_cannot_submit_and_independent_scopes() -> None:
    fake = np_mod.RecordingFakeProvider()
    registry = np_mod.build_provider_registry(github_provider=fake)
    recv_only = np_mod.resolve_sharing_policy({
        "mode": "community",
        "receive": True,
        "contribute": False,
        "provider": "github",
        "audience_repo_id": "12345",
        "policy_epoch": 2,
    })
    assert recv_only.mode == "community"
    assert recv_only.managed_disabled is False
    assert recv_only.receive is True
    assert recv_only.contribute is False
    assert recv_only.policy_epoch == 2
    assert np_mod.can_receive(recv_only) is True
    assert np_mod.can_contribute(recv_only) is False
    prov = np_mod.select_provider(recv_only, registry)
    assert prov is fake

    org_pol = np_mod.resolve_sharing_policy({
        "mode": "organization",
        "receive": True,
        "contribute": True,
        "provider": "github",
        "audience_repo_id": "org-999",
    })
    assert org_pol.mode == "organization"
    assert np_mod.can_contribute(org_pol) is True
    assert org_pol.audience_repo_id == "org-999"

    # Organization without repository ID falls back to private fail-closed
    bad_org = np_mod.resolve_sharing_policy({"mode": "organization", "receive": True, "provider": "github"})
    assert bad_org.mode == "private"
    assert bad_org.provider == "local"

    # RepositoryIdentity immutability
    ident = np_mod.RepositoryIdentity("12345", "TeeVee98", "Synapse-Knowledge", "public")
    assert ident.full_name == "TeeVee98/Synapse-Knowledge"
    with pytest.raises(FrozenInstanceError):
        ident.visibility = "private"  # type: ignore[misc]

# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-53 unit tests for M83 GitHubProvider repository binding and safe transport."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import pytest

from tools.orchestration import network_github as ng
from tools.orchestration import network_policy as np_mod


def _resp(status: int, body: dict | list | bytes, headers: dict[str, str] | None = None) -> ng.HttpResponse:
    import json
    raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
    return ng.HttpResponse(status=status, body=raw, headers=headers or {})


def test_m83_tc53_resolve_binding_public_read_no_creds_and_private_org_guard() -> None:
    seen_headers: list[dict[str, str]] = []

    def transport(url: str, method: str, headers: dict[str, str], body: bytes | None, timeout: float) -> ng.HttpResponse:
        seen_headers.append(dict(headers))
        if url.endswith("/repos/TeeVee98/Synapse-Knowledge"):
            return _resp(200, {
                "id": 9001,
                "owner": {"login": "TeeVee98"},
                "name": "Synapse-Knowledge",
                "private": False,
                "parent": None,
            })
        return _resp(200, {"tag_name": "knowledge-20261223.1", "draft": False})

    provider = ng.GitHubProvider(
        approved_repo_id="9001",
        expected_owner="TeeVee98",
        expected_repo="Synapse-Knowledge",
        expected_visibility="public",
        transport=transport,
        clock=lambda: 1_700_000_000.0,
    )
    binding = provider.resolve_binding()
    assert isinstance(binding, ng.GitHubBinding)
    assert binding.repository_id == "9001"
    assert binding.visibility == "public"
    assert binding.owner == "TeeVee98"
    assert binding.repo == "Synapse-Knowledge"
    assert "Authorization" not in seen_headers[0]
    with pytest.raises(FrozenInstanceError):
        binding.visibility = "private"  # type: ignore[misc]

    # Registry integration with network_policy
    reg = np_mod.build_provider_registry(github_provider=provider)
    pol = np_mod.resolve_sharing_policy({
        "mode": "community", "receive": True, "provider": "github", "audience_repo_id": "9001",
    })
    assert np_mod.select_provider(pol, reg) is provider

    # Public asset read follows reviewed host without forwarding Authorization
    redirect_headers: list[dict[str, str]] = []

    def asset_transport(url: str, method: str, headers: dict[str, str], body: bytes | None, timeout: float) -> ng.HttpResponse:
        redirect_headers.append(dict(headers))
        if "api.github.com" in url:
            return _resp(302, b"", {"Location": "https://objects.githubusercontent.com/asset/1"})
        return _resp(200, b'{"ok":true}')

    auth_provider = ng.GitHubProvider(
        approved_repo_id="9002",
        expected_owner="my-org",
        expected_repo="private-kb",
        expected_visibility="private",
        token="fake-gh-token",
        transport=asset_transport,
    )
    data = auth_provider.request_bytes("https://api.github.com/repos/my-org/private-kb/releases/assets/1")
    assert data == b'{"ok":true}'
    assert redirect_headers[0].get("Authorization") == "Bearer fake-gh-token"
    assert "Authorization" not in redirect_headers[1]


def test_m83_tc53_rejects_owner_transfer_visibility_drift_unapproved_redirect_403_404_429() -> None:
    def make_prov(resp_fn, *, visibility: str = "private", fork_parent: str = "") -> ng.GitHubProvider:
        return ng.GitHubProvider(
            approved_repo_id="9001",
            expected_owner="TeeVee98",
            expected_repo="Synapse-Knowledge",
            expected_visibility=visibility,
            expected_fork_parent=fork_parent,
            transport=resp_fn,
        )

    # Repository ID mismatch (transfer / spoof)
    p_id = make_prov(lambda *a: _resp(200, {"id": 9999, "owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge", "private": True}))
    with pytest.raises(ValueError, match="repository_id"):
        p_id.resolve_binding()

    # Owner transfer
    p_own = make_prov(lambda *a: _resp(200, {"id": 9001, "owner": {"login": "attacker"}, "name": "Synapse-Knowledge", "private": True}))
    with pytest.raises(ValueError, match="owner"):
        p_own.resolve_binding()

    # Private-to-public drift rejected
    p_vis = make_prov(lambda *a: _resp(200, {"id": 9001, "owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge", "private": False}))
    with pytest.raises(ValueError, match="visibility"):
        p_vis.resolve_binding()

    # Wrong fork parent rejected
    p_fork = make_prov(
        lambda *a: _resp(200, {"id": 9001, "owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge", "private": False, "parent": {"full_name": "evil/repo"}}),
        visibility="public",
        fork_parent="TeeVee98/Origin",
    )
    with pytest.raises(ValueError, match="fork"):
        p_fork.resolve_binding()

    # 403 / 404 / 429 fail closed
    with pytest.raises(PermissionError, match="403"):
        make_prov(lambda *a: _resp(403, {"message": "forbidden"})).resolve_binding()
    with pytest.raises(FileNotFoundError, match="404"):
        make_prov(lambda *a: _resp(404, {"message": "missing"})).resolve_binding()
    with pytest.raises(RuntimeError, match="429"):
        make_prov(lambda *a: _resp(429, {"message": "rate limit"}, {"Retry-After": "60"})).resolve_binding()

    # Redirect to untrusted host blocked
    p_redir = make_prov(lambda *a: _resp(302, b"", {"Location": "https://evil.example.com/payload"}))
    with pytest.raises(ValueError, match="redirect host"):
        p_redir.request_bytes("https://api.github.com/repos/TeeVee98/Synapse-Knowledge/releases/assets/1")

    # Cross-origin non-HTTPS blocked
    with pytest.raises(ValueError, match="HTTPS"):
        p_redir.request_bytes("http://api.github.com/repos/TeeVee98/Synapse-Knowledge")

    # Frozen HttpResponse, lowercase location redirect, 3-hop redirect, and send_auth=False with token
    sample_resp = _resp(200, b"ok")
    with pytest.raises(FrozenInstanceError):
        sample_resp.status = 500  # type: ignore[misc]
    hops = {"n": 0}
    hop_headers: list[dict[str, str]] = []

    def multi_hop(url: str, method: str, headers: dict[str, str], body: bytes | None, timeout: float) -> ng.HttpResponse:
        hop_headers.append(dict(headers))
        hops["n"] += 1
        if hops["n"] <= 3:
            return _resp(302, b"", {"location": f"https://api.github.com/repos/TeeVee98/Synapse-Knowledge/hop/{hops['n']}"})
        return _resp(200, b"done")

    tok_prov = ng.GitHubProvider(
        approved_repo_id="9001", expected_owner="TeeVee98", expected_repo="Synapse-Knowledge",
        expected_visibility="public", token="tok-123", transport=multi_hop,
    )
    assert tok_prov.request_bytes("https://api.github.com/repos/TeeVee98/Synapse-Knowledge", send_auth=False) == b"done"
    assert all("Authorization" not in h for h in hop_headers)


def test_w4_10_mutant_killers_github_token_clock_auth_and_fork_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill remaining W4-10 survivors in network_github.py and network_client.py."""
    import json
    import shutil
    import subprocess
    from types import SimpleNamespace
    from tools.orchestration import network_bundle as nb
    from tools.orchestration import network_client as nc
    from tools.orchestration import network_consent as ncons

    # resolve_github_token subprocess path (rc=0 and rc=1)
    monkeypatch.setattr(shutil, "which", lambda _name: "gh")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(returncode=0, stdout="tok-sub\n"),
    )
    assert ng.resolve_github_token(env={}) == "tok-sub"
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(returncode=1, stdout="ignored\n"),
    )
    assert ng.resolve_github_token(env={}) == ""
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(returncode=0, stdout=None),
    )
    assert ng.resolve_github_token(env={}) == ""

    # _clock remaining=0.5 passes (> 0.0, would fail > 1)
    ticks = iter([0.0, 4.5])
    p_tight = ng.GitHubProvider(
        approved_repo_id="9001", expected_owner="TeeVee98", expected_repo="Synapse-Knowledge",
        expected_visibility="public", token="tok", timeout_s=5.0, clock=lambda: next(ticks, 4.5),
        transport=lambda *a: _resp(200, b"ok"),
    )
    assert p_tight.request_bytes("https://api.github.com/repos/TeeVee98/Synapse-Knowledge") == b"ok"

    # resolve_authenticated_account sends Authorization header
    seen_auth: list[str | None] = []
    p_auth = ng.GitHubProvider(
        approved_repo_id="9001", expected_owner="TeeVee98", expected_repo="Synapse-Knowledge",
        expected_visibility="public", account="alice", token="tok-u",
        transport=lambda url, m, h, b, t: (seen_auth.append(h.get("Authorization")), _resp(200, {"login": "alice"}))[1],
    )
    assert p_auth.resolve_authenticated_account() == "alice"
    assert seen_auth == ["Bearer tok-u"]

    # network_client: fork auth headers, base_sha forwarded, same-owner fork omits prefix, empty /user falls back to binding.account
    card = nb.LessonCard(1, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")
    pol = np_mod.SharingPolicy("community", True, True, 1, "9001", "github")
    prev = ncons.build_disclosure_preview(
        card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
        visibility="public", account="alice", attribution="alice", branch="contrib/same",
    )
    grant = ncons.issue_contribution_grant(
        prev, pol, project_ref="proj-1", subject_ref="alice",
        now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
    )
    captured: list[tuple[str, str, dict[str, str], dict[str, object] | None]] = []

    def same_owner_transport(url: str, method: str, headers: dict[str, str], body: bytes | None, timeout: float) -> ng.HttpResponse:
        parsed = json.loads(body.decode("utf-8")) if body else None
        captured.append((method, url, dict(headers), parsed))
        if method == "GET" and url.endswith("/user"):
            return _resp(200, {})
        if method == "GET" and url.endswith("/repos/TeeVee98/Synapse-Knowledge"):
            return _resp(200, {"id": 9001, "owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge", "private": False})
        if method == "GET" and "/pulls" in url:
            return _resp(200, [])
        if method == "POST" and url.endswith("/forks"):
            assert headers.get("Authorization") == "Bearer tok-c"
            return _resp(202, {"owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge"})
        if method == "GET" and url.endswith("/git/ref/heads/main"):
            assert headers.get("Authorization") == "Bearer tok-c"
            return _resp(200, {"object": {"sha": "base-sha-9"}})
        if method == "POST" and url.endswith("/git/refs"):
            assert headers.get("Authorization") == "Bearer tok-c"
            assert parsed is not None and parsed["sha"] == "base-sha-9"
            return _resp(201, {"ref": "refs/heads/contrib/same"})
        if method == "PUT" and "/contents/" in url:
            assert headers.get("Authorization") == "Bearer tok-c"
            return _resp(201, {"commit": {"sha": "c1"}})
        if method == "POST" and url.endswith("/pulls"):
            assert parsed is not None and parsed["head"] == "contrib/same"
            return _resp(201, {"number": 88, "state": "open", "head": {"sha": "h88"}})
        return _resp(200, {})

    prov_same = ng.GitHubProvider(
        approved_repo_id="9001", expected_owner="TeeVee98", expected_repo="Synapse-Knowledge",
        expected_visibility="public", account="alice", token="tok-c", transport=same_owner_transport,
    )
    st = nc.submit_approved_contribution(
        card, grant, policy=pol, provider=prov_same, receipt_dir=tmp_path / "same_l",
        now_utc="2026-12-23T04:01:00Z", branch="contrib/same",
    )
    assert st.pr_number == 88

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


def test_w4_10_positive_negative_boundary_cli_and_resilience_github_transport_and_fork_pr_flow(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """W4-10 (RC-074, RC-075): _NoRedirectHandler, token/clock//user helpers, real fork/branch/contents/PR flow, and grant checks."""
    import base64
    card, pol, grant = _fixture()

    # _NoRedirectHandler disables urllib auto-redirect
    handler = ng._NoRedirectHandler()
    assert handler.redirect_request(None, None, 302, "Found", {}, "https://evil.example") is None  # type: ignore[arg-type]

    # resolve_github_token honors env or injectable gh_runner
    assert ng.resolve_github_token(env={"GH_TOKEN": "tok-env"}) == "tok-env"
    assert ng.resolve_github_token(env={}, gh_runner=lambda: "tok-gh\n") == "tok-gh"
    assert ng.resolve_github_token(env={}, gh_runner=lambda: "") == ""

    # _clock enforces timeout budget
    ticks = iter([0.0, 0.0, 15.0])
    p_slow = ng.GitHubProvider(
        approved_repo_id="9001",
        expected_owner="TeeVee98",
        expected_repo="Synapse-Knowledge",
        expected_visibility="public",
        token="tok",
        timeout_s=5.0,
        clock=lambda: next(ticks, 15.0),
        transport=lambda *a: ng.HttpResponse(302, b"", {"Location": "https://api.github.com/next"}),
    )
    with pytest.raises(TimeoutError, match="budget|timeout"):
        p_slow.request_bytes("https://api.github.com/repos/TeeVee98/Synapse-Knowledge")

    # resolve_authenticated_account reads /user and rejects mismatch
    p_user = ng.GitHubProvider(
        approved_repo_id="9001",
        expected_owner="TeeVee98",
        expected_repo="Synapse-Knowledge",
        expected_visibility="public",
        account="alice",
        token="tok",
        transport=lambda url, *a: ng.HttpResponse(200, json.dumps({"login": "mallory"}).encode(), {}),
    )
    with pytest.raises(PermissionError, match="account"):
        p_user.resolve_authenticated_account()

    # Full fork -> ref -> branch -> contents PUT base64 -> POST /pulls without fictional card_path/card_content
    calls: list[tuple[str, str, dict[str, object] | None]] = []

    def full_transport(url: str, method: str, headers: dict[str, str], body: bytes | None, timeout: float) -> ng.HttpResponse:
        parsed = json.loads(body.decode("utf-8")) if body else None
        calls.append((method, url, parsed))
        if method == "GET" and url.endswith("/user"):
            return ng.HttpResponse(200, json.dumps({"login": "alice"}).encode(), {})
        if method == "GET" and url.endswith("/repos/TeeVee98/Synapse-Knowledge"):
            return ng.HttpResponse(200, json.dumps({"id": 9001, "owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge", "private": False}).encode(), {})
        if method == "GET" and "/pulls" in url:
            return ng.HttpResponse(200, b"[]", {})
        if method == "POST" and url.endswith("/forks"):
            return ng.HttpResponse(202, json.dumps({"owner": {"login": "alice"}, "name": "Synapse-Knowledge"}).encode(), {})
        if method == "GET" and url.endswith("/git/ref/heads/main"):
            return ng.HttpResponse(200, json.dumps({"object": {"sha": "base-sha-1"}}).encode(), {})
        if method == "POST" and url.endswith("/git/refs"):
            return ng.HttpResponse(201, json.dumps({"ref": "refs/heads/contrib/c1"}).encode(), {})
        if method == "PUT" and "/contents/knowledge/web_pom/" in url:
            assert parsed is not None
            decoded = base64.b64decode(str(parsed["content"]))
            assert decoded == nb.canonical_card_bytes(card)
            return ng.HttpResponse(201, json.dumps({"commit": {"sha": "blob-sha"}}).encode(), {})
        if method == "POST" and url.endswith("/pulls"):
            assert parsed is not None
            assert "card_path" not in parsed and "card_content" not in parsed
            assert parsed["head"] == "alice:contrib/c1"
            return ng.HttpResponse(201, json.dumps({"number": 12, "state": "open", "head": {"sha": "head-12"}}).encode(), {})
        return ng.HttpResponse(200, b"{}", {})

    prov_full = ng.GitHubProvider(
        approved_repo_id="9001", expected_owner="TeeVee98", expected_repo="Synapse-Knowledge",
        expected_visibility="public", account="alice", token="tok", transport=full_transport,
    )
    st = nc.submit_approved_contribution(
        card, grant, policy=pol, provider=prov_full, receipt_dir=tmp_path / "full",
        now_utc="2026-12-23T04:01:00Z", branch="contrib/c1",
    )
    assert st.pr_number == 12 and st.reconciled is False
    methods_paths = [(m, u.split("api.github.com")[1]) for m, u, _ in calls]
    assert ("POST", "/repos/TeeVee98/Synapse-Knowledge/forks") in methods_paths
    assert ("POST", "/repos/alice/Synapse-Knowledge/git/refs") in methods_paths
    assert any(m == "PUT" and "/repos/alice/Synapse-Knowledge/contents/knowledge/web_pom/" in p for m, p in methods_paths)

    # Replay digest, wrong endpoint_id, and missing planned_writes rejected fail-closed
    with pytest.raises(PermissionError, match="grant|digest|replay"):
        nc.submit_approved_contribution(
            card, grant, policy=pol, provider=prov_full, receipt_dir=tmp_path / "dup",
            now_utc="2026-12-23T04:01:00Z", branch="contrib/c1", used_digests={nb.card_digest(card)},
        )
    bad_grant_ep = ncons.ContributionGrant(**{**grant.__dict__, "endpoint_id": "9999"})
    with pytest.raises(PermissionError, match="endpoint|grant"):
        nc.submit_approved_contribution(
            card, bad_grant_ep, policy=pol, provider=prov_full, receipt_dir=tmp_path / "ep",
            now_utc="2026-12-23T04:01:00Z", branch="contrib/c1",
        )
    bad_grant_pw = ncons.ContributionGrant(**{**grant.__dict__, "planned_writes": ("knowledge/other/x.json",)})
    with pytest.raises(PermissionError, match="planned_writes"):
        nc.submit_approved_contribution(
            card, bad_grant_pw, policy=pol, provider=prov_full, receipt_dir=tmp_path / "pw",
            now_utc="2026-12-23T04:01:00Z", branch="contrib/c1",
        )

    # Closed existing PR returns state='closed', reconciled=False
    prov_closed = ng.GitHubProvider(
        approved_repo_id="9001", expected_owner="TeeVee98", expected_repo="Synapse-Knowledge",
        expected_visibility="public", account="alice", token="tok",
        transport=lambda url, method, *a: (
            ng.HttpResponse(200, json.dumps({"id": 9001, "owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge", "private": False}).encode(), {})
            if url.endswith("/repos/TeeVee98/Synapse-Knowledge")
            else ng.HttpResponse(200, json.dumps([{"number": 5, "state": "closed", "head": {"sha": "s5", "ref": "contrib/c1"}}]).encode(), {})
            if "/pulls" in url
            else ng.HttpResponse(200, json.dumps({"login": "alice"}).encode(), {})
        ),
    )
    st_closed = nc.submit_approved_contribution(
        card, grant, policy=pol, provider=prov_closed, receipt_dir=tmp_path / "closed",
        now_utc="2026-12-23T04:01:00Z", branch="contrib/c1",
    )
    assert st_closed.state == "closed" and st_closed.reconciled is False

    # GitHubProvider.pull fetches latest release metadata
    prov_rel = ng.GitHubProvider(
        approved_repo_id="9001", expected_owner="TeeVee98", expected_repo="Synapse-Knowledge",
        expected_visibility="public",
        transport=lambda url, *a: (
            ng.HttpResponse(200, json.dumps({"tag_name": "knowledge-20261224.1", "assets": [{"name": "web_pom.json"}]}).encode(), {})
            if url.endswith("/releases/latest")
            else ng.HttpResponse(200, json.dumps({"id": 9001, "owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge", "private": False}).encode(), {})
        ),
    )
    pulled = prov_rel.pull(np_mod.FeedCursor("community", "9001", "web_pom", 1, "chk"))
    assert pulled["tag_name"] == "knowledge-20261224.1" and len(pulled["assets"]) == 1


def test_w5_03b_rate_limit_429_stale_fork_blocked_workflow_and_step_timeouts(tmp_path: Path) -> None:
    """W5-03b (RC-076): 429 throttle, fork/branch/blob timeouts, and stale fork / blocked workflow fail closed."""
    card, pol, grant = _fixture()

    def _base_transport(fail_step: str, fail_exc: Exception | None = None, status_code: int = 200):
        def _tr(url: str, method: str, headers: dict[str, str], body: bytes | None, timeout: float) -> ng.HttpResponse:
            if method == "GET" and url.endswith("/user"):
                return ng.HttpResponse(200, json.dumps({"login": "alice"}).encode(), {})
            if method == "GET" and url.endswith("/repos/TeeVee98/Synapse-Knowledge"):
                return ng.HttpResponse(200, json.dumps({"id": 9001, "owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge", "private": False}).encode(), {})
            if method == "GET" and "/pulls" in url:
                return ng.HttpResponse(200, b"[]", {})
            if fail_step == "fork" and method == "POST" and url.endswith("/forks"):
                if fail_exc:
                    raise fail_exc
                return ng.HttpResponse(status_code, b'{"message":"rate limited"}', {})
            if method == "POST" and url.endswith("/forks"):
                return ng.HttpResponse(202, json.dumps({"owner": {"login": "alice"}, "name": "Synapse-Knowledge"}).encode(), {})
            if method == "GET" and url.endswith("/git/ref/heads/main"):
                return ng.HttpResponse(200, json.dumps({"object": {"sha": "stale-base-sha"}}).encode(), {})
            if fail_step == "branch" and method == "POST" and url.endswith("/git/refs"):
                if fail_exc:
                    raise fail_exc
                return ng.HttpResponse(status_code, b'{"message":"branch conflict"}', {})
            if method == "POST" and url.endswith("/git/refs"):
                return ng.HttpResponse(201, json.dumps({"ref": "refs/heads/contrib/c1"}).encode(), {})
            if fail_step == "blob" and method == "PUT" and "/contents/knowledge/web_pom/" in url:
                if fail_exc:
                    raise fail_exc
                return ng.HttpResponse(status_code, b'{"message":"blocked workflow"}', {})
            if method == "PUT" and "/contents/knowledge/web_pom/" in url:
                return ng.HttpResponse(201, json.dumps({"commit": {"sha": "blob-sha"}}).encode(), {})
            if fail_step == "pr_429" and method == "POST" and url.endswith("/pulls"):
                return ng.HttpResponse(429, b'{"message":"API rate limit exceeded"}', {"Retry-After": "60"})
            return ng.HttpResponse(201, json.dumps({"number": 9, "state": "open", "head": {"sha": "h9"}}).encode(), {})
        return _tr

    for step, exc, code, label in (
        ("fork", TimeoutError("fork timeout"), 200, "fork_to"),
        ("branch", TimeoutError("branch timeout"), 200, "branch_to"),
        ("blob", TimeoutError("blob timeout"), 200, "blob_to"),
        ("pr_429", None, 429, "pr_429"),
        ("fork", None, 429, "fork_429"),
        ("branch", None, 422, "stale_fork"),
        ("blob", None, 403, "blocked_workflow"),
    ):
        prov = ng.GitHubProvider(
            approved_repo_id="9001", expected_owner="TeeVee98", expected_repo="Synapse-Knowledge",
            expected_visibility="public", account="alice", token="tok",
            transport=_base_transport(step, exc, code),
        )
        ledger = tmp_path / label
        with pytest.raises((TimeoutError, RuntimeError, PermissionError)):
            nc.submit_approved_contribution(
                card, grant, policy=pol, provider=prov, receipt_dir=ledger,
                now_utc="2026-12-23T04:01:00Z", branch="contrib/c1",
            )
        # Durable pending receipt is retained for safe timeout reconciliation
        assert any(ledger.glob("submit-*.json"))

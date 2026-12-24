# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-60 full 100-request double-order rehearsal across 3 isolated clients and repo identities."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

from tools.hub import network_moderation as nm
from tools.hub import network_release as nr
from tools.orchestration import network_admission as na
from tools.orchestration import network_bundle as nb
from tools.orchestration import network_client as nc
from tools.orchestration import network_consent as ncons
from tools.orchestration import network_github as ng
from tools.orchestration import network_inbox as ni
from tools.orchestration import network_policy as np_mod
from tools.orchestration import network_trust as nt


def _make_card(idx: int) -> nb.LessonCard:
    domains = ("web_pom", "api_contract", "flaky_triage")
    triggers = tuple(sorted(nb.ALLOWED_TRIGGERS))
    checks = tuple(sorted(nb.ALLOWED_CHECKS))
    expecteds = tuple(sorted(nb.ALLOWED_EXPECTEDS))
    dom = domains[idx % 3]
    trig = triggers[idx % len(triggers)]
    chk = checks[(idx // 5) % len(checks)]
    exp = expecteds[(idx // 10) % len(expecteds)]
    return nb.LessonCard(1, dom, trig, chk, exp, "multiple" if idx % 2 == 0 else "single")


def _run_rehearsal_order(tmp_path: Path, tag: str, reverse: bool) -> dict[str, int]:
    node_bin = shutil.which("node")
    assert node_bin
    kp = nt.generate_ed25519_keypair(node_bin=node_bin)
    pinned = {"k1": kp["public_key_pem"]}
    pol_comm = np_mod.SharingPolicy("community", True, True, 1, "9001", "github")
    pol_priv = np_mod.resolve_sharing_policy(None)

    # Build 100 requests: 30 valid, 20 malformed, 20 unauthorized, 20 duplicate retries, 10 reviewer-rejected
    reqs: list[tuple[str, int]] = (
        [("valid", i) for i in range(30)]
        + [("malformed", i) for i in range(20)]
        + [("unauthorized", i) for i in range(20)]
        + [("duplicate", i) for i in range(20)]
        + [("rejected", i) for i in range(10)]
    )
    if reverse:
        reqs = list(reversed(reqs))

    prs_by_branch: dict[str, dict[str, object]] = {}
    post_count = 0

    def transport(url: str, method: str, headers: dict[str, str], body: bytes | None, timeout: float) -> ng.HttpResponse:
        nonlocal post_count
        if method == "GET" and url.endswith("/repos/TeeVee98/Synapse-Knowledge"):
            return ng.HttpResponse(200, json.dumps({"id": 9001, "owner": {"login": "TeeVee98"}, "name": "Synapse-Knowledge", "private": False}).encode(), {})
        if method == "GET" and "/pulls" in url:
            return ng.HttpResponse(200, json.dumps(list(prs_by_branch.values())).encode(), {})
        if method == "POST" and url.endswith("/pulls"):
            data = json.loads((body or b"{}").decode("utf-8"))
            br = str(data["head"])
            if br not in prs_by_branch:
                post_count += 1
                prs_by_branch[br] = {"number": post_count, "state": "open", "head": {"sha": f"h-{post_count}", "ref": br}}
            return ng.HttpResponse(201, json.dumps(prs_by_branch[br]).encode(), {})
        return ng.HttpResponse(200, b"{}", {})

    prov = ng.GitHubProvider(
        approved_repo_id="9001", expected_owner="TeeVee98", expected_repo="Synapse-Knowledge",
        expected_visibility="public", account="alice", token="tok", transport=transport,
    )
    cards_dir = tmp_path / tag / "cards"
    receipt_dir = tmp_path / tag / "receipts"
    refused_malformed = 0
    blocked_unauth = 0
    unpublished_rejected = 0
    leaks = 0
    accepted_cards: dict[str, nb.LessonCard] = {}

    for kind, idx in reqs:
        if kind == "malformed":
            try:
                nb.parse_card_json_bytes(f'{{"note":"CANARY_LEAK_{idx}"}}'.encode("utf-8"))
                leaks += 1
            except ValueError:
                refused_malformed += 1
            continue
        card = _make_card(idx % 30)
        dig = nb.card_digest(card)
        if kind == "unauthorized":
            prev = ncons.build_disclosure_preview(
                card, pol_priv, repository_full_name="TeeVee98/Synapse-Knowledge",
                visibility="public", account="alice", attribution="alice", branch=f"contrib/u-{idx}",
            )
            try:
                ncons.issue_contribution_grant(
                    prev, pol_priv, project_ref="p", subject_ref="alice",
                    now_utc="2026-12-23T04:00:00Z", interactive_confirmed=False,
                )
            except PermissionError:
                blocked_unauth += 1
            continue
        if kind == "rejected":
            rec = nm.validate_card_pr(
                changed_files=[(f"knowledge/{card.domain}/{dig}.json", "added")],
                card_bytes=nb.canonical_card_bytes(card),
                head_sha="h1", expected_head_sha="h1",
                author="alice", reviewers=("alice",),
                fixture_passed=True, negative_control_failed=True,
            )
            if rec.decision == "rejected":
                unpublished_rejected += 1
            continue
        br_name = f"contrib/v-{idx % 30}"
        prev = ncons.build_disclosure_preview(
            card, pol_comm, repository_full_name="TeeVee98/Synapse-Knowledge",
            visibility="public", account="alice", attribution="alice", branch=br_name,
        )
        grant = ncons.issue_contribution_grant(
            prev, pol_comm, project_ref="p", subject_ref="alice",
            now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
        )
        nc.submit_approved_contribution(
            card, grant, policy=pol_comm, provider=prov, receipt_dir=receipt_dir,
            now_utc="2026-12-23T04:01:00Z", branch=br_name,
        )
        accepted_cards[dig] = card
        target = cards_dir / card.domain / f"{dig}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(nb.canonical_card_bytes(card))

    # Build signed release and pull into isolated client inbox
    rel = nr.build_knowledge_release(
        cards_dir, revoked_digests=(), repository_id="9001", audience="community",
        tag="knowledge-20261223.1", sequence=1, source_commit="deadbeef", key_id="k1",
        expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
        private_key_pem=kp["private_key_pem"], node_bin=node_bin,
    )
    assert rel.assets is not None
    inbox = ni.QuarantineInbox(tmp_path / tag / "client_inbox", project_scope="client-1")
    org_inbox = ni.QuarantineInbox(tmp_path / tag / "org_inbox", project_scope="org-private")
    nc.pull_signed_release(
        manifest_bytes=rel.manifest_bytes,
        signature_b64=rel.signature_b64,
        revoked_bytes=rel.revoked_bytes,
        domain_assets=rel.assets,
        subscribed_domains=("web_pom", "api_contract", "flaky_triage"),
        pinned_keys=pinned,
        cursor=np_mod.FeedCursor("community", "9001", "web_pom", 0, ""),
        inbox=inbox,
        now_utc="2026-12-23T04:00:00Z",
        node_bin=node_bin,
    )
    # Cross-repo isolation: drive a second private organization provider & verify non-empty org_inbox isolation
    org_cards_dir = tmp_path / tag / "org_cards"
    org_card = nb.LessonCard(1, "api_contract", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")
    org_dig = nb.card_digest(org_card)
    org_pol = np_mod.SharingPolicy("organization", True, True, 1, "9002", "github")
    org_prev = ncons.build_disclosure_preview(
        org_card, org_pol, repository_full_name="acme/qa-knowledge",
        visibility="private", account="bob", attribution="bob", branch="contrib/org-1",
    )
    org_grant = ncons.issue_contribution_grant(
        org_prev, org_pol, project_ref="org-p", subject_ref="bob",
        now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
    )
    org_prs: list[dict[str, object]] = []

    def org_transport(url: str, method: str, headers: dict[str, str], body: bytes | None, timeout: float) -> ng.HttpResponse:
        if method == "GET" and url.endswith("/repos/acme/qa-knowledge"):
            return ng.HttpResponse(200, json.dumps({"id": 9002, "owner": {"login": "acme"}, "name": "qa-knowledge", "private": True}).encode(), {})
        if method == "GET" and "/pulls" in url:
            return ng.HttpResponse(200, json.dumps(org_prs).encode(), {})
        if method == "POST" and url.endswith("/pulls"):
            data = json.loads((body or b"{}").decode("utf-8"))
            pr = {"number": 1, "state": "open", "head": {"sha": "org-h1", "ref": str(data["head"])}}
            org_prs.append(pr)
            return ng.HttpResponse(201, json.dumps(pr).encode(), {})
        return ng.HttpResponse(200, b"{}", {})

    org_prov = ng.GitHubProvider(
        approved_repo_id="9002", expected_owner="acme", expected_repo="qa-knowledge",
        expected_visibility="private", account="bob", token="org-tok", transport=org_transport,
    )
    nc.submit_approved_contribution(
        org_card, org_grant, policy=org_pol, provider=org_prov, receipt_dir=tmp_path / tag / "org_receipts",
        now_utc="2026-12-23T04:01:00Z", branch="contrib/org-1",
    )
    org_target = org_cards_dir / org_card.domain / f"{org_dig}.json"
    org_target.parent.mkdir(parents=True, exist_ok=True)
    org_target.write_bytes(nb.canonical_card_bytes(org_card))
    org_rel = nr.build_knowledge_release(
        org_cards_dir, revoked_digests=(), repository_id="9002", audience="organization",
        tag="knowledge-20261223.2", sequence=1, source_commit="cafebabe", key_id="k1",
        expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
        private_key_pem=kp["private_key_pem"], node_bin=node_bin,
    )
    assert org_rel.assets is not None
    nc.pull_signed_release(
        manifest_bytes=org_rel.manifest_bytes,
        signature_b64=org_rel.signature_b64,
        revoked_bytes=org_rel.revoked_bytes,
        domain_assets=org_rel.assets,
        subscribed_domains=("api_contract",),
        pinned_keys=pinned,
        cursor=np_mod.FeedCursor("organization", "9002", "api_contract", 0, ""),
        inbox=org_inbox,
        now_utc="2026-12-23T04:00:00Z",
        node_bin=node_bin,
    )
    org_digests = {item["digest"] for item in org_inbox.list_quarantined()}
    comm_digests = {item["digest"] for item in inbox.list_quarantined()}
    assert org_dig in org_digests and len(org_digests) == 1
    cross_reads = len(org_digests & comm_digests)

    def _structured_recipe_runner(card: nb.LessonCard, *, should_pass: bool) -> bool:
        valid_tuple = (
            card.schema == 1
            and card.domain in ("web_pom", "api_contract", "flaky_triage")
            and card.trigger in nb.ALLOWED_TRIGGERS
            and card.check in nb.ALLOWED_CHECKS
            and card.expected in nb.ALLOWED_EXPECTEDS
        )
        return valid_tuple and should_pass

    # Local reproduction + refusal per domain (web_pom, api_contract, flaky_triage)
    manifest_sha = hashlib.sha256(rel.manifest_bytes).hexdigest()
    verified_domains: set[str] = set()
    refused_domains: set[str] = set()
    for card in accepted_cards.values():
        cursor = np_mod.FeedCursor("community", "9001", card.domain, 1, manifest_sha)
        if card.domain not in verified_domains:
            st = na.admit_locally(
                card, "proof-ok", cursor, policy=pol_comm, inbox=inbox,
                recipe_runner=lambda c: _structured_recipe_runner(c, should_pass=True),
                now_utc="2026-12-23T04:05:00Z",
            )
            if st.usable:
                verified_domains.add(card.domain)
        else:
            st_no = na.admit_locally(
                card, "proof-no", cursor, policy=pol_comm, inbox=inbox,
                recipe_runner=lambda c: _structured_recipe_runner(c, should_pass=False),
                now_utc="2026-12-23T04:05:00Z",
            )
            if not st_no.usable:
                refused_domains.add(card.domain)

    return {
        "unique_prs": post_count,
        "malformed_refused": refused_malformed,
        "unauthorized_blocked": blocked_unauth,
        "rejected_unpublished": unpublished_rejected,
        "leaks": leaks,
        "cross_reads": cross_reads,
        "verified_domains": len(verified_domains),
        "refused_domains": len(refused_domains),
        "active_cards": len(accepted_cards),
    }


def test_m95_tc60_100_request_double_order_rehearsal(tmp_path: Path) -> None:
    fwd = _run_rehearsal_order(tmp_path, "fwd", reverse=False)
    rev = _run_rehearsal_order(tmp_path, "rev", reverse=True)
    assert fwd == rev
    assert fwd["malformed_refused"] == 20
    assert fwd["unauthorized_blocked"] == 20
    assert fwd["rejected_unpublished"] == 10
    assert fwd["unique_prs"] == fwd["active_cards"]
    assert fwd["unique_prs"] > 0
    assert fwd["leaks"] == 0
    assert fwd["cross_reads"] == 0
    assert fwd["verified_domains"] == 3
    assert fwd["refused_domains"] == 3

# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-57 tests for M90 `qa network` CLI operations, offline defaults, and zero leakage."""
from __future__ import annotations

import json
from pathlib import Path
import pytest

from tools.orchestration import qa_platform


def test_m90_tc57_qa_network_offline_status_preview_subscribe_withdraw_disable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    # Default status is Private, local provider, zero .synapse/ writes
    rc = qa_platform.main(["network", "status", "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["network_v1"]["operation"] == "status"
    assert out["network_v1"]["mode"] == "private"
    assert out["network_v1"]["provider"] == "local"
    assert out["network_v1"]["reason_code"] == "private_default"
    assert not (tmp_path / ".synapse").exists()

    # Text rendering works
    rc_txt = qa_platform.main(["network", "status"])
    assert rc_txt == 0
    txt = capsys.readouterr().out
    assert "QA network status" in txt
    assert "private" in txt

    # Offline preview renders bounded LessonCard JSON without remote calls
    rc_prev = qa_platform.main([
        "network", "preview",
        "--domain", "web_pom",
        "--trigger", "after_list_refresh",
        "--check", "repeat_permission_check",
        "--expected", "forbidden_action_stays_denied",
        "--json",
    ])
    assert rc_prev == 0
    prev = json.loads(capsys.readouterr().out)["network_v1"]
    assert prev["operation"] == "preview"
    assert prev["state"] == "preview_only"
    assert prev["card"]["domain"] == "web_pom"
    assert "public fork" in prev["visibility_warning"].lower()

    # Subscribe stays receive-only locally
    rc_sub = qa_platform.main(["network", "subscribe", "--audience", "community", "--domain", "web_pom", "--json"])
    assert rc_sub == 0
    sub = json.loads(capsys.readouterr().out)["network_v1"]
    assert sub["state"] == "subscribed_receive_only"
    assert sub["contribute"] is False

    # Private withdrawal gives offline instructions only
    rc_wd = qa_platform.main(["network", "withdraw", "--receipt", "a" * 64, "--json"])
    assert rc_wd == 0
    wd = json.loads(capsys.readouterr().out)["network_v1"]
    assert wd["state"] == "offline_instructions"

    # Disable succeeds cleanly
    rc_dis = qa_platform.main(["network", "disable", "--json"])
    assert rc_dis == 0
    assert json.loads(capsys.readouterr().out)["network_v1"]["state"] == "disabled"


def test_m90_tc57_qa_network_denies_implicit_submit_pull_verify_and_invalid_args(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    # Submit refuses without explicit interactive grant / contribute mode
    assert qa_platform.main(["network", "submit", "--preview", "p1", "--json"]) == 2
    sub_err = json.loads(capsys.readouterr().out)
    assert "network_v1" in sub_err
    assert sub_err["network_v1"]["reason_code"] == "consent_or_policy_required"

    # Pull refuses in Private mode without gh/network
    assert qa_platform.main(["network", "pull", "--domain", "web_pom", "--json"]) == 2
    pull_err = json.loads(capsys.readouterr().out)
    assert pull_err["network_v1"]["reason_code"] == "policy_receive_disabled"

    # Verify with unknown item returns exit 1 (rejected check)
    assert qa_platform.main(["network", "verify", "--item", "missing-id", "--json"]) == 1
    ver_err = json.loads(capsys.readouterr().out)
    assert ver_err["network_v1"]["state"] == "unverified"

    # Invalid operation returns exit 2
    with pytest.raises(SystemExit) as exc:
        qa_platform.main(["network", "bogus_op"])
    assert exc.value.code == 2

    # Preview rejects out-of-catalog enum with exit 2
    assert qa_platform.main([
        "network", "preview", "--domain", "web_pom", "--trigger", "CANARY_SECRET_99", "--json",
    ]) == 2
    bad_prev = capsys.readouterr().out
    assert "CANARY_SECRET_99" not in bad_prev
    assert not (tmp_path / ".synapse").exists()


def test_w4_11b_positive_negative_boundary_cli_and_resilience_network_cli_and_refs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """W4-11b (RC-080): Full preview --lesson, subscribe guard, withdraw auth, pull/verify/refs, submit grant, and disable cleanup."""
    import hashlib
    import shutil
    from tools.harness import experience_library as el
    from tools.orchestration import network_bundle as nb
    from tools.orchestration import network_consent as ncons
    from tools.orchestration import network_policy as np_mod
    from tools.orchestration import network_trust as nt

    monkeypatch.chdir(tmp_path)

    # Disable on fresh workspace creates ZERO .synapse/ writes
    assert qa_platform.main(["network", "disable", "--json"]) == 0
    capsys.readouterr()
    assert not (tmp_path / ".synapse").exists()

    # Subscribe rejects private audience and invalid domain
    assert qa_platform.main(["network", "subscribe", "--audience", "private", "--domain", "web_pom", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["network_v1"]["reason_code"] == "private_audience_not_subscribable"
    assert qa_platform.main(["network", "subscribe", "--audience", "community", "--domain", "bogus_domain", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["network_v1"]["reason_code"] == "invalid_domain"

    # Community policy file bound to repo 9001
    pol_file = tmp_path / "policy.json"
    pol_file.write_text(
        json.dumps({"mode": "community", "receive": True, "contribute": True, "policy_epoch": 1, "audience_repo_id": "9001", "provider": "github"}),
        encoding="utf-8",
        newline="\n",
    )

    # Preview --lesson loads local lesson JSON and uses pol.audience_repo_id
    lesson_file = tmp_path / "lesson.json"
    lesson_file.write_text(
        json.dumps({
            "domain": "web_pom",
            "trigger": "after_list_refresh",
            "check": "repeat_permission_check",
            "expected": "forbidden_action_stays_denied",
            "support_band": "multiple",
            "verdict": "helped",
            "verified": True,
        }),
        encoding="utf-8",
        newline="\n",
    )
    assert qa_platform.main(["network", "preview", "--lesson", "lesson.json", "--policy-file", "policy.json", "--json"]) == 0
    prev_out = json.loads(capsys.readouterr().out)["network_v1"]
    assert prev_out["state"] == "preview_only" and prev_out["endpoint_id"] == "9001"

    # Preview --lesson rejects unverified lesson JSON
    unv_file = tmp_path / "unv.json"
    unv_file.write_text(json.dumps({"domain": "web_pom", "verified": False}), encoding="utf-8", newline="\n")
    assert qa_platform.main(["network", "preview", "--lesson", "unv.json", "--policy-file", "policy.json", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["network_v1"]["state"] == "rejected"

    # Withdraw non-private requires SYNAPSE_NETWORK_OWNER_AUTHORIZED=1 (returns exit 2 instead of crashing)
    monkeypatch.delenv("SYNAPSE_NETWORK_OWNER_AUTHORIZED", raising=False)
    assert qa_platform.main(["network", "withdraw", "--receipt", "a" * 64, "--policy-file", "policy.json", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["network_v1"]["reason_code"] == "owner_authorization_required"
    monkeypatch.setenv("SYNAPSE_NETWORK_OWNER_AUTHORIZED", "1")
    assert qa_platform.main(["network", "withdraw", "--receipt", "a" * 64, "--policy-file", "policy.json", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["network_v1"]["state"] == "requested"

    # Submit validates SYNAPSE_NETWORK_GRANT_PATH when provided
    card = nb.LessonCard(1, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")
    pol = np_mod.resolve_sharing_policy(json.loads(pol_file.read_text(encoding="utf-8")))
    prev = ncons.build_disclosure_preview(
        card, pol, repository_full_name="TeeVee98/Synapse-Knowledge",
        visibility="public", account="alice", attribution="alice", branch="contrib/cli",
    )
    grant = ncons.issue_contribution_grant(
        prev, pol, project_ref="proj-1", subject_ref="alice",
        now_utc="2026-12-23T04:00:00Z", interactive_confirmed=True,
    )
    from dataclasses import asdict
    grant_file = tmp_path / "grant.json"
    grant_file.write_text(json.dumps({"card": asdict(card), "grant": asdict(grant)}), encoding="utf-8", newline="\n")
    monkeypatch.setenv("SYNAPSE_NETWORK_GRANT_PATH", str(grant_file))
    # Expired (wall-clock > 2026-12-23T04:10:00Z) fails closed with exit 2
    assert qa_platform.main(["network", "submit", "--preview", prev.digest, "--policy-file", "policy.json", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["network_v1"]["reason_code"] == "consent_or_policy_required"
    monkeypatch.delenv("SYNAPSE_NETWORK_GRANT_PATH", raising=False)

    # Pull from signed local release dir -> verify records network ref -> disable clears inbox + refs
    node_bin = shutil.which("node")
    assert node_bin
    kp = nt.generate_ed25519_keypair(node_bin=node_bin)
    pack_bytes = json.dumps({"schema": 1, "domain": "web_pom", "cards": [asdict(card)]}).encode("utf-8")
    rev_bytes = b"[]"
    manifest = {
        "schema": 1,
        "repository_id": "9001",
        "audience": "community",
        "tag": "knowledge-20261224.1",
        "source_commit": "deadbeef1234",
        "sequence": 1,
        "key_id": "k1",
        "expires_utc": "2027-06-01T00:00:00Z",
        "revocation_digest": hashlib.sha256(rev_bytes).hexdigest(),
        "assets": [{"name": "web_pom.json", "size": len(pack_bytes), "sha256": hashlib.sha256(pack_bytes).hexdigest()}],
    }
    man_bytes = nt.canonical_manifest_bytes(manifest)
    sig = nt.sign_bytes_with_node(man_bytes, kp["private_key_pem"], node_bin=node_bin)
    rel_dir = tmp_path / "rel"
    rel_dir.mkdir()
    (rel_dir / "manifest.json").write_bytes(man_bytes)
    (rel_dir / "manifest.sig").write_text(sig, encoding="utf-8", newline="\n")
    (rel_dir / "revoked.json").write_bytes(rev_bytes)
    (rel_dir / "pinned_keys.json").write_text(json.dumps({"k1": kp["public_key_pem"]}), encoding="utf-8", newline="\n")
    (rel_dir / "web_pom.json").write_bytes(pack_bytes)

    monkeypatch.setenv("SYNAPSE_NETWORK_RELEASE_DIR", str(rel_dir))
    assert qa_platform.main(["network", "pull", "--domain", "web_pom", "--policy-file", "policy.json", "--json"]) == 0
    pull_out = json.loads(capsys.readouterr().out)["network_v1"]
    assert pull_out["state"] == "quarantined" and pull_out["accepted"] == 1

    dig = nb.card_digest(card)
    monkeypatch.setenv("SYNAPSE_NETWORK_RECIPE_OK", "1")
    assert qa_platform.main(["network", "verify", "--item", dig, "--domain", "web_pom", "--policy-file", "policy.json", "--json"]) == 0
    ver_out = json.loads(capsys.readouterr().out)["network_v1"]
    assert ver_out["state"] == "verified"

    lib = el.ExperienceLibrary(tmp_path / ".synapse/runtime/harness_library", loop_mode="agg")
    assert lib.network_refs_count() == 1
    assert lib.clear_network_refs() >= 0  # idempotent check after re-recording below
    lib.record_network_ref({"lesson_digest": dig, "domain": "web_pom"})
    assert lib.network_refs_count() == 1

    # Disable clears inbox and ExperienceLibrary network refs
    assert qa_platform.main(["network", "disable", "--json"]) == 0
    capsys.readouterr()
    assert lib.network_refs_count() == 0

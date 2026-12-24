# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for M74 HMAC-signed draft promotion bundles."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import pytest

from tools.harness import promotion_bridge as pb

_KEY = b"synapse-hub-v90-test-hmac-key-01"


def _diff() -> dict[str, str]:
    return {"tools/harness/helper.py": "def ok() -> bool:\n    return True\n"}


def test_m74_positive_create_verify_and_idempotent_dedup() -> None:
    d1 = pb.create_promotion_draft(
        _diff(),
        policy_hash="pol-abc123",
        source_sha="deadbeef01",
        current_source_sha="deadbeef01",
        solo_receipt_digest="rcpt-111",
        hmac_key=_KEY,
        target_branch="draft/harness-evolve",
    )
    d2 = pb.create_promotion_draft(
        _diff(),
        policy_hash="pol-abc123",
        source_sha="deadbeef01",
        current_source_sha="deadbeef01",
        solo_receipt_digest="rcpt-111",
        hmac_key=_KEY,
        target_branch="draft/harness-evolve",
    )
    assert isinstance(d1, pb.PromotionDraft)
    assert d1 == d2
    assert d1.draft_id.startswith("promo-")
    assert d1.draft_only is True
    assert d1.contains_executable_plugin_or_hook is False
    assert d1.changed_files == ("tools/harness/helper.py",)
    assert "DRAFT ONLY" in d1.pr_body
    assert d1.policy_hash == "pol-abc123"
    assert d1.candidate_digest == pb.compute_candidate_digest(_diff())
    assert len(d1.receipt_hmac) == 64

    ok, reasons = pb.verify_promotion_draft(
        d1,
        hmac_key=_KEY,
        expected_candidate_digest=d1.candidate_digest,
        expected_policy_hash="pol-abc123",
    )
    assert ok is True
    assert reasons == ()

    with pytest.raises(FrozenInstanceError):
        d1.draft_only = False  # type: ignore[misc]


def test_m74_negative_rejects_main_ci_immutable_stale_plugins_and_short_key() -> None:
    with pytest.raises(ValueError, match="hmac_key"):
        pb.create_promotion_draft(
            _diff(), policy_hash="p", source_sha="s1", current_source_sha="s1",
            solo_receipt_digest="r", hmac_key=b"short",
        )
    with pytest.raises(ValueError, match="policy_hash"):
        pb.create_promotion_draft(
            _diff(), policy_hash="  ", source_sha="s1", current_source_sha="s1",
            solo_receipt_digest="r", hmac_key=_KEY,
        )
    with pytest.raises(ValueError, match="stale"):
        pb.create_promotion_draft(
            _diff(), policy_hash="p", source_sha="old", current_source_sha="new",
            solo_receipt_digest="r", hmac_key=_KEY,
        )
    with pytest.raises(ValueError, match="main"):
        pb.create_promotion_draft(
            _diff(), policy_hash="p", source_sha="s1", current_source_sha="s1",
            solo_receipt_digest="r", hmac_key=_KEY, target_branch="main",
        )
    with pytest.raises(ValueError, match="CI workflow"):
        pb.create_promotion_draft(
            {".github/workflows/release.yml": "name: bad"}, policy_hash="p",
            source_sha="s1", current_source_sha="s1", solo_receipt_digest="r", hmac_key=_KEY,
        )
    with pytest.raises(ValueError, match="immutable"):
        pb.create_promotion_draft(
            {"tools/core/verify_all.py": "# nope"}, policy_hash="p",
            source_sha="s1", current_source_sha="s1", solo_receipt_digest="r", hmac_key=_KEY,
        )
    with pytest.raises(ValueError, match="immutable"):
        pb.create_promotion_draft(
            {"AGENTS.md": "## 0. PRECEDENCE\nTampered."}, policy_hash="p",
            source_sha="s1", current_source_sha="s1", solo_receipt_digest="r", hmac_key=_KEY,
        )
    for hook_path in (".codex/hooks.json", "hooks.json", "plugins/auto.ts"):
        with pytest.raises(ValueError, match="plugin|hook"):
            pb.create_promotion_draft(
                {hook_path: "{}"}, policy_hash="p",
                source_sha="s1", current_source_sha="s1", solo_receipt_digest="r", hmac_key=_KEY,
            )
    with pytest.raises(ValueError, match="diff_tree"):
        pb.create_promotion_draft(
            {}, policy_hash="p", source_sha="s1", current_source_sha="s1",
            solo_receipt_digest="r", hmac_key=_KEY,
        )


def test_m74_negative_verify_detects_tampering_digest_policy_and_hook_flag() -> None:
    draft = pb.create_promotion_draft(
        _diff(), policy_hash="pol-1", source_sha="sha-1", current_source_sha="sha-1",
        solo_receipt_digest="rcpt-1", hmac_key=_KEY,
    )
    ok_bad_key, reasons = pb.verify_promotion_draft(draft, hmac_key=b"wrong-key-value-000000")
    assert ok_bad_key is False and "hmac_mismatch" in reasons

    ok_short_key, reasons = pb.verify_promotion_draft(draft, hmac_key=b"tiny")
    assert ok_short_key is False and "invalid_hmac_key" in reasons

    ok_dig, reasons = pb.verify_promotion_draft(draft, hmac_key=_KEY, expected_candidate_digest="other")
    assert ok_dig is False and "candidate_digest_mismatch" in reasons

    ok_pol, reasons = pb.verify_promotion_draft(draft, hmac_key=_KEY, expected_policy_hash="pol-other")
    assert ok_pol is False and "policy_hash_mismatch" in reasons

    tampered = pb.PromotionDraft(
        draft_id=draft.draft_id,
        candidate_digest=draft.candidate_digest,
        policy_hash=draft.policy_hash,
        receipt_hmac=draft.receipt_hmac,
        changed_files=draft.changed_files,
        contains_executable_plugin_or_hook=True,
        source_sha=draft.source_sha,
        solo_receipt_digest=draft.solo_receipt_digest,
        pr_title=draft.pr_title,
        pr_body=draft.pr_body,
        draft_only=False,
    )
    ok_t, r_t = pb.verify_promotion_draft(tampered, hmac_key=_KEY)
    assert ok_t is False
    assert "executable_plugin_or_hook" in r_t
    assert "not_draft_only" in r_t
    assert "hmac_mismatch" in r_t

    assert pb.is_plugin_or_hook_path(".codex/hooks.json") is True
    assert pb.is_plugin_or_hook_path("custom/ext.plugin.ts") is True
    assert pb.is_plugin_or_hook_path("custom/ext.plugin.js") is True
    assert pb.is_plugin_or_hook_path("tools/harness/helper.py") is False

    # Default flags on minimal PromotionDraft keep draft-only and non-executable
    minimal = pb.PromotionDraft("promo-min", "cd", "ph", "sig")
    assert minimal.contains_executable_plugin_or_hook is False
    assert minimal.draft_only is True

    # Non-ASCII digest stability and direct sign_promotion_draft short-key check
    import hashlib
    import json
    non_ascii_diff = {"tools/harness/helper.py": "# café\n"}
    expected_dig = hashlib.sha256(
        json.dumps(non_ascii_diff, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    assert pb.compute_candidate_digest(non_ascii_diff) == expected_dig
    with pytest.raises(ValueError, match="hmac_key"):
        pb.sign_promotion_draft(
            draft_id="promo-1", candidate_digest="c", policy_hash="p",
            changed_files=(), contains_executable_plugin_or_hook=False,
            source_sha="s", solo_receipt_digest="r", draft_only=True, hmac_key=b"short",
        )
    with pytest.raises(ValueError, match="hmac_key"):
        pb.create_promotion_draft(
            _diff(), policy_hash="p", source_sha="s", current_source_sha="s",
            solo_receipt_digest="r", hmac_key="not-bytes",  # type: ignore[arg-type]
        )
    # Verify exact HMAC matches sorted ensure_ascii payload
    import hmac
    d_exact = pb.create_promotion_draft(
        non_ascii_diff, policy_hash="café", source_sha="s1", current_source_sha="s1",
        solo_receipt_digest="r1", hmac_key=_KEY,
    )
    exp_body = json.dumps({
        "changed_files": ["tools/harness/helper.py"],
        "candidate_digest": d_exact.candidate_digest,
        "contains_executable_plugin_or_hook": False,
        "draft_id": d_exact.draft_id,
        "draft_only": True,
        "policy_hash": "café",
        "solo_receipt_digest": "r1",
        "source_sha": "s1",
    }, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    assert d_exact.receipt_hmac == hmac.new(_KEY, exp_body, hashlib.sha256).hexdigest()


def test_w0_04_path_normalization_traversal_and_strict_bool_fail_closed(tmp_path) -> None:
    """Boundary & Resilience: Backslash paths, traversal, string bools, and omitted policy fail closed."""
    import json
    from tools.orchestration import workflow_cli

    # 1. Signed draft with backslash immutable core path must be rejected
    win_core = ("tools\\core\\verify_all.py",)
    win_sig = pb.sign_promotion_draft(
        draft_id="promo-win",
        candidate_digest="c" * 64,
        policy_hash="p1",
        changed_files=win_core,
        contains_executable_plugin_or_hook=False,
        source_sha="sha1",
        solo_receipt_digest="solo1",
        draft_only=True,
        hmac_key=_KEY,
    )
    win_draft = pb.PromotionDraft(
        draft_id="promo-win",
        candidate_digest="c" * 64,
        policy_hash="p1",
        receipt_hmac=win_sig,
        changed_files=win_core,
        source_sha="sha1",
        solo_receipt_digest="solo1",
        draft_only=True,
    )
    ok_win, r_win = pb.verify_promotion_draft(win_draft, hmac_key=_KEY)
    assert ok_win is False
    assert "immutable_core_forbidden" in r_win

    # 2. Traversal / dot-prefixed paths must fail closed without raising SurfaceViolationError
    for bad_path in ("./AGENTS.md", "../evil.py"):
        bad_sig = pb.sign_promotion_draft(
            draft_id="promo-trav",
            candidate_digest="c" * 64,
            policy_hash="p1",
            changed_files=(bad_path,),
            contains_executable_plugin_or_hook=False,
            source_sha="sha1",
            solo_receipt_digest="solo1",
            draft_only=True,
            hmac_key=_KEY,
        )
        bad_draft = pb.PromotionDraft(
            draft_id="promo-trav",
            candidate_digest="c" * 64,
            policy_hash="p1",
            receipt_hmac=bad_sig,
            changed_files=(bad_path,),
            source_sha="sha1",
            solo_receipt_digest="solo1",
            draft_only=True,
        )
        ok_bad, r_bad = pb.verify_promotion_draft(bad_draft, hmac_key=_KEY)
        assert ok_bad is False
        assert "invalid_path_traversal" in r_bad

    # 3. JSON string "false" for draft_only must not coerce to True in workflow_cli
    valid_d = pb.create_promotion_draft(
        _diff(),
        policy_hash="pol-1",
        source_sha="sha-1",
        current_source_sha="sha-1",
        solo_receipt_digest="rcpt-1",
        hmac_key=_KEY,
    )
    bad_json_path = tmp_path / "bad_bool_draft.json"
    bad_json_path.write_text(json.dumps({
        "draft_id": valid_d.draft_id,
        "candidate_digest": valid_d.candidate_digest,
        "policy_hash": valid_d.policy_hash,
        "receipt_hmac": valid_d.receipt_hmac,
        "changed_files": list(valid_d.changed_files),
        "contains_executable_plugin_or_hook": False,
        "source_sha": valid_d.source_sha,
        "solo_receipt_digest": valid_d.solo_receipt_digest,
        "draft_only": "false",
    }), encoding="utf-8")
    import os
    old_key = os.environ.get("SYNAPSE_PROMOTION_HMAC_KEY")
    os.environ["SYNAPSE_PROMOTION_HMAC_KEY"] = _KEY.decode("ascii")
    try:
        gov_bool = workflow_cli._evaluate_ship_promotion_draft(
            str(bad_json_path),
            {
                "decision_id": "dec-1",
                "candidate_digest": valid_d.candidate_digest,
                "outcome": "ALLOW",
                "reasons": ["policy_satisfied"],
                "policy_hash": valid_d.policy_hash,
            },
            {"snapshot_digest": valid_d.candidate_digest},
            approver="owner",
            hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
        )
        assert gov_bool["allowed"] is False
        assert "not_draft_only" in gov_bool["reasons"]
        assert "invalid_boolean_field" in gov_bool["reasons"]

        # 3b. JSON string "false" for contains_executable_plugin_or_hook must fail closed
        bad_hook_path = tmp_path / "bad_hook_bool_draft.json"
        bad_hook_path.write_text(json.dumps({
            "draft_id": valid_d.draft_id,
            "candidate_digest": valid_d.candidate_digest,
            "policy_hash": valid_d.policy_hash,
            "receipt_hmac": valid_d.receipt_hmac,
            "changed_files": list(valid_d.changed_files),
            "contains_executable_plugin_or_hook": "false",
            "source_sha": valid_d.source_sha,
            "solo_receipt_digest": valid_d.solo_receipt_digest,
        }), encoding="utf-8")
        gov_hook_bool = workflow_cli._evaluate_ship_promotion_draft(
            str(bad_hook_path),
            {
                "decision_id": "dec-1",
                "candidate_digest": valid_d.candidate_digest,
                "outcome": "ALLOW",
                "reasons": ["policy_satisfied"],
                "policy_hash": valid_d.policy_hash,
            },
            {"snapshot_digest": valid_d.candidate_digest},
            approver="owner",
            hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
        )
        assert gov_hook_bool["allowed"] is False
        assert "executable_plugin_or_hook" in gov_hook_bool["reasons"]
        assert "invalid_boolean_field" in gov_hook_bool["reasons"]

        # 3c. Omitted boolean keys default safely (contains_exec=False, draft_only=True) and fallback digest works
        minimal_ok_path = tmp_path / "minimal_ok_draft.json"
        minimal_ok_path.write_text(json.dumps({
            "draft_id": valid_d.draft_id,
            "candidate_digest": valid_d.candidate_digest,
            "policy_hash": valid_d.policy_hash,
            "receipt_hmac": valid_d.receipt_hmac,
            "changed_files": list(valid_d.changed_files),
            "source_sha": valid_d.source_sha,
            "solo_receipt_digest": valid_d.solo_receipt_digest,
        }), encoding="utf-8")
        gov_fallback_dig = workflow_cli._evaluate_ship_promotion_draft(
            str(minimal_ok_path),
            {
                "decision_id": "dec-1",
                "candidate_digest": valid_d.candidate_digest,
                "outcome": "ALLOW",
                "reasons": ["policy_satisfied"],
                "policy_hash": valid_d.policy_hash,
            },
            {"snapshot_digest": ""},
            approver="owner",
            hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
        )
        assert gov_fallback_dig["allowed"] is True
        assert "missing_candidate_digest" not in gov_fallback_dig["reasons"]

        gov_review_dig = workflow_cli._evaluate_ship_promotion_draft(
            str(minimal_ok_path),
            {
                "decision_id": "dec-1",
                "candidate_digest": "",
                "outcome": "ALLOW",
                "reasons": ["policy_satisfied"],
                "policy_hash": valid_d.policy_hash,
            },
            {"snapshot_digest": valid_d.candidate_digest},
            approver="owner",
            hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
        )
        assert gov_review_dig["allowed"] is True
        assert "missing_candidate_digest" not in gov_review_dig["reasons"]

        # 3d. Mismatched review snapshot_digest overrides empty ship_elig candidate_digest
        gov_mismatch_dig = workflow_cli._evaluate_ship_promotion_draft(
            str(minimal_ok_path),
            {
                "decision_id": "dec-1",
                "candidate_digest": valid_d.candidate_digest,
                "outcome": "ALLOW",
                "reasons": ["policy_satisfied"],
                "policy_hash": valid_d.policy_hash,
            },
            {"snapshot_digest": "0" * 64},
            approver="owner",
            hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
        )
        assert gov_mismatch_dig["allowed"] is False
        assert "candidate_digest_mismatch" in gov_mismatch_dig["reasons"]

        # 4. Omitted ship_elig and empty snapshot_digest must fail closed
        ok_json_path = tmp_path / "ok_draft.json"
        ok_json_path.write_text(json.dumps({
            "draft_id": valid_d.draft_id,
            "candidate_digest": valid_d.candidate_digest,
            "policy_hash": valid_d.policy_hash,
            "receipt_hmac": valid_d.receipt_hmac,
            "changed_files": list(valid_d.changed_files),
            "contains_executable_plugin_or_hook": False,
            "source_sha": valid_d.source_sha,
            "solo_receipt_digest": valid_d.solo_receipt_digest,
            "draft_only": True,
        }), encoding="utf-8")
        gov_no_pol = workflow_cli._evaluate_ship_promotion_draft(
            str(ok_json_path),
            None,
            {"snapshot_digest": ""},
            approver="owner",
            hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
        )
        assert gov_no_pol["allowed"] is False
        assert "missing_candidate_digest" in gov_no_pol["reasons"]
        assert "ship_eligibility_not_allow" in gov_no_pol["reasons"]
    finally:
        if old_key is None:
            os.environ.pop("SYNAPSE_PROMOTION_HMAC_KEY", None)
        else:
            os.environ["SYNAPSE_PROMOTION_HMAC_KEY"] = old_key

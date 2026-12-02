# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT

import copy
import hashlib
import json
import secrets

import pytest

from tools.orchestration import solo_contracts as contracts


@pytest.fixture
def key():
    return secrets.token_bytes(32)


@pytest.fixture
def evidence():
    return {
        "format_version": 3,
        "identity": {
            "run_id": "run-a", "milestone_id": "M1", "attempt": 1,
            "phase": "red", "repo_identity": "repo-a", "base_sha": "a" * 40,
            "snapshot_digest": "b" * 64, "test_manifest_digest": "c" * 64,
            "policy_version": "strict-1", "parent_digests": [],
        },
        "target_paths": ["tools/b.py", "tools/a.py"],
        "outcomes": [{"case": "case-a", "status": "failed"}],
        "command": "pytest tests/test_a.py", "status": "CERTIFIED_RED",
    }


def test_positive_portable_identity(evidence, key):
    original = copy.deepcopy(evidence)
    signed = contracts.sign_phase_receipt(evidence, key=key)
    alternate = dict(reversed(list(evidence.items())))
    alternate["target_paths"] = ["tools\\a.py", "tools/b.py"]
    assert signed == contracts.sign_phase_receipt(alternate, key=key)
    assert evidence == original
    assert contracts.verify_phase_receipt(signed, key=key)
    assert signed["key_id"] == hashlib.sha256(key).hexdigest()
    assert signed["target_paths"] == ["tools/a.py", "tools/b.py"]


@pytest.mark.parametrize(("field", "value"), [
    ("target_paths", ["tools/x.py"]), ("command", "pytest -q"),
    ("outcomes", []), ("status", "CERTIFIED_GREEN"), ("format_version", 4),
    ("key_id", "0" * 64), ("receipt_hmac", "0" * 64),
])
def test_negative_modified_claim(evidence, key, field, value):
    signed = contracts.sign_phase_receipt(evidence, key=key)
    signed[field] = value
    assert contracts.verify_phase_receipt(signed, key=key) is False


@pytest.mark.parametrize("paths", [[], ["../a"], ["tools/a", "tools\\a"], ["/abs"], ["C:/abs"], ["a/./b"]])
def test_boundary_ambiguous_paths(evidence, key, paths):
    evidence["target_paths"] = paths
    with pytest.raises(ValueError):
        contracts.sign_phase_receipt(evidence, key=key)


def test_resilience_legacy_and_readonly_key(evidence, key, tmp_path, monkeypatch):
    signed = contracts.sign_phase_receipt(evidence, key=key)
    monkeypatch.delenv("SYNAPSE_RECEIPT_HMAC_KEY", raising=False)
    (tmp_path / ".git").mkdir()
    assert not contracts.verify_phase_receipt(signed, repo_root=str(tmp_path))
    assert list((tmp_path / ".git").iterdir()) == []
    legacy = {"status": "CERTIFIED_RED", "test_tree_hash": "legacy"}
    legacy["receipt_hmac"] = contracts.compute_red_receipt_hmac(legacy, key=key)
    assert contracts._verify_red_receipt_hmac(legacy, key=key)
    assert not contracts.verify_phase_receipt(legacy, key=key)
    assert contracts.verify_phase_receipt(json.loads(json.dumps(signed)), key=key)


@pytest.mark.parametrize(("field", "value"), [
    ("run_id", ""), ("milestone_id", None), ("attempt", True), ("attempt", 0),
    ("phase", "unknown"), ("snapshot_digest", "short"), ("test_manifest_digest", ""),
    ("parent_digests", ["bad"]), ("policy_version", ""), ("repo_identity", ""),
    ("base_sha", "unknown"),
])
def test_invalid_identity_fields(evidence, key, field, value):
    evidence["identity"][field] = value
    with pytest.raises(ValueError):
        contracts.sign_phase_receipt(evidence, key=key)


def test_receipt_identity_check_outcome_and_verify_phase_chain(evidence):
    from dataclasses import FrozenInstanceError

    ident_data = dict(evidence["identity"])
    ident_data["parent_digests"] = tuple(ident_data["parent_digests"])
    ident = contracts.ReceiptIdentity(**ident_data)
    ok_check = contracts.CheckOutcome("topology", True, "passed", 1, "e" * 64)
    opt_check = contracts.CheckOutcome("reviewer", False, "skipped", 0, "f" * 64)

    # Positive: valid red chain passes with empty error tuple
    assert contracts.verify_phase_chain(ident, (ok_check, opt_check)) == ()

    # Negative: required check failed & non-red phase without parent_digests
    failed_req = contracts.CheckOutcome("contracts", True, "failed", 1, "e" * 64)
    green_no_parent = contracts.ReceiptIdentity(**{**ident_data, "phase": "green", "parent_digests": ()})
    errors = contracts.verify_phase_chain(green_no_parent, (failed_req,))
    assert any("contracts" in err for err in errors)
    assert any("parent" in err.lower() for err in errors)

    # Boundary: empty outcomes & passed check with 0 witnesses
    assert contracts.verify_phase_chain(ident, ()) != ()
    zero_witness = contracts.CheckOutcome("behavior", True, "passed", 0, "e" * 64)
    assert contracts.verify_phase_chain(ident, (zero_witness,)) != ()

    # Resilience: frozen dataclasses & invalid digest rejected
    with pytest.raises(FrozenInstanceError):
        ident.phase = "green"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        ok_check.witness_count = 2  # type: ignore[misc]
    bad_digest = contracts.CheckOutcome("topology", True, "passed", 1, "short")
    assert contracts.verify_phase_chain(ident, (bad_digest,)) != ()



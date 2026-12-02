# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT

import json
import subprocess
from pathlib import Path

import pytest

from tools.orchestration import solo_runner, solo_contracts


def make_candidate(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "calc.py").write_text("def amount():\n    return 1\n", encoding="utf-8")
    test = tmp_path / "test_calc.py"
    test.write_text(
        "from calc import amount\n"
        "def test_price(): assert amount() == 2\n"
        "def test_invalid(): assert amount() >= 0\n"
        "def test_zero(): assert amount() != 0\n"
        "def test_retry():\n    first = amount()\n    assert (first, amount()) in ((1, 1), (2, 2))\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=qa@example.test",
                    "commit", "-qm", "fixture"], cwd=tmp_path, check=True)
    policy = {"run_id": "sample", "policy_version": "strict-1", "attempt": 1,
              "targets": ["calc.py"], "test_inputs": ["test_calc.py"],
              "cases": {f"test_calc.py::{name}": {"scenario": scenario, "target": "calc.py",
                       "expected": expectation} for name, scenario, expectation in [
                       ("test_price", "positive", "amount() == 2"),
                       ("test_invalid", "negative", "amount() >= 0"),
                       ("test_zero", "boundary", "amount() != 0"),
                       ("test_retry", "cli_or_resilience", "(first, amount()) in ((1, 1), (2, 2))")]}}
    manifest = tmp_path / ".synapse" / "certificates" / "M1.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps(policy), encoding="utf-8")
    return tmp_path, manifest, test


candidate = pytest.fixture(make_candidate)


def certify(folder):
    return solo_runner.certify_red_phase("python -m pytest test_calc.py -q", cwd=str(folder),
        milestone_id="M1", require_four_scenarios=True, target_files=["calc.py"])


def test_positive_live_failure_and_signed_targets(candidate):
    root, manifest, _ = candidate
    result = certify(root)
    assert result["status"] == "CERTIFIED_RED"
    proof = json.loads(Path(result["receipt_file"]).read_text(encoding="utf-8"))
    assert proof["format_version"] == 3
    assert solo_contracts.verify_phase_receipt(proof, repo_root=str(root))
    assert proof["failed_ids"] == ["test_calc.py::test_price"]
    assert proof["outcomes"]["test_calc.py::test_price"]["targets"] == ["calc.py"]
    assert set(proof["outcomes"]) == set(json.loads(manifest.read_text())["cases"])
    assert result["checkpoint"]["status"] == "PASS"


def test_negative_unrelated_assertion_cannot_supply_red(candidate):
    root, _, test = candidate
    test.write_text(test.read_text().replace("assert amount() == 2", "assert len('ab') == 4"), encoding="utf-8")
    assert certify(root)["status"] == "UNATTRIBUTED_FAILURE"


def test_boundary_skipped_case_excluded(candidate):
    root, _, test = candidate
    test.write_text("import pytest\n" + test.read_text().replace("def test_zero", "@pytest.mark.skip\ndef test_zero"), encoding="utf-8")
    assert certify(root)["status"] == "MISSING_SCENARIO_WITNESS"


def test_resilience_invalid_manifest_fails_closed(candidate):
    root, manifest, _ = candidate
    manifest.write_text("null", encoding="utf-8")
    assert certify(root)["status"] == "INVALID_CERTIFICATE_POLICY"



@pytest.mark.parametrize(("change", "value"), [
    ("run_id", ""), ("cases", []), ("cases", {}), ("target", "unknown.py"),
    ("expected", ""), ("scenario", "unclassified"), ("id", "other.py::test_price"),
    ("targets", ["subdirectory"]), ("attempt", 0), ("attempt", True), ("policy_version", ""),
])
def test_negative_policy_fields(candidate, change, value):
    root, manifest, _ = candidate
    policy = json.loads(manifest.read_bytes())
    case = policy["cases"]["test_calc.py::test_price"]
    if change in ("target", "expected", "scenario"):
        case[change] = value
    elif change == "id":
        policy["cases"][value] = policy["cases"].pop("test_calc.py::test_price")
    else:
        policy[change] = value
    (root / "subdirectory").mkdir()
    manifest.write_text(json.dumps(policy), encoding="utf-8")
    with pytest.raises(ValueError):
        solo_contracts.read_certificate_policy(manifest, root)


def test_missing_input_and_invalid_milestone(candidate):
    root, manifest, _ = candidate
    with pytest.raises(FileNotFoundError):
        (root / "calc.py").rename(root / "moved.py")
        solo_contracts.read_certificate_policy(manifest, root)
    assert solo_contracts.certificate_policy_path(root, "../certificates/M1") is None


@pytest.mark.parametrize(("fault", "expected_status", "passed"), [
    ("ok", "CERTIFIED_RED", True), ("unrelated", "UNATTRIBUTED_FAILURE", False),
    ("drift", "SNAPSHOT_CHANGED", False), ("write", "INCOMPLETE_PUBLICATION", False),
    ("policy", "INVALID_CERTIFICATE_POLICY", False),
])
def test_resilience_return_matches_evidence(candidate, monkeypatch, fault, expected_status, passed):
    from tools.orchestration import plan_review_auditor

    root, manifest, _ = candidate
    cases = json.loads(manifest.read_bytes())["cases"]
    def observed(cmd, policy, folder):
        return 1, {k: {"outcome": "failed" if c["scenario"]=="positive" else "passed",
                       "when":"call", "executions":1, "targets":[] if fault=="unrelated" else ["calc.py"],
                       "assertions":[c["expected"]], "exception":"AssertionError",
                       "failing_assertion":c["expected"]} for k,c in cases.items()}
    monkeypatch.setattr(solo_contracts, "run_witnessed_pytest", observed)
    if fault == "drift":
        snapshots = iter([("b"*64,"a"*40,"a"*40),("c"*64,"a"*40,"a"*40)])
        monkeypatch.setattr(plan_review_auditor, "compute_review_snapshot_digest", lambda root: next(snapshots))
    if fault == "write":
        monkeypatch.setattr(solo_runner, "record_solo_swarm_event", lambda *a, **kw: {"status":"FAIL"})
    if fault == "policy":
        manifest.write_text("null", encoding="utf-8")
    result = certify(root)
    assert (result.get("status"), result.get("passed")) == (expected_status, passed)


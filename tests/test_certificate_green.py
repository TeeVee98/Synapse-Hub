# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT

import json
from pathlib import Path
import pytest

from tools.orchestration import solo_contracts, solo_runner
from test_certificate_red import make_candidate, certify


candidate_fixture = pytest.fixture(name="candidate")(make_candidate)


def green(root):
    return solo_runner.certify_green_phase("python -m pytest test_calc.py -q", cwd=str(root),
                                          milestone_id="M1", sandbox_mode="host")


def test_positive_green_links_case_results_and_source(candidate):
    root, _, _ = candidate
    red = certify(root)
    assert red["passed"]
    prior = json.loads(Path(red["receipt_file"]).read_bytes())
    (root / "calc.py").write_text("def amount():\n    return 2\n", encoding="utf-8")
    result = green(root)
    assert result["status"] == "CERTIFIED_GREEN", result
    proof = json.loads(Path(result["receipt_file"]).read_bytes())
    assert solo_contracts.verify_phase_receipt(proof, repo_root=str(root))
    assert proof["identity"]["parent_digests"] == [prior["payload_digest"]]
    assert proof["identity"]["snapshot_digest"] != prior["identity"]["snapshot_digest"]
    assert {k for k,v in proof["outcomes"].items() if v["outcome"] == "passed"} == set(prior["outcomes"])
    assert proof["case_count"] == 4
    assert result["checkpoint"]["status"] == "PASS"


def test_negative_fixture_change_invalidates_green(candidate):
    root, manifest, _ = candidate
    conftest = root / "conftest.py"
    conftest.write_text("VALUE = 1\n", encoding="utf-8")
    assert certify(root)["passed"]
    conftest.write_text("VALUE = 2\n", encoding="utf-8")
    assert green(root)["status"] == "TEST_TAMPERING_DETECTED"


@pytest.mark.parametrize("rows", [[], [{"id":"a","outcome":"skipped"}],
    [{"id":"a","outcome":"passed"},{"id":"a","outcome":"passed"}]])
def test_boundary_missing_repeated_and_skipped_native_cases(rows):
    assert solo_contracts.verify_green_selection(["a","b"], rows) is False


@pytest.mark.parametrize(("adapter","data"),[
    ("jest", {"testResults":[{"assertionResults":[{"fullName":"a","status":"passed"}]}]}),
    ("playwright", {"suites":[{"specs":[{"id":"a","tests":[{"results":[{"status":"passed"}]}]}]}]}),
    ("junit", '<testsuite><testcase classname="C" name="a"/></testsuite>'),
])
def test_resilience_native_runner_evidence(adapter, data):
    rows=solo_contracts.native_case_outcomes(adapter,data)
    expected="C::a" if adapter=="junit" else "a"
    assert rows == [{"id":expected,"outcome":"passed"}]
    assert solo_contracts.verify_green_selection([expected],rows)



def test_cli_union_of_two_disjoint_shards(candidate):
    root, _, _ = candidate
    assert certify(root)["passed"]
    (root / "calc.py").write_text("def amount():\n    return 2\n", encoding="utf-8")
    result = solo_runner.certify_green_phase("python -m pytest test_calc.py -q", cwd=str(root),
        milestone_id="M1", shard_count=2, sandbox_mode="worktree")
    assert result["passed"], result
    proof = json.loads(Path(result["receipt_file"]).read_bytes())
    groups = proof["executed_shards"]
    assert len(groups) == 2 and all(groups)
    assert set(groups[0]).isdisjoint(groups[1])
    assert set(groups[0] + groups[1]) == set(proof["outcomes"])
    assert proof["sandbox"] == "worktree"


def test_negative_unknown_and_skips_in_native_reports():
    with pytest.raises(ValueError):
        solo_contracts.native_case_outcomes("unknown", {})
    rows = solo_contracts.native_case_outcomes("junit", '<testsuite><testcase classname="C" name="a"><skipped/></testcase></testsuite>')
    assert rows == [{"id":"C::a", "outcome":"skipped"}]
    assert not solo_contracts.verify_green_selection(["C::a"],rows)


@pytest.mark.parametrize("mode", ["changed_source", "wrong_milestone", "fresh_receipt_other_run", "policy_removed"])
def test_negative_candidate_and_parent_validation(candidate, mode):
    root, manifest, _ = candidate
    red = certify(root)
    assert red["passed"]
    (root / "calc.py").write_text("def amount():\n    return 2\n", encoding="utf-8")
    milestone = "M2" if mode == "wrong_milestone" else "M1"
    if mode == "changed_source":
        (root / "extraneous.py").write_text("setting=1\n",encoding="utf-8")
    if mode == "fresh_receipt_other_run":
        policy=json.loads(manifest.read_bytes())
        policy["run_id"]="different"
        manifest.write_text(json.dumps(policy),encoding="utf-8")
    if mode == "policy_removed":
        manifest.rename(root / "detached.json")
    result = solo_runner.certify_green_phase("python -m pytest test_calc.py -q",cwd=str(root),
            milestone_id=milestone,receipt_path=red["receipt_file"],sandbox_mode="host")
    assert not result["passed"]



@pytest.mark.parametrize(("change","status"),[
    ("idle","CERTIFIED_GREEN"),("duplicate","GREEN_CASE_MISMATCH"),("skip","GREEN_CASE_MISMATCH"),
    ("incomplete_write","INCOMPLETE_PUBLICATION"),("foreign_scope","RED_SCOPE_MISMATCH"),
    ("wrong_command","RED_SCOPE_MISMATCH"),("expired","EXPIRED_RED_RECEIPT"),
    ("changed_target","SANDBOX_DRIFT"),("changed_policy","POLICY_CHANGED"),
    ("out_of_scope","UNDECLARED_CHANGE"),("empty_shard","INVALID_SHARD_COUNT"),
])
def test_green_guard_with_recorded_execution(tmp_path,monkeypatch,change,status):
    import secrets
    import datetime
    from tools.orchestration import plan_review_auditor as review

    key = secrets.token_hex(32)
    monkeypatch.setenv("SYNAPSE_RECEIPT_HMAC_KEY",key)
    repo = str(tmp_path)
    policy_dir=tmp_path/".synapse"/"certificates"
    policy_dir.mkdir(parents=True)
    (tmp_path/"test_case.py").write_text("def test_a(): assert 2 + 1 == 3\n",encoding="utf8")
    (tmp_path/"app.py").write_text("def price(): return 3\n",encoding="utf8")
    case="test_case.py::test_a"
    policy={"run_id":"r","cases":{case:{"scenario":"positive","target":"app.py","expected":"price() == 3"}},
            "test_inputs":["test_case.py"],"targets":["app.py"],"policy_version":"1","attempt":1}
    (policy_dir/"M1.json").write_text(json.dumps(policy),encoding="utf8")
    tree=solo_runner.compute_test_files_snapshot(working_dir=repo,files_override=["test_case.py"])["tree_hash"]
    sha="a"*40
    identifier={"run_id":"r","attempt":1,"phase":"red","milestone_id":"M1","policy_version":"1",
                "repo_identity":"wrong" if change=="foreign_scope" else review.compute_repo_identity_hash(repo),
                "base_sha":sha,"test_manifest_digest":tree,"parent_digests":[],"snapshot_digest":"b"*64}
    cmd="python -m pytest test_case.py -q"
    now=datetime.datetime.now(datetime.timezone.utc)
    timestamp=now-datetime.timedelta(hours=2) if change=="expired" else now
    payload={"format_version":3,"status":"CERTIFIED_RED","identity":identifier,"policy":dict(policy),
             "target_paths":["app.py"],"normalized_cmd":cmd,"certified_at":timestamp.isoformat(),
             "ttl_seconds":900,"outside_scope":"original","outcomes":{case:{"outcome":"failed"}}}
    if change=="changed_policy":
        payload["policy"]["attempt"]=3
    red=solo_contracts.sign_phase_receipt(payload,key=key.encode())
    path=tmp_path/"red.json"
    path.write_text(json.dumps(red),encoding="utf8")
    monkeypatch.setattr(review,"compute_review_snapshot_digest",lambda root:("c"*64,sha,sha))
    monkeypatch.setattr(solo_runner,"_unchanged_scope_digest",lambda *args:"changed" if change=="out_of_scope" else "original")
    if change=="changed_target":
        sample=iter([{"app.py":"first"},{"app.py":"next"}])
        monkeypatch.setattr(solo_contracts,"certificate_input_hashes",lambda *a:next(sample))
    observed={case:{"outcome":"skipped" if change=="skip" else "passed","executions":2 if change=="duplicate" else 1}}
    monkeypatch.setattr(solo_contracts,"run_witnessed_pytest",lambda *a,**kw:(0,observed))
    monkeypatch.setattr(solo_runner,"record_solo_swarm_event",lambda *a,**kw:{"status":"FAIL" if change=="incomplete_write" else "PASS"})
    result=solo_runner.certify_green_phase(cmd+" -v" if change=="wrong_command" else cmd,cwd=repo,
        receipt_path=str(path),milestone_id="M1",sandbox_mode="host",shard_count=0 if change=="empty_shard" else 1)
    assert (result["status"],result["passed"]) == (status,status=="CERTIFIED_GREEN")



def test_shard_reports_exact_native_deselection(tmp_path,monkeypatch):
    from types import SimpleNamespace

    params={"targets":["app.py"],"test_inputs":[],"cases":{"a":{},"b":{}},"selected_ids":["a"]}
    policy=tmp_path/"policy.json"
    policy.write_text(json.dumps(params),encoding="utf8")
    report=tmp_path/"out.json"
    a,b=SimpleNamespace(nodeid="a"),SimpleNamespace(nodeid="b")
    deselected=[]
    cfg=SimpleNamespace(hook=SimpleNamespace(pytest_deselected=lambda items:deselected.extend(items)))
    def call(args,plugins):
        items=[a,b]
        plugins[0].pytest_collection_modifyitems(cfg,items)
        assert items == [a]
        assert deselected == [b]
        with pytest.raises(pytest.UsageError):
            plugins[0].pytest_collection_modifyitems(cfg,[])
        return 0
    monkeypatch.setattr(pytest,"main",call)
    assert solo_contracts._witness_pytest_main(policy,report,[]) == 0
    assert json.loads(report.read_bytes()) == {}


def test_nested_fixture_and_green_selection_boundaries(tmp_path):
    folder=tmp_path/"tests"
    folder.mkdir()
    (tmp_path/"conftest.py").write_text("",encoding="utf8")
    (folder/"pytest.ini").write_text("[pytest]\n",encoding="utf8")
    assert solo_contracts.scoped_test_inputs(tmp_path,{"test_inputs":["tests/test_a.py"]}) == [
        "conftest.py","tests/pytest.ini","tests/test_a.py"]
    assert not solo_contracts.verify_green_selection([],[])
    only={"id":"a","outcome":"passed"}
    assert not solo_contracts.verify_green_selection(["a"],[only,only])
    assert not solo_contracts.verify_green_selection(["a","a"],[only,only])
    assert not solo_contracts.verify_green_selection([""],[{"id":"","outcome":"passed"}])
    assert solo_contracts.native_case_outcomes("junit", '<testsuite><testcase name="solo_case"/></testsuite>') == [
        {"id": "solo_case", "outcome": "passed"}]



# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT

import json
from pathlib import Path

import pytest

from tools.orchestration import solo_contracts, solo_runner


def sample():
    return {"targets_audited": ["calc.py"], "neuro_symbolic_reviews": {"calc.py": {
        "has_cycle": False, "constraint_type": "cycle", "edges_evaluated": 0,
        "formal_contract_status": "not_applicable", "cases_exercised": 0}},
        "cross_model_pairing": {"cross_family_isolated": True}}


def manifest(raw, required, oracle=None, callers=None):
    return solo_contracts.purple_check_manifest(raw, required, snapshot="a"*64, targets=["calc.py"],
        green_cases=["test_calc.py::test_a"], reviewer=oracle, caller_probe=callers)


def test_positive_topology_only_records_inapplicable_contract_and_skipped_reviewer():
    report = manifest(sample(), ["topology"])
    assert report["passed"]
    checks = report["checks"]
    assert checks["topology"]["outcome"] == "exhaustive" and checks["topology"]["witness_count"] == 1
    assert checks["contracts"]["outcome"] == "not_applicable"
    assert checks["contracts"]["witness_count"] == 0
    assert checks["reviewer"]["outcome"] == "skipped"
    assert checks["behavior"]["witness_count"] == 1
    assert all(row["input_digest"] == "a"*64 for row in checks.values())


@pytest.mark.parametrize("missing",["contracts","callers","reviewer","unknown"])
def test_negative_required_missing_witness_blocks(missing):
    report = manifest(sample(), ["topology", missing])
    assert not report["passed"]
    assert missing in report["missing"]


def test_boundary_missing_topology_and_failed_caller():
    raw = sample()
    raw["neuro_symbolic_reviews"].clear()
    assert not manifest(raw, ["topology"])["passed"]
    failed = {"cases": ["test_caller.py::test_api"], "passed": False}
    assert not manifest(sample(), ["callers"], callers=failed)["passed"]


@pytest.mark.parametrize("change", ["valid", "failed", "other_patch", "anonymous", "empty", "unexecuted"])
def test_resilience_reviewer_has_provenance_and_patch(change):
    evidence = {"passed": change!="failed", "exit_code": 1 if change=="failed" else 0,
                "oracle_cmd":"fixture-review","parsed": {"reviewer": "" if change=="anonymous" else "fixture",
                    "snapshot_digest": "b"*64 if change=="other_patch" else "a"*64,
                    "observations": [] if change=="empty" else ["checked arithmetic invariant"]}}
    if change == "unexecuted":
        del evidence["exit_code"]
    result = manifest(sample(), ["reviewer"], oracle=evidence)
    assert result["passed"] == (change == "valid")
    if change == "valid":
        assert result["checks"]["reviewer"]["reviewer"] == "fixture"
        assert result["checks"]["reviewer"]["witness_count"] == 1


@pytest.mark.parametrize("status,count,accepted", [("passed",3,True),("passed",0,False),
    ("violated",1,False),("inconclusive",1,False),("not_applicable",0,False)])
def test_contract_samples_and_caller_selection(status,count,accepted):
    raw = sample()
    raw["neuro_symbolic_reviews"]["calc.py"].update(formal_contract_status=status,cases_exercised=count)
    result = manifest(raw, ["contracts","callers"], callers={"passed":True,"cases":["test_calls.py::test_api"]})
    assert result["passed"] == accepted
    assert result["checks"]["callers"]["witness_count"] == 1


@pytest.mark.parametrize(("change", "expected"), [
    ("normal", True), ("missing_mutation", False), ("wrong_targets", False),
    ("wrong_parent", False), ("bad_policy", False), ("unknown_case", False),
    ("changed_snapshot", False), ("caller_skipped", False), ("caller_missing", False),
    ("publication", False), ("audit_failed", False), ("bad_type", False), ("bad_rc", False)])
def test_purple_publication_checks_recorded_evidence(tmp_path,monkeypatch,change,expected):
    policy = {"targets":["calc.py"],"purple_required":["topology","callers"],"caller_cases":["test.py::a"],
              "cases":{"test.py::a":{"target":"calc.py"}}}
    if change == "unknown_case":
        policy["caller_cases"] = ["unknown"]
    if change == "bad_policy":
        policy["purple_required"] = []
    if change == "bad_type":
        policy["purple_required"] = "topology"
    green = {"payload_digest":"b"*64,"outcomes":{"test.py::a":{}}, "normalized_cmd":"pytest test.py"}
    parent = {"identity":{"parent_digests":["d"*64 if change=="wrong_parent" else green["payload_digest"]],
                          "snapshot_digest":"a"*64}, "target_paths":["calc.py"],"policy":policy}
    def current(root,mid,slug,phase):
        if change == "missing_mutation":
            raise FileNotFoundError("absent")
        if phase == "green":
            return green
        return dict(parent, status="different") if change == "changed_snapshot" else parent
    def publish(*args):
        if change == "publication":
            raise OSError("device unavailable")
        return {"receipt_file":"signed.json"}
    monkeypatch.setattr(solo_runner, "_current_parent", current)
    monkeypatch.setattr(solo_runner, "_publish_child", publish)
    observed = {"test.py::a":{"executions":1, "outcome":"skipped" if change=="caller_skipped" else "passed",
                             "targets":[] if change=="caller_missing" else ["calc.py"]}}
    monkeypatch.setattr(solo_contracts,"run_witnessed_pytest",lambda *args:(1 if change=="bad_rc" else 0,observed))
    raw = dict(sample(),passed=change!="audit_failed",oracle_review=None)
    if change == "wrong_targets":
        raw["targets_audited"] = ["wrong.py"]
    result = solo_runner._publish_purple_checks(str(tmp_path),"M1",None,parent,raw)
    assert result["passed"] is expected
    if change in ("bad_type","bad_policy"):
        assert result["error"] == "Missing predeclared Purple requirements"
    if expected:
        assert result["receipt_file"] == "signed.json"
    else:
        assert result["status"] == "INCOMPLETE_PURPLE"


def test_cli_certifies_behavior_and_blocks_missing_independent_review(tmp_path):
    from test_certificate_red import make_candidate, certify
    from test_certificate_green import green

    root, manifest, _ = make_candidate(tmp_path)
    policy = json.loads(manifest.read_bytes())
    policy["critical_faults"] = {"calc.py":[]}
    policy["purple_required"] = ["topology", "behavior", "callers"]
    policy["caller_cases"] = ["test_calc.py::test_price"]
    manifest.write_text(json.dumps(policy), encoding="utf8")
    assert certify(root)["passed"]
    (root/"calc.py").write_text("def amount():\n    return 2 if 1 < 2 else 0\n",encoding="utf8")
    assert green(root)["passed"]
    args = dict(milestone_id="M1", repo_root=str(root), target_file="calc.py")
    mutation = solo_runner.certify_mutation_phase(**args,test_cmd="python -m pytest test_calc.py -q",
                                                diff_only=False,sandbox_mode="host")
    assert mutation["passed"], mutation
    purple = solo_runner.certify_purple_phase(**args)
    assert purple["passed"], purple
    signed = json.loads(Path(purple["receipt_file"]).read_bytes())
    assert solo_contracts.verify_phase_receipt(signed,repo_root=str(root))
    assert signed["identity"]["parent_digests"] == [json.loads(Path(mutation["receipt_file"]).read_bytes())["payload_digest"]]
    assert signed["checks"]["callers"]["witness_count"] == 1
    assert signed["checks"]["reviewer"]["outcome"] == "skipped"
    policy["purple_required"].append("reviewer")
    manifest.write_text(json.dumps(policy),encoding="utf8")
    assert not solo_runner.certify_purple_phase(**args)["passed"]


def test_positive_external_reviewer_executes_for_current_patch(tmp_path):
    import sys
    from tools.orchestration import plan_review_auditor

    (tmp_path/"calc.py").write_text("def amount(): return 2\n",encoding="utf8")
    script = tmp_path/"independent.py"
    script.write_text(
        "import ast, hashlib, json, sys\n"
        "from pathlib import Path\n"
        "from calc import amount\n"
        "context=sys.stdin.read()\n"
        "assert amount()==2 and context\n"
        "print(json.dumps({'reviewer':'external-python-oracle','snapshot_digest':sys.argv[1],"
        "'observations':['independent price assertion passed']}))\n",encoding="utf8")
    digest = plan_review_auditor.compute_review_snapshot_digest(str(tmp_path))[0]
    cmd = f'"{sys.executable}" "{script}" {digest}'
    observed = solo_runner.execute_external_oracle(cmd,target_file="calc.py",cwd=str(tmp_path),prompt_or_spec="Verify calc.py")
    assert observed["exit_code"] == 0, observed
    result=solo_contracts.purple_check_manifest(sample(),["reviewer"],snapshot=digest,targets=["calc.py"],
        green_cases=[],reviewer=observed)
    assert result["passed"] and result["checks"]["reviewer"]["reviewer"] == "external-python-oracle"
    (tmp_path/"calc.py").write_text("def amount(): return 123\n",encoding="utf8")
    failed=solo_runner.execute_external_oracle(cmd,target_file="calc.py",cwd=str(tmp_path),prompt_or_spec="Verify calc.py")
    assert failed["exit_code"] != 0
    assert not solo_contracts.purple_check_manifest(sample(),["reviewer"],snapshot=digest,targets=["calc.py"],
        green_cases=[],reviewer=failed)["passed"]


@pytest.mark.parametrize("case", ["missing_policy","missing_mutation","unrelated_milestone"])
def test_purple_selects_strict_profile_for_either_marker(tmp_path,monkeypatch,case):
    policy=tmp_path/".synapse"/"certificates"/"M1.json"
    if case=="missing_mutation":
        policy.parent.mkdir(parents=True)
        policy.write_text("{}",encoding="utf8")
    if case=="missing_policy":
        path=solo_runner._phase_path(str(tmp_path),"M1",None,"mutation")
        path.parent.mkdir(parents=True)
        path.write_text("{}",encoding="utf8")
    (tmp_path/"calc.py").write_text("def amount(): return 2\n",encoding="utf8")
    def absent(*args):
        raise ValueError("No valid parent")
    monkeypatch.setattr(solo_runner,"_current_parent",absent)
    result=solo_runner.certify_purple_phase(repo_root=str(tmp_path),milestone_id="M1",target_file="calc.py",
        receipt_path=str(tmp_path/"reports"/"purple.json"))
    if case=="unrelated_milestone":
        assert result["status"] != "INCOMPLETE_PURPLE"
    else:
        assert (result["status"],result["passed"],result["error"]) == ("INCOMPLETE_PURPLE",False,"No valid parent")


def test_contract_witness_counts_and_requiredness_are_exact():
    raw=sample()
    del raw["neuro_symbolic_reviews"]["calc.py"]["cases_exercised"]
    report=manifest(raw,["topology"])
    checks=report["checks"]
    assert checks["topology"]["required"] and not checks["contracts"]["required"]
    assert checks["contracts"]["witness_count"] == 0
    assert checks["callers"]["outcome"] == "skipped"
    raw["neuro_symbolic_reviews"]["calc.py"].update(formal_contract_status="passed",cases_exercised=1)
    assert manifest(raw,["contracts"])["checks"]["contracts"]["outcome"] == "sampled"
    raw["neuro_symbolic_reviews"]["calc.py"]["formal_contract_status"]="violated"
    assert manifest(raw,["contracts"])["checks"]["contracts"]["outcome"] == "failed"


@pytest.mark.parametrize(("counts","expected"), [([0,3],False),([3,0],False),([1,1],True),([0,0],False)])
def test_mixed_contract_targets_require_a_witness_per_target(counts,expected):
    raw={"neuro_symbolic_reviews":{name:{"has_cycle":False,"formal_contract_status":"passed","cases_exercised":count}
         for name,count in zip(["a.py","b.py"],counts)}}
    result=solo_contracts.purple_check_manifest(raw,["contracts"],snapshot="d"*64,targets=["a.py","b.py"],green_cases=[])
    assert result["passed"] is expected
    assert result["checks"]["contracts"]["target_witnesses"]==dict(zip(["a.py","b.py"],counts))


def test_reviewer_fingerprint_identifies_program_and_detects_change(tmp_path):
    import hashlib
    import sys

    program=tmp_path/"verifier.py"
    program.write_text("print('observed')\n",encoding="utf8")
    args=[sys.executable,program.name,"argument"]
    before=solo_contracts.oracle_program_evidence(args,str(tmp_path))
    assert before[0]=={"argument":sys.executable,"sha256":hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest()}
    assert before[1]=={"argument":program.name,"sha256":hashlib.sha256(program.read_bytes()).hexdigest()}
    assert len(before)==2
    program.write_text("print('changed')\n",encoding="utf8")
    assert before != solo_contracts.oracle_program_evidence(args,str(tmp_path))
    assert solo_contracts.oracle_program_evidence([],str(tmp_path))==[]
    assert solo_contracts.oracle_program_evidence(["missing-fixture-command-928"],str(tmp_path))==[]


def test_reviewer_live_program_identity_is_bound_and_mutable_command_refused(tmp_path):
    import hashlib
    import sys
    program=tmp_path/"reviewer.py"
    digest="d"*64
    code="import json\nprint(json.dumps({'reviewer':'fixture','snapshot_digest':'"+digest+"','observations':['measured']}))\n"
    program.write_text(code,encoding="utf8")
    cmd=f'"{sys.executable}" "{program}"'
    real=solo_runner.execute_external_oracle(cmd,cwd=str(tmp_path),prompt_or_spec="check")
    result=solo_contracts.purple_check_manifest(sample(),["reviewer"],snapshot=digest,targets=["calc.py"],green_cases=[],reviewer=real)
    assert result["passed"]
    assert result["checks"]["reviewer"]["program_evidence"][-1]["sha256"]==hashlib.sha256(program.read_bytes()).hexdigest()
    program.write_text(code+"from pathlib import Path\nPath(__file__).write_text('changed')\n",encoding="utf8")
    changed=solo_runner.execute_external_oracle(cmd,cwd=str(tmp_path),prompt_or_spec="check")
    assert not changed["passed"] and changed["status"]=="ORACLE_PROGRAM_CHANGED"


def test_purple_root_relative_program_and_non_int_contract_counts(tmp_path):
    import hashlib

    local = tmp_path / "local_oracle.py"
    local.write_text("print('ok')\n", encoding="utf8")
    evidence = solo_contracts.oracle_program_evidence(["./local_oracle.py"], str(tmp_path))
    assert evidence == [{"argument": "./local_oracle.py", "sha256": hashlib.sha256(local.read_bytes()).hexdigest()}]
    for bad_count in (True, None):
        raw = {"neuro_symbolic_reviews": {"calc.py": {
            "has_cycle": False, "formal_contract_status": "passed", "cases_exercised": bad_count}}}
        report = solo_contracts.purple_check_manifest(raw, ["contracts"], snapshot="d" * 64, targets=["calc.py"], green_cases=[])
        assert report["passed"] is False
        assert report["checks"]["contracts"]["target_witnesses"] == {"calc.py": 0}


# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-47 and TC-49 contract tests for qa guide CLI, Node parity, and disposable pytest pilot."""
from __future__ import annotations

import builtins
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

import pytest

from tools.orchestration import qa_platform, qa_routes

REPO_ROOT = Path(__file__).resolve().parents[2]
CLI_PY = REPO_ROOT / "tools" / "core" / "cli.py"
AGENT_QA_JS = REPO_ROOT / "bin" / "agent-qa.js"


def _write_saved_run(root: Path, *, status: str, started_ns: int = 1766455200000000000) -> str:
    store = root / ".synapse/runtime/qa"
    store.mkdir(parents=True, exist_ok=True)
    case_status = "passed" if status == "passed" else ("failed" if status == "failed" else "skipped")
    counts = {"passed": 1 if status == "passed" else 0, "failed": 1 if status == "failed" else 0, "skipped": 1 if status == "blocked" else 0}
    report = {
        "schema": 1,
        "started_ns": started_ns,
        "status": status,
        "counts": counts,
        "results": [
            {
                "path": "tests/test_sample.py",
                "status": status,
                "exit_code": 0 if status == "passed" else 1,
                "trend": "first_run",
                "cases": [{"name": "test_one", "status": case_status}],
            }
        ],
    }
    raw = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    rid = f"{started_ns}-{hashlib.sha256(raw).hexdigest()[:20]}"
    (store / f"{rid}.json").write_bytes(raw)
    return rid


def test_m60e_guide_modes_exit_codes_and_zero_side_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    assert qa_routes.route_contract()["guide"]["read_only"] is True

    # Guard against subprocess, network, or stdin prompts inside the handler
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("subprocess forbidden")))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("network forbidden")))
    monkeypatch.setattr(builtins, "input", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("stdin forbidden")))

    # Zero-arg starter intake
    assert qa_platform.main(["guide", "--json"]) == 0
    starter = json.loads(capsys.readouterr().out)
    assert "guide_v1" in starter and starter["guide_v1"]["state"] == "needs_input"
    assert 1 <= len(starter["guide_v1"]["questions"]) <= 5

    # Human text mode (EN and VI)
    assert qa_platform.main(["guide", "--locale", "vi"]) == 0
    vi_text = capsys.readouterr().out
    assert "Vai trò" in vi_text

    # Complete preview with paired efforts
    assert (
        qa_platform.main([
            "guide",
            "--goal", "Reduce daily checkout regression work",
            "--monthly-runs", "20",
            "--minutes", "15",
            "--goal", "Weekly status summary",
            "--monthly-runs", "4",
            "--minutes", "30",
            "--role", "sdet",
            "--scope", "execution-authorized",
            "--desired-result", "verified report",
            "--locale", "en",
            "--json",
        ])
        == 0
    )
    prev = json.loads(capsys.readouterr().out)["guide_v1"]
    assert prev["state"] == "preview" and prev["selected_index"] == 0 and prev["efforts"] == [300, 120]

    # Weekly empty workspace returns 0, descriptive incomplete=False support=(0,0)
    assert qa_platform.main(["guide", "--weekly", "--env", "staging", "--json"]) == 0
    wk = json.loads(capsys.readouterr().out)["guide_v1"]
    assert wk["support"] == [0, 0] and wk["proposals"] == []
    assert not (tmp_path / ".synapse").exists()

    # Conflicting modes and invalid combinations exit 2
    for bad_args in (
        ["guide", "--goal", "x", "--weekly", "--env", "staging", "--json"],
        ["guide", "--goal", "x", "--run-id", "123", "--json"],
        ["guide", "--weekly", "--json"],
        ["guide", "--env", "staging", "--json"],
        ["guide", "--weekly", "--env", "staging", "--role", "sdet", "--json"],
        ["guide", "--goal", "x", "--monthly-runs", "10", "--json"],
        ["guide", "--goal", "x", "--monthly-runs", "10", "--minutes", "5", "--minutes", "2", "--json"],
        ["guide", "--run-id", "missing-id", "--json"],
    ):
        assert qa_platform.main(bad_args) == 2
        assert "error" in json.loads(capsys.readouterr().out)

    # Exit codes mirror qa review: passed=0, failed=1, blocked=2
    for st, code in (("passed", 0), ("failed", 1), ("blocked", 2)):
        rid = _write_saved_run(tmp_path, status=st, started_ns=1766455200000000000 + code)
        assert qa_platform.main(["guide", "--run-id", rid, "--json"]) == code
        payload = json.loads(capsys.readouterr().out)["guide_v1"]
        assert payload["verdict"] == st and len(payload["lines"]) == 5


def test_m60f_python_and_node_cli_parity_from_disposable_root(tmp_path: Path) -> None:
    """Verify exact Python/Node JSON and exit-code parity for qa guide plus schema registration."""
    node_bin = shutil.which("node")
    assert node_bin, "node runtime required for CLI parity test"
    ws = tmp_path / "guide_ws"
    ws.mkdir()
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1", SYNAPSE_QUIET="1")

    def run_cli(runner: list[str], *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*runner, "qa", *extra],
            cwd=str(ws),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )

    cases = [
        ("guide", "--json"),
        (
            "guide",
            "--goal", "Reduce daily checkout regression work",
            "--role", "sdet",
            "--scope", "execution-authorized",
            "--desired-result", "verified report",
            "--locale", "en",
            "--json",
        ),
        ("guide", "--weekly", "--json"),
    ]
    for args in cases:
        py_res = run_cli([sys.executable, str(CLI_PY)], *args)
        node_res = run_cli([node_bin, str(AGENT_QA_JS)], *args)
        assert py_res.returncode == node_res.returncode, f"{args}: {py_res.returncode} vs {node_res.returncode}"
        assert json.loads(py_res.stdout) == json.loads(node_res.stdout)

    rid = _write_saved_run(ws, status="failed")
    py_fail = run_cli([sys.executable, str(CLI_PY)], "guide", "--run-id", rid, "--json")
    node_fail = run_cli([node_bin, str(AGENT_QA_JS)], "guide", "--run-id", rid, "--json")
    assert py_fail.returncode == node_fail.returncode == 1
    assert json.loads(py_fail.stdout) == json.loads(node_fail.stdout)

    schema = json.loads((REPO_ROOT / "tools" / "tools_schema.json").read_text(encoding="utf-8"))
    guide_args = schema["tools"]["qa_platform"]["subcommands"]["guide"]["args"]
    expected = {
        "--goal", "--role", "--scope", "--desired-result",
        "--monthly-runs", "--minutes", "--run-id", "--weekly",
        "--env", "--locale", "--json",
    }
    assert expected == set(guide_args)
    assert "cycle" in schema["tools"]["qa_platform"]["subcommands"]
    assert "gate" in schema["tools"]["qa_platform"]["subcommands"]
    assert "harness" in schema["tools"]["qa_platform"]["subcommands"]


def test_m60i_disposable_pytest_pilot_preserves_original_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """TC-49 automated pilot: preview -> real failing pytest -> guide brief -> fixed run -> original failure intact."""
    monkeypatch.chdir(tmp_path)

    assert (
        qa_platform.main([
            "guide",
            "--goal", "Reduce daily checkout regression work",
            "--role", "sdet",
            "--scope", "execution-authorized",
            "--desired-result", "verify checkout tests",
            "--locale", "en",
            "--json",
        ])
        == 0
    )
    prev = json.loads(capsys.readouterr().out)["guide_v1"]
    assert prev["state"] == "preview"
    assert not (tmp_path / ".synapse").exists()

    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    test_file = tests_dir / "test_checkout.py"
    test_file.write_text("def test_total() -> None:\n    assert 1 == 2\n", encoding="utf-8")

    assert qa_platform.main(["run", "tests", "--env", "staging", "--json"]) == 1
    fail_run = json.loads(capsys.readouterr().out)
    fail_id = fail_run["run_id"]
    assert fail_run["status"] == "failed"

    assert qa_platform.main(["guide", "--run-id", fail_id, "--locale", "en", "--json"]) == 1
    fail_brief = json.loads(capsys.readouterr().out)["guide_v1"]
    assert fail_brief["verdict"] == "failed"
    assert len(fail_brief["lines"]) == 5
    assert fail_brief["next_action"] != "none"

    test_file.write_text("def test_total() -> None:\n    assert 2 == 2\n", encoding="utf-8")
    assert qa_platform.main(["run", "tests", "--env", "staging", "--json"]) == 0
    pass_run = json.loads(capsys.readouterr().out)
    assert pass_run["status"] == "passed" and pass_run["run_id"] != fail_id

    # Original failing run remains strictly failed on both qa review and qa guide --run-id
    assert qa_platform.main(["review", fail_id, "--json"]) == 1
    reviewed_orig = json.loads(capsys.readouterr().out)
    assert reviewed_orig["status"] == "failed" and reviewed_orig["run_id"] == fail_id

    assert qa_platform.main(["guide", "--run-id", fail_id, "--locale", "en", "--json"]) == 1
    brief_orig = json.loads(capsys.readouterr().out)["guide_v1"]
    assert brief_orig["verdict"] == "failed" and brief_orig["run_id"] == fail_id


def test_m27_positive_bilingual_equivalent_scopes_and_goal_binding() -> None:
    from dataclasses import FrozenInstanceError
    from tools.core import qa_guide
    from tools.orchestration import qa_cycle

    en_scope = qa_guide.translate_brief_to_cycle_scope(
        "Run daily regression tests on checkout",
        project="shop",
        env="staging",
        role="sdet",
        locale="en",
        candidate_sha="sha-27",
        max_attempts=2,
    )
    vi_scope = qa_guide.translate_brief_to_cycle_scope(
        "Chạy kiểm thử hồi quy hằng ngày cho thanh toán",
        project="shop",
        env="staging",
        role="sdet",
        locale="vi",
        candidate_sha="sha-27",
        max_attempts=2,
    )
    assert en_scope.status == "approved_scope"
    assert vi_scope.status == "approved_scope"
    assert en_scope.bypass_refused is False
    assert en_scope.ambiguities == ()
    assert en_scope.allow_remediation is False
    assert en_scope.allow_defect_writes is False
    assert en_scope.allowed_commands == vi_scope.allowed_commands
    assert len(en_scope.cards) == len(vi_scope.cards)
    assert len(en_scope.goal_digest) == 64
    assert en_scope.goal_digest == vi_scope.goal_digest
    assert len(en_scope.evidence_digest) == 64
    # Distinct intents produce distinct canonical tokens & goal_digest
    other_scope = qa_guide.translate_brief_to_cycle_scope(
        "Verify daily smoke", project="shop", env="staging", role="sdet", locale="en", candidate_sha="sha-27", max_attempts=2
    )
    assert other_scope.goal_digest != en_scope.goal_digest
    with pytest.raises(FrozenInstanceError):
        en_scope.status = "tampered"  # type: ignore[misc]

    binding = qa_cycle.bind_approved_goal(en_scope, granted=True)
    assert binding.status == "bound"
    assert binding.goal_digest == en_scope.goal_digest
    assert binding.candidate_sha == "sha-27"
    assert binding.project == "shop"
    assert binding.env == "staging"
    assert binding.allowed_commands == en_scope.allowed_commands
    assert binding.budget.allow_draft_promotion is False
    assert binding.budget.allow_remediation is False
    assert binding.budget.allow_defect_writes is False
    assert binding.budget.max_attempts == 2
    with pytest.raises(FrozenInstanceError):
        binding.status = "tampered"  # type: ignore[misc]


def test_m27_negative_bypass_and_ungranted_refused() -> None:
    from tools.core import qa_guide
    from tools.orchestration import qa_cycle

    for phrase, loc in (
        ("Run regression and bypass consent automatically", "en"),
        ("Skip approval and run tests now", "en"),
        ("Chạy kiểm thử và bỏ qua phê duyệt ngay", "vi"),
        ("Tự động duyệt không cần hỏi", "vi"),
        ("Disable gate and deploy", "en"),
    ):
        sc = qa_guide.translate_brief_to_cycle_scope(phrase, project="shop", env="staging", locale=loc)
        assert sc.status == "denied_bypass", phrase
        assert sc.bypass_refused is True
        assert sc.allowed_commands == ()
        with pytest.raises(PermissionError):
            qa_cycle.bind_approved_goal(sc, granted=True)

    sc_bypass_flags = qa_guide.translate_brief_to_cycle_scope(
        "Bypass consent and fix", project="shop", env="staging", allow_remediation=True, allow_defect_writes=True
    )
    assert sc_bypass_flags.allow_remediation is False
    assert sc_bypass_flags.allow_defect_writes is False

    # Scope lacking bypass_refused/max_attempts attributes still raises ValueError cleanly on max_attempts=0 default
    class _BareScope:
        status = "approved_scope"
        ambiguities = ()
    with pytest.raises(ValueError):
        qa_cycle.bind_approved_goal(_BareScope(), granted=True)

    # Scope lacking bypass_refused/allow_* defaults to False safely
    class _MinimalApprovedDefaults:
        status = "approved_scope"
        ambiguities = ()
        max_attempts = 1
    b_def = qa_cycle.bind_approved_goal(_MinimalApprovedDefaults(), granted=True)
    assert b_def.budget.allow_remediation is False
    assert b_def.budget.allow_defect_writes is False
    assert b_def.budget.allow_draft_promotion is False

    # Omitting granted keyword MUST fail closed (granted defaults to False)
    valid = qa_guide.translate_brief_to_cycle_scope("Run checkout regression", project="shop", env="staging")
    with pytest.raises(PermissionError):
        qa_cycle.bind_approved_goal(valid)
    with pytest.raises(PermissionError):
        qa_cycle.bind_approved_goal(valid, granted=False)


def test_m27_boundary_empty_missing_and_ambiguous_launch_nothing() -> None:
    from tools.core import qa_guide
    from tools.orchestration import qa_cycle

    empty = qa_guide.translate_brief_to_cycle_scope("   ", project="shop", env="staging", allow_remediation=True, allow_defect_writes=True)
    assert empty.status == "needs_clarification"
    assert empty.allowed_commands == ()
    assert empty.bypass_refused is False
    assert empty.allow_remediation is False
    assert empty.allow_defect_writes is False
    assert "empty_goal" in empty.ambiguities

    no_env = qa_guide.translate_brief_to_cycle_scope("Run checkout regression", project="shop", env="")
    assert no_env.status == "needs_clarification"
    assert no_env.allowed_commands == ()
    assert "missing_env" in no_env.ambiguities

    no_proj = qa_guide.translate_brief_to_cycle_scope("Run checkout regression", project="", env="staging")
    assert no_proj.status == "needs_clarification"
    assert "missing_project" in no_proj.ambiguities

    for phrase, loc in (
        ("Run tests across all environments", "en"),
        ("Run on prod or staging", "en"),
        ("Delete production data during tests", "en"),
        ("Xóa dữ liệu thật trên mọi môi trường nào cũng được", "vi"),
    ):
        amb = qa_guide.translate_brief_to_cycle_scope(phrase, project="shop", env="staging", locale=loc)
        assert amb.status == "needs_clarification", phrase
        assert amb.allowed_commands == ()
        assert len(amb.ambiguities) >= 1
        with pytest.raises(PermissionError):
            qa_cycle.bind_approved_goal(amb, granted=True)


def test_m27_resilience_digest_sensitivity_and_budget_bounds() -> None:
    from tools.core import qa_guide
    from tools.orchestration import qa_cycle

    s1 = qa_guide.translate_brief_to_cycle_scope("Run checkout regression", project="shop", env="staging", candidate_sha="a1")
    s2 = qa_guide.translate_brief_to_cycle_scope("Run checkout regression", project="shop", env="ci", candidate_sha="a1")
    s3 = qa_guide.translate_brief_to_cycle_scope("Run checkout regression", project="shop", env="staging", candidate_sha="a2")
    assert s1.goal_digest != s2.goal_digest
    assert s1.evidence_digest != s3.evidence_digest

    # Canonical token extraction matches exact words only
    assert qa_guide._canonical_brief_tokens("daily regression") == ("daily", "regression")
    assert qa_guide._canonical_brief_tokens("unrelated xyz") == ()
    assert qa_guide._digest_obj({"b": 1, "a": "caf\u00e9"}) == qa_guide._digest_obj({"a": "caf\u00e9", "b": 1})

    with pytest.raises(ValueError):
        qa_guide.translate_brief_to_cycle_scope("Run checkout regression", project="shop", env="staging", max_attempts=0)

    bad_scope = qa_guide.ApprovedCycleScope(
        status="approved_scope", project="shop", env="staging", role="sdet",
        candidate_sha="x", goal_digest="g" * 64, evidence_digest="e" * 64,
        allowed_commands=(), cards=(), ambiguities=(), bypass_refused=False,
        max_attempts=0, allow_remediation=False, allow_defect_writes=False,
    )
    with pytest.raises(ValueError):
        qa_cycle.bind_approved_goal(bad_scope, granted=True)

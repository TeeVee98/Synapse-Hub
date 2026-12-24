# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-39 part 3 contract tests for sandboxed Propose-Probe-Compose engine (M63)."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import Any, Mapping

import pytest

from tools.harness.adapter_qa import (
    ProbeResult,
    guard_candidate_code,
    guard_probe_command,
    run_qa_probe,
)
from tools.harness.budget_ledger import BudgetTracker
from tools.harness.evidence_tree import build_evidence_tree
from tools.harness.loop import EvolutionRun, propose_probe_compose
from tools.harness.surface import IMMUTABLE_CORE_PATHS, SurfaceSpec

_AGENTS_BASE = (
    "## 0. PRECEDENCE\nKeep rules.\n\n"
    "## 1. ALWAYS\nZero fake passes.\n\n"
    "## 1.1 PRE-FLIGHT\nVerify first.\n\n"
    "## 2. RECOMMENDED\nUse skill alpha-check.\n"
)
_SKILL_BASE = (
    "---\nname: alpha-check\ndescription: Smoke checks.\n---\n"
    "# Alpha Check\nUse tools/harness/helper.py.\n"
)


def _spec() -> SurfaceSpec:
    return SurfaceSpec(
        name="qa-loop-v1",
        always_on_paths=("AGENTS.md",),
        skill_roots=("skills",),
        script_roots=("tools/harness",),
        always_on_max=1024,
        immutable_paths=IMMUTABLE_CORE_PATHS,
    )


def _base_tree() -> dict[str, str]:
    return {
        "AGENTS.md": _AGENTS_BASE,
        "skills/alpha/SKILL.md": _SKILL_BASE,
        "tools/harness/helper.py": "def ok() -> bool:\n    return True\n",
    }


@pytest.mark.parametrize("mode,k", [("agg", 1), ("seq", 1), ("agg", 2), ("seq", 2)])
def test_positive_demo_propose_probe_compose_exact_budget(tmp_path: Path, mode: str, k: int) -> None:
    pack = build_evidence_tree(tmp_path, f"t-{mode}-{k}", sections={"task": {"t.md": "check\n"}})
    tracker = BudgetTracker(mode, k=k)
    res = propose_probe_compose(pack, tracker, _spec(), base_tree=_base_tree(), mode=mode, k=k)
    assert isinstance(res, EvolutionRun)
    assert res.mode == mode and res.k == k
    assert res.budget is not None
    assert res.budget.rollouts == 4 * k and res.budget.sessions == 3 * k
    assert len(res.finals) == k
    assert res.fell_back == ()
    assert res.diversity_jaccard > 0.0
    assert res.probes is not None and len(res.probes) == 4 * k
    base_p = res.probes["base-1"]
    assert base_p.passed is True and base_p.pytest_ok is True and base_p.verify_ok is True
    assert res.candidates is not None
    assert "# inv invariant check r1" in res.candidates["inv-1"]["tools/harness/helper.py"]
    assert "# dom guidance r1" in res.candidates["dom-1"]["AGENTS.md"]
    assert "# dom guidance" not in res.candidates["inv-1"]["AGENTS.md"]
    assert "# inv invariant" not in res.candidates["dom-1"]["tools/harness/helper.py"]
    with pytest.raises(FrozenInstanceError):
        res.mode = "other"  # type: ignore[misc]


def test_retry_preserves_valid_on_surface_edits(tmp_path: Path) -> None:
    pack = build_evidence_tree(tmp_path, "t-retry", sections={"task": {"t.md": "check\n"}})
    tracker = BudgetTracker("agg", k=1)
    seen_seeds: list[dict[str, str]] = []

    def _proposer(role: str, replica: int, current: Mapping[str, str], attempt: int) -> dict[str, str]:
        if role == "inv" and attempt == 0:
            # Mix valid on-surface edit WITH immutable core violation
            return {
                "tools/harness/helper.py": "def ok() -> bool:\n    return True  # preserved\n",
                "tools/core/verify_all.py": "# forbidden edit\n",
            }
        if role == "inv" and attempt == 1:
            seen_seeds.append(dict(current))
            return {}
        if role == "dom":
            return {"AGENTS.md": _AGENTS_BASE + "\nDomain hint.\n"}
        return dict(current)

    res = propose_probe_compose(
        pack, tracker, _spec(), base_tree=_base_tree(), mode="agg", k=1, proposer_fn=_proposer
    )
    assert res.retries_preserved >= 1
    assert "inv-1" not in res.fell_back
    assert seen_seeds and "preserved" in seen_seeds[0]["tools/harness/helper.py"]
    assert res.candidates is not None
    assert "preserved" in res.candidates["inv-1"]["tools/harness/helper.py"]
    assert "tools/core/verify_all.py" not in res.candidates["inv-1"]

    # Retry mixing valid edit + forbidden edit while keeping first valid edit succeeds (no fell_back)
    def _proposer_retry_mixed(role: str, replica: int, current: Mapping[str, str], attempt: int) -> dict[str, str]:
        if role == "inv" and attempt == 0:
            return {
                "tools/harness/helper.py": "def ok() -> bool:\n    return True  # keep1\n",
                "tools/core/verify_all.py": "# forbidden1\n",
            }
        if role == "inv" and attempt == 1:
            return {
                "tools/harness/helper.py": "def ok() -> bool:\n    return True  # keep2\n",
                "tools/core/author_integrity.py": "# forbidden2\n",
            }
        return {}

    r_mix = propose_probe_compose(pack, BudgetTracker("agg", k=1), _spec(), base_tree=_base_tree(), proposer_fn=_proposer_retry_mixed)
    assert "inv-1" not in r_mix.fell_back
    assert r_mix.candidates is not None and "keep2" in r_mix.candidates["inv-1"]["tools/harness/helper.py"]

    # Retry returning valid edit succeeds cleanly and applies it
    def _proposer_retry_ok(role: str, replica: int, current: Mapping[str, str], attempt: int) -> dict[str, str]:
        if role == "inv" and attempt == 0:
            return {"tools/core/verify_all.py": "# forbidden\n"}
        if role == "inv" and attempt == 1:
            return {"tools/harness/helper.py": "def ok() -> bool:\n    return True  # retried\n"}
        return {}

    r_ok = propose_probe_compose(pack, BudgetTracker("agg", k=1), _spec(), base_tree=_base_tree(), proposer_fn=_proposer_retry_ok)
    assert "inv-1" not in r_ok.fell_back
    assert r_ok.candidates is not None and "retried" in r_ok.candidates["inv-1"]["tools/harness/helper.py"]

    # Retry returning invalid edit with no kept first edits records fell_back
    def _proposer_retry_bad(role: str, replica: int, current: Mapping[str, str], attempt: int) -> dict[str, str]:
        if role == "inv":
            return {"tools/core/verify_all.py": "# forbidden\n"}
        return {}

    r_bad = propose_probe_compose(pack, BudgetTracker("agg", k=1), _spec(), base_tree=_base_tree(), proposer_fn=_proposer_retry_bad)
    assert "inv-1" in r_bad.fell_back

    # Retry returning empty dict with no kept first edits records fell_back
    def _proposer_retry_empty(role: str, replica: int, current: Mapping[str, str], attempt: int) -> dict[str, str]:
        if role == "inv" and attempt == 0:
            return {"tools/core/verify_all.py": "# forbidden\n"}
        return {}

    r_empty = propose_probe_compose(pack, BudgetTracker("agg", k=1), _spec(), base_tree=_base_tree(), proposer_fn=_proposer_retry_empty)
    assert "inv-1" in r_empty.fell_back

    for bad_k in (0, -1, True):
        with pytest.raises(ValueError, match="k"):
            propose_probe_compose(pack, BudgetTracker("agg", k=1), _spec(), k=bad_k)  # type: ignore[arg-type]


def test_adapter_guards_timeout_and_exception_never_pass(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="flag"):
        guard_probe_command(["pytest", "--dangerously-skip-permissions"])
    with pytest.raises(ValueError):
        guard_probe_command(["rm", "-rf", "/"])
    guard_probe_command(["pytest", "-q", "tests/test_ok.py"], cwd=tmp_path)

    assert guard_candidate_code({"page.py": "def ok(): return 1\n"}) == ()
    fw_hits = guard_candidate_code({"bad.py": "page.click('Delete All')\n"})
    assert fw_hits and "bad.py:" in fw_hits[0] and "dangerous_action" not in fw_hits[0]

    bare_pr = ProbeResult(label="x", passed=True, pytest_ok=True, verify_ok=True, mutation_score=90.0)
    assert bare_pr.timed_out is False

    # Normal success path + opt_score rejecting bool/None
    ok_res = run_qa_probe(
        "p-ok",
        _base_tree(),
        runner_fn=lambda *a: {"passed": True, "pytest_ok": True, "verify_ok": True, "mutation_score": 91.5},
    )
    assert ok_res.passed is True and ok_res.timed_out is False and ok_res.error == "" and ok_res.mutation_score == 91.5
    bool_score = run_qa_probe(
        "p-bool",
        _base_tree(),
        runner_fn=lambda *a: {"passed": True, "pytest_ok": True, "verify_ok": True, "mutation_score": True},
    )
    assert bool_score.mutation_score is None
    none_score = run_qa_probe(
        "p-none",
        _base_tree(),
        runner_fn=lambda *a: {"passed": True, "pytest_ok": True, "verify_ok": True, "mutation_score": None},
    )
    assert none_score.mutation_score is None

    def _timeout_runner(label: str, tree: Mapping[str, str], env: dict[str, str], sb: dict[str, Path]) -> Mapping[str, Any]:
        assert "OPENAI_API_KEY" not in env
        raise TimeoutError("timed out")

    t_res = run_qa_probe("p-timeout", _base_tree(), runner_fn=_timeout_runner, source_env={"OPENAI_API_KEY": "sk-secret", "PATH": "/bin"})
    assert isinstance(t_res, ProbeResult)
    assert t_res.passed is None and t_res.timed_out is True and t_res.mutation_score is None
    with pytest.raises(FrozenInstanceError):
        t_res.passed = True  # type: ignore[misc]

    def _boom_runner(label: str, tree: Mapping[str, str], env: dict[str, str], sb: dict[str, Path]) -> Mapping[str, Any]:
        raise RuntimeError("infra crash")

    e_res = run_qa_probe("p-err", _base_tree(), runner_fn=_boom_runner)
    assert e_res.passed is None and e_res.timed_out is False and "infra crash" in e_res.error

    b_res = run_qa_probe("p-block", {"bad.py": "page.click('Delete All')\n"}, runner_fn=lambda *a: {"passed": True})
    assert b_res.passed is False and b_res.pytest_ok is False and b_res.verify_ok is False and b_res.timed_out is False and b_res.error == "safety_firewall_blocked"


def test_deterministic_20_seeded_qa_regressions_local_pilot(tmp_path: Path) -> None:
    """v8.2.0 local pilot: 20 seeded regressions satisfy R=4k, P=3k, zero dupes, None on timeout/fail."""
    for i in range(20):
        pack = build_evidence_tree(tmp_path / f"s{i}", f"reg-{i}", sections={"task": {"r.md": f"reg {i}\n"}})
        tracker = BudgetTracker("agg", k=1)

        def _probe(label: str, tree: Mapping[str, str], idx: int = i) -> ProbeResult:
            if label == "dom-1" and idx % 5 == 0:
                return ProbeResult(label=label, passed=None, pytest_ok=None, verify_ok=None, mutation_score=None, timed_out=True, error="probe_timeout")
            if label == "inv-1" and idx % 4 == 0:
                return ProbeResult(label=label, passed=False, pytest_ok=True, verify_ok=True, mutation_score=70.0)
            return ProbeResult(label=label, passed=True, pytest_ok=True, verify_ok=True, mutation_score=90.0)

        run = propose_probe_compose(pack, tracker, _spec(), base_tree=_base_tree(), mode="agg", k=1, probe_fn=_probe)
        assert run.budget is not None
        assert run.budget.rollouts == 4 and run.budget.sessions == 3
        if i % 5 == 0:
            assert run.probes is not None and run.probes["dom-1"].passed is None
        if i % 4 == 0:
            assert run.probes is not None and run.probes["inv-1"].mutation_score == 70.0


def test_w4_05_boundary_cli_and_resilience_three_way_merge_and_real_adapter_probe(tmp_path: Path) -> None:
    """W4-05 (RC-057, RC-058): Three-way surface diff merge, default sandboxed adapter_qa runner, BudgetTracker stop, and hub runner."""
    from tools.harness.adapter_qa import build_hub_probe_runner, default_qa_runner

    # RC-057: compose-1 must preserve BOTH inv-1 helper edit AND dom-1 AGENTS.md edit
    pack = build_evidence_tree(tmp_path / "m", "t-w405", sections={"task": {"t.md": "check\n"}})
    res = propose_probe_compose(pack, BudgetTracker("agg", k=1), _spec(), base_tree=_base_tree(), mode="agg", k=1)
    assert res.candidates is not None
    comp = res.candidates["compose-1"]
    assert "# inv invariant check r1" in comp["tools/harness/helper.py"]
    assert "# dom guidance r1" in comp["AGENTS.md"]

    # RC-058: default probe_fn=None runs real default_qa_runner (syntax error and safety firewall fail closed)
    bad_syntax_tree = {**_base_tree(), "tools/harness/helper.py": "def broken(:\n    pass\n"}
    bad_res = propose_probe_compose(
        pack, BudgetTracker("agg", k=1), _spec(), base_tree=bad_syntax_tree, mode="agg", k=1,
        proposer_fn=lambda *a: {},
    )
    assert bad_res.probes is not None
    assert bad_res.probes["base-1"].passed is False
    assert bad_res.probes["base-1"].pytest_ok is False
    assert bad_res.probes["base-1"].error != ""

    ok_outcome = default_qa_runner("base-1", _base_tree(), {}, {"root": tmp_path})
    assert ok_outcome["passed"] is True and ok_outcome["verify_ok"] is True

    # RC-058: BudgetTracker.record_outcome halts early when max_keep_base_streak is hit
    early_tracker = BudgetTracker("agg", k=2, max_keep_base_streak=1)
    early_res = propose_probe_compose(
        pack, early_tracker, _spec(), base_tree=_base_tree(), mode="agg", k=2,
        proposer_fn=lambda *a: {},
    )
    assert early_res.budget is not None
    assert early_res.budget.stopped_early is True
    assert early_res.budget.stop_reason == "repeated_keep_base"
    assert len(early_res.finals) == 1

    # RC-058: build_hub_probe_runner invokes verify_all, pytest, and micro_mutator via exec_fn and guards flags
    invoked: list[list[str]] = []

    def _fake_exec(argv: list[str], cwd: Path, env: dict[str, str], timeout_s: float) -> tuple[int, str, str]:
        invoked.append(list(argv))
        if "micro_mutator.py" in " ".join(argv):
            return 0, '{"mutation_score": 87.5}', ""
        return 0, "ok", ""

    hub_runner = build_hub_probe_runner(
        tmp_path,
        test_targets=("tests/test_sample.py",),
        target_file="tools/harness/helper.py",
        exec_fn=_fake_exec,
    )
    hub_out = hub_runner("inv-1", _base_tree(), {"PATH": "/bin"}, {"root": tmp_path / "sb"})
    assert hub_out["passed"] is True
    assert hub_out["verify_ok"] is True
    assert hub_out["pytest_ok"] is True
    assert hub_out["mutation_score"] == 87.5
    joined = [" ".join(cmd) for cmd in invoked]
    assert any("verify_all.py" in c for c in joined)
    assert any("pytest" in c for c in joined)
    assert any("micro_mutator.py" in c for c in joined)

    # Guard blocks dangerous flags inside build_hub_probe_runner
    bad_runner = build_hub_probe_runner(
        tmp_path,
        test_targets=("--dangerously-skip-permissions",),
        exec_fn=_fake_exec,
    )
    with pytest.raises(ValueError, match="flag|blocked"):
        bad_runner("inv-1", _base_tree(), {"PATH": "/bin"}, {"root": tmp_path / "sb"})

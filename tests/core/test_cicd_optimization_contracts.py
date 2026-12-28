#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario Verification Suite: CI/CD Release Fan-Out, Fast/Slow Test Tiering & Sharding
---------------------------------------------------------------------------------------
Verifies:
  1. Positive: Deterministic Fast/Slow AST classification, 100% disjoint partition, and
     deterministic file-grouped sharding hooks in tests/conftest.py.
  2. Negative: Fail-closed ValueError/FileNotFoundError on invalid shards, malformed specs,
     and missing test paths.
  3. Boundary: Empty test lists, single-item shard distribution, and explicit @pytest.mark.slow
     honored even with zero subprocess calls.
  4. CLI/Resilience: tools/hub/pytest_tier_classifier.py --check --json deterministic output
     and live pytest --shard-index / --shard-total collection parity.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


# ---------------------------------------------------------------------------
# 1. POSITIVE: Fast/Slow AST Classification Partition & Deterministic Sharding
# ---------------------------------------------------------------------------


def test_positive_fast_slow_partition_and_deterministic_sharding(tmp_path: Path) -> None:
    from tools.core import pytest_tier_classifier as ptc

    fast_file = tmp_path / "test_pure_unit.py"
    fast_file.write_text(
        "def test_add():\n    assert 1 + 1 == 2\n",
        encoding="utf-8",
    )
    slow_file = tmp_path / "test_packaging_build.py"
    slow_file.write_text(
        "import subprocess\n"
        "def test_build():\n"
        "    subprocess.run(['python', '-m', 'build'])\n"
        "    subprocess.run(['pip', 'install', 'wheel'])\n"
        "    subprocess.run(['npm', 'pack'])\n",
        encoding="utf-8",
    )

    fast_res = ptc.classify_test_file(fast_file)
    slow_res = ptc.classify_test_file(slow_file)

    assert fast_res.tier == "fast"
    assert fast_res.subprocess_calls == 0
    assert fast_res.explicit_slow_marker is False
    assert fast_res.packaging_signals == ()

    assert slow_res.tier == "slow"
    assert slow_res.subprocess_calls >= 3
    assert slow_res.packaging_signals == ("python_build",)

    # DTOs must remain immutable (frozen=True)
    from dataclasses import FrozenInstanceError

    with pytest.raises(FrozenInstanceError):
        fast_res.tier = "slow"  # type: ignore[misc]

    # Full repo partition must be 100% complete and mutually exclusive
    summary = ptc.classify_tests_directory(REPO_ROOT / "tests")
    fast_set = set(summary["fast_files"])
    slow_set = set(summary["slow_files"])

    assert summary["partition_valid"] is True
    assert len(fast_set) > 0
    assert len(slow_set) > 0
    assert fast_set.isdisjoint(slow_set)
    assert len(fast_set) + len(slow_set) == summary["total_files"]
    assert any(p.endswith("test_packaging_parity.py") for p in slow_set)
    assert any(p.endswith("test_release_engineering_and_packaging.py") for p in slow_set)

    # Deterministic file-grouped sharding across 2 and 3 shards
    items = [
        "tests/test_a.py::test_1",
        "tests/test_a.py::test_2",
        "tests/test_b.py::test_1",
        "tests/test_c.py::test_1",
        "tests/test_c.py::test_2",
        "tests/test_d.py::test_1",
    ]
    for total in (2, 3):
        seen: list[int] = []
        file_shards: dict[str, set[int]] = {}
        for idx in range(1, total + 1):
            indices, meta = ptc.partition_shard_indices(items, idx, total)
            assert meta.shard_index == idx
            assert meta.shard_total == total
            assert meta.total_items == len(items)
            assert meta.selected_count == len(indices)
            seen.extend(indices)
            for i in indices:
                file_key = items[i].split("::", 1)[0]
                file_shards.setdefault(file_key, set()).add(idx)
        assert sorted(seen) == list(range(len(items)))
        # Same file stays on one shard to preserve fixture locality
        for file_key, shards in file_shards.items():
            assert len(shards) == 1, f"{file_key} split across shards {shards}"

    # conftest exposes shard and slow-tier hooks
    conftest_text = (REPO_ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    assert "def pytest_addoption" in conftest_text
    assert "def pytest_collection_modifyitems" in conftest_text
    assert "--shard-index" in conftest_text
    assert "--shard-total" in conftest_text


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Invalid Shards, Malformed Specs & Missing Paths Fail Closed
# ---------------------------------------------------------------------------


def test_negative_invalid_shards_and_missing_file_fail_closed(tmp_path: Path) -> None:
    from tools.core import pytest_tier_classifier as ptc

    missing = tmp_path / "does_not_exist.py"
    with pytest.raises(FileNotFoundError) as exc:
        ptc.classify_test_file(missing)
    assert str(missing) in str(exc.value)

    items = ["tests/test_a.py::test_1", "tests/test_b.py::test_2"]
    for bad_idx, bad_total in ((0, 2), (3, 2), (1, 0), (-1, 2), (1, -3)):
        with pytest.raises(ValueError):
            ptc.partition_shard_indices(items, bad_idx, bad_total)

    for bad_spec in ("", "abc", "0/2", "3/2", "1/0", "1/2/3", "-1/2", "1/"):
        with pytest.raises(ValueError):
            ptc.parse_shard_spec(bad_spec)


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Empty Suite, Single-Item Shards & Explicit @pytest.mark.slow
# ---------------------------------------------------------------------------


def test_boundary_empty_suite_single_item_and_explicit_slow_marker(tmp_path: Path) -> None:
    from tools.core import pytest_tier_classifier as ptc

    # Empty collection across shards
    empty_idx, empty_meta = ptc.partition_shard_indices([], 1, 2)
    assert empty_idx == []
    assert empty_meta.total_items == 0
    assert empty_meta.selected_count == 0
    from dataclasses import FrozenInstanceError

    with pytest.raises(FrozenInstanceError):
        empty_meta.shard_index = 9  # type: ignore[misc]

    # Single test across 2 shards lands in exactly 1 shard
    s1, _ = ptc.partition_shard_indices(["tests/test_only.py::test_one"], 1, 2)
    s2, _ = ptc.partition_shard_indices(["tests/test_only.py::test_one"], 2, 2)
    assert sorted(s1 + s2) == [0]
    assert set(s1).isdisjoint(set(s2))

    # Explicit slow marker overrides low subprocess count (both pytest.mark.slow and mark.slow)
    marked_file = tmp_path / "test_explicit_slow.py"
    marked_file.write_text(
        "import pytest\n"
        "pytestmark = pytest.mark.slow\n"
        "def test_tiny_but_slow():\n"
        "    assert True\n",
        encoding="utf-8",
    )
    marked_res = ptc.classify_test_file(marked_file)
    assert marked_res.tier == "slow"
    assert marked_res.explicit_slow_marker is True
    assert marked_res.subprocess_calls == 0

    short_mark_file = tmp_path / "test_short_mark_slow.py"
    short_mark_file.write_text(
        "from pytest import mark\n"
        "@mark.slow\n"
        "def test_marked():\n"
        "    assert True\n",
        encoding="utf-8",
    )
    short_mark_res = ptc.classify_test_file(short_mark_file)
    assert short_mark_res.tier == "slow"
    assert short_mark_res.explicit_slow_marker is True

    # Non-mark '.slow' attribute references must NOT trigger explicit_slow_marker
    non_mark_file = tmp_path / "test_non_mark_slow_attr.py"
    non_mark_file.write_text(
        "def test_attr(cfg, obj):\n"
        "    assert cfg.mode.slow is False\n"
        "    assert obj.slow is False\n",
        encoding="utf-8",
    )
    non_mark_res = ptc.classify_test_file(non_mark_file)
    assert non_mark_res.explicit_slow_marker is False
    assert non_mark_res.tier == "fast"
    assert non_mark_res.packaging_signals == ()

    # Malformed Python syntax fails safely to (0, False) / fast without crashing
    broken_file = tmp_path / "test_syntax_error.py"
    broken_file.write_text("def broken(:\n    pass\n", encoding="utf-8")
    broken_res = ptc.classify_test_file(broken_file)
    assert broken_res.subprocess_calls == 0
    assert broken_res.explicit_slow_marker is False
    assert broken_res.tier == "fast"

    # E2E filename prefix & repo-wide gate runner calls classify as slow even with 0 direct subprocess calls
    e2e_file = tmp_path / "test_e2e_workflow_stack.py"
    e2e_file.write_text("def test_stack():\n    assert True\n", encoding="utf-8")
    assert ptc.classify_test_file(e2e_file).tier == "slow"

    gate_file = tmp_path / "test_gate_harness.py"
    gate_file.write_text("def test_gates():\n    run_all_gates('.')\n", encoding="utf-8")
    assert ptc.classify_test_file(gate_file).tier == "slow"

    # Valid parse_shard_spec boundary (1/1)
    assert ptc.parse_shard_spec("1/1") == (1, 1)
    assert ptc.parse_shard_spec("2/2") == (2, 2)


# ---------------------------------------------------------------------------
# 4. CLI / RESILIENCE: Deterministic CLI JSON & Live Pytest Shard Collection
# ---------------------------------------------------------------------------


def test_cli_pytest_tier_classifier_check_json_and_idempotency() -> None:
    script = REPO_ROOT / "tools" / "hub" / "pytest_tier_classifier.py"
    cmd = [sys.executable, str(script), "--check", "--json"]
    run1 = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=30)
    run2 = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=30)

    assert run1.returncode == 0, f"CLI failed:\n{run1.stdout}\n{run1.stderr}"
    assert run1.stdout == run2.stdout, "Classifier CLI output must be 100% deterministic"
    data = json.loads(run1.stdout)
    assert data["partition_valid"] is True
    assert data["fast_count"] + data["slow_count"] == data["total_files"]
    assert data["fast_count"] > 0 and data["slow_count"] > 0

    # Live pytest --shard-index / --shard-total collection on this file
    p1 = subprocess.run(
        [
            sys.executable, "-m", "pytest",
            "tests/core/test_cicd_optimization_contracts.py",
            "--collect-only", "--shard-index", "1", "--shard-total", "2", "-q",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    p2 = subprocess.run(
        [
            sys.executable, "-m", "pytest",
            "tests/core/test_cicd_optimization_contracts.py",
            "--collect-only", "--shard-index", "2", "--shard-total", "2", "-q",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert p1.returncode in (0, 5), f"Shard 1 collection error:\n{p1.stdout}\n{p1.stderr}"
    assert p2.returncode in (0, 5), f"Shard 2 collection error:\n{p2.stdout}\n{p2.stderr}"
    assert p1.returncode == 0 or p2.returncode == 0


# ---------------------------------------------------------------------------
# M3: Reusable Verify Suite & Unified Release Orchestrator Contracts
# ---------------------------------------------------------------------------


def _assert_all_external_uses_sha_pinned(workflow_text: str, filename: str) -> None:
    import re

    pin_re = re.compile(r"^[^@]+@[0-9a-f]{40}$")
    for line_no, raw_line in enumerate(workflow_text.splitlines(), 1):
        stripped = raw_line.strip()
        if not stripped.startswith(("uses:", "- uses:")):
            continue
        target = stripped.split("uses:", 1)[1].strip().split("#", 1)[0].strip().strip("'\"")
        if target.startswith("./"):
            continue
        assert pin_re.fullmatch(target), f"{filename}:{line_no} has unpinned action: {target!r}"


def test_positive_reusable_verify_and_unified_release_orchestrator() -> None:
    reusable_path = REPO_ROOT / ".github" / "workflows" / "_reusable_verify_suite.yml"
    release_path = REPO_ROOT / ".github" / "workflows" / "release.yml"

    assert reusable_path.is_file(), "Missing .github/workflows/_reusable_verify_suite.yml"
    assert release_path.is_file(), "Missing .github/workflows/release.yml"

    reusable_text = reusable_path.read_text(encoding="utf-8")
    release_text = release_path.read_text(encoding="utf-8")

    # Reusable verification suite contracts
    assert "workflow_call:" in reusable_text
    assert "static-and-fast-unit:" in reusable_text
    assert "slow-packaging-suite:" in reusable_text
    assert "coverage-and-receipt:" in reusable_text
    assert '-m "not slow"' in reusable_text
    assert '-m "slow"' in reusable_text
    assert "--shard-index" in reusable_text
    assert "--shard-total" in reusable_text
    assert "coverage combine" in reusable_text
    assert "--fail-under=80" in reusable_text
    assert "--cov-config=/tmp/cov_shard.ini" in reusable_text
    assert "if-no-files-found: error" in reusable_text
    assert "verify_all.py --mode hub --fast" in reusable_text
    _assert_all_external_uses_sha_pinned(reusable_text, "_reusable_verify_suite.yml")

    # Unified release orchestrator contracts (single verify -> parallel fan-out with inlined OIDC)
    assert "tags:" in release_text and "'v*'" in release_text
    assert "uses: ./.github/workflows/_reusable_verify_suite.yml" in release_text
    assert "publish-github-packages:" in release_text
    assert "publish-npm:" in release_text
    assert "publish-pypi:" in release_text
    assert "publish-vscode:" in release_text
    assert "publish-docker:" in release_text
    assert "build-binaries:" in release_text
    assert "create-release:" in release_text
    assert "id-token: write" in release_text
    assert "pypa/gh-action-pypi-publish@" in release_text
    assert "verified_by_release: true" in release_text
    assert "uses: ./.github/workflows/docker.yml" in release_text
    assert "uses: ./.github/workflows/build_binaries.yml" in release_text
    _assert_all_external_uses_sha_pinned(release_text, "release.yml")


def test_negative_reusable_verify_never_runs_oidc_publish_inside_workflow_call() -> None:
    reusable_path = REPO_ROOT / ".github" / "workflows" / "_reusable_verify_suite.yml"
    assert reusable_path.is_file(), "Missing .github/workflows/_reusable_verify_suite.yml"
    reusable_text = reusable_path.read_text(encoding="utf-8")
    assert "pypa/gh-action-pypi-publish" not in reusable_text
    assert "npm publish" not in reusable_text
    assert "id-token: write" not in reusable_text


# ---------------------------------------------------------------------------
# M4: Channel Workflows Deduplication, Single-Pass Verify & PyPI xdist
# ---------------------------------------------------------------------------


def test_positive_m4_channel_workflows_deduplicated_and_xdist_enabled() -> None:
    import yaml

    workflows = REPO_ROOT / ".github/workflows"
    release_text = (workflows / "release.yml").read_text(encoding="utf-8")
    docker_text = (workflows / "docker.yml").read_text(encoding="utf-8")
    assert "'v*'" not in docker_text and '"v*"' not in docker_text
    _assert_all_external_uses_sha_pinned(release_text, "release.yml")
    _assert_all_external_uses_sha_pinned(docker_text, "docker.yml")
    jobs = yaml.safe_load(release_text)["jobs"]
    for channel, job in (("npm", "verify-npm"), ("pypi", "verify-and-build-sdist-wheel")):
        assert f"inputs.mode == '{channel}'" in jobs[job]["if"]
        script = "\n".join(step.get("run", "") for step in jobs[job]["steps"])
        assert "verify_all.py --mode hub --fast" in script
        assert "verify_all.py --mode hub --parallel" not in script
        assert script.count("python -m pytest") == 1
        assert "-n auto --dist loadfile" in script
    assert jobs["publish-pypi"]["permissions"]["id-token"] == "write"
    assert "pypa/gh-action-pypi-publish@" in str(jobs["publish-pypi"]["steps"])

    # docker.yml supports workflow_call with verified_by_release gate & preserves verify/build-and-push
    assert "workflow_call:" in docker_text
    assert "verified_by_release:" in docker_text
    assert "inputs.verified_by_release != true" in docker_text
    assert "verify:" in docker_text and "build-and-push:" in docker_text


# ---------------------------------------------------------------------------
# M5: Single Tag Trigger Across Repo + Windows Sharding & Fast-Fail Matrix
# ---------------------------------------------------------------------------


def test_positive_m5_single_tag_orchestrator_and_windows_sharding() -> None:
    workflows_dir = REPO_ROOT / ".github" / "workflows"
    tag_triggered: list[str] = []
    for wf in sorted(workflows_dir.glob("*.yml")):
        txt = wf.read_text(encoding="utf-8")
        if "'v*'" in txt or '"v*"' in txt:
            tag_triggered.append(wf.name)

    assert tag_triggered == ["release.yml"], (
        f"Exactly one workflow ('release.yml') must trigger on v* tags, found: {tag_triggered}"
    )

    bin_text = (workflows_dir / "build_binaries.yml").read_text(encoding="utf-8")
    vscode_text = (workflows_dir / "release.yml").read_text(encoding="utf-8")
    val_text = (workflows_dir / "validate_skills.yml").read_text(encoding="utf-8")

    assert "workflow_call:" in bin_text
    assert "workflow_dispatch:" in bin_text
    assert "workflow_dispatch:" in vscode_text and "inputs.mode == 'vscode'" in vscode_text

    # validate_skills.yml shards windows-latest into 2 legs, uses macos-15-intel to avoid
    # dual-workflow arm64 queue contention with ci_quality_gates.yml, and runs Fast Unit before Slow on primary
    assert val_text.count("os: windows-latest") == 2, "windows-latest must be sharded across 2 matrix entries"
    assert "os: macos-15-intel" in val_text, "validate_skills.yml must use macos-15-intel to avoid arm64 pool contention"
    assert "--dist loadgroup" in val_text and "--dist loadfile" not in val_text
    assert "--shard-index" in val_text and "--shard-total" in val_text
    assert '-m "not slow"' in val_text and '-m "slow"' in val_text
    _assert_all_external_uses_sha_pinned(bin_text, "build_binaries.yml")
    _assert_all_external_uses_sha_pinned(vscode_text, "release.yml")
    _assert_all_external_uses_sha_pinned(val_text, "validate_skills.yml")


@pytest.mark.parametrize(("file", "job", "command"), [
    ("ci_quality_gates.yml", "static-gates", "python tools/core/verify_all.py"),
    ("validate_skills.yml", "skills-matrix", "python -m pytest"),
])
def test_linux_docker_ready_before_sandbox_tests(file: str, job: str, command: str) -> None:
    import yaml

    workflow = REPO_ROOT / ".github/workflows" / file
    steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"][job]["steps"]
    first_test = next(i for i, step in enumerate(steps) if command in step.get("run", ""))
    probes = [step for step in steps[:first_test] if "docker info" in step.get("run", "")]
    assert len(probes) == 1
    probe = probes[0]
    assert probe["if"] == "runner.os == 'Linux'"
    assert probe["timeout-minutes"] == 1
    assert probe["shell"] == "bash"
    assert probe["run"].strip() == "docker info --format '{{.OSType}}' | grep -Fx linux"
    assert not probe.get("continue-on-error")


@pytest.mark.parametrize("job", ["static-checks", "skills-matrix"])
def test_validation_installs_locked_pip_via_selected_python(job: str) -> None:
    """Windows cannot replace a running pip.exe when the lock pins pip itself."""
    import yaml

    workflow = REPO_ROOT / ".github/workflows/validate_skills.yml"
    steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"][job]["steps"]
    installs = [
        line.strip()
        for step in steps
        for line in step.get("run", "").splitlines()
        if "pip install" in line and "requirements.lock" in line
    ]
    assert installs == ["python -m pip install --require-hashes -r requirements.lock"]


def test_macos_runs_resource_sensitive_suites_once_before_xdist() -> None:
    import yaml

    workflow = REPO_ROOT / ".github/workflows/validate_skills.yml"
    steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["skills-matrix"]["steps"]
    script = next(step["run"] for step in steps if "XDIST_WORKERS" in step.get("env", {}))
    platform_setup, parallel = script.split("\nfi\n", 1)
    macos = platform_setup.split('elif [[ "$RUNNER_OS" == "Windows" ]]', 1)[0]
    assert 'if [[ "$RUNNER_OS" == "macOS" ]]' in macos
    for path in (
        "tests/core/test_cli_daemon.py",
        "tests/core/test_cli_contracts.py",
        "tests/core/test_ai_agent_eval_hardening.py",
        "tests/core/test_core_type_safety_and_win32_guards.py",
        "tests/general/test_real_world_fpr_runner.py",
        "tests/lint/test_v5_ten_of_ten_hardening.py",
        "tests/core/test_bilingual_cognitive_parity.py",
        "tests/general/test_support_claims.py",
        "tests/computer_use/test_instant_launcher.py",
        "tests/computer_use/test_solo_and_mcp_wiring.py",
        "tests/context/test_pom_assertion_indexer.py",
        "tests/core/test_vietnamese_nlp_and_hybrid_router.py",
    ):
        assert (REPO_ROOT / path).is_file()
        assert macos.count(path) == 1
        assert path in macos.split("serial_suites=(", 1)[1].split(")", 1)[0].split()
    assert '[[ "$SHARD_INDEX" != "1" ]] || python -m pytest -n 0 -q "${serial_suites[@]}"' in macos
    assert 'python -m pytest -n 0 -q "${serial_suites[@]}"' in macos
    assert 'for suite in "${serial_suites[@]}"' in macos
    assert 'extra_args+=("--ignore=$suite")' in macos
    assert '"${extra_args[@]}"' in parallel
    assert '-n "$XDIST_WORKERS" --dist loadgroup' in parallel
    assert "--junitxml=reports/mac-serial.xml" in macos
    assert '--junitxml=reports/mac-parallel-$SHARD_INDEX.xml' in macos
    assert "--durations=15" in macos
    upload = next(step for step in steps if step.get("name") == "Archive macOS timings")
    assert "always()" in upload["if"] and "macOS" in upload["if"]
    assert "matrix.shard_index" in upload["with"]["name"]


# ---------------------------------------------------------------------------
# M6: Playwright E2E Concurrency/Caching, Release Monitor & CI Outcome SLOs
# ---------------------------------------------------------------------------


def test_positive_m6_playwright_parallel_cache_and_release_observability() -> None:
    from tools.core import hub_publisher as hp
    from tools.report import ci_summary_generator as csg

    qg_text = (REPO_ROOT / ".github" / "workflows" / "ci_quality_gates.yml").read_text(encoding="utf-8")
    assert "max-parallel: 4" in qg_text
    assert ("~/.cache/ms-playwright" in qg_text or "mcr.microsoft.com/playwright:" in qg_text)
    assert "actions/cache@" in qg_text
    assert "docs_only" in qg_text
    _assert_all_external_uses_sha_pinned(qg_text, "ci_quality_gates.yml")

    # A caller may opt into a legacy fallback.
    target = hp.ReleaseMonitorTargetDTO(owner="TeeVee98", repo="Synapse-Hub", version="5.5.2", fallback_workflow="legacy.yml")
    primary_run = {"head_branch": "v5.5.2", "status": "completed", "conclusion": "success", "workflow": "release.yml"}
    fallback_run = {"head_branch": "v5.5.2", "status": "in_progress", "conclusion": "", "workflow": "legacy.yml"}

    picked_primary = hp.resolve_release_workflow_run(
        {"release.yml": [primary_run], "legacy.yml": [fallback_run]},
        "v5.5.2",
        target,
    )
    assert picked_primary == primary_run

    picked_fallback = hp.resolve_release_workflow_run(
        {"release.yml": [], "legacy.yml": [fallback_run]},
        "v5.5.2",
        target,
    )
    assert picked_fallback == fallback_run

    # ci_summary_generator separates superseding cancellations from real failures
    sample_runs = (
        [{"head_branch": "main", "conclusion": "success", "head_sha": f"s{i}"} for i in range(4)]
        + [{"head_branch": "main", "conclusion": "failure", "head_sha": f"f{i}"} for i in range(5)]
        + [{"head_branch": "main", "conclusion": "cancelled", "head_sha": f"c{i}", "superseded": "true"} for i in range(11)]
    )
    summary = csg.classify_workflow_run_outcomes(sample_runs)
    assert summary.total_runs == 20
    assert summary.success_count == 4
    assert summary.failure_count == 5
    assert summary.cancelled_by_superseding_commit == 11
    assert summary.cancelled_other == 0
    assert summary.completed_pass_rate_pct == pytest.approx(44.44, abs=0.02)

    slo_md = csg.render_release_slo_markdown(summary)
    assert "Release & CI SLO" in slo_md
    assert "44.44%" in slo_md


def test_boundary_m6_empty_and_all_cancelled_runs_zero_division_safe() -> None:
    from tools.core import hub_publisher as hp
    from tools.report import ci_summary_generator as csg

    empty_summary = csg.classify_workflow_run_outcomes([])
    assert empty_summary.total_runs == 0
    assert empty_summary.completed_pass_rate_pct == 0.0

    all_cancelled = csg.classify_workflow_run_outcomes([
        {"head_branch": "main", "conclusion": "cancelled", "head_sha": "aaa"},
        {"head_branch": "main", "conclusion": "cancelled", "head_sha": "bbb", "superseded": "true"},
    ])
    assert all_cancelled.completed_pass_rate_pct == 0.0
    assert all_cancelled.cancelled_by_superseding_commit == 1
    assert all_cancelled.cancelled_other == 1

    target = hp.ReleaseMonitorTargetDTO(owner="TeeVee98", repo="Synapse-Hub", version="9.9.9")
    assert hp.resolve_release_workflow_run({}, "v9.9.9", target) is None


# ---------------------------------------------------------------------------
# Optimization Round 2: Weighted LPT Sharding, 6-Way Slow Shards & Docker Fast-Path
# ---------------------------------------------------------------------------


def test_positive_weighted_lpt_sharding_separates_heavy_files_and_6way_slow_shards(tmp_path: Path) -> None:
    from tools.core import pytest_tier_classifier as ptc

    # Two heavy files (1 test each, weight 100) + two light files (10 tests each, weight 10)
    # Without weights, the two heavy 1-test files could collide; with weights they MUST land on separate shards.
    items = [
        "tests/heavy_a.py::test_1",
        "tests/heavy_b.py::test_1",
        *[f"tests/light_a.py::test_{i}" for i in range(10)],
        *[f"tests/light_b.py::test_{i}" for i in range(10)],
    ]
    weights = {
        "tests/heavy_a.py": 100,
        "tests/heavy_b.py": 100,
        "tests/light_a.py": 10,
        "tests/light_b.py": 10,
    }
    s1, _ = ptc.partition_shard_indices(items, 1, 2, file_weights=weights)
    s2, _ = ptc.partition_shard_indices(items, 2, 2, file_weights=weights)
    s1_files = {items[i].split("::", 1)[0] for i in s1}
    s2_files = {items[i].split("::", 1)[0] for i in s2}
    assert sorted(s1 + s2) == list(range(len(items)))
    assert not ({"tests/heavy_a.py", "tests/heavy_b.py"} <= s1_files)
    assert not ({"tests/heavy_a.py", "tests/heavy_b.py"} <= s2_files)

    # compute_file_shard_weight penalizes subprocess & packaging signals deterministically
    heavy_mod = tmp_path / "test_heavy.py"
    heavy_mod.write_text(
        "import subprocess\ndef test_x():\n    subprocess.run(['python', '-m', 'build'])\n",
        encoding="utf-8",
    )
    light_mod = tmp_path / "test_light.py"
    light_mod.write_text("def test_y():\n    assert 1 == 1\n", encoding="utf-8")
    w_heavy = ptc.compute_file_shard_weight(heavy_mod, item_count=1)
    w_light = ptc.compute_file_shard_weight(light_mod, item_count=1)
    assert w_heavy == 22  # 1 + (1 subprocess * 6) + (1 packaging_signal * 15)
    assert w_light == 1
    assert ptc.compute_file_shard_weight(light_mod, item_count=0) == 1

    # Partial file_weights falls back to item count for unmapped files and clamps non-positive weights to 1
    partial_s1, _ = ptc.partition_shard_indices(
        items, 1, 2, file_weights={"tests/heavy_a.py": 0, "tests/heavy_b.py": 50}
    )
    partial_s2, _ = ptc.partition_shard_indices(
        items, 2, 2, file_weights={"tests/heavy_a.py": 0, "tests/heavy_b.py": 50}
    )
    assert sorted(partial_s1 + partial_s2) == list(range(len(items)))
    # heavy_b (weight 50) must be balanced against light_a+light_b+heavy_a (10+10+1=21) -> heavy_b alone on its shard
    b_shard_files = (
        {items[i].split("::", 1)[0] for i in partial_s1}
        if any(items[i].startswith("tests/heavy_b.py") for i in partial_s1)
        else {items[i].split("::", 1)[0] for i in partial_s2}
    )
    assert b_shard_files == {"tests/heavy_b.py"}

    # _reusable_verify_suite.yml right-sizes slow-packaging-suite to 3 parallel shards with loadgroup isolation
    reusable_text = (REPO_ROOT / ".github" / "workflows" / "_reusable_verify_suite.yml").read_text(encoding="utf-8")
    assert "shard_index: [1, 2, 3]" in reusable_text
    assert "--shard-total 3" in reusable_text
    assert ".coverage.slow.3" in reusable_text
    assert ".coverage.slow.4" not in reusable_text
    assert "--dist loadgroup" in reusable_text and "--dist loadfile" not in reusable_text

    # Ratchet guard: in-process CLI harness keeps slow tier trimmed (<= 130 files)
    tier_summary = ptc.classify_tests_directory(REPO_ROOT / "tests")
    assert tier_summary["slow_count"] <= 130, f"Slow tier regressed above 130 files: {tier_summary['slow_count']}"

    # nightly_evolution.yml pins lockfile hashes, excludes aut_api/slow suites, and bounds artifact retention
    nightly_text = (REPO_ROOT / ".github" / "workflows" / "nightly_evolution.yml").read_text(encoding="utf-8")
    assert "--require-hashes -r requirements.lock" in nightly_text
    assert "--ignore=tests/aut_api" in nightly_text
    assert "-m 'not slow'" in nightly_text
    assert "--dist loadgroup" in nightly_text
    assert "retention-days: 14" in nightly_text
    _assert_all_external_uses_sha_pinned(nightly_text, "nightly_evolution.yml")

    # docker.yml skips redundant verify job when verified_by_release == true, uses loadgroup, and fails closed otherwise
    docker_text = (REPO_ROOT / ".github" / "workflows" / "docker.yml").read_text(encoding="utf-8")
    assert "needs.verify.result == 'skipped' && inputs.verified_by_release == true" in docker_text
    assert "--dist loadgroup" in docker_text
    assert "docker/setup-qemu-action" not in docker_text


def test_positive_round3_playwright_storage_state_macos_2shard_and_parallel_binaries() -> None:
    """Ratchet: verifies balanced per-browser Playwright shards, macOS 2-way shard, parallel binary build, and no redundant pip upgrade."""
    import yaml

    wf_dir = REPO_ROOT / ".github" / "workflows"

    # 1. Playwright E2E uses 4 balanced per-browser shards + in-memory storageState cookie reuse in customers.spec.ts
    qg_wf = yaml.safe_load((wf_dir / "ci_quality_gates.yml").read_text(encoding="utf-8"))
    e2e_inc = qg_wf["jobs"]["e2e-crm-suite"]["strategy"]["matrix"]["include"]
    assert len(e2e_inc) == 4
    assert {entry["browser"] for entry in e2e_inc} == {"chromium", "firefox", "webkit"}
    # Containerized Playwright runs as root; Firefox requires HOME=/root so $HOME is owned by root
    pw_step = next(s for s in qg_wf["jobs"]["e2e-crm-suite"]["steps"] if s.get("name") == "Execute Playwright Test Shard")
    assert pw_step.get("env", {}).get("HOME") == "/root"
    # workflow-release-acceptance computes `git merge-base`, so checkout must fetch full commit graph (fetch-depth: 0)
    wra_checkout = next(
        s for s in qg_wf["jobs"]["workflow-release-acceptance"]["steps"]
        if str(s.get("uses", "")).startswith("actions/checkout@")
    )
    assert wra_checkout.get("with", {}).get("fetch-depth") == 0
    # Gate 10 latency test must run isolated (-n 0) from parallel xdist workers to avoid Windows CPU jitter
    wra_source = next(
        s for s in qg_wf["jobs"]["workflow-release-acceptance"]["steps"]
        if s.get("name") == "Exercise workflow contracts and the source CLI"
    )
    assert "-n 0 -q tests/gates/test_gate_10_perf_sla.py" in str(wra_source.get("run", ""))
    cust_spec = (REPO_ROOT / "examples" / "playwright-crm-suite" / "tests" / "customers.spec.ts").read_text(encoding="utf-8")
    assert "storageState()" in cust_spec and "addCookies(" in cust_spec

    # 2. validate_skills.yml shards macos-15-intel 2-way (running serial_suites once on shard 1) and uses 3 Windows workers
    val_text = (wf_dir / "validate_skills.yml").read_text(encoding="utf-8")
    assert val_text.count("os: macos-15-intel") == 2
    assert '[[ "$SHARD_INDEX" != "1" ]] || python -m pytest -n 0 -q "${serial_suites[@]}"' in val_text
    assert "runner.os == 'Windows' && '3' || 'auto'" in val_text

    # 3. release.yml builds binaries in parallel with verify-release while keeping create-release + publish-* gated
    rel_wf = yaml.safe_load((wf_dir / "release.yml").read_text(encoding="utf-8"))
    assert "needs" not in rel_wf["jobs"]["build-binaries"]
    assert "verify-release" in rel_wf["jobs"]["create-release"]["needs"]
    assert "build-binaries" in rel_wf["jobs"]["create-release"]["needs"]
    for pub_job in ("publish-npm", "publish-pypi", "publish-github-packages", "publish-vscode", "publish-docker", "publish-homebrew"):
        assert "verify-release" in rel_wf["jobs"][pub_job]["needs"]

    # 4. Zero redundant `pip install --upgrade pip` in core CI workflows and live npm benchmark marked slow
    for wf_name in ("_reusable_verify_suite.yml", "validate_skills.yml", "ci_quality_gates.yml"):
        assert "pip install --upgrade pip" not in (wf_dir / wf_name).read_text(encoding="utf-8"), wf_name
    bench_test = (REPO_ROOT / "tests" / "general" / "test_benchmark_npx_latency.py").read_text(encoding="utf-8")
    assert "pytestmark = pytest.mark.slow" in bench_test








def test_desktop_impact_job_installs_the_shared_watcher_before_collection() -> None:
    import yaml

    workflow = REPO_ROOT / ".github/workflows/ci_quality_gates.yml"
    steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["static-gates"]["steps"]
    commands = [step.get("run", "") for step in steps]
    gate = next(i for i, cmd in enumerate(commands) if "verify_all.py --mode hub --tier impact" in cmd)
    pin = "watchdog-requirements.txt"
    install = f"python -m pip install --require-hashes --only-binary=:all: -r desktop/{pin}"
    assert any(install in cmd.splitlines() for cmd in commands[:gate])
    assert any("python -m pytest -q tests/desktop/*_contract.py" in cmd.splitlines() for cmd in commands[:gate])
    assert f"-r {pin}" in (REPO_ROOT / "desktop/requirements.txt").read_text(encoding="utf-8").splitlines()
    lock = (REPO_ROOT / "desktop" / pin).read_text(encoding="utf-8")
    assert lock.startswith("watchdog==") and "--hash=sha256:" in lock


def test_desktop_lock_references_stay_local_for_dependency_scanning() -> None:
    desktop = REPO_ROOT / "desktop"
    requirements = (desktop / "requirements.txt").read_text(encoding="utf-8").splitlines()
    for line in requirements:
        if line.startswith("-r "):
            include = (desktop / line[3:].strip()).resolve()
            assert include.parent == desktop.resolve() and include.is_file()
    build_lock = ".github/release-tools/pyinstaller.lock"
    assert (REPO_ROOT / build_lock).is_file()
    guide = (desktop / "README.vi.md").read_text(encoding="utf-8")
    assert f"-r {build_lock} -r desktop/requirements.txt" in guide

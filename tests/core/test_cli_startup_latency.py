#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario TDD Suite for CLI Cold-Start Latency Optimization:
  - M2: Lazy-import fast-path & single-command direct dispatch in tools/core/cli.py
  - M3: Deferred domain directory discovery in tools/__init__.py
  - M4: Startup latency p50/p90 SLO evaluation & regression guard in scripts/benchmark_npx_latency.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CLI_PY = REPO_ROOT / "tools" / "core" / "cli.py"


def _run_python_probe(code: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["NO_COLOR"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-B", "-c", code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=20,
    )


# ---------------------------------------------------------------------------
# M2: Python CLI Lazy-Import Fast-Path & Single-Command Direct Dispatch
# ---------------------------------------------------------------------------


def test_m2_cli_fast_dispatch_positive_zero_bloat_version_and_direct_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    """M2 Positive: --version/version avoid heavy imports and direct subcommand dispatch skips build_parser()."""
    probe = f"""
import io, json, sys, contextlib
sys.path.insert(0, {json.dumps(str(REPO_ROOT))})
before_modules = set(sys.modules)
from tools.core import cli
buf = io.StringIO()
sys.argv = [{json.dumps(str(CLI_PY))}, "--version"]
with contextlib.redirect_stdout(buf):
    try:
        cli.main()
    except SystemExit as exc:
        rc = exc.code if isinstance(exc.code, int) else 0
    else:
        rc = 0
forbidden = ["argparse", "difflib", "shutil", "tempfile", "importlib.abc", "dataclasses", "tools.core.cli_help_parser"]
loaded_forbidden = [m for m in forbidden if m in sys.modules and m not in before_modules]
print(json.dumps({{"rc": rc, "stdout": buf.getvalue(), "loaded_forbidden": loaded_forbidden}}))
"""
    res = _run_python_probe(probe)
    assert res.returncode == 0, res.stderr
    payload = json.loads(res.stdout.strip().splitlines()[-1])
    assert payload["rc"] == 0
    assert payload["stdout"].strip().startswith("Agent-QA Hub CLI v")
    assert payload["loaded_forbidden"] == [], f"Heavy modules eagerly imported on --version: {payload['loaded_forbidden']}"

    # Verify version subcommand also avoids heavy parser/shutil/difflib imports
    probe_sub = probe.replace('"--version"', '"version"')
    res_sub = _run_python_probe(probe_sub)
    assert res_sub.returncode == 0, res_sub.stderr
    payload_sub = json.loads(res_sub.stdout.strip().splitlines()[-1])
    assert payload_sub["rc"] == 0
    assert "Standardized Skills" in payload_sub["stdout"]
    assert "Thế Vị (@TeeVee98)" in payload_sub["stdout"]
    assert payload_sub["loaded_forbidden"] == [], f"Heavy modules eagerly imported on version: {payload_sub['loaded_forbidden']}"

    # Verify resolve_python_fast_dispatch classifies fast_version and direct_subcommand cleanly
    from tools.core import cli

    v_plan = cli.resolve_python_fast_dispatch(["--version"])
    assert v_plan.mode == "fast_version_flag"
    assert v_plan.subcommand == "--version"

    vs_plan = cli.resolve_python_fast_dispatch(["version"])
    assert vs_plan.mode == "fast_version_subcommand"
    assert vs_plan.subcommand == "version"

    d_plan = cli.resolve_python_fast_dispatch(["--offline", "-q", "lint", "examples/playwright-crm-suite", "--format", "json"])
    assert d_plan.mode == "direct_subcommand"
    assert d_plan.subcommand == "lint"
    assert d_plan.module_path == "tools.lint.infer_linter"
    assert d_plan.entrypoint == "main"
    assert d_plan.offline is True
    assert d_plan.quiet is True
    assert list(d_plan.forwarded_args) == ["examples/playwright-crm-suite", "--format", "json"]

    # Direct subcommand dispatch in main() MUST skip build_parser()
    def _must_not_build_parser(*_a: object, **_kw: object) -> object:
        raise AssertionError("build_parser() must NOT be called on direct_subcommand fast-path")

    dispatched: list[tuple[str, tuple[str, ...]]] = []

    def _fake_direct_exec(plan: object) -> int:
        dispatched.append((getattr(plan, "subcommand"), getattr(plan, "forwarded_args")))
        return 0

    monkeypatch.setattr(cli, "build_parser", _must_not_build_parser)
    monkeypatch.setattr(cli, "_execute_direct_dispatch_plan", _fake_direct_exec)
    monkeypatch.setattr(sys, "argv", [str(CLI_PY), "lint", "examples/playwright-crm-suite", "--format", "json"])
    with pytest.raises(SystemExit) as exc_info:
        cli.main()
    assert exc_info.value.code == 0
    assert dispatched == [("lint", ("examples/playwright-crm-suite", "--format", "json"))]


def test_m2_cli_fast_dispatch_negative_fallback_and_corrupt_manifest(tmp_path: Path) -> None:
    """M2 Negative: Help, special parser commands, unknown commands fall back to full_parser; invalid inputs fail closed."""
    from tools.core import cli

    for argv in (
        [],
        ["--help"],
        ["-h"],
        ["help"],
        ["help", "--json"],
        ["--all"],
        ["-a"],
        ["update", "--status"],
        ["set-lang", "en"],
        ["lab", "--list"],
        ["totally-unknown-cmd-xyz"],
    ):
        plan = cli.resolve_python_fast_dispatch(argv)
        assert plan.mode == "full_parser", f"Expected full_parser fallback for {argv}, got {plan.mode}"

    with pytest.raises(ValueError):
        cli.resolve_python_fast_dispatch([123])  # type: ignore[list-item]

    # Corrupt manifest must fail closed with SYNAPSE_CLI_MANIFEST_ERROR
    bad_manifest = tmp_path / "bad_cli_specs.json"
    bad_manifest.write_text("{broken json", encoding="utf-8")
    with pytest.raises(RuntimeError, match="SYNAPSE_CLI_MANIFEST_ERROR"):
        cli._load_cli_bundle_from_path(str(bad_manifest))

    # Unknown CLI command still emits Did-You-Mean / non-zero exit code via SynapseArgumentParser
    proc = subprocess.run(
        [sys.executable, str(CLI_PY), "verif"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert proc.returncode == 2
    assert "verify" in (proc.stdout + proc.stderr).lower()


def test_m2_cli_fast_dispatch_boundary_pep562_legacy_exports_and_lang_flag() -> None:
    """M2 Boundary: PEP 562 __getattr__ resolves legacy attributes lazily and preserves tool-specific --lang flags."""
    from tools.core import cli

    assert isinstance(cli.SUBCOMMAND_REGISTRY, dict) and len(cli.SUBCOMMAND_REGISTRY) >= 100
    assert isinstance(cli.CORE_COMMAND_SPECS, list) and len(cli.CORE_COMMAND_SPECS) >= 5
    assert isinstance(cli.ADVANCED_HIGHLIGHT_SPECS, list) and len(cli.ADVANCED_HIGHLIGHT_SPECS) >= 1
    assert callable(cli.cmd_lint)
    assert cli.SynapseArgumentParser is not None
    assert callable(cli._render_tiered_cli_help)

    with pytest.raises(AttributeError):
        getattr(cli, "completely_nonexistent_symbol_xyz")

    # Interface --lang vi is stripped while tool-specific --lang=python is preserved
    plan = cli.resolve_python_fast_dispatch(["-l", "vi", "lint", "--lang=python", "examples/playwright-crm-suite"])
    assert plan.mode == "direct_subcommand"
    assert plan.cli_lang == "vi"
    assert list(plan.forwarded_args) == ["--lang=python", "examples/playwright-crm-suite"]


def test_m2_cli_fast_dispatch_resilience_help_json_md_and_version_parity() -> None:
    """M2 Resilience: End-to-end CLI subprocess checks for --version, version, help --json, help --md, and --lang vi."""
    env = dict(os.environ)
    env["NO_COLOR"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    ver_flag = subprocess.run([sys.executable, str(CLI_PY), "--version"], cwd=str(REPO_ROOT), capture_output=True, encoding="utf-8", text=True, env=env, timeout=15)
    assert ver_flag.returncode == 0, ver_flag.stderr
    assert ver_flag.stdout.strip().startswith("Agent-QA Hub CLI v")
    assert len(ver_flag.stdout.strip().splitlines()) == 1

    ver_cmd = subprocess.run([sys.executable, str(CLI_PY), "version"], cwd=str(REPO_ROOT), capture_output=True, encoding="utf-8", text=True, env=env, timeout=15)
    assert ver_cmd.returncode == 0, ver_cmd.stderr
    assert "Catalog:" in ver_cmd.stdout and "Profiles" in ver_cmd.stdout
    assert "Thế Vị (@TeeVee98)" in ver_cmd.stdout

    help_json = subprocess.run([sys.executable, str(CLI_PY), "help", "--json"], cwd=str(REPO_ROOT), capture_output=True, encoding="utf-8", text=True, env=env, timeout=15)
    assert help_json.returncode == 0, help_json.stderr
    cmds = json.loads(help_json.stdout)
    assert isinstance(cmds, list) and len(cmds) >= 50

    help_md = subprocess.run([sys.executable, str(CLI_PY), "help", "--md"], cwd=str(REPO_ROOT), capture_output=True, encoding="utf-8", text=True, env=env, timeout=15)
    assert help_md.returncode == 0, help_md.stderr
    assert "| Command | Aliases | Description |" in help_md.stdout


# ---------------------------------------------------------------------------
# M3: Deferred Domain Directory Discovery in tools/__init__.py
# ---------------------------------------------------------------------------


def test_m3_tools_init_positive_zero_listdir_on_cold_import() -> None:
    """M3 Positive: import tools performs zero os.listdir scans while registering preferred domains on sys.path."""
    probe = f"""
import json, os, sys
sys.path.insert(0, {json.dumps(str(REPO_ROOT))})
listdir_calls = []
_orig_listdir = os.listdir
def _spy_listdir(p="."):
    listdir_calls.append(str(p))
    return _orig_listdir(p)
os.listdir = _spy_listdir
import tools
calls_after_import = len(listdir_calls)
core_on_path = os.path.join({json.dumps(str(REPO_ROOT))}, "tools", "core") in sys.path
lint_on_path = os.path.join({json.dumps(str(REPO_ROOT))}, "tools", "lint") in sys.path
cli_resolved = tools.resolve_tool_path("cli.py")
calls_after_resolve = len(listdir_calls)
print(json.dumps({{
    "calls_after_import": calls_after_import,
    "core_on_path": core_on_path,
    "lint_on_path": lint_on_path,
    "cli_resolved": cli_resolved,
    "calls_after_resolve": calls_after_resolve,
}}))
"""
    res = _run_python_probe(probe)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["calls_after_import"] == 0, f"Expected 0 os.listdir calls on cold import tools, got {out['calls_after_import']}"
    assert out["core_on_path"] is True
    assert out["lint_on_path"] is True
    assert out["cli_resolved"].endswith(os.path.join("tools", "core", "cli.py"))
    assert out["calls_after_resolve"] >= 1


def test_m3_tools_init_negative_unknown_attr_and_missing_tool() -> None:
    """M3 Negative: Unknown tools.<attr> raises AttributeError and missing tool path resolves deterministically."""
    import tools

    with pytest.raises(AttributeError):
        getattr(tools, "totally_nonexistent_tool_module_xyz")

    fallback = tools.resolve_tool_path("nonexistent_tool_module_xyz.py")
    assert fallback.endswith("nonexistent_tool_module_xyz.py")


def test_m3_tools_init_boundary_legacy_domains_and_idempotent_discovery() -> None:
    """M3 Boundary: Legacy _DOMAINS/_TOOL_DOMAIN_MAP/dir(tools) resolve lazily and discovery runs only once."""
    probe = f"""
import json, os, sys
sys.path.insert(0, {json.dumps(str(REPO_ROOT))})
calls = 0
_orig = os.listdir
def _spy(p="."):
    global calls
    calls += 1
    return _orig(p)
os.listdir = _spy
import tools
c0 = calls
domains = tools._DOMAINS
c1 = calls
tool_map = tools._TOOL_DOMAIN_MAP
c2 = calls
dir_names = dir(tools)
c3 = calls
print(json.dumps({{
    "c0": c0,
    "c1": c1,
    "c2": c2,
    "c3": c3,
    "has_core": "core" in domains,
    "has_cli": "cli" in tool_map,
    "has_resolve": "resolve_tool_path" in dir_names,
}}))
"""
    res = _run_python_probe(probe)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["c0"] == 0
    assert out["c1"] >= 1
    assert out["c2"] == out["c1"], "Second access must reuse cached discovery map"
    assert out["c3"] == out["c1"], "dir(tools) must reuse cached discovery map"
    assert out["has_core"] is True
    assert out["has_cli"] is True
    assert out["has_resolve"] is True


def test_m3_tools_init_resilience_redirect_finder_and_bare_import() -> None:
    """M3 Resilience: Both bare intra-tool import and tools.<tool> MetaPathFinder redirect work seamlessly."""
    probe = f"""
import json, sys
sys.path.insert(0, {json.dumps(str(REPO_ROOT))})
import tools
import tools.infer_linter as redirected
import infer_linter as bare
print(json.dumps({{
    "redirected_name": redirected.__name__,
    "bare_has_main": callable(getattr(bare, "main", None)),
    "redirected_has_main": callable(getattr(redirected, "main", None)),
}}))
"""
    res = _run_python_probe(probe)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["redirected_name"] == "tools.lint.infer_linter"
    assert out["bare_has_main"] is True
    assert out["redirected_has_main"] is True


# ---------------------------------------------------------------------------
# M4: Startup Latency CI Benchmark Lanes & Enforceable p50/p90 SLO Gates
# ---------------------------------------------------------------------------


def test_m4_startup_slo_positive_all_lanes_pass_and_output_verified() -> None:
    """M4 Positive: evaluate_startup_slo passes when all lanes meet p50/p90 SLOs with verified outputs."""
    from scripts.benchmark_npx_latency import (
        StartupLatencyBudgets,
        evaluate_startup_slo,
    )

    budgets = StartupLatencyBudgets()
    res = evaluate_startup_slo(
        package_name="@teevee98/synapse-hub",
        tarball_bytes=1_600_000,
        runtime_versions={"node": "v22.0.0", "python": "3.12.0"},
        lane_samples_ms={
            "local_version": [30.0, 32.0, 35.0, 38.0, 40.0],
            "local_help": [31.0, 33.0, 36.0, 39.0, 42.0],
            "local_js_lint": [42.0, 45.0, 48.0, 50.0, 55.0],
            "python_version": [60.0, 65.0, 70.0, 75.0, 80.0],
            "warm_npx_native": [300.0, 320.0, 350.0, 380.0, 410.0],
            "cold_install": [1200.0, 1400.0, 1500.0, 1700.0, 1900.0],
        },
        lane_output_verified={
            "local_version": True,
            "local_help": True,
            "local_js_lint": True,
            "python_version": True,
            "warm_npx_native": True,
            "cold_install": True,
        },
        budgets=budgets,
        baseline_p90_ms={"local_version": 40.0, "warm_npx_native": 400.0},
    )
    assert res.slo_passed is True
    assert res.violations == ()
    assert res.lanes["local_version"].p50_ms == 35.0
    assert res.lanes["local_version"].output_verified is True
    assert res.lanes["local_version"].baseline_p90_delta_pct == pytest.approx(0.0)

    # Verify all startup SLO DTOs remain strictly frozen/immutable
    import dataclasses

    with pytest.raises(dataclasses.FrozenInstanceError):
        budgets.local_native_p50_ms = 999.0  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        res.lanes["local_version"].runs = 99  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        res.slo_passed = False  # type: ignore[misc]

    # Small fractional positive budgets (0 < val < 1) and small positive baseline (> 0.0) work cleanly
    tiny_budgets = StartupLatencyBudgets(
        local_native_p50_ms=0.5,
        local_native_p90_ms=0.8,
        python_version_p50_ms=0.5,
        warm_npx_native_p50_ms=0.5,
        warm_npx_native_p90_ms=0.8,
        cold_install_p50_sec=0.5,
        cold_install_p90_sec=0.8,
        max_p90_regression_pct=0.5,
    )
    tiny_res = evaluate_startup_slo(
        package_name="@teevee98/synapse-hub",
        tarball_bytes=1_000,
        runtime_versions={"node": "v22"},
        lane_samples_ms={"local_version": [0.4, 0.5, 0.5]},
        lane_output_verified={"local_version": True},
        budgets=tiny_budgets,
        baseline_p90_ms={"local_version": 0.5},
    )
    assert tiny_res.slo_passed is True
    assert tiny_res.lanes["local_version"].baseline_p90_delta_pct == pytest.approx(0.0)


def test_m4_startup_slo_negative_breaches_unverified_and_p90_regression() -> None:
    """M4 Negative: Fails closed on p50/p90 SLO breach, unverified stdout, or >15% p90 regression."""
    from scripts.benchmark_npx_latency import (
        StartupLatencyBudgets,
        evaluate_startup_slo,
    )

    budgets = StartupLatencyBudgets()
    res = evaluate_startup_slo(
        package_name="@teevee98/synapse-hub",
        tarball_bytes=1_600_000,
        runtime_versions={"node": "v22.0.0", "python": "3.12.0"},
        lane_samples_ms={
            "local_version": [110.0, 120.0, 160.0],
            "local_help": [40.0, 45.0, 50.0],
            "python_version": [380.0, 400.0, 420.0],
            "warm_npx_native": [460.0, 500.0, 650.0],
        },
        lane_output_verified={
            "local_version": True,
            "local_help": False,
            "python_version": True,
            "warm_npx_native": True,
        },
        budgets=budgets,
        baseline_p90_ms={"local_version": 100.0},
    )
    assert res.slo_passed is False
    joined = " | ".join(res.violations)
    assert "local_version" in joined
    assert "local_help" in joined and "output_verified" in joined
    assert "python_version" in joined
    assert "warm_npx_native" in joined
    assert "regression" in joined.lower()

    # Omitting a lane from lane_output_verified MUST fail closed (default False)
    omitted = evaluate_startup_slo(
        package_name="@teevee98/synapse-hub",
        tarball_bytes=1_600_000,
        runtime_versions={"node": "v22.0.0"},
        lane_samples_ms={"local_version": [25.0, 26.0, 27.0]},
        lane_output_verified={},
        budgets=budgets,
    )
    assert omitted.slo_passed is False
    assert omitted.lanes["local_version"].output_verified is False
    assert any("output_verified" in v for v in omitted.violations)


def test_m4_startup_slo_boundary_exact_ceilings_and_invalid_budgets() -> None:
    """M4 Boundary: Exact SLO ceiling equality passes, +0.1ms fails, and non-positive budgets raise ValueError."""
    from scripts.benchmark_npx_latency import (
        StartupLatencyBudgets,
        evaluate_startup_slo,
    )

    budgets = StartupLatencyBudgets(
        local_native_p50_ms=100.0,
        local_native_p90_ms=150.0,
        python_version_p50_ms=350.0,
        warm_npx_native_p50_ms=450.0,
        warm_npx_native_p90_ms=600.0,
        cold_install_p50_sec=2.5,
        cold_install_p90_sec=3.0,
        max_p90_regression_pct=15.0,
    )
    at_limit = evaluate_startup_slo(
        package_name="@teevee98/synapse-hub",
        tarball_bytes=1_500_000,
        runtime_versions={"node": "v22.0.0"},
        lane_samples_ms={
            "local_version": [100.0, 100.0, 150.0],
            "python_version": [350.0, 350.0, 350.0],
            "warm_npx_native": [450.0, 450.0, 600.0],
            "cold_install": [2500.0, 2500.0, 3000.0],
        },
        lane_output_verified={
            "local_version": True,
            "python_version": True,
            "warm_npx_native": True,
            "cold_install": True,
        },
        budgets=budgets,
        baseline_p90_ms={"local_version": 130.5},  # 150/130.5 = +14.94% <= 15%
    )
    assert at_limit.slo_passed is True, at_limit.violations

    over_limit = evaluate_startup_slo(
        package_name="@teevee98/synapse-hub",
        tarball_bytes=1_500_000,
        runtime_versions={"node": "v22.0.0"},
        lane_samples_ms={"local_version": [100.1, 100.1, 150.1]},
        lane_output_verified={"local_version": True},
        budgets=budgets,
    )
    assert over_limit.slo_passed is False

    with pytest.raises(ValueError):
        evaluate_startup_slo(
            package_name="@teevee98/synapse-hub",
            tarball_bytes=1_500_000,
            runtime_versions={},
            lane_samples_ms={"local_version": []},
            lane_output_verified={"local_version": True},
            budgets=budgets,
        )

    with pytest.raises(ValueError):
        evaluate_startup_slo(
            package_name="@teevee98/synapse-hub",
            tarball_bytes=1_500_000,
            runtime_versions={},
            lane_samples_ms={"local_version": [50.0]},
            lane_output_verified={"local_version": True},
            budgets=StartupLatencyBudgets(local_native_p50_ms=0.0),
        )


@pytest.mark.xdist_group("repo_root_verify")
def test_m4_startup_slo_resilience_workflow_wiring_and_live_json_schema() -> None:
    """M4 Resilience: CI workflow invokes 15-run startup SLO gate and benchmark_npx_latency exposes startup lanes."""
    wf_path = REPO_ROOT / ".github" / "workflows" / "npm_footprint_benchmark.yml"
    wf_text = wf_path.read_text(encoding="utf-8")
    assert "--check-slo" in wf_text
    assert "--local-p50-ms" in wf_text or "--runs" in wf_text
    assert "default: \"15\"" in wf_text or "RUNS=\"${{ inputs.runs || '15' }}\"" in wf_text

    # On Windows NTFS + Defender, benchmark_npx_latency runs npm pack + 3 offline installs (pack_timeout=120s each).
    bench_timeout = 300 if os.name == "nt" else 90
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "benchmark_npx_latency.py"), "--runs", "1", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=bench_timeout,
    )
    assert res.returncode == 0, res.stderr
    payload = json.loads(res.stdout)
    assert "startup_lanes" in payload
    assert "local_version" in payload["startup_lanes"]
    assert "local_help" in payload["startup_lanes"]
    assert "local_js_lint" in payload["startup_lanes"]
    assert "python_version" in payload["startup_lanes"]
    assert payload["startup_lanes"]["local_version"]["output_verified"] is True
    assert payload["startup_lanes"]["python_version"]["output_verified"] is True
    assert "runtime_versions" in payload and "python" in payload["runtime_versions"]


def _benchmark_stream(tmp_path, body, markers):
    from scripts.benchmark_npx_latency import _timed_run_verified

    return _timed_run_verified(
        [sys.executable, "-c", body], tmp_path, dict(os.environ, PYTHONIOENCODING="cp1252"), markers,
    )[1]


def test_benchmark_stream_positive_cli(tmp_path):
    assert _benchmark_stream(tmp_path, "print(chr(0x410))", ("\u0410",)) is True


def test_benchmark_stream_negative_invalid(tmp_path):
    with pytest.raises(UnicodeDecodeError):
        _benchmark_stream(tmp_path, "import sys; sys.stdout.buffer.write(bytes([255]))", ("x",))


def test_benchmark_stream_boundary_empty(tmp_path):
    assert _benchmark_stream(tmp_path, "print(end='')", ("x",)) is False


def test_benchmark_stream_resilience_error(tmp_path):
    with pytest.raises(RuntimeError, match="\u0410"):
        _benchmark_stream(tmp_path, "import sys; sys.exit(chr(0x410))", ())

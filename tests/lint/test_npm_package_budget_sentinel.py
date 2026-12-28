#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-Scenario TDD Suite for tools/lint/npm_package_budget_sentinel.py and M1/M2 hygiene guards."""

import dataclasses
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.xdist_group("npm_pack")

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.hub.package_release import verify_archive_integrity
from tools.lint.git_pre_commit_guard import find_hub_polluting_files
from tools.lint.npm_package_budget_sentinel import (
    BUDGET_PROFILES,
    PackageBudgetConfig,
    TarballFileEntry,
    audit_runtime_boundary,
    evaluate_package_budget,
    inspect_npm_pack_payload,
    main,
)


def _sample_clean_entries() -> list[TarballFileEntry]:
    return [
        TarballFileEntry("bin/agent-qa.js", 8_000),
        TarballFileEntry("tools/core/cli.py", 35_000),
        TarballFileEntry("skills/01-web-automation/clean-pom-crafter/SKILL.md", 4_000),
        TarballFileEntry("templates/PROJECT_AI_GUIDE_TEMPLATE.md", 5_000),
        TarballFileEntry(".agent/skills/solo/SKILL.md", 6_000),
        TarballFileEntry("examples/playwright-crm-suite/package.json", 400),
        TarballFileEntry("package.json", 2_500),
    ]


class TestNpmPackageBudgetSentinel:
    def test_budget_positive_clean_payload_passes_and_aggregates_dirs(self):
        budget = BUDGET_PROFILES["p1"]
        entries = _sample_clean_entries()
        report = evaluate_package_budget(
            package_name="@teevee98/synapse-hub",
            version="5.5.1",
            tarball_bytes=2_500_000,
            unpacked_bytes=10_000_000,
            entries=entries,
            budget=budget,
        )
        assert report.passed is True
        assert report.violations == ()
        assert report.forbidden_matches == ()
        assert report.missing_required_prefixes == ()
        assert report.file_count == len(entries)
        assert report.top_dir_bytes["tools"] == 35_000
        assert report.top_dir_bytes["<root>"] == 2_500

    def test_budget_negative_rejects_vendored_artifacts_and_over_budget(self):
        budget = BUDGET_PROFILES["p1"]
        dirty_entries = _sample_clean_entries() + [
            TarballFileEntry("examples/playwright-crm-suite/node_modules/playwright-core/types/types.d.ts", 1_152_533),
            TarballFileEntry("examples/playwright-crm-suite/playwright-report/index.html", 636_790),
            TarballFileEntry("docs/reports/skill-audit-2026-11-29.vi.md", 142_000),
        ]
        report = evaluate_package_budget(
            package_name="@teevee98/synapse-hub",
            version="5.5.1",
            tarball_bytes=budget.max_tarball_bytes + 1,
            unpacked_bytes=budget.max_unpacked_bytes + 1,
            entries=dirty_entries,
            budget=budget,
        )
        assert report.passed is False
        assert len(report.forbidden_matches) == 3
        assert any("node_modules/" in m for m in report.forbidden_matches)
        assert any("playwright-report/" in m for m in report.forbidden_matches)
        assert any("tarball_bytes" in v for v in report.violations)
        assert any("unpacked_bytes" in v for v in report.violations)

    def test_budget_negative_missing_required_prefix_and_file_count_overflow(self):
        tiny_budget = PackageBudgetConfig(
            profile="custom",
            max_tarball_bytes=500_000,
            max_unpacked_bytes=1_000_000,
            max_file_count=2,
            forbidden_substrings=("node_modules/",),
            required_prefixes=("bin/", "skills/"),
        )
        entries = [
            TarballFileEntry("bin/agent-qa.js", 1000),
            TarballFileEntry("README.md", 500),
            TarballFileEntry("LICENSE", 500),
        ]
        report = evaluate_package_budget(
            package_name="@teevee98/synapse-hub",
            version="5.5.1",
            tarball_bytes=10_000,
            unpacked_bytes=20_000,
            entries=entries,
            budget=tiny_budget,
        )
        assert report.passed is False
        assert "skills/" in report.missing_required_prefixes
        assert any("file_count" in v for v in report.violations)

    def test_budget_boundary_exact_ceilings_and_invalid_inputs(self):
        budget = BUDGET_PROFILES["p1"]
        entries = _sample_clean_entries()

        # Exact ceiling equality passes
        at_limit = evaluate_package_budget(
            package_name="@teevee98/synapse-hub",
            version="5.5.1",
            tarball_bytes=budget.max_tarball_bytes,
            unpacked_bytes=budget.max_unpacked_bytes,
            entries=entries,
            budget=budget,
        )
        assert at_limit.passed is True

        # Empty entries fails closed
        empty_report = evaluate_package_budget(
            package_name="@teevee98/synapse-hub",
            version="5.5.1",
            tarball_bytes=100,
            unpacked_bytes=100,
            entries=[],
            budget=budget,
        )
        assert empty_report.passed is False
        assert any("empty" in v.lower() for v in empty_report.violations)

        # Non-positive tarball/unpacked fails closed
        zero_report = evaluate_package_budget(
            package_name="@teevee98/synapse-hub",
            version="5.5.1",
            tarball_bytes=0,
            unpacked_bytes=0,
            entries=entries,
            budget=budget,
        )
        assert zero_report.passed is False

        # Empty or whitespace-only package_name or non-positive thresholds raise ValueError
        with pytest.raises(ValueError):
            evaluate_package_budget("", "5.5.1", 100, 100, entries, budget)
        with pytest.raises(ValueError):
            evaluate_package_budget("   ", "5.5.1", 100, 100, entries, budget)
        bad_budget = PackageBudgetConfig("bad", 0, 100, 10, (), ())
        with pytest.raises(ValueError):
            evaluate_package_budget("@teevee98/synapse-hub", "5.5.1", 100, 100, entries, bad_budget)

    def test_dataclasses_are_frozen_immutable(self):
        from tools.lint.npm_package_budget_sentinel import PackageNegationAuditReport

        budget = BUDGET_PROFILES["p1"]
        entry = TarballFileEntry("bin/agent-qa.js", 100)
        report = evaluate_package_budget("@teevee98/synapse-hub", "5.5.1", 1000, 2000, _sample_clean_entries(), budget)
        audit = audit_runtime_boundary(REPO_ROOT)
        neg_report = PackageNegationAuditReport(0, (), (), (), True)

        with pytest.raises(dataclasses.FrozenInstanceError):
            budget.profile = "mutated"  # type: ignore[misc]
        with pytest.raises(dataclasses.FrozenInstanceError):
            entry.size_bytes = 999  # type: ignore[misc]
        with pytest.raises(dataclasses.FrozenInstanceError):
            report.passed = False  # type: ignore[misc]
        with pytest.raises(dataclasses.FrozenInstanceError):
            audit.non_core_bytes = 0  # type: ignore[misc]
        with pytest.raises(dataclasses.FrozenInstanceError):
            neg_report.passed = False  # type: ignore[misc]

    def test_inspect_npm_pack_payload_error_and_schema_branches(self, tmp_path, monkeypatch):
        captured_kwargs: dict[str, object] = {}

        def _fake_run(cmd, **kwargs):
            captured_kwargs.clear()
            captured_kwargs.update(kwargs)
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps([
                    {
                        "name": "@teevee98/synapse-hub",
                        "version": "5.5.1",
                        "size": 1234,
                        "unpackedSize": 5678,
                        "files": [
                            {"path": "bin/agent-qa.js", "size": 420},
                            {"path": 999, "size": 10},
                            "non_dict_entry",
                        ],
                    }
                ]),
                stderr="",
            )

        import shutil as _shutil

        monkeypatch.setattr(_shutil, "which", lambda name: "C:/npm/npm.cmd" if name == "npm.cmd" else None)
        monkeypatch.setattr(subprocess, "run", _fake_run)
        name, ver, tar_sz, unp_sz, entries = inspect_npm_pack_payload(tmp_path)
        assert captured_kwargs["capture_output"] is True
        assert captured_kwargs["text"] is True
        assert captured_kwargs["check"] is False
        assert name == "@teevee98/synapse-hub"
        assert ver == "5.5.1"
        assert tar_sz == 1234
        assert unp_sz == 5678
        assert entries == [TarballFileEntry("bin/agent-qa.js", 420)]

        # Non-zero exit captures stderr fallback and raises RuntimeError
        monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1, stdout="", stderr="npm_err_detail"))
        with pytest.raises(RuntimeError, match="npm_err_detail"):
            inspect_npm_pack_payload(tmp_path)

        # Malformed JSON payloads fail closed
        for bad_stdout in ("{}", "[]", "[123]"):
            monkeypatch.setattr(subprocess, "run", lambda *a, _s=bad_stdout, **kw: SimpleNamespace(returncode=0, stdout=_s, stderr=""))
            with pytest.raises(RuntimeError):
                inspect_npm_pack_payload(tmp_path)

    def test_budget_p2_full_feature_ceiling_and_hub_isolation(self):
        p0 = BUDGET_PROFILES["p0"]
        p1 = BUDGET_PROFILES["p1"]
        p2 = BUDGET_PROFILES["p2"]

        # Positive: all profiles cover the full package under the same ceilings
        for profile in (p0, p1, p2):
            assert profile.max_file_count == 1_200
            assert profile.max_tarball_bytes == 5_000_000
            assert profile.max_unpacked_bytes == 20_000_000
        assert p0.max_file_count >= p1.max_file_count >= p2.max_file_count
        assert p0.max_tarball_bytes >= p1.max_tarball_bytes >= p2.max_tarball_bytes
        assert p0.max_unpacked_bytes >= p1.max_unpacked_bytes >= p2.max_unpacked_bytes
        assert "tools/hub/" in p2.forbidden_substrings
        assert "tools/transpiler/" not in p2.forbidden_substrings
        assert "tools/alm/" not in p2.forbidden_substrings

        # Positive: user-facing feature modules pass P2
        feature_entries = _sample_clean_entries() + [
            TarballFileEntry("tools/transpiler/omni_transpiler.py", 12_000),
            TarballFileEntry("tools/alm/alm_bridge.py", 8_000),
            TarballFileEntry("tools/dashboard/serve_dashboard.py", 20_000),
        ]
        ok_report = evaluate_package_budget(
            package_name="@teevee98/synapse-hub",
            version="5.9.5",
            tarball_bytes=5_000_000,
            unpacked_bytes=20_000_000,
            entries=feature_entries,
            budget=p2,
        )
        assert ok_report.passed is True

        # Negative: Hub-only scripts are blocked from npm P2 tarball
        hub_entries = feature_entries + [TarballFileEntry("tools/hub/hub_publisher.py", 15_000)]
        hub_report = evaluate_package_budget(
            package_name="@teevee98/synapse-hub",
            version="5.9.5",
            tarball_bytes=2_500_000,
            unpacked_bytes=9_000_000,
            entries=hub_entries,
            budget=p2,
        )
        assert hub_report.passed is False
        assert "tools/hub/hub_publisher.py" in hub_report.forbidden_matches

        # Boundary: accept exactly 1,200 files and reject the next file
        base = _sample_clean_entries()
        pad_exact = [TarballFileEntry(f"tools/mod_{i}.py", 100) for i in range(1_200 - len(base))]
        exact_report = evaluate_package_budget(
            package_name="@teevee98/synapse-hub",
            version="5.9.5",
            tarball_bytes=5_000_000,
            unpacked_bytes=20_000_000,
            entries=base + pad_exact,
            budget=p2,
        )
        assert exact_report.passed is True
        over_report = evaluate_package_budget(
            package_name="@teevee98/synapse-hub",
            version="5.9.5",
            tarball_bytes=5_000_000,
            unpacked_bytes=20_000_000,
            entries=base + pad_exact + [TarballFileEntry("tools/mod_overflow.py", 100)],
            budget=p2,
        )
        assert over_report.passed is False
        assert any("file_count" in v for v in over_report.violations)

    @pytest.mark.parametrize("field", ["tarball_bytes", "unpacked_bytes"])
    def test_budget_p2_negative_rejects_one_extra_byte(self, field):
        sizes = {"tarball_bytes": 5_000_000, "unpacked_bytes": 20_000_000}
        sizes[field] += 1
        report = evaluate_package_budget(
            package_name="@teevee98/synapse-hub", version="1.0.0",
            entries=_sample_clean_entries(), budget=BUDGET_PROFILES["p2"], **sizes,
        )
        assert not report.passed
        assert len(report.violations) == 1
        assert report.violations[0].startswith(field + " ")

    def test_budget_cli_resilience_live_repo_check_and_boundary_audit(self, capsys):
        # Live dry-run check against worktree package.json under p1 profile
        rc = main(["--check", "--profile", "p1", "--audit-runtime-boundary", "--repo-root", str(REPO_ROOT), "--json"])
        captured = capsys.readouterr()
        payload = json.loads(captured.out)
        assert rc == 0, f"P1 budget failed: {payload}"
        assert payload["passed"] is True
        assert payload["version"] != ""
        assert payload["top_dir_bytes"]["tools"] > 0
        assert payload["tarball_bytes"] <= BUDGET_PROFILES["p1"].max_tarball_bytes
        assert payload["unpacked_bytes"] <= BUDGET_PROFILES["p1"].max_unpacked_bytes
        assert payload["file_count"] <= BUDGET_PROFILES["p1"].max_file_count
        assert payload["forbidden_matches"] == []
        boundary = payload["runtime_boundary_audit"]
        assert len(boundary["core_tool_modules"]) > 0
        assert isinstance(boundary["non_core_bytes"], int)
        assert boundary["non_core_bytes"] >= 0

        # Deterministic repeat invocation under strict P2 10/10 ceiling
        rc2 = main(["--check", "--profile", "p2", "--repo-root", str(REPO_ROOT), "--json"])
        payload2 = json.loads(capsys.readouterr().out)
        assert rc2 == 0, f"P2 10/10 budget failed: {payload2}"
        assert payload2["passed"] is True
        assert payload2["tarball_bytes"] <= BUDGET_PROFILES["p2"].max_tarball_bytes
        assert payload2["unpacked_bytes"] <= BUDGET_PROFILES["p2"].max_unpacked_bytes
        assert payload2["file_count"] <= BUDGET_PROFILES["p2"].max_file_count
        assert payload2["file_count"] == payload["file_count"]
        assert payload2["unpacked_bytes"] == payload["unpacked_bytes"]

    def test_budget_cli_negative_missing_repo_exits_nonzero(self, tmp_path, capsys):
        with pytest.raises(RuntimeError):
            inspect_npm_pack_payload(tmp_path / "nonexistent_dir")
        rc = main(["--check", "--profile", "p1", "--repo-root", str(tmp_path / "nonexistent_dir"), "--json"])
        assert rc == 1
        err_payload = json.loads(capsys.readouterr().out)
        assert err_payload["passed"] is False

    def test_runtime_boundary_audit_classifies_core_and_non_core_modules(self):
        audit = audit_runtime_boundary(REPO_ROOT)
        assert "tools/core/cli.py" in audit.core_tool_modules
        assert "tools/core/scaffold.py" in audit.core_tool_modules
        assert audit.estimated_p2_unpacked_bytes > 0

    def test_m1_m2_hygiene_guards_block_vendored_dirs_in_git_and_archives(self, tmp_path):
        # M1: pre-commit guard blocks node_modules & playwright-report even under examples/
        staged = [
            "examples/playwright-crm-suite/tests/login.spec.ts",
            "examples/playwright-crm-suite/node_modules/playwright-core/types/types.d.ts",
            "examples/playwright-crm-suite/playwright-report/index.html",
            "examples/playwright-crm-suite/test-results/trace.zip",
        ]
        polluting = find_hub_polluting_files(staged)
        assert "examples/playwright-crm-suite/tests/login.spec.ts" not in polluting
        assert "examples/playwright-crm-suite/node_modules/playwright-core/types/types.d.ts" in polluting
        assert "examples/playwright-crm-suite/playwright-report/index.html" in polluting
        assert "examples/playwright-crm-suite/test-results/trace.zip" in polluting

        # M2: archive integrity verifier rejects playwright-report & node_modules leaks
        bad_zip = tmp_path / "leaky.zip"
        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("package.json", "{}")
            zf.writestr("LICENSE", "MIT")
            zf.writestr("AGENTS.md", "# A")
            zf.writestr("tools/core/verify_all.py", "# V")
            zf.writestr("tools/hub/hub_publisher.py", "# H")
            zf.writestr("tools/security/security_scanner.py", "# S")
            zf.writestr("tools/report/generate_sbom.py", "# B")
            zf.writestr(".github/workflows/release.yml", "name: pub")
            zf.writestr(".github/workflows/security_audit.yml", "name: sec")
            zf.writestr("examples/playwright-crm-suite/playwright-report/index.html", "<html/>")
        valid, errors = verify_archive_integrity(str(bad_zip))
        assert valid is False
        assert any("playwright-report/index.html" in e for e in errors)


def test_profile_positive_cli_split_is_lossless_and_core_runs_alone(tmp_path):
    output = tmp_path / "bundles"
    subprocess.run([sys.executable, "scripts/package_dist.py", "--split-tools", str(output)],
                   cwd=REPO_ROOT, capture_output=True, text=True, check=True)
    expected = {p.relative_to(REPO_ROOT).as_posix(): p.read_bytes()
                for p in (REPO_ROOT / "tools").rglob("*.py")}
    seen = set()
    root = tmp_path / "client"
    for profile, required in (("core", "tools/orchestration/solo_runner.py"),
                              ("optional", "tools/alm/alm_bridge.py"),
                              ("experimental", "tools/orchestration/browsergym_eval.py")):
        with zipfile.ZipFile(output / (profile + ".zip")) as archive:
            assert archive.testzip() is None
            assert {"LICENSE", "NOTICE", required} <= set(archive.namelist())
            modules = {p for p in archive.namelist() if p.startswith("tools/") and p.endswith(".py")}
            assert not modules.intersection(seen)
            for path in modules:
                assert archive.read(path) == expected[path]
            seen.update(modules)
            if profile == "core":
                assert {"action.yml", "editors/vscode/scripts/stageRuntime.js",
                        "tools/report/sarif_exporter.py", "tools/mcp/qa_lsp_server.py"} <= set(archive.namelist())
                lines = sum(len(expected[p].splitlines()) for p in modules)
                assert lines <= 0.70 * sum(len(data.splitlines()) for data in expected.values())
                archive.extractall(root)
    assert seen == set(expected)
    probe = """
import importlib, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path.cwd()))
import tools
from synapse import SessionVault, LiveVisualHealer, VisualSoMHelper
assert all(isinstance(cls, type) for cls in (SessionVault, LiveVisualHealer, VisualSoMHelper))
for module in set(tools._MERGED_IMPORTS.values()):
    assert pathlib.Path(importlib.import_module(module).__file__).resolve().is_relative_to(pathlib.Path.cwd())
for cmd in json.loads(pathlib.Path('tools/TOOL_CORE_PROFILE.json').read_text(encoding='utf-8'))['categories']['cli']:
    path = pathlib.Path(cmd.split()[1])
    module = importlib.import_module('.'.join(path.with_suffix('').parts))
    assert pathlib.Path(module.__file__).resolve() == path.resolve()
"""
    result = subprocess.run([sys.executable, "-I", "-c", probe], cwd=root, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr

    # M2: core-only extraction prints experimental.zip guidance and exits 2 cleanly (no raw traceback)
    exp_run = subprocess.run(
        [sys.executable, "-I", "tools/core/cli.py", "gym-eval"],
        cwd=root,
        text=True,
        capture_output=True,
    )
    assert exp_run.returncode == 2, exp_run.stdout + exp_run.stderr
    assert "experimental.zip" in exp_run.stderr
    assert "Traceback" not in exp_run.stderr

    # Explicit healing needs the specialist layer. Fail before executing any tests.
    heal_probe = """
import pathlib, sys
sys.path.insert(0, str(pathlib.Path.cwd()))
from tools.orchestration import qa_platform
raise SystemExit(qa_platform.main(["run", "missing.py", "--heal", "local", "--json"]))
"""
    missing = subprocess.run([sys.executable, "-I", "-c", heal_probe], cwd=root, capture_output=True, text=True)
    assert missing.returncode == 2, missing.stderr
    assert "optional.zip" in json.loads(missing.stdout)["error"]
    assert "Traceback" not in missing.stderr
    with zipfile.ZipFile(output / "optional.zip") as archive:
        assert {"tools/orchestration/qa_proposal.py", "tools/orchestration/qa_repair.py",
                "tools/orchestration/qa_locator.py"} <= set(archive.namelist())
        archive.extractall(root)
    installed = subprocess.run(
        [sys.executable, "-I", "-c", probe + "\nfrom tools import orchestration\n"
         "assert callable(orchestration.qa_proposal.evaluate_run_healing)"],
        cwd=root, capture_output=True, text=True,
    )
    assert installed.returncode == 0, installed.stderr

    launcher_src = (REPO_ROOT / "bin" / "agent-qa.js").read_text(encoding="utf-8")
    assert "pkg.version || '5.5.3'" not in launcher_src
    assert "pkg.version || '0.0.0'" in launcher_src


def test_profile_negative_missing_entry_and_boundary_empty_graph(tmp_path):
    from tools.lint.npm_package_budget_sentinel import audit_runtime_boundary

    assert audit_runtime_boundary(tmp_path, entrypoints=[]).core_tool_modules == ()
    with pytest.raises(FileNotFoundError, match="missing.py"):
        audit_runtime_boundary(tmp_path, entrypoints=["tools/missing.py"])


def test_profile_closure_resolves_bare_relative_and_dynamic_imports(tmp_path):
    folder = tmp_path / "tools" / "core"
    folder.mkdir(parents=True)
    (folder / "start.py").write_text(
        "import alpha\nfrom . import beta\nimportlib.import_module('tools.core.gamma')\n", encoding="utf-8")
    for name in ("alpha", "beta", "gamma", "unrelated"):
        (folder / (name + ".py")).write_text("import start\n", encoding="utf-8")
    report = audit_runtime_boundary(tmp_path, entrypoints=["tools/core/start.py"])
    assert set(report.core_tool_modules) == {"tools/core/" + name + ".py" for name in ("start", "alpha", "beta", "gamma")}
    assert report.non_core_tool_modules == ("tools/core/unrelated.py",)


def test_m4_audit_package_negations_positive_negative_boundary(tmp_path):
    """M4 Phase 2A: detect stale/duplicate !tools negations and core-profile conflicts in package.json."""
    from tools.lint import npm_package_budget_sentinel as sentinel

    assert hasattr(sentinel, "audit_package_negations")
    live_audit = sentinel.audit_package_negations(REPO_ROOT)
    assert live_audit.passed is True
    assert live_audit.stale_negations == ()
    assert live_audit.duplicate_negations == ()
    assert live_audit.core_profile_conflicts == ()
    pkg = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))
    assert "!tools/core/repo_map.json" not in pkg["files"]
    assert "!tools/core/repo_map.txt" not in pkg["files"]
    assert "!**/repo_map.*" not in pkg["files"]
    assert "!**/repo_map.txt" in pkg["files"]
    assert "!**/repo_map.json" in pkg["files"]

    # Negative: stale, duplicate, and core-profile-conflicting negations fail closed
    bad_root = tmp_path / "bad_pkg"
    (bad_root / "tools" / "core").mkdir(parents=True)
    (bad_root / "tools" / "core" / "cli.py").write_text("# cli\n", encoding="utf-8")
    (bad_root / "tools" / "TOOL_CORE_PROFILE.json").write_text(
        json.dumps({"categories": {"cli": ["python3 tools/core/cli.py"]}}),
        encoding="utf-8",
    )
    (bad_root / "package.json").write_text(
        json.dumps(
            {
                "name": "demo",
                "files": [
                    "tools/core",
                    "!tools/core/ghost_module.py",
                    "!tools/core/cli.py",
                    "!tools/core/cli.py",
                ],
            }
        ),
        encoding="utf-8",
    )
    bad_audit = sentinel.audit_package_negations(bad_root)
    assert bad_audit.passed is False
    assert "tools/core/ghost_module.py" in bad_audit.stale_negations
    assert "!tools/core/cli.py" in bad_audit.duplicate_negations
    assert "tools/core/cli.py" in bad_audit.core_profile_conflicts

    # Boundary: missing package.json raises FileNotFoundError
    with pytest.raises(FileNotFoundError, match="package.json"):
        sentinel.audit_package_negations(tmp_path / "no_pkg")


def test_classify_tool_install_profiles_positive_boundary_and_precedence(tmp_path):
    """Verify single-source ADR-0070 profile classifier matches package_dist and obeys core precedence."""
    from scripts import package_dist
    from tools.lint import npm_package_budget_sentinel as sentinel

    assert package_dist._EXPERIMENTAL is sentinel.EXPERIMENTAL_TOOL_MODULES

    live = sentinel.classify_tool_install_profiles(REPO_ROOT)
    assert live["tools/core/verify_all.py"] == "core"
    assert live["tools/lint/auto_fixer.py"] == "core"
    assert live["tools/alm/alm_bridge.py"] == "optional"
    assert live["tools/orchestration/browsergym_eval.py"] == "experimental"

    # Boundary: empty root without tools/ returns empty mapping without raising
    assert sentinel.classify_tool_install_profiles(tmp_path) == {}

    # Precedence (Negative): a core dependency imported by a core entry promotes out of experimental
    synth = tmp_path / "synth"
    (synth / "tools" / "core").mkdir(parents=True)
    (synth / "tools" / "orchestration").mkdir(parents=True)
    (synth / "tools" / "core" / "cli.py").write_text(
        "from tools.orchestration import browsergym_eval\n",
        encoding="utf-8",
    )
    (synth / "tools" / "orchestration" / "browsergym_eval.py").write_text("# shared\n", encoding="utf-8")
    (synth / "tools" / "orchestration" / "synapse_qa_bench.py").write_text("# research\n", encoding="utf-8")
    (synth / "tools" / "extra.py").write_text("# optional\n", encoding="utf-8")
    result = sentinel.classify_tool_install_profiles(synth, entrypoints=["tools/core/cli.py"])
    assert result == {
        "tools/core/cli.py": "core",
        "tools/extra.py": "optional",
        "tools/orchestration/browsergym_eval.py": "core",
        "tools/orchestration/synapse_qa_bench.py": "experimental",
    }

    # Boundary: external repo_root seeds from its own TOOL_CORE_PROFILE.json + __init__.py without host _MERGED_IMPORTS
    ext = tmp_path / "ext_repo"
    (ext / "tools" / "lint").mkdir(parents=True)
    (ext / "tools" / "pkg").mkdir(parents=True)
    (ext / "tools" / "lint" / "auto_fixer.py").write_text("# external non-entrypoint module\n", encoding="utf-8")
    (ext / "tools" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (ext / "tools" / "custom_cli.py").write_text("# cli entry\n", encoding="utf-8")
    (ext / "tools" / "TOOL_CORE_PROFILE.json").write_text(
        json.dumps(
            {
                "categories": {
                    "cli": {
                        "python tools/custom_cli.py": "custom",
                        "single_token": "ignored",
                        "node tools/custom.js": "ignored",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    ext_result = sentinel.classify_tool_install_profiles(ext)
    assert ext_result == {
        "tools/custom_cli.py": "core",
        "tools/lint/auto_fixer.py": "optional",
        "tools/pkg/__init__.py": "core",
    }



# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Release ownership, CI coverage and failure propagation across pipelines."""

import json
import re
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"


def workflow(name):
    return yaml.load((WORKFLOWS / f"{name}.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def test_positive_single_release_owner_and_required_check():
    owners = []
    for path in WORKFLOWS.glob("*.yml"):
        data = workflow(path.stem)
        for job in data["jobs"].values():
            for step in job.get("steps", []):
                if step.get("uses", "").startswith("softprops/action-gh-release@"):
                    owners.append(path.name)
    assert owners == ["release.yml"]
    assert workflow("release")["jobs"]["release-please"]["steps"][0]["with"]["skip-github-release"] == "true"
    assert workflow("release")["on"]["push"]["tags"] == ["v*"]
    assert workflow("copilot-setup-steps")["on"]["push"]["branches"] == ["**"]
    assert not (WORKFLOWS / "cleanup_npm_versions.yml").exists()
    jobs = workflow("validate_skills")["jobs"]
    assert set(jobs["validate-skills"]["needs"]) == {"preflight", "static-checks", "skills-matrix", "security-audit"}
    static = "\n".join(s.get("run", "") for s in jobs["static-checks"]["steps"])
    assert "verify_all.py --mode hub --fast" in static and "lint_ai_docs.py" not in static
    assert json.loads((ROOT / "synapse.config.json").read_text())["quality_gates"]["gates"]["gate_4_ai_docs_lint"]


@pytest.mark.parametrize("channel", ["npm", "pypi", "vscode"])
def test_negative_manual_recovery_never_publishes_by_default(channel):
    data = workflow("release")
    assert set(data["on"]) == {"push", "workflow_dispatch"}
    assert data["on"]["workflow_dispatch"]["inputs"]["publish"]["default"] == "false"
    verify = "verify-and-build-sdist-wheel" if channel == "pypi" else f"verify-{channel}"
    assert data["jobs"][verify]["if"] == f"github.event_name == 'workflow_dispatch' && inputs.mode == '{channel}'"
    assert "write" not in data["jobs"][verify].get("permissions", data["permissions"]).values()
    for name in (["publish-npm", "publish-github-packages"] if channel == "npm" else [f"publish-{channel}"]):
        job = data["jobs"][name]
        assert set(job["needs"]) == {"verify-release", verify}
        guard = " ".join(job["if"].split())
        assert "!cancelled()" in guard and "needs.verify-release.result == 'success'" in guard
        assert f"inputs.mode == '{channel}' && inputs.publish == true && needs.{verify}.result == 'success'" in guard
        assert job["permissions"]["contents"] == "read"


def test_boundary_short_pr_preserves_all_platforms_without_duplicate_suites():
    matrix = workflow("validate_skills")["jobs"]["skills-matrix"]
    rows = matrix["strategy"]["matrix"]["include"]
    assert len({(r["os"], r["python-version"]) for r in rows}) == 5
    for os_name in ("macos-15-intel", "windows-latest"):
        assert sorted((r["shard_index"], r["shard_total"]) for r in rows if r["os"] == os_name) == [
            ("1", "2"), ("2", "2")
        ]
    smoke, = [s for s in matrix["steps"] if "test_cli_smoke.py" in s.get("run", "")]
    assert smoke["if"] == "matrix.shard_index == 1"
    short, = [s for s in matrix["steps"] if "test_packaging_wheel.py" in s.get("run", "")]
    assert "full-matrix" in short["if"] and "pull_request" in short["if"]
    assert "--shard-index ${{ matrix.shard_index }} --shard-total ${{ matrix.shard_total }}" in short["run"]
    assert len(set(re.findall(r"tests/[\w/]+\.py", short["run"]))) == 7


def test_cli_benchmark_rejects_untrusted_shell_and_preserves_exit_codes():
    steps = workflow("ci_quality_gates")["jobs"]["npm-footprint-and-latency"]["steps"]
    budget, latency = steps[-2:]
    assert "npm_package_budget_sentinel.py --check" in budget["run"]
    assert "inputs.runs" in latency["env"]["RUNS"]
    assert '--runs "$RUNS"' in latency["run"] and "--check-slo" in latency["run"]
    for step in (budget, latency):
        assert "inputs." not in step["run"]
        assert "| tee" not in step["run"] or "set -euo pipefail" in step["run"]


@pytest.mark.parametrize("name,job", [("ci_auto_heal", "publish-auto-heal-pr"), ("lockfile_cve_refresh", "publish-refresh-pr")])
def test_resilience_verified_patches_survive_checkout(name, job):
    steps = workflow(name)["jobs"][job]["steps"]
    download, = [s for s in steps if s.get("uses", "").startswith("actions/download-artifact@")]
    assert download["with"]["path"] == "${{ runner.temp }}/incoming_bundle"
    verify, = [s for s in steps if "hashlib.sha256" in s.get("run", "")]
    assert 'os.environ["RUNNER_TEMP"]' in verify["run"]
    assert 'git apply --index "$RUNNER_TEMP/incoming_bundle/' in steps[-1]["run"]


def test_gitlab_jobs_share_rules_and_acceptance_receives_actual_reports():
    data = yaml.safe_load((ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8"))
    jobs = {key: val for key, val in data.items() if isinstance(val, dict) and "stage" in val}
    gate = jobs["dod-acceptance-gatekeeper"]
    assert "merge_request_event" in str(gate["rules"])
    assert set(gate["needs"]) == set(jobs) - {"dod-acceptance-gatekeeper"}
    for job in jobs.values():
        assert job["rules"] == gate["rules"]
    static = jobs["static-defect-sentinel"]
    assert "verify_all.py --mode hub --parallel" in str(static["script"])
    assert "pytest tests " not in str(static["script"])
    assert "reports/verify_all_report.json" in static["artifacts"]["paths"]
    assert "reports/perf/" in jobs["perf-sla-sentinel"]["artifacts"]["paths"]
    assert "--artifacts-dir reports" in str(gate["script"])
    lock = json.loads((ROOT / "examples/playwright-crm-suite/package-lock.json").read_text())
    version = lock["packages"]["node_modules/@playwright/test"]["version"]
    assert f":v{version}-" in jobs["playwright-e2e-suite"]["image"]


def test_workflow_timeouts_pins_and_artifact_expiry():
    for path in WORKFLOWS.glob("*.yml"):
        for job in workflow(path.stem)["jobs"].values():
            if "runs-on" in job:
                assert int(job.get("timeout-minutes", 0)) > 0, path
            for step in job.get("steps", []):
                action = step.get("uses", "")
                if action and not action.startswith("./"):
                    assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", action), (path, action)
                if action.startswith("actions/upload-artifact@"):
                    assert 1 <= int(step["with"]["retention-days"]) <= 14, path

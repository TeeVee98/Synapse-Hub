# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
from pathlib import Path
import re
import yaml
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import json


def workflow():
    body = Path(".github/workflows/weekly_qa_radar.yml").read_text(encoding="utf-8")
    data = yaml.load(body, Loader=yaml.BaseLoader)
    assert data["permissions"] == {"contents": "read"}
    assert data["jobs"]["replay"].get("permissions", data["permissions"]) == {"contents": "read"}
    return body


def test_positive_readonly_scheduled():
    body = workflow()
    assert "contents: read" in body and "schedule:" in body and "workflow_dispatch:" in body
    for action in re.findall(r"uses: (\S+)", body):
        assert re.fullmatch(r"actions/[\w-]+@[a-f0-9]{40}", action)


def test_negative_no_upstream_execution():
    body = workflow()
    assert "persist-credentials: false" in body
    assert "npm install" not in body and "pull_request_target" not in body
    assert "if: always()" in body


def test_boundary_unreviewed(tmp_path):
    manifest = tmp_path / "empty.json"
    manifest.write_text('{"projects":[]}')
    out = tmp_path / "receipt.json"
    proc = run_cli_inprocess([sys.executable, "benchmarks/real_world_fpr_runner.py",
                           "--manifest", str(manifest), "--labels", str(tmp_path / "missing"),
                           "--corpus-root", str(tmp_path), "--json", "--out", str(out)],
                          capture_output=True, text=True, timeout=10)
    assert proc.returncode == 2 and json.loads(out.read_text())["verdict"] == "invalid"


def test_cli_paired_and_pinned():
    body = workflow()
    for flag in ("--manifest", "--labels", "--corpus-root", "--baseline-report", "--cli-root"):
        assert flag in body
    assert "sha256" in body and "actions/upload-artifact@" in body


def test_scheduled_jobs_wait_for_reviewed_inputs():
    guard = yaml.load(workflow(), Loader=yaml.BaseLoader)["jobs"]["replay"]["if"]
    assert guard == (
        "(github.event_name == 'schedule' && github.event.schedule == '17 4 * * 1' && vars.LINT_CORPUS_READY == 'true') || "
        "(github.event_name == 'workflow_dispatch' && inputs.task == 'lint-corpus')"
    )

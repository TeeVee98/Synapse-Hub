# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Keep the public acceptance record discoverable and its CLI examples usable."""

import json
from pathlib import Path
from tests.helpers.cli_harness import run_cli_inprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
ADR = ROOT / "docs/adr/ADR-0046-verification-scope.md"


def test_positive_inventory_links_decision_once():
    index = ADR.with_name("README.md").read_text(encoding="utf-8")
    assert index.count(f"](./{ADR.name})") == 1
    assert "Thế Vị (@TeeVee98)" in ADR.read_text(encoding="utf-8")


def test_cli_examples_and_negative_boundary_describe_observed_behavior(tmp_path):
    doc = ADR.read_text(encoding="utf-8")
    for script in ("tools/reasoning/property_evidence.py", "benchmarks/qa_eval/blind_comparison.py"):
        assert script in doc
        proc = run_cli_inprocess([sys.executable, str(ROOT / script), "--help"], capture_output=True)
        assert proc.returncode == 0 and b"usage:" in proc.stdout
    for term in ("inconclusive", "bounded", "stale", "order_flips", "13", "12345"):
        assert term in doc
    proc = run_cli_inprocess([sys.executable, str(ROOT / "tools/reasoning/property_evidence.py"),
                           "--root", str(tmp_path), "status", "identity"], capture_output=True)
    assert proc.returncode == 1 and json.loads(proc.stdout)["state"] == "unknown"

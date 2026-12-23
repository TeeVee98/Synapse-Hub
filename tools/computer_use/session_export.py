# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Validate the authenticated session before handing it to Trace2POM."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
from typing import Callable, Optional

from tools.computer_use.evidence_collector import CuEvidenceCollector
from tools.transpiler import trace_to_pom as pom


def export_session(collector: CuEvidenceCollector, options: dict[str, object],
                   trace_digest: Optional[str] | Callable[[], str]) -> dict[str, object]:
    out = options.get("out")
    target = options.get("target", "playwright-ts")
    if target not in ("playwright-ts", "playwright-python"):
        raise ValueError("Unsupported Playwright target")
    if not isinstance(out, str) or not out.strip() or ".." in Path(out).parts:
        raise ValueError("Invalid output directory")
    folder = Path(out).resolve()
    if not folder.is_relative_to(Path.cwd()) or folder.exists():
        raise ValueError("Choose a new directory inside the workspace")
    snapshot = collector.dump_jsonl()
    if not collector.verify_chain() or snapshot != collector.dump_jsonl():
        raise ValueError("Invalid evidence chain")
    rows = [json.loads(line)["payload"] for line in snapshot.splitlines()[1:]]
    if not rows or any(r["ok"] is not True or r["mode"] not in ("drive", "background") for r in rows):
        raise ValueError("Only successful live actions can be exported")
    assertions = sum(r["action"] in ("assert_text", "assert_url", "assert_network") for r in rows)
    if not assertions:
        raise ValueError("At least one verified assertion is required")
    trace = collector.output_dir / "trace.zip"
    events = None
    if callable(trace_digest):
        trace_digest = trace_digest()
    if trace_digest is not None:
        if not trace_digest or trace.is_symlink() or hashlib.sha256(trace.read_bytes()).hexdigest() != trace_digest:
            raise ValueError("Trace integrity check failed")
        events, _, _ = pom.parse_playwright_trace_zip(str(trace))
    config = pom.Trace2PomConfigDTO(input_path=str(trace), emit_network_stubs=False,
                                    target_framework="playwright-ts" if target == "playwright-ts" else "playwright-python")
    files = pom.convert_verified_session(rows, events, config)
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        stage = Path(temp) / "suite"
        for name, code in files.items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(code, encoding="utf-8")
        stage.rename(folder)
    return {"ok": True, "source": "trace.zip" if events is not None else "events.jsonl",
            "assertions": assertions, "files": sorted(files), "out": str(folder),
            "inputs": [f"CU_INPUT_{i}" for i, row in enumerate(rows, 1)
                       if row["action"] in ("type", "fill", "dialog") and row["replay"]["value"] == "[REDACTED]"]}

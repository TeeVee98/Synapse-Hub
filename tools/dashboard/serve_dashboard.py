#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Enterprise QA Hub - Unified All-in-One Web Portal & Mission Control.
Consolidates Welcome Landing, Executive KPI, 11 DoD Quality Gates, dynamic Skills/Tools
catalogs, ALM Integration, and Live Interactive Console with artifact-backed telemetry
provenance (never presenting hardcoded demo figures as live operational metrics).

Usage:
    python3 tools/dashboard/serve_dashboard.py                  # Start local server on port 8088
    python3 tools/dashboard/serve_dashboard.py --port 8090       # Custom port
    python3 tools/dashboard/serve_dashboard.py --export report.html  # Export standalone HTML
    python3 tools/dashboard/serve_dashboard.py --json           # Output status JSON to stdout
    python3 tools/dashboard/serve_dashboard.py --open           # Open in default browser
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import html as html_lib
import json
import os
import re
import subprocess
import io
import sys
from typing import Any, Dict, List, Literal, Optional, Tuple

_CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_ROOT = os.path.dirname(_CURRENT_DIR)
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)

for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.report import view_locale

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

ProvenanceMode = Literal["LIVE_ARTIFACT", "UNVERIFIED"]
GateStatus = Literal["PASS", "FAIL", "SKIPPED", "UNVERIFIED"]
AssuranceTier = Literal["DETERMINISTIC", "HEURISTIC_OR_LIVE", "ARTIFACT_DEPENDENT", "MIXED_SIMULATION"]


@dataclass(frozen=True)
class TelemetryProvenanceDTO:
    mode: ProvenanceMode
    source_path: Optional[str]
    generated_at: Optional[str]
    commit_sha: Optional[str]


@dataclass(frozen=True)
class HubGateStatusDTO:
    gate: int
    name: str
    status: GateStatus
    assurance_tier: AssuranceTier
    detail: str
    tool: str
    cmd: str
    provenance: TelemetryProvenanceDTO


_GATE_CATALOG: Tuple[Tuple[int, str, AssuranceTier, str, str, str], ...] = (
    (1, "UTF-8 No BOM Encoding", "DETERMINISTIC", "Checks UTF-8 No BOM compliance across tracked files", "verify_all.py", "python3 tools/core/verify_all.py --mode hub"),
    (2, "Path Portability", "DETERMINISTIC", "Detects machine-specific absolute paths in sources", "verify_all.py", "python3 tools/core/verify_all.py --mode hub"),
    (3, "Clean POM Flat Architecture", "DETERMINISTIC", "Verifies selectors are encapsulated inside Page Classes", "gate_03_clean_pom.py", "python3 tools/core/verify_all.py --mode hub"),
    (4, "Anti-Drift AI Documentation", "DETERMINISTIC", "Verifies documented symbols and relative Markdown links against AST", "lint_ai_docs.py", "python3 tools/lint/lint_ai_docs.py"),
    (5, "Temporary File Blacklist", "DETERMINISTIC", "Detects banned temporary artifacts, dumps, or cache files", "gate_05_blacklist.py", "python3 tools/core/verify_all.py --mode hub"),
    (6, "Credential & Secret Security", "DETERMINISTIC", "Scans sources and index for plaintext secrets, keys, and tokens", "gate_06_credentials.py", "python3 tools/core/verify_all.py --mode hub"),
    (7, "Infer Static Defect & Fake-Pass Sentinel", "DETERMINISTIC", "Detects 0-assert tests, swallowed exceptions, and hard sleeps", "infer_linter.py", "python3 tools/lint/infer_linter.py"),
    (8, "Syntactic Mutation Sensitivity", "HEURISTIC_OR_LIVE", "Measures assertion sensitivity (DoD threshold >= 80%)", "micro_mutator.py", "python3 tools/lint/micro_mutator.py"),
    (9, "Skill Routing & Collision Guard", "DETERMINISTIC", "Validates skill index parity and routing cosine similarity < 0.75", "skill_collision_guard.py", "python3 tools/lint/skill_collision_guard.py"),
    (10, "Performance SLA Sentinel", "ARTIFACT_DEPENDENT", "Evaluates P95 <= 500ms and error rate <= 1.0% from JTL/perf artifacts", "jtl_analyzer.py", "python3 tools/core/verify_all.py --mode hub"),
    (11, "15-Tier Token Reduction Architecture", "MIXED_SIMULATION", "Verifies active token-reduction tiers and flags INFO/SIMULATION tiers", "gate_11_token_reduction.py", "python3 tools/core/gates/gate_11_token_reduction.py"),
)


def _read_json_file(path: str) -> Optional[Dict[str, Any]]:
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def resolve_hub_version(repo_root: str) -> str:
    """Reads canonical Hub semantic version from package.json or pyproject.toml without hardcoding."""
    pkg = _read_json_file(os.path.join(repo_root, "package.json"))
    if pkg and isinstance(pkg.get("version"), str) and pkg["version"].strip():
        return str(pkg["version"]).strip()

    pyproject_path = os.path.join(repo_root, "pyproject.toml")
    if os.path.isfile(pyproject_path):
        try:
            with open(pyproject_path, "r", encoding="utf-8") as fh:
                text = fh.read()
            match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
            if match:
                return match.group(1).strip()
        except OSError as err:
            sys.stderr.write(f"[serve_dashboard] Could not read {pyproject_path}: {err}\n")
    return "unknown"


def _normalize_gate_status(raw_status: Any) -> GateStatus:
    val = str(raw_status or "").strip().upper()
    if val in ("PASS", "PASSED", "OK", "TRUE"):
        return "PASS"
    if val in ("FAIL", "FAILED", "ERROR", "FALSE"):
        return "FAIL"
    if val in ("SKIP", "SKIPPED", "N/A"):
        return "SKIPPED"
    return "UNVERIFIED"


def _load_verify_artifact(repo_root: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    candidates = (
        os.path.join(repo_root, "reports", "verify_all_ratchet.json"),
        os.path.join(repo_root, "reports", "verify_all.json"),
        os.path.join(repo_root, "reports", "quality_gates.json"),
    )
    for path in candidates:
        data = _read_json_file(path)
        if data is not None:
            return data, os.path.relpath(path, repo_root).replace("\\", "/")
    return None, None


def _extract_gate_entry(verify_data: Dict[str, Any], gate_num: int) -> Optional[Dict[str, Any]]:
    gates_obj = verify_data.get("gates")
    key_candidates = (f"gate_{gate_num:02d}", f"gate_{gate_num}", str(gate_num))
    if isinstance(gates_obj, dict):
        for key in key_candidates:
            entry = gates_obj.get(key)
            if isinstance(entry, dict):
                return entry
    if isinstance(gates_obj, list):
        for item in gates_obj:
            if isinstance(item, dict) and item.get("gate") == gate_num:
                return item
    for key in key_candidates:
        entry = verify_data.get(key)
        if isinstance(entry, dict):
            return entry
    return None


def _build_unverified_gate_detail(
    gate_num: int,
    default_detail: str,
    mutation_score: Optional[float],
    sla_p95_ms: Optional[float],
    skills_total: int,
) -> str:
    if gate_num == 8 and mutation_score is not None:
        return f"Measured mutation score: {mutation_score:.2f}% (verify_all artifact not present)"
    if gate_num == 9 and skills_total > 0:
        return f"{skills_total} indexed skills (verify_all artifact not present)"
    if gate_num == 10 and sla_p95_ms is not None:
        return f"Measured P95: {sla_p95_ms}ms (verify_all artifact not present)"
    return f"{default_detail} (No fresh verification artifact found)"


def load_gate_statuses_from_artifacts(
    repo_root: str,
    mutation_score: Optional[float] = None,
    sla_p95_ms: Optional[float] = None,
    skills_total: int = 0,
) -> Tuple[HubGateStatusDTO, ...]:
    """Builds all 11 DoD Quality Gate records backed by real artifacts or explicit UNVERIFIED provenance."""
    verify_data, verify_rel = _load_verify_artifact(repo_root)
    artifact_ts = str(verify_data.get("timestamp") or verify_data.get("generated_at") or "") if verify_data else None
    artifact_commit = str(verify_data.get("commit") or verify_data.get("commit_sha") or "") if verify_data else None

    records: List[HubGateStatusDTO] = []
    for gate_num, name, tier, default_detail, tool_name, cmd in _GATE_CATALOG:
        entry = _extract_gate_entry(verify_data, gate_num) if verify_data else None
        if entry is not None and verify_rel is not None:
            status = _normalize_gate_status(entry.get("status"))
            detail_val = entry.get("detail")
            detail = str(detail_val) if isinstance(detail_val, str) and detail_val.strip() else default_detail
            provenance = TelemetryProvenanceDTO(
                mode="LIVE_ARTIFACT" if status != "UNVERIFIED" else "UNVERIFIED",
                source_path=verify_rel,
                generated_at=artifact_ts or None,
                commit_sha=artifact_commit or None,
            )
        else:
            status = "UNVERIFIED"
            detail = _build_unverified_gate_detail(
                gate_num, default_detail, mutation_score, sla_p95_ms, skills_total
            )
            provenance = TelemetryProvenanceDTO(
                mode="UNVERIFIED",
                source_path=None,
                generated_at=None,
                commit_sha=None,
            )

        records.append(
            HubGateStatusDTO(
                gate=gate_num,
                name=name,
                status=status,
                assurance_tier=tier,
                detail=detail,
                tool=tool_name,
                cmd=cmd,
                provenance=provenance,
            )
        )
    return tuple(records)


def _collect_tools_catalog(tools_root: str) -> Dict[str, Any]:
    tools_data = _read_json_file(os.path.join(tools_root, "TOOL_INDEX.json"))
    if tools_data is None:
        return {"total": 0, "categories": {}, "list": []}
    all_tools: List[Dict[str, str]] = []
    seen_cmds = set()
    cats: Dict[str, int] = {}
    for role, role_content in tools_data.items():
        if not isinstance(role_content, dict):
            continue
        for cmd, desc in role_content.items():
            if not isinstance(cmd, str) or not cmd.startswith("python tools/") or cmd in seen_cmds:
                continue
            seen_cmds.add(cmd)
            parts = cmd.split("/")
            category = parts[1] if len(parts) > 2 else "root"
            cats[category] = cats.get(category, 0) + 1
            all_tools.append({
                "command": cmd,
                "name": os.path.basename(parts[-1]),
                "category": category,
                "role": str(role),
                "description": str(desc),
            })
    return {"total": len(all_tools), "categories": cats, "list": all_tools}


def _load_paired_token_taxonomy(root: str) -> Dict[str, Any]:
    """Read-only loader for 5-bucket paired token telemetry from .synapse/telemetry.db."""
    default_payload: Dict[str, Any] = {
        "status": "UNVERIFIED",
        "provider_observed_runs": 0,
        "paired_runs_count": 0,
        "buckets": {
            "input_tokens_avoided": 0,
            "provider_cached_tokens": 0,
            "cache_creation_tokens": 0,
            "cache_hit_ratio_p50_pct": 0.0,
            "output_tokens_avoided": 0,
            "avoided_disk_io_bytes": 0,
            "offline_estimated_tokens_saved": 0,
        },
        "input_reduction_p50_pct": 0.0,
        "quality_parity_pass_rate": 0.0,
    }
    db_path = os.path.join(root, ".synapse", "telemetry.db")
    if not os.path.isfile(db_path):
        return default_payload
    import sqlite3

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='paired_provider_receipts'")
        if cur.fetchone() is None:
            return default_payload
        cur.execute(
            """
            SELECT provider_observed, input_tokens_avoided, provider_cached_tokens,
                   cache_creation_tokens, output_tokens_avoided, avoided_disk_io_bytes,
                   offline_estimated_tokens_saved, input_reduction_pct, cache_hit_ratio_pct,
                   quality_parity_passed
            FROM paired_provider_receipts
            """
        )
        rows = cur.fetchall()
    except sqlite3.Error:
        return default_payload
    finally:
        conn.close()

    total = len(rows)
    if total == 0:
        return default_payload

    def _med(vals: List[float]) -> float:
        s = sorted(vals)
        mid = len(s) // 2
        return round(s[mid] if len(s) % 2 == 1 else (s[mid - 1] + s[mid]) / 2.0, 2)

    obs_rows = [r for r in rows if int(r[0]) == 1]
    in_pcts = [float(r[7]) for r in obs_rows] or [float(r[7]) for r in rows]
    cache_pcts = [float(r[8]) for r in obs_rows] or [float(r[8]) for r in rows]
    q_pass = sum(1 for r in rows if int(r[9]) == 1)
    return {
        "status": "PROVIDER_OBSERVED" if obs_rows else "OFFLINE_ESTIMATE",
        "provider_observed_runs": len(obs_rows),
        "paired_runs_count": total,
        "buckets": {
            "input_tokens_avoided": sum(int(r[1]) for r in obs_rows),
            "provider_cached_tokens": sum(int(r[2]) for r in obs_rows),
            "cache_creation_tokens": sum(int(r[3]) for r in obs_rows),
            "cache_hit_ratio_p50_pct": _med(cache_pcts),
            "output_tokens_avoided": sum(int(r[4]) for r in obs_rows),
            "avoided_disk_io_bytes": sum(int(r[5]) for r in rows),
            "offline_estimated_tokens_saved": sum(int(r[6]) for r in rows),
        },
        "input_reduction_p50_pct": _med(in_pcts),
        "quality_parity_pass_rate": round(q_pass / total, 4),
    }


def collect_hub_telemetry(repo_root: Optional[str] = None) -> Dict[str, Any]:
    """Collect operational metrics, catalogs, and 11 quality gates with explicit artifact provenance."""
    root = os.path.abspath(repo_root) if repo_root else _REPO_ROOT
    tools_root = os.path.join(root, "tools")

    version = resolve_hub_version(root)
    provenance_sources: List[str] = []
    latest_timestamp: Optional[str] = None
    latest_commit: Optional[str] = None

    telemetry: Dict[str, Any] = {
        "hub_name": "Synapse-Hub Enterprise QA",
        "author": "Thế Vị (@TeeVee98)",
        "version": version,
        "license": "MIT",
        "timestamp": "",
        "telemetry_provenance": {
            "mode": "UNVERIFIED",
            "sources": [],
            "generated_at": None,
            "commit_sha": None,
        },
        "project_state": {},
        "quality_gates": [],
        "tools_summary": _collect_tools_catalog(tools_root),
        "skills_summary": {"total": 0, "domains": {}, "list": []},
        "mutation_score": None,
        "test_suite_summary": {
            "status": "UNVERIFIED",
            "total_passed": None,
            "total_skipped": None,
            "total_failed": None,
            "duration_sec": None,
            "sla_p95_ms": None,
        },
        "alm_status": {
            "jira": {"configured": False, "project_key": "AUTO", "base_url": "https://jira.example.com"},
            "testrail": {"configured": False, "base_url": "https://testrail.example.com"},
            "dry_run": True,
        },
        "token_taxonomy": _load_paired_token_taxonomy(root),
    }

    # 1. Project State
    state_file = os.path.join(root, "project_state.json")
    state_data = _read_json_file(state_file)
    if state_data is not None:
        telemetry["project_state"] = state_data
        telemetry["timestamp"] = str(state_data.get("last_sync", ""))
    elif os.path.exists(state_file):
        telemetry["project_state"] = {"status": "UNKNOWN", "error": "Invalid project_state.json"}

    # 2. Skills Catalog (dynamic from skills_index.json)
    skills_file = os.path.join(root, "skills_index.json")
    skills_data = _read_json_file(skills_file)
    if skills_data is not None:
        raw_skills = skills_data.get("skills", [])
        skills_list = raw_skills if isinstance(raw_skills, list) else []
        telemetry["skills_summary"]["total"] = len(skills_list)
        telemetry["skills_summary"]["list"] = skills_list
        domains: Dict[str, int] = {}
        for skill in skills_list:
            if isinstance(skill, dict):
                dom = str(skill.get("domain", "other"))
                domains[dom] = domains.get(dom, 0) + 1
        telemetry["skills_summary"]["domains"] = domains

    # 4. Live Mutation Artifact (never hardcode demo percentage when absent)
    mutant_path = os.path.join(root, "reports", "mutant_baseline.json")
    mutant_data = _read_json_file(mutant_path)
    if mutant_data is not None and isinstance(mutant_data.get("kill_rate_pct"), (int, float)):
        telemetry["mutation_score"] = float(mutant_data["kill_rate_pct"])
        provenance_sources.append("reports/mutant_baseline.json")
        latest_timestamp = str(mutant_data.get("generated_at") or latest_timestamp or "") or None
        latest_commit = str(mutant_data.get("commit") or latest_commit or "") or None

    # 5. Live Performance Artifact
    for perf_rel in ("reports/perf_metrics.json", "reports/perf/perf_metrics.json"):
        perf_data = _read_json_file(os.path.join(root, perf_rel))
        if perf_data is not None and isinstance(perf_data.get("p95_ms"), (int, float)):
            telemetry["test_suite_summary"]["sla_p95_ms"] = float(perf_data["p95_ms"])
            provenance_sources.append(perf_rel)
            latest_timestamp = str(perf_data.get("generated_at") or latest_timestamp or "") or None
            break

    # 6. Live Pytest Execution Summary Artifact
    pytest_summary_path = os.path.join(root, "reports", "pytest_summary.json")
    pytest_data = _read_json_file(pytest_summary_path)
    if pytest_data is not None and isinstance(pytest_data.get("total_passed"), int):
        telemetry["test_suite_summary"]["total_passed"] = int(pytest_data["total_passed"])
        telemetry["test_suite_summary"]["total_skipped"] = int(pytest_data.get("total_skipped", 0))
        telemetry["test_suite_summary"]["total_failed"] = int(pytest_data.get("total_failed", 0))
        if isinstance(pytest_data.get("duration_sec"), (int, float)):
            telemetry["test_suite_summary"]["duration_sec"] = float(pytest_data["duration_sec"])
        telemetry["test_suite_summary"]["status"] = "LIVE_ARTIFACT"
        provenance_sources.append("reports/pytest_summary.json")
        latest_timestamp = str(pytest_data.get("generated_at") or latest_timestamp or "") or None

    # 7. 11 DoD Quality Gates (artifact-backed or UNVERIFIED)
    gate_dtos = load_gate_statuses_from_artifacts(
        root,
        mutation_score=telemetry["mutation_score"],
        sla_p95_ms=telemetry["test_suite_summary"]["sla_p95_ms"],
        skills_total=int(telemetry["skills_summary"]["total"]),
    )
    telemetry["quality_gates"] = [asdict(g) for g in gate_dtos]
    if any(g.provenance.mode == "LIVE_ARTIFACT" for g in gate_dtos):
        for g in gate_dtos:
            if g.provenance.source_path and g.provenance.source_path not in provenance_sources:
                provenance_sources.append(g.provenance.source_path)
            if g.provenance.generated_at and not latest_timestamp:
                latest_timestamp = g.provenance.generated_at
            if g.provenance.commit_sha and not latest_commit:
                latest_commit = g.provenance.commit_sha

    if provenance_sources:
        telemetry["telemetry_provenance"] = {
            "mode": "LIVE_ARTIFACT",
            "sources": provenance_sources,
            "generated_at": latest_timestamp,
            "commit_sha": latest_commit,
        }
        if telemetry["test_suite_summary"]["status"] == "UNVERIFIED" and telemetry["test_suite_summary"]["sla_p95_ms"] is not None:
            telemetry["test_suite_summary"]["status"] = "PARTIAL_ARTIFACT"

    return telemetry


_HUB_CSS = """/* hub:start */
/* Synapse Hub by Thế Vị (@TeeVee98) | MIT */
:root {
  --hub-sans: -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;
  --hub-mono: ui-monospace,SFMono-Regular,Consolas,monospace;
  --hub-radius: 12px; --hub-control: 8px; --hub-gap: 12px; --hub-speed: 140ms;
  --hub-bg: #080D17; --hub-panel: #0F172E; --hub-rail: #0A1125; --hub-card: #14212E;
  --hub-text: #EDF5FF; --hub-muted: #A1B1C9; --hub-line: #30435F; --hub-border: #627B99;
  --hub-brand: #51F0CE; --hub-on-brand: #04201C; --hub-code: #9EDFFF;
  --hub-pass: #64E59A; --hub-fail: #FF91A0; --hub-warn: #FFD16B;
  --hub-active: #84C4FF; --hub-ai: #CBB5FF; --hub-sim: #A1B1C9;
  --hub-fail-bg: #351A29; --hub-warn-bg: #2E2415; --hub-pass-bg: #10352C;
}
svg[data-hub-icon] {
  width: 1.125em; height: 1.125em; display: inline-block; flex: none;
  vertical-align: -.18em; fill: none; stroke: currentColor; stroke-width: 1.75;
  stroke-linecap: round; stroke-linejoin: round; pointer-events: none;
}
/* hub:end */"""

_PAGE_HEAD = "".join(("""<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Synapse Hub - Enterprise QA Observability Dashboard (Unified Portal)</title>
    <style>
""", _HUB_CSS, """
        :focus-visible { outline: 2px solid var(--hub-brand); outline-offset: 3px; }
        button, input, select { font-family: inherit; }
        body { font-variant-numeric: tabular-nums; }
        pre, code { font-family: var(--hub-mono); }
        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after { animation: none !important; transition: none !important; scroll-behavior: auto !important; }
        }


        :root {
            --bg-primary: var(--hub-bg);
            --bg-secondary: var(--hub-panel);
            --bg-card: var(--hub-card);
            --bg-card-hover: var(--hub-panel);
            --text-primary: var(--hub-text);
            --text-secondary: var(--hub-muted);
            --text-muted: var(--hub-muted);
            --accent-success: var(--hub-pass);
            --accent-blue: var(--hub-active);
            --accent-cyan: var(--hub-brand);
            --accent-indigo: var(--hub-active);
            --accent-purple: var(--hub-ai);
            --accent-warning: var(--hub-warn);
            --accent-danger: var(--hub-fail);
            --border-color: var(--hub-line);
            --border-highlight: var(--hub-border);
        }
        * { margin: 0; padding: 0; box-sizing: border-box; font-family: var(--hub-sans); }
        body {
            background-color: var(--bg-primary);
            background-image:
                radial-gradient(circle at 12% 10%, rgba(67, 218, 217, 0.13) 0%, transparent 42%),
                radial-gradient(circle at 88% 85%, rgba(93, 158, 255, 0.10) 0%, transparent 44%);
            color: var(--text-primary);
            line-height: 1.5;
            padding: 24px 32px;
            min-height: 100vh;
        }

        .header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border-color); padding-bottom: 20px; margin-bottom: 24px; flex-wrap: wrap; gap: 16px; }
        .title-group { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
        .title-group img { flex-shrink: 0; }
        .title-group h1 { font-size: 22px; font-weight: 700; color: var(--hub-text); display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
        .badge-live { background: rgba(100, 229, 154, 0.16); color: var(--accent-success); border: 1px solid var(--accent-success); padding: 4px 12px; border-radius: 999px; font-size: 13px; font-weight: 600; display: flex; align-items: center; gap: 6px; }
        .badge-warning { background: rgba(255, 209, 107, 0.16); color: var(--accent-warning); border: 1px solid var(--accent-warning); padding: 4px 12px; border-radius: 999px; font-size: 13px; font-weight: 600; display: inline-flex; align-items: center; gap: 6px; }
        .pulse-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--accent-success); box-shadow: 0 0 8px var(--accent-success); animation: pulse 2s infinite; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }
        .meta { color: var(--text-secondary); font-size: 13px; margin-top: 2px; }
        .header-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
        .btn { background: var(--bg-card); color: var(--text-primary); border: 1px solid var(--border-color); padding: 8px 16px; border-radius: var(--hub-control); font-size: 13px; font-weight: 600; cursor: pointer; transition: all 0.2s ease; display: inline-flex; align-items: center; gap: 6px; }
        .btn:hover { background: var(--bg-card-hover); border-color: var(--accent-cyan); transform: translateY(-1px); }
        .btn:disabled { opacity: 0.5; cursor: not-allowed; transform: none; }
        .btn-primary { background: var(--accent-cyan); border-color: var(--accent-cyan); color: var(--hub-on-brand); }
        .btn-primary:hover { background: var(--hub-code); border-color: var(--hub-code); }
        .btn-success { background: rgba(100, 229, 154, 0.16); border-color: var(--accent-success); color: var(--accent-success); }

        .tabs-nav { display: flex; gap: 6px; border-bottom: 1px solid var(--border-color); margin-bottom: 24px; overflow-x: auto; padding-bottom: 4px; }
        .tab-btn { background: transparent; color: var(--text-secondary); border: none; padding: 10px 16px; border-radius: 8px 8px 0 0; font-size: 14px; font-weight: 600; cursor: pointer; border-bottom: 2px solid transparent; transition: all 0.2s; white-space: nowrap; display: flex; align-items: center; gap: 6px; }
        .tab-btn:hover { color: var(--text-primary); background: rgba(145, 178, 218, 0.08); }
        .tab-btn.active { color: var(--accent-cyan); border-bottom-color: var(--accent-cyan); background: rgba(81, 240, 206, 0.10); }
        .tab-content { display: none; }
        .tab-content.active { display: block; animation: fadeIn 0.25s ease-out; }
        @keyframes fadeIn { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }

        .grid-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; margin-bottom: 28px; }
        .stat-card { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: var(--hub-radius); padding: 18px; position: relative; overflow: hidden; }
        .stat-card::before { content: ""; position: absolute; top: 0; left: 0; right: 0; height: 3px; background: var(--accent-blue); }
        .stat-card.success::before { background: var(--accent-success); }
        .stat-card.purple::before { background: var(--accent-purple); }
        .stat-card.cyan::before { background: var(--accent-cyan); }
        .stat-title { font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; color: var(--text-secondary); margin-bottom: 6px; }
        .stat-value { font-size: 30px; font-weight: 700; color: var(--hub-text); }
        .stat-desc { font-size: 13px; color: var(--text-secondary); margin-top: 4px; }

        .section-title { font-size: 18px; font-weight: 600; margin-bottom: 16px; display: flex; align-items: center; justify-content: space-between; }
        .panel { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: var(--hub-radius); padding: 22px; margin-bottom: 24px; }
        .feature-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(230px, 100%), 1fr)); gap: 18px; margin-top: 16px; }
        .feature-card { background: var(--bg-card); border: 1px solid rgba(128, 185, 191, 0.34); border-radius: 10px; padding: 18px; }
        .feature-card button { display:flex; align-items:center; gap:8px; color:inherit; font:inherit; text-align:left; background:none; border:none; cursor:pointer; padding:0; }
        .feature-card button::after { content:"→"; }
        .feature-card button:hover span { text-decoration:underline; text-underline-offset:3px; }
        .feature-card h4 { color: var(--accent-cyan); font-size: 15px; margin-bottom: 8px; display: flex; align-items: center; gap: 8px; }
        .feature-card p { font-size: 13px; color: var(--text-secondary); line-height: 1.6; }

        .gates-container { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(320px, 100%), 1fr)); gap: 14px; margin-bottom: 32px; }
        .gate-card { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 10px; padding: 16px; transition: transform 0.15s ease, border-color 0.15s ease; }
        .gate-card:hover { transform: translateY(-2px); border-color: var(--accent-cyan); }
        .gate-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; gap: 8px; }
        .gate-num { font-size: 12px; font-weight: 700; color: var(--accent-blue); letter-spacing: 0.5px; }
        .gate-status { font-size: 12px; font-weight: 700; padding: 2px 8px; border-radius: 6px; background: rgba(100, 229, 154, 0.16); color: var(--accent-success); border: 1px solid var(--accent-success); }
        .gate-status-unverified { background: rgba(255, 209, 107, 0.16); color: var(--accent-warning); border-color: var(--accent-warning); }
        .gate-name { font-size: 15px; font-weight: 600; color: var(--hub-text); margin-bottom: 6px; }
        .gate-detail { font-size: 13px; color: var(--text-secondary); margin-bottom: 8px; }
        .gate-cmd-box { background: var(--hub-rail); border: 1px solid rgba(145, 178, 218, 0.22); border-radius: 6px; padding: 6px 10px; font-family: monospace; font-size: 12px; color: var(--hub-code); overflow-x: auto; }

        .filter-bar { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
        .search-input { background: var(--bg-secondary); border: 1px solid var(--border-color); color: var(--hub-text); padding: 8px 14px; border-radius: var(--hub-control); font-size: 13px; min-width: 280px; flex: 1; }
        .select-filter { background: var(--bg-secondary); border: 1px solid var(--border-color); color: var(--hub-text); padding: 8px 14px; border-radius: var(--hub-control); font-size: 13px; cursor: pointer; }
        .items-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(340px, 100%), 1fr)); gap: 14px; }
        .item-card { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 10px; padding: 16px; display: flex; flex-direction: column; justify-content: space-between; }
        .item-card:hover { border-color: var(--accent-cyan); }
        .item-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px; gap: 10px; }
        .item-title { font-size: 15px; font-weight: 600; color: var(--hub-text); }
        .item-badge { font-size: 12px; padding: 2px 8px; border-radius: 999px; background: rgba(132, 196, 255, 0.14); color: var(--accent-blue); border: 1px solid rgba(132, 196, 255, 0.55); white-space: nowrap; }
        .item-desc { font-size: 13px; color: var(--text-secondary); margin-bottom: 12px; flex: 1; }
        .item-cmd { background: var(--hub-rail); border: 1px solid rgba(145, 178, 218, 0.22); border-radius: 6px; padding: 6px 10px; font-family: monospace; font-size: 12px; color: var(--hub-code); display: flex; justify-content: space-between; align-items: center; }
        .copy-btn { background: transparent; border: none; color: var(--text-secondary); cursor: pointer; font-size: 12px; }
        .copy-btn:hover { color: var(--hub-text); }

        .console-box { background: var(--hub-rail); border: 1px solid var(--border-color); border-radius: 10px; padding: 16px; font-family: monospace; font-size: 12px; color: var(--hub-pass); min-height: 280px; max-height: 460px; overflow-y: auto; white-space: pre-wrap; }
        .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
        button:focus-visible, input:focus-visible, select:focus-visible, [tabindex]:focus-visible { outline: 2px solid var(--accent-cyan); outline-offset: 2px; }
        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; transition-duration: 0.01ms !important; scroll-behavior: auto !important; }
        }
        footer { margin-top: 40px; text-align: center; color: var(--text-muted); font-size: 13px; border-top: 1px solid var(--border-color); padding-top: 20px; }
        .tab-btn {padding:12px 14px;gap:7px}
        .tab-btn svg,.btn svg {width:16px;height:16px;flex:none}
        .feature-card h4 svg {margin-right:4px}
        .feature-card h4 {font-weight:600}
        .items-grid .item-desc {line-height:1.55}
        .section-title {letter-spacing:-.01em}
        """, view_locale.PAGE_STYLE, """
    </style>
</head>
"""))

_PAGE_SCRIPT = """        const isVi=()=>document.documentElement.lang==='vi';
        const portalState = {
            connection: 'connecting',
            jobState: 'idle',
            activeJobId: null,
            pollTimer: null,
            logOffset: 0,
            pollRetries: 0,
            maxPollRetries: 3
        };

        function syncJobControls() {
            const busy = portalState.jobState === 'starting' || portalState.jobState === 'running' || portalState.jobState === 'reconnecting';
            setActionButtonsDisabled(busy);
            const cancelBtn = document.getElementById('cancel-job-btn');
            if (cancelBtn) {
                cancelBtn.style.display = (portalState.activeJobId && busy) ? 'inline-flex' : 'none';
                cancelBtn.disabled = !portalState.activeJobId;
            }
        }

        function switchTab(tabId, moveFocus) {
            const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
            const panels = Array.from(document.querySelectorAll('[role="tabpanel"]'));
            tabs.forEach(btn => {
                const isTarget = btn.getAttribute('aria-controls') === tabId;
                btn.classList.toggle('active', isTarget);
                btn.setAttribute('aria-selected', isTarget ? 'true' : 'false');
                btn.setAttribute('tabindex', isTarget ? '0' : '-1');
                if (isTarget && moveFocus) {
                    btn.focus();
                }
            });
            panels.forEach(panel => {
                const isTarget = panel.id === tabId;
                panel.classList.toggle('active', isTarget);
                panel.hidden = !isTarget;
            });
            if (tabId === 'tab-terminal') {
                rehydrateLatestJob();
            }
        }

        const tablistEl = document.querySelector('[role="tablist"]');
        if (tablistEl) {
            tablistEl.addEventListener('keydown', event => {
                const tabs = Array.from(tablistEl.querySelectorAll('[role="tab"]'));
                const currentIdx = tabs.indexOf(document.activeElement);
                if (currentIdx === -1) return;
                let nextIdx = null;
                if (event.key === 'ArrowRight') {
                    nextIdx = (currentIdx + 1) % tabs.length;
                } else if (event.key === 'ArrowLeft') {
                    nextIdx = (currentIdx - 1 + tabs.length) % tabs.length;
                } else if (event.key === 'Home') {
                    nextIdx = 0;
                } else if (event.key === 'End') {
                    nextIdx = tabs.length - 1;
                }
                if (nextIdx !== null) {
                    event.preventDefault();
                    const nextControls = tabs[nextIdx].getAttribute('aria-controls');
                    if (nextControls) switchTab(nextControls, true);
                }
            });
        }

        const skillsList = (data.skills_summary && data.skills_summary.list) || [];
        const skillsGrid = document.getElementById('skills-grid');
        const domainSelect = document.getElementById('skills-domain-select');
        const uniqueDomains = new Set();
        skillsList.forEach(s => uniqueDomains.add(s.domain || 'other'));
        uniqueDomains.forEach(d => {
            const opt = document.createElement('option');
            opt.value = d;
            opt.textContent = d;
            domainSelect.appendChild(opt);
        });

        function renderSkills(filtered) {
            skillsGrid.innerHTML = '';
            document.getElementById('skills-filter-count').textContent = isVi()?`${filtered.length} kỹ năng`:`Showing ${filtered.length} skills`;
            filtered.forEach(s => {
                const card = document.createElement('div');
                card.className = 'item-card';
                const title = document.createElement('span');
                title.className = 'item-title';
                title.textContent = s.id || '';
                const badge = document.createElement('span');
                badge.className = 'item-badge';
                badge.textContent = s.domain || 'other';
                const header = document.createElement('div');
                header.className = 'item-header';
                header.appendChild(title);
                header.appendChild(badge);
                const desc = document.createElement('div');
                desc.className = 'item-desc';
                desc.textContent = (isVi() && Object.hasOwn(skillDetails,s.id) && skillDetails[s.id]) || s.summary || (isVi()?'Kỹ năng QA':'Enterprise QA Skill');
                const cmd = document.createElement('div');
                cmd.className = 'item-cmd';
                cmd.textContent = (isVi()?'Kích hoạt: ':'Trigger: ') + (s.stack_triggers ? s.stack_triggers.join(', ') : 'automation');
                card.appendChild(header);
                card.appendChild(desc);
                card.appendChild(cmd);
                skillsGrid.appendChild(card);
            });
            reportPages(skillsGrid);
        }

        function filterSkills() {
            const q = (document.getElementById('skills-search').value || '').toLowerCase();
            const dom = domainSelect.value;
            const res = skillsList.filter(s => {
                const matchDomain = dom === 'ALL' || s.domain === dom;
                const matchQuery = (Object.hasOwn(skillDetails,s.id)?skillDetails[s.id]:'').toLowerCase().includes(q) || (s.id && s.id.toLowerCase().includes(q)) || (s.summary && s.summary.toLowerCase().includes(q));
                return matchDomain && matchQuery;
            });
            renderSkills(res);
        }

        const toolsList = (data.tools_summary && data.tools_summary.list) || [];
        const toolsGrid = document.getElementById('tools-grid');
        const catSelect = document.getElementById('tools-category-select');
        const uniqueCats = new Set();
        toolsList.forEach(t => { if (t.category) uniqueCats.add(t.category); });
        uniqueCats.forEach(c => {
            const opt = document.createElement('option');
            opt.value = c;
            opt.textContent = c;
            catSelect.appendChild(opt);
        });

        function renderTools(filtered) {
            toolsGrid.innerHTML = '';
            document.getElementById('tools-filter-count').textContent = isVi()?`${filtered.length} công cụ`:`Showing ${filtered.length} tools`;
            filtered.forEach(t => {
                const card = document.createElement('div');
                card.className = 'item-card';
                const title = document.createElement('span');
                title.className = 'item-title';
                title.textContent = t.name || 'tool.py';
                const badge = document.createElement('span');
                badge.className = 'item-badge';
                badge.textContent = t.category || 'core';
                const header = document.createElement('div');
                header.className = 'item-header';
                header.appendChild(title);
                header.appendChild(badge);
                const desc = document.createElement('div');
                desc.className = 'item-desc';
                desc.textContent = t.description || 'Deterministic CLI Tool';
                const cmd = document.createElement('div');
                cmd.className = 'item-cmd';
                const code = document.createElement('code');
                code.textContent = t.command || '';
                cmd.appendChild(code);
                card.appendChild(header);
                card.appendChild(desc);
                card.appendChild(cmd);
                toolsGrid.appendChild(card);
            });
            reportPages(toolsGrid);
        }

        function filterTools() {
            const q = (document.getElementById('tools-search').value || '').toLowerCase();
            const cat = catSelect.value;
            const res = toolsList.filter(t => {
                const matchCat = cat === 'ALL' || t.category === cat;
                const matchQuery = (t.name && t.name.toLowerCase().includes(q)) || (t.command && t.command.toLowerCase().includes(q)) || (t.description && t.description.toLowerCase().includes(q));
                return matchCat && matchQuery;
            });
            renderTools(res);
        }

        renderSkills(skillsList);
        renderTools(toolsList);

        function simulateBugFiling() {
            const out = document.getElementById('alm-sim-output');
            out.style.display = 'block';
            out.textContent = JSON.stringify({
                "status": "SIMULATED",
                "ticket_id": "AUTO-SIM-101",
                "note": "Validated in dry-run mode."
            }, null, 2);
        }

        function getApiUrl(endpoint) {
            if (window.location.protocol === 'file:' || !window.location.origin || window.location.origin === 'null') {
                return 'http://127.0.0.1:8088' + endpoint;
            }
            return endpoint;
        }

        function setActionButtonsDisabled(disabled) {
            document.querySelectorAll('.action-btn').forEach(btn => { btn.disabled = disabled; });
        }

        function rehydrateLatestJob() {
            const consoleBox = document.getElementById('console-output');
            if (portalState.activeJobId) return;
            fetch(getApiUrl('/api/jobs/latest'))
                .then(r => r.json())
                .then(res => {
                    if (res && res.id && res.lines && res.lines.length > 0 && consoleBox) {
                        consoleBox.textContent = res.lines.join('');
                        portalState.logOffset = res.next_offset || 0;
                    }
                    if (res && res.id && (res.status === 'RUNNING' || res.status === 'CANCELLING')) {
                        portalState.activeJobId = res.id;
                        portalState.jobState = 'running';
                        syncJobControls();
                        pollJobUpdates(res.id);
                    }
                })
                .catch(() => {});
        }

        function checkServerStatus() {
            const pill = document.getElementById('server-status-pill');
            if (!pill) return;
            fetch(getApiUrl('/api/status'))
                .then(r => r.json())
                .then(() => {
                    portalState.connection = 'online';
                    pill.textContent = isVi()?'Đã kết nối':'Live Server Connected';
                })
                .catch(() => {
                    portalState.connection = 'offline';
                    pill.textContent = isVi()?'Ngoại tuyến':'Standalone Mode (Offline)';
                });
        }

        function cancelActiveJob() {
            if (!portalState.activeJobId) return;
            fetch(getApiUrl(`/api/jobs/${portalState.activeJobId}/cancel`), { method: 'POST' })
                .then(r => r.json())
                .then(res => {
                    if (res.status === 'CANCELLED') {
                        if (portalState.pollTimer) clearTimeout(portalState.pollTimer);
                        portalState.activeJobId = null;
                        portalState.jobState = 'idle';
                        syncJobControls();
                    }
                })
                .catch(() => {});
        }

        function pollJobUpdates(jobId) {
            const consoleBox = document.getElementById('console-output');
            fetch(getApiUrl(`/api/jobs/${jobId}?offset=${portalState.logOffset}`))
                .then(r => r.json())
                .then(res => {
                    portalState.pollRetries = 0;
                    if (res && res.lines && res.lines.length > 0 && consoleBox) {
                        consoleBox.textContent += res.lines.join('');
                        portalState.logOffset = res.next_offset;
                    }
                    if (res.status === 'RUNNING' || res.status === 'CANCELLING') {
                        portalState.pollTimer = setTimeout(() => pollJobUpdates(jobId), 400);
                    } else {
                        portalState.activeJobId = null;
                        portalState.jobState = 'idle';
                        syncJobControls();
                    }
                })
                .catch(() => {
                    portalState.activeJobId = null;
                    portalState.jobState = 'idle';
                    syncJobControls();
                });
        }

        function runServerCommand(cmd) {
            const consoleBox = document.getElementById('console-output');
            if (portalState.activeJobId) return;
            portalState.jobState = 'starting';
            syncJobControls();
            fetch(getApiUrl('/api/run/' + cmd), { method: 'POST', headers: { 'Content-Type': 'application/json' } })
                .then(r => r.json())
                .then(res => {
                    if (res.status === 'STARTED' && res.job_id) {
                        portalState.activeJobId = res.job_id;
                        portalState.jobState = 'running';
                        portalState.logOffset = 0;
                        syncJobControls();
                        pollJobUpdates(res.job_id);
                    } else {
                        if (consoleBox) consoleBox.textContent += (res.output || res.message || '\\n[OK] Done.\\n');
                        portalState.jobState = 'idle';
                        syncJobControls();
                    }
                })
                .catch(err => {
                    portalState.jobState = 'idle';
                    syncJobControls();
                    if (consoleBox) consoleBox.textContent += `\\n[ERROR] ${err.message}\\n`;
                });
        }

        function clearConsole() {
            document.getElementById('console-output').textContent = '$ ready.';
        }

        function sendChatMessage() {
            const input = document.getElementById('chat-input');
            const box = document.getElementById('chat-messages');
            const text = (input.value || '').trim();
            if (!text) return;
            const userMsg = document.createElement('div');
            userMsg.textContent = `[User] ${text}`;
            box.appendChild(userMsg);
            input.value = '';
            const botMsg = document.createElement('div');
            botMsg.textContent = '[Synapse-QA] Routing request...';
            box.appendChild(botMsg);
            fetch(getApiUrl('/api/chat'), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ message: text })
            })
                .then(r => r.json())
                .then(res => {
                    botMsg.textContent = res.reply || '[Synapse-QA] Request accepted.';
                    if (res.job && res.job.job_id && res.job.job_status === 'STARTED') {
                        portalState.activeJobId = res.job.job_id;
                        portalState.jobState = 'running';
                        portalState.logOffset = 0;
                        syncJobControls();
                        pollJobUpdates(res.job.job_id);
                    }
                })
                .catch(err => {
                    botMsg.textContent = `[Error] ${err.message}`;
                });
        }

        function exportStaticReport() { window.print(); }
        document.addEventListener('hub-language',()=>{
            filterSkills();
            filterTools();
            const pill=document.getElementById('server-status-pill');
            if(portalState.connection==='online')pill.textContent=isVi()?'Đã kết nối':'Live Server Connected';
            if(portalState.connection==='offline')pill.textContent=isVi()?'Ngoại tuyến':'Standalone Mode (Offline)';
        });
        """ + view_locale.SCRIPT + """
        setTimeout(() => { checkServerStatus(); rehydrateLatestJob(); }, 300);
    </script>
</body>
</html>"""


def _dashboard_data(source: Dict[str, Any]) -> Dict[str, Any]:
    """Keep invalid gate entries visible and prevent malformed containers from implying success."""
    data = dict(source)
    for key in ("telemetry_provenance", "skills_summary", "tools_summary", "test_suite_summary", "token_taxonomy"):
        if key in data and not isinstance(data[key], dict):
            data[key] = {}
    if "quality_gates" in data:
        raw = data["quality_gates"]
        data["quality_gates"] = [
            g if isinstance(g, dict) else {} for g in raw
        ] if isinstance(raw, list) else []
    taxonomy = data.get("token_taxonomy", {})
    if "buckets" in taxonomy and not isinstance(taxonomy["buckets"], dict):
        data["token_taxonomy"] = {**taxonomy, "buckets": {}}
    for key in ("skills_summary", "tools_summary"):
        if key not in data:
            continue
        summary = dict(data[key])
        if "list" in summary:
            entries = summary["list"]
            summary["list"] = [entry for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else []
        if "domains" in summary and not isinstance(summary["domains"], (dict, list)):
            summary["domains"] = {}
        data[key] = summary
    return data


def _number(value: Any) -> float:
    """Treat absent or invalid counters as unavailable in the dashboard."""
    import math

    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return parsed if math.isfinite(parsed) else 0.0


class _DashboardPage:
    """Render all sections from a single telemetry snapshot."""

    def __init__(self, telemetry: Dict[str, Any]) -> None:
        from tools.contrib.dashboard_html_renderer import SKILL_DESCRIPTIONS_VI
        visible = {row.get("id") for row in telemetry.get("skills_summary", {}).get("list", [])
                   if isinstance(row.get("id"), str)}
        labels = {key: text for key, text in SKILL_DESCRIPTIONS_VI.items() if key in visible}
        self.skill_details = json.dumps(labels).replace("<", r"\u003c")
        self.telemetry_json = json.dumps(telemetry, ensure_ascii=False).replace("<", r"\u003c")
        self.version = html_lib.escape(str(telemetry.get("version", "unknown")))
        gates = telemetry.get("quality_gates", [])
        self.gates_total = len(gates)
        self.gates_passed = sum(1 for g in gates if g.get("status") == "PASS")
        self.provenance_mode = str((telemetry.get("telemetry_provenance") or {}).get("mode", "UNVERIFIED"))

        self.skills_total = int(_number((telemetry.get("skills_summary") or {}).get("total", 0)))
        self.domains_total = len((telemetry.get("skills_summary") or {}).get("domains", {}))
        self.tools_total = int(_number((telemetry.get("tools_summary") or {}).get("total", 0)))

        suite = telemetry.get("test_suite_summary") or {}
        passed_val = suite.get("total_passed")
        skipped_val = suite.get("total_skipped")
        failed_val = suite.get("total_failed")
        self.passed_display = f"{passed_val:,}" if isinstance(passed_val, int) else "UNVERIFIED"
        self.suite_vi = (f"{failed_val or 0} lỗi · {skipped_val or 0} bỏ qua" if isinstance(passed_val,int)
                         else "Chưa có kết quả pytest mới (UNVERIFIED)")
        self.suite_desc = (
            f"{failed_val or 0} Failures ({skipped_val or 0} Skipped)"
            if isinstance(passed_val, int)
            else "No fresh pytest artifact found (UNVERIFIED)"
        )

        mutation_val = telemetry.get("mutation_score")
        self.mutation_display = f"{mutation_val:.2f}%" if isinstance(mutation_val, (int, float)) else "UNVERIFIED"
        self.mutation_vi = ("Tỷ lệ phát hiện thay đổi (ngưỡng 80%)" if isinstance(mutation_val, (int, float))
                            else "Chạy micro_mutator.py để lấy số liệu")
        self.mutation_desc = (
            "Measured Kill Rate (DoD threshold >= 80%)"
            if isinstance(mutation_val, (int, float))
            else "Run micro_mutator.py to generate live baseline"
        )

        tok_tax = telemetry.get("token_taxonomy") or {}
        tok_buckets = tok_tax.get("buckets") or {}
        self.tok_status = html_lib.escape(str(tok_tax.get("status", "UNVERIFIED")))
        self.tok_paired_runs = int(_number(tok_tax.get("paired_runs_count", 0)))
        self.tok_obs_runs = int(_number(tok_tax.get("provider_observed_runs", 0)))
        self.tok_in_avoided = int(_number(tok_buckets.get("input_tokens_avoided", 0)))
        self.tok_cached = int(_number(tok_buckets.get("provider_cached_tokens", 0)))
        self.tok_cache_hit = _number(tok_buckets.get("cache_hit_ratio_p50_pct", 0.0))
        self.tok_out_avoided = int(_number(tok_buckets.get("output_tokens_avoided", 0)))
        self.tok_disk_bytes = int(_number(tok_buckets.get("avoided_disk_io_bytes", 0)))
        self.tok_offline_est = int(_number(tok_buckets.get("offline_estimated_tokens_saved", 0)))
        self.tok_q_pass = round(_number(tok_tax.get("quality_parity_pass_rate", 0.0)) * 100.0, 1)

        if self.gates_passed == self.gates_total and self.gates_total > 0:
            self.header_badge_cls = "badge-live"
            self.header_badge_text = f'<span class="pulse-dot"></span> {self.gates_passed}/{self.gates_total} PASS'
            self.gates_stat_value = f"{self.gates_passed} / {self.gates_total}"
            self.gates_vi = "Đã xác minh từ kết quả chạy"
            self.gates_stat_desc = "Verified from live artifact"
        else:
            self.header_badge_cls = "badge-warning"
            self.header_badge_text = f"UNVERIFIED ({self.gates_passed}/{self.gates_total} PASS)"
            self.gates_stat_value = f"{self.gates_passed} / {self.gates_total}"
            self.gates_vi = f"Nguồn dữ liệu: {self.provenance_mode}"
            self.gates_stat_desc = f"Telemetry mode: {html_lib.escape(self.provenance_mode)}"

        gates_html_list: List[str] = []
        for g in gates:
            g_status = html_lib.escape(str(g.get("status", "UNVERIFIED")))
            g_tier = html_lib.escape(str(g.get("assurance_tier", "DETERMINISTIC")))
            g_prov = (g["provenance"] if isinstance(g.get("provenance"), dict) else {}).get("mode", "UNVERIFIED")
            status_cls = "gate-status" if g_status == "PASS" else "gate-status gate-status-unverified"
            gates_html_list.append(f"""
            <div class="gate-card">
                <div class="gate-header">
                    <span class="gate-num">GATE {html_lib.escape(str(g.get('gate', '')))} · {g_tier}</span>
                    <span class="{status_cls}">{g_status}</span>
                </div>
                <div class="gate-name">{html_lib.escape(str(g.get('name', '')))}</div>
                <div class="gate-detail">{html_lib.escape(str(g.get('detail', '')))}</div>
                <div class="gate-detail" style="font-size: 12px;">Provenance: <strong>{html_lib.escape(str(g_prov))}</strong></div>
                <div class="gate-cmd-box">
                    <code>{html_lib.escape(str(g.get('cmd', '')))}</code>
                </div>
            </div>""")
        self.static_gates_html = "\n".join(gates_html_list)

    def overview(self) -> str:
        return f"""<body>
    <header class="header">
        <div class="title-group">
            <!-- hub:logo --><img width="34" height="34" alt="" src="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA3NiA3NiIgd2lkdGg9Ijc2IiBoZWlnaHQ9Ijc2IiByb2xlPSJpbWciIGFyaWEtbGFiZWw9IlN5bmFwc2UgSHViIExvZ28iPgogIDxkZWZzPgogICAgPGxpbmVhckdyYWRpZW50IGlkPSJzeW5hcHNlR3JhZCIgeDE9IjAlIiB5MT0iMCUiIHgyPSIxMDAlIiB5Mj0iMTAwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiM1MUYwQ0UiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSI1MiUiIHN0b3AtY29sb3I9IiM1RDlFRkYiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjQTg4QkZGIi8+CiAgICA8L2xpbmVhckdyYWRpZW50PgogICAgPHJhZGlhbEdyYWRpZW50IGlkPSJjb3JlU3BhcmsiIGN4PSI1MCUiIGN5PSI1MCUiIHI9IjUwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiNGRkZGRkYiIHN0b3Atb3BhY2l0eT0iMSIvPgogICAgICA8c3RvcCBvZmZzZXQ9IjQ1JSIgc3RvcC1jb2xvcj0iIzUxRjBDRSIgc3RvcC1vcGFjaXR5PSIwLjkiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjNUQ5RUZGIiBzdG9wLW9wYWNpdHk9IjAiLz4KICAgIDwvcmFkaWFsR3JhZGllbnQ+CiAgPC9kZWZzPgogIDxyZWN0IHg9IjEiIHk9IjEiIHdpZHRoPSI3NCIgaGVpZ2h0PSI3NCIgcng9IjE4IiBmaWxsPSIjMDgwRDE3IiBzdHJva2U9InVybCgjc3luYXBzZUdyYWQpIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIzOCIgY3k9IjM4IiByPSIyNiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSIjMjQzNDU0IiBzdHJva2Utd2lkdGg9IjEuMiIgc3Ryb2tlLWRhc2hhcnJheT0iMyA0Ii8+CiAgPHBhdGggZD0iTSAyMCAyMyBDIDI5IDE3LCA0NSAxOCwgNTUgMjQiIGZpbGw9Im5vbmUiIHN0cm9rZT0iIzUxRjBDRSIgc3Ryb2tlLXdpZHRoPSIyLjIiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44NSIvPgogIDxwYXRoIGQ9Ik0gMjEgNTIgQyAzMSA1OCwgNDcgNTksIDU2IDUzIiBmaWxsPSJub25lIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuODUiLz4KICA8cGF0aCBkPSJNIDIwIDIzIEMgMjIgMzYsIDMxIDM3LCAzOCAzOCBDIDQ1IDM5LCA1NCA0MCwgNTYgNTMiIGZpbGw9Im5vbmUiIHN0cm9rZT0idXJsKCNzeW5hcHNlR3JhZCkiIHN0cm9rZS13aWR0aD0iMi44IiBzdHJva2UtbGluZWNhcD0icm91bmQiLz4KICA8bGluZSB4MT0iNTUiIHkxPSIyNCIgeDI9IjQzIiB5Mj0iMzMiIHN0cm9rZT0iIzVEOUVGRiIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44Ii8+CiAgPGxpbmUgeDE9IjIxIiB5MT0iNTIiIHgyPSIzMyIgeTI9IjQzIiBzdHJva2U9IiM2MkVBRkYiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuOCIvPgogIDxjaXJjbGUgY3g9IjIwIiBjeT0iMjMiIHI9IjQuOCIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjIuMiIvPgogIDxjaXJjbGUgY3g9IjU1IiBjeT0iMjQiIHI9IjQuMiIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjODRDNEZGIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIyMSIgY3k9IjUyIiByPSI0LjIiIGZpbGw9IiMwRjE3MkUiIHN0cm9rZT0iIzYyRUFGRiIgc3Ryb2tlLXdpZHRoPSIyIi8+CiAgPGNpcmNsZSBjeD0iNTYiIGN5PSI1MyIgcj0iNC44IiBmaWxsPSIjMEYxNzJFIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIi8+CiAgPGNpcmNsZSBjeD0iMzgiIGN5PSIzOCIgcj0iMTEiIGZpbGw9InVybCgjY29yZVNwYXJrKSIvPgogIDxjaXJjbGUgY3g9IjM4IiBjeT0iMzgiIHI9IjQuOCIgZmlsbD0iI0VERjVGRiIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjEuOCIvPgo8L3N2Zz4K"><!-- /hub:logo -->
            <div>
                <h1><span data-vi="Giám sát Synapse Hub">Synapse Hub Observability</span> <span class="{self.header_badge_cls}">{self.header_badge_text}</span></h1>
                <div class="meta"><span data-vi="Phiên bản:">Version:</span> <strong>v{self.version}</strong> | <span data-vi="Nguồn dữ liệu:">Telemetry Mode:</span> <strong>{html_lib.escape(self.provenance_mode)}</strong> | <span data-vi="Tác giả:">Author:</span> <strong>Thế Vị (@TeeVee98)</strong> | MIT License</div>
            </div>
        </div>
        <div class="header-actions">
            <button type="button" class="btn btn-primary" onclick="switchTab('tab-terminal')"><svg data-hub-icon="bolt" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 2 4 14h7l-1 8 10-13h-7z"/></svg> <span data-vi="Điều hành kiểm thử">Mission Control</span></button>
            <button type="button" class="btn btn-success" onclick="exportStaticReport()"><svg data-hub-icon="download" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/></svg> <span data-vi="Xuất HTML">Export HTML</span></button>
            <button type="button" class="btn" id="lang-btn">VI / EN</button>
        </div>
    </header>

    <nav class="tabs-nav" role="tablist" aria-label="Synapse Hub sections" data-vi-label="Điều hướng Synapse Hub">
        <button type="button" id="tab-btn-welcome" class="tab-btn active" role="tab" aria-selected="true" aria-controls="tab-welcome" tabindex="0" onclick="switchTab('tab-welcome')"><svg data-hub-icon="home" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 11l9-8 9 8M5 10v11h5v-7h4v7h5V10"/></svg> <span data-vi="Tổng quan">Overview</span></button>
        <button type="button" id="tab-btn-kpi" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-kpi" tabindex="-1" onclick="switchTab('tab-kpi')"><svg data-hub-icon="reports" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 3v18h18M8 16v-5M13 16V6M18 16v-3"/></svg> KPI</button>
        <button type="button" id="tab-btn-gates" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-gates" tabindex="-1" onclick="switchTab('tab-gates')"><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg> {self.gates_total} <span data-vi="cổng kiểm tra">DoD Gates</span></button>
        <button type="button" id="tab-btn-skills" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-skills" tabindex="-1" onclick="switchTab('tab-skills')"><svg data-hub-icon="skills" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z M19 2v6m-3-3h6"/></svg> {self.skills_total} <span data-vi="kỹ năng">Skills</span></button>
        <button type="button" id="tab-btn-tools" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-tools" tabindex="-1" onclick="switchTab('tab-tools')"><svg data-hub-icon="settings" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 6h5m4 0h9M3 12h11m4 0h3M3 18h3m4 0h11M8 4v4h4V4zM14 10v4h4v-4zM6 16v4h4v-4z"/></svg> {self.tools_total} <span data-vi="công cụ">Tools</span></button>
        <button type="button" id="tab-btn-alm" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-alm" tabindex="-1" onclick="switchTab('tab-alm')"><svg data-hub-icon="globe" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M3 12h18M12 3c-5 5-5 13 0 18 5-5 5-13 0-18"/></svg> ALM</button>
        <button type="button" id="tab-btn-terminal" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-terminal" tabindex="-1" onclick="switchTab('tab-terminal')"><svg data-hub-icon="bolt" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 2 4 14h7l-1 8 10-13h-7z"/></svg> <span data-vi="Điều hành kiểm thử">Mission Control</span></button>
        <button type="button" id="tab-btn-chat" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-chat" tabindex="-1" onclick="switchTab('tab-chat')"><svg data-hub-icon="chat" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5q0-2 2-2h14q2 0 2 2v11q0 2-2 2H9l-6 4z M8 9h8M8 13h5"/></svg> <span data-vi="Trò chuyện QA">QA Chat</span></button>
    </nav>

    <main>
        <section id="tab-welcome" class="tab-content active" role="tabpanel" aria-labelledby="tab-btn-welcome" tabindex="0">
            <div class="panel">
                <h2 style="font-size: 20px; color: #fff; margin-bottom: 8px;"><span data-vi="Nền tảng kiểm thử Synapse Hub">Synapse Hub Enterprise QA Platform</span> (v{self.version})</h2>
                <p style="color: var(--text-secondary); font-size: 14px; max-width: 900px; line-height: 1.6;">
                    <span data-vi="Mở cổng chất lượng để xem kết quả, hoặc tìm quy trình trong mục kỹ năng.">Open quality gates to review results, or find a workflow in Skills.</span>
                </p>
                <div class="feature-grid">
                    <div class="feature-card">
                        <h4><svg data-hub-icon="network" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4m-6 4v-4h12v4"/></svg> <span data-vi="Tổ chức mã theo POM">Clean POM Flat Architecture</span></h4>
                        <p><span data-vi="Quản lý bộ định vị và điều kiện chờ theo từng trang.">Keep locators and waits in page objects.</span></p>
                    </div>
                    <div class="feature-card">
                        <h4><button type="button" onclick="switchTab('tab-gates', true)" class="open-view"><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg> {self.gates_total} <span data-vi="cổng kiểm tra chất lượng">DoD Quality Gates</span></button></h4>
                        <p><span data-vi="Phân biệt kết quả đã xác minh và chưa xác minh.">See verified results and unverified checks.</span></p>
                    </div>
                    <div class="feature-card">
                        <h4><button type="button" onclick="switchTab('tab-skills', true)" class="open-view"><svg data-hub-icon="skills" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z M19 2v6m-3-3h6"/></svg> {self.skills_total} <span data-vi="kỹ năng QA">Modular Skills</span></button></h4>
                        <p><span data-vi="Tra cứu quy trình trong danh mục trên máy.">Find workflows in the local catalog.</span></p>
                    </div>
                    <div class="feature-card">
                        <h4><button type="button" onclick="switchTab('tab-tools', true)" class="open-view"><svg data-hub-icon="bolt" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 2 4 14h7l-1 8 10-13h-7z"/></svg> {self.tools_total} <span data-vi="công cụ CLI">CLI Tools</span></button></h4>
                        <p><span data-vi="Phân tích nhật ký và mã kiểm thử trên máy.">Analyze logs and test code locally.</span></p>
                    </div>
                </div>
            </div>
        </section>

"""

    def metrics(self) -> str:
        return f"""        <section id="tab-kpi" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-kpi" tabindex="0" hidden>
            <div class="grid-stats">
                <div class="stat-card success">
                    <div class="stat-title">{self.gates_total} <span data-vi="cổng kiểm tra chất lượng">DoD Quality Gates</span></div>
                    <div class="stat-value" id="gates-stat">{self.gates_stat_value}</div>
                    <div class="stat-desc" data-vi="{html_lib.escape(self.gates_vi)}">{self.gates_stat_desc}</div>
                </div>
                <div class="stat-card">
                    <div class="stat-title"><span data-vi="Ca hồi quy đạt">Regression Tests Passed</span></div>
                    <div class="stat-value" id="tests-passed">{html_lib.escape(self.passed_display)}</div>
                    <div class="stat-desc" data-vi="{html_lib.escape(self.suite_vi)}">{html_lib.escape(self.suite_desc)}</div>
                </div>
                <div class="stat-card purple">
                    <div class="stat-title"><span data-vi="Độ nhạy kiểm thử đột biến">Mutation Sensitivity</span></div>
                    <div class="stat-value" id="mutation-score" style="color: var(--accent-purple);">{html_lib.escape(self.mutation_display)}</div>
                    <div class="stat-desc" data-vi="{html_lib.escape(self.mutation_vi)}">{html_lib.escape(self.mutation_desc)}</div>
                </div>
                <div class="stat-card cyan">
                    <div class="stat-title"><span data-vi="Công cụ và kỹ năng">Indexed Tools &amp; Skills</span></div>
                    <div class="stat-value" id="scale-stat">{self.tools_total} / {self.skills_total}</div>
                    <div class="stat-desc"><span data-vi="{self.tools_total} công cụ CLI · {self.skills_total} kỹ năng ({self.domains_total} lĩnh vực)">{self.tools_total} CLI Tools | {self.skills_total} Skills ({self.domains_total} Domains)</span></div>
                </div>
            </div>

            <div class="panel">
                <h3 style="font-size: 16px; color: #fff; margin-bottom: 12px;"><span data-vi="Nguồn dữ liệu">Telemetry Provenance</span> (v{self.version})</h3>
                <div style="font-size: 13px; color: var(--text-secondary); line-height: 1.8;">
                    <p><strong><span data-vi="Chế độ:">Mode:</span></strong> {html_lib.escape(self.provenance_mode)}</p>
                    <p><strong><span data-vi="Cổng đã xác minh:">Quality Gates Verified:</span></strong> {self.gates_passed} / {self.gates_total}</p>
                </div>
            </div>

            <div class="panel" id="token-taxonomy-panel" aria-label="5-Bucket Token Efficiency Taxonomy">
                <h3 style="font-size: 16px; color: #fff; margin-bottom: 8px;"><span data-vi="Năm nhóm chỉ số sử dụng token (không cộng gộp)">5-Bucket Token Efficiency Taxonomy (Non-Summable)</span></h3>
                <p style="font-size: 12px; color: var(--text-secondary); margin-bottom: 12px;">
                    <strong><span data-vi="Trạng thái:">Status:</span></strong> <code>{self.tok_status}</code> |
                    <strong><span data-vi="Lượt chạy đối chiếu:">Paired Runs:</span></strong> {self.tok_paired_runs} (<span data-vi="Nhà cung cấp ghi nhận:">Provider-Observed:</span> {self.tok_obs_runs}) |
                    <strong><span data-vi="Tỷ lệ đạt chất lượng tương đương:">Quality Parity Pass Rate:</span></strong> {self.tok_q_pass}%
                </p>
                <details class="report-extra">
                <summary data-vi="Chi tiết sử dụng token">Token breakdown</summary>
                <div class="grid-stats">
                    <div class="stat-card">
                        <div class="stat-title"><span data-vi="1. Token đầu vào đã giảm">1. Input Tokens Avoided</span></div>
                        <div class="stat-value" id="tok-input-avoided">{self.tok_in_avoided:,}</div>
                        <div class="stat-desc"><span data-vi="Lượng đầu vào không gửi đi">Live provider input delta (not sent)</span></div>
                    </div>
                    <div class="stat-card cyan">
                        <div class="stat-title"><span data-vi="2. Bộ nhớ đệm của nhà cung cấp">2. Provider Cache Economics</span></div>
                        <div class="stat-value" id="tok-cache-read">{self.tok_cached:,}</div>
                        <div class="stat-desc">Cached read tokens (P50 Hit: {self.tok_cache_hit:.1f}% — never summed with input reduction)</div>
                    </div>
                    <div class="stat-card purple">
                        <div class="stat-title"><span data-vi="3. Token đầu ra và suy luận đã giảm">3. Output / Thinking Avoided</span></div>
                        <div class="stat-value" id="tok-output-avoided">{self.tok_out_avoided:,}</div>
                        <div class="stat-desc"><span data-vi="Số token tiết kiệm thực tế">Live output/thinking tokens saved</span></div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-title"><span data-vi="4. Giảm đọc ghi đĩa và 5. Ước tính ngoại tuyến">4. Avoided Disk I/O &amp; 5. Offline Est.</span></div>
                        <div class="stat-value" id="tok-disk-offline">{self.tok_disk_bytes:,} B</div>
                        <div class="stat-desc"><span data-vi="Số token ước tính ngoại tuyến:">Offline estimated tokens:</span> {self.tok_offline_est:,} (provider_observed=false)</div>
                    </div>
                </div>
                </details>
            </div>
        </section>

"""

    def catalog(self) -> str:
        return f"""        <section id="tab-gates" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-gates" tabindex="0" hidden>
            <div class="section-title">
                <span><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg> {self.gates_total} <span data-vi="cổng kiểm tra chất lượng">DoD Quality Gates</span></span>
            </div>
            <div class="gates-container">
{self.static_gates_html}
            </div>
        </section>

        <section id="tab-skills" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-skills" tabindex="0" hidden>
            <div class="section-title">
                <span><svg data-hub-icon="skills" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z M19 2v6m-3-3h6"/></svg> {self.skills_total} <span data-vi="kỹ năng QA">Standardized Modular QA Skills</span></span>
                <span class="meta" id="skills-filter-count" role="status" aria-live="polite">Showing {self.skills_total} skills</span>
            </div>
            <div class="filter-bar">
                <label class="sr-only" for="skills-search"><span data-vi="Tìm kỹ năng">Search skills</span></label>
                <input type="text" class="search-input" id="skills-search" aria-label="Search skills" data-vi-label="Tìm kỹ năng" placeholder="Search skills by name, domain, trigger..." oninput="filterSkills()">
                <label class="sr-only" for="skills-domain-select"><span data-vi="Lọc theo lĩnh vực">Filter skills by domain</span></label>
                <select class="select-filter" id="skills-domain-select" aria-label="Filter skills by domain" data-vi-label="Lọc theo lĩnh vực" onchange="filterSkills()">
                    <option value="ALL" data-vi="Tất cả lĩnh vực">All {self.domains_total} Domains</option>
                </select>
            </div>
            <div class="items-grid" id="skills-grid"></div>
        </section>

        <section id="tab-tools" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-tools" tabindex="0" hidden>
            <div class="section-title">
                <span><svg data-hub-icon="settings" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 6h5m4 0h9M3 12h11m4 0h3M3 18h3m4 0h11M8 4v4h4V4zM14 10v4h4v-4zM6 16v4h4v-4z"/></svg> {self.tools_total} <span data-vi="công cụ dòng lệnh">Zero-Token Deterministic CLI Tools</span></span>
                <span class="meta" id="tools-filter-count" role="status" aria-live="polite">Showing {self.tools_total} tools</span>
            </div>
            <div class="filter-bar">
                <label class="sr-only" for="tools-search"><span data-vi="Tìm công cụ">Search tools</span></label>
                <input type="text" class="search-input" id="tools-search" aria-label="Search tools" data-vi-label="Tìm công cụ" placeholder="Search tools by command, category, role..." oninput="filterTools()">
                <label class="sr-only" for="tools-category-select"><span data-vi="Lọc theo nhóm">Filter tools by category</span></label>
                <select class="select-filter" id="tools-category-select" aria-label="Filter tools by category" data-vi-label="Lọc theo nhóm" onchange="filterTools()">
                    <option value="ALL" data-vi="Tất cả nhóm">All Categories</option>
                </select>
            </div>
            <div class="items-grid" id="tools-grid"></div>
        </section>

"""

    def operations(self) -> str:
        return f"""        <section id="tab-alm" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-alm" tabindex="0" hidden>
            <div class="section-title">
                <span><svg data-hub-icon="globe" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M3 12h18M12 3c-5 5-5 13 0 18 5-5 5-13 0-18"/></svg> Enterprise ALM &amp; TMS Synchronization (Jira / Xray / TestRail)</span>
            </div>
            <div class="grid-stats">
                <div class="stat-card cyan">
                    <div class="stat-title">Atlassian Jira / Xray</div>
                    <div class="stat-value" style="font-size: 20px;"><span data-vi="Sẵn sàng mô phỏng">Ready (Dry-Run)</span></div>
                    <div class="stat-desc">Project: AUTO | REST API v3 &amp; ADF Format</div>
                </div>
                <div class="stat-card purple">
                    <div class="stat-title">TestRail v2 Bridge</div>
                    <div class="stat-value" style="font-size: 20px;"><span data-vi="Sẵn sàng mô phỏng">Ready (Dry-Run)</span></div>
                    <div class="stat-desc">API v2 Run Mapping &amp; Execution Sync</div>
                </div>
            </div>
            <div class="panel">
                <h3 style="font-size: 16px; margin-bottom: 12px; color: #fff;"><span data-vi="Mô phỏng tạo phiếu lỗi">Simulate Autonomous Bug Filing (Dry-Run)</span></h3>
                <p style="font-size: 13px; color: var(--text-secondary); margin-bottom: 14px;"><span data-vi="Thử tạo phiếu lỗi Jira/Xray mà không ghi dữ liệu thật.">Test filing a defect report into Jira/Xray without affecting live instances.</span></p>
                <button type="button" class="btn btn-primary" onclick="simulateBugFiling()"><svg data-hub-icon="bolt" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 2 4 14h7l-1 8 10-13h-7z"/></svg> <span data-vi="Mô phỏng tạo phiếu">Run Simulated Bug Filing</span></button>
                <div id="alm-sim-output" role="status" aria-live="polite" style="margin-top: 14px; font-family: monospace; font-size: 12px; background: rgba(0,0,0,0.5); padding: 12px; border-radius: 6px; display: none;"></div>
            </div>
        </section>

        <section id="tab-terminal" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-terminal" tabindex="0" hidden>
            <div class="section-title">
                <span><svg data-hub-icon="bolt" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 2 4 14h7l-1 8 10-13h-7z"/></svg> <span data-vi="Điều hành kiểm thử">Interactive QA Mission Control</span></span>
                <span id="server-status-pill" role="status" aria-live="polite" class="badge-live" style="font-size: 12px; padding: 4px 10px;">Checking server...</span>
            </div>
            <div style="background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 10px; padding: 18px; margin-bottom: 20px;">
                <h4 style="font-size: 14px; color: var(--accent-blue); text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 12px;"><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg> <span data-vi="Kiểm tra chất lượng">Quality Gates &amp; Linters</span></h4>
                <div style="display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 18px;">
                    <button type="button" class="btn btn-primary action-btn" onclick="runServerCommand('verify')"><span data-vi="Chạy {self.gates_total} cổng kiểm tra">Run {self.gates_total} Quality Gates</span></button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('lint')"><svg data-hub-icon="search" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M17 10a7 7 0 1 0-14 0 7 7 0 0 0 14 0M15 15l6 6"/></svg> <span data-vi="Rà soát mã kiểm thử">Run Infer Linter</span></button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('mutate')"><svg data-hub-icon="flask" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M8 3h8M10 3v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3M8 14h8"/></svg> <span data-vi="Kiểm thử đột biến">Run Mutation Sentinel</span></button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('clean-pom')"><svg data-hub-icon="automation" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M7 7l-5 5 5 5M17 7l5 5-5 5M14 4 10 20"/></svg> <span data-vi="Kiểm tra POM">Check Clean POM</span></button>
                </div>
                <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                    <button type="button" class="btn action-btn" onclick="runServerCommand('doctor')"><svg data-hub-icon="environment" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 3h18v13H3z M8 21h8M12 16v5M6 10h3l2-4 3 7 2-3h2"/></svg> <span data-vi="Kiểm tra môi trường">Run Environment Doctor</span></button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('analyze')"><svg data-hub-icon="reports" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 3v18h18M8 16v-5M13 16V6M18 16v-3"/></svg> <span data-vi="Đánh giá kho mã">Full Health &amp; AST Audit</span></button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('security')"><svg data-hub-icon="lock" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3"/></svg> <span data-vi="Kiểm tra bảo mật">Run Security Scanner</span></button>
                    <button type="button" id="cancel-job-btn" class="btn" style="display: none; border-color: #ef4444; color: #fca5a5;" onclick="cancelActiveJob()"><span data-vi="Hủy tác vụ">Cancel Active Job</span></button>
                    <button type="button" class="btn" onclick="clearConsole()"><svg data-hub-icon="clear" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 6h18M6 6l1 15h10l1-15M10 3h4M10 10v7m4-7v7"/></svg> <span data-vi="Xóa nhật ký">Clear Console</span></button>
                </div>
            </div>
            <div class="console-box" id="console-output" role="log" aria-live="polite" aria-atomic="false" aria-label="Mission Control output">// Synapse Hub Interactive <span data-vi="Điều hành kiểm thử">Mission Control</span> Console
$ ready.</div>
        </section>

        <section id="tab-chat" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-chat" tabindex="0" hidden>
            <div class="panel">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px;">
                    <div>
                        <h2 style="font-size: 18px; color: #fff;"><svg data-hub-icon="chat" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5q0-2 2-2h14q2 0 2 2v11q0 2-2 2H9l-6 4z M8 9h8M8 13h5"/></svg> <span data-vi="Trò chuyện QA">QA Chat</span></h2>
                        <p style="color: var(--text-secondary); font-size: 13px;"><span data-vi="Chọn tác vụ kiểm thử bằng lệnh trò chuyện.">Interactive QA command router for Mission Control tasks.</span></p>
                    </div>
                    <span class="badge-live" role="status"><span class="pulse-dot"></span> <span data-vi="Trợ lý QA">Agent Online</span></span>
                </div>
                <div id="chat-messages" role="log" aria-live="polite" aria-atomic="false" aria-label="QA Agent chat transcript" data-vi-label="Lịch sử trò chuyện QA" style="height: 360px; overflow-y: auto; background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: var(--hub-control); padding: 16px; margin-bottom: 14px; font-family: monospace; font-size: 13px;">
                    <div style="color: var(--accent-cyan); margin-bottom: 8px;"><span data-vi="[Synapse-QA] Hãy yêu cầu kiểm tra nhanh, rà soát POM hoặc kiểm tra môi trường.">[Synapse-QA] Ready. Ask me to run fast gates, check Clean POM, or run doctor diagnostics.</span></div>
                </div>
                <div style="display: flex; gap: 10px;">
                    <label class="sr-only" for="chat-input"><span data-vi="Nhập yêu cầu kiểm thử">QA agent chat request</span></label>
                    <input id="chat-input" type="text" aria-label="QA agent chat request" data-vi-label="Nhập yêu cầu kiểm thử" placeholder="Enter QA request (e.g., Run fast gates, check Clean POM)..." style="flex: 1; background: var(--bg-card); border: 1px solid var(--border-color); color: #fff; padding: 10px 14px; border-radius: var(--hub-control); font-size: 13px;" onkeydown="if(event.key==='Enter') sendChatMessage()">
                    <button type="button" class="btn btn-primary" onclick="sendChatMessage()"><svg data-hub-icon="send" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 20V4M5 11l7-7 7 7"/></svg> <span data-vi="Gửi">Send</span></button>
                </div>
            </div>
        </section>
    </main>

    <footer>
        <p>Synapse Hub v{self.version} <span data-vi="là phần mềm mã nguồn mở của">is open-source software created by</span> <strong>Thế Vị (@TeeVee98)</strong> <span data-vi="theo giấy phép MIT.">under the MIT License.</span></p>
    </footer>

    <script>
        const data = {self.telemetry_json};
        const skillDetails = {self.skill_details};
"""


def generate_dashboard_html(telemetry: Dict[str, Any]) -> str:
    """Generate the standalone portal without requiring an asset server."""
    page = _DashboardPage(_dashboard_data(telemetry))
    return "".join((
        _PAGE_HEAD, page.overview(), page.metrics(), page.catalog(), page.operations(), _PAGE_SCRIPT,
    ))


@dataclass(frozen=True)
class DashboardResult:
    """Read-only Quality Command Center rendering or query receipt."""

    watermark: str
    authorized: bool
    case_count: int
    project: str = ""
    stale: bool = False
    incomplete: int = 0
    mode: str = "local"
    html_path: str = ""
    url: str = ""


_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_DASH_CSP = "default-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'"


def _b64url_encode(raw: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    import base64

    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def issue_dashboard_token(
    secret: bytes,
    project: str,
    principal: str,
    key_id: str,
    key: bytes,
    *,
    ttl_s: int = 3600,
    now: float | None = None,
) -> str:
    """Sign a short-lived scoped session token for read-only dashboard requests."""
    import hashlib
    import hmac
    import time

    if not isinstance(secret, bytes) or len(secret) < 32:
        raise ValueError("session secret must be at least 32 bytes")
    if not isinstance(key, bytes) or len(key) < 32:
        raise ValueError("principal key must be at least 32 bytes")
    if type(ttl_s) is not int or ttl_s < 1:
        raise ValueError("ttl_s must be an integer >= 1")
    issued = int(time.time() if now is None else now)
    body = {
        "p": project,
        "u": principal,
        "k": key_id,
        "kh": key.hex(),
        "exp": issued + ttl_s,
    }
    encoded = _b64url_encode(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret, encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded}.{_b64url_encode(sig)}"


def verify_dashboard_token(secret: bytes, token: str, *, now: float | None = None) -> Dict[str, Any]:
    """Validate token signature and expiry without bypassing live service auth."""
    import hashlib
    import hmac
    import time

    if not isinstance(secret, bytes) or len(secret) < 32:
        raise ValueError("session secret must be at least 32 bytes")
    if not isinstance(token, str) or "." not in token:
        raise ValueError("Malformed dashboard token")
    encoded, sig_text = token.split(".", 1)
    expected = _b64url_encode(hmac.new(secret, encoded.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(expected, sig_text):
        raise ValueError("Invalid dashboard token signature")
    payload = json.loads(_b64url_decode(encoded).decode("utf-8"))
    current = time.time() if now is None else now
    if float(payload.get("exp", 0)) <= current:
        raise ValueError("Dashboard token expired")
    return {
        "project": str(payload["p"]),
        "principal": str(payload["u"]),
        "key_id": str(payload["k"]),
        "key": bytes.fromhex(str(payload["kh"])),
    }


def _view_to_dict(view: Any) -> Dict[str, Any]:
    if isinstance(view, dict):
        return view
    if hasattr(view, "__dataclass_fields__"):
        return asdict(view)
    return dict(view)


def _cc_css() -> str:
    return _HUB_CSS + (
        "*,*::before,*::after{box-sizing:border-box}"
        "body{margin:0;font-family:var(--hub-sans);font-variant-numeric:tabular-nums;background:var(--hub-bg);color:var(--hub-text);overflow-x:hidden}"
        "header,nav,main,footer{max-width:1120px;margin:0 auto;padding:12px 16px}"
        "header{border-bottom:1px solid var(--hub-line);display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;align-items:center}"
        "nav{display:flex;flex-wrap:wrap;gap:12px;border-bottom:1px solid var(--hub-panel)}"
        "a{color:var(--hub-brand);text-decoration:none}a:hover{text-decoration:underline}"
        ":focus-visible{outline:2px solid var(--hub-brand);outline-offset:2px}"
        ".banner{padding:10px 14px;border-radius:8px;margin-bottom:14px;font-size:14px}"
        ".banner-stale{background:var(--hub-warn-bg);border:1px solid var(--hub-warn);color:var(--hub-warn)}"
        ".banner-fresh{background:var(--hub-pass-bg);border:1px solid var(--hub-pass);color:var(--hub-pass)}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-bottom:16px}"
        "@media(min-width:800px){.grid{grid-template-columns:repeat(4,minmax(0,1fr))}.grid .card:last-child{grid-column:span 2}}"
        ".val{overflow-wrap:anywhere}"
        ".qc-pass{color:var(--hub-pass)}.qc-fail{color:var(--hub-fail)}.qc-warn{color:var(--hub-warn)}"
        ".qc-muted{color:var(--hub-muted)}"
        ".card{background:var(--hub-panel);border:1px solid var(--hub-line);border-radius:var(--hub-radius);padding:16px;min-width:0}"
        ".card h3{margin:0 0 6px;font-size:12px;color:var(--hub-muted);text-transform:uppercase}"
        ".val{font-size:22px;font-weight:700;word-break:break-word}"
        ".sub{font-size:12px;color:var(--hub-muted);margin-top:4px}"
        ".filters{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px;align-items:end}"
        ".filters label{display:flex;flex-direction:column;font-size:12px;color:var(--hub-muted);gap:4px}"
        ".filters input,.filters select,.filters button{background:var(--hub-bg);color:var(--hub-text);border:1px solid var(--hub-border);border-radius:6px;padding:6px 8px;font-size:13px}"
        ".filters button{background:var(--hub-brand);border-color:var(--hub-brand);color:var(--hub-on-brand);cursor:pointer}"
        ".table-wrap{overflow-x:auto;max-width:100%}"
        "@media screen{#runs-section .table-wrap{max-height:48vh}"
        "#runs-section th{position:sticky;top:0;background:var(--hub-panel)}}"
        "table{width:100%;border-collapse:collapse;font-size:13px}"
        "th,td{text-align:left;padding:8px;border-bottom:1px solid var(--hub-line);vertical-align:top;word-break:break-word}"
        ".pager{display:flex;gap:12px;margin-top:12px;align-items:center;font-size:13px}"
        "@media (max-width:640px){header,nav,main,footer{padding:10px}.grid{grid-template-columns:1fr 1fr}.val{font-size:18px}}"
        "@media (prefers-reduced-motion: reduce){*{scroll-behavior:auto!important;transition:none!important}}"
    )


def _escape(value: Any) -> str:
    return html_lib.escape(str("" if value is None else value), quote=True)


def _append_token(url: str, auth_query: str) -> str:
    if not auth_query:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}{auth_query}"


def _build_kpi_html(d: Dict[str, Any]) -> str:
    sc = d.get("status_counts") or {}
    unk = d.get("unknown_counts") or {}
    flaky = d.get("flaky_denominators") or {}
    risk = d.get("risk_calibration") or {}
    rep = d.get("repair_outcomes") or {}
    rel = d.get("release_readiness") or {}
    cards = [
        ("Total Cases", d.get("total_cases", 0), f"Passed {sc.get('passed', 0)} / Failed {sc.get('failed', 0)} / Skipped {sc.get('skipped', 0)} / Blocked {sc.get('blocked', 0)}"),
        ("Duration", f"{d.get('total_duration_ms', 0)} ms", f"Missing timing samples: {d.get('missing_timing_samples', 0)}"),
        ("Unknowns", unk.get("category_unknown", 0), f"Incomplete reports: {d.get('incomplete', 0)}"),
        ("Flaky Rate", f"{flaky.get('flaky_count', 0)} / {flaky.get('eligible_cases', 0)}", f"Insufficient cases: {flaky.get('insufficient_cases', 0)}"),
        ("Risk Calibration", f"{risk.get('numerator', 0)} / {risk.get('denominator', 0)}", "Confirmed high-risk failures / scored"),
        ("Repairs", f"{rep.get('verified', 0)} / {rep.get('total', 0)}", f"Rejected: {rep.get('rejected', 0)} / Pending: {rep.get('pending', 0)}"),
        ("Readiness", rel.get("state", "HOLD"), f"Watermark: {d.get('watermark', '0')}"),
    ]
    notes = {
        "Total Cases": f"Đạt {sc.get('passed', 0)} / Lỗi {sc.get('failed', 0)} / Bỏ qua {sc.get('skipped', 0)} / Bị chặn {sc.get('blocked', 0)}",
        "Duration": f"Thiếu thời gian: {d.get('missing_timing_samples', 0)}",
        "Unknowns": f"Báo cáo chưa đủ: {d.get('incomplete', 0)}",
        "Flaky Rate": f"Ca thiếu dữ liệu: {flaky.get('insufficient_cases', 0)}",
        "Risk Calibration": "Lỗi rủi ro cao đã xác nhận / đã chấm",
        "Repairs": f"Từ chối: {rep.get('rejected', 0)} / Đang chờ: {rep.get('pending', 0)}",
        "Readiness": f"Mốc dữ liệu: {d.get('watermark', '0')}",
    }
    titles = {"Total Cases": "Ca kiểm thử", "Duration": "Thời gian", "Unknowns": "Chưa rõ",
              "Flaky Rate": "Tỷ lệ thiếu ổn định", "Risk Calibration": "Đối chiếu rủi ro",
              "Repairs": "Bản sửa", "Readiness": "Sẵn sàng phát hành"}
    return "".join(
        f'<div class="card"><h3 data-vi="{titles[title]}">{_escape(title)}</h3><div class="val">{_qc_status(val) if title == "Readiness" else _escape(val)}</div><div class="sub" data-vi="{_escape(notes[title])}">{_escape(sub)}</div></div>'
        for title, val, sub in cards
    )


def _build_runs_rows(d: Dict[str, Any], project: str, auth_query: str) -> str:
    runs = d.get("runs") or ()
    if not runs:
        return '<tr><td colspan="6"><span data-vi="Không có lượt chạy phù hợp. Thử bỏ bộ lọc hoặc chọn bản dựng khác.">No runs match the current scope. Clear filters or select another build.</span></td></tr>'
    parts: List[str] = []
    for run in runs:
        rid = str(run.get("run_id", ""))
        href = _escape(_append_token(f"/projects/{project}/runs/{rid}", auth_query))
        parts.append(
            f'<tr><td><a href="{href}">{_escape(rid)}</a></td>'
            f'<td>{_escape(run.get("build", ""))}</td>'
            f'<td>{_escape(run.get("branch", ""))}</td>'
            f'<td>{_escape(run.get("engine", ""))}</td>'
            f'<td>{_escape(run.get("case_count", 0))} ({_escape(run.get("failed_count", 0))} <span data-vi="lỗi">failed</span>)</td>'
            f'<td>{_escape(run.get("duration_ms", 0))} ms</td></tr>'
        )
    return "".join(parts)


def _qc_status(value: Any) -> str:
    """Preserve the original label even for unknown or custom outcomes."""
    label = str(value or "unknown")
    tone = {"passed": "pass", "pass": "pass", "failed": "fail", "fail": "fail",
            "ready": "pass", "error": "fail", "blocked": "warn", "hold": "warn"}.get(label.lower(), "muted")
    return f'<strong class="qc-{tone}">{_escape(label)}</strong>'


def _build_case_rows(d: Dict[str, Any], project: str, auth_query: str) -> str:
    timelines = d.get("case_timelines") or ()
    if not timelines:
        return '<tr><td colspan="3"><span data-vi="Chưa có lịch sử. Kiểm tra dự án và nguồn kết quả.">No case timelines available. Check the project and report source.</span></td></tr>'
    parts: List[str] = []
    for item in timelines:
        cid = str(item.get("case_id", ""))
        hist = item.get("history") or []
        latest = hist[-1] if hist else {}
        href = _escape(_append_token(f"/projects/{project}/cases/{cid}", auth_query))
        parts.append(
            f'<tr><td><a href="{href}">{_escape(cid)}</a></td>'
            f'<td>{_qc_status(latest.get("status", "unknown"))}</td>'
            f'<td>{len(hist)} <span data-vi="lượt chạy">run(s)</span></td></tr>'
        )
    return "".join(parts)


def _build_filter_form_html(base_url: str, filters: Dict[str, str], token_val: str) -> str:
    token_input = f'<input type="hidden" name="token" value="{_escape(token_val)}">' if token_val else ""
    status_labels = {"passed": "Đạt", "failed": "Không đạt", "skipped": "Bỏ qua", "blocked": "Bị chặn"}
    cur_status = filters.get("status")
    opts = "".join(
        f'<option data-vi="{status_labels[st]}" value="{st}"{" selected" if cur_status == st else ""}>{st}</option>'
        for st in ("passed", "failed", "skipped", "blocked")
    )
    b_val = _escape(filters.get("build", ""))
    br_val = _escape(filters.get("branch", ""))
    e_val = _escape(filters.get("engine", ""))
    return (
        f'<form class="filters" method="get" action="{_escape(base_url)}" aria-label="Filter quality runs" data-vi-label="Lọc lượt chạy">'
        f'{token_input}'
        f'<label for="filter-build"><span data-vi="Bản dựng">Build</span><input id="filter-build" name="build" value="{b_val}"></label>'
        f'<label for="filter-branch"><span data-vi="Nhánh">Branch</span><input id="filter-branch" name="branch" value="{br_val}"></label>'
        f'<label for="filter-engine"><span data-vi="Bộ chạy">Engine</span><input id="filter-engine" name="engine" value="{e_val}"></label>'
        f'<label for="filter-status"><span data-vi="Trạng thái">Status</span><select id="filter-status" name="status">'
        f'<option value="" data-vi="Tất cả">All</option>{opts}</select></label>'
        f'<button type="submit"><span data-vi="Áp dụng">Apply Filters</span></button></form>'
    )


def render_quality_command_center_html(
    view: Any,
    *,
    api_base: str = "",
    auth_query: str = "",
    active_filters: Optional[Dict[str, str]] = None,
) -> str:
    """Render standalone offline-safe, XSS-escaped Quality Command Center HTML."""
    import urllib.parse

    d = _view_to_dict(view)
    project = str(d.get("project", "local"))
    stale = bool(d.get("stale", False))
    banner_cls = "banner banner-stale" if stale else "banner banner-fresh"
    stale_attr = "true" if stale else "false"
    last_sync = _escape(d.get("last_sync_utc") or "never")
    banner_text = (
        f"STALE SYNC — Last sync: {last_sync}. Do not attest release until fresh."
        if stale
        else f"FRESH — Last sync: {last_sync}. Watermark: {_escape(d.get('watermark', '0'))}."
    )
    sync_vi = last_sync if d.get("last_sync_utc") else "chưa có"
    banner_vi = (f"Dữ liệu cũ · Lần đồng bộ cuối: {sync_vi}. Cần đồng bộ trước khi xác nhận phát hành."
                 if stale else f"Đã đồng bộ: {sync_vi}. Mốc dữ liệu: {_escape(d.get('watermark', '0'))}.")
    token_val = urllib.parse.parse_qs(auth_query).get("token", [""])[0] if auth_query else ""
    pg = d.get("pagination") or {"page": 1, "page_size": 50, "total_runs": 0}
    page, page_size, total_runs = int(pg.get("page", 1)), int(pg.get("page_size", 50)), int(pg.get("total_runs", 0))
    base_url = f"/projects/{urllib.parse.quote(project, safe='')}/overview"
    retained = urllib.parse.urlencode({
        k: v for k, v in (active_filters or {}).items()
        if k in {"build", "branch", "engine", "status"} and v
    })
    suffix = f"&{retained}" if retained else ""
    prev_link = f'<a href="{_escape(_append_token(f"{base_url}?page={page - 1}&page_size={page_size}{suffix}", auth_query))}"><span data-vi="Trước">Previous</span></a>' if page > 1 else ""
    next_link = f'<a href="{_escape(_append_token(f"{base_url}?page={page + 1}&page_size={page_size}{suffix}", auth_query))}"><span data-vi="Tiếp">Next</span></a>' if page * page_size < total_runs else ""
    issue_items = "".join(
        f'<li>{_escape(ref.get("issue_key", ""))} — {_escape(ref.get("decision") or "linked")}</li>'
        for ref in (d.get("issue_references") or ())
    ) or '<li><span data-vi="Chưa có liên kết.">None linked.</span></li>'
    safe_json = json.dumps(d, ensure_ascii=True, default=str).replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    form_html = _build_filter_form_html(base_url, active_filters or {}, token_val)
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>Quality Command Center — {_escape(project)}</title><style>{_cc_css()}{view_locale.STYLE}</style></head><body>'
        f'<header><div><h1 style="margin:0;font-size:20px"><svg data-hub-icon="dashboard" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z"/></svg> <span data-vi="Tổng quan chất lượng">Quality Command Center</span></h1>'
        f'<div class="sub"><span data-vi="Dự án:">Project:</span> <strong>{_escape(project)}</strong> | <span data-vi="Chỉ xem">Read-Only View</span> | <span data-vi="Mốc dữ liệu:">Watermark:</span> {_escape(d.get("watermark", "0"))}</div></div>'
        f'<span class="sub">Synapse Hub · Thế Vị (@TeeVee98)</span>{view_locale.SWITCH}</header>'
        f'<nav aria-label="Command Center navigation" data-vi-label="Điều hướng chất lượng"><a href="{_escape(_append_token(base_url, auth_query))}"><span data-vi="Tổng quan">Overview</span></a>'
        f'<a href="#runs-section"><span data-vi="Lượt chạy">Runs</span></a><a href="#cases-section"><span data-vi="Ca kiểm thử">Cases</span></a><a href="#issues-section"><span data-vi="Lỗi">Issues</span></a></nav>'
        f'<main role="main" data-api-base="{_escape(api_base)}">'
        f'<div data-vi="{banner_vi}" class="{banner_cls}" role="status" aria-live="polite" data-stale="{stale_attr}">{banner_text}</div>'
        f'<section class="grid" aria-label="Reconciled metrics">{_build_kpi_html(d)}</section>{form_html}'
        f'<section id="runs-section"><h2><span data-vi="Lượt chạy (">Runs (</span>{total_runs})</h2><div class="table-wrap">'
        f'<table><thead><tr><th><span data-vi="Lượt chạy">Run</span></th><th><span data-vi="Bản dựng">Build</span></th><th><span data-vi="Nhánh">Branch</span></th><th><span data-vi="Bộ chạy">Engine</span></th><th><span data-vi="Ca kiểm thử">Cases</span></th><th><span data-vi="Thời gian">Duration</span></th></tr></thead>'
        f'<tbody>{_build_runs_rows(d, project, auth_query)}</tbody></table></div>'
        f'<div class="pager">{prev_link}<span><span data-vi="Trang {page}">Page {page}</span></span>{next_link}</div></section>'
        f'<section id="cases-section"><h2><span data-vi="Ca kiểm thử">Cases</span></h2><div class="table-wrap">'
        f'<table><thead><tr><th><span data-vi="Ca kiểm thử">Case</span></th><th><span data-vi="Trạng thái gần nhất">Latest Status</span></th><th><span data-vi="Lịch sử">History</span></th></tr></thead>'
        f'<tbody data-report-list="cases">{_build_case_rows(d, project, auth_query)}</tbody></table></div></section>'
        f'<section id="issues-section"><h2><span data-vi="Liên kết lỗi">Issue References</span></h2><ul data-report-list="issues">{issue_items}</ul></section>'
        f'<script type="application/json" id="quality-view-data">{safe_json}</script>'
        f'</main><footer><div class="sub"><span data-vi="Chỉ xem, không được ghi dữ liệu.">Read-only projection — no write actions permitted.</span></div></footer><script>{view_locale.SCRIPT}</script></body></html>'
    )


def render_drilldown_html(kind: str, detail: Dict[str, Any], *, auth_query: str = "") -> str:
    """Render XSS-safe HTML deep-link view for one run or case."""
    import urllib.parse

    project = str(detail.get("project", ""))
    title_vi = ("Lượt chạy " + str(detail.get("run_id", "")) if kind == "run"
                else "Ca kiểm thử " + str(detail.get("case_id", "")))
    ov_href = _escape(_append_token(f"/projects/{urllib.parse.quote(project, safe='')}/overview", auth_query))
    if kind == "run":
        title = f"Run {detail.get('run_id', '')}"
        row_parts: List[str] = []
        for c in detail.get("cases") or ():
            cid = c.get("case_id", "")
            case_href = _escape(_append_token(f"/projects/{project}/cases/{cid}", auth_query))
            row_parts.append(
                f'<tr><td><a href="{case_href}">{_escape(cid)}</a></td><td>{_escape(c.get("name", ""))}</td>'
                f'<td>{_qc_status(c.get("status", ""))}</td><td>{_escape(c.get("duration_ms"))}</td></tr>'
            )
        rows = "".join(row_parts)
        body = (
            f'<h2 data-vi="{_escape(title_vi)}">{_escape(title)}</h2>'
            f'<div class="sub"><span data-vi="Bản dựng:">Build:</span> {_escape(detail.get("build"))} | <span data-vi="Nhánh:">Branch:</span> {_escape(detail.get("branch"))} | <span data-vi="Bộ chạy:">Engine:</span> {_escape(detail.get("engine"))}</div>'
            f'<div class="table-wrap"><table><thead><tr><th><span data-vi="Ca kiểm thử">Case</span></th><th><span data-vi="Tên">Name</span></th><th><span data-vi="Trạng thái">Status</span></th><th><span data-vi="Thời gian (ms)">Duration (ms)</span></th></tr></thead>'
            f'<tbody data-report-list="history">{rows}</tbody></table></div>'
        )
    else:
        title = f"Case {detail.get('case_id', '')}"
        triage = detail.get("triage") or {}
        row_parts = []
        for item in detail.get("timeline") or ():
            rid = item.get("run_id", "")
            run_href = _escape(_append_token(f"/projects/{project}/runs/{rid}", auth_query))
            row_parts.append(
                f'<tr><td><a href="{run_href}">{_escape(rid)}</a></td><td>{_escape(item.get("build", ""))}</td>'
                f'<td>{_qc_status(item.get("status", ""))}</td><td>{_escape(item.get("duration_ms"))}</td></tr>'
            )
        rows = "".join(row_parts)
        body = (
            f'<h2 data-vi="{_escape(title_vi)}">{_escape(title)}</h2>'
            f'<div class="sub"><span data-vi="Phân loại:">Triage:</span> {_escape(triage.get("effective_label", "none"))} | '
            f'Issues: {_escape(", ".join(detail.get("issue_keys") or ()) or "none")} | '
            f'Decisions: {_escape(", ".join(detail.get("decisions") or ()) or "none")}</div>'
            f'<div class="table-wrap"><table><thead><tr><th><span data-vi="Lượt chạy">Run</span></th><th><span data-vi="Bản dựng">Build</span></th><th><span data-vi="Trạng thái">Status</span></th><th><span data-vi="Thời gian (ms)">Duration (ms)</span></th></tr></thead>'
            f'<tbody data-report-list="history">{rows}</tbody></table></div>'
        )
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{_escape(title)} — {_escape(project)}</title><style>{_cc_css()}{view_locale.STYLE}</style></head><body>'
        f'<header><div><h1 style="margin:0;font-size:20px" data-vi="{_escape(title_vi)}">{_escape(title)}</h1>'
        f'<div class="sub"><span data-vi="Dự án:">Project:</span> {_escape(project)} | <span data-vi="Mốc dữ liệu:">Watermark:</span> {_escape(detail.get("watermark", "0"))}</div></div>{view_locale.SWITCH}</header>'
        f'<nav aria-label="Breadcrumb"><a href="{ov_href}"><svg data-hub-icon="left" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M15 5l-7 7 7 7"/></svg> <span data-vi="Về tổng quan">Back to Overview</span></a></nav>'
        f'<main role="main">{body}</main><script>{view_locale.SCRIPT}</script></body></html>'
    )


class QualityDashboardApp:
    """Thread-safe read-only request router for Quality Command Center."""

    def __init__(
        self,
        service: Any = None,
        *,
        root: Optional[Any] = None,
        session_secret: Optional[bytes] = None,
        max_staleness_s: int = 300,
    ) -> None:
        from pathlib import Path
        from tools.orchestration.qa_view import QualityIndex

        self.service = service
        self.root = Path(root).resolve() if root is not None else Path.cwd().resolve()
        self.session_secret = session_secret or os.urandom(32)
        self.max_staleness_s = max_staleness_s
        self.index = QualityIndex()

    def _extract_auth(self, headers: Any, qs: Dict[str, List[str]]) -> Tuple[Optional[Dict[str, Any]], str]:
        auth_header = headers.get("Authorization", "") if headers else ""
        token = ""
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
        elif qs.get("token"):
            token = qs["token"][0]
        if not token:
            return None, ""
        claims = verify_dashboard_token(self.session_secret, token)
        return claims, f"token={token}"

    def _query_from_qs(self, project: str, qs: Dict[str, List[str]]) -> Tuple[Any, Dict[str, str]]:
        from tools.orchestration.qa_view import QualityQuery

        def _opt(name: str) -> Optional[str]:
            val = qs.get(name, [""])[0].strip()
            return val or None

        page = int(qs.get("page", ["1"])[0])
        page_size = int(qs.get("page_size", ["50"])[0])
        query = QualityQuery(
            project=project,
            build=_opt("build"),
            branch=_opt("branch"),
            engine=_opt("engine"),
            status=_opt("status"),
            since_utc=_opt("since"),
            until_utc=_opt("until"),
            case_id=_opt("case_id"),
            page=page,
            page_size=page_size,
        )
        filters = {k: v for k in ("build", "branch", "engine", "status") if (v := _opt(k))}
        return query, filters

    def _deny(self, status: int, wants_json: bool, msg: str) -> Tuple[int, str, bytes]:
        if wants_json:
            return status, "application/json; charset=utf-8", json.dumps({"error": msg}).encode("utf-8")
        html = (
            f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{status} {_escape(msg)}</title></head>'
            f'<body><main role="main"><h1>{status} {_escape(msg)}</h1></main></body></html>'
        )
        return status, "text/html; charset=utf-8", html.encode("utf-8")

    def _handle_local_get(self, path: str, qs: Dict[str, List[str]], wants_json: bool) -> Tuple[int, str, bytes]:
        from tools.orchestration.qa_view import (
            build_local_quality_view,
            drilldown_local_case,
            drilldown_local_run,
        )

        parts = [p for p in path.split("/") if p]
        if parts == []:
            project, target_kind, target_id = "local", "overview", ""
        elif len(parts) in (3, 4) and parts[0] == "projects":
            project, target_kind = parts[1], parts[2]
            target_id = parts[3] if len(parts) == 4 else ""
        elif len(parts) in (5, 6) and parts[:3] == ["api", "v1", "projects"]:
            project, target_kind = parts[3], parts[4]
            target_id = parts[5] if len(parts) == 6 else ""
        else:
            return self._deny(404, wants_json, "Not Found")
        try:
            if target_kind == "overview" and not target_id:
                query, filters = self._query_from_qs(project, qs)
                view = build_local_quality_view(self.root, project=project, query=query, max_staleness_s=self.max_staleness_s)
                if wants_json:
                    return 200, "application/json; charset=utf-8", json.dumps(asdict(view), ensure_ascii=True).encode("utf-8")
                return 200, "text/html; charset=utf-8", render_quality_command_center_html(view, active_filters=filters).encode("utf-8")
            if target_kind == "runs" and target_id:
                detail = drilldown_local_run(self.root, project=project, run_id=target_id)
                if wants_json:
                    return 200, "application/json; charset=utf-8", json.dumps(detail, ensure_ascii=True).encode("utf-8")
                return 200, "text/html; charset=utf-8", render_drilldown_html("run", detail).encode("utf-8")
            if target_kind == "cases" and target_id:
                detail = drilldown_local_case(self.root, project=project, case_id=target_id)
                if wants_json:
                    return 200, "application/json; charset=utf-8", json.dumps(detail, ensure_ascii=True).encode("utf-8")
                return 200, "text/html; charset=utf-8", render_drilldown_html("case", detail).encode("utf-8")
        except KeyError:
            return self._deny(404, wants_json, "Not Found")
        except ValueError as exc:
            return self._deny(400, wants_json, str(exc))
        return self._deny(404, wants_json, "Not Found")

    def handle_get(self, raw_path: str, headers: Any) -> Tuple[int, str, bytes]:
        import urllib.parse
        from tools.orchestration.qa_view import (
            build_service_quality_view,
            drilldown_case,
            drilldown_run,
        )

        parsed = urllib.parse.urlparse(raw_path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        wants_json = path.startswith("/api/v1/")
        if self.service is None:
            return self._handle_local_get(path, qs, wants_json)

        try:
            claims, auth_q = self._extract_auth(headers, qs)
        except (ValueError, KeyError, TypeError):
            return self._deny(401, wants_json, "Unauthorized")
        if claims is None:
            return self._deny(401, wants_json, "Unauthorized")

        parts = [p for p in path.split("/") if p]
        if parts == []:
            project = claims["project"]
            target_kind = "overview"
            target_id = ""
        elif len(parts) >= 3 and parts[0] == "projects":
            project, target_kind = parts[1], parts[2]
            target_id = parts[3] if len(parts) >= 4 else ""
        elif len(parts) >= 5 and parts[:3] == ["api", "v1", "projects"]:
            project, target_kind = parts[3], parts[4]
            target_id = parts[5] if len(parts) >= 6 else ""
        else:
            return self._deny(404, wants_json, "Not Found")

        if project != claims["project"]:
            return self._deny(403, wants_json, "Forbidden")
        try:
            if target_kind == "overview":
                query, filters = self._query_from_qs(project, qs)
                view = build_service_quality_view(
                    self.service, project=project, principal=claims["principal"],
                    key_id=claims["key_id"], key=claims["key"], query=query,
                    max_staleness_s=self.max_staleness_s, index=self.index,
                )
                if wants_json:
                    return 200, "application/json; charset=utf-8", json.dumps(asdict(view), ensure_ascii=True).encode("utf-8")
                return 200, "text/html; charset=utf-8", render_quality_command_center_html(view, auth_query=auth_q, active_filters=filters).encode("utf-8")
            if target_kind == "runs" and target_id:
                detail = drilldown_run(
                    self.service, project=project, run_id=target_id,
                    principal=claims["principal"], key_id=claims["key_id"], key=claims["key"], index=self.index,
                )
                if wants_json:
                    return 200, "application/json; charset=utf-8", json.dumps(detail, ensure_ascii=True).encode("utf-8")
                return 200, "text/html; charset=utf-8", render_drilldown_html("run", detail, auth_query=auth_q).encode("utf-8")
            if target_kind == "cases" and target_id:
                detail = drilldown_case(
                    self.service, project=project, case_id=target_id,
                    principal=claims["principal"], key_id=claims["key_id"], key=claims["key"], index=self.index,
                )
                if wants_json:
                    return 200, "application/json; charset=utf-8", json.dumps(detail, ensure_ascii=True).encode("utf-8")
                return 200, "text/html; charset=utf-8", render_drilldown_html("case", detail, auth_query=auth_q).encode("utf-8")
        except PermissionError:
            return self._deny(403, wants_json, "Forbidden")
        except KeyError:
            return self._deny(404, wants_json, "Not Found")
        except ValueError as exc:
            return self._deny(400, wants_json, str(exc))
        return self._deny(404, wants_json, "Not Found")


def create_quality_dashboard_server(
    service: Any = None,
    *,
    root: Optional[Any] = None,
    host: str = "127.0.0.1",
    port: int = 0,
    session_secret: Optional[bytes] = None,
    max_staleness_s: int = 300,
) -> Tuple[Any, QualityDashboardApp]:
    """Create a loopback-only, strictly read-only Quality Command Center HTTP server."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    if host not in _LOOPBACK_HOSTS:
        raise ValueError(f"Dashboard server must bind loopback interface only, got: {host}")
    app = QualityDashboardApp(service=service, root=root, session_secret=session_secret, max_staleness_s=max_staleness_s)

    class _Handler(BaseHTTPRequestHandler):
        def _write(self, status: int, content_type: str, body: bytes, allow: str = "") -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", _DASH_CSP)
            self.send_header("Cache-Control", "no-store")
            if allow:
                self.send_header("Allow", allow)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _reject_write(self) -> None:
            self._write(405, "application/json; charset=utf-8", b'{"error":"method_not_allowed"}', allow="GET, HEAD")

        def do_GET(self) -> None:  # noqa: N802
            status, ctype, body = app.handle_get(self.path, self.headers)
            self._write(status, ctype, body)

        def do_HEAD(self) -> None:  # noqa: N802
            status, ctype, body = app.handle_get(self.path, self.headers)
            self._write(status, ctype, body)

        do_POST = _reject_write  # noqa: N815
        do_PUT = _reject_write  # noqa: N815
        do_DELETE = _reject_write  # noqa: N815
        do_PATCH = _reject_write  # noqa: N815

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer((host, port), _Handler)
    return server, app


def main() -> None:
    parser = argparse.ArgumentParser(description="Synapse-Hub Unified All-in-One Observability Portal Renderer")
    parser.add_argument("--port", type=int, default=8088, help="Port to bind server (default: 8088)")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Host interface (default: 127.0.0.1)")
    parser.add_argument("--export", type=str, help="Export standalone HTML portal to path and exit")
    parser.add_argument("--json", action="store_true", help="Print collected telemetry JSON to stdout and exit")
    parser.add_argument("--open", action="store_true", help="Automatically open browser on server start")
    args = parser.parse_args()

    telemetry = collect_hub_telemetry()

    if args.json:
        print(json.dumps(telemetry, indent=2, ensure_ascii=False))
        return

    if args.export:
        html = generate_dashboard_html(telemetry)
        with open(args.export, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"[OK] Exported standalone unified portal to: {args.export}")
        return

    ui_server_path = os.path.join(_TOOLS_ROOT, "contrib", "ui_server.py")
    cmd = [sys.executable, ui_server_path, "--portal", "--host", args.host, "--port", str(args.port)]
    if not args.open:
        cmd.append("--no-browser")
    sys.exit(subprocess.call(cmd))


if __name__ == "__main__":
    main()

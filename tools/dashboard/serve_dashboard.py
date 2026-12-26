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


_PAGE_HEAD = """<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Synapse Hub - Enterprise QA Observability Dashboard (Unified Portal)</title>
    <style>
        :root {
            --bg-primary: #080D17;
            --bg-secondary: #0F172E;
            --bg-card: #14212E;
            --bg-card-hover: #172433;
            --text-primary: #EDF5FF;
            --text-secondary: #8493A7;
            --text-muted: #7E91B3;
            --accent-success: #64E59A;
            --accent-blue: #84C4FF;
            --accent-cyan: #51F0CE;
            --accent-indigo: #5D9EFF;
            --accent-purple: #C8B9FF;
            --accent-warning: #FFD16B;
            --accent-danger: #FF91A0;
            --border-color: rgba(145, 178, 218, 0.28);
            --border-highlight: rgba(128, 185, 191, 0.55);
        }
        * { margin: 0; padding: 0; box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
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
        .logo-box { font-size: 26px; background: rgba(81, 240, 206, 0.14); border: 1px solid var(--border-highlight); padding: 8px 12px; border-radius: 10px; }
        .title-group h1 { font-size: 22px; font-weight: 700; color: #EDF5FF; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
        .badge-live { background: rgba(100, 229, 154, 0.16); color: var(--accent-success); border: 1px solid var(--accent-success); padding: 4px 12px; border-radius: 999px; font-size: 13px; font-weight: 600; display: flex; align-items: center; gap: 6px; }
        .badge-warning { background: rgba(255, 209, 107, 0.16); color: var(--accent-warning); border: 1px solid var(--accent-warning); padding: 4px 12px; border-radius: 999px; font-size: 13px; font-weight: 600; display: inline-flex; align-items: center; gap: 6px; }
        .pulse-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--accent-success); box-shadow: 0 0 8px var(--accent-success); animation: pulse 2s infinite; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }
        .meta { color: var(--text-secondary); font-size: 13px; margin-top: 2px; }
        .header-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
        .btn { background: var(--bg-card); color: var(--text-primary); border: 1px solid var(--border-color); padding: 8px 16px; border-radius: 8px; font-size: 13px; font-weight: 600; cursor: pointer; transition: all 0.2s ease; display: inline-flex; align-items: center; gap: 6px; }
        .btn:hover { background: var(--bg-card-hover); border-color: var(--accent-cyan); transform: translateY(-1px); }
        .btn:disabled { opacity: 0.5; cursor: not-allowed; transform: none; }
        .btn-primary { background: var(--accent-cyan); border-color: var(--accent-cyan); color: #04201C; }
        .btn-primary:hover { background: #9EDFFF; border-color: #9EDFFF; }
        .btn-success { background: rgba(100, 229, 154, 0.16); border-color: var(--accent-success); color: var(--accent-success); }

        .tabs-nav { display: flex; gap: 6px; border-bottom: 1px solid var(--border-color); margin-bottom: 24px; overflow-x: auto; padding-bottom: 4px; }
        .tab-btn { background: transparent; color: var(--text-secondary); border: none; padding: 10px 16px; border-radius: 8px 8px 0 0; font-size: 14px; font-weight: 600; cursor: pointer; border-bottom: 2px solid transparent; transition: all 0.2s; white-space: nowrap; display: flex; align-items: center; gap: 6px; }
        .tab-btn:hover { color: var(--text-primary); background: rgba(145, 178, 218, 0.08); }
        .tab-btn.active { color: var(--accent-cyan); border-bottom-color: var(--accent-cyan); background: rgba(81, 240, 206, 0.10); }
        .tab-content { display: none; }
        .tab-content.active { display: block; animation: fadeIn 0.25s ease-out; }
        @keyframes fadeIn { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }

        .grid-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; margin-bottom: 28px; }
        .stat-card { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 12px; padding: 18px; position: relative; overflow: hidden; }
        .stat-card::before { content: ""; position: absolute; top: 0; left: 0; right: 0; height: 3px; background: var(--accent-blue); }
        .stat-card.success::before { background: var(--accent-success); }
        .stat-card.purple::before { background: var(--accent-purple); }
        .stat-card.cyan::before { background: var(--accent-cyan); }
        .stat-title { font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; color: var(--text-secondary); margin-bottom: 6px; }
        .stat-value { font-size: 30px; font-weight: 700; color: #EDF5FF; }
        .stat-desc { font-size: 13px; color: var(--text-secondary); margin-top: 4px; }

        .section-title { font-size: 18px; font-weight: 600; margin-bottom: 16px; display: flex; align-items: center; justify-content: space-between; }
        .panel { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 12px; padding: 22px; margin-bottom: 24px; }
        .feature-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 18px; margin-top: 16px; }
        .feature-card { background: var(--bg-card); border: 1px solid rgba(128, 185, 191, 0.34); border-radius: 10px; padding: 18px; }
        .feature-card h4 { color: var(--accent-cyan); font-size: 15px; margin-bottom: 8px; display: flex; align-items: center; gap: 8px; }
        .feature-card p { font-size: 13px; color: var(--text-secondary); line-height: 1.6; }

        .gates-container { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 14px; margin-bottom: 32px; }
        .gate-card { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 10px; padding: 16px; transition: transform 0.15s ease, border-color 0.15s ease; }
        .gate-card:hover { transform: translateY(-2px); border-color: var(--accent-cyan); }
        .gate-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; gap: 8px; }
        .gate-num { font-size: 11px; font-weight: 700; color: var(--accent-blue); letter-spacing: 0.5px; }
        .gate-status { font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 6px; background: rgba(100, 229, 154, 0.16); color: var(--accent-success); border: 1px solid var(--accent-success); }
        .gate-status-unverified { background: rgba(255, 209, 107, 0.16); color: var(--accent-warning); border-color: var(--accent-warning); }
        .gate-name { font-size: 15px; font-weight: 600; color: #EDF5FF; margin-bottom: 6px; }
        .gate-detail { font-size: 13px; color: var(--text-secondary); margin-bottom: 8px; }
        .gate-cmd-box { background: #0A1125; border: 1px solid rgba(145, 178, 218, 0.22); border-radius: 6px; padding: 6px 10px; font-family: monospace; font-size: 11px; color: #9EDFFF; overflow-x: auto; }

        .filter-bar { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
        .search-input { background: var(--bg-secondary); border: 1px solid var(--border-color); color: #EDF5FF; padding: 8px 14px; border-radius: 8px; font-size: 13px; min-width: 280px; flex: 1; }
        .select-filter { background: var(--bg-secondary); border: 1px solid var(--border-color); color: #EDF5FF; padding: 8px 14px; border-radius: 8px; font-size: 13px; cursor: pointer; }
        .items-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 14px; }
        .item-card { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 10px; padding: 16px; display: flex; flex-direction: column; justify-content: space-between; }
        .item-card:hover { border-color: var(--accent-cyan); }
        .item-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px; gap: 10px; }
        .item-title { font-size: 15px; font-weight: 600; color: #EDF5FF; }
        .item-badge { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: rgba(132, 196, 255, 0.14); color: var(--accent-blue); border: 1px solid rgba(132, 196, 255, 0.55); white-space: nowrap; }
        .item-desc { font-size: 13px; color: var(--text-secondary); margin-bottom: 12px; flex: 1; }
        .item-cmd { background: #0A1125; border: 1px solid rgba(145, 178, 218, 0.22); border-radius: 6px; padding: 6px 10px; font-family: monospace; font-size: 11px; color: #9EDFFF; display: flex; justify-content: space-between; align-items: center; }
        .copy-btn { background: transparent; border: none; color: var(--text-secondary); cursor: pointer; font-size: 12px; }
        .copy-btn:hover { color: #EDF5FF; }

        .console-box { background: #0A1125; border: 1px solid var(--border-color); border-radius: 10px; padding: 16px; font-family: monospace; font-size: 12px; color: #64E59A; min-height: 280px; max-height: 460px; overflow-y: auto; white-space: pre-wrap; }
        .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
        button:focus-visible, input:focus-visible, select:focus-visible, [tabindex]:focus-visible { outline: 2px solid var(--accent-cyan); outline-offset: 2px; }
        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; transition-duration: 0.01ms !important; scroll-behavior: auto !important; }
        }
        footer { margin-top: 40px; text-align: center; color: var(--text-muted); font-size: 13px; border-top: 1px solid var(--border-color); padding-top: 20px; }
    </style>
</head>
"""

_PAGE_SCRIPT = """        const portalState = {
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
            document.getElementById('skills-filter-count').textContent = `Showing ${filtered.length} skills`;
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
                desc.textContent = s.summary || 'Enterprise QA Skill';
                const cmd = document.createElement('div');
                cmd.className = 'item-cmd';
                cmd.textContent = 'Trigger: ' + (s.stack_triggers ? s.stack_triggers.join(', ') : 'automation');
                card.appendChild(header);
                card.appendChild(desc);
                card.appendChild(cmd);
                skillsGrid.appendChild(card);
            });
        }

        function filterSkills() {
            const q = (document.getElementById('skills-search').value || '').toLowerCase();
            const dom = domainSelect.value;
            const res = skillsList.filter(s => {
                const matchDomain = dom === 'ALL' || s.domain === dom;
                const matchQuery = (s.id && s.id.toLowerCase().includes(q)) || (s.summary && s.summary.toLowerCase().includes(q));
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
            document.getElementById('tools-filter-count').textContent = `Showing ${filtered.length} tools`;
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
                    pill.textContent = 'Live Server Connected';
                })
                .catch(() => {
                    portalState.connection = 'offline';
                    pill.textContent = 'Standalone Mode (Offline)';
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
        function toggleLanguage() { checkServerStatus(); }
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
        self.suite_desc = (
            f"{failed_val or 0} Failures ({skipped_val or 0} Skipped)"
            if isinstance(passed_val, int)
            else "No fresh pytest artifact found (UNVERIFIED)"
        )

        mutation_val = telemetry.get("mutation_score")
        self.mutation_display = f"{mutation_val:.2f}%" if isinstance(mutation_val, (int, float)) else "UNVERIFIED"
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
            self.gates_stat_desc = "Verified from live artifact"
        else:
            self.header_badge_cls = "badge-warning"
            self.header_badge_text = f"UNVERIFIED ({self.gates_passed}/{self.gates_total} PASS)"
            self.gates_stat_value = f"{self.gates_passed} / {self.gates_total}"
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
                <div class="gate-detail" style="font-size: 11px;">Provenance: <strong>{html_lib.escape(str(g_prov))}</strong></div>
                <div class="gate-cmd-box">
                    <code>{html_lib.escape(str(g.get('cmd', '')))}</code>
                </div>
            </div>""")
        self.static_gates_html = "\n".join(gates_html_list)

    def overview(self) -> str:
        return f"""<body>
    <header class="header">
        <div class="title-group">
            <div class="logo-box" aria-hidden="true">🛡️</div>
            <div>
                <h1>Synapse Hub Observability &amp; Unified Portal <span class="{self.header_badge_cls}">{self.header_badge_text}</span></h1>
                <div class="meta">Version: <strong>v{self.version}</strong> | Telemetry Mode: <strong>{html_lib.escape(self.provenance_mode)}</strong> | Author: <strong>Thế Vị (@TeeVee98)</strong> | MIT License</div>
            </div>
        </div>
        <div class="header-actions">
            <button type="button" class="btn btn-primary" onclick="switchTab('tab-terminal')">⚡ Mission Control</button>
            <button type="button" class="btn btn-success" onclick="exportStaticReport()">📥 Export HTML</button>
            <button type="button" class="btn" onclick="toggleLanguage()" id="lang-btn">🌐 Bilingual</button>
        </div>
    </header>

    <nav class="tabs-nav" role="tablist" aria-label="Synapse Hub sections">
        <button type="button" id="tab-btn-welcome" class="tab-btn active" role="tab" aria-selected="true" aria-controls="tab-welcome" tabindex="0" onclick="switchTab('tab-welcome')">🏠 Overview</button>
        <button type="button" id="tab-btn-kpi" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-kpi" tabindex="-1" onclick="switchTab('tab-kpi')">📊 Executive KPI</button>
        <button type="button" id="tab-btn-gates" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-gates" tabindex="-1" onclick="switchTab('tab-gates')">🚦 {self.gates_total} DoD Gates</button>
        <button type="button" id="tab-btn-skills" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-skills" tabindex="-1" onclick="switchTab('tab-skills')">📦 {self.skills_total} Skills</button>
        <button type="button" id="tab-btn-tools" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-tools" tabindex="-1" onclick="switchTab('tab-tools')">🛠️ {self.tools_total} Tools</button>
        <button type="button" id="tab-btn-alm" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-alm" tabindex="-1" onclick="switchTab('tab-alm')">🌐 Enterprise ALM Sync</button>
        <button type="button" id="tab-btn-terminal" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-terminal" tabindex="-1" onclick="switchTab('tab-terminal')">⚡ Mission Control</button>
        <button type="button" id="tab-btn-chat" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-chat" tabindex="-1" onclick="switchTab('tab-chat')">💬 QA Agent WebChat</button>
    </nav>

    <main>
        <section id="tab-welcome" class="tab-content active" role="tabpanel" aria-labelledby="tab-btn-welcome" tabindex="0">
            <div class="panel">
                <h2 style="font-size: 20px; color: #fff; margin-bottom: 8px;">Synapse Hub Enterprise QA Platform (v{self.version})</h2>
                <p style="color: var(--text-secondary); font-size: 14px; max-width: 900px; line-height: 1.6;">
                    Hub &amp; Spoke AI-Augmented QA Harness unifying {self.gates_total} DoD Quality Gates, {self.skills_total} Modular QA Skills, and {self.tools_total} deterministic CLI tools with explicit artifact provenance.
                </p>
                <div class="feature-grid">
                    <div class="feature-card">
                        <h4>🏛️ Clean POM Flat Architecture</h4>
                        <p>Encapsulates selectors inside Page Classes extending <code>BasePage</code> with smart waits.</p>
                    </div>
                    <div class="feature-card">
                        <h4>🚦 {self.gates_total} DoD Quality Gates</h4>
                        <p>Reports real gate status backed by verification artifacts or explicit <code>UNVERIFIED</code> provenance.</p>
                    </div>
                    <div class="feature-card">
                        <h4>🧠 {self.skills_total} Modular Skills</h4>
                        <p>Indexed from <code>skills_index.json</code> across {self.domains_total} QA engineering domains.</p>
                    </div>
                    <div class="feature-card">
                        <h4>⚡ {self.tools_total} CLI Tools</h4>
                        <p>Deterministic zero-token tooling for log distillation, AST slicing, linting, and mutation testing.</p>
                    </div>
                </div>
            </div>
        </section>

"""

    def metrics(self) -> str:
        return f"""        <section id="tab-kpi" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-kpi" tabindex="0" hidden>
            <div class="grid-stats">
                <div class="stat-card success">
                    <div class="stat-title">{self.gates_total} DoD Quality Gates</div>
                    <div class="stat-value" id="gates-stat">{self.gates_stat_value}</div>
                    <div class="stat-desc">{self.gates_stat_desc}</div>
                </div>
                <div class="stat-card">
                    <div class="stat-title">Regression Tests Passed</div>
                    <div class="stat-value" id="tests-passed">{html_lib.escape(self.passed_display)}</div>
                    <div class="stat-desc">{html_lib.escape(self.suite_desc)}</div>
                </div>
                <div class="stat-card purple">
                    <div class="stat-title">Mutation Sensitivity</div>
                    <div class="stat-value" id="mutation-score" style="color: var(--accent-purple);">{html_lib.escape(self.mutation_display)}</div>
                    <div class="stat-desc">{html_lib.escape(self.mutation_desc)}</div>
                </div>
                <div class="stat-card cyan">
                    <div class="stat-title">Indexed Tools &amp; Skills</div>
                    <div class="stat-value" id="scale-stat">{self.tools_total} / {self.skills_total}</div>
                    <div class="stat-desc">{self.tools_total} CLI Tools | {self.skills_total} Skills ({self.domains_total} Domains)</div>
                </div>
            </div>

            <div class="panel">
                <h3 style="font-size: 16px; color: #fff; margin-bottom: 12px;">Telemetry Provenance (v{self.version})</h3>
                <div style="font-size: 13px; color: var(--text-secondary); line-height: 1.8;">
                    <p><strong>Mode:</strong> {html_lib.escape(self.provenance_mode)}</p>
                    <p><strong>Quality Gates Verified:</strong> {self.gates_passed} / {self.gates_total}</p>
                </div>
            </div>

            <div class="panel" id="token-taxonomy-panel" aria-label="5-Bucket Token Efficiency Taxonomy">
                <h3 style="font-size: 16px; color: #fff; margin-bottom: 8px;">5-Bucket Token Efficiency Taxonomy (Non-Summable)</h3>
                <p style="font-size: 12px; color: var(--text-secondary); margin-bottom: 12px;">
                    <strong>Status:</strong> <code>{self.tok_status}</code> |
                    <strong>Paired Runs:</strong> {self.tok_paired_runs} (Provider-Observed: {self.tok_obs_runs}) |
                    <strong>Quality Parity Pass Rate:</strong> {self.tok_q_pass}%
                </p>
                <div class="grid-stats">
                    <div class="stat-card">
                        <div class="stat-title">1. Input Tokens Avoided</div>
                        <div class="stat-value" id="tok-input-avoided">{self.tok_in_avoided:,}</div>
                        <div class="stat-desc">Live provider input delta (not sent)</div>
                    </div>
                    <div class="stat-card cyan">
                        <div class="stat-title">2. Provider Cache Economics</div>
                        <div class="stat-value" id="tok-cache-read">{self.tok_cached:,}</div>
                        <div class="stat-desc">Cached read tokens (P50 Hit: {self.tok_cache_hit:.1f}% — never summed with input reduction)</div>
                    </div>
                    <div class="stat-card purple">
                        <div class="stat-title">3. Output / Thinking Avoided</div>
                        <div class="stat-value" id="tok-output-avoided">{self.tok_out_avoided:,}</div>
                        <div class="stat-desc">Live output/thinking tokens saved</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-title">4. Avoided Disk I/O &amp; 5. Offline Est.</div>
                        <div class="stat-value" id="tok-disk-offline">{self.tok_disk_bytes:,} B</div>
                        <div class="stat-desc">Offline estimated tokens: {self.tok_offline_est:,} (provider_observed=false)</div>
                    </div>
                </div>
            </div>
        </section>

"""

    def catalog(self) -> str:
        return f"""        <section id="tab-gates" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-gates" tabindex="0" hidden>
            <div class="section-title">
                <span>🚦 {self.gates_total} DoD Quality Gates</span>
            </div>
            <div class="gates-container">
{self.static_gates_html}
            </div>
        </section>

        <section id="tab-skills" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-skills" tabindex="0" hidden>
            <div class="section-title">
                <span>📦 {self.skills_total} Standardized Modular QA Skills</span>
                <span class="meta" id="skills-filter-count" role="status" aria-live="polite">Showing {self.skills_total} skills</span>
            </div>
            <div class="filter-bar">
                <label class="sr-only" for="skills-search">Search skills</label>
                <input type="text" class="search-input" id="skills-search" aria-label="Search skills" placeholder="Search skills by name, domain, trigger..." oninput="filterSkills()">
                <label class="sr-only" for="skills-domain-select">Filter skills by domain</label>
                <select class="select-filter" id="skills-domain-select" aria-label="Filter skills by domain" onchange="filterSkills()">
                    <option value="ALL">All {self.domains_total} Domains</option>
                </select>
            </div>
            <div class="items-grid" id="skills-grid"></div>
        </section>

        <section id="tab-tools" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-tools" tabindex="0" hidden>
            <div class="section-title">
                <span>🛠️ {self.tools_total} Zero-Token Deterministic CLI Tools</span>
                <span class="meta" id="tools-filter-count" role="status" aria-live="polite">Showing {self.tools_total} tools</span>
            </div>
            <div class="filter-bar">
                <label class="sr-only" for="tools-search">Search tools</label>
                <input type="text" class="search-input" id="tools-search" aria-label="Search tools" placeholder="Search tools by command, category, role..." oninput="filterTools()">
                <label class="sr-only" for="tools-category-select">Filter tools by category</label>
                <select class="select-filter" id="tools-category-select" aria-label="Filter tools by category" onchange="filterTools()">
                    <option value="ALL">All Categories</option>
                </select>
            </div>
            <div class="items-grid" id="tools-grid"></div>
        </section>

"""

    def operations(self) -> str:
        return f"""        <section id="tab-alm" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-alm" tabindex="0" hidden>
            <div class="section-title">
                <span>🌐 Enterprise ALM &amp; TMS Synchronization (Jira / Xray / TestRail)</span>
            </div>
            <div class="grid-stats">
                <div class="stat-card cyan">
                    <div class="stat-title">Atlassian Jira / Xray</div>
                    <div class="stat-value" style="font-size: 20px;">Ready (Dry-Run)</div>
                    <div class="stat-desc">Project: AUTO | REST API v3 &amp; ADF Format</div>
                </div>
                <div class="stat-card purple">
                    <div class="stat-title">TestRail v2 Bridge</div>
                    <div class="stat-value" style="font-size: 20px;">Ready (Dry-Run)</div>
                    <div class="stat-desc">API v2 Run Mapping &amp; Execution Sync</div>
                </div>
            </div>
            <div class="panel">
                <h3 style="font-size: 16px; margin-bottom: 12px; color: #fff;">Simulate Autonomous Bug Filing (Dry-Run)</h3>
                <p style="font-size: 13px; color: var(--text-secondary); margin-bottom: 14px;">Test filing a defect report into Jira/Xray without affecting live instances.</p>
                <button type="button" class="btn btn-primary" onclick="simulateBugFiling()">⚡ Run Simulated Bug Filing</button>
                <div id="alm-sim-output" role="status" aria-live="polite" style="margin-top: 14px; font-family: monospace; font-size: 12px; background: rgba(0,0,0,0.5); padding: 12px; border-radius: 6px; display: none;"></div>
            </div>
        </section>

        <section id="tab-terminal" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-terminal" tabindex="0" hidden>
            <div class="section-title">
                <span>⚡ Interactive QA Mission Control</span>
                <span id="server-status-pill" role="status" aria-live="polite" class="badge-live" style="font-size: 12px; padding: 4px 10px;">Checking server...</span>
            </div>
            <div style="background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 10px; padding: 18px; margin-bottom: 20px;">
                <h4 style="font-size: 14px; color: var(--accent-blue); text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 12px;">🚦 Quality Gates &amp; Linters</h4>
                <div style="display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 18px;">
                    <button type="button" class="btn btn-primary action-btn" onclick="runServerCommand('verify')">▶ Run {self.gates_total} Quality Gates</button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('lint')">🔍 Run Infer Linter</button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('mutate')">🧬 Run Mutation Sentinel</button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('clean-pom')">📐 Check Clean POM</button>
                </div>
                <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                    <button type="button" class="btn action-btn" onclick="runServerCommand('doctor')">🩺 Run Environment Doctor</button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('analyze')">📊 Full Health &amp; AST Audit</button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('security')">🔒 Run Security Scanner</button>
                    <button type="button" id="cancel-job-btn" class="btn" style="display: none; border-color: #ef4444; color: #fca5a5;" onclick="cancelActiveJob()">Cancel Active Job</button>
                    <button type="button" class="btn" onclick="clearConsole()">🧹 Clear Console</button>
                </div>
            </div>
            <div class="console-box" id="console-output" role="log" aria-live="polite" aria-atomic="false" aria-label="Mission Control output">// Synapse Hub Interactive Mission Control Console
$ ready.</div>
        </section>

        <section id="tab-chat" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-chat" tabindex="0" hidden>
            <div class="panel">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px;">
                    <div>
                        <h2 style="font-size: 18px; color: #fff;">💬 Interactive QA Agent WebChat</h2>
                        <p style="color: var(--text-secondary); font-size: 13px;">Interactive QA command router for Mission Control tasks.</p>
                    </div>
                    <span class="badge-live" role="status"><span class="pulse-dot"></span> Agent Online</span>
                </div>
                <div id="chat-messages" role="log" aria-live="polite" aria-atomic="false" aria-label="QA Agent chat transcript" style="height: 360px; overflow-y: auto; background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 8px; padding: 16px; margin-bottom: 14px; font-family: monospace; font-size: 13px;">
                    <div style="color: var(--accent-cyan); margin-bottom: 8px;">[Synapse-QA] Ready. Ask me to run fast gates, check Clean POM, or run doctor diagnostics.</div>
                </div>
                <div style="display: flex; gap: 10px;">
                    <label class="sr-only" for="chat-input">QA agent chat request</label>
                    <input id="chat-input" type="text" aria-label="QA agent chat request" placeholder="Enter QA request (e.g., Run fast gates, check Clean POM)..." style="flex: 1; background: var(--bg-card); border: 1px solid var(--border-color); color: #fff; padding: 10px 14px; border-radius: 8px; font-size: 13px;" onkeydown="if(event.key==='Enter') sendChatMessage()">
                    <button type="button" class="btn btn-primary" onclick="sendChatMessage()">Send 🚀</button>
                </div>
            </div>
        </section>
    </main>

    <footer>
        <p>Synapse Hub v{self.version} is open-source software created by <strong>Thế Vị (@TeeVee98)</strong> under the MIT License.</p>
    </footer>

    <script>
        const data = {self.telemetry_json};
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
    return (
        "*,*::before,*::after{box-sizing:border-box}"
        "body{margin:0;font-family:system-ui,-apple-system,sans-serif;background:#0f172a;color:#e2e8f0;overflow-x:hidden}"
        "header,nav,main,footer{max-width:1120px;margin:0 auto;padding:12px 16px}"
        "header{border-bottom:1px solid #334155;display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;align-items:center}"
        "nav{display:flex;flex-wrap:wrap;gap:12px;border-bottom:1px solid #1e293b}"
        "a{color:#38bdf8;text-decoration:none}a:hover{text-decoration:underline}"
        ":focus-visible{outline:2px solid #38bdf8;outline-offset:2px}"
        ".banner{padding:10px 14px;border-radius:8px;margin-bottom:14px;font-size:14px}"
        ".banner-stale{background:#451a03;border:1px solid #f59e0b;color:#fde68a}"
        ".banner-fresh{background:#052e16;border:1px solid #22c55e;color:#bbf7d0}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-bottom:16px}"
        ".card{background:#1e293b;border:1px solid #334155;border-radius:8px;padding:12px;min-width:0}"
        ".card h3{margin:0 0 6px;font-size:12px;color:#94a3b8;text-transform:uppercase}"
        ".val{font-size:22px;font-weight:700;word-break:break-word}"
        ".sub{font-size:12px;color:#cbd5e1;margin-top:4px}"
        ".filters{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px;align-items:end}"
        ".filters label{display:flex;flex-direction:column;font-size:12px;color:#cbd5e1;gap:4px}"
        ".filters input,.filters select,.filters button{background:#0f172a;color:#e2e8f0;border:1px solid #475569;border-radius:6px;padding:6px 8px;font-size:13px}"
        ".filters button{background:#0284c7;border-color:#0284c7;color:#fff;cursor:pointer}"
        ".table-wrap{overflow-x:auto;max-width:100%}"
        "table{width:100%;border-collapse:collapse;font-size:13px}"
        "th,td{text-align:left;padding:8px;border-bottom:1px solid #334155;vertical-align:top;word-break:break-word}"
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
        ("Readiness", _escape(rel.get("state", "HOLD")), f"Watermark: {_escape(d.get('watermark', '0'))}"),
    ]
    return "".join(
        f'<div class="card"><h3>{_escape(title)}</h3><div class="val">{_escape(val)}</div><div class="sub">{_escape(sub)}</div></div>'
        for title, val, sub in cards
    )


def _build_runs_rows(d: Dict[str, Any], project: str, auth_query: str) -> str:
    runs = d.get("runs") or ()
    if not runs:
        return '<tr><td colspan="6">No runs match the current scope.</td></tr>'
    parts: List[str] = []
    for run in runs:
        rid = str(run.get("run_id", ""))
        href = _escape(_append_token(f"/projects/{project}/runs/{rid}", auth_query))
        parts.append(
            f'<tr><td><a href="{href}">{_escape(rid)}</a></td>'
            f'<td>{_escape(run.get("build", ""))}</td>'
            f'<td>{_escape(run.get("branch", ""))}</td>'
            f'<td>{_escape(run.get("engine", ""))}</td>'
            f'<td>{_escape(run.get("case_count", 0))} ({_escape(run.get("failed_count", 0))} failed)</td>'
            f'<td>{_escape(run.get("duration_ms", 0))} ms</td></tr>'
        )
    return "".join(parts)


def _build_case_rows(d: Dict[str, Any], project: str, auth_query: str) -> str:
    timelines = d.get("case_timelines") or ()
    if not timelines:
        return '<tr><td colspan="3">No case timelines available.</td></tr>'
    parts: List[str] = []
    for item in timelines:
        cid = str(item.get("case_id", ""))
        hist = item.get("history") or []
        latest = hist[-1] if hist else {}
        href = _escape(_append_token(f"/projects/{project}/cases/{cid}", auth_query))
        parts.append(
            f'<tr><td><a href="{href}">{_escape(cid)}</a></td>'
            f'<td>{_escape(latest.get("status", "unknown"))}</td>'
            f'<td>{len(hist)} run(s)</td></tr>'
        )
    return "".join(parts)


def _build_filter_form_html(base_url: str, filters: Dict[str, str], token_val: str) -> str:
    token_input = f'<input type="hidden" name="token" value="{_escape(token_val)}">' if token_val else ""
    cur_status = filters.get("status")
    opts = "".join(
        f'<option value="{st}"{" selected" if cur_status == st else ""}>{st}</option>'
        for st in ("passed", "failed", "skipped", "blocked")
    )
    b_val = _escape(filters.get("build", ""))
    br_val = _escape(filters.get("branch", ""))
    e_val = _escape(filters.get("engine", ""))
    return (
        f'<form class="filters" method="get" action="{_escape(base_url)}" aria-label="Filter quality runs">'
        f'{token_input}'
        f'<label for="filter-build">Build<input id="filter-build" name="build" value="{b_val}"></label>'
        f'<label for="filter-branch">Branch<input id="filter-branch" name="branch" value="{br_val}"></label>'
        f'<label for="filter-engine">Engine<input id="filter-engine" name="engine" value="{e_val}"></label>'
        f'<label for="filter-status">Status<select id="filter-status" name="status">'
        f'<option value="">All</option>{opts}</select></label>'
        f'<button type="submit">Apply Filters</button></form>'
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
    token_val = urllib.parse.parse_qs(auth_query).get("token", [""])[0] if auth_query else ""
    pg = d.get("pagination") or {"page": 1, "page_size": 50, "total_runs": 0}
    page, page_size, total_runs = int(pg.get("page", 1)), int(pg.get("page_size", 50)), int(pg.get("total_runs", 0))
    base_url = f"/projects/{urllib.parse.quote(project, safe='')}/overview"
    prev_link = f'<a href="{_escape(_append_token(f"{base_url}?page={page - 1}&page_size={page_size}", auth_query))}">Previous</a>' if page > 1 else ""
    next_link = f'<a href="{_escape(_append_token(f"{base_url}?page={page + 1}&page_size={page_size}", auth_query))}">Next</a>' if page * page_size < total_runs else ""
    issue_items = "".join(
        f'<li>{_escape(ref.get("issue_key", ""))} — {_escape(ref.get("decision") or "linked")}</li>'
        for ref in (d.get("issue_references") or ())
    ) or "<li>None linked.</li>"
    safe_json = json.dumps(d, ensure_ascii=True, default=str).replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    form_html = _build_filter_form_html(base_url, active_filters or {}, token_val)
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>Quality Command Center — {_escape(project)}</title><style>{_cc_css()}</style></head><body>'
        f'<header><div><h1 style="margin:0;font-size:20px">Quality Command Center</h1>'
        f'<div class="sub">Project: <strong>{_escape(project)}</strong> | Read-Only View | Watermark: {_escape(d.get("watermark", "0"))}</div></div>'
        f'<span class="sub">Synapse Hub · Thế Vị (@TeeVee98)</span></header>'
        f'<nav aria-label="Command Center navigation"><a href="{_escape(_append_token(base_url, auth_query))}">Overview</a>'
        f'<a href="#runs-section">Runs</a><a href="#cases-section">Cases</a><a href="#issues-section">Issues</a></nav>'
        f'<main role="main" data-api-base="{_escape(api_base)}">'
        f'<div class="{banner_cls}" role="status" aria-live="polite" data-stale="{stale_attr}">{banner_text}</div>'
        f'<section class="grid" aria-label="Reconciled metrics">{_build_kpi_html(d)}</section>{form_html}'
        f'<section id="runs-section"><h2>Runs ({total_runs})</h2><div class="table-wrap">'
        f'<table><thead><tr><th>Run</th><th>Build</th><th>Branch</th><th>Engine</th><th>Cases</th><th>Duration</th></tr></thead>'
        f'<tbody>{_build_runs_rows(d, project, auth_query)}</tbody></table></div>'
        f'<div class="pager">{prev_link}<span>Page {page}</span>{next_link}</div></section>'
        f'<section id="cases-section"><h2>Cases</h2><div class="table-wrap">'
        f'<table><thead><tr><th>Case</th><th>Latest Status</th><th>History</th></tr></thead>'
        f'<tbody>{_build_case_rows(d, project, auth_query)}</tbody></table></div></section>'
        f'<section id="issues-section"><h2>Issue References</h2><ul>{issue_items}</ul></section>'
        f'<script type="application/json" id="quality-view-data">{safe_json}</script>'
        f'</main><footer><div class="sub">Read-only projection — no write actions permitted.</div></footer></body></html>'
    )


def render_drilldown_html(kind: str, detail: Dict[str, Any], *, auth_query: str = "") -> str:
    """Render XSS-safe HTML deep-link view for one run or case."""
    import urllib.parse

    project = str(detail.get("project", ""))
    ov_href = _escape(_append_token(f"/projects/{urllib.parse.quote(project, safe='')}/overview", auth_query))
    if kind == "run":
        title = f"Run {detail.get('run_id', '')}"
        row_parts: List[str] = []
        for c in detail.get("cases") or ():
            cid = c.get("case_id", "")
            case_href = _escape(_append_token(f"/projects/{project}/cases/{cid}", auth_query))
            row_parts.append(
                f'<tr><td><a href="{case_href}">{_escape(cid)}</a></td><td>{_escape(c.get("name", ""))}</td>'
                f'<td>{_escape(c.get("status", ""))}</td><td>{_escape(c.get("duration_ms"))}</td></tr>'
            )
        rows = "".join(row_parts)
        body = (
            f'<h2>{_escape(title)}</h2>'
            f'<div class="sub">Build: {_escape(detail.get("build"))} | Branch: {_escape(detail.get("branch"))} | Engine: {_escape(detail.get("engine"))}</div>'
            f'<div class="table-wrap"><table><thead><tr><th>Case</th><th>Name</th><th>Status</th><th>Duration (ms)</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>'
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
                f'<td>{_escape(item.get("status", ""))}</td><td>{_escape(item.get("duration_ms"))}</td></tr>'
            )
        rows = "".join(row_parts)
        body = (
            f'<h2>{_escape(title)}</h2>'
            f'<div class="sub">Triage: {_escape(triage.get("effective_label", "none"))} | '
            f'Issues: {_escape(", ".join(detail.get("issue_keys") or ()) or "none")} | '
            f'Decisions: {_escape(", ".join(detail.get("decisions") or ()) or "none")}</div>'
            f'<div class="table-wrap"><table><thead><tr><th>Run</th><th>Build</th><th>Status</th><th>Duration (ms)</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>'
        )
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{_escape(title)} — {_escape(project)}</title><style>{_cc_css()}</style></head><body>'
        f'<header><div><h1 style="margin:0;font-size:20px">{_escape(title)}</h1>'
        f'<div class="sub">Project: {_escape(project)} | Watermark: {_escape(detail.get("watermark", "0"))}</div></div></header>'
        f'<nav aria-label="Breadcrumb"><a href="{ov_href}">Back to Overview</a></nav>'
        f'<main role="main">{body}</main></body></html>'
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

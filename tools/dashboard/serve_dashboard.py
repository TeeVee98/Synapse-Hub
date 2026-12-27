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
import base64
from functools import lru_cache
import gzip
import zlib
from pathlib import Path
from dataclasses import asdict, dataclass
import html as html_lib
import json
import os
import re
import subprocess
import time
import io
import sys
from typing import Any, Dict, List, Literal, Optional, Tuple

_CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_ROOT = os.path.dirname(_CURRENT_DIR)
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)

for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.dashboard import (
    PortalRoiPanelDTO,
    UnifiedExportOptionsDTO,
    collect_portal_roi_panel,
    render_portal_roi_tab,
    roi_panel_from_mapping,
)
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
    if val in ("SKIP", "SKIPPED", "N/A") or val.startswith("SKIPPED_"):
        return "SKIPPED"
    return "UNVERIFIED"


def _modified_time(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _load_verify_artifact(repo_root: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    candidates = (
        os.path.join(repo_root, "reports", "verify_all_report.json"),
        os.path.join(repo_root, "reports", "verify_all_ratchet.json"),
        os.path.join(repo_root, "reports", "verify_all.json"),
        os.path.join(repo_root, "reports", "quality_gates.json"),
    )
    for path in sorted(candidates, key=_modified_time, reverse=True):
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
            if not isinstance(item, dict):
                continue
            if item.get("gate") == gate_num:
                return item
            if "gate" not in item and re.fullmatch(rf"Gate {gate_num}: [^\r\n]+", str(item.get("name", ""))):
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
    artifact_commit = str(verify_data.get("commit") or verify_data.get("commit_sha") or verify_data.get("git_commit") or "") if verify_data else None

    records: List[HubGateStatusDTO] = []
    for gate_num, name, tier, default_detail, tool_name, cmd in _GATE_CATALOG:
        entry = _extract_gate_entry(verify_data, gate_num) if verify_data else None
        if entry is not None and verify_rel is not None:
            status = _normalize_gate_status(entry.get("status"))
            if status == "PASS" and (entry.get("passed", True) is not True or entry.get("non_blocking") is False):
                status = "UNVERIFIED"
            detail_val = entry.get("detail")
            detail = str(detail_val) if isinstance(detail_val, str) and detail_val.strip() else default_detail
            if entry.get("status") == "HEURISTIC_PASS":
                detail = f"HEURISTIC_PASS · {detail}"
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


_GATE_VI: Dict[int, Tuple[str, str]] = {
    1: ("Chuẩn UTF-8 không BOM", "Kiểm tra file mã nguồn lưu đúng UTF-8 không có ký tự BOM"),
    2: ("Không gắn cứng đường dẫn máy", "Bắt các đường dẫn tuyệt đối kiểu máy cá nhân trong source code"),
    3: ("Chuẩn Clean POM (tách riêng locator)", "Đảm bảo locator nằm gọn trong Page Class, không viết tràn lan trong test"),
    4: ("Tài liệu khớp với code", "Kiểm tra tên hàm và link Markdown trong tài liệu không bị lệch với AST"),
    5: ("Chặn file tạm và rác build", "Phát hiện file tạm, dump hoặc cache không được phép commit"),
    6: ("Bảo mật mật khẩu & token", "Quét source code để chặn mật khẩu, khóa và token ghi thẳng dạng rõ"),
    7: ("Quét lỗi tĩnh & test pass ảo", "Bắt test không có assert, nuốt ngoại lệ và hard sleep"),
    8: ("Đo độ chặt của assert", "Kiểm tra khả năng bắt lỗi thật của bộ test (ngưỡng >= 80%)"),
    9: ("Chống trùng mô tả kỹ năng", "Kiểm tra danh mục skill khớp lockfile và không bị trùng nội dung (cosine < 0.75)"),
    10: ("Cổng SLA hiệu năng", "Kiểm tra P95 <= 500ms và tỷ lệ lỗi <= 1.0% từ file JTL/perf thực tế"),
    11: ("Kiến trúc giảm token 15 tầng", "Kiểm tra các tầng giảm token đang chạy và tách riêng tầng mô phỏng"),
}
_TIER_VI: Dict[str, str] = {
    "DETERMINISTIC": "Xác định",
    "HEURISTIC_OR_LIVE": "Phân tích tĩnh / Chạy thật",
    "ARTIFACT_DEPENDENT": "Theo file kết quả",
    "MIXED_SIMULATION": "Đo thật & mô phỏng",
}
_STATUS_VI: Dict[str, str] = {
    "PASS": "ĐẠT",
    "FAIL": "LỖI",
    "SKIPPED": "BỎ QUA",
    "UNVERIFIED": "CHƯA XÁC MINH",
    "LIVE_ARTIFACT": "Dữ liệu thực tế",
    "PARTIAL_ARTIFACT": "Dữ liệu một phần",
    "PROVIDER_OBSERVED": "Nhà cung cấp ghi nhận",
    "OFFLINE_ESTIMATE": "Ước tính ngoại tuyến",
}
_ALLOWED_CAPS_ACRONYMS = frozenset({
    "QA", "AST", "CLI", "API", "MCP", "OWASP", "RAG", "LLM", "POM", "RBT", "RTM",
    "SLA", "VCR", "WCAG", "VPAT", "HAR", "BPE", "HUD", "W3C", "APM", "ALM", "TMS",
    "ISO", "NIST", "RMF", "BFCL", "ACI", "JSON", "XML", "CSV", "HTML", "CSS", "YAML",
    "SQL", "JWT", "KRE", "E2E", "BDD", "DAG", "FSM", "HMAC", "SBOM", "SARIF", "CVE",
    "CVSS", "ASVS", "DAST", "CDC", "ROI", "KPI", "MTTR", "FPR", "LSP", "TOON", "DSL",
    "UTF", "BOM", "NPM", "PID", "URL", "HTTP", "HTTPS", "GRPC", "TLS", "XSS", "IDOR",
    "BOLA", "RBAC", "PDF", "DOCX", "XLSX", "STT", "VAD", "TCC", "JXA", "RFC", "SSE",
    "ADR", "DOD", "PCI", "GDPR", "HIPAA", "SOC2", "TMMI", "MASVS", "SPDX", "LAM",
    "WAL", "TPE", "RCA", "CLDR", "L10N", "I18N", "FTS5", "ADF", "JTL",
})


def _normalize_caps_word(match: re.Match[str]) -> str:
    word = match.group(0)
    if word in _ALLOWED_CAPS_ACRONYMS:
        return word
    return word[0] + word[1:].lower()


def _clean_tool_description(raw_desc: str) -> str:
    cleaned = re.sub(r"^tools/[^\s]+\.py\s*[—-]\s*", "", raw_desc.strip())
    cleaned = re.sub(r"\b[A-Z]{4,}\b", _normalize_caps_word, cleaned)
    return cleaned or raw_desc.strip() or "Deterministic CLI Tool"


def _tool_kind(tools_root: str, filename: str) -> str:
    """Identify source modules without executing any catalog command."""
    if not re.fullmatch(r"tools/(?:[\w-]+/)*[\w-]+\.py", filename):
        return "unknown"
    path = os.path.realpath(os.path.join(tools_root, filename[6:]))
    if not path.startswith(os.path.realpath(tools_root) + os.sep):
        return "unknown"
    try:
        with open(path, encoding="utf-8") as source:
            return "cli" if "__main__" in source.read() else "module"
    except (OSError, UnicodeError):
        return "unknown"


def _collect_tools_catalog(tools_root: str) -> Dict[str, Any]:
    catalog_data = _read_json_file(os.path.join(tools_root, "TOOL_CATALOG.json"))
    all_tools: List[Dict[str, Any]] = []
    schema = _read_json_file(os.path.join(tools_root, "tools_schema.json")) or {}
    tools = schema.get("tools", {})
    options = {v["path"]: list(v["args"]) for v in tools.values()
               if isinstance(v, dict) and isinstance(v.get("path"), str) and isinstance(v.get("args"), dict)
               } if isinstance(tools, dict) else {}
    seen_cmds = set()
    cats: Dict[str, int] = {}
    if catalog_data is not None and isinstance(catalog_data.get("tools"), list):
        for entry in catalog_data["tools"]:
            if not isinstance(entry, dict):
                continue
            cmd = str(entry.get("command") or "").strip()
            rel_file = str(entry.get("file") or "").strip()
            if not cmd or cmd in seen_cmds:
                continue
            seen_cmds.add(cmd)
            category = str(entry.get("category") or "Core Orchestration & Platform").strip()
            cats[category] = cats.get(category, 0) + 1
            all_tools.append({
                "command": cmd,
                "kind": _tool_kind(tools_root, rel_file),
                "options": options.get(rel_file, []),
                "name": os.path.basename(rel_file or cmd.split()[-1]),
                "category": category,
                "role": str(entry.get("owner_role") or "orchestrator"),
                "description": _clean_tool_description(str(entry.get("description") or "")),
            })
        return {"total": len(all_tools), "categories": cats, "list": all_tools}

    tools_data = _read_json_file(os.path.join(tools_root, "TOOL_INDEX.json"))
    if tools_data is None:
        return {"total": 0, "categories": {}, "list": []}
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
                "description": _clean_tool_description(str(desc)),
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


@lru_cache(maxsize=4)
def _revision_roi(root: str, revision: str, hour: int) -> PortalRoiPanelDTO:
    """Only the committed Git analysis is reusable. Bound the rolling date window."""
    return collect_portal_roi_panel(root)


def _live_roi(root: str) -> PortalRoiPanelDTO:
    try:
        revision = subprocess.check_output(
            ["git", "rev-parse", "--verify", "HEAD"], cwd=root, text=True,
            stderr=subprocess.DEVNULL, timeout=2,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return collect_portal_roi_panel(root)
    return _revision_roi(root, revision, int(time.time() // 3600))


def portal_roi_payload(root: str) -> Dict[str, Any]:
    """Compute Git evidence independently of the first HTML response."""
    panel = _live_roi(root)
    summary = asdict(panel)
    for key in ("weekly_trend", "examples", "window_days"):
        summary.pop(key)
    return {"summary": summary, "html": render_portal_roi_tab(panel)}


def _catalog_telemetry(root: str) -> Dict[str, Any]:
    tools_root = os.path.join(root, "tools")

    version = resolve_hub_version(root)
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
    return telemetry


def collect_hub_telemetry(repo_root: Optional[str] = None, *, include_roi: bool = True) -> Dict[str, Any]:
    """Collect operational metrics, catalogs, and 11 quality gates with explicit artifact provenance."""
    root = os.path.abspath(repo_root) if repo_root else _REPO_ROOT
    provenance_sources: List[str] = []
    latest_timestamp: Optional[str] = None
    latest_commit: Optional[str] = None

    telemetry = _catalog_telemetry(root)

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
    pytest_source = "reports/pytest_summary.json"
    verified, source = _load_verify_artifact(root)
    metrics = (verified or {}).get("pytest_metrics")
    if isinstance(metrics, dict) and source and (
        not pytest_data or _modified_time(os.path.join(root, source)) >= _modified_time(pytest_summary_path)
    ):
        totals = [metrics.get(k, 0) for k in ("passed", "failed", "errors", "skipped")]
        if "passed" in metrics and all(type(v) is int and v >= 0 for v in totals):
            passed, failed, errors, skipped = totals
            pytest_source = source
            pytest_data = {"total_passed": passed, "total_failed": failed + errors, "total_skipped": skipped,
                           "duration_sec": metrics.get("duration_seconds"), "generated_at": (verified or {}).get("timestamp")}

    if pytest_data is not None and isinstance(pytest_data.get("total_passed"), int):
        telemetry["test_suite_summary"]["total_passed"] = int(pytest_data["total_passed"])
        telemetry["test_suite_summary"]["total_skipped"] = int(pytest_data.get("total_skipped", 0))
        telemetry["test_suite_summary"]["total_failed"] = int(pytest_data.get("total_failed", 0))
        if isinstance(pytest_data.get("duration_sec"), (int, float)):
            telemetry["test_suite_summary"]["duration_sec"] = float(pytest_data["duration_sec"])
        telemetry["test_suite_summary"]["status"] = "LIVE_ARTIFACT"
        provenance_sources.append(pytest_source)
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

    if include_roi:
        panel = asdict(_live_roi(root))
        telemetry["roi_evidence"] = {key: panel.pop(key) for key in ("weekly_trend", "examples", "window_days")}
        telemetry["roi_summary"] = panel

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

def _hub_wallpaper(svg: str, mode: str) -> str:
    """Center the Hub emblem in the shared orbit without changing the IDE artwork."""
    # The two logo groups and their connecting paths follow the orbit in both assets.
    backdrop, separator, marks = svg.partition('<ellipse cx="-132" cy="-30"')
    _, emblem, tail = marks.partition('<g id="synapse-mark"')
    if not separator or not emblem:
        raise ValueError("Unrecognized home artwork")
    backdrop = backdrop.replace("Synapse Hub × Antigravity", "Synapse Hub").replace(
        "Antigravity silhouette from Google Antigravity IDE. ", ""
    )
    backdrop = re.sub(r"#antigravity-mark[^{}]*[{][^{}]*[}]", "", backdrop)
    surface = "#0b162b" if mode == "dark" else "#f6f9fd"
    center = (
        '<g id="hub-emblem" transform="translate(0 0)">'
        '<circle r="106" fill="url(#c)" opacity=".24"/>'
        f'<circle r="69" fill="{surface}" stroke="url(#synapseGrad)" stroke-width="1.6"/>'
        '<circle r="63" fill="url(#c)" opacity=".12"/>'
    )
    return (backdrop + center + emblem + tail).replace(" infinite", " 1")


@lru_cache(maxsize=2)
def _home_art(mode: str) -> str:
    """Bundle New Chat artwork offline and stop repeating its idle animations."""
    path = Path(_REPO_ROOT) / "assets" / "theme" / f"verify-{mode}.svg"
    try:
        if path.is_file():
            svg = path.read_text(encoding="utf-8")
        else:
            bundle = _read_json_file(str(path.with_name("theme-bundle.json"))) or {}
            images = bundle.get("portalHomeGzip")
            encoded = images.get(mode) if isinstance(images, dict) else None
            if not isinstance(encoded, str) or len(encoded) > 256_000:
                return "none"
            with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(encoded, validate=True))) as stream:
                raw = stream.read(512_001)
            if len(raw) > 512_000:
                return "none"
            svg = raw.decode("utf-8")
        svg = _hub_wallpaper(svg, mode)
    except (OSError, EOFError, ValueError, zlib.error):
        return "none"
    return "url(data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode("ascii") + ")"


def _neural_palette() -> str:
    """Use the same packaged seeds as the Antigravity theme, including offline builds."""
    bundle = _read_json_file(os.path.join(_REPO_ROOT, "assets", "theme", "theme-bundle.json")) or {}
    mapping = {"bg": "background", "panel": "sidebar", "rail": "sidebarStrong", "card": "card",
               "text": "foreground", "brand": "primary", "on-brand": "primaryForeground", "code": "codeForeground",
               "pass": "success", "fail": "error", "warn": "warning", "active": "link", "glow": "homeGlow",
               "composer": "cardStrong", "stroke": "cardBorder", "ring": "cardBorderStrong",
               "divider": "border", "focus": "borderStrong"}
    rules = []
    for mode in ("dark", "light"):
        theme = bundle.get("themes", {}).get(f"themes/synapse-neural-qa-{mode}.json", {})
        colors = theme.get("seeds", {})
        syntax = theme.get("syntax", {})
        colors = {**colors, "ai": syntax.get("keyword"), "muted": syntax.get("punctuation")}
        mapping.update({"ai": "ai", "muted": "muted"})
        declarations = "".join(f"--hub-{token}:{colors[key]};" for token, key in mapping.items()
                               if re.fullmatch(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?", str(colors.get(key, ""))))
        rules.append(f'html[data-theme="{mode}"]{{color-scheme:{mode};--hub-home:{_home_art(mode)};{declarations}}}')
    return "\n".join(rules)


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
        .pulse-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--accent-success); }
        .meta { color: var(--text-secondary); font-size: 13px; margin-top: 2px; }
        .header-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
        .btn { background: var(--bg-card); color: var(--text-primary); border: 1px solid var(--border-color); padding: 8px 16px; border-radius: var(--hub-control); font-size: 13px; font-weight: 600; cursor: pointer; transition: all 0.2s ease; display: inline-flex; align-items: center; gap: 6px; }
        .btn:hover { background: var(--bg-card-hover); border-color: var(--accent-cyan); transform: translateY(-1px); }
        .btn:disabled { opacity: 0.5; cursor: not-allowed; transform: none; }
        .btn-primary { background: var(--accent-cyan); border-color: var(--accent-cyan); color: var(--hub-on-brand); }
        .btn-primary:hover { background: var(--hub-code); border-color: var(--hub-code); }
        .btn-success { background: rgba(100, 229, 154, 0.16); border-color: var(--accent-success); color: var(--accent-success); }

        .tabs-nav { display: flex; gap: 2px; border-bottom: 1px solid var(--border-color); margin-bottom: 24px; overflow-x: auto; padding-bottom: 2px; scrollbar-width: thin; scrollbar-color: var(--hub-line) transparent; }
        .tabs-nav::-webkit-scrollbar { height: 6px; }
        .tabs-nav::-webkit-scrollbar-track { background: var(--hub-rail); }
        .tabs-nav::-webkit-scrollbar-thumb { background: var(--hub-line); border-radius: 999px; }
        .tab-btn { background: transparent; color: var(--text-secondary); border: none; padding: 10px 12px; border-radius: 8px 8px 0 0; font-size: 13px; font-weight: 600; cursor: pointer; border-bottom: 2px solid transparent; transition: all 0.2s; white-space: nowrap; display: flex; align-items: center; gap: 6px; }
        .tab-btn:hover { color: var(--text-primary); background: rgba(145, 178, 218, 0.08); }
        .tab-btn.active { color: var(--accent-cyan); border-bottom-color: var(--accent-cyan); background: rgba(81, 240, 206, 0.10); }
        @media (max-width: 820px) { .tabs-nav { flex-wrap: wrap; overflow-x: visible; } }
        .tab-content { display: none; }
        .tab-content.active { display: block; }

        .grid-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; margin-bottom: 28px; }
        .roi-grid { grid-template-columns: repeat(auto-fit, minmax(168px, 1fr)); margin-bottom: 0; }
        .stat-card { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: var(--hub-radius); padding: 18px; position: relative; overflow: hidden; }
        .stat-card::before { content: ""; position: absolute; top: 0; left: 0; right: 0; height: 3px; background: var(--accent-blue); }
        .stat-card.success::before { background: var(--accent-success); }
        .stat-card.purple::before { background: var(--accent-purple); }
        .stat-card.cyan::before { background: var(--accent-cyan); }
        .stat-title { font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; color: var(--text-secondary); margin-bottom: 6px; }
        .stat-value { font-size: 28px; font-weight: 700; color: var(--hub-text); }
        .stat-value.purple { color: var(--accent-purple); }
        .stat-desc { font-size: 13px; color: var(--text-secondary); margin-top: 4px; }

        .section-title { font-size: 18px; font-weight: 600; margin-bottom: 16px; display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
        .panel { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: var(--hub-radius); padding: 22px; margin-bottom: 24px; }
        .panel-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 14px; flex-wrap: wrap; }
        .panel-title { font-size: 19px; color: var(--hub-text); margin-bottom: 6px; display: flex; align-items: center; gap: 8px; }
        .panel-subhead { font-size: 16px; color: var(--hub-text); margin-bottom: 10px; }
        .panel-subtitle { color: var(--text-secondary); font-size: 13px; max-width: 900px; line-height: 1.6; }
        .provenance-list { font-size: 13px; color: var(--text-secondary); line-height: 1.8; }
        .cta-banner { display: flex; justify-content: space-between; align-items: center; gap: 14px; flex-wrap: wrap; margin-top: 18px; padding: 14px 16px; border-radius: 10px; background: var(--hub-warn-bg); border: 1px solid rgba(255, 209, 107, 0.45); font-size: 13px; color: var(--hub-text); }
        .feature-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin-top: 16px; }
        @media (max-width: 680px) { .feature-grid { grid-template-columns: 1fr; } }
        .feature-card { background: var(--bg-card); border: 1px solid rgba(128, 185, 191, 0.34); border-radius: 10px; padding: 18px; display: flex; flex-direction: column; justify-content: space-between; }
        .feature-card button { display:flex; align-items:center; gap:8px; color:inherit; font:inherit; text-align:left; background:none; border:none; cursor:pointer; padding:0; width: 100%; }
        .feature-card button::after { content:"→"; margin-left: auto; }
        .feature-card button:hover span { text-decoration:underline; text-underline-offset:3px; }
        .feature-card h3 { color: var(--accent-cyan); font-size: 15px; margin-bottom: 8px; display: flex; align-items: center; gap: 8px; }
        .feature-card p { font-size: 13px; color: var(--text-secondary); line-height: 1.6; }

        .gates-container { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(320px, 100%), 1fr)); gap: 14px; margin-bottom: 32px; }
        .gate-card { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 10px; padding: 16px; transition: transform 0.15s ease, border-color 0.15s ease; }
        .gate-card:hover { border-color: var(--accent-cyan); }
        .gate-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; gap: 8px; }
        .gate-num { font-size: 12px; font-weight: 700; color: var(--accent-blue); letter-spacing: 0.5px; }
        .gate-status { font-size: 12px; font-weight: 700; padding: 2px 8px; border-radius: 6px; background: rgba(100, 229, 154, 0.16); color: var(--accent-success); border: 1px solid var(--accent-success); white-space: nowrap; }
        .gate-status-unverified { background: rgba(255, 209, 107, 0.16); color: var(--accent-warning); border-color: var(--accent-warning); }
        .gate-name { font-size: 15px; font-weight: 600; color: var(--hub-text); margin-bottom: 6px; }
        .gate-detail { font-size: 13px; color: var(--text-secondary); margin-bottom: 8px; }
        .gate-detail.small { font-size: 12px; }
        .gate-cmd-box { background: var(--hub-rail); border: 1px solid rgba(145, 178, 218, 0.22); border-radius: 6px; padding: 6px 10px; font-family: monospace; font-size: 12px; color: var(--hub-code); overflow-x: auto; display: flex; justify-content: space-between; align-items: center; gap: 8px; }

        .filter-bar { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
        .search-input { background: var(--bg-secondary); border: 1px solid var(--border-color); color: var(--hub-text); padding: 8px 14px; border-radius: var(--hub-control); font-size: 13px; min-width: 260px; flex: 1; }
        .select-filter { background: var(--bg-secondary); border: 1px solid var(--border-color); color: var(--hub-text); padding: 8px 14px; border-radius: var(--hub-control); font-size: 13px; cursor: pointer; }
        .items-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(340px, 100%), 1fr)); gap: 14px; }
        .item-card { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 10px; padding: 16px; display: flex; flex-direction: column; justify-content: space-between; }
        .item-card:hover { border-color: var(--accent-cyan); }
        .item-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px; gap: 10px; }
        .item-title { font-size: 15px; font-weight: 600; color: var(--hub-text); overflow-wrap: anywhere; }
        .item-badge { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: rgba(132, 196, 255, 0.14); color: var(--accent-blue); border: 1px solid rgba(132, 196, 255, 0.55); white-space: nowrap; flex-shrink: 0; }
        .item-desc { font-size: 13px; color: var(--text-secondary); margin-bottom: 12px; flex: 1; line-height: 1.55; }
        .item-cmd { background: var(--hub-rail); border: 1px solid rgba(145, 178, 218, 0.22); border-radius: 6px; padding: 6px 10px; font-family: monospace; font-size: 12px; color: var(--hub-code); display: flex; justify-content: space-between; align-items: center; gap: 8px; overflow-x: auto; }
        .copy-btn { background: var(--hub-card); border: 1px solid var(--hub-line); border-radius: 6px; color: var(--hub-text); cursor: pointer; font-size: 11px; font-weight: 600; padding: 3px 8px; white-space: nowrap; flex-shrink: 0; }
        .copy-btn:hover { border-color: var(--accent-cyan); color: var(--accent-cyan); }

        .action-row { display: flex; gap: 10px; flex-wrap: wrap; }
        .action-row.spaced { margin-bottom: 12px; }
        .action-heading { font-size: 13px; color: var(--accent-blue); text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 12px; display: flex; align-items: center; gap: 6px; }
        .btn-cancel { display: none; border-color: var(--accent-danger); color: var(--accent-danger); }
        .status-pill-sm { font-size: 12px; padding: 4px 10px; }
        .console-box { background: var(--hub-rail); border: 1px solid var(--border-color); border-radius: 10px; padding: 16px; font-family: monospace; font-size: 12px; color: var(--hub-text); min-height: 260px; max-height: 460px; overflow-y: auto; white-space: pre-wrap; line-height: 1.6; }
        .log-line.line-pass { color: var(--hub-pass); }
        .log-line.line-fail { color: var(--hub-fail); }
        .log-line.line-warn { color: var(--hub-warn); }
        .log-line.line-info { color: var(--hub-muted); }
        .alm-preview { margin-top: 10px; padding: 12px; border-radius: 8px; background: var(--hub-rail); border: 1px solid var(--hub-line); font-family: monospace; font-size: 12px; color: var(--hub-code); white-space: pre-wrap; display: none; }
        .chat-box { height: 340px; overflow-y: auto; background: var(--hub-rail); border: 1px solid var(--border-color); border-radius: var(--hub-control); padding: 14px; margin-bottom: 14px; font-family: var(--hub-sans); font-size: 13px; display: flex; flex-direction: column; gap: 10px; }
        .chat-msg-user { align-self: flex-end; max-width: 82%; background: rgba(81, 240, 206, 0.14); border: 1px solid rgba(81, 240, 206, 0.45); color: var(--hub-text); padding: 8px 12px; border-radius: 10px; white-space: pre-wrap; }
        .chat-msg-agent { align-self: flex-start; max-width: 88%; background: var(--hub-card); border: 1px solid var(--hub-line); color: var(--hub-text); padding: 8px 12px; border-radius: 10px; white-space: pre-wrap; line-height: 1.55; }
        .chat-input-row { display: flex; gap: 10px; }
        .chat-input { flex: 1; background: var(--bg-card); border: 1px solid var(--border-color); color: var(--hub-text); padding: 10px 14px; border-radius: var(--hub-control); font-size: 13px; }
        .empty-state { grid-column: 1 / -1; padding: 28px 18px; text-align: center; color: var(--text-secondary); background: var(--bg-secondary); border: 1px dashed var(--border-color); border-radius: 10px; font-size: 13px; }
        .chat-jump-btn { margin-top: 8px; padding: 5px 10px; font-size: 12px; }
        .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
        button:focus-visible, input:focus-visible, select:focus-visible, [tabindex]:focus-visible { outline: 2px solid var(--accent-cyan); outline-offset: 2px; }
        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; transition-duration: 0.01ms !important; scroll-behavior: auto !important; }
        }
        footer { margin-top: 40px; text-align: center; color: var(--text-muted); font-size: 13px; border-top: 1px solid var(--border-color); padding-top: 20px; }
        .tab-btn {padding:10px 12px;gap:6px}
        .tab-btn svg,.btn svg {width:16px;height:16px;flex:none}
        .feature-card h3 svg {margin-right:4px}
        .feature-card h3 {font-weight:600}
        .items-grid .item-desc {line-height:1.55}
        .section-title {letter-spacing:-.01em}
        """, view_locale.PAGE_STYLE, """
        /* neural:palette */
        html[data-theme="light"] {
            --hub-line:#BBCDE2; --hub-border:#758BA5;
            --hub-pass-bg:#D8F4E5; --hub-fail-bg:#FBE5EA; --hub-warn-bg:#FFF3CF;
        }
        body {--side:218px; padding:0; background:var(--hub-bg); overflow-wrap:anywhere}
        [hidden]{display:none!important}
        .header {height:68px;margin:0;padding:0 24px;background:var(--hub-rail);position:sticky;top:0;z-index:5;flex-wrap:nowrap}
        .title-group {gap:10px;flex-wrap:nowrap}
        .title-group h1 {font-size:19px;letter-spacing:-.4px;white-space:nowrap}
        .header-actions {gap:8px;flex-wrap:nowrap}
        .header-actions .btn,#collapse {padding:7px 12px;min-height:36px}
        #collapse {border:0;background:transparent;color:var(--hub-muted);margin-left:4px}
        .compact #collapse svg {transform:rotate(180deg)}
        .badge-fail {color:var(--hub-fail)}
        .connected {color:var(--hub-pass)}
        .connected::before {content:"";display:inline-block;background:currentColor;border-radius:50%;width:7px;height:7px;margin-right:7px}
        #connection {margin-right:10px}
        .menu {position:relative}
        .menu>div {position:absolute;top:calc(100% + 8px);right:0;padding:8px;background:var(--hub-panel);border:1px solid var(--hub-line);border-radius:10px;display:grid;gap:6px;min-width:160px}
        summary {cursor:pointer}
        dialog {margin:auto;width:min(530px,94vw);max-height:88vh;overflow:auto;background:var(--hub-panel);color:var(--hub-text);border:1px solid var(--hub-border);border-radius:16px;padding:24px}
        dialog::backdrop {background:#03091399}
        #preview {background:var(--hub-rail);padding:12px 18px;border-radius:10px;max-height:45vh;overflow:auto;font-size:14px}
        #preview h3 {color:var(--hub-brand);margin:8px 0 4px}
        dialog .action-row {margin-top:16px}
        #export-choices {margin-bottom:12px}
        .mobile-nav {display:none}
        .tabs-nav {position:fixed;top:68px;left:0;bottom:0;width:var(--side);padding:22px 12px;margin:0;display:flex;flex-direction:column;flex-wrap:nowrap;gap:5px;background:var(--hub-rail);border:0;border-right:1px solid var(--hub-line);overflow:auto;z-index:4}
        .tab-btn {border:0;border-radius:9px;gap:8px;min-height:44px;font-size:14px;padding:10px 14px}
        .tab-btn svg {width:18px;height:18px;margin-right:3px}
        .tab-btn.active,.mobile-nav [aria-pressed=true] {background:color-mix(in srgb,var(--hub-brand) 12%,transparent);color:var(--hub-brand)}
        #tab-btn-skills,#tab-btn-terminal {margin-top:18px}
        main,footer {margin-left:var(--side);padding:28px clamp(22px,3.5vw,60px)}
        main>section {max-width:1340px;margin:0 auto;scroll-margin-top:85px}
        footer {margin-top:16px;border:0;padding-top:8px}
        .section-title {font-size:21px;letter-spacing:-.4px}
        .panel {border:0}
        .hero {border:1px solid var(--hub-line)}
        .eyebrow {display:flex;gap:8px;align-items:center;font-size:13px;color:var(--hub-muted);font-weight:600}
        .eyebrow::before {content:"";width:8px;height:8px;border-radius:50%;background:var(--state,var(--hub-muted))}
        [data-status=FAILED],.gate-card[data-state=FAIL] {--state:var(--hub-fail)}
        [data-status=PASSED] {--state:var(--hub-pass)}
        [data-status=RUNNING] {--state:var(--hub-active)}
        [data-status=CANCELLED],[data-status=UNKNOWN] {--state:var(--hub-warn)}
        .job-summary h2 {font-size:clamp(24px,2.4vw,34px);line-height:1.2;letter-spacing:-.65px;margin:10px 0 8px;color:var(--state,var(--hub-text))}
        .job-summary p,.job-summary code,.item-card details,.trend,.log-tools {font-size:14px;color:var(--hub-muted)}
        .job-summary code {display:block;margin-top:6px;color:var(--hub-code)}
        .overview-strip {display:grid;grid-template-columns:1.65fr 1fr 1fr;border-block:1px solid var(--hub-line);margin-bottom:24px}
        .overview-strip>div {padding:18px 10px 18px 0;font-size:13px;color:var(--hub-muted)}
        .overview-strip strong {display:block;font-size:17px;margin-top:6px;color:var(--hub-text)}
        .feature-grid {grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
        @media(max-width:1020px){.feature-grid {grid-template-columns:repeat(2,minmax(0,1fr))}}
        @media(max-width:580px){.feature-grid {grid-template-columns:1fr}}
        main:has(:is(#tab-welcome,#tab-chat).active) {padding-top:0}
        :is(#tab-welcome,#tab-chat) {position:relative;isolation:isolate}
        :is(#tab-welcome,#tab-chat)::before {content:"";position:absolute;pointer-events:none;z-index:-1;
            inset:0 calc(-1 * clamp(22px,3.5vw,60px)) auto;aspect-ratio:16/9;
            background:var(--hub-home,none) center top/100% 100% no-repeat;
            mask-image:linear-gradient(black 53%,transparent 92%)}
        :is(#tab-welcome,#tab-chat).active {padding-top:clamp(142px,23%,350px)}
        .composer {width:min(72%,720px);margin:0 auto 28px;padding:12px 14px;display:grid;
            grid-template-columns:minmax(0,1fr) auto;gap:8px;align-items:center;
            background:var(--hub-composer,var(--hub-card));border:1px solid var(--hub-stroke,var(--hub-border));
            border-radius:22px;box-shadow:0 8px 36px #05152c12}
        .composer:focus-within {border-color:var(--hub-brand);box-shadow:0 0 0 3px var(--hub-glow)}
        .composer input {width:100%;font-size:16px;background:transparent;border:0;outline:0;padding:10px 6px}
        .composer .btn-primary {border-radius:18px;min-height:38px}
        .composer .meta {grid-column:1/-1;display:flex;justify-content:space-between;align-items:center;gap:6px;padding:0 6px}
        .composer .meta b {color:var(--hub-brand);font-weight:600}
        .panel.hero {display:flex;align-items:center;gap:12px;justify-content:space-between;
            padding:18px 24px;flex-wrap:wrap;border-radius:16px;
            background:color-mix(in srgb,var(--hub-panel) 94%,transparent)}
        .hero .job-summary h2 {font-size:22px;margin:3px 0}
        .hero .action-row {margin:0}
        #tab-chat .panel {max-width:760px;margin:auto;background:transparent;padding:0}
        #tab-chat .composer {width:100%;max-width:none;margin-bottom:14px}
        #tab-chat .chat-box {background:transparent;border:0;padding:0;font-size:15px}
        #tab-chat .chat-box:empty {height:1px;min-height:1px;margin:0}
        #tab-chat:has(.chat-box:not(:empty)) {padding-top:28px}
        #tab-chat:has(.chat-box:not(:empty))::before {opacity:.12}
        #tab-chat .suggestions {justify-content:center;gap:8px}
        #tab-chat .suggestions button {border-radius:18px;font-weight:500}
        .chat-msg-user {background:var(--hub-panel);border-color:var(--hub-ring)}
        #tab-chat .chat-msg-agent {border-color:var(--hub-stroke)}
        #tab-chat .chat-box>* {flex-shrink:0}
        #tab-chat .chat-jump-btn {align-self:flex-start;white-space:normal;text-align:left}
        @media(max-width:760px){
            :is(#tab-welcome,#tab-chat)::before {inset:0 -16px auto;width:calc(100% + 32px);aspect-ratio:auto;height:max(228px,56.25vw);background-size:cover}
            :is(#tab-welcome,#tab-chat).active {padding-top:clamp(104px,23vw,185px)}
            .panel.hero {padding:16px}
            .hero .action-row {gap:6px}
            .composer {width:100%;padding:9px;margin-bottom:18px;gap:3px;border-radius:18px}
            .composer .meta {font-size:12px}
            .composer .meta span {text-align:right}
            .composer .btn-primary {padding:8px 10px}
        }
        @media print {:is(#tab-welcome,#tab-chat)::before,.composer {display:none!important}:is(#tab-welcome,#tab-chat).active {padding-top:0}}
        @media(max-width:760px){#tab-chat .chat-box {height:clamp(195px,31vh,300px)}}
        .feature-card {background:var(--hub-panel);border:1px solid transparent;justify-content:flex-start;position:relative}
        .feature-card:focus-within,.feature-card:hover {border-color:var(--hub-brand)}
        .feature-card button::before {content:"";position:absolute;inset:0}
        .feature-card h3 {color:var(--hub-text);font-size:16px}
        .feature-card svg,.feature-card button::after {color:var(--hub-brand)}
        .feature-card p,.panel-subtitle,.item-desc {font-size:14px}
        .gates-container {display:block;margin-top:14px}
        .gate-card {padding:0 16px;border:0;border-radius:0;border-bottom:1px solid var(--hub-line)}
        .gate-card summary {display:flex;align-items:center;gap:16px;padding:14px 0}
        .gate-card summary::after {content:"+";color:var(--hub-muted)}
        .gate-card[open] summary::after {content:"−"}
        .gate-card[open] {padding-bottom:16px}
        .gate-name {flex:1;margin:0}
        .gate-num {width:86px}
        .gate-status {border:0}
        .gate-status-unverified {color:var(--state,var(--hub-muted));background:var(--hub-card)}
        [data-state=FAIL] .gate-status {background:var(--hub-fail-bg)}
        .item-cmd,.gate-cmd-box {flex-wrap:wrap;overflow:visible}
        .item-cmd code,.gate-cmd-box code {min-width:0;flex:1;white-space:normal;font-family:var(--hub-mono)}
        .item-card details {font-size:13px;margin-bottom:10px}
        .copy-btn {min-height:32px;padding:4px 10px;font-size:12px}
        .filter-bar {display:grid;grid-template-columns:minmax(0,1fr) minmax(180px,32%);gap:6px 14px}
        .filter-bar label {position:static;clip:auto;width:auto;height:auto;color:var(--hub-muted);font-size:13px}
        .filter-bar label {grid-row:1}
        select,input,.search-input,.select-filter,.chat-input {min-width:0;max-width:100%;accent-color:var(--hub-brand)}
        .search-input,.select-filter,.chat-input {min-height:40px;border-color:var(--hub-border)}
        input::placeholder {color:var(--hub-muted);opacity:1}
        .grid-stats {grid-template-columns:repeat(auto-fit,minmax(min(205px,100%),1fr));gap:12px}
        .roi-grid {grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr))}
        .stat-card {background:var(--hub-card);border:0}
        .stat-card::before {display:none}
        .trend {display:grid;grid-template-columns:1fr 2fr auto;gap:14px;align-items:center;padding:6px 0}
        meter {width:100%}
        meter::-webkit-meter-optimum-value {background:var(--hub-brand)}
        #tab-roi ul {padding-left:20px}
        #tab-roi .panel p {margin:8px 0 16px}
        .terminal-job {padding-bottom:18px}
        .terminal-job h2 {font-size:22px}
        .log-tools {align-items:center;margin-bottom:12px}
        .console-box {white-space:pre-wrap;min-height:230px;overflow:auto}
        .log-line {font:13px/1.65 var(--hub-mono);overflow-wrap:anywhere}
        [data-filter=fail] .log-line:not(.line-fail),[data-filter=warn] .log-line:not(.line-warn) {display:none}
        .suggestions {margin-bottom:16px}
        .chat-input-row {display:grid;grid-template-columns:minmax(0,1fr) auto}
        .chat-input-row label {grid-column:span 2}
        .chat-msg-user,.chat-msg-agent {overflow-wrap:anywhere}
        .chat-box {height:clamp(230px,44vh,580px)}
        @media(min-width:761px){
            body.compact {--side:76px}
            .compact .tab-btn {justify-content:center;font-size:0;gap:0}
            .compact .tab-btn svg {margin:0}
        }
        @media(max-width:960px){
            body {--side:177px}
            #connection {display:none}
            .tabs-nav {padding:16px 8px}
            .tab-btn {font-size:13px;gap:5px;padding:10px}
            .overview-strip strong {font-size:16px}
        }
        @media(max-width:760px){
            body {--side:0px}
            .header {height:56px;padding:0 14px;gap:5px;position:relative}
            .title-group {gap:6px}
            .title-group img {width:25px;height:25px}
            .title-group h1 {font-size:16px}
            .header-actions {gap:4px}
            .header-actions .btn,.mobile-nav .btn {padding:6px 8px;font-size:12px}
            #collapse,.menu summary svg {display:none}
            .mobile-nav {display:flex;gap:2px;padding:5px 10px;position:sticky;top:0;background:var(--hub-rail);z-index:3}
            .mobile-nav .btn {flex:1;background:transparent;border:0;justify-content:center;white-space:nowrap;min-height:36px}
            .tabs-nav {display:none;top:102px;bottom:auto;max-height:68vh;width:100%;padding:12px 16px;box-shadow:0 15px 30px #0003}
            .tabs-nav.expanded {display:flex}
            #tab-btn-skills,#tab-btn-terminal {margin-top:0}
            main,footer {padding:16px}
            .panel {padding:16px;margin-bottom:16px}
            .overview-strip {display:block;margin-bottom:16px}
            .overview-strip>div {display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 0}
            .overview-strip>div:first-child {display:block}.overview-strip>div:first-child strong{text-align:left}
            .overview-strip strong {font-size:15px;text-align:right;margin:0}
            .gate-card summary {display:grid;grid-template-columns:1fr auto auto;gap:6px}
            .gate-name {grid-row:2;grid-column:1/-1}
            .filter-bar {display:flex;flex-direction:column;align-items:stretch}
            .item-header {flex-wrap:wrap}
            .item-badge {white-space:normal}
            .btn {padding:9px 11px}
            .section-title {font-size:18px}
            .tabs-nav .tab-btn {min-height:38px}
            .trend {grid-template-columns:1fr 1fr auto}
        }
        @media(max-width:375px){
            .title-group img {display:none}
            .title-group h1 {font-size:14px}
            .header {padding:0 9px}
            .header-actions .btn,.mobile-nav .btn {padding:6px}
            .mobile-nav {padding:4px}
            .chat-input-row button svg {display:none}
        }
        @media print {
            .header,.mobile-nav,.tabs-nav,.btn,.copy-btn,.filter-bar,.log-tools,.chat-input-row,.suggestions,dialog {display:none!important}
            body {--side:0px;background:white;color:black}
            main,footer {padding:0}
            .console-box,.chat-box {height:auto;max-height:none;overflow:visible}
            .panel,.stat-card,.gate-card,.item-card,.feature-card {break-inside:avoid}
            body * {color:black!important;background:white!important}
            .feature-card button::after {display:none}
        }
    </style>
</head>
"""))

_SKILL_NAMES = {
  "auth-session-and-cookie-manager": [
    "Sessions and cookies",
    "Phiên đăng nhập và cookie"
  ],
  "clean-pom-crafter": [
    "Page object design",
    "Thiết kế Page Object Model"
  ],
  "e2e-testing-patterns": [
    "End-to-end testing",
    "Kiểm thử toàn luồng (E2E)"
  ],
  "katalon-cli-runner": [
    "Katalon runner",
    "Chạy Katalon"
  ],
  "mobile-appium-som": [
    "Mobile testing with Appium",
    "Kiểm thử ứng dụng với Appium"
  ],
  "mobile-maestro-detox-patterns": [
    "Maestro and Detox",
    "Kiểm thử với Maestro và Detox"
  ],
  "playwright-live-interaction": [
    "Live Playwright checks",
    "Kiểm thử trực tiếp với Playwright"
  ],
  "web-agent-gym-benchmarking": [
    "Web agent benchmarks",
    "Đánh giá AI thao tác trên web"
  ],
  "architecture-decision-records": [
    "Architecture decisions",
    "Ghi lại quyết định kiến trúc"
  ],
  "gherkin-to-suite": [
    "Gherkin suites",
    "Tạo bộ kiểm thử từ Gherkin"
  ],
  "manual-qa-and-rtm-bridge": [
    "Manual testing and traceability",
    "Truy vết yêu cầu và test case"
  ],
  "rbt-manual-testing": [
    "Risk-based testing",
    "Kiểm thử theo rủi ro"
  ],
  "review-spec": [
    "Specification review",
    "Rà soát đặc tả"
  ],
  "tot-exploratory-testing": [
    "Exploratory testing",
    "Kiểm thử khám phá"
  ],
  "api-network-mocking-interception": [
    "Network and API mocks",
    "Mô phỏng mạng và API"
  ],
  "api-spec-to-e2e-matrix": [
    "OpenAPI test coverage",
    "Thiết kế test case từ đặc tả API"
  ],
  "concurrency-and-payment-interop-qa": [
    "Concurrent payments",
    "Giao dịch đồng thời và thanh toán"
  ],
  "consumer-driven-contract-testing": [
    "Service contracts",
    "Kiểm thử hợp đồng API"
  ],
  "graphql-and-grpc-testing": [
    "GraphQL and gRPC",
    "Kiểm thử GraphQL và gRPC"
  ],
  "backend-load-and-stress-patterns": [
    "Load and stress tests",
    "Kiểm thử tải và quá tải"
  ],
  "observability-and-chaos-qa": [
    "Monitoring and recovery",
    "Giám sát và mô phỏng sự cố"
  ],
  "web-vitals-and-performance-profiler": [
    "Web performance",
    "Hiệu năng trang web"
  ],
  "security-dast-sentinel": [
    "Application security",
    "Kiểm thử bảo mật ứng dụng"
  ],
  "skillspector-security-guard": [
    "Skill security",
    "Kiểm tra quyền của kỹ năng AI"
  ],
  "wcag-audit-patterns": [
    "WCAG accessibility",
    "Kiểm tra trợ năng theo WCAG"
  ],
  "failure-autopsy-and-healing": [
    "Failure analysis",
    "Phân tích và khắc phục lỗi"
  ],
  "flaky-test-sentinel-and-quarantine": [
    "Flaky tests",
    "Test case không ổn định"
  ],
  "systematic-debugging": [
    "Systematic debugging",
    "Gỡ lỗi có hệ thống"
  ],
  "test-driven-development": [
    "Test-driven development",
    "Phát triển dựa trên kiểm thử (TDD)"
  ],
  "verification-before-completion": [
    "Completion checks",
    "Xác minh trước khi hoàn tất"
  ],
  "visual-regression-sentinel": [
    "Visual regression",
    "Kiểm thử hồi quy giao diện"
  ],
  "db-state-verifier-and-seeder": [
    "Database state",
    "Chuẩn bị và kiểm tra dữ liệu"
  ],
  "file-and-report-validator": [
    "Files and reports",
    "Xác minh tệp và báo cáo"
  ],
  "localization-and-i18n-qa": [
    "Localization",
    "Bản địa hóa và đa ngôn ngữ"
  ],
  "synthetic-test-data-generator": [
    "Synthetic data",
    "Tạo dữ liệu kiểm thử"
  ],
  "formal-contract-verification": [
    "Formal verification",
    "Kiểm tra ràng buộc theo đặc tả"
  ],
  "graphify-impact-analyzer": [
    "Change impact",
    "Phân tích ảnh hưởng"
  ],
  "lean-code-ladder": [
    "Code reuse",
    "Tinh gọn mã nguồn"
  ],
  "repo-quality-audit": [
    "Repository quality",
    "Đánh giá chất lượng kho mã"
  ],
  "senior-code-review": [
    "Code review",
    "Rà soát mã chuyên sâu"
  ],
  "ci-cd-pipeline-templates": [
    "CI/CD pipelines",
    "Quy trình CI/CD"
  ],
  "actor-qa-swarm": [
    "Parallel test coordination",
    "Phối hợp nhóm kiểm thử"
  ],
  "agent-orchestration-multi-agent-optimize": [
    "Agent orchestration",
    "Điều phối nhiều tác nhân"
  ],
  "event-stream-qa-orchestrator": [
    "Event streams",
    "Kiểm thử luồng sự kiện"
  ],
  "mcp-server-and-bridge-qa": [
    "MCP servers",
    "Kiểm thử máy chủ MCP"
  ],
  "persistent-planning-files": [
    "Persistent plans",
    "Lưu và tiếp tục kế hoạch"
  ],
  "qa-memory-os": [
    "QA memory",
    "Tra cứu lịch sử kiểm thử"
  ],
  "ai-rag-and-llm-eval": [
    "RAG and AI evaluation",
    "Đánh giá RAG và mô hình AI"
  ],
  "meta-prompt-crafter": [
    "Prompt design",
    "Soạn chỉ dẫn cho AI"
  ],
  "mipro-prompt-compiler": [
    "MIPRO optimization",
    "Tối ưu chỉ dẫn MIPRO"
  ],
  "qa-aci-interface": [
    "Agent interface",
    "Công cụ thao tác mã nguồn cho AI"
  ],
  "token-and-context-optimizer": [
    "Context optimization",
    "Tối ưu token và ngữ cảnh"
  ],
  "cu-live": [
    "Live interaction",
    "Điều khiển trình duyệt"
  ],
  "debug": [
    "Debugging",
    "Gỡ lỗi"
  ],
  "manual": [
    "Manual QA",
    "Kiểm thử thủ công"
  ],
  "review": [
    "Review",
    "Rà soát"
  ],
  "ship": [
    "Release",
    "Phát hành"
  ],
  "solo": [
    "Solo verification",
    "Thực hiện tuần tự"
  ],
  "super-plan": [
    "Detailed planning",
    "Lập kế hoạch chi tiết"
  ],
  "teamwork": [
    "Teamwork",
    "Làm việc nhóm"
  ]
}


_PAGE_SCRIPT = "".join(("""        const isVi=()=>document.documentElement.lang==='vi';
        const portalState = {
            connection: 'connecting',
            jobState: 'idle',
            activeJobId: null,
            lastRenderedJobId: null,
            pollTimer: null,
            logOffset: 0,
            pollRetries: 0,
            maxPollRetries: 3
        };

        function syncJobControls() {
            const busy = portalState.jobState === 'starting' || portalState.jobState === 'running' || portalState.jobState === 'reconnecting';
            setActionButtonsDisabled(busy);
            document.querySelectorAll('.chat-jump-btn').forEach(btn=>btn.disabled=busy);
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
            if (onlinePage && location.hash !== '#'+tabId) history.replaceState(null,'','#'+tabId);
            syncNavigation();
            if(mobile.matches){
                toggleNav(false);
                document.getElementById(tabId).focus({preventScroll:true});
            }
            window.scrollTo(0,0);
            if(tabId==='tab-terminal'){
                if(onlinePage && portalState.connection!=='online') checkServerStatus();
                if(!portalState.lastRenderedJobId || job.status==='UNKNOWN')rehydrateLatestJob();
                $('follow').onchange();
            }
        }

        const tablistEl = document.querySelector('[role="tablist"]');
        if (tablistEl) {
            tablistEl.addEventListener('keydown', event => {
                const tabs = Array.from(tablistEl.querySelectorAll('[role="tab"]'));
                const currentIdx = tabs.indexOf(document.activeElement);
                if (currentIdx === -1) return;
                let nextIdx = null;
                if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
                    nextIdx = (currentIdx + 1) % tabs.length;
                } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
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

        const SKILL_DOMAIN_VI = {
            '01-web-automation': 'Tự động hóa Web & Mobile',
            '02-test-design': 'Thiết kế test & Đặc tả',
            '03-api-and-contracts': 'API & Hợp đồng',
            '04-performance-and-load': 'Hiệu năng & Chịu tải',
            '05-security-and-compliance': 'Bảo mật & Tuân thủ',
            '06-healing-and-resilience': 'Tự chữa & Độ ổn định',
            '07-data-and-state': 'Dữ liệu & Trạng thái',
            '08-code-quality': 'Chất lượng mã nguồn',
            '09-ci-and-devops': 'CI/CD & DevOps',
            '10-agent-orchestration': 'Điều phối tác nhân',
            '11-ai-and-prompting': 'AI & Prompt'
        };
        function labelDomain(dom) {
            return (isVi() && Object.hasOwn(SKILL_DOMAIN_VI, dom)) ? SKILL_DOMAIN_VI[dom] : (dom || 'other');
        }
        const skillsList = (data.skills_summary && data.skills_summary.list) || [];
        const skillsGrid = document.getElementById('skills-grid');
        const domainSelect = document.getElementById('skills-domain-select');
        while (domainSelect.options.length > 1) domainSelect.remove(1);
        const uniqueDomains = new Set();
        skillsList.forEach(s => uniqueDomains.add(s.domain || 'other'));
        Array.from(uniqueDomains).sort().forEach(d => {
            const opt = document.createElement('option');
            opt.value = d;
            opt.textContent = labelDomain(d);
            domainSelect.appendChild(opt);
        });
        function refreshDomainLabels() {
            Array.from(domainSelect.options).forEach(opt => {
                if (opt.value !== 'ALL') opt.textContent = labelDomain(opt.value);
            });
        }

        function removePagerBefore(grid) {
            const prev = grid && grid.previousElementSibling;
            if (prev && prev.classList.contains('report-pager')) prev.remove();
        }

        function searchKey(value){
            return String(value??'').trim().toLowerCase().normalize('NFD').replace(/\\p{Diacritic}/gu,'').replace(/đ/g,'d');
        }
        function skillLabel(id){
            return Object.hasOwn(skillNames,id)?skillNames[id][isVi()?1:0]:String(id||'').replaceAll('-',' ');
        }
        function renderSkills(filtered) {
            skillsGrid.innerHTML = '';
            document.getElementById('skills-filter-count').textContent = isVi()?`${filtered.length} kỹ năng`:`Showing ${filtered.length} skills`;
            if (filtered.length === 0) {
                removePagerBefore(skillsGrid);
                const empty = document.createElement('div');
                empty.className = 'empty-state';
                empty.textContent = isVi()
                    ? 'Không tìm thấy kỹ năng nào khớp với từ khóa hoặc bộ lọc hiện tại.'
                    : 'No skills match the current search or domain filter.';
                skillsGrid.appendChild(empty);
                return;
            }
            filtered.forEach(s => {
                const card = document.createElement('div');
                card.className = 'item-card';
                const title = document.createElement('span');
                title.className = 'item-title';
                title.textContent = skillLabel(s.id);
                const badge = document.createElement('span');
                badge.className = 'item-badge';
                badge.textContent = labelDomain(s.domain || 'other');
                const header = document.createElement('div');
                header.className = 'item-header';
                header.appendChild(title);
                header.appendChild(badge);
                const desc = document.createElement('div');
                desc.className = 'item-desc';
                desc.textContent = (isVi() && Object.hasOwn(skillDetails,s.id) && skillDetails[s.id]) || s.summary || (isVi()?'Kỹ năng QA':'Enterprise QA Skill');
                const cmd = document.createElement('div');
                cmd.className = 'item-cmd';
                const example = isVi() ? 'Dùng '+s.id+' để '+desc.textContent : 'Use '+s.id+' to '+desc.textContent;
                const code = document.createElement('code');
                code.textContent = String(s.id||'');
                const copy = document.createElement('button');
                copy.className='copy-btn';
                copy.textContent=isVi()?'Chép prompt':'Copy prompt';
                copy.onclick=()=>copyCommand(example,copy);
                cmd.append(code,copy);
                const details=document.createElement('details');
                const summary=document.createElement('summary');
                summary.textContent=isVi()?'Ví dụ yêu cầu':'Example prompt';
                details.append(summary,example);
                card.append(header,desc,details,cmd);
                skillsGrid.appendChild(card);
            });
            reportPages(skillsGrid);
        }

        function filterSkills() {
            const q = searchKey(document.getElementById('skills-search').value);
            const dom = domainSelect.value;
            const res = skillsList.filter(s => {
                const matchDomain = dom === 'ALL' || s.domain === dom;
                const triggers = Array.isArray(s.stack_triggers) ? s.stack_triggers.join(' ') : '';
                const domVi = Object.hasOwn(SKILL_DOMAIN_VI, s.domain) ? SKILL_DOMAIN_VI[s.domain] : '';
                const matchQuery = [skillLabel(s.id),skillDetails[s.id],s.id,s.summary,s.domain,domVi,triggers]
                    .some(value=>searchKey(value).includes(q));
                return matchDomain && matchQuery;
            });
            renderSkills(res);
        }

        const TOOL_CATEGORY_VI = {
            'API & Contract Testing': 'API & Hợp đồng',
            'Auxiliary Utilities': 'Tiện ích phụ trợ',
            'Benchmarking': 'Đo kiểm hiệu năng',
            'CI/CD & Packaging': 'CI/CD & Đóng gói',
            'Code Generation & AST': 'Sinh mã & AST',
            'Context & AST Intelligence': 'Ngữ cảnh & AST',
            'Core Orchestration & Platform': 'Điều phối lõi',
            'Enterprise Extensions': 'Mở rộng doanh nghiệp',
            'Failure Autopsy & Healing': 'Phân tích lỗi & Tự chữa',
            'MCP Servers': 'Máy chủ MCP',
            'Manual Testing & Design': 'Kiểm thử thủ công',
            'Orchestration': 'Điều phối',
            'Performance Testing': 'Kiểm thử hiệu năng',
            'Quality Gates': 'Cổng chất lượng',
            'Quality Gates & Linters': 'Cổng chất lượng & Lint',
            'Reporting & Analytics': 'Báo cáo & Phân tích',
            'Sandboxing & Isolation': 'Cô lập môi trường',
            'Security': 'Bảo mật',
            'Setup & Onboarding': 'Cài đặt & Khởi tạo',
            'Spec-Driven Design & UI': 'Thiết kế theo đặc tả & UI',
            'Testing & Utilities': 'Kiểm thử & Tiện ích'
        };
        function labelCategory(cat) {
            return (isVi() && Object.hasOwn(TOOL_CATEGORY_VI, cat)) ? TOOL_CATEGORY_VI[cat] : (cat || 'core');
        }
        function copyCommand(cmd, btn) {
            const original = btn?.textContent;
            const done = () => {
                if (!btn) return;
                btn.textContent = isVi() ? 'Đã chép' : 'Copied';
                setTimeout(() => { btn.textContent = original; }, 1200);
            };
            const fallbackCopy = () => {
                const ta = document.createElement('textarea');
                ta.value = cmd;
                ta.style.position = 'fixed';
                ta.style.opacity = '0';
                document.body.appendChild(ta);
                ta.select();
                try {
                    if (document.execCommand('copy')) done();
                } finally {
                    ta.remove();
                }
            };
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(cmd).then(done).catch(fallbackCopy);
                return;
            }
            fallbackCopy();
        }
        function detectLineClass(line) {
            const s = String(line || '');
            if (/DoD BLOCKED|exit code:\\s*-?[1-9]\\d*|^FAILED\\s|^ERROR\\s|Execution failure/i.test(s)) return 'line-fail';
            if (/exit code:\\s*0\\b/i.test(s)) return 'line-pass';
            if (/\\[FAIL\\]|\\[ERROR\\]|Traceback|AssertionError|\\bNOT OK\\b|[1-9]\\d*\\s+failed\\b/i.test(s)) return 'line-fail';
            if (/\\[WARN\\]|WARNING|UNVERIFIED|SKIPPED/i.test(s)) return 'line-warn';
            if (/\\[PASS\\]|\\[OK\\]|\\b0 failed\\b|\\bpassed\\b/i.test(s)) return 'line-pass';
            return 'line-info';
        }
        function appendConsoleText(consoleBox, text, reset) {
            if (!consoleBox) return;
            if (reset) consoleBox.replaceChildren();
            const fragment = document.createDocumentFragment();
            String(text || '').split('\\n').forEach(line => {
                if (!line && !reset) return;
                const row = document.createElement('div');
                row.className = 'log-line ' + detectLineClass(line);
                row.textContent = line;
                fragment.appendChild(row);
            });
            consoleBox.append(fragment);
            if(document.getElementById('follow').checked) consoleBox.scrollTop = consoleBox.scrollHeight;
        }
        const toolsList = (data.tools_summary && data.tools_summary.list) || [];
        const toolsGrid = document.getElementById('tools-grid');
        const catSelect = document.getElementById('tools-category-select');
        while (catSelect.options.length > 1) catSelect.remove(1);
        const uniqueCats = new Set();
        toolsList.forEach(t => { if (t.category) uniqueCats.add(t.category); });
        Array.from(uniqueCats).sort().forEach(c => {
            const opt = document.createElement('option');
            opt.value = c;
            opt.textContent = labelCategory(c);
            catSelect.appendChild(opt);
        });
        function refreshCategoryLabels() {
            Array.from(catSelect.options).forEach(opt => {
                if (opt.value !== 'ALL') opt.textContent = labelCategory(opt.value);
            });
        }

        function renderTools(filtered) {
            toolsGrid.innerHTML = '';
            document.getElementById('tools-filter-count').textContent = isVi()?`${filtered.length} công cụ`:`Showing ${filtered.length} tools`;
            if (filtered.length === 0) {
                removePagerBefore(toolsGrid);
                const empty = document.createElement('div');
                empty.className = 'empty-state';
                empty.textContent = isVi()
                    ? 'Không tìm thấy công cụ nào khớp với từ khóa hoặc bộ lọc hiện tại.'
                    : 'No tools match the current search or category filter.';
                toolsGrid.appendChild(empty);
                return;
            }
            filtered.forEach(t => {
                const card = document.createElement('div');
                card.className = 'item-card';
                const title = document.createElement('span');
                title.className = 'item-title';
                title.textContent = t.name || 'tool.py';
                const badge = document.createElement('span');
                badge.className = 'item-badge';
                badge.textContent = labelCategory(t.category);
                const header = document.createElement('div');
                header.className = 'item-header';
                header.appendChild(title);
                header.appendChild(badge);
                const desc = document.createElement('div');
                desc.className = 'item-desc';
                desc.textContent = (isVi() && Object.hasOwn(toolDetails, t.command) && toolDetails[t.command]) || t.description || (isVi() ? 'Công cụ CLI' : 'Deterministic CLI Tool');
                const cmd = document.createElement('div');
                cmd.className = 'item-cmd';
                const code = document.createElement('code');
                code.textContent = t.command || '';
                const copyBtn = document.createElement('button');
                copyBtn.type = 'button';
                copyBtn.className = 'copy-btn';
                copyBtn.textContent = isVi() ? 'Chép' : 'Copy';
                copyBtn.onclick = () => copyCommand(t.command || '', copyBtn);
                if(t.kind==='module' || t.kind==='unknown'){
                    code.textContent=t.kind==='module'?(isVi()?'Mô-đun nội bộ':'Internal module'):(isVi()?'Chưa xác nhận CLI':'CLI unverified');
                    cmd.append(code);
                } else {
                    const hints=document.createElement('details');
                    const summary=document.createElement('summary');
                    summary.textContent=isVi()?'Tham số':'Options';
                    hints.append(summary,t.options?.length?t.options.join(' · '):t.command+' --help');
                    card.append(header,desc,hints,cmd);
                    cmd.append(code,copyBtn);
                    toolsGrid.appendChild(card);
                    return;
                }
                card.appendChild(header);
                card.appendChild(desc);
                card.appendChild(cmd);
                toolsGrid.appendChild(card);
            });
            reportPages(toolsGrid);
        }

        function filterTools() {
            const q = searchKey(document.getElementById('tools-search').value);
            const cat = catSelect.value;
            const res = toolsList.filter(t => {
                const matchCat = cat === 'ALL' || t.category === cat;
                const viDesc = Object.hasOwn(toolDetails, t.command) ? toolDetails[t.command] : '';
                const catVi = Object.hasOwn(TOOL_CATEGORY_VI, t.category) ? TOOL_CATEGORY_VI[t.category] : '';
                const matchQuery = [viDesc,t.name,t.command,t.description,t.category,catVi,t.role,...(t.options||[])]
                    .some(value=>searchKey(value).includes(q));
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

        const $ = id => document.getElementById(id);
        const tr = (vi, en) => isVi() ? vi : en;
        const onlinePage = ['http:', 'https:'].includes(location.protocol);
        const prefersLight = matchMedia('(prefers-color-scheme: light)');
        const mobile = matchMedia('(max-width: 760px)');
        function applyTheme() {
            const value = $('theme').value;
            document.documentElement.dataset.theme = value === 'system' ? (prefersLight.matches ? 'light' : 'dark') : value;
        }
        try {
            const pref = localStorage.getItem('synapse_portal_theme');
            if (['light','dark','system'].includes(pref)) $('theme').value = pref;
        } catch(error) { console.debug(error.name); }
        $('theme').onchange = () => {
            applyTheme();
            try { localStorage.setItem('synapse_portal_theme', $('theme').value); }
            catch(error) { console.debug(error.name); }
        };
        prefersLight.addEventListener('change',applyTheme);
        applyTheme();
        function syncNavigation() {
            const compact = document.body.classList.contains('compact');
            $('collapse').setAttribute('aria-expanded', String(!compact));
            $('collapse').setAttribute('aria-label',compact?tr('Mở rộng điều hướng','Expand navigation'):tr('Thu gọn điều hướng','Collapse navigation'));
            $('navigation').setAttribute('aria-orientation','vertical');
            const selected = $('navigation').querySelector('[aria-selected=true]');
            for (const tab of $('navigation').querySelectorAll('[role=tab]')) {
                const label = tab.textContent.trim().replace(/\\s+/g,' ');
                tab.title = label;
                tab.setAttribute('aria-label',label);
            }
            let other = true;
            document.querySelectorAll('.mobile-nav [onclick]').forEach(el=>{
                const on = el.getAttribute('onclick').includes(selected.getAttribute('aria-controls'));
                if (on) other=false;
                el.setAttribute('aria-pressed',String(on));
            });
            $('more').setAttribute('aria-pressed',String(other));
        }
        function toggleNav(show) {
            $('navigation').classList.toggle('expanded',show);
            $('more').setAttribute('aria-expanded',String(show));
        }
        $('collapse').onclick=()=>{document.body.classList.toggle('compact');syncNavigation();};
        $('more').onclick=()=>toggleNav(!$('navigation').classList.contains('expanded'));
        document.addEventListener('keydown',e=>{
            if(e.key==='Escape'){
                if ($('navigation').classList.contains('expanded')) $('more').focus();
                toggleNav(false);
                document.querySelector('.menu').open=false;
            }
        });
        document.addEventListener('click',e=>{
            if(!e.target.closest('.menu')) document.querySelector('.menu').open=false;
            if(!e.target.closest('#navigation,#more')) toggleNav(false);
        });
        const localTab = () => {
            const tab = Array.from($('navigation').querySelectorAll('[role=tab]')).find(t=>t.getAttribute('aria-controls')===location.hash.slice(1));
            if(tab) switchTab(tab.getAttribute('aria-controls'),false);
        };
        window.addEventListener('hashchange',localTab);
        function getApiUrl(endpoint) {
            if (!onlinePage) throw Error(tr('Bản ngoại tuyến','Offline copy'));
            return endpoint;
        }
        async function request(endpoint, options) {
            const response = await fetch(getApiUrl(endpoint),{cache:'no-store',signal:AbortSignal.timeout(12000),...options});
            if(!response.ok) throw Error('HTTP '+response.status);
            const result = await response.json();
            if(!result || typeof result!=='object' || result.error) throw Error(tr('Phản hồi lỗi','Invalid response'));
            return result;
        }
        function setActionButtonsDisabled(disabled){
            document.querySelectorAll('.action-btn').forEach(btn=>{btn.disabled=disabled || !onlinePage;});
        }
        const stateLabels = {
            IDLE:['Chưa có lần chạy nào','No runs yet'],
            RUNNING:['Đang kiểm tra','Running'],
            CANCELLING:['Đang hủy','Cancelling'],
            CANCELLED:['Đã hủy','Cancelled'],
            FAILED:['Kiểm tra thất bại','Check failed'],
            PASSED:['Kiểm tra đạt','Check passed'],
            UNKNOWN:['Chưa đọc được kết quả','Results unavailable'],
            OFFLINE:['Báo cáo ngoại tuyến','Offline report'],
            LOADING:['Đang tải kết quả','Loading results']
        };
        let job = {status:onlinePage?'LOADING':'OFFLINE'};
        let jobHistory = [];
        let refreshPending=false;
        function renderTrend(){
            const host=$('run-trend');
            const title=document.createElement('h3');
            title.className='panel-subhead';
            title.textContent=tr('Thời gian chạy · 12 lần gần nhất','Duration · last 12 runs');
            host.replaceChildren(title);
            if(job.history_error)host.append(tr('Không lưu được lần chạy này trên máy.','This run could not be saved locally.'));
            const rows=jobHistory.slice();
            if(!rows.length) {
                host.append(tr('Chưa có lần chạy hoàn tất.','No completed runs yet.'));
                return;
            }
            const max=Math.max(1,...rows.map(row=>row.end_time-row.start_time));
            for(const entry of rows.reverse()){
                const row=document.createElement('div');
                row.className='trend';
                const meter=document.createElement('meter');
                meter.max=max;
                meter.value=entry.end_time-entry.start_time;
                const stamp=new Date(entry.start_time*1000).toLocaleString(isVi()?'vi-VN':'en-GB',{dateStyle:'short',timeStyle:'short'});
                const label=stamp+' · '+entry.command+' · '+tr(...stateLabels[entry.status]);
                meter.setAttribute('aria-label',label);
                row.append(label,meter,meter.value.toFixed(1)+' s');
                host.append(row);
            }
        }
        function renderJob(){
            const active = ['RUNNING','CANCELLING'].includes(job.status);
            const bits=[];
            if(job.command && !job.start_time) bits.push(job.command);
            if(job.start_time){
                bits.push(new Date(job.start_time*1000).toLocaleString(isVi()?'vi-VN':'en-GB'));
                bits.push(Math.max(0,(job.end_time || Date.now()/1000)-job.start_time).toFixed(1)+' s');
            }
            if(job.exit_code!=null) bits.push(tr('Mã thoát ','Exit code ')+job.exit_code);
            if(active && job.step) bits.push(tr('Đang ở cổng ','At gate ')+job.step);
            const archived=job.status==='IDLE' ? jobHistory.at(-1) : null;
            if(archived)bits.push(new Date(archived.start_time*1000).toLocaleString(isVi()?'vi-VN':'en-GB'));
            else if(job.status==='IDLE') bits.push(tr('Bắt đầu bằng kiểm tra môi trường hoặc xem báo cáo từng cổng.','Start with an environment check or inspect the gate report.'));
            if(!bits.length) bits.push(onlinePage?tr('Kết quả mới nhất trong phiên máy chủ này.','Latest result in this server session.'):tr('Mở Portal trên máy chủ để chạy kiểm tra.','Open the live portal to run checks.'));
            const first=$('console-output').querySelector('.line-fail');
            document.querySelectorAll('.job-summary').forEach(el=>{
                const heading=document.createElement('h2');
                const taskNames = {doctor:['Môi trường','Environment'],verify:['Toàn bộ','Full check'],
                    'hub-verify':['Toàn bộ','Full check'],'fast-gate':['Kiểm tra nhanh','Fast check']};
                const task=archived || job;
                const name = Object.hasOwn(taskNames,task.command)?tr(...taskNames[task.command]):task.command;
                const isVerification=['verify','hub-verify','fast-gate'].includes(task.command);
                heading.textContent=isVerification && task.status==='PASSED'
                    ?tr('Đã hoàn tất kiểm tra','Verification finished'):tr(...stateLabels[task.status]);
                const label=document.createElement('div');
                label.className='eyebrow';
                label.textContent=(archived?tr('Lịch sử · Máy chủ đang rảnh','History · Server idle'):tr('Lần chạy gần nhất','Latest run'))+(name?' · '+name:'');
                const desc=document.createElement('p');
                desc.textContent=bits.join('  ·  ');
                el.dataset.status=task.status;
                el.replaceChildren(label,heading,desc);
                if(job.status==='FAILED' && first){
                    const error=document.createElement('code');
                    error.textContent=first.textContent.slice(0,175);
                    el.append(error);
                }
            });
            $('first-error').disabled=!first;
            const open=document.querySelector('.job-open');
            open.hidden=!onlinePage;
            open.textContent=active?tr('Theo dõi tiến độ','Follow progress'):job.status==='FAILED'&&first?tr('Xem lỗi đầu tiên','View first error'):tr('Mở Điều hành','Mission Control');
            const connected=portalState.connection==='online';
            for (const id of ['connection','server-status-pill']){
                const el=$(id);
                el.className=connected?'connected meta':'meta';
                el.textContent=connected?tr('Đã kết nối','Connected'):portalState.connection==='connecting'&&onlinePage?tr('Đang kết nối','Connecting'):tr('Ngoại tuyến','Offline');
            }
            $('chat-state').textContent=!onlinePage?tr('Ngoại tuyến','Offline'):chatStatus==='sending'?tr('Đang xử lý','Sending'):chatStatus==='error'?tr('Gửi thất bại','Send failed'):tr('Xem trước lệnh','Command preview');
        }
        function showRoiHours(){
            const roi=data.roi_summary;
            if(roi?.available) $('overview-roi-hours').textContent=String(roi.hours_saved);
        }
        async function loadRoi(){
            const tab=$('tab-roi');
            tab.setAttribute('aria-busy','true');
            try{
                const result=await request('/api/roi');
                const panel=new DOMParser().parseFromString(result.html,'text/html').getElementById('tab-roi');
                if(!panel || !result.summary) throw Error('Invalid ROI report');
                tab.replaceChildren(...panel.childNodes);
                data.roi_summary=result.summary;
                showRoiHours();
                applyViewLanguage(document.documentElement.lang);
            }catch(error){
                appendConsoleText($('console-output'),'[WARN] ROI: '+error.message,false);
            }finally{
                tab.removeAttribute('aria-busy');
            }
        }
        async function refreshSnapshot(){
            try{
                const response=await fetch('/',{cache:'no-store'});
                if(!response.ok) throw Error('HTTP '+response.status);
                const doc=new DOMParser().parseFromString(await response.text(),'text/html');
                const snapshot=JSON.parse(doc.querySelector('meta[name=report-snapshot]').content);
                for(const key of ['quality_gates','test_suite_summary','mutation_score']) data[key]=snapshot[key];
                for(const id of ['tab-kpi','tab-gates']){
                    $(id).replaceChildren(...doc.getElementById(id).childNodes);
                }
                document.querySelector('.overview-strip').replaceWith(doc.querySelector('.overview-strip'));
                showRoiHours();
                applyViewLanguage(document.documentElement.lang);
            }catch(error){
                appendConsoleText($('console-output'),'[WARN] '+tr('Tải lại trang để xem báo cáo mới.','Reload to update reports.')+' '+error.message,false);
            }
        }
        function setJob(res,reset){
            if(!['IDLE','RUNNING','CANCELLING','PASSED','FAILED','CANCELLED'].includes(res.status)||!Array.isArray(res.lines)) throw Error('Invalid job state');
            const active=['RUNNING','CANCELLING'].includes(res.status);
            if(res.status!=='IDLE' && !res.id) throw Error('Missing job ID');
            const step=res.lines.join('').match(/\\[GATE \\d+\\]/gi)?.at(-1)?.match(/\\d+/)?.[0];
            job={...res,step:step || (reset?null:job.step)};
            if(reset && !res.id) $('console-output').replaceChildren();
            if(res.id && (reset || res.lines.length)) appendConsoleText($('console-output'),res.lines.join(''),reset);
            portalState.lastRenderedJobId=res.id;
            portalState.logOffset=res.next_offset||0;
            portalState.activeJobId=active?res.id:null;
            portalState.jobState=active?'running':'idle';
            portalState.pollRetries=0;
            if(Array.isArray(res.history)) jobHistory=res.history.filter(row=>
                ['PASSED','FAILED','CANCELLED'].includes(row?.status) && typeof row.command==='string' &&
                Number.isFinite(row.start_time) && Number.isFinite(row.end_time) && row.end_time>=row.start_time).slice(-12);
            renderTrend();
            renderJob();
            syncJobControls();
            if(!active && !reset && ['verify','hub-verify','fast-gate'].includes(res.command)) refreshSnapshot();
            if(active) portalState.pollTimer=setTimeout(()=>pollJobUpdates(res.id),800);
        }
        async function rehydrateLatestJob(){
            if(!onlinePage || refreshPending || portalState.activeJobId || portalState.jobState==='starting') return;
            refreshPending=true;
            const previous=portalState.lastRenderedJobId;
            try {
                const res=await request('/api/jobs/latest');
                if(portalState.jobState==='idle' && previous===portalState.lastRenderedJobId &&
                    (res.id!==previous || res.status!==job.status || res.next_offset!==job.next_offset)) setJob(res,true);
            } catch(error){
                job={status:'UNKNOWN'};
                renderJob();
                console.warn(error.message);
            } finally {refreshPending=false;}
        }
        async function checkServerStatus(){
            try{
                const res=await request('/api/status');
                if(!['ONLINE','ok'].includes(res.status) && !Array.isArray(res.quality_gates)) throw Error('Invalid status');
                portalState.connection='online';
            }catch(error){
                portalState.connection='offline';
                console.warn(error.message);
            }
            renderJob();
        }
        async function pollJobUpdates(id){
            if(id!==portalState.activeJobId)return;
            try{
                const res=await request('/api/jobs/'+encodeURIComponent(id)+'?offset='+portalState.logOffset);
                if(id===portalState.activeJobId) setJob(res,false);
            } catch(error){
                if(id!==portalState.activeJobId)return;
                if(++portalState.pollRetries<=portalState.maxPollRetries){
                    portalState.jobState='reconnecting';
                    portalState.pollTimer=setTimeout(()=>pollJobUpdates(id),500*portalState.pollRetries);
                } else {
                    portalState.activeJobId=null;
                    portalState.jobState='idle';
                    portalState.connection='offline';
                    job={status:'UNKNOWN'};
                    appendConsoleText($('console-output'),'[ERROR] '+error.message,false);
                    renderJob();
                    syncJobControls();
                }
            }
        }
        async function cancelActiveJob(){
            const id=portalState.activeJobId;
            if(!id || !confirm(tr('Hủy tác vụ đang chạy?','Cancel the active job?')))return;
            try{
                await request('/api/jobs/'+encodeURIComponent(id)+'/cancel',{method:'POST'});
            } catch(error){appendConsoleText($('console-output'),'[ERROR] '+error.message,false);}
        }
        async function runServerCommand(cmd){
            if(portalState.jobState!=='idle' || !onlinePage)return;
            portalState.jobState='starting';
            syncJobControls();
            try {
                const res=await request('/api/run/'+encodeURIComponent(cmd),{method:'POST'});
                if(res.status!=='STARTED'|| !res.job_id) throw Error(tr('Không thể bắt đầu','Could not start'));
                $('follow').checked=true;
                $('log-filter').value='all';
                $('console-output').dataset.filter='all';
                setJob({id:res.job_id,command:cmd,status:'RUNNING',lines:[]},true);
            } catch(error){
                portalState.jobState='idle';
                syncJobControls();
                if(error.message==='HTTP 409')await rehydrateLatestJob();
                appendConsoleText($('console-output'),'[ERROR] '+error.message,false);
                renderJob();
            }
        }
        function clearConsole(){
            $('console-output').replaceChildren();
            renderJob();
        }
        $('log-filter').onchange=e=>{$('console-output').dataset.filter=e.target.value;};
        $('console-output').onscroll=({target})=>{
            if(target.scrollTop+target.clientHeight<target.scrollHeight-24) $('follow').checked=false;
        };
        $('follow').onchange=()=>{if($('follow').checked) $('console-output').scrollTop=$('console-output').scrollHeight;};
        function jumpError(){
            $('follow').checked=false;
            $('log-filter').value='all';
            $('console-output').dataset.filter='all';
            $('console-output').querySelector('.line-fail')?.scrollIntoView({block:'center'});
        }
        function openLatest(){
            switchTab('tab-terminal',true);
            if(job.status==='FAILED') jumpError();
            else $('follow').onchange();
        }
        let chatStatus='idle';
        document.querySelectorAll('[data-task]').forEach(btn=>btn.onclick=()=>{
            $('chat-input').value=btn.dataset.task;
            $('chat-input').focus();
        });
        $('quick-preview').onsubmit=event=>{
            event.preventDefault();
            const input=$('quick-request');
            if(!input.value.trim() || chatStatus==='sending' || !onlinePage)return;
            switchTab('tab-chat',false);
            $('chat-input').value=input.value;
            input.value='';
            $('chat-input').focus();
            sendChatMessage();
        };
        async function sendChatMessage(){
            const input=$('chat-input');
            const text=input.value.trim();
            if(!text || chatStatus==='sending' || !onlinePage)return;
            const box=$('chat-messages');
            const message=(kind,value)=>{
                const row=document.createElement('div');
                row.className='chat-msg-'+kind;
                row.textContent=value;
                box.append(row);
                return row;
            };
            chatStatus='sending';
            renderJob();
            try{
                const res=await request('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
                    body:JSON.stringify({message:text,lang:isVi()?'vi':'en',preview:true})});
                if(res.status!=='SUCCESS'|| !res.reply_vi || !res.reply_en)throw Error(tr('Thiếu phản hồi','Missing reply'));
                message('user',text);
                if(input.value.trim()===text) input.value='';
                const reply=message('agent',tr(res.reply_vi,res.reply_en));
                reply.dataset.vi=res.reply_vi;
                reply.dataset.en=res.reply_en;
                if(res.job?.job_status==='PREVIEW' && res.action){
                    const confirmBtn=document.createElement('button');
                    confirmBtn.className='btn btn-primary chat-jump-btn';
                    confirmBtn.dataset.vi='Xác nhận chạy trên Hub · '+res.action;
                    confirmBtn.dataset.en='Confirm run on Hub · '+res.action;
                    confirmBtn.textContent=tr(confirmBtn.dataset.vi,confirmBtn.dataset.en);
                    confirmBtn.disabled=portalState.jobState!=='idle';
                    confirmBtn.onclick=()=>{
                        if(portalState.jobState!=='idle')return;
                        confirmBtn.remove();
                        switchTab('tab-terminal',true);
                        runServerCommand(res.action);
                    };
                    box.append(confirmBtn);
                }
                chatStatus='idle';
            }catch(error){
                chatStatus='error';
                message('agent',tr('Gửi thất bại. Thử lại · ','Send failed. Retry · ')+error.message);
            }
            renderJob();
            box.scrollTop=box.scrollHeight;
        }
        function reportSections(){
            const measured=(value,suffix='')=>Number.isFinite(value)?String(value)+suffix:'—';
            const roi=data.roi_summary;
            const gateRows=(data.quality_gates||[]).map(g=>{
                const status=['PASS','FAIL','SKIPPED'].includes(g.status)?g.status:'UNVERIFIED';
                return [tr('Cổng ','Gate ')+measured(g.gate),status==='UNVERIFIED' && String(g.detail).startsWith('HEURISTIC_PASS')?'HEURISTIC':status];
            });
            return [
                [tr('Lần chạy','Latest run'),[[tr('Tác vụ','Task'),['doctor','verify','hub-verify','fast-gate','security','analyze','lint','infer-lint','flaky','mutate','clean-pom','alm-status'].includes(job.command)?job.command:'—'],[tr('Kết quả','Result'),tr(...stateLabels[job.status])],[tr('Mã thoát','Exit code'),measured(job.exit_code)]]],
                ['KPI',[[tr('Ca đạt','Passed'),measured(data.test_suite_summary?.total_passed)],[tr('Phát hiện đột biến','Mutation score'),measured(data.mutation_score,'%')]]],
                ['ROI',[[tr('Commit đã quét','Commits'),measured(roi?.available?roi.commits_analyzed:null)],[tr('Giờ ước tính','Estimated hours'),measured(roi?.available?roi.hours_saved:null)]]],
                [tr('Từng cổng','Quality gates'),gateRows]
            ];
        }
        function updatePreview(){
            const view=$('preview');
            view.replaceChildren();
            reportSections().forEach(([title,items],i)=>{
                if(!$('export-choices').querySelectorAll('input')[i].checked)return;
                const h=document.createElement('h3');
                h.textContent=title;
                view.append(h);
                for(const [name,value] of items){
                    const row=document.createElement('p');
                    row.textContent=name+' · '+value;
                    view.append(row);
                }
            });
            $('save-report').disabled=!view.childElementCount;
        }
        function previewReport(){
            document.querySelector('.menu').open=false;
            $('export-choices').replaceChildren();
            for(const [title] of reportSections()){
                const label=document.createElement('label');
                const input=document.createElement('input');
                input.type='checkbox';
                input.checked=true;
                input.onchange=updatePreview;
                label.append(input,' '+title);
                $('export-choices').append(label);
            }
            updatePreview();
            $('export-dialog').showModal();
        }
        function exportStaticReport(){
            const colors=getComputedStyle(document.documentElement);
            const page=document.implementation.createHTMLDocument('Synapse Hub');
            page.documentElement.lang=isVi()?'vi':'en';
            const meta=page.createElement('meta');
            meta.setAttribute('charset','utf-8');
            const style=page.createElement('style');
            style.textContent='body{max-width:720px;margin:2rem auto;padding:1rem;font:16px system-ui;background:'+
                colors.getPropertyValue('--hub-bg')+';color:'+colors.getPropertyValue('--hub-text')+
                '}h3{color:'+colors.getPropertyValue('--hub-brand')+'}';
            const viewport=page.createElement('meta');
            viewport.name='viewport';
            viewport.content='width=device-width, initial-scale=1';
            page.head.prepend(meta,viewport,style);
            const heading=page.createElement('h1');
            heading.textContent='Synapse Hub';
            page.body.append(heading,$('preview').cloneNode(true),'Synapse Hub · Thế Vị (@TeeVee98) · MIT');
            const blob=new Blob(['<!DOCTYPE html>',page.documentElement.outerHTML],{type:'text/html;charset=utf-8'});
            const link=document.createElement('a');
            link.href=URL.createObjectURL(blob);
            link.download='synapse-hub-portal.html';
            link.click();
            setTimeout(()=>URL.revokeObjectURL(link.href),1000);
        }
        document.addEventListener('hub-language',()=>{
            refreshDomainLabels();
            refreshCategoryLabels();
            filterSkills();
            filterTools();
            syncNavigation();
            renderJob();
            renderTrend();
        });
        """, view_locale.SCRIPT, """
        localTab();
        syncJobControls();
        if (onlinePage) {
            if(data.deferred_roi) loadRoi();
            checkServerStatus();
            rehydrateLatestJob();
            window.addEventListener('focus',()=>{checkServerStatus();rehydrateLatestJob();});
            document.addEventListener('visibilitychange',()=>{
                if(!document.hidden) rehydrateLatestJob();
            });
        } else {
            $('quick-preview').hidden=true;
            $('chat-input').disabled=true;
            document.querySelectorAll('.chat-input-row button,.suggestions button').forEach(btn=>btn.disabled=true);
        }
    </script>
</body>
</html>"""))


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


def _is_heuristic(gate: Dict[str, Any]) -> bool:
    return gate.get("status") == "UNVERIFIED" and str(gate.get("detail", "")).startswith("HEURISTIC_PASS")


class _DashboardPage:
    """Render all sections from a single telemetry snapshot."""

    def __init__(self, telemetry: Dict[str, Any], *, default_lang: str = "vi", active_tab: str = "tab-welcome") -> None:
        from tools.contrib.dashboard_html_renderer import SKILL_DESCRIPTIONS_VI
        self.default_lang = "en" if default_lang == "en" else "vi"
        self.active_tab = "tab-roi" if active_tab == "tab-roi" else "tab-welcome"
        roi = telemetry.get("roi_summary")
        evidence = telemetry.get("roi_evidence")
        if isinstance(roi, dict) and isinstance(evidence, dict):
            roi = {**evidence, **roi}
        self.roi_panel: PortalRoiPanelDTO = roi_panel_from_mapping(roi)
        visible = {row.get("id") for row in telemetry.get("skills_summary", {}).get("list", [])
                   if isinstance(row.get("id"), str)}
        labels = {key: text for key, text in SKILL_DESCRIPTIONS_VI.items() if key in visible}
        self.skill_names = json.dumps({key: value for key, value in _SKILL_NAMES.items() if key in visible}).replace("<", r"\u003c")
        self.skill_details = json.dumps(labels).replace("<", r"\u003c")
        visible_tools = {row.get("command") for row in telemetry.get("tools_summary", {}).get("list", [])
                         if isinstance(row.get("command"), str)}
        tool_labels = {cmd: text for cmd, text in view_locale.TOOL_DESCRIPTIONS_VI.items() if cmd in visible_tools}
        self.tool_details = json.dumps(tool_labels, ensure_ascii=False).replace("<", r"\u003c")
        public = {key: value for key, value in telemetry.items() if key not in {"project_state", "alm_status"}}
        self.telemetry_json = json.dumps(public, ensure_ascii=False).replace("<", r"\u003c")
        self.version = html_lib.escape(str(telemetry.get("version", "unknown")))
        gates = telemetry.get("quality_gates", [])
        self.gate_rows = gates
        self.gates_total = len(gates)
        self.gates_measured = sum(g.get("status") in ("PASS", "FAIL") for g in gates)
        self.heuristic_count = sum(_is_heuristic(g) for g in gates)
        self.skipped_count = sum(g.get("status") == "SKIPPED" for g in gates)
        stamps = (g["provenance"].get("generated_at") for g in gates if isinstance(g.get("provenance"), dict))
        self.gate_timestamp = html_lib.escape(str(next(filter(None, stamps), ""))[:19].replace("T", " "))
        self.gates_failed = sum(g.get("status") == "FAIL" for g in gates)
        self.gates_passed = sum(1 for g in gates if g.get("status") == "PASS")
        self.provenance_mode = str((telemetry.get("telemetry_provenance") or {}).get("mode", "UNVERIFIED"))

        self.skills_total = int(_number((telemetry.get("skills_summary") or {}).get("total", 0)))
        self.domains_total = len((telemetry.get("skills_summary") or {}).get("domains", {}))
        self.tools_total = int(_number((telemetry.get("tools_summary") or {}).get("total", 0)))

        suite = telemetry.get("test_suite_summary") or {}
        passed_val = suite.get("total_passed")
        skipped_val = suite.get("total_skipped")
        failed_val = suite.get("total_failed")
        p95 = suite.get("sla_p95_ms")
        self.latency = f"{p95:.2f} ms" if isinstance(p95, (int, float)) and not isinstance(p95, bool) and 0 <= p95 < float("inf") else "—"
        self.passed_display = f"{passed_val:,}" if isinstance(passed_val, int) else "UNVERIFIED"
        self.suite_vi = (f"{failed_val or 0} lỗi · {skipped_val or 0} bỏ qua" if isinstance(passed_val,int)
                         else "Chưa có kết quả pytest mới (chưa xác minh)")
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

        self._render_gate_results()

    def _render_gate_results(self) -> None:
        gates = self.gate_rows
        if self.gates_passed == self.gates_total and self.gates_total > 0:
            self.header_badge_cls = "badge-live"
            self.header_badge_text = (
                f'<span class="pulse-dot"></span> '
                f'<span data-vi="{self.gates_passed}/{self.gates_total} ĐẠT">{self.gates_passed}/{self.gates_total} PASS</span>'
            )
            self.gates_stat_value = f"{self.gates_passed} / {self.gates_total}"
            self.gates_vi = "Đã xác minh từ kết quả chạy"
            self.gates_stat_desc = "Verified from live artifact"
        else:
            self.header_badge_cls = "badge-warning"
            self.header_badge_text = '<span data-vi="Chưa có đủ kết quả từng cổng">UNVERIFIED · Incomplete gate report</span>'
            if self.gates_failed:
                self.header_badge_cls = "badge-fail"
                self.header_badge_text = (f'<span data-vi="{self.gates_failed} cổng báo lỗi">'
                                          f'{self.gates_failed} failed gates</span>')
            self.gates_stat_value = f"{self.gates_passed} / {self.gates_total}"
            prov_vi = _STATUS_VI.get(self.provenance_mode, self.provenance_mode)
            self.gates_vi = f"Nguồn dữ liệu: {prov_vi}"
            self.gates_stat_desc = f"Telemetry mode: {html_lib.escape(self.provenance_mode)}"
        self.provenance_vi = _STATUS_VI.get(self.provenance_mode, self.provenance_mode)
        self.tok_status_vi = _STATUS_VI.get(self.tok_status, self.tok_status)

        gates_html_list: List[str] = []
        for g in sorted(gates, key=lambda row: row.get("status") != "FAIL"):
            g_num_raw = g.get("gate", "")
            g_num = int(g_num_raw) if isinstance(g_num_raw, int) else 0
            g_status_raw = str(g.get("status", "UNVERIFIED"))
            g_status = html_lib.escape(g_status_raw)
            g_tier_raw = str(g.get("assurance_tier", "DETERMINISTIC"))
            g_tier = html_lib.escape(g_tier_raw)
            g_prov_raw = str((g["provenance"] if isinstance(g.get("provenance"), dict) else {}).get("mode", "UNVERIFIED"))
            g_prov = html_lib.escape(g_prov_raw)
            g_name = html_lib.escape(str(g.get("name", "")))
            g_detail = html_lib.escape(str(g.get("detail", "")))
            vi_pair = _GATE_VI.get(g_num)
            vi_name = html_lib.escape(vi_pair[0] if vi_pair else str(g.get("name", "")))
            vi_detail = html_lib.escape(vi_pair[1] if vi_pair else str(g.get("detail", "")))
            vi_tier = html_lib.escape(_TIER_VI.get(g_tier_raw, g_tier_raw))
            vi_status = html_lib.escape(_STATUS_VI.get(g_status_raw, g_status_raw))
            if _is_heuristic(g):
                vi_status, g_status = "PHÂN TÍCH TĨNH", "HEURISTIC"
                vi_detail += " · Chưa chạy kiểm thử đột biến thực tế trong báo cáo này."
            vi_prov = html_lib.escape(_STATUS_VI.get(g_prov_raw, g_prov_raw))
            status_cls = "gate-status" if g_status_raw == "PASS" else "gate-status gate-status-unverified"
            g_cmd_raw = str(g.get("cmd", ""))
            g_cmd = html_lib.escape(g_cmd_raw)
            g_cmd_attr = html_lib.escape(json.dumps(g_cmd_raw), quote=True)
            command_box = ""
            if g_cmd_raw and g_cmd_raw != "python3 tools/core/verify_all.py --mode hub":
                command_box = f"""
                <div class="gate-cmd-box">
                    <code>{g_cmd}</code>
                    <button type="button" class="copy-btn" onclick="copyCommand({g_cmd_attr}, this)"><span data-vi="Chép">Copy</span></button>
                </div>"""
            gates_html_list.append(f"""
            <details class="gate-card" data-state="{g_status}"{' open' if g_status_raw == 'FAIL' else ''}>
                <summary>
                    <span class="gate-num" data-vi="CỔNG {html_lib.escape(str(g_num_raw))}">GATE {html_lib.escape(str(g_num_raw))}</span>
                    <span class="gate-name" data-vi="{vi_name}">{g_name}</span>
                    <span class="{status_cls}" data-vi="{vi_status}">{g_status}</span>
                </summary>
                <div class="gate-detail"><span data-vi="{vi_detail}">{g_detail}</span></div>
                <div class="gate-detail small"><span data-vi="{vi_tier}">{g_tier}</span> · <strong data-vi="{vi_prov}">{g_prov}</strong></div>
                {command_box}
            </details>""")
        self.static_gates_html = "\n".join(gates_html_list)

    @staticmethod
    def _header() -> str:
        return """<body>
    <header class="header">
        <div class="title-group">
            <!-- hub:logo --><img width="34" height="34" alt="" src="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA3NiA3NiIgd2lkdGg9Ijc2IiBoZWlnaHQ9Ijc2IiByb2xlPSJpbWciIGFyaWEtbGFiZWw9IlN5bmFwc2UgSHViIExvZ28iPgogIDxkZWZzPgogICAgPGxpbmVhckdyYWRpZW50IGlkPSJzeW5hcHNlR3JhZCIgeDE9IjAlIiB5MT0iMCUiIHgyPSIxMDAlIiB5Mj0iMTAwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiM1MUYwQ0UiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSI1MiUiIHN0b3AtY29sb3I9IiM1RDlFRkYiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjQTg4QkZGIi8+CiAgICA8L2xpbmVhckdyYWRpZW50PgogICAgPHJhZGlhbEdyYWRpZW50IGlkPSJjb3JlU3BhcmsiIGN4PSI1MCUiIGN5PSI1MCUiIHI9IjUwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiNGRkZGRkYiIHN0b3Atb3BhY2l0eT0iMSIvPgogICAgICA8c3RvcCBvZmZzZXQ9IjQ1JSIgc3RvcC1jb2xvcj0iIzUxRjBDRSIgc3RvcC1vcGFjaXR5PSIwLjkiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjNUQ5RUZGIiBzdG9wLW9wYWNpdHk9IjAiLz4KICAgIDwvcmFkaWFsR3JhZGllbnQ+CiAgPC9kZWZzPgogIDxyZWN0IHg9IjEiIHk9IjEiIHdpZHRoPSI3NCIgaGVpZ2h0PSI3NCIgcng9IjE4IiBmaWxsPSIjMDgwRDE3IiBzdHJva2U9InVybCgjc3luYXBzZUdyYWQpIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIzOCIgY3k9IjM4IiByPSIyNiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSIjMjQzNDU0IiBzdHJva2Utd2lkdGg9IjEuMiIgc3Ryb2tlLWRhc2hhcnJheT0iMyA0Ii8+CiAgPHBhdGggZD0iTSAyMCAyMyBDIDI5IDE3LCA0NSAxOCwgNTUgMjQiIGZpbGw9Im5vbmUiIHN0cm9rZT0iIzUxRjBDRSIgc3Ryb2tlLXdpZHRoPSIyLjIiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44NSIvPgogIDxwYXRoIGQ9Ik0gMjEgNTIgQyAzMSA1OCwgNDcgNTksIDU2IDUzIiBmaWxsPSJub25lIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuODUiLz4KICA8cGF0aCBkPSJNIDIwIDIzIEMgMjIgMzYsIDMxIDM3LCAzOCAzOCBDIDQ1IDM5LCA1NCA0MCwgNTYgNTMiIGZpbGw9Im5vbmUiIHN0cm9rZT0idXJsKCNzeW5hcHNlR3JhZCkiIHN0cm9rZS13aWR0aD0iMi44IiBzdHJva2UtbGluZWNhcD0icm91bmQiLz4KICA8bGluZSB4MT0iNTUiIHkxPSIyNCIgeDI9IjQzIiB5Mj0iMzMiIHN0cm9rZT0iIzVEOUVGRiIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44Ii8+CiAgPGxpbmUgeDE9IjIxIiB5MT0iNTIiIHgyPSIzMyIgeTI9IjQzIiBzdHJva2U9IiM2MkVBRkYiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuOCIvPgogIDxjaXJjbGUgY3g9IjIwIiBjeT0iMjMiIHI9IjQuOCIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjIuMiIvPgogIDxjaXJjbGUgY3g9IjU1IiBjeT0iMjQiIHI9IjQuMiIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjODRDNEZGIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIyMSIgY3k9IjUyIiByPSI0LjIiIGZpbGw9IiMwRjE3MkUiIHN0cm9rZT0iIzYyRUFGRiIgc3Ryb2tlLXdpZHRoPSIyIi8+CiAgPGNpcmNsZSBjeD0iNTYiIGN5PSI1MyIgcj0iNC44IiBmaWxsPSIjMEYxNzJFIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIi8+CiAgPGNpcmNsZSBjeD0iMzgiIGN5PSIzOCIgcj0iMTEiIGZpbGw9InVybCgjY29yZVNwYXJrKSIvPgogIDxjaXJjbGUgY3g9IjM4IiBjeT0iMzgiIHI9IjQuOCIgZmlsbD0iI0VERjVGRiIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjEuOCIvPgo8L3N2Zz4K"><!-- /hub:logo -->
            <div>
                <h1 aria-label="Synapse Hub Observability">Synapse Hub</h1>
            </div>
            <button id="collapse" class="btn" aria-label="Collapse navigation" data-vi-label="Thu gọn điều hướng" aria-expanded="true"><svg data-hub-icon="left" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M15 5l-7 7 7 7"/></svg></button>
        </div>
        <div class="header-actions">
            <span id="connection" role="status" class="meta"></span>
            <select class="btn" id="theme" aria-label="Theme" data-vi-label="Giao diện">
                <option value="system" data-vi="Hệ thống">System</option><option value="dark" data-vi="Tối">Dark</option><option value="light" data-vi="Sáng">Light</option>
            </select>
            <button type="button" class="btn" id="lang-btn">VI / EN</button>
            <details class="menu">
                <summary class="btn"><svg data-hub-icon="download" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/></svg><span data-vi="Xuất">Export</span></summary>
                <div><button type="button" class="btn" onclick="previewReport()"><span data-vi="Tải HTML">Download HTML</span></button>
                <button type="button" class="btn" onclick="this.closest('details').open=false;window.print()"><span data-vi="In tab hiện tại">Print current tab</span></button></div>
            </details>
        </div>
    </header>
    <dialog id="export-dialog" aria-labelledby="export-heading">
        <h2 id="export-heading" data-vi="Xem trước báo cáo">Report preview</h2>
        <p class="panel-subtitle" data-vi="Bản tĩnh chỉ gồm các mục đã chọn. Không kèm trò chuyện, đường dẫn máy hay nhật ký.">Static report of selected sections only. No chat, local paths or logs.</p>
        <div class="action-row" id="export-choices"></div><div id="preview"></div>
        <form method="dialog" class="action-row"><button class="btn" data-vi="Đóng">Close</button>
        <button id="save-report" class="btn btn-primary" onclick="exportStaticReport()" data-vi="Lưu HTML">Save HTML</button></form>
    </dialog>
"""

    def overview(self) -> str:
        roi_active = self.active_tab == "tab-roi"
        w_btn_cls = "tab-btn" if roi_active else "tab-btn active"
        w_sel = "false" if roi_active else "true"
        w_idx = "-1" if roi_active else "0"
        w_sec_cls = "tab-content" if roi_active else "tab-content active"
        w_hidden = " hidden" if roi_active else ""
        r_btn_cls = "tab-btn active" if roi_active else "tab-btn"
        r_sel = "true" if roi_active else "false"
        r_idx = "0" if roi_active else "-1"
        measured, failed = self.gates_measured, self.gates_failed
        values = [(self.gates_passed, "đạt", "passed"), (failed, "lỗi", "failed"),
                  (self.heuristic_count, "phân tích tĩnh", "heuristic"), (self.skipped_count, "bỏ qua", "skipped"),
                  (self.gates_total - measured - self.skipped_count - self.heuristic_count, "chưa đo", "unmeasured")]
        gate_summary = " · ".join(f'{n} <span data-vi="{vi}">{en}</span>' for n, vi, en in values if n > 0)
        if not gate_summary:
            gate_summary = '<span data-vi="Chưa có kết quả từng cổng">No per-gate results yet</span>'
        return self._header() + f"""    <div class="mobile-nav"><button class="btn" onclick="switchTab('tab-welcome',true)" data-vi="Tổng quan">Overview</button>
    <button class="btn" onclick="switchTab('tab-gates',true)" data-vi="Cổng">Gates</button>
    <button class="btn" onclick="switchTab('tab-terminal',true)" data-vi="Điều hành">Control</button>
    <button class="btn" id="more" aria-expanded="false" aria-controls="navigation" data-vi="Thêm">More</button></div>
    <nav id="navigation" class="tabs-nav" role="tablist" aria-label="Synapse Hub sections" data-vi-label="Điều hướng Synapse Hub">
        <button type="button" id="tab-btn-welcome" class="{w_btn_cls}" role="tab" aria-selected="{w_sel}" aria-controls="tab-welcome" tabindex="{w_idx}" onclick="switchTab('tab-welcome')"><svg data-hub-icon="home" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 11l9-8 9 8M5 10v11h5v-7h4v7h5V10"/></svg> <span data-vi="Tổng quan">Overview</span></button>
        <button type="button" id="tab-btn-kpi" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-kpi" tabindex="-1" onclick="switchTab('tab-kpi')"><svg data-hub-icon="reports" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 3v18h18M8 16v-5M13 16V6M18 16v-3"/></svg> KPI</button>
        <button type="button" id="tab-btn-roi" class="{r_btn_cls}" role="tab" aria-selected="{r_sel}" aria-controls="tab-roi" tabindex="{r_idx}" onclick="switchTab('tab-roi')"><svg data-hub-icon="reports" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 3v18h18M8 16v-5M13 16V6M18 16v-3"/></svg> ROI</button>
        <button type="button" id="tab-btn-gates" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-gates" tabindex="-1" onclick="switchTab('tab-gates')"><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg> {self.gates_total} <span data-vi="cổng">Gates</span></button>
        <button type="button" id="tab-btn-skills" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-skills" tabindex="-1" onclick="switchTab('tab-skills')"><svg data-hub-icon="skills" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z M19 2v6m-3-3h6"/></svg> {self.skills_total} <span data-vi="kỹ năng">Skills</span></button>
        <button type="button" id="tab-btn-tools" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-tools" tabindex="-1" onclick="switchTab('tab-tools')"><svg data-hub-icon="settings" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 6h5m4 0h9M3 12h11m4 0h3M3 18h3m4 0h11M8 4v4h4V4zM14 10v4h4v-4zM6 16v4h4v-4z"/></svg> {self.tools_total} <span data-vi="công cụ">Tools</span></button>
        <button type="button" id="tab-btn-terminal" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-terminal" tabindex="-1" onclick="switchTab('tab-terminal')"><svg data-hub-icon="bolt" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 2 4 14h7l-1 8 10-13h-7z"/></svg> <span data-vi="Điều hành">Mission Control</span></button>
        <button type="button" id="tab-btn-chat" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-chat" tabindex="-1" onclick="switchTab('tab-chat')"><svg data-hub-icon="chat" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5q0-2 2-2h14q2 0 2 2v11q0 2-2 2H9l-6 4z M8 9h8M8 13h5"/></svg> <span data-vi="Trợ lý QA">QA Chat</span></button>
    </nav>

    <main>
        <section id="tab-welcome" class="{w_sec_cls}" role="tabpanel" aria-labelledby="tab-btn-welcome" tabindex="0"{w_hidden}>
            <form class="composer" id="quick-preview">
                <label class="sr-only" for="quick-request"><span data-vi="Yêu cầu QA">QA request</span></label>
                <input id="quick-request" class="chat-input" required autocomplete="off" aria-label="Quick QA request" data-vi-label="Bạn muốn kiểm tra gì?" placeholder="What would you like to test?">
                <button type="submit" class="btn btn-primary"><span data-vi="Xem trước">Preview</span><svg data-hub-icon="send" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 20V4M5 11l7-7 7 7"/></svg></button>
                <div class="meta"><b>Synapse QA</b><span data-vi="Chỉ chạy khi bạn xác nhận">Runs only after confirmation</span></div>
            </form>
            <div class="panel hero">
                <div class="job-summary" role="status"></div>
                <div class="action-row"><button class="btn btn-primary job-open" onclick="openLatest()"></button>
                <button class="btn" onclick="switchTab('tab-gates',true)" data-vi="Xem từng cổng">View gates</button></div>
            </div>
            <div class="overview-block">
                <h2 class="section-title"><span data-vi="Tình trạng kiểm thử">Quality at a glance</span></h2>
                <div class="overview-strip">
                    <div><span data-vi="Báo cáo từng cổng">Gate report</span> {self.gate_timestamp}<strong>{gate_summary}</strong></div>
                    <div><span data-vi="Ca hồi quy đạt">Regression tests passed</span><strong>{self.passed_display if self.passed_display != 'UNVERIFIED' else '—'}</strong></div>
                    <div><span data-vi="Giờ tiết kiệm ước tính">Estimated hours saved</span><strong id="overview-roi-hours">{self.roi_panel.hours_saved if self.roi_panel.available else '—'}</strong></div>
                </div>
                <div class="feature-grid">
                    <div class="feature-card">
                        <h3><button type="button" onclick="switchTab('tab-kpi', true)" class="open-view"><svg data-hub-icon="performance" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M2 13h5l3-9 4 16 3-10 2 3h3"/></svg> KPI</button></h3>
                        <p data-vi="Xem kết quả hồi quy, đột biến và sử dụng token.">Inspect regression, mutation and token metrics.</p>
                    </div>
                    <div class="feature-card">
                        <h3><button type="button" onclick="switchTab('tab-roi', true)" class="open-view"><svg data-hub-icon="reports" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 3v18h18M8 16v-5M13 16V6M18 16v-3"/></svg> <span data-vi="Hiệu quả kiểm thử">Executive ROI</span></button></h3>
                        <p><span data-vi="Xem ước tính và ví dụ thay đổi từ Git.">Review estimates and Git examples.</span></p>
                    </div>
                    <div class="feature-card">
                        <h3><button type="button" onclick="switchTab('tab-gates', true)" class="open-view"><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg> {self.gates_total} <span data-vi="cổng kiểm tra">DoD Quality Gates</span></button></h3>
                        <p><span data-vi="Phân biệt kết quả đã xác minh và chưa xác minh.">See verified results and unverified checks.</span></p>
                    </div>
                    <div class="feature-card">
                        <h3><button type="button" onclick="switchTab('tab-skills', true)" class="open-view"><svg data-hub-icon="skills" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z M19 2v6m-3-3h6"/></svg> {self.skills_total} <span data-vi="kỹ năng QA">Modular Skills</span></button></h3>
                        <p><span data-vi="Tra cứu quy trình trong danh mục trên máy.">Find workflows in the local catalog.</span></p>
                    </div>
                    <div class="feature-card">
                        <h3><button type="button" onclick="switchTab('tab-tools', true)" class="open-view"><svg data-hub-icon="bolt" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 2 4 14h7l-1 8 10-13h-7z"/></svg> {self.tools_total} <span data-vi="công cụ">Tools</span></button></h3>
                        <p><span data-vi="Phân tích nhật ký và mã kiểm thử trên máy.">Analyze logs and test code locally.</span></p>
                    </div>
                    <div class="feature-card">
                        <h3><button type="button" onclick="switchTab('tab-chat', true)" class="open-view"><svg data-hub-icon="chat" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5q0-2 2-2h14q2 0 2 2v11q0 2-2 2H9l-6 4z M8 9h8M8 13h5"/></svg><span data-vi="Trợ lý QA">QA Chat</span></button></h3>
                        <p data-vi="Tìm lệnh và xem trước tác vụ trước khi chạy.">Find a command and preview the task before running.</p>
                    </div>
                </div>
            </div>
        </section>

"""

    def metrics(self) -> str:
        return f"""        <section id="tab-kpi" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-kpi" tabindex="0" hidden>
            <h2 class="section-title">KPI</h2>
            <div class="grid-stats">
                <div class="stat-card success">
                    <div class="stat-title">{self.gates_total} <span data-vi="cổng kiểm tra chất lượng">DoD Quality Gates</span></div>
                    <div class="stat-value" id="gates-stat">{self.gates_stat_value if self.gates_measured else "—"}</div>
                    <div class="stat-desc" data-vi="{html_lib.escape(self.gates_vi)}">{self.gates_stat_desc}</div>
                </div>
                <div class="stat-card">
                    <div class="stat-title"><span data-vi="Ca hồi quy đạt">Regression Tests Passed</span></div>
                    <div class="stat-value" id="tests-passed">{'<span data-vi="Chưa xác minh">UNVERIFIED</span>' if self.passed_display == 'UNVERIFIED' else html_lib.escape(self.passed_display)}</div>
                    <div class="stat-desc" data-vi="{html_lib.escape(self.suite_vi)}">{html_lib.escape(self.suite_desc)}</div>
                </div>
                <div class="stat-card purple">
                    <div class="stat-title"><span data-vi="Tỷ lệ phát hiện lỗi giả lập">Mutation Sensitivity</span></div>
                    <div class="stat-value purple" id="mutation-score">{'<span data-vi="Chưa xác minh">UNVERIFIED</span>' if self.mutation_display == 'UNVERIFIED' else html_lib.escape(self.mutation_display)}</div>
                    <div class="stat-desc" data-vi="{html_lib.escape(self.mutation_vi)}">{html_lib.escape(self.mutation_desc)}</div>
                </div>
                <div class="stat-card cyan">
                    <div class="stat-title"><span data-vi="Công cụ và kỹ năng">Indexed Tools &amp; Skills</span></div>
                    <div class="stat-value" id="scale-stat">{self.domains_total} <span data-vi="lĩnh vực">domains</span></div>
                    <div class="stat-desc"><span data-vi="{self.tools_total} công cụ · {self.skills_total} kỹ năng">{self.tools_total} CLI Tools | {self.skills_total} Skills ({self.domains_total} Domains)</span></div>
                </div>
            </div>

            <div class="panel">
                <h3 class="panel-subhead"><span data-vi="Nguồn dữ liệu">Telemetry Provenance</span></h3>
                <span class="{self.header_badge_cls}">{self.header_badge_text}</span>
                <div class="provenance-list">
                    <p><strong><span data-vi="Độ trễ P95 (lần đo gần nhất)">P95 latency (last measurement)</span></strong> {self.latency}</p>
                    <p><strong><span data-vi="Chế độ:">Mode:</span></strong> <span data-vi="{html_lib.escape(self.provenance_vi)}">{html_lib.escape(self.provenance_mode)}</span></p>
                    <p><strong><span data-vi="Cổng đạt:">Gates passed:</span></strong> {self.gates_stat_value if self.gates_measured else "—"}</p>
                </div>
            </div>

            <div class="panel" id="run-trend"></div>
            <div class="panel" id="token-taxonomy-panel" aria-label="5-Bucket Token Efficiency Taxonomy">
                <h3 class="panel-subhead"><span data-vi="Năm nhóm chỉ số sử dụng token (không cộng gộp)">5-Bucket Token Efficiency Taxonomy (Non-Summable)</span></h3>
                <p class="panel-subtitle" style="margin-bottom: 12px;">
                    <strong><span data-vi="Trạng thái:">Status:</span></strong> <code data-vi="{html_lib.escape(self.tok_status_vi)}">{self.tok_status}</code> |
                    <strong><span data-vi="Lượt chạy đối chiếu:">Paired Runs:</span></strong> {self.tok_paired_runs} (<span data-vi="Nhà cung cấp ghi nhận:">Provider-Observed:</span> {self.tok_obs_runs}) |
                    <strong><span data-vi="Tỷ lệ đạt chất lượng tương đương:">Quality Parity Pass Rate:</span></strong> {str(self.tok_q_pass) + '%' if self.tok_paired_runs else '—'}
                </p>
                <details class="report-extra"{'' if self.tok_paired_runs else ' hidden'}>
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
                        <div class="stat-desc"><span data-vi="Token đọc từ bộ nhớ đệm (P50 Hit: {self.tok_cache_hit:.1f}% — không cộng gộp với mức giảm đầu vào)">Cached read tokens (P50 Hit: {self.tok_cache_hit:.1f}% — never summed with input reduction)</span></div>
                    </div>
                    <div class="stat-card purple">
                        <div class="stat-title"><span data-vi="3. Token đầu ra và suy luận đã giảm">3. Output / Thinking Avoided</span></div>
                        <div class="stat-value" id="tok-output-avoided">{self.tok_out_avoided:,}</div>
                        <div class="stat-desc"><span data-vi="Số token tiết kiệm thực tế">Live output/thinking tokens saved</span></div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-title"><span data-vi="4. Giảm đọc ghi đĩa và 5. Ước tính ngoại tuyến">4. Avoided Disk I/O &amp; 5. Offline Est.</span></div>
                        <div class="stat-value" id="tok-disk-offline">{self.tok_disk_bytes:,} B</div>
                        <div class="stat-desc"><span data-vi="Token ước tính ngoại tuyến: {self.tok_offline_est:,} (chưa ghi nhận từ nhà cung cấp)">Offline estimated tokens: {self.tok_offline_est:,} (provider_observed=false)</span></div>
                    </div>
                </div>
                </details>
            </div>
        </section>

""" + render_portal_roi_tab(
            self.roi_panel,
            default_lang="en" if self.default_lang == "en" else "vi",
            active=(self.active_tab == "tab-roi"),
        )

    def catalog(self) -> str:
        return f"""        <section id="tab-gates" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-gates" tabindex="0" hidden>
            <div class="section-title">
                <span><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg> {self.gates_total} <span data-vi="cổng kiểm tra chất lượng">DoD Quality Gates</span></span>
            </div>
            <p class="panel-subtitle">{self.gate_timestamp}</p>
            <div class="gate-cmd-box">
                <span data-vi="Kiểm tra toàn bộ">Check all gates</span><code>python3 tools/core/verify_all.py --mode hub</code>
                <button type="button" class="copy-btn" onclick="copyCommand(this.previousElementSibling.textContent,this)" data-vi="Chép">Copy</button>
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
                <input type="text" class="search-input" id="skills-search" aria-label="Search skills" data-vi-label="Tìm kỹ năng theo tên, lĩnh vực, trigger..." placeholder="Search skills by name, domain, trigger..." oninput="filterSkills()">
                <label class="sr-only" for="skills-domain-select"><span data-vi="Lọc theo lĩnh vực">Filter skills by domain</span></label>
                <select class="select-filter" id="skills-domain-select" aria-label="Filter skills by domain" data-vi-label="Lọc theo lĩnh vực" onchange="filterSkills()">
                    <option value="ALL" data-vi="Tất cả lĩnh vực">All {self.domains_total} Domains</option>
                </select>
            </div>
            <div class="items-grid" id="skills-grid"></div>
        </section>

        <section id="tab-tools" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-tools" tabindex="0" hidden>
            <div class="section-title">
                <span><svg data-hub-icon="settings" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 6h5m4 0h9M3 12h11m4 0h3M3 18h3m4 0h11M8 4v4h4V4zM14 10v4h4v-4zM6 16v4h4v-4z"/></svg> {self.tools_total} <span data-vi="công cụ và mô-đun">Tools and modules</span></span>
                <span class="meta" id="tools-filter-count" role="status" aria-live="polite">Showing {self.tools_total} tools</span>
            </div>
            <div class="filter-bar">
                <label class="sr-only" for="tools-search"><span data-vi="Tìm công cụ">Search tools</span></label>
                <input type="text" class="search-input" id="tools-search" aria-label="Search tools" data-vi-label="Tìm công cụ theo lệnh, nhóm, vai trò..." placeholder="Search tools by command, category, role..." oninput="filterTools()">
                <label class="sr-only" for="tools-category-select"><span data-vi="Lọc theo nhóm">Filter tools by category</span></label>
                <select class="select-filter" id="tools-category-select" aria-label="Filter tools by category" data-vi-label="Lọc theo nhóm" onchange="filterTools()">
                    <option value="ALL" data-vi="Tất cả nhóm">All Categories</option>
                </select>
            </div>
            <div class="items-grid" id="tools-grid"></div>
        </section>

"""

    def operations(self) -> str:
        return f"""        <section id="tab-terminal" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-terminal" tabindex="0" hidden>
            <div class="section-title">
                <span><svg data-hub-icon="bolt" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 2 4 14h7l-1 8 10-13h-7z"/></svg> <span data-vi="Điều hành kiểm thử">Interactive QA Mission Control</span></span>
                <span id="server-status-pill" role="status" aria-live="polite" class="badge-live status-pill-sm" data-vi="Đang kiểm tra...">Checking server...</span>
            </div>
            <div class="job-summary terminal-job" role="status"></div>
            <div class="panel">
                <h3 class="action-heading"><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg> <span data-vi="Tác vụ kiểm tra chất lượng">Quality Gates &amp; Linters</span></h3>
                <div class="action-row spaced">
                    <button type="button" class="btn btn-primary action-btn" onclick="runServerCommand('verify')"><span data-vi="Chạy {self.gates_total} cổng kiểm tra">Run {self.gates_total} Quality Gates</span></button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('lint')"><svg data-hub-icon="search" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M17 10a7 7 0 1 0-14 0 7 7 0 0 0 14 0M15 15l6 6"/></svg> <span data-vi="Rà soát mã kiểm thử">Run Infer Linter</span></button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('mutate')"><svg data-hub-icon="flask" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M8 3h8M10 3v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3M8 14h8"/></svg> <span data-vi="Kiểm thử đột biến">Run Mutation Sentinel</span></button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('clean-pom')"><svg data-hub-icon="automation" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M7 7l-5 5 5 5M17 7l5 5-5 5M14 4 10 20"/></svg> <span data-vi="Kiểm tra POM">Check Clean POM</span></button>
                </div>
                <div class="action-row">
                    <button type="button" class="btn action-btn" onclick="runServerCommand('doctor')"><svg data-hub-icon="environment" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 3h18v13H3z M8 21h8M12 16v5M6 10h3l2-4 3 7 2-3h2"/></svg> <span data-vi="Kiểm tra môi trường">Run Environment Doctor</span></button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('analyze')"><svg data-hub-icon="reports" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 3v18h18M8 16v-5M13 16V6M18 16v-3"/></svg> <span data-vi="Đánh giá kho mã">Full Health &amp; AST Audit</span></button>
                    <button type="button" class="btn action-btn" onclick="runServerCommand('security')"><svg data-hub-icon="lock" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3"/></svg> <span data-vi="Kiểm tra bảo mật">Run Security Scanner</span></button>
                    <button type="button" id="cancel-job-btn" class="btn btn-cancel" onclick="cancelActiveJob()"><span data-vi="Hủy tác vụ">Cancel Active Job</span></button>
                    <button type="button" class="btn" onclick="clearConsole()"><svg data-hub-icon="clear" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 6h18M6 6l1 15h10l1-15M10 3h4M10 10v7m4-7v7"/></svg> <span data-vi="Xóa nhật ký">Clear Console</span></button>
                </div>
                <details class="report-extra" style="margin-top: 16px;">
                    <summary data-vi="Xem trước mô phỏng tạo phiếu lỗi ALM (Jira / TestRail — chỉ dry-run)">Preview ALM Bug Filing Payload (Jira / TestRail — dry-run only)</summary>
                    <div style="margin-top: 10px;">
                        <button type="button" class="btn" onclick="simulateBugFiling()"><span data-vi="Tạo payload mô phỏng">Generate Simulated Payload</span></button>
                        <div id="alm-sim-output" class="alm-preview" role="status" aria-live="polite"></div>
                    </div>
                </details>
            </div>
            <div class="action-row log-tools">
                <select class="btn" id="log-filter" aria-label="Filter logs" data-vi-label="Lọc nhật ký">
                <option value="all" data-vi="Toàn bộ nhật ký">All logs</option><option value="fail" data-vi="Lỗi">Errors</option><option value="warn" data-vi="Cảnh báo">Warnings</option></select>
                <button class="btn" id="first-error" onclick="jumpError()" data-vi="Tới lỗi đầu tiên">First error</button>
                <label><input type="checkbox" id="follow" checked> <span data-vi="Tự cuộn">Follow log</span></label>
            </div>
            <div class="console-box" id="console-output" role="log" aria-live="polite" aria-atomic="false" aria-label="Mission Control output" data-vi-label="Nhật ký điều hành kiểm thử"><div class="log-line line-info" data-vi="// Bảng điều khiển tương tác Synapse Hub — sẵn sàng.">// Synapse Hub Interactive Mission Control Console — ready.</div><div class="log-line line-info">$ ready.</div></div>
        </section>

        <section id="tab-chat" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-chat" tabindex="0" hidden>
            <div class="panel">
                <div class="panel-head">
                    <div>
                        <h2 class="panel-title"><svg data-hub-icon="chat" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5q0-2 2-2h14q2 0 2 2v11q0 2-2 2H9l-6 4z M8 9h8M8 13h5"/></svg> <span data-vi="Trợ lý QA">QA Chat</span></h2>
                        <p class="panel-subtitle"><span data-vi="Xem trước tác vụ rồi xác nhận để chạy trong Điều hành.">Preview a task before running it in Mission Control.</span></p>
                    </div>
                    <span class="meta" id="chat-state" role="status"></span>
                </div>
                <div id="chat-messages" class="chat-box" role="log" aria-live="polite" aria-atomic="false" aria-label="QA Agent chat transcript" data-vi-label="Lịch sử trò chuyện QA"></div>
                <div class="chat-input-row composer">
                    <label class="sr-only" for="chat-input"><span data-vi="Nhập yêu cầu kiểm thử">QA agent chat request</span></label>
                    <input id="chat-input" class="chat-input" type="text" aria-label="QA agent chat request" data-vi-label="Nhập yêu cầu kiểm thử (vd: Chạy 11 cổng, kiểm tra Clean POM)..." placeholder="Enter QA request (e.g., Run 11 gates, check Clean POM)..." onkeydown="if(event.key==='Enter' && !event.isComposing) sendChatMessage()">
                    <button type="button" class="btn btn-primary" onclick="sendChatMessage()"><svg data-hub-icon="send" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 20V4M5 11l7-7 7 7"/></svg> <span data-vi="Gửi">Send</span></button>
                </div>
                <div class="action-row suggestions">
                    <button class="btn" data-task="help" data-vi="Hướng dẫn">Help</button>
                    <button class="btn" data-task="run 11 gates" data-vi="Kiểm tra toàn bộ">Verify all</button>
                    <button class="btn" data-task="doctor" data-vi="Chẩn đoán môi trường">Doctor</button>
                    <button class="btn" data-task="check clean pom">Clean POM</button>
                </div>
            </div>
        </section>
    </main>

    <footer>
        <p>Synapse Hub v{self.version} <span data-vi="là phần mềm mã nguồn mở của">is open-source software created by</span> <strong>Thế Vị (@TeeVee98)</strong> <span data-vi="theo giấy phép MIT.">under the MIT License.</span></p>
    </footer>

    <script>
        const data = {self.telemetry_json};
        const skillNames = {self.skill_names};
        const skillDetails = {self.skill_details};
        const toolDetails = {self.tool_details};
"""


def generate_dashboard_html(
    telemetry: Dict[str, Any],
    *,
    default_lang: str = "vi",
    active_tab: str = "tab-welcome",
) -> str:
    """Generate the standalone portal without requiring an asset server."""
    safe_lang = "en" if default_lang == "en" else "vi"
    head = _PAGE_HEAD.replace('<html lang="vi">', f'<html lang="{safe_lang}">', 1)
    head = head.replace("/* neural:palette */", _neural_palette())
    page = _DashboardPage(_dashboard_data(telemetry), default_lang=safe_lang, active_tab=active_tab)
    snapshot = {key: telemetry.get(key) for key in ("test_suite_summary", "mutation_score")}
    snapshot["quality_gates"] = [{"gate": g.get("gate"), "status": g.get("status"),
                                  "detail": "HEURISTIC_PASS" if str(g.get("detail")).startswith("HEURISTIC_PASS") else ""}
                                 for g in page.gate_rows]
    head = head.replace("</head>", f'<meta name="report-snapshot" content="{html_lib.escape(json.dumps(snapshot))}"></head>')
    return "".join((
        head, page.overview(), page.metrics(), page.catalog(), page.operations(), _PAGE_SCRIPT,
    ))


def export_unified_portal_html(options: UnifiedExportOptionsDTO) -> str:
    """Write a self-contained offline HTML report for hub, target, or roi mode (UTF-8 No BOM)."""
    if options.mode not in ("hub", "target", "roi"):
        raise ValueError(f"Unsupported export mode: {options.mode}")
    target = os.path.abspath(options.target_dir)
    if options.mode == "target" and not os.path.isdir(target):
        raise ValueError(f"Missing target_dir for target export: {options.target_dir}")

    telemetry = collect_hub_telemetry(target, include_roi=options.include_roi or options.mode == "roi")
    active_tab = "tab-roi" if options.mode == "roi" else "tab-welcome"
    html_text = generate_dashboard_html(telemetry, default_lang=options.default_lang, active_tab=active_tab)
    out_path = os.path.abspath(options.output_path)
    parent = os.path.dirname(out_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(html_text)
    return out_path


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
    parser.add_argument("--mode", choices=["hub", "target", "roi"], default="hub", help="Export mode: hub, target, or roi")
    parser.add_argument("--lang", choices=["vi", "en"], default="vi", help="Default language for exported HTML")
    parser.add_argument("--json", action="store_true", help="Print collected telemetry JSON to stdout and exit")
    parser.add_argument("--open", action="store_true", help="Automatically open browser on server start")
    args = parser.parse_args()

    if args.export:
        out_path = export_unified_portal_html(
            UnifiedExportOptionsDTO(
                target_dir=_REPO_ROOT,
                output_path=args.export,
                mode=args.mode,
                include_roi=True,
                default_lang=args.lang,
            )
        )
        print(f"[OK] Exported standalone unified portal to: {out_path}")
        return

    telemetry = collect_hub_telemetry()

    if args.json:
        print(json.dumps(telemetry, indent=2, ensure_ascii=False))
        return

    ui_server_path = os.path.join(_TOOLS_ROOT, "contrib", "ui_server.py")
    cmd = [sys.executable, ui_server_path, "--portal", "--host", args.host, "--port", str(args.port)]
    if not args.open:
        cmd.append("--no-browser")
    sys.exit(subprocess.call(cmd))


if __name__ == "__main__":
    main()

# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Present router decisions and offline hydration metrics without scanning a workspace."""
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def routing_metrics(
    estimator_info: Dict[str, Any],
    baseline: Dict[str, Any], routed_payload: Dict[str, Any], floor_payload: Dict[str, Any],
    effective_cap: Optional[int], fallback: bool, pruned_skills: List[str], status: Dict[str, Any],
) -> Dict[str, Any]:
    partial_reason, routing_note = status["partial_reason"], status["note"]
    hard_floor_tokens = floor_payload["total_hydrated_tokens"]
    core_floor_tokens = floor_payload["rule_tokens"]
    unrouted_summary_baseline = baseline["total_summary_baseline"]
    unrouted_full_baseline = baseline["total_full_baseline"]
    unrouted_full_bytes = baseline["total_full_bytes"]

    measurement = {
        "measurement_kind": "synthetic" if estimator_info.get("is_exact") else "static_estimate",
        "tokenizer_or_model": estimator_info.get("encoding", "cl100k_base"),
        "measurement_source": "offline_token_estimator",
    }
    hydrated = {
        **measurement,
        "estimated_payload_tokens": routed_payload["total_hydrated_tokens"],
        "estimated_hydration_tokens": routed_payload["total_hydrated_tokens"],
        "static_estimated_tokens": routed_payload["total_hydrated_tokens"],
        "provider_reported_input_tokens": None,
        "provider_reported_output_tokens": None,
        "provider_cached_tokens": None,
        "provider_reported_tokens": None,
        "token_cap": effective_cap,
        "cap_excludes_system_prompt_and_wrapper": True,
    }
    summary_saved = 0 if fallback else max(0, unrouted_summary_baseline - routed_payload["total_summary_tokens"])
    summary_pct = round((summary_saved / max(1, unrouted_summary_baseline)) * 100, 1)

    hydrated_saved = 0 if fallback else max(0, unrouted_full_baseline - routed_payload["total_hydrated_tokens"])
    hydrated_pct = round((hydrated_saved / max(1, unrouted_full_baseline)) * 100, 1)

    avoided_io_bytes = 0 if fallback else max(0, unrouted_full_bytes - routed_payload["total_hydrated_bytes"])
    io_reduction_pct = round((avoided_io_bytes / max(1, unrouted_full_bytes)) * 100, 1)

    return {
        "estimator_info": estimator_info,
        "token_metrics": {
            **hydrated,
            "unrouted_baseline_tokens": unrouted_summary_baseline,
            "routed_tokens": routed_payload["total_summary_tokens"],
            "catalog_summary_tokens": routed_payload["total_summary_tokens"],
            "commit_sha": routed_payload.get("commit_sha", "unversioned"),
            "timestamp": routed_payload.get("timestamp") or datetime.now(timezone.utc).isoformat(),
            "input_hash": routed_payload.get("input_hash", ""),
            "is_fallback": routed_payload.get("is_fallback", not estimator_info.get("is_exact", False)),
            "encoding": routed_payload.get("encoding", estimator_info.get("encoding", "cl100k_base")),
            "synthetic_tokens": None,
            "context_scope": "hydrated_documentation_and_rules",
            "avoided_disk_bytes": avoided_io_bytes,
            "tokens_saved": summary_saved,
            "reduction_percentage": summary_pct,
            "core_rule_tokens": core_floor_tokens,
            "hard_floor_tokens": hard_floor_tokens,
            "pruned_items_count": len(pruned_skills),
            **({"partial_reason": partial_reason} if partial_reason else {}),
            "note": routing_note,
        },
        "hydration_contracts": {
            "catalog_summary": {
                **measurement,
                "baseline_tokens": unrouted_summary_baseline,
                "routed_tokens": routed_payload["total_summary_tokens"],
                "catalog_summary_tokens": routed_payload["total_summary_tokens"],
                "estimated_payload_tokens": routed_payload["total_summary_tokens"],
                "tokens_saved": summary_saved,
                "reduction_pct": summary_pct,
                "scope": "Skill registry metadata for Front-Door Orchestrator",
            },
            "full_hydration": {
                **hydrated,
                "baseline_tokens": unrouted_full_baseline,
                "routed_tokens": routed_payload["total_hydrated_tokens"],
                "tokens_saved": hydrated_saved,
                "reduction_pct": hydrated_pct,
                "scope": "Complete SKILL.md bodies injected into Specialized Subagents",
            },
            "retrieval_footprint": {
                "full_catalog_bytes": unrouted_full_bytes,
                "routed_catalog_bytes": routed_payload["total_hydrated_bytes"],
                "avoided_bytes": avoided_io_bytes,
                "avoided_disk_bytes": avoided_io_bytes,
                "io_reduction_pct": io_reduction_pct,
                "measurement_kind": "synthetic",
                "measurement_source": "disk_file_stat",
                "label": "Disk Read I/O Footprint Avoided (Disk File Size, Not Context Tokens)",
            },
        },
    }


def format_routing_report(result: Dict[str, Any], fmt: str = "text") -> str:
    """Formats the routing outcome into human-readable text or JSON."""
    if fmt == "json":
        return json.dumps(result, indent=2, ensure_ascii=False)

    metrics = result["token_metrics"]
    stacks_str = ", ".join(result["detected_stacks"]) if result["detected_stacks"] else "unknown"
    conf = result.get("confidence_score", 0.0)

    lines = [
        "╔══════════════════════════════════════════════════════════════════╗",
        "║      SYNAPSE HUB — PROGRESSIVE RULES ROUTER (BOOST B2)          ║",
        "╚══════════════════════════════════════════════════════════════════╝",
        f"Target Workspace: {result['workspace']}",
        f"Active Stacks   : {stacks_str} (Confidence: {conf})",
        f"Status          : {result['status']}",
        "",
        "─── Minimal Recommended Rules ───",
    ]
    for r in result["recommended_rules"]:
        lines.append(f"  ✓ standards/**/{r}")

    lines.append("")
    lines.append("─── Minimal Recommended Skills ───")
    for s in result["recommended_skills"]:
        cost = result.get("skill_context", {}).get(s, {}).get("body_tokens")
        suffix = f" ({cost:,} full-body tokens)" if cost is not None else ""
        lines.append(f"  ⚡ {s}{suffix}")
    for name, item in result.get("skill_context", {}).items():
        if item["decision"] != "selected":
            lines.append(f"  - {name} ({item['body_tokens']:,} tokens, omitted by {item['decision']})")

    lines.append("")
    lines.append("─── Dual-Tier Token Optimization Metrics ───")
    if "hydration_contracts" in result:
        cat = result["hydration_contracts"]["catalog_summary"]
        hyd = result["hydration_contracts"]["full_hydration"]
        rf = result["hydration_contracts"].get("retrieval_footprint", {})
        est = result.get("estimator_info", {})
        lines.append(f"  Estimator Engine : {est.get('engine', 'cl100k_base')} (Exact BPE: {est.get('is_exact', False)})")
        lines.append(f"  [Tier 1 - Catalog Summary] Baseline: {cat['baseline_tokens']:,} | Routed: {cat['routed_tokens']:,} | Saved: {cat['tokens_saved']:,} ({cat['reduction_pct']}%)")
        lines.append(f"  [Tier 2 - Full Hydration ] Baseline: {hyd['baseline_tokens']:,} | Routed: {hyd['routed_tokens']:,} | Saved: {hyd['tokens_saved']:,} ({hyd['reduction_pct']}%)")
        lines.append(f"  [Disk I/O Footprint      ] Full: {rf.get('full_catalog_bytes', 0):,} B | Routed: {rf.get('routed_catalog_bytes', 0):,} B | Avoided: ~{rf.get('avoided_bytes', 0) // 1024} KB ({rf.get('io_reduction_pct', 0.0)}%)")
    else:
        lines.append(f"  Unrouted Baseline : {metrics['unrouted_baseline_tokens']:,} tokens")
        lines.append(f"  Progressive Routed: {metrics['routed_tokens']:,} tokens")
        lines.append(f"  Tokens Saved/Turn : {metrics['tokens_saved']:,} tokens ({metrics['reduction_percentage']}%)")
    lines.append("════════════════════════════════════════════════════════════════════")

    return "\n".join(lines)

#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/design/super_plan_routing.py — Risk Routing, Ambiguity Gate & Pre-Plan Research
-------------------------------------------------------------------------------------
Extracted from tools/design/super_plan_engine.py behind a 100% backward-compatible facade.
Owns Stage 0 (host & model-fit gate), Stage 1 (risk-based routing, call-graph fan-in,
local/STORM pre-plan research), Stage 2 (negation-aware ambiguity check), and facade
export parity verification.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from enum import Enum
import importlib
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.context.polyglot_ast_parser import parse_polyglot_signatures
from tools.context.call_graph_indexer import get_or_build_call_graph
from tools.context.deep_research_engine import (
    ComplexityTier,
    DeepResearchTree,
    EvidenceChunk,
    plan_research_tracks,
)
from tools.core.model_registry import ModelRegistry
from tools.reasoning.step_back_engine import StepBackEngine
from tools.reasoning.self_discover_engine import SelfDiscoverEngine
from tools.reasoning.dynamic_budget_engine import DynamicBudgetEngine
from tools.design.storm_knowledge_synthesizer import StormKnowledgeSynthesizer
from tools.core.bilingual_intent_normalizer import (
    is_non_auth_token_context,
    normalize_bilingual_intent,
)
from tools.orchestration.peer_review_calibrator import NoveltyCheckedIdeaGenerator


@dataclass(frozen=True)
class FacadeExportParityDTO:
    """Typed parity audit result between a facade module and its extracted core module."""

    facade_module: str
    extracted_module: str
    exported_symbols: Tuple[str, ...]
    missing_symbols: Tuple[str, ...]
    is_parity_valid: bool


def verify_facade_export_parity(
    facade_module: str,
    extracted_module: str,
    required_symbols: Tuple[str, ...],
) -> FacadeExportParityDTO:
    """Verifies that a decomposed monolith facade re-exports every required symbol from its extracted module."""
    try:
        fac = importlib.import_module(facade_module)
        ext = importlib.import_module(extracted_module)
    except Exception:
        return FacadeExportParityDTO(
            facade_module=facade_module,
            extracted_module=extracted_module,
            exported_symbols=(),
            missing_symbols=tuple(required_symbols),
            is_parity_valid=(len(required_symbols) == 0),
        )

    present: List[str] = []
    missing: List[str] = []
    for sym in required_symbols:
        if hasattr(fac, sym) and hasattr(ext, sym):
            present.append(sym)
        else:
            missing.append(sym)
    return FacadeExportParityDTO(
        facade_module=facade_module,
        extracted_module=extracted_module,
        exported_symbols=tuple(present),
        missing_symbols=tuple(missing),
        is_parity_valid=(len(missing) == 0),
    )


class PlanningTier(str, Enum):
    TIER_0_FAST = "FAST_TRACK"        # RiskScore < 0.35, <= 2 files: 1-shot Micro-plan (< 10s)
    TIER_1_STANDARD = "STANDARD"       # 0.35 <= RiskScore < 0.70: 1 branch + Contract Check
    TIER_2_DEEP = "DEEP_SUPER_PLAN"    # RiskScore >= 0.70: Full 5 stages + Tournament + Mutation


def _get_planning_config(repo_root: str) -> Dict[str, Any]:
    cfg_path = os.path.join(repo_root, "synapse.config.json")
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                planning_cfg: Dict[str, Any] = data.get("planning", {})
                return planning_cfg
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass
    return {}


def tokenize_text(text: str) -> Set[str]:
    if not text:
        return set()
    normalized = normalize_bilingual_intent(text)
    tokens = set(re.split(r"[^a-z0-9]+", normalized.canonical_text.lower())) - {""}
    tokens.update(normalized.canonical_tokens)
    return tokens


HARD_CRITICAL_PATHS = {
    "auth", "authn", "authz", "authentication", "authorization", "oauth", "jwt",
    "security", "schema", "database", "migration", "payment", "transaction"
}

SOFT_CRITICAL_PATHS = {
    "core", "runner", "base_page", "middleware", "invariant"
}


DEFAULT_MAX_MODEL_AGE_SEC = 14 * 86400
_QA_HIGH_RISK_PROB = 0.5


@dataclass(frozen=True)
class PlanningRisk:
    """Advisory read-only QA case-history risk snapshot attached to /super-plan routing."""

    snapshot_id: str
    model_id: str
    source: str
    reasons: Tuple[str, ...]


def _match_affected_qa_attempts(
    attempts: List[Dict[str, Any]],
    target_files: List[str],
) -> List[Dict[str, Any]]:
    if not target_files:
        return []
    norm_targets = {f.replace("\\", "/").lstrip("./").lower() for f in target_files if f}
    stems = {Path(f).stem.lower() for f in norm_targets if len(Path(f).stem) > 2}
    matched: List[Dict[str, Any]] = []
    for row in attempts:
        if int(row.get("attempt", 0)) != 1:
            continue
        fp = str(row.get("file_path") or "").replace("\\", "/").lstrip("./").lower()
        fp_stem = Path(fp).stem.lower()
        if fp in norm_targets or any(st in fp_stem or st in fp for st in stems):
            matched.append(row)
    return matched


def _resolve_planning_model(
    root: Path,
    now_ns: int,
    max_model_age_sec: int,
) -> Tuple[str, str, Optional[Any], bool, List[str]]:
    from tools.orchestration import qa_dataset, qa_rank

    reg = qa_rank.load_model_registry(root)
    if reg.get("mode") != "active":
        return "rules_baseline", "rules_baseline", None, True, ["no_active_model"]
    artifact = qa_rank.load_model_artifact(root)
    if artifact is None:
        return "stale_model_fallback", "rules_baseline", None, True, ["model_corrupt_or_missing"]
    if not bool(artifact.metrics.get("eligible")):
        return "stale_model_fallback", "rules_baseline", None, True, ["model_ineligible"]
    try:
        created_ns = qa_dataset.parse_utc_ns(artifact.created_utc)
    except ValueError:
        return "stale_model_fallback", "rules_baseline", None, True, ["stale_model_invalid_timestamp"]
    age_sec = (now_ns - created_ns) / 1e9
    if age_sec > float(max_model_age_sec):
        return "stale_model_fallback", "rules_baseline", None, True, [f"stale_model_age:{int(age_sec)}s>{max_model_age_sec}s"]
    return "active_model", artifact.model_id, artifact, False, ["active_model_verified"]


def _build_elevated_qa_cases(
    matched: List[Dict[str, Any]],
    artifact: Optional[Any],
    now_ns: int,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    from tools.orchestration import qa_dataset, qa_rank, qa_stability

    by_case: Dict[str, List[Dict[str, Any]]] = {}
    for row in matched:
        by_case.setdefault(str(row["case_id"]), []).append(row)

    elevated: List[Dict[str, Any]] = []
    scenarios: List[str] = []
    for cid in sorted(by_case.keys()):
        rows = sorted(by_case[cid], key=lambda r: (int(r["started_ns"]), str(r["run_id"])))
        fails = sum(1 for r in rows if r.get("outcome") == "failed")
        stab = qa_stability.evaluate_case_stability(cid, rows)
        prob: Optional[float] = None
        if artifact is not None:
            hist = [
                {
                    "started_ns": int(r["started_ns"]),
                    "outcome": str(r["outcome"]),
                    "duration_ms": r.get("duration_ms"),
                    "label": "defect" if r.get("outcome") == "failed" else "",
                    "adj_ns": int(r["started_ns"]) if r.get("outcome") == "failed" else None,
                }
                for r in rows
            ]
            feats, _ = qa_dataset._compute_causal_features(hist, cur_ns=now_ns, impacted=1.0)
            prob, _ = qa_rank.predict_probability(artifact, feats)
        is_high = fails > 0 or stab.state == "suspected_flaky" or (prob is not None and prob >= _QA_HIGH_RISK_PROB)
        if not is_high:
            continue
        reason = "suspected_flaky" if stab.state == "suspected_flaky" else ("prior_failures" if fails > 0 else "active_model_high_risk")
        elevated.append({
            "case_id": cid,
            "file_path": str(rows[-1].get("file_path") or ""),
            "failures": fails,
            "support": len(rows),
            "stability": stab.state,
            "probability": prob,
            "reason": reason,
        })
        scenarios.append(f"Prioritize verification of {cid} ({reason}, failures={fails}/{len(rows)})")
    elevated.sort(key=lambda c: (-(c["probability"] if c["probability"] is not None else 0.0), -c["failures"], c["case_id"]))
    return elevated, scenarios


def consult_qa_planning_risk(
    target_files: Optional[List[str]],
    repo_root: str = _REPO_ROOT,
    *,
    env: Optional[str] = None,
    max_model_age_sec: int = DEFAULT_MAX_MODEL_AGE_SEC,
    now_ns: Optional[int] = None,
) -> Dict[str, Any]:
    """Read scoped QA case history and active model risk without writing files or running tests."""
    import sqlite3
    import time
    from tools.orchestration import qa_history, qa_workflow_bridge as bridge

    principal = bridge.WorkflowPrincipal(workflow="super-plan", rights=frozenset({"read"}))
    bridge.check_right(principal, "read")
    eff_now = int(now_ns if now_ns is not None else time.time_ns())
    resolved = Path(repo_root).resolve()
    files = list(target_files or [])

    try:
        runs = qa_history.list_runs(resolved, limit=100, env=env, include_excluded=False)
        attempts = qa_history.load_attempts(resolved, env=env, include_excluded=False)
    except (OSError, ValueError, sqlite3.Error) as exc:
        pr = PlanningRisk(snapshot_id="", model_id="rules_baseline", source="history_inaccessible", reasons=(str(exc),))
        return {
            "planning_risk": asdict(pr),
            "snapshot_id": "",
            "model_id": "rules_baseline",
            "source": "history_inaccessible",
            "evidence_age_sec": None,
            "support": 0,
            "reasons": list(pr.reasons),
            "elevated_cases": [],
            "suggested_scenarios": [],
            "fallback_used": True,
            "runner_invocations": bridge.get_runner_invocations(),
        }

    if not runs:
        pr = PlanningRisk(snapshot_id="", model_id="rules_baseline", source="fresh_project", reasons=("no_qa_history",))
        return {
            "planning_risk": asdict(pr),
            "snapshot_id": "",
            "model_id": "rules_baseline",
            "source": "fresh_project",
            "evidence_age_sec": None,
            "support": 0,
            "reasons": list(pr.reasons),
            "elevated_cases": [],
            "suggested_scenarios": [],
            "fallback_used": True,
            "runner_invocations": bridge.get_runner_invocations(),
        }

    latest_run = runs[0]
    snapshot_id = str(latest_run.get("run_id") or "")
    evidence_age_sec = max(0, int((eff_now - int(latest_run.get("started_ns") or eff_now)) / 1e9))
    matched = _match_affected_qa_attempts(attempts, files)
    source, model_id, artifact, fallback_used, reasons = _resolve_planning_model(resolved, eff_now, max_model_age_sec)
    elevated_cases, suggested_scenarios = _build_elevated_qa_cases(matched, artifact, eff_now)
    if elevated_cases:
        reasons.append(f"elevated_cases:{len(elevated_cases)}")
    pr = PlanningRisk(snapshot_id=snapshot_id, model_id=model_id, source=source, reasons=tuple(reasons))
    return {
        "planning_risk": asdict(pr),
        "snapshot_id": snapshot_id,
        "model_id": model_id,
        "source": source,
        "evidence_age_sec": evidence_age_sec,
        "support": len(matched),
        "reasons": list(pr.reasons),
        "elevated_cases": elevated_cases,
        "suggested_scenarios": suggested_scenarios,
        "fallback_used": fallback_used,
        "runner_invocations": bridge.get_runner_invocations(),
    }


@dataclass(frozen=True)
class RiskMetricDTO:
    fan_in: int
    cross_boundary: bool
    state_mutation: bool
    history_drift: float
    critical_path: bool = False
    blast_radius: int = 0
    fan_cap: int = 32
    hard_critical: bool = False
    graph_unknown: bool = False
    transitive_fan_in: int = 0
    coupling_memory_penalty: float = 0.0
    recommended_model: str = ""
    detected_host: str = ""
    qa_planning_risk: Optional[Dict[str, Any]] = None

    @property
    def risk_score(self) -> float:
        eff_fan_in = self.blast_radius if self.blast_radius > 0 else self.fan_in
        cap = max(self.fan_cap, 2)
        blast = min(1.0, math.log2(1 + eff_fan_in) / math.log2(1 + cap))
        base = (
            0.35 * blast +
            0.25 * float(self.cross_boundary) +
            0.25 * float(self.state_mutation) +
            0.15 * min(1.0, max(0.0, self.history_drift))
        )
        if self.hard_critical:
            base = max(base, 0.70)
        elif self.critical_path:
            base = max(base, 0.40)
        if self.graph_unknown:
            base = max(base, 0.40)
        return round(min(1.0, max(0.0, base)), 3)


def _estimate_fallback_fan_in(files: List[str], repo_root: str) -> int:
    """Fallback static filename reference scan when CallGraphIndexer is unavailable."""
    tools_dir = os.path.join(repo_root, "tools")
    if not os.path.isdir(tools_dir):
        return 0
    code_exts = (".py", ".ts", ".js", ".java", ".groovy")
    patterns: List[Tuple[str, re.Pattern[str]]] = []
    for f in files:
        if not f.lower().endswith(code_exts):
            continue
        base_name = os.path.basename(f)
        stem = os.path.splitext(base_name)[0]
        if len(stem) > 2:
            patterns.append((base_name, re.compile(rf"\b{re.escape(stem)}\b")))
    if not patterns:
        return 0

    hits = 0
    for root, _, dirfiles in os.walk(tools_dir):
        for df in dirfiles:
            if not df.endswith(".py"):
                continue
            try:
                content = open(os.path.join(root, df), "r", encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            hits += sum(1 for base_name, pat in patterns if df != base_name and pat.search(content))
    return hits


def _compute_manual_req_boost(files: List[str], repo_root: str, profile: str) -> int:
    """Counts structured requirement IDs across manual spec targets to size blast radius."""
    if profile != "manual":
        return 0
    from tools.manual.manual_pipeline_adapter import extract_manual_spec_inventory

    boost = 0
    for f in files:
        if f.lower().endswith((".md", ".feature")):
            boost += len(extract_manual_spec_inventory(f, repo_root=repo_root).requirement_ids)
    return boost


def calculate_risk_routing(
    task: str,
    target_files: Optional[List[str]] = None,
    repo_root: str = _REPO_ROOT,
    profile: str = "code",
    host: Optional[str] = None,
) -> Tuple[PlanningTier, RiskMetricDTO]:
    """Calculates deterministic RiskScore (0 LLM token) and routes to optimal planning tier."""
    if profile not in ("code", "manual"):
        raise ValueError(f"Unsupported profile '{profile}'; expected 'code' or 'manual'.")
    files = target_files or []
    cfg = _get_planning_config(repo_root)
    hard_paths = set(cfg.get("hard_critical_paths", HARD_CRITICAL_PATHS))
    soft_paths = set(cfg.get("soft_critical_paths", SOFT_CRITICAL_PATHS))
    fan_cap = int(cfg.get("fan_cap", 32))

    task_tokens = tokenize_text(task)
    file_tokens: Set[str] = set()
    for f in files:
        file_tokens.update(tokenize_text(f))
    all_tokens = task_tokens | file_tokens

    # 1. CrossBoundary detection: touches Public API, DB schema, Auth, or Shared Standards
    cross_boundary_keywords = {
        "api", "endpoint", "schema", "migration", "auth", "token", "jwt",
        "credential", "permission", "shared", "public", "protocol", "standard"
    }
    cross_boundary = bool(all_tokens & cross_boundary_keywords)
    for f in files:
        f_lower = f.lower().replace("\\", "/")
        if any(kw in f_lower for kw in ("api", "schema", "auth", "standards/", "models/", "routes/")):
            cross_boundary = True
            break

    # 2. StateMutation detection: concurrency, lock, db write, payments, cache flush
    state_mutation_keywords = {
        "concurrency", "async", "thread", "mutex", "lock", "race", "state",
        "mutate", "database", "db", "migration", "ledger", "payment", "transaction", "queue"
    }
    state_mutation = bool(all_tokens & state_mutation_keywords)

    # 3. Critical Path detection via whole-word token matching
    hard_critical = bool(all_tokens & hard_paths)
    soft_critical = bool(all_tokens & soft_paths)
    critical_path = hard_critical or soft_critical

    # 4. HistoryDrift & CouplingMemory from project_state.json
    history_drift = 0.1
    coupling_memory_raw: Dict[str, float] = {}
    state_path = os.path.join(repo_root, "project_state.json")
    if os.path.isfile(state_path):
        try:
            with open(state_path, "r", encoding="utf-8") as fh:
                sdata = json.load(fh)
            history_drift = float(sdata.get("plan_calibration", {}).get("last_drift_ratio", 0.1))
            raw_cm = sdata.get("coupling_memory", {})
            if isinstance(raw_cm, dict):
                coupling_memory_raw = {
                    str(k).replace("\\", "/"): float(v)
                    for k, v in raw_cm.items()
                    if isinstance(v, (int, float))
                }
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            history_drift = 0.1
            coupling_memory_raw = {}

    coupling_memory_penalty = 0.0
    coupling_boost = 0
    if coupling_memory_raw and files:
        by_base = {os.path.basename(k): v for k, v in coupling_memory_raw.items()}
        for f in files:
            norm_f = f.replace("\\", "/").lstrip("./")
            weight = coupling_memory_raw.get(norm_f)
            if weight is None:
                weight = by_base.get(os.path.basename(norm_f), 0.0)
            if weight > 0.0:
                coupling_memory_penalty += weight
                coupling_boost += math.ceil(weight * 3)
        coupling_memory_penalty = round(coupling_memory_penalty, 3)

    # 5. FanIn & 2-hop Transitive Blast Radius calculation: indexed graph of callers/references
    fan_in = 0
    transitive_fan_in = 0
    graph_unknown = False
    try:
        graph = get_or_build_call_graph(repo_root)
        direct_deps: Set[str] = set()
        norm_targets = {f.replace("\\", "/").lstrip("./") for f in files}
        for f in files:
            fan_in += graph.get_fan_in(f)
            direct_deps.update(d.replace("\\", "/") for d in graph.get_dependents(f))
        second_hop: Set[str] = set()
        for dep in direct_deps:
            second_hop.update(d.replace("\\", "/") for d in graph.get_dependents(dep))
        second_hop -= (direct_deps | norm_targets)
        transitive_fan_in = len(second_hop)
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        graph_unknown = bool(files)
        fan_in = _estimate_fallback_fan_in(files, repo_root)

    transitive_boost = int(round(0.5 * transitive_fan_in))
    manual_req_boost = _compute_manual_req_boost(files, repo_root, profile)
    blast_radius = fan_in + transitive_boost + coupling_boost + manual_req_boost + (5 if critical_path else 0)

    provisional_metric = RiskMetricDTO(
        fan_in=fan_in,
        cross_boundary=cross_boundary,
        state_mutation=state_mutation,
        history_drift=history_drift,
        critical_path=critical_path,
        blast_radius=blast_radius,
        fan_cap=fan_cap,
        hard_critical=hard_critical,
        graph_unknown=graph_unknown,
        transitive_fan_in=transitive_fan_in,
        coupling_memory_penalty=coupling_memory_penalty,
    )

    score = provisional_metric.risk_score
    if score < 0.35 and not critical_path and blast_radius < 5 and len(files) <= 2:
        tier = PlanningTier.TIER_0_FAST
    elif score < 0.70 and blast_radius < 10:
        tier = PlanningTier.TIER_1_STANDARD
    else:
        tier = PlanningTier.TIER_2_DEEP

    resolved_host = detect_active_host(repo_root=repo_root, host=host)
    rec_model, _ = _recommend_execution_profile(tier, host=resolved_host)
    qa_risk = consult_qa_planning_risk(files, repo_root=repo_root)
    metric = RiskMetricDTO(
        fan_in=fan_in,
        cross_boundary=cross_boundary,
        state_mutation=state_mutation,
        history_drift=history_drift,
        critical_path=critical_path,
        blast_radius=blast_radius,
        fan_cap=fan_cap,
        hard_critical=hard_critical,
        graph_unknown=graph_unknown,
        transitive_fan_in=transitive_fan_in,
        coupling_memory_penalty=coupling_memory_penalty,
        recommended_model=rec_model,
        detected_host=resolved_host,
        qa_planning_risk=qa_risk,
    )

    return tier, metric


AMBIGUITY_DEFINITIONS = [
    (
        "storage",
        re.compile(r"\b(?:database|db|cache|redis|in-memory|storage|persist)\b", re.I),
        "Which storage or caching mechanism should be selected for this solution?",
        [
            ("in_memory", "In-Memory with LRU cache and thread-safety lock",
             "Counter-Argument: Data lost on process restart; memory overhead if cache is unbounded."),
            ("sqlite", "Persistent SQLite / File-based persistence",
             "Counter-Argument: Increased disk I/O latency; risk of table lock under concurrent multi-process writes."),
            ("redis", "Redis / External Key-Value store",
             "Counter-Argument: Introduces external dependency; network latency and connection timeout risks.")
        ],
        {
            "in_memory": ("in-memory", "lru", "ephemeral", "zero dependency", "no dependency"),
            "sqlite": ("sqlite", "file-based", "relational", "postgres", "postgresql", "mysql"),
            "redis": ("redis", "memcached", "external", "distributed", "cluster")
        }
    ),
    (
        "concurrency",
        re.compile(r"\b(?:async|sync|thread|concurrency|queue|background|worker)\b", re.I),
        "Which concurrency model should be adopted?",
        [
            ("thread_pool", "Bounded thread-pool with exponential backoff",
             "Counter-Argument: Harder to debug race conditions; thread context-switch overhead."),
            ("asyncio", "Native asyncio event-loop",
             "Counter-Argument: Easily blocks on third-party synchronous calls; requires migrating callers to async."),
            ("sync", "Single-threaded synchronous with timeout guard",
             "Counter-Argument: Does not leverage multi-core compute; throughput drops on blocking I/O.")
        ],
        {
            "asyncio": ("async", "asyncio", "event-loop", "coroutine"),
            "thread_pool": ("thread", "thread-pool", "worker", "pool", "parallel"),
            "sync": ("sync", "synchronous", "single-thread", "blocking")
        }
    ),
    (
        "api_contract",
        re.compile(r"\b(?:api|endpoint|contract|interface|breaking|compatibility)\b", re.I),
        "What level of interface backward compatibility is guaranteed?",
        [
            ("backward_compat", "100% Backward-compatible adapter (preserves legacy callers)",
             "Counter-Argument: Accumulates technical debt and long-term adapter maintenance."),
            ("deprecate_warning", "Deprecation warning with semantic version bump",
             "Counter-Argument: Legacy callers may ignore runtime warnings, complicating deprecation."),
            ("hard_break", "Hard break with coordinated caller migration",
             "Counter-Argument: Breaks downstream callers not synchronized with this release.")
        ],
        {
            "backward_compat": ("backward", "compatible", "preserve", "legacy", "adapter"),
            "deprecate_warning": ("deprecate", "warning", "bump"),
            "hard_break": ("breaking", "hard break", "migration", "overhaul")
        }
    ),
    (
        "performance_sla",
        re.compile(r"\b(?:speed|latency|scale|fast|performance|sla|throughput)\b", re.I),
        "What is the primary trade-off priority between execution speed and consistency?",
        [
            ("consistency", "Strict Consistency (Zero Data Loss)",
             "Counter-Argument: Reduced write throughput on hot execution paths."),
            ("speed", "Maximum Speed (Sub-millisecond low-latency, eventual consistency)",
             "Counter-Argument: Stale read window; potential state reconciliation anomalies."),
            ("balanced", "Balanced with Circuit Breaker",
             "Counter-Argument: Increased configuration complexity for trip thresholds and half-open states.")
        ],
        {
            "consistency": ("consistency", "zero data loss", "strict", "atomic", "acid"),
            "speed": ("speed", "latency", "sub-millisecond", "low-latency", "throughput", "eventual"),
            "balanced": ("balanced", "circuit breaker", "hybrid")
        }
    ),
    (
        "auth_security",
        re.compile(r"\b(?:auth|token|jwt|session|oauth|security|credential)\b", re.I),
        "Which authentication or authorization mechanism should be enforced?",
        [
            ("jwt", "Stateless cryptographic JWT tokens with signature validation",
             "Counter-Argument: Cannot immediately revoke token before expiration without blacklist."),
            ("session", "Server-side stateful session store",
             "Counter-Argument: Requires shared session storage in multi-instance deployments."),
            ("api_key", "Static API Key / Secret Token header verification",
             "Counter-Argument: High exposure risk if leaked; lacks fine-grained expiration.")
        ],
        {
            "jwt": ("jwt", "stateless", "bearer"),
            "session": ("session", "cookie", "stateful"),
            "api_key": ("api_key", "static", "header", "secret")
        }
    ),
    (
        "resilience_retry",
        re.compile(r"\b(?:retry|retries|backoff|circuit\s*breaker)\b", re.I),
        "Which retry and fault-tolerance strategy should be used?",
        [
            ("sync_backoff", "Synchronous bounded retry with exponential backoff and jitter",
             "Counter-Argument: Holds caller thread during retry wait windows."),
            ("async_backoff", "Asynchronous non-blocking retry with cancellation token",
             "Counter-Argument: Requires async caller propagation and event-loop lifecycle handling."),
            ("circuit_breaker", "Fail-fast circuit breaker with half-open recovery probe",
             "Counter-Argument: Rejects transient bursts immediately until cooldown expires.")
        ],
        {
            "sync_backoff": ("sync", "synchronous", "bounded", "jitter"),
            "async_backoff": ("async", "asyncio", "non-blocking", "queue"),
            "circuit_breaker": ("circuit", "breaker", "fail-fast", "half-open")
        }
    ),
]


_NEGATION_PREFIX_RE = re.compile(
    r"(?:^|[\s,;(])(?:no|not|without|avoid|avoiding|never|don't|dont|do\s+not|exclude|excluding|instead\s+of|rather\s+than|"
    r"không\s+(?:dùng|sử\s+dụng|xài|cần|chọn)|tránh\s+(?:dùng|sử\s+dụng)|bỏ\s+qua|đừng\s+(?:dùng|sử\s+dụng|xài|chọn)|cấm\s+(?:dùng|sử\s+dụng)|loại\s+trừ|thay\s+vì|"
    r"khong\s+(?:dung|su\s+dung|xai|can|chon)|tranh\s+(?:dung|su\s+dung)|bo\s+qua|dung\s+(?:dung|su\s+dung|xai|chon)|cam\s+(?:dung|su\s+dung)|loai\s+tru|thay\s+vi)\s+(?:any\s+|an?\s+|the\s+|external\s+|using\s+)?$",
    re.IGNORECASE,
)


def _match_keyword_polarity(context: str, kw: str) -> Tuple[bool, bool]:
    """Returns (has_positive_match, has_negated_match) for keyword in context."""
    pat = re.compile(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", re.IGNORECASE)
    has_pos = False
    has_neg = False
    for match in pat.finditer(context):
        prefix = context[max(0, match.start() - 36) : match.start()]
        if _NEGATION_PREFIX_RE.search(prefix):
            has_neg = True
        else:
            has_pos = True
    return has_pos, has_neg


def _parse_decisions_arg(raw: Optional[str]) -> Dict[str, str]:
    """Parses --decisions CLI argument from JSON dict or comma-separated key=value pairs."""
    if not raw or not str(raw).strip():
        return {}
    text = str(raw).strip()
    if text.startswith("{"):
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("--decisions JSON must be an object mapping category to choice.")
        return {str(k).strip(): str(v).strip() for k, v in parsed.items() if str(k).strip() and str(v).strip()}
    result: Dict[str, str] = {}
    for pair in text.split(","):
        if "=" not in pair:
            continue
        k, v = pair.split("=", 1)
        if k.strip() and v.strip():
            result[k.strip()] = v.strip()
    return result


def _evaluate_ambiguity_category(
    category: str,
    question_text: str,
    options_data: List[Tuple[str, str, str]],
    keyword_maps: Dict[str, Tuple[str, ...]],
    full_context: str,
    explicit_decisions: Dict[str, str],
) -> Dict[str, Any]:
    """Resolves polarity, negations, explicit decisions, and counter-arguments for one ambiguity fork."""
    positive_keys: List[str] = []
    negated_keys: Set[str] = set()
    for opt_key, kws in keyword_maps.items():
        hits = [_match_keyword_polarity(full_context, kw) for kw in kws]
        opt_pos = any(p for p, _ in hits)
        opt_neg = any(n for _, n in hits)
        if opt_pos:
            positive_keys.append(opt_key)
        elif opt_neg:
            negated_keys.add(opt_key)

    valid_positives = [k for k in positive_keys if k not in negated_keys]
    remaining_options = [opt_key for opt_key, _, _ in options_data if opt_key not in negated_keys]

    chosen_key: Optional[str] = None
    resolved_by_invariant = False
    resolved_by_decision = False
    dec_val = explicit_decisions.get(category.lower())
    if dec_val:
        opt_keys = [opt_key for opt_key, _, _ in options_data]
        matched_dec = next(
            (ok for ok in opt_keys if ok.lower() == dec_val.lower() or dec_val.lower() in ok.lower()),
            None,
        )
        chosen_key = matched_dec or (opt_keys[0] if opt_keys else None)
        resolved_by_invariant = True
        resolved_by_decision = True
    elif valid_positives:
        chosen_key = valid_positives[0]
        resolved_by_invariant = True
    elif remaining_options:
        chosen_key = remaining_options[0]
        resolved_by_invariant = len(remaining_options) == 1 and bool(negated_keys)
    elif options_data:
        chosen_key = options_data[0][0]

    counter_args: Dict[str, str] = {}
    options: List[str] = []
    rec_text: Optional[str] = None
    rec_counter = ""

    for opt_key, opt_label, counter_arg in options_data:
        counter_args[opt_label] = counter_arg
        counter_args[f"(Recommended) {opt_label}"] = counter_arg
        if opt_key == chosen_key:
            labeled = f"(Recommended) {opt_label}"
            options.insert(0, labeled)
            rec_text = labeled
            rec_counter = counter_arg
        else:
            options.append(opt_label)

    return {
        "category": category,
        "question": question_text,
        "options": options,
        "recommended": rec_text,
        "resolved_by_invariant": resolved_by_invariant,
        "resolved_by_decision": resolved_by_decision,
        "decision_value": dec_val,
        "excluded_by_negation": sorted(list(negated_keys)),
        "counter_arguments": counter_args,
        "recommended_counter_argument": rec_counter,
    }


MANUAL_AMBIGUITY_DEFINITIONS = [
    (
        "manual_pricing_rounding",
        re.compile(r"\b(?:currency|pricing|rounding|checkout|payment|tax|discount|fx)\b", re.IGNORECASE),
        "Which financial rounding & currency precision policy applies to checkout/pricing test assertions?",
        [
            ("half_even", "Banker's rounding (HALF_EVEN) with integer minor units",
             "Counter-Argument: Requires explicit minor-unit conversion fixtures for zero-decimal currencies like VND/JPY."),
            ("half_up", "Standard commercial HALF_UP rounding to 2 decimal places",
             "Counter-Argument: Can accumulate cumulative rounding drift on multi-item invoices."),
            ("truncate", "Truncate fractional minor units without rounding",
             "Counter-Argument: May mismatch payment gateway settlement amounts."),
        ],
        {
            "half_even": ("half_even", "banker", "minor_units"),
            "half_up": ("half_up", "commercial"),
            "truncate": ("truncate", "floor"),
        },
    ),
    (
        "manual_otp_lockout",
        re.compile(r"\b(?:otp|mfa|lockout|login|auth|password|session)\b", re.IGNORECASE),
        "Which OTP expiry and brute-force lockout boundary applies to authentication manual test cases?",
        [
            ("hard_lockout", "60s OTP TTL and 15-minute lockout after 5 consecutive failures",
             "Counter-Argument: Can cause temporary self-lockout for legitimate users mistyping SMS codes."),
            ("backoff", "120s OTP TTL with exponential backoff and no hard lockout",
             "Counter-Argument: Requires rate-limit telemetry assertions instead of deterministic HTTP 429 lockout."),
            ("admin_unlock", "Strict 30s OTP TTL with permanent admin-unlock lockout",
             "Counter-Argument: High support overhead and slower manual test teardown."),
        ],
        {
            "hard_lockout": ("60s", "5_attempts", "lockout"),
            "backoff": ("backoff", "exponential"),
            "admin_unlock": ("admin_unlock", "permanent"),
        },
    ),
    (
        "manual_rbac_roles",
        re.compile(r"\b(?:rbac|role|permission|admin|idor|access|tenant)\b", re.IGNORECASE),
        "Which RBAC/IDOR denial contract applies when an unauthorized actor accesses another user's resource?",
        [
            ("http_403", "Return HTTP 403 Forbidden with zero resource data leakage",
             "Counter-Argument: Reveals resource existence on predictable IDs unless paired with UUIDs."),
            ("http_404", "Return HTTP 404 Not Found to mask resource existence",
             "Counter-Argument: Harder for QA to distinguish genuine missing records from authorization denials."),
            ("redirect", "Redirect browser to /unauthorized without API error payload",
             "Counter-Argument: Unsuitable for REST/GraphQL API clients expecting JSON status codes."),
        ],
        {
            "http_403": ("403", "forbidden"),
            "http_404": ("404", "mask"),
            "redirect": ("redirect", "unauthorized"),
        },
    ),
]


def check_ambiguities(
    task_description: str,
    invariants: Optional[List[str]] = None,
    decisions: Optional[Dict[str, str]] = None,
    profile: str = "code",
) -> List[Dict[str, Any]]:
    """Analyzes task description to identify architectural or business-rule forks with recommendations."""
    if profile not in ("code", "manual"):
        raise ValueError(f"Unsupported profile '{profile}'; expected 'code' or 'manual'.")
    questions: List[Dict[str, Any]] = []
    norm_dto = normalize_bilingual_intent(task_description or "")
    canonical_task = norm_dto.canonical_text
    inv_text = " ".join(invariants or []).lower()
    full_context = f"{canonical_task.lower()} {inv_text}"
    explicit_decisions = {
        str(k).strip().lower(): str(v).strip()
        for k, v in (decisions or {}).items()
        if str(k).strip() and str(v).strip()
    }

    active_defs: Any = MANUAL_AMBIGUITY_DEFINITIONS if profile == "manual" else AMBIGUITY_DEFINITIONS
    for category, pattern, question_text, options_data, keyword_maps in active_defs:
        if category == "auth_security" and is_non_auth_token_context(task_description or ""):
            if not re.search(r"\b(?:auth|jwt|session|oauth|security|credential)\b", canonical_task, re.I):
                continue
        if not pattern.search(canonical_task):
            continue
        questions.append(
            _evaluate_ambiguity_category(
                category, question_text, options_data, keyword_maps, full_context, explicit_decisions
            )
        )
        if len(questions) >= 3:
            break

    if not questions and norm_dto.needs_clarification and norm_dto.clarifying_questions:
        questions.extend(dict(q) for q in norm_dto.clarifying_questions)

    return questions


def assess_intent_clarity(
    task: str,
    target_files: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Evaluates whether a task prompt has sufficient technical signal or requires user clarification."""
    files = target_files or []
    norm_dto = normalize_bilingual_intent(task or "")
    if files:
        return {
            "needs_clarification": False,
            "reason": None,
            "matched_domain_tokens": list(norm_dto.matched_domain_tokens),
            "clarifying_questions": [],
            "ambiguous_context": False,
            "context_conflicts": [],
        }
    needs_clarification = bool(norm_dto.needs_clarification)
    return {
        "needs_clarification": needs_clarification,
        "reason": (
            "Unmapped colloquial or underspecified prompt lacks technical domain anchors or target files."
            if needs_clarification
            else None
        ),
        "matched_domain_tokens": list(norm_dto.matched_domain_tokens),
        "clarifying_questions": list(norm_dto.clarifying_questions) if needs_clarification else [],
        "ambiguous_context": bool(norm_dto.ambiguous_context),
        "context_conflicts": list(norm_dto.context_conflicts),
    }


def extract_file_signatures(filepath: str) -> Dict[str, Any]:
    """Extracts top-level class and function signatures with AST Structural Anchors across Python, TS, JS, Java, Groovy."""
    if not os.path.isfile(filepath):
        return {"exists": False, "signatures": []}

    try:
        res = parse_polyglot_signatures(filepath)
        sigs = res.get("signatures", [])
        return {
            "exists": True,
            "language": res.get("language", "unknown"),
            "signatures": sigs[:5],
            "symbols": res.get("symbols", [])
        }
    except Exception as e:
        return {"exists": True, "error": str(e), "signatures": []}


_TIER_TO_FSM_STAGE: Dict[PlanningTier, str] = {
    PlanningTier.TIER_0_FAST: "DISCOVERY",
    PlanningTier.TIER_1_STANDARD: "CODE_SYNTHESIS",
    PlanningTier.TIER_2_DEEP: "AUTOPSY_HEAL",
}


def synthesize_cognitive_planning_brief(
    task: str,
    tier: PlanningTier = PlanningTier.TIER_1_STANDARD,
    *,
    step_back_cls: Any = None,
    self_discover_cls: Any = None,
) -> Dict[str, Any]:
    """Synthesizes Step-Back principles, Self-Discover primitives, and DynamicBudget allocation."""
    normalized_task = (task or "").strip() or "general software task"

    governing_principles: List[str] = []
    try:
        sb_res = (step_back_cls or StepBackEngine)().run(normalized_task)
        raw_principles = sb_res.get("step_back_abstraction", {}).get("governing_principles", [])
        for p in raw_principles:
            name = str(p.get("principle_name", "")).strip()
            inv = str(p.get("core_invariant", "")).strip()
            if name and inv:
                governing_principles.append(f"{name}: {inv}")
            elif name:
                governing_principles.append(name)
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        governing_principles = []
    if not governing_principles:
        governing_principles = [
            "Clean Separation of Concerns: Preserve single responsibility and invariant boundaries."
        ]

    selected_primitives: List[str] = []
    try:
        sd_res = (self_discover_cls or SelfDiscoverEngine)().run(normalized_task, top_k=3)
        for mod in sd_res.get("selected_primitives", []):
            mod_id = str(mod.get("id", "")).strip()
            mod_name = str(mod.get("name", "")).strip()
            if mod_id and mod_name:
                selected_primitives.append(f"{mod_id}: {mod_name}")
            elif mod_name or mod_id:
                selected_primitives.append(mod_name or mod_id)
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        selected_primitives = []
    if not selected_primitives:
        selected_primitives = [
            "MOD_FIRST_PRINCIPLES: First Principles Abstraction"
        ]

    fsm_stage = _TIER_TO_FSM_STAGE.get(tier, "DISCOVERY")
    budget = DynamicBudgetEngine.resolve_budget(fsm_stage=fsm_stage)

    return {
        "governing_principles": governing_principles,
        "selected_primitives": selected_primitives,
        "thinking_budget": int(budget.get("thinking_budget", 0)),
        "max_tokens": int(budget.get("max_tokens", 256)),
        "task_category": str(budget.get("task_type", "mechanical")),
    }


def _format_cognitive_grounding_block(brief: Dict[str, Any]) -> str:
    """Formats a compact Cognitive Grounding & Budget markdown block compatible with plan sentinels."""
    principles_str = "; ".join(brief.get("governing_principles", [])[:2])
    primitives_str = ", ".join(brief.get("selected_primitives", [])[:3])
    return (
        "## Cognitive Grounding & Budget\n"
        f"- **Step-Back Principles:** {principles_str}\n"
        f"- **Self-Discover Primitives:** {primitives_str}\n"
        f"- **DynamicBudget Allocation:** category=`{brief['task_category']}` | "
        f"thinking_budget=`{brief['thinking_budget']}` | max_tokens=`{brief['max_tokens']}`"
    )


def _collect_local_research_chunks(
    task: str,
    target_files: Optional[List[str]],
    effective_root: str,
    max_chunks: int = 24,
) -> Tuple[EvidenceChunk, ...]:
    """Collects bounded local documentation and target-file paragraphs as offline EvidenceChunk records."""
    root_path = Path(effective_root).resolve()
    candidates: List[Tuple[str, Path]] = []
    seen: Set[str] = set()

    def _add_candidate(path: Path) -> None:
        try:
            resolved = path.resolve()
            if not resolved.is_file() or not resolved.is_relative_to(root_path):
                return
            rel = resolved.relative_to(root_path).as_posix()
        except (OSError, ValueError):
            return
        if rel not in seen:
            seen.add(rel)
            candidates.append((rel, resolved))

    for tf in target_files or []:
        cand = Path(tf) if os.path.isabs(tf) else (root_path / tf)
        _add_candidate(cand)

    adr_dir = root_path / "docs" / "adr"
    if adr_dir.is_dir():
        for p in sorted(adr_dir.glob("ADR-*.md"))[:40]:
            _add_candidate(p)

    docs_dir = root_path / "docs"
    if docs_dir.is_dir():
        for p in sorted(docs_dir.glob("*.md"))[:20]:
            _add_candidate(p)

    for standards_dir in (root_path / "playbooks" / "standards", root_path / "standards"):
        if standards_dir.is_dir():
            for p in sorted(standards_dir.rglob("*.md"))[:20]:
                _add_candidate(p)
            break

    task_tokens = tokenize_text(task)
    scored_chunks: List[Tuple[int, str, EvidenceChunk]] = []
    for rel, file_path in candidates:
        try:
            raw = file_path.read_text(encoding="utf-8", errors="ignore")[:4000]
        except OSError:
            continue
        source_url = f"https://synapse.local/{quote(rel, safe='/')}"
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", raw) if len(p.strip()) >= 20]
        if not paragraphs and raw.strip():
            paragraphs = [raw.strip()]
        for idx, para in enumerate(paragraphs[:4], 1):
            clean_para = " ".join(para.split())[:600]
            overlap = len(task_tokens & tokenize_text(clean_para)) if task_tokens else 0
            chunk = EvidenceChunk(
                chunk_id=f"{rel}#p{idx}",
                source_url=source_url,
                text=clean_para,
            )
            scored_chunks.append((overlap, chunk.chunk_id, chunk))

    scored_chunks.sort(key=lambda item: (-item[0], item[1]))
    return tuple(chunk for _, _, chunk in scored_chunks[:max(1, max_chunks)])


@dataclass(frozen=True)
class WorkflowResearchCueDTO:
    """Recommends external web/doc research when local codebase evidence is empty."""

    external_research_recommended: bool
    local_learnings_count: int
    reason: str
    suggested_queries: Tuple[str, ...] = ()
    external_research_status: str = "PENDING_EXTERNAL_RESEARCH"
    complexity_tier: ComplexityTier = "narrow"
    recommended_tracks: int = 2
    step_budget_per_track: int = 10
    model_capped: bool = False
    sub_questions: Tuple[str, ...] = ()


_EXTERNAL_RESEARCH_KEYWORDS = (
    "sdk",
    "oauth",
    "openapi",
    "stripe",
    "webhook",
    "graphql",
    "grpc",
    "library",
    "external api",
    "third-party",
    "third party",
    "documentation",
    "rfc",
)
_THINKING_MODEL_HEURISTICS = ("thinking", "reasoning", "deep_architect", "o1", "o3", "r1")


def _is_thinking_or_slow_model(model_id: Optional[str]) -> bool:
    """Consults ModelRegistry.supports_thinking with a safe offline fallback heuristic."""
    cleaned = str(model_id or "").strip()
    if not cleaned:
        return False
    spec = ModelRegistry().get_model(cleaned)
    if spec is not None:
        return bool(spec.supports_thinking)
    lowered = cleaned.casefold()
    return any(token in lowered for token in _THINKING_MODEL_HEURISTICS)


def evaluate_external_research_cue(
    task: str,
    local_learnings_count: int,
    *,
    model_id: Optional[str] = None,
    step_budget: int = 10,
) -> WorkflowResearchCueDTO:
    """Triggers an external research recommendation when local evidence is insufficient."""
    clean_task = " ".join((task or "").split()).strip()
    lowered = clean_task.lower()
    slow_model = _is_thinking_or_slow_model(model_id)
    tracks = plan_research_tracks(
        clean_task or "external integration official documentation",
        slow_or_high_thinking=slow_model,
        step_budget=step_budget,
    )
    unbounded_tracks = plan_research_tracks(
        clean_task or "external integration official documentation",
        slow_or_high_thinking=False,
        step_budget=step_budget,
    )
    complexity_tier: ComplexityTier = "broad" if len(unbounded_tracks) >= 3 else "narrow"
    model_capped = bool(slow_model and complexity_tier == "broad" and len(tracks) < len(unbounded_tracks))
    sub_questions = tuple(track.sub_question for track in tracks)

    if int(local_learnings_count) > 0:
        return WorkflowResearchCueDTO(
            external_research_recommended=False,
            local_learnings_count=int(local_learnings_count),
            reason="Local codebase and documentation chunks produced sufficient evidence.",
            suggested_queries=(),
            external_research_status="LOCAL_SUFFICIENT",
            complexity_tier=complexity_tier,
            recommended_tracks=len(tracks),
            step_budget_per_track=step_budget,
            model_capped=model_capped,
            sub_questions=sub_questions,
        )
    matched = [kw for kw in _EXTERNAL_RESEARCH_KEYWORDS if kw in lowered]
    if matched or not clean_task:
        base_query = clean_task[:120] if clean_task else "external integration official documentation"
        queries = (
            f"{base_query} official documentation",
            f"{base_query} best practices security edge cases",
        )
        return WorkflowResearchCueDTO(
            external_research_recommended=True,
            local_learnings_count=0,
            reason=f"Local research yielded 0 learnings and task references external terms ({', '.join(matched) or 'external dependency'}).",
            suggested_queries=queries,
            external_research_status="PENDING_EXTERNAL_RESEARCH",
            complexity_tier=complexity_tier,
            recommended_tracks=len(tracks),
            step_budget_per_track=step_budget,
            model_capped=model_capped,
            sub_questions=sub_questions,
        )
    return WorkflowResearchCueDTO(
        external_research_recommended=True,
        local_learnings_count=0,
        reason="Local research yielded 0 learnings; consider targeted web/doc lookup if external behavior is assumed.",
        suggested_queries=(f"{clean_task[:120]} documentation",),
        external_research_status="PENDING_EXTERNAL_RESEARCH",
        complexity_tier=complexity_tier,
        recommended_tracks=len(tracks),
        step_budget_per_track=step_budget,
        model_capped=model_capped,
        sub_questions=sub_questions,
    )


def run_pre_plan_research(
    task: str,
    target_files: Optional[List[str]] = None,
    repo_root: Optional[str] = None,
    adr_dir: Optional[str] = None,
    max_context_words: int = 2000,
    model_id: Optional[str] = None,
    step_budget: int = 10,
    high_stakes: bool = False,
) -> Dict[str, Any]:
    """Runs offline DeepResearchTree, STORM multi-perspective synthesis, and ADR novelty checking before planning."""
    effective_root = repo_root or _REPO_ROOT
    clean_topic = " ".join((task or "").splitlines()).strip() or "Planning Task"
    resolved_adr_dir = Path(adr_dir) if adr_dir else (Path(effective_root) / "docs" / "adr")

    novelty_dto = NoveltyCheckedIdeaGenerator(archive=resolved_adr_dir).evaluate(clean_topic)
    chunks = _collect_local_research_chunks(clean_topic, target_files, effective_root)
    slow_model = _is_thinking_or_slow_model(model_id)
    research_res = DeepResearchTree().research_governed(
        clean_topic,
        lambda _query: chunks,
        slow_or_high_thinking=slow_model,
        step_budget=step_budget,
        high_stakes=high_stakes,
        max_context_words=max_context_words,
    )
    storm_res = StormKnowledgeSynthesizer().synthesize_from_learnings(
        clean_topic,
        research_res.learnings,
        remaining_gaps=research_res.remaining_gaps,
        include_executive_summary=True,
    )
    citations = sorted({url for item in research_res.learnings for url in item.citations})
    research_cue = evaluate_external_research_cue(
        clean_topic,
        research_res.learnings_count,
        model_id=model_id,
        step_budget=step_budget,
    )
    return {
        "topic": clean_topic,
        "novelty": asdict(novelty_dto),
        "deep_research": {
            "visited_queries": list(research_res.visited_queries),
            "learnings_count": research_res.learnings_count,
            "kept_chunks": research_res.kept_chunks,
            "words_used": research_res.words_used,
            "citations": citations,
            "track_outcomes": [asdict(outcome) for outcome in research_res.track_outcomes],
            "remaining_gaps": list(research_res.remaining_gaps),
            "followup_passes_used": research_res.followup_passes_used,
            "high_stakes_verified": research_res.high_stakes_verified,
            "model_capped": research_res.model_capped,
        },
        "storm_synthesis": {
            "persona_count": storm_res.persona_count,
            "node_count": storm_res.node_count,
            "verified_citations": storm_res.verified_citations,
            "report": storm_res.report,
            "conflicts": [asdict(conflict) for conflict in storm_res.conflicts],
            "remaining_gaps": list(storm_res.remaining_gaps),
            "top_line_summary": storm_res.top_line_summary,
        },
        "external_research_status": research_cue.external_research_status,
        "research_cue": asdict(research_cue),
    }


def _format_pre_plan_research_block(research_brief: Dict[str, Any]) -> str:
    """Formats a compact Pre-Plan Research & Novelty Grounding markdown section."""
    novelty = research_brief.get("novelty", {})
    deep = research_brief.get("deep_research", {})
    storm = research_brief.get("storm_synthesis", {})
    is_novel = bool(novelty.get("is_novel", True))
    closest = novelty.get("closest_existing_id") or "None"
    sim = float(novelty.get("max_similarity", 0.0))
    if is_novel:
        novelty_line = f"NOVEL (max_similarity=`{sim:.3f}`, closest=`{closest}`)"
    else:
        novelty_line = (
            f"DUPLICATE / OVERLAP WARNING — matches `{closest}` "
            f"(max_similarity=`{sim:.3f}`; review prior ADR before proceeding)"
        )
    citations = deep.get("citations") or []
    sources_str = ", ".join(f"`{src}`" for src in citations[:5]) if citations else "None (no matching local docs indexed)"
    cue = research_brief.get("research_cue") or {}
    tracks = deep.get("track_outcomes") or []
    conflicts = storm.get("conflicts") or []
    gaps = storm.get("remaining_gaps") or deep.get("remaining_gaps") or []
    lines = [
        "## Pre-Plan Research & Novelty Grounding",
        f"- **ADR Novelty Check:** {novelty_line}",
        f"- **Deep Research Evidence:** learnings=`{deep.get('learnings_count', 0)}` | "
        f"kept_chunks=`{deep.get('kept_chunks', 0)}` | words_used=`{deep.get('words_used', 0)}` | "
        f"tracks=`{len(tracks)}` | model_capped=`{bool(deep.get('model_capped', False))}` | "
        f"followup_passes=`{deep.get('followup_passes_used', 0)}`",
        f"- **STORM Multi-Perspective Synthesis:** personas=`{storm.get('persona_count', 0)}` | "
        f"nodes=`{storm.get('node_count', 0)}` | verified_citations=`{storm.get('verified_citations', 0)}` | "
        f"Unresolved=`{len(conflicts)} conflicts, {len(gaps)} gaps`",
        f"- **Cited Sources:** {sources_str}",
    ]
    if cue.get("external_research_recommended"):
        cue_queries = "; ".join(str(q) for q in (cue.get("suggested_queries") or [])[:3])
        cue_status = str(cue.get("external_research_status", "PENDING_EXTERNAL_RESEARCH"))
        lines.append(
            f"- **External Research Cue:** pending (`status={cue_status}`; "
            f"{cue.get('reason', 'local evidence empty')}"
            + (f"; queries: {cue_queries}" if cue_queries else "")
            + ")"
        )
    return "\n".join(lines)


_HOST_ALIASES: Dict[str, str] = {
    "antigravity": "antigravity",
    "agy": "antigravity",
    "gemini": "antigravity",
    "codex": "codex",
    "openai-codex": "codex",
    "openai": "codex",
    "claude": "claude",
    "claude-code": "claude",
    "claudecode": "claude",
    "anthropic": "claude",
    "cursor": "cursor",
    "copilot": "copilot",
    "github-copilot": "copilot",
    "windsurf": "windsurf",
    "codeium": "windsurf",
    "deepseek": "deepseek",
    "local": "local",
    "local_openai": "local",
    "ollama": "local",
    "vllm": "local",
}

_CODEX_ENV_VARS = (
    "CODEX_THREAD_ID",
    "CODEX_CI",
    "CODEX_SANDBOX",
    "CODEX_SANDBOX_NETWORK_DISABLED",
    "CODEX_MANAGED_BY_NPM",
    "CODEX_MANAGED_BY_BUN",
    "CODEX_HOME",
    "CODEX_MODEL",
    "OPENAI_CODEX",
)

_CLAUDE_ENV_VARS = (
    "CLAUDECODE",
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_MAX_OUTPUT_TOKENS",
    "CLAUDE_MODEL",
)

_ANTIGRAVITY_ENV_VARS = (
    "ANTIGRAVITY_AGENT",
    "ANTIGRAVITY_CLI_ALIAS",
    "AGY_ACCOUNT",
)

_HOST_EXECUTION_PROFILES: Dict[Tuple[str, PlanningTier], Tuple[str, str]] = {
    ("antigravity", PlanningTier.TIER_0_FAST): (
        "Gemini 4 Hydrogen (Medium)",
        "Low-risk <= 2-file change; Medium thinking balances turnaround speed and accuracy.",
    ),
    ("antigravity", PlanningTier.TIER_1_STANDARD): (
        "Gemini 4 Hydrogen (High)",
        "Standard multi-step Single-Agent /solo plan; High thinking ensures Red->Blue->Purple rigor.",
    ),
    ("antigravity", PlanningTier.TIER_2_DEEP): (
        "Gemini 4 Neon (High)",
        "High-risk / multi-module DAG; High thinking prevents architectural and concurrency drift.",
    ),
    ("codex", PlanningTier.TIER_0_FAST): (
        "GPT-6-Luna / GPT-6.2-Sol (Reasoning: medium)",
        "Low-risk <= 2-file change; medium reasoning effort balances turnaround speed and accuracy.",
    ),
    ("codex", PlanningTier.TIER_1_STANDARD): (
        "GPT-6.2-Sol (Reasoning: high)",
        "Standard multi-step Single-Agent /solo plan; high reasoning ensures Red->Blue->Purple rigor.",
    ),
    ("codex", PlanningTier.TIER_2_DEEP): (
        "GPT-6.2-Astra (Reasoning: high / xhigh)",
        "High-risk / multi-module DAG; Astra with high/xhigh reasoning prevents architectural and concurrency drift.",
    ),
    ("claude", PlanningTier.TIER_0_FAST): (
        "Claude Sonnet 5.5 (Effort: medium)",
        "Low-risk <= 2-file change; medium effort balances turnaround speed and accuracy.",
    ),
    ("claude", PlanningTier.TIER_1_STANDARD): (
        "Claude Sonnet 5.5 (Effort: high)",
        "Standard multi-step Single-Agent /solo plan; high effort ensures Red->Blue->Purple rigor.",
    ),
    ("claude", PlanningTier.TIER_2_DEEP): (
        "Claude Opus 5.5 / Fable 5.2 (Effort: high / xhigh)",
        "High-risk / multi-module DAG; Opus 5.5 / Fable 5.2 with high/xhigh effort prevents architectural and concurrency drift.",
    ),
    ("cursor", PlanningTier.TIER_0_FAST): (
        "Claude Haiku 5.5 / GPT-6-Luna (Fast)",
        "Low-risk <= 2-file change in Cursor IDE.",
    ),
    ("cursor", PlanningTier.TIER_1_STANDARD): (
        "Claude Sonnet 5.5 / GPT-6.2-Sol (High)",
        "Standard multi-step /solo plan in Cursor IDE.",
    ),
    ("cursor", PlanningTier.TIER_2_DEEP): (
        "Claude Opus 5.5 / GPT-6.2-Astra (High)",
        "High-risk multi-module DAG in Cursor IDE.",
    ),
    ("copilot", PlanningTier.TIER_0_FAST): (
        "GPT-6-Luna / Claude Haiku 5.5 (Fast)",
        "Low-risk <= 2-file change in GitHub Copilot.",
    ),
    ("copilot", PlanningTier.TIER_1_STANDARD): (
        "GPT-6.2-Sol / Claude Sonnet 5.5 (High)",
        "Standard multi-step /solo plan in GitHub Copilot.",
    ),
    ("copilot", PlanningTier.TIER_2_DEEP): (
        "GPT-6.2-Astra / Claude Opus 5.5 (High)",
        "High-risk multi-module DAG in GitHub Copilot.",
    ),
    ("windsurf", PlanningTier.TIER_0_FAST): (
        "Claude Haiku 5.5 / Gemini 3.8 Flash (Fast)",
        "Low-risk <= 2-file change in Windsurf Cascade.",
    ),
    ("windsurf", PlanningTier.TIER_1_STANDARD): (
        "Claude Sonnet 5.5 / Gemini 4 Hydrogen (High)",
        "Standard multi-step /solo plan in Windsurf Cascade.",
    ),
    ("windsurf", PlanningTier.TIER_2_DEEP): (
        "Claude Opus 5.5 / Gemini 4 Neon (High)",
        "High-risk multi-module DAG in Windsurf Cascade.",
    ),
    ("deepseek", PlanningTier.TIER_0_FAST): (
        "DeepSeek-V4.1-Flash (Fast)",
        "Low-risk <= 2-file change on DeepSeek fast explorer.",
    ),
    ("deepseek", PlanningTier.TIER_1_STANDARD): (
        "DeepSeek V3 / R1 (Thinking: Medium)",
        "Standard multi-step /solo plan on DeepSeek workhorse.",
    ),
    ("deepseek", PlanningTier.TIER_2_DEEP): (
        "DeepSeek R1 (Thinking: High)",
        "High-risk multi-module DAG on DeepSeek R1 reasoning engine.",
    ),
    ("local", PlanningTier.TIER_0_FAST): (
        "Local Ollama Qwen3-Coder (Fast)",
        "Air-gapped <= 2-file change on local OpenAI-compatible runtime.",
    ),
    ("local", PlanningTier.TIER_1_STANDARD): (
        "Local Ollama Qwen3-Coder (Thinking: Medium)",
        "Air-gapped multi-step /solo plan on local Qwen3-Coder workhorse.",
    ),
    ("local", PlanningTier.TIER_2_DEEP): (
        "Local vLLM DeepSeek-R1-Distill / Ollama Qwen3-Coder (Thinking: High)",
        "Air-gapped multi-module DAG with local reasoning verification.",
    ),
}


def _env_flag_active(name: str) -> bool:
    val = os.environ.get(name, "").strip()
    return bool(val) and val.lower() not in ("0", "false", "no")


def _normalize_host_name(host: Optional[str]) -> Optional[str]:
    if host is None:
        return None
    cleaned = str(host).strip().lower()
    if not cleaned or cleaned == "auto":
        return None
    canonical = _HOST_ALIASES.get(cleaned)
    if canonical is None:
        raise ValueError(
            f"Unsupported host '{host}'; expected 'auto', 'antigravity', 'codex', 'claude', 'cursor', 'copilot', 'windsurf', 'deepseek', or 'local'."
        )
    return canonical


def _infer_host_from_model(active_model: Optional[str]) -> Optional[str]:
    if not active_model or not str(active_model).strip():
        return None
    norm = str(active_model).strip().lower()
    if re.search(
        r"(?<![a-z0-9])(?:codex|gpt-[a-z0-9.-]+|astra|sol|luna|o1|o3(?:-pro|-mini)?|o4(?:-mini)?)(?![a-z0-9])",
        norm,
    ):
        return "codex"
    if re.search(r"(?<![a-z0-9])(?:claude|fable|mythos|opus|opusplan|sonnet|haiku)(?![a-z0-9])", norm):
        return "claude"
    if re.search(r"(?<![a-z0-9])deepseek(?![a-z0-9])", norm) is not None:
        return "deepseek"
    if re.search(r"(?<![a-z0-9])(?:ollama|vllm|local)(?![a-z0-9])", norm) is not None:
        return "local"
    if re.search(r"(?<![a-z0-9])(?:gemini|hydrogen|neon|carbon|argon|flash)(?![a-z0-9])", norm):
        return "antigravity"
    return None


def detect_active_host(
    repo_root: Optional[str] = None,
    host: Optional[str] = None,
    active_model: Optional[str] = None,
) -> str:
    """Auto-detects active AI host across supported runtimes (antigravity, codex, claude, cursor, copilot, windsurf, deepseek, local)."""
    explicit = _normalize_host_name(host)
    if explicit:
        return explicit

    env_host = _normalize_host_name(os.environ.get("SYNAPSE_HOST"))
    if env_host:
        return env_host

    model_host = _infer_host_from_model(active_model)
    if model_host is not None:
        return model_host

    # Runtime session env vars take precedence (even inside an outer IDE terminal or multi-bridge repo)
    if any(_env_flag_active(k) for k in _CODEX_ENV_VARS) or any(
        k.startswith("CODEX_") and _env_flag_active(k) for k in os.environ
    ):
        return "codex"
    if any(_env_flag_active(k) for k in _CLAUDE_ENV_VARS) or any(
        k.startswith("CLAUDE_CODE_") and _env_flag_active(k) for k in os.environ
    ):
        return "claude"
    if _env_flag_active("CURSOR_AGENT"):
        return "cursor"
    if _env_flag_active("WINDSURF_AGENT") or _env_flag_active("CODEIUM_AGENT"):
        return "windsurf"
    if any(_env_flag_active(k) for k in _ANTIGRAVITY_ENV_VARS) or any(
        k.startswith("ANTIGRAVITY_") and _env_flag_active(k) for k in os.environ
    ):
        return "antigravity"

    # Client-workspace fallback (skip when .agent/skills marks a multi-bridge Hub/Antigravity checkout)
    effective_root = repo_root or _REPO_ROOT
    if effective_root and os.path.isdir(effective_root):
        has_antigravity_skills = os.path.isdir(os.path.join(effective_root, ".agent", "skills"))
        if not has_antigravity_skills:
            if os.path.isfile(os.path.join(effective_root, ".codex", "config.toml")):
                return "codex"
            if os.path.isdir(os.path.join(effective_root, ".claude")) or os.path.isfile(
                os.path.join(effective_root, "CLAUDE.md")
            ):
                return "claude"
            if os.path.isfile(os.path.join(effective_root, ".cursor", "rules", "synapse-qa.mdc")) or os.path.isfile(
                os.path.join(effective_root, ".cursorrules")
            ):
                return "cursor"
            if os.path.isdir(os.path.join(effective_root, ".windsurf", "workflows")) or os.path.isfile(
                os.path.join(effective_root, ".windsurfrules")
            ):
                return "windsurf"
            if os.path.isfile(os.path.join(effective_root, ".github", "copilot-instructions.md")):
                return "copilot"
            if os.path.isdir(os.path.join(effective_root, ".agents", "skills")):
                return "codex"

    return "antigravity"


def _classify_active_model_rank(active_model: str) -> int:
    """Maps Antigravity, Codex/OpenAI, and Claude Code model strings to tier ranks 1..3."""
    norm = active_model.strip().lower()

    # Whole-word check prevents 'gemini' from matching 'mini'
    if re.search(r"(?<![a-z0-9])(?:mini|nano|haiku|flash|luna)(?![a-z0-9])", norm):
        return 1
    if re.search(
        r"(?:\((?:low|off|minimal|medium)\)|(?:reasoning|thinking|effort)\s*:\s*(?:low|off|minimal|medium)\b)",
        norm,
    ):
        return 1

    # Rank 3: Deep architectural & flagship / xhigh / max reasoning models
    if re.search(
        r"(?<![a-z0-9])(?:carbon|argon|opus|opusplan|fable|mythos|astra|xhigh|extra-high|ultra|o3-pro)(?![a-z0-9])|neon\s*\(?\s*high\b",
        norm,
    ):
        return 3
    if re.search(r"(?<![a-z0-9])(?:sonnet|sol)(?![a-z0-9])", norm) and re.search(
        r"(?<![a-z0-9])(?:max|xhigh|extra-high)(?![a-z0-9])", norm
    ):
        return 3

    # Rank 2: Standard high-capability workhorse models
    if re.search(
        r"(?<![a-z0-9])(?:sonnet|pro|sol|codex|gpt-6(?:\.\d+)?|gpt-5(?:\.\d+)?|o3|o1|o4)(?![a-z0-9])|(?:hydrogen\s*\(?\s*high|neon\s*\(?\s*medium)\b",
        norm,
    ):
        return 2

    return 1


def _recommend_execution_profile(
    tier: PlanningTier,
    host: Optional[str] = None,
    repo_root: Optional[str] = None,
) -> Tuple[str, str]:
    """Selects a host-aware recommended model and thinking/reasoning level for the plan tier."""
    resolved_host = detect_active_host(repo_root=repo_root, host=host)
    return _HOST_EXECUTION_PROFILES.get(
        (resolved_host, tier),
        _HOST_EXECUTION_PROFILES[("antigravity", PlanningTier.TIER_1_STANDARD)],
    )


def assess_pre_plan_model_fit(
    tier: PlanningTier,
    active_model: Optional[str] = None,
    host: Optional[str] = None,
    repo_root: Optional[str] = None,
    *,
    active_effort: Optional[str] = None,
    entitled: Optional[bool] = None,
) -> Dict[str, Any]:
    """Evaluates whether the active session model matches the required planning tier."""
    resolved_active = active_model
    if resolved_active is None:
        for env_key in ("SYNAPSE_ACTIVE_MODEL", "CODEX_MODEL", "ANTHROPIC_MODEL", "CLAUDE_MODEL"):
            candidate = os.environ.get(env_key, "").strip()
            if candidate:
                resolved_active = candidate
                break

    resolved_host = detect_active_host(repo_root=repo_root, host=host, active_model=resolved_active)
    rec_model, rationale = _recommend_execution_profile(tier, host=resolved_host, repo_root=repo_root)
    if not resolved_active or not resolved_active.strip():
        return {
            "tier": tier.value,
            "detected_host": resolved_host,
            "active_model": None,
            "recommended_model": rec_model,
            "fit_status": "UNSPECIFIED",
            "advice": f"[{resolved_host}] Recommended {rec_model} ({rationale}).",
        }

    active_rank = _classify_active_model_rank(resolved_active)

    required_rank = {
        PlanningTier.TIER_0_FAST: 1,
        PlanningTier.TIER_1_STANDARD: 2,
        PlanningTier.TIER_2_DEEP: 3,
    }.get(tier, 2)

    if active_rank < required_rank:
        fit_status = "UNDER_PROVISIONED"
        advice = f"[{resolved_host}] Upgrade from '{resolved_active}' to '{rec_model}' before drafting {tier.value} plan."
    elif tier == PlanningTier.TIER_0_FAST and active_rank >= 3:
        fit_status = "OVER_PROVISIONED"
        advice = f"[{resolved_host}] Consider stepping down from '{resolved_active}' to '{rec_model}' to conserve tokens."
    else:
        fit_status = "RIGHT_SIZED"
        advice = f"[{resolved_host}] Active model '{resolved_active}' is right-sized for {tier.value}."

    effort = active_effort or os.environ.get("CODEX_MODEL_REASONING_EFFORT")
    if (resolved_host == "codex" and resolved_active.strip().lower() == "gpt-6.3-astra"
            and tier != PlanningTier.TIER_2_DEEP and not effort and entitled is not False):
        advice += " If available, compare a gpt-6.3-astra medium trial on matched tasks before changing defaults."

    return {
        "tier": tier.value,
        "detected_host": resolved_host,
        "active_model": resolved_active,
        "recommended_model": rec_model,
        "fit_status": fit_status,
        "advice": advice,
    }


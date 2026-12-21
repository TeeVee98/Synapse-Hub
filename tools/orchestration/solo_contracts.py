#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/solo_contracts.py — Forensic Receipt & AST Tautology Contracts
----------------------------------------------------------------------------------
Extracted from solo_runner.py to enforce modular single-responsibility boundaries:
  - SignedRedReceipt & HMAC-SHA256 signing / constant-time verification
  - MicroContextPayload & MicroContextExtractor (< 250 token AST slicing)
  - SpeculativeCandidatePrompt & split_cmd_portable
  - AstTautologyAnalyzer & detect_tautological_red (Anti-Cheat Red Verification)
"""

from __future__ import annotations

import ast
from contextlib import redirect_stdout
from dataclasses import asdict, dataclass
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import threading
import unicodedata
from typing import Any, Callable, Dict, List, Literal, Optional, Sequence, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.file_lock import FileLock


@dataclass(frozen=True)
class SignedRedReceipt:
    status: str
    certified_at: str
    commit_hash: str
    normalized_cmd: str
    executed_tests: List[str]
    scenario_coverage: Dict[str, bool]
    test_tree_hash: str
    failure_sha256: str
    ttl_seconds: int
    receipt_hmac: str
    milestone_id: Optional[str] = None
    recertified_from_hmac: Optional[str] = None


@dataclass(frozen=True)
class ScopedRedReceiptDTO:
    """Milestone-scoped Red certification receipt with recertification lineage."""

    milestone_id: str
    status: str
    certified_at: str
    commit_hash: str
    normalized_cmd: str
    test_tree_hash: str
    failure_sha256: str
    ttl_seconds: int
    recertified_from_hmac: Optional[str]
    receipt_hmac: str


def resolve_red_receipt_path(
    repo_root: str,
    milestone_id: Optional[str] = None,
    explicit_path: Optional[str] = None,
    plan_slug: Optional[str] = None,
) -> str:
    """Resolves milestone- and optional plan-slug-scoped Red receipt path with legacy global fallback."""
    if explicit_path and str(explicit_path).strip():
        p = str(explicit_path).strip()
        return p if os.path.isabs(p) else os.path.join(repo_root, p)
    if milestone_id and str(milestone_id).strip():
        safe_id = re.sub(r"[^A-Za-z0-9_\-]", "_", str(milestone_id).strip())
        if plan_slug and str(plan_slug).strip():
            safe_slug = re.sub(r"[^A-Za-z0-9_\-]", "_", str(plan_slug).strip())
            return os.path.join(repo_root, "reports", "solo_receipts", f"{safe_slug}__{safe_id}_red.json")
        return os.path.join(repo_root, "reports", "solo_receipts", f"{safe_id}_red.json")
    return os.path.join(repo_root, "reports", "tdd_red_receipt.json")


def build_plan_slug(task_text: str, max_len: int = 48) -> str:
    """Normalizes task text into a collision-safe ASCII slug for .synapse/plans/<slug>.md."""
    raw = str(task_text or "").strip()
    if not raw:
        return "plan"
    raw = raw.replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFKD", raw)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    if not slug:
        return "plan"
    limit = max(8, int(max_len))
    if len(slug) > limit:
        slug = slug[:limit].rstrip("-")
    return slug or "plan"


def resolve_slugged_plan_path(
    task_text: str,
    repo_root: str,
    explicit_path: Optional[str] = None,
    auto_unique: bool = True,
) -> str:
    """Resolves a collision-free plan path under .synapse/plans/<slug>.md unless explicit_path is given."""
    if explicit_path and str(explicit_path).strip() and str(explicit_path).strip().lower() != "auto":
        p = str(explicit_path).strip()
        return p if os.path.isabs(p) else os.path.join(repo_root, p)

    plans_dir = os.path.join(repo_root, ".synapse", "plans")
    slug = build_plan_slug(task_text)
    candidate = os.path.join(plans_dir, f"{slug}.md")
    if not auto_unique or not os.path.exists(candidate):
        return candidate

    counter = 2
    while True:
        numbered = os.path.join(plans_dir, f"{slug}-{counter}.md")
        if not os.path.exists(numbered):
            return numbered
        counter += 1


def resolve_active_plan_path(
    repo_root: str,
    explicit_path: Optional[str] = None,
) -> Optional[str]:
    """Resolves the active implementation plan: explicit -> SYNAPSE_ACTIVE_PLAN -> root -> latest .synapse/plans/*.md."""
    if explicit_path and str(explicit_path).strip():
        p = str(explicit_path).strip()
        cand = p if os.path.isabs(p) else os.path.join(repo_root, p)
        return cand if os.path.isfile(cand) else None

    env_plan = os.environ.get("SYNAPSE_ACTIVE_PLAN", "").strip()
    if env_plan:
        cand = env_plan if os.path.isabs(env_plan) else os.path.join(repo_root, env_plan)
        if os.path.isfile(cand):
            return cand

    root_plan = os.path.join(repo_root, "implementation_plan.md")
    if os.path.isfile(root_plan):
        return root_plan

    plans_dir = os.path.join(repo_root, ".synapse", "plans")
    if not os.path.isdir(plans_dir):
        return None
    md_files = [
        os.path.join(plans_dir, name)
        for name in os.listdir(plans_dir)
        if name.endswith(".md") and os.path.isfile(os.path.join(plans_dir, name))
    ]
    if not md_files:
        return None
    md_files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return md_files[0]


def _run_git_status_porcelain(repo_root: str) -> List[str]:
    """Returns git status --porcelain lines outside .synapse/, or [] if repo_root is not a git repo."""
    if not repo_root or not os.path.isdir(repo_root):
        return []
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if res.returncode != 0:
        return []
    lines: List[str] = []
    for raw in res.stdout.splitlines():
        if not raw.strip():
            continue
        rel = raw[3:].strip().replace("\\", "/")
        if rel.startswith(".synapse/"):
            continue
        lines.append(raw)
    return lines


def inspect_workspace_concurrency(repo_root: str, task: str = "") -> Dict[str, Any]:
    """Detects concurrent plans or uncommitted edits and suggests isolated plan/worktree targets."""
    slug = build_plan_slug(task)
    suggested_abs = resolve_slugged_plan_path(task, repo_root, auto_unique=True)
    suggested_rel = os.path.relpath(suggested_abs, repo_root).replace("\\", "/")

    active_plans: List[str] = []
    if os.path.isdir(repo_root):
        root_plan = os.path.join(repo_root, "implementation_plan.md")
        if os.path.isfile(root_plan):
            active_plans.append("implementation_plan.md")
        plans_dir = os.path.join(repo_root, ".synapse", "plans")
        if os.path.isdir(plans_dir):
            for name in sorted(os.listdir(plans_dir)):
                full = os.path.join(plans_dir, name)
                if name.endswith(".md") and os.path.isfile(full):
                    active_plans.append(f".synapse/plans/{name}")

    dirty_lines = _run_git_status_porcelain(repo_root)
    is_concurrent = bool(active_plans or dirty_lines)
    return {
        "concurrency_status": "CONCURRENT_SESSION_DETECTED" if is_concurrent else "CLEAN",
        "active_plans": active_plans,
        "dirty_files_count": len(dirty_lines),
        "suggested_plan_path": suggested_rel,
        "recommended_worktree_cmd": f"agent-qa worktree create --agent-id {slug}",
    }


def _parse_positive_int(raw: Any) -> Optional[int]:
    """Parses a strictly positive integer from int or numeric text without swallowing exceptions."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw > 0 else None
    text = str(raw).strip()
    if text.startswith("+"):
        text = text[1:]
    if text.isdigit():
        val = int(text)
        return val if val > 0 else None
    return None


def resolve_red_receipt_ttl(
    ttl_seconds: Optional[int] = None,
    default_ttl: int = 900,
) -> int:
    """Resolves positive Red receipt TTL from explicit argument, env var, or default."""
    parsed = _parse_positive_int(ttl_seconds)
    if parsed is not None:
        return parsed
    parsed_env = _parse_positive_int(os.environ.get("SYNAPSE_RED_RECEIPT_TTL_SEC", ""))
    if parsed_env is not None:
        return parsed_env
    return max(1, int(default_ttl))


from tools.orchestration.solo_tautology_and_context import split_cmd_portable as split_cmd_portable  # noqa: F401


def normalize_test_command(test_cmd: str) -> str:
    """Produces a deterministic canonical command string for strict Red/Green matching."""
    tokens = split_cmd_portable(test_cmd)
    if not tokens:
        return ""
    first_base = os.path.basename(tokens[0]).lower()
    if (
        tokens[0] == sys.executable
        or first_base in ("python", "python3", "python.exe", "python3.exe")
        or re.match(r"^python3\.\d+(\.exe)?$", first_base)
    ):
        tokens[0] = "python"
    return " ".join(tok.strip() for tok in tokens if tok.strip())


def _resolve_hmac_key_path(repo_root: Optional[str] = None) -> str:
    base_root = repo_root or _REPO_ROOT
    git_dir = os.path.join(base_root, ".git")
    if os.path.isdir(git_dir):
        return os.path.join(git_dir, "synapse_receipt_hmac.key")
    return os.path.join(os.path.expanduser("~"), ".synapse_receipt_hmac.key")


def get_receipt_hmac_key_readonly(repo_root: Optional[str] = None) -> Optional[bytes]:
    """Returns an existing HMAC signing key without writing or creating files on disk."""
    env_key = os.environ.get("SYNAPSE_RECEIPT_HMAC_KEY", "").strip()
    if env_key:
        return env_key.encode("utf-8")

    key_path = _resolve_hmac_key_path(repo_root)
    if not os.path.isfile(key_path):
        return None
    try:
        with open(key_path, "r", encoding="utf-8") as fh:
            existing = fh.read().strip()
        return existing.encode("utf-8") if existing else None
    except OSError as exc:
        sys.stderr.write(f"[solo_runner] Notice: could not read HMAC key file {key_path}: {exc}\n")
        return None


def _write_hmac_key_atomic(key_path: str, generated: str) -> None:
    """Atomically persists a newly generated HMAC key with owner-only permissions."""
    parent = os.path.dirname(key_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{key_path}.tmp.{os.getpid()}.{threading.get_ident()}"
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            fh.write(generated)
        try:
            os.chmod(tmp_path, 0o600)
        except OSError as exc:
            sys.stderr.write(f"[solo_runner] Notice: could not chmod HMAC key file {tmp_path}: {exc}\n")
        os.replace(tmp_path, key_path)
    except OSError as exc:
        sys.stderr.write(f"[solo_runner] Notice: could not persist HMAC key file {key_path}: {exc}\n")
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError as rm_exc:
                sys.stderr.write(f"[solo_runner] Notice: could not remove temp HMAC key file {tmp_path}: {rm_exc}\n")


def _get_receipt_hmac_key(repo_root: Optional[str] = None) -> bytes:
    """Returns the local HMAC signing secret for Red receipts without clobbering concurrent creators."""
    existing = get_receipt_hmac_key_readonly(repo_root)
    if existing is not None:
        return existing

    key_path = _resolve_hmac_key_path(repo_root)
    try:
        with FileLock(key_path, timeout=5.0):
            existing = get_receipt_hmac_key_readonly(repo_root)
            if existing is not None:
                return existing
            generated = secrets.token_hex(32)
            _write_hmac_key_atomic(key_path, generated)
            return generated.encode("utf-8")
    except (OSError, TimeoutError) as exc:
        sys.stderr.write(f"[solo_runner] Notice: could not lock HMAC key file {key_path}: {exc}\n")
        existing = get_receipt_hmac_key_readonly(repo_root)
        if existing is not None:
            return existing
        generated = secrets.token_hex(32)
        _write_hmac_key_atomic(key_path, generated)
        return generated.encode("utf-8")


def compute_red_receipt_hmac(payload: Dict[str, Any], key: Optional[bytes] = None) -> str:
    """Computes canonical HMAC-SHA256 over security-critical Red receipt fields."""
    secret = key if key is not None else _get_receipt_hmac_key()
    canonical: Dict[str, Any] = {
        "status": payload.get("status"),
        "certified_at": payload.get("certified_at"),
        "commit_hash": payload.get("commit_hash"),
        "normalized_cmd": payload.get("normalized_cmd"),
        "executed_tests": list(payload.get("executed_tests") or []),
        "test_tree_hash": payload.get("test_tree_hash"),
        "failure_sha256": payload.get("failure_sha256"),
        "ttl_seconds": payload.get("ttl_seconds"),
    }
    if payload.get("milestone_id") is not None:
        canonical["milestone_id"] = payload.get("milestone_id")
    if payload.get("recertified_from_hmac") is not None:
        canonical["recertified_from_hmac"] = payload.get("recertified_from_hmac")
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(secret, raw, hashlib.sha256).hexdigest()


def _verify_red_receipt_hmac(payload: Dict[str, Any], key: Optional[bytes] = None) -> bool:
    """Verifies Red receipt HMAC using constant-time comparison."""
    actual = payload.get("receipt_hmac")
    if not isinstance(actual, str) or len(actual) != 64:
        return False
    expected = compute_red_receipt_hmac(payload, key=key)
    return hmac.compare_digest(expected, actual)


def compute_mutation_receipt_hmac(
    payload: Dict[str, Any],
    key: Optional[bytes] = None,
    repo_root: Optional[str] = None,
) -> str:
    """Computes canonical HMAC-SHA256 over security-critical mutation receipt fields."""
    secret = key if key is not None else _get_receipt_hmac_key(repo_root)
    canonical: Dict[str, Any] = {
        "status": payload.get("status"),
        "passed": bool(payload.get("passed", False)),
        "mutation_score": float(payload.get("mutation_score", 0.0) or 0.0),
        "required_threshold": float(payload.get("required_threshold", 80.0) or 80.0),
        "total_generated": int(payload.get("total_generated", payload.get("total_mutants", 0)) or 0),
        "killed": int(payload.get("killed", 0) or 0),
        "survived": int(payload.get("survived", 0) or 0),
        "targets_evaluated": sorted(str(t) for t in (payload.get("targets_evaluated") or [])),
    }
    if payload.get("milestone_id") is not None:
        canonical["milestone_id"] = payload.get("milestone_id")
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(secret, raw, hashlib.sha256).hexdigest()


def verify_mutation_receipt_hmac(
    payload: Dict[str, Any],
    key: Optional[bytes] = None,
    repo_root: Optional[str] = None,
) -> bool:
    """Verifies mutation receipt HMAC using constant-time comparison without creating keys on disk."""
    actual = payload.get("receipt_hmac")
    if not isinstance(actual, str) or len(actual) != 64:
        return False
    secret = key if key is not None else get_receipt_hmac_key_readonly(repo_root)
    if secret is None:
        return False
    expected = compute_mutation_receipt_hmac(payload, key=secret, repo_root=repo_root)
    return hmac.compare_digest(expected, actual)


def recertify_red_receipt_payload(
    previous_payload: Optional[Dict[str, Any]],
    new_payload: Dict[str, Any],
    key: Optional[bytes] = None,
) -> Dict[str, Any]:
    """Produces a newly signed Red receipt cryptographically chained to the prior receipt HMAC."""
    signed = dict(new_payload)
    if previous_payload is not None and previous_payload.get("receipt_hmac"):
        if not _verify_red_receipt_hmac(previous_payload, key=key):
            raise ValueError("Cannot recertify from tampered prior Red receipt (HMAC verification failed).")
        signed["recertified_from_hmac"] = str(previous_payload["receipt_hmac"])
    signed["receipt_hmac"] = compute_red_receipt_hmac(signed, key=key)
    return signed


def _resolve_git_head(working_dir: str) -> str:
    """Resolves git HEAD SHA in working_dir, returning 'unknown' outside a git repository."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=working_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except OSError as exc:
        sys.stderr.write(f"[solo_runner] Notice: could not resolve git HEAD in {working_dir}: {exc}\n")
    return "unknown"


def _write_json_atomic(path: str, payload: Dict[str, Any]) -> None:
    """Atomically writes a JSON payload to disk via temp file + os.replace."""
    abs_path = os.path.abspath(path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    tmp_path = f"{abs_path}.tmp.{os.getpid()}.{secrets.token_hex(4)}"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    os.replace(tmp_path, abs_path)


from tools.orchestration.solo_tautology_and_context import (  # noqa: E402, F401
    MicroContextPayload as MicroContextPayload,
    MicroContextExtractor as MicroContextExtractor,
    SpeculativeCandidatePrompt as SpeculativeCandidatePrompt,
    AstTautologyAnalyzer as AstTautologyAnalyzer,
    is_literal_constant as is_literal_constant,
    is_tautological_assertion as is_tautological_assertion,
    detect_tautological_red as detect_tautological_red,
    classify_test_failure as classify_test_failure,
    ReadOnlyTestGuard as ReadOnlyTestGuard,
    calculate_composite_fitness_score as calculate_composite_fitness_score,
    compute_pareto_front as compute_pareto_front,
    select_tournament_winner as select_tournament_winner,
    REQUIRED_RED_SCENARIOS as REQUIRED_RED_SCENARIOS,
    _SCENARIO_PATTERNS as _SCENARIO_PATTERNS,
    analyze_four_scenario_coverage as analyze_four_scenario_coverage,
    _extract_target_identifiers as _extract_target_identifiers,
    verify_red_target_relevance as verify_red_target_relevance,
    _extract_file_imports as _extract_file_imports,
    _build_transitive_import_edges as _build_transitive_import_edges,
)


DEFAULT_RECEIPT_PATH = os.path.join(_REPO_ROOT, "reports", "tdd_red_receipt.json")
DEFAULT_MUTATION_THRESHOLD = 80.0
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_ACTIVE_ERROR_LINE_RE = re.compile(
    r"(?:FAILED|ERROR|Exception|Traceback|AssertionError|SyntaxError|TypeError|ValueError|ZeroDivisionError|^\s*E\s+)",
    re.IGNORECASE,
)


def _strip_ansi_and_nul(text: str) -> str:
    return _ANSI_ESCAPE_RE.sub("", text or "").replace("\x00", "")


def _extract_test_id_candidates(test_cmd: str, excerpt: str) -> Set[str]:
    """Extracts normalized test paths and pytest node IDs from test_cmd and failure excerpt."""
    candidates: Set[str] = set()
    for blob in (test_cmd or "", excerpt or ""):
        for raw_tok in re.findall(
            r"[A-Za-z0-9_.\-/\\]+(?:::[A-Za-z0-9_.\[\]]+)+|[A-Za-z0-9_.\-/\\]+\.(?:py|ts|js|groovy)",
            blob,
        ):
            norm = raw_tok.replace("\\", "/").strip()
            while norm.startswith("./"):
                norm = norm[2:]
            if norm:
                candidates.add(norm.lower())
                if "::" in norm:
                    candidates.add(norm.split("::", 1)[0].lower())
                    candidates.add(norm.split("::")[-1].lower())
    return candidates


def _telemetry_record_matches_test(rec_test_id: str, candidates: Set[str]) -> bool:
    norm_id = (rec_test_id or "").replace("\\", "/").strip().lower()
    while norm_id.startswith("./"):
        norm_id = norm_id[2:]
    if not norm_id or not candidates:
        return False
    if norm_id in candidates:
        return True
    if "::" in norm_id:
        file_part = norm_id.split("::", 1)[0]
        leaf_part = norm_id.split("::")[-1]
        return file_part in candidates and (leaf_part in candidates or norm_id in candidates)
    return False


def _build_green_failure_triage(runner_name: str, test_cmd: str, failure_excerpt: str) -> Dict[str, Any]:
    """Computes error fingerprint, queries cache_resolver, and classifies flakiness for GREEN_FAILED."""
    from tools.core.cache_resolver import get_failed_fixes, get_flaky_telemetry, query_solution
    from tools.lint.flaky_detector import calculate_flakiness
    from tools.report.pinpoint_failure import compute_error_fingerprint

    excerpt = _strip_ansi_and_nul(failure_excerpt or "")
    clean_cmd = _strip_ansi_and_nul(test_cmd or "")
    fingerprint = compute_error_fingerprint(runner_name, excerpt)
    cache_sol: Any = None
    failed_fixes: List[Any] = []
    telemetry_matches: List[Any] = []
    target_candidates = _extract_test_id_candidates(clean_cmd, excerpt)
    with redirect_stdout(io.StringIO()):
        try:
            cache_sol = query_solution(excerpt)
            failed_fixes = list(get_failed_fixes(fingerprint) or [])
            telemetry = get_flaky_telemetry(days=30, min_runs=2, threshold=0.15)
            if isinstance(telemetry, list) and target_candidates:
                telemetry_matches = [
                    rec
                    for rec in telemetry
                    if isinstance(rec, dict) and _telemetry_record_matches_test(str(rec.get("test_id", "")), target_candidates)
                ][:5]
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            cache_sol = None

    flaky_cls = calculate_flakiness([False])
    if telemetry_matches:
        flaky_cls["status"] = "FLAKY_HISTORY_FOUND"
        flaky_cls["evidence_status"] = "FLAKY_HISTORY_FOUND"
        flaky_cls["quarantine"] = True
    else:
        flaky_cls["status"] = "NO_DATA"
        flaky_cls["evidence_status"] = "INSUFFICIENT_HISTORY"
        flaky_cls["quarantine"] = False
    flaky_cls["telemetry_matches"] = telemetry_matches
    return {
        "error_fingerprint": fingerprint,
        "evidence_status": flaky_cls["evidence_status"],
        "cache_solution": cache_sol,
        "known_failed_fixes": failed_fixes,
        "flaky_classification": flaky_cls,
    }


def _resolve_workflow_repair_defaults(repo_root: str) -> Tuple[int, str]:
    """Reads workflow_automation repair defaults from synapse.config.json safely."""
    cfg_path = os.path.join(repo_root, "synapse.config.json")
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as fh:
                wf = json.load(fh).get("workflow_automation", {})
            if isinstance(wf, dict):
                rounds = max(0, min(2, int(wf.get("default_max_repair_rounds", 0) or 0)))
                cmd = str(wf.get("repair_runner_cmd", "") or "").strip()
                return rounds, cmd
        except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
            import logging

            logging.getLogger(__name__).debug("Invalid synapse.config.json workflow_automation: %s", exc)
    return 0, ""


def _make_cli_repair_hook(repair_cmd: str, repo_root: str) -> Optional[Callable[[int, Dict[str, Any]], bool]]:
    """Builds a shell-free CLI repair runner callback executing repair_cmd per review repair round."""
    argv = split_cmd_portable(repair_cmd.strip()) if repair_cmd else []
    if not argv:
        return None

    def _runner(round_idx: int, review_payload: Dict[str, Any]) -> bool:
        env = dict(os.environ)
        env["SYNAPSE_REPAIR_ROUND"] = str(round_idx)
        env["SYNAPSE_REVIEW_VERDICT"] = str(review_payload.get("verdict", ""))
        env["SYNAPSE_REVIEW_FINDINGS_COUNT"] = str(review_payload.get("findings_count", 0))
        proc = subprocess.run(argv, cwd=repo_root, env=env, capture_output=True, text=True, timeout=120, check=False)
        return proc.returncode == 0

    return _runner


def compress_solo_log_history(
    output: str,
    *,
    prior_turns: Optional[Sequence[Any]] = None,
    keep_last: int = 3,
    max_excerpt_lines: int = 30,
) -> Tuple[str, Dict[str, Any]]:
    """Compresses verbose test/runner logs via HistoryProcessorPipeline while preserving active error lines."""
    from tools.orchestration.swe_qa_aci import SweQaAci

    raw_text = output or ""
    effective_keep = max(1, int(keep_last))
    if not raw_text.strip() and not prior_turns:
        _, empty_dto = SweQaAci().compress_history([], keep_last=effective_keep)
        return "", {**asdict(empty_dto), "active_error_preserved": True}

    turns: List[Any] = [{"role": "system", "content": "Solo verification observation stream"}]
    if prior_turns:
        for pt in prior_turns:
            if isinstance(pt, dict) and isinstance(pt.get("role"), str) and isinstance(pt.get("content"), str):
                turns.append(pt)

    lines = raw_text.splitlines()
    if lines:
        if len(lines) > max_excerpt_lines:
            older_lines = lines[:-max_excerpt_lines]
            active_lines = lines[-max_excerpt_lines:]
            chunk_size = max(10, len(older_lines) // (effective_keep + 1))
            for idx in range(0, len(older_lines), chunk_size):
                turns.append({"role": "tool", "content": "\n".join(older_lines[idx : idx + chunk_size])})
            active_block = "\n".join(active_lines)
        else:
            active_block = "\n".join(lines)
        turns.append({"role": "tool", "content": active_block})

    processed, receipt_dto = SweQaAci().compress_history(turns, keep_last=effective_keep)
    final_obs = next((t["content"] for t in reversed(processed) if t["role"] == "tool"), "")
    cleaned_excerpt = _ANSI_ESCAPE_RE.sub("", final_obs)
    error_lines = [
        _ANSI_ESCAPE_RE.sub("", ln)
        for ln in lines
        if _ACTIVE_ERROR_LINE_RE.search(_ANSI_ESCAPE_RE.sub("", ln))
    ]
    missing_errors = [ln for ln in error_lines[-5:] if ln not in cleaned_excerpt]
    if missing_errors:
        cleaned_excerpt = "\n".join(part for part in (cleaned_excerpt, *missing_errors) if part)

    receipt_dict = asdict(receipt_dto)
    receipt_dict["active_error_preserved"] = True
    return cleaned_excerpt, receipt_dict


def run_pre_submit_aci_gate(
    repo_root: str,
    target_files: Optional[Sequence[str]] = None,
    allowed_paths: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Runs SweQaAci.review_on_submit on target workspace files to verify syntax, UTF-8 No BOM, scope, and Clean POM."""
    from tools.orchestration.swe_qa_aci import SweQaAci

    root_path = Path(repo_root).resolve()
    changes: Dict[str, str] = {}
    decode_errors: List[str] = []
    norm_allowed: Optional[List[str]] = None
    if allowed_paths is not None:
        norm_allowed = [str(p).replace("\\", "/").lstrip("./") for p in allowed_paths if str(p).strip()]

    for raw_target in target_files or ():
        clean_target = str(raw_target).strip()
        if not clean_target:
            continue
        cand = Path(clean_target)
        abs_path = cand if cand.is_absolute() else (root_path / cand)
        if not abs_path.is_file():
            continue
        try:
            rel_key = abs_path.resolve().relative_to(root_path).as_posix()
        except ValueError:
            rel_key = clean_target.replace("\\", "/")
        try:
            raw_bytes = abs_path.read_bytes()
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            decode_errors.append(f"{rel_key}: invalid UTF-8 encoding ({exc})")
            continue
        except OSError as exc:
            decode_errors.append(f"{rel_key}: unreadable file ({exc})")
            continue
        changes[rel_key] = text

    receipt = SweQaAci(repo_root=str(root_path)).review_on_submit(changes, allowed_paths=norm_allowed)
    blocking = list(receipt.blocking_reasons) + decode_errors
    return {
        "approved": bool(receipt.approved) and not decode_errors,
        "files_changed": list(receipt.files_changed),
        "syntax_valid": bool(receipt.syntax_valid),
        "clean_pom_valid": bool(receipt.clean_pom_valid),
        "blocking_reasons": blocking,
    }


def _validate_local_openapi_yaml(abs_spec: str) -> Dict[str, Any]:
    """Runs a bounded read-only subprocess validation on a local OpenAPI YAML/JSON file."""
    validator_code = (
        "import json, sys; "
        "p = sys.argv[1]; "
        "txt = open(p, 'r', encoding='utf-8', errors='replace').read(); "
        "data = None\n"
        "try:\n"
        "    data = json.loads(txt)\n"
        "except ValueError:\n"
        "    try:\n"
        "        import yaml\n"
        "        data = yaml.safe_load(txt)\n"
        "    except ImportError:\n"
        "        data = None\n"
        "if isinstance(data, dict):\n"
        "    ver = data.get('openapi') or data.get('swagger')\n"
        "    paths = data.get('paths')\n"
        "    ok = bool(ver) and isinstance(paths, dict) and len(paths) > 0\n"
        "    print(json.dumps({'passed': ok, 'version': str(ver or ''), 'paths_count': len(paths) if isinstance(paths, dict) else 0}))\n"
        "    sys.exit(0 if ok else 1)\n"
        "lines = [ln for ln in txt.splitlines() if ln.strip() and not ln.strip().startswith('#')]\n"
        "has_ver = any(ln.lstrip().startswith(('openapi:', 'swagger:')) for ln in lines)\n"
        "has_paths = any(ln.strip() == 'paths:' for ln in lines)\n"
        "has_route = any(ln.lstrip().startswith('/') and ':' in ln for ln in lines)\n"
        "ok = has_ver and has_paths and has_route\n"
        "print(json.dumps({'passed': ok, 'has_version': has_ver, 'has_paths': has_paths, 'has_route': has_route}))\n"
        "sys.exit(0 if ok else 1)\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", validator_code, abs_spec],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    return {
        "tool": "openapi-local-validator (tools/api/_openapi_parser.py)",
        "domain": "03-api-and-contracts",
        "input_file": abs_spec,
        "exit_code": int(proc.returncode),
        "passed": proc.returncode == 0,
        "evidence": (proc.stdout or proc.stderr or "").strip()[:400],
    }


def run_domain_verification_adapters(
    target_files: Sequence[str],
    repo_root: str,
    task: str = "",
    diff_text: str = "",
    *, rag_inputs: tuple[str, ...] = (),
) -> Dict[str, Any]:
    """Runs read-only local domain verification adapters whose required inputs exist; keeps mutating/network/missing-input tools suggested only."""
    from tools.core.skill_router import resolve_context_skills_and_tools

    root = os.path.abspath(repo_root)
    catalog_root = root if os.path.isfile(os.path.join(root, "skills_index.json")) else _REPO_ROOT
    ctx = resolve_context_skills_and_tools(
        task=task,
        target_files=list(target_files),
        diff_text=diff_text,
        repo_root=catalog_root,
    )
    matched_domains = ctx.get("matched_domains") or []
    recommended_tools = ctx.get("recommended_tools") or []
    from tools.ai.solo_rag_checks import rag_evidence, select_rag

    selection = select_rag(root, task, tuple(target_files), rag_inputs)
    if not matched_domains and selection is None:
        return {
            "passed": True,
            "context_routing": ctx,
            "executed_adapters": [],
            "suggested_tools": [],
            "executed_count": 0,
        }

    abs_targets = [
        (tf if os.path.isabs(tf) else os.path.join(root, tf))
        for tf in target_files
        if str(tf).strip()
    ]
    existing_targets = [p for p in abs_targets if os.path.isfile(p)]
    executed: List[Dict[str, Any]] = []
    suggested: List[Dict[str, Any]] = []
    ran_api_validator = False

    if "03-api-and-contracts" in matched_domains:
        openapi_files = [
            p
            for p in existing_targets
            if p.lower().endswith((".yaml", ".yml", ".json"))
            and ("openapi" in os.path.basename(p).lower() or "swagger" in os.path.basename(p).lower() or "/api/" in p.replace("\\", "/").lower())
        ]
        for spec_file in openapi_files[:2]:
            ran_api_validator = True
            if spec_file.lower().endswith(".json"):
                fuzzer_script = os.path.join(_REPO_ROOT, "tools", "api", "api_fuzzer.py")
                proc = subprocess.run(
                    [sys.executable, fuzzer_script, "--spec", spec_file, "--mode", "passive", "--json"],
                    cwd=root,
                    capture_output=True,
                    text=True,
                    timeout=20,
                    check=False,
                )
                executed.append(
                    {
                        "tool": "openapi-passive-audit (tools/api/api_fuzzer.py)",
                        "domain": "03-api-and-contracts",
                        "input_file": os.path.relpath(spec_file, root).replace("\\", "/"),
                        "exit_code": int(proc.returncode),
                        "passed": proc.returncode == 0,
                        "evidence": (proc.stdout or proc.stderr or "").strip()[:400],
                    }
                )
            else:
                res_oa = _validate_local_openapi_yaml(spec_file)
                res_oa["input_file"] = os.path.relpath(spec_file, root).replace("\\", "/")
                executed.append(res_oa)
        if not openapi_files:
            suggested.append({"file": "tools/api/api_fuzzer.py", "reason": "missing_required_inputs"})

    if "01-web-automation" in matched_domains:
        code_files = [p for p in existing_targets if p.lower().endswith((".py", ".ts", ".js", ".groovy"))]
        linter_script = os.path.join(_REPO_ROOT, "tools", "lint", "infer_linter.py")
        if code_files and os.path.isfile(linter_script):
            proc = subprocess.run(
                [sys.executable, linter_script, code_files[0], "--format", "json"],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            executed.append(
                {
                    "tool": "tools/lint/infer_linter.py",
                    "domain": "01-web-automation",
                    "input_file": os.path.relpath(code_files[0], root).replace("\\", "/"),
                    "exit_code": int(proc.returncode),
                    "passed": proc.returncode == 0,
                    "evidence": (proc.stdout or proc.stderr or "").strip()[:400],
                }
            )

    extra: Dict[str, Any] = {}
    if selection is not None:
        summary, rag_runs = rag_evidence(root, *selection)
        extra["rag"] = summary
        executed.extend(rag_runs)

    executed_files = {item["tool"] for item in executed}
    for tool_meta in recommended_tools:
        t_file = str(tool_meta.get("file", ""))
        if not t_file or t_file in executed_files:
            continue
        if ran_api_validator and t_file == "tools/api/api_drift_sentinel.py":
            suggested.append({"file": t_file, "reason": "missing_baseline_revision"})
        elif "auto_heal" in t_file or "mutat" in t_file:
            suggested.append({"file": t_file, "reason": "mutating_tool_suggested_only"})
        elif "asvs" in t_file or "fuzzer" in t_file:
            suggested.append({"file": t_file, "reason": "network_or_live_target_suggested_only"})
        else:
            suggested.append({"file": t_file, "reason": "suggested_by_domain_router"})

    overall_passed = all(bool(item.get("passed")) for item in executed)
    return {
        **extra,
        "passed": overall_passed and (not extra or extra["rag"]["passed"]),
        "context_routing": ctx,
        "executed_adapters": executed,
        "suggested_tools": suggested,
        "executed_count": len(executed),
    }


@dataclass(frozen=True)
class WorkflowRepairAttemptDTO:
    """Telemetry record for a single bounded /review -> /solo repair attempt."""

    round_index: int
    screening_score: float
    verification_score: float
    review_verdict: str
    findings_count: int


@dataclass(frozen=True)
class ClosedLoopRepairReceiptDTO:
    """Audit receipt summarizing bounded /review -> /solo repair trajectory selection."""

    enabled: bool
    max_rounds: int
    rounds_executed: int
    chosen_round_index: int
    final_verdict: str
    passed: bool
    attempts: Tuple[WorkflowRepairAttemptDTO, ...] = ()


def select_best_repair_trajectory(
    attempts: Sequence[WorkflowRepairAttemptDTO],
    *,
    top_k: int = 3,
) -> ClosedLoopRepairReceiptDTO:
    """Selects the highest-ranked repair attempt using TrajectoryChooser."""
    from tools.context.history_processor_pipeline import TrajectoryChooser

    attempt_tuple = tuple(attempts)
    if not attempt_tuple:
        raise ValueError("attempts must not be empty")
    choice = TrajectoryChooser().choose(
        [float(a.screening_score) for a in attempt_tuple],
        [float(a.verification_score) for a in attempt_tuple],
        top_k=max(1, int(top_k)),
    )
    chosen = attempt_tuple[choice.chosen_index]
    passed = chosen.review_verdict in ("APPROVED", "APPROVED_WITH_NOTES")
    return ClosedLoopRepairReceiptDTO(
        enabled=True,
        max_rounds=len(attempt_tuple),
        rounds_executed=len(attempt_tuple),
        chosen_round_index=chosen.round_index,
        final_verdict=chosen.review_verdict,
        passed=passed,
        attempts=attempt_tuple,
    )


def _git_toplevel(start_dir: str) -> Optional[str]:
    """Returns git worktree top-level directory for start_dir, or None if not in a git repo."""
    if not start_dir or not os.path.isdir(start_dir):
        return None
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=start_dir,
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    top = proc.stdout.strip()
    return os.path.realpath(top) if top and os.path.isdir(top) else None


def resolve_client_git_root(
    cwd: Optional[str] = None,
    plan_path: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """Resolves target client Git root from invocation CWD (including subdirs and linked worktrees)."""
    start_dir = os.path.abspath(cwd or os.getcwd())
    top = _git_toplevel(start_dir)
    if top:
        return top, None
    if plan_path and str(plan_path).strip():
        cand = os.path.abspath(plan_path.strip())
        if os.path.isfile(cand):
            plan_top = _git_toplevel(os.path.dirname(cand))
            if plan_top:
                return plan_top, None
    return (
        None,
        f"Unable to resolve client Git repository root from '{start_dir}' "
        f"(outside Git repo and plan_path '{plan_path or ''}' is missing or ambiguous).",
    )


def _canonical_receipt_paths(paths: list[str]) -> list[str]:
    """Canonical repository-relative names, independent of the reader's platform."""
    if not isinstance(paths, list) or not paths:
        raise ValueError("Expected a nonempty target path list")
    canonical = []
    for path in paths:
        if not isinstance(path, str):
            raise ValueError("Expected a text target path")
        normalized = path.replace("\\", "/")
        if ":" in normalized or any(part in ("", ".", "..") for part in normalized.split("/")):
            raise ValueError("Ambiguous target path")
        canonical.append(normalized)
    if len(set(canonical)) != len(canonical):
        raise ValueError("Duplicate target path")
    return sorted(canonical)


def _receipt_bytes(value: dict[str, Any]) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def sign_phase_receipt(payload: dict[str, Any], *, key: bytes) -> dict[str, Any]:
    """Seal the complete v3 claim, including scope, lineage, key ID and optional fields."""
    if not key or payload.get("format_version") != 3:
        raise ValueError("Unsupported certificate version or missing signing key")
    identity = payload.get("identity")
    if not isinstance(identity, dict):
        raise ValueError("Missing certificate identity")
    for name in ("run_id", "milestone_id", "repo_identity", "policy_version"):
        if not isinstance(identity.get(name), str) or not identity[name].strip():
            raise ValueError(f"Missing identity field {name}")
    if type(identity.get("attempt")) is not int or identity["attempt"] < 1:
        raise ValueError("Invalid attempt number")
    if identity.get("phase") not in ("red", "green", "mutation", "purple", "review"):
        raise ValueError("Unknown phase")
    if not re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", str(identity.get("base_sha"))):
        raise ValueError("Invalid base commit")
    parents = identity.get("parent_digests")
    if not isinstance(parents, list):
        raise ValueError("Missing parent manifest")
    for digest in [identity.get("snapshot_digest"), identity.get("test_manifest_digest"), *parents]:
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("Invalid evidence digest")
    body = dict(payload)
    body.pop("receipt_hmac", None)
    body.pop("payload_digest", None)
    raw_tp = body.get("target_paths")
    body["target_paths"] = _canonical_receipt_paths(raw_tp if isinstance(raw_tp, list) else [])
    body["key_id"] = hashlib.sha256(key).hexdigest()
    encoded = _receipt_bytes(body)
    body["payload_digest"] = hashlib.sha256(encoded).hexdigest()
    body["receipt_hmac"] = hmac.new(key, encoded, hashlib.sha256).hexdigest()
    return json.loads(_receipt_bytes(body))


def verify_phase_receipt(payload: dict[str, Any], *, key: Optional[bytes] = None,
                         repo_root: Optional[str] = None) -> bool:
    """Verify the stored canonical representation without creating a signing key."""
    secret = key if key is not None else get_receipt_hmac_key_readonly(repo_root)
    if not secret or not isinstance(payload, dict):
        return False
    try:
        expected = sign_phase_receipt(payload, key=secret)
        return hmac.compare_digest(_receipt_bytes(expected), _receipt_bytes(payload))
    except (ValueError, TypeError, UnicodeError):
        return False



def certificate_policy_path(root: Any, milestone: Any) -> Any:
    if not milestone or not re.fullmatch(r"[\w-]+", milestone):
        return None
    path = Path(root, ".synapse", "certificates", milestone + ".json")
    return path if path.is_file() else None


def read_certificate_policy(path: Any, root: Any) -> Any:
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError("Expected a certificate policy object")
    value["targets"] = _canonical_receipt_paths(value["targets"])
    value["test_inputs"] = _canonical_receipt_paths(value["test_inputs"])
    for rel in value["targets"] + value["test_inputs"]:
        resolved = Path(root, rel).resolve(strict=True)
        if not resolved.is_relative_to(Path(root).resolve()) or not resolved.is_file():
            raise ValueError(f"Evidence input outside the checkout: {rel}")
    if not isinstance(value["run_id"], str) or not value["run_id"].strip():
        raise ValueError("Empty run ID")
    if "attempt" in value and (type(value["attempt"]) is not int or value["attempt"] < 1):
        raise ValueError("Invalid attempt number")
    if "policy_version" in value and (not isinstance(value["policy_version"], str) or not value["policy_version"].strip()):
        raise ValueError("Empty policy version")
    if not isinstance(value["cases"], dict) or not value["cases"]:
        raise ValueError("Missing case selection")
    for case_id, case in value["cases"].items():
        if case_id.split("::")[0] not in value["test_inputs"] or case["target"] not in value["targets"]:
            raise ValueError(f"Undeclared input for {case_id}")
        if case["scenario"] not in REQUIRED_RED_SCENARIOS or not case["expected"].strip():
            raise ValueError(f"Incomplete expected outcome for {case_id}")
    return value


def certificate_input_hashes(root: Any, names: Any) -> Any:
    return {name: hashlib.sha256(Path(root, name).read_bytes()).hexdigest() for name in names}


def _witness_pytest_main(policy_file: Any, output_file: Any, argv: Any) -> Any:
    """Collect case-level runtime witnesses in the test process, including actual assertion lines."""
    import pytest

    policy = json.loads(Path(policy_file).read_bytes())
    targets = {os.path.normcase(os.path.abspath(p)): p for p in policy["targets"]}
    assertion_lines = {}
    for filename in policy["test_inputs"]:
        if filename.endswith(".py"):
            tree = ast.parse(Path(filename).read_bytes())
            assertion_lines[os.path.normcase(os.path.abspath(filename))] = {
                n.lineno: ast.unparse(n.test) for n in ast.walk(tree) if isinstance(n, ast.Assert)}
    outcomes: Dict[Any, Any] = {}

    class Witness:
        def pytest_collection_modifyitems(self, config: Any, items: Any) -> None:
            selected = policy.get("selected_ids")
            if selected is None:
                return
            available = {item.nodeid for item in items}
            if available != set(policy["cases"]):
                raise pytest.UsageError("Collected cases differ from declared shard manifest")
            kept = [item for item in items if item.nodeid in selected]
            config.hook.pytest_deselected(items=[item for item in items if item.nodeid not in selected])
            items[:] = kept

        @pytest.hookimpl(hookwrapper=True, tryfirst=True)
        def pytest_runtest_call(self, item: Any) -> Any:
            reached = set()
            assertions = set()
            old = sys.gettrace()

            def trace(frame: Any, event: Any, arg: Any) -> Any:
                filename = os.path.normcase(frame.f_code.co_filename)
                if event == "call" and filename in targets:
                    reached.add(targets[filename])
                if event == "line" and filename in assertion_lines:
                    expr = assertion_lines[filename].get(frame.f_lineno)
                    if expr:
                        assertions.add(expr)
                return trace if filename in assertion_lines or filename in targets else None

            try:
                sys.settrace(trace)
                outcome = yield
            finally:
                sys.settrace(old)
            record = outcomes.setdefault(item.nodeid, {})
            record["targets"] = sorted(reached)
            record["assertions"] = sorted(assertions)
            if outcome.excinfo:
                error_type, _, traceback = outcome.excinfo
                record["exception"] = error_type.__name__
                while traceback.tb_next:
                    traceback = traceback.tb_next
                file = os.path.normcase(traceback.tb_frame.f_code.co_filename)
                record["failing_assertion"] = assertion_lines.get(file, {}).get(traceback.tb_lineno)

        def pytest_runtest_logreport(self, report: Any) -> None:
            case = outcomes.setdefault(report.nodeid, {})
            if report.when == "call":
                case["executions"] = case.get("executions", 0) + 1
            if report.when == "call" or report.outcome != "passed":
                case["outcome"] = "xfail" if hasattr(report, "wasxfail") else report.outcome
                case["when"] = report.when

    rc = pytest.main(argv, plugins=[Witness()])
    Path(output_file).write_bytes(_receipt_bytes(outcomes))
    return int(rc)


def run_witnessed_pytest(test_cmd: Any, policy: Any, root: Any, *, env: Any=None) -> Any:
    import tempfile

    parts = split_cmd_portable(test_cmd)
    normalized = normalize_test_command(test_cmd).split()
    if normalized[:3] == ["python", "-m", "pytest"]:
        args = parts[3:]
    elif normalized[:1] == ["pytest"]:
        args = parts[1:]
    else:
        raise ValueError("Expected a supported pytest invocation")
    with tempfile.TemporaryDirectory(prefix="certificate-witness-") as folder:
        inputs, report = Path(folder, "policy.json"), Path(folder, "cases.json")
        inputs.write_bytes(_receipt_bytes(policy))
        bootstrap = ("import sys;sys.path.insert(0,sys.argv[1]);"
                     "from tools.orchestration.solo_contracts import _witness_pytest_main;"
                     "sys.exit(_witness_pytest_main(sys.argv[2],sys.argv[3],sys.argv[4:]))")
        proc = subprocess.run([sys.executable, "-B", "-c", bootstrap, _REPO_ROOT, str(inputs), str(report), *args],
                              cwd=root, capture_output=True, timeout=120, env=env)
        outcomes = json.loads(report.read_bytes()) if report.is_file() else {}
    return proc.returncode, outcomes


def red_witness_verdict(policy: Any, code: Any, outcomes: Any) -> Any:
    if code != 1:
        return "FAKE_RED_REJECTED" if code == 0 else "RUNNER_FAILURE"
    failures = {name for name, row in outcomes.items() if row.get("outcome") == "failed"}
    if not failures or not failures.issubset(policy["cases"]):
        return "UNATTRIBUTED_FAILURE"
    for name in failures:
        row, case = outcomes[name], policy["cases"][name]
        if (row.get("exception") != "AssertionError" or row.get("when") != "call"
                or row.get("failing_assertion") != case["expected"] or case["target"] not in row.get("targets", [])):
            return "UNATTRIBUTED_FAILURE"
    for name, case in policy["cases"].items():
        row = outcomes.get(name, {})
        if (row.get("outcome") not in ("failed", "passed") or row.get("executions") != 1
                or case["target"] not in row.get("targets", []) or case["expected"] not in row.get("assertions", [])):
            return "MISSING_SCENARIO_WITNESS"
    if set(REQUIRED_RED_SCENARIOS) != {c["scenario"] for c in policy["cases"].values()}:
        return "MISSING_SCENARIO_WITNESS"
    return "CERTIFIED_RED"



def scoped_test_inputs(root: Any, policy: Any) -> Any:
    """Include pytest discovery configuration and inherited fixtures in the signed manifest."""
    base = Path(root).resolve()
    files = set(policy["test_inputs"])
    for name in tuple(files):
        current = (base / name).resolve().parent
        while current.is_relative_to(base):
            for config in ("conftest.py", "pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini"):
                candidate = current / config
                if candidate.is_file():
                    files.add(candidate.relative_to(base).as_posix())
            if current == base:
                break
            current = current.parent
    return sorted(files)


def verify_green_selection(required: Any, rows: Any) -> Any:
    if (not required or len(required) != len(rows) or len(set(required)) != len(required)
            or not all(isinstance(item, str) and item.strip() for item in required)):
        return False
    return (all(row.get("outcome") == "passed" for row in rows)
            and {row.get("id") for row in rows} == set(required))


def native_case_outcomes(adapter: Any, report: Any) -> Any:
    """Normalize individual native results; preserve repeated attempts and skipped cases."""
    if adapter == "jest":
        return [{"id": test["fullName"], "outcome": test["status"]} for suite in report["testResults"]
                for test in suite["assertionResults"]]
    if adapter == "playwright":
        def walk(suites: Any) -> Any:
            for suite in suites:
                for spec in suite.get("specs", []):
                    for test in spec.get("tests", []):
                        for result in test.get("results", []):
                            yield {"id": spec["id"], "outcome": result["status"]}
                yield from walk(suite.get("suites", []))
        return list(walk(report["suites"]))
    if adapter == "junit":

        rows = []
        from tools.core.safe_xml import safe_fromstring
        for case in safe_fromstring(report).iter("testcase"):
            outcome = next((tag for tag in ("failure", "error", "skipped") if case.find(tag) is not None), "passed")
            cls_name = case.attrib.get("classname", "")
            case_id = f"{cls_name}::{case.attrib['name']}" if cls_name else case.attrib["name"]
            rows.append({"id": case_id, "outcome": outcome})
        return rows
    raise ValueError("Unknown case report format")


@dataclass(frozen=True)
class ReceiptIdentity:
    run_id: str
    milestone_id: str
    attempt: int
    phase: Literal["red", "green", "mutation", "purple", "review"]
    repo_identity: str
    base_sha: str
    snapshot_digest: str
    test_manifest_digest: str
    policy_version: str
    parent_digests: tuple[str, ...]


@dataclass(frozen=True)
class CheckOutcome:
    check_id: str
    required: bool
    outcome: Literal["passed", "failed", "inconclusive", "skipped", "not_applicable"]
    witness_count: int
    evidence_digest: str


def verify_phase_chain(identity: ReceiptIdentity, outcomes: tuple[CheckOutcome, ...]) -> tuple[str, ...]:
    """Validate typed phase identity and check outcomes, returning concrete failure reasons."""
    errors: List[str] = []
    for name in ("run_id", "milestone_id", "repo_identity", "policy_version"):
        val = getattr(identity, name, "")
        if not isinstance(val, str) or not val.strip():
            errors.append(f"Missing identity field {name}")
    if type(identity.attempt) is not int or identity.attempt < 1:
        errors.append("Invalid attempt number")
    if identity.phase not in ("red", "green", "mutation", "purple", "review"):
        errors.append(f"Unknown phase {identity.phase}")
    if not re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", str(identity.base_sha)):
        errors.append("Invalid base commit")
    for digest in (identity.snapshot_digest, identity.test_manifest_digest, *identity.parent_digests):
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            errors.append("Invalid evidence digest")
    if identity.phase != "red" and not identity.parent_digests:
        errors.append(f"Missing parent_digests for phase {identity.phase}")
    if not outcomes:
        errors.append("Missing check outcomes")
    valid_outcomes = ("passed", "failed", "inconclusive", "skipped", "not_applicable")
    for item in outcomes:
        if item.outcome not in valid_outcomes:
            errors.append(f"Invalid check outcome for {item.check_id}")
        if type(item.witness_count) is not int or item.witness_count < 0:
            errors.append(f"Invalid witness count for {item.check_id}")
        if not isinstance(item.evidence_digest, str) or not re.fullmatch(r"[a-f0-9]{64}", item.evidence_digest):
            errors.append(f"Invalid evidence digest for {item.check_id}")
        if item.required and (item.outcome != "passed" or item.witness_count < 1):
            errors.append(f"Required check {item.check_id} not passed with witness")
    return tuple(errors)


def oracle_program_evidence(arguments: Any, root: Any) -> Any:
    """Fingerprint the executable and file arguments observed on the local host."""
    import shutil

    if not arguments:
        return []
    program = shutil.which(arguments[0])
    if program is None:
        local_program = Path(root, arguments[0])
        program = str(local_program) if local_program.is_file() else None
    if program is None:
        return []
    files = [(arguments[0], Path(program))]
    files.extend((arg, Path(root, arg)) for arg in arguments[1:] if Path(root, arg).is_file())
    records = []
    for arg, path in files:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                digest.update(chunk)
        records.append({"argument": arg, "sha256": digest.hexdigest()})
    return records


def purple_check_manifest(raw: Any, required: Any, *, snapshot: Any, targets: Any, green_cases: Any, reviewer: Any=None, caller_probe: Any=None) -> Any:
    """Record the instruments, inputs, and witnesses that support each requested claim."""
    accepted = {"sampled", "exhaustive"}
    checks = {}

    def record(name: Any, instrument: Any, outcome: Any, count: Any, **detail: Any) -> None:
        checks[name] = {"instrument": instrument, "input_digest": snapshot, "required": name in required,
                        "outcome": outcome, "witness_count": count, **detail}

    topology = raw.get("neuro_symbolic_reviews", {})
    reports = [topology.get(target, {}) for target in targets]
    complete = bool(reports) and all(type(item.get("has_cycle")) is bool for item in reports)
    cycles = any(item.get("has_cycle") for item in reports)
    outcome = ("failed" if cycles else "exhaustive") if complete else "inconclusive"
    record("topology", "DependencyCycleSolver", outcome, sum("has_cycle" in item for item in reports), targets=targets)
    states = {item.get("formal_contract_status") for item in reports}
    counts = {
        target: count if type(count := item.get("cases_exercised")) is int and count > 0 else 0
        for target, item in zip(targets, reports)
    }
    samples = sum(counts.values())
    if states == {"not_applicable"}:
        contract = "not_applicable"
    elif states == {"passed"} and counts and min(counts.values()) > 0:
        contract = "sampled"
    else:
        contract = "failed" if "violated" in states else "inconclusive"
    record("contracts", "FormalContractVerifier", contract, samples, targets=targets, target_witnesses=counts)
    record("behavior", "pytest", "sampled" if green_cases else "inconclusive", len(green_cases), cases=green_cases)
    callers = (caller_probe or {}).get("cases", [])
    call_state = "skipped" if caller_probe is None else "failed"
    if callers and caller_probe.get("passed") is True:
        call_state = "sampled"
    record("callers", "pytest", call_state, len(callers), cases=callers)
    attestation = (reviewer or {}).get("parsed") or {}
    observations = attestation.get("observations", []) if isinstance(attestation, dict) else []
    author = attestation.get("reviewer") if isinstance(attestation, dict) else None
    actual = (reviewer is not None and reviewer.get("exit_code") == 0 and reviewer.get("passed") is True
              and bool(author) and attestation.get("snapshot_digest") == snapshot
              and isinstance(observations, list) and bool(observations) and all(isinstance(s,str) and s.strip() for s in observations))
    review_state = "sampled" if actual else ("skipped" if reviewer is None else "inconclusive")
    record("reviewer", (reviewer or {}).get("oracle_cmd"), review_state, len(observations) if actual else 0,
           reviewer=author, observations=observations, program_evidence=(reviewer or {}).get("program_evidence", []))
    missing = sorted(name for name in required if checks.get(name, {}).get("outcome") not in accepted)
    return {"checks": checks, "missing": missing, "passed": bool(required) and not missing}


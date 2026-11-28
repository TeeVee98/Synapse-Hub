#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/solo_runner.py — Automated Solo 4-Pillar Verification Orchestrator

Integrates the 4 verification pillars of single-agent engineering rigor into an automated, deterministic pipeline:
  - Pillar 1: Test-First Inversion (Red-First Invariant with Forensic Red Receipt & Anti-Cheat Tautology Sentinel)
  - Pillar 2: 3-Phase Cognitive Persona Shifting (Red QA -> Blue Dev -> Purple Auditor)
  - Pillar 3: Live Dynamic Mutation Sentinel (micro_mutator with Diff-Scoped Targeting & >= 80% Threshold)
  - Pillar 4: Zero-Sum Prover-Verifier Debate (Nash Equilibrium extraction of 4 Contrarian Adversarial Perspectives)
"""

import argparse
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
_MODULE_REPO_ROOT = _REPO_ROOT
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass

from tools.reasoning.prover_verifier_games import ProverVerifierGame
from tools.lint.micro_mutator import evaluate_target
from tools.context.history_processor_pipeline import HistoryTurn, TrajectoryChooser
from tools.orchestration.swe_qa_aci import SweQaAci
from tools.orchestration.worktree_manager import WorktreeManager
from tools.orchestration.qa_event_stream import QaEventStream
from tools.orchestration.qa_instinct_vault import QAInstinctVault
from tools.orchestration.senior_code_review import (
    analyze_diff,
    get_git_diff,
    parse_diff,
    run_cross_llm_semantic_audit,
)
from tools.orchestration.goldfish_review import review_file as run_goldfish_review
from tools.orchestration.matrix_sharder import shard_tests_lpt
from tools.report.pinpoint_failure import compute_error_fingerprint
from tools.api.cross_service_contract_graph import (
    CrossServiceContractGraph,
    ServiceContractNode,
    EphemeralServiceSandbox,
)
from tools.reasoning.formal_contract_verifier import FormalContractVerifier
from tools.reasoning.semantic_entropy import SemanticEntropyEngine
from tools.reasoning.constrained_decoding import ConstrainedDecoder
from tools.orchestration.deterministic_race_scheduler import (
    DeterministicRaceScheduler,
    ConcurrentAction,
    RaceAuditResult,
)
from tools.core.circuit_breaker import LocatorRetryCircuitBreaker
from tools.orchestration.sandbox_runner import (
    SandboxBackend,
    WorktreeSandbox,
    create_sandbox_backend,
    rewrite_command_paths,
)
from tools.orchestration.solo_contracts import (
    AstTautologyAnalyzer,  # noqa: F401
    MicroContextExtractor,  # noqa: F401
    MicroContextPayload,  # noqa: F401
    REQUIRED_RED_SCENARIOS,  # noqa: F401
    ReadOnlyTestGuard,  # noqa: F401
    ScopedRedReceiptDTO,  # noqa: F401
    SignedRedReceipt,  # noqa: F401
    SpeculativeCandidatePrompt,  # noqa: F401
    _SCENARIO_PATTERNS,  # noqa: F401
    _build_transitive_import_edges,
    _extract_file_imports,  # noqa: F401
    _extract_target_identifiers,  # noqa: F401
    _get_receipt_hmac_key as _contracts_get_receipt_hmac_key,
    _resolve_git_head,
    _verify_red_receipt_hmac as _contracts_verify_red_receipt_hmac,
    _write_json_atomic,
    analyze_four_scenario_coverage,
    calculate_composite_fitness_score,  # noqa: F401
    classify_test_failure,  # noqa: F401
    compute_mutation_receipt_hmac,
    compute_pareto_front,  # noqa: F401
    compute_red_receipt_hmac as _contracts_compute_red_receipt_hmac,
    detect_tautological_red,  # noqa: F401
    is_literal_constant,  # noqa: F401
    is_tautological_assertion,  # noqa: F401
    normalize_test_command,
    recertify_red_receipt_payload,
    resolve_active_plan_path,
    resolve_red_receipt_path,
    resolve_red_receipt_ttl,
    select_tournament_winner,  # noqa: F401
    split_cmd_portable,  # noqa: F401
    verify_red_target_relevance,
)


_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def _strip_ansi_and_nul(text: str) -> str:
    return _ANSI_ESCAPE_RE.sub("", text or "").replace("\x00", "")


def _extract_test_id_candidates(test_cmd: str, excerpt: str) -> Set[str]:
    """Extracts normalized test paths and pytest node IDs from test_cmd and failure excerpt."""
    candidates: Set[str] = set()
    for blob in (test_cmd or "", excerpt or ""):
        for raw_tok in re.findall(r"[A-Za-z0-9_.\-/\\]+(?:::[A-Za-z0-9_.\[\]]+)+|[A-Za-z0-9_.\-/\\]+\.(?:py|ts|js|groovy)", blob):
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
                    rec for rec in telemetry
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
    argv = shlex.split(repair_cmd.strip(), posix=sys.platform != "win32") if repair_cmd else []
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


def _get_receipt_hmac_key() -> bytes:
    return _contracts_get_receipt_hmac_key(repo_root=_REPO_ROOT)


def compute_red_receipt_hmac(payload: Dict[str, Any], key: Optional[bytes] = None) -> str:
    effective_key = key if key is not None else _get_receipt_hmac_key()
    return _contracts_compute_red_receipt_hmac(payload, key=effective_key)


def _verify_red_receipt_hmac(payload: Dict[str, Any], key: Optional[bytes] = None) -> bool:
    effective_key = key if key is not None else _get_receipt_hmac_key()
    return _contracts_verify_red_receipt_hmac(payload, key=effective_key)

DEFAULT_RECEIPT_PATH = os.path.join(_REPO_ROOT, "reports", "tdd_red_receipt.json")
DEFAULT_PURPLE_RECEIPT_PATH = os.path.join(_REPO_ROOT, "reports", "tdd_purple_receipt.json")
DEFAULT_MUTATION_RECEIPT_PATH = os.path.join(_REPO_ROOT, "reports", "tdd_mutation_receipt.json")
DEFAULT_BATCH_RECEIPT_PATH = os.path.join(_REPO_ROOT, "reports", "solo_swarm_batch_receipt.json")
DEFAULT_EVENT_STREAM_PATH = os.path.join(_REPO_ROOT, "reports", "solo_swarm_event_stream.jsonl")
DEFAULT_MUTATION_THRESHOLD = 80.0

CONTRARIAN_PERSPECTIVES = [
    "Vulnerability 1 (Chaos & Network): Simulate downstream service timeout, 503 transient drop, and retry backoff.",
    "Vulnerability 2 (Concurrency & Race): Simulate 50ms rapid double-action, duplicate idempotency key, and dirty state reads.",
    "Vulnerability 3 (Boundary & Malformed): Empty payload, null byte, max integer overflow, and schema drift violation.",
    "Vulnerability 4 (Blast Radius & Migration): Backward compatibility with legacy callers and state migration safety.",
]


_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_ACTIVE_ERROR_LINE_RE = re.compile(
    r"(?:FAILED|ERROR|Exception|Traceback|AssertionError|SyntaxError|TypeError|ValueError|ZeroDivisionError|^\s*E\s+)",
    re.IGNORECASE,
)


def compress_solo_log_history(
    output: str,
    *,
    prior_turns: Optional[Sequence[HistoryTurn]] = None,
    keep_last: int = 3,
    max_excerpt_lines: int = 30,
) -> Tuple[str, Dict[str, Any]]:
    """Compresses verbose test/runner logs via HistoryProcessorPipeline while preserving active error lines."""
    raw_text = output or ""
    effective_keep = max(1, int(keep_last))
    if not raw_text.strip() and not prior_turns:
        _, empty_dto = SweQaAci().compress_history([], keep_last=effective_keep)
        return "", {**asdict(empty_dto), "active_error_preserved": True}

    turns: List[HistoryTurn] = [{"role": "system", "content": "Solo verification observation stream"}]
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


def resolve_auto_targets(repo_root: Optional[str] = None) -> List[str]:
    """
    Milestone 3 Anti-Shrinking: Scans git diff and untracked files to automatically discover all modified source files.
    Excludes test files, reports, and documentation.
    """
    root = repo_root or _REPO_ROOT
    files: Set[str] = set()
    try:
        # 1. Tracked changes against HEAD (both staged and uncommitted)
        proc1 = subprocess.run(
            ["git", "diff", "--name-only", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
        if proc1.returncode == 0:
            files.update(proc1.stdout.splitlines())

        # 2. Unstaged changes in working tree
        proc2 = subprocess.run(
            ["git", "diff", "--name-only"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
        if proc2.returncode == 0:
            files.update(proc2.stdout.splitlines())

        # 3. Untracked new files (excluding .gitignore entries)
        proc3 = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
        if proc3.returncode == 0:
            files.update(proc3.stdout.splitlines())

        valid_exts = {".py", ".groovy", ".ts", ".js", ".java"}
        source_files = []
        for f in sorted(files):
            norm_f = f.strip().replace("\\", "/")
            if any(norm_f.endswith(ext) for ext in valid_exts):
                if (
                    not norm_f.startswith("tests/")
                    and "/tests/" not in norm_f
                    and not norm_f.startswith("reports/")
                    and not norm_f.startswith("docs/")
                ):
                    full_p = os.path.join(root, norm_f)
                    if os.path.isfile(full_p):
                        source_files.append(norm_f)

        # 4. Git-Resilience Fallback: If working tree is clean, check last commit (HEAD~1..HEAD)
        if not source_files:
            proc4 = subprocess.run(
                ["git", "diff", "--name-only", "HEAD~1", "HEAD"],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=5,
                encoding="utf-8",
                errors="replace",
            )
            if proc4.returncode == 0:
                for f in sorted(proc4.stdout.splitlines()):
                    norm_f = f.strip().replace("\\", "/")
                    if any(norm_f.endswith(ext) for ext in valid_exts):
                        if (
                            not norm_f.startswith("tests/")
                            and "/tests/" not in norm_f
                            and not norm_f.startswith("reports/")
                            and not norm_f.startswith("docs/")
                        ):
                            full_p = os.path.join(root, norm_f)
                            if os.path.isfile(full_p) and norm_f not in source_files:
                                source_files.append(norm_f)

        return source_files
    except Exception:
        # 5. Non-Git Fallback: Safe scan of default source directories
        valid_exts = {".py", ".groovy", ".ts", ".js", ".java"}
        fallback_files = []
        for cdir_name in ("tools", "src"):
            cdir = os.path.join(root, cdir_name)
            if os.path.isdir(cdir):
                for r, _, fnames in os.walk(cdir):
                    for fn in fnames:
                        if any(fn.endswith(ext) for ext in valid_exts) and not fn.startswith("test_"):
                            rel = os.path.relpath(os.path.join(r, fn), root).replace("\\", "/")
                            if not rel.startswith("tests/") and "/tests/" not in rel:
                                fallback_files.append(rel)
                                if len(fallback_files) >= 5:
                                    return fallback_files
        return fallback_files


def prepare_stateless_oracle_context(repo_root: str, target: str = "") -> str:
    """
    Constructs a memory-wiped, stateless context payload for the Purple Oracle.
    Contains strictly git diff -U0 HEAD, implementation plan summary, and test status.
    Strips prior conversation turns, thoughts, or Blue agent rationales to eliminate confirmation bias.
    """
    try:
        diff_text = get_git_diff(repo_root, "uncommitted")
    except Exception:
        diff_text = ""

    plan_path = resolve_active_plan_path(repo_root)
    plan_summary = ""
    if plan_path and os.path.isfile(plan_path):
        try:
            with open(plan_path, "r", encoding="utf-8", errors="replace") as pf:
                plan_lines = pf.readlines()
            plan_summary = "".join(plan_lines[:40])
        except Exception:
            plan_summary = ""

    payload = {
        "git_diff_u0": diff_text,
        "plan_summary": plan_summary,
        "target_file": target,
        "cognitive_isolation": True,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    return json.dumps(payload, indent=2)


def execute_external_oracle(
    oracle_cmd: str,
    target_file: str = "",
    prompt_or_spec: str = "",
    cwd: Optional[str] = None,
    timeout: float = 30.0,
    event_stream_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Weapon 4 Enhancement: External Stateless Adversarial Oracle.
    Executes a secondary model CLI, external prover, or adversarial fuzzer via subprocess.
    Eliminates single-LLM cognitive blind spots without multi-agent chat overhead.
    """
    working_dir = cwd or _REPO_ROOT
    start_time = datetime.now(timezone.utc)

    cmd = oracle_cmd
    if "{target}" in cmd and target_file:
        cmd = cmd.replace("{target}", target_file)

    cmd_parts = split_cmd_portable(cmd)

    effective_input = prompt_or_spec if prompt_or_spec else prepare_stateless_oracle_context(working_dir, target_file)

    try:
        proc = subprocess.run(
            cmd_parts,
            input=effective_input,
            cwd=working_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()
        output = proc.stdout.strip()
        passed = proc.returncode == 0

        parsed_data = None
        oracle_json_repaired = False
        if output:
            try:
                parsed_data = json.loads(output)
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                try:
                    repaired = ConstrainedDecoder().project_json(output)
                    if isinstance(repaired, (dict, list)):
                        parsed_data = repaired
                        oracle_json_repaired = True
                except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                    parsed_data = None
                    oracle_json_repaired = False

        record_solo_swarm_event(
            event_type="ORACLE_EVALUATED",
            actor="external-oracle",
            payload={
                "oracle_cmd": oracle_cmd,
                "target_file": target_file,
                "passed": passed,
                "exit_code": proc.returncode,
                "duration_sec": duration_sec,
                "oracle_json_repaired": oracle_json_repaired,
            },
            stream_path=event_stream_path,
            repo_root=working_dir,
        )

        return {
            "status": "ORACLE_CERTIFIED" if passed else "ORACLE_VIOLATION_DETECTED",
            "passed": passed,
            "exit_code": proc.returncode,
            "duration_sec": duration_sec,
            "oracle_cmd": oracle_cmd,
            "target_file": target_file,
            "output": output,
            "parsed": parsed_data,
            "oracle_json_repaired": oracle_json_repaired,
            "message": (
                "✅ External Oracle Certified: Secondary model / oracle passed without counter-examples."
                if passed
                else f"⚠️ External Oracle Violation: Secondary model / oracle returned exit code {proc.returncode}."
            ),
        }
    except subprocess.TimeoutExpired:
        duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()
        return {
            "status": "ORACLE_TIMEOUT",
            "passed": False,
            "exit_code": 124,
            "duration_sec": duration_sec,
            "error": f"External oracle timed out after {timeout}s",
            "oracle_cmd": oracle_cmd,
        }
    except Exception as e:
        duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()
        return {
            "status": "ORACLE_ERROR",
            "passed": False,
            "exit_code": 1,
            "duration_sec": duration_sec,
            "error": str(e),
            "oracle_cmd": oracle_cmd,
        }


def verify_neuro_symbolic_constraints(
    target_file: str,
    constraint_type: str = "cycle",
    repo_root: Optional[str] = None,
    event_stream_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Weapon 2 Phase 3 Enhancement: Tier 15 Neuro-Symbolic Invariant Verification.
    Offloads structural, topological, and contract constraints to deterministic solvers (Z3 / DPLL / DependencyCycleSolver).
    Mathematically proves acyclicity and invariant compliance without LLM subjectivity.
    Supports Python (AST), TypeScript/JavaScript (regex import extraction), and Groovy/Java.
    """
    root = repo_root or _REPO_ROOT
    abs_target = os.path.abspath(target_file) if os.path.isabs(target_file) else os.path.join(root, target_file)

    if not os.path.isfile(abs_target):
        return {
            "status": "ERROR",
            "passed": False,
            "error": f"File not found: {abs_target}",
        }

    abs_root = os.path.abspath(root)
    if repo_root is not None:
        effective_root = abs_root
    else:
        try:
            is_inside = os.path.commonpath([abs_root, abs_target]) == abs_root
        except ValueError:
            is_inside = False
        effective_root = abs_root if is_inside else os.path.dirname(abs_target)

    start_time = datetime.now(timezone.utc)
    try:
        from tools.reasoning.neuro_symbolic_solver import DependencyCycleSolver

        edges = _build_transitive_import_edges(abs_target, effective_root)

        cycle_sol = DependencyCycleSolver.solve(edges)
        duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()
        has_cycle = cycle_sol.has_cycle

        # Formal Contract & Invariant Verification for Python targets
        formal_report = None
        contract_passed = True
        if abs_target.endswith(".py"):
            try:
                formal_report = FormalContractVerifier.verify_module_contracts(abs_target)
                if formal_report.get("status") == "CONTRACT_VIOLATION_DETECTED":
                    contract_passed = False
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass

        passed = (not has_cycle) and contract_passed
        if not contract_passed:
            status_val = "CONTRACT_VIOLATION_DETECTED"
            msg = f"❌ Neuro-Symbolic Violation: Formal contract violation detected in {target_file}."
        elif has_cycle:
            status_val = "CYCLE_DETECTED"
            msg = f"❌ Neuro-Symbolic Violation: Circular dependency detected in {target_file}."
        else:
            status_val = "NEURO_SYMBOLIC_CERTIFIED"
            msg = "✅ Neuro-Symbolic Invariants Certified: Formal topological and constraint checks passed."

        record_solo_swarm_event(
            event_type="NEURO_SYMBOLIC_VERIFIED",
            actor="symbolic-solver",
            payload={
                "target_file": target_file,
                "constraint_type": constraint_type,
                "passed": passed,
                "has_cycle": cycle_sol.has_cycle,
                "formal_contract_passed": contract_passed,
                "duration_sec": duration_sec,
            },
            stream_path=event_stream_path,
            repo_root=root,
        )

        return {
            "status": status_val,
            "passed": passed,
            "target_file": target_file,
            "constraint_type": constraint_type,
            "edges_evaluated": len(edges),
            "has_cycle": cycle_sol.has_cycle,
            "cycles_found": cycle_sol.cycles_found,
            "topological_order": cycle_sol.topological_order,
            "formal_contracts": formal_report,
            "duration_sec": duration_sec,
            "message": msg,
        }
    except Exception as e:
        duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()
        return {
            "status": "NEURO_SYMBOLIC_ERROR",
            "passed": False,
            "error": str(e),
            "duration_sec": duration_sec,
        }


def run_deterministic_race_audit(
    action_factory: Callable[[List[str]], Tuple[Any, List[ConcurrentAction]]],
    invariant_check: Callable[[Any], bool],
    invariant_name: str = "Invariant Holds",
) -> RaceAuditResult:
    """Audits concurrent actions across all deterministic step interleavings without flaky sleeps."""
    scheduler = DeterministicRaceScheduler()
    return scheduler.audit_concurrency(
        action_factory=action_factory,
        invariant_check=invariant_check,
        invariant_name=invariant_name,
    )


def run_debate(
    proposal: str,
    context: Optional[str] = None,
    rounds: int = 3,
    judge_mode: str = "strict",
    repo_root: Optional[str] = None,
    oracle_cmd: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Weapon 4: Run Prover-Verifier debate with 4 Contrarian Perspectives and extract adversarial test cases.
    If oracle_cmd is provided, executes an external adversary/prover to inject verified counter-examples.
    """
    root = repo_root or _REPO_ROOT

    # Milestone 3: Enrich context with Contrarian Adversarial Perspectives
    adversarial_context = (context or "") + "\n\nAdversarial Evaluation Directives:\n" + "\n".join(f"- {p}" for p in CONTRARIAN_PERSPECTIVES)

    game = ProverVerifierGame(repo_root=root)
    result = game.run_debate(proposal=proposal, context=adversarial_context, rounds=rounds, judge_mode=judge_mode)

    # Automatically extract counter_examples into structured test scenarios
    counter_examples = []
    for item in result.get("transcript", []):
        vc = item.get("verifier_counter", {})
        for ce in vc.get("counter_examples", []):
            if ce not in counter_examples:
                counter_examples.append(ce)

    # External Adversarial Oracle injection if provided
    oracle_res = None
    if oracle_cmd:
        oracle_res = execute_external_oracle(
            oracle_cmd=oracle_cmd,
            prompt_or_spec=proposal,
            cwd=root,
        )
        if not oracle_res.get("passed", False):
            out_msg = oracle_res.get("output", "")
            ce_msg = f"External Oracle Counter-example: {out_msg[:200]}"
            if ce_msg not in counter_examples:
                counter_examples.append(ce_msg)

    structured_test_scenarios = []
    for idx, ce in enumerate(counter_examples, 1):
        clean_name = ce.replace("Counter-example: ", "").strip()
        structured_test_scenarios.append({
            "id": f"TC-ADV-{idx:02d}",
            "description": clean_name,
            "category": "adversarial_boundary",
            "required_assert": "Explicit boundary validation preventing unhandled crash / silent pass",
        })

    # Milestone 4: Evaluate semantic consistency across debate arguments via SemanticEntropyEngine
    debate_hypotheses: List[str] = []
    for item in result.get("transcript", []):
        if isinstance(item, dict):
            for key, field_name in (("prover_argument", "claim"), ("verifier_counter", "refutation")):
                part = item.get(key)
                if isinstance(part, dict):
                    text_val = part.get(field_name)
                    if isinstance(text_val, str):
                        clean_val = text_val.strip()
                        if clean_val:
                            debate_hypotheses.append(clean_val)

    semantic_entropy: Optional[float] = None
    uncertainty_status: str = "ERROR_REVIEW_REQUIRED"
    code_write_permission: bool = False
    entropy_error: Optional[str] = None
    try:
        se_eval = SemanticEntropyEngine().evaluate_hypotheses(
            debate_hypotheses,
            query_context=proposal,
        )
        if not isinstance(se_eval, dict) or "semantic_entropy" not in se_eval:
            raise ValueError("SemanticEntropyEngine returned malformed evaluation payload")
        semantic_entropy = float(se_eval["semantic_entropy"])
        uncertainty_status = str(se_eval.get("uncertainty_status", "ERROR_REVIEW_REQUIRED"))
        code_write_permission = bool(se_eval.get("code_write_permission", False))
    except Exception as exc:
        # Fail-closed (M6 P1.4): never mask SemanticEntropyEngine failure as 0.0 entropy
        semantic_entropy = None
        uncertainty_status = "ERROR_REVIEW_REQUIRED"
        code_write_permission = False
        entropy_error = str(exc)

    return {
        "status": "COMPLETED",
        "proposal": proposal,
        "winner": result.get("winner"),
        "nash_equilibrium_score": result.get("nash_equilibrium_score"),
        "rounds_completed": result.get("rounds_completed"),
        "counter_examples_count": len(counter_examples),
        "counter_examples": counter_examples,
        "unresolved_vulnerabilities": result.get("unresolved_vulnerabilities", []),
        "structured_test_scenarios": structured_test_scenarios,
        "contrarian_perspectives_injected": len(CONTRARIAN_PERSPECTIVES),
        "semantic_entropy": semantic_entropy,
        "uncertainty_status": uncertainty_status,
        "code_write_permission": code_write_permission,
        "entropy_error": entropy_error,
        "oracle_result": oracle_res,
        "debate_raw": result,
    }


def _normalize_python_command(
    cmd_parts: List[str],
    platform_name: Optional[str] = None,
    resolved_which: Optional[str] = None,
    executable: Optional[str] = None,
) -> List[str]:
    """Rewrites Windows 'python3' / Store WindowsApps stub invocations to sys.executable.

    Guarantees:
      - Returns cmd_parts unchanged on non-win32 platforms or when cmd_parts is empty.
      - Leaves non-python3 binaries (pytest, node, npx, python) untouched.
      - Substitutes sys.executable on win32 when python3 is absent or resolves under WindowsApps.
    """
    if not cmd_parts:
        return []
    active_platform = sys.platform if platform_name is None else platform_name
    if active_platform != "win32":
        return list(cmd_parts)
    binary_name = os.path.basename(cmd_parts[0]).lower()
    if binary_name not in ("python3", "python3.exe"):
        return list(cmd_parts)
    effective_which = shutil.which(cmd_parts[0]) if resolved_which is None else resolved_which
    if not effective_which or "windowsapps" in effective_which.lower() or "windowsapps" in cmd_parts[0].lower():
        effective_executable = executable if executable is not None else sys.executable
        return [effective_executable, *cmd_parts[1:]]
    return list(cmd_parts)


class BaseTestAdapter:
    """Abstract interface for test runners across languages and frameworks."""

    name: str = "base"

    def execute(self, test_cmd: str, cwd: str, timeout: float = 120.0) -> Tuple[int, str]:
        cmd_parts = _normalize_python_command(split_cmd_portable(test_cmd))
        if not cmd_parts:
            return 1, "Execution exception: Empty test command"
        try:
            proc = subprocess.run(
                cmd_parts,
                cwd=cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=timeout,
                encoding="utf-8",
                errors="replace",
            )
            return proc.returncode, proc.stdout
        except subprocess.TimeoutExpired as e:
            return 124, f"TIMEOUT_ERROR: Execution timed out after {timeout}s: {e}"
        except FileNotFoundError as e:
            return 127, f"COMMAND_NOT_FOUND: Command '{cmd_parts[0]}' not found: {e}"
        except Exception as e:
            return 1, f"Execution exception: {e}"

    def check_tautology(self, output: str, test_cmd: str = "") -> Tuple[bool, Optional[str]]:
        return False, None


class PytestAdapter(BaseTestAdapter):
    """Native Python / Pytest Adapter with AST constant-propagation guard."""

    name: str = "pytest"

    def check_tautology(self, output: str, test_cmd: str = "") -> Tuple[bool, Optional[str]]:
        return detect_tautological_red(output, test_cmd=test_cmd)


class JestPlaywrightAdapter(BaseTestAdapter):
    """JavaScript / TypeScript Adapter for Jest, Vitest, and Playwright test runners."""

    name: str = "jest_playwright"

    def check_tautology(self, output: str, test_cmd: str = "") -> Tuple[bool, Optional[str]]:
        # Check test_cmd for inline cheats
        if re.search(
            r"expect\s*\(\s*(true|false|1|0|null|undefined)\s*\)\s*\.\s*(toBe|toEqual)\s*\(\s*(true|false|1|0|null|undefined)\s*\)",
            test_cmd,
            re.I,
        ):
            return True, "Jest/Playwright Tautology: Literal constant expect assertion in test command."

        for line in output.splitlines():
            line_s = line.strip()
            m = re.search(r"expect\s*\(\s*([^)]+)\s*\)\s*\.\s*toBe\s*\(\s*([^)]+)\s*\)", line_s)
            if m:
                l_val, r_val = m.group(1).strip(), m.group(2).strip()
                if is_literal_constant(l_val) and is_literal_constant(r_val) and l_val != r_val:
                    return True, f"Jest/Playwright Tautology: Literal comparison expect({l_val}).toBe({r_val}) in source."

            if "test.fail()" in line_s or "expect(true).toBe(false)" in line_s or "expect(false).toBeTruthy()" in line_s:
                return True, "Jest/Playwright Tautology: Forced failure without domain assertion."

        return False, None


class JUnitXMLAdapter(BaseTestAdapter):
    """JUnit XML Adapter for Katalon Studio, Groovy, Gradle, Maven, and XML test reports."""

    name: str = "junit_xml"

    def parse_xml_report(self, xml_path: str) -> Tuple[int, int, List[str]]:
        """Parses JUnit XML report file and returns (failures_count, errors_count, failure_messages)."""
        if not os.path.isfile(xml_path):
            return 0, 0, []
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            failures = []
            failures_count = int(root.attrib.get("failures", 0))
            errors_count = int(root.attrib.get("errors", 0))

            for tc in root.iter("testcase"):
                for fail in tc.iter("failure"):
                    msg = fail.attrib.get("message", "") or (fail.text or "").strip()
                    if msg:
                        failures.append(msg)
                for err in tc.iter("error"):
                    msg = err.attrib.get("message", "") or (err.text or "").strip()
                    if msg:
                        failures.append(msg)
            return failures_count, errors_count, failures
        except Exception:
            return 0, 0, []

    def check_tautology(self, output: str, test_cmd: str = "") -> Tuple[bool, Optional[str]]:
        xml_match = re.search(r"([a-zA-Z0-9_\-./\\:~]+\.xml)", test_cmd + " " + output)
        if xml_match:
            xml_file = xml_match.group(1)
            if os.path.isfile(xml_file):
                fails, errs, msgs = self.parse_xml_report(xml_file)
                for m in msgs:
                    is_t, reason = is_tautological_assertion(m)
                    if is_t:
                        return True, f"JUnit XML Tautology: {reason} in failure report."

        return detect_tautological_red(output, test_cmd=test_cmd)


def resolve_test_adapter(test_cmd: str, runner_override: Optional[str] = None) -> BaseTestAdapter:
    """Factory to resolve the appropriate test runner adapter."""
    if runner_override and runner_override.lower().strip() != "auto":
        ro = runner_override.lower().strip()
        if ro in ("jest", "playwright", "ts", "js"):
            return JestPlaywrightAdapter()
        elif ro in ("junit", "xml", "katalon", "groovy"):
            return JUnitXMLAdapter()
        elif ro == "pytest":
            return PytestAdapter()

    cmd_lower = test_cmd.lower()
    if any(k in cmd_lower for k in ("playwright", "jest", "vitest", "npm test", "npx ")):
        return JestPlaywrightAdapter()
    if any(k in cmd_lower for k in ("--junitxml", "katalon", "gradle", "mvn")):
        return JUnitXMLAdapter()
    return PytestAdapter()


def record_solo_swarm_event(
    event_type: str,
    actor: str,
    payload: Dict[str, Any],
    stream_path: Optional[str] = None,
    repo_root: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Subagent Skill: event-stream-qa-orchestrator
    Records a lifecycle event to the hash-chained QaEventStream.
    Safely falls back if stream recording is unavailable.
    """
    target_stream = stream_path or (
        os.path.join(repo_root, "reports", "solo_swarm_event_stream.jsonl")
        if repo_root
        else DEFAULT_EVENT_STREAM_PATH
    )
    try:
        os.makedirs(os.path.dirname(os.path.abspath(target_stream)), exist_ok=True)
        es = QaEventStream(repo_root=repo_root or _REPO_ROOT)
        if not os.path.exists(target_stream):
            es.init_stream(
                session_id=f"solo_swarm_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}",
                out_file=target_stream,
            )
        return es.record_event(
            stream_file=target_stream,
            event_type=event_type,
            actor=actor,
            payload=payload,
        )
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        return None


def query_instinct_guidance(domain: str = "general", repo_root: Optional[str] = None, limit: int = 2) -> List[str]:
    """
    Subagent Skill: qa-memory-os (QAInstinctVault)
    Queries learned failure patterns and heuristic instincts.
    Returns concise guidance strings to inject into candidate prompts.
    """
    root = repo_root or _REPO_ROOT
    db_path = os.path.join(root, ".agent_memory", "qa_memory.db")
    if not os.path.exists(db_path):
        return []
    try:
        vault = QAInstinctVault(db_path=db_path)
        instincts = vault.query_instincts(project_dir=root, domain=domain if domain != "general" else None, min_confidence=0.4)
        vault.close()
        guidance = []
        for inst in instincts[:limit]:
            act = inst.get("action")
            trig = inst.get("trigger")
            if act and trig:
                guidance.append(f"Avoid '{trig}': {act}")
            elif act:
                guidance.append(str(act))
        return guidance
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        return []


def record_instinct_observation(
    tool_name: str,
    error_signature: str,
    resolution: str,
    repo_root: Optional[str] = None,
) -> None:
    """
    Subagent Skill: qa-memory-os (QAInstinctVault)
    Records execution observation or learned instinct back into QAInstinctVault.
    """
    root = repo_root or _REPO_ROOT
    db_path = os.path.join(root, ".agent_memory", "qa_memory.db")
    try:
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        vault = QAInstinctVault(db_path=db_path)
        vault.record_observation(
            project_dir=root,
            tool_name=tool_name,
            error_signature=error_signature,
            resolution=resolution,
        )
        vault.close()
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass


def shard_test_execution(
    test_files: List[str],
    num_shards: int = 2,
    target_dir: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Subagent Skill: actor-qa-swarm (matrix_sharder)
    Splits test suite into balanced shards using Longest Processing Time (LPT) bin-packing.
    """
    root = target_dir or _REPO_ROOT
    return shard_tests_lpt(test_files, target_dir=root, num_shards=num_shards)


def extract_test_files_from_cmd(test_cmd: str, working_dir: Optional[str] = None) -> List[str]:
    """
    Extracts physical test file paths referenced in a test command.
    Matches paths with test naming conventions or standard extensions (.py, .ts, .js, .groovy).
    Handles file::test selector syntax and directory trees (e.g. pytest tests/).
    """
    cmd_str = (test_cmd or "").strip()
    if not cmd_str:
        return []
    root = working_dir or _REPO_ROOT
    raw_tokens = split_cmd_portable(test_cmd)
    found_files: List[str] = []
    test_exts = (".py", ".ts", ".js", ".jsx", ".tsx", ".groovy", ".java")

    for tok in raw_tokens:
        if tok.startswith("-"):
            continue
        clean_tok = tok.strip("'\"").split("::")[0]
        if any(clean_tok.endswith(ext) for ext in test_exts) or "test" in clean_tok.lower():
            resolved = clean_tok if os.path.isabs(clean_tok) else os.path.join(root, clean_tok)
            if os.path.isfile(resolved):
                found_files.append(resolved)
            elif os.path.isdir(resolved):
                for dirpath, _, filenames in os.walk(resolved):
                    for fn in filenames:
                        if any(fn.endswith(ext) for ext in test_exts) or fn.startswith("conftest"):
                            found_files.append(os.path.join(dirpath, fn))

    return sorted(list(set(found_files)))


def compute_test_files_snapshot(
    test_cmd: str = "",
    working_dir: Optional[str] = None,
    files_override: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Milestone 2 (Cryptographic Test Tree Snapshot):
    Computes SHA-256 content hashes of all relevant test files.
    Returns composite tree_hash and individual relative path hashes.
    """
    root = working_dir or _REPO_ROOT
    if files_override is not None:
        targets: List[str] = []
        for f in files_override:
            fp = f if os.path.isabs(f) else os.path.join(root, f)
            targets.append(fp)
    else:
        targets = extract_test_files_from_cmd(test_cmd, working_dir=root)

    file_hashes: Dict[str, str] = {}
    for fp in sorted(targets):
        if os.path.isfile(fp):
            try:
                with open(fp, "rb") as fh:
                    h = hashlib.sha256(fh.read()).hexdigest()
                rel = os.path.relpath(fp, root)
                file_hashes[rel] = h
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass

    if file_hashes:
        tree_body = "".join(f"{rel}:{file_hashes[rel]}\n" for rel in sorted(file_hashes.keys()))
        tree_hash = hashlib.sha256(tree_body.encode("utf-8")).hexdigest()
    else:
        tree_hash = ""

    return {
        "tree_hash": tree_hash,
        "files": file_hashes,
        "total_files": len(file_hashes),
    }


def lock_test_files(test_files: List[str], repo_root: Optional[str] = None) -> List[str]:
    """Standalone utility to lock test files to OS read-only mode."""
    guard = ReadOnlyTestGuard(test_files, repo_root=repo_root)
    return guard.lock()


def unlock_test_files(test_files: List[str], repo_root: Optional[str] = None) -> List[str]:
    """Standalone utility to restore write permissions (0o644) to test files."""
    root = repo_root or _REPO_ROOT
    unlocked: List[str] = []
    for f in test_files:
        fp = os.path.abspath(f) if os.path.isabs(f) else os.path.join(root, f)
        if os.path.isfile(fp):
            try:
                os.chmod(fp, 0o644)
                unlocked.append(fp)
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass
    return unlocked


def certify_red_phase(
    test_cmd: str,
    receipt_path: Optional[str] = None,
    cwd: Optional[str] = None,
    runner: Optional[str] = None,
    event_stream_path: Optional[str] = None,
    target_files: Optional[List[str]] = None,
    require_four_scenarios: bool = False,
    milestone_id: Optional[str] = None,
    ttl_seconds: Optional[int] = None,
    recertify_red: bool = False,
    plan_slug: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Weapon 1: Physically execute test_cmd and certify that tests FAIL (Red Phase).
    Enforces Anti-Cheat Tautology checks, 4-scenario coverage binding, and target file relevance.
    Saves forensic failure receipt to receipt_path (or milestone-scoped reports/solo_receipts/<id>_red.json).
    """
    if not test_cmd or not test_cmd.strip():
        return {
            "status": "ERROR",
            "passed": False,
            "error": "Missing test command. Provide a non-empty test command via --test-cmd.",
        }

    working_dir = cwd or _REPO_ROOT
    if receipt_path and receipt_path != DEFAULT_RECEIPT_PATH:
        target_receipt = receipt_path
    elif milestone_id:
        target_receipt = resolve_red_receipt_path(working_dir, milestone_id=milestone_id, plan_slug=plan_slug)
    else:
        target_receipt = receipt_path or DEFAULT_RECEIPT_PATH
    os.makedirs(os.path.dirname(os.path.abspath(target_receipt)), exist_ok=True)

    adapter = resolve_test_adapter(test_cmd, runner_override=runner)

    # Execute test command via adapter
    start_time = datetime.now(timezone.utc)
    exit_code, output = adapter.execute(test_cmd, cwd=working_dir)
    duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()

    # Red-First Invariant: Test MUST fail initially!
    if exit_code == 0:
        return {
            "status": "FAKE_RED_REJECTED",
            "passed": False,
            "test_cmd": test_cmd,
            "exit_code": exit_code,
            "error": "Fake Red Violation: Test passed on initial run. Test MUST fail before implementation to verify Red Phase.",
            "duration_sec": duration_sec,
        }

    # Milestone 2 & 3 Anti-Cheat: Reject literal tautological failures via adapter
    is_tautological, violation_msg = adapter.check_tautology(output, test_cmd=test_cmd)
    if is_tautological:
        return {
            "status": "TAUTOLOGICAL_RED_REJECTED",
            "passed": False,
            "test_cmd": test_cmd,
            "exit_code": exit_code,
            "error": violation_msg,
            "duration_sec": duration_sec,
        }

    # Semantic Red Verification: Categorize failure and reject environmental / syntax / timeout crashes
    category, is_semantic, cat_msg = classify_test_failure(exit_code, output, adapter_name=adapter.name)
    if not is_semantic:
        return {
            "status": f"{category}_RED_REJECTED",
            "passed": False,
            "test_cmd": test_cmd,
            "exit_code": exit_code,
            "failure_category": category,
            "error": f"Semantic Red Failure Rejection ({category}): {cat_msg}",
            "duration_sec": duration_sec,
        }

    # Milestone 2: Compute cryptographic test tree snapshot
    test_snapshot = compute_test_files_snapshot(test_cmd=test_cmd, working_dir=working_dir)
    test_tree_hash = test_snapshot.get("tree_hash", "")
    test_files_map = test_snapshot.get("files", {})
    executed_test_files = list(test_files_map.keys()) or extract_test_files_from_cmd(test_cmd)

    # Milestone 4 (P1.1): 4-Scenario Red Coverage Binding
    scenario_report = analyze_four_scenario_coverage(
        executed_test_files, output=output, working_dir=working_dir
    )
    scenario_coverage = scenario_report["coverage"]
    if require_four_scenarios and not scenario_report["complete"]:
        missing_str = ", ".join(scenario_report["missing_scenarios"])
        return {
            "status": "MISSING_SCENARIO_COVERAGE_REJECTED",
            "passed": False,
            "test_cmd": test_cmd,
            "exit_code": exit_code,
            "scenario_coverage": scenario_coverage,
            "missing_scenarios": scenario_report["missing_scenarios"],
            "error": f"Red Phase 4-Scenario Binding Violation: Missing required scenario categories: {missing_str}.",
            "duration_sec": duration_sec,
        }

    # Milestone 4 (P1.1): Target Relevance Binding (reject unrelated semantic failures)
    target_binding: Dict[str, Any] = {
        "checked": False,
        "matched": True,
        "matched_targets": [],
        "unmatched_targets": [],
        "evidence": {},
    }
    if target_files:
        is_relevant, target_binding = verify_red_target_relevance(
            executed_test_files,
            output=output,
            target_files=list(target_files),
            working_dir=working_dir,
        )
        if not is_relevant:
            return {
                "status": "UNRELATED_TARGET_RED_REJECTED",
                "passed": False,
                "test_cmd": test_cmd,
                "exit_code": exit_code,
                "scenario_coverage": scenario_coverage,
                "target_files": list(target_files),
                "target_binding": target_binding,
                "error": f"Unrelated Target Red Failure Rejection: Failure trace and tests do not bind to changed target file(s): {', '.join(target_files)}.",
                "duration_sec": duration_sec,
            }

    # Compress long test logs via HistoryProcessorPipeline while preserving active error lines
    excerpt_text, log_compression = compress_solo_log_history(output, keep_last=2, max_excerpt_lines=30)
    sha_hash = hashlib.sha256(output.encode("utf-8", errors="replace")).hexdigest()

    # Subagent Skill: failure-autopsy-and-healing (pinpoint_failure error fingerprinting)
    try:
        err_fingerprint = compute_error_fingerprint(adapter.name, excerpt_text)
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        err_fingerprint = f"fp_{hashlib.md5(excerpt_text.encode('utf-8', errors='replace'), usedforsecurity=False).hexdigest()[:8]}"

    commit_hash = _resolve_git_head(working_dir)
    normalized_cmd = normalize_test_command(test_cmd)
    certified_at = datetime.now(timezone.utc).isoformat()
    effective_ttl = resolve_red_receipt_ttl(ttl_seconds=ttl_seconds, default_ttl=900)

    receipt_payload: Dict[str, Any] = {
        "status": "CERTIFIED_RED",
        "certified_at": certified_at,
        "runner": adapter.name,
        "is_semantic_red": is_semantic,
        "failure_category": category,
        "commit_hash": commit_hash,
        "ttl_seconds": effective_ttl,
        "test_cmd": test_cmd,
        "normalized_cmd": normalized_cmd,
        "executed_tests": list(executed_test_files),
        "exit_code": exit_code,
        "duration_sec": duration_sec,
        "failure_sha256": sha_hash,
        "error_fingerprint": err_fingerprint,
        "failure_excerpt": excerpt_text,
        "log_compression": log_compression,
        "test_tree_hash": test_tree_hash,
        "test_files": test_files_map,
        "scenario_coverage": scenario_coverage,
        "target_binding": target_binding,
    }
    if milestone_id:
        receipt_payload["milestone_id"] = milestone_id

    if recertify_red and os.path.isfile(target_receipt):
        try:
            with open(target_receipt, "r", encoding="utf-8") as prev_fh:
                prev_data = json.load(prev_fh)
            receipt_payload = recertify_red_receipt_payload(
                prev_data if isinstance(prev_data, dict) else None,
                receipt_payload,
                key=_get_receipt_hmac_key(),
            )
            receipt_hmac = str(receipt_payload["receipt_hmac"])
        except ValueError as exc:
            return {
                "status": "RECERTIFY_TAMPERED_PRIOR_RECEIPT",
                "passed": False,
                "test_cmd": test_cmd,
                "error": str(exc),
                "duration_sec": duration_sec,
            }
        except (OSError, json.JSONDecodeError):
            receipt_hmac = compute_red_receipt_hmac(receipt_payload)
            receipt_payload["receipt_hmac"] = receipt_hmac
    else:
        receipt_hmac = compute_red_receipt_hmac(receipt_payload)
        receipt_payload["receipt_hmac"] = receipt_hmac

    _write_json_atomic(target_receipt, receipt_payload)

    # Subagent Skill: event-stream-qa-orchestrator (cryptographic hash-chaining)
    record_solo_swarm_event(
        event_type="RED_CERTIFIED",
        actor="red-team",
        payload={
            "test_cmd": test_cmd,
            "normalized_cmd": normalized_cmd,
            "commit_hash": commit_hash,
            "exit_code": exit_code,
            "failure_sha256": sha_hash,
            "error_fingerprint": err_fingerprint,
            "test_tree_hash": test_tree_hash,
            "scenario_coverage": scenario_coverage,
            "receipt_hmac": receipt_hmac,
        },
        stream_path=event_stream_path,
        repo_root=working_dir,
    )

    # Subagent Skill: qa-memory-os (QAInstinctVault observation)
    record_instinct_observation(
        tool_name=adapter.name,
        error_signature=err_fingerprint,
        resolution=f"Awaiting Blue implementation for: {test_cmd}",
        repo_root=working_dir,
    )

    return {
        "status": "CERTIFIED_RED",
        "passed": True,
        "runner": adapter.name,
        "milestone_id": milestone_id,
        "test_cmd": test_cmd,
        "normalized_cmd": normalized_cmd,
        "commit_hash": commit_hash,
        "executed_tests": list(executed_test_files),
        "exit_code": exit_code,
        "duration_sec": duration_sec,
        "receipt_file": target_receipt,
        "receipt_hmac": receipt_hmac,
        "recertified_from_hmac": receipt_payload.get("recertified_from_hmac"),
        "failure_sha256": sha_hash,
        "error_fingerprint": err_fingerprint,
        "test_tree_hash": test_tree_hash,
        "test_files": test_files_map,
        "scenario_coverage": scenario_coverage,
        "target_binding": target_binding,
        "log_compression": log_compression,
        "message": f"✅ Red Phase Certified ({adapter.name}): Tests failed as expected. Signed Red Receipt recorded.",
    }


def _is_git_ancestor(older_commit: str, newer_commit: str, working_dir: str) -> bool:
    """Returns True if older_commit is a git ancestor of newer_commit."""
    if not older_commit or not newer_commit or older_commit == "unknown" or newer_commit == "unknown":
        return False
    try:
        proc = subprocess.run(
            ["git", "merge-base", "--is-ancestor", older_commit, newer_commit],
            cwd=working_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode == 0
    except OSError:
        return False


def certify_green_phase(
    test_cmd: str,
    receipt_path: Optional[str] = None,
    cwd: Optional[str] = None,
    runner: Optional[str] = None,
    event_stream_path: Optional[str] = None,
    shard_count: int = 1,
    circuit_breaker: Optional[LocatorRetryCircuitBreaker] = None,
    target_id: Optional[str] = None,
    sandbox_mode: str = "worktree",
    sandbox: Optional[SandboxBackend] = None,
    milestone_id: Optional[str] = None,
    allow_commit_progression: Optional[bool] = None,
    plan_slug: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Weapon 2: Execute test_cmd and verify that tests now PASS (Green Phase).
    Requires a valid HMAC-signed prior Red Receipt bound to HEAD (or ancestor commit with intact
    test_tree_hash in milestone-scoped mode), TTL, and normalized command.
    Enforces LocatorRetryCircuitBreaker (2 consecutive strikes -> CIRCUIT_BREAKER_OPEN)
    and executes tests inside a pluggable SandboxBackend (WorktreeSandbox default).
    """
    if not test_cmd or not test_cmd.strip():
        return {
            "status": "ERROR",
            "passed": False,
            "error": "Missing test command. Provide a non-empty test command via --test-cmd.",
        }

    working_dir = cwd or _REPO_ROOT
    if receipt_path and receipt_path != DEFAULT_RECEIPT_PATH:
        target_receipt = receipt_path
    elif milestone_id:
        slugged_cand = resolve_red_receipt_path(working_dir, milestone_id=milestone_id, plan_slug=plan_slug)
        legacy_cand = resolve_red_receipt_path(working_dir, milestone_id=milestone_id)
        target_receipt = slugged_cand if (plan_slug and os.path.exists(slugged_cand)) else legacy_cand
    else:
        target_receipt = receipt_path or DEFAULT_RECEIPT_PATH

    # Verify prior Red Receipt existence
    if not os.path.exists(target_receipt):
        return {
            "status": "MISSING_RED_RECEIPT",
            "passed": False,
            "test_cmd": test_cmd,
            "error": f"Cannot certify Green Phase without a prior Red Receipt at '{target_receipt}'. Run --red first!",
        }

    try:
        with open(target_receipt, "r", encoding="utf-8") as receipt_fh:
            red_data = json.load(receipt_fh)
        if not isinstance(red_data, dict) or red_data.get("status") != "CERTIFIED_RED":
            return {
                "status": "INVALID_RED_RECEIPT",
                "passed": False,
                "error": f"Prior receipt does not have 'CERTIFIED_RED' status: found {red_data.get('status') if isinstance(red_data, dict) else type(red_data).__name__}",
            }
    except Exception as e:
        return {
            "status": "CORRUPT_RED_RECEIPT",
            "passed": False,
            "error": f"Failed to read Red Receipt: {e}",
        }

    # P0.2 Cryptographic Integrity Check: Verify HMAC-SHA256 before trusting any receipt field
    if not _verify_red_receipt_hmac(red_data):
        return {
            "status": "TAMPERED_RED_RECEIPT",
            "passed": False,
            "test_cmd": test_cmd,
            "error": "Red Receipt HMAC-SHA256 verification failed: receipt was modified or unsigned. Re-run --red.",
        }

    # Mandatory valid ISO-8601 certified_at & TTL check (fail-closed)
    cert_at_str = red_data.get("certified_at")
    if not isinstance(cert_at_str, str) or not cert_at_str.strip():
        return {
            "status": "INVALID_RED_RECEIPT",
            "passed": False,
            "test_cmd": test_cmd,
            "error": "Red Receipt missing mandatory ISO-8601 'certified_at' timestamp.",
        }
    try:
        cert_at = datetime.fromisoformat(cert_at_str.replace("Z", "+00:00"))
        if cert_at.tzinfo is None:
            cert_at = cert_at.replace(tzinfo=timezone.utc)
    except ValueError as exc:
        return {
            "status": "INVALID_RED_RECEIPT",
            "passed": False,
            "test_cmd": test_cmd,
            "error": f"Red Receipt has malformed ISO-8601 'certified_at' timestamp: {exc}",
        }

    ttl_seconds = red_data.get("ttl_seconds", 900)
    if not isinstance(ttl_seconds, (int, float)) or ttl_seconds <= 0:
        return {
            "status": "INVALID_RED_RECEIPT",
            "passed": False,
            "test_cmd": test_cmd,
            "error": f"Red Receipt has invalid ttl_seconds: {ttl_seconds!r}",
        }

    age_sec = (datetime.now(timezone.utc) - cert_at).total_seconds()
    if age_sec > ttl_seconds or age_sec < -60:
        return {
            "status": "EXPIRED_RED_RECEIPT",
            "passed": False,
            "test_cmd": test_cmd,
            "error": f"Red Receipt expired ({int(age_sec)}s old > {int(ttl_seconds)}s TTL). Re-run Red phase to verify fresh failure.",
        }

    # Commit binding check (supports ancestor commit progression when test_tree_hash is intact in milestone mode)
    red_commit = red_data.get("commit_hash")
    current_head = _resolve_git_head(working_dir)
    commit_progressed = False
    can_progress_commit = (
        allow_commit_progression
        if allow_commit_progression is not None
        else bool(milestone_id or red_data.get("milestone_id"))
    )
    if not isinstance(red_commit, str) or not red_commit.strip():
        return {
            "status": "COMMIT_MISMATCH_REJECTED",
            "passed": False,
            "test_cmd": test_cmd,
            "error": f"Commit Mismatch: Red receipt is bound to commit '{red_commit}', but current HEAD is '{current_head}'.",
        }
    if red_commit != current_head:
        expected_hash_for_prog = red_data.get("test_tree_hash", "")
        recorded_for_prog = red_data.get("test_files") or {}
        if can_progress_commit and expected_hash_for_prog and _is_git_ancestor(red_commit, current_head, working_dir):
            prog_snap = compute_test_files_snapshot(
                test_cmd=test_cmd,
                working_dir=working_dir,
                files_override=list(recorded_for_prog.keys()),
            )
            if prog_snap.get("tree_hash") == expected_hash_for_prog:
                commit_progressed = True
            else:
                return {
                    "status": "TEST_TAMPERING_DETECTED",
                    "passed": False,
                    "test_cmd": test_cmd,
                    "error": "Tampering Violation: Test tree hash changed across commit progression.",
                }
        else:
            return {
                "status": "COMMIT_MISMATCH_REJECTED",
                "passed": False,
                "test_cmd": test_cmd,
                "error": f"Commit Mismatch: Red receipt is bound to commit '{red_commit}', but current HEAD is '{current_head}'.",
            }

    # Strict normalized command matching (no blanket inline exemption)
    norm_green = normalize_test_command(test_cmd)
    norm_red = red_data.get("normalized_cmd") or normalize_test_command(red_data.get("test_cmd", ""))
    if not norm_red or norm_green != norm_red:
        return {
            "status": "COMMAND_MISMATCH_REJECTED",
            "passed": False,
            "test_cmd": test_cmd,
            "error": f"Command Mismatch: Green command '{test_cmd}' does not match certified Red command '{red_data.get('test_cmd', '')}'.",
        }

    # Milestone 2 Anti-Tamper Check: Verify test files were NOT altered by Blue Team
    expected_tree_hash = red_data.get("test_tree_hash", "")
    recorded_files = red_data.get("test_files") or {}
    if expected_tree_hash:
        current_snapshot = compute_test_files_snapshot(
            test_cmd=test_cmd,
            working_dir=working_dir,
            files_override=list(recorded_files.keys()),
        )
        if current_snapshot.get("tree_hash") != expected_tree_hash:
            tampered_files: List[str] = []
            for f_rel, exp_h in recorded_files.items():
                curr_h = current_snapshot.get("files", {}).get(f_rel)
                if curr_h is None or curr_h != exp_h:
                    tampered_files.append(f_rel)
            for f_rel in current_snapshot.get("files", {}):
                if f_rel not in recorded_files and f_rel not in tampered_files:
                    tampered_files.append(f_rel)

            record_solo_swarm_event(
                event_type="TEST_TAMPERING_DETECTED",
                actor="green-sentinel",
                payload={
                    "test_cmd": test_cmd,
                    "tampered_files": tampered_files,
                    "expected_tree_hash": expected_tree_hash,
                    "current_tree_hash": current_snapshot.get("tree_hash"),
                },
                stream_path=event_stream_path,
                repo_root=working_dir,
            )

            return {
                "status": "TEST_TAMPERING_DETECTED",
                "passed": False,
                "test_cmd": test_cmd,
                "error": f"Tampering Violation: {len(tampered_files)} test file(s) modified or deleted after Red Phase certification. Blue Team is strictly forbidden from modifying Red tests.",
                "tampered_files": tampered_files,
                "expected_tree_hash": expected_tree_hash,
                "current_tree_hash": current_snapshot.get("tree_hash"),
            }

    # P0.2 Circuit Breaker Guardrail: Halt after 2 consecutive strikes on the same target
    breaker = circuit_breaker or LocatorRetryCircuitBreaker(
        max_failures=2,
        state_file=os.path.join(os.path.dirname(os.path.abspath(target_receipt)), ".solo_breaker_state.json"),
    )
    breaker_target = target_id or norm_green
    if breaker.is_tripped(breaker_target):
        cb_state = breaker.evaluate_retry_guard(breaker_target)
        return {
            "status": "CIRCUIT_BREAKER_OPEN",
            "passed": False,
            "test_cmd": test_cmd,
            "circuit_breaker": cb_state,
            "error": (
                f"Circuit Breaker OPEN for '{breaker_target}' after {cb_state['failure_count']} "
                f"consecutive failures. Blind retries halted; escalate or reset breaker."
            ),
        }

    adapter = resolve_test_adapter(test_cmd, runner_override=runner)

    # P0.3 Pluggable Ephemeral Sandbox execution (WorktreeSandbox default; opt-in Docker; opt-out Host)
    try:
        sbx_backend = sandbox if sandbox is not None else create_sandbox_backend(sandbox_mode)
    except ValueError as exc:
        return {
            "status": "ERROR",
            "passed": False,
            "test_cmd": test_cmd,
            "error": str(exc),
        }

    use_isolated_sandbox = sbx_backend.name != "host"
    sandbox_dir = sbx_backend.prepare(working_dir, list(recorded_files.keys())) if use_isolated_sandbox else working_dir
    sandbox_info = {
        "backend": sbx_backend.name,
        "isolated": use_isolated_sandbox,
        "isolated_root": sandbox_dir,
    }

    def _exec_cmd(cmd_str: str) -> Tuple[int, str]:
        if use_isolated_sandbox:
            return sbx_backend.execute(cmd_str, sandbox_dir, timeout=120.0)
        return adapter.execute(cmd_str, cwd=working_dir)

    try:
        # Actor Swarm Matrix Sharding execution if shard_count > 1
        raw_words = test_cmd.split()
        test_files = [w for w in raw_words if w.startswith("tests/") or w.endswith(".py") or w.endswith(".ts") or w.endswith(".groovy")]
        if shard_count > 1 and len(test_files) > 1:
            shards = shard_test_execution(test_files, num_shards=shard_count, target_dir=working_dir)
            prefix_words = [w for w in raw_words if w not in test_files]
            if not prefix_words:
                prefix_words = [sys.executable, "-m", "pytest"]
            start_time = datetime.now(timezone.utc)
            shard_results = []
            with ThreadPoolExecutor(max_workers=min(len(shards), shard_count)) as executor:
                def _run_shard(shard: Dict[str, Any]) -> Tuple[int, str, List[str]]:
                    cmd_parts = prefix_words + shard["tests"]
                    s_cmd = " ".join(cmd_parts)
                    s_code, s_out = _exec_cmd(s_cmd)
                    return s_code, s_out, shard["tests"]

                futures = [executor.submit(_run_shard, s) for s in shards if s["tests"]]
                for fut in futures:
                    s_code, s_out, s_tests = fut.result()
                    shard_results.append({"exit_code": s_code, "tests": s_tests, "output": s_out})

            duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()
            failed_shards = [sr for sr in shard_results if sr["exit_code"] != 0]
            if failed_shards:
                shard_excerpt, shard_comp = compress_solo_log_history(
                    failed_shards[0]["output"], keep_last=2, max_excerpt_lines=20
                )
                triage = _build_green_failure_triage(adapter.name, test_cmd, shard_excerpt)
                breaker.record_failure(breaker_target, error_message=f"{len(failed_shards)}/{len(shards)} shards failed")
                return {
                    "status": "GREEN_FAILED",
                    "passed": False,
                    "test_cmd": test_cmd,
                    "sharded": True,
                    "shards_count": len(shards),
                    "exit_code": 1,
                    "circuit_breaker": breaker.evaluate_retry_guard(breaker_target),
                    "sandbox": sandbox_info,
                    "error": f"{len(failed_shards)}/{len(shards)} shards failed in parallel execution.",
                    "duration_sec": duration_sec,
                    "error_fingerprint": triage["error_fingerprint"],
                    "triage_diagnostics": triage,
                    "failure_excerpt": shard_excerpt,
                    "log_compression": shard_comp,
                }
            exit_code = 0
        else:
            # Standard sequential execution inside sandbox
            start_time = datetime.now(timezone.utc)
            exit_code, output = _exec_cmd(test_cmd)
            duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()

            if exit_code != 0:
                green_excerpt, green_comp = compress_solo_log_history(
                    output, keep_last=2, max_excerpt_lines=20
                )
                triage = _build_green_failure_triage(adapter.name, test_cmd, green_excerpt)
                breaker.record_failure(breaker_target, error_message=f"Green command exited with {exit_code}")
                return {
                    "status": "GREEN_FAILED",
                    "passed": False,
                    "test_cmd": test_cmd,
                    "exit_code": exit_code,
                    "circuit_breaker": breaker.evaluate_retry_guard(breaker_target),
                    "sandbox": sandbox_info,
                    "error": "Tests are still failing. Blue implementer must fix logic until exit code is 0.",
                    "duration_sec": duration_sec,
                    "error_fingerprint": triage["error_fingerprint"],
                    "triage_diagnostics": triage,
                    "failure_excerpt": green_excerpt,
                    "log_compression": green_comp,
                }
    finally:
        if use_isolated_sandbox:
            sbx_backend.cleanup(sandbox_dir)

    # Reset circuit breaker consecutive failure counter on pass
    breaker.record_success(breaker_target)

    # Subagent Skill: event-stream-qa-orchestrator (cryptographic hash-chaining)
    record_solo_swarm_event(
        event_type="GREEN_CERTIFIED",
        actor="blue-team",
        payload={
            "test_cmd": test_cmd,
            "exit_code": 0,
            "duration_sec": duration_sec,
            "sandbox_backend": sbx_backend.name,
        },
        stream_path=event_stream_path,
        repo_root=working_dir,
    )

    # Subagent Skill: qa-memory-os (QAInstinctVault observation)
    record_instinct_observation(
        tool_name=adapter.name,
        error_signature=red_data.get("failure_sha256", "clean")[:16],
        resolution=f"Certified passing logic for: {test_cmd}",
        repo_root=working_dir,
    )

    return {
        "status": "CERTIFIED_GREEN",
        "passed": True,
        "test_cmd": test_cmd,
        "exit_code": 0,
        "duration_sec": duration_sec,
        "sharded": shard_count > 1 and len(test_files) > 1,
        "red_certified_at": red_data.get("certified_at"),
        "commit_progressed": commit_progressed,
        "circuit_breaker": breaker.evaluate_retry_guard(breaker_target),
        "sandbox": sandbox_info,
        "message": f"✅ Green Phase Certified ({sbx_backend.name} sandbox): All tests pass with zero exceptions.",
    }


def _run_mutation_in_sandbox(
    backend: SandboxBackend,
    sandbox_dir: str,
    sandbox_target: str,
    min_score: float,
    sandbox_test_cmd: str,
    timeout: float,
    diff_only: bool,
    mutation_scope: Optional[str],
    allow_full_fallback: bool,
) -> Dict[str, Any]:
    """Executes micro_mutator.evaluate_target inside an isolated sandbox subprocess."""
    import base64 as _b64
    sentinel = "__SYNAPSE_MUT_JSON__:"
    payload_args = json.dumps({
        "target_path": sandbox_target,
        "min_score": min_score,
        "test_cmd": sandbox_test_cmd,
        "timeout": timeout,
        "diff_only": diff_only,
        "mutation_scope": mutation_scope,
        "allow_full_fallback": allow_full_fallback,
        "sandbox_dir": sandbox_dir,
        "hub_root": _REPO_ROOT,
    })
    runner_code = (
        "import base64, json, sys; "
        "cfg = json.loads(base64.b64decode(sys.argv[2]).decode('utf-8')); "
        "sys.path.insert(0, cfg['hub_root']); "
        "from tools.lint import micro_mutator as mm; "
        "mm.HUB_ROOT = cfg['sandbox_dir']; "
        "res = mm.evaluate_target("
        "target_path=cfg['target_path'], "
        "min_score=cfg['min_score'], "
        "test_cmd=cfg['test_cmd'], "
        "timeout=cfg['timeout'], "
        "diff_only=cfg['diff_only'], "
        "mutation_scope=cfg['mutation_scope'], "
        "allow_full_fallback=cfg['allow_full_fallback']); "
        f"print({sentinel!r} + json.dumps(res))"
    )
    code_b64 = _b64.b64encode(runner_code.encode("utf-8")).decode("ascii")
    payload_b64 = _b64.b64encode(payload_args.encode("utf-8")).decode("ascii")
    python_bin = "python3" if backend.name == "docker" else sys.executable
    cmd_str = f'"{python_bin}" -c "import base64,sys;exec(base64.b64decode(sys.argv[1]).decode())" {code_b64} {payload_b64}'
    total_timeout = max(60.0, float(timeout) * 25.0)
    rc, output = backend.execute(cmd_str, sandbox_dir, timeout=total_timeout)
    for line in reversed((output or "").splitlines()):
        if line.startswith(sentinel):
            try:
                return json.loads(line[len(sentinel):])
            except json.JSONDecodeError as exc:
                return {
                    "status": "ERROR",
                    "passed": False,
                    "error": f"Failed to parse sandboxed mutation JSON: {exc}",
                }
    return {
        "status": "ERROR",
        "passed": False,
        "error": f"Sandboxed mutation execution failed (rc={rc}): {(output or '').strip()[-400:]}",
    }


def _run_host_mutation_eval(
    root: str,
    abs_target: str,
    threshold: float,
    test_cmd: str,
    timeout: float,
    diff_only: bool,
    mutation_scope: Optional[str],
    allow_full_fallback: bool,
) -> Dict[str, Any]:
    """Runs mutation evaluation on the host workspace while restoring micro_mutator.HUB_ROOT."""
    from tools.lint import micro_mutator as _mm

    prev_hub_root = _mm.HUB_ROOT
    try:
        if os.path.abspath(root) != os.path.abspath(prev_hub_root):
            _mm.HUB_ROOT = root
        return evaluate_target(
            target_path=abs_target,
            min_score=threshold,
            test_cmd=test_cmd,
            timeout=timeout,
            diff_only=diff_only,
            mutation_scope=mutation_scope,
            allow_full_fallback=allow_full_fallback,
        )
    finally:
        _mm.HUB_ROOT = prev_hub_root


def _load_cli_batch_specs(batch_queue: Optional[str], batch_json: Optional[str]) -> Tuple[Any, Optional[str]]:
    """Loads batch queue specifications from --batch-queue file or --batch-json string."""
    if batch_queue:
        if not os.path.isfile(batch_queue):
            return [], f"Batch queue file not found: '{batch_queue}'"
        try:
            with open(batch_queue, "r", encoding="utf-8") as f:
                return json.load(f), None
        except Exception as e:  # synapse-ignore: SWALLOWED_EXCEPTION
            return [], f"Failed to parse batch queue JSON file: {e}"
    if batch_json:
        try:
            return json.loads(batch_json), None
        except Exception as e:  # synapse-ignore: SWALLOWED_EXCEPTION
            return [], f"Failed to parse batch JSON string: {e}"
    return [], None


def certify_mutation_phase(
    target_file: str = "",
    test_cmd: str = "",
    threshold: float = DEFAULT_MUTATION_THRESHOLD,
    timeout: float = 60.0,
    diff_only: bool = True,
    repo_root: Optional[str] = None,
    event_stream_path: Optional[str] = None,
    receipt_path: Optional[str] = None,
    mutation_scope: Optional[str] = None,
    allow_full_fallback: bool = False,
    sandbox_mode: str = "worktree",
    sandbox: Optional[SandboxBackend] = None,
) -> Dict[str, Any]:
    """
    Weapon 3: Run live dynamic mutation testing against target_file using test_cmd.
    If target_file is omitted, automatically resolves all modified source files from git diff and untracked files.
    By default scopes mutations strictly to git diff line ranges (diff_only=True) inside a pluggable SandboxBackend.
    """
    root = repo_root or _REPO_ROOT

    # Milestone 3: Auto-target discovery if target_file is empty
    auto_targeted = False
    targets = [target_file] if target_file else []
    if target_file:
        abs_explicit = os.path.abspath(target_file) if os.path.isabs(target_file) else os.path.join(root, target_file)
        if not os.path.exists(abs_explicit):
            return {
                "status": "ERROR",
                "passed": False,
                "error": f"Target source file not found at '{abs_explicit}'",
            }
    else:
        targets = resolve_auto_targets(repo_root=root)
        auto_targeted = True
        if not targets:
            return {
                "status": "ERROR",
                "passed": False,
                "error": "No target file specified and no modified source files detected in git diff or untracked state. Provide a target via --target.",
            }

    if not test_cmd or not test_cmd.strip():
        return {
            "status": "ERROR",
            "passed": False,
            "error": "Missing test command for mutation verification. Pass --test-cmd '<command>'.",
        }

    # P0.3 Pluggable Sandbox setup for mutation isolation
    try:
        sbx_backend = sandbox if sandbox is not None else create_sandbox_backend(sandbox_mode)
    except ValueError as exc:
        return {
            "status": "ERROR",
            "passed": False,
            "error": str(exc),
        }

    use_isolated_sandbox = sbx_backend.name != "host"
    sandbox_dir = sbx_backend.prepare(root, targets) if use_isolated_sandbox else root
    if isinstance(sbx_backend, WorktreeSandbox):
        existing_pp = sbx_backend.extra_env.get("PYTHONPATH", "")
        pp_parts = [sandbox_dir, _REPO_ROOT] + ([existing_pp] if existing_pp else [])
        sbx_backend.extra_env["PYTHONPATH"] = os.pathsep.join(pp_parts)

    sandbox_info = {
        "backend": sbx_backend.name,
        "isolated": use_isolated_sandbox,
        "isolated_root": sandbox_dir,
    }

    scope_requested = mutation_scope or ("diff_only" if diff_only else "full")
    target_results: Dict[str, Any] = {}
    total_mutants_sum = 0
    killed_sum = 0
    survived_sum = 0
    timed_out_sum = 0
    invalid_sum = 0
    denominator_sum = 0
    scopes_used: Set[str] = set()
    all_passed = True
    all_no_diff = True

    try:
        for t in targets:
            abs_target = os.path.abspath(t) if os.path.isabs(t) else os.path.join(root, t)
            if not os.path.exists(abs_target):
                continue

            if use_isolated_sandbox:
                try:
                    rel_t = os.path.relpath(abs_target, os.path.abspath(root))
                except ValueError:
                    rel_t = os.path.basename(abs_target)
                sandbox_target = os.path.join(sandbox_dir, rel_t)
                sandbox_test_cmd = rewrite_command_paths(test_cmd, root, sandbox_dir)
                res = _run_mutation_in_sandbox(
                    backend=sbx_backend,
                    sandbox_dir=sandbox_dir,
                    sandbox_target=sandbox_target,
                    min_score=threshold,
                    sandbox_test_cmd=sandbox_test_cmd,
                    timeout=timeout,
                    diff_only=diff_only,
                    mutation_scope=mutation_scope,
                    allow_full_fallback=allow_full_fallback,
                )
            else:
                res = _run_host_mutation_eval(
                    root=root,
                    abs_target=abs_target,
                    threshold=threshold,
                    test_cmd=test_cmd,
                    timeout=timeout,
                    diff_only=diff_only,
                    mutation_scope=mutation_scope,
                    allow_full_fallback=allow_full_fallback,
                )
            target_results[t] = res
            t_total = res.get("total_generated", res.get("total_mutants", 0))
            t_killed = res.get("killed", 0)
            t_survived = res.get("survived", 0)
            t_timed_out = res.get("timed_out", 0)
            t_invalid = res.get("invalid", res.get("invalid_syntax", 0))
            t_denom = res.get("score_denominator", t_killed + t_survived + t_timed_out)
            total_mutants_sum += t_total
            killed_sum += t_killed
            survived_sum += t_survived
            timed_out_sum += t_timed_out
            invalid_sum += t_invalid
            denominator_sum += t_denom
            scopes_used.add(res.get("scope_used", scope_requested))
            if res.get("status") != "NO_DIFF_MUTANTS":
                all_no_diff = False
            if not res.get("passed", False):
                all_passed = False
    finally:
        if use_isolated_sandbox:
            sbx_backend.cleanup(sandbox_dir)

    if not target_results:
        return {
            "status": "ERROR",
            "passed": False,
            "error": "No valid target source files found to evaluate.",
        }

    overall_score = (killed_sum / denominator_sum * 100.0) if denominator_sum > 0 else 0.0
    is_no_diff = all_no_diff and total_mutants_sum == 0
    passed = (not is_no_diff) and all_passed and (overall_score >= threshold)
    scope_used = next(iter(scopes_used)) if len(scopes_used) == 1 else "mixed"

    effective_target = targets[0] if len(targets) == 1 else f"{len(targets)} targets ({', '.join(targets[:3])}{'...' if len(targets) > 3 else ''})"

    # Subagent Skill: event-stream-qa-orchestrator (cryptographic hash-chaining)
    record_solo_swarm_event(
        event_type="MUTATION_CERTIFIED" if passed else ("MUTATION_NO_DIFF" if is_no_diff else "MUTATION_EVALUATED"),
        actor="purple-team",
        payload={
            "score": overall_score,
            "threshold": threshold,
            "killed": killed_sum,
            "survived": survived_sum,
            "timed_out": timed_out_sum,
            "invalid": invalid_sum,
            "score_denominator": denominator_sum,
            "scope_used": scope_used,
            "targets_count": len(target_results),
        },
        stream_path=event_stream_path,
        repo_root=root,
    )

    if is_no_diff:
        mut_status = "NO_DIFF_MUTANTS"
        mut_msg = (
            "❌ No mutable diff lines detected under diff_only scope (zero silent fallback). "
            "Pass --full-file / mutation_scope='full' to run full-file mutation explicitly."
        )
    elif passed:
        mut_status = "CERTIFIED_MUTATION"
        mut_msg = (
            f"✅ Mutation Phase Certified: Assertion sensitivity {overall_score:.1f}% >= {threshold}% "
            f"(Killed {killed_sum}/{denominator_sum} valid mutants across {len(target_results)} files)."
        )
    else:
        mut_status = "MUTATION_REJECTED"
        mut_msg = (
            f"❌ Mutation Phase Rejected: Sensitivity {overall_score:.1f}% < {threshold}% or survivor detected. "
            "Strengthen test assertions."
        )

    result = {
        "status": mut_status,
        "passed": passed,
        "target_file": effective_target,
        "targets_evaluated": list(target_results.keys()),
        "auto_targeted": auto_targeted,
        "diff_only": diff_only,
        "scope_requested": scope_requested,
        "scope_used": scope_used,
        "test_cmd": test_cmd,
        "mutation_score": overall_score,
        "required_threshold": threshold,
        "total_generated": total_mutants_sum,
        "total_mutants": total_mutants_sum,
        "killed": killed_sum,
        "survived": survived_sum,
        "timed_out": timed_out_sum,
        "invalid": invalid_sum,
        "score_denominator": denominator_sum,
        "target_details": target_results,
        "sandbox": sandbox_info,
        "message": mut_msg,
    }
    result["receipt_hmac"] = compute_mutation_receipt_hmac(result, repo_root=root)

    out_receipt = receipt_path or DEFAULT_MUTATION_RECEIPT_PATH
    try:
        _write_json_atomic(out_receipt, result)
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

    return result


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
) -> Dict[str, Any]:
    """Runs read-only local domain verification adapters whose required inputs exist; keeps mutating/network/missing-input tools suggested only."""
    from tools.core.skill_router import resolve_context_skills_and_tools

    root = os.path.abspath(repo_root)
    catalog_root = root if os.path.isfile(os.path.join(root, "skills_index.json")) else _MODULE_REPO_ROOT
    ctx = resolve_context_skills_and_tools(
        task=task,
        target_files=list(target_files),
        diff_text=diff_text,
        repo_root=catalog_root,
    )
    matched_domains = ctx.get("matched_domains") or []
    recommended_tools = ctx.get("recommended_tools") or []
    if not matched_domains:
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
                fuzzer_script = os.path.join(_MODULE_REPO_ROOT, "tools", "api", "api_fuzzer.py")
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
        linter_script = os.path.join(_MODULE_REPO_ROOT, "tools", "lint", "infer_linter.py")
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
        "passed": overall_passed,
        "context_routing": ctx,
        "executed_adapters": executed,
        "suggested_tools": suggested,
        "executed_count": len(executed),
    }


def certify_purple_phase(
    target: str = "uncommitted",
    target_file: str = "",
    receipt_path: Optional[str] = None,
    repo_root: Optional[str] = None,
    event_stream_path: Optional[str] = None,
    oracle_cmd: Optional[str] = None,
    check_neuro_symbolic: bool = True,
    target_files: Optional[List[str]] = None,
    cross_llm: bool = False,
) -> Dict[str, Any]:
    """
    Weapon 2 Phase 3: Purple Team (Senior Tech Lead Auditor & Goldfish Review).
    Stateless, memory-wiped audit of uncommitted code changes and specifications.
    Integrates senior_code_review diff analysis, goldfish_review spec inspection,
    neuro-symbolic formal constraint checking, and external adversarial oracle across all targets.
    Produces tdd_purple_receipt.json and records to QaEventStream.
    """
    root = repo_root or _REPO_ROOT
    out_receipt = receipt_path or DEFAULT_PURPLE_RECEIPT_PATH
    os.makedirs(os.path.dirname(os.path.abspath(out_receipt)), exist_ok=True)

    # Auto-resolve changed source targets when explicit targets are omitted so Neuro-Symbolic & Call-Graph run
    auto_resolved_targets: List[str] = []
    targets_to_audit: List[str] = []
    if target_files:
        for tf in target_files:
            clean_tf = str(tf).strip()
            if clean_tf and clean_tf not in targets_to_audit:
                targets_to_audit.append(clean_tf)
    elif target_file:
        targets_to_audit = [target_file]
    else:
        auto_resolved_targets = resolve_auto_targets(repo_root=root)
        targets_to_audit = list(auto_resolved_targets)

    effective_target_file = targets_to_audit[0] if targets_to_audit else ""

    # 1. Senior Code Review (Stateless Diff Inspection)
    findings: List[Dict[str, Any]] = []
    lines_cuttable = 0
    files_analyzed = 0
    diff_text = ""
    review_status = "CLEAN"
    try:
        diff_text = get_git_diff(root, target)
        files = parse_diff(diff_text)
        files_analyzed = len(files)
        raw_findings, lines_cuttable = analyze_diff(files, root)
        findings = [item.to_dict() for item in raw_findings]
        # Invariant 2 Enforcement: Treat swallowed exceptions as Must Fix
        for finding in findings:
            msg_text = " ".join(
                str(finding.get(k, "") or "") for k in ("title", "problem", "message")
            ).lower()
            if "swallowed" in msg_text or "empty catch" in msg_text:
                finding["severity"] = "Must fix"

        has_must_fix = any(finding.get("severity") == "Must fix" for finding in findings)
        if has_must_fix:
            review_status = "MUST_FIX_DETECTED"
        elif files_analyzed == 0 and not effective_target_file:
            review_status = "EMPTY_SCOPE_WARNING"
            findings.append({
                "severity": "Warning",
                "message": f"No modified files detected in diff scope '{target}'. Specify --target-file to audit specific file.",
            })
    except Exception as err:
        findings = [{"severity": "Must fix", "message": f"Diff inspection error: {err}"}]
        review_status = "DIFF_ERROR"

    # 2. Goldfish Spec Review (strictly scoped to specification / feature files)
    spec_review = None
    if effective_target_file:
        cand_path = os.path.abspath(effective_target_file) if os.path.isabs(effective_target_file) else os.path.join(root, effective_target_file)
        if os.path.exists(cand_path) and cand_path.lower().endswith((".md", ".feature", ".txt")):
            try:
                spec_res = run_goldfish_review(cand_path)
                spec_review = {
                    "file": effective_target_file,
                    "score": spec_res.get("score", 100),
                    "passed": spec_res.get("passed", True),
                    "findings_count": spec_res.get("findings_count", 0),
                }
                if not spec_res.get("passed", True):
                    findings.append({
                        "severity": "Must fix",
                        "message": f"Goldfish spec review failed for {effective_target_file} (score: {spec_res.get('score', 0)})",
                    })
                    review_status = "MUST_FIX_DETECTED"
            except Exception as err:
                spec_review = {
                    "file": effective_target_file,
                    "score": 0,
                    "passed": False,
                    "error": f"Spec inspection error: {err}",
                }
                findings.append({
                    "severity": "Must fix",
                    "message": f"Goldfish review exception on {effective_target_file}: {err}",
                })
                review_status = "MUST_FIX_DETECTED"

    # 3. Tier 15 Neuro-Symbolic Invariant Verification (all resolved targets)
    neuro_symbolic_res = None
    neuro_symbolic_reviews: Dict[str, Any] = {}
    if targets_to_audit and check_neuro_symbolic:
        for audit_target in targets_to_audit:
            cand_path = os.path.abspath(audit_target) if os.path.isabs(audit_target) else os.path.join(root, audit_target)
            if os.path.isfile(cand_path):
                ns_res = verify_neuro_symbolic_constraints(
                    target_file=audit_target,
                    repo_root=root,
                    event_stream_path=event_stream_path,
                )
                neuro_symbolic_reviews[audit_target] = ns_res
                if neuro_symbolic_res is None:
                    neuro_symbolic_res = ns_res
                if not ns_res.get("passed", False):
                    findings.append({
                        "severity": "Must fix",
                        "message": f"Neuro-Symbolic Constraint Violation ({audit_target}): {ns_res.get('message')}",
                    })
                    review_status = "MUST_FIX_DETECTED"

    # 4. External Adversarial Oracle
    oracle_res = None
    if oracle_cmd:
        o_res = execute_external_oracle(
            oracle_cmd=oracle_cmd,
            target_file=effective_target_file,
            cwd=root,
            event_stream_path=event_stream_path,
        )
        oracle_res = o_res
        if not o_res.get("passed", False):
            findings.append({
                "severity": "Must fix",
                "message": f"External Oracle Adversarial Violation: {o_res.get('output', '')[:200]}",
            })
            review_status = "MUST_FIX_DETECTED"

    # 5. Call Graph Downstream Blast Radius Inspection (Invariant 17d across all targets)
    downstream_impact = None
    downstream_impacts: Dict[str, Any] = {}
    if targets_to_audit:
        try:
            from tools.context.call_graph_indexer import get_or_build_call_graph
            cg = get_or_build_call_graph(root)
            for audit_target in targets_to_audit:
                abs_tf = os.path.abspath(audit_target) if os.path.isabs(audit_target) else os.path.join(root, audit_target)
                rel_target = os.path.relpath(abs_tf, root).replace("\\", "/")
                fan_in = cg.get_fan_in(rel_target)
                dependents = cg.get_dependents(rel_target)
                impact_entry = {
                    "target": rel_target,
                    "fan_in": fan_in,
                    "dependents": dependents[:10],
                    "high_blast_radius": fan_in >= 5,
                }
                downstream_impacts[audit_target] = impact_entry
                if downstream_impact is None:
                    downstream_impact = impact_entry
                if fan_in >= 15:
                    findings.append({
                        "severity": "Warning",
                        "message": f"High blast radius: {rel_target} has {fan_in} downstream dependent callers. Ensure comprehensive regression testing.",
                    })
        except Exception as cg_err:
            downstream_impact = {"error": str(cg_err)}

    # 5b. Pre-Submit ACI Syntax, UTF-8 No BOM & Clean-POM Gate (SweQaAci.review_on_submit)
    submit_review = run_pre_submit_aci_gate(repo_root=root, target_files=targets_to_audit)
    if not submit_review["approved"]:
        for reason in submit_review["blocking_reasons"]:
            findings.append({
                "severity": "Must fix",
                "message": f"Pre-submit ACI gate failed: {reason}",
            })
        review_status = "MUST_FIX_DETECTED"

    cross_llm_audit = None
    if cross_llm:
        sem_res = run_cross_llm_semantic_audit(diff_text, repo_root=root, cross_llm=True)
        for item in sem_res.findings:
            findings.append(
                {
                    "severity": item.severity,
                    "title": item.title,
                    "file": item.file_path,
                    "line": item.line_no,
                    "message": item.rationale,
                }
            )
            if item.severity == "Must fix":
                review_status = "MUST_FIX_DETECTED"
        cross_llm_audit = {
            "success": sem_res.success,
            "provider": sem_res.provider.value,
            "model_id": sem_res.model_id,
            "cli_binary": sem_res.cli_binary,
            "error_code": sem_res.error_code,
        }

    domain_tool_evidence = run_domain_verification_adapters(
        targets_to_audit,
        repo_root=root,
        diff_text=diff_text,
    )
    if not domain_tool_evidence.get("passed", True):
        for adp in domain_tool_evidence.get("executed_adapters", []):
            if not adp.get("passed", True):
                findings.append({
                    "severity": "Must fix",
                    "message": f"Domain validator '{adp.get('tool')}' failed on '{adp.get('input_file')}' (exit={adp.get('exit_code')})",
                })
        review_status = "MUST_FIX_DETECTED"

    passed = (review_status == "CLEAN") and (spec_review is None or spec_review.get("passed", True))
    verdict = "CERTIFIED_PURPLE" if passed else "PURPLE_AUDIT_WARNINGS"

    from tools.reasoning.qa_model_router import resolve_cross_family_assignment

    pairing_dto = resolve_cross_family_assignment(
        "Adversarial purple audit",
        available_providers=(),
    )
    cross_model_pairing = {
        "capability_tier": pairing_dto.capability_tier.value,
        "primary_prover_model": pairing_dto.primary_prover.model_id,
        "primary_prover_provider": pairing_dto.primary_prover.provider.value,
        "adversarial_auditor_model": pairing_dto.adversarial_auditor.model_id,
        "adversarial_auditor_provider": pairing_dto.adversarial_auditor.provider.value,
        "cross_family_isolated": pairing_dto.primary_prover.provider != pairing_dto.adversarial_auditor.provider,
        "degradation_reason": pairing_dto.degradation_reason,
    }

    receipt_payload = {
        "cross_model_pairing": cross_model_pairing,
        "cross_llm_audit": cross_llm_audit,
        "domain_tool_evidence": domain_tool_evidence,
        "status": verdict,
        "certified_at": datetime.now(timezone.utc).isoformat(),
        "target_scope": target,
        "target_file": effective_target_file,
        "targets_audited": targets_to_audit,
        "auto_resolved_targets": auto_resolved_targets,
        "files_analyzed": files_analyzed,
        "findings_count": len(findings),
        "lines_cuttable": lines_cuttable,
        "findings": findings,
        "spec_review": spec_review,
        "neuro_symbolic_review": neuro_symbolic_res,
        "neuro_symbolic_reviews": neuro_symbolic_reviews,
        "oracle_review": oracle_res,
        "downstream_impact": downstream_impact,
        "downstream_impacts": downstream_impacts,
        "submit_review": submit_review,
        "cognitive_isolation_certified": True,
        "stateless_oracle_used": bool(oracle_cmd),
        "passed": passed,
    }

    with open(out_receipt, "w", encoding="utf-8") as receipt_out_fh:
        json.dump(receipt_payload, receipt_out_fh, indent=2)

    record_solo_swarm_event(
        event_type="PURPLE_AUDITED",
        actor="purple-team",
        payload={
            "verdict": verdict,
            "passed": passed,
            "findings_count": len(findings),
            "files_analyzed": files_analyzed,
            "targets_audited": len(targets_to_audit),
        },
        stream_path=event_stream_path,
        repo_root=root,
    )

    return {
        "status": verdict,
        "passed": passed,
        "target": target,
        "target_file": effective_target_file,
        "targets_audited": targets_to_audit,
        "auto_resolved_targets": auto_resolved_targets,
        "files_analyzed": files_analyzed,
        "findings_count": len(findings),
        "lines_cuttable": lines_cuttable,
        "findings": findings,
        "spec_review": spec_review,
        "neuro_symbolic_review": neuro_symbolic_res,
        "neuro_symbolic_reviews": neuro_symbolic_reviews,
        "downstream_impact": downstream_impact,
        "downstream_impacts": downstream_impacts,
        "submit_review": submit_review,
        "cross_model_pairing": cross_model_pairing,
        "cross_llm_audit": cross_llm_audit,
        "domain_tool_evidence": domain_tool_evidence,
        "receipt_file": out_receipt,
        "message": (
            "✅ Purple Phase Certified: Zero must-fix code review defects & clean specification."
            if passed
            else f"⚠️ Purple Phase Warnings: {len(findings)} review findings detected. Check {out_receipt}."
        ),
    }


def evaluate_tournament_candidate(
    candidate_id: str,
    worktree_path: str,
    branch_name: str,
    test_cmd: str,
    target_file: str = "",
    threshold: float = DEFAULT_MUTATION_THRESHOLD,
    timeout: float = 60.0,
    diff_only: bool = True,
    repo_root: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Evaluates an individual tournament candidate in its isolated worktree.
    Verifies Green status, evaluates mutation testing kill rate, and calculates net changed LOC.
    """
    start_time = datetime.now(timezone.utc)
    # 1. Run test_cmd in candidate worktree
    cmd_parts = split_cmd_portable(test_cmd)
    proc = subprocess.run(
        cmd_parts,
        cwd=worktree_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=120,
        encoding="utf-8",
        errors="replace",
    )
    green_passed = proc.returncode == 0

    # 2. Measure LOC changed
    loc_proc = subprocess.run(
        ["git", "diff", "--shortstat", "HEAD"],
        cwd=worktree_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    net_lines = 1
    if loc_proc.returncode == 0 and loc_proc.stdout.strip():
        m_lines = re.search(r"(\d+)\s+insertion", loc_proc.stdout)
        if m_lines:
            net_lines = max(1, int(m_lines.group(1)))

    # 3. Evaluate mutation phase in worktree
    mutation_score = 0.0
    killed = 0
    total_mutants = 0
    if green_passed:
        mut_res = certify_mutation_phase(
            target_file=target_file,
            test_cmd=test_cmd,
            threshold=threshold,
            timeout=timeout,
            diff_only=diff_only,
            repo_root=worktree_path,
        )
        mutation_score = mut_res.get("mutation_score", 0.0)
        killed = mut_res.get("killed", 0)
        total_mutants = mut_res.get("total_mutants", 0)

    # 4. Anti-Goodhart Composite fitness score (Milestone 1): 80% mutation kill sensitivity, 20% bounded LOC efficiency
    composite_score = calculate_composite_fitness_score(
        mutation_score=mutation_score,
        net_lines=net_lines,
        green_passed=green_passed,
    )
    duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()

    return {
        "candidate_id": candidate_id,
        "worktree_path": worktree_path,
        "branch_name": branch_name,
        "green_passed": green_passed,
        "mutation_score": mutation_score,
        "mutants_killed": killed,
        "mutants_total": total_mutants,
        "net_lines_changed": net_lines,
        "composite_fitness_score": composite_score,
        "duration_sec": duration_sec,
    }


class ZeroTokenArbiter:
    """
    Milestone 3 (MCI Swarm): 100% Mechanical Zero-Token Tournament Arbiter.
    Evaluates candidate implementations using purely deterministic execution signals:
      1. Green status (Exit code == 0)
      2. Dynamic Mutation Kill Sensitivity (micro_mutator.py --diff-only)
      3. Net LOC efficiency (Leanest complete implementation)
    Zero tokens are spent on LLM judging.
    """

    def __init__(self, repo_root: Optional[str] = None) -> None:
        self.repo_root = repo_root or _REPO_ROOT

    def judge_tournament(
        self,
        candidate_paths: List[str],
        test_cmd: str,
        target_file: str = "",
        threshold: float = DEFAULT_MUTATION_THRESHOLD,
        auto_cleanup: bool = True,
        event_stream_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        start_time = datetime.now(timezone.utc)
        candidates_to_eval = []
        for idx, p in enumerate(candidate_paths, 1):
            candidates_to_eval.append({
                "candidate_id": f"candidate_{idx}",
                "worktree_path": os.path.abspath(p),
                "branch_name": os.path.basename(p),
            })

        if not candidates_to_eval:
            return {
                "status": "ERROR",
                "passed": False,
                "arbitration_mode": "100%_MECHANICAL_ZERO_TOKEN",
                "tokens_consumed": 0,
                "error": "No tournament candidate worktrees or paths found to evaluate.",
            }

        eval_results = []
        with ThreadPoolExecutor(max_workers=min(4, len(candidates_to_eval))) as executor:
            futures = [
                executor.submit(
                    evaluate_tournament_candidate,
                    candidate_id=c["candidate_id"],
                    worktree_path=c["worktree_path"],
                    branch_name=c["branch_name"],
                    test_cmd=test_cmd,
                    target_file=target_file,
                    threshold=threshold,
                    repo_root=self.repo_root,
                )
                for c in candidates_to_eval
            ]
            for f in futures:
                try:
                    eval_results.append(f.result(timeout=120))
                except Exception as e:
                    eval_results.append({
                        "candidate_id": "failed_candidate",
                        "green_passed": False,
                        "error": str(e),
                        "composite_fitness_score": 0.0,
                    })

        winner = select_tournament_winner(eval_results)
        cleaned = []
        if auto_cleanup and winner:
            mgr = WorktreeManager(repo_root=self.repo_root)
            for c in candidates_to_eval:
                if c["candidate_id"] != winner.get("candidate_id"):
                    try:
                        mgr.cleanup_worktree(c["worktree_path"], force=True)
                        cleaned.append(c["worktree_path"])
                    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                        pass

        duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()

        if winner:
            record_solo_swarm_event(
                event_type="TOURNAMENT_WINNER",
                actor="zero-token-arbiter",
                payload={
                    "winner_id": winner["candidate_id"],
                    "fitness": winner["composite_fitness_score"],
                    "mutation_score": winner["mutation_score"],
                    "net_lines": winner["net_lines_changed"],
                },
                stream_path=event_stream_path,
                repo_root=self.repo_root,
            )
            record_instinct_observation(
                tool_name="zero-token-arbiter",
                error_signature="tournament_winner",
                resolution=f"Selected {winner['candidate_id']} (fitness: {winner['composite_fitness_score']:.2f})",
                repo_root=self.repo_root,
            )

        return {
            "status": "TOURNAMENT_COMPLETED" if winner else "TOURNAMENT_FAILED",
            "passed": winner is not None,
            "arbitration_mode": "100%_MECHANICAL_ZERO_TOKEN",
            "tokens_consumed": 0,
            "wall_clock_duration_sec": duration_sec,
            "winner_candidate": winner,
            "candidates_count": len(eval_results),
            "candidates_evaluated": eval_results,
            "cleaned_worktrees": cleaned,
            "message": (
                f"🏆 Zero-Token Arbiter Winner: [{winner['candidate_id']}] "
                f"(Mutation: {winner['mutation_score']:.1f}%, LOC: +{winner['net_lines_changed']}, "
                f"Fitness: {winner['composite_fitness_score']:.2f}, Tokens Spent: 0)"
                if winner
                else "❌ Tournament Failed: No candidate met Green verification and mutation threshold."
            ),
        }


class AsyncCandidateSpeculator:
    """
    Milestone 2 (MCI Swarm): Manages speculative generation across multiple candidate personas.
    Prepares Candidate A (Minimalist/Stdlib) and Candidate B (Defensive/Resilient) simultaneously.
    """

    def __init__(self, repo_root: Optional[str] = None) -> None:
        self.repo_root = repo_root or _REPO_ROOT
        self.extractor = MicroContextExtractor(repo_root=self.repo_root)

    def prepare_speculative_prompts(
        self,
        target_file: str,
        failure_trace: str,
        count: int = 2,
    ) -> Tuple[MicroContextPayload, List[SpeculativeCandidatePrompt]]:
        payload = self.extractor.build_micro_payload(target_file, failure_trace)

        # Subagent Skill: qa-memory-os (QAInstinctVault past learned instincts retrieval)
        past_instincts = query_instinct_guidance(domain="general", repo_root=self.repo_root, limit=2)
        instinct_note = f" Past Learned Instincts: {'; '.join(past_instincts)}." if past_instincts else ""

        prompts = [
            SpeculativeCandidatePrompt(
                candidate_id="cand_minimalist",
                persona="MINIMALIST_STDLIB",
                system_directive=(
                    "Implement the leanest, most minimal solution using standard library only. "
                    "Prioritize minimum lines of code and zero unnecessary abstractions."
                    + instinct_note
                ),
                temperature=0.2,
                max_tokens=600,
            ),
            SpeculativeCandidatePrompt(
                candidate_id="cand_defensive",
                persona="DEFENSIVE_RESILIENT",
                system_directive=(
                    "Implement a robust, defensive solution with explicit input validation, "
                    "boundary/null checking, and resilient error recovery."
                    + instinct_note
                ),
                temperature=0.6,
                max_tokens=900,
            ),
        ]
        return payload, prompts[:count]

    def run_speculative_tournament(
        self,
        candidate_paths: List[str],
        test_cmd: str,
        target_file: str = "",
        threshold: float = DEFAULT_MUTATION_THRESHOLD,
    ) -> Dict[str, Any]:
        arbiter = ZeroTokenArbiter(repo_root=self.repo_root)
        return arbiter.judge_tournament(
            candidate_paths=candidate_paths,
            test_cmd=test_cmd,
            target_file=target_file,
            threshold=threshold,
        )


def run_tournament(
    candidate_paths: Optional[List[str]] = None,
    test_cmd: str = "",
    target_file: str = "",
    threshold: float = DEFAULT_MUTATION_THRESHOLD,
    auto_cleanup: bool = True,
    repo_root: Optional[str] = None,
    event_stream_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Weapon 2 & 3 Swarm Essence: Runs a tournament between candidate implementations.
    Delegates to ZeroTokenArbiter for 100% mechanical evaluation and parallel execution.
    """
    root = repo_root or _REPO_ROOT
    effective_paths = list(candidate_paths) if candidate_paths else []
    if not effective_paths:
        mgr = WorktreeManager(repo_root=root)
        wts = mgr.list_worktrees()
        for wt in wts:
            p = wt.get("path", "")
            if p and os.path.realpath(p) != os.path.realpath(root):
                effective_paths.append(p)

    arbiter = ZeroTokenArbiter(repo_root=root)
    return arbiter.judge_tournament(
        candidate_paths=effective_paths,
        test_cmd=test_cmd,
        target_file=target_file,
        threshold=threshold,
        auto_cleanup=auto_cleanup,
        event_stream_path=event_stream_path,
    )


def get_status(receipt_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Returns current Solo-Swarm verification status.
    """
    target_receipt = receipt_path or DEFAULT_RECEIPT_PATH
    has_red = os.path.exists(target_receipt)
    red_data = None
    if has_red:
        try:
            with open(target_receipt, "r", encoding="utf-8") as f:
                red_data = json.load(f)
        except Exception:
            red_data = {"status": "CORRUPTED"}

    return {
        "red_receipt_exists": has_red,
        "receipt_file": target_receipt,
        "red_details": red_data,
        "protocol": "Solo 4-Weapon Orchestrator",
        "standards_reference": "standards/qa-process/solo-protocol.md",
        "contrarian_perspectives_count": len(CONTRARIAN_PERSPECTIVES),
    }


def execute_state_flushing_batch(
    batch_specs: List[Dict[str, Any]],
    repo_root: Optional[str] = None,
    event_stream_path: Optional[str] = None,
    batch_receipt_path: Optional[str] = None,
    contract_graph_path: Optional[str] = None,
    use_sandbox: bool = True,
) -> Dict[str, Any]:
    """
    Massive Distributed Systems Enhancement: State-Flushing DAG Pipeline with Typed Contract Sentinel.
    Iteratively executes Solo-Swarm verification across multiple services / modules sequentially,
    wiping working context memory, offload files, and Python GC between steps while enforcing
    cross-service contract compatibility (OpenAPI/CDC) and ephemeral sandboxing.
    """
    import gc

    root = repo_root or _REPO_ROOT
    out_receipt = batch_receipt_path or DEFAULT_BATCH_RECEIPT_PATH
    start_time = datetime.now(timezone.utc)
    step_results = []
    all_passed = True

    offload_dir = os.path.join(root, "scratch", "offload")
    batch_breaker = LocatorRetryCircuitBreaker(
        max_failures=2,
        state_file=os.path.join(os.path.dirname(os.path.abspath(out_receipt)), ".batch_breaker_state.json"),
    )
    batch_breaker.reset()

    # Initialize Cross-Service Contract Graph if contracts are present
    contract_graph: Optional[CrossServiceContractGraph] = None
    if contract_graph_path and os.path.isfile(contract_graph_path):
        try:
            with open(contract_graph_path, "r", encoding="utf-8") as f:
                c_data = json.load(f)
            contract_graph = CrossServiceContractGraph.from_dict(c_data)
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass
    elif any(
        spec.get("contracts") or spec.get("spec_data") or spec.get("consumes") or spec.get("spec_path")
        for spec in batch_specs
    ):
        contract_graph = CrossServiceContractGraph()
        for s in batch_specs:
            s_id = s.get("target_id", "")
            s_spec_data = s.get("spec_data") or s.get("contracts") or {}
            s_consumes = s.get("consumes", [])
            s_spec_path = s.get("spec_path")
            if s_spec_path and not s_spec_data and os.path.isfile(s_spec_path):
                try:
                    with open(s_spec_path, "r", encoding="utf-8") as f:
                        s_spec_data = json.load(f)
                except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                    pass
            contract_graph.register_service(ServiceContractNode(
                service_id=s_id,
                version=s.get("version", "1.0.0"),
                spec_path=s_spec_path,
                spec_data=s_spec_data,
                consumes=s_consumes,
                metadata=s.get("metadata", {}),
            ))

    for idx, spec in enumerate(batch_specs, 1):
        target_id = spec.get("target_id", f"target_{idx}")
        target_file = spec.get("target_file", "")
        test_cmd = spec.get("test_cmd", "")
        threshold = spec.get("threshold", DEFAULT_MUTATION_THRESHOLD)

        step_entry: Dict[str, Any] = {
            "index": idx,
            "target_id": target_id,
            "target_file": target_file,
            "test_cmd": test_cmd,
            "phases": {},
        }

        # Inject Cross-Service Contract context
        if contract_graph and target_id in contract_graph.nodes:
            try:
                svc_ctx = contract_graph.get_service_context(target_id)
                step_entry["contract_context"] = {
                    "upstream_dependencies": list(svc_ctx["upstream_dependencies"].keys()),
                    "downstream_consumers": [c["consumer_id"] for c in svc_ctx["downstream_consumers"]],
                }
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass

        record_solo_swarm_event(
            event_type="BATCH_STEP_STARTED",
            actor="batch-orchestrator",
            payload={"step": idx, "target_id": target_id, "target_file": target_file},
            stream_path=event_stream_path,
            repo_root=root,
        )

        step_passed = True

        # Ephemeral Micro-Sandbox manager
        sandbox_mgr = (
            EphemeralServiceSandbox(
                service_id=target_id,
                base_dir=os.path.join(root, "scratch", "sandboxes"),
                port_offset=idx,
            )
            if use_sandbox
            else None
        )

        def _run_step_body() -> bool:
            nonlocal step_passed
            # 1. Run Green Phase if test_cmd provided
            if test_cmd:
                require_red = spec.get("require_red", False)
                step_milestone = spec.get("milestone_id")
                step_receipt = spec.get("receipt_path") or (
                    resolve_red_receipt_path(root, milestone_id=step_milestone)
                    if step_milestone
                    else DEFAULT_RECEIPT_PATH
                )
                if require_red:
                    green_res = certify_green_phase(
                        test_cmd=test_cmd,
                        receipt_path=step_receipt,
                        cwd=root,
                        event_stream_path=event_stream_path,
                        sandbox_mode="host" if not use_sandbox else "worktree",
                        milestone_id=step_milestone,
                    )
                else:
                    adapter = resolve_test_adapter(test_cmd)
                    s_code, s_out = adapter.execute(test_cmd, cwd=root)
                    green_res = {
                        "status": "CERTIFIED_GREEN" if s_code == 0 else "GREEN_FAILED",
                        "passed": s_code == 0,
                        "exit_code": s_code,
                        "test_cmd": test_cmd,
                        "output": s_out[-500:] if len(s_out) > 500 else s_out,
                    }
                step_entry["phases"]["green"] = green_res
                if not green_res.get("passed", False):
                    step_passed = False

            # 2. Run Mutation Phase if target_file and test_cmd provided
            run_mutation = spec.get("mutation", True) and not spec.get("skip_mutation", False)
            if target_file and test_cmd and step_passed and run_mutation:
                mut_res = certify_mutation_phase(
                    target_file=target_file,
                    test_cmd=test_cmd,
                    threshold=threshold,
                    repo_root=root,
                    event_stream_path=event_stream_path,
                )
                step_entry["phases"]["mutation"] = mut_res
                if not mut_res.get("passed", False):
                    step_passed = False

            # 3. Run Purple Audit when explicitly enabled on batch spec
            if spec.get("purple", False) and step_passed:
                purple_res = certify_purple_phase(
                    target="uncommitted",
                    target_file=target_file,
                    repo_root=root,
                    event_stream_path=event_stream_path,
                )
                step_entry["phases"]["purple"] = purple_res
                if not purple_res.get("passed", False):
                    step_passed = False

            # 3. Run Neuro-Symbolic contract verification if target_file exists
            if target_file:
                abs_f = os.path.join(root, target_file) if not os.path.isabs(target_file) else target_file
                if os.path.isfile(abs_f):
                    ns_res = verify_neuro_symbolic_constraints(
                        target_file=target_file,
                        repo_root=root,
                        event_stream_path=event_stream_path,
                    )
                    step_entry["phases"]["neuro_symbolic"] = ns_res
                    if not ns_res.get("passed", False):
                        step_passed = False

            # 4. Cross-Service Contract Drift Verification
            new_spec = spec.get("new_spec") or spec.get("new_spec_data")
            if contract_graph and target_id in contract_graph.nodes and new_spec:
                compat = contract_graph.verify_contract_compatibility(target_id, new_spec)
                if not compat["is_compatible"]:
                    step_entry["phases"]["contract"] = {
                        "status": "CONTRACT_DRIFT_DETECTED",
                        "passed": False,
                        "breaking_changes": compat["breaking_changes"],
                        "impacted_consumers": compat["impacted_consumers"],
                        "contract_health_score": compat.get("contract_health_score", 0.0),
                    }
                    step_passed = False
                    record_solo_swarm_event(
                        event_type="CONTRACT_DRIFT_DETECTED",
                        actor="batch-orchestrator",
                        payload={
                            "target_id": target_id,
                            "breaking_changes": compat["breaking_changes"],
                            "impacted_consumers": compat["impacted_consumers"],
                        },
                        stream_path=event_stream_path,
                        repo_root=root,
                    )
                else:
                    step_entry["phases"]["contract"] = {
                        "status": "CONTRACT_VERIFIED",
                        "passed": True,
                        "contract_health_score": compat.get("contract_health_score", 100.0),
                    }
            elif contract_graph and target_id in contract_graph.nodes:
                step_entry["phases"]["contract"] = {
                    "status": "CONTRACT_VERIFIED",
                    "passed": True,
                    "contract_health_score": 100.0,
                }

            return step_passed

        if batch_breaker.is_tripped(target_id):
            cb_state = batch_breaker.evaluate_retry_guard(target_id)
            step_passed = False
            step_entry["phases"]["circuit_breaker"] = {
                "status": "CIRCUIT_BREAKER_OPEN",
                "passed": False,
                "circuit_breaker": cb_state,
                "error": f"Batch target '{target_id}' halted by Circuit Breaker after {cb_state['failure_count']} consecutive failures.",
            }
        elif sandbox_mgr:
            with sandbox_mgr:
                _run_step_body()
        else:
            _run_step_body()

        if step_passed:
            batch_breaker.record_success(target_id)
        elif "circuit_breaker" not in step_entry["phases"]:
            batch_breaker.record_failure(target_id, error_message=f"Batch step {idx} failed for target '{target_id}'")
        step_entry["circuit_breaker"] = batch_breaker.evaluate_retry_guard(target_id)

        step_entry["passed"] = step_passed
        if not step_passed:
            all_passed = False

        step_results.append(step_entry)

        # STATE-FLUSHING MEMORY RESET
        if os.path.isdir(offload_dir):
            try:
                for fn in os.listdir(offload_dir):
                    fp = os.path.join(offload_dir, fn)
                    if os.path.isfile(fp):
                        os.remove(fp)
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass
        gc.collect()

        record_solo_swarm_event(
            event_type="BATCH_STEP_COMPLETED",
            actor="batch-orchestrator",
            payload={"step": idx, "target_id": target_id, "passed": step_passed},
            stream_path=event_stream_path,
            repo_root=root,
        )

    total_duration = (datetime.now(timezone.utc) - start_time).total_seconds()
    batch_summary = {
        "status": "BATCH_CERTIFIED" if all_passed else "BATCH_FAILED",
        "passed": all_passed,
        "total_targets": len(batch_specs),
        "targets_passed": sum(1 for s in step_results if s["passed"]),
        "targets_failed": sum(1 for s in step_results if not s["passed"]),
        "total_duration_sec": total_duration,
        "steps": step_results,
        "receipt_file": out_receipt,
    }

    try:
        os.makedirs(os.path.dirname(os.path.abspath(out_receipt)), exist_ok=True)
        with open(out_receipt, "w", encoding="utf-8") as f:
            json.dump(batch_summary, f, indent=2)
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

    return batch_summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="solo_runner.py",
        description="Solo 4-Pillar Verification Orchestrator: Automated Test-First, Cognitive Shift, Mutation & Debate Runner.",
    )
    group = parser.add_argument_group("Solo Action Modes")
    group.add_argument("--proposal", type=str, help="Pillar 4: Run Prover-Verifier debate on architectural/test proposal")
    group.add_argument("--red", action="store_true", help="Pillar 1: Verify and certify Red Phase (test must fail)")
    group.add_argument("--green", action="store_true", help="Pillar 2: Verify and certify Green Phase (test must pass)")
    group.add_argument("--mutation", action="store_true", help="Pillar 3: Run live dynamic mutation testing")
    group.add_argument("--purple", action="store_true", help="Pillar 2 Phase 3: Verify and certify Purple Phase (Tech Lead & Security Auditor)")
    group.add_argument("--tournament", nargs="*", help="Swarm Tournament: Run head-to-head tournament evaluation between candidate paths or worktrees")
    group.add_argument("--speculate", type=int, nargs="?", const=2, default=None, help="MCI Swarm: Run async multi-candidate speculative generation (default count: 2)")
    group.add_argument("--oracle-cmd", type=str, help="Stateless external model / CLI oracle command for adversarial verification (eliminates single-LLM cognitive bias)")
    group.add_argument("--neuro-symbolic", action="store_true", help="Run Tier 15 formal neuro-symbolic solver verification on target module contracts")
    group.add_argument("--batch-queue", type=str, help="Path to JSON file containing target specifications for state-flushing multi-service execution")
    group.add_argument("--batch-json", type=str, help="JSON string representing a list of batch targets for state-flushing execution")
    group.add_argument("--from-plan", type=str, default="", help="Compile and execute a Spec-Driven Super-Plan Markdown DAG sequentially via /solo")
    group.add_argument("--contract-graph", type=str, help="Cross-Service Contract Graph JSON file for multi-service dependency and breaking change tracking")
    group.add_argument("--no-sandbox", action="store_true", help="Disable ephemeral micro-sandbox isolation during batch execution")
    group.add_argument("--lock-tests", nargs="*", help="Milestone 2: Lock specified or discovered test files to OS read-only mode (0o444)")
    group.add_argument("--unlock-tests", nargs="*", help="Milestone 2: Restore write permissions (0o644) to test files")
    group.add_argument("--status", action="store_true", help="Display current Solo-Swarm verification state")

    parser.add_argument("--test-cmd", type=str, default="", help="Dynamic test command (e.g. 'pytest tests/test_target.py')")
    parser.add_argument("--profile", choices=["code", "manual"], default="code", help="Verification profile: code (default) or manual")
    parser.add_argument("--spec", type=str, default="", help="Specification/BRD file path for --profile manual verification")
    parser.add_argument("--target", "--target-file", dest="target", type=str, default="", help="Target source file for mutation testing or static audit (auto-resolved from git diff if omitted)")
    parser.add_argument("--milestone", type=str, default="", help="Milestone Node ID (e.g. M1) for milestone-scoped receipts and --from-plan filtering")
    parser.add_argument("--plan-slug", type=str, default="", help="Optional plan slug to namespace milestone Red receipts (<slug>__<milestone>_red.json)")
    parser.add_argument("--require-four-scenarios", action="store_true", help="Enforce 4-scenario coverage (positive, negative, boundary, cli/resilience) during --red certification")
    parser.add_argument("--recertify-red", action="store_true", help="Audited Red recertification chaining recertified_from_hmac to the prior Red receipt")
    parser.add_argument("--strict-red", action="store_true", help="Require prior milestone Red receipt in --from-plan instead of allowing verified_replay (default on CLI)")
    parser.add_argument("--allow-replay", action="store_true", help="Allow verified_replay in --from-plan without prior milestone Red receipt")
    parser.add_argument("--no-review", action="store_true", help="Skip automatic closed-loop /review verification in --from-plan or standalone --purple")
    parser.add_argument("--ttl", type=int, default=None, help="Red receipt TTL in seconds (default: 900 or SYNAPSE_RED_RECEIPT_TTL_SEC)")
    parser.add_argument("--decision-log", type=str, default="decisions.tsv", help="Path to append-only decisions.tsv log for --from-plan execution")
    parser.add_argument("--rounds", type=int, default=3, help="Debate rounds for Pillar 4 (default: 3)")
    parser.add_argument("--judge-mode", choices=["strict", "evidence_weighted", "consensus"], default="strict", help="Debate judge mode")
    parser.add_argument("--threshold", type=float, default=DEFAULT_MUTATION_THRESHOLD, help="Minimum mutation score threshold (default: 80.0)")
    parser.add_argument("--timeout", type=float, default=60.0, help="Per-mutant test execution timeout in seconds")
    parser.add_argument("--receipt-path", type=str, default=DEFAULT_RECEIPT_PATH, help="Path to TDD Red Receipt file")
    parser.add_argument("--diff-only", action="store_true", default=True, help="Scope mutations strictly to line ranges modified in git diff (default: True)")
    parser.add_argument("--full-file", action="store_true", help="Force mutation testing across full file instead of diff-scoped lines")
    parser.add_argument("--runner", choices=["auto", "pytest", "jest", "playwright", "junit"], default="auto", help="Test runner adapter (default: auto)")
    parser.add_argument("--sandbox", choices=["worktree", "docker", "host"], default="worktree", help="Execution isolation backend for Green & Mutation phases (default: worktree)")
    parser.add_argument("--shard", type=int, default=1, help="Actor Swarm Sharding: Partition test files across N shards via LPT bin-packing")
    parser.add_argument("--max-repair-rounds", type=int, default=None, help="Bounded /review -> /solo repair rounds in --from-plan (capped at 2; defaults to synapse.config.json)")
    parser.add_argument("--repair-cmd", type=str, default="", help="Optional shell-free CLI repair runner hook executed per bounded repair round")
    parser.add_argument("--event-stream", type=str, default="", help="Path to cryptographic event stream JSONL log")
    _xlm_solo = parser.add_argument("--cross-llm", action="store_true", help="Enable opt-in orthogonal Cross-Family Semantic Auditor inside --purple")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")

    return parser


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
    if proc.returncode == 0 and proc.stdout.strip():
        top = os.path.realpath(proc.stdout.strip())
        if os.path.isdir(top):
            return top
    return None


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


def _run_from_plan_cli(
    args: Any,
    client_root: Optional[str],
    client_root_err: Optional[str],
    manual_profile: bool,
) -> Tuple[int, Dict[str, Any]]:
    """Executes the --from-plan bridge CLI path and prints human summary unless --json is set."""
    from tools.design.dag_self_healer import capture_workspace_baseline
    from tools.orchestration.plan_dag_bridge import SoloPhaseCallbacks, execute_plan_via_solo

    if client_root is None:
        err_msg = client_root_err or "Unable to resolve client Git repository root for --from-plan."
        if not args.json:
            print(f"\n❌ Plan Execution Error: {err_msg}\n")
        return 1, {"status": "ERROR", "passed": False, "error": err_msg}

    effective_sandbox = "host" if getattr(args, "no_sandbox", False) else getattr(args, "sandbox", "worktree")
    effective_strict_red = True if getattr(args, "strict_red", False) else (not bool(getattr(args, "allow_replay", False)))
    effective_root = client_root
    cfg_rounds, cfg_repair_cmd = _resolve_workflow_repair_defaults(effective_root)
    cli_rounds = getattr(args, "max_repair_rounds", None)
    eff_repair_rounds = min(2, max(0, int(cli_rounds))) if cli_rounds is not None else cfg_rounds
    eff_repair_cmd = str(getattr(args, "repair_cmd", "") or "").strip() or cfg_repair_cmd
    eff_repair_hook = _make_cli_repair_hook(eff_repair_cmd, effective_root) if eff_repair_cmd else None
    try:
        ws_baseline = capture_workspace_baseline(effective_root)
    except RuntimeError:
        ws_baseline = None
    try:
        plan_summary = execute_plan_via_solo(
            plan_path=args.from_plan,
            repo_root=effective_root,
            milestone_filter=getattr(args, "milestone", "") or None,
            decision_log_path=getattr(args, "decision_log", "decisions.tsv") or "decisions.tsv",
            sandbox_mode=effective_sandbox,
            recertify_red=bool(getattr(args, "recertify_red", False)),
            strict_red=effective_strict_red,
            diff_only_mutation=not bool(getattr(args, "full_file", False)),
            auto_review=not bool(getattr(args, "no_review", False)),
            max_repair_rounds=eff_repair_rounds,
            repair_callback=eff_repair_hook,
            profile="manual" if manual_profile else "auto",
            workspace_baseline=ws_baseline,
            phase_callbacks=SoloPhaseCallbacks(
                certify_red_phase=certify_red_phase,
                certify_green_phase=certify_green_phase,
                certify_mutation_phase=certify_mutation_phase,
                certify_purple_phase=certify_purple_phase,
                resolve_test_adapter=resolve_test_adapter,
            ),
        )
    except (FileNotFoundError, ValueError) as exc:
        if not args.json:
            print(f"\n❌ Plan Execution Error: {exc}\n")
        return 1, {"status": "ERROR", "passed": False, "error": str(exc)}

    rc = 0 if plan_summary.passed else 1
    if not args.json:
        print("\n======================================================================")
        print("   CLOSED-LOOP PLAN-TO-SOLO EXECUTION BRIDGE (--from-plan)")
        print("======================================================================")
        print(f"  Plan Path        : {plan_summary.plan_path}")
        print(f"  Status           : {'PASSED' if plan_summary.passed else 'HALTED'}")
        print(f"  Milestones       : {plan_summary.milestones_passed}/{plan_summary.milestones_total} passed")
        if plan_summary.halted_at_node:
            print(f"  Halted At Node   : {plan_summary.halted_at_node}")
        if plan_summary.review_result:
            rev = plan_summary.review_result
            print(f"  Auto /review     : {rev.get('verdict')} (findings={rev.get('findings_count', 0)}, receipt={rev.get('receipt_path', 'N/A')})")
        print(f"  Decision Log     : {plan_summary.decision_log_path}")
        print("======================================================================\n")
    return rc, plan_summary.to_dict()


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    # Default action if no flag is provided
    if not (
        args.proposal
        or args.red
        or args.green
        or args.mutation
        or args.purple
        or args.tournament is not None
        or args.speculate is not None
        or args.status
        or args.shard > 1
        or args.oracle_cmd
        or args.neuro_symbolic
        or args.batch_queue
        or args.batch_json
        or args.from_plan
        or args.lock_tests is not None
        or args.unlock_tests is not None
    ):
        parser.print_help()
        return 0

    results: Dict[str, Any] = {}
    exit_code = 0

    if args.lock_tests is not None:
        target_files = args.lock_tests if args.lock_tests else ["tests"]
        locked = lock_test_files(target_files, repo_root=_REPO_ROOT)
        results["lock_tests"] = {"status": "LOCKED", "locked_files": locked, "count": len(locked)}
        if not args.json:
            print(f"\n🔒 OS-Level Test Guard: Locked {len(locked)} test file(s) to read-only mode.\n")
        return 0

    if args.unlock_tests is not None:
        target_files = args.unlock_tests if args.unlock_tests else ["tests"]
        unlocked = unlock_test_files(target_files, repo_root=_REPO_ROOT)
        results["unlock_tests"] = {"status": "UNLOCKED", "unlocked_files": unlocked, "count": len(unlocked)}
        if not args.json:
            print(f"\n🔓 OS-Level Test Guard: Restored write permissions to {len(unlocked)} test file(s).\n")
        return 0

    if args.status:
        results = get_status(args.receipt_path)
        if not args.json:
            print("\n======================================================================")
            print("   SOLO-SWARM VERIFICATION STATUS")
            print("======================================================================")
            print(f"  Protocol Reference : {results['standards_reference']}")
            print(f"  Red Receipt File   : {results['receipt_file']}")
            print(f"  Red Receipt Exists : {results['red_receipt_exists']}")
            if results["red_details"]:
                print(f"  Red Certified At   : {results['red_details'].get('certified_at', 'N/A')}")
                print(f"  Test Command       : {results['red_details'].get('test_cmd', 'N/A')}")
            print("======================================================================\n")
            return 0

    if args.proposal:
        debate_res = run_debate(
            proposal=args.proposal,
            rounds=args.rounds,
            judge_mode=args.judge_mode,
            oracle_cmd=args.oracle_cmd,
        )
        results["debate"] = debate_res
        if not args.json:
            print("\n======================================================================")
            print("   WEAPON 4: PROVER-VERIFIER DEBATE & ADVERSARIAL EXTRACTION")
            print("======================================================================")
            print(f"  Proposal : {args.proposal}")
            print(f"  Winner   : {debate_res['winner'].upper()}")
            print(f"  Nash Eq. : {debate_res['nash_equilibrium_score']:.4f}")
            print(f"  Extracted Edge Cases : {debate_res['counter_examples_count']}")
            for sc in debate_res["structured_test_scenarios"]:
                print(f"    • [{sc['id']}]: {sc['description']}")
            print("======================================================================\n")

    manual_profile = getattr(args, "profile", "code") == "manual"
    if _REPO_ROOT != _MODULE_REPO_ROOT:
        client_root, client_root_err = _REPO_ROOT, None
    else:
        client_root, client_root_err = resolve_client_git_root(
            cwd=os.getcwd(),
            plan_path=getattr(args, "from_plan", None),
        )
    cwd_abs = os.path.abspath(os.getcwd())
    active_repo_root = client_root or (cwd_abs if os.path.exists(os.path.join(cwd_abs, ".git")) else _REPO_ROOT)
    manual_root = active_repo_root

    if args.red:
        if manual_profile:
            from tools.manual.manual_pipeline_adapter import certify_manual_red_phase

            spec_arg = (getattr(args, "spec", "") or "").strip()
            if not spec_arg:
                red_res = {
                    "status": "ERROR",
                    "profile": "manual",
                    "passed": False,
                    "error": "Missing --spec path for --profile manual --red.",
                }
            else:
                dto = certify_manual_red_phase(
                    spec_path=spec_arg,
                    milestone_id=(getattr(args, "milestone", "") or "M1").strip(),
                    repo_root=manual_root,
                    ttl_seconds=int(getattr(args, "ttl", None) or 900),
                    receipt_path=args.receipt_path if args.receipt_path != DEFAULT_RECEIPT_PATH else None,
                    plan_slug=getattr(args, "plan_slug", "") or None,
                )
                red_res = {
                    "status": dto.status,
                    "profile": dto.profile,
                    "passed": dto.status == "CERTIFIED_RED",
                    "milestone_id": dto.milestone_id,
                    "spec_path": dto.spec_path,
                    "spec_hash": dto.spec_hash,
                    "requirement_ids": list(dto.requirement_ids),
                    "certified_at": dto.certified_at,
                    "ttl_seconds": dto.ttl_seconds,
                    "receipt_hmac": dto.receipt_hmac,
                    "message": "✅ Manual Red Phase Certified: Spec hash and REQ IDs locked." if dto.status == "CERTIFIED_RED" else "❌ Manual Red Rejected: Empty or invalid spec.",
                }
        else:
            red_res = certify_red_phase(
                test_cmd=args.test_cmd,
                receipt_path=args.receipt_path,
                runner=args.runner,
                event_stream_path=args.event_stream or None,
                target_files=[args.target] if args.target else None,
                require_four_scenarios=bool(getattr(args, "require_four_scenarios", False)),
                milestone_id=getattr(args, "milestone", "") or None,
                ttl_seconds=getattr(args, "ttl", None),
                recertify_red=bool(getattr(args, "recertify_red", False)),
                plan_slug=getattr(args, "plan_slug", "") or None,
            )
        results["red_phase"] = red_res
        if not red_res.get("passed", False):
            exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   WEAPON 1: RED PHASE CERTIFICATION (RED-FIRST INVARIANT)")
            print("======================================================================")
            print(f"  Status       : {red_res['status']}")
            print(f"  Runner       : {red_res.get('runner', 'auto')}")
            print(f"  Test Command : {red_res.get('test_cmd', 'N/A')}")
            if red_res.get("passed", False):
                print(f"  Receipt File : {red_res.get('receipt_file')}")
                print(f"  Message      : {red_res.get('message')}")
            else:
                print(f"  Error        : {red_res.get('error')}")
            print("======================================================================\n")

    if args.green:
        if manual_profile:
            from tools.manual.manual_pipeline_adapter import verify_manual_green_phase

            spec_arg = (getattr(args, "spec", "") or "").strip()
            tc_arg = (args.target or "").strip()
            tc_tuple = (tc_arg,) if tc_arg else ()
            if not spec_arg or not tc_tuple:
                green_res = {
                    "status": "ERROR",
                    "profile": "manual",
                    "passed": False,
                    "error": "Provide both --spec and --target for --profile manual --green.",
                }
            else:
                g_dto = verify_manual_green_phase(
                    spec_path=spec_arg,
                    tc_files=tc_tuple,
                    milestone_id=(getattr(args, "milestone", "") or "M1").strip(),
                    repo_root=manual_root,
                )
                green_res = {
                    "status": "CERTIFIED_GREEN" if g_dto.passed else "GREEN_FAILED",
                    "profile": "manual",
                    "passed": g_dto.passed,
                    "test_case_files": list(g_dto.test_case_files),
                    "total_test_cases": g_dto.total_test_cases,
                    "covered_req_ids": list(g_dto.covered_req_ids),
                    "uncovered_req_ids": list(g_dto.uncovered_req_ids),
                    "orphan_tc_ids": list(g_dto.orphan_tc_ids),
                    "linter_passed": g_dto.linter_passed,
                    "linter_defects": list(g_dto.linter_defects),
                    "field_checklist_gaps": list(g_dto.field_checklist_gaps),
                    "message": "✅ Manual Green Phase Certified: Linter & 100% AC RTM passed." if g_dto.passed else "❌ Manual Green Rejected: Uncovered requirements or linter defects.",
                }
        else:
            effective_sandbox = "host" if getattr(args, "no_sandbox", False) else getattr(args, "sandbox", "worktree")
            green_res = certify_green_phase(
                test_cmd=args.test_cmd,
                receipt_path=args.receipt_path,
                runner=args.runner,
                event_stream_path=args.event_stream or None,
                shard_count=args.shard,
                sandbox_mode=effective_sandbox,
                milestone_id=getattr(args, "milestone", "") or None,
                plan_slug=getattr(args, "plan_slug", "") or None,
            )
        results["green_phase"] = green_res
        if not green_res.get("passed", False):
            exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   WEAPON 2: GREEN PHASE CERTIFICATION (BLUE IMPLEMENTER)")
            print("======================================================================")
            print(f"  Status       : {green_res['status']}")
            print(f"  Test Command : {green_res.get('test_cmd', 'N/A')}")
            if green_res.get("passed", False):
                print(f"  Message      : {green_res.get('message')}")
            else:
                print(f"  Error        : {green_res.get('error')}")
            print("======================================================================\n")

    if args.mutation:
        if manual_profile:
            from tools.manual.manual_pipeline_adapter import run_spec_mutation_audit

            spec_arg = (getattr(args, "spec", "") or "").strip()
            tc_arg = (args.target or "").strip()
            tc_tuple = (tc_arg,) if tc_arg else ()
            if not spec_arg or not tc_tuple:
                mut_res = {
                    "status": "ERROR",
                    "profile": "manual",
                    "passed": False,
                    "error": "Provide both --spec and --target for --profile manual --mutation.",
                }
            else:
                m_dto = run_spec_mutation_audit(
                    spec_path=spec_arg,
                    tc_files=tc_tuple,
                    threshold=args.threshold,
                    repo_root=manual_root,
                    milestone_id=(getattr(args, "milestone", "") or None),
                )
                mut_res = {
                    "status": "SPEC_MUTATION_PASSED" if m_dto.passed else "SPEC_MUTATION_FAILED",
                    "profile": "manual",
                    "passed": m_dto.passed,
                    "target_file": m_dto.spec_path,
                    "mutation_score": m_dto.kill_score,
                    "required_threshold": m_dto.threshold,
                    "total_mutants": m_dto.total_mutants,
                    "killed": m_dto.killed_mutants,
                    "survived": len(m_dto.survived_mutants),
                    "survived_mutants": list(m_dto.survived_mutants),
                    "receipt_hmac": m_dto.receipt_hmac,
                    "message": f"✅ Spec-Mutation Certified: {m_dto.kill_score}% >= {m_dto.threshold}%." if m_dto.passed else f"❌ Spec-Mutation Rejected: {m_dto.kill_score}% < {m_dto.threshold}%.",
                }
        else:
            diff_only = not args.full_file
            effective_sandbox = "host" if getattr(args, "no_sandbox", False) else getattr(args, "sandbox", "worktree")
            mut_res = certify_mutation_phase(
                target_file=args.target,
                test_cmd=args.test_cmd,
                threshold=args.threshold,
                timeout=args.timeout,
                diff_only=diff_only,
                repo_root=active_repo_root,
                mutation_scope="full" if args.full_file else "diff_only",
                event_stream_path=args.event_stream or None,
                receipt_path=args.receipt_path if args.receipt_path != DEFAULT_RECEIPT_PATH else None,
                sandbox_mode=effective_sandbox,
            )
        results["mutation_phase"] = mut_res
        if not mut_res.get("passed", False):
            exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   WEAPON 3: LIVE DYNAMIC MUTATION SENTINEL")
            print("======================================================================")
            print(f"  Status       : {mut_res['status']}")
            print(f"  Target File  : {mut_res.get('target_file', 'N/A')} {'(Auto-detected from git diff)' if mut_res.get('auto_targeted') else ''}")
            print(f"  Diff-Scoped  : {mut_res.get('diff_only', False)}")
            print(f"  Score        : {mut_res.get('mutation_score', 0.0):.1f}% (Required: >={mut_res.get('required_threshold', 80.0)}%)")
            print(f"  Mutants      : Total {mut_res.get('total_mutants', 0)} | Killed: {mut_res.get('killed', 0)} | Survived: {mut_res.get('survived', 0)}")
            print(f"  Message      : {mut_res.get('message')}")
            print("======================================================================\n")

    if args.purple:
        if manual_profile:
            from tools.manual.manual_pipeline_adapter import audit_manual_delivery

            spec_arg = (getattr(args, "spec", "") or "").strip() or None
            tc_arg = (args.target or "").strip()
            changed_tuple = (tc_arg,) if tc_arg else ()
            rep = audit_manual_delivery(
                repo_root=manual_root,
                plan_path=resolve_active_plan_path(manual_root),
                changed_files=changed_tuple,
                milestone_id=(getattr(args, "milestone", "") or None),
                strict_solo=False,
                spec_path=spec_arg,
            )
            purple_res = {
                "status": "CERTIFIED_PURPLE" if rep.passed else "PURPLE_FAILED",
                "profile": "manual",
                "passed": rep.passed,
                "target": tc_arg or (spec_arg or "manual"),
                "files_analyzed": len(rep.coverage_audit.test_case_files),
                "findings_count": len(rep.findings),
                "findings": list(rep.findings),
                "receipt_verified": rep.receipt_verified,
                "message": "✅ Manual Purple Audit Certified." if rep.passed else "❌ Manual Purple Audit found blockers.",
            }
        else:
            purple_res = certify_purple_phase(
                target="uncommitted",
                target_file=args.target,
                receipt_path=args.receipt_path if args.receipt_path != DEFAULT_RECEIPT_PATH else None,
                repo_root=active_repo_root,
                event_stream_path=args.event_stream or None,
                oracle_cmd=args.oracle_cmd,
                cross_llm=bool(getattr(args, "cross_llm", False)),
            )
        results["purple_phase"] = purple_res
        if not purple_res.get("passed", False):
            exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   WEAPON 2: PURPLE PHASE CERTIFICATION (TECH LEAD & SECURITY AUDITOR)")
            print("======================================================================")
            print(f"  Status        : {purple_res['status']}")
            print(f"  Target Scope  : {purple_res.get('target', 'uncommitted')}")
            print(f"  Files Checked : {purple_res.get('files_analyzed', 0)}")
            print(f"  Findings      : {purple_res.get('findings_count', 0)}")
            print(f"  Receipt File  : {purple_res.get('receipt_file')}")
            print(f"  Message       : {purple_res.get('message')}")
            print("======================================================================\n")

        if not args.from_plan and not getattr(args, "no_review", False):
            from tools.orchestration.senior_code_review import evaluate_review

            ms_raw = getattr(args, "milestone", "")
            ms_arg = ms_raw.strip() if isinstance(ms_raw, str) and ms_raw.strip() else None
            cwd_abs = os.path.abspath(os.getcwd())
            if manual_profile:
                review_root = manual_root
            else:
                wt_prefix = os.path.abspath(_REPO_ROOT).rstrip(os.sep) + os.sep
                review_root = (
                    cwd_abs
                    if cwd_abs.startswith(wt_prefix) and os.path.isfile(os.path.join(cwd_abs, ".git"))
                    else _REPO_ROOT
                )
            auto_plan = resolve_active_plan_path(review_root)
            try:
                rev_exit, rev_payload, _, _ = evaluate_review(
                    repo_dir=review_root,
                    target="uncommitted",
                    plan_path=auto_plan,
                    milestone_id=ms_arg,
                    strict=False,
                    strict_solo=True,
                    require_mutation_receipt=False,
                    profile="manual" if manual_profile else "auto",
                )
                auto_review: Dict[str, Any] = {
                    "profile": rev_payload.get("profile"),
                    "verdict": rev_payload.get("verdict"),
                    "passed": bool(rev_payload.get("passed", False)),
                    "findings_count": rev_payload.get("findings_count", 0),
                    "receipt_path": rev_payload.get("receipt_path"),
                    "receipt_hmac": rev_payload.get("receipt_hmac"),
                }
                if rev_exit != 0 or not auto_review["passed"]:
                    exit_code = 1
            except Exception as exc:
                auto_review = {
                    "verdict": "ERROR",
                    "passed": False,
                    "findings_count": 0,
                    "receipt_path": None,
                    "receipt_hmac": None,
                    "error": str(exc),
                }
                exit_code = 1

            results["auto_review"] = auto_review
            if not args.json:
                print("======================================================================")
                print("   AUTO /review GATE (--strict-solo)")
                print("======================================================================")
                print(f"  Verdict       : {auto_review.get('verdict')}")
                print(f"  Passed        : {auto_review.get('passed')}")
                print(f"  Findings      : {auto_review.get('findings_count', 0)}")
                print(f"  Receipt Path  : {auto_review.get('receipt_path') or 'N/A'}")
                print(f"  Receipt HMAC  : {auto_review.get('receipt_hmac') or 'N/A'}")
                if auto_review.get("error"):
                    print(f"  Error         : {auto_review['error']}")
                print("======================================================================\n")

    if args.shard > 1 and not args.green:
        raw_words = args.test_cmd.split() if args.test_cmd else []
        test_files = [w for w in raw_words if w.startswith("tests/") or w.endswith(".py") or w.endswith(".ts") or w.endswith(".groovy")]
        if not test_files and args.target:
            test_files = [args.target]
        shards = shard_test_execution(test_files, num_shards=args.shard, target_dir=_REPO_ROOT)
        results["sharded_matrix"] = shards
        if not args.json:
            print("\n======================================================================")
            print(f"   ACTOR SWARM SHARDING: LPT BIN-PACKING ({args.shard} SHARDS)")
            print("======================================================================")
            for s in shards:
                print(f"  Shard {s['shard_index']} (Est {s['total_duration']}s): {len(s['tests'])} tests -> {', '.join(s['tests']) if s['tests'] else 'None'}")
            print("======================================================================\n")

    if args.tournament is not None:
        tourn_res = run_tournament(
            candidate_paths=args.tournament if args.tournament else None,
            test_cmd=args.test_cmd,
            target_file=args.target,
            threshold=args.threshold,
            event_stream_path=args.event_stream or None,
        )
        results["tournament"] = tourn_res
        if not tourn_res.get("passed", False):
            exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   SWARM ESSENCE: HEAD-TO-HEAD TOURNAMENT ARBITER")
            print("======================================================================")
            print(f"  Status       : {tourn_res['status']}")
            print(f"  Candidates   : {tourn_res.get('candidates_count', 0)}")
            print(f"  Message      : {tourn_res.get('message')}")
            for c in tourn_res.get("candidates_evaluated", []):
                print(f"    • [{c['candidate_id']}] Green: {c['green_passed']} | Mutation: {c['mutation_score']:.1f}% | LOC: +{c['net_lines_changed']} | Fitness: {c['composite_fitness_score']:.2f}")
            if tourn_res.get("winner_candidate"):
                w = tourn_res["winner_candidate"]
                print(f"  🏆 Winner     : {w['candidate_id']} ({w['worktree_path']})")
            print("======================================================================\n")

    if args.speculate is not None:
        speculator = AsyncCandidateSpeculator()
        target = args.target or (resolve_auto_targets()[0] if resolve_auto_targets() else "solution.py")
        payload, prompts = speculator.prepare_speculative_prompts(
            target_file=target,
            failure_trace="Failure traceback excerpt for candidate synthesis",
            count=args.speculate,
        )
        spec_res = {
            "status": "SPECULATION_PREPARED",
            "micro_payload": {
                "target_file": payload.target_file,
                "estimated_tokens": payload.estimated_tokens,
                "ast_skeleton_lines": len(payload.ast_skeleton.splitlines()),
            },
            "candidate_personas": [
                {
                    "id": p.candidate_id,
                    "persona": p.persona,
                    "temperature": p.temperature,
                    "max_tokens": p.max_tokens,
                }
                for p in prompts
            ],
            "token_savings_ratio": "85-90% compared to monolithic swarm",
        }
        results["speculation"] = spec_res
        if not args.json:
            print("\n======================================================================")
            print("   MCI SWARM: ASYNC SPECULATIVE DUAL-CANDIDATE ENGINE")
            print("======================================================================")
            print(f"  Target File      : {payload.target_file}")
            print(f"  Micro-Context    : ~{payload.estimated_tokens} tokens (Pruned from full file)")
            print(f"  Candidates Spawn : {len(prompts)} distinct personas")
            for p in prompts:
                print(f"    • [{p.candidate_id}] ({p.persona}): temp={p.temperature}, max_tokens={p.max_tokens}")
            print("  Token Savings    : 85-90% token reduction via AST skeleton injection")
            print("======================================================================\n")

    if args.oracle_cmd:
        oracle_res = execute_external_oracle(
            oracle_cmd=args.oracle_cmd,
            target_file=args.target,
            prompt_or_spec=args.proposal or "",
            cwd=_REPO_ROOT,
            timeout=args.timeout,
            event_stream_path=args.event_stream or None,
        )
        results["oracle"] = oracle_res
        if not oracle_res.get("passed", False):
            exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   STATELESS EXTERNAL ADVERSARIAL ORACLE")
            print("======================================================================")
            print(f"  Status   : {oracle_res['status']}")
            print(f"  Command  : {oracle_res['oracle_cmd']}")
            print(f"  Message  : {oracle_res.get('message')}")
            print("======================================================================\n")

    if args.neuro_symbolic:
        target_f = args.target or (resolve_auto_targets()[0] if resolve_auto_targets() else "tools/orchestration/solo_runner.py")
        ns_res = verify_neuro_symbolic_constraints(
            target_file=target_f,
            repo_root=_REPO_ROOT,
            event_stream_path=args.event_stream or None,
        )
        results["neuro_symbolic"] = ns_res
        if not ns_res.get("passed", False):
            exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   TIER 15 NEURO-SYMBOLIC FORMAL CONSTRAINT SENTINEL")
            print("======================================================================")
            print(f"  Status   : {ns_res['status']}")
            print(f"  Target   : {ns_res.get('target_file')}")
            print(f"  Has Cycle: {ns_res.get('has_cycle')}")
            print(f"  Message  : {ns_res.get('message')}")
            print("======================================================================\n")

    if args.batch_queue or args.batch_json:
        specs, parse_err = _load_cli_batch_specs(args.batch_queue, args.batch_json)

        if parse_err or not isinstance(specs, list):
            err_msg = parse_err or "Batch specification must be a JSON array of target objects."
            results["batch"] = {"status": "ERROR", "passed": False, "error": err_msg}
            exit_code = 1
            if not args.json:
                print(f"\n❌ Batch Queue Error: {err_msg}\n")
        else:
            batch_res = execute_state_flushing_batch(
                batch_specs=specs,
                repo_root=_REPO_ROOT,
                event_stream_path=args.event_stream or None,
                contract_graph_path=args.contract_graph or None,
                use_sandbox=not getattr(args, "no_sandbox", False),
            )
            results["batch"] = batch_res
            if not batch_res.get("passed", False):
                exit_code = 1
            if not args.json:
                print("\n======================================================================")
                print("   STATE-FLUSHING DAG / BATCH ITERATOR PIPELINE")
                print("======================================================================")
                print(f"  Status          : {batch_res['status']}")
                print(f"  Total Targets   : {batch_res['total_targets']}")
                print(f"  Targets Passed  : {batch_res['targets_passed']}/{batch_res['total_targets']}")
                print(f"  Total Duration  : {batch_res['total_duration_sec']:.2f}s")
                print(f"  Receipt File    : {batch_res.get('receipt_file')}")
                print("======================================================================\n")

    if args.from_plan:
        plan_rc, plan_payload = _run_from_plan_cli(
            args=args,
            client_root=client_root,
            client_root_err=client_root_err,
            manual_profile=manual_profile,
        )
        results["plan_execution"] = plan_payload
        if plan_rc != 0:
            exit_code = 1

    if args.json:
        print(json.dumps(results, indent=2))

    return exit_code


if __name__ == "__main__":
    sys.exit(main())

# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Verified 5-line run briefs and on-demand two-week UTC QA trend comparisons."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import statistics
import time
from typing import Any, Callable, Literal, Mapping, Sequence

from tools.orchestration.qa_case import canonical_project_id

_RUN_RE = re.compile(r"^[0-9]{19}-[a-f0-9]{20}$")
_ENV_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")
_DAY_NS = 86_400 * 1_000_000_000
_MIN_WEEKLY_SUPPORT = 5
_VALID_LOCALES: frozenset[str] = frozenset({"en", "vi"})
_VALID_VERDICTS: frozenset[str] = frozenset({"passed", "failed", "blocked"})
_ACTION_PRIORITY: dict[str, int] = {
    "restore_environment": 0,
    "inspect_runner": 1,
    "fix_and_retest": 2,
    "compare_last_pass": 3,
    "classify_failure": 4,
    "isolate_and_repeat": 5,
    "none": 6,
}


@dataclass(frozen=True)
class RunBrief:
    """Concise 5-line summary bound strictly to one verified report."""

    run_id: str
    verdict: Literal["passed", "failed", "blocked"]
    lines: tuple[str, ...]
    next_action: str
    counts: dict[str, int] | None = None
    source: str = "verified_report"
    locale: str = "en"


@dataclass(frozen=True)
class WeeklyBrief:
    """On-demand two-week UTC comparison grounded solely in verified started_ns timestamps."""

    windows_utc: tuple[str, ...]
    support: tuple[int, int]
    incomplete: bool
    proposals: tuple[str, ...]
    env: str = ""
    truncated: bool = False
    missing_timing: int = 0
    corrupt_or_unindexed: int = 0
    excluded_scope: int = 0
    comparable_suites: tuple[str, ...] = ()
    metrics: dict[str, Any] | None = None
    source: str = "verified_weekly_scan"


def _default_review(root: Path, run_id: str) -> dict[str, Any]:
    from tools.orchestration import qa_platform

    return qa_platform.review(root, run_id)


def _default_list_runs(root: Path, *, limit: int, env: str | None) -> list[dict[str, Any]]:
    from tools.orchestration import qa_history

    return qa_history.list_runs(root, limit=limit, env=env)


def _is_clean_int(val: Any) -> bool:
    return not isinstance(val, bool) and isinstance(val, int) and val >= 0


def _pick_next_action(results: list[dict[str, Any]]) -> tuple[str, str]:
    best_key: tuple[int, str] | None = None
    best_action = "none"
    best_path = ""
    for row in results:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            raise ValueError("Invalid result row in QA report")
        action = str(row.get("next_action") or "none")
        rank = _ACTION_PRIORITY.get(action, 5)
        path = row["path"]
        key = (rank, path)
        if best_key is None or key < best_key:
            best_key = key
            best_action = action
            best_path = path
    return best_action, best_path


def _format_five_lines(
    *,
    locale: str,
    run_id: str,
    schema: int,
    env: str,
    suite_count: int,
    verdict: str,
    counts: dict[str, int],
    action: str,
    path: str,
) -> tuple[str, ...]:
    p, f, s = counts["passed"], counts["failed"], counts["skipped"]
    env_label = env if env else "local"
    action_text = action.replace("_", " ")
    target_suffix = f" ({path})" if path and action != "none" else ""
    if locale == "vi":
        decision = {
            "passed": "Giữ nguyên bằng chứng đã xác minh",
            "failed": "Xác nhận phân loại lỗi trước khi xử lý",
            "blocked": "Kiểm tra điều kiện chạy bị chặn",
        }[verdict]
        return (
            f"Công việc  {suite_count} tệp kiểm thử, {env_label}, lần chạy {run_id}",
            f"Kết quả    {verdict}, {p} đạt, {f} lỗi, {s} bỏ qua",
            f"Bằng chứng Báo cáo xác minh schema {schema} ({run_id}), chưa gửi issue, chưa cấp phê duyệt",
            f"Quyết định {decision}",
            f"Tiếp theo  {action_text}{target_suffix}",
        )
    decision = {
        "passed": "Retain verified evidence",
        "failed": "Confirm the failure classification",
        "blocked": "Resolve the runner blocker before retry",
    }[verdict]
    return (
        f"Work       {suite_count} suite file(s), {env_label}, run {run_id}",
        f"Result     {verdict.capitalize()}, {p} passed, {f} failed, {s} skipped",
        f"Evidence   Verified report schema {schema} ({run_id}), no issue sent, no approval granted",
        f"Decision   {decision}",
        f"Next       {action_text}{target_suffix}",
    )


def summarize_run(
    root: Path,
    run_id: str,
    locale: str = "en",
    *,
    review_fn: Callable[[Path, str], dict[str, Any]] | None = None,
) -> RunBrief:
    """Validate an explicit run ID via review_fn and emit an exact 5-line evidence brief."""
    if locale not in _VALID_LOCALES:
        raise ValueError("Unsupported locale: expected en or vi")
    if not isinstance(run_id, str) or not _RUN_RE.fullmatch(run_id):
        raise ValueError("Invalid or missing run ID")
    loader = review_fn if review_fn is not None else _default_review
    report = loader(Path(root).resolve(), run_id)
    if not isinstance(report, dict):
        raise ValueError("Invalid QA report payload")
    verdict = report.get("status")
    counts = report.get("counts")
    results = report.get("results")
    if verdict not in _VALID_VERDICTS:
        raise ValueError("Invalid QA report verdict")
    if not isinstance(counts, dict) or not all(_is_clean_int(counts.get(k)) for k in ("passed", "failed", "skipped")):
        raise ValueError("Invalid QA report counts")
    if not isinstance(results, list) or not results:
        raise ValueError("Empty or invalid QA report results")
    clean_counts = {k: int(counts[k]) for k in ("passed", "failed", "skipped")}
    action, path = _pick_next_action(results)
    schema = int(report.get("schema", 1))
    env = str(report.get("env") or "")
    lines = _format_five_lines(
        locale=locale,
        run_id=run_id,
        schema=schema,
        env=env,
        suite_count=len(results),
        verdict=str(verdict),
        counts=clean_counts,
        action=action,
        path=path,
    )
    return RunBrief(
        run_id=run_id,
        verdict=verdict,
        lines=lines,
        next_action=action,
        counts=clean_counts,
        source="verified_report",
        locale=locale,
    )


def _utc_iso(ns: int) -> str:
    return datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _suite_signature(results: list[dict[str, Any]]) -> tuple[tuple[str, str], ...]:
    items = [(str(r.get("path") or ""), str(r.get("engine") or "")) for r in results if isinstance(r, dict)]
    return tuple(sorted(items))


def _count_missing_timing(results: list[dict[str, Any]]) -> int:
    missing = 0
    for row in results:
        if not isinstance(row, dict):
            continue
        if row.get("duration_ms") is None:
            missing += 1
        for att in row.get("attempts") or []:
            if isinstance(att, dict) and att.get("duration_ms") is None:
                missing += 1
    return missing


def _local_matches_env(path: Path, env: str) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    if not isinstance(data, dict):
        return True
    raw_env = data.get("env")
    if isinstance(raw_env, str):
        return raw_env == env
    return True


def _collect_candidate_ids(
    root: Path,
    env: str,
    max_runs: int,
    list_runs_fn: Callable[..., list[dict[str, Any]]],
) -> tuple[list[str], bool, bool]:
    indexed_rows = list_runs_fn(root, limit=max_runs + 1, env=env)
    indexed_ids = [str(r.get("run_id") or "") for r in indexed_rows if isinstance(r, dict) and _RUN_RE.fullmatch(str(r.get("run_id") or ""))]
    store = root / ".synapse/runtime/qa"
    local_ids = sorted((p.stem for p in store.glob("*.json") if _RUN_RE.fullmatch(p.stem)), reverse=True) if store.is_dir() else []
    db_exists = (store / "history.sqlite3").is_file()
    indexed_set = set(indexed_ids)
    same_env_local = [rid for rid in local_ids if _local_matches_env(store / f"{rid}.json", env)] if db_exists else []
    incomplete = db_exists and len(indexed_ids) <= max_runs and any(rid not in indexed_set for rid in same_env_local)
    merged = sorted(set(indexed_ids) | set(local_ids), reverse=True)
    truncated = len(merged) > max_runs
    if truncated:
        incomplete = True
    return merged[:max_runs], truncated, incomplete


def _classify_report(
    report: dict[str, Any],
    *,
    expected_project: str,
    env: str,
    w_start: int,
    w_mid: int,
    w_end: int,
) -> tuple[int | None, dict[str, Any] | None]:
    if report.get("schema") != 2:
        return None, None
    if str(report.get("project") or "") != expected_project:
        return None, None
    if str(report.get("trust") or "") != "local":
        return None, None
    if str(report.get("env") or "") != env:
        return None, None
    if bool(report.get("exclude_from_product_stats", False)):
        return None, None
    started_raw = report.get("started_ns")
    if isinstance(started_raw, bool) or not isinstance(started_raw, int):
        return None, None
    if started_raw >= w_end or started_raw < w_start:
        return None, None
    results = report.get("results")
    if not isinstance(results, list) or not results:
        return None, None
    bucket = 1 if started_raw >= w_mid else 0
    failed_paths = sorted(str(r.get("path") or "") for r in results if isinstance(r, dict) and r.get("status") == "failed")
    total_ms = sum(int(r["duration_ms"]) for r in results if isinstance(r, dict) and isinstance(r.get("duration_ms"), int) and not isinstance(r.get("duration_ms"), bool))
    record = {
        "sig": _suite_signature(results),
        "failed": report.get("status") == "failed",
        "blocked": report.get("status") == "blocked",
        "failed_paths": failed_paths,
        "duration_ms": total_ms,
        "missing_timing": _count_missing_timing(results),
    }
    return bucket, record


def _build_proposals(prev: list[dict[str, Any]], curr: list[dict[str, Any]], missing_timing: int, locale: str) -> tuple[str, ...]:
    proposals: list[str] = []
    prev_fail = sum(1 for r in prev if r["failed"])
    curr_fail = sum(1 for r in curr if r["failed"])
    if curr_fail > prev_fail:
        msg = (
            f"Investigate failing runs increasing from {prev_fail}/{len(prev)} to {curr_fail}/{len(curr)} before changing weights."
            if locale == "en"
            else f"Điều tra tỷ lệ lỗi tăng từ {prev_fail}/{len(prev)} lên {curr_fail}/{len(curr)} trước khi đổi trọng số."
        )
        proposals.append(msg)
    if missing_timing > 0:
        msg = (
            f"Record missing duration samples ({missing_timing} observed) to stabilize trend timing."
            if locale == "en"
            else f"Bổ sung {missing_timing} mẫu thời lượng bị thiếu để ổn định so sánh tuần."
        )
        proposals.append(msg)
    curr_paths: dict[str, int] = {}
    for rec in curr:
        for path in rec["failed_paths"]:
            curr_paths[path] = curr_paths.get(path, 0) + 1
    if curr_paths:
        top_path, top_count = sorted(curr_paths.items(), key=lambda item: (-item[1], item[0]))[0]
        msg = (
            f"Run targeted triage on repeated failing file {top_path} ({top_count}/{len(curr)} runs)."
            if locale == "en"
            else f"Ưu tiên rà soát tệp lỗi lặp lại {top_path} ({top_count}/{len(curr)} lần chạy)."
        )
        proposals.append(msg)
    return tuple(proposals[:3])


def compare_weeks(
    root: Path,
    env: str,
    now_ns: int,
    *,
    review_fn: Callable[[Path, str], dict[str, Any]] | None = None,
    list_runs_fn: Callable[..., list[dict[str, Any]]] | None = None,
    max_runs: int = 200,
    time_budget_s: float = 5.0,
    monotonic_fn: Callable[[], float] | None = None,
    locale: str = "en",
) -> WeeklyBrief:
    """Compare adjacent UTC 7-day windows using verified started_ns without modifying weights."""
    if locale not in _VALID_LOCALES:
        raise ValueError("Unsupported locale: expected en or vi")
    if not isinstance(env, str) or not _ENV_RE.fullmatch(env):
        raise ValueError("Invalid environment identifier")
    if isinstance(now_ns, bool) or not isinstance(now_ns, int) or now_ns <= 0:
        raise ValueError("now_ns must be a positive integer nanosecond timestamp")
    if isinstance(max_runs, bool) or not isinstance(max_runs, int) or not (1 <= max_runs <= 200):
        raise ValueError("max_runs must be between 1 and 200")
    resolved = Path(root).resolve()
    loader = review_fn if review_fn is not None else _default_review
    lister = list_runs_fn if list_runs_fn is not None else _default_list_runs
    clock = monotonic_fn if monotonic_fn is not None else time.monotonic
    w_end = now_ns
    w_mid = now_ns - 7 * _DAY_NS
    w_start = now_ns - 14 * _DAY_NS
    windows = (f"[{_utc_iso(w_start)}, {_utc_iso(w_mid)})", f"[{_utc_iso(w_mid)}, {_utc_iso(w_end)})")
    candidates, truncated, incomplete = _collect_candidate_ids(resolved, env, max_runs, lister)
    project_id = canonical_project_id(resolved)
    buckets: list[list[dict[str, Any]]] = [[], []]
    corrupt = 0
    excluded = 0
    start_clock = clock()
    for rid in candidates:
        if clock() - start_clock >= time_budget_s:
            incomplete = True
            break
        try:
            report = loader(resolved, rid)
        except (ValueError, OSError, json.JSONDecodeError):
            corrupt += 1
            incomplete = True
            continue
        bucket, rec = _classify_report(report, expected_project=project_id, env=env, w_start=w_start, w_mid=w_mid, w_end=w_end)
        if bucket is None or rec is None:
            excluded += 1
            continue
        buckets[bucket].append(rec)

    sigs_0 = {r["sig"] for r in buckets[0]}
    sigs_1 = {r["sig"] for r in buckets[1]}
    shared_sigs = sigs_0 & sigs_1
    matched_0 = [r for r in buckets[0] if r["sig"] in shared_sigs]
    matched_1 = [r for r in buckets[1] if r["sig"] in shared_sigs]
    if (len(matched_0) != len(buckets[0])) or (len(matched_1) != len(buckets[1])):
        incomplete = True
    missing_timing = sum(r["missing_timing"] for r in (*matched_0, *matched_1))
    prev_blocked = sum(1 for r in matched_0 if r.get("blocked"))
    curr_blocked = sum(1 for r in matched_1 if r.get("blocked"))
    if prev_blocked or curr_blocked:
        incomplete = True
    support = (len(matched_0), len(matched_1))
    comparable_names = tuple(sorted({p for sig in shared_sigs for p, _eng in sig}))
    proposals: tuple[str, ...] = ()
    if not incomplete and not truncated and support[0] >= _MIN_WEEKLY_SUPPORT and support[1] >= _MIN_WEEKLY_SUPPORT:
        proposals = _build_proposals(matched_0, matched_1, missing_timing, locale)
    metrics = {
        "prev_failed": sum(1 for r in matched_0 if r["failed"]),
        "curr_failed": sum(1 for r in matched_1 if r["failed"]),
        "prev_blocked": prev_blocked,
        "curr_blocked": curr_blocked,
        "prev_total": len(matched_0),
        "curr_total": len(matched_1),
        "prev_duration_ms": sum(r["duration_ms"] for r in matched_0),
        "curr_duration_ms": sum(r["duration_ms"] for r in matched_1),
    }
    return WeeklyBrief(
        windows_utc=windows,
        support=support,
        incomplete=incomplete,
        proposals=proposals,
        env=env,
        truncated=truncated,
        missing_timing=missing_timing,
        corrupt_or_unindexed=corrupt,
        excluded_scope=excluded,
        comparable_suites=comparable_names,
        metrics=metrics,
        source="verified_weekly_scan",
    )


@dataclass(frozen=True)
class BuildComparisonBrief:
    """Immutable comparison of test dispositions across two builds."""

    prior_build_id: str
    current_build_id: str
    prior_passed: int
    prior_failed: int
    prior_blocked: int
    current_passed: int
    current_failed: int
    current_blocked: int
    newly_failing: tuple[str, ...]
    newly_passing: tuple[str, ...]
    persistent_failures: tuple[str, ...]
    headline: str


def _tally_build_attempts(rows: Any) -> tuple[int, int, int, dict[str, str]]:
    passed = 0
    failed = 0
    blocked = 0
    latest: dict[str, str] = {}
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        verdict = str(row.get("result") or row.get("outcome") or "").strip().lower()
        cid = str(row.get("case_id") or "").strip()
        if verdict == "passed":
            passed += 1
        elif verdict == "failed":
            failed += 1
        elif verdict == "blocked":
            blocked += 1
        if cid and verdict:
            latest[cid] = verdict
    return passed, failed, blocked, latest


def compare_build_snapshots(
    prior_attempts: Any,
    current_attempts: Any,
    *,
    prior_build_id: str,
    current_build_id: str,
) -> BuildComparisonBrief:
    """Compare prior and current build attempt dispositions without mutating inputs."""
    p_pass, p_fail, p_blk, p_map = _tally_build_attempts(prior_attempts)
    c_pass, c_fail, c_blk, c_map = _tally_build_attempts(current_attempts)
    newly_failing = tuple(sorted(cid for cid, v in c_map.items() if v == "failed" and p_map.get(cid) != "failed"))
    newly_passing = tuple(sorted(cid for cid, v in c_map.items() if v == "passed" and p_map.get(cid) in ("failed", "blocked")))
    persistent = tuple(sorted(cid for cid, v in c_map.items() if v == "failed" and p_map.get(cid) == "failed"))
    headline = (
        f"{prior_build_id}->{current_build_id}: passed {p_pass}->{c_pass}, "
        f"failed {p_fail}->{c_fail}, blocked {p_blk}->{c_blk}, "
        f"new_fail={len(newly_failing)}, new_pass={len(newly_passing)}, persistent={len(persistent)}"
    )
    return BuildComparisonBrief(
        prior_build_id=str(prior_build_id),
        current_build_id=str(current_build_id),
        prior_passed=p_pass,
        prior_failed=p_fail,
        prior_blocked=p_blk,
        current_passed=c_pass,
        current_failed=c_fail,
        current_blocked=c_blk,
        newly_failing=newly_failing,
        newly_passing=newly_passing,
        persistent_failures=persistent,
        headline=headline,
    )


_PSEUDO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,40}$")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_RAW_ARTIFACT_KEYS: frozenset[str] = frozenset({
    "raw_log", "stdout", "stderr", "customer_data", "password", "token", "secret",
})
_EFFORT_KEYS: tuple[str, ...] = (
    "duration_min", "retries_min", "ai_wait_min", "corrections_min", "reporting_min",
)


@dataclass(frozen=True)
class PilotLedger:
    """Aggregate pseudonymous paired field-study ledger excluding raw customer artifacts."""

    candidate_sha: str
    evidence_digest: str
    status: str
    paired_runs: int
    median_savings_pct: float | None = None
    independent_completion_pct: float = 0.0
    abandoned: int = 0
    incomplete_pairs: int = 0
    by_role: dict[str, dict[str, int]] = field(default_factory=dict)
    hold_reasons: tuple[str, ...] = ()


def _sum_effort(effort: Any) -> float | None:
    if not isinstance(effort, Mapping):
        return None
    total = 0.0
    seen_num = False
    for key in _EFFORT_KEYS:
        val = effort.get(key, 0.0)
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val < 0:
            return None
        total += float(val)
        seen_num = True
    return total if seen_num and total > 0.0 else None


def _has_raw_artifact(obs: Mapping[str, Any]) -> bool:
    sid = str(obs.get("study_id") or "").strip()
    if not _PSEUDO_ID_RE.fullmatch(sid):
        return True
    for k, v in obs.items():
        if str(k).strip().lower() in _RAW_ARTIFACT_KEYS:
            return True
        if isinstance(v, str) and _EMAIL_RE.search(v):
            return True
    return False


def build_pilot_ledger(
    observations: Sequence[Mapping[str, Any]],
    *,
    candidate_sha: str,
    evidence_digest: str,
    baseline_defined_before_exposure: bool = True,
    min_pairs: int = 30,
) -> PilotLedger:
    """Aggregate matched paired observations with alternating order and zero raw customer data."""
    reasons: list[str] = []
    if baseline_defined_before_exposure is not True:
        reasons.append("baseline_not_preregistered")
    savings: list[float] = []
    by_role: dict[str, dict[str, int]] = {}
    paired_runs = 0
    completed = 0
    abandoned = 0
    incomplete = 0
    raw_found = False

    for obs in observations:
        if not isinstance(obs, Mapping):
            incomplete += 1
            continue
        if _has_raw_artifact(obs):
            raw_found = True
            continue
        base_tot = _sum_effort(obs.get("baseline_effort"))
        studio_tot = _sum_effort(obs.get("studio_effort"))
        if base_tot is None or studio_tot is None:
            incomplete += 1
            continue
        paired_runs += 1
        role = str(obs.get("role") or "unknown").strip() or "unknown"
        bucket = by_role.setdefault(role, {"pairs": 0, "completed": 0, "abandoned": 0})
        bucket["pairs"] += 1
        is_abandoned = obs.get("abandoned") is True
        if is_abandoned:
            abandoned += 1
            bucket["abandoned"] += 1
        elif obs.get("studio_done") is True:
            completed += 1
            bucket["completed"] += 1
        savings.append(((base_tot - studio_tot) / base_tot) * 100.0)

    if raw_found:
        reasons.append("raw_customer_artifact_detected")
    if paired_runs < max(1, int(min_pairs)):
        reasons.append("insufficient_paired_runs")
    median_sav = round(float(statistics.median(savings)), 2) if savings else None
    comp_pct = round((completed / paired_runs) * 100.0, 2) if paired_runs else 0.0
    return PilotLedger(
        candidate_sha=str(candidate_sha),
        evidence_digest=str(evidence_digest),
        status="hold" if reasons else "ready",
        paired_runs=paired_runs,
        median_savings_pct=median_sav,
        independent_completion_pct=comp_pct,
        abandoned=abandoned,
        incomplete_pairs=incomplete,
        by_role=by_role,
        hold_reasons=tuple(reasons),
    )

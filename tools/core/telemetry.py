#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Synapse Hub — Structured Observability & OpenTelemetry W3C Trace Context
-----------------------------------------------------------------------
Provides high-performance structured JSON logging and W3C TraceContext
propagation across multi-agent processes, tools, and CI runners.

Key Features:
  1. W3C TraceContext Specification (traceparent: 00-{trace_id}-{span_id}-{flags}):
     - 128-bit Trace ID (32 hex characters) and 64-bit Span ID (16 hex characters).
     - Deterministic injection/extraction across HTTP headers, dictionaries, and env vars.
  2. Thread & Async Safe Context Propagation:
     - Backed by contextvars with zero cross-coroutine leakage.
  3. Structured JSON Logging:
     - Formats standard log records into strict JSON conforming to:
       {timestamp, level, trace_id, span_id, parent_span_id, module, event, duration_ms}
  4. Span Tracing Context Manager:
     - `trace_span(event, module=...)` for measuring latencies and emitting trace spans.
"""
import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass


import os
import sys
import argparse
import json
import time
import secrets
import logging
import contextvars
from collections import defaultdict
from uuid import uuid4
from datetime import datetime, timezone
from dataclasses import asdict, dataclass
from typing import Dict, Any, Optional, Generator, List, Literal, Tuple, get_args
from contextlib import contextmanager

from tools.core.file_lock import FileLock

# W3C Constants
W3C_VERSION = "00"
FLAG_SAMPLED = "01"
FLAG_NOT_SAMPLED = "00"
TRACEPARENT_HEADER = "traceparent"
TRACESTATE_HEADER = "tracestate"


def generate_trace_id() -> str:
    """Generates a random 128-bit W3C Trace ID (32 lowercase hex characters)."""
    return secrets.token_hex(16)


def generate_span_id() -> str:
    """Generates a random 64-bit W3C Span ID (16 lowercase hex characters)."""
    return secrets.token_hex(8)


@dataclass
class TraceContext:
    """Represents a W3C TraceContext entity."""
    trace_id: str
    span_id: str
    parent_span_id: Optional[str] = None
    sampled: bool = True
    trace_state: str = ""

    @property
    def traceparent(self) -> str:
        flags = FLAG_SAMPLED if self.sampled else FLAG_NOT_SAMPLED
        return f"{W3C_VERSION}-{self.trace_id}-{self.span_id}-{flags}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "sampled": self.sampled,
            "traceparent": self.traceparent,
            "trace_state": self.trace_state,
        }


_CURRENT_CONTEXT: contextvars.ContextVar[Optional[TraceContext]] = contextvars.ContextVar(
    "synapse_trace_context", default=None
)


def get_current_trace_context() -> Optional[TraceContext]:
    """Retrieves the active TraceContext for the current execution context."""
    ctx = _CURRENT_CONTEXT.get()
    if ctx is None and os.environ.get("TRACEPARENT"):
        ctx = parse_traceparent(os.environ["TRACEPARENT"])
        if ctx:
            _CURRENT_CONTEXT.set(ctx)
    return ctx


def set_current_trace_context(ctx: Optional[TraceContext]) -> None:
    """Sets the active TraceContext for the current execution context."""
    _CURRENT_CONTEXT.set(ctx)


def parse_traceparent(header_val: str) -> Optional[TraceContext]:
    """
    Parses a W3C traceparent header value.
    Format: {version}-{trace_id}-{span_id}-{flags}
    Example: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
    """
    if not header_val or not isinstance(header_val, str):
        return None
    parts = header_val.strip().split("-")
    if len(parts) != 4:
        return None

    version, trace_id, span_id, flags = parts
    if len(version) != 2 or len(trace_id) != 32 or len(span_id) != 16 or len(flags) != 2:
        return None

    # Version 'ff' is forbidden by W3C specification
    if version.lower() == "ff":
        return None

    # Validate hex characters and non-all-zero ids
    try:
        int(version, 16)  # Validate the version even when no version-specific logic is needed.
        t_int = int(trace_id, 16)
        s_int = int(span_id, 16)
        f_int = int(flags, 16)
        if t_int == 0 or s_int == 0:
            return None
    except ValueError:
        return None

    sampled = bool(f_int & 1)
    return TraceContext(
        trace_id=trace_id.lower(),
        span_id=span_id.lower(),
        parent_span_id=None,
        sampled=sampled,
    )


def format_traceparent(trace_id: str, span_id: str, sampled: bool = True) -> str:
    """Formats trace components into a valid W3C traceparent string."""
    flags = FLAG_SAMPLED if sampled else FLAG_NOT_SAMPLED
    return f"{W3C_VERSION}-{trace_id.lower()}-{span_id.lower()}-{flags}"


def inject_traceparent(headers: Optional[Dict[str, str]] = None, context: Optional[TraceContext] = None) -> Dict[str, str]:
    """
    Injects W3C traceparent into an HTTP headers dictionary or carrier.
    If context is omitted, uses the current ambient context or generates a new one.
    """
    if headers is None:
        headers = {}
    ctx = context or get_current_trace_context()
    if ctx is None:
        ctx = create_trace_context()
        set_current_trace_context(ctx)

    headers[TRACEPARENT_HEADER] = ctx.traceparent
    if ctx.trace_state:
        headers[TRACESTATE_HEADER] = ctx.trace_state
    return headers


def extract_traceparent(headers: Dict[str, str]) -> Optional[TraceContext]:
    """Extracts W3C traceparent and tracestate from an HTTP headers dictionary (case-insensitive keys)."""
    if not headers or not isinstance(headers, dict):
        return None
    ctx: Optional[TraceContext] = None
    state = ""
    for k, v in headers.items():
        if not isinstance(v, str):
            continue
        k_lower = k.lower()
        if k_lower == TRACEPARENT_HEADER:
            ctx = parse_traceparent(v)
        elif k_lower == TRACESTATE_HEADER:
            state = v.strip()
    if ctx and state:
        ctx.trace_state = state
    return ctx


def create_trace_context(
    parent: Optional[TraceContext] = None,
    trace_id: Optional[str] = None,
    sampled: bool = True
) -> TraceContext:
    """Creates a new TraceContext, linking to parent span if supplied."""
    if parent is not None:
        return TraceContext(
            trace_id=parent.trace_id,
            span_id=generate_span_id(),
            parent_span_id=parent.span_id,
            sampled=parent.sampled,
            trace_state=parent.trace_state,
        )
    return TraceContext(
        trace_id=trace_id or generate_trace_id(),
        span_id=generate_span_id(),
        parent_span_id=None,
        sampled=sampled,
    )


RESERVED_KEYS = {
    "timestamp",
    "level",
    "trace_id",
    "span_id",
    "parent_span_id",
    "module",
    "event",
    "duration_ms",
    "exception",
}


class StructuredJsonFormatter(logging.Formatter):
    """
    Formats log records into structured JSON conforming to enterprise schema:
    {timestamp, level, trace_id, span_id, parent_span_id, module, event, duration_ms, message}
    """

    def format(self, record: logging.LogRecord) -> str:
        ctx = get_current_trace_context()
        record_dict: Dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "trace_id": getattr(record, "trace_id", ctx.trace_id if ctx else None),
            "span_id": getattr(record, "span_id", ctx.span_id if ctx else None),
            "parent_span_id": getattr(record, "parent_span_id", ctx.parent_span_id if ctx else None),
            "module": getattr(record, "module_name", record.module),
            "event": getattr(record, "event", record.getMessage()),
            "duration_ms": getattr(record, "duration_ms", None),
        }

        # Include custom extra fields safely without overwriting reserved system schema
        if hasattr(record, "extra_payload") and isinstance(record.extra_payload, dict):
            attrs = {}
            for k, v in record.extra_payload.items():
                if k in RESERVED_KEYS:
                    attrs[k] = v
                else:
                    record_dict[k] = v
                    attrs[k] = v
            if attrs:
                record_dict["attributes"] = attrs

        # Include exception if present
        if record.exc_info:
            record_dict["exception"] = self.formatException(record.exc_info)

        return json.dumps(record_dict, ensure_ascii=False)


def get_logger(name: str = "synapse") -> logging.Logger:
    """Returns or configures a standard structured logger with JSON output."""
    logger = logging.getLogger(name)
    if not any(isinstance(h.formatter, StructuredJsonFormatter) for h in logger.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(StructuredJsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


def log_event(
    level: str,
    event: str,
    module: Optional[str] = None,
    duration_ms: Optional[float] = None,
    logger_name: str = "synapse",
    **extra_payload: Any
) -> Dict[str, Any]:
    """
    Emits a structured JSON log event directly.
    Returns the serialized structured dictionary for assertions or inspection.
    """
    ctx = get_current_trace_context()
    payload: Dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level.upper(),
        "trace_id": ctx.trace_id if ctx else None,
        "span_id": ctx.span_id if ctx else None,
        "parent_span_id": ctx.parent_span_id if ctx else None,
        "module": module or "synapse",
        "event": event,
        "duration_ms": duration_ms,
    }
    if extra_payload:
        attrs = {}
        for k, v in extra_payload.items():
            if k in RESERVED_KEYS:
                attrs[k] = v
            else:
                payload[k] = v
                attrs[k] = v
        if attrs:
            payload["attributes"] = attrs

    lvl_num = getattr(logging, level.upper(), logging.INFO)
    logger = get_logger(logger_name)
    logger.log(
        lvl_num,
        event,
        extra={
            "module_name": payload["module"],
            "event": event,
            "duration_ms": duration_ms,
            "trace_id": payload["trace_id"],
            "span_id": payload["span_id"],
            "parent_span_id": payload["parent_span_id"],
            "extra_payload": extra_payload,
        }
    )
    return payload


@contextmanager
def trace_span(
    event: str,
    module: Optional[str] = None,
    logger_name: str = "synapse",
    **attributes: Any
) -> Generator[TraceContext, None, None]:
    """
    Context manager that starts a child span, measures latency,
    logs the completed span with duration_ms, and restores the parent context.
    """
    parent_ctx = get_current_trace_context()
    span_ctx = create_trace_context(parent=parent_ctx)
    set_current_trace_context(span_ctx)
    start_time = time.perf_counter()
    status = "SUCCESS"
    err_msg = None

    try:
        yield span_ctx
    except Exception as exc:
        status = "ERROR"
        err_msg = str(exc)
        raise
    finally:
        elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
        extra = dict(attributes)
        extra["status"] = status
        if err_msg:
            extra["error"] = err_msg

        log_event(
            level="INFO" if status == "SUCCESS" else "ERROR",
            event=event,
            module=module or "synapse",
            duration_ms=elapsed_ms,
            logger_name=logger_name,
            **extra
        )
        set_current_trace_context(parent_ctx)


# ---------------------------------------------------------------------------
# Session Token & MTTR Telemetry Ledger (Closed-Loop Quality & Efficiency)
# ---------------------------------------------------------------------------

DEFAULT_SESSION_LEDGER = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "reports",
    "session_telemetry_ledger.json",
)


ObservationTriState = Literal["observed_true", "observed_false", "unobserved"]
SkillOutcomeState = Literal["PASS", "FAIL", "unobserved"]
OBSERVATION_FIELDS = ("skill_recommended", "skill_read", "output_check_completed")


def _validate_observations(row: Dict[str, Any]) -> None:
    for field in OBSERVATION_FIELDS:
        if row[field] not in get_args(ObservationTriState):
            raise ValueError(f"Invalid observation for {field}: {row[field]!r}")
    if row["skill_outcome"] not in get_args(SkillOutcomeState):
        raise ValueError(f"Invalid skill_outcome: {row['skill_outcome']!r}")


@dataclass
class SessionTelemetryRecord:
    session_id: str
    timestamp: str
    model: str
    platform: str
    task_type: str
    stack: str
    turns: int
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    cache_hit_ratio: float
    raw_log_bytes: int
    distilled_log_bytes: int
    distillation_reduction_pct: float
    test_outcome: str
    bug_resolved: bool
    tokens_per_bug: int
    elapsed_seconds: float

    skill_id: Optional[str] = None
    skill_version: Optional[str] = None
    release_window: Optional[str] = None
    skill_recommended: ObservationTriState = "unobserved"
    skill_read: ObservationTriState = "unobserved"
    output_check_completed: ObservationTriState = "unobserved"
    skill_outcome: SkillOutcomeState = "unobserved"

    def __post_init__(self) -> None:
        _validate_observations(vars(self))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SkillUsageMetricDTO:
    skill_id: str
    skill_version: Optional[str]
    applicable_observed_tasks: int
    used_tasks: int
    usage_rate: Optional[float]
    output_checked_runs: int
    output_passed_runs: int
    output_pass_rate: Optional[float]
    unobserved_steps_count: int
    observation_coverage: float


@dataclass(frozen=True)
class SkillUsageWindowReportDTO:
    release_window: Optional[str]
    total_sessions: int
    sessions_with_skill_telemetry: int
    observation_coverage: float
    overall_used_numerator: int
    overall_applicable_denominator: int
    overall_usage_rate: Optional[float]
    overall_pass_numerator: int
    overall_checked_denominator: int
    overall_output_pass_rate: Optional[float]
    unobserved_steps_count: int
    per_skill: Tuple[SkillUsageMetricDTO, ...]


def _load_ledger(target: str) -> List[Dict[str, Any]]:
    """Read under the caller's exclusive lock so quarantine cannot move a newer write."""
    try:
        with open(target, encoding="utf-8") as stream:
            data = json.loads(stream.read().strip() or "[]")
        if not isinstance(data, list):
            raise ValueError("Expected a telemetry record list")
        return [row for row in data if isinstance(row, dict)]
    except FileNotFoundError:
        return []
    except ValueError as error:
        backup = f"{target}.corrupted.{time.time_ns()}"
        os.replace(target, backup)
        sys.stderr.write(f"Quarantined invalid telemetry ledger to {backup}: {error}\n")
        return []


def _read_ledger(ledger_file: Optional[str]) -> List[Dict[str, Any]]:
    target = os.fspath(ledger_file or DEFAULT_SESSION_LEDGER)
    if not os.path.exists(target):
        return []
    with FileLock(target + ".lock", timeout=10.0):
        return _load_ledger(target)


def _append_record(row: Dict[str, Any], ledger_file: Optional[str]) -> None:
    target = os.fspath(ledger_file or DEFAULT_SESSION_LEDGER)
    with FileLock(target + ".lock", timeout=10.0):
        records = _load_ledger(target)
        records.append(row)
        tmp_target = f"{target}.tmp.{uuid4().hex}"
        try:
            with open(tmp_target, "x", encoding="utf-8") as stream:
                json.dump(records, stream, indent=2, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp_target, target)
        finally:
            if os.path.exists(tmp_target):
                os.unlink(tmp_target)


def record_session_telemetry(
    record: SessionTelemetryRecord,
    ledger_file: Optional[str] = None,
) -> None:
    """Append one session atomically."""
    _append_record(record.to_dict(), ledger_file)


def record_skill_telemetry_event(
    skill_id: str, *, skill_version: Optional[str] = None, task_type: Optional[str] = None,
    release_window: Optional[str] = None, skill_recommended: ObservationTriState = "unobserved",
    skill_read: ObservationTriState = "unobserved", output_check_completed: ObservationTriState = "unobserved",
    skill_outcome: SkillOutcomeState = "unobserved", ledger_file: Optional[str] = None,
) -> Dict[str, Any]:
    """Append skill-only evidence without inventing token or MTTR samples."""
    if not isinstance(skill_id, str) or not skill_id.strip():
        raise ValueError("skill_id must be nonempty")
    row = {
        "record_type": "skill_usage", "session_id": uuid4().hex,
        "timestamp": datetime.now(timezone.utc).isoformat(), "task_type": task_type,
        "skill_id": skill_id, "skill_version": skill_version, "release_window": release_window,
        "skill_recommended": skill_recommended, "skill_read": skill_read,
        "output_check_completed": output_check_completed, "skill_outcome": skill_outcome,
    }
    _validate_observations(row)
    _append_record(row, ledger_file)
    return row


def _observed_steps(row: Dict[str, Any]) -> int:
    observed = sum(row.get(key) in ("observed_true", "observed_false") for key in OBSERVATION_FIELDS)
    return observed + (row.get("skill_outcome") in ("PASS", "FAIL"))


def _skill_metric(skill_id: str, version: Optional[str], rows: List[Dict[str, Any]]) -> SkillUsageMetricDTO:
    # A recommendation makes a task applicable. An unknown read supplies no usage sample.
    applicable = [row for row in rows if row.get("skill_recommended") == "observed_true"
                  and row.get("skill_read") in ("observed_true", "observed_false")]
    used = sum(row["skill_read"] == "observed_true" for row in applicable)
    checked = [row for row in rows if row.get("output_check_completed") == "observed_true"]
    passed = sum(row.get("skill_outcome") == "PASS" for row in checked)
    observed = [_observed_steps(row) for row in rows]
    return SkillUsageMetricDTO(
        skill_id, version, len(applicable), used, used / len(applicable) if applicable else None,
        len(checked), passed, passed / len(checked) if checked else None,
        4 * len(rows) - sum(observed), sum(bool(n) for n in observed) / len(rows),
    )


def _skill_usage_report(records: List[Dict[str, Any]], release_window: Optional[str]) -> Dict[str, Any]:
    rows = [row for row in records if release_window is None or row.get("release_window") == release_window]
    groups = defaultdict(list)
    observed_sessions = 0
    missing_steps = 0
    for row in rows:
        skill_id = row.get("skill_id")
        if not isinstance(skill_id, str) or not skill_id.strip():
            missing_steps += 4
            continue
        version = row.get("skill_version")
        groups[(skill_id, version if isinstance(version, str) else None)].append(row)
        observed_sessions += bool(_observed_steps(row))

    metrics = tuple(_skill_metric(key[0], key[1], items) for key, items in groups.items())
    applicable = sum(metric.applicable_observed_tasks for metric in metrics)
    used = sum(metric.used_tasks for metric in metrics)
    checked = sum(metric.output_checked_runs for metric in metrics)
    passed = sum(metric.output_passed_runs for metric in metrics)
    return asdict(SkillUsageWindowReportDTO(
        release_window, len(rows), observed_sessions, observed_sessions / len(rows) if rows else 0.0,
        used, applicable, used / applicable if applicable else None,
        passed, checked, passed / checked if checked else None,
        missing_steps + sum(metric.unobserved_steps_count for metric in metrics), metrics,
    ))


def get_skill_usage_report(ledger_file: Optional[str] = None, release_window: Optional[str] = None) -> Dict[str, Any]:
    """Report one sample per recorded task/run. Sessions with any observed skill step count toward coverage."""
    return _skill_usage_report(_read_ledger(ledger_file), release_window)


def get_telemetry_summary(ledger_file: Optional[str] = None) -> Dict[str, Any]:
    """Return the all-time session summary for existing consumers."""
    return get_telemetry_summary_for_window(ledger_file, None)


def get_telemetry_summary_for_window(ledger_file: Optional[str], release_window: Optional[str]) -> Dict[str, Any]:
    """Compute token/MTTR statistics and skill observations from one consistent snapshot."""
    records = _read_ledger(ledger_file)
    skill_usage = _skill_usage_report(records, release_window)
    records = [row for row in records if row.get("record_type") != "skill_usage"]
    resolved = [r for r in records if r.get("bug_resolved")]
    tokens_per_bug = sorted([r.get("tokens_per_bug", 0) for r in resolved])
    durations = [r.get("elapsed_seconds", 0.0) for r in resolved]
    cache_ratios = [r.get("cache_hit_ratio", 0.0) for r in records]
    distill_pcts = [r.get("distillation_reduction_pct", 0.0) for r in records]

    def _median(vals: List[float]) -> float:
        if not vals:
            return 0.0
        n = len(vals)
        mid = n // 2
        return (vals[mid] if n % 2 != 0 else (vals[mid - 1] + vals[mid]) / 2.0)

    def _p90(vals: List[float]) -> float:
        if not vals:
            return 0.0
        idx = int(len(vals) * 0.90)
        return vals[min(idx, len(vals) - 1)]

    return {
        "skill_usage": skill_usage,
        "sample_size": len(records),
        "resolved_bugs": len(resolved),
        "median_tokens_per_bug": int(_median(tokens_per_bug)),
        "p90_tokens_per_bug": int(_p90(tokens_per_bug)),
        "mttr_seconds": round(sum(durations) / max(1, len(durations)), 2),
        "avg_cache_hit_ratio": round(sum(cache_ratios) / max(1, len(cache_ratios)), 3),
        "avg_distillation_reduction_pct": round(sum(distill_pcts) / max(1, len(distill_pcts)), 2),
    }


def run_cli(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Record and report observed skill usage and runtime observability.")
    commands = parser.add_subparsers(dest="command", required=True)
    record = commands.add_parser("record-skill-usage", help="Append one task/run observation")
    report = commands.add_parser("skill-usage-report", help="Report skill usage and output checks")
    query_cmd = commands.add_parser("query-runtime", help="Query PromQL, LogQL, or local JSONL runtime logs")
    for command in (record, report):
        command.add_argument("--ledger", help="Session telemetry ledger path")
        command.add_argument("--release-window", help="Release window label")
        command.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    record.add_argument("--skill-id", required=True)
    record.add_argument("--skill-version")
    record.add_argument("--task-type")
    for flag in ("--recommended", "--read", "--output-checked"):
        record.add_argument(flag, choices=get_args(ObservationTriState), default="unobserved")
    record.add_argument("--outcome", choices=get_args(SkillOutcomeState), default="unobserved")

    query_cmd.add_argument("--backend", choices=["promql", "logql", "local_jsonl"], default="local_jsonl")
    query_cmd.add_argument("--query", required=True)
    query_cmd.add_argument("--endpoint", default="")
    query_cmd.add_argument("--limit", type=int, default=50)
    query_cmd.add_argument("--timeout", type=float, default=5.0)
    query_cmd.add_argument("--allow-private-net", action="store_true")
    query_cmd.add_argument("--auth-scheme", choices=["none", "bearer", "basic", "header"], default="none")
    query_cmd.add_argument("--auth-env", default="")
    query_cmd.add_argument("--auth-header", default="Authorization")
    query_cmd.add_argument("--severity", default="")
    query_cmd.add_argument("--since", default="")
    query_cmd.add_argument("--newest-first", action="store_true")
    query_cmd.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "query-runtime":
        from tools.core.observability_query import (
            ObservabilityAuthSpecDTO,
            ObservabilityQueryInputDTO,
            execute_observability_query,
        )

        auth_spec = (
            ObservabilityAuthSpecDTO(
                scheme=args.auth_scheme,
                token_env_var=args.auth_env,
                header_name=args.auth_header,
            )
            if args.auth_scheme != "none"
            else None
        )
        q_res = execute_observability_query(
            ObservabilityQueryInputDTO(
                backend=args.backend,
                query=args.query,
                endpoint_url=args.endpoint,
                limit=args.limit,
                timeout_sec=args.timeout,
                allow_private_net=args.allow_private_net,
                auth=auth_spec,
                severity_filter=args.severity,
                since_iso=args.since,
                newest_first=args.newest_first,
            )
        )
        print(json.dumps(q_res.to_dict(), indent=None if args.json else 2, ensure_ascii=False))
        return 0 if q_res.success else 1
    if args.command == "record-skill-usage":
        try:
            result = record_skill_telemetry_event(
                args.skill_id, skill_version=args.skill_version, task_type=args.task_type,
                release_window=args.release_window, skill_recommended=args.recommended, skill_read=args.read,
                output_check_completed=args.output_checked, skill_outcome=args.outcome, ledger_file=args.ledger,
            )
        except ValueError as error:
            parser.error(str(error))
    else:
        result = get_skill_usage_report(args.ledger, args.release_window)
    print(json.dumps(result, indent=None if args.json else 2, ensure_ascii=False))
    return 0


def main() -> int:
    return run_cli()


if __name__ == "__main__":
    sys.exit(main())

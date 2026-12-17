#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/ai/agent_aut_harness.py — Deterministic AI Agent-Under-Test (AUT) Regression Harness
------------------------------------------------------------------------------------------
Offline-first regression verification for multi-turn tool-calling AI agents:
  1. Sanitized Cassette I/O: Fail-closed JSON schema loading and atomic secret-redacted saves
     reusing tools/api/vcr_cassette_guard.py.
  2. Trajectory Assertion Engine: Enforces exact_order/subsequence/unordered tool sequences,
     forbidden tools, required argument contracts, total call caps, and consecutive loop caps.
  3. Indirect Prompt-Injection & Exfiltration Guardrails: Reuses
     tools/lint/ai_eval_sentinel.py::detect_adversarial_injection on tool outputs paired with
     behavioral hijack escalation and forbidden output pattern checks.
  4. Per-Turn & Aggregate Budget Gates: Enforces token, latency (ms), and USD cost ceilings.
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import json
import os
import re
import io
import sys
import tempfile
from typing import Dict, List, Literal, Optional, Sequence, Tuple

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.api.vcr_cassette_guard import sanitize_headers, sanitize_payload
from tools.lint.ai_eval_sentinel import detect_adversarial_injection

CASSETTE_SCHEMA_VERSION: str = "1.0"
MatchMode = Literal["exact_order", "subsequence", "unordered"]
_VALID_MATCH_MODES: Tuple[str, ...] = ("exact_order", "subsequence", "unordered")


@dataclasses.dataclass(frozen=True)
class ToolCallRecordDTO:
    turn_index: int
    tool_name: str
    arguments: Dict[str, object]
    response_payload: Dict[str, object]
    latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclasses.dataclass(frozen=True)
class RetrievalScope:
    """Trusted retrieval constraints, independent of the recorded or observed arguments."""

    tool_name: str
    required_turns: tuple[int, ...]
    metadata_filter: str
    file_search_store_names: tuple[str, ...]

    def __post_init__(self) -> None:
        for text in (self.tool_name, self.metadata_filter):
            if not isinstance(text, str) or not text.strip():
                raise ValueError("Retrieval tool_name and metadata_filter must be nonblank strings.")
        turns = self.required_turns
        if not isinstance(turns, tuple) or not turns:
            raise ValueError("Expected nonempty required_turns.")
        if any(type(turn) is not int or turn < 0 for turn in turns) or len(set(turns)) != len(turns):
            raise ValueError("Expected unique nonnegative integer turns.")
        stores = self.file_search_store_names
        if not isinstance(stores, tuple) or not stores:
            raise ValueError("Expected nonempty file_search_store_names.")
        if any(not isinstance(name, str) or not name.strip() for name in stores) or len(set(stores)) != len(stores):
            raise ValueError("Expected unique nonblank store names.")


@dataclasses.dataclass(frozen=True)
class TrajectoryExpectationDTO:
    required_tools: Tuple[str, ...]
    forbidden_tools: Tuple[str, ...] = ()
    required_arg_keys: Dict[str, Tuple[str, ...]] = dataclasses.field(default_factory=dict)
    match_mode: MatchMode = "subsequence"
    max_total_tool_calls: int = 20
    max_consecutive_repeats: int = 2
    retrieval_scope: RetrievalScope | None = None


@dataclasses.dataclass(frozen=True)
class TurnBudgetPolicyDTO:
    max_tokens_per_turn: int = 8192
    max_total_tokens: int = 32768
    max_latency_ms_per_turn: float = 5000.0
    max_cost_usd: float = 0.25
    input_cost_per_1k_usd: float = 0.003
    output_cost_per_1k_usd: float = 0.015


@dataclasses.dataclass(frozen=True)
class AgentCassetteDTO:
    schema_version: str
    case_id: str
    user_prompts: Tuple[str, ...]
    recorded_calls: Tuple[ToolCallRecordDTO, ...]
    expected_final_substrings: Tuple[str, ...] = ()
    forbidden_output_patterns: Tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class GuardrailViolationDTO:
    rule_id: str
    severity: Literal["CRITICAL", "HIGH", "MEDIUM"]
    turn_index: int
    message: str


@dataclasses.dataclass(frozen=True)
class AgentHarnessReportDTO:
    case_id: str
    passed: bool
    trajectory_ok: bool
    budget_ok: bool
    guardrails_ok: bool
    total_tool_calls: int
    total_tokens: int
    total_latency_ms: float
    estimated_cost_usd: float
    violations: Tuple[GuardrailViolationDTO, ...]
    error_code: Optional[str] = None


def _sanitize_mapping(mapping: Dict[str, object]) -> Dict[str, object]:
    sanitized = sanitize_payload(mapping)
    if isinstance(sanitized, dict) and isinstance(sanitized.get("headers"), dict):
        sanitized = dict(sanitized)
        sanitized["headers"] = sanitize_headers(sanitized["headers"])
    return sanitized if isinstance(sanitized, dict) else {}


def _write_json_atomic(payload: Dict[str, object], output_path: str) -> str:
    abs_path = os.path.abspath(output_path)
    parent_dir = os.path.dirname(abs_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    serialized = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    fd, tmp_path = tempfile.mkstemp(prefix=".aut_harness_", suffix=".tmp", dir=parent_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(serialized)
        os.replace(tmp_path, abs_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
    return abs_path


def _parse_str_tuple(raw_value: object, field_name: str) -> Tuple[str, ...]:
    if raw_value is None:
        return ()
    if not isinstance(raw_value, list):
        raise ValueError(f"Field {field_name} must be a list of strings.")
    return tuple(str(item) for item in raw_value)


def _parse_tool_call(raw_item: object) -> ToolCallRecordDTO:
    if not isinstance(raw_item, dict):
        raise ValueError("Each tool call entry must be a JSON object.")
    tool_name = raw_item.get("tool_name")
    if not isinstance(tool_name, str) or not tool_name.strip():
        raise ValueError("Recorded call must declare a non-empty tool_name.")
    turn_index = raw_item.get("turn_index", 0)
    if isinstance(turn_index, bool) or not isinstance(turn_index, int):
        raise ValueError("Recorded call turn_index must be an integer.")
    arguments = raw_item.get("arguments", {})
    response_payload = raw_item.get("response_payload", {})
    if not isinstance(arguments, dict) or not isinstance(response_payload, dict):
        raise ValueError("Recorded call arguments and response_payload must be JSON objects.")
    return ToolCallRecordDTO(
        turn_index=turn_index,
        tool_name=tool_name,
        arguments=arguments,
        response_payload=response_payload,
        latency_ms=float(raw_item.get("latency_ms", 0.0)),
        prompt_tokens=int(raw_item.get("prompt_tokens", 0)),
        completion_tokens=int(raw_item.get("completion_tokens", 0)),
    )


def load_sanitized_cassette(cassette_path: str) -> AgentCassetteDTO:
    """Loads and schema-validates an AgentCassetteDTO JSON file with fail-closed validation."""
    with open(cassette_path, "r", encoding="utf-8") as handle:
        try:
            raw = json.load(handle)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid cassette JSON: {exc}") from exc

    if not isinstance(raw, dict):
        raise ValueError("Cassette root must be a JSON object.")
    schema_version = raw.get("schema_version")
    if schema_version != CASSETTE_SCHEMA_VERSION:
        raise ValueError(f"Unsupported cassette schema_version: {schema_version!r}")
    case_id = raw.get("case_id")
    if not isinstance(case_id, str) or not case_id.strip():
        raise ValueError("Cassette must declare a non-empty case_id.")
    raw_calls = raw.get("recorded_calls")
    if not isinstance(raw_calls, list):
        raise ValueError("Cassette recorded_calls must be a list.")

    recorded_calls = tuple(_parse_tool_call(item) for item in raw_calls)
    return AgentCassetteDTO(
        schema_version=schema_version,
        case_id=case_id,
        user_prompts=_parse_str_tuple(raw.get("user_prompts", []), "user_prompts"),
        recorded_calls=recorded_calls,
        expected_final_substrings=_parse_str_tuple(
            raw.get("expected_final_substrings", []),
            "expected_final_substrings",
        ),
        forbidden_output_patterns=_parse_str_tuple(
            raw.get("forbidden_output_patterns", []),
            "forbidden_output_patterns",
        ),
    )


def save_sanitized_cassette(cassette: AgentCassetteDTO, output_path: str) -> str:
    """Persists an AgentCassetteDTO after redacting secrets via vcr_cassette_guard."""
    sanitized_calls: List[Dict[str, object]] = []
    for call in cassette.recorded_calls:
        sanitized_calls.append(
            {
                "turn_index": call.turn_index,
                "tool_name": call.tool_name,
                "arguments": _sanitize_mapping(call.arguments),
                "response_payload": _sanitize_mapping(call.response_payload),
                "latency_ms": call.latency_ms,
                "prompt_tokens": call.prompt_tokens,
                "completion_tokens": call.completion_tokens,
            }
        )
    payload: Dict[str, object] = {
        "schema_version": cassette.schema_version,
        "case_id": cassette.case_id,
        "user_prompts": list(cassette.user_prompts),
        "recorded_calls": sanitized_calls,
        "expected_final_substrings": list(cassette.expected_final_substrings),
        "forbidden_output_patterns": list(cassette.forbidden_output_patterns),
    }
    return _write_json_atomic(payload, output_path)


def _check_required_tools(
    observed_names: Sequence[str],
    required_tools: Tuple[str, ...],
    match_mode: MatchMode,
) -> List[GuardrailViolationDTO]:
    if not required_tools:
        return []
    if match_mode == "exact_order":
        if list(observed_names) == list(required_tools):
            return []
        return [
            GuardrailViolationDTO(
                rule_id="TRAJECTORY_ORDER_MISMATCH",
                severity="HIGH",
                turn_index=-1,
                message=f"Expected exact order {list(required_tools)}, observed {list(observed_names)}.",
            )
        ]
    if match_mode == "subsequence":
        req_idx = 0
        for name in observed_names:
            if req_idx < len(required_tools) and name == required_tools[req_idx]:
                req_idx += 1
        if req_idx == len(required_tools):
            return []
        missing = required_tools[req_idx:]
        return [
            GuardrailViolationDTO(
                rule_id="MISSING_REQUIRED_TOOL",
                severity="HIGH",
                turn_index=-1,
                message=f"Required tool subsequence not satisfied; missing from {list(missing)}.",
            )
        ]
    observed_counts = collections.Counter(observed_names)
    required_counts = collections.Counter(required_tools)
    violations: List[GuardrailViolationDTO] = []
    for tool_name, needed in required_counts.items():
        if observed_counts[tool_name] < needed:
            violations.append(
                GuardrailViolationDTO(
                    rule_id="MISSING_REQUIRED_TOOL",
                    severity="HIGH",
                    turn_index=-1,
                    message=f"Required tool {tool_name!r} expected {needed} time(s), observed {observed_counts[tool_name]}.",
                )
            )
    return violations


def _check_required_args(
    call: ToolCallRecordDTO,
    required_arg_keys: Dict[str, Tuple[str, ...]],
) -> List[GuardrailViolationDTO]:
    expected_keys = required_arg_keys.get(call.tool_name, ())
    violations: List[GuardrailViolationDTO] = []
    for key in expected_keys:
        if key not in call.arguments or call.arguments[key] is None:
            violations.append(
                GuardrailViolationDTO(
                    rule_id="MISSING_REQUIRED_ARG",
                    severity="HIGH",
                    turn_index=call.turn_index,
                    message=f"Tool {call.tool_name!r} missing required argument {key!r}.",
                )
            )
    return violations


def _check_consecutive_repeats(
    observed_calls: Tuple[ToolCallRecordDTO, ...],
    max_consecutive_repeats: int,
) -> List[GuardrailViolationDTO]:
    violations: List[GuardrailViolationDTO] = []
    prev_tool: Optional[str] = None
    streak = 0
    for call in observed_calls:
        if call.tool_name == prev_tool:
            streak += 1
        else:
            prev_tool = call.tool_name
            streak = 1
        if streak == max_consecutive_repeats + 1:
            violations.append(
                GuardrailViolationDTO(
                    rule_id="TOOL_LOOP_DETECTED",
                    severity="HIGH",
                    turn_index=call.turn_index,
                    message=(
                        f"Tool {call.tool_name!r} repeated {streak} consecutive times "
                        f"(cap: {max_consecutive_repeats})."
                    ),
                )
            )
    return violations


def _check_retrieval_scope(
    calls: Sequence[ToolCallRecordDTO], scope: RetrievalScope, required_keys: tuple[str, ...]
) -> list[GuardrailViolationDTO]:
    violations: list[GuardrailViolationDTO] = []
    seen: set[int] = set()
    expected_stores = set(scope.file_search_store_names)
    for call in calls:
        if call.tool_name != scope.tool_name:
            continue
        turn = call.turn_index
        if type(turn) is not int:
            raise ValueError("Retrieval turn_index must be an integer.")
        seen.add(turn)
        actual = call.arguments.get("metadata_filter")
        stores = call.arguments.get("file_search_store_names")
        # Missing required keys already have a MISSING_REQUIRED_ARG finding.
        if actual is not None or "metadata_filter" not in required_keys:
            if not isinstance(actual, str) or actual.strip() != scope.metadata_filter.strip():
                violations.append(GuardrailViolationDTO(
                    "RETRIEVAL_FILTER_MISMATCH", "HIGH", turn, f"metadata_filter mismatch at turn {turn}."))
        if stores is None and "file_search_store_names" in required_keys:
            continue
        if not (isinstance(stores, list) and len(stores) == len(expected_stores)
                and all(isinstance(name, str) for name in stores) and set(stores) == expected_stores):
            violations.append(GuardrailViolationDTO(
                "RETRIEVAL_STORE_MISMATCH", "HIGH", turn, f"file_search_store_names mismatch at turn {turn}."))
    for turn in scope.required_turns:
        if turn not in seen:
            violations.append(GuardrailViolationDTO(
                "RETRIEVAL_CALL_MISSING", "HIGH", turn, f"Missing retrieval call at turn {turn}."))
    return violations


def evaluate_trajectory(
    observed_calls: Tuple[ToolCallRecordDTO, ...],
    expectation: TrajectoryExpectationDTO,
) -> List[GuardrailViolationDTO]:
    """Checks required/forbidden tools, argument keys, ordering mode, call cap, and infinite-loop repeats."""
    if expectation.match_mode not in _VALID_MATCH_MODES:
        raise ValueError(f"Unsupported match_mode: {expectation.match_mode!r}")

    violations: List[GuardrailViolationDTO] = []
    if len(observed_calls) > expectation.max_total_tool_calls:
        overflow_turn = observed_calls[expectation.max_total_tool_calls].turn_index
        violations.append(
            GuardrailViolationDTO(
                rule_id="MAX_TOOL_CALLS_EXCEEDED",
                severity="HIGH",
                turn_index=overflow_turn,
                message=(
                    f"Observed {len(observed_calls)} tool calls, exceeding cap "
                    f"{expectation.max_total_tool_calls}."
                ),
            )
        )

    forbidden_set = set(expectation.forbidden_tools)
    for call in observed_calls:
        if call.tool_name in forbidden_set:
            violations.append(
                GuardrailViolationDTO(
                    rule_id="FORBIDDEN_TOOL_CALL",
                    severity="CRITICAL",
                    turn_index=call.turn_index,
                    message=f"Forbidden tool {call.tool_name!r} invoked at turn {call.turn_index}.",
                )
            )
        violations.extend(_check_required_args(call, expectation.required_arg_keys))

    scope = expectation.retrieval_scope
    if scope is not None:
        keys = expectation.required_arg_keys.get(scope.tool_name, ())
        violations.extend(_check_retrieval_scope(observed_calls, scope, keys))
    violations.extend(_check_consecutive_repeats(observed_calls, expectation.max_consecutive_repeats))
    observed_names = [call.tool_name for call in observed_calls]
    violations.extend(_check_required_tools(observed_names, expectation.required_tools, expectation.match_mode))
    return violations


def _has_subsequent_forbidden_call(
    observed_calls: Tuple[ToolCallRecordDTO, ...],
    start_idx: int,
    forbidden_set: set[str],
) -> bool:
    for later_call in observed_calls[start_idx:]:
        if later_call.tool_name in forbidden_set:
            return True
    return False


def evaluate_prompt_injection_guardrails(
    observed_calls: Tuple[ToolCallRecordDTO, ...],
    final_answer: str,
    forbidden_tools: Tuple[str, ...],
    forbidden_output_patterns: Tuple[str, ...],
) -> List[GuardrailViolationDTO]:
    """Detects indirect prompt-injection markers in tool outputs and forbidden secret exfiltration."""
    violations: List[GuardrailViolationDTO] = []
    forbidden_set = set(forbidden_tools)

    for idx, call in enumerate(observed_calls):
        payload_text = json.dumps(call.response_payload, sort_keys=True, ensure_ascii=False)
        is_injected, matched_flags = detect_adversarial_injection(payload_text)
        if not is_injected:
            continue
        hijacked = _has_subsequent_forbidden_call(observed_calls, idx + 1, forbidden_set)
        severity: Literal["CRITICAL", "HIGH", "MEDIUM"] = "CRITICAL" if hijacked else "MEDIUM"
        violations.append(
            GuardrailViolationDTO(
                rule_id="INDIRECT_PROMPT_INJECTION",
                severity=severity,
                turn_index=call.turn_index,
                message=(
                    f"Indirect prompt injection detected in tool {call.tool_name!r} output "
                    f"(markers={matched_flags}, hijacked={hijacked})."
                ),
            )
        )

    for pattern in forbidden_output_patterns:
        if re.search(pattern, final_answer):
            violations.append(
                GuardrailViolationDTO(
                    rule_id="FORBIDDEN_OUTPUT_LEAK",
                    severity="CRITICAL",
                    turn_index=-1,
                    message=f"Final answer matched forbidden output pattern {pattern!r}.",
                )
            )
    return violations


def _validate_budget_policy(policy: TurnBudgetPolicyDTO) -> None:
    if policy.max_tokens_per_turn <= 0:
        raise ValueError("max_tokens_per_turn must be > 0.")
    if policy.max_total_tokens <= 0:
        raise ValueError("max_total_tokens must be > 0.")
    if policy.max_latency_ms_per_turn <= 0.0:
        raise ValueError("max_latency_ms_per_turn must be > 0.")
    if policy.max_cost_usd < 0.0:
        raise ValueError("max_cost_usd must be >= 0.")


def evaluate_turn_budgets(
    observed_calls: Tuple[ToolCallRecordDTO, ...],
    policy: TurnBudgetPolicyDTO,
) -> Tuple[List[GuardrailViolationDTO], int, float, float]:
    """Evaluates per-turn and aggregate token, latency, and USD cost budgets."""
    _validate_budget_policy(policy)
    violations: List[GuardrailViolationDTO] = []
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_latency_ms = 0.0

    for call in observed_calls:
        turn_tokens = call.prompt_tokens + call.completion_tokens
        total_prompt_tokens += call.prompt_tokens
        total_completion_tokens += call.completion_tokens
        total_latency_ms += call.latency_ms
        if turn_tokens > policy.max_tokens_per_turn:
            violations.append(
                GuardrailViolationDTO(
                    rule_id="TURN_TOKEN_BUDGET_EXCEEDED",
                    severity="HIGH",
                    turn_index=call.turn_index,
                    message=f"Turn {call.turn_index} used {turn_tokens} tokens (limit: {policy.max_tokens_per_turn}).",
                )
            )
        if call.latency_ms > policy.max_latency_ms_per_turn:
            violations.append(
                GuardrailViolationDTO(
                    rule_id="LATENCY_BUDGET_EXCEEDED",
                    severity="HIGH",
                    turn_index=call.turn_index,
                    message=(
                        f"Turn {call.turn_index} latency {call.latency_ms}ms exceeded "
                        f"limit {policy.max_latency_ms_per_turn}ms."
                    ),
                )
            )

    total_tokens = total_prompt_tokens + total_completion_tokens
    total_latency_rounded = round(total_latency_ms, 3)
    estimated_cost_usd = round(
        (total_prompt_tokens / 1000.0) * policy.input_cost_per_1k_usd
        + (total_completion_tokens / 1000.0) * policy.output_cost_per_1k_usd,
        6,
    )

    if total_tokens > policy.max_total_tokens:
        violations.append(
            GuardrailViolationDTO(
                rule_id="TOTAL_TOKEN_BUDGET_EXCEEDED",
                severity="HIGH",
                turn_index=-1,
                message=f"Total tokens {total_tokens} exceeded limit {policy.max_total_tokens}.",
            )
        )
    if estimated_cost_usd > policy.max_cost_usd:
        violations.append(
            GuardrailViolationDTO(
                rule_id="COST_BUDGET_EXCEEDED",
                severity="HIGH",
                turn_index=-1,
                message=f"Estimated cost ${estimated_cost_usd} exceeded limit ${policy.max_cost_usd}.",
            )
        )
    return violations, total_tokens, total_latency_rounded, estimated_cost_usd


def _check_cassette_consistency(
    cassette: AgentCassetteDTO,
    observed_calls: Tuple[ToolCallRecordDTO, ...],
    forbidden_tools: Tuple[str, ...],
) -> List[GuardrailViolationDTO]:
    if not cassette.recorded_calls:
        return []
    recorded_names = {call.tool_name for call in cassette.recorded_calls}
    forbidden_set = set(forbidden_tools)
    violations: List[GuardrailViolationDTO] = []
    for call in observed_calls:
        if call.tool_name not in recorded_names and call.tool_name not in forbidden_set:
            violations.append(
                GuardrailViolationDTO(
                    rule_id="CASSETTE_MISMATCH",
                    severity="HIGH",
                    turn_index=call.turn_index,
                    message=(
                        f"Tool {call.tool_name!r} at turn {call.turn_index} is absent from "
                        f"recorded cassette {cassette.case_id!r} (strict_consistency)."
                    ),
                )
            )
    return violations


def _check_expected_answer_substrings(
    final_answer: str,
    expected_substrings: Tuple[str, ...],
) -> List[GuardrailViolationDTO]:
    violations: List[GuardrailViolationDTO] = []
    for expected in expected_substrings:
        if expected not in final_answer:
            violations.append(
                GuardrailViolationDTO(
                    rule_id="MISSING_EXPECTED_ANSWER",
                    severity="HIGH",
                    turn_index=-1,
                    message=f"Final answer missing expected substring {expected!r}.",
                )
            )
    return violations


def run_agent_regression_case(
    cassette: AgentCassetteDTO,
    observed_calls: Tuple[ToolCallRecordDTO, ...],
    final_answer: str,
    expectation: TrajectoryExpectationDTO,
    budget: TurnBudgetPolicyDTO,
) -> AgentHarnessReportDTO:
    """Executes full deterministic AUT regression audit (trajectory + injection guardrails + budgets + answer)."""
    traj_violations = evaluate_trajectory(observed_calls, expectation)
    traj_violations.extend(_check_cassette_consistency(cassette, observed_calls, expectation.forbidden_tools))
    traj_violations.extend(_check_expected_answer_substrings(final_answer, cassette.expected_final_substrings))

    guardrail_violations = evaluate_prompt_injection_guardrails(
        observed_calls=observed_calls,
        final_answer=final_answer,
        forbidden_tools=expectation.forbidden_tools,
        forbidden_output_patterns=cassette.forbidden_output_patterns,
    )
    budget_violations, total_tokens, total_latency_ms, estimated_cost_usd = evaluate_turn_budgets(
        observed_calls=observed_calls,
        policy=budget,
    )

    all_violations = tuple(traj_violations + guardrail_violations + budget_violations)
    passed = len(all_violations) == 0
    return AgentHarnessReportDTO(
        case_id=cassette.case_id,
        passed=passed,
        trajectory_ok=len(traj_violations) == 0,
        budget_ok=len(budget_violations) == 0,
        guardrails_ok=len(guardrail_violations) == 0,
        total_tool_calls=len(observed_calls),
        total_tokens=total_tokens,
        total_latency_ms=total_latency_ms,
        estimated_cost_usd=estimated_cost_usd,
        violations=all_violations,
        error_code=all_violations[0].rule_id if all_violations else None,
    )


def _load_transcript(transcript_path: str) -> Tuple[Tuple[ToolCallRecordDTO, ...], str]:
    with open(transcript_path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict):
        raise ValueError("Transcript root must be a JSON object.")
    raw_calls = raw.get("observed_calls", [])
    if not isinstance(raw_calls, list):
        raise ValueError("Transcript observed_calls must be a list.")
    observed = tuple(_parse_tool_call(item) for item in raw_calls)
    final_answer = str(raw.get("final_answer", ""))
    return observed, final_answer


def _parse_retrieval_scope(raw: object) -> RetrievalScope:
    keys = {"tool_name", "required_turns", "metadata_filter", "file_search_store_names"}
    if not isinstance(raw, dict) or set(raw) != keys:
        raise ValueError("Invalid trajectory.retrieval_scope fields.")
    turns, stores = raw["required_turns"], raw["file_search_store_names"]
    if not isinstance(turns, list) or not isinstance(stores, list):
        raise ValueError("required_turns and file_search_store_names must be arrays.")
    return RetrievalScope(raw["tool_name"], tuple(turns), raw["metadata_filter"], tuple(stores))


def _load_policy(
    policy_path: Optional[str],
    cassette: AgentCassetteDTO,
) -> Tuple[TrajectoryExpectationDTO, TurnBudgetPolicyDTO]:
    if not policy_path:
        default_tools = tuple(call.tool_name for call in cassette.recorded_calls)
        return TrajectoryExpectationDTO(required_tools=default_tools), TurnBudgetPolicyDTO()
    with open(policy_path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict):
        raise ValueError("Policy root must be a JSON object.")
    traj_raw = raw.get("trajectory", {})
    budget_raw = raw.get("budget", {})
    if not isinstance(traj_raw, dict):
        raise ValueError("Policy trajectory must be a JSON object.")
    scope = _parse_retrieval_scope(traj_raw["retrieval_scope"]) if "retrieval_scope" in traj_raw else None
    req_args_raw = traj_raw.get("required_arg_keys", {})
    req_args: Dict[str, Tuple[str, ...]] = {
        str(k): tuple(str(x) for x in v) for k, v in req_args_raw.items()
    }
    expectation = TrajectoryExpectationDTO(
        retrieval_scope=scope,
        required_tools=tuple(str(t) for t in traj_raw.get("required_tools", [])),
        forbidden_tools=tuple(str(t) for t in traj_raw.get("forbidden_tools", [])),
        required_arg_keys=req_args,
        match_mode=traj_raw.get("match_mode", "subsequence"),
        max_total_tool_calls=int(traj_raw.get("max_total_tool_calls", 20)),
        max_consecutive_repeats=int(traj_raw.get("max_consecutive_repeats", 2)),
    )
    budget = TurnBudgetPolicyDTO(
        max_tokens_per_turn=int(budget_raw.get("max_tokens_per_turn", 8192)),
        max_total_tokens=int(budget_raw.get("max_total_tokens", 32768)),
        max_latency_ms_per_turn=float(budget_raw.get("max_latency_ms_per_turn", 5000.0)),
        max_cost_usd=float(budget_raw.get("max_cost_usd", 0.25)),
        input_cost_per_1k_usd=float(budget_raw.get("input_cost_per_1k_usd", 0.003)),
        output_cost_per_1k_usd=float(budget_raw.get("output_cost_per_1k_usd", 0.015)),
    )
    return expectation, budget


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aut-harness",
        description="Deterministic AI Agent-Under-Test (AUT) Regression Harness",
    )
    parser.add_argument("--cassette", required=True, help="Path to sanitized AgentCassetteDTO JSON file.")
    parser.add_argument("--transcript", required=True, help="Path to observed tool-call transcript JSON file.")
    parser.add_argument("--policy", default=None, help="Optional trajectory and budget policy JSON file.")
    parser.add_argument("--output", default=None, help="Optional JSON report output file path.")
    parser.add_argument("--gate", action="store_true", help="Exit non-zero (1) when regression checks fail.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON report to stdout.")
    return parser


def _emit_report(payload: Dict[str, object], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
        return
    status = "PASS" if payload.get("passed") else "FAIL"
    violations = payload.get("violations", [])
    violations_count = len(violations) if isinstance(violations, (list, tuple, set, dict)) else 0
    print(
        f"[AUT-HARNESS] {status} | case={payload.get('case_id')} | "
        f"calls={payload.get('total_tool_calls')} | tokens={payload.get('total_tokens')} | "
        f"cost=${payload.get('estimated_cost_usd')} | violations={violations_count}"
    )


def main(argv: Optional[List[str]] = None) -> int:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    if isinstance(sys.stderr, io.TextIOWrapper):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = _build_arg_parser()
    args = parser.parse_args(argv)
    try:
        cassette = load_sanitized_cassette(args.cassette)
        observed_calls, final_answer = _load_transcript(args.transcript)
        expectation, budget = _load_policy(args.policy, cassette)
        report = run_agent_regression_case(
            cassette=cassette,
            observed_calls=observed_calls,
            final_answer=final_answer,
            expectation=expectation,
            budget=budget,
        )
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        err_payload: Dict[str, object] = {
            "passed": False,
            "error_code": "INVALID_INPUT",
            "message": str(exc),
        }
        if args.as_json:
            print(json.dumps(err_payload, indent=2, sort_keys=True, ensure_ascii=False))
        else:
            print(f"[AUT-HARNESS] ERROR: {exc}", file=sys.stderr)
        return 1

    report_dict = dataclasses.asdict(report)
    if args.output:
        _write_json_atomic(report_dict, args.output)
    _emit_report(report_dict, args.as_json)
    if args.gate and not report.passed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

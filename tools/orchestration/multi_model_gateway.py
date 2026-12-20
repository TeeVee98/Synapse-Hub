#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/multi_model_gateway.py — Opt-In Stdlib HTTP Multi-Provider Gateway
--------------------------------------------------------------------------------------
Zero-SDK Python stdlib (`urllib.request`) execution gateway for Headless CLI/CI across:
  - Google Gemini (`google_genai`)
  - Anthropic Claude (`anthropic_messages`)
  - OpenAI / Codex (`openai_chat`)
  - DeepSeek (`openai_compatible`)
  - Local Ollama / vLLM / LM Studio (`openai_compatible`)

Security & Governance Invariants:
  1. Fail-Closed Offline Default: Refuses network sockets unless `network_opt_in=True`
     or `SYNAPSE_GATEWAY_ENABLED=1` is explicitly set.
  2. Bounded Socket Timeout: Clamps every HTTP request timeout to `<= 30.0s`.
  3. Zero Secret Leakage: Never places API keys in URLs; scrubs Authorization, x-api-key,
     and query key tokens before returning errors or CLI output.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace
import hashlib
import http.client
import json
import os
import re
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import urllib.error
import urllib.request

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.cache_proxy import ContextCachingProxy
from tools.core.circuit_breaker import resolve_tier_preserving_failover
from tools.core.model_registry import (
    ModelRegistry,
    ModelSpecDTO,
    ProviderFamily,
)
from tools.core.provider_usage_adapter import ProviderUsageRecord, parse_provider_usage
from tools.reasoning.dynamic_budget_engine import DynamicBudgetEngine
from tools.runtime.trajectory_compressor import TrajectoryCompressor

from tools.orchestration.narration_guard import NarrationGuard
from tools.orchestration.stream_admission_pool import StreamAdmissionPool
from tools.security.ssrf_connection_guard import safe_urlopen

_STREAM_POOL = StreamAdmissionPool(8)
_STDLIB_URLOPEN = urllib.request.urlopen


class _PublicGatewayHandler(urllib.request.BaseHandler):
    """Dispatch only marked gateway requests through the pinned HTTP(S) transport."""

    handler_order = 0

    def synapsepublic_open(self, request: urllib.request.Request) -> Any:
        return safe_urlopen(request, timeout=float(request.timeout) if request.timeout is not None else 30.0)


_PUBLIC_OPENER = urllib.request.build_opener(_PublicGatewayHandler())


def _open_provider_request(provider: ProviderFamily, request: urllib.request.Request, timeout: float) -> Any:
    if provider != ProviderFamily.LOCAL_OPENAI and urllib.request.urlopen is _STDLIB_URLOPEN:
        # Use a module-private opener so process-global urllib.request._opener stays untouched,
        # while honoring monkeypatched urllib.request.urlopen in tests.
        request.type = "synapsepublic"
        return _PUBLIC_OPENER.open(request, timeout=timeout)
    return urllib.request.urlopen(request, timeout=timeout)  # validated scheme outbound HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310


REDACTION_MASK = "***REDACTED***"
MAX_GATEWAY_TIMEOUT_SEC = 30.0

_SECRET_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"([?&](?:key|api_key)=)[^&\s\"']+", re.IGNORECASE),
    re.compile(r"((?:x-api-key|x-goog-api-key)\s*[:=]\s*)[A-Za-z0-9._\-]+", re.IGNORECASE),
)

_PROVIDER_BASE_URLS: Dict[ProviderFamily, str] = {
    ProviderFamily.GEMINI: "https://generativelanguage.googleapis.com/v1beta/models",
    ProviderFamily.ANTHROPIC: "https://api.anthropic.com/v1/messages",
    ProviderFamily.OPENAI: "https://api.openai.com/v1/chat/completions",
    ProviderFamily.DEEPSEEK: "https://api.deepseek.com/chat/completions",
}


DEFAULT_GATEWAY_MAX_TOKENS = 2048


@dataclass(frozen=True)
class StdlibGatewayRequestDTO:
    model_id: str
    system_prefix: str
    user_prompt: str
    fsm_stage: str = "CODE_SYNTHESIS"
    timeout_sec: float = 30.0
    max_tokens: int = DEFAULT_GATEWAY_MAX_TOKENS
    thinking_budget: int = 0
    network_opt_in: bool = False
    enable_cache_prefix: bool = True
    enable_dynamic_budget: bool = True
    enable_trajectory_masking: bool = True
    conversation_history: Tuple[Dict[str, Any], ...] = ()
    workload_id: Optional[str] = None
    decoding_config_hash: Optional[str] = None
    tool_schema_hash: Optional[str] = None
    gemini_cached_content: Optional[str] = None
    stop_sequences: Tuple[str, ...] = ()


@dataclass(frozen=True)
class StdlibGatewayResponseDTO:
    success: bool
    provider: str
    model_id: str
    content: str
    http_status: int
    failover_attempts: int
    error_code: Optional[str] = None
    usage_record: Optional[ProviderUsageRecord] = None
    latency_ms: float = 0.0
    cache_prefix_sha256: Optional[str] = None
    applied_optimizations: Tuple[str, ...] = ()
    stop_sequence_hit: bool = False


@dataclass(frozen=True)
class NormalizedToolCallDTO:
    call_id: str
    tool_name: str
    arguments_json: str


@dataclass(frozen=True)
class GatewayStreamChunkDTO:
    delta_text: str
    done: bool
    pruned_by_stop_seq: bool = False
    tool_calls: Tuple[NormalizedToolCallDTO, ...] = ()
    error_code: Optional[str] = None


def scrub_gateway_secrets(text: str, extra_secrets: Tuple[str, ...] = ()) -> str:
    """Masks bearer tokens, API key headers, query keys, and explicit secret values."""
    cleaned = str(text or "")
    for pat in _SECRET_PATTERNS:
        cleaned = pat.sub(rf"\1{REDACTION_MASK}", cleaned)
    for secret in extra_secrets:
        tok = secret.strip()
        if tok:
            cleaned = cleaned.replace(tok, REDACTION_MASK)
    return cleaned


def _resolve_model_spec(model_id: str, registry: ModelRegistry) -> ModelSpecDTO:
    found = registry.get_model(model_id)
    if found is not None:
        return found
    return next(iter(registry.list_models()))


def _estimate_provider_cost_usd(spec: ModelSpecDTO, usage: ProviderUsageRecord) -> float:
    """Computes approximate USD cost using ModelSpecDTO per-million-token rates."""
    cached = max(0, usage.provider_cached_tokens or 0)
    uncached_in = max(0, usage.provider_reported_input_tokens - cached)
    out_tok = max(0, usage.provider_reported_output_tokens)
    cost = (
        (uncached_in / 1_000_000.0) * float(spec.input_per_m)
        + (cached / 1_000_000.0) * float(spec.cache_per_m)
        + (out_tok / 1_000_000.0) * float(spec.output_per_m)
    )
    return round(cost, 6)


def _prepare_gateway_optimizations(
    request: StdlibGatewayRequestDTO,
    spec: ModelSpecDTO,
) -> Tuple[Any, List[Dict[str, Any]], int, int, Optional[str], Tuple[str, ...]]:
    """
    Applies enabled-by-default (opt-out) token optimizations (cache prefix, dynamic budget,
    trajectory masking) while honoring explicit caller max_tokens / thinking_budget overrides.
    Returns `(system_payload, history_messages, eff_max_tokens, eff_thinking, prefix_sha256, applied_opts)`.
    """
    applied: List[str] = []
    system_payload: Any = request.system_prefix
    prefix_sha256: Optional[str] = None
    eff_max_tokens = request.max_tokens
    eff_thinking = request.thinking_budget if (spec.supports_thinking and request.thinking_budget) else 0

    if request.enable_cache_prefix:
        proxy_provider = (
            "anthropic"
            if spec.provider == ProviderFamily.ANTHROPIC
            else ("gemini" if spec.provider == ProviderFamily.GEMINI else "standard")
        )
        assembled = ContextCachingProxy.assemble_prompt_payload(
            request.system_prefix,
            provider=proxy_provider,
            repo_root=_REPO_ROOT,
        )
        prefix_sha256 = str(assembled.get("prefix_sha256") or "") or None
        is_eligible = bool(assembled.get("is_cache_eligible", False))
        if spec.provider == ProviderFamily.ANTHROPIC and is_eligible:
            anth_sys = assembled.get("payload", {}).get("system")
            if isinstance(anth_sys, list) and anth_sys:
                system_payload = anth_sys
        elif spec.provider == ProviderFamily.GEMINI and is_eligible:
            gem_cached = assembled.get("payload", {}).get("cached_content", {}).get("text", "")
            gem_dyn = assembled.get("payload", {}).get("dynamic_contents", {}).get("text", "")
            system_payload = f"{gem_cached}\n{gem_dyn}".strip() if gem_dyn else gem_cached
        applied.append("cache_prefix")

    if request.enable_dynamic_budget:
        budget = DynamicBudgetEngine.resolve_budget(fsm_stage=request.fsm_stage)
        if request.max_tokens == DEFAULT_GATEWAY_MAX_TOKENS:
            eff_max_tokens = int(budget.get("max_tokens", eff_max_tokens))
        if request.thinking_budget == 0:
            resolved_think = int(budget.get("thinking_budget", 0))
            eff_thinking = resolved_think if spec.supports_thinking else 0
        applied.append("dynamic_budget")

    history_messages: List[Dict[str, Any]] = [dict(m) for m in request.conversation_history]
    if request.enable_trajectory_masking and history_messages:
        history_messages, _saved = TrajectoryCompressor.compress_conversation_messages(
            history_messages,
            keep_recent_turns=1,
        )
        applied.append("trajectory_masking")

    return system_payload, history_messages, eff_max_tokens, eff_thinking, prefix_sha256, tuple(applied)


def build_gemini_cache_create_request(
    model_id: str,
    system_prefix: str,
    ttl_seconds: int = 3600,
    display_name: str = "synapse-hub-prefix",
) -> Tuple[str, Dict[str, str], Dict[str, Any]]:
    """
    Builds stdlib HTTP `(url, headers, json_body)` to create an explicit Gemini Context Cache
    resource (`POST /v1beta/cachedContents`) for immutable system prefixes >= 1,024 tokens.
    """
    model = (model_id or "").strip()
    if not model:
        raise ValueError("model_id must be non-empty for Gemini cachedContents creation.")
    if not str(system_prefix or "").strip():
        raise ValueError("system_prefix must be non-empty for Gemini cachedContents creation.")
    ttl = max(60, min(86400, int(ttl_seconds)))
    url = "https://generativelanguage.googleapis.com/v1beta/cachedContents"
    headers: Dict[str, str] = {"Content-Type": "application/json"}
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        headers["x-goog-api-key"] = api_key
    body: Dict[str, Any] = {
        "model": f"models/{model}" if not model.startswith("models/") else model,
        "displayName": display_name,
        "systemInstruction": {"parts": [{"text": system_prefix}]},
        "ttl": f"{ttl}s",
    }
    return url, headers, body


def build_provider_http_request(
    request: StdlibGatewayRequestDTO,
    registry: Optional[ModelRegistry] = None,
) -> Tuple[str, Dict[str, str], Dict[str, Any]]:
    """Builds `(url, headers, json_body)` for the resolved provider without opening sockets."""
    reg = registry or ModelRegistry()
    spec = _resolve_model_spec(request.model_id, reg)
    api_key = os.environ.get(spec.auth_env_var, "").strip()
    system_payload, history_messages, eff_max_tokens, eff_thinking, _prefix_sha, _applied = (
        _prepare_gateway_optimizations(request, spec)
    )
    headers: Dict[str, str] = {"Content-Type": "application/json"}

    if spec.provider == ProviderFamily.GEMINI:
        url = f"{_PROVIDER_BASE_URLS[ProviderFamily.GEMINI]}/{spec.model_id}:generateContent"
        if api_key:
            headers["x-goog-api-key"] = api_key
        gen_cfg: Dict[str, Any] = {"maxOutputTokens": eff_max_tokens}
        if eff_thinking:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": eff_thinking}
        gem_contents: List[Dict[str, Any]] = []
        for msg in history_messages:
            gem_role = "model" if str(msg.get("role", "")) == "assistant" else "user"
            gem_contents.append({"role": gem_role, "parts": [{"text": str(msg.get("content", ""))}]})
        gem_contents.append({"role": "user", "parts": [{"text": request.user_prompt}]})
        body: Dict[str, Any] = {
            "contents": gem_contents,
            "generationConfig": gen_cfg,
        }
        if request.gemini_cached_content:
            body["cachedContent"] = request.gemini_cached_content
        else:
            body["systemInstruction"] = {"parts": [{"text": str(system_payload)}]}
        return url, headers, body

    if spec.provider == ProviderFamily.ANTHROPIC:
        url = _PROVIDER_BASE_URLS[ProviderFamily.ANTHROPIC]
        if api_key:
            headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
        anth_messages: List[Dict[str, Any]] = []
        for msg in history_messages:
            role = "assistant" if str(msg.get("role", "")) == "assistant" else "user"
            anth_messages.append({"role": role, "content": str(msg.get("content", ""))})
        anth_messages.append({"role": "user", "content": request.user_prompt})
        body = {
            "model": spec.model_id,
            "max_tokens": eff_max_tokens,
            "system": system_payload,
            "messages": anth_messages,
        }
        if eff_thinking:
            body["thinking"] = {"type": "enabled", "budget_tokens": eff_thinking}
        return url, headers, body

    if spec.provider == ProviderFamily.LOCAL_OPENAI:
        default_local = str(reg.orchestration_policy.get("local_endpoint_url", "http://127.0.0.1:11434/v1"))
        local_base = os.environ.get("SYNAPSE_LOCAL_LLM_URL", default_local).strip().rstrip("/")
        url = f"{local_base}/chat/completions"
        local_token = os.environ.get("SYNAPSE_LOCAL_API_KEY", "").strip()
        if local_token:
            headers["Authorization"] = f"Bearer {local_token}"
        local_msgs: List[Dict[str, Any]] = [{"role": "system", "content": str(system_payload)}]
        for msg in history_messages:
            local_msgs.append({"role": str(msg.get("role", "user")), "content": str(msg.get("content", ""))})
        local_msgs.append({"role": "user", "content": request.user_prompt})
        body = {
            "model": spec.model_id,
            "max_tokens": eff_max_tokens,
            "messages": local_msgs,
        }
        return url, headers, body

    url = _PROVIDER_BASE_URLS[spec.provider]
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    oai_msgs: List[Dict[str, Any]] = [{"role": "system", "content": str(system_payload)}]
    for msg in history_messages:
        oai_msgs.append({"role": str(msg.get("role", "user")), "content": str(msg.get("content", ""))})
    oai_msgs.append({"role": "user", "content": request.user_prompt})
    body = {
        "model": spec.model_id,
        "messages": oai_msgs,
    }
    if spec.provider == ProviderFamily.OPENAI:
        body["max_completion_tokens"] = eff_max_tokens
    else:
        body["max_tokens"] = eff_max_tokens
        body["thinking"] = {"type": "enabled" if eff_thinking else "disabled"}
    return url, headers, body


def _extract_completion_text(payload: Dict[str, Any], provider: ProviderFamily) -> str:
    """Extracts assistant text from Gemini, Anthropic, or OpenAI-compatible JSON responses."""
    if provider == ProviderFamily.GEMINI:
        first_cand: Dict[str, Any] = next(iter(payload.get("candidates", ())), {})
        first_part: Dict[str, Any] = next(iter(first_cand.get("content", {}).get("parts", ())), {})
        return str(first_part.get("text", ""))
    if provider == ProviderFamily.ANTHROPIC:
        blocks = payload.get("content", ())
        return "".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict))
    first_choice: Dict[str, Any] = next(iter(payload.get("choices", ())), {})
    return str(first_choice.get("message", {}).get("content", ""))


def _has_credentials_for_spec(spec: ModelSpecDTO) -> bool:
    return spec.provider == ProviderFamily.LOCAL_OPENAI or bool(os.environ.get(spec.auth_env_var, "").strip())


def is_offline_mode(offline: bool = False) -> bool:
    """Returns True when explicit offline mode or AGENT_QA_OFFLINE / SYNAPSE_OFFLINE env vars forbid network sockets."""
    if offline:
        return True
    for var in ("AGENT_QA_OFFLINE", "SYNAPSE_OFFLINE"):
        if os.environ.get(var, "").strip().lower() in ("1", "true", "yes"):
            return True
    return False


def _is_gateway_enabled(explicit_flag: bool) -> bool:
    if is_offline_mode():
        return False
    env_val = os.environ.get("SYNAPSE_GATEWAY_ENABLED", "").strip().lower()
    return explicit_flag or env_val in ("1", "true", "yes")


def _invoke_single_candidate(
    cand: ModelSpecDTO,
    base_req: StdlibGatewayRequestDTO,
    reg: ModelRegistry,
    timeout_sec: float,
) -> Tuple[bool, int, str, Optional[str], Optional[ProviderUsageRecord], float, Optional[str], Tuple[str, ...], bool]:
    """Executes one stdlib HTTP request and returns response text, parsed usage record, latency, optimization metadata, and stop-sequence hit."""
    cand_req = StdlibGatewayRequestDTO(
        model_id=cand.model_id,
        system_prefix=base_req.system_prefix,
        user_prompt=base_req.user_prompt,
        fsm_stage=base_req.fsm_stage,
        timeout_sec=timeout_sec,
        max_tokens=base_req.max_tokens,
        thinking_budget=base_req.thinking_budget,
        network_opt_in=base_req.network_opt_in,
        enable_cache_prefix=base_req.enable_cache_prefix,
        enable_dynamic_budget=base_req.enable_dynamic_budget,
        enable_trajectory_masking=base_req.enable_trajectory_masking,
        conversation_history=base_req.conversation_history,
        workload_id=base_req.workload_id,
        decoding_config_hash=base_req.decoding_config_hash,
        tool_schema_hash=base_req.tool_schema_hash,
        gemini_cached_content=base_req.gemini_cached_content,
        stop_sequences=base_req.stop_sequences,
    )
    _, _, _, _, prefix_sha, applied_opts = _prepare_gateway_optimizations(cand_req, cand)
    url, headers, body = build_provider_http_request(cand_req, registry=reg)
    payload_bytes = json.dumps(body).encode("utf-8")
    context_hash = hashlib.sha256(payload_bytes).hexdigest()[:16]
    http_req = urllib.request.Request(
        url=url,
        data=payload_bytes,
        headers=headers,
        method="POST",
    )
    secret_val = os.environ.get(cand.auth_env_var, "")
    t0 = time.perf_counter()
    try:
        with _open_provider_request(cand.provider, http_req, timeout_sec) as resp:
            raw_bytes = resp.read()
            status_code = int(getattr(resp, "status", 200))
    except urllib.error.HTTPError as http_err:
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        code = int(http_err.code)
        safe_msg = scrub_gateway_secrets(str(http_err), extra_secrets=(secret_val,))
        return False, code, safe_msg, f"HTTP_{code}", None, latency_ms, prefix_sha, applied_opts, False
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as net_err:
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        safe_msg = scrub_gateway_secrets(str(net_err), extra_secrets=(secret_val,))
        return False, 503, safe_msg, "NETWORK_TRANSPORT_ERROR", None, latency_ms, prefix_sha, applied_opts, False

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    parsed = json.loads(raw_bytes.decode("utf-8", errors="replace"))
    usage_rec: Optional[ProviderUsageRecord]
    try:
        raw_usage_rec = parse_provider_usage(parsed, provider_hint=cand.provider.value, model_hint=cand.model_id)
        usage_rec = replace(
            raw_usage_rec,
            latency_ms=latency_ms,
            cost_usd=_estimate_provider_cost_usd(cand, raw_usage_rec),
            context_hash=context_hash,
            workload_id=base_req.workload_id,
            decoding_config_hash=base_req.decoding_config_hash,
            tool_schema_hash=base_req.tool_schema_hash,
        )
    except ValueError:
        usage_rec = None
    text = _extract_completion_text(parsed, cand.provider)
    stop_hit = False
    if base_req.stop_sequences and text:
        text, stop_hit, _saved = DynamicBudgetEngine.truncate_stream(
            text,
            list(base_req.stop_sequences),
            respect_code_fences=True,
        )
    return True, status_code, text, None, usage_rec, latency_ms, prefix_sha, applied_opts, stop_hit


def execute_stdlib_gateway_call(
    request: StdlibGatewayRequestDTO,
    available_providers: Optional[Tuple[ProviderFamily, ...]] = None,
) -> StdlibGatewayResponseDTO:
    """Executes opt-in stdlib urllib HTTP call with circuit-breaker failover; refuses network when network_opt_in=False."""
    if not str(request.user_prompt or "").strip():
        return StdlibGatewayResponseDTO(
            success=False,
            provider="none",
            model_id=request.model_id,
            content="",
            http_status=0,
            failover_attempts=0,
            error_code="EMPTY_USER_PROMPT",
        )

    if is_offline_mode():
        return StdlibGatewayResponseDTO(
            success=False,
            provider="none",
            model_id=request.model_id,
            content="",
            http_status=0,
            failover_attempts=0,
            error_code="OFFLINE_MODE_ACTIVE",
        )

    if not _is_gateway_enabled(request.network_opt_in):
        return StdlibGatewayResponseDTO(
            success=False,
            provider="none",
            model_id=request.model_id,
            content="",
            http_status=0,
            failover_attempts=0,
            error_code="GATEWAY_OPT_IN_REQUIRED",
        )

    reg = ModelRegistry()
    initial_spec = _resolve_model_spec(request.model_id, reg)
    failover_tail = resolve_tier_preserving_failover(
        failed_model_id=initial_spec.model_id,
        required_tier=initial_spec.capability_tier,
    )
    raw_chain: List[ModelSpecDTO] = [initial_spec] + failover_tail
    if available_providers is not None:
        allowed = set(available_providers)
        raw_chain = [m for m in raw_chain if m.provider in allowed]

    credentialed_chain = [m for m in raw_chain if _has_credentials_for_spec(m)]
    if not credentialed_chain:
        return StdlibGatewayResponseDTO(
            success=False,
            provider=initial_spec.provider.value,
            model_id=initial_spec.model_id,
            content="",
            http_status=0,
            failover_attempts=0,
            error_code="MISSING_PROVIDER_CREDENTIALS",
        )

    clamped_timeout = min(MAX_GATEWAY_TIMEOUT_SEC, max(1.0, float(request.timeout_sec)))
    attempts = 0
    last_status = 503
    last_err = "FAILOVER_EXHAUSTED"
    last_spec = credentialed_chain[0]

    failed_providers: set[ProviderFamily] = set()
    for cand in credentialed_chain:
        if cand.provider in failed_providers:
            continue
        last_spec = cand
        ok, status_code, text_or_err, err_code, usage_rec, latency_ms, prefix_sha, applied_opts, stop_hit = (
            _invoke_single_candidate(
                cand=cand,
                base_req=request,
                reg=reg,
                timeout_sec=clamped_timeout,
            )
        )
        if ok:
            return StdlibGatewayResponseDTO(
                success=True,
                provider=cand.provider.value,
                model_id=cand.model_id,
                content=text_or_err,
                http_status=status_code,
                failover_attempts=attempts,
                error_code=None,
                usage_record=usage_rec,
                latency_ms=latency_ms,
                cache_prefix_sha256=prefix_sha,
                applied_optimizations=applied_opts,
                stop_sequence_hit=stop_hit,
            )
        last_status = status_code
        last_err = err_code or "GATEWAY_CALL_FAILED"
        if status_code not in (429, 500, 502, 503, 504):
            break
        failed_providers.add(cand.provider)
        if not any(rem.provider not in failed_providers for rem in credentialed_chain):
            break
        attempts += 1

    return StdlibGatewayResponseDTO(
        success=False,
        provider=last_spec.provider.value,
        model_id=last_spec.model_id,
        content="",
        http_status=last_status,
        failover_attempts=attempts,
        error_code=last_err,
    )


_NON_RETRYABLE_GATEWAY_ERRORS = frozenset(
    {
        "EMPTY_USER_PROMPT",
        "OFFLINE_MODE_ACTIVE",
        "GATEWAY_OPT_IN_REQUIRED",
        "MISSING_PROVIDER_CREDENTIALS",
    }
)


def _build_escalation_chain(
    request: StdlibGatewayRequestDTO,
    escalation_model_id: Optional[str],
    reg: ModelRegistry,
) -> List[Any]:
    """Builds a deduplicated 1- or 2-tier escalation chain from ModelRegistry."""
    from tools.reasoning.logprob_branching_engine import (
        EscalationTierDTO,
        TestDrivenEscalationPolicy,
    )

    initial_spec = _resolve_model_spec(request.model_id, reg)
    chain: List[Any] = [
        EscalationTierDTO(
            tier_name=initial_spec.capability_tier.value,
            model_id=initial_spec.model_id,
            input_per_m=float(initial_spec.input_per_m),
            output_per_m=float(initial_spec.output_per_m),
        )
    ]
    if escalation_model_id:
        esc_spec = _resolve_model_spec(escalation_model_id, reg)
        esc_tier = EscalationTierDTO(
            tier_name=esc_spec.capability_tier.value,
            model_id=esc_spec.model_id,
            input_per_m=float(esc_spec.input_per_m),
            output_per_m=float(esc_spec.output_per_m),
        )
    else:
        resolved = TestDrivenEscalationPolicy.resolve_escalation_chain(
            preferred_provider=initial_spec.provider.value
        )
        esc_tier = resolved[-1] if resolved else chain[0]
    if esc_tier.model_id != chain[0].model_id:
        chain.append(esc_tier)
    return chain


def execute_escalated_gateway_call(
    request: StdlibGatewayRequestDTO,
    verifier: Callable[[str], bool],
    escalation_model_id: Optional[str] = None,
    available_providers: Optional[Tuple[ProviderFamily, ...]] = None,
) -> Tuple[StdlibGatewayResponseDTO, Any]:
    """
    Opt-in Tier 13 gateway wrapper executing fast/workhorse first and escalating on
    verifier failure or transient transport error, while halting immediately on
    non-retryable local/guard rejections.
    """
    from tools.core.token_estimator import count_tokens
    from tools.reasoning.logprob_branching_engine import (
        EscalationDecisionDTO,
        TestDrivenEscalationPolicy,
    )

    chain = _build_escalation_chain(request, escalation_model_id, ModelRegistry())
    responses: List[StdlibGatewayResponseDTO] = []
    short_circuit_error: Optional[str] = None

    def _invoker(model_id: str) -> Tuple[str, int, int]:
        nonlocal short_circuit_error
        tier_req = request if model_id == request.model_id else replace(request, model_id=model_id)
        resp = execute_stdlib_gateway_call(tier_req, available_providers=available_providers)
        responses.append(resp)
        if not resp.success and resp.error_code in _NON_RETRYABLE_GATEWAY_ERRORS:
            short_circuit_error = resp.error_code
        if resp.usage_record is not None:
            return (
                resp.content,
                int(resp.usage_record.provider_reported_input_tokens),
                int(resp.usage_record.provider_reported_output_tokens),
            )
        in_tok = count_tokens(f"{request.system_prefix}\n{request.user_prompt}") if resp.content else 0
        out_tok = count_tokens(resp.content) if resp.content else 0
        return resp.content, in_tok, out_tok

    def _guarded_verifier(output_text: str) -> bool:
        if short_circuit_error is not None:
            return True
        return bool(verifier(output_text)) if responses[-1].success else False

    decision = TestDrivenEscalationPolicy.execute_with_escalation(
        invoker=_invoker,
        verifier=_guarded_verifier,
        chain=chain,
        max_escalations=len(chain) - 1,
    )
    final_resp = responses[-1]
    if short_circuit_error is not None:
        return (
            final_resp,
            EscalationDecisionDTO(
                resolved_model_id=decision.resolved_model_id,
                escalated=False,
                attempts=decision.attempts,
                verifier_passed=False,
                total_tokens=decision.total_tokens,
                estimated_cost_usd=decision.estimated_cost_usd,
                baseline_flagship_cost_usd=decision.baseline_flagship_cost_usd,
                cost_savings_pct=decision.cost_savings_pct,
                reason=short_circuit_error,
            ),
        )
    if final_resp.success and "test_driven_escalation" not in final_resp.applied_optimizations:
        final_resp = replace(
            final_resp,
            applied_optimizations=final_resp.applied_optimizations + ("test_driven_escalation",),
        )
    return final_resp, decision


def _attach_stream_and_tools(
    body: Dict[str, Any],
    url: str,
    provider: ProviderFamily,
    tool_schemas_json: Tuple[str, ...],
) -> Tuple[str, Dict[str, Any]]:
    parsed_tools = [json.loads(s) for s in tool_schemas_json if s.strip()]
    if provider == ProviderFamily.GEMINI:
        if parsed_tools:
            body["tools"] = [{"functionDeclarations": parsed_tools}]
        return f"{url}?alt=sse", body
    body["stream"] = True
    if not parsed_tools:
        return url, body
    if provider == ProviderFamily.ANTHROPIC:
        body["tools"] = [
            {
                "name": t["name"],
                "description": t.get("description", ""),
                "input_schema": t.get("parameters", {"type": "object"}),
            }
            for t in parsed_tools
        ]
    else:
        body["tools"] = [{"type": "function", "function": t} for t in parsed_tools]
    return url, body


def _parse_sse_data_line(
    raw_line: str, provider: ProviderFamily, guard_delivery: bool = False,
) -> Tuple[str, Tuple[NormalizedToolCallDTO, ...], bool]:
    cleaned = raw_line.strip()
    if not cleaned.startswith("data:"):
        return "", (), False
    data_str = cleaned[5:].strip()
    if data_str in ("", "[DONE]"):
        return "", (), False
    try:
        payload = json.loads(data_str)
    except ValueError:
        return "", (), False

    if provider == ProviderFamily.GEMINI:
        first_cand: Dict[str, Any] = next(iter(payload.get("candidates", ())), {})
        parts = first_cand.get("content", {}).get("parts", ())
        texts: List[str] = []
        calls: List[NormalizedToolCallDTO] = []
        reasoning = False
        for part in parts:
            if not isinstance(part, dict):
                continue
            thought = bool(part.get("thought"))
            reasoning = reasoning or thought
            if "text" in part and not (guard_delivery and thought):
                texts.append(str(part["text"]))
            if isinstance(part.get("functionCall"), dict):
                fn = part["functionCall"]
                calls.append(
                    NormalizedToolCallDTO(
                        call_id=f"gem_{fn['name']}",
                        tool_name=str(fn["name"]),
                        arguments_json=json.dumps(fn.get("args", {})),
                    )
                )
        return "".join(texts), tuple(calls), reasoning

    if provider == ProviderFamily.ANTHROPIC:
        ev_type = payload.get("type", "")
        if ev_type == "content_block_start":
            blk = payload.get("content_block") or {}
            if blk.get("type") == "thinking":
                return "", (), True
            if blk.get("type") == "tool_use":
                call = NormalizedToolCallDTO(
                    call_id=str(blk["id"]),
                    tool_name=str(blk["name"]),
                    arguments_json=json.dumps(blk.get("input", {})),
                )
                return "", (call,), False
        if ev_type == "content_block_delta":
            delta = payload.get("delta", {})
            return str(delta.get("text", "")), (), delta.get("type") == "thinking_delta"
        return "", (), False

    first_choice: Dict[str, Any] = next(iter(payload.get("choices", ())), {})
    delta = first_choice.get("delta", {})
    delta_text = str(delta.get("content") or "")
    oai_calls = tuple(
        NormalizedToolCallDTO(
            call_id=str(tc.get("id", "")),
            tool_name=str(tc.get("function", {}).get("name", "")),
            arguments_json=str(tc.get("function", {}).get("arguments", "{}")),
        )
        for tc in delta.get("tool_calls", ())
        if isinstance(tc, dict)
    )
    return delta_text, oai_calls, bool(delta.get("reasoning_content") or delta.get("reasoning"))


def _consume_sse_response(
    resp: Any,
    provider: ProviderFamily,
    stops_list: List[str],
    narration_guard: Optional[NarrationGuard] = None,
) -> List[GatewayStreamChunkDTO]:
    """Reads SSE lines from an open response stream and applies stop-sequence truncation."""
    from tools.reasoning.dynamic_budget_engine import DynamicBudgetEngine

    chunks: List[GatewayStreamChunkDTO] = []
    acc_text = ""
    reasoning_seen = False
    while True:
        raw_bytes = resp.readline()
        if not raw_bytes:
            break
        delta_text, calls, reasoning = _parse_sse_data_line(
            raw_bytes.decode("utf-8", errors="replace"), provider, narration_guard is not None,
        )
        reasoning_seen = reasoning_seen or reasoning
        if not delta_text and not calls:
            continue
        emitted_text = delta_text
        pruned = False
        if stops_list and delta_text:
            trimmed, hit, _saved = DynamicBudgetEngine.truncate_stream(
                acc_text + delta_text,
                stops_list,
                respect_code_fences=True,
            )
            emitted_text = trimmed[len(acc_text):]
            acc_text = trimmed
            pruned = hit
        elif delta_text:
            acc_text += delta_text
        chunks.append(
            GatewayStreamChunkDTO(
                delta_text=emitted_text,
                done=pruned,
                pruned_by_stop_seq=pruned,
                tool_calls=calls,
            )
        )
        if pruned:
            break
    if narration_guard is not None:
        guarded_name = next((call.tool_name for chunk in chunks for call in chunk.tool_calls
                             if call.tool_name in narration_guard.guarded_tools), "")
        decision = narration_guard.evaluate(reasoning_seen, bool(acc_text.strip()), guarded_name)
        if not decision.allowed:
            return [GatewayStreamChunkDTO("", done=True, error_code="NARRATION_WITHOUT_DELIVERY")]
    if not chunks or not chunks[-1].done:
        chunks.append(GatewayStreamChunkDTO(delta_text="", done=True, pruned_by_stop_seq=False))
    return chunks


def stream_stdlib_gateway_call(
    model_id: str,
    system_prefix: str,
    user_prompt: str,
    stop_sequences: Tuple[str, ...] = (),
    tool_schemas_json: Tuple[str, ...] = (),
    network_opt_in: bool = False,
    timeout_sec: float = 30.0,
    *,
    admission_pool: Optional[StreamAdmissionPool] = None,
    narration_guard: Optional[NarrationGuard] = None,
) -> List[GatewayStreamChunkDTO]:
    """Executes opt-in stdlib SSE streaming + normalized tool-calling over urllib.request, truncating at stop sequences."""
    if not str(user_prompt or "").strip():
        return [GatewayStreamChunkDTO(delta_text="", done=True, error_code="EMPTY_USER_PROMPT")]
    if is_offline_mode():
        return [GatewayStreamChunkDTO(delta_text="", done=True, error_code="OFFLINE_MODE_ACTIVE")]
    if not _is_gateway_enabled(network_opt_in):
        return [GatewayStreamChunkDTO(delta_text="", done=True, error_code="GATEWAY_OPT_IN_REQUIRED")]

    reg = ModelRegistry()
    spec = _resolve_model_spec(model_id, reg)
    req_dto = StdlibGatewayRequestDTO(
        model_id=spec.model_id,
        system_prefix=system_prefix,
        user_prompt=user_prompt,
        timeout_sec=min(MAX_GATEWAY_TIMEOUT_SEC, float(timeout_sec)),
        network_opt_in=True,
    )
    url, headers, body = build_provider_http_request(req_dto, registry=reg)
    stream_url, stream_body = _attach_stream_and_tools(body, url, spec.provider, tool_schemas_json)
    http_req = urllib.request.Request(
        url=stream_url,
        data=json.dumps(stream_body).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    stops_list = list(stop_sequences)
    try:
        with (admission_pool or _STREAM_POOL).acquire(timeout=req_dto.timeout_sec):
            with _open_provider_request(spec.provider, http_req, req_dto.timeout_sec) as resp:
                return _consume_sse_response(resp, spec.provider, stops_list, narration_guard)
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError):
        return [GatewayStreamChunkDTO(delta_text="", done=True, error_code="NETWORK_TRANSPORT_ERROR")]


def main() -> int:
    parser = argparse.ArgumentParser(description="Synapse Hub Opt-In Stdlib Multi-Model HTTP Gateway")
    _a1 = parser.add_argument("--model", default="gemini-4-neon", help="Target model ID from models_manifest.json")
    _a2 = parser.add_argument("--system", default="You are Synapse Hub QA Orchestrator.", help="Static system prefix")
    _a3 = parser.add_argument("--prompt", required=True, help="User prompt payload")
    _a4 = parser.add_argument("--fsm-stage", default="CODE_SYNTHESIS", help="FSM stage label")
    _a5 = parser.add_argument("--max-tokens", type=int, default=1024, help="Max completion tokens")
    _a6 = parser.add_argument("--thinking-budget", type=int, default=0, help="Thinking token budget")
    _a7 = parser.add_argument("--timeout", type=float, default=30.0, help="Socket timeout in seconds (clamped <= 30s)")
    _a8 = parser.add_argument("--enable-network", action="store_true", help="Explicitly opt into live HTTP network call")
    _a9 = parser.add_argument("--dry-run", action="store_true", help="Build wire request preview without opening sockets")
    _a10 = parser.add_argument("--json", action="store_true", help="Output structured JSON")
    args = parser.parse_args()

    req = StdlibGatewayRequestDTO(
        model_id=args.model,
        system_prefix=args.system,
        user_prompt=args.prompt,
        fsm_stage=args.fsm_stage,
        timeout_sec=args.timeout,
        max_tokens=args.max_tokens,
        thinking_budget=args.thinking_budget,
        network_opt_in=bool(args.enable_network),
    )

    if args.dry_run:
        url, headers, body = build_provider_http_request(req)
        redacted_headers = {
            k: (REDACTION_MASK if any(s in k.lower() for s in ("key", "auth")) else v)
            for k, v in headers.items()
        }
        preview = {
            "dry_run": True,
            "model_id": req.model_id,
            "endpoint_url": scrub_gateway_secrets(url),
            "headers": redacted_headers,
            "payload_keys": sorted(body.keys()),
        }
        print(json.dumps(preview, indent=2) if args.json else f"[DRY-RUN] {preview['endpoint_url']}")
        return 0

    resp = execute_stdlib_gateway_call(req)
    out_dict = asdict(resp)
    if args.json:
        print(json.dumps(out_dict, indent=2))
    else:
        print(f"[GATEWAY] success={resp.success} provider={resp.provider} model={resp.model_id} error={resp.error_code}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

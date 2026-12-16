#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/report/sync_vi_i18n.py — Incremental Vietnamese i18n Auto-Translator (Multi-Provider Failover)
----------------------------------------------------------------------------------------------------
Detects added or modified English SKILL.md (body-only, frontmatter-exempt) and ADR-*.md files
using normalized SHA-256 source hashes stored in `website/i18n/.translation-hashes.json`,
translates ONLY stale entries into Vietnamese via stdlib HTTPS inference with:
  - Automatic 404/429 model exhaustion & 500/502/503/504 failover across active Dec 2026 Gemini
    models (`gemini-3.8-flash` -> `gemini-4-hydrogen` -> `gemini-3.5-flash-lite` ->
    `gemini-flash-latest`), plus automatic cross-provider failover to Anthropic / OpenAI / DeepSeek
    whenever their API keys are configured.
  - Built-in RPM pacing (`--min-interval 13.0`) to stay safely within Gemini Free Tier limits.
  - Optional custom HTTPS OpenAI-compatible `--endpoint`.

Updates:
  - `website/i18n/skills-vi/<skill_id>.md`
  - `website/i18n/adrs-vi/<adr_stem>.md`
  - `website/i18n/vi.json` (`skill_summaries` and `adr_titles`)
  - `website/i18n/.translation-hashes.json`

Usage:
  python3 tools/report/sync_vi_i18n.py --check --json
  python3 tools/report/sync_vi_i18n.py --init-baseline --json
  python3 tools/report/sync_vi_i18n.py --dry-run --json
  python3 tools/report/sync_vi_i18n.py --model gemini-3.8-flash --max-items 10 --min-interval 13 --json
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple
import urllib.error
import urllib.request

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DEFAULT_ENDPOINT = ""
DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_MAX_TOKENS = 8192
DEFAULT_MIN_INTERVAL_SEC = 13.0
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
OPENAI_API_URL = "https://api.openai.com/v1/chat/completions"
DEEPSEEK_API_URL = "https://api.deepseek.com/chat/completions"

# Active December 2026 Gemini Developer API models matched to Free Tier quotas
# (aligned with tools/hub/knowledge_editorial_council.py).
GEMINI_API_FALLBACK_MODELS: Tuple[str, ...] = (
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
    "gemini-3.5-flash-lite",
    "gemini-flash-latest",
)
CROSS_PROVIDER_FALLBACK_MODELS: Tuple[str, ...] = (
    "claude-haiku-5.5",
    "gpt-6-luna",
    "deepseek-v4.1-flash",
)
_LAST_LIVE_CALL_MONOTONIC: float = 0.0

HASH_MANIFEST_REL = Path("website") / "i18n" / ".translation-hashes.json"
VI_JSON_REL = Path("website") / "i18n" / "vi.json"
BODY_SEPARATOR = "---BODY---"

SYSTEM_PROMPT_SKILL = (
    "You are a senior QA engineer translating Synapse Hub skill specifications into natural, "
    "concise, idiomatic Vietnamese for enterprise QA teams. Preserve all Markdown structure, "
    "fenced code blocks, CLI commands, flags, file paths, JSON keys, and technical identifiers "
    "verbatim. Do NOT add YAML frontmatter to the body.\n"
    "Output strictly in this exact format:\n"
    "SUMMARY: <one concise Vietnamese sentence summarizing the skill>\n"
    "---BODY---\n"
    "<complete Vietnamese Markdown translation>"
)

SYSTEM_PROMPT_ADR = (
    "You are a principal software architect translating Synapse Hub Architecture Decision "
    "Records (ADRs) into clear, accurate Vietnamese. Preserve all Markdown headings, tables, "
    "fenced code blocks, CLI commands, file paths, ADR IDs, and technical identifiers verbatim.\n"
    "Output strictly in this exact format:\n"
    "SUMMARY: <ADR-XXXX: concise Vietnamese title>\n"
    "---BODY---\n"
    "<complete Vietnamese Markdown translation>"
)


class _InferenceHTTPError(RuntimeError):
    """Structured HTTP error preserving status code for failover classification."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class TranslationItemDTO:
    """Single stale or missing Vietnamese translation unit."""

    kind: str
    item_id: str
    source_path: str
    target_path: str
    source_sha256: str
    reason: str


@dataclass(frozen=True)
class TranslationSyncReportDTO:
    """Deterministic summary emitted by sync_translations."""

    pending_count: int
    translated_count: int
    skipped_count: int
    failed_items: Tuple[str, ...]
    model: str
    dry_run: bool
    updated_files: Tuple[str, ...]
    models_used: Tuple[str, ...] = ()


def _sha256_text(text: str) -> str:
    """Computes cross-platform deterministic SHA-256 over LF-normalized UTF-8 text."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _strip_frontmatter_body(md_text: str) -> str:
    """Returns Markdown body without leading YAML frontmatter."""
    lines = md_text.splitlines()
    if not lines or lines[0].strip() != "---":
        return md_text
    for idx in range(1, min(len(lines), 80)):
        if lines[idx].strip() == "---":
            return "\n".join(lines[idx + 1 :]).lstrip("\n")
    return md_text


def _canonical_source_text(kind: str, source_text: str) -> str:
    """Returns the translatable canonical text hashed for staleness detection."""
    if kind == "skill":
        return _strip_frontmatter_body(source_text)
    return source_text


def _pace_live_request(min_interval_sec: float) -> None:
    """Enforces safe RPM pacing (< 5 RPM on Gemini Free Tier) between live HTTP calls."""
    global _LAST_LIVE_CALL_MONOTONIC
    if min_interval_sec <= 0.0:
        return
    now = time.monotonic()
    elapsed = now - _LAST_LIVE_CALL_MONOTONIC
    if _LAST_LIVE_CALL_MONOTONIC > 0.0 and elapsed < min_interval_sec:
        threading.Event().wait(min_interval_sec - elapsed)
    _LAST_LIVE_CALL_MONOTONIC = time.monotonic()


def resolve_provider_route(model: str) -> Tuple[str, str, str]:
    """Resolves `(provider, auth_env_var, endpoint_url)` deterministically from a model ID."""
    clean_model = (model or DEFAULT_MODEL).strip()
    low = clean_model.lower()
    if any(tok in low for tok in ("claude", "haiku", "sonnet", "opus")):
        return ("anthropic", "ANTHROPIC_API_KEY", ANTHROPIC_API_URL)
    if "deepseek" in low:
        return ("deepseek", "DEEPSEEK_API_KEY", DEEPSEEK_API_URL)
    if "gpt" in low or low.startswith(("o1", "o3", "o4")) or "codex" in low:
        return ("openai", "OPENAI_API_KEY", OPENAI_API_URL)
    return ("gemini", "GEMINI_API_KEY", f"{GEMINI_API_BASE}/{clean_model}:generateContent")


def _build_candidate_models(model: str, token: str = "") -> List[Tuple[str, str, str]]:
    """Builds deduplicated `(model_id, provider, api_key)` failover chain with available credentials."""
    primary_model = (model or DEFAULT_MODEL).strip()
    primary_provider, _, _ = resolve_provider_route(primary_model)
    env_gemini_override = os.environ.get("SYNAPSE_GEMINI_API_MODEL", "").strip()

    raw_order: List[str] = []
    if primary_provider == "gemini" and env_gemini_override:
        raw_order.append(env_gemini_override)
    raw_order.append(primary_model)
    raw_order.extend(GEMINI_API_FALLBACK_MODELS)
    raw_order.extend(CROSS_PROVIDER_FALLBACK_MODELS)

    seen: Set[str] = set()
    candidates: List[Tuple[str, str, str]] = []
    for cand_model in raw_order:
        if not cand_model or cand_model in seen:
            continue
        seen.add(cand_model)
        provider, env_var, _url = resolve_provider_route(cand_model)
        cand_key = (token if provider == primary_provider and token.strip() else "") or os.environ.get(env_var, "").strip()
        if cand_key:
            candidates.append((cand_model, provider, cand_key))
    return candidates


def load_hash_manifest(repo_root: Path) -> Dict[str, str]:
    """Loads website/i18n/.translation-hashes.json safely, returning {} on missing or invalid JSON."""
    manifest_path = repo_root / HASH_MANIFEST_REL
    if not manifest_path.is_file():
        return {}
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if isinstance(k, str) and isinstance(v, str)}


def save_hash_manifest(repo_root: Path, hashes: Dict[str, str]) -> Path:
    """Writes sorted UTF-8 No BOM translation hash manifest."""
    manifest_path = repo_root / HASH_MANIFEST_REL
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    ordered = {k: hashes[k] for k in sorted(hashes.keys())}
    manifest_path.write_text(
        json.dumps(ordered, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest_path


def _load_vi_json(repo_root: Path) -> Dict[str, Any]:
    vi_path = repo_root / VI_JSON_REL
    if not vi_path.is_file():
        return {"skill_summaries": {}, "adr_titles": {}}
    try:
        data = json.loads(vi_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"skill_summaries": {}, "adr_titles": {}}
    except (OSError, json.JSONDecodeError):
        return {"skill_summaries": {}, "adr_titles": {}}


def _save_vi_json(repo_root: Path, data: Dict[str, Any]) -> Path:
    vi_path = repo_root / VI_JSON_REL
    vi_path.parent.mkdir(parents=True, exist_ok=True)
    vi_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return vi_path


def _iter_source_entries(repo_root: Path) -> List[Tuple[str, str, Path, Path]]:
    """Enumerates canonical (kind, item_id, source_file, target_vi_file) entries."""
    entries: List[Tuple[str, str, Path, Path]] = []

    index_path = repo_root / "skills_index.json"
    if index_path.is_file():
        try:
            idx_data = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            idx_data = {}
        raw_skills = idx_data.get("skills", []) if isinstance(idx_data, dict) else []
        if isinstance(raw_skills, list):
            for item in raw_skills:
                if not isinstance(item, dict) or not item.get("id") or not item.get("path"):
                    continue
                skill_id = str(item["id"]).strip()
                src = repo_root / str(item["path"])
                if skill_id and src.is_file():
                    tgt = repo_root / "website" / "i18n" / "skills-vi" / f"{skill_id}.md"
                    entries.append(("skill", skill_id, src, tgt))

    adr_dir = repo_root / "docs" / "adr"
    if adr_dir.is_dir():
        for adr_src in sorted(adr_dir.glob("ADR-*.md")):
            stem = adr_src.stem
            tgt = repo_root / "website" / "i18n" / "adrs-vi" / f"{stem}.md"
            entries.append(("adr", stem, adr_src, tgt))

    return entries


def build_baseline_hashes(repo_root: Path) -> Dict[str, str]:
    """Computes baseline SHA-256 hashes for all entries that already have non-empty VI translations."""
    vi_data = _load_vi_json(repo_root)
    skill_summaries = vi_data.get("skill_summaries", {}) if isinstance(vi_data.get("skill_summaries"), dict) else {}
    adr_titles = vi_data.get("adr_titles", {}) if isinstance(vi_data.get("adr_titles"), dict) else {}
    hashes: Dict[str, str] = {}

    for kind, item_id, src, tgt in _iter_source_entries(repo_root):
        if not tgt.is_file() or not tgt.read_text(encoding="utf-8", errors="replace").strip():
            continue
        meta_map = skill_summaries if kind == "skill" else adr_titles
        if not str(meta_map.get(item_id, "")).strip():
            continue
        raw_source = src.read_text(encoding="utf-8", errors="replace")
        hashes[f"{kind}:{item_id}"] = _sha256_text(_canonical_source_text(kind, raw_source))
    return hashes


def detect_stale_translations(repo_root: Path) -> List[TranslationItemDTO]:
    """Identifies missing or source-changed skills and ADRs needing Vietnamese sync."""
    hashes = load_hash_manifest(repo_root)
    vi_data = _load_vi_json(repo_root)
    skill_summaries = vi_data.get("skill_summaries", {}) if isinstance(vi_data.get("skill_summaries"), dict) else {}
    adr_titles = vi_data.get("adr_titles", {}) if isinstance(vi_data.get("adr_titles"), dict) else {}
    stale: List[TranslationItemDTO] = []

    for kind, item_id, src, tgt in _iter_source_entries(repo_root):
        raw_source = src.read_text(encoding="utf-8", errors="replace")
        src_sha = _sha256_text(_canonical_source_text(kind, raw_source))
        meta_map = skill_summaries if kind == "skill" else adr_titles
        has_target = tgt.is_file() and bool(tgt.read_text(encoding="utf-8", errors="replace").strip())
        has_meta = bool(str(meta_map.get(item_id, "")).strip())
        recorded_sha = hashes.get(f"{kind}:{item_id}")

        reason = ""
        if not has_target:
            reason = "missing_translation"
        elif not has_meta:
            reason = "missing_summary"
        elif recorded_sha != src_sha:
            reason = "source_changed"

        if reason:
            stale.append(
                TranslationItemDTO(
                    kind=kind,
                    item_id=item_id,
                    source_path=src.relative_to(repo_root).as_posix(),
                    target_path=tgt.relative_to(repo_root).as_posix(),
                    source_sha256=src_sha,
                    reason=reason,
                )
            )
    return stale


def _unwrap_outer_fence(text: str) -> str:
    """Removes a single enclosing ```markdown ... ``` wrapper if emitted by an LLM."""
    stripped = text.strip()
    m = re.match(r"^```(?:markdown|md)?\s*\n(.*)\n```\s*$", stripped, flags=re.DOTALL)
    return m.group(1).strip() if m else stripped


def _parse_translation_response(raw_response: str) -> Tuple[str, str]:
    """Parses strict `SUMMARY: ... \\n---BODY---\\n...` translation output, failing closed on bad payloads."""
    cleaned = _unwrap_outer_fence(raw_response)
    if BODY_SEPARATOR not in cleaned:
        raise ValueError(f"Translation output missing required '{BODY_SEPARATOR}' separator.")
    header_part, body_part = cleaned.split(BODY_SEPARATOR, 1)
    summary = ""
    for line in header_part.splitlines():
        s_line = line.strip()
        if s_line.upper().startswith("SUMMARY:"):
            summary = s_line.split(":", 1)[1].strip()
            break
    body = body_part.strip()
    if not summary:
        raise ValueError("Translation output missing non-empty 'SUMMARY:' line.")
    if not body:
        raise ValueError("Translation output contains empty Markdown body.")
    return summary, body + "\n"


def _post_json_https(
    endpoint: str,
    headers: Dict[str, str],
    payload: Dict[str, Any],
    *,
    timeout: float = 90.0,
) -> Dict[str, Any]:
    """Sends a strict-HTTPS JSON POST request and validates a JSON object response."""
    if not endpoint.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS inference endpoint: {endpoint}")

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # validated scheme outbound HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
            raw_text = resp.read().decode("utf-8", errors="replace")
            status = getattr(resp, "status", 200)
            resp_headers = getattr(resp, "headers", None)
            content_type = (
                resp_headers.get("Content-Type", "")
                if resp_headers is not None and hasattr(resp_headers, "get")
                else ""
            )
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:400]
        raise _InferenceHTTPError(int(exc.code), f"Inference API HTTP {exc.code}: {err_body}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Inference API network error: {exc}") from exc

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        preview = raw_text.strip()[:120]
        raise ValueError(
            f"Inference endpoint returned non-JSON response (HTTP {status}, content-type={content_type!r}): {preview!r}"
        ) from exc

    if not isinstance(data, dict):
        raise ValueError("Inference response payload must be a JSON object.")
    return data


def call_gemini_api(
    prompt_system: str,
    prompt_user: str,
    api_key: str,
    model: str = DEFAULT_MODEL,
    timeout: float = 90.0,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> str:
    """Invokes Google Gemini `generateContent` REST API over HTTPS using `x-goog-api-key`."""
    if not api_key.strip():
        raise ValueError("Missing GEMINI_API_KEY for Gemini translation inference.")

    endpoint = f"{GEMINI_API_BASE}/{model.strip()}:generateContent"
    headers = {
        "x-goog-api-key": api_key.strip(),
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Synapse-Hub-i18n-Sync",
    }
    payload: Dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": prompt_system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt_user}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": max_tokens},
    }
    data = _post_json_https(endpoint, headers, payload, timeout=timeout)
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("Gemini response missing 'candidates'.")
    first_cand = candidates[0] if isinstance(candidates[0], dict) else None
    content_obj = first_cand.get("content") if isinstance(first_cand, dict) else None
    parts = content_obj.get("parts") if isinstance(content_obj, dict) else None
    if not isinstance(parts, list) or not parts:
        raise ValueError("Gemini response missing 'content.parts'.")
    text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
    if not text.strip():
        raise ValueError("Gemini response returned empty content.")
    return text


def call_anthropic_api(
    prompt_system: str,
    prompt_user: str,
    api_key: str,
    model: str,
    timeout: float = 90.0,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> str:
    """Invokes Anthropic Messages API over HTTPS using `x-api-key`."""
    if not api_key.strip():
        raise ValueError("Missing ANTHROPIC_API_KEY for Anthropic translation inference.")

    headers = {
        "x-api-key": api_key.strip(),
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Synapse-Hub-i18n-Sync",
    }
    payload: Dict[str, Any] = {
        "model": model.strip(),
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "system": prompt_system,
        "messages": [{"role": "user", "content": prompt_user}],
    }
    data = _post_json_https(ANTHROPIC_API_URL, headers, payload, timeout=timeout)
    blocks = data.get("content")
    if not isinstance(blocks, list) or not blocks:
        raise ValueError("Anthropic response missing 'content' blocks.")
    text = "".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict))
    if not text.strip():
        raise ValueError("Anthropic response returned empty content.")
    return text


def call_openai_compatible(
    prompt_system: str,
    prompt_user: str,
    token: str,
    model: str = DEFAULT_MODEL,
    endpoint: str = OPENAI_API_URL,
    timeout: float = 90.0,
) -> str:
    """Invokes an explicit HTTPS OpenAI-compatible chat completions endpoint."""
    if not endpoint.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS inference endpoint: {endpoint}")
    if not token.strip():
        raise ValueError("Missing API token for OpenAI-compatible inference endpoint.")

    payload: Dict[str, Any] = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": prompt_system},
            {"role": "user", "content": prompt_user},
        ],
    }
    headers = {
        "Authorization": f"Bearer {token.strip()}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Synapse-Hub-i18n-Sync",
    }
    data = _post_json_https(endpoint, headers, payload, timeout=timeout)
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("Inference response missing 'choices'.")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Inference response returned empty content.")
    return content


def _invoke_single_provider_model(
    provider: str,
    model_id: str,
    api_key: str,
    prompt_system: str,
    prompt_user: str,
    *,
    timeout: float,
    max_tokens: int,
) -> str:
    if provider == "gemini":
        return call_gemini_api(
            prompt_system, prompt_user, api_key=api_key, model=model_id, timeout=timeout, max_tokens=max_tokens
        )
    if provider == "anthropic":
        return call_anthropic_api(
            prompt_system, prompt_user, api_key=api_key, model=model_id, timeout=timeout, max_tokens=max_tokens
        )
    _prov, _env, default_url = resolve_provider_route(model_id)
    return call_openai_compatible(
        prompt_system, prompt_user, token=api_key, model=model_id, endpoint=default_url, timeout=timeout
    )


def call_llm_with_failover(
    prompt_system: str,
    prompt_user: str,
    *,
    model: str = DEFAULT_MODEL,
    token: str = "",
    endpoint: str = DEFAULT_ENDPOINT,
    timeout: float = 90.0,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    min_interval_sec: float = DEFAULT_MIN_INTERVAL_SEC,
    exhausted_models: Optional[Set[str]] = None,
) -> Tuple[str, str]:
    """
    Calls LLM inference with automatic 404/429 model exhaustion, 500/502/503/504 failover,
    cross-provider fallback, and RPM pacing. Returns `(response_text, resolved_model_id)`.
    """
    clean_endpoint = (endpoint or "").strip()
    if clean_endpoint:
        effective_token = token or os.environ.get("OPENAI_API_KEY") or ""
        _pace_live_request(min_interval_sec)
        text = call_openai_compatible(
            prompt_system,
            prompt_user,
            token=effective_token,
            model=model,
            endpoint=clean_endpoint,
            timeout=timeout,
        )
        return text, model

    candidates = _build_candidate_models(model, token=token)
    if not candidates:
        raise ValueError(
            "Missing LLM provider credentials: set GEMINI_API_KEY (or ANTHROPIC_API_KEY / OPENAI_API_KEY / "
            "DEEPSEEK_API_KEY) or pass --token."
        )

    exhausted = exhausted_models if exhausted_models is not None else set()
    auth_failed_providers: Set[str] = set()
    last_exc: Optional[Exception] = None

    for cand_model, provider, api_key in candidates:
        if cand_model in exhausted or provider in auth_failed_providers:
            continue
        _pace_live_request(min_interval_sec)
        try:
            text = _invoke_single_provider_model(
                provider,
                cand_model,
                api_key,
                prompt_system,
                prompt_user,
                timeout=timeout,
                max_tokens=max_tokens,
            )
            return text, cand_model
        except _InferenceHTTPError as exc:
            last_exc = exc
            if exc.status_code in (401, 403):
                auth_failed_providers.add(provider)
                continue
            if exc.status_code in (404, 429):
                exhausted.add(cand_model)
                continue
            if exc.status_code in (500, 502, 503, 504):
                continue
            raise
        except (RuntimeError, ValueError) as exc:
            last_exc = exc
            continue

    if last_exc is not None:
        raise last_exc
    raise RuntimeError("All configured translation fallback models are exhausted.")


def call_llm_provider(
    prompt_system: str,
    prompt_user: str,
    *,
    model: str = DEFAULT_MODEL,
    token: str = "",
    endpoint: str = DEFAULT_ENDPOINT,
    timeout: float = 90.0,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    min_interval_sec: float = 0.0,
) -> str:
    """Convenience wrapper returning translated text via `call_llm_with_failover`."""
    text, _used_model = call_llm_with_failover(
        prompt_system,
        prompt_user,
        model=model,
        token=token,
        endpoint=endpoint,
        timeout=timeout,
        max_tokens=max_tokens,
        min_interval_sec=min_interval_sec,
    )
    return text


def _build_user_prompt(item: TranslationItemDTO, source_text: str) -> Tuple[str, str]:
    if item.kind == "skill":
        body = _strip_frontmatter_body(source_text)
        user_msg = (
            f"Skill ID: {item.item_id}\n"
            f"Source Path: {item.source_path}\n\n"
            f"English Specification:\n\n{body}"
        )
        return SYSTEM_PROMPT_SKILL, user_msg
    user_msg = (
        f"ADR Stem: {item.item_id}\n"
        f"Source Path: {item.source_path}\n\n"
        f"English ADR:\n\n{source_text}"
    )
    return SYSTEM_PROMPT_ADR, user_msg


def sync_translations(
    repo_root: str,
    *,
    token: str = "",
    model: str = DEFAULT_MODEL,
    endpoint: str = DEFAULT_ENDPOINT,
    max_items: int = 10,
    min_interval_sec: float = DEFAULT_MIN_INTERVAL_SEC,
    dry_run: bool = False,
    init_baseline: bool = False,
    translator: Optional[Callable[[str, str], str]] = None,
) -> TranslationSyncReportDTO:
    """Detects and translates stale/missing Vietnamese docs, updating hashes only on verified success."""
    root = Path(repo_root).resolve()
    if not root.is_dir():
        raise ValueError(f"Repository root does not exist: {repo_root}")

    if init_baseline:
        baseline = build_baseline_hashes(root)
        manifest_path = save_hash_manifest(root, baseline)
        return TranslationSyncReportDTO(
            pending_count=0,
            translated_count=0,
            skipped_count=len(baseline),
            failed_items=(),
            model=model,
            dry_run=False,
            updated_files=(manifest_path.relative_to(root).as_posix(),),
        )

    pending = detect_stale_translations(root)
    if dry_run or not pending:
        return TranslationSyncReportDTO(
            pending_count=len(pending),
            translated_count=0,
            skipped_count=len(pending) if dry_run else 0,
            failed_items=(),
            model=model,
            dry_run=dry_run,
            updated_files=(),
        )

    clean_endpoint = (endpoint or "").strip()
    exhausted_models: Set[str] = set()
    used_models: List[str] = []

    if translator is not None:
        call_fn: Callable[[str, str], Tuple[str, str]] = lambda sys_p, usr_p: (translator(sys_p, usr_p), model)
    elif clean_endpoint:
        effective_token = token or os.environ.get("OPENAI_API_KEY") or ""
        if not effective_token.strip():
            raise ValueError("Missing API token: set OPENAI_API_KEY or pass --token for custom --endpoint.")
        call_fn = lambda sys_p, usr_p: call_llm_with_failover(
            sys_p,
            usr_p,
            model=model,
            token=effective_token,
            endpoint=clean_endpoint,
            min_interval_sec=min_interval_sec,
            exhausted_models=exhausted_models,
        )
    else:
        if not _build_candidate_models(model, token=token):
            raise ValueError(
                "Missing LLM provider credentials: set GEMINI_API_KEY (or ANTHROPIC_API_KEY / OPENAI_API_KEY / "
                "DEEPSEEK_API_KEY) to translate stale entries."
            )
        call_fn = lambda sys_p, usr_p: call_llm_with_failover(
            sys_p,
            usr_p,
            model=model,
            token=token,
            min_interval_sec=min_interval_sec,
            exhausted_models=exhausted_models,
        )

    limit = max(1, int(max_items))
    batch = pending[:limit]
    skipped = max(0, len(pending) - len(batch))

    hashes = load_hash_manifest(root)
    vi_data = _load_vi_json(root)
    skill_summaries = vi_data.setdefault("skill_summaries", {})
    adr_titles = vi_data.setdefault("adr_titles", {})

    translated = 0
    failed: List[str] = []
    updated: List[str] = []

    for item in batch:
        src_text = (root / item.source_path).read_text(encoding="utf-8", errors="replace")
        sys_p, usr_p = _build_user_prompt(item, src_text)
        try:
            raw_out, active_model = call_fn(sys_p, usr_p)
            summary, vi_body = _parse_translation_response(raw_out)
        except (ValueError, RuntimeError) as exc:
            failed.append(f"{item.kind}:{item.item_id} ({exc})")
            continue

        if active_model not in used_models:
            used_models.append(active_model)

        tgt_path = root / item.target_path
        tgt_path.parent.mkdir(parents=True, exist_ok=True)
        tgt_path.write_text(vi_body, encoding="utf-8", newline="\n")
        if item.kind == "skill":
            skill_summaries[item.item_id] = summary
        else:
            adr_titles[item.item_id] = summary
        hashes[f"{item.kind}:{item.item_id}"] = item.source_sha256
        translated += 1
        updated.append(item.target_path)

    if translated > 0:
        vi_path = _save_vi_json(root, vi_data)
        hash_path = save_hash_manifest(root, hashes)
        updated.append(vi_path.relative_to(root).as_posix())
        updated.append(hash_path.relative_to(root).as_posix())

    return TranslationSyncReportDTO(
        pending_count=len(pending),
        translated_count=translated,
        skipped_count=skipped,
        failed_items=tuple(failed),
        model=model,
        dry_run=False,
        updated_files=tuple(sorted(set(updated))),
        models_used=tuple(used_models),
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Incremental Vietnamese i18n Auto-Translator with Multi-Model 404/429/503 Failover & RPM Pacing"
    )
    parser.add_argument("--repo-root", default=_REPO_ROOT, help="Repository root directory")
    parser.add_argument("--check", action="store_true", help="Exit 1 if any skill/ADR translation is stale or missing")
    parser.add_argument("--init-baseline", action="store_true", help="Record baseline SHA-256 hashes for existing VI docs")
    parser.add_argument("--dry-run", action="store_true", help="Report stale items without calling API or writing files")
    parser.add_argument(
        "--model",
        default=os.environ.get("SYNAPSE_I18N_MODEL", DEFAULT_MODEL),
        help="Primary LLM model ID (default: gemini-3.8-flash; auto-fails over across active Gemini & configured providers)",
    )
    parser.add_argument(
        "--endpoint",
        default=os.environ.get("SYNAPSE_I18N_ENDPOINT", DEFAULT_ENDPOINT),
        help="Optional custom HTTPS OpenAI-compatible inference URL",
    )
    parser.add_argument("--max-items", type=int, default=10, help="Maximum items to translate per run (rate-limit cap)")
    parser.add_argument(
        "--min-interval",
        type=float,
        default=float(os.environ.get("SYNAPSE_I18N_MIN_INTERVAL_SEC", str(DEFAULT_MIN_INTERVAL_SEC))),
        help="Minimum seconds between live LLM HTTP calls for Free-Tier RPM pacing (default: 13.0)",
    )
    parser.add_argument("--token", default="", help="Optional API key/token override")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit structured JSON output")
    args = parser.parse_args(argv)

    if args.check:
        root = Path(args.repo_root).resolve()
        stale = detect_stale_translations(root)
        payload = {
            "pending_count": len(stale),
            "failed_items": [],
            "stale_items": [asdict(item) for item in stale],
        }
        if args.as_json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(f"[VI I18N CHECK] pending={len(stale)}")
        return 1 if stale else 0

    report = sync_translations(
        args.repo_root,
        token=args.token,
        model=args.model,
        endpoint=args.endpoint,
        max_items=args.max_items,
        min_interval_sec=args.min_interval,
        dry_run=args.dry_run,
        init_baseline=args.init_baseline,
    )
    if args.as_json:
        print(json.dumps(asdict(report), indent=2, ensure_ascii=False))
    else:
        print(
            f"[VI I18N SYNC] pending={report.pending_count}, translated={report.translated_count}, "
            f"skipped={report.skipped_count}, failed={len(report.failed_items)} "
            f"(model={report.model}, used={','.join(report.models_used) or 'none'})"
        )
    return 1 if report.failed_items else 0


if __name__ == "__main__":
    raise SystemExit(main())

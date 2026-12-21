#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/core/token_estimator.py — Unified Polyglot BPE Token Estimator
-------------------------------------------------------------------
Provides deterministic, calibrated token counting across codebases, markdown rules,
and system prompts. Standardizes token estimation across rules_router, distill_log,
benchmark_swarm_context, and count_tokens.

Key Capabilities:
  1. High-accuracy fallback heuristic:
     - English / ASCII code: ~3.85 characters/token (calibrated against cl100k_base / o200k_base).
     - Non-ASCII / Vietnamese diacritics / Unicode: ~1.8 characters/token.
  2. Optional native BPE tokenization if tiktoken is available in runtime.
  3. Structured token breakdown (Rules, Catalog Metadata, Full Skill Bodies, System Prefix).
  4. Real dynamic baseline calculation enumerating 100% of skills & rules without static estimates.
"""
from __future__ import annotations

import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:
    pass


from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import glob
import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

# Attempt native BPE import if available
_TIKTOKEN_ENCODER = None
_TIKTOKEN_O200K_ENCODER = None
try:
    import tiktoken

    try:
        _TIKTOKEN_ENCODER = tiktoken.get_encoding("cl100k_base")
    except Exception:
        _TIKTOKEN_ENCODER = None
    try:
        _TIKTOKEN_O200K_ENCODER = tiktoken.get_encoding("o200k_base")
    except Exception:
        _TIKTOKEN_O200K_ENCODER = None
except ImportError:
    _TIKTOKEN_ENCODER = None
    _TIKTOKEN_O200K_ENCODER = None

from tools.core.provider_usage_adapter import get_repo_version_and_commit

# Cache mapping canonical manifest_path -> (mtime, parsed_manifest)
_SKILLS_MANIFEST_CACHE: Dict[str, Any] = {}


def clear_skills_manifest_cache() -> None:
    """Clears the in-memory skills manifest cache."""
    global _SKILLS_MANIFEST_CACHE
    _SKILLS_MANIFEST_CACHE.clear()


HEURISTIC_ERROR_BOUND_PCT = 15.0
CROSS_MODEL_BPE_ERROR_BOUND_PCT = 8.0

_O200K_MODEL_PREFIXES = ("o200k", "gpt-4o", "gpt-5", "gpt-6", "o1", "o3", "o4")
_NON_OPENAI_MODEL_PREFIXES = ("gemini", "claude", "deepseek", "qwen", "llama", "ollama", "vllm")


def _select_encoding_for_model(model_hint: str) -> Tuple[str, bool]:
    """Returns `(reference_encoding, is_cross_model_proxy)` for a given model hint."""
    hint = (model_hint or "cl100k").strip().lower()
    if any(hint.startswith(p) for p in _NON_OPENAI_MODEL_PREFIXES):
        return "cl100k_base", True
    if any(hint.startswith(p) for p in _O200K_MODEL_PREFIXES):
        return "o200k_base", False
    return "cl100k_base", False


def _get_encoder_for_encoding(ref_encoding: str) -> Any:
    """Resolves cached tiktoken encoder respecting `_TIKTOKEN_ENCODER` monkeypatches."""
    if _TIKTOKEN_ENCODER is None:
        return None
    if ref_encoding == "o200k_base" and _TIKTOKEN_O200K_ENCODER is not None:
        return _TIKTOKEN_O200K_ENCODER
    return _TIKTOKEN_ENCODER


@dataclass(frozen=True)
class TokenEstimateProvenanceDTO:
    """Typed token estimate paired with honest tokenizer exactness and error-bound metadata."""

    token_count: int
    engine: str
    encoding: str
    reference_encoding: str
    is_exact: bool
    exactness_label: str
    error_bound_pct: float
    model_hint: str
    fallback_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def get_estimator_info() -> Dict[str, Any]:
    """Returns active tokenizer engine metadata, exactness status, error bound, and encoding provenance."""
    pkg_version = None
    is_exact = _TIKTOKEN_ENCODER is not None
    if is_exact:
        try:
            pkg_version = getattr(tiktoken, "__version__", None)
        except Exception:
            pkg_version = None

    available_encodings: List[str] = []
    if _TIKTOKEN_ENCODER is not None:
        available_encodings.append("cl100k_base")
    if _TIKTOKEN_ENCODER is not None and _TIKTOKEN_O200K_ENCODER is not None:
        available_encodings.append("o200k_base")

    return {
        "engine": "cl100k_base" if is_exact else "heuristic_polyglot",
        "is_exact": is_exact,
        "encoding": "cl100k_base",
        "active_encoding": "cl100k_base" if is_exact else "heuristic_polyglot",
        "reference_encoding": "cl100k_base",
        "available_encodings": available_encodings,
        "exactness_label": "exact_bpe" if is_exact else "heuristic_fallback",
        "error_bound_pct": 0.0 if is_exact else HEURISTIC_ERROR_BOUND_PCT,
        "fallback_reason": None if is_exact else "tiktoken_unavailable",
        "package_version": pkg_version,
        "calibrated_ratios": {
            "ascii_chars_per_token": 3.85,
            "non_ascii_chars_per_token": 1.80,
        },
    }


def estimate_with_provenance(text: str, model_hint: str = "cl100k") -> TokenEstimateProvenanceDTO:
    """
    Counts or estimates tokens and returns full provenance without conflating fallback
    or cross-provider BPE proxy counts with native exact model tokenization.
    """
    ref_encoding, is_cross_model = _select_encoding_for_model(model_hint)
    encoder = _get_encoder_for_encoding(ref_encoding)
    tokens = count_tokens(text, model_hint=model_hint)

    if encoder is None:
        return TokenEstimateProvenanceDTO(
            token_count=tokens,
            engine="heuristic_polyglot",
            encoding="heuristic_polyglot",
            reference_encoding=ref_encoding,
            is_exact=False,
            exactness_label="heuristic_fallback",
            error_bound_pct=HEURISTIC_ERROR_BOUND_PCT,
            model_hint=model_hint,
            fallback_reason="tiktoken_unavailable",
        )

    actual_enc = ref_encoding if (ref_encoding == "o200k_base" and _TIKTOKEN_O200K_ENCODER is not None) else "cl100k_base"
    if is_cross_model:
        return TokenEstimateProvenanceDTO(
            token_count=tokens,
            engine=actual_enc,
            encoding=actual_enc,
            reference_encoding=actual_enc,
            is_exact=False,
            exactness_label="cross_model_bpe_proxy",
            error_bound_pct=CROSS_MODEL_BPE_ERROR_BOUND_PCT,
            model_hint=model_hint,
            fallback_reason="non_openai_model_bpe_proxy",
        )

    return TokenEstimateProvenanceDTO(
        token_count=tokens,
        engine=actual_enc,
        encoding=actual_enc,
        reference_encoding=actual_enc,
        is_exact=True,
        exactness_label="exact_bpe",
        error_bound_pct=0.0,
        model_hint=model_hint,
        fallback_reason=None,
    )


def build_provider_count_tokens_request(
    provider: str,
    model_id: str,
    text: str,
    system_prompt: str = "",
) -> Tuple[str, Dict[str, str], Dict[str, Any]]:
    """
    Builds stdlib HTTP `(url, headers, json_body)` for native provider token counting endpoints
    (Gemini `:countTokens` and Anthropic `/v1/messages/count_tokens`) without opening sockets.
    """
    prov = (provider or "").strip().lower()
    model = (model_id or "").strip()
    if not model:
        raise ValueError("model_id must be non-empty for provider count_tokens request.")
    headers: Dict[str, str] = {"Content-Type": "application/json"}

    if prov in ("gemini", "google"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:countTokens"
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if api_key:
            headers["x-goog-api-key"] = api_key
        body: Dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": text}]}],
        }
        if system_prompt:
            body["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        return url, headers, body

    if prov == "anthropic":
        url = "https://api.anthropic.com/v1/messages/count_tokens"
        api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if api_key:
            headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
        body = {
            "model": model,
            "messages": [{"role": "user", "content": text}],
        }
        if system_prompt:
            body["system"] = system_prompt
        return url, headers, body

    raise ValueError(f"Unsupported native count_tokens provider: {provider!r} (supported: gemini, anthropic)")


def count_tokens(text: str, model_hint: str = "cl100k") -> int:
    """
    Counts or estimates tokens for arbitrary polyglot text or code.
    Selects `o200k_base` for GPT-4o/o1/o3/GPT-5/GPT-6 model hints when tiktoken supports it,
    or `cl100k_base` otherwise; falls back to calibrated polyglot heuristic when tiktoken is absent.
    """
    if not text:
        return 0

    ref_encoding, _ = _select_encoding_for_model(model_hint)
    encoder = _get_encoder_for_encoding(ref_encoding)
    if encoder is not None:
        try:
            return len(encoder.encode(text, disallowed_special=()))
        except Exception as err:
            import sys
            sys.stderr.write(f"Warning: tiktoken encoding error, fallback to heuristic: {err}\n")

    # Heuristic calibrated against standard LLM subword tokenizers
    non_ascii_chars = len([c for c in text if ord(c) > 127])
    ascii_chars = len(text) - non_ascii_chars

    # Token density weights
    ascii_tokens = ascii_chars / 3.85
    unicode_tokens = non_ascii_chars / 1.80

    total_est = int(ascii_tokens + unicode_tokens)
    # Lower bound: words + punctuation count to prevent underestimation on short texts
    word_tokens = len(re.findall(r"\w+|[^\w\s]", text, re.UNICODE))

    return max(1, max(total_est, int(word_tokens * 1.05)))


def count_file_tokens(file_path: str) -> int:
    """Reads a file from disk and returns its exact/estimated token count."""
    if not os.path.isfile(file_path):
        return 0
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        return count_tokens(content)
    except OSError:
        return 0


def _get_skills_manifest(repo_root: str) -> Dict[str, Dict[str, Any]]:
    """
    Loads and caches skills_manifest.json mapping skill_id to metadata.
    Cache is keyed by the canonical realpath of the manifest file and validated
    against file mtime_ns, size, and content SHA-256 digest to guarantee that
    mutations are detected even if file modification time remains identical.
    """
    global _SKILLS_MANIFEST_CACHE
    manifest_path = os.path.realpath(os.path.join(repo_root, "skills_manifest.json"))

    if not os.path.isfile(manifest_path):
        _SKILLS_MANIFEST_CACHE.pop(manifest_path, None)
        return {}

    try:
        st = os.stat(manifest_path)
        current_mtime_ns = st.st_mtime_ns
        current_size = st.st_size
    except OSError:
        _SKILLS_MANIFEST_CACHE.pop(manifest_path, None)
        return {}

    try:
        with open(manifest_path, "rb") as f:
            raw_bytes = f.read()
        current_digest = hashlib.sha256(raw_bytes).digest()
    except OSError:
        _SKILLS_MANIFEST_CACHE.pop(manifest_path, None)
        return {}

    if manifest_path in _SKILLS_MANIFEST_CACHE:
        cached_entry = _SKILLS_MANIFEST_CACHE[manifest_path]
        if len(cached_entry) == 4:
            cached_mtime_ns, cached_size, cached_digest, cached_data = cached_entry
            if cached_digest == current_digest:
                return cached_data
        elif len(cached_entry) == 2:
            cached_mtime, cached_data = cached_entry
            if cached_mtime == st.st_mtime:
                return cached_data

    manifest_data: Dict[str, Dict[str, Any]] = {}
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
        for s in data.get("skills", []):
            sid = s.get("id")
            if sid:
                manifest_data[sid] = s
        _SKILLS_MANIFEST_CACHE[manifest_path] = (current_mtime_ns, current_size, current_digest, manifest_data)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as err:
        import sys
        sys.stderr.write(f"Warning: Failed to load manifest at {manifest_path}: {err}\n")
        _SKILLS_MANIFEST_CACHE.pop(manifest_path, None)

    return manifest_data


def serialize_skill_summary(skill_name: str, meta: Optional[Dict[str, Any]] = None) -> str:
    """Formats a concise catalog summary line for a skill."""
    if meta:
        name = meta.get("name", skill_name)
        domain = meta.get("domain", "")
        desc = meta.get("description") or meta.get("summary", "")
        domain_str = f" [{domain}]" if domain else ""
        return f"- {name} ({skill_name}){domain_str}: {desc}"
    return f"- {skill_name}: Enterprise QA Automation Skill"


def _rule_cost(repo_root: str, rules: List[str]) -> Tuple[int, int]:
    rules_dir = os.path.join(repo_root, ".agents", "rules")
    rule_tokens = 0
    rule_bytes = 0
    for r in rules:
        p = os.path.join(rules_dir, r)
        if not os.path.isfile(p):
            for sub in [
                os.path.join("playbooks", "standards", "coding-standards"),
                os.path.join("playbooks", "standards", "qa-process"),
                os.path.join("playbooks", "standards", "quality-gates"),
                os.path.join("playbooks", "standards", "context-ai"),
                os.path.join("playbooks", "automation", "cypress"),
                os.path.join("playbooks", "automation", "mobile"),
                os.path.join("playbooks", "automation", "playwright"),
                os.path.join("playbooks", "testing", "performance"),
                os.path.join("playbooks", "testing", "security-a11y"),
                os.path.join("playbooks", "testing", "api-contracts"),
                os.path.join("standards", "coding-standards"),
                os.path.join("standards", "qa-process"),
                os.path.join("standards", "quality-gates"),
                os.path.join("standards", "context-ai"),
                os.path.join("automation", "cypress"),
                os.path.join("automation", "mobile"),
                os.path.join("automation", "playwright"),
                os.path.join("testing", "performance"),
                os.path.join("testing", "security-a11y"),
                os.path.join("testing", "api-contracts"),
            ]:
                cand = os.path.join(repo_root, sub, r)
                if os.path.isfile(cand):
                    p = cand
                    break
        if os.path.isfile(p):
            rule_tokens += count_file_tokens(p)
            rule_bytes += os.path.getsize(p)
        else:
            rule_tokens += 500  # Default estimate for virtual rule
            rule_bytes += 2000

    return rule_tokens, rule_bytes


def calculate_hydration_payload(
    repo_root: str,
    rules: List[str],
    skills: List[str],
) -> Dict[str, Any]:
    """
    Computes precise dual-tier token metrics for a set of selected rules and skills:
      1. summary: Catalog metadata only (serialized name + domain + description).
      2. full: Complete SKILL.md body hydrated into context.
    """
    rule_tokens, rule_bytes = _rule_cost(repo_root, rules)
    skill_context: Dict[str, Dict[str, Any]] = {}
    skills_root = os.path.join(repo_root, ".agents", "skills")
    manifest = _get_skills_manifest(repo_root)

    catalog_lines = []
    full_skill_tokens = 0
    full_skill_bytes = 0

    # Locate each skill directory in .agents/skills or manifest path
    for skill_name in skills:
        meta = manifest.get(skill_name)
        catalog_lines.append(serialize_skill_summary(skill_name, meta))

        skill_file = _find_skill_file(skills_root, skill_name)
        if (not skill_file or not os.path.isfile(skill_file)) and meta and "path" in meta:
            cand = os.path.join(repo_root, meta["path"])
            if os.path.isfile(cand):
                skill_file = cand
        if skill_file and os.path.isfile(skill_file):
            tokens = count_file_tokens(skill_file)
            size = os.path.getsize(skill_file)
            source = "file"
        else:
            # Fallback average skill size if file missing
            tokens, size, source = 1200, 4500, "estimate"
        full_skill_tokens += tokens
        full_skill_bytes += size
        skill_context[skill_name] = {"body_tokens": tokens, "source": source}

    catalog_skill_tokens = count_tokens("\n".join(catalog_lines)) if catalog_lines else 0

    info = get_estimator_info()
    version, commit_sha = get_repo_version_and_commit(repo_root)
    input_str = f"rules:{','.join(sorted(rules))};skills:{','.join(sorted(skills))}"
    input_hash = hashlib.sha256(input_str.encode("utf-8")).hexdigest()
    now_iso = datetime.now(timezone.utc).isoformat()
    is_fallback = not info.get("is_exact", False)
    encoding = info.get("encoding", "cl100k_base")

    return {
        "measurement_kind": "static_estimate",
        "static_estimated_tokens": rule_tokens + full_skill_tokens,
        "commit_sha": commit_sha,
        "timestamp": now_iso,
        "input_hash": input_hash,
        "is_fallback": is_fallback,
        "encoding": encoding,
        "tokenizer_engine": info.get("engine", "heuristic_polyglot"),
        "provider_reported_input_tokens": None,
        "provider_reported_output_tokens": None,
        "provider_cached_tokens": None,
        "avoided_disk_bytes": 0,
        "rule_tokens": rule_tokens,
        "rule_bytes": rule_bytes,
        "skill_context": skill_context,
        "skill_catalog_tokens": catalog_skill_tokens,
        "skill_full_body_tokens": full_skill_tokens,
        "skill_full_bytes": full_skill_bytes,
        "total_summary_tokens": rule_tokens + catalog_skill_tokens,
        "total_hydrated_tokens": rule_tokens + full_skill_tokens,
        "total_hydrated_bytes": rule_bytes + full_skill_bytes,
    }


def get_full_unrouted_baseline(repo_root: str) -> Dict[str, Any]:
    """
    Enumerates and calculates actual token and byte counts for 100% of all rules in .agents/rules
    and 100% of all skills in .agents/skills.
    Guarantees zero static assumptions (replaces 53 * 1800 and 53 * 120 with exact file token counts).
    """
    rules_dir = os.path.join(repo_root, ".agents", "rules")
    skills_root = os.path.join(repo_root, ".agents", "skills")
    manifest = _get_skills_manifest(repo_root)

    # 1. Enumerate all rule files
    all_rule_files: List[str] = []
    if os.path.isdir(rules_dir):
        all_rule_files = sorted([f for f in os.listdir(rules_dir) if f.endswith(".md")])

    total_rule_tokens = 0
    total_rule_bytes = 0
    if len(all_rule_files) >= 14:
        for rf in all_rule_files:
            p = os.path.join(rules_dir, rf)
            total_rule_tokens += count_file_tokens(p)
            total_rule_bytes += os.path.getsize(p)
    else:
        rule_candidates = [
            os.path.join("standards", "coding-standards", "author-integrity-guard.md"),
            os.path.join("standards", "coding-standards", "communication-style.md"),
            os.path.join("standards", "coding-standards", "git-push-protocol.md"),
            os.path.join("standards", "context-ai", "context-engineering.md"),
            os.path.join("standards", "qa-process", "graphify.md"),
            os.path.join("standards", "qa-process", "lessons-learned.md"),
            os.path.join("standards", "qa-process", "skill-precedence.md"),
            os.path.join("standards", "quality-gates", "systematic-debugging.md"),
            os.path.join("automation", "cypress", "cypress_rules.md"),
            os.path.join("automation", "mobile", "mobile_appium_rules.md"),
            os.path.join("automation", "playwright", "mandatory-playwright-live.md"),
            os.path.join("testing", "performance", "performance_testing_rules.md"),
            os.path.join("testing", "security-a11y", "security_testing_rules.md"),
            os.path.join("testing", "api-contracts", "api_testing_rules.md"),
            os.path.join("testing", "manual", "manual_testing_rules.md"),
        ]
        all_rule_paths = []
        for p in rule_candidates:
            pb_path = os.path.join(repo_root, "playbooks", p)
            leg_path = os.path.join(repo_root, p)
            if os.path.isfile(pb_path):
                all_rule_paths.append(pb_path)
            elif os.path.isfile(leg_path):
                all_rule_paths.append(leg_path)
        all_rule_files = [os.path.basename(p) for p in all_rule_paths]
        total_rule_tokens = sum(count_file_tokens(p) for p in all_rule_paths)
        total_rule_bytes = sum(os.path.getsize(p) for p in all_rule_paths)

    # 2. Enumerate all SKILL.md files
    skill_files = sorted(glob.glob(os.path.join(skills_root, "*", "*", "SKILL.md")))
    if not skill_files and manifest:
        for sid, s in manifest.items():
            sp = os.path.join(repo_root, s.get("path", ""))
            if os.path.isfile(sp):
                skill_files.append(sp)

    total_skill_tokens = 0
    total_skill_bytes = 0
    all_skill_ids: List[str] = []

    for sf in skill_files:
        total_skill_tokens += count_file_tokens(sf)
        total_skill_bytes += os.path.getsize(sf)
        skill_id = os.path.basename(os.path.dirname(sf))
        all_skill_ids.append(skill_id)

    # 3. Dynamic Catalog Summary tokens across all skills
    catalog_lines = []
    for sid in all_skill_ids:
        meta = manifest.get(sid)
        catalog_lines.append(serialize_skill_summary(sid, meta))

    total_cat_tokens = count_tokens("\n".join(catalog_lines)) if catalog_lines else 0

    info = get_estimator_info()
    version, commit_sha = get_repo_version_and_commit(repo_root)
    input_str = f"rules:{','.join(sorted(all_rule_files))};skills:{','.join(sorted(all_skill_ids))}"
    input_hash = hashlib.sha256(input_str.encode("utf-8")).hexdigest()
    now_iso = datetime.now(timezone.utc).isoformat()
    is_fallback = not info.get("is_exact", False)
    encoding = info.get("encoding", "cl100k_base")

    return {
        "measurement_kind": "static_estimate",
        "static_estimated_tokens": total_rule_tokens + total_skill_tokens,
        "commit_sha": commit_sha,
        "timestamp": now_iso,
        "input_hash": input_hash,
        "is_fallback": is_fallback,
        "encoding": encoding,
        "tokenizer_engine": info.get("engine", "heuristic_polyglot"),
        "provider_reported_input_tokens": None,
        "provider_reported_output_tokens": None,
        "provider_cached_tokens": None,
        "avoided_disk_bytes": 0,
        "rule_count": len(all_rule_files),
        "rule_tokens": total_rule_tokens,
        "rule_bytes": total_rule_bytes,
        "skill_count": len(skill_files),
        "skill_full_body_tokens": total_skill_tokens,
        "skill_full_bytes": total_skill_bytes,
        "skill_catalog_tokens": total_cat_tokens,
        "total_summary_baseline": total_rule_tokens + total_cat_tokens,
        "total_full_baseline": total_rule_tokens + total_skill_tokens,
        "total_full_bytes": total_rule_bytes + total_skill_bytes,
        "all_rules": all_rule_files,
        "all_skills": all_skill_ids,
        "estimator_info": info,
    }


def _find_skill_file(skills_root: str, skill_name: str) -> Optional[str]:
    """Finds SKILL.md for a given skill name across tiered category folders."""
    if not os.path.isdir(skills_root):
        return None
    for root, dirs, files in os.walk(skills_root):
        if os.path.basename(root) == skill_name and "SKILL.md" in files:
            return os.path.join(root, "SKILL.md")
    return None

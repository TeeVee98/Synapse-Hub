# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Typed, frozen QA domain prompt packs separating practitioner guidance from measurement terms."""
from __future__ import annotations

from dataclasses import dataclass

from tools.harness import leak_tripwire

VALID_DOMAINS: tuple[str, ...] = (
    "web_pom",
    "api_contract",
    "flaky_triage",
    "manual_rbt",
    "security_dast",
)
CACHE_PREFIX_ANCHOR = "AGENTS.md §0-§1.1"
_VALID_DOMAIN_SET: frozenset[str] = frozenset(VALID_DOMAINS)


def _validate_ascii_text(field_name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"PromptPack field '{field_name}' must be a non-empty string")
    if not value.isascii():
        raise ValueError(f"PromptPack field '{field_name}' must use ASCII English text only")


def _validate_ascii_tuple(field_name: str, items: tuple[str, ...]) -> None:
    if not isinstance(items, tuple) or not items:
        raise ValueError(f"PromptPack field '{field_name}' must be a non-empty tuple")
    for idx, item in enumerate(items):
        _validate_ascii_text(f"{field_name}[{idx}]", item)


def _prompt_fields_for(
    role_guidance: str,
    invariant_rules: tuple[str, ...],
    domain_cues: tuple[str, ...],
    forbidden_actions: tuple[str, ...],
) -> dict[str, str]:
    return {
        "role_guidance": role_guidance,
        "invariant_rules": "\n".join(invariant_rules),
        "domain_cues": "\n".join(domain_cues),
        "forbidden_actions": "\n".join(forbidden_actions),
    }


def _scan_fields(fields: dict[str, str]) -> leak_tripwire.LeakVerdict:
    return leak_tripwire.is_clean_text(fields, check_prompt_terms=True)


def verify_cache_prefix_anchor(agents_text: str, anchor: str = CACHE_PREFIX_ANCHOR) -> bool:
    """Verify AGENTS.md preserves the immutable section 0-1.1 cache-prefix anchor."""
    if anchor != CACHE_PREFIX_ANCHOR or not isinstance(agents_text, str):
        return False
    return all(marker in agents_text for marker in ("## 0.", "## 1.", "## 1.1"))


@dataclass(frozen=True)
class PromptPack:
    """Immutable QA domain guidance validated against anti-leak and prefix-stability rules."""

    domain: str
    prompt_pack_id: str
    measurement_terms_clean: bool
    role_guidance: str
    invariant_rules: tuple[str, ...]
    domain_cues: tuple[str, ...]
    forbidden_actions: tuple[str, ...]
    cache_prefix_anchor: str = CACHE_PREFIX_ANCHOR

    def __post_init__(self) -> None:
        if self.domain not in _VALID_DOMAIN_SET:
            raise ValueError(f"Unknown QA domain: {self.domain}")
        if self.measurement_terms_clean is not True:
            raise ValueError("PromptPack measurement_terms_clean must be True")
        if self.cache_prefix_anchor != CACHE_PREFIX_ANCHOR:
            raise ValueError(f"PromptPack cache_prefix_anchor must equal {CACHE_PREFIX_ANCHOR}")
        _validate_ascii_text("prompt_pack_id", self.prompt_pack_id)
        _validate_ascii_text("role_guidance", self.role_guidance)
        _validate_ascii_tuple("invariant_rules", self.invariant_rules)
        _validate_ascii_tuple("domain_cues", self.domain_cues)
        _validate_ascii_tuple("forbidden_actions", self.forbidden_actions)
        verdict = _scan_fields(self.to_prompt_fields())
        if not verdict.clean:
            raise ValueError(f"PromptPack leak detected: {', '.join(verdict.hits)}")

    def to_prompt_fields(self) -> dict[str, str]:
        """Return proposer-visible prompt fields without measurement metadata."""
        return _prompt_fields_for(
            self.role_guidance,
            self.invariant_rules,
            self.domain_cues,
            self.forbidden_actions,
        )


def validate_prompt_pack(pack: PromptPack) -> leak_tripwire.LeakVerdict:
    """Re-verify prompt text fields of a PromptPack through leak_tripwire."""
    return _scan_fields(pack.to_prompt_fields())


def build_prompt_pack(
    *,
    domain: str,
    prompt_pack_id: str,
    role_guidance: str,
    invariant_rules: tuple[str, ...],
    domain_cues: tuple[str, ...],
    forbidden_actions: tuple[str, ...],
    cache_prefix_anchor: str = CACHE_PREFIX_ANCHOR,
) -> PromptPack:
    """Construct and validate a clean frozen PromptPack."""
    return PromptPack(
        domain=domain,
        prompt_pack_id=prompt_pack_id,
        measurement_terms_clean=True,
        role_guidance=role_guidance,
        invariant_rules=invariant_rules,
        domain_cues=domain_cues,
        forbidden_actions=forbidden_actions,
        cache_prefix_anchor=cache_prefix_anchor,
    )


PROMPT_PACKS: dict[str, PromptPack] = {
    "web_pom": build_prompt_pack(
        domain="web_pom",
        prompt_pack_id="qa.web_pom.v1",
        role_guidance="Keep browser selectors inside Page Object classes and assert visible user outcomes.",
        invariant_rules=(
            "Use web-first assertions and explicit event waits.",
            "Keep test specs free of raw CSS or XPath selectors.",
        ),
        domain_cues=("locator", "page_object", "wait_event", "hydration"),
        forbidden_actions=(
            "Insert fixed sleeps or arbitrary timeouts.",
            "Catch and silence assertion failures.",
        ),
    ),
    "api_contract": build_prompt_pack(
        domain="api_contract",
        prompt_pack_id="qa.api_contract.v1",
        role_guidance="Verify HTTP contracts, response schemas, and boundary payloads against declared specs.",
        invariant_rules=(
            "Validate status codes, required fields, and error envelopes.",
            "Isolate fixture entities with unique runtime identifiers and cleanup.",
        ),
        domain_cues=("openapi", "schema_drift", "status_code", "idempotency"),
        forbidden_actions=(
            "Relax required response fields to mask breaking changes.",
            "Embed static credentials in request fixtures.",
        ),
    ),
    "flaky_triage": build_prompt_pack(
        domain="flaky_triage",
        prompt_pack_id="qa.flaky_triage.v1",
        role_guidance="Isolate timing races, shared state leaks, and order-dependent test failures.",
        invariant_rules=(
            "Reproduce failures with deterministic clocks and isolated fixtures.",
            "Separate transient infrastructure noise from product defects.",
        ),
        domain_cues=("flake", "race_condition", "shared_state", "deterministic_clock"),
        forbidden_actions=(
            "Hide unstable checks behind unconditional retries or skips.",
            "Mask cleanup errors during teardown.",
        ),
    ),
    "manual_rbt": build_prompt_pack(
        domain="manual_rbt",
        prompt_pack_id="qa.manual_rbt.v1",
        role_guidance="Design atomic risk-based manual scenarios linked to explicit requirements and acceptance criteria.",
        invariant_rules=(
            "Keep one verifiable condition per manual test case.",
            "Cover positive, negative, boundary, and concurrency checks.",
        ),
        domain_cues=("requirement", "acceptance_criteria", "boundary", "traceability"),
        forbidden_actions=(
            "Write vague expected results that cannot be independently observed.",
            "Drop requirements without recording an explicit assumption or gap.",
        ),
    ),
    "security_dast": build_prompt_pack(
        domain="security_dast",
        prompt_pack_id="qa.security_dast.v1",
        role_guidance="Verify authentication boundaries, authorization isolation, headers, and input sanitization.",
        invariant_rules=(
            "Confirm untrusted inputs fail closed with minimal diagnostic leakage.",
            "Check object-level access controls across distinct user roles.",
        ),
        domain_cues=("authz", "idor", "header_policy", "sanitization"),
        forbidden_actions=(
            "Store real credentials inside repository fixtures.",
            "Disable security controls to make functional checks pass.",
        ),
    ),
}


def get_prompt_pack(domain: str) -> PromptPack:
    """Return the canonical PromptPack for a known QA domain."""
    if domain not in PROMPT_PACKS:
        raise ValueError(f"Unknown QA domain: {domain}")
    return PROMPT_PACKS[domain]


def list_prompt_packs() -> tuple[PromptPack, ...]:
    """Return all canonical domain prompt packs in declared domain order."""
    return tuple(PROMPT_PACKS[d] for d in VALID_DOMAINS)

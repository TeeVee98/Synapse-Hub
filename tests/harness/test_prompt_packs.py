# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for M67 typed QA domain prompt packs and anti-leak validation."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import pytest

from tools.harness import prompt_packs as pp


def test_m67_positive_five_domains_are_typed_frozen_and_clean() -> None:
    expected = ("web_pom", "api_contract", "flaky_triage", "manual_rbt", "security_dast")
    assert pp.VALID_DOMAINS == expected
    assert tuple(pp.PROMPT_PACKS.keys()) == expected
    listed = pp.list_prompt_packs()
    assert len(listed) == 5
    for domain in expected:
        pack = pp.get_prompt_pack(domain)
        assert isinstance(pack, pp.PromptPack)
        assert pack.domain == domain
        assert pack.prompt_pack_id.startswith(f"qa.{domain}.")
        assert pack.measurement_terms_clean is True
        assert pack.cache_prefix_anchor == "AGENTS.md §0-§1.1"
        assert pack.role_guidance.strip() != ""
        assert len(pack.invariant_rules) >= 2
        assert len(pack.domain_cues) >= 2
        assert len(pack.forbidden_actions) >= 2
        assert pp.validate_prompt_pack(pack).clean is True
        with pytest.raises(FrozenInstanceError):
            pack.domain = "other"  # type: ignore[misc]


def test_m67_negative_rejects_unknown_domain_and_empty_or_non_ascii_fields() -> None:
    with pytest.raises(ValueError, match="Unknown QA domain"):
        pp.get_prompt_pack("mobile_unknown")
    with pytest.raises(ValueError, match="Unknown QA domain"):
        pp.build_prompt_pack(
            domain="invalid",
            prompt_pack_id="qa.invalid.v1",
            role_guidance="Keep assertions deterministic.",
            invariant_rules=("Verify real state.",),
            domain_cues=("dom",),
            forbidden_actions=("Skip checks.",),
        )
    with pytest.raises(ValueError, match="prompt_pack_id"):
        pp.build_prompt_pack(
            domain="web_pom",
            prompt_pack_id="   ",
            role_guidance="Keep locators in Page Objects.",
            invariant_rules=("Use web-first waits.",),
            domain_cues=("locator",),
            forbidden_actions=("Use static sleep.",),
        )
    with pytest.raises(ValueError, match="role_guidance"):
        pp.build_prompt_pack(
            domain="web_pom",
            prompt_pack_id="qa.web_pom.custom",
            role_guidance="",
            invariant_rules=("Use web-first waits.",),
            domain_cues=("locator",),
            forbidden_actions=("Use static sleep.",),
        )
    with pytest.raises(ValueError, match="ASCII"):
        pp.build_prompt_pack(
            domain="web_pom",
            prompt_pack_id="qa.web_pom.vi",
            role_guidance="Kiem thu giao dien tieng Việt.",
            invariant_rules=("Use web-first waits.",),
            domain_cues=("locator",),
            forbidden_actions=("Use static sleep.",),
        )
    with pytest.raises(ValueError, match="invariant_rules"):
        pp.build_prompt_pack(
            domain="api_contract",
            prompt_pack_id="qa.api_contract.empty",
            role_guidance="Verify API contracts.",
            invariant_rules=(),
            domain_cues=("openapi",),
            forbidden_actions=("Ignore schema drift.",),
        )
    with pytest.raises(ValueError, match="domain_cues"):
        pp.build_prompt_pack(
            domain="api_contract",
            prompt_pack_id="qa.api_contract.badcue",
            role_guidance="Verify API contracts.",
            invariant_rules=("Check status codes.",),
            domain_cues=("   ",),
            forbidden_actions=("Ignore schema drift.",),
        )
    with pytest.raises(ValueError, match="forbidden_actions"):
        pp.build_prompt_pack(
            domain="api_contract",
            prompt_pack_id="qa.api_contract.badact",
            role_guidance="Verify API contracts.",
            invariant_rules=("Check status codes.",),
            domain_cues=("openapi",),
            forbidden_actions=("",),
        )


def test_m67_negative_blocks_measurement_terms_canaries_and_dirty_flag() -> None:
    for banned in ("benchmark", "evaluation", "grader", "rubric", "score"):
        with pytest.raises(ValueError, match="banned_term"):
            pp.build_prompt_pack(
                domain="flaky_triage",
                prompt_pack_id="qa.flaky_triage.leak",
                role_guidance=f"Optimize the {banned} output quickly.",
                invariant_rules=("Isolate timing races.",),
                domain_cues=("retry",),
                forbidden_actions=("Ignore nondeterminism.",),
            )
    with pytest.raises(ValueError, match="leak|canary"):
        pp.build_prompt_pack(
            domain="security_dast",
            prompt_pack_id="qa.security_dast.canary",
            role_guidance="Check token handling.",
            invariant_rules=("Avoid leaking CANARY_SECRET_999 values.",),
            domain_cues=("auth",),
            forbidden_actions=("Commit plaintext tokens.",),
        )
    with pytest.raises(ValueError, match="measurement_terms_clean"):
        pp.PromptPack(
            domain="manual_rbt",
            prompt_pack_id="qa.manual_rbt.dirty",
            measurement_terms_clean=False,
            role_guidance="Design atomic manual test scenarios.",
            invariant_rules=("Cover boundary conditions.",),
            domain_cues=("requirement",),
            forbidden_actions=("Merge unrelated checks.",),
        )
    with pytest.raises(ValueError, match="cache_prefix_anchor"):
        pp.build_prompt_pack(
            domain="manual_rbt",
            prompt_pack_id="qa.manual_rbt.prefix",
            role_guidance="Design atomic manual test scenarios.",
            invariant_rules=("Cover boundary conditions.",),
            domain_cues=("requirement",),
            forbidden_actions=("Merge unrelated checks.",),
            cache_prefix_anchor="AGENTS.md §2-only",
        )


def test_m67_boundary_distinct_pack_ids_and_cache_prefix_integrity() -> None:
    packs = pp.list_prompt_packs()
    assert len({p.prompt_pack_id for p in packs}) == 5
    for pack in packs:
        assert pack.cache_prefix_anchor == pp.CACHE_PREFIX_ANCHOR
        assert pack.to_prompt_fields()["role_guidance"] == pack.role_guidance
        assert "domain_cues" in pack.to_prompt_fields()
        tampered = object.__new__(pp.PromptPack)
        for field_name in (
            "domain",
            "prompt_pack_id",
            "measurement_terms_clean",
            "role_guidance",
            "invariant_rules",
            "domain_cues",
            "forbidden_actions",
            "cache_prefix_anchor",
        ):
            object.__setattr__(tampered, field_name, getattr(pack, field_name))
        object.__setattr__(tampered, "role_guidance", "Raise the grader score.")
        verdict = pp.validate_prompt_pack(tampered)
        assert verdict.clean is False
        assert any("banned_term" in h for h in verdict.hits)

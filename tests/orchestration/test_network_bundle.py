# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-51 unit tests for M80 bounded LessonCard schema and shared validator."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
import pytest

from tools.orchestration import network_bundle as nb
from tools.orchestration import network_policy as np_mod


def test_m80_tc51_canonical_card_roundtrip_and_projection() -> None:
    card = nb.LessonCard(
        schema=1,
        domain="web_pom",
        trigger="after_list_refresh",
        check="repeat_permission_check",
        expected="forbidden_action_stays_denied",
        support_band="multiple",
    )
    raw = nb.canonical_card_bytes(card)
    assert raw == b'{"check":"repeat_permission_check","domain":"web_pom","expected":"forbidden_action_stays_denied","schema":1,"support_band":"multiple","trigger":"after_list_refresh"}'
    dig = nb.card_digest(card)
    assert len(dig) == 64
    parsed = nb.parse_card_json_bytes(raw)
    assert parsed == card
    with pytest.raises(FrozenInstanceError):
        card.domain = "other"  # type: ignore[misc]

    pol = np_mod.resolve_sharing_policy({"mode": "community", "receive": True, "contribute": True, "provider": "github"})
    projected, reason = nb.project_lesson(
        "local-1",
        pol,
        local_lesson={
            "domain": "web_pom",
            "trigger": "after_list_refresh",
            "check": "repeat_permission_check",
            "expected": "forbidden_action_stays_denied",
            "support_band": "multiple",
        },
    )
    assert projected == card
    assert reason == "ok"

    # Unmapped observation stays local with explicit reason
    none_card, bad_reason = nb.project_lesson("local-2", pol, local_lesson={"domain": "web_pom", "trigger": "free_text"})
    assert none_card is None
    assert bad_reason == "unmapped_catalog_tuple"

    # Confounded lesson refused
    conf_card, conf_reason = nb.project_lesson("local-3", pol, local_lesson={"verdict": "confounded"})
    assert conf_card is None
    assert conf_reason == "confounded_not_exportable"


def test_m80_tc51_rejects_duplicate_keys_extra_nested_enums_size_and_100_markers() -> None:
    # Duplicate JSON key rejected
    dup = b'{"check":"repeat_permission_check","check":"repeat_permission_check","domain":"web_pom","expected":"forbidden_action_stays_denied","schema":1,"support_band":"multiple","trigger":"after_list_refresh"}'
    with pytest.raises(ValueError, match="duplicate"):
        nb.parse_card_json_bytes(dup)

    # Extra field rejected
    extra = json.dumps({
        "schema": 1, "domain": "web_pom", "trigger": "after_list_refresh",
        "check": "repeat_permission_check", "expected": "forbidden_action_stays_denied",
        "support_band": "single", "note": "raw prose",
    }).encode("utf-8")
    with pytest.raises(ValueError, match="fields"):
        nb.parse_card_json_bytes(extra)

    # Nested payload rejected
    nested = json.dumps({
        "schema": 1, "domain": "web_pom", "trigger": {"nested": "x"},
        "check": "repeat_permission_check", "expected": "forbidden_action_stays_denied",
        "support_band": "single",
    }).encode("utf-8")
    with pytest.raises(ValueError, match="nested|string"):
        nb.parse_card_json_bytes(nested)

    # Out-of-catalog enum rejected
    bad_enum = json.dumps({
        "schema": 1, "domain": "web_pom", "trigger": "raw_freeform_value",
        "check": "repeat_permission_check", "expected": "forbidden_action_stays_denied",
        "support_band": "single",
    }).encode("utf-8")
    with pytest.raises(ValueError, match="trigger"):
        nb.parse_card_json_bytes(bad_enum)

    # 4096 boundary passes validation length check (though fails JSON); 4097 bytes rejected immediately
    with pytest.raises(ValueError, match="4096"):
        nb.parse_card_json_bytes(b" " * 4097)
    with pytest.raises(ValueError, match="Invalid JSON"):
        nb.parse_card_json_bytes(b" " * 4096)

    # 100 synthetic sensitive markers rejected by shared protected-marker validator
    for idx in range(100):
        marker = f"CANARY_SECRET_{idx}"
        with pytest.raises(ValueError, match="protected"):
            nb.validate_no_protected_markers(f"payload with {marker}")
    assert nb.is_executable_or_hook_path("plugins/bad.ts") is True
    assert nb.is_executable_or_hook_path("tools/run.py") is True
    assert nb.is_executable_or_hook_path(".codex/hooks.json") is True
    assert nb.is_executable_or_hook_path("custom/ext.plugin.ts") is True
    assert nb.is_executable_or_hook_path("custom/ext.plugin.js") is True
    assert nb.is_executable_or_hook_path("C:/abs/file.md") is True
    assert nb.is_executable_or_hook_path("/abs/file.md") is True
    assert nb.is_executable_or_hook_path("bad\x00file.md") is True
    assert nb.is_executable_or_hook_path("AGENTS.md") is False
    assert nb.is_plugin_or_hook_path("plugins/readme.md") is False
    assert nb.is_plugin_or_hook_path("plugins/bad.ts") is True
    assert nb.is_plugin_or_hook_path("ext.plugin.js") is True
    with pytest.raises(ValueError, match="schema"):
        nb.LessonCard(True, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "single")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="schema"):
        nb.LessonCard(99, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "single")
    assert nb.validate_no_protected_markers("plain safe guidance") == "plain safe guidance"


def test_w4_09_positive_negative_boundary_cli_and_resilience_schema_and_project_lesson() -> None:
    """W4-09 (RC-072): Exact int schema, exact str fields, benign markers allowed, and strict project_lesson gating."""
    # Exact int schema rejects float 1.0
    with pytest.raises(ValueError, match="schema"):
        nb.LessonCard(1.0, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "single")  # type: ignore[arg-type]

    # Exact str rejects str subclass
    class _StrSub(str):
        pass

    with pytest.raises(ValueError, match="domain"):
        nb.LessonCard(1, _StrSub("web_pom"), "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "single")

    # Benign technical tokens allowed by validate_no_protected_markers
    assert nb.validate_no_protected_markers("HTTP 404 KEEP_BASE ISO_29119_PART3") == "HTTP 404 KEEP_BASE ISO_29119_PART3"

    pol_ok = np_mod.resolve_sharing_policy({"mode": "community", "receive": True, "contribute": True, "provider": "github"})
    pol_priv = np_mod.resolve_sharing_policy(None)
    pol_ro = np_mod.resolve_sharing_policy({"mode": "community", "receive": True, "contribute": False, "provider": "github"})
    valid_local = {
        "domain": "web_pom",
        "trigger": "after_list_refresh",
        "check": "repeat_permission_check",
        "expected": "forbidden_action_stays_denied",
        "support_band": "multiple",
        "verdict": "helped",
        "verified": True,
        "verifier_backed": True,
        "quarantined": False,
        "verification_status": "verified",
    }

    # Positive
    card, reason = nb.project_lesson("local-ok-1", pol_ok, local_lesson=valid_local)
    assert card is not None and reason == "ok"

    # Negative/Boundary rejections
    assert nb.project_lesson("   ", pol_ok, local_lesson=valid_local)[0] is None
    assert nb.project_lesson("CANARY_SECRET_1", pol_ok, local_lesson=valid_local)[1] == "protected_marker_in_ref"
    assert nb.project_lesson("local-ok-1", pol_priv, local_lesson=valid_local)[1] == "policy_contribute_disabled"
    assert nb.project_lesson("local-ok-1", pol_ro, local_lesson=valid_local)[1] == "policy_contribute_disabled"
    assert nb.project_lesson("local-ok-1", pol_ok, local_lesson={**valid_local, "verdict": "hurt"})[1] == "verdict_not_exportable"
    assert nb.project_lesson("local-ok-1", pol_ok, local_lesson={**valid_local, "verdict": "no observed effect"})[1] == "verdict_not_exportable"
    assert nb.project_lesson("local-ok-1", pol_ok, local_lesson={**valid_local, "verified": False})[1] == "not_verifier_backed"
    assert nb.project_lesson("local-ok-1", pol_ok, local_lesson={**valid_local, "verifier_backed": False})[1] == "not_verifier_backed"
    assert nb.project_lesson("local-ok-1", pol_ok, local_lesson={**valid_local, "quarantined": True})[1] == "quarantined_or_unverified"
    assert nb.project_lesson("local-ok-1", pol_ok, local_lesson={**valid_local, "verification_status": "unverified"})[1] == "quarantined_or_unverified"


def test_w5_03b_path_guards_kill_network_bundle_survivors() -> None:
    """W5-03b (RC-076): Kill surviving mutants on _normalize_rel, hook checks, and non-string executable paths."""
    assert nb.is_executable_or_hook_path(123) is False  # type: ignore[arg-type]
    assert nb.is_executable_or_hook_path("   ") is False
    assert nb.is_executable_or_hook_path("a/../b.md") is True
    assert nb.is_executable_or_hook_path("a/./b.md") is True
    assert nb.is_executable_or_hook_path("sub/hooks.json") is True
    assert nb.is_plugin_or_hook_path("sub/hooks.json") is True
    assert nb.is_plugin_or_hook_path(".codex/hooks.json") is True
    with pytest.raises(ValueError, match="empty"):
        nb._normalize_rel(123)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="empty"):
        nb._normalize_rel("   ")
    with pytest.raises(ValueError, match="traversal"):
        nb._normalize_rel("a/../b.md")


def test_m43_positive_repeatable_lesson_extraction_and_stable_preview() -> None:
    """M43 positive: reviewed repeatable entries yield stripped LessonPreview with stable identity."""
    from tools.orchestration import qa_knowledge as qk

    pol = np_mod.resolve_sharing_policy(
        {"mode": "community", "receive": True, "contribute": True, "provider": "github"}
    )
    view = qk.KnowledgeView(
        scope="project",
        version=1,
        lessons=1,
        withdrawn=0,
        project="acme-private-proj",
        entries=(
            {
                "entry_id": "ent-1",
                "source_event_id": "ev-1",
                "status": "active",
                "support_count": 2,
                "conflict_ids": (),
                "verified": True,
                "verifier_backed": True,
                "summary": {
                    "domain": "web_pom",
                    "trigger": "after_list_refresh",
                    "check": "repeat_permission_check",
                    "expected": "forbidden_action_stays_denied",
                    "support_band": "multiple",
                    "verdict": "helped",
                    "raw_payload": "must-be-stripped",
                    "selector": "#secret-btn",
                    "client_name": "Acme Corp",
                },
            },
        ),
    )
    candidates = qk.extract_repeatable_lesson_candidates(view, min_occurrences=2)
    assert len(candidates) == 1
    cand = candidates[0]
    assert cand["domain"] == "web_pom"
    assert cand["support_band"] == "multiple"
    assert cand["verdict"] == "helped"
    assert cand["verified"] is True
    assert cand["verifier_backed"] is True
    assert cand["quarantined"] is False
    assert cand["verification_status"] == "verified"
    assert len(cand["local_trace_digest"]) == 64
    import hashlib

    expected_seed = json.dumps(
        {
            "domain": "web_pom",
            "entry_id": "ent-1",
            "project": "acme-private-proj",
            "source_event_id": "ev-1",
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    assert cand["local_trace_digest"] == hashlib.sha256(expected_seed).hexdigest()
    assert "acme-private-proj" not in json.dumps(cand)
    assert "raw_payload" not in cand
    assert "selector" not in cand
    assert "client_name" not in cand

    p1 = nb.prepare_lesson_preview(candidates, pol, candidate_sha="sha-43", evidence_digest="a" * 64)
    p2 = nb.prepare_lesson_preview(candidates, pol, candidate_sha="sha-43", evidence_digest="a" * 64)
    assert isinstance(p1, nb.LessonPreview)
    with pytest.raises(FrozenInstanceError):
        p1.status = "tampered"  # type: ignore[misc]
    assert p1.status == "preview_ready"
    assert p1.candidate_sha == "sha-43"
    assert p1.evidence_digest == "a" * 64
    assert p1.suppressed == 0
    assert len(p1.cards) == 1
    assert p1.cards == p2.cards
    assert p1.traceability_digests == (cand["local_trace_digest"],)
    assert p1.rejected_reasons == ()


def test_m43_negative_pii_credentials_prose_selectors_and_executables_refused() -> None:
    """M43 negative: synthetic PII, credentials, free prose, selectors, and executables are suppressed."""
    pol = np_mod.resolve_sharing_policy(
        {"mode": "community", "receive": True, "contribute": True, "provider": "github"}
    )
    base = {
        "domain": "web_pom",
        "trigger": "after_list_refresh",
        "check": "repeat_permission_check",
        "expected": "forbidden_action_stays_denied",
        "support_band": "multiple",
        "verdict": "helped",
        "verified": True,
        "verifier_backed": True,
        "quarantined": False,
        "verification_status": "verified",
        "local_trace_digest": "1" * 64,
    }
    unsafe_candidates = [
        {**base, "note": "user@example.com"},
        {**base, "note": "+84 912-345-6789"},
        {**base, "note": "CANARY_SECRET_TOKEN"},
        {**base, "note": "Bearer eyJhbGciOiJIUzI1NiJ9"},
        {**base, "note": "line1\nline2 free prose explanation"},
        {**base, "note": "button#checkout-submit"},
        {**base, "note": "//div[@id='main']"},
        {**base, "note": "data-testid=pay-btn"},
        {**base, "note": ".login-modal"},
        {**base, "path": "plugins/evil.py"},
        {**base, "source_path": ".codex/hooks.json"},
        {**base, "local_trace_digest": "not-a-hex-digest"},
        "not-a-mapping",
    ]
    preview = nb.prepare_lesson_preview(
        unsafe_candidates, pol, candidate_sha="sha-neg", evidence_digest="b" * 64
    )
    assert preview.status == "all_suppressed"
    assert preview.suppressed == len(unsafe_candidates)
    assert preview.cards == ()
    assert "selector_pii_or_prose" in preview.rejected_reasons
    assert "protected_marker_detected" in preview.rejected_reasons
    assert "executable_or_hook_path" in preview.rejected_reasons
    assert "invalid_trace_digest" in preview.rejected_reasons
    assert "invalid_candidate" in preview.rejected_reasons
    assert "user@example.com" not in json.dumps(preview.rejected_reasons)
    assert "CANARY_SECRET_TOKEN" not in json.dumps(preview.rejected_reasons)
    assert "evil.py" not in json.dumps(preview.rejected_reasons)


def test_m43_boundary_empty_single_occurrence_conflicted_and_disabled_policy() -> None:
    """M43 boundary: single-occurrence, conflicted, expired, withdrawn, empty, and private policy handled."""
    from tools.orchestration import qa_knowledge as qk

    view = qk.KnowledgeView(
        scope="project",
        version=1,
        lessons=4,
        withdrawn=1,
        project="proj-b",
        entries=(
            {"entry_id": "e1", "support_count": 1, "status": "active", "summary": {"domain": "web_pom"}},
            {"entry_id": "e2", "support_count": 3, "status": "active", "conflict_ids": ("c1",), "summary": {"domain": "web_pom"}},
            {"entry_id": "e3", "support_count": 3, "status": "withdrawn", "summary": {"domain": "web_pom"}},
            {"entry_id": "e4", "support_count": 3, "status": "active", "expired": True, "summary": {"domain": "web_pom"}},
            {"entry_id": "e4b", "support_count": 3, "status": "active", "withdrawn": True, "summary": {"domain": "web_pom"}},
            {"entry_id": "e5", "support_count": True, "status": "active", "summary": {"domain": "web_pom"}},
            {"entry_id": "e5b", "support_count": 0, "status": "active", "summary": {"domain": "web_pom"}},
            {"entry_id": "e6", "evidence_count": 2, "status": "active", "verified": False, "summary": {"domain": "web_pom"}},
            {"entry_id": "e7", "evidence_count": 2, "status": "reviewed", "summary": {
                "domain": "api_contract", "trigger": "on_schema_update",
                "check": "validate_error_envelope", "expected": "schema_contract_preserved",
            }},
        ),
    )
    cands = qk.extract_repeatable_lesson_candidates(view, min_occurrences=2)
    assert len(cands) == 1
    assert cands[0]["domain"] == "api_contract"
    assert cands[0]["support_band"] == "multiple"

    cands_min0 = qk.extract_repeatable_lesson_candidates(view, min_occurrences=0)
    assert len(cands_min0) == 2
    assert {c["domain"] for c in cands_min0} == {"web_pom", "api_contract"}
    assert all(c["support_band"] in ("single", "multiple") for c in cands_min0)
    assert all(
        c["local_trace_digest"]
        not in {
            __import__("hashlib").sha256(
                json.dumps(
                    {"domain": "web_pom", "entry_id": eid, "project": "proj-b", "source_event_id": ""},
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=True,
                ).encode("utf-8")
            ).hexdigest()
            for eid in ("e4", "e4b", "e5", "e5b")
        }
        for c in cands_min0
    )

    pol_priv = np_mod.resolve_sharing_policy(None)
    priv_prev = nb.prepare_lesson_preview(cands, pol_priv, candidate_sha="s", evidence_digest="c" * 64)
    assert priv_prev.status == "all_suppressed"
    assert priv_prev.suppressed == 1
    assert priv_prev.cards == ()
    assert "policy_contribute_disabled" in priv_prev.rejected_reasons

    pol_ok = np_mod.resolve_sharing_policy(
        {"mode": "community", "receive": True, "contribute": True, "provider": "github"}
    )
    empty_prev = nb.prepare_lesson_preview((), pol_ok, candidate_sha="s", evidence_digest="c" * 64)
    assert empty_prev.status == "empty"
    assert empty_prev.suppressed == 0
    assert empty_prev.cards == ()


def test_m43_resilience_dedup_and_local_trace_digest_isolation() -> None:
    """M43 resilience: duplicate candidates collapse deterministically to one card while preserving trace digests."""
    pol = np_mod.resolve_sharing_policy(
        {"mode": "community", "receive": True, "contribute": True, "provider": "github"}
    )
    c1 = {
        "domain": "flaky_triage",
        "trigger": "on_retry_transition",
        "check": "isolate_shared_fixture",
        "expected": "deterministic_pass_without_sleep",
        "support_band": "multiple",
        "verdict": "helped",
        "verified": True,
        "verifier_backed": True,
        "quarantined": False,
        "verification_status": "verified",
        "local_trace_digest": "a" * 64,
    }
    c2 = {**c1, "local_trace_digest": "b" * 64}
    c2_empty = {**c1, "local_trace_digest": ""}
    c3 = {**c1, "domain": "security_dast", "trigger": "on_auth_expiry", "check": "verify_boundary_payload", "expected": "boundary_rejected_cleanly", "local_trace_digest": "c" * 64}
    preview = nb.prepare_lesson_preview(
        [c3, c1, c2, c2_empty], pol, candidate_sha="sha-res", evidence_digest="d" * 64
    )
    assert preview.status == "preview_ready"
    assert len(preview.cards) == 2
    assert preview.suppressed == 0
    assert preview.traceability_digests == ("a" * 64, "b" * 64, "c" * 64)
    # Deterministic card ordering independent of input order
    preview_rev = nb.prepare_lesson_preview(
        [c2, c1, c3], pol, candidate_sha="sha-res", evidence_digest="d" * 64
    )
    assert preview.cards == preview_rev.cards

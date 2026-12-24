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

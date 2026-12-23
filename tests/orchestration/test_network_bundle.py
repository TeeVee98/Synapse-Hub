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

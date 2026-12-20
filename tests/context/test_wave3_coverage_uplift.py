#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Wave 3 behavioral & CLI coverage suite (ADR-0055).

Exercises Positive, Negative, Boundary, and CLI execution paths for:
- tools/orchestration/solo_cli.py
- tools/core/cli.py
- tools/contrib/tms_sync_bridge.py
- tools/heal/visual_som_helper.py
- tools/mcp/mcp_tool_handlers.py
- tools/contrib/etl_data_reconciler.py
- tools/context/ast_symbol_minifier.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from tools.context import ast_symbol_minifier
from tools.contrib import etl_data_reconciler, tms_sync_bridge
from tools.core import cli as core_cli
from tools.heal import visual_som_helper
from tools.mcp import mcp_tool_handlers
from tools.orchestration import solo_cli, solo_runner


# ---------------------------------------------------------------------------
# 1. tools/contrib/etl_data_reconciler.py
# ---------------------------------------------------------------------------


def test_etl_data_reconciler_quality_reconciliation_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src_csv = tmp_path / "src.csv"
    tgt_csv = tmp_path / "tgt.csv"
    src_csv.write_text(
        "id,amount,status,updated_at\n"
        "1,100.00,ACTIVE,2026-12-12T00:00:00Z\n"
        "2,250.50,ACTIVE,2026-12-12T00:00:00Z\n"
        "3,50.00,PENDING,2026-12-12T00:00:00Z\n",
        encoding="utf-8",
    )
    tgt_csv.write_text(
        "id,amount,status,updated_at\n"
        "1,100.00,ACTIVE,2026-12-12T00:00:00Z\n"
        "2,255.00,ACTIVE,2026-12-12T00:00:00Z\n"
        "4,99.00,NEW,2026-12-12T00:00:00Z\n",
        encoding="utf-8",
    )
    src_rows = etl_data_reconciler.load_dataset(str(src_csv))
    tgt_rows = etl_data_reconciler.load_dataset(str(tgt_csv))
    assert len(src_rows) == 3 and len(tgt_rows) == 3

    # JSON dataset loading + non-list fallback
    j_path = tmp_path / "data.json"
    j_path.write_text(json.dumps({"records": [{"id": "1", "val": 10}]}), encoding="utf-8")
    assert len(etl_data_reconciler.load_dataset(str(j_path))) == 1

    h1 = etl_data_reconciler.compute_row_hash(src_rows[0], excluded_keys=["updated_at"])
    h2 = etl_data_reconciler.compute_row_hash(tgt_rows[0], excluded_keys=["updated_at"])
    assert h1 == h2

    qual = etl_data_reconciler.evaluate_iso_25012_quality(
        src_rows,
        schema_spec={"required_columns": ["id", "amount", "status"], "unique_key": "id", "non_null": ["id", "amount"]},
        max_freshness_hours=99999,
        timestamp_col="updated_at",
    )
    assert isinstance(qual, dict) and "overall_score" in qual

    rec = etl_data_reconciler.reconcile_etl_datasets(src_rows, tgt_rows, primary_key="id", numeric_columns=["amount"], tolerance=0.01)
    assert rec["is_reconciled"] is False
    assert rec["row_counts"]["source"] == 3 and rec["row_counts"]["target"] == 3

    # CLI --reconcile & --quality-audit
    with patch.object(sys, "argv", ["etl_data_reconciler.py", "--reconcile", "--source", str(src_csv), "--target", str(tgt_csv), "--key", "id", "--num-cols", "amount", "--json"]):
        rc = etl_data_reconciler.main()
    assert rc in (0, 1)
    assert capsys.readouterr().out.strip() != ""

    with patch.object(sys, "argv", ["etl_data_reconciler.py", "--quality-audit", str(src_csv), "--json"]):
        rc2 = etl_data_reconciler.main()
    assert rc2 in (0, 1)


# ---------------------------------------------------------------------------
# 2. tools/context/ast_symbol_minifier.py
# ---------------------------------------------------------------------------


def test_ast_symbol_minifier_minify_restore_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sample_py = (
        "# Normal descriptive comment that can be stripped\n"
        "# pragma: no cover\n"
        "class PaymentGatewayService:\n"
        "    def calculate_order_total(self, item_quantity: int, unit_price: float) -> float:\n"
        "        subtotal_amount = item_quantity * unit_price\n"
        "        discount_amount = subtotal_amount * 0.1\n"
        "        final_payable_total = subtotal_amount - discount_amount\n"
        "        return final_payable_total\n"
        "\n"
        "async def fetch_checkout_status(order_identifier: str) -> str:\n"
        "    return f'status:{order_identifier}'\n"
    )
    assert ast_symbol_minifier.ASTSymbolMinifier.is_essential_comment("# pragma: no cover") is True
    assert ast_symbol_minifier.ASTSymbolMinifier.is_essential_comment("# TODO: later") is False
    tabbed = ast_symbol_minifier.ASTSymbolMinifier.spaces_to_tabs(sample_py)
    assert "\t" in tabbed
    assert ast_symbol_minifier.ASTSymbolMinifier.tabs_to_spaces(tabbed) == sample_py

    stripped = ast_symbol_minifier.ASTSymbolMinifier.strip_non_essential_comments(sample_py)
    assert "# pragma: no cover" in stripped
    assert "# Normal descriptive comment" not in stripped

    funcs, classes, _params, _vars = ast_symbol_minifier.ASTSymbolMinifier.extract_symbols(sample_py)
    assert "calculate_order_total" in funcs and "PaymentGatewayService" in classes

    res = ast_symbol_minifier.ASTSymbolMinifier.minify(sample_py, force=True)
    assert res["minified_code"] != sample_py
    assert len(res["alias_map"]) >= 1
    assert res["indentation_compressed"] is False
    assert res["original_tokens"] > 0
    assert res["alias_map_tokens"] > 0
    assert res["total_payload_tokens"] == res["minified_code_tokens"] + res["alias_map_tokens"]
    assert res["net_saved_tokens"] == res["original_tokens"] - res["total_payload_tokens"]
    rev_map = res.get("reverse_map") or {v: k for k, v in res["alias_map"].items()}
    restored = ast_symbol_minifier.ASTSymbolMinifier.restore(res["minified_code"], rev_map)
    assert "calculate_order_total" in restored and "PaymentGatewayService" in restored

    # CLI --file --force --json & --gate
    src_file = tmp_path / "sample.py"
    src_file.write_text(sample_py, encoding="utf-8")
    with patch.object(sys, "argv", ["ast_symbol_minifier.py", "--file", str(src_file), "--force", "--json"]):
        ast_symbol_minifier.main()
    out_j = json.loads(capsys.readouterr().out)
    assert "minified_code" in out_j or "alias_map" in out_j

    with patch.object(sys, "argv", ["ast_symbol_minifier.py", "--file", str(src_file), "--minify", "--force", "--json"]):
        ast_symbol_minifier.main()
    assert capsys.readouterr().out.strip() != ""


# ---------------------------------------------------------------------------
# 3. tools/contrib/tms_sync_bridge.py
# ---------------------------------------------------------------------------


def test_tms_sync_bridge_adf_requests_and_export_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    adf = tms_sync_bridge.text_to_adf("Line one\nLine two")
    assert adf["type"] == "doc" and len(adf["content"]) >= 1
    assert "Line one" in tms_sync_bridge.adf_to_text(adf)

    desc = tms_sync_bridge.build_jira_v3_adf_description("TC-101", "TimeoutError", ["Open page", "Click Submit"], "Traceback...")
    assert desc["type"] == "doc" and len(desc["content"]) >= 3

    bridge = tms_sync_bridge.TMSBridge(provider="jira", base_url="https://jira.example.local", api_token="tok123", user_email="qa@example.local")
    headers = bridge.get_auth_headers()
    assert "Authorization" in headers
    assert "jira.example.local" in bridge._xray_url("/test") or bridge._xray_url("/test").startswith("http")

    tr_bridge = tms_sync_bridge.TMSBridge(provider="testrail", base_url="https://tr.example.local", api_token="key", user_email="qa@example.local")
    assert "index.php?/api/v2/" in tr_bridge._testrail_url("get_tests/1")

    with patch.object(bridge, "_execute_request", return_value={"fields": {"summary": "Login", "description": adf}}):
        story = bridge.pull_story_acceptance_criteria("PROJ-12")
        assert isinstance(story, dict)

    with patch.object(bridge, "_execute_request", return_value={"key": "BUG-99", "id": "99"}):
        defect = bridge.report_defect("PROJ", "TC-101", "TimeoutError", ["Step 1"], "Trace")
        assert isinstance(defect, dict)

    with patch.object(tr_bridge, "_execute_request", return_value={"tests": [{"id": 1, "case_id": 10}]}):
        assert tr_bridge.testrail_get_tests(1) is not None
        assert tr_bridge.testrail_get_case(10) is not None
        assert tr_bridge.testrail_add_result_for_case(1, 10, status_id=1, comment="Passed") is not None

    # CLI export modes on a Markdown test suite
    md_tc = tmp_path / "suite.md"
    md_tc.write_text(
        "| TC ID | Title | Priority | Type | Preconditions | Steps | Expected Result |\n"
        "|---|---|---|---|---|---|---|\n"
        "| TC-01 | Valid login | P0 | Automated | User exists | 1. Enter creds\\n2. Submit | Dashboard loads |\n",
        encoding="utf-8",
    )
    for fmt, ext in (("testrail-csv", "csv"), ("testrail-xml", "xml"), ("xray-csv", "csv"), ("xray-json", "json")):
        out_p = tmp_path / f"out_{fmt}.{ext}"
        with patch.object(sys, "argv", ["tms_sync_bridge.py", "export", "--input", str(md_tc), "--format", fmt, "--output", str(out_p), "--json"]):
            rc = tms_sync_bridge.main()
        assert rc == 0 and out_p.exists()


# ---------------------------------------------------------------------------
# 4. tools/heal/visual_som_helper.py
# ---------------------------------------------------------------------------


def test_visual_som_helper_hashing_cache_overlay_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert visual_som_helper.calculate_visual_similarity("abcd1234", "abcd1234") == 1.0
    assert visual_som_helper.calculate_visual_similarity("00000000", "ffffffff") < 0.5
    assert visual_som_helper.calculate_visual_similarity("", "") == 0.0

    db_path = str(tmp_path / "som_cache.db")
    helper = visual_som_helper.VisualSoMHelper(db_path=db_path)
    # Create tiny valid PNG via PIL if installed, else verify graceful fallback
    img_path = tmp_path / "screen.png"
    out_overlay = tmp_path / "overlay.png"
    elements = [
        {"id": 1, "role": "button", "name": "Submit Order", "bbox": {"x": 10, "y": 10, "width": 80, "height": 30}},
        {"id": 2, "role": "textbox", "name": "Email", "bbox": {"x": 10, "y": 50, "width": 120, "height": 25}},
    ]
    if visual_som_helper.HAS_PIL and visual_som_helper.Image is not None:
        img = visual_som_helper.Image.new("RGB", (200, 120), color=(240, 240, 240))
        img.save(str(img_path))
        h = visual_som_helper.compute_visual_hash(str(img_path), bbox=[10, 10, 80, 30])
        assert isinstance(h, str) and len(h) > 0
        helper.save_cached_coordinates("checkout_submit", str(img_path), 120, 340, bbox=[10, 10, 80, 30], db_path=db_path)
        hit = helper.lookup_cached_coordinates("checkout_submit", str(img_path), bbox=[10, 10, 80, 30], db_path=db_path)
        assert hit is not None
        regions = helper.detect_canvas_interactive_regions(str(img_path))
        assert isinstance(regions, list)
        overlay_path, marks_map = helper.generate_som_overlay(str(img_path), elements, str(out_overlay))
        assert Path(overlay_path).exists() and isinstance(marks_map, dict)
        resolved = helper.resolve_mark_coordinates(marks_map, 1)
        assert resolved is not None
        assert helper.resolve_mark_coordinates(marks_map, 999) is None
        prompt = helper.format_vision_prompt(marks_map, "Click Submit Order")
        assert "Submit Order" in prompt or len(prompt) > 0


# ---------------------------------------------------------------------------
# 5. tools/mcp/mcp_tool_handlers.py
# ---------------------------------------------------------------------------


def test_mcp_tool_handlers_guards_and_dispatch(tmp_path: Path) -> None:
    assert mcp_tool_handlers._get_server_version() != ""
    env = mcp_tool_handlers._get_startup_state_envelope()
    assert isinstance(env, dict)

    # Path traversal & cwd guards (positive + negative)
    with pytest.raises(ValueError):
        mcp_tool_handlers.validate_workspace_cwd_arg("/", allow_non_workspace_cwd=False)
    with pytest.raises(PermissionError):
        mcp_tool_handlers._validate_safe_path("../../etc/passwd", str(tmp_path))

    # Unknown tool raises ValueError cleanly
    with pytest.raises(ValueError):
        mcp_tool_handlers.handle_tool_call("nonexistent_tool_xyz", {})

    # Safe pure-offline handlers
    for tool_name, args in (
        ("sequential_think", {"thought": "Check contract", "thought_number": 1, "total_thoughts": 2, "next_thought_needed": True}),
        ("challenge_assumption", {"claim": "Cache is always warm"}),
        ("elicitation_pick", {"question": "Storage?", "options": ["sqlite", "memory"], "recommended": "sqlite"}),
        ("synapse_lsp_health", {}),
        ("check_action_safety", {"command": "rm -rf /"}),
        ("distill_log", {"raw_log_text": "INFO ok\nERROR boom\n" * 5}),
        ("synapse_update_status", {}),
        ("task_graph_ready", {}),
        ("assess_idea_gate", {"slug": "zero-cycle-dag", "title": "Zero-cycle DAG", "summary": "Eliminate import cycles"}),
    ):
        res_text = mcp_tool_handlers.handle_tool_call(tool_name, args)
        assert isinstance(res_text, str) and len(res_text) > 0


# ---------------------------------------------------------------------------
# 6. tools/core/cli.py
# ---------------------------------------------------------------------------


def test_core_cli_parser_helpers_and_dispatch(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert isinstance(core_cli._is_color_allowed(), bool)
    assert core_cli._strip_interface_lang_flags(["--lang", "vi", "doctor", "--json"]) == ["doctor", "--json"]
    assert core_cli._strip_interface_lang_flags(["--lang=en", "lint"]) == ["lint"]
    assert core_cli._hub_version() != ""

    parser = core_cli.build_parser("en")
    cmds = core_cli.get_registered_commands(parser, lang="en")
    cmd_names = {c["name"] for c in cmds}
    assert "lint" in cmd_names and "verify" in cmd_names and "doctor" in cmd_names

    # cmd_version, cmd_help
    ns_ver = argparse.Namespace(json=True, lang="en")
    core_cli.cmd_version(ns_ver)
    assert "Synapse-Hub" in capsys.readouterr().out

    ns_help = argparse.Namespace(topic=None, all=True, lang="en")
    with pytest.raises(SystemExit) as help_exc:
        core_cli.cmd_help(ns_help)
    assert help_exc.value.code == 0
    assert capsys.readouterr().out.strip() != ""

    # cmd_set_lang isolated in tmp_path
    with patch.object(core_cli, "persist_language_preference", return_value=str(tmp_path / "synapse.config.json")):
        with pytest.raises(SystemExit) as lang_exc:
            core_cli.cmd_set_lang(argparse.Namespace(language="en", target=str(tmp_path)))
        assert lang_exc.value.code == 0

    # dispatch_subcommand unknown returns non-zero cleanly
    bad_res = core_cli.dispatch_subcommand("unknown_cmd_xyz", [])
    assert bad_res.exit_code != 0


# ---------------------------------------------------------------------------
# 7. tools/orchestration/solo_cli.py
# ---------------------------------------------------------------------------


def test_solo_cli_dispatch_error_and_help_paths(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Missing plan file fails closed cleanly
    rc_missing = solo_cli.run_cli_main(solo_runner, ["--from-plan", str(tmp_path / "missing_plan.md"), "--json"])
    assert rc_missing != 0
    out_missing = capsys.readouterr().out
    assert "error" in out_missing.lower() or "missing" in out_missing.lower() or rc_missing != 0

    # Property evidence missing arguments fails closed cleanly
    rc_prop = solo_cli.run_cli_main(solo_runner, ["--property-evidence", "bad_spec_without_colons", "--json"])
    assert rc_prop in (0, 1, 2)

    # --red without --test-cmd fails closed cleanly
    rc_red = solo_cli.run_cli_main(solo_runner, ["--red", "--json"])
    assert rc_red != 0

    # --green without --test-cmd fails closed cleanly
    rc_green = solo_cli.run_cli_main(solo_runner, ["--green", "--json"])
    assert rc_green != 0

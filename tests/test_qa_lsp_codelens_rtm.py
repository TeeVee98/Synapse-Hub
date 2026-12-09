#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-Scenario TDD suite for LSP 3.17 CodeLens & Bidirectional RTM Go-to-Definition."""

from __future__ import annotations

import dataclasses
import io
from pathlib import Path
from typing import Dict, List

import pytest

from tools.mcp.qa_lsp_server import (
    QALanguageServer,
    RtmLocationDTO,
    SymbolQualityBadgeDTO,
    WorkspaceRtmIndexDTO,
    build_lsp_code_lenses,
    build_workspace_rtm_index,
    encode_lsp_frame,
    extract_symbol_badges,
    read_lsp_frame,
    resolve_rtm_definitions,
)


def _create_rtm_workspace(tmp_path: Path) -> Dict[str, Path]:
    specs = tmp_path / "specs"
    tests = tmp_path / "tests"
    pages = tmp_path / "pages"
    specs.mkdir()
    tests.mkdir()
    pages.mkdir()

    spec_file = specs / "checkout.md"
    spec_file.write_text(
        "# Checkout Spec\n\n"
        "- REQ-014: User completes checkout with valid card.\n"
        "- AC-02: Receipt displays order ID.\n",
        encoding="utf-8",
    )

    page_file = pages / "CheckoutPage.ts"
    page_file.write_text(
        "// REQ-014\n"
        "export class CheckoutPage {\n"
        "  async submitOrder() { return true; }\n"
        "}\n",
        encoding="utf-8",
    )

    test_file = tests / "checkout.spec.ts"
    test_file.write_text(
        "import { test, expect } from '@playwright/test';\n"
        "// Covers REQ-014 and AC-02\n"
        "test('REQ-014 checkout flow', async ({ page }) => {\n"
        "  await expect(page.locator('#done')).toBeVisible();\n"
        "});\n",
        encoding="utf-8",
    )

    py_test_file = tests / "test_billing.py"
    py_test_file.write_text(
        "# AC-02\n"
        "def test_receipt_display():\n"
        "    assert 200 == 200\n",
        encoding="utf-8",
    )
    return {
        "spec": spec_file,
        "page": page_file,
        "test": test_file,
        "py_test": py_test_file,
    }


# ---------------------------------------------------------------------------
# 1. POSITIVE SCENARIOS
# ---------------------------------------------------------------------------


def test_lsp_codelens_rtm_positive_badges_and_bidirectional_jump(tmp_path: Path) -> None:
    files = _create_rtm_workspace(tmp_path)
    rtm_index = build_workspace_rtm_index(str(tmp_path))
    assert rtm_index.fingerprint != "empty"
    assert "REQ-014" in rtm_index.locations_by_req
    assert "AC-02" in rtm_index.locations_by_req

    roles_for_req14 = {loc.role for loc in rtm_index.locations_by_req["REQ-014"]}
    assert roles_for_req14 == {"spec", "page_object", "test"}

    # CodeLens generation with telemetry metrics
    test_text = files["test"].read_text(encoding="utf-8")
    metrics = {
        "REQ-014 checkout flow": {"mutation_score_pct": 95.0, "flakiness_rate_pct": 0.5},
    }
    badges = extract_symbol_badges(str(files["test"]), test_text, metrics)
    assert len(badges) == 1
    assert badges[0].symbol_name == "REQ-014 checkout flow"
    assert badges[0].line == 2
    assert badges[0].req_ids == ("REQ-014", "AC-02")
    assert badges[0].mutation_score_pct == 95.0
    assert badges[0].flakiness_rate_pct == 0.5

    lenses = build_lsp_code_lenses(files["test"].as_uri(), test_text, metrics)
    assert len(lenses) == 2
    commands = [lens["command"]["command"] for lens in lenses]
    assert commands == ["synapse.runFileImpact", "synapse.mutateSymbol"]
    assert "RTM: REQ-014, AC-02" in lenses[0]["command"]["title"]
    assert "Mut: 95.0%" in lenses[0]["command"]["title"]
    assert "Flake: 0.5%" in lenses[0]["command"]["title"]
    assert lenses[0]["range"]["start"]["line"] == 2

    # Python def test_ detection
    py_badges = extract_symbol_badges(str(files["py_test"]), files["py_test"].read_text(encoding="utf-8"), {})
    assert len(py_badges) == 1
    assert py_badges[0].symbol_name == "test_receipt_display"
    assert py_badges[0].req_ids == ("AC-02",)

    # Page Object class detection
    page_badges = extract_symbol_badges(str(files["page"]), files["page"].read_text(encoding="utf-8"), {})
    assert len(page_badges) == 1
    assert page_badges[0].symbol_name == "CheckoutPage"
    assert page_badges[0].req_ids == ("REQ-014",)

    # Bidirectional Go-to-Definition: test -> spec
    test_line = test_text.splitlines()[2]
    req_char = test_line.index("REQ-014") + 2
    to_spec = resolve_rtm_definitions(files["test"].as_uri(), test_text, 2, req_char, rtm_index)
    assert len(to_spec) == 1
    assert to_spec[0]["uri"] == files["spec"].as_uri()
    assert to_spec[0]["range"]["start"]["line"] == 2

    # Bidirectional Go-to-Definition: spec -> test & page_object
    spec_text = files["spec"].read_text(encoding="utf-8")
    spec_line = spec_text.splitlines()[2]
    spec_char = spec_line.index("REQ-014") + 1
    to_tests = resolve_rtm_definitions(files["spec"].as_uri(), spec_text, 2, spec_char, rtm_index)
    target_uris = {item["uri"] for item in to_tests}
    assert files["test"].as_uri() in target_uris
    assert files["page"].as_uri() in target_uris
    assert files["spec"].as_uri() not in target_uris


def test_lsp_codelens_rtm_positive_dto_immutability() -> None:
    loc = RtmLocationDTO("REQ-014", "file:///a.md", 1, 2, 9, "spec")
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(loc, "req_id", "REQ-999")

    badge = SymbolQualityBadgeDTO("test_a", 0, ("REQ-014",))
    assert badge.mutation_score_pct is None
    assert badge.flakiness_rate_pct is None
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(badge, "line", 5)

    idx = WorkspaceRtmIndexDTO("fp1", {"REQ-014": (loc,)})
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(idx, "fingerprint", "fp2")


# ---------------------------------------------------------------------------
# 2. NEGATIVE SCENARIOS
# ---------------------------------------------------------------------------


def test_lsp_codelens_rtm_negative_malformed_cursor_and_missing_uri(tmp_path: Path) -> None:
    files = _create_rtm_workspace(tmp_path)
    rtm_index = build_workspace_rtm_index(str(tmp_path))
    test_text = files["test"].read_text(encoding="utf-8")

    # Out-of-bounds line / negative line / out-of-bounds char / non-REQ cursor
    assert resolve_rtm_definitions(files["test"].as_uri(), test_text, -1, 0, rtm_index) == []
    assert resolve_rtm_definitions(files["test"].as_uri(), test_text, 999, 0, rtm_index) == []
    assert resolve_rtm_definitions(files["test"].as_uri(), test_text, 2, -1, rtm_index) == []
    assert resolve_rtm_definitions(files["test"].as_uri(), test_text, 2, 500, rtm_index) == []
    assert resolve_rtm_definitions(files["test"].as_uri(), test_text, 0, 2, rtm_index) == []

    # Unknown REQ ID not present in workspace index
    unknown_src = "// REQ-9999 unknown\n"
    assert resolve_rtm_definitions("file:///missing.ts", unknown_src, 0, 5, rtm_index) == []

    # Server handles malformed LSP params and non-existent URIs without crashing
    server = QALanguageServer(workspace_root=str(tmp_path))
    resp_cl, notifs_cl = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "textDocument/codeLens",
            "params": {"textDocument": {"uri": (tmp_path / "does_not_exist.ts").as_uri()}},
        }
    )
    assert resp_cl is not None and resp_cl["result"] == [] and notifs_cl == []

    resp_def, notifs_def = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "textDocument/definition",
            "params": {
                "textDocument": {"uri": (tmp_path / "does_not_exist.ts").as_uri()},
                "position": {"line": "bad", "character": None},
            },
        }
    )
    assert resp_def is not None and resp_def["result"] == [] and notifs_def == []

    # Missing workspace root returns empty index cleanly
    missing_idx = build_workspace_rtm_index(str(tmp_path / "no_such_dir"))
    assert missing_idx.fingerprint == "empty"
    assert missing_idx.locations_by_req == {}


# ---------------------------------------------------------------------------
# 3. BOUNDARY SCENARIOS
# ---------------------------------------------------------------------------


def test_lsp_codelens_rtm_boundary_empty_multi_req_and_max_files_cap(tmp_path: Path) -> None:
    # Empty document emits []
    assert extract_symbol_badges("tests/empty.spec.ts", "", {}) == []
    assert build_lsp_code_lenses("file:///tests/empty.spec.ts", "", {}) == []

    # Multi-REQ line selects the exact REQ under character offset
    specs = tmp_path / "specs"
    specs.mkdir()
    (specs / "multi.md").write_text(
        "REQ-001 item one\nAC-002 item two\nYC-003 item three\n",
        encoding="utf-8",
    )
    rtm_index = build_workspace_rtm_index(str(tmp_path))
    multi_line = "// REQ-001, AC-002, YC-003\n"
    uri = (tmp_path / "tests" / "multi.spec.ts").as_uri()

    for tag, expected_line in (("REQ-001", 0), ("AC-002", 1), ("YC-003", 2)):
        offset = multi_line.index(tag) + 2
        res = resolve_rtm_definitions(uri, multi_line, 0, offset, rtm_index)
        assert len(res) == 1
        assert res[0]["range"]["start"]["line"] == expected_line

    # max_files cap halts bounded workspace scan cleanly, skipping .hidden and node_modules
    bulk = tmp_path / "bulk"
    bulk.mkdir()
    (bulk / "node_modules").mkdir()
    (bulk / "node_modules" / "skip_nm.md").write_text("REQ-777\n", encoding="utf-8")
    (bulk / ".hidden_cache").mkdir()
    (bulk / ".hidden_cache" / "skip_dot.md").write_text("REQ-888\n", encoding="utf-8")
    (bulk / "src").mkdir()
    (bulk / "src" / "LoginPage.ts").write_text("// REQ-901\nexport class LoginPage {}\n", encoding="utf-8")
    full_bulk_index = build_workspace_rtm_index(str(bulk), max_files=50)
    assert "REQ-777" not in full_bulk_index.locations_by_req
    assert "REQ-888" not in full_bulk_index.locations_by_req
    assert full_bulk_index.locations_by_req["REQ-901"][0].role == "page_object"

    for i in range(6):
        (bulk / f"spec_{i:02d}.md").write_text(f"REQ-{100 + i}\n", encoding="utf-8")
    capped_index = build_workspace_rtm_index(str(bulk), max_files=2)
    assert len(capped_index.locations_by_req) == 2

    zero_cap = build_workspace_rtm_index(str(bulk), max_files=0)
    assert zero_cap.fingerprint == "empty"
    assert zero_cap.locations_by_req == {}


# ---------------------------------------------------------------------------
# 4. PROTOCOL & CACHE INVALIDATION RESILIENCE (JSON-RPC STDIO)
# ---------------------------------------------------------------------------


def test_lsp_codelens_rtm_cli_resilience_stdio_and_didsave_cache_invalidation(tmp_path: Path) -> None:
    files = _create_rtm_workspace(tmp_path)
    spec_uri = files["spec"].as_uri()
    test_uri = files["test"].as_uri()
    test_text = files["test"].read_text(encoding="utf-8")
    req_char = test_text.splitlines()[2].index("REQ-014") + 1

    # 1. Live server initialize advertises codeLensProvider & definitionProvider while keeping legacy caps
    server = QALanguageServer(workspace_root=str(tmp_path))
    init_resp, _ = server.handle_message(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"rootUri": tmp_path.as_uri()}}
    )
    assert init_resp is not None
    caps = init_resp["result"]["capabilities"]
    assert caps["textDocumentSync"] == 1
    assert caps["codeActionProvider"] is True
    assert caps["codeLensProvider"] == {"resolveProvider": False}
    assert caps["definitionProvider"] is True

    # 2. didOpen -> definition resolves REQ-014 at line 2 in checkout.md
    server.handle_message(
        {
            "jsonrpc": "2.0",
            "method": "textDocument/didOpen",
            "params": {"textDocument": {"uri": test_uri, "languageId": "typescript", "version": 1, "text": test_text}},
        }
    )
    def1, _ = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "textDocument/definition",
            "params": {"textDocument": {"uri": test_uri}, "position": {"line": 2, "character": req_char}},
        }
    )
    assert def1 is not None
    assert def1["result"][0]["uri"] == spec_uri
    assert def1["result"][0]["range"]["start"]["line"] == 2

    # 3. Modify spec file moving REQ-014 down to line 4, send didSave -> cache invalidates!
    updated_spec = "# Checkout Spec\n\nIntro line\nExtra context\n- REQ-014: Updated requirement.\n"
    files["spec"].write_text(updated_spec, encoding="utf-8")
    server.handle_message(
        {
            "jsonrpc": "2.0",
            "method": "textDocument/didSave",
            "params": {"textDocument": {"uri": spec_uri}, "text": updated_spec},
        }
    )
    def2, _ = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "textDocument/definition",
            "params": {"textDocument": {"uri": test_uri}, "position": {"line": 2, "character": req_char}},
        }
    )
    assert def2 is not None
    assert def2["result"][0]["uri"] == spec_uri
    assert def2["result"][0]["range"]["start"]["line"] == 4

    # 4. Full Content-Length framed JSON-RPC stdio round-trip
    stdio_requests: List[Dict[str, object]] = [
        {"jsonrpc": "2.0", "id": 100, "method": "initialize", "params": {"rootUri": tmp_path.as_uri()}},
        {
            "jsonrpc": "2.0",
            "method": "textDocument/didOpen",
            "params": {"textDocument": {"uri": test_uri, "languageId": "typescript", "version": 1, "text": test_text}},
        },
        {"jsonrpc": "2.0", "id": 101, "method": "textDocument/codeLens", "params": {"textDocument": {"uri": test_uri}}},
        {
            "jsonrpc": "2.0",
            "id": 102,
            "method": "textDocument/definition",
            "params": {"textDocument": {"uri": test_uri}, "position": {"line": 2, "character": req_char}},
        },
        {"jsonrpc": "2.0", "id": 103, "method": "shutdown", "params": {}},
        {"jsonrpc": "2.0", "method": "exit", "params": {}},
    ]
    in_buf = io.BytesIO(b"".join(encode_lsp_frame(msg) for msg in stdio_requests))
    out_buf = io.BytesIO()
    stdio_server = QALanguageServer(workspace_root=str(tmp_path))
    exit_code = stdio_server.serve_stdio(in_buf, out_buf)
    assert exit_code == 0

    out_buf.seek(0)
    responses: Dict[int, Dict[str, object]] = {}
    while True:
        msg, err = read_lsp_frame(out_buf)
        assert err is None
        if msg is None:
            break
        if "id" in msg and msg["id"] is not None:
            responses[int(msg["id"])] = msg

    assert len(responses[101]["result"]) == 2  # type: ignore[arg-type]
    assert responses[102]["result"][0]["range"]["start"]["line"] == 4  # type: ignore[index]
    assert responses[103]["result"] is None

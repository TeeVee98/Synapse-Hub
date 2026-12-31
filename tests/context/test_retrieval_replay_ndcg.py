# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario TDD suite for M10: Safe Meta-MCP Guard, Frozen nDCG@5 Replay Gate & Strict SHA256SUMS Verifier."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import inspect
import json
import os
from pathlib import Path
from typing import Iterable, List, Set, Tuple
from unittest.mock import MagicMock

from tools.api._openapi_parser import render_openapi_tag_sections
from tools.core.token_estimator import count_tokens
import tools.mcp.synapse_meta_mcp as mcp_mod
from tools.mcp.synapse_meta_mcp import SynapseMetaMCPServer


def _write_sums(release_dir: Path, names: Iterable[str], sums_path: Path) -> None:
    lines = []
    for name in names:
        digest = hashlib.sha256((release_dir / name).read_bytes()).hexdigest()
        lines.append(f"{digest}  {name}")
    sums_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _frozen_corpus_docs() -> List[Tuple[str, str]]:
    guide_md = (
        "# Circuit Breaker Guide\n\n"
        "The locator retry circuit breaker trips after two consecutive failures on the same selector.\n"
        "Use path-scoped rollback to leave unrelated files clean during remediation.\n"
    )
    adr_md = (
        "# ADR-0099 Epistemic Delete Safety\n\n"
        "Positive caller references and entry points strictly outrank absence caveats such as corpus staleness.\n"
        "Dynamic import boundaries using import_module prevent safe_to_delete verdicts.\n"
    )
    openapi_md = render_openapi_tag_sections(
        {
            "openapi": "3.0.0",
            "info": {"title": "Settlement Gateway", "version": "1.0.0"},
            "paths": {
                "/settlements/reconcile": {
                    "post": {
                        "tags": ["Settlement"],
                        "summary": "Reconcile payout batch ledger idempotency key",
                        "requestBody": {
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/ReconcileBatchRequest"}
                                }
                            }
                        },
                        "responses": {"202": {"description": "Accepted"}},
                    }
                }
            },
            "components": {"schemas": {"ReconcileBatchRequest": {"type": "object"}}},
        }
    )
    return [
        ("guide_circuit_breaker.md", guide_md),
        ("adr_epistemic_safety.md", adr_md),
        ("openapi_settlement.md", openapi_md),
    ]


def _frozen_queries() -> List[Tuple[List[str], Set[str]]]:
    return [
        (["locator retry circuit breaker"], {"guide_circuit_breaker.md"}),
        (["epistemic delete safety dynamic import_module"], {"adr_epistemic_safety.md"}),
        (["reconcile payout batch ledger idempotency"], {"openapi_settlement.md"}),
    ]


def test_m10_positive_ndcg_replay_gate_checksum_and_read_only_meta_mcp(tmp_path: Path) -> None:
    """Positive: frozen corpus hits nDCG@5>=0.95, valid SHA256SUMS passes, Meta-MCP read_only_default blocks mutations."""
    init_params = inspect.signature(SynapseMetaMCPServer.__init__).parameters
    assert "read_only_default" in init_params, "read_only_default parameter missing"
    assert init_params["read_only_default"].default is False
    for sym in ("RetrievalReplayReceiptDTO", "verify_release_sha256sums", "run_ndcg_replay_gate"):
        assert hasattr(mcp_mod, sym), f"{sym} missing in synapse_meta_mcp"
    assert hasattr(SynapseMetaMCPServer, "build_corrected_call_hint"), "build_corrected_call_hint missing"

    receipt = mcp_mod.run_ndcg_replay_gate(
        str(tmp_path / "replay.db"),
        _frozen_corpus_docs(),
        _frozen_queries(),
        min_ndcg=0.95,
    )
    assert receipt.corpus_name == "frozen"
    assert receipt.query_count == 3
    assert receipt.ndcg_at_5 >= 0.95
    assert receipt.mrr_at_5 >= 0.95
    assert receipt.recall_at_5 >= 0.90
    assert receipt.checksum_verified is True
    assert receipt.passed is True
    frozen_err: FrozenInstanceError | None = None
    try:
        receipt.passed = False  # type: ignore[misc]
    except FrozenInstanceError as exc:
        frozen_err = exc
    assert frozen_err is not None, "RetrievalReplayReceiptDTO must be frozen"

    # Valid SHA256SUMS bijection
    rel_dir = tmp_path / "release"
    rel_dir.mkdir()
    (rel_dir / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (rel_dir / "README.md").write_text("# Release\n", encoding="utf-8")
    sums_path = rel_dir / "SHA256SUMS"
    _write_sums(rel_dir, ("app.py", "README.md"), sums_path)
    assert mcp_mod.verify_release_sha256sums(str(rel_dir), str(sums_path)) is True

    # Meta-MCP read_only_default=True & schema footprint < 450 tokens
    schema_tokens = count_tokens(json.dumps(SynapseMetaMCPServer.TOOLS))
    assert schema_tokens < 450, f"Schema footprint too large: {schema_tokens}"

    srv = SynapseMetaMCPServer(repo_root=str(tmp_path), read_only_default=True)
    assert srv.read_only_default is True
    srv.engine.execute_tool = MagicMock(return_value={"status": "SUCCESS", "stdout": "done"})
    srv.engine.execute_batch = MagicMock(return_value={"status": "SUCCESS", "results": {}})

    blocked_resp = srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "execute_tool", "arguments": {"name": "verify_all", "args": {"mode": "hub"}}},
        }
    )
    assert blocked_resp is not None
    assert blocked_resp["result"]["isError"] is True
    payload = json.loads(blocked_resp["result"]["content"][0]["text"])
    assert payload["status"] == "BLOCKED"
    assert payload["read_only_enforced"] is True
    assert payload["corrected_call"] == {
        "tool": "execute_tool",
        "arguments": {"name": "verify_all", "args": {"mode": "hub"}, "allow_state_change": True},
    }
    srv.engine.execute_tool.assert_not_called()

    blocked_false = srv._execute_tool_call({"name": "verify_all", "args": {}, "allow_state_change": False})
    assert blocked_false["status"] == "BLOCKED"
    assert blocked_false["read_only_enforced"] is True

    blocked_batch = srv._execute_tool_call({"actions": [{"name": "verify_all", "args": {}}]})
    assert blocked_batch["status"] == "BLOCKED"
    assert blocked_batch["read_only_enforced"] is True
    assert blocked_batch["corrected_call"]["arguments"]["name"] == "execute_tool"
    assert blocked_batch["corrected_call"]["arguments"]["allow_state_change"] is True
    srv.engine.execute_batch.assert_not_called()

    allowed_resp = srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "execute_tool",
                "arguments": {"name": "verify_all", "args": {"mode": "hub"}, "allow_state_change": True},
            },
        }
    )
    assert allowed_resp is not None
    assert allowed_resp["result"]["isError"] is False
    srv.engine.execute_tool.assert_called_once()

    assert SynapseMetaMCPServer.build_corrected_call_hint("verify_all", {"args": {"mode": "hub"}}) == {
        "tool": "execute_tool",
        "arguments": {"args": {"mode": "hub"}, "name": "verify_all", "allow_state_change": True},
    }
    assert SynapseMetaMCPServer.build_corrected_call_hint("search_tools", {"query": "lint"}) == {
        "tool": "search_tools",
        "arguments": {"query": "lint"},
    }


def test_m10_negative_checksum_rejects_symlink_traversal_extra_and_mismatch(tmp_path: Path) -> None:
    """Negative: SHA256SUMS verifier rejects symlinks, path traversal, duplicates, extra files, malformed lines, and hash drift."""
    assert hasattr(mcp_mod, "verify_release_sha256sums"), "verify_release_sha256sums missing"
    rel_dir = tmp_path / "rel_bad"
    rel_dir.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    (rel_dir / "good.txt").write_text("hello", encoding="utf-8")
    sums_path = rel_dir / "SHA256SUMS"
    _write_sums(rel_dir, ("good.txt",), sums_path)

    (rel_dir / "extra.txt").write_text("sneaky", encoding="utf-8")
    assert mcp_mod.verify_release_sha256sums(str(rel_dir), str(sums_path)) is False
    (rel_dir / "extra.txt").unlink()

    link_p = rel_dir / "link.txt"
    os.symlink(str(outside), str(link_p))
    _write_sums(rel_dir, ("good.txt", "link.txt"), sums_path)
    assert mcp_mod.verify_release_sha256sums(str(rel_dir), str(sums_path)) is False
    link_p.unlink()

    # Symlink directory rejected via lstat
    dir_link = rel_dir / "sublink"
    os.symlink(str(tmp_path), str(dir_link))
    _write_sums(rel_dir, ("good.txt",), sums_path)
    assert mcp_mod.verify_release_sha256sums(str(rel_dir), str(sums_path)) is False
    dir_link.unlink()

    _write_sums(rel_dir, ("good.txt",), sums_path)
    (rel_dir / "good.txt").write_text("tampered", encoding="utf-8")
    assert mcp_mod.verify_release_sha256sums(str(rel_dir), str(sums_path)) is False

    digest = hashlib.sha256(b"tampered").hexdigest()
    for bad_sums in (
        f"{digest}  ../outside.txt\n",
        f"{digest}  /abs/path.txt\n",
        f"{digest}  a\\b.txt\n",
        f"{digest}  good.txt\n{digest}  good.txt\n",
        "not_a_valid_line\n",
        f"zzzz{'0' * 60}  good.txt\n",
    ):
        sums_path.write_text(bad_sums, encoding="utf-8")
        assert mcp_mod.verify_release_sha256sums(str(rel_dir), str(sums_path)) is False


def test_m10_boundary_default_mode_filter_passthrough_and_search_tools(tmp_path: Path) -> None:
    """Boundary: default read_only_default=False keeps legacy behavior; pure filter & search_tools allowed in read-only."""
    init_params = inspect.signature(SynapseMetaMCPServer.__init__).parameters
    assert "read_only_default" in init_params, "read_only_default parameter missing"

    default_srv = SynapseMetaMCPServer(repo_root=str(tmp_path))
    assert default_srv.read_only_default is False
    default_srv.engine.execute_tool = MagicMock(return_value={"status": "SUCCESS", "stdout": "legacy"})
    legacy_res = default_srv._execute_tool_call({"name": "verify_all", "args": {}})
    assert legacy_res["status"] == "SUCCESS"
    default_srv.engine.execute_tool.assert_called_once()

    ro_srv = SynapseMetaMCPServer(repo_root=str(tmp_path), read_only_default=True)
    ro_srv.engine.filter_output_in_memory = MagicMock(
        return_value={"status": "SUCCESS", "filtered": [{"id": 1}], "matched_count": 1, "tokens_saved": 5}
    )
    filt_res = ro_srv._execute_tool_call({"filter_expr": "r['id'] == 1", "records": [{"id": 1}, {"id": 2}]})
    assert filt_res["status"] == "SUCCESS"
    ro_srv.engine.filter_output_in_memory.assert_called_once()

    search_resp = ro_srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {"name": "search_tools", "arguments": {"query": "lint"}},
        }
    )
    assert search_resp is not None
    assert "result" in search_resp


def test_m10_resilience_metric_edge_cases_and_missing_sums(tmp_path: Path) -> None:
    """CLI/Resilience: ranking metrics, replay gate failure/empty bounds, and missing checksum files return cleanly."""
    for sym in ("_ndcg_at_k", "_mrr_at_k", "_recall_at_k", "verify_release_sha256sums", "run_ndcg_replay_gate"):
        assert hasattr(mcp_mod, sym), f"{sym} missing"

    assert mcp_mod._ndcg_at_k([], {"a"}, k=5) == 0.0
    assert mcp_mod._ndcg_at_k(["a"], set(), k=5) == 0.0
    assert mcp_mod._ndcg_at_k(["a"], {"a"}, k=0) == 0.0
    assert mcp_mod._mrr_at_k(["x", "a"], {"a"}, k=5) == 0.5
    assert mcp_mod._mrr_at_k(["x"], {"a"}, k=5) == 0.0
    assert mcp_mod._mrr_at_k([], {"a"}, k=5) == 0.0
    assert mcp_mod._mrr_at_k(["a"], {"a"}, k=0) == 0.0
    assert mcp_mod._recall_at_k(["a", "b"], {"a", "c"}, k=5) == 0.5
    assert mcp_mod._recall_at_k([], {"a"}, k=5) == 0.0
    assert mcp_mod._recall_at_k(["a"], {"a"}, k=0) == 0.0

    empty_gate = mcp_mod.run_ndcg_replay_gate(str(tmp_path / "empty.db"), [], [], min_ndcg=0.95)
    assert empty_gate.query_count == 0
    assert empty_gate.passed is False
    assert empty_gate.checksum_verified is False

    strict_fail = mcp_mod.run_ndcg_replay_gate(
        str(tmp_path / "strict.db"),
        _frozen_corpus_docs(),
        _frozen_queries(),
        min_ndcg=1.1,
    )
    assert strict_fail.passed is False

    assert mcp_mod.verify_release_sha256sums(str(tmp_path), str(tmp_path / "NO_SUMS")) is False
    empty_sums = tmp_path / "EMPTY_SUMS"
    empty_sums.write_text("\n", encoding="utf-8")
    assert mcp_mod.verify_release_sha256sums(str(tmp_path), str(empty_sums)) is False


def test_p2w1_positive_and_negative_cli_read_only_and_package_checksums(tmp_path: Path) -> None:
    """Positive & Negative: parse_server_cli_options wires --read-only-default/env; package_release verifies SHA256SUMS."""
    import sys
    from unittest.mock import patch
    from tests.helpers.cli_harness import run_cli_inprocess

    assert hasattr(mcp_mod, "parse_server_cli_options"), "parse_server_cli_options missing"
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("SYNAPSE_MCP_READ_ONLY", None)
        assert mcp_mod.parse_server_cli_options([])["read_only_default"] is False
        assert mcp_mod.parse_server_cli_options(["--read-only-default"])["read_only_default"] is True
    with patch.dict(os.environ, {"SYNAPSE_MCP_READ_ONLY": "1"}, clear=False):
        assert mcp_mod.parse_server_cli_options([])["read_only_default"] is True
    with patch.dict(os.environ, {"SYNAPSE_MCP_READ_ONLY": "0"}, clear=False):
        assert mcp_mod.parse_server_cli_options([])["read_only_default"] is False

    rel_dir = tmp_path / "dist_ok"
    rel_dir.mkdir()
    (rel_dir / "pkg.zip").write_bytes(b"zip-bytes")
    sums = rel_dir / "SHA256SUMS"
    _write_sums(rel_dir, ("pkg.zip",), sums)
    ok_res = run_cli_inprocess(
        [sys.executable, "tools/hub/package_release.py", "--output-dir", str(rel_dir), "--verify-checksums", str(sums)],
        capture_output=True, text=True, check=False,
    )
    assert ok_res.returncode == 0, ok_res.stdout + ok_res.stderr

    (rel_dir / "pkg.zip").write_bytes(b"tampered")
    bad_res = run_cli_inprocess(
        [sys.executable, "tools/hub/package_release.py", "--output-dir", str(rel_dir), "--verify-checksums", str(sums)],
        capture_output=True, text=True, check=False,
    )
    assert bad_res.returncode == 1


def test_p2w2_gate_11_runs_automated_retrieval_replay_gate(tmp_path: Path) -> None:
    """Positive & Negative: Gate 11 executes frozen nDCG@5>=0.95 replay gate and exposes telemetry."""
    import importlib
    from tools.core.gates.base import get_gate_metrics_snapshot
    g11 = importlib.import_module("tools.core.gates.gate_11_token_reduction")

    assert hasattr(g11._TokenReductionChecks, "check_retrieval_replay"), "check_retrieval_replay missing in Gate 11"
    repo_root = str(Path(__file__).resolve().parents[2])
    passed = g11.gate_11_token_reduction(repo_root, mode="HUB")
    assert passed is True
    metrics = get_gate_metrics_snapshot().get("gate_11_token_reduction", {})
    rg = metrics.get("retrieval_replay_gate")
    assert isinstance(rg, dict)
    assert rg["passed"] is True
    assert rg["ndcg_at_5"] >= 0.95
    assert rg["mrr_at_5"] >= 0.95
    assert rg["recall_at_5"] >= 0.90

    # Negative check: failed replay receipt marks Gate 11 retrieval_replay_passed False
    from unittest.mock import patch

    checks = g11._TokenReductionChecks(repo_root)
    bad_rcpt = mcp_mod.RetrievalReplayReceiptDTO("frozen", 3, 0.2, 0.2, 0.2, True, False)
    with patch.object(mcp_mod, "run_ndcg_replay_gate", return_value=bad_rcpt):
        checks.check_retrieval_replay(str(tmp_path))
    assert checks.retrieval_replay_gate["passed"] is False


def test_p3_mcp_cli_options_read_config_with_env_and_flag_overrides(tmp_path: Path) -> None:
    """P3: parse_server_cli_options honors synapse.config.json::context_runtime with env/CLI precedence."""
    from unittest.mock import patch

    cfg = tmp_path / "synapse.config.json"
    cfg.write_text(json.dumps({"context_runtime": {"read_only_mcp_default": True}}), encoding="utf-8")

    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("SYNAPSE_MCP_READ_ONLY", None)
        assert mcp_mod.parse_server_cli_options([], repo_root=str(tmp_path))["read_only_default"] is True
        assert mcp_mod.parse_server_cli_options(["--allow-mutations"], repo_root=str(tmp_path))["read_only_default"] is False
    with patch.dict(os.environ, {"SYNAPSE_MCP_READ_ONLY": "0"}, clear=False):
        assert mcp_mod.parse_server_cli_options([], repo_root=str(tmp_path))["read_only_default"] is False
        assert mcp_mod.parse_server_cli_options(["--read-only-default"], repo_root=str(tmp_path))["read_only_default"] is True
    cfg.write_text("{corrupt", encoding="utf-8")
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("SYNAPSE_MCP_READ_ONLY", None)
        assert mcp_mod.parse_server_cli_options([], repo_root=str(tmp_path))["read_only_default"] is False


def test_ci_fix_scoped_release_checksums_and_preexisting_bin_dir(tmp_path: Path) -> None:
    """Regression: package_release succeeds with dist/bin/* present while default verifier stays full-dir strict."""
    from tools.hub import package_release as pr

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "package.json").write_text('{"name": "synapse-hub", "version": "9.9.9"}\n', encoding="utf-8")
    for entry in pr.MANDATORY_ARCHIVE_ENTRIES:
        rel = entry[0] if isinstance(entry, tuple) else entry
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# placeholder\n", encoding="utf-8")

    out_dir = tmp_path / "dist"
    bin_dir = out_dir / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "synapse-linux-x86_64").write_bytes(b"binary-bytes")

    # Simulates release.yml Step 4 (dist/bin populated) followed by Step 6 (package_release --with-checksum)
    archives, sums_path = pr.package_synapse_hub(
        str(repo), str(out_dir), archive_format="both", generate_checksum=True
    )
    assert len(archives) == 2
    assert sums_path is not None and os.path.isfile(sums_path)
    names = [os.path.basename(a) for a in archives]

    # Scoped verification succeeds when sibling dist/bin/* exists
    assert mcp_mod.verify_release_sha256sums(str(out_dir), sums_path, scoped_entries=names) is True
    # Default full-dir verification stays strict and rejects the extra dist/bin/synapse-linux-x86_64 file
    assert mcp_mod.verify_release_sha256sums(str(out_dir), sums_path) is False

    # Negative: traversal, absolute path, backslash, empty scope, missing entry, extra entry, symlink, digest drift
    assert mcp_mod.verify_release_sha256sums(str(out_dir), sums_path, scoped_entries=[]) is False
    assert mcp_mod.verify_release_sha256sums(str(out_dir), sums_path, scoped_entries=["../evil"]) is False
    assert mcp_mod.verify_release_sha256sums(str(out_dir), sums_path, scoped_entries=["/abs/pkg.zip"]) is False
    assert mcp_mod.verify_release_sha256sums(str(out_dir), sums_path, scoped_entries=["a\\b.zip"]) is False
    assert mcp_mod.verify_release_sha256sums(str(out_dir), sums_path, scoped_entries=[names[0]]) is False
    assert mcp_mod.verify_release_sha256sums(str(out_dir), sums_path, scoped_entries=[*names, "bin/synapse-linux-x86_64"]) is False
    assert mcp_mod.verify_release_sha256sums(str(out_dir), sums_path, scoped_entries=[os.path.basename(sums_path)]) is False

    link_arch = out_dir / "syn_link.zip"
    os.symlink(str(bin_dir / "synapse-linux-x86_64"), str(link_arch))
    sym_sums = out_dir / "sym.sha256"
    _write_sums(out_dir, ("syn_link.zip",), sym_sums)
    assert mcp_mod.verify_release_sha256sums(str(out_dir), str(sym_sums), scoped_entries=["syn_link.zip"]) is False
    link_arch.unlink()

    (out_dir / names[0]).write_bytes(b"corrupted-archive")
    assert mcp_mod.verify_release_sha256sums(str(out_dir), sums_path, scoped_entries=names) is False


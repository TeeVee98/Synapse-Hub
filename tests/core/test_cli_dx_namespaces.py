#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario & Golden UX Contract Suite for Milestone 8 (DX 10/10 Gates):
  - 15 Core CLI commands + 4 Namespaces (hub, admin, eval, lab)
  - Canonical-only --help --all (isolating 77 aliases to --legacy & per-command Also accepted)
  - Task search (`help --search`, `help --group`) & bilingual VI/EN parity
  - Zero hardcoded "~180" count drift & 100% auto-generated CLI_REFERENCE parity
  - 100% legacy top-level alias backward compatibility & Node fast-path sync
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CLI_PY = REPO_ROOT / "tools" / "core" / "cli.py"
AGENT_QA_JS = REPO_ROOT / "bin" / "agent-qa.js"
SENTINEL_PY = REPO_ROOT / "tools" / "lint" / "cli_schema_sentinel.py"
CLI_SPECS_JSON = REPO_ROOT / "tools" / "core" / "cli_specs.json"


def _run_py_cli(args: list[str], lang: str = "en") -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1", SYNAPSE_QUIET="1", SYNAPSE_LANG=lang)
    return subprocess.run(
        [sys.executable, str(CLI_PY), *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )


def test_namespaces_and_search_positive() -> None:
    """Positive: Default help shows 14 Core CLI + 4 Namespaces; search/group/namespace routers return exact metadata."""
    res_help_en = _run_py_cli(["--lang", "en", "--help"], lang="en")
    assert res_help_en.returncode == 0, res_help_en.stderr
    assert "~180" not in res_help_en.stdout
    for core_cmd in ("lint", "fix", "verify", "mutate", "init", "roi", "doctor", "new"):
        assert core_cmd in res_help_en.stdout
    for ns in ("hub", "admin", "eval", "lab"):
        assert ns in res_help_en.stdout
    assert "I want to..." in res_help_en.stdout

    res_help_vi = _run_py_cli(["--lang", "vi", "--help"], lang="vi")
    assert res_help_vi.returncode == 0, res_help_vi.stderr
    assert "~180" not in res_help_vi.stdout
    assert "roi" in res_help_vi.stdout
    assert "Tôi muốn..." in res_help_vi.stdout
    assert "Quick Workflows:" not in res_help_vi.stdout
    assert "Show legacy/compatibility aliases" not in res_help_vi.stdout
    assert "Discover commands by task/domain" not in res_help_vi.stdout
    assert "Start the JSON-RPC" not in res_help_vi.stdout
    assert "Execute or list specialized" not in res_help_vi.stdout

    # Namespace routers: hub, admin, eval, lab --list --json
    for ns in ("hub", "admin", "eval"):
        res_ns = _run_py_cli([ns, "--list", "--json"])
        assert res_ns.returncode == 0, res_ns.stderr
        payload = json.loads(res_ns.stdout)
        assert payload["namespace"] == ns
        assert payload["commands_count"] >= 10
        assert payload["legacy_aliases_preserved"] is True

    res_lab_sec = _run_py_cli(["lab", "--list", "--group", "security", "--json"])
    assert res_lab_sec.returncode == 0, res_lab_sec.stderr
    lab_payload = json.loads(res_lab_sec.stdout)
    assert lab_payload["namespace"] == "lab"
    assert "security" in lab_payload["domain_groups"]
    assert "skillspector" in lab_payload["domain_groups"]["security"]

    # Task discovery: help --search & help --group
    res_search = _run_py_cli(["help", "--search", "flaky", "--json"])
    assert res_search.returncode == 0, res_search.stderr
    search_items = json.loads(res_search.stdout)
    assert any(item["name"] == "flaky" for item in search_items)

    res_grp = _run_py_cli(["help", "--group", "eval", "--json"])
    assert res_grp.returncode == 0, res_grp.stderr
    grp_items = json.loads(res_grp.stdout)
    assert any(item["name"] == "fpr-bench" for item in grp_items)


def test_canonical_all_and_legacy_alias_isolation_positive() -> None:
    """Positive: --help --all displays canonical grouped catalog; --legacy lists 1:1 alias map; subcmd shows Also accepted."""
    res_all = _run_py_cli(["--lang", "en", "--help", "--all"], lang="en")
    assert res_all.returncode == 0, res_all.stderr
    assert "[CORE]" in res_all.stdout
    assert "[HUB]" in res_all.stdout
    assert "[ADMIN]" in res_all.stdout
    assert "[EVAL]" in res_all.stdout
    assert "[LAB]" in res_all.stdout
    assert "synapse-hub help --legacy" in res_all.stdout

    res_legacy = _run_py_cli(["help", "--legacy", "--json"])
    assert res_legacy.returncode == 0, res_legacy.stderr
    legacy_rows = json.loads(res_legacy.stdout)
    assert len(legacy_rows) == 77
    assert any(r["alias"] == "init-config" and r["canonical"] == "init" for r in legacy_rows)
    assert any(r["alias"] == "jira" and r["canonical"] == "sync-jira" for r in legacy_rows)

    res_init_help = _run_py_cli(["--lang", "en", "init", "--help"], lang="en")
    assert res_init_help.returncode == 0, res_init_help.stderr
    assert "Also accepted: init-config" in res_init_help.stdout


def test_namespaces_negative_unknown_command_and_typo_hint() -> None:
    """Negative: Unknown namespace command exits 2 with clear hint; top-level typo prints Did-You-Mean."""
    for ns in ("hub", "admin", "eval", "lab"):
        bad = _run_py_cli([ns, "totally_nonexistent_cmd_xyz"])
        assert bad.returncode == 2
        assert "Unknown" in bad.stderr

    typo = _run_py_cli(["lintt"])
    assert typo.returncode == 2
    assert "lint" in typo.stderr


def test_help_search_boundary_no_match() -> None:
    """Boundary: Search for non-matching token returns empty JSON list cleanly with exit 0."""
    res = _run_py_cli(["help", "--search", "zzz_no_such_command_999", "--json"])
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout) == []


def test_docs_parity_metadata_sentinel_and_node_fast_help_resilience() -> None:
    """Resilience / Contract: Metadata + bilingual CLI_REFERENCE stay 100% synced, Node fast-help lists namespaces."""
    sentinel_res = subprocess.run(
        [sys.executable, str(SENTINEL_PY), "--check-cli-docs", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert sentinel_res.returncode == 0, sentinel_res.stderr
    report = json.loads(sentinel_res.stdout)
    assert report["passed"] is True
    assert report["docs_in_sync"] is True
    assert report["missing_metadata_commands"] == []
    assert report["conflicting_aliases"] == []

    # Verify legacy top-level alias `init-config --help` still dispatches cleanly
    legacy_proc = _run_py_cli(["init-config", "--help"])
    assert legacy_proc.returncode == 0, legacy_proc.stderr

    # Verify Node fast-path help mirrors Core CLI & 4 namespaces
    node_bin = shutil.which("node")
    if node_bin:
        node_help = subprocess.run(
            [node_bin, str(AGENT_QA_JS), "--help"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert node_help.returncode == 0, node_help.stderr
        for token in ("init", "roi", "hub <cmd>", "admin <cmd>", "eval <cmd>", "lab <cmd>"):
            assert token in node_help.stdout

        # Negative: Node launcher emits Did-You-Mean suggestion with transposition-aware ranking (lint first) and exits 2
        node_typo = subprocess.run(
            [node_bin, str(AGENT_QA_JS), "lnit"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert node_typo.returncode == 2
        assert "Did you mean: lint" in node_typo.stderr
        assert "Try running: synapse-hub lint --help" in node_typo.stderr

    # Verify subcommand --help uses canonical prog and never emits update banner to stdout
    sub_help = _run_py_cli(["lint", "--help"])
    assert sub_help.returncode == 0
    assert "usage: synapse-hub lint" in sub_help.stdout
    assert "Update Available" not in sub_help.stdout


def test_help_start_is_read_only_and_localized(tmp_path: Path) -> None:
    node = shutil.which("node")
    engines = [[sys.executable, str(CLI_PY)]]
    if node:
        engines.append([node, str(AGENT_QA_JS), "--engine", "native-js"])
    catalog = {s["name"]: s for s in json.loads(CLI_SPECS_JSON.read_text(encoding="utf-8"))["commands"]}
    for engine in engines:
        for lang in ("vi", "en"):
            proc = subprocess.run(
                [*engine, "help", "--start", "--lang", lang, "--json"], cwd=tmp_path, capture_output=True,
                text=True, encoding="utf-8", timeout=15, env=dict(os.environ, SYNAPSE_API_OFFLINE="1"),
            )
            assert proc.returncode == 0, proc.stderr
            tracks = json.loads(proc.stdout)
            assert [t["id"] for t in tracks] == ["automation", "assistant", "manual"]
            assert tracks[0]["title"] == ("Ki\u1ec3m th\u1eed t\u1ef1 \u0111\u1ed9ng v\u00e0 CI" if lang == "vi" else "Test automation and CI")
            assert any("--dry-run" in s["example"] for s in tracks[1]["steps"])
            assert any("export-excel" in s["example"] for s in tracks[2]["steps"])
            for track in tracks:
                assert len(track["steps"]) >= 2
                for step in track["steps"]:
                    assert step["example"] in catalog[step["name"]]["examples"]
                    assert step["help"] == catalog[step["name"]]["summary_" + lang]
            assert not (tmp_path / ".synapse").exists()
            assert not (tmp_path / "reports").exists()


def test_manual_quick_start_example_uses_supported_flags(tmp_path: Path) -> None:
    import shlex

    preview = _run_py_cli(["help", "--start", "--json"])
    assert preview.returncode == 0, preview.stderr
    tracks = json.loads(preview.stdout)
    manual = next(t for t in tracks if t["id"] == "manual")
    example = next(s["example"] for s in manual["steps"] if s["name"] == "manual")
    tokens = shlex.split(example)
    assert tokens[:3] == ["synapse-hub", "lab", "manual"]
    result = subprocess.run(
        [sys.executable, str(CLI_PY), *tokens[1:], "--json"],
        env=dict(os.environ, SYNAPSE_API_OFFLINE="1", HOME=str(tmp_path), USERPROFILE=str(tmp_path)),
        cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=20,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "CHECKLIST_LOOKUP_ONLY"
    assert payload["checklist_fields"]["email"]["code"] == "email"


def test_command_help_discovery_engine_parity() -> None:
    query = ["help", "--lang", "vi", "--search", "xuat excel", "--json"]
    primary = _run_py_cli(query)
    assert primary.returncode == 0, primary.stderr
    data = json.loads(primary.stdout)
    assert data[0]["name"] == "export-excel" and "Xu\u1ea5t" in data[0]["help"]
    node = shutil.which("node")
    if node:
        def native(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [node, str(AGENT_QA_JS), "--engine", "native-js", *args],
                cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8", timeout=15,
                env=dict(os.environ, SYNAPSE_LANG="en", NO_COLOR="1"),
            )

        offline = native(*query)
        assert offline.returncode == 0 and json.loads(offline.stdout) == data
        for topic in (["jira"], ["lab", "heal"], ["verify"], ["--group", "security"],
                      ["--search", "flaky"], ["--search", "unknown_task_zzz"], ["--search", "dong bo quy tac"]):
            args = ["help", *topic, "--json"]
            py_result, js_result = _run_py_cli(args), native(*args)
            assert py_result.returncode == js_result.returncode == 0
            assert json.loads(py_result.stdout) == json.loads(js_result.stdout)
        assert "synapse-hub lab heal stats" in native("help", "lab", "heal").stdout
        assert "synapse-hub help verify" in native("help", "verfiy").stdout
        for args in (["admin", "heal"], ["--search", " "], ["verfiy"], ["verify", "extra", "bad"],
                     ["--start", "--legacy"], ["--start", "verify"]):
            failed = native("help", *args, "--json")
            assert failed.returncode == 2 and json.loads(failed.stdout) == []


def test_p4_usability_20_task_discoverability_benchmark_ge_95pct() -> None:
    """P4 Usability Gate: >= 95% of 20 real EN/VI user tasks resolve the exact canonical command in <= 2 steps."""
    from tools.core import cli

    tasks: list[tuple[str, str]] = [
        # 10 English tasks
        ("fake pass", "lint"),
        ("hard sleep", "fix"),
        ("mutation", "mutate"),
        ("flaky test", "flaky"),
        ("ci workflow", "init"),
        ("executive roi", "roi"),
        ("accessibility", "wcag-audit"),
        ("fuzz api", "fuzz-api"),
        ("sync rules", "sync-rules"),
        ("prompt injection", "skillspector"),
        # 10 Vietnamese tasks
        ("test pass ảo", "lint"),
        ("sleep cứng", "fix"),
        ("xuất excel", "export-excel"),
        ("lịch sử commit", "roi"),
        ("workflow ci", "init"),
        ("đột biến", "mutate"),
        ("chập chờn", "flaky"),
        ("đồng bộ quy tắc", "sync-rules"),
        ("lọc log", "distill"),
        ("giả lập", "mock-shield"),
    ]
    hits = 0
    misses: list[tuple[str, str, list[str]]] = []
    for query, expected_cmd in tasks:
        matches = cli.resolve_namespace_commands(search_term=query)
        top_names = [str(m["name"]) for m in matches[:5]]
        if expected_cmd in top_names:
            hits += 1
        else:
            misses.append((query, expected_cmd, top_names))
    recall = hits / len(tasks)
    assert recall >= 0.95, f"Discoverability recall {recall:.1%} < 95%; misses={misses}"


def test_legacy_compat_alias_soft_hint_and_json_silence(capsys: object) -> None:
    """P2 Alias Policy: legacy_compat aliases emit a non-breaking stderr hint in text mode and stay silent in --json."""
    from tools.core import cli

    # Emits hint in text mode when SYNAPSE_QUIET is unset
    old_q = os.environ.pop("SYNAPSE_QUIET", None)
    old_no = os.environ.pop("SYNAPSE_NO_ALIAS_HINT", None)
    try:
        cli._emit_legacy_alias_hint_if_needed("jira", [], quiet=False)
        captured = capsys.readouterr()  # type: ignore[attr-defined]
        assert "sync-jira" in captured.err
        assert "[HINT]" in captured.err

        # Silent when --json is passed
        cli._emit_legacy_alias_hint_if_needed("jira", ["--json"], quiet=False)
        captured_json = capsys.readouterr()  # type: ignore[attr-defined]
        assert captured_json.err == ""

        # Silent for canonical commands
        cli._emit_legacy_alias_hint_if_needed("lint", [], quiet=False)
        captured_canon = capsys.readouterr()  # type: ignore[attr-defined]
        assert captured_canon.err == ""
    finally:
        if old_q is not None:
            os.environ["SYNAPSE_QUIET"] = old_q
        if old_no is not None:
            os.environ["SYNAPSE_NO_ALIAS_HINT"] = old_no


def test_positive_cli_discovery_and_execution(tmp_path: Path) -> None:
    (tmp_path / "test_cart.py").write_text("def test_total() -> None: assert 3 * 7 == 21\n", encoding="utf-8")

    def invoke(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["node", str(AGENT_QA_JS), *args, "--json"], cwd=tmp_path,
                              env={**os.environ, "SYNAPSE_API_OFFLINE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
                              capture_output=True, text=True, encoding="utf-8", timeout=40)

    lookup = invoke("help", "qa")
    assert lookup.returncode == 0 and json.loads(lookup.stdout)[0]["name"] == "qa"
    preview = invoke("qa", "plan", "test_cart.py")
    assert preview.returncode == 0 and json.loads(preview.stdout)["plan"][0]["path"] == "test_cart.py"
    assert not (tmp_path / ".synapse/runtime/qa").exists()
    run = invoke("qa", "run", "test_cart.py")
    assert run.returncode == 0, run.stdout + run.stderr
    data = json.loads(run.stdout)
    assert data["counts"]["passed"] == 1
    assert json.loads(invoke("qa", "review", data["run_id"]).stdout) == data
    assert invoke("qa", "review", "../invalid").returncode == 2


def test_m6_node_cli_schema1_and_schema2_compat_and_m7_commands(tmp_path: Path) -> None:
    import hashlib

    (tmp_path / "test_ok.py").write_text("def test_ok() -> None: assert 4 * 5 == 20\n", encoding="utf-8")

    def invoke(*args: str, json_mode: bool = True) -> subprocess.CompletedProcess[str]:
        cmd = ["node", str(AGENT_QA_JS), *args, *(["--json"] if json_mode else [])]
        return subprocess.run(cmd, cwd=tmp_path,
                              env={**os.environ, "SYNAPSE_API_OFFLINE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
                              capture_output=True, text=True, encoding="utf-8", timeout=40)

    # Help mentions history subcommand
    help_res = invoke("qa", "--help", json_mode=False)
    assert help_res.returncode == 0
    assert "history" in help_res.stdout

    # Empty history is read-only (zero files created under .synapse)
    empty_hist = invoke("qa", "history")
    assert empty_hist.returncode == 0
    assert json.loads(empty_hist.stdout) == {"runs": [], "cases": []}
    assert not (tmp_path / ".synapse").exists()

    # Seed schema 1 legacy report and confirm Node CLI reads it unchanged
    store = tmp_path / ".synapse/runtime/qa"
    store.mkdir(parents=True)
    legacy = {
        "schema": 1, "started_ns": 1700000000000000007, "status": "passed",
        "counts": {"passed": 1, "failed": 0, "skipped": 0},
        "results": [{"path": "test_ok.py", "status": "passed", "exit_code": 0, "trend": "first_run",
                     "cases": [{"name": "test_ok", "status": "passed"}]}],
    }
    raw_v1 = json.dumps(legacy).encode("utf-8")
    v1_id = f"{legacy['started_ns']}-{hashlib.sha256(raw_v1).hexdigest()[:20]}"
    (store / f"{v1_id}.json").write_bytes(raw_v1)
    rev_v1 = invoke("qa", "review", v1_id)
    assert rev_v1.returncode == 0 and json.loads(rev_v1.stdout)["schema"] == 1

    # Run schema 2 via Node CLI, query history, reject invalid args/case/paths with exit code 2
    plan_res = invoke("qa", "plan", "test_ok.py", "--env", "node-win")
    assert plan_res.returncode == 0 and json.loads(plan_res.stdout)["plan"][0]["path"] == "test_ok.py"
    run_res = invoke("qa", "run", "test_ok.py", "--env", "node-win")
    assert run_res.returncode == 0, run_res.stdout + run_res.stderr
    run_data = json.loads(run_res.stdout)
    assert run_data["schema"] == 2 and run_data["env"] == "node-win"
    hist_res = invoke("qa", "history", "--env", "node-win", "--limit", "5")
    assert hist_res.returncode == 0
    hist_data = json.loads(hist_res.stdout)
    assert len(hist_data["runs"]) == 1 and len(hist_data["cases"]) == 1
    assert invoke("qa", "history", "--limit", "0").returncode == 2
    assert invoke("qa", "plan", "../escape.py").returncode == 2
    assert invoke("qa", "feedback", run_data["run_id"], "--test", "test_ok.py", "--case", "fake_case", "--label", "defect").returncode == 2
    assert invoke("qa", "unknown-subcmd", json_mode=False).returncode == 2

    # M12: qa learn help, JSON contract (Python & Node), invalid args exit 2, prior examples preserved
    learn_help = invoke("qa", "learn", "--help", json_mode=False)
    assert learn_help.returncode == 0
    for flag in ("--mode", "--min-samples", "--min-positives", "--promote", "--rollback"):
        assert flag in learn_help.stdout
    learn_node = invoke("qa", "learn", "--env", "node-win")
    assert learn_node.returncode == 0, learn_node.stdout + learn_node.stderr
    learn_payload = json.loads(learn_node.stdout)
    assert learn_payload["mode"] == "shadow"
    assert learn_payload["model_card"]["eligible"] is False
    assert learn_payload["promoted"] is False
    py_learn = subprocess.run(
        [sys.executable, str(CLI_PY), "qa", "learn", "--env", "node-win", "--json"],
        cwd=tmp_path,
        env={**os.environ, "SYNAPSE_API_OFFLINE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        capture_output=True, text=True, encoding="utf-8", timeout=40,
    )
    assert py_learn.returncode == 0
    py_payload = json.loads(py_learn.stdout)
    assert py_payload["mode"] == "shadow" and py_payload["model_card"]["eligible"] is False
    assert py_payload["training_window"]["samples"] == learn_payload["training_window"]["samples"]
    assert py_payload["model_card"]["model_id"].startswith("lr-")
    assert invoke("qa", "learn", "--min-samples", "0").returncode == 2
    assert invoke("qa", "learn", "--mode", "invalid").returncode == 2

    # M17: qa feedback v7.3.0 flags, failing run diagnosis/canary redaction, cluster triage, idempotency & supersedes
    fb_help = invoke("qa", "feedback", "--help", json_mode=False)
    assert fb_help.returncode == 0
    for token in ("--cluster", "--reviewer", "--supersedes", "product", "automation", "data", "unknown"):
        assert token in fb_help.stdout

    canary = "CANARY_M17_SECRET_TOKEN_999"
    (tmp_path / "test_fail_m17.py").write_text(
        f"def test_boom() -> None:\n    assert 1 == 2, '{canary}'\n",
        encoding="utf-8",
    )
    fail_run = invoke("qa", "run", "test_fail_m17.py", "--env", "node-win")
    assert fail_run.returncode == 1
    assert canary not in fail_run.stdout
    fail_data = json.loads(fail_run.stdout)
    assert fail_data["status"] == "failed"
    assert len(fail_data["diagnoses"]) == 1
    assert "diagnosis_quality" in fail_data
    cluster_id = fail_data["diagnoses"][0]["cluster_id"]

    triage_node = invoke(
        "qa", "feedback", fail_data["run_id"],
        "--cluster", cluster_id, "--label", "product", "--reviewer", "qa-lead",
    )
    assert triage_node.returncode == 0, triage_node.stdout + triage_node.stderr
    triage_data = json.loads(triage_node.stdout)
    assert len(triage_data["triage"]) == 1
    triage_id = triage_data["triage"][0]["triage_id"]

    # Replay via Python CLI is idempotent (no duplicate row)
    py_replay = subprocess.run(
        [
            sys.executable, str(CLI_PY), "qa", "feedback", fail_data["run_id"],
            "--cluster", cluster_id, "--label", "product", "--reviewer", "qa-lead", "--json",
        ],
        cwd=tmp_path,
        env={**os.environ, "SYNAPSE_API_OFFLINE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        capture_output=True, text=True, encoding="utf-8", timeout=40,
    )
    assert py_replay.returncode == 0
    assert len(json.loads(py_replay.stdout)["triage"]) == 1

    # Conflicting label without --supersedes exits 2; resolving with --supersedes preserves failed status
    assert invoke("qa", "feedback", fail_data["run_id"], "--cluster", cluster_id, "--label", "automation", "--reviewer", "qa-lead").returncode == 2
    corr = invoke(
        "qa", "feedback", fail_data["run_id"],
        "--cluster", cluster_id, "--label", "automation", "--reviewer", "qa-lead", "--supersedes", triage_id,
    )
    assert corr.returncode == 0, corr.stdout + corr.stderr
    corr_data = json.loads(corr.stdout)
    assert corr_data["status"] == "failed"
    assert len(corr_data["triage"]) == 2
    assert corr_data["triage"][-1]["supersedes"] == triage_id
    assert invoke("qa", "feedback", fail_data["run_id"], "--cluster", "clu-missing", "--label", "product").returncode == 2
    assert invoke("qa", "feedback", fail_data["run_id"], "--cluster", cluster_id, "--label", "data", "--supersedes", "tr-missing").returncode == 2

    # M22: qa run v7.4.0 --heal and --heal-authority flags, immutable failed verdict & invalid choices exit 2
    run_help = invoke("qa", "run", "--help", json_mode=False)
    assert run_help.returncode == 0
    for token in ("--heal", "--heal-authority", "local", "draft-pr", "local-only"):
        assert token in run_help.stdout

    heal_node = invoke("qa", "run", "test_fail_m17.py", "--env", "node-win", "--heal", "local", "--heal-authority", "local-only")
    assert heal_node.returncode == 1
    heal_data = json.loads(heal_node.stdout)
    assert heal_data["status"] == "failed"
    assert heal_data["healing"]["policy"] == "local"
    assert heal_data["healing"]["authority_mode"] == "local-only"
    saved_bytes = (store / f"{heal_data['run_id']}.json").read_text(encoding="utf-8")
    assert "healing" not in json.loads(saved_bytes)

    py_heal = subprocess.run(
        [
            sys.executable, str(CLI_PY), "qa", "run", "test_fail_m17.py",
            "--env", "node-win", "--heal", "draft-pr", "--heal-authority", "none", "--json",
        ],
        cwd=tmp_path,
        env={**os.environ, "SYNAPSE_API_OFFLINE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        capture_output=True, text=True, encoding="utf-8", timeout=40,
    )
    assert py_heal.returncode == 1
    py_heal_data = json.loads(py_heal.stdout)
    assert py_heal_data["status"] == "failed"
    assert py_heal_data["healing"]["policy"] == "draft-pr"
    assert py_heal_data["healing"]["authority_mode"] == "none"
    assert py_heal_data["healing"]["proposals"] == []
    assert invoke("qa", "run", "test_fail_m17.py", "--heal", "auto-merge").returncode == 2
    assert invoke("qa", "run", "test_fail_m17.py", "--heal-authority", "admin").returncode == 2


def test_m28_positive_cli_contract_and_negative_empty_slot(tmp_path: Path) -> None:
    """Verify advertised shadow syntax through both shipped entry points."""
    import re
    import secrets
    import shlex

    specs = json.loads(CLI_SPECS_JSON.read_text(encoding="utf8"))
    qa = next(cmd for cmd in specs["commands"] if cmd["name"] == "qa")
    examples = [shlex.split(line)[2:] for line in qa["examples"] if "--distributed" in line]
    assert qa["namespace"] == "core" and [args[0] for args in examples] == ["run", "worker", "worker", "run"]
    schema = json.loads((REPO_ROOT / "tools/tools_schema.json").read_text(encoding="utf8"))
    commands = schema["tools"]["qa_platform"]["subcommands"]
    launchers = [["node", str(AGENT_QA_JS)], [sys.executable, str(CLI_PY)]]
    env = dict(os.environ, SYNAPSE_QA_KEY=secrets.token_hex(32), SYNAPSE_API_OFFLINE="1")

    def invoke(prefix, *args):
        return subprocess.run([*prefix, "qa", *args], cwd=tmp_path, capture_output=True, text=True,
                              env=env, timeout=45, encoding="utf8")

    for launcher in launchers:
        for action in ("worker", "run"):
            help_result = invoke(launcher, action, "--help")
            assert help_result.returncode == 0
            actual = set(re.findall(r"--[a-z][a-z-]+", help_result.stdout))
            assert actual == {"--help"} | {k for k in commands[action]["args"] if k.startswith("--")}
        invalid = invoke(launcher, "worker", "--slot", "0", "--json")
        assert invalid.returncode == 2 and "--distributed" in invalid.stderr
        denied = invoke(launcher, "run", "--merge", "--json")
        assert denied.returncode == 2 and "--distributed" in json.loads(denied.stdout)["error"]

    tests = tmp_path / "tests"
    tests.mkdir()
    (tmp_path / ".gitignore").write_text(".synapse/\n__pycache__/\n.pytest_cache/\n", encoding="utf8")
    for index in range(2):
        (tests / f"test_slot_{index}.py").write_text("def test_sum(): assert 4 + 3 == 7\n", encoding="utf8")
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=Fixture", "-c",
                 "user.email=qa@example.invalid", "commit", "-qm", "Pin test checkout"]):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, timeout=15)
    for index, args in enumerate(examples):
        result = invoke(launchers[index % 2], *args)
        assert result.returncode == 0, result.stdout + result.stderr
        data = json.loads(result.stdout)
        assert data["shadow"] and env["SYNAPSE_QA_KEY"] not in result.stdout
        if index == 0:
            manifest = data["manifest_id"]
            assert data["slots"] == 2
        else:
            assert data["manifest_id"] == manifest
    assert data["verdict"] == "passed" and data["received"] == 2 and data["missing"] == 0
    assert data["workers"] == ["worker-1", "worker-2"]
    assert len(data["attempts"]) == 2


def test_m33_node_cli_qa_sync_contract(tmp_path: Path) -> None:
    import re
    from tools.orchestration.qa_service import SharedEvidenceService

    schema = json.loads((REPO_ROOT / "tools/tools_schema.json").read_text(encoding="utf-8"))
    sync_spec = schema["tools"]["qa_platform"]["subcommands"]["sync"]
    ws = tmp_path / "ws"
    ws.mkdir()
    svc_key = "11" * 32
    sync_key = "22" * 32
    env = {
        **os.environ,
        "SYNAPSE_API_OFFLINE": "1",
        "SYNAPSE_QA_SYNC_KEY": sync_key,
        "SYNAPSE_QA_SERVICE_KEY": svc_key,
    }

    def invoke(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["node", str(AGENT_QA_JS), "qa", *args],
            cwd=ws,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=40,
        )

    help_res = invoke("sync", "--help")
    assert help_res.returncode == 0
    actual_flags = set(re.findall(r"--[a-z][a-z-]+", help_res.stdout))
    assert actual_flags == {"--help"} | set(sync_spec["args"].keys())

    # Unbound status is read-only
    status_res = invoke("sync", "--action", "status", "--json")
    assert status_res.returncode == 0
    status_data = json.loads(status_res.stdout)
    assert status_data["cursor"] == "0" and not (ws / ".synapse").exists()

    # Invalid action fails with exit code 2
    assert invoke("sync", "--action", "invalid-op", "--json").returncode == 2

    # End-to-end bind + sync + knowledge via Node entry point
    svc_dir = tmp_path / "svc"
    with SharedEvidenceService(svc_dir, service_key=bytes.fromhex(svc_key)) as svc:
        svc.register_principal("alpha", "alice", "writer", "ak1", bytes.fromhex(sync_key))
    bind_res = invoke(
        "sync", "--action", "bind", "--project", "alpha",
        "--service-dir", str(svc_dir), "--principal", "alice", "--key-id", "ak1", "--json",
    )
    assert bind_res.returncode == 0, bind_res.stdout + bind_res.stderr
    sync_res = invoke("sync", "--action", "sync", "--json")
    assert sync_res.returncode == 0, sync_res.stdout + sync_res.stderr
    synced = json.loads(sync_res.stdout)
    assert synced["project"] == "alpha" and synced["pending"] == 0 and synced["watermark"] == 0
    know_res = invoke("sync", "--action", "knowledge", "--json")
    assert know_res.returncode == 0, know_res.stdout + know_res.stderr
    assert json.loads(know_res.stdout)["scope"] == "alpha:reviewed"


def test_qa_dashboard_cli_and_node_parity(tmp_path: Path) -> None:
    """Verify qa dashboard --json parity across Python CLI and Node entry point."""
    node_bin = shutil.which("node")
    assert node_bin, "node runtime required for CLI parity test"
    ws = tmp_path / "dash_ws"
    ws.mkdir()
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1", SYNAPSE_QUIET="1")
    py_res = subprocess.run(
        [sys.executable, str(CLI_PY), "qa", "dashboard", "--json"],
        cwd=str(ws),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    node_res = subprocess.run(
        [node_bin, str(AGENT_QA_JS), "qa", "dashboard", "--json"],
        cwd=str(ws),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert py_res.returncode == 0, py_res.stdout + py_res.stderr
    assert node_res.returncode == 0, node_res.stdout + node_res.stderr
    py_data = json.loads(py_res.stdout)
    node_data = json.loads(node_res.stdout)
    assert py_data["authorized"] is True and node_data["authorized"] is True
    assert py_data["case_count"] == node_data["case_count"] == 0
    assert py_data["mode"] == node_data["mode"] == "local"
    assert not (ws / ".synapse").exists()
    bad_node = subprocess.run(
        [node_bin, str(AGENT_QA_JS), "qa", "dashboard", "--page", "0", "--json"],
        cwd=str(ws),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert bad_node.returncode == 2


def test_m42_qa_defects_cli_schema_and_node_parity(tmp_path: Path) -> None:
    """Verify qa defects CLI schema, read-only status, controls and Node parity."""
    node_bin = shutil.which("node")
    assert node_bin, "node runtime required for CLI parity test"
    ws = tmp_path / "defects_ws"
    ws.mkdir()
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1", SYNAPSE_QUIET="1")

    def run_cli(runner: list[str], *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*runner, "qa", "defects", *extra],
            cwd=str(ws),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )

    py_res = run_cli([sys.executable, str(CLI_PY)], "--action", "status", "--json")
    node_res = run_cli([node_bin, str(AGENT_QA_JS)], "--action", "status", "--json")
    assert py_res.returncode == 0, py_res.stdout + py_res.stderr
    assert node_res.returncode == 0, node_res.stdout + node_res.stderr
    py_data = json.loads(py_res.stdout)
    node_data = json.loads(node_res.stdout)
    assert py_data == node_data
    assert py_data["links"] == 0 and py_data["retests"] == 0 and py_data["paused"] is False
    assert not (ws / ".synapse").exists()

    bad_node = run_cli([node_bin, str(AGENT_QA_JS)], "--action", "status", "--poll-limit", "0", "--json")
    assert bad_node.returncode == 2

    pause_res = run_cli([node_bin, str(AGENT_QA_JS)], "--action", "pause", "--json")
    assert pause_res.returncode == 0 and json.loads(pause_res.stdout)["paused"] is True
    rec_res = run_cli(
        [node_bin, str(AGENT_QA_JS)],
        "--action", "reconcile", "--fingerprint", "occ-m42", "--issue-key", "DEMO-42", "--json",
    )
    assert rec_res.returncode == 0 and json.loads(rec_res.stdout)["issue_key"] == "DEMO-42"
    resume_res = run_cli([node_bin, str(AGENT_QA_JS)], "--action", "resume", "--json")
    assert resume_res.returncode == 0 and json.loads(resume_res.stdout)["paused"] is False

    schema = json.loads((REPO_ROOT / "tools" / "tools_schema.json").read_text(encoding="utf-8"))
    defects_args = schema["tools"]["qa_platform"]["subcommands"]["defects"]["args"]
    assert {"--action", "--project", "--jira-project", "--fingerprint", "--issue-key", "--poll-limit", "--json"} == set(defects_args)


def test_m47_qa_incident_cli_schema_and_node_parity(tmp_path: Path) -> None:
    """Verify qa incident CLI schema, read-only status, kill switch and Node parity."""
    node_bin = shutil.which("node")
    assert node_bin, "node runtime required for CLI parity test"
    ws = tmp_path / "incident_ws"
    ws.mkdir()
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1", SYNAPSE_QUIET="1")

    def run_cli(runner: list[str], *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*runner, "qa", "incident", *extra],
            cwd=str(ws),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )

    py_res = run_cli([sys.executable, str(CLI_PY)], "--action", "status", "--json")
    node_res = run_cli([node_bin, str(AGENT_QA_JS)], "--action", "status", "--json")
    assert py_res.returncode == 0, py_res.stdout + py_res.stderr
    assert node_res.returncode == 0, node_res.stdout + node_res.stderr
    py_data = json.loads(py_res.stdout)
    node_data = json.loads(node_res.stdout)
    assert py_data == node_data
    assert py_data["incidents"] == 0 and py_data["merged_cases"] == 0 and py_data["intake_enabled"] is True
    assert not (ws / ".synapse").exists()

    bad_node = run_cli([node_bin, str(AGENT_QA_JS)], "--action", "ingest", "--json")
    assert bad_node.returncode == 2

    dis_res = run_cli([node_bin, str(AGENT_QA_JS)], "--action", "disable", "--json")
    assert dis_res.returncode == 0 and json.loads(dis_res.stdout)["intake_enabled"] is False
    en_res = run_cli([node_bin, str(AGENT_QA_JS)], "--action", "enable", "--json")
    assert en_res.returncode == 0 and json.loads(en_res.stdout)["intake_enabled"] is True

    schema = json.loads((REPO_ROOT / "tools" / "tools_schema.json").read_text(encoding="utf-8"))
    incident_args = schema["tools"]["qa_platform"]["subcommands"]["incident"]["args"]
    expected = {
        "--action", "--project", "--input", "--incident-id",
        "--red-sha", "--green-sha", "--red-dir", "--green-dir",
        "--oracle", "--oracle-catalog", "--merged-case",
        "--reviewer", "--merge-sha", "--json",
    }
    assert expected == set(incident_args)


def test_m53_qa_cycle_and_gate_cli_schema_and_node_parity(tmp_path: Path) -> None:
    """Verify qa cycle and qa gate CLI schemas, read-only status and Node parity."""
    node_bin = shutil.which("node")
    assert node_bin, "node runtime required for CLI parity test"
    ws = tmp_path / "gate_ws"
    ws.mkdir()
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1", SYNAPSE_QUIET="1")

    def run_cli(runner: list[str], *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*runner, "qa", *extra],
            cwd=str(ws),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )

    for sub, key in (("cycle", "cycles"), ("gate", "decisions")):
        py_res = run_cli([sys.executable, str(CLI_PY)], sub, "--action", "status", "--json")
        node_res = run_cli([node_bin, str(AGENT_QA_JS)], sub, "--action", "status", "--json")
        assert py_res.returncode == 0, py_res.stdout + py_res.stderr
        assert node_res.returncode == 0, node_res.stdout + node_res.stderr
        assert json.loads(py_res.stdout) == json.loads(node_res.stdout)
        assert json.loads(py_res.stdout)[key] == 0
    assert not (ws / ".synapse").exists()

    bad_gate = run_cli([node_bin, str(AGENT_QA_JS)], "gate", "--action", "evaluate", "--json")
    assert bad_gate.returncode == 2

    schema = json.loads((REPO_ROOT / "tools" / "tools_schema.json").read_text(encoding="utf-8"))
    qa_subs = schema["tools"]["qa_platform"]["subcommands"]
    assert {"--action", "--project", "--cycle-id", "--build-sha", "--target", "--max-attempts", "--shadow", "--json"} == set(qa_subs["cycle"]["args"])
    assert {
        "--action", "--project", "--build-sha", "--artifact-digest", "--source-ref",
        "--target", "--attempt", "--evidence", "--policy", "--decision-id", "--destination", "--shadow", "--json",
    } == set(qa_subs["gate"]["args"])
    wf_args = schema["tools"]["workflow_cli"]["args"]
    assert "--release-policy-input" in wf_args and "--release-target" in wf_args


def test_m59_qa_harness_cli_schema_and_node_parity(tmp_path: Path) -> None:
    """Verify qa harness inspect/validate CLI schema, read-only guarantee, leak block, and Node parity."""
    node_bin = shutil.which("node")
    assert node_bin, "node runtime required for CLI parity test"
    ws = tmp_path / "harness_ws"
    ws.mkdir()
    (ws / "AGENTS.md").write_text("## 0. RULES\nVerify.\n## 2. RECOMMENDED\nUse checks.\n", encoding="utf-8")
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1", SYNAPSE_QUIET="1")

    def run_cli(runner: list[str], *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*runner, "qa", *extra],
            cwd=str(ws),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )

    for op in ("inspect", "validate"):
        py_res = run_cli([sys.executable, str(CLI_PY)], "harness", op, "--json")
        node_res = run_cli([node_bin, str(AGENT_QA_JS)], "harness", op, "--json")
        assert py_res.returncode == 0, py_res.stdout + py_res.stderr
        assert node_res.returncode == 0, node_res.stdout + node_res.stderr
        assert json.loads(py_res.stdout) == json.loads(node_res.stdout)
        assert json.loads(py_res.stdout)["valid"] is True
    assert not (ws / ".synapse").exists()

    (ws / "RUBRICS.json").write_text("{\"pass_rate\": 1.0}\n", encoding="utf-8")
    bad_val = run_cli([node_bin, str(AGENT_QA_JS)], "harness", "validate", "--json")
    assert bad_val.returncode == 2
    bad_payload = json.loads(bad_val.stdout)
    assert bad_payload["valid"] is False and bad_payload["leak_verdict"]["clean"] is False

    bad_mode = run_cli([sys.executable, str(CLI_PY)], "harness", "validate", "--mode", "bogus", "--json")
    assert bad_mode.returncode == 2

    schema = json.loads((REPO_ROOT / "tools" / "tools_schema.json").read_text(encoding="utf-8"))
    harness_args = schema["tools"]["qa_platform"]["subcommands"]["harness"]["args"]
    assert {
        "harness_op", "--surface-root", "--policy-hash", "--mode",
        "--k", "--loop-mode", "--dry-run", "--live", "--seed", "--max-cost-usd",
        "--library-action", "--domain", "--library-root", "--prefix-limit", "--runs-file",
        "--draft-file", "--bundle-file", "--manifest-file", "--opt-in", "--project",
        "--json",
    } == set(harness_args)


def test_m65_qa_harness_evolve_cli_schema_and_node_parity(tmp_path: Path) -> None:
    """Verify qa harness evolve dry-run default, live opt-in gate, zero writes, and Node parity."""
    node_bin = shutil.which("node")
    assert node_bin, "node runtime required for CLI parity test"
    ws = tmp_path / "evolve_ws"
    ws.mkdir()
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1", SYNAPSE_QUIET="1")
    env.pop("SYNAPSE_HARNESS_EVOLVE", None)

    def run_cli(runner: list[str], *extra: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*runner, "qa", *extra],
            cwd=str(ws),
            env=extra_env or env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )

    py_res = run_cli([sys.executable, str(CLI_PY)], "harness", "evolve", "--dry-run", "--k", "1", "--json")
    node_res = run_cli([node_bin, str(AGENT_QA_JS)], "harness", "evolve", "--dry-run", "--k", "1", "--json")
    assert py_res.returncode == 0, py_res.stdout + py_res.stderr
    assert node_res.returncode == 0, node_res.stdout + node_res.stderr
    payload = json.loads(py_res.stdout)
    assert payload == json.loads(node_res.stdout)
    assert payload["dry_run"] is True and payload["valid"] is True
    assert payload["budget_ledger"]["rollouts"] == 4 and payload["budget_ledger"]["sessions"] == 3
    assert not (ws / ".synapse").exists()

    # Live mode requires both --live and SYNAPSE_HARNESS_EVOLVE=1 and conflicts with --dry-run
    assert run_cli([node_bin, str(AGENT_QA_JS)], "harness", "evolve", "--live", "--json").returncode == 2
    assert run_cli([sys.executable, str(CLI_PY)], "harness", "evolve", "--live", "--dry-run", "--json").returncode == 2
    live_env = dict(env, SYNAPSE_HARNESS_EVOLVE="1")
    assert run_cli([sys.executable, str(CLI_PY)], "harness", "evolve", "--live", "--json", extra_env=live_env).returncode == 2


def test_m71_qa_harness_library_and_report_cli_parity(tmp_path: Path) -> None:
    """Verify qa harness library/report Node parity, zero writes on read-only, None honesty, and MCP read-only."""
    node_bin = shutil.which("node")
    assert node_bin, "node runtime required for CLI parity test"
    ws = tmp_path / "m71_ws"
    ws.mkdir()
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1", SYNAPSE_QUIET="1")

    def run_cli(runner: list[str], *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*runner, "qa", *extra],
            cwd=str(ws),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )

    py_list = run_cli([sys.executable, str(CLI_PY)], "harness", "library", "--library-action", "list", "--json")
    nd_list = run_cli([node_bin, str(AGENT_QA_JS)], "harness", "library", "--library-action", "list", "--json")
    assert py_list.returncode == 0 and nd_list.returncode == 0
    list_data = json.loads(py_list.stdout)
    assert list_data == json.loads(nd_list.stdout)
    assert list_data["library"]["entry_count"] == 0 and list_data["library"]["index_exists"] is False
    assert not (ws / ".synapse").exists()

    py_rep = run_cli([sys.executable, str(CLI_PY)], "harness", "library", "--library-action", "replay", "--json")
    nd_rep = run_cli([node_bin, str(AGENT_QA_JS)], "harness", "library", "--library-action", "replay", "--json")
    assert py_rep.returncode == 0 and nd_rep.returncode == 0
    rep_data = json.loads(py_rep.stdout)
    assert rep_data == json.loads(nd_rep.stdout)
    assert rep_data["replay_bound"]["leaked_future"] == 0
    assert rep_data["replay_bound"]["deterministic"] is True
    assert rep_data["replay_bound"]["confounded_count"] == 1
    assert not (ws / ".synapse").exists()

    # Empty report returns honest None noise floor
    py_empty = run_cli([sys.executable, str(CLI_PY)], "harness", "report", "--json")
    assert py_empty.returncode == 0
    empty_data = json.loads(py_empty.stdout)["harness_report"]
    assert empty_data["runs_evaluated"] == 0 and empty_data["k1_noise_floor_pt"] is None

    # Mixed units + None score honesty
    runs_file = ws / "runs.json"
    runs_file.write_text(json.dumps([
        {"k": 1, "fell_back": False, "keep_base": False, "verify_ok": True, "pytest_ok": True, "mutation_score": 88.0, "delta_mutation": 2.0, "unit": "pct"},
        {"k": 1, "fell_back": True, "keep_base": True, "verify_ok": True, "pytest_ok": True, "mutation_score": 84.0, "delta_mutation": 0.04, "unit": "ratio"},
        {"k": 1, "fell_back": False, "keep_base": False, "verify_ok": None, "pytest_ok": True, "mutation_score": None, "delta_mutation": None},
    ]), encoding="utf-8")
    py_rpt = run_cli([sys.executable, str(CLI_PY)], "harness", "report", "--runs-file", "runs.json", "--json")
    nd_rpt = run_cli([node_bin, str(AGENT_QA_JS)], "harness", "report", "--runs-file", "runs.json", "--json")
    assert py_rpt.returncode == 0 and nd_rpt.returncode == 0
    rpt_data = json.loads(py_rpt.stdout)
    assert rpt_data == json.loads(nd_rpt.stdout)
    hr = rpt_data["harness_report"]
    assert hr["runs_evaluated"] == 3
    assert hr["fell_back_count"] == 1 and hr["keep_base_count"] == 1
    assert hr["unscored_none_count"] == 1
    assert hr["k1_scored_count"] == 2
    assert len(hr["mixed_unit_warnings"]) >= 1
    assert not (ws / ".synapse").exists()

    # Keep MCP strictly read-only for harness library
    mcp_dir = REPO_ROOT / "tools" / "mcp"
    for py_file in mcp_dir.glob("*.py"):
        txt = py_file.read_text(encoding="utf-8")
        assert "experience_library" not in txt


def test_m78_v90_harness_governance_cli_parity(tmp_path: Path) -> None:
    """Verify v9.0.0 qa harness promote/federate/pilot Node parity, opt-in gate, and zero writes."""
    from dataclasses import asdict
    from tools.harness import federation, promotion_bridge

    node_bin = shutil.which("node")
    assert node_bin, "node runtime required for CLI parity test"
    ws = tmp_path / "m78_ws"
    ws.mkdir()
    key = "synapse-hub-v90-cli-hmac-key-001"
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1", SYNAPSE_QUIET="1", SYNAPSE_PROMOTION_HMAC_KEY=key)

    def run_cli(runner: list[str], *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*runner, "qa", *extra],
            cwd=str(ws),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )

    draft = promotion_bridge.create_promotion_draft(
        {"tools/harness/helper.py": "def ok() -> bool:\n    return True\n"},
        policy_hash="pol-v90",
        source_sha="sha-1",
        current_source_sha="sha-1",
        solo_receipt_digest="rcpt-1",
        hmac_key=key.encode("utf-8"),
    )
    (ws / "draft.json").write_text(json.dumps(asdict(draft)), encoding="utf-8")
    py_pr = run_cli([sys.executable, str(CLI_PY)], "harness", "promote", "--draft-file", "draft.json", "--policy-hash", "pol-v90", "--json")
    nd_pr = run_cli([node_bin, str(AGENT_QA_JS)], "harness", "promote", "--draft-file", "draft.json", "--policy-hash", "pol-v90", "--json")
    assert py_pr.returncode == 0 and nd_pr.returncode == 0
    assert json.loads(py_pr.stdout) == json.loads(nd_pr.stdout)
    assert json.loads(py_pr.stdout)["promotion_check"]["auto_merged"] is False

    bad_pr = run_cli([sys.executable, str(CLI_PY)], "harness", "promote", "--draft-file", "draft.json", "--policy-hash", "wrong", "--json")
    assert bad_pr.returncode == 2

    bundle = federation.export_anonymized_bundle((), project_scope="spoke-a", opt_in=True)
    (ws / "bundle.json").write_text(json.dumps(asdict(bundle)), encoding="utf-8")
    # Missing --opt-in must fail closed
    assert run_cli([node_bin, str(AGENT_QA_JS)], "harness", "federate", "--bundle-file", "bundle.json", "--json").returncode == 2
    py_fd = run_cli([sys.executable, str(CLI_PY)], "harness", "federate", "--bundle-file", "bundle.json", "--opt-in", "--project", "spoke-b", "--json")
    nd_fd = run_cli([node_bin, str(AGENT_QA_JS)], "harness", "federate", "--bundle-file", "bundle.json", "--opt-in", "--project", "spoke-b", "--json")
    assert py_fd.returncode == 0 and nd_fd.returncode == 0
    assert json.loads(py_fd.stdout) == json.loads(nd_fd.stdout)

    # Pilot with insufficient tasks returns exit 2 HOLD
    (ws / "pilot.json").write_text(json.dumps({"tasks": [], "k1_baseline_deltas": []}), encoding="utf-8")
    py_pi = run_cli([sys.executable, str(CLI_PY)], "harness", "pilot", "--manifest-file", "pilot.json", "--json")
    nd_pi = run_cli([node_bin, str(AGENT_QA_JS)], "harness", "pilot", "--manifest-file", "pilot.json", "--json")
    assert py_pi.returncode == 2 and nd_pi.returncode == 2
    assert json.loads(py_pi.stdout) == json.loads(nd_pi.stdout)
    assert json.loads(py_pi.stdout)["pilot_report"]["verdict"] == "HOLD"

    # Zero .synapse/ writes from read-only governance CLI calls
    assert not (ws / ".synapse").exists()


def test_m91_qa_network_cli_parity(tmp_path: Path) -> None:
    """Verify Python and Node parity for qa network status/preview from disposable root."""
    node_bin = shutil.which("node")
    assert node_bin, "node runtime required for CLI parity test"
    ws = tmp_path / "m91_ws"
    ws.mkdir()
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1", SYNAPSE_QUIET="1")

    def run_cli(runner: list[str], *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*runner, "qa", *extra],
            cwd=str(ws), env=env, capture_output=True, text=True, encoding="utf-8", timeout=20,
        )

    py_st = run_cli([sys.executable, str(CLI_PY)], "network", "status", "--json")
    nd_st = run_cli([node_bin, str(AGENT_QA_JS)], "network", "status", "--json")
    assert py_st.returncode == 0 and nd_st.returncode == 0
    assert json.loads(py_st.stdout) == json.loads(nd_st.stdout)
    assert json.loads(py_st.stdout)["network_v1"]["mode"] == "private"

    prev_args = (
        "network", "preview", "--domain", "web_pom", "--trigger", "after_list_refresh",
        "--check", "repeat_permission_check", "--expected", "forbidden_action_stays_denied", "--json",
    )
    py_pr = run_cli([sys.executable, str(CLI_PY)], *prev_args)
    nd_pr = run_cli([node_bin, str(AGENT_QA_JS)], *prev_args)
    assert py_pr.returncode == 0 and nd_pr.returncode == 0
    assert json.loads(py_pr.stdout) == json.loads(nd_pr.stdout)
    assert not (ws / ".synapse").exists()




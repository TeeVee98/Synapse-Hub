#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
tests/core/test_cli_contracts.py — Automated Contract Testing for Core CLI Tools
Validates that all tools registered in tools/tools_schema.json:
  1. Have valid existing executable Python script paths.
  2. Successfully respond to --help with exit code 0.
  3. Emit clean output with zero ModuleNotFoundError or unhandled tracebacks.
"""

import json
import os
import subprocess
import sys
import unittest

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))


def _probe_utf8(command, *, env=None, **kwargs):
    """Decode only on the calling thread so failures propagate with the stream name."""
    child_env = dict(os.environ if env is None else env)
    child_env["PYTHONIOENCODING"] = "utf-8"
    if isinstance(kwargs.get("input"), str):
        kwargs["input"] = kwargs["input"].encode("utf-8")
    result = subprocess.run(command, env=child_env, capture_output=True, **kwargs)
    tool = command[1] if len(command) > 1 else ""
    streams = {}
    for name in ("stdout", "stderr"):
        try:
            streams[name] = getattr(result, name).decode("utf-8").replace("\r\n", "\n")
        except UnicodeDecodeError as exc:
            raise ValueError(f"{command[0]} {tool} {name} invalid UTF-8 at byte {exc.start}") from exc
    return subprocess.CompletedProcess(result.args, result.returncode, **streams)


class TestCLIContracts(unittest.TestCase):
    """Test suite ensuring zero CLI breakage or missing module imports across core tools."""

    @classmethod
    def setUpClass(cls):
        schema_path = os.path.join(PROJECT_ROOT, "tools", "tools_schema.json")
        cls.assertTrue(os.path.isfile(schema_path), f"tools_schema.json missing at {schema_path}")
        with open(schema_path, "r", encoding="utf-8") as f:
            cls.schema = json.load(f)

    def test_tools_schema_structure(self):
        """Validates JSON schema structure and metadata."""
        self.assertIn("version", self.schema)
        self.assertIn("tools", self.schema)
        self.assertGreaterEqual(len(self.schema["tools"]), 10)

    def test_ai_upgrade_standalone_help(self):
        """Direct script execution must not depend on an editable installation or PYTHONPATH."""
        script = os.path.join(PROJECT_ROOT, self.schema["tools"]["ai_upgrade"]["path"])
        result = _probe_utf8([sys.executable, "-I", "-S", script, "--help"], cwd=SCRIPT_DIR, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--baseline-receipts", result.stdout)
        self.assertIn("--candidate-receipts", result.stdout)
        self.assertIn("--gate", result.stdout)

    def test_all_tools_exist_and_respond_to_help(self):
        """Verifies each registered tool responds to --help cleanly."""
        from concurrent.futures import ThreadPoolExecutor

        tools = self.schema["tools"]

        def _probe_tool(item):
            tool_name, tool_info = item
            rel_path = tool_info.get("path")
            if rel_path is None:
                return tool_name, "missing_path", ""
            abs_path = os.path.join(PROJECT_ROOT, rel_path)
            if not os.path.isfile(abs_path):
                return tool_name, "missing_file", abs_path
            res = _probe_utf8(
                [sys.executable, abs_path, "--help"],
                cwd=PROJECT_ROOT,
                timeout=15.0
            )
            return tool_name, "ok", res

        max_workers = min(8, os.cpu_count() or 4)
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            results = list(pool.map(_probe_tool, tools.items()))

        for tool_name, status, payload in results:
            if status == "missing_path":
                self.fail(f"Tool {tool_name} missing 'path'")
            if status == "missing_file":
                self.fail(f"Tool {tool_name} script not found: {payload}")
            res = payload
            self.assertEqual(
                res.returncode, 0,
                f"Tool '{tool_name}' failed --help with exit code {res.returncode}.\nStderr: {res.stderr}\nStdout: {res.stdout}"
            )
            combined = (res.stdout or "") + (res.stderr or "")
            self.assertNotIn(
                "ModuleNotFoundError", combined,
                f"Tool '{tool_name}' crashed with ModuleNotFoundError:\n{combined}"
            )
            self.assertNotIn(
                "Traceback (most recent call last):", combined,
                f"Tool '{tool_name}' crashed with unhandled exception:\n{combined}"
            )

    def test_npm_launcher_allowlist_parity_with_cli_parser(self):
        """P0-4: bin/agent-qa.js ALLOWLIST_SUBCOMMANDS must stay 1:1 synchronized with cli.py."""
        if PROJECT_ROOT not in sys.path:
            sys.path.insert(0, PROJECT_ROOT)
        from tools.core import cli

        parser = cli.build_parser("en")
        cmds = cli.get_registered_commands(parser, "en")
        cli_names = {c["name"] for c in cmds}
        for c in cmds:
            cli_names.update(c.get("aliases", []))

        res = _probe_utf8(
            [
                "node",
                "-e",
                "const m = require('./bin/agent-qa.js'); console.log(JSON.stringify(Array.from(m.ALLOWLIST_SUBCOMMANDS)));",
            ],
            cwd=PROJECT_ROOT,
            timeout=15.0,
        )
        self.assertEqual(res.returncode, 0, f"Failed to load ALLOWLIST_SUBCOMMANDS from bin/agent-qa.js: {res.stderr}")
        js_names = set(json.loads(res.stdout))

        missing_in_js = sorted(cli_names - js_names)
        phantom_in_js = sorted(js_names - cli_names)
        self.assertEqual(missing_in_js, [], f"CLI commands missing in bin/agent-qa.js: {missing_in_js}")
        self.assertEqual(phantom_in_js, [], f"Dead commands in bin/agent-qa.js missing from cli.py: {phantom_in_js}")
        for wf_cmd in ("debug", "manual", "ship", "teamwork"):
            self.assertIn(wf_cmd, cli_names, f"Missing workflow command '{wf_cmd}' in cli.py")
            self.assertIn(wf_cmd, js_names, f"Missing workflow command '{wf_cmd}' in bin/agent-qa.js")

    def test_workflow_subcommands_dispatch_and_schema(self):
        """Positive & Negative: New workflow subcommands respond to --help and stay synced in tools_schema.json."""
        self.assertTrue("workflow_cli" in self.schema["tools"], "workflow_cli missing from tools_schema.json")
        cli_script = os.path.join(PROJECT_ROOT, "tools", "core", "cli.py")
        for subcmd in ("debug", "manual", "ship", "teamwork"):
            res = _probe_utf8(
                [sys.executable, cli_script, subcmd, "--help"],
                cwd=PROJECT_ROOT,
                timeout=15.0,
            )
            self.assertEqual(res.returncode, 0, f"agent-qa {subcmd} --help failed:\n{res.stderr}\n{res.stdout}")

    def test_cli_specs_registry_uses_canonical_module_paths(self):
        """P2-3: Every module path in tools/core/cli_specs.json must use canonical tools.<domain>.<mod>."""
        import importlib.util

        specs_path = os.path.join(PROJECT_ROOT, "tools", "core", "cli_specs.json")
        with open(specs_path, "r", encoding="utf-8") as sf:
            specs = json.load(sf)

        registry = specs.get("registry", {})
        self.assertGreaterEqual(len(registry), 100)
        non_canonical = [k for k, v in registry.items() if not str(v[0]).startswith("tools.")]
        self.assertEqual(non_canonical, [], f"Non-canonical registry module paths found: {non_canonical[:10]}")

        if PROJECT_ROOT not in sys.path:
            sys.path.insert(0, PROJECT_ROOT)
        for cmd_key, target in registry.items():
            mod_name = target[0]
            spec = importlib.util.find_spec(mod_name)
            self.assertIsNotNone(spec, f"Canonical module '{mod_name}' for '{cmd_key}' cannot be resolved")

    def test_m4_native_js_update_routing_positive(self):
        """Positive: NATIVE_JS_SUBCOMMANDS includes 'update' alongside lint/fix/doctor/version/help."""
        import shutil
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node runtime unavailable")
        js_path = os.path.join(PROJECT_ROOT, "bin", "agent-qa.js")
        proc = _probe_utf8(
            [node_bin, "-e", f"const m = require({json.dumps(js_path)}); console.log(JSON.stringify([...m.NATIVE_JS_SUBCOMMANDS]));"],
            cwd=PROJECT_ROOT,
            timeout=10.0,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        native_cmds = set(json.loads(proc.stdout.strip()))
        self.assertIn("update", native_cmds)
        self.assertIn("lint", native_cmds)

    def test_m4_native_js_rejects_python_only_and_bad_flags_negative(self):
        """Negative: native-js engine rejects Python-only commands and unauthorized --py pass-through."""
        import shutil
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node runtime unavailable")
        js_path = os.path.join(PROJECT_ROOT, "bin", "agent-qa.js")
        bad = _probe_utf8(
            [node_bin, js_path, "--engine", "native-js", "mutate"],
            cwd=PROJECT_ROOT,
            timeout=10.0,
        )
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("update", bad.stderr)

    def test_m4_native_js_help_flag_boundary(self):
        """Boundary: --engine native-js --help succeeds cleanly with exit code 0."""
        import shutil
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node runtime unavailable")
        js_path = os.path.join(PROJECT_ROOT, "bin", "agent-qa.js")
        res = _probe_utf8(
            [node_bin, js_path, "--engine", "native-js", "--help"],
            cwd=PROJECT_ROOT,
            timeout=10.0,
        )
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_m4_pythonless_update_routes_without_python_error_resilience(self):
        """Resilience: Running 'agent-qa.js update' without Python does not emit 'Python 3.10+ is required'."""
        import shutil
        import tempfile
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node runtime unavailable")
        js_path = os.path.join(PROJECT_ROOT, "bin", "agent-qa.js")
        with tempfile.TemporaryDirectory() as td:
            link_path = os.path.join(td, "node.exe" if os.name == "nt" else "node")
            try:
                os.symlink(node_bin, link_path)
            except OSError:
                shutil.copy2(node_bin, link_path)
            env = dict(os.environ, PATH=td)
            res = _probe_utf8(
                [link_path, js_path, "update", "--check"],
                cwd=PROJECT_ROOT,
                env=env,
                timeout=10.0,
            )
            self.assertNotIn("Python 3.10+ is required", res.stderr)


if __name__ == "__main__":
    unittest.main()


def test_channel_update_cli_positive(tmp_path, monkeypatch, capsys):
    import time
    from tools.core import cli
    import update_sentinel as sentinel
    from unittest.mock import patch
    monkeypatch.setattr(sentinel, "CACHE_FILE", str(tmp_path / "cache.json"))
    next_ver = f"{sentinel.parse_semver(sentinel.get_local_version())[0] + 1}.0.0"
    sentinel.write_update_cache({"latest_remote_version": next_ver, "last_check_timestamp": time.time()})
    monkeypatch.setattr(sys, "argv", ["agent-qa", "update", "--status", "--json"])
    with patch.object(sentinel, "perform_update") as apply, patch.object(sentinel, "execute_update") as execute, patch.dict(os.environ, {}, clear=True):
        import pytest
        with pytest.raises(SystemExit) as exit:
            cli.main()
        assert exit.value.code == 0
        assert json.loads(capsys.readouterr().out)["state"] == "available"
        apply.assert_not_called()
        execute.assert_not_called()


def test_channel_update_cli_boundary(tmp_path):
    env = {**os.environ, "HOME": str(tmp_path), "AGENT_QA_OFFLINE": "1"}
    cmd = [sys.executable, os.path.join(PROJECT_ROOT, "tools/core/cli.py"), "update", "--check", "--json"]
    res = _probe_utf8(cmd, env=env, timeout=10)
    assert res.returncode == 2
    assert json.loads(res.stdout)["state"] == "offline"


def test_channel_update_cli_resilience(tmp_path):
    import time
    from tools.lint import update_sentinel
    from unittest.mock import patch
    cache = tmp_path / ".agent_memory" / "update_cache.json"
    with patch.object(update_sentinel, "CACHE_FILE", str(cache)):
        update_sentinel.write_update_cache({"latest_remote_version": "8.3.7", "last_check_timestamp": time.time()})
    env = {key: val for key, val in os.environ.items() if key not in ("AGENT_QA_OFFLINE", "SYNAPSE_OFFLINE", "CI", "GITHUB_ACTIONS")}
    env["HOME"] = str(tmp_path)
    for args in (["mcp"], ["mcp-serve"], ["--offline", "mcp"]):
        proc = _probe_utf8([sys.executable, os.path.join(PROJECT_ROOT, "tools/core/cli.py"), *args],
                              cwd=tmp_path, env=env,
                              input='{"jsonrpc":"2.0","id":9,"method":"initialize"}\n', timeout=15)
        assert proc.returncode == 0
        assert json.loads(proc.stdout)["id"] == 9


def test_channel_update_negative(tmp_path):
    env = {**os.environ, "HOME": str(tmp_path), "SYNAPSE_OFFLINE": "1"}
    res = _probe_utf8([sys.executable, os.path.join(PROJECT_ROOT, "tools/core/cli.py"), "update"],
                         env=env, cwd=tmp_path, timeout=10)
    assert res.returncode != 0
    assert "offline" in res.stderr.lower()


def test_channel_update_checked_cli_results(monkeypatch, capsys):
    from dataclasses import replace
    from unittest.mock import patch
    import pytest
    from tools.core import cli
    import update_sentinel as sentinel
    status = sentinel.ReleaseStatus("/owner", "5.0.0", None, "unknown", 0, True, None)
    for state, remote, available, code in (("unknown", "6.0.0", True, 1), ("current", "5.0.0", False, 0),
                                            ("current", None, False, 2), ("offline", None, False, 2)):
        with patch.object(sentinel, "read_status", return_value=replace(status, state=state)), patch.object(sentinel, "check_for_updates", return_value=(available, "5.0.0", remote)) as check:
            monkeypatch.setattr(sys, "argv", ["agent-qa", "update", "--check", "--json"])
            with pytest.raises(SystemExit) as exit:
                cli.main()
            assert exit.value.code == code
            data = json.loads(capsys.readouterr().out)
            assert data["observed_version"] == remote
            assert data["state"] == ("available" if available else ("unknown" if code == 2 and state != "offline" else state))
            check.assert_called_once_with(force=True, notify=False)


def test_channel_update_apply_and_invalid_flags(monkeypatch, capsys):
    import pytest
    from unittest.mock import patch
    from tools.core import cli
    import update_sentinel as sentinel
    for success in (True, False):
        result = sentinel.UpdateExecutionResultDTO(success, "pip", "5.0.0", "5.1.0")
        monkeypatch.setattr(sys, "argv", ["agent-qa", "update", "--json"])
        with patch.object(sentinel, "execute_update", return_value=result) as apply, pytest.raises(SystemExit) as exit:
            cli.main()
        assert exit.value.code == (0 if success else 1)
        assert json.loads(capsys.readouterr().out)["success"] is success
        apply.assert_called_once_with(silent=True)
    for flags in (["--status", "--check"], ["--bogus"]):
        monkeypatch.setattr(sys, "argv", ["agent-qa", "update", *flags])
        with patch.object(sentinel, "execute_update") as apply, pytest.raises(SystemExit) as exit:
            cli.main()
        assert exit.value.code == 2
        apply.assert_not_called()


# ---------------------------------------------------------------------------
# M7: Single-Source Node & Python CLI Allowlist Parity
# ---------------------------------------------------------------------------


def test_positive_node_python_cli_allowlist_single_source_parity():
    """Verify cli_specs.json::allowed_subcommands, bin/agent-qa.js, and Python CLI parser match 100%."""
    from tools.core import cli

    specs_path = os.path.join(PROJECT_ROOT, "tools", "core", "cli_specs.json")
    with open(specs_path, "r", encoding="utf-8") as fh:
        specs = json.load(fh)
    assert "allowed_subcommands" in specs, "cli_specs.json must define canonical 'allowed_subcommands'"
    spec_cmds = set(specs["allowed_subcommands"])

    parser = cli.build_parser("en")
    sub_actions = [a for a in parser._actions if hasattr(a, "choices") and isinstance(a.choices, dict)]
    py_cmds = set(sub_actions[0].choices.keys())
    assert spec_cmds == py_cmds, (
        f"cli_specs.json drift vs Python CLI: only_spec={sorted(spec_cmds - py_cmds)}, only_py={sorted(py_cmds - spec_cmds)}"
    )

    js_source = open(os.path.join(PROJECT_ROOT, "bin", "agent-qa.js"), "r", encoding="utf-8").read()
    assert "cli_specs.json" in js_source, "bin/agent-qa.js must load ALLOWLIST_SUBCOMMANDS from cli_specs.json"

    node_proc = _probe_utf8(
        ["node", "-e", "const m = require('./bin/agent-qa.js'); console.log(JSON.stringify(Array.from(m.ALLOWLIST_SUBCOMMANDS).sort()));"],
        cwd=PROJECT_ROOT,
        timeout=10,
        check=False,
    )
    assert node_proc.returncode == 0, f"Node require failed: {node_proc.stderr}"
    js_cmds = set(json.loads(node_proc.stdout))
    assert js_cmds == py_cmds


def test_negative_node_launcher_rejects_unauthorized_subcommand_and_corrupt_manifest(tmp_path):
    """Verify unauthorized commands and corrupted manifest files fail closed in bin/agent-qa.js."""
    proc = _probe_utf8(
        ["node", os.path.join(PROJECT_ROOT, "bin", "agent-qa.js"), "totally-bogus-cmd-xyz"],
        cwd=PROJECT_ROOT,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 2
    assert "unknown command" in proc.stderr.lower()

    bad_manifest = tmp_path / "bad_specs.json"
    bad_manifest.write_text("{invalid", encoding="utf-8")
    load_proc = _probe_utf8(
        [
            "node",
            "-e",
            "const m = require('./bin/agent-qa.js'); m.loadAllowlistSubcommands(process.argv[1]);",
            str(bad_manifest),
        ],
        cwd=PROJECT_ROOT,
        timeout=10,
        check=False,
    )
    assert load_proc.returncode != 0


def test_boundary_node_allowlist_sorted_unique_non_empty():
    """Verify canonical allowed_subcommands in cli_specs.json is sorted, unique, and non-empty."""
    specs_path = os.path.join(PROJECT_ROOT, "tools", "core", "cli_specs.json")
    with open(specs_path, "r", encoding="utf-8") as fh:
        specs = json.load(fh)
    allowed = specs.get("allowed_subcommands", [])
    assert len(allowed) >= 200
    assert allowed == sorted(set(allowed))


def test_cli_node_launcher_help_contract():
    """Verify node bin/agent-qa.js --help exits 0 cleanly."""
    proc = _probe_utf8(
        ["node", os.path.join(PROJECT_ROOT, "bin", "agent-qa.js"), "--help"],
        cwd=PROJECT_ROOT,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, f"node bin/agent-qa.js --help failed: {proc.stderr}"
    assert "agent-qa" in proc.stdout.lower()


class TestEntrypointPair(unittest.TestCase):
    """Shared contracts, allowing the Node launcher's own authentication errors."""

    def setUp(self):
        from importlib.util import find_spec
        self.assertIsNotNone(find_spec("cli_entrypoints"))
        import cli_entrypoints
        self.pair = lambda *args: cli_entrypoints.probe(_probe_utf8, *args)

    def test_entrypoint_pair_positive_version_and_help(self):
        with open(os.path.join(PROJECT_ROOT, "package.json"), encoding="utf8") as package:
            manifest = json.load(package)
        version = "v" + manifest["version"]
        for command in ("--help", "--version"):
            pair = self.pair(command)
            self.assertEqual(list(pair), ["python", "node"])
            for response in pair.values():
                self.assertEqual(response.returncode, 0, response.stderr)
                self.assertIn(version, response.stdout)
                self.assertIn("synapse hub", response.stdout.lower())
                if command == "--help":
                    self.assertIn("usage", response.stdout.lower())
        self.assertEqual(pair["python"].stdout, pair["node"].stdout)

    def test_entrypoint_pair_negative_unknown(self):
        unknown = "invalid-subcommand-qa"
        for result in self.pair(unknown).values():
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(unknown, result.stdout + result.stderr)
            self.assertNotIn("Traceback", result.stdout + result.stderr)

    def test_entrypoint_pair_boundary_missing_task(self):
        for result in self.pair("super-plan", "route").values():
            self.assertEqual(result.returncode, 2)
            self.assertIn("--task", result.stderr)

    def test_entrypoint_pair_cli_json_and_lazy_imports(self):
        pair = self.pair("super-plan", "ambiguity-check", "--task", "Validate CLI help", "--json")
        for result in pair.values():
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {"task": "Validate CLI help",
                                                        "has_ambiguity": False, "questions": []})
        child = _probe_utf8([sys.executable, "-c",
                             "import json,sys,tools.core.cli; print(json.dumps(list(sys.modules)))"],
                            cwd=PROJECT_ROOT, timeout=15)
        self.assertEqual(child.returncode, 0, child.stderr)
        self.assertTrue({"tools.mcp.mcp_server", "tools.orchestration.solo_runner",
                         "tools.core.verify_all"}.isdisjoint(json.loads(child.stdout)))

    def test_entrypoint_pair_resilience_launch_isolation(self):
        from unittest.mock import Mock
        import cli_entrypoints
        run = Mock()
        cli_entrypoints.probe(run, "info", "--json")
        self.assertEqual(run.call_count, 2)
        for call in run.call_args_list:
            self.assertEqual(call.args[0][-2:], ["info", "--json"])
            self.assertEqual(call.kwargs["env"]["SYNAPSE_AUTO_SYNC_HOSTS"], "0")
            self.assertEqual(call.kwargs["env"]["SYNAPSE_OFFLINE"], "1")
            self.assertEqual(call.kwargs["timeout"], 30)


def test_missing_profile_layer_guard(monkeypatch, capsys):
    """M1: Unified ADR-0070 missing-layer classifier handles optional, experimental, third-party, and empty names."""
    from tools.core import cli, cli_runtime

    opt_msg = cli_runtime.format_missing_profile_layer_error("ui", "tools.contrib.ui_server")
    assert opt_msg is not None and "optional.zip" in opt_msg and "tools.contrib.ui_server" in opt_msg

    alm_msg = cli_runtime.format_missing_profile_layer_error("sync-jira", "tools.alm.alm_bridge")
    assert alm_msg is not None and "optional.zip" in alm_msg

    exp_msg = cli_runtime.format_missing_profile_layer_error("gym-eval", "tools.orchestration.browsergym_eval")
    assert exp_msg is not None and "experimental.zip" in exp_msg and "tools.orchestration.browsergym_eval" in exp_msg

    # Negative: unrelated third-party packages must NOT be misclassified as profile layers
    assert cli_runtime.format_missing_profile_layer_error("export-excel", "nonexistent_third_party_pkg") is None
    # Boundary: None, blank, and whitespace return None
    assert cli_runtime.format_missing_profile_layer_error("ui", None) is None
    assert cli_runtime.format_missing_profile_layer_error("ui", "") is None
    assert cli_runtime.format_missing_profile_layer_error("ui", "   ") is None

    # CLI integration: main() prints layer guidance to stderr and exits 2
    def _boom(_args):
        raise ModuleNotFoundError(
            "No module named 'tools.orchestration.browsergym_eval'",
            name="tools.orchestration.browsergym_eval",
        )

    import argparse

    fake_parser = argparse.ArgumentParser()
    fake_parser.lang = "en"
    sub = fake_parser.add_subparsers(dest="subcommand")
    p_gym = sub.add_parser("gym-eval")
    p_gym.set_defaults(func=_boom)

    monkeypatch.setattr(cli, "resolve_python_fast_dispatch", lambda _argv: cli.PythonFastDispatchPlan(mode="full_parser"))
    monkeypatch.setattr(cli, "build_parser", lambda _lang="en": fake_parser)
    monkeypatch.setattr(sys, "argv", ["synapse-hub", "gym-eval"])
    try:
        cli.main()
        raise AssertionError("Expected SystemExit(2)")
    except SystemExit as exc:
        assert exc.code == 2
    err = capsys.readouterr().err
    assert "experimental.zip" in err
    assert "gym-eval" in err

    # Direct-dispatch path also prints ADR-0070 experimental.zip guidance and returns 2
    import importlib

    def _missing_import(mod_name: str):
        raise ModuleNotFoundError(f"No module named '{mod_name}'", name=mod_name)

    monkeypatch.setattr(importlib, "import_module", _missing_import)
    plan = cli.PythonFastDispatchPlan(
        mode="direct_subcommand",
        subcommand="gym-eval",
        module_path="tools.orchestration.browsergym_eval",
        entrypoint="main",
        forwarded_args=(),
    )
    rc = cli._execute_direct_dispatch_plan(plan)
    assert rc == 2
    direct_err = capsys.readouterr().err
    assert "experimental.zip" in direct_err
    assert "gym-eval" in direct_err

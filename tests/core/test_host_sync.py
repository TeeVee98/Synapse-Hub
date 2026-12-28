#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_host_sync.py — Unit & Contract Tests for Multi-Host Global Auto-Sync
Covers 4 mandatory scenarios:
  1. Positive: Auto-detects installed AI hosts (Codex, Antigravity, Claude, Cursor, Windsurf),
     syncs rules/skills/MCP non-destructively, idempotent second run, and clean uninstall.
  2. Negative: Fail-closed on corrupt TOML/JSON and symlinked targets; skips uninstalled hosts;
     respects SYNAPSE_AUTO_SYNC_HOSTS=0 disable switch.
  3. Boundary: Preserves existing user rules outside managed markers, preserves unrelated MCP
     servers & Codex native skills, dry-run makes zero disk mutations, legacy missing-baseline
     Synapse skill files are adopted cleanly without blocking upgrades.
  4. CLI & Trigger Contracts: --check, --dry-run, --hosts, --mcp-source, --uninstall, --json,
     and auto_sync_global_hosts_if_stale digest short-circuiting.
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_host_sync():
    try:
        return importlib.import_module("tools.core.host_sync")
    except ImportError:
        return None


class TestCodexBridgeUpgrade(unittest.TestCase):
    def setUp(self):
        self.hs = _load_host_sync()
        self.assertIsNotNone(self.hs)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "AGENTS.md"
        self.legacy = (REPO_ROOT / "templates/ai_bridges/AGENTS.md").read_text(encoding="utf-8").rstrip("\n")
        self.start = "<!-- SYNAPSE-HUB:BRIDGE:START -->"
        self.end = "<!-- SYNAPSE-HUB:BRIDGE:END -->"
        self.block = f"{self.start}\n{self.legacy}\n{self.end}\n"

    def test_positive_adopts_unmarked_template_once(self):
        self.path.write_bytes(self.legacy.encode())
        sync = self.hs.upsert_managed_markdown
        self.assertTrue(sync(self.path, self.legacy)[0])
        self.assertEqual(self.path.read_bytes(), self.block.encode())
        self.assertEqual(sync(self.path, self.legacy), (False, "unchanged"))

    def test_boundary_repairs_duplicate_on_template_change_with_crlf_notes(self):
        old = f"# Personal rules\n\n{self.legacy}\n\n{self.block}\n# My footer\n"
        self.path.write_bytes(old.replace("\n", "\r\n").encode())
        self.hs.upsert_managed_markdown(self.path, "# Updated rules")
        expected = f"# Personal rules\n\n{self.start}\n# Updated rules\n{self.end}\n\n# My footer\n"
        self.assertEqual(self.path.read_bytes(), expected.replace("\n", "\r\n").encode())
        self.assertEqual(self.hs.upsert_managed_markdown(self.path, "# Updated rules"), (False, "unchanged"))

    def test_negative_preserves_modified_template_and_other_hosts(self):
        edited = self.legacy.replace("Python 3.10+", "Python 3.12+")
        self.assertNotEqual(edited, self.legacy)
        for name, text in (("AGENTS.md", edited), ("CLAUDE.md", self.legacy)):
            with self.subTest(name=name):
                path = self.path.with_name(name)
                path.write_bytes(text.encode())
                self.hs.upsert_managed_markdown(path, self.legacy)
                self.assertEqual(path.read_bytes(), f"{text}\n\n{self.block}".encode())

    def test_preserves_notes_between_legacy_and_managed_copies(self):
        notes = "# Personal workflow\nKeep the local test command.\n\n"
        self.path.write_bytes(f"{self.legacy}\n{notes}{self.block}".encode())
        self.hs.upsert_managed_markdown(self.path, self.legacy)
        self.assertEqual(self.path.read_bytes(), (notes + self.block).encode())

    def test_resilience_dry_run_reports_stale_duplicate_without_writing(self):
        original = f"{self.legacy}\n\n{self.block}".encode()
        self.path.write_bytes(original)
        sync = self.hs.upsert_managed_markdown
        self.assertTrue(sync(self.path, self.legacy, dry_run=True)[0])
        self.assertEqual(self.path.read_bytes(), original)
        self.assertTrue(sync(self.path, self.legacy)[0])
        self.assertEqual(self.path.read_bytes(), self.block.encode())
        self.assertFalse(sync(self.path, self.legacy, dry_run=True)[0])


class TestHostSyncPositive(unittest.TestCase):
    """Positive scenario tests: detection, multi-host sync, idempotency, uninstall."""

    def test_switching_mcp_source_keeps_five_hosts_compatible(self):
        hs = _load_host_sync()
        paths = {
            "codex": ".codex/config.toml",
            "claude": ".claude.json",
            "cursor": ".cursor/mcp.json",
            "windsurf": ".codeium/windsurf/mcp_config.json",
        }
        native = {"command": "node", "args": ["personal.js"]}
        with tempfile.TemporaryDirectory(prefix="hub hosts ") as tmp:
            home = Path(tmp)
            (home / ".gemini").mkdir()
            (home / ".claude").mkdir()
            for host, relative in paths.items():
                path = home / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                content = (
                    '[mcp_servers.personal]\ncommand = "node"\nargs = ["personal.js"]\n'
                    if host == "codex" else json.dumps({"mcpServers": {"personal": native}})
                )
                path.write_text(content, encoding="utf-8")

            for source in ("local", "npx", "local"):
                report = hs.sync_global_hosts(home_dir=home, mcp_source=source)
                self.assertEqual({h.host for h in report.hosts}, {*paths, "antigravity"})
                for outcome in report.hosts:
                    self.assertIn(outcome.status, ("synced", "up_to_date"), outcome)
                    self.assertFalse(outcome.conflicts)
                for host, relative in paths.items():
                    with self.subTest(host=host, source=source):
                        self._check_server(hs, home / relative, host, source, native)
                plugin = home / ".gemini/config/plugins/synapse-hub"
                for manifest in ("plugin.json", "agents_manifest.json", ".synapse-owner.json"):
                    meta = json.loads((plugin / manifest).read_text(encoding="utf-8"))
                    self.assertEqual(meta["version"], report.hub_version, manifest)
                self.assertEqual(
                    json.loads((plugin / "plugin.json").read_text(encoding="utf-8")).get("logo"),
                    "assets/logo.svg",
                )
                self.assertTrue((plugin / "assets" / "logo.svg").is_file())
                self.assertTrue(any((plugin / "skills").rglob("SKILL.md")))

    def _check_server(self, hs, path, host, source, native):
        raw = path.read_text(encoding="utf-8")
        servers = (hs.loads_toml(raw)["mcp_servers"] if host == "codex"
                   else json.loads(raw)["mcpServers"])
        self.assertEqual(servers["personal"], native)
        config = servers["synapse-hub"]
        self.assertEqual(config["env"]["SYNAPSE_MODE"], "client")
        self.assertEqual(config["env"]["PYTHONIOENCODING"], "utf-8")
        if source == "local":
            self.assertEqual(Path(config["command"]).resolve(), Path(sys.executable).resolve())
            self.assertEqual(config["args"], [(REPO_ROOT / "tools/mcp/mcp_server.py").as_posix()])
        else:
            self.assertEqual(config["command"], "npx")
            self.assertEqual(config["args"], ["-y", "@teevee98/synapse-hub", "mcp"])

    def test_positive_detects_and_syncs_all_five_hosts_idempotently(self):
        hs = _load_host_sync()
        self.assertIsNotNone(hs, "tools.core.host_sync module must exist")

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            # Simulate all 5 AI hosts installed with existing user configs
            (home / ".codex").mkdir()
            (home / ".codex" / "config.toml").write_text(
                'model = "gpt-6"\n\n[desktop]\nappearanceTheme = "dark"\n',
                encoding="utf-8",
            )
            (home / ".agents" / "skills" / "native-codex-skill").mkdir(parents=True)
            (home / ".agents" / "skills" / "native-codex-skill" / "SKILL.md").write_text(
                "---\nname: native-codex-skill\n---\n# Keep me\n",
                encoding="utf-8",
            )
            (home / ".gemini").mkdir()
            (home / ".claude").mkdir()
            (home / ".claude" / "CLAUDE.md").write_text("# My Personal Claude Rules\n", encoding="utf-8")
            (home / ".claude.json").write_text(
                json.dumps({"mcpServers": {"other": {"command": "node", "args": ["x.js"]}}}),
                encoding="utf-8",
            )
            (home / ".cursor").mkdir()
            (home / ".cursor" / "mcp.json").write_text(
                json.dumps({"mcpServers": {"playwright": {"command": "npx", "args": ["pw"]}}}),
                encoding="utf-8",
            )
            (home / ".codeium" / "windsurf").mkdir(parents=True)

            detected = hs.detect_installed_hosts(home_dir=home)
            self.assertEqual(set(detected), {"codex", "antigravity", "claude", "cursor", "windsurf"})

            report = hs.sync_global_hosts(home_dir=home, mcp_source="local")
            self.assertEqual(len(report.hosts), 5)
            for item in report.hosts:
                self.assertIn(item.status, ("synced", "up_to_date"), f"Host {item.host} failed: {item}")
                self.assertEqual(item.conflicts, (), f"Unexpected conflicts on {item.host}: {item.conflicts}")

            # Codex checks: AGENTS.md, config.toml valid TOML with client mode, native skill intact
            codex_cfg = hs.loads_toml((home / ".codex" / "config.toml").read_text(encoding="utf-8"))
            self.assertEqual(codex_cfg["model"], "gpt-6")
            self.assertEqual(codex_cfg["desktop"]["appearanceTheme"], "dark")
            self.assertEqual(codex_cfg["mcp_servers"]["synapse-hub"]["env"]["SYNAPSE_MODE"], "client")
            self.assertTrue((home / ".codex" / "AGENTS.md").is_file())
            self.assertIn("SYNAPSE-HUB:BRIDGE:START", (home / ".codex" / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertTrue((home / ".agents" / "skills" / "native-codex-skill" / "SKILL.md").is_file())
            self.assertTrue((home / ".agents" / "skills" / ".synapse-managed.json").is_file())

            # Antigravity checks
            self.assertTrue((home / ".gemini" / "config" / "plugins" / "synapse-hub" / "plugin.json").is_file())

            # Claude checks: personal rules preserved + MCP other server preserved
            claude_md = (home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8")
            self.assertIn("# My Personal Claude Rules", claude_md)
            self.assertIn("SYNAPSE-HUB:BRIDGE:START", claude_md)
            claude_json = json.loads((home / ".claude.json").read_text(encoding="utf-8"))
            self.assertIn("other", claude_json["mcpServers"])
            self.assertIn("synapse-hub", claude_json["mcpServers"])

            # Cursor & Windsurf checks
            cursor_json = json.loads((home / ".cursor" / "mcp.json").read_text(encoding="utf-8"))
            self.assertIn("playwright", cursor_json["mcpServers"])
            self.assertIn("synapse-hub", cursor_json["mcpServers"])
            ws_json = json.loads((home / ".codeium" / "windsurf" / "mcp_config.json").read_text(encoding="utf-8"))
            self.assertIn("synapse-hub", ws_json["mcpServers"])
            self.assertTrue((home / ".codeium" / "windsurf" / "memories" / "global_rules.md").is_file())

            # Idempotent second run reports up_to_date with zero changed files
            second = hs.sync_global_hosts(home_dir=home, mcp_source="local")
            for item in second.hosts:
                self.assertEqual(item.status, "up_to_date", f"Second run mutated {item.host}: {item.changed}")
                self.assertEqual(item.changed, ())

            # Uninstall cleans Synapse assets while preserving user configs & native skills
            removed = hs.uninstall_global_hosts(home_dir=home)
            self.assertTrue(all(h.status in ("uninstalled", "skipped") for h in removed.hosts))
            self.assertFalse((home / ".codex" / "AGENTS.md").exists())
            self.assertTrue((home / ".agents" / "skills" / "native-codex-skill" / "SKILL.md").is_file())
            codex_after = hs.loads_toml((home / ".codex" / "config.toml").read_text(encoding="utf-8"))
            self.assertNotIn("synapse-hub", codex_after.get("mcp_servers", {}))
            self.assertEqual(codex_after["model"], "gpt-6")
            claude_after = (home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8")
            self.assertIn("# My Personal Claude Rules", claude_after)
            self.assertNotIn("SYNAPSE-HUB:BRIDGE:START", claude_after)
            cursor_after = json.loads((home / ".cursor" / "mcp.json").read_text(encoding="utf-8"))
            self.assertIn("playwright", cursor_after["mcpServers"])
            self.assertNotIn("synapse-hub", cursor_after["mcpServers"])


class TestHostSyncNegativeAndBoundary(unittest.TestCase):
    """Negative and boundary tests: fail-closed corrupt files, dry-run, env guard, legacy adopt."""

    def test_negative_corrupt_toml_and_json_fail_closed_without_clobbering(self):
        hs = _load_host_sync()
        self.assertIsNotNone(hs, "tools.core.host_sync module must exist")

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".codex").mkdir()
            bad_toml = "model = [unterminated\n"
            (home / ".codex" / "config.toml").write_text(bad_toml, encoding="utf-8")

            (home / ".cursor").mkdir()
            bad_json = "{corrupt json"
            (home / ".cursor" / "mcp.json").write_text(bad_json, encoding="utf-8")

            report = hs.sync_global_hosts(home_dir=home, hosts=["codex", "cursor"])
            by_host = {h.host: h for h in report.hosts}
            self.assertEqual(by_host["codex"].status, "error")
            self.assertEqual(by_host["cursor"].status, "error")
            # Original corrupt files untouched
            self.assertEqual((home / ".codex" / "config.toml").read_text(encoding="utf-8"), bad_toml)
            self.assertEqual((home / ".cursor" / "mcp.json").read_text(encoding="utf-8"), bad_json)

    def test_boundary_dry_run_makes_zero_disk_changes_and_skips_uninstalled(self):
        hs = _load_host_sync()
        self.assertIsNotNone(hs, "tools.core.host_sync module must exist")

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".cursor").mkdir()
            report = hs.sync_global_hosts(home_dir=home, dry_run=True, mcp_source="npx")
            self.assertEqual([h.host for h in report.hosts], ["cursor"])
            self.assertEqual(report.hosts[0].status, "would_sync")
            self.assertFalse((home / ".cursor" / "mcp.json").exists())

    def test_boundary_auto_sync_digest_short_circuit_and_env_opt_out(self):
        hs = _load_host_sync()
        self.assertIsNotNone(hs, "tools.core.host_sync module must exist")

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".cursor").mkdir()

            with patch.dict(os.environ, {"SYNAPSE_AUTO_SYNC_HOSTS": "0"}, clear=False):
                off_res = hs.auto_sync_global_hosts_if_stale(home_dir=home)
                self.assertFalse(off_res["synced"])
                self.assertEqual(off_res["reason"], "disabled_by_env")

            with patch.dict(os.environ, {"SYNAPSE_AUTO_SYNC_HOSTS": "1"}, clear=False):
                first = hs.auto_sync_global_hosts_if_stale(home_dir=home)
                self.assertTrue(first["synced"])
                second = hs.auto_sync_global_hosts_if_stale(home_dir=home)
                self.assertFalse(second["synced"])
                self.assertEqual(second["reason"], "up_to_date")

    @patch.dict(os.environ, {"SYNAPSE_AUTO_SYNC_HOSTS": "1"})
    def test_sync_state_positive_new_host_and_negative_partial_retry(self):
        hs = _load_host_sync()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".cursor").mkdir()
            sync = hs.auto_sync_global_hosts_if_stale
            self.assertTrue(sync(home_dir=home)["synced"])
            state = home / hs.STATE_FILENAME
            before = state.read_bytes()
            ws = home / ".codeium" / "windsurf"
            ws.mkdir(parents=True)
            self.assertEqual(sync(home_dir=home, exclude_hosts=["windsurf"])["reason"], "up_to_date")
            cfg = ws / "mcp_config.json"
            cfg.write_text("{", encoding="utf8")
            self.assertEqual(sync(home_dir=home)["reason"], "partial_error")
            self.assertEqual(state.read_bytes(), before)
            cfg.write_text("{}", encoding="utf8")
            self.assertEqual(set(sync(home_dir=home)["hosts"]), {"cursor", "windsurf"})
            self.assertIn("synapse-hub", json.loads(cfg.read_text("utf8"))["mcpServers"])
            skipped = sync(home_dir=home)
            self.assertEqual(skipped["reason"], "up_to_date")
            self.assertIs(skipped["synced"], False)
            for invalid in (None, {}, ["cursor", {}], "cursor,windsurf"):
                data = json.loads(state.read_text("utf8"))
                data["hosts"] = invalid
                state.write_text(json.dumps(data), encoding="utf8")
                self.assertTrue(sync(home_dir=home)["synced"])

    @patch.dict(os.environ, {"SYNAPSE_AUTO_SYNC_HOSTS": "1"})
    def test_sync_state_resilience_recheck_after_lock_acquisition(self):
        hs = _load_host_sync()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            skipped = hs.auto_sync_global_hosts_if_stale(home_dir=home)
            self.assertEqual(skipped["reason"], "no_hosts_detected")
            self.assertIs(skipped["synced"], False)
            (home / ".cursor").mkdir()
            with patch.object(hs, "FileLock") as lock:
                lock.return_value.__enter__.side_effect = lambda: hs.sync_global_hosts(home_dir=home)
                skipped = hs.auto_sync_global_hosts_if_stale(home_dir=home)
                self.assertEqual(skipped["reason"], "up_to_date")
                self.assertIs(skipped["synced"], False)
            self.assertTrue(hs.auto_sync_global_hosts_if_stale(home_dir=home, force=True)["synced"])

    @patch.dict(os.environ, {"SYNAPSE_AUTO_SYNC_HOSTS": "1"})
    def test_sync_state_boundary_digest_and_cli_exclusions(self):
        hs = _load_host_sync()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".cursor").mkdir()
            state = home / hs.STATE_FILENAME
            state.write_text(json.dumps({"hub_digest": "old", "hosts": ["cursor"]}), encoding="utf8")
            result = hs.auto_sync_global_hosts_if_stale(home_dir=home, exclude_hosts=[None, "  "])
            self.assertEqual(result["reason"], "synced")
            self.assertEqual(json.loads(state.read_text("utf8"))["hub_digest"], hs.compute_global_sync_digest())
            with patch.object(hs, "detect_installed_hosts", side_effect=[["windsurf"], []]):
                skipped = hs.auto_sync_global_hosts_if_stale(home_dir=home)
                self.assertEqual(skipped["reason"], "no_hosts_detected")
                self.assertIs(skipped["synced"], False)

    def test_boundary_legacy_synapse_skill_missing_baseline_is_adopted(self):
        hs = _load_host_sync()
        self.assertIsNotNone(hs, "tools.core.host_sync module must exist")

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".codex").mkdir()
            legacy_skill_dir = home / ".agents" / "skills" / "lean-code-ladder"
            legacy_skill_dir.mkdir(parents=True)
            (legacy_skill_dir / "SKILL.md").write_text(
                "---\nname: lean-code-ladder\n---\n# Old Synapse Hub Skill by Thế Vị (@TeeVee98)\n",
                encoding="utf-8",
            )
            # Legacy manifest lists skill in skills[] but omits lean-code-ladder/SKILL.md from baselines
            (home / ".agents" / "skills" / ".synapse-managed.json").write_text(
                json.dumps({
                    "hub_version": "5.4.2",
                    "managed_by": "synapse-hub",
                    "profile": "full",
                    "skills": ["lean-code-ladder"],
                    "baselines": {},
                }),
                encoding="utf-8",
            )
            report = hs.sync_global_hosts(home_dir=home, hosts=["codex"], mcp_source="local")
            codex_res = report.hosts[0]
            self.assertEqual(codex_res.status, "synced")
            self.assertEqual(codex_res.conflicts, ())
            updated_text = (legacy_skill_dir / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("7-Rung", updated_text)


class TestHostSyncCliAndIntegration(unittest.TestCase):
    """CLI flag contracts and JSON output verification."""

    def test_cli_upgrades_legacy_codex_rules_with_notes(self):
        hs = _load_host_sync()
        self.assertIsNotNone(hs)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".codex" / "AGENTS.md"
            path.parent.mkdir()
            template = (REPO_ROOT / "templates/ai_bridges/AGENTS.md").read_text(encoding="utf-8").strip()
            path.write_bytes(f"# Local\n\n{template}\n\n# Keep this\n".encode())
            args = ["host_sync.py", "--home", tmp, "--hosts", "codex", "--quiet"]
            with patch.object(sys, "argv", args):
                self.assertEqual(hs.main(), 0)
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count(template), 1)
            self.assertTrue(text.startswith("# Local\n\n<!-- SYNAPSE-HUB:BRIDGE:START -->"))
            self.assertTrue(text.endswith("<!-- SYNAPSE-HUB:BRIDGE:END -->\n\n# Keep this\n"))
            with patch.object(sys, "argv", args + ["--check"]):
                self.assertEqual(hs.main(), 0)

    def test_cli_check_dry_run_and_json_flags(self):
        hs = _load_host_sync()
        self.assertIsNotNone(hs, "tools.core.host_sync module must exist")

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".cursor").mkdir()

            with patch.object(
                sys,
                "argv",
                ["host_sync.py", "--home", str(home), "--check", "--json"],
            ):
                rc_check = hs.main()
            # --check exits 1 when drift/missing sync is detected
            self.assertEqual(rc_check, 1)

            with patch.object(
                sys,
                "argv",
                ["host_sync.py", "--home", str(home), "--mcp-source", "npx", "--json"],
            ):
                rc_sync = hs.main()
            self.assertEqual(rc_sync, 0)

            cfg = json.loads((home / ".cursor" / "mcp.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["mcpServers"]["synapse-hub"]["command"], "npx")

            with patch.object(
                sys,
                "argv",
                ["host_sync.py", "--home", str(home), "--check", "--json"],
            ):
                rc_after = hs.main()
            self.assertEqual(rc_after, 0)

    def test_pure_primitives_immutability_digest_and_markdown_edge_cases(self):
        hs = _load_host_sync()
        self.assertIsNotNone(hs, "tools.core.host_sync module must exist")

        # 1. DTO immutability (frozen=True)
        outcome = hs.HostSyncOutcome("codex", True, "synced")
        with self.assertRaises(dataclasses.FrozenInstanceError):
            outcome.status = "mutated"  # type: ignore[misc]
        report = hs.GlobalSyncReport("5.7.4", "abc", "local", False, (outcome,))
        with self.assertRaises(dataclasses.FrozenInstanceError):
            report.dry_run = True  # type: ignore[misc]

        # 2. resolve_mcp_command auto vs local vs npx
        with tempfile.TemporaryDirectory() as tmp:
            plain_root = Path(tmp)
            src_local, cfg_local = hs.resolve_mcp_command("local", hub_root=plain_root)
            self.assertEqual(src_local, "local")
            self.assertIn("mcp_server.py", cfg_local["args"][0])

            src_auto_npx, cfg_auto_npx = hs.resolve_mcp_command("auto", hub_root=plain_root)
            self.assertEqual(src_auto_npx, "npx")
            self.assertEqual(cfg_auto_npx["command"], "npx")

            src_auto_local, _ = hs.resolve_mcp_command("auto", hub_root=REPO_ROOT)
            self.assertEqual(src_auto_local, "local")

            # 2b. resolve_mcp_command local interpreter resolution (macOS/GUI-safe + frozen fallback)
            self.assertEqual(cfg_local["command"], sys.executable)
            _, cfg_explicit = hs.resolve_mcp_command("local", hub_root=plain_root, python_executable="/opt/custom/python3")
            self.assertEqual(cfg_explicit["command"], "/opt/custom/python3")
            _, cfg_blank = hs.resolve_mcp_command("local", hub_root=plain_root, python_executable="   ")
            self.assertEqual(cfg_blank["command"], sys.executable)

            with patch.object(hs.sys, "frozen", True, create=True), \
                 patch.object(hs.shutil, "which", side_effect=lambda name: "/opt/homebrew/bin/python3" if name == "python3" else None):
                _, cfg_frozen = hs.resolve_mcp_command("local", hub_root=plain_root)
                self.assertEqual(cfg_frozen["command"], "/opt/homebrew/bin/python3")

            with patch.object(hs.sys, "executable", ""), \
                 patch.object(hs.shutil, "which", return_value=None):
                _, cfg_fallback = hs.resolve_mcp_command("local", hub_root=plain_root)
                self.assertEqual(cfg_fallback["command"], "python3")

            # 3. compute_global_sync_digest exact hash contract (version + rel path + NUL + bytes + NUL)
            (plain_root / "skills_index.json").write_bytes(b'{"skills": []}')
            with patch.object(hs.setup_project, "_resolve_hub_pkg_version", return_value="9.9.9"):
                d_exact = hs.compute_global_sync_digest(hub_root=plain_root)
                expected_hasher = hashlib.sha256()
                expected_hasher.update(b"9.9.9")
                expected_hasher.update(b"skills_index.json\0" + b'{"skills": []}\0')
                self.assertEqual(d_exact, expected_hasher.hexdigest())

            # 4. upsert_managed_markdown create default dry_run=False and partial-marker boundary
            md_path = plain_root / "AGENTS.md"
            changed, action = hs.upsert_managed_markdown(md_path, "# Hub Rules")
            self.assertTrue(changed)
            self.assertEqual(action, "created")
            self.assertTrue(md_path.is_file())

            partial_path = plain_root / "PARTIAL.md"
            partial_path.write_text(f"{hs.setup_project._MD_BRIDGE_START}\n# Orphan start only\n", encoding="utf-8")
            p_changed, p_action = hs.upsert_managed_markdown(partial_path, "# Clean Block")
            self.assertTrue(p_changed)
            self.assertEqual(p_action, "appended")
            self.assertIn(hs.setup_project._MD_BRIDGE_END, partial_path.read_text(encoding="utf-8"))

    def test_py310_toml_fallback_positive_negative_and_boundary(self):
        hs = _load_host_sync()
        self.assertIsNotNone(hs, "tools.core.host_sync module must exist")
        self.assertTrue(hasattr(hs, "loads_toml"), "host_sync must expose Python 3.10-safe loads_toml")
        self.assertTrue(hasattr(hs, "TOMLDecodeError"), "host_sync must expose TOMLDecodeError")
        if hs._toml_mod is not None:
            self.assertIs(hs.TOMLDecodeError, hs._toml_mod.TOMLDecodeError)

        sample_toml = (
            '# Leading comment\n'
            'model = "gpt-6" # trailing comment\n'
            'note = "hash # inside string"\n'
            'escaped = "say \\"hi #1\\"" # comment after escaped quote\n'
            "literal = 'keep # literal' # comment after single-quoted string\n"
            'enabled = true\n'
            'disabled = false\n'
            'retries = 3\n'
            'ratio = 1.5\n'
            'empty_arr = []\n'
            'inline = { a = "x", b = 2 }\n'
            '\n'
            '[desktop]\n'
            'appearanceTheme = "dark"\n'
            '\n'
            '[mcp_servers.synapse-hub]\n'
            'command = "python"\n'
            'args = ["tools/mcp/mcp_server.py", "--flag"]\n'
            '\n'
            '[mcp_servers.synapse-hub.env]\n'
            'SYNAPSE_MODE = "client"\n'
            '\n'
            '[[items]]\n'
            'name = "first"\n'
        )
        with patch.object(hs, "_toml_mod", None):
            # Positive
            parsed = hs.loads_toml(sample_toml)
            self.assertEqual(parsed["model"], "gpt-6")
            self.assertEqual(parsed["note"], "hash # inside string")
            self.assertEqual(parsed["escaped"], 'say "hi #1"')
            self.assertEqual(parsed["literal"], "keep # literal")
            self.assertIs(parsed["enabled"], True)
            self.assertIs(parsed["disabled"], False)
            self.assertEqual(parsed["retries"], 3)
            self.assertEqual(parsed["ratio"], 1.5)
            self.assertEqual(parsed["empty_arr"], [])
            self.assertEqual(parsed["inline"], {"a": "x", "b": 2})
            self.assertEqual(parsed["items"], [{"name": "first"}])
            self.assertEqual(parsed["desktop"]["appearanceTheme"], "dark")
            self.assertEqual(parsed["mcp_servers"]["synapse-hub"]["args"], ["tools/mcp/mcp_server.py", "--flag"])
            self.assertEqual(parsed["mcp_servers"]["synapse-hub"]["env"]["SYNAPSE_MODE"], "client")

            # Boundary: empty / comment-only
            self.assertEqual(hs.loads_toml(""), {})
            self.assertEqual(hs.loads_toml("# only comment\n\n"), {})

            # Negative: corrupt TOML fails closed with TOMLDecodeError (subclass of ValueError)
            for bad in ("model = [unterminated\n", 'model = "unterminated\n', "[broken\n", "no_equals_here\n"):
                with self.assertRaises(hs.TOMLDecodeError):
                    hs.loads_toml(bad)

            # End-to-end upsert & remove under fallback parser
            with tempfile.TemporaryDirectory() as tmp:
                cfg_path = Path(tmp) / "config.toml"
                cfg_path.write_text('model = "gpt-6"\n', encoding="utf-8")
                mcp_cfg = {"command": "python", "args": ["srv.py"], "env": {"SYNAPSE_MODE": "client"}}
                changed, action = hs.upsert_toml_mcp_server(cfg_path, "synapse-hub", mcp_cfg)
                self.assertTrue(changed)
                self.assertEqual(action, "updated")
                unchanged, action2 = hs.upsert_toml_mcp_server(cfg_path, "synapse-hub", mcp_cfg)
                self.assertFalse(unchanged)
                self.assertEqual(action2, "unchanged")
                removed, action3 = hs.remove_toml_mcp_server(cfg_path, "synapse-hub")
                self.assertTrue(removed)
                self.assertEqual(action3, "removed")
                after = hs.loads_toml(cfg_path.read_text(encoding="utf-8"))
                self.assertEqual(after, {"model": "gpt-6"})


if __name__ == "__main__":
    unittest.main()


def _codex_removal_home(tmp_path):
    hs = _load_host_sync()
    codex = tmp_path / ".codex"
    codex.mkdir()
    (codex / "config.toml").write_bytes(b'[mcp_servers.local]\ncommand = "local"\n')
    result = hs.sync_global_hosts(home_dir=tmp_path, hosts=["codex"]).hosts[0]
    assert result.status == "synced"
    return hs, codex, tmp_path / ".agents/skills/ship"


def test_codex_removal_positive_preserve_local_changes(tmp_path):
    hs, codex, folder = _codex_removal_home(tmp_path)
    assert not hs._preview_codex_skills_drift(tmp_path)
    (folder / "SKILL.md").write_text("personal")
    (folder / "notes").write_text("important")
    assert hs._preview_codex_skills_drift(tmp_path)
    pending = hs.sync_global_hosts(home_dir=tmp_path, hosts=["codex"], dry_run=True).hosts[0]
    assert pending.status == "error" and "ship/SKILL.md" in pending.conflicts
    preview = hs._uninstall_codex(tmp_path, dry_run=True)
    assert preview.status == "would_uninstall"
    assert "ship/SKILL.md" in preview.conflicts
    assert ".agents/skills/ship" not in preview.changed
    assert (codex / "AGENTS.md").is_file()
    applied = hs._uninstall_codex(tmp_path, dry_run=False)
    assert applied.status == "uninstalled" and applied.changed == preview.changed
    assert (folder / "SKILL.md").read_text() == "personal"
    assert (folder / "notes").read_text() == "important"
    assert not (codex / "AGENTS.md").exists()
    assert set(hs.loads_toml((codex / "config.toml").read_text())["mcp_servers"]) == {"local"}
    assert hs._uninstall_codex(tmp_path, dry_run=False).status == "skipped"


def test_codex_removal_negative_preflight(tmp_path):
    hs, codex, folder = _codex_removal_home(tmp_path)
    md = codex / "AGENTS.md"
    config = codex / "config.toml"
    state = tmp_path / hs.STATE_FILENAME
    original = md.read_bytes()
    initial = config.read_bytes()
    for invalid in (original * 2, original.replace(b"BRIDGE:END", b"broken"), original.replace(b"QA", b"personal")):
        md.write_bytes(invalid)
        assert hs.uninstall_global_hosts(home_dir=tmp_path, hosts=["codex"]).hosts[0].status == "error"
        assert state.exists() and md.read_bytes() == invalid and config.read_bytes() == initial
        assert (folder / "SKILL.md").exists()
    md.write_bytes(original)
    config.write_text("[invalid")
    assert hs.uninstall_global_hosts(home_dir=tmp_path, hosts=["codex"]).hosts[0].status == "error"
    assert md.read_bytes() == original and state.exists() and folder.exists()


def test_codex_removal_boundary_no_files(tmp_path):
    hs = _load_host_sync()
    (tmp_path / ".codex").mkdir()
    assert hs._uninstall_codex(tmp_path, dry_run=True).changed == ()
    assert hs._uninstall_codex(tmp_path, dry_run=False).status == "skipped"


def test_codex_removal_cli_missing_owned_file(tmp_path):
    hs, codex, folder = _codex_removal_home(tmp_path)
    (folder / "SKILL.md").unlink()
    assert hs._preview_codex_skills_drift(tmp_path)
    with patch.object(sys, "argv", ["host_sync.py", "--home", str(tmp_path), "--hosts", "codex", "--check", "--json"]):
        assert hs.main() == 1
    assert not (folder / "SKILL.md").exists()
    assert hs.sync_global_hosts(home_dir=tmp_path, hosts=["codex"]).hosts[0].status == "synced"
    assert (folder / "SKILL.md").is_file()


def test_codex_removal_requires_clean_preflight_and_complete_report(tmp_path):
    hs = _load_host_sync()
    folder = tmp_path / ".codex"
    folder.mkdir()
    config = folder / "config.toml"
    config.write_text("[broken")
    assert hs.sync_global_hosts(home_dir=tmp_path, hosts=["codex"]).hosts[0].status == "error"
    assert not (tmp_path / ".agents").exists()
    config.write_text("model='user'")
    assert hs.sync_global_hosts(home_dir=tmp_path, hosts=["codex"], dry_run=True).hosts[0].status == "would_sync"
    assert config.read_text() == "model='user'" and not (tmp_path / ".agents").exists()
    assert hs.sync_global_hosts(home_dir=tmp_path, hosts=["codex"]).hosts[0].detected
    preview = hs._uninstall_codex(tmp_path, dry_run=True)
    assert preview.detected and ".agents/skills/.synapse-managed.json" in preview.changed
    assert ".codex/config.toml" in preview.changed and "synapse-hub" in config.read_text()
    assert (tmp_path / ".agents/skills/ship/SKILL.md").exists()


def test_codex_removal_linked_host_rejected(tmp_path):
    import pytest

    hs = _load_host_sync()
    outside = tmp_path / "external"
    outside.mkdir()
    codex = tmp_path / ".codex"
    try:
        codex.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        if os.name == "nt" and getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows unprivileged symlink creation requires Developer Mode or SeCreateSymbolicLinkPrivilege")
        raise
    assert hs.uninstall_global_hosts(home_dir=tmp_path, hosts=["codex"]).hosts[0].status == "error"
    codex.unlink()
    codex.mkdir()
    (codex / "AGENTS.md").symlink_to(outside / "absent")
    assert hs.sync_global_hosts(home_dir=tmp_path, hosts=["codex"]).hosts[0].status == "error"
    assert not (tmp_path / ".agents").exists()


def test_codex_removal_digest_ownership_inputs(tmp_path):
    hs = _load_host_sync()
    for key in (".agent/skills/ship/agents/openai.yaml", "skills/domain/tool/agents/openai.yaml",
                "tools/core/sync_agent_rules.py", "plugin.json", "assets/logo.svg"):
        path = tmp_path / key
        path.parent.mkdir(parents=True, exist_ok=True)
        before = hs.compute_global_sync_digest(tmp_path)
        path.write_bytes(b"policy")
        assert hs.compute_global_sync_digest(tmp_path) != before


def test_codex_removal_preserves_surrounding_bytes(tmp_path):
    hs, codex, _folder = _codex_removal_home(tmp_path)
    path = codex / "AGENTS.md"
    prefix = b"\xef\xbb\xbf  My notes  \r\n\r\n"
    suffix = b"\r\n  More notes  "
    path.write_bytes(prefix + path.read_bytes().replace(b"\n", b"\r\n") + suffix)
    assert hs._uninstall_codex(tmp_path, dry_run=True).detected
    assert hs._uninstall_codex(tmp_path, dry_run=False).status == "uninstalled"
    assert path.read_bytes() == prefix + suffix


def test_m60h_guided_qa_hints_antigravity_codex_claude_disposable_home():
    """Verify Guided QA bridge hints deploy idempotently across Codex, Claude, and Antigravity."""
    from tools.core import setup_project

    hs = _load_host_sync()
    agents_tpl = (REPO_ROOT / "templates/ai_bridges/AGENTS.md").read_text(encoding="utf-8")
    claude_tpl = (REPO_ROOT / "templates/ai_bridges/CLAUDE.md").read_text(encoding="utf-8")
    header = "## 6. GUIDED QA (NATURAL-LANGUAGE INTAKE)"
    assert agents_tpl.count(header) == 1
    assert claude_tpl.count(header) == 1
    agents_hint = agents_tpl.split(header, 1)[1].strip()
    claude_hint = claude_tpl.split(header, 1)[1].strip()
    assert agents_hint == claude_hint
    for token in ("synapse-hub qa guide", "help --start", "qa review", "unverified", "/solo", "/manual", "private user goal text"):
        assert token in agents_hint

    # Immutable prefix (sections 0 through 1.1 before section 2) stays intact
    assert "## 0. PRECEDENCE" in agents_tpl.split("## 2. RECOMMENDED", 1)[0]
    assert header not in agents_tpl.split("## 2. RECOMMENDED", 1)[0]
    assert "## 0. PRECEDENCE" in claude_tpl.split("## 2. RECOMMENDED", 1)[0]
    assert header not in claude_tpl.split("## 2. RECOMMENDED", 1)[0]

    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        (home / ".codex").mkdir()
        (home / ".claude").mkdir()
        (home / ".claude" / "CLAUDE.md").write_text("# Personal Claude Note\n", encoding="utf-8")
        (home / ".gemini").mkdir()

        first = hs.sync_global_hosts(home_dir=home, mcp_source="local")
        for outcome in first.hosts:
            assert outcome.status in ("synced", "up_to_date")
        second = hs.sync_global_hosts(home_dir=home, mcp_source="local")
        for outcome in second.hosts:
            assert outcome.status == "up_to_date"

        codex_md = (home / ".codex" / "AGENTS.md").read_text(encoding="utf-8")
        claude_md = (home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8")
        assert codex_md.count(header) == 1
        assert claude_md.count(header) == 1
        assert "# Personal Claude Note" in claude_md

        # Verify Antigravity global plugin copies CLAUDE.md into rules/AGENTS.md cleanly
        assert setup_project.inject_antigravity_global_plugin(home_dir=home) is True
        assert setup_project.inject_antigravity_global_plugin(home_dir=home) is True
        ag_rules = home / ".gemini/config/plugins/synapse-hub/rules/AGENTS.md"
        assert ag_rules.is_file()
        assert ag_rules.read_bytes() == (REPO_ROOT / "templates/ai_bridges/CLAUDE.md").read_bytes()
        assert ag_rules.read_text(encoding="utf-8").count(header) == 1


def _make_theme_hub_fixture(
    root: Path,
    *,
    include_local_theme_files: bool = True,
    url_prefix: str = "https://raw.githubusercontent.com/TeeVee98/Synapse-Hub/main/assets/theme/",
    theme_version: str = "6.1.0",
) -> dict[str, bytes]:
    """Create an isolated Hub distribution fixture (git-like full or npm-like bundle-only)."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "plugin.json").write_text(
        json.dumps({"name": "synapse-hub", "version": "10.1.0", "logo": "assets/logo.svg"}),
        encoding="utf-8",
    )
    (root / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (root / "NOTICE").write_text("Thế Vị (@TeeVee98)\n", encoding="utf-8")
    (root / "README.md").write_text("# Synapse Hub\n", encoding="utf-8")
    (root / "agents_manifest.json").write_text(json.dumps({"version": "10.1.0"}), encoding="utf-8")
    (root / "skills_manifest.json").write_text(json.dumps({"version": "10.1.0", "skills": []}), encoding="utf-8")
    (root / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    (root / "assets").mkdir(parents=True, exist_ok=True)
    (root / "assets" / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding="utf-8")
    theme_assets = root / "assets" / "theme"
    theme_assets.mkdir(parents=True, exist_ok=True)

    fake_media: dict[str, bytes] = {
        "verify-dark.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect fill="#080D17"/></svg>',
        "verify-light.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect fill="#F6F9FD"/></svg>',
        "field-dark.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect fill="#080D17"/></svg>',
        "field-light.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect fill="#F6F9FD"/></svg>',
        "margin-dark.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M0 0"/></svg>',
        "margin-light.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M0 0"/></svg>',
    }
    media_manifest = {}
    for fname, blob in fake_media.items():
        if include_local_theme_files:
            (theme_assets / fname).write_bytes(blob)
        media_manifest[f"assets/theme/{fname}"] = {
            "sha256": hashlib.sha256(blob).hexdigest(),
            "bytes": len(blob),
            "url": f"{url_prefix}{fname}",
        }

    themes_map = {
        "themes/synapse-neural-qa-dark.json": {
            "id": "synapse-neural-qa-dark",
            "label": "Synapse Neural QA",
            "mode": "dark",
            "seeds": {"background": "#080D17", "foreground": "#EDF5FF", "primary": "#51F0CE"},
            "wallpapers": {
                "home": {"src": "assets/theme/verify-dark.svg", "rendering": "auto", "opacity": 1},
                "chat": {"src": "assets/theme/field-dark.svg", "rendering": "auto", "opacity": 0.89},
                "chatColumn": {"src": "assets/theme/margin-dark.svg", "rendering": "auto", "opacity": 1},
            },
        },
        "themes/synapse-neural-qa-light.json": {
            "id": "synapse-neural-qa-light",
            "label": "Synapse Neural QA",
            "mode": "light",
            "seeds": {"background": "#F6F9FD", "foreground": "#0E2139", "primary": "#006C6A"},
            "wallpapers": {
                "home": {"src": "assets/theme/verify-light.svg", "rendering": "auto", "opacity": 1},
                "chat": {"src": "assets/theme/field-light.svg", "rendering": "auto", "opacity": 0.89},
                "chatColumn": {"src": "assets/theme/margin-light.svg", "rendering": "auto", "opacity": 1},
            },
        },
        "themes/synapse-neural-qa-focus-dark.json": {
            "id": "synapse-neural-qa-focus-dark",
            "label": "Synapse Neural QA — Focus",
            "mode": "dark",
            "seeds": {"background": "#080D17", "foreground": "#EDF5FF", "primary": "#51F0CE"},
        },
        "themes/synapse-neural-qa-focus-light.json": {
            "id": "synapse-neural-qa-focus-light",
            "label": "Synapse Neural QA — Focus",
            "mode": "light",
            "seeds": {"background": "#F6F9FD", "foreground": "#0E2139", "primary": "#006C6A"},
        },
    }

    if include_local_theme_files:
        themes_dir = root / "themes"
        themes_dir.mkdir(parents=True, exist_ok=True)
        for rel, payload in themes_map.items():
            (root / rel).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    (theme_assets / "theme-bundle.json").write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "themeVersion": theme_version,
                "themeName": "Synapse Neural QA",
                "themes": themes_map,
                "media": media_manifest,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return fake_media


def test_positive_antigravity_theme_git_clone_and_existing_user_upgrade(tmp_path: Path, monkeypatch):
    """Positive: Full git-clone Hub syncs all 4 v6.1.0 themes + 6 SVGs and upgrades existing same-version installs."""
    from tools.core import setup_project

    hs = _load_host_sync()
    hub = tmp_path / "hub"
    home = tmp_path / "home"
    (home / ".gemini").mkdir(parents=True)
    _make_theme_hub_fixture(hub, include_local_theme_files=True)
    monkeypatch.setattr(setup_project, "HUB_ROOT", str(hub))

    plugin_dir = home / ".gemini" / "config" / "plugins" / "synapse-hub"
    plugin_dir.mkdir(parents=True)
    legacy_theme_path = plugin_dir / "themes" / "synapse-neural-qa-dark.json"
    legacy_theme_path.parent.mkdir(parents=True, exist_ok=True)
    legacy_theme_bytes = (hub / "themes" / "synapse-neural-qa-dark.json").read_bytes()
    legacy_theme_path.write_bytes(legacy_theme_bytes)
    legacy_svg_path = plugin_dir / "assets" / "theme" / "verify-dark.svg"
    legacy_svg_path.parent.mkdir(parents=True, exist_ok=True)
    legacy_svg_bytes = (hub / "assets" / "theme" / "verify-dark.svg").read_bytes()
    legacy_svg_path.write_bytes(legacy_svg_bytes)
    (plugin_dir / ".synapse-owner.json").write_text(
        json.dumps(
            {
                "owner": str(hub.resolve()),
                "version": "10.1.0",
                "baselines": {
                    "themes/synapse-neural-qa-dark.json": hashlib.sha256(legacy_theme_bytes).hexdigest(),
                    "assets/theme/verify-dark.svg": hashlib.sha256(legacy_svg_bytes).hexdigest(),
                },
            }
        ),
        encoding="utf-8",
    )

    check_report = hs.sync_global_hosts(home_dir=home, hosts=["antigravity"], dry_run=True)
    assert len(check_report.hosts) == 1
    assert check_report.hosts[0].status == "would_sync"
    assert ".gemini/config/plugins/synapse-hub" in check_report.hosts[0].changed
    assert ".gemini/config/plugins/synapse-neural-qa" in check_report.hosts[0].changed

    sync_report = hs.sync_global_hosts(home_dir=home, hosts=["antigravity"], dry_run=False)
    assert sync_report.hosts[0].status == "synced"
    theme_dir = home / ".gemini" / "config" / "plugins" / "synapse-neural-qa"
    theme_manifest = json.loads((theme_dir / "plugin.json").read_text(encoding="utf-8"))
    assert theme_manifest["name"] == "synapse-neural-qa"
    assert theme_manifest["displayName"] == "Synapse Neural QA Theme"
    assert theme_manifest["version"] == "6.1.0"
    assert theme_manifest["logo"] == "assets/logo.svg"
    for fname in (
        "plugin.json",
        "LICENSE",
        "NOTICE",
        "assets/logo.svg",
        ".synapse-owner.json",
        "themes/synapse-neural-qa-dark.json",
        "themes/synapse-neural-qa-light.json",
        "themes/synapse-neural-qa-focus-dark.json",
        "themes/synapse-neural-qa-focus-light.json",
        "assets/theme/verify-dark.svg",
        "assets/theme/verify-light.svg",
        "assets/theme/field-dark.svg",
        "assets/theme/field-light.svg",
        "assets/theme/margin-dark.svg",
        "assets/theme/margin-light.svg",
    ):
        assert (theme_dir / fname).is_file(), f"Missing installed theme file: {fname}"
    for forbidden in ("skills", "agents", "rules", "hooks.json", "mcp_config.json"):
        assert not (theme_dir / forbidden).exists(), f"Unexpected non-theme entry: {forbidden}"

    assert not (plugin_dir / "themes").exists()
    assert not (plugin_dir / "assets" / "theme").exists()
    assert (plugin_dir / "plugin.json").is_file()
    assert (plugin_dir / "assets" / "logo.svg").is_file()

    dark_cfg = json.loads((theme_dir / "themes" / "synapse-neural-qa-dark.json").read_text(encoding="utf-8"))
    assert set(dark_cfg["wallpapers"].keys()) == {"home", "chat", "chatColumn"}
    assert dark_cfg["wallpapers"]["home"]["src"] == "assets/theme/verify-dark.svg"

    second_report = hs.sync_global_hosts(home_dir=home, hosts=["antigravity"], dry_run=False)
    assert second_report.hosts[0].status == "up_to_date"

    preview_rm = hs._uninstall_antigravity(home, dry_run=True)
    assert preview_rm.status == "would_uninstall"
    assert ".gemini/config/plugins/synapse-hub" in preview_rm.changed
    assert ".gemini/config/plugins/synapse-neural-qa" in preview_rm.changed
    assert plugin_dir.is_dir() and theme_dir.is_dir()

    done_rm = hs._uninstall_antigravity(home, dry_run=False)
    assert done_rm.status == "uninstalled"
    assert ".gemini/config/plugins/synapse-hub" in done_rm.changed
    assert ".gemini/config/plugins/synapse-neural-qa" in done_rm.changed
    assert not plugin_dir.exists() and not theme_dir.exists()
    assert hs._uninstall_antigravity(home, dry_run=False).status == "skipped"


def test_boundary_antigravity_theme_npm_offline_fallback_and_sha256_hydration(tmp_path: Path, monkeypatch):
    """Boundary: NPM/wheel bundle without local SVGs installs valid palettes offline, then hydrates SVGs online."""
    from tools.core import setup_project

    hub = tmp_path / "npm_hub"
    home = tmp_path / "home"
    (home / ".gemini").mkdir(parents=True)
    media_blobs = _make_theme_hub_fixture(hub, include_local_theme_files=False)
    monkeypatch.setattr(setup_project, "HUB_ROOT", str(hub))

    monkeypatch.setenv("SYNAPSE_OFFLINE", "1")
    ok_offline = setup_project.inject_antigravity_global_plugin(home_dir=home)
    assert ok_offline is True
    plugin_dir = home / ".gemini" / "config" / "plugins" / "synapse-hub"
    theme_dir = home / ".gemini" / "config" / "plugins" / "synapse-neural-qa"
    assert not (plugin_dir / "themes").exists()
    assert (theme_dir / "themes" / "synapse-neural-qa-dark.json").is_file()
    dark_offline = json.loads((theme_dir / "themes" / "synapse-neural-qa-dark.json").read_text(encoding="utf-8"))
    assert dark_offline["seeds"]["primary"] == "#51F0CE"
    assert "wallpapers" not in dark_offline

    monkeypatch.delenv("SYNAPSE_OFFLINE", raising=False)
    ok_online = setup_project.inject_antigravity_global_plugin(
        home_dir=home,
        allow_theme_download=True,
        theme_fetcher=lambda url, timeout=8.0: media_blobs[url.rsplit("/", 1)[-1]],
    )
    assert ok_online is True
    dark_online = json.loads((theme_dir / "themes" / "synapse-neural-qa-dark.json").read_text(encoding="utf-8"))
    assert set(dark_online["wallpapers"].keys()) == {"home", "chat", "chatColumn"}
    assert (theme_dir / "assets" / "theme" / "verify-dark.svg").read_bytes() == media_blobs["verify-dark.svg"]


def test_negative_antigravity_theme_rejects_tampered_sha256_and_untrusted_url(tmp_path: Path, monkeypatch):
    """Negative: Tampered SVG bytes or non-allowlisted URLs are rejected fail-closed."""
    from tools.core import setup_project

    hub = tmp_path / "hub_bad"
    home = tmp_path / "home"
    (home / ".gemini").mkdir(parents=True)
    _make_theme_hub_fixture(hub, include_local_theme_files=False)
    monkeypatch.setattr(setup_project, "HUB_ROOT", str(hub))

    ok = setup_project.inject_antigravity_global_plugin(
        home_dir=home,
        allow_theme_download=True,
        theme_fetcher=lambda url, timeout=8.0: b"<svg><script>alert(1)</script></svg>",
    )
    assert ok is True
    plugin_dir = home / ".gemini" / "config" / "plugins" / "synapse-hub"
    theme_dir = home / ".gemini" / "config" / "plugins" / "synapse-neural-qa"
    assert not (plugin_dir / "themes").exists()
    assert not (theme_dir / "assets" / "theme" / "verify-dark.svg").exists()

    hub_evil = tmp_path / "hub_evil"
    home_evil = tmp_path / "home_evil"
    (home_evil / ".gemini").mkdir(parents=True)
    _make_theme_hub_fixture(hub_evil, include_local_theme_files=False, url_prefix="http://evil.example.com/")
    monkeypatch.setattr(setup_project, "HUB_ROOT", str(hub_evil))
    called = []
    ok_evil = setup_project.inject_antigravity_global_plugin(
        home_dir=home_evil,
        allow_theme_download=True,
        theme_fetcher=lambda url, timeout=8.0: called.append(url) or b"",
    )
    assert ok_evil is True
    assert called == []


def _npm_theme_pair(tmp_path: Path) -> tuple[Path, Path]:
    """Model the installed tarball without the checkout's npm staging backups."""
    source, npm = tmp_path / "source", tmp_path / "npm"
    _make_theme_hub_fixture(source)
    _make_theme_hub_fixture(npm, include_local_theme_files=False)
    (source / "skills_index.json").write_bytes(b'{\n  "skills": []\n}')
    (npm / "skills_index.json").write_bytes(b'{"skills":[]}')
    bundle = npm / "assets/theme/theme-bundle.json"
    data = json.loads(bundle.read_bytes())
    data.update(portalScriptGzip="script", portalHomeGzip={"dark": "home"})
    bundle.write_text(json.dumps(data, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    return source, npm


def _npm_theme_digests(root: Path) -> tuple[str, str]:
    from tools.core import host_sync, setup_project

    return setup_project.compute_antigravity_theme_digest(root), host_sync.compute_global_sync_digest(root)


def test_positive_npm_theme_matches_checkout_and_global_digest(tmp_path: Path):
    source, npm = _npm_theme_pair(tmp_path)
    assert _npm_theme_digests(source) == _npm_theme_digests(npm)
    (source / "skills_index.json").write_bytes(b'{"skills": [], "version": 1}')
    (npm / "skills_index.json").write_bytes(b'{"version":1,"skills":[]}')
    assert _npm_theme_digests(source) == _npm_theme_digests(npm)
    (npm / "skills_index.json").write_bytes(b'{"skills":["new"]}')
    assert _npm_theme_digests(source)[1] != _npm_theme_digests(npm)[1]


def test_negative_npm_theme_preserves_local_overrides_and_bundle_changes(tmp_path: Path):
    source, npm = _npm_theme_pair(tmp_path)
    for root, rel, replacement in (
        (source, "assets/theme/field-dark.svg", b"<svg/>"),
        (source, "themes/synapse-neural-qa-dark.json", b'{"mode":"light"}'),
        (source, "themes/custom.json", b'{"label":"extra"}'),
        (source, "assets/theme/extra.svg", b"<svg/>"),
        (source, "assets/theme/extra.svg", b"<svg><path/></svg>"),
        (npm, "assets/theme/theme-bundle.json", b'{"themeVersion":"next"}'),
    ):
        before = _npm_theme_digests(root)
        (root / rel).write_bytes(replacement)
        after = _npm_theme_digests(root)
        assert before[0] != after[0], rel
        assert before[1] != after[1], rel


def test_npm_theme_local_files_match_plugin_inputs(tmp_path: Path):
    from tools.core import setup_project

    source, npm = _npm_theme_pair(tmp_path)
    home = tmp_path / "home"
    theme = source / "assets/theme"
    (theme / "nested.svg").mkdir()
    (source / "themes/folder.json").mkdir()
    assert _npm_theme_digests(source) == _npm_theme_digests(npm)
    extra = theme / "custom.svg"
    extra.write_bytes(b"<svg/>")
    before = _npm_theme_digests(source)
    extra.rename(theme / "renamed.svg")
    assert _npm_theme_digests(source)[0] != before[0]
    with patch.object(setup_project, "HUB_ROOT", str(source)):
        assert setup_project.inject_antigravity_theme_plugin(home, allow_theme_download=False)
    plugin = home / ".gemini/config/plugins" / setup_project.ANTIGRAVITY_THEME_PLUGIN_DIR
    assert (plugin / "assets/theme/renamed.svg").read_bytes() == b"<svg/>"
    assert not (plugin / "assets/theme/theme-bundle.json").exists()
    for name in ("LICENSE", "NOTICE", "assets/logo.svg"):
        assert (plugin / name).read_bytes() == (source / name).read_bytes()


def test_boundary_npm_theme_empty_and_invalid_metadata(tmp_path: Path):
    theme = tmp_path / "assets/theme"
    theme.mkdir(parents=True)
    assert _npm_theme_digests(tmp_path)[0] == ""
    digests = set()
    for raw in (b"", b"null", b"[]", b"{", b"\\xff", b'{"themes":null,"media":[]}'):
        (theme / "theme-bundle.json").write_bytes(raw)
        (tmp_path / "skills_index.json").write_bytes(raw)
        pair = _npm_theme_digests(tmp_path)
        assert pair[0] and pair not in digests
        digests.add(pair)
    (theme / "extra.svg").write_bytes(b"<svg/>")
    (tmp_path / "themes").mkdir()
    (tmp_path / "themes/broken.json").write_bytes(b"{")
    assert _npm_theme_digests(tmp_path) not in digests


def test_cli_npm_theme_check_across_installs(tmp_path: Path, monkeypatch):
    from tools.core import host_sync, setup_project

    source, npm = _npm_theme_pair(tmp_path)
    home = tmp_path / "home"
    (home / ".gemini").mkdir(parents=True)
    monkeypatch.setattr(setup_project, "HUB_ROOT", str(source))
    assert setup_project.inject_antigravity_global_plugin(home_dir=home, allow_theme_download=False)
    monkeypatch.setattr(setup_project, "HUB_ROOT", str(npm))
    report = host_sync.sync_global_hosts(home_dir=home, hosts=["antigravity"], dry_run=True)
    assert report.hosts[0].status == "up_to_date"
    assert not report.hosts[0].changed
    bundle = npm / "assets/theme/theme-bundle.json"
    data = json.loads(bundle.read_bytes())
    data["media"]["assets/theme/field-dark.svg"]["sha256"] = "0" * 64
    bundle.write_text(json.dumps(data), encoding="utf-8")
    report = host_sync.sync_global_hosts(home_dir=home, hosts=["antigravity"], dry_run=True)
    assert report.hosts[0].status == "would_sync"
    assert report.hosts[0].changed == (".gemini/config/plugins/synapse-neural-qa",)


def test_host_sync_digests_stay_stable_across_npm_staging(tmp_path: Path, monkeypatch):
    from tools.core import cu_payload, host_sync, setup_project

    hub = tmp_path / "hub"
    _make_theme_hub_fixture(hub)
    (hub / "package.json").write_bytes(b'{"name":"fixture","version":"1.0.0"}')
    index = hub / "skills_index.json"
    index.write_bytes(b'{"skills": []}')
    monkeypatch.setattr(setup_project, "HUB_ROOT", str(hub))
    home = tmp_path / "home"
    assert setup_project.inject_antigravity_theme_plugin(home, allow_theme_download=False)
    theme = setup_project.compute_antigravity_theme_digest(hub)
    global_digest = host_sync.compute_global_sync_digest(hub)
    targets = host_sync._antigravity_sync_targets(home)
    assert not any(name.endswith(setup_project.ANTIGRAVITY_THEME_PLUGIN_DIR) for name in targets)
    cu_payload.stage_pack(hub)
    try:
        assert index.read_bytes() == b'{"skills":[]}'
        assert b"portalHomeGzip" in (hub / "assets/theme/theme-bundle.json").read_bytes()
        assert host_sync._antigravity_sync_targets(home) == targets
        assert setup_project.compute_antigravity_theme_digest(hub) == theme
        assert host_sync.compute_global_sync_digest(hub) == global_digest
    finally:
        cu_payload.restore_pack(hub)
    assert host_sync.compute_global_sync_digest(hub) == global_digest
    index.write_bytes(b'{"skills": ["new"]}')
    assert host_sync.compute_global_sync_digest(hub) != global_digest
    (hub / "assets/theme/verify-light.svg").write_bytes(b"<svg/>")
    assert setup_project.compute_antigravity_theme_digest(hub) != theme


def test_contract_antigravity_theme_digest_and_postinstall_guards(tmp_path: Path):
    """Contract: digest tracks theme-bundle changes and --postinstall honors CI/no-Antigravity guards."""
    import subprocess as _sp

    hs = _load_host_sync()
    hub = tmp_path / "hub_digest"
    _make_theme_hub_fixture(hub, include_local_theme_files=True, theme_version="6.1.0")
    d1 = hs.compute_global_sync_digest(hub_root=hub)
    bundle = hub / "assets" / "theme" / "theme-bundle.json"
    bundle.write_text(bundle.read_text(encoding="utf-8").replace("6.1.0", "6.2.0"), encoding="utf-8")
    d2 = hs.compute_global_sync_digest(hub_root=hub)
    assert d1 != d2

    launcher = REPO_ROOT / "bin" / "agent-qa.js"
    env_ci = {**os.environ, "CI": "true", "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}
    env_ci.pop("PYTEST_CURRENT_TEST", None)
    res_ci = _sp.run(["node", str(launcher), "--postinstall"], env=env_ci, capture_output=True, text=True, timeout=15)
    assert res_ci.returncode == 0
    assert not (tmp_path / ".gemini").exists()

    env_no_ag = {**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}
    for k in ("CI", "PYTEST_CURRENT_TEST", "SYNAPSE_NO_POSTINSTALL"):
        env_no_ag.pop(k, None)
    res_no_ag = _sp.run(["node", str(launcher), "--postinstall"], env=env_no_ag, capture_output=True, text=True, timeout=15)
    assert res_no_ag.returncode == 0
    assert not (tmp_path / ".gemini").exists()


def test_responsive_chat_theme_svgs_and_bundle_checksums():
    """Verify bundled chat/margin theme SVGs stay XML-valid, checksum-matched, and responsive on smaller screens."""
    import re
    import xml.etree.ElementTree as ET

    bundle = json.loads((REPO_ROOT / "assets" / "theme" / "theme-bundle.json").read_text(encoding="utf-8"))
    for rel, meta in bundle["media"].items():
        fp = REPO_ROOT / rel
        assert fp.is_file(), f"Missing theme media: {rel}"
        raw = fp.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {rel}"
        assert len(raw) <= 524_288, f"SVG exceeds 512 KiB limit: {rel}"
        text = raw.decode("utf-8")
        assert "<!DOCTYPE" not in text.upper(), f"Forbidden DOCTYPE in {rel}"
        root = ET.fromstring(text)
        assert root.tag == "{http://www.w3.org/2000/svg}svg"
        assert hashlib.sha256(raw).hexdigest() == meta["sha256"]
        assert len(raw) == meta["bytes"]

    ns = "{http://www.w3.org/2000/svg}"
    for fname in ("field-dark.svg", "field-light.svg"):
        text = (REPO_ROOT / "assets" / "theme" / fname).read_text(encoding="utf-8")
        root = ET.fromstring(text)
        rails = [el for el in root.iter("{http://www.w3.org/2000/svg}svg") if "outer" in el.get("class", "").split()]
        assert len(rails) == 4
        width = "min(240px, 16%, max(16px, 50% - 472px))"
        assert all(el.get("width") == width for el in rails)
        assert sorted(el.get("x") for el in rails) == ["0", "0", f"calc(100% - {width})", f"calc(100% - {width})"]
        assert "display:none" not in "".join(text.split())
        assert "@media(max-width:679px)" in text
        accents = [el for el in root.iter("{http://www.w3.org/2000/svg}svg") if el.get("class") == "compact"]
        assert [el.get("x") for el in accents] == ["max(0px, 50% - 492px)", "min(100% - 16px, 50% + 476px)"]
        assert all(el.get("width") == "16" for el in accents)
        emblems = [el for el in rails if el.get("preserveAspectRatio") == "xMidYMid meet"]
        assert [el.get("y") for el in emblems] == ["31.3%", "31.3%"]
        for pair, ref in ((rails[:2], "#ribbons"), (emblems, "#pearl"), (accents, "#threads")):
            uses = [next(el for el in side.iter() if el.get("href") == ref) for side in pair]
            assert len(uses) == 2
            assert not uses[0].get("transform")
            assert uses[1].get("transform", "").endswith("scale(-1 1)")
            motif = next(el for el in root.iter() if el.get("id") == ref[1:])
            assert any("C" in el.get("d", "") for el in motif.iter())
        links = [el for el in root.iter() if "connector" in el.get("class", "").split()]
        assert len(links) == 2
        assert links[0].get("width") == links[1].get("width")
        assert [el.get("y") for el in links] == ["25.3%", "25.3%"]
        assert [el.get("height") for el in links] == ["18%", "18%"]
        assert [el.get("height") for el in emblems] == ["24%", "24%"]
        for emblem, link in zip(emblems, links):
            top = float(emblem.attrib["y"].removesuffix("%"))
            height = float(emblem.attrib["height"].removesuffix("%"))
            logo_y = float(link.attrib["y"].removesuffix("%"))
            offset = round(top + height / 2 - logo_y, 6)
            assert offset == float(link.attrib["height"].removesuffix("%"))
            # Bound the uppermost luminous tip against the 32px logo at short heights.
            motif = next(el for el in root.iter() if el.get("id") == "pearl")
            reach = max(
                float(el.attrib["r"]) - float(el.get("cy", "0"))
                for el in motif.iter() if el.get("r") and el.get("fill") != "url(#bloom)" and el.get("cy")
            )
            box = float(emblem.attrib["viewBox"].split()[-1])
            for pane_height in (320, 400, 620):
                gap = pane_height * (offset - reach * height / box) / 100 - 16
                assert gap >= 4, (fname, pane_height, gap)
        assert [el[0].get("href") for el in links] == ["#link", "#link"]
        assert links[1][0].get("transform") == "translate(100 0) scale(-1 1)"
        node = next(el for el in root.iter() if el.get("id") == "pearl")
        assert not any(el.tag.endswith("}ellipse") for el in node.iter())
        assert sum(el.get("class") == "branch" for el in node.iter()) >= 3
        wire = next(el for el in root.iter() if el.get("id") == "link")
        assert "mask" not in wire.attrib
        assert all(el.get("d", "").startswith("M0 100 C") and el.get("d").endswith("100 0") for el in wire)
        threads = next(el for el in root.iter() if el.get("id") == "threads")
        assert any("8 100 C" in el.get("d", "") and "8 200" in el.get("d", "") for el in threads.iter())
        for accent in accents:
            # The compact wires reach the logo at 25% and the spark at 50% of their own height.
            assert accent.get("y") == "3.6%" and accent.get("height") == "86.8%"
            assert any(el.get("href") == "#spark" for el in accent.iter())
            assert any(el.get("class") == "network" for el in accent.iter())
        assert "@media(prefers-reduced-motion:reduce){.signal{animation:none" in text

        meet_svgs = [el for el in root.iter() if "logo-anchor" in el.get("class", "").split()]
        assert [el.get("x") for el in meet_svgs] == ["max(8px, 50% - 484px)", "min(100% - 8px, 50% + 484px)"]
        assert all(el.get("preserveAspectRatio") == "xMidYMid meet" for el in meet_svgs)
        ids = {el.attrib.get("id") for svg in meet_svgs for el in svg.iter() if el.attrib.get("id")}
        assert {"antigravity-thread", "synapse-thread"}.issubset(ids)
        assert all("calc(" not in el.get("y", "") for el in meet_svgs)
        # The split wires and both glyphs share a center and stay clear of the edges.
        scales = re.findall(r"@media\(max-width:(\d+)px\)\{\s*\.glyph\{transform:scale\(([\d.]+)\)", text)
        assert scales == [("1008", ".75")]
        compact_css = text.split("@media(max-width:1008px){", 1)[1].split("</style>", 1)[0]
        assert "#synapse-thread{transform-origin:center;transform-box:view-box;transform:scale(1.11)}" in compact_css
        assert "#synapse-thread line{stroke-width:2.55;opacity:1}" in compact_css
        assert '#synapse-thread circle[fill="#0F172E"]{stroke-width:2.85' in compact_css
        assert "#split-wire ellipse:first-child{rx:17px;ry:32px}" in compact_css
        for width in range(320, 2561):
            scale = next((float(s) for limit, s in reversed(scales) if width <= int(limit)), 1.0)
            center = max(8, width / 2 - 484)
            assert center == max(0, width / 2 - 492) + 8
            assert 32 * scale >= 24, (fname, width, scale)
            if width <= 991:
                # The transparent viewBox can cross the pane edge. Check the painted outline.
                assert "#split-wire{transform:scaleX(.66)}" in compact_css
                assert "scale(.55) translate(-48px,-48px)" in compact_css
                assert "#synapse-thread{transform:scale(.90)}" in compact_css
                radius = max(15.625 * 0.66 * scale, 16 * scale * 0.55, 24.25 * 32 / 76 * scale * 0.90)
                assert radius <= center and center + radius <= max(16, width / 2 - 448)
            elif width == 992:
                assert 32 * scale <= 2 * center and center + 16 * scale <= 24
            else:
                # Even the 896px table must leave a gutter outside both 32px logo boxes.
                assert width / 2 - center - 16 * scale >= 448 + 20, (fname, width)
            if width > 1008:
                assert scale == 1 and center == width / 2 - 484
        # The wires split around the artwork. Neither mark gets a square tile.
        for logo in meet_svgs:
            assert not any(el.get("class") == "terminal" for el in logo.iter())
            assert logo.get("width") == logo.get("height") == "32"
            assert not list(logo.iter(f"{ns}rect"))
            assert logo.get("overflow") == "visible"
            assert logo[0][0].get("href") == "#split-wire"
        split = next(el for el in root.iter() if el.get("id") == "split-wire")
        assert split[0].get("fill") == "url(#wire-clearance)"
        halves = [el for el in split if el.get("href") == "#wire-arc"]
        assert [el.get("transform") for el in halves] == [None, "scale(-1 1)"]
        # Both branches stay lit around the logo, including the midpoint and rail junctions.
        arc = next(el for el in root.iter() if el.get("id") == "wire-arc")
        assert arc.get("stroke") == "currentColor" and arc.get("mask") == "url(#wire-taper)"
        assert [el.get("href") for el in arc] == ["#wire-curve", "#wire-curve"]
        assert arc[0].get("filter") == "url(#wire-diffusion)" and not arc[1].get("filter")
        taper = next(el for el in root.iter() if el.get("id") == "wire-taper")
        assert taper[0].get("fill") == "url(#wire-tips)"
        tips = next(el for el in root.iter() if el.get("id") == "wire-tips")
        stops = [(float(el.get("offset", "0")), float(el.attrib["stop-opacity"])) for el in tips]
        assert any(at == 0.5 for at, _ in stops)
        assert min(alpha for at, alpha in stops if 0.15 <= at <= 0.85) >= 0.5
        assert all((round(1 - at, 4), alpha) in stops for at, alpha in stops)
        glow = next(el for el in split if el.get("mask") == "url(#wire-glow)")
        assert glow.get("fill") == "currentColor" and float(glow.attrib["ry"]) >= 40
        # A single soft falloff must extend beyond both ends of the fork.
        halo = next(el for el in root.iter() if el.get("id") == "wire-halo")
        glow_mask = next(el for el in root.iter() if el.get("id") == "wire-glow")
        assert glow_mask[0].get("fill") == "url(#wire-halo)"
        assert all(glow_mask[0].get(dim) == glow.get(dim) for dim in ("rx", "ry"))
        assert float(glow.attrib["ry"]) > float(taper[0].attrib["height"]) / 2
        alphas = [float(el.get("stop-opacity", "1")) for el in halo]
        assert alphas[0] == 1 and alphas[-1] == 0
        assert all(0 < a - b <= 0.35 for a, b in zip(alphas, alphas[1:]))
        original = ET.parse(REPO_ROOT / "assets" / "logo.svg").getroot()
        mark = next(el for el in meet_svgs[1].iter() if el.get("id") == "synapse-thread")
        assert meet_svgs[1].get("viewBox") == original.get("viewBox")
        artwork = [el for el in original if el.tag != f"{ns}rect"]
        assert len(artwork) == len(original) - 1
        assert [ET.tostring(el).strip() for el in mark] == [ET.tostring(el).strip() for el in artwork]
        home = ET.parse(REPO_ROOT / "assets" / "theme" / fname.replace("field-", "verify-")).getroot()
        arch = next(el for el in home.iter() if el.get("id") == "antigravity-mark")
        silhouette = next(arch.iter(f"{ns}path")).attrib["d"]
        shapes = list(meet_svgs[0].iter(f"{ns}path"))
        assert shapes and all(el.get("d") == silhouette for el in shapes)
        assert [el.get("y") for el in meet_svgs] == ["25.3%", "25.3%"]

        # The 864px text column cannot position the rails outside a wider table.
        bed = next(el for el in root if el.get("id") == "wire-bed")
        assert (bed.get("x"), bed.get("width")) == ("calc(50% - 502px)", "1004")
        assert float(bed.attrib["width"]) / 2 - 18 == 484
        assert root.attrib.get("width") == "100%"
        assert root.attrib.get("height") == "100%"
        nested = [el for el in bed.iter(f"{ns}svg") if el is not bed]
        right = next(el for el in nested if el.get("class") == "edge-right")
        assert right.get("x") == "100%" and right.get("width") == "36"
        assert [el.get("x") for el in right] == ["0"]
        assert not any("logo-anchor" in el.get("class", "") for el in nested)
        rails = [el for el in nested if "rail" in el.get("class", "").split()]
        assert [el.get("y") for el in rails] == ["0%", "0%"]
        # The rail mask must leave a fixed pixel opening even in a tall window.
        cutout = next(el for el in root.iter() if el.get("id") == "logo-clearance")
        assert cutout.get("maskUnits") == cutout.get("maskContentUnits") == "userSpaceOnUse"
        gap = next(el for el in cutout if el.get("fill") == "url(#wire-fade)")
        # The straight rail should taper off where the two curved paths begin.
        assert (gap.get("y"), gap.get("height"), gap.get("transform")) == ("25.3%", "64", "translate(0 -32)")
        fade = next(el for el in root.iter() if el.get("id") == "wire-fade")
        assert [el.get("offset") for el in fade if el.get("stop-color") == "black"] == [".1", ".9"]
        masked = next(el for el in bed if el.get("mask") == "url(#logo-clearance)")
        assert all(rail in list(masked.iter()) for rail in rails)
        # Only the straight wires may fade out at this horizontal cutout.
        # Clipping a halo here leaves a dark band above and below the logo.
        assert not list(masked.iter(f"{ns}ellipse"))
        filaments = next(el for el in root.iter() if el.get("id") == "filaments")
        assert all("18 253 C" in el.get("d", "") for el in filaments)
        for rail in rails:
            assert rail.get("viewBox") == "0 0 36 560" and rail.get("height") == "56%"
            assert any(el.get("href") == "#filaments" for el in rail.iter())
        assert len({el.get("id") for el in root.iter() if el.get("id")}) == sum(
            "id" in el.attrib for el in root.iter()
        )

    for rel, theme in bundle["themes"].items():
        assert json.loads((REPO_ROOT / rel).read_bytes()) == theme


def _wcag_contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    def _rgba(h: str):
        h = h.lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        a = int(h[6:8], 16) / 255.0 if len(h) == 8 else 1.0
        return r, g, b, a

    fr, fg, fb, fa = _rgba(fg_hex)
    br, bg, bb, _ = _rgba(bg_hex)
    blended = (round(fr * fa + br * (1 - fa)), round(fg * fa + bg * (1 - fa)), round(fb * fa + bb * (1 - fa)))

    def _lum(rgb):
        def _c(v: int) -> float:
            s = v / 255.0
            return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

        return 0.2126 * _c(rgb[0]) + 0.7152 * _c(rgb[1]) + 0.0722 * _c(rgb[2])

    l1, l2 = _lum(blended), _lum((br, bg, bb))
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def test_theme_v744_visual_contracts_wcag_and_motion():
    """Verify v7.4.4 responsive, lighting, motion, consistency, and WCAG 2.1 contrast contracts."""
    import xml.etree.ElementTree as ET

    ns = "{http://www.w3.org/2000/svg}"
    bundle = json.loads((REPO_ROOT / "assets" / "theme" / "theme-bundle.json").read_text(encoding="utf-8"))
    assert bundle["themeVersion"] == "7.4.4"

    # M1: Margin rail hygiene (zero dead CSS) and clear margins for long tables.
    for fname in ("margin-dark.svg", "margin-light.svg"):
        text = (REPO_ROOT / "assets" / "theme" / fname).read_text(encoding="utf-8")
        assert ".intro" not in text, f"Dead .intro CSS left in {fname}"
        assert ".logo-anchor" not in text, f"Dead .logo-anchor CSS left in {fname}"
        margin = ET.fromstring(text)
        assert not any(el.tag in {f"{ns}path", f"{ns}use"} for el in margin.iter())
        assert margin[-1].attrib["x"] == "24" and margin[-1].attrib["width"] == "calc(100% - 48px)"

    # M2: In-Chat field contracts: frame clearance <=1008px, docked connector clearance,
    # desktop one-shot intro pulse with reduced-motion guard, short-height spark alignment,
    # and Light Mode base-style Synapse Hub node fill override.
    for fname in ("field-dark.svg", "field-light.svg"):
        text = (REPO_ROOT / "assets" / "theme" / fname).read_text(encoding="utf-8")
        root = ET.fromstring(text)
        compact_css = text.split("@media(max-width:1008px){", 1)[1].split("</style>", 1)[0]
        assert "#chat-frame{opacity:0}" in compact_css, f"#chat-frame slices split-wire at <=1008px in {fname}"
        split = next(el for el in root.iter() if el.get("id") == "split-wire")
        assert float(split[0].attrib["ry"]) <= 27.0, f"Desktop wire-clearance ry too tall in {fname}"
        link_group = next(el for el in root.iter() if el.get("id") == "link")
        pulses = [el for el in link_group if "connector-pulse" in el.get("class", "").split()]
        assert len(pulses) == 1, f"Missing desktop one-shot connector pulse in {fname}"
        assert "1 forwards" in text and ".connector-pulse" in text
        rm_block = text.split("@media(prefers-reduced-motion:reduce){", 1)[1].split("}\n", 1)[0]
        assert ".connector-pulse{animation:none;opacity:0}" in rm_block, f"Missing reduced-motion guard on desktop pulse in {fname}"
        assert "@media(max-height:500px)" in text and ".compact-spark{transform:translateY" not in text
        assert "@media(max-width:1039px){.rail{opacity:0}}" in text
        assert "@media(max-width:1039px){.connector{opacity:0}.compact{opacity:.84}" in text
        assert text.count("50% - 484px - min(") == 2
        assert ".intro" not in text

    light_field_text = (REPO_ROOT / "assets" / "theme" / "field-light.svg").read_text(encoding="utf-8")
    base_style_before_media = light_field_text.split("@media(max-width:1008px){", 1)[0]
    assert '#synapse-thread circle[fill="#0F172E"]{fill:#' in base_style_before_media

    # M3: New Chat responsive clearance (670px / 520px / 460px), 320px coverage,
    # ultrawide signature restraint, and Synapse Hub outer dashed ring parity.
    for fname in ("verify-dark.svg", "verify-light.svg"):
        text = (REPO_ROOT / "assets" / "theme" / fname).read_text(encoding="utf-8")
        root = ET.fromstring(text)
        flow = next(el for el in root if el.get("id") == "flow")
        assert flow.attrib["height"] == (
            "min(44.6667%, max(84px, 67% - 187px), "
            "max(60px, 90% - 318px + clamp(0px, 100vw - 360px, 24px)))"
        )
        assert flow.attrib["viewBox"] == "118 0 1364 402"
        assert "@media(max-height:700px)" in text
        for rule in text.split("#flow{")[1:]:
            assert "transform:" not in rule.split("}", 1)[0]
        for height in range(420, 1441):
            slot = min(0.446667 * height, max(84, 0.67 * height - 187))
            # Orbit extends at most 118 units below the center of the 402-unit viewBox.
            assert slot * (0.5 + 118 / 402) <= height / 2 - 119, (fname, height)
        assert "translate:0 clamp(-28px, max(16vh - 107px, 41.9px - 13.4vh, 70.8px - 19vh - clamp(0px, 20vw - 72px, 4.8px)), 0px)" in text
        assert "28vw - 184.8px" in text
        # Bound both ends of the orbit including the centered 3-line greeting.
        for width in (320, 340, 359, 360, 361, 380, 384, 420, 500, 559, 560):
            for height in range(420, 721):
                slot = min(0.446667 * height, max(84, 0.67 * height - 187),
                           max(60, 0.9 * height - 318 + min(24, max(0, width - 360))))
                shift = max(-28, min(0, max(0.16 * height - 107, 41.9 - 0.134 * height,
                            70.8 - 0.19 * height - min(4.8, max(0, 0.2 * width - 72)))))
                radius = 118 * min(width / 1364, slot / 402)
                center = slot / 2 + shift
                greeting = height / 2 - (152 if width <= 360 else 136)
                assert center - 122 * min(width / 1364, slot / 402) > 2, (fname, width, height)
                assert greeting - center - radius >= 18, (fname, width, height)
        endpoint = next(el for el in flow.iter() if el.get("class") == "qa-check")
        assert endpoint.attrib["transform"] == "translate(606 0)"
        assert ".qa-check{transform:translate(606px,0) scale(var(--qa))}" in text
        assert "--qa:1.42" in text and 606 + 21 * 1.42 < 1364 / 2
        assert "@media(max-height:560px)" in text
        assert "@media(max-width:380px)" in text and "@media(max-width:310px)" not in text
        assert "@media(max-width:560px)" in text
        assert "@media(min-width:1700px)" in text
        syn_mark = next(el for el in root.iter() if el.get("id") == "synapse-mark")
        assert any(
            el.tag == f"{ns}circle" and el.get("r") == "26" and el.get("stroke-dasharray") == "3 4"
            for el in syn_mark.iter()
        ), f"Missing Synapse Hub outer dashed ring in {fname}"

    # M4: WCAG 2.1 >= 4.5:1 across all 4 presets + upgraded Dark sidebar and Light card separation.
    for rel, theme in bundle["themes"].items():
        seeds = theme["seeds"]
        bg, card = seeds["background"], seeds["card"]
        for tok in ("foreground", "codeForeground", "link", "success", "warning", "error"):
            assert _wcag_contrast_ratio(seeds[tok], bg) >= 4.5, (rel, tok, "bg")
            assert _wcag_contrast_ratio(seeds[tok], card) >= 4.5, (rel, tok, "card")
        assert _wcag_contrast_ratio(seeds["primaryForeground"], seeds["primary"]) >= 4.5, (rel, "primary")
        for syn_tok, col in theme["syntax"].items():
            assert _wcag_contrast_ratio(col, bg) >= 4.5, (rel, syn_tok, "bg")
            assert _wcag_contrast_ratio(col, card) >= 4.5, (rel, syn_tok, "card")

    dark_seeds = bundle["themes"]["themes/synapse-neural-qa-dark.json"]["seeds"]
    assert _wcag_contrast_ratio(dark_seeds["sidebar"], dark_seeds["background"]) >= 1.12
    assert 2.6 <= _wcag_contrast_ratio(dark_seeds["cardBorder"], dark_seeds["card"]) <= 3.55

    light_seeds = bundle["themes"]["themes/synapse-neural-qa-light.json"]["seeds"]
    assert _wcag_contrast_ratio(light_seeds["card"], light_seeds["background"]) >= 1.08


def test_theme_compact_junctions_and_list_gutter():
    """Trace the actual strand intersections into the 16px gutter on each side."""
    import xml.etree.ElementTree as ET

    for mode in ("dark", "light"):
        raw = (REPO_ROOT / "assets/theme" / f"field-{mode}.svg").read_text(encoding="utf-8")
        root = ET.fromstring(raw)
        strands = root.find(".//*[@id='threads']")
        paths = [el.get("d") for el in strands.iter() if el.get("d")]
        assert len(paths) >= 3
        assert all("8 100 C" in path and "8 200 S" in path for path in paths)
        for rail in root.findall(".//*[@class='compact']"):
            spark = rail.find("./*[@href='#spark']")
            network = rail.find("./*[@class='network']")
            assert network.get("viewBox") == "0 0 16 400"
            assert (spark.get("x"), spark.get("y")) == ("8", "50%")
            assert "transform" not in spark.attrib
            for height in (420, 460, 500, 501, 670, 1080):
                top = float(rail.get("y").rstrip("%")) * height / 100
                span = float(rail.get("height").rstrip("%")) * height / 100
                assert abs(top + span / 4 - 0.253 * height) < 0.01
                assert abs(top + span / 2 - 0.47 * height) < 0.01
                assert span / 4 > 90
        assert "transform-origin:8px 50%;transform:scale(.88)" in raw
        assert ".network{transform-origin:8px 50%;transform:scaleX(.84)}" in raw
        assert "translateY(" not in raw.split(".compact-spark{", 1)[1].split("}", 1)[0]


def test_theme_reading_surfaces_and_secondary_ink():
    """Measure source colors. Label alpha is a proxy, not a claim about host text rendering."""
    for mode in ("dark", "light"):
        theme = json.loads((REPO_ROOT / "themes" / f"synapse-neural-qa-{mode}.json").read_bytes())
        seeds = theme["seeds"]
        ratio = _wcag_contrast_ratio
        assert ratio(seeds["card"], seeds["background"]) >= 1.14
        assert 3 <= ratio(seeds["cardBorder"], seeds["card"]) <= 3.55
        assert ratio(seeds["foreground"], seeds["background"]) >= (18.5 if mode == "dark" else 16.4)
        for surface in ("card", "sidebar"):
            assert ratio(seeds["foreground"] + "80", seeds[surface]) >= (4.8 if mode == "dark" else 3.2)
        assert min(ratio(token, seeds["card"]) for token in theme["syntax"].values()) >= 5


def test_theme_horizon_and_motion_preferences():
    """Keep the atmospheric arc clear of the deep fade and animations opt-in."""
    import xml.etree.ElementTree as ET

    for mode in ("dark", "light"):
        artwork = REPO_ROOT / "assets/theme"
        home = (artwork / f"verify-{mode}.svg").read_text(encoding="utf-8")
        field = (artwork / f"field-{mode}.svg").read_text(encoding="utf-8")
        root = ET.fromstring(home)
        horizon = root.find(".//*[@id='horizon']")
        links = root.find(".//*[@id='links']")
        assert horizon.get("transform") == links.get("transform") == "translate(0 -72)"
        assert "@media(max-height:490px)" not in home
        assert "#horizon,#links{transform:translateY(clamp(-72px, 65px - 16vw, -38px))}" in home
        assert "#links{opacity:.20}" in home
        assert "#horizon{opacity:" + (".69" if mode == "dark" else ".76") + "}" in home
        assert "#horizon{opacity:" + (".71" if mode == "dark" else ".80") + "}" in home
        for text in (home, field):
            assert "@media(prefers-reduced-motion:no-preference)" in text
            assert "@media(prefers-reduced-motion:reduce)" in text
            assert not any(tag.tag.endswith(("}animate", "}animateMotion", "}animateTransform"))
                           for tag in ET.fromstring(text).iter())
        assert ".signal{animation:drift" in field.split("@media(prefers-reduced-motion:no-preference)", 1)[1]
        assert ".connector-pulse{animation:connectFlow" in field.split("@media(prefers-reduced-motion:no-preference)", 1)[1]


def test_theme_dark_dashed_ring_and_branch_balance():
    """Keep the dashed outline separate from the QA glow at each scale."""
    import xml.etree.ElementTree as ET

    folder = REPO_ROOT / "assets/theme"
    home = (folder / "verify-dark.svg").read_text(encoding="utf-8")
    field = (folder / "field-dark.svg").read_text(encoding="utf-8")
    ring = ET.fromstring(home).find(".//*[@id='synapse-mark']/*[@stroke-dasharray='3 4']")
    assert ring.get("stroke") == "#83BEDD" and ring.get("r") == "26"
    assert 0.60 <= float(ring.get("opacity")) <= 0.70
    assert '#synapse-thread circle[stroke-dasharray]{stroke:#83BEDD;stroke-width:1.45;opacity:.64}' in field
    assert '#synapse-thread circle[stroke-dasharray]{opacity:.46}' in field
    compact = home.partition("@media(max-width:560px),(max-height:520px){")[2].split("\n }", 1)[0]
    assert ".qa-code path,.qa-test path,.qa-matrix path{stroke-width:2.35;stroke:#A6F6FF}" in compact
    assert ".qa-code circle,.qa-test circle,.qa-matrix circle{stroke-width:1.65}" in compact
    assert ".qa-check ellipse{opacity:.12}" in home.split("@media(max-width:380px){")[-1]
    light = (folder / "verify-light.svg").read_text(encoding="utf-8")
    desktop = light.split("@media(min-width:561px){")[-1].split("@media", 1)[0]
    assert 'path[stroke="url(#out)"][stroke-width="1.47"]{stroke-width:1.82}' in desktop
    assert '.qa-code,.qa-test,.qa-matrix,.qa-check{opacity:.95}' in desktop


def test_theme_signature_pair_and_light_core():
    """Preserve the original glyphs and match the center and node palette across surfaces."""
    import xml.etree.ElementTree as ET

    folder = REPO_ROOT / "assets/theme"
    for mode in ("dark", "light"):
        home = (folder / f"verify-{mode}.svg").read_text(encoding="utf-8")
        pair = "#synapse-hub-signature,#teevee98-signature"
        assert pair + "{" in home
        assert "--baseline:calc(50% - 10px - (2% + 24px) * var(--space))" in home
        assert "--space:clamp(0,(100vw - 800px) / 140px,1)" in home
        assert home.count("var(--baseline)") == 2
        assert 'clamp(.58,.58 + (100vw - 340px) / 2000px,.86)' in home
        assert '#horizon path[stroke-width="1.8"]{stroke-width:2.4}' in home
        assert "opacity:.94;stroke-width:2.16" in home
        assert "stroke-width:2.72;opacity:1" in home
        assert "translate(160px,-34px)" in home and "translate(-273px,-34px)" in home

    mark = ET.parse(folder / "verify-light.svg").find(".//*[@id='synapse-mark']")
    field = (folder / "field-light.svg").read_text(encoding="utf-8")
    gradient = ET.fromstring(field).find(".//*[@id='light-core']")
    assert gradient is not None and len(gradient) == 2
    center = mark.find(".//*[@class='hub-core']")
    rim, dot = [e for e in center.iter() if e.tag.endswith("}circle")]
    assert dot.get("fill") == "#fff" and gradient[0].get("stop-color") == "#FFFFFF"
    assert gradient[1].get("stop-color").lower() == rim.get("fill")
    fraction = float(dot.get("r")) / float(rim.get("r"))
    assert all(abs(float(stop.get("offset").rstrip("%")) / 100 - fraction) < 0.0001 for stop in gradient)
    assert 'fill:url(#light-core);stroke:#0084AC;stroke-width:.82' in field
    nodes = mark.findall("./*[@fill='#f8fbff']")
    assert len(nodes) == 4 and 'circle[fill="#0F172E"]{fill:#F8FBFF}' in field
    for node in nodes:
        selector = f'circle[fill="#0F172E"][cx="{node.get("cx")}"]'
        assert selector + "{stroke:" + node.get("stroke").upper() + "}" in field


def test_theme_small_mark_and_light_depth():
    """Keep node rims visible without increasing the compact logo footprint."""
    folder = REPO_ROOT / "assets/theme"
    for mode in ("dark", "light"):
        field = (folder / f"field-{mode}.svg").read_text(encoding="utf-8")
        compact = field.partition("@media(max-width:384px){")[2].split("</style>", 1)[0]
        assert 'circle[fill="#0F172E"]{stroke-width:3.05}' in compact
        assert "stroke-width:3.1;opacity:1" in compact and "scale(" not in compact
        assert (19 + 4.8 + 3.05 / 2) * 32 / 76 * .75 * .90 < 8
        home = (folder / f"verify-{mode}.svg").read_text(encoding="utf-8")
        assert '#synapse-mark circle[stroke-width="1.48"]{stroke-width:1.78}' in home
    seeds = json.loads((REPO_ROOT / "themes/synapse-neural-qa-light.json").read_bytes())["seeds"]
    assert _wcag_contrast_ratio(seeds["sidebar"], seeds["background"]) >= 1.14
    assert _wcag_contrast_ratio(seeds["card"], seeds["background"]) >= 1.17

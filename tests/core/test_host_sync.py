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

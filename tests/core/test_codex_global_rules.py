# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import json
import sys
from pathlib import Path

import pytest

from tools.core import host_sync as hs
from tools.core.sync_agent_rules import render_codex_global


def _cli(home, monkeypatch, capsys, *args, mode="compact", hosts="codex", status=0):
    argv = ["host_sync.py", "--home", str(home), "--hosts", hosts, "--codex-rules", mode, "--json", *args]
    monkeypatch.setattr(sys, "argv", argv)
    assert hs.main() == status
    return json.loads(capsys.readouterr().out)


def _fixture(tmp_path):
    path = tmp_path / ".codex/AGENTS.md"
    path.parent.mkdir()
    hs.upsert_managed_markdown(path, render_codex_global("full"))
    raw = b"\xef\xbb\xbfprivate notes\n\n" + path.read_bytes() + b"\nfooter\n"
    path.write_bytes(raw.replace(b"\n", b"\r\n"))
    return path


def test_positive_codex_rules_roundtrip(tmp_path, monkeypatch, capsys):
    path = _fixture(tmp_path)
    original = path.read_bytes()
    args = tmp_path, monkeypatch, capsys
    preview = _cli(*args, "--dry-run")
    assert preview["changed"] and preview["mode"] == "compact"
    assert "private notes" not in str(preview) and "footer" not in str(preview)
    assert "+# Synapse Hub for Codex" in preview["diff"] and preview["warning"]
    assert path.read_bytes() == original and list(tmp_path.iterdir()) == [path.parent]
    applied = _cli(*args, "--expected-digest", preview["digest"])
    assert applied["changed"] and Path(applied["backup"]).read_bytes() == original
    compact = path.read_bytes()
    assert compact.startswith(b"\xef\xbb\xbfprivate notes\r\n\r\n")
    assert compact.endswith(b"\r\n\r\nfooter\r\n")
    assert b"\n" not in compact.replace(b"\r\n", b"")
    assert not (path.parent / "config.toml").exists() and not (tmp_path / ".agents").exists()
    assert not _cli(*args, "--check")["changed"]
    assert not _cli(*args, "--expected-digest", applied["digest"])["changed"]
    assert hs.sync_global_hosts(home_dir=tmp_path, hosts=["codex"]).hosts[0].status == "synced"
    assert path.read_bytes() == compact
    revert = _cli(*args, "--dry-run", mode="full")
    assert _cli(*args, "--expected-digest", revert["digest"], mode="full")["changed"]
    assert path.read_bytes() == original


def test_negative_codex_rules_ownership(tmp_path, monkeypatch, capsys):
    path = _fixture(tmp_path)
    args = tmp_path, monkeypatch, capsys
    expected = _cli(*args, "--dry-run")["digest"]
    original = path.read_bytes()
    path.write_bytes(original + b"new")
    assert _cli(*args, "--expected-digest", expected, status=1)["error"]
    assert _cli(*args, status=1)["error"]
    assert _cli(*args, "--dry-run", hosts="auto", status=1)["error"]
    for content in (original + original, original.replace(b"BRIDGE:END", b"broken"),
                    original.replace(b"QA", b"custom"), b"<!-- SYNAPSE-HUB:BRIDGE:END --><!-- SYNAPSE-HUB:BRIDGE:START -->"):
        path.write_bytes(content)
        assert _cli(*args, "--dry-run", status=1)["error"]
        assert path.read_bytes() == content
    path.write_bytes(original)
    path.with_name("AGENTS.override.md").write_text("override")
    assert _cli(*args, "--dry-run", status=1)["error"]
    assert path.read_bytes() == original


def test_boundary_codex_rules_empty_legacy(tmp_path, monkeypatch, capsys):
    folder = tmp_path / ".codex"
    folder.mkdir()
    path = folder / "AGENTS.md"
    args = tmp_path, monkeypatch, capsys
    assert _cli(*args, "--check", status=1)["changed"]
    assert not path.exists()
    path.write_text(render_codex_global("full"))
    preview = _cli(*args, "--dry-run")
    _cli(*args, "--expected-digest", preview["digest"])
    assert path.read_text().count("BRIDGE:START") == 1
    assert "ENTERPRISE" not in path.read_text() and "SYNAPSE-HUB CLIENT" not in path.read_text()


def test_cli_codex_rules_policy_digest_and_failure(tmp_path, monkeypatch, capsys):
    target = tmp_path / ".agent/skills/ship/agents/openai.yaml"
    target.parent.mkdir(parents=True)
    before = hs.compute_global_sync_digest(tmp_path)
    target.write_text("policy: {}")
    assert hs.compute_global_sync_digest(tmp_path) != before
    path = _fixture(tmp_path)
    original = path.read_bytes()
    args = tmp_path, monkeypatch, capsys
    preview = _cli(*args, "--dry-run")

    def interrupted(*args):
        raise OSError("write interrupted")

    monkeypatch.setattr(hs.setup_project, "_replace_bytes", interrupted)
    assert _cli(*args, "--expected-digest", preview["digest"], status=1)["error"]
    assert path.read_bytes() == original


def test_cli_codex_rules_single_marker_and_fresh_write(tmp_path, monkeypatch, capsys):
    path = tmp_path / ".codex/AGENTS.md"
    path.parent.mkdir()
    args = tmp_path, monkeypatch, capsys
    before = _cli(*args, "--dry-run")
    _cli(*args, "--expected-digest", before["digest"])
    assert path.read_bytes().startswith(b"<!-- SYNAPSE-HUB:BRIDGE:START -->")
    raw = path.read_bytes()
    for bad in (b"prefix" + raw, raw + b"<!-- SYNAPSE-HUB:BRIDGE:END -->",
                b"<!-- SYNAPSE-HUB:BRIDGE:START -->" + raw):
        path.write_bytes(bad)
        assert _cli(*args, "--dry-run", status=1)["error"]
        assert path.read_bytes() == bad


def test_cli_codex_rules_linked_parent(tmp_path, monkeypatch, capsys):
    dest = tmp_path / "external"
    dest.mkdir()
    (tmp_path / ".codex").symlink_to(dest, target_is_directory=True)
    assert _cli(tmp_path, monkeypatch, capsys, "--dry-run", status=1)["error"]
    assert not list(dest.iterdir())


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_cli_codex_rules_legacy_with_notes(tmp_path, monkeypatch, capsys, eol):
    path = _fixture(tmp_path)
    text = "# Team\n\n" + render_codex_global("full") + "\n# Local\n"
    path.write_bytes(text.replace("\n", eol).encode())
    args = tmp_path, monkeypatch, capsys
    preview = _cli(*args, "--dry-run")
    assert "# Team" not in preview["diff"] and "# Local" not in preview["diff"]
    _cli(*args, "--expected-digest", preview["digest"])
    assert path.read_bytes().startswith(("# Team" + eol * 2 + "<!-- SYNAPSE-HUB:BRIDGE:START").encode())
    assert path.read_bytes().endswith((eol * 2 + "# Local" + eol).encode())
    assert "SYNAPSE-HUB CLIENT" not in path.read_text()


def test_cli_codex_rules_schema_parity():
    info = json.loads((Path(hs._REPO_ROOT) / "tools/tools_schema.json").read_text())
    args = info["tools"]["host_sync"]["args"]
    assert set(args["--codex-rules"]["choices"]) == {"compact", "full"}
    assert args["--expected-digest"]["required"] is False

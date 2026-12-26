#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/core/host_sync.py — Zero-Touch Multi-Host Global AI Sync Engine
---------------------------------------------------------------------
Auto-detects installed AI coding hosts on the user's machine (OpenAI Codex,
Google Antigravity, Claude Code, Cursor IDE, Windsurf) and non-destructively
synchronizes Synapse Hub global rules, skills, slash workflows, and MCP server
entries so every new workspace inherits Synapse Hub automatically.

Usage:
  python tools/core/host_sync.py                     # Auto-detect & sync all hosts
  python tools/core/host_sync.py --check             # Read-only drift check (exit 1 on drift)
  python tools/core/host_sync.py --dry-run           # Preview changes without modifying disk
  python tools/core/host_sync.py --hosts codex,claude --mcp-source local
  python tools/core/host_sync.py --uninstall         # Remove Synapse-managed global assets
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import shutil
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

_toml_mod: Any = None
try:
    import tomllib as _stdlib_tomllib

    _toml_mod = _stdlib_tomllib
except ModuleNotFoundError:  # Python 3.10 stdlib lacks tomllib
    try:
        import tomli as _backport_tomli

        _toml_mod = _backport_tomli
    except ModuleNotFoundError:
        _toml_mod = None


class _FallbackTOMLDecodeError(ValueError):
    """Raised when the stdlib TOML fallback encounters invalid TOML syntax."""


TOMLDecodeError = _toml_mod.TOMLDecodeError if _toml_mod is not None else _FallbackTOMLDecodeError

_CORE_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_ROOT = os.path.dirname(_CORE_DIR)
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools
from tools.core import codex_rules, setup_project
from tools.core.file_lock import FileLock

tools._configure_utf8()

logger = logging.getLogger("synapse.host_sync")

SUPPORTED_HOSTS: Tuple[str, ...] = ("codex", "antigravity", "claude", "cursor", "windsurf")
STATE_FILENAME = ".synapse-hub-host-sync.json"
MCP_SERVER_NAME = "synapse-hub"
_TOML_SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$")


@dataclass(frozen=True)
class HostSyncOutcome:
    """Result for a single AI host operation."""

    host: str
    detected: bool
    status: str
    changed: Tuple[str, ...] = ()
    conflicts: Tuple[str, ...] = ()
    details: str = ""


@dataclass(frozen=True)
class GlobalSyncReport:
    """Aggregate report across all evaluated AI hosts."""

    hub_version: str
    hub_digest: str
    mcp_source: str
    dry_run: bool
    hosts: Tuple[HostSyncOutcome, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "hub_version": self.hub_version,
            "hub_digest": self.hub_digest,
            "mcp_source": self.mcp_source,
            "dry_run": self.dry_run,
            "hosts": [asdict(h) for h in self.hosts],
        }


# ---------------------------------------------------------------------------
# Pure Path, Digest & Config Primitives
# ---------------------------------------------------------------------------


def _ensure_not_symlink(path: Path) -> None:
    if path.is_symlink():
        raise ValueError(f"Refusing symlinked host configuration path: {path}")


def _resolve_local_python_executable(python_executable: Optional[str] = None) -> str:
    """Resolves a runnable Python interpreter for local MCP configs across macOS/Linux/Windows."""
    explicit = (python_executable or "").strip()
    if explicit:
        return explicit
    current = (sys.executable or "").strip()
    if current and not getattr(sys, "frozen", False):
        return current
    return shutil.which("python3") or shutil.which("python") or "python3"


def resolve_mcp_command(
    mcp_source: str = "auto",
    *,
    hub_root: Optional[Path] = None,
    python_executable: Optional[str] = None,
) -> Tuple[str, Dict[str, Any]]:
    """Resolves the global MCP server command dict and effective source ('local' or 'npx')."""
    root = Path(hub_root or setup_project.HUB_ROOT).resolve()
    mcp_script = root / "tools" / "mcp" / "mcp_server.py"
    norm = (mcp_source or "auto").strip().lower()
    if norm not in ("auto", "local", "npx"):
        raise ValueError(f"Unsupported mcp_source: {mcp_source!r}")

    use_local = norm == "local" or (norm == "auto" and (root / ".git").exists() and mcp_script.is_file())
    env_cfg = {"PYTHONIOENCODING": "utf-8", "SYNAPSE_MODE": "client"}
    if use_local:
        py_cmd = _resolve_local_python_executable(python_executable)
        return "local", {
            "command": py_cmd,
            "args": [mcp_script.as_posix()],
            "env": env_cfg,
        }
    return "npx", {
        "command": "npx",
        "args": ["-y", "@teevee98/synapse-hub", "mcp"],
        "env": env_cfg,
    }


def compute_global_sync_digest(hub_root: Optional[Path] = None) -> str:
    """Computes a fast deterministic SHA-256 digest over Hub version, skills index, and bridges."""
    root = Path(hub_root or setup_project.HUB_ROOT).resolve()
    hasher = hashlib.sha256()
    hasher.update(setup_project._resolve_hub_pkg_version().encode("utf-8"))

    watched = [
        root / "plugin.json",
        root / "assets" / "logo.svg",
        root / "assets" / "theme" / "theme-bundle.json",
        root / "skills_index.json",
        root / "templates" / "ai_bridges" / "AGENTS.md",
        root / "templates" / "ai_bridges" / "CLAUDE.md",
        root / "templates" / "ai_bridges" / "windsurfrules",
    ]
    themes_dir = root / "themes"
    if themes_dir.is_dir():
        watched.extend(sorted(themes_dir.glob("*.json")))
    theme_assets = root / "assets" / "theme"
    if theme_assets.is_dir():
        watched.extend(sorted(theme_assets.glob("*.svg")))
    wf_dir = root / ".agent" / "skills"
    if wf_dir.is_dir():
        watched.extend(sorted(wf_dir.glob("*/SKILL.md")))
        watched.extend(sorted(wf_dir.glob("*/agents/openai.yaml")))
    watched.extend(sorted((root / "skills").glob("*/*/agents/openai.yaml")))
    watched.append(root / "tools/core/sync_agent_rules.py")
    claude_cmds = root / ".claude" / "commands"
    if claude_cmds.is_dir():
        watched.extend(sorted(claude_cmds.glob("*.md")))

    for path in watched:
        if path.is_file():
            hasher.update(path.relative_to(root).as_posix().encode("utf-8"))
            hasher.update(b"\0")
            hasher.update(path.read_bytes())
            hasher.update(b"\0")
    return hasher.hexdigest()


_migrate_codex_prefix = codex_rules.migrate_codex_prefix


def upsert_managed_markdown(
    path: Path,
    template_text: str,
    *,
    dry_run: bool = False,
) -> Tuple[bool, str]:
    """Inserts or refreshes a marker-delimited Synapse Hub block without touching user notes."""
    _ensure_not_symlink(path)
    start_marker = setup_project._MD_BRIDGE_START
    end_marker = setup_project._MD_BRIDGE_END
    body = template_text.replace("\r\n", "\n").rstrip("\n")
    block = f"{start_marker}\n{body}\n{end_marker}\n"

    if not path.exists():
        if not dry_run:
            setup_project._replace_bytes(path, block.encode("utf-8"))
        return True, "created"

    is_codex = path.name == "AGENTS.md"
    existing = path.read_bytes().decode("utf-8") if is_codex else path.read_text(encoding="utf-8")
    eol = "\r\n" if "\r\n" in existing else "\n"
    block_eol = block.replace("\n", eol)

    action = "updated"
    if start_marker in existing and end_marker in existing:
        before, rest = existing.split(start_marker, 1)
        _, after = rest.split(end_marker, 1)
        if is_codex:
            before = _migrate_codex_prefix(before, "")
            after = after.removeprefix(eol)
        else:
            after = after.lstrip("\r\n")
        updated = before + block_eol + after
    else:
        updated = _migrate_codex_prefix(existing, block_eol) if is_codex else existing
        if updated == existing:
            prefix = existing.rstrip("\r\n")
            updated = f"{prefix}{eol}{eol}{block_eol}" if prefix else block_eol
            action = "appended"

    if updated == existing:
        return False, "unchanged"
    if not dry_run:
        setup_project._replace_bytes(path, updated.encode("utf-8"))
    return True, action


def remove_managed_markdown(path: Path, *, dry_run: bool = False) -> Tuple[bool, str]:
    """Removes only the marker-delimited Synapse Hub block, deleting the file if nothing remains."""
    _ensure_not_symlink(path)
    if not path.is_file():
        return False, "absent"

    existing = path.read_bytes().decode()
    start_marker = setup_project._MD_BRIDGE_START
    end_marker = setup_project._MD_BRIDGE_END
    if start_marker not in existing or end_marker not in existing:
        return False, "unmanaged"

    before, rest = existing.split(start_marker, 1)
    _, after = rest.split(end_marker, 1)
    if path.name == "AGENTS.md":
        remaining = before + after.removeprefix("\r\n" if after.startswith("\r\n") else "\n")
    else:
        remaining = (before.rstrip("\r\n") + "\n" + after.lstrip("\r\n")).strip()
        if remaining:
            remaining += "\n"
    if not remaining:
        if not dry_run:
            path.unlink()
        return True, "deleted"

    if not dry_run:
        setup_project._replace_bytes(path, remaining.encode("utf-8"))
    return True, "stripped"


def upsert_json_mcp_server(
    path: Path,
    server_name: str,
    server_cfg: Dict[str, Any],
    *,
    dry_run: bool = False,
) -> Tuple[bool, str]:
    """Upserts a single entry inside a JSON config's mcpServers dictionary (fail-closed)."""
    _ensure_not_symlink(path)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Corrupt JSON config in {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"Expected JSON object in {path}")
    else:
        data = {}

    servers = data.get("mcpServers")
    if servers is None:
        servers = {}
        data["mcpServers"] = servers
    elif not isinstance(servers, dict):
        raise ValueError(f"Expected 'mcpServers' object in {path}")

    if servers.get(server_name) == server_cfg:
        return False, "unchanged"

    servers[server_name] = server_cfg
    if not dry_run:
        rendered = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        setup_project._replace_bytes(path, rendered)
    return True, "updated"


def remove_json_mcp_server(
    path: Path,
    server_name: str,
    *,
    dry_run: bool = False,
) -> Tuple[bool, str]:
    """Removes only server_name from mcpServers while retaining all other entries."""
    _ensure_not_symlink(path)
    if not path.is_file():
        return False, "absent"

    data = json.loads(path.read_text(encoding="utf-8"))
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    if not isinstance(servers, dict) or server_name not in servers:
        return False, "absent"

    del servers[server_name]
    if not dry_run:
        rendered = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        setup_project._replace_bytes(path, rendered)
    return True, "removed"


def _strip_toml_sections(text: str, section_names: Sequence[str]) -> str:
    """Removes exact TOML table sections while preserving all other lines and formatting."""
    targets = set(section_names)
    kept: List[str] = []
    skipping = False
    for line in text.splitlines(keepends=True):
        match = _TOML_SECTION_RE.match(line)
        if match:
            skipping = match.group(1).strip() in targets
        if not skipping:
            kept.append(line)
    return "".join(kept)


def _strip_toml_comment(line: str) -> str:
    """Strips an unquoted trailing '#' comment from a TOML line."""
    in_double = False
    in_single = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
        elif in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                in_single = False
        elif ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch == "#":
            return line[:idx]
    return line


def _split_toml_top_level(text: str, delimiter: str) -> List[str]:
    """Splits TOML text on delimiter outside quotes and nested brackets/braces."""
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    in_double = False
    in_single = False
    escaped = False
    for ch in text:
        if escaped:
            escaped = False
            buf.append(ch)
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            buf.append(ch)
            continue
        if in_single:
            if ch == "'":
                in_single = False
            buf.append(ch)
            continue
        if ch == '"':
            in_double = True
            buf.append(ch)
        elif ch == "'":
            in_single = True
            buf.append(ch)
        elif ch in "[{":
            depth += 1
            buf.append(ch)
        elif ch in "]}":
            depth -= 1
            buf.append(ch)
        elif ch == delimiter and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if in_double or in_single or depth != 0:
        raise TOMLDecodeError(f"Unterminated TOML structure in: {text!r}")
    parts.append("".join(buf))
    return parts


def _parse_toml_key_path(raw: str) -> List[str]:
    segments = _split_toml_top_level(raw.strip(), ".")
    keys: List[str] = []
    for seg in segments:
        token = seg.strip()
        if not token:
            raise TOMLDecodeError(f"Empty TOML key segment in {raw!r}")
        if token.startswith('"') and token.endswith('"') and len(token) >= 2:
            keys.append(str(json.loads(token)))
        elif token.startswith("'") and token.endswith("'") and len(token) >= 2:
            keys.append(token[1:-1])
        else:
            keys.append(token)
    return keys


def _parse_toml_value(raw: str) -> Any:
    val = raw.strip()
    if not val:
        raise TOMLDecodeError("Empty TOML value")
    if val.startswith('"'):
        try:
            return json.loads(val)
        except json.JSONDecodeError as exc:
            raise TOMLDecodeError(f"Invalid TOML basic string: {exc}") from exc
    if val.startswith("'"):
        if len(val) < 2 or not val.endswith("'"):
            raise TOMLDecodeError(f"Unterminated TOML literal string: {val!r}")
        return val[1:-1]
    if val.startswith("["):
        if not val.endswith("]"):
            raise TOMLDecodeError(f"Unterminated TOML array: {val!r}")
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_toml_value(item) for item in _split_toml_top_level(inner, ",") if item.strip()]
    if val.startswith("{"):
        if not val.endswith("}"):
            raise TOMLDecodeError(f"Unterminated TOML inline table: {val!r}")
        inner = val[1:-1].strip()
        tbl: Dict[str, Any] = {}
        if not inner:
            return tbl
        for pair in _split_toml_top_level(inner, ","):
            if "=" not in pair:
                raise TOMLDecodeError(f"Invalid inline table entry: {pair!r}")
            k_raw, v_raw = pair.split("=", 1)
            tbl[_parse_toml_key_path(k_raw)[-1]] = _parse_toml_value(v_raw)
        return tbl
    if val == "true":
        return True
    if val == "false":
        return False
    compact = val.replace("_", "")
    if re.fullmatch(r"[+-]?\d+", compact):
        return int(compact)
    try:
        return float(compact)
    except ValueError as exc:
        raise TOMLDecodeError(f"Unsupported TOML value: {val!r}") from exc


def _loads_toml_stdlib_fallback(text: str) -> Dict[str, Any]:
    """Minimal fail-closed TOML parser for Python 3.10 environments lacking tomllib/tomli."""
    root: Dict[str, Any] = {}
    current = root
    for raw_line in text.splitlines():
        line = _strip_toml_comment(raw_line).strip()
        if not line:
            continue
        if line.startswith("["):
            if line.startswith("[[") and line.endswith("]]"):
                path_keys = _parse_toml_key_path(line[2:-2])
                target = root
                for key in path_keys[:-1]:
                    target = target.setdefault(key, {})
                arr = target.setdefault(path_keys[-1], [])
                item: Dict[str, Any] = {}
                arr.append(item)
                current = item
                continue
            if not line.endswith("]"):
                raise TOMLDecodeError(f"Malformed TOML section header: {line!r}")
            path_keys = _parse_toml_key_path(line[1:-1])
            target = root
            for key in path_keys:
                target = target.setdefault(key, {})
            current = target
            continue
        if "=" not in line:
            raise TOMLDecodeError(f"Expected key = value in TOML line: {line!r}")
        key_raw, val_raw = line.split("=", 1)
        keys = _parse_toml_key_path(key_raw)
        target = current
        for key in keys[:-1]:
            target = target.setdefault(key, {})
        target[keys[-1]] = _parse_toml_value(val_raw)
    return root


def loads_toml(text: str) -> Dict[str, Any]:
    """Parses TOML using stdlib tomllib (3.11+), tomli (3.10), or fail-closed stdlib fallback."""
    if _toml_mod is not None:
        return _toml_mod.loads(text)
    return _loads_toml_stdlib_fallback(text)


def _render_toml_mcp_block(server_name: str, server_cfg: Dict[str, Any]) -> str:
    """Renders valid TOML sections for [mcp_servers.<name>] and its .env table."""
    cmd = json.dumps(server_cfg["command"])
    args_str = ", ".join(json.dumps(a) for a in server_cfg.get("args", []))
    lines = [
        f"[mcp_servers.{server_name}]",
        f"command = {cmd}",
        f"args = [{args_str}]",
    ]
    env_map = server_cfg.get("env") or {}
    if env_map:
        lines.append("")
        lines.append(f"[mcp_servers.{server_name}.env]")
        for key, val in env_map.items():
            lines.append(f"{key} = {json.dumps(str(val))}")
    return "\n".join(lines) + "\n"


def upsert_toml_mcp_server(
    path: Path,
    server_name: str,
    server_cfg: Dict[str, Any],
    *,
    dry_run: bool = False,
) -> Tuple[bool, str]:
    """Surgically upserts [mcp_servers.<name>] in a TOML config, validating before & after."""
    _ensure_not_symlink(path)
    existing_text = ""
    if path.exists():
        existing_text = path.read_text(encoding="utf-8")
        try:
            parsed = loads_toml(existing_text)
        except TOMLDecodeError as exc:
            raise ValueError(f"Corrupt TOML config in {path}: {exc}") from exc
        if parsed.get("mcp_servers", {}).get(server_name) == server_cfg:
            return False, "unchanged"

    stripped = _strip_toml_sections(
        existing_text,
        (f"mcp_servers.{server_name}", f"mcp_servers.{server_name}.env"),
    ).rstrip("\r\n")
    block = _render_toml_mcp_block(server_name, server_cfg)
    updated = f"{stripped}\n\n{block}" if stripped else block

    # Validate output TOML before touching disk (fail-closed)
    loads_toml(updated)
    if not dry_run:
        setup_project._replace_bytes(path, updated.encode("utf-8"))
    return True, "updated"


def remove_toml_mcp_server(
    path: Path,
    server_name: str,
    *,
    dry_run: bool = False,
) -> Tuple[bool, str]:
    """Removes [mcp_servers.<name>] sections from TOML config while preserving user entries."""
    _ensure_not_symlink(path)
    if not path.is_file():
        return False, "absent"

    existing_text = path.read_text(encoding="utf-8")
    parsed = loads_toml(existing_text)
    if server_name not in parsed.get("mcp_servers", {}):
        return False, "absent"

    cleaned = _strip_toml_sections(
        existing_text,
        (f"mcp_servers.{server_name}", f"mcp_servers.{server_name}.env"),
    ).rstrip("\r\n")
    final_text = (cleaned + "\n") if cleaned else ""
    loads_toml(final_text)
    if not dry_run:
        setup_project._replace_bytes(path, final_text.encode("utf-8"))
    return True, "removed"


# ---------------------------------------------------------------------------
# Host Detection & Per-Host Adapters
# ---------------------------------------------------------------------------


def _host_marker_exists(host: str, home: Path) -> bool:
    markers = {
        "codex": (home / ".codex").is_dir(),
        "antigravity": (home / ".gemini").is_dir(),
        "claude": (home / ".claude").is_dir() or (home / ".claude.json").is_file(),
        "cursor": (home / ".cursor").is_dir(),
        "windsurf": (home / ".codeium" / "windsurf").is_dir(),
    }
    return bool(markers.get(host, False))


def detect_installed_hosts(home_dir: Optional[Path] = None) -> List[str]:
    """Returns all supported AI hosts detected under home_dir."""
    home = Path(home_dir).resolve() if home_dir is not None else Path.home().resolve()
    return [h for h in SUPPORTED_HOSTS if _host_marker_exists(h, home)]


def _read_bridge_template(filename: str) -> str:
    tpl_path = Path(setup_project.TEMPLATES_DIR) / "ai_bridges" / filename
    return tpl_path.read_text(encoding="utf-8")


def _preview_codex_skills_drift(home: Path) -> bool:
    manifest_file = home / ".agents" / "skills" / ".synapse-managed.json"
    if not manifest_file.is_file():
        return True
    try:
        data = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return True
    sources = setup_project._iter_codex_skill_sources(profile="full")
    expected_digest = setup_project.compute_codex_skills_digest(sources)
    plan = setup_project.plan_skill_removal(home)
    return data.get("skills_digest") != expected_digest or set(plan.unchanged) != set(data.get("baselines", {}))


def _sync_codex(
    home: Path,
    mcp_cfg: Dict[str, Any],
    *,
    dry_run: bool,
) -> HostSyncOutcome:
    changed: List[str] = []
    conflicts: List[str] = []

    active_rules = _codex_block(home)
    upsert_toml_mcp_server(home / ".codex/config.toml", MCP_SERVER_NAME, mcp_cfg, dry_run=True)
    plan = setup_project.plan_skill_removal(home)
    if plan.conflicts:
        return HostSyncOutcome("codex", True, "error", conflicts=plan.conflicts, details="Edited skills")
    if dry_run:
        if _preview_codex_skills_drift(home):
            changed.append(".agents/skills/")
    else:
        res = setup_project.install_codex_skills(str(home), profile="full", adopt_synapse_legacy=True)
        changed.extend(f".agents/skills/{c}" for c in res.changed)
        conflicts.extend(res.conflicts)

    agents_changed, _ = upsert_managed_markdown(
        home / ".codex" / "AGENTS.md",
        active_rules or _read_bridge_template("AGENTS.md"),
        dry_run=dry_run,
    )
    if agents_changed:
        changed.append(".codex/AGENTS.md")

    mcp_changed, _ = upsert_toml_mcp_server(
        home / ".codex" / "config.toml",
        MCP_SERVER_NAME,
        mcp_cfg,
        dry_run=dry_run,
    )
    if mcp_changed:
        changed.append(".codex/config.toml")

    status = ("would_sync" if dry_run else "synced") if changed else "up_to_date"
    return HostSyncOutcome("codex", True, status, tuple(changed), tuple(conflicts))


def _codex_block(home: Path) -> str:
    """Return a verified stock block, rejecting ambiguous ownership before writes."""
    folder = home / ".codex"
    path = folder / "AGENTS.md"
    _ensure_not_symlink(folder)
    _ensure_not_symlink(path)
    return codex_rules.verified_body(path, path.read_bytes()) if path.exists() else ""


def _uninstall_codex(home: Path, *, dry_run: bool) -> HostSyncOutcome:
    plan = setup_project.plan_skill_removal(home)
    _codex_block(home)
    path = home / ".codex" / "AGENTS.md"
    config = path.with_name("config.toml")
    remove_toml_mcp_server(config, MCP_SERVER_NAME, dry_run=True)
    setup_project.apply_skill_removal(home, plan, dry_run=dry_run)
    changed = [f".agents/skills/{key}" for key in plan.unchanged]
    if plan.manifest_digest:
        changed.append(".agents/skills/.synapse-managed.json")
    if remove_managed_markdown(path, dry_run=dry_run)[0]:
        changed.append(".codex/AGENTS.md")
    if remove_toml_mcp_server(config, MCP_SERVER_NAME, dry_run=dry_run)[0]:
        changed.append(".codex/config.toml")
    status = ("would_uninstall" if dry_run else "uninstalled") if changed else "skipped"
    return HostSyncOutcome("codex", True, status, tuple(changed), plan.conflicts)


def _sync_antigravity(
    home: Path,
    *,
    dry_run: bool,
    session_hooks: bool,
) -> HostSyncOutcome:
    plugin_dir = home / ".gemini" / "config" / "plugins" / "synapse-hub"
    owner_file = plugin_dir / ".synapse-owner.json"
    current_ver = setup_project._resolve_hub_pkg_version()
    current_theme_digest = setup_project.compute_antigravity_theme_digest()

    if dry_run:
        needs_sync = True
        if owner_file.is_file():
            try:
                odata = json.loads(owner_file.read_text(encoding="utf-8"))
                needs_sync = (
                    odata.get("version") != current_ver
                    or odata.get("theme_digest", "") != current_theme_digest
                )
            except (OSError, json.JSONDecodeError):
                needs_sync = True
        if needs_sync:
            return HostSyncOutcome("antigravity", True, "would_sync", (".gemini/config/plugins/synapse-hub",))
        return HostSyncOutcome("antigravity", True, "up_to_date")

    before_ver = None
    before_theme_digest = None
    if owner_file.is_file():
        try:
            odata = json.loads(owner_file.read_text(encoding="utf-8"))
            before_ver = odata.get("version")
            before_theme_digest = odata.get("theme_digest", "")
        except (OSError, json.JSONDecodeError):
            before_ver = None
            before_theme_digest = None
    ok = setup_project.inject_antigravity_global_plugin(session_hook=session_hooks, home_dir=home)
    if not ok:
        return HostSyncOutcome("antigravity", True, "error", details="Global Antigravity plugin sync reported conflicts or error")
    if before_ver == current_ver and before_theme_digest == current_theme_digest:
        return HostSyncOutcome("antigravity", True, "up_to_date")
    return HostSyncOutcome("antigravity", True, "synced", (".gemini/config/plugins/synapse-hub",))


def _uninstall_antigravity(home: Path, *, dry_run: bool) -> HostSyncOutcome:
    plugin_dir = home / ".gemini" / "config" / "plugins" / "synapse-hub"
    owner_file = plugin_dir / ".synapse-owner.json"
    if not owner_file.is_file():
        return HostSyncOutcome("antigravity", True, "skipped")
    if not dry_run:
        shutil.rmtree(plugin_dir)
    status = "would_uninstall" if dry_run else "uninstalled"
    return HostSyncOutcome("antigravity", True, status, (".gemini/config/plugins/synapse-hub",))


def _sync_claude(
    home: Path,
    mcp_cfg: Dict[str, Any],
    *,
    dry_run: bool,
    session_hooks: bool,
) -> HostSyncOutcome:
    changed: List[str] = []
    md_changed, _ = upsert_managed_markdown(
        home / ".claude" / "CLAUDE.md",
        _read_bridge_template("CLAUDE.md"),
        dry_run=dry_run,
    )
    if md_changed:
        changed.append(".claude/CLAUDE.md")

    src_cmds = Path(setup_project.HUB_ROOT) / ".claude" / "commands"
    dst_cmds = home / ".claude" / "commands"
    if src_cmds.is_dir():
        if dry_run:
            if not (dst_cmds / ".synapse-managed.json").is_file():
                changed.append(".claude/commands/")
        else:
            cmd_changes = setup_project._deploy_managed_workflow_dir(str(src_cmds), str(dst_cmds))
            changed.extend(f".claude/commands/{c}" for c in cmd_changes)

    mcp_changed, _ = upsert_json_mcp_server(home / ".claude.json", MCP_SERVER_NAME, mcp_cfg, dry_run=dry_run)
    if mcp_changed:
        changed.append(".claude.json")

    if session_hooks and not dry_run:
        setup_project.register_session_hook(home / ".claude" / "settings.json", "claude")

    status = ("would_sync" if dry_run else "synced") if changed else "up_to_date"
    return HostSyncOutcome("claude", True, status, tuple(changed))


def _uninstall_claude(home: Path, *, dry_run: bool) -> HostSyncOutcome:
    changed: List[str] = []
    md_rm, _ = remove_managed_markdown(home / ".claude" / "CLAUDE.md", dry_run=dry_run)
    if md_rm:
        changed.append(".claude/CLAUDE.md")
    mcp_rm, _ = remove_json_mcp_server(home / ".claude.json", MCP_SERVER_NAME, dry_run=dry_run)
    if mcp_rm:
        changed.append(".claude.json")
    removed_cmds = setup_project._cleanup_managed_workflow_dir(
        str(home), os.path.join(".claude", "commands"), "Claude commands", dry_run=dry_run
    )
    if removed_cmds:
        changed.append(".claude/commands/")
    status = ("would_uninstall" if dry_run else "uninstalled") if changed else "skipped"
    return HostSyncOutcome("claude", True, status, tuple(changed))


def _sync_cursor(home: Path, mcp_cfg: Dict[str, Any], *, dry_run: bool) -> HostSyncOutcome:
    mcp_changed, _ = upsert_json_mcp_server(
        home / ".cursor" / "mcp.json", MCP_SERVER_NAME, mcp_cfg, dry_run=dry_run
    )
    changed = (".cursor/mcp.json",) if mcp_changed else ()
    status = ("would_sync" if dry_run else "synced") if changed else "up_to_date"
    return HostSyncOutcome("cursor", True, status, changed)


def _uninstall_cursor(home: Path, *, dry_run: bool) -> HostSyncOutcome:
    mcp_rm, _ = remove_json_mcp_server(home / ".cursor" / "mcp.json", MCP_SERVER_NAME, dry_run=dry_run)
    changed = (".cursor/mcp.json",) if mcp_rm else ()
    status = ("would_uninstall" if dry_run else "uninstalled") if changed else "skipped"
    return HostSyncOutcome("cursor", True, status, changed)


def _sync_windsurf(home: Path, mcp_cfg: Dict[str, Any], *, dry_run: bool) -> HostSyncOutcome:
    changed: List[str] = []
    ws_dir = home / ".codeium" / "windsurf"
    mcp_changed, _ = upsert_json_mcp_server(ws_dir / "mcp_config.json", MCP_SERVER_NAME, mcp_cfg, dry_run=dry_run)
    if mcp_changed:
        changed.append(".codeium/windsurf/mcp_config.json")
    rules_changed, _ = upsert_managed_markdown(
        ws_dir / "memories" / "global_rules.md",
        _read_bridge_template("windsurfrules"),
        dry_run=dry_run,
    )
    if rules_changed:
        changed.append(".codeium/windsurf/memories/global_rules.md")
    status = ("would_sync" if dry_run else "synced") if changed else "up_to_date"
    return HostSyncOutcome("windsurf", True, status, tuple(changed))


def _uninstall_windsurf(home: Path, *, dry_run: bool) -> HostSyncOutcome:
    changed: List[str] = []
    ws_dir = home / ".codeium" / "windsurf"
    mcp_rm, _ = remove_json_mcp_server(ws_dir / "mcp_config.json", MCP_SERVER_NAME, dry_run=dry_run)
    if mcp_rm:
        changed.append(".codeium/windsurf/mcp_config.json")
    rules_rm, _ = remove_managed_markdown(ws_dir / "memories" / "global_rules.md", dry_run=dry_run)
    if rules_rm:
        changed.append(".codeium/windsurf/memories/global_rules.md")
    status = ("would_uninstall" if dry_run else "uninstalled") if changed else "skipped"
    return HostSyncOutcome("windsurf", True, status, tuple(changed))


# ---------------------------------------------------------------------------
# Public Orchestration API
# ---------------------------------------------------------------------------


def _resolve_target_hosts(home: Path, hosts: Optional[Iterable[str]]) -> List[str]:
    if not hosts:
        return detect_installed_hosts(home_dir=home)
    requested = [h.strip().lower() for h in hosts if h and h.strip()]
    if "auto" in requested or "all" in requested:
        return detect_installed_hosts(home_dir=home)
    unknown = [h for h in requested if h not in SUPPORTED_HOSTS]
    if unknown:
        raise ValueError(f"Unknown host(s): {', '.join(unknown)}. Supported: {', '.join(SUPPORTED_HOSTS)}")
    return list(dict.fromkeys(requested))


def _dispatch_host_sync(
    host: str,
    home: Path,
    mcp_cfg: Dict[str, Any],
    *,
    dry_run: bool,
    session_hooks: bool,
) -> HostSyncOutcome:
    try:
        if host == "codex":
            return _sync_codex(home, mcp_cfg, dry_run=dry_run)
        if host == "antigravity":
            return _sync_antigravity(home, dry_run=dry_run, session_hooks=session_hooks)
        if host == "claude":
            return _sync_claude(home, mcp_cfg, dry_run=dry_run, session_hooks=session_hooks)
        if host == "cursor":
            return _sync_cursor(home, mcp_cfg, dry_run=dry_run)
        if host == "windsurf":
            return _sync_windsurf(home, mcp_cfg, dry_run=dry_run)
        return HostSyncOutcome(host, False, "skipped")
    except (OSError, ValueError, json.JSONDecodeError, TOMLDecodeError) as exc:
        return HostSyncOutcome(host, True, "error", details=str(exc))


def _dispatch_host_uninstall(host: str, home: Path, *, dry_run: bool) -> HostSyncOutcome:
    try:
        if host == "codex":
            return _uninstall_codex(home, dry_run=dry_run)
        if host == "antigravity":
            return _uninstall_antigravity(home, dry_run=dry_run)
        if host == "claude":
            return _uninstall_claude(home, dry_run=dry_run)
        if host == "cursor":
            return _uninstall_cursor(home, dry_run=dry_run)
        if host == "windsurf":
            return _uninstall_windsurf(home, dry_run=dry_run)
        return HostSyncOutcome(host, False, "skipped")
    except (OSError, ValueError, json.JSONDecodeError, TOMLDecodeError) as exc:
        return HostSyncOutcome(host, True, "error", details=str(exc))


def _read_saved_mcp_source(home: Path) -> Optional[str]:
    state_path = home / STATE_FILENAME
    if not state_path.is_file():
        return None
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        saved = data.get("mcp_source") if isinstance(data, dict) else None
        if saved in ("local", "npx"):
            return str(saved)
    except (OSError, json.JSONDecodeError):
        return None
    return None


def sync_global_hosts(
    *,
    home_dir: Optional[Path] = None,
    hosts: Optional[Iterable[str]] = None,
    mcp_source: str = "auto",
    dry_run: bool = False,
    session_hooks: bool = False,
) -> GlobalSyncReport:
    """Synchronizes Synapse Hub global rules, skills, and MCP config across detected AI hosts."""
    home = Path(home_dir).resolve() if home_dir is not None else Path.home().resolve()
    requested_source = mcp_source
    if (requested_source or "auto").strip().lower() == "auto":
        requested_source = _read_saved_mcp_source(home) or "auto"
    eff_source, mcp_cfg = resolve_mcp_command(requested_source)
    version = setup_project._resolve_hub_pkg_version()
    digest = compute_global_sync_digest()
    targets = _resolve_target_hosts(home, hosts)

    outcomes: List[HostSyncOutcome] = []
    for host in targets:
        if not _host_marker_exists(host, home):
            outcomes.append(HostSyncOutcome(host, False, "skipped", details="Host directory not found"))
            continue
        outcomes.append(
            _dispatch_host_sync(host, home, mcp_cfg, dry_run=dry_run, session_hooks=session_hooks)
        )

    if not dry_run and all(o.status != "error" for o in outcomes):
        state_path = home / STATE_FILENAME
        payload = {
            "hub_version": version,
            "hub_digest": digest,
            "mcp_source": eff_source,
            "hosts": [o.host for o in outcomes if o.detected],
        }
        setup_project._save_manifest(state_path, payload)

    return GlobalSyncReport(version, digest, eff_source, dry_run, tuple(outcomes))


def uninstall_global_hosts(
    *,
    home_dir: Optional[Path] = None,
    hosts: Optional[Iterable[str]] = None,
    dry_run: bool = False,
) -> GlobalSyncReport:
    """Removes Synapse Hub managed global assets while keeping all personal configs intact."""
    home = Path(home_dir).resolve() if home_dir is not None else Path.home().resolve()
    version = setup_project._resolve_hub_pkg_version()
    digest = compute_global_sync_digest()
    targets = _resolve_target_hosts(home, hosts)

    outcomes = [_dispatch_host_uninstall(h, home, dry_run=dry_run) for h in targets]
    if not dry_run and all(o.status != "error" for o in outcomes):
        state_path = home / STATE_FILENAME
        state_path.unlink(missing_ok=True)
    return GlobalSyncReport(version, digest, "none", dry_run, tuple(outcomes))


def auto_sync_global_hosts_if_stale(
    *,
    home_dir: Optional[Path] = None,
    force: bool = False,
    exclude_hosts: Iterable[str] = (),
) -> Dict[str, Any]:
    """Silently refreshes detected global AI hosts when Hub digest changes (fast no-op when fresh)."""
    if os.environ.get("SYNAPSE_AUTO_SYNC_HOSTS", "1").strip().lower() in ("0", "false", "no", "off"):
        return {"synced": False, "reason": "disabled_by_env"}

    home = Path(home_dir).resolve() if home_dir is not None else Path.home().resolve()
    state_path = home / STATE_FILENAME
    current_digest = compute_global_sync_digest()

    excluded = {h.strip().lower() for h in exclude_hosts if h and h.strip()}

    def eligible_hosts() -> List[str]:
        return [h for h in detect_installed_hosts(home_dir=home) if h not in excluded]

    def skip_reason(hosts: List[str]) -> Optional[str]:
        if not hosts:
            return "no_hosts_detected"
        if force or not state_path.is_file():
            return None
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.debug("Ignoring unreadable host sync state %s: %s", state_path, exc)
            return None
        if isinstance(state, dict) and state.get("hub_digest") == current_digest:
            covered = state.get("hosts")
            if isinstance(covered, list) and all(isinstance(h, str) for h in covered):
                if set(hosts).issubset(covered):
                    return "up_to_date"
        return None

    lock_path = home / ".synapse-hub-host-sync.lock"
    try:
        if reason := skip_reason(eligible_hosts()):
            return {"synced": False, "reason": reason, "digest": current_digest}
        with FileLock(str(lock_path), timeout=2):
            target_hosts = eligible_hosts()
            if reason := skip_reason(target_hosts):
                return {"synced": False, "reason": reason, "digest": current_digest}
            report = sync_global_hosts(home_dir=home, hosts=target_hosts, mcp_source="auto", dry_run=False)
        any_error = any(o.status == "error" for o in report.hosts)
        return {
            "synced": not any_error,
            "reason": "synced" if not any_error else "partial_error",
            "hosts": [o.host for o in report.hosts],
            "digest": current_digest,
        }
    except (OSError, ValueError) as exc:
        return {"synced": False, "reason": "error", "error": str(exc)}


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def _format_report_text(report: GlobalSyncReport, mode_label: str) -> str:
    lines = [
        f"Synapse Hub Global Host Sync ({mode_label}) — v{report.hub_version} [mcp={report.mcp_source}]",
    ]
    if not report.hosts:
        lines.append("  No supported AI hosts detected in home directory.")
        return "\n".join(lines)
    for item in report.hosts:
        suffix = f" ({len(item.changed)} item(s))" if item.changed else ""
        detail = f" — {item.details}" if item.details else ""
        lines.append(f"  - {item.host:12s}: {item.status.upper()}{suffix}{detail}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Auto-detect and synchronize Synapse Hub across global AI hosts (Codex, Antigravity, Claude, Cursor, Windsurf)"
    )
    parser.add_argument(
        "--hosts",
        type=str,
        default="auto",
        help="Comma-separated hosts to target (auto, codex, antigravity, claude, cursor, windsurf)",
    )
    parser.add_argument(
        "--mcp-source",
        type=str,
        choices=["auto", "local", "npx"],
        default="auto",
        help="MCP command target for global configs (default: auto)",
    )
    parser.add_argument("--check", action="store_true", help="Read-only drift check (exits 1 if any host is stale)")
    parser.add_argument("--if-stale", action="store_true", help="Sync only when Hub digest changed (honors SYNAPSE_AUTO_SYNC_HOSTS=0)")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without modifying disk")
    parser.add_argument("--uninstall", action="store_true", help="Remove Synapse-managed global host assets")
    parser.add_argument("--session-hooks", action="store_true", help="Also register native SessionStart hooks")
    parser.add_argument("--home", type=str, default=None, help="Override user home directory (for testing)")
    parser.add_argument("--quiet", action="store_true", help="Suppress stdout output on success")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON report")
    parser.add_argument("--codex-rules", choices=["full", "compact"], help="Only change global Codex instructions")
    parser.add_argument("--expected-digest", help="Current instructions digest from --dry-run")
    args = parser.parse_args()

    home = Path(args.home).resolve() if args.home else None
    host_list = [h.strip() for h in args.hosts.split(",") if h.strip()] if args.hosts else None

    if args.codex_rules or args.expected_digest:
        try:
            if not args.codex_rules or host_list != ["codex"] or args.if_stale or args.uninstall or args.session_hooks:
                raise ValueError("Rules-only mode requires --hosts codex and a rule selection")
            result = codex_rules.select_rules(home or Path.home().resolve(), args.codex_rules,
                                              args.expected_digest, args.dry_run or args.check)
        except (OSError, ValueError, RuntimeError) as exc:
            print(json.dumps({"error": str(exc)}))
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1 if args.check and result["changed"] else 0

    if args.if_stale:
        res = auto_sync_global_hosts_if_stale(home_dir=home)
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        elif not args.quiet:
            print(f"Synapse Hub Global Host Auto-Sync: {res.get('reason')}")
        return 0 if res.get("reason") not in ("error", "partial_error") else 1

    try:
        if args.uninstall:
            report = uninstall_global_hosts(home_dir=home, hosts=host_list, dry_run=args.dry_run)
            mode_label = "DRY-RUN UNINSTALL" if args.dry_run else "UNINSTALL"
        elif args.check:
            report = sync_global_hosts(
                home_dir=home,
                hosts=host_list,
                mcp_source=args.mcp_source,
                dry_run=True,
                session_hooks=args.session_hooks,
            )
            mode_label = "CHECK"
        else:
            report = sync_global_hosts(
                home_dir=home,
                hosts=host_list,
                mcp_source=args.mcp_source,
                dry_run=args.dry_run,
                session_hooks=args.session_hooks,
            )
            mode_label = "DRY-RUN" if args.dry_run else "SYNC"
    except ValueError as exc:
        if args.json:
            print(json.dumps({"status": "ERROR", "error": str(exc)}))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    elif not args.quiet:
        print(_format_report_text(report, mode_label))

    has_errors = any(o.status == "error" for o in report.hosts)
    if has_errors:
        return 1
    if args.check and any(o.status == "would_sync" for o in report.hosts):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/mcp/mcp_resources.py — MCP 2025/2026 Resources Catalog & Safe Reader.

Zero-cycle leaf module exposing Synapse Hub skills (51), personas/specialists (15),
workspace health report, and local ROI + skill telemetry via strictly allowlisted
`synapse://` URIs. Must NOT import `tools.mcp.mcp_server`.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote

DEFAULT_RESOURCE_MAX_BYTES: int = 262_144
_TRUNCATION_SUFFIX: str = "...[truncated]"
_SAFE_SLUG_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$")


class McpResourceError(Exception):
    """Base error for MCP resource resolution with JSON-RPC error code mapping."""

    def __init__(self, message: str, code: int = -32602) -> None:
        super().__init__(message)
        self.code = code


class McpResourceNotFoundError(McpResourceError):
    """Raised when a valid synapse:// URI maps to an unknown resource (-32002)."""

    def __init__(self, uri: str) -> None:
        super().__init__(f"Resource not found: {uri}", code=-32002)


@dataclass(frozen=True)
class McpResourceDTO:
    uri: str
    name: str
    description: str
    mime_type: str

    def to_mcp_dict(self) -> Dict[str, str]:
        return {
            "uri": self.uri,
            "name": self.name,
            "description": self.description,
            "mimeType": self.mime_type,
        }


@dataclass(frozen=True)
class McpResourceTemplateDTO:
    uri_template: str
    name: str
    description: str
    mime_type: str

    def to_mcp_dict(self) -> Dict[str, str]:
        return {
            "uriTemplate": self.uri_template,
            "name": self.name,
            "description": self.description,
            "mimeType": self.mime_type,
        }


@dataclass(frozen=True)
class McpResourceContentDTO:
    uri: str
    mime_type: str
    text: str
    truncated: bool = False

    def to_mcp_dict(self) -> Dict[str, str]:
        return {
            "uri": self.uri,
            "mimeType": self.mime_type,
            "text": self.text,
        }


@dataclass(frozen=True)
class McpResourceListResultDTO:
    resources: Tuple[McpResourceDTO, ...]
    next_cursor: Optional[str] = None

    def to_mcp_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "resources": [item.to_mcp_dict() for item in self.resources],
        }
        if self.next_cursor is not None:
            payload["nextCursor"] = self.next_cursor
        return payload


def _ensure_within_root(target: Path, allowed_root: Path) -> Path:
    """Resolves symlinks and fails closed if target escapes allowed_root."""
    try:
        root_resolved = allowed_root.resolve()
        target_resolved = target.resolve()
    except OSError as exc:
        raise McpResourceError(f"Cannot resolve resource path: {exc}", code=-32602) from exc

    root_norm = os.path.normcase(str(root_resolved))
    target_norm = os.path.normcase(str(target_resolved))
    if target_norm != root_norm and not target_norm.startswith(root_norm + os.sep):
        raise McpResourceError(
            f"Access denied: resource path escapes allowed root '{root_resolved}'",
            code=-32602,
        )
    return target_resolved


def _truncate_utf8(text: str, max_bytes: int) -> Tuple[str, bool]:
    """Truncates text cleanly on a UTF-8 codepoint boundary within max_bytes."""
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text, False
    suffix_bytes = _TRUNCATION_SUFFIX.encode("utf-8")
    budget = max(0, max_bytes - len(suffix_bytes))
    head = raw[:budget].decode("utf-8", errors="ignore")
    return f"{head}{_TRUNCATION_SUFFIX}", True


def _read_bounded_text(file_path: Path, allowed_root: Path, max_bytes: int) -> Tuple[str, bool]:
    resolved = _ensure_within_root(file_path, allowed_root)
    if not resolved.is_file():
        raise McpResourceNotFoundError(str(file_path.name))
    text = resolved.read_text(encoding="utf-8", errors="replace")
    return _truncate_utf8(text, max_bytes)


def _load_skills_entries(hub_root: Path) -> List[Dict[str, Any]]:
    index_path = _ensure_within_root(hub_root / "skills_index.json", hub_root)
    if not index_path.is_file():
        return []
    raw = json.loads(index_path.read_text(encoding="utf-8"))
    entries = raw.get("skills", []) if isinstance(raw, dict) else []
    return [item for item in entries if isinstance(item, dict) and isinstance(item.get("id"), str)]


def _load_persona_entries(hub_root: Path) -> List[Dict[str, Any]]:
    manifest_path = _ensure_within_root(hub_root / "agents_manifest.json", hub_root)
    if not manifest_path.is_file():
        return []
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return []
    out: List[Dict[str, Any]] = []
    for bucket in ("personas", "specialists"):
        items = raw.get(bucket, [])
        if isinstance(items, list):
            for entry in items:
                if isinstance(entry, dict) and isinstance(entry.get("id"), str):
                    out.append(entry)
    return out


def _validate_and_split_uri(uri: str) -> Tuple[str, str]:
    if not isinstance(uri, str) or not uri.strip():
        raise McpResourceError("Resource URI must be a non-empty string.", code=-32602)
    cleaned = uri.strip()
    decoded = unquote(cleaned)
    if "\0" in cleaned or "\0" in decoded or "\\" in cleaned or "\\" in decoded:
        raise McpResourceError(f"Invalid characters in resource URI: {cleaned!r}", code=-32602)
    if ".." in cleaned or ".." in decoded:
        raise McpResourceError(f"Path traversal forbidden in resource URI: {cleaned!r}", code=-32602)
    if not cleaned.startswith("synapse://"):
        raise McpResourceError(f"Unsupported resource URI scheme: {cleaned!r} (expected synapse://)", code=-32602)

    remainder = cleaned[len("synapse://") :]
    parts = remainder.split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise McpResourceError(f"Malformed synapse:// resource URI: {cleaned!r}", code=-32602)
    section, item_id = parts[0], parts[1]
    if not _SAFE_SLUG_RE.match(section) or not _SAFE_SLUG_RE.match(item_id):
        raise McpResourceError(f"Invalid resource identifier in URI: {cleaned!r}", code=-32602)
    return section, item_id


def _build_all_resources(hub_root: Path) -> List[McpResourceDTO]:
    resources: List[McpResourceDTO] = [
        McpResourceDTO(
            uri="synapse://skills/index",
            name="Synapse Hub Skills Index",
            description="Machine-readable JSON catalog of all Synapse Hub QA skills and routing triggers.",
            mime_type="application/json",
        ),
        McpResourceDTO(
            uri="synapse://personas/index",
            name="Synapse Hub Personas & Specialists Manifest",
            description="Declarative JSON catalog of Synapse Hub multi-agent personas, specialists, and FSM stages.",
            mime_type="application/json",
        ),
        McpResourceDTO(
            uri="synapse://reports/health",
            name="Workspace Project Health Report",
            description="Live PROJECT_HEALTH_REPORT.md generated by Synapse Hub AST and quality analysis.",
            mime_type="text/markdown",
        ),
        McpResourceDTO(
            uri="synapse://telemetry/roi",
            name="Local Executive ROI & Skill Telemetry",
            description="100% local git-history Executive ROI metrics combined with skill telemetry summary.",
            mime_type="application/json",
        ),
        McpResourceDTO(
            uri="synapse://knowledge/freshness",
            name="QA Knowledge Freshness & Radar Status",
            description="Live JSON summary of skill freshness TTLs and latest Global QA Radar delta state.",
            mime_type="application/json",
        ),
        McpResourceDTO(
            uri="synapse://knowledge/sources",
            name="Allowlisted Global QA Knowledge Sources & Live Docs",
            description="Machine-readable catalog of allowlisted upstream QA sources and live_docs_url / llms.txt pointers.",
            mime_type="application/json",
        ),
    ]

    for skill in _load_skills_entries(hub_root):
        skill_id = str(skill["id"])
        summary = str(skill.get("summary") or f"Synapse Hub skill '{skill_id}'")
        resources.append(
            McpResourceDTO(
                uri=f"synapse://skills/{skill_id}",
                name=f"Skill: {skill_id}",
                description=summary,
                mime_type="text/markdown",
            )
        )

    for persona in _load_persona_entries(hub_root):
        persona_id = str(persona["id"])
        persona_name = str(persona.get("name") or persona_id)
        role = str(persona.get("role") or persona.get("specialty") or f"Synapse Hub persona '{persona_id}'")
        resources.append(
            McpResourceDTO(
                uri=f"synapse://personas/{persona_id}",
                name=f"Persona: {persona_name}",
                description=role,
                mime_type="text/markdown",
            )
        )

    return resources


def list_resources(
    hub_root: str,
    workspace_root: Optional[str] = None,
    cursor: Optional[str] = None,
    page_size: int = 100,
) -> McpResourceListResultDTO:
    """Lists Synapse Hub static and catalog resources with deterministic cursor pagination."""
    _ = workspace_root
    if not isinstance(page_size, int) or isinstance(page_size, bool) or page_size < 1:
        raise McpResourceError("page_size must be a positive integer.", code=-32602)

    offset = 0
    if cursor is not None and cursor != "":
        if not isinstance(cursor, str) or not cursor.isdigit():
            raise McpResourceError(f"Invalid pagination cursor: {cursor!r}", code=-32602)
        offset = int(cursor)

    all_items = _build_all_resources(Path(hub_root))
    page_slice = all_items[offset : offset + page_size]
    next_offset = offset + page_size
    next_cursor = str(next_offset) if next_offset < len(all_items) else None
    return McpResourceListResultDTO(resources=tuple(page_slice), next_cursor=next_cursor)


def list_resource_templates() -> List[McpResourceTemplateDTO]:
    """Lists RFC 6570 URI templates for dynamic skill and persona lookup."""
    return [
        McpResourceTemplateDTO(
            uri_template="synapse://skills/{skill_id}",
            name="Synapse Hub Skill Document",
            description="Read the full SKILL.md instruction guide for any indexed Synapse Hub QA skill.",
            mime_type="text/markdown",
        ),
        McpResourceTemplateDTO(
            uri_template="synapse://personas/{persona_id}",
            name="Synapse Hub Persona or Specialist Guide",
            description="Read the full persona or specialist protocol markdown for any indexed agent role.",
            mime_type="text/markdown",
        ),
    ]


def _read_health_report(uri: str, workspace_root: Path, max_bytes: int) -> McpResourceContentDTO:
    report_path = workspace_root / "PROJECT_HEALTH_REPORT.md"
    if report_path.is_symlink() or report_path.exists():
        text, truncated = _read_bounded_text(report_path, workspace_root, max_bytes)
        return McpResourceContentDTO(uri=uri, mime_type="text/markdown", text=text, truncated=truncated)

    fallback = (
        "# Project Health Report (Not Yet Generated)\n\n"
        f"`PROJECT_HEALTH_REPORT.md` was not found in `{workspace_root.resolve()}`.\n"
        "Run the `analyze_project` MCP tool or `agent-qa analyze` to generate a fresh health report.\n"
    )
    text, truncated = _truncate_utf8(fallback, max_bytes)
    return McpResourceContentDTO(uri=uri, mime_type="text/markdown", text=text, truncated=truncated)


def _read_roi_telemetry(uri: str, workspace_root: Path, max_bytes: int) -> McpResourceContentDTO:
    from tools.contrib.roi_history_analyzer import analyze_git_roi_history, report_to_dict
    from tools.core.telemetry import get_telemetry_summary

    roi_report = analyze_git_roi_history(
        str(workspace_root.resolve()),
        max_commits=100,
        since_days=90,
        timeout_sec=5,
    )
    telemetry_summary = get_telemetry_summary()
    payload = {
        "workspace": str(workspace_root.resolve()),
        "roi": report_to_dict(roi_report),
        "telemetry": telemetry_summary,
    }
    raw_json = json.dumps(payload, indent=2, ensure_ascii=False)
    text, truncated = _truncate_utf8(raw_json, max_bytes)
    return McpResourceContentDTO(uri=uri, mime_type="application/json", text=text, truncated=truncated)


def complete_resource_argument(
    uri_template: str,
    arg_name: str,
    prefix: str,
    hub_root: str,
    limit: int = 25,
) -> Dict[str, Any]:
    """Returns MCP completion/complete suggestions for synapse:// resource URI templates."""
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise McpResourceError("Completion limit must be a positive integer.", code=-32602)
    needle = (prefix or "").strip().lower()
    hub_path = Path(hub_root)

    if uri_template == "synapse://skills/{skill_id}" and arg_name == "skill_id":
        candidates = [str(s["id"]) for s in _load_skills_entries(hub_path)]
    elif uri_template == "synapse://personas/{persona_id}" and arg_name == "persona_id":
        candidates = [str(p["id"]) for p in _load_persona_entries(hub_path)]
    else:
        raise McpResourceNotFoundError(uri_template)

    if needle:
        starts = [c for c in candidates if c.lower().startswith(needle)]
        contains = [c for c in candidates if needle in c.lower() and not c.lower().startswith(needle)]
        matched = starts + contains
    else:
        matched = candidates

    sliced = matched[:limit]
    return {
        "completion": {
            "values": sliced,
            "total": len(matched),
            "hasMore": len(matched) > len(sliced),
        }
    }


def _read_knowledge_sources(
    uri: str,
    hub_root: Path,
    max_bytes: int,
) -> McpResourceContentDTO:
    """Reads bounded JSON catalog of allowlisted upstream QA sources and live_docs_url pointers."""
    sources_path = hub_root / "docs" / "knowledge_sources.json"
    if not sources_path.is_file():
        payload = json.dumps({"schema_version": "1.0.0", "sources": []}, indent=2)
        text, truncated = _truncate_utf8(payload, max_bytes)
        return McpResourceContentDTO(uri=uri, mime_type="application/json", text=text, truncated=truncated)
    text, truncated = _read_bounded_text(sources_path, hub_root, max_bytes)
    return McpResourceContentDTO(uri=uri, mime_type="application/json", text=text, truncated=truncated)


def _read_knowledge_freshness(
    uri: str,
    hub_root: Path,
    workspace_root: Path,
    max_bytes: int,
) -> McpResourceContentDTO:
    """Reads bounded JSON freshness report combining radar state and skill TTL summary."""
    from tools.lint.validate_skills_schema import validate_skills_freshness

    radar_state: Optional[Dict[str, Any]] = None
    radar_state_available = False
    for base_dir in (workspace_root, hub_root):
        cand = base_dir / ".synapse" / "runtime" / "qa_radar_state.json"
        if not cand.is_file():
            continue
        try:
            _ensure_within_root(cand, base_dir)
            loaded = json.loads(cand.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                radar_state = loaded
                radar_state_available = True
                break
        except (McpResourceError, OSError, json.JSONDecodeError):
            radar_state = None
            radar_state_available = False
            break

    skills_dir = hub_root / "skills"
    if skills_dir.is_dir():
        full_freshness = validate_skills_freshness(skills_dir)
        skills_freshness: Dict[str, Any] = {
            "checked_skills": full_freshness["checked_skills"],
            "fresh_count": full_freshness["fresh_count"],
            "stale_count": full_freshness["stale_count"],
            "untracked_count": full_freshness["untracked_count"],
            "invalid_count": full_freshness["invalid_count"],
            "passed": full_freshness["passed"],
            "stale_skills": [
                r for r in full_freshness["reports"] if r.get("status") in ("stale", "invalid")
            ],
        }
    else:
        skills_freshness = {
            "checked_skills": 0,
            "fresh_count": 0,
            "stale_count": 0,
            "untracked_count": 0,
            "invalid_count": 0,
            "passed": True,
            "stale_skills": [],
        }

    payload = json.dumps(
        {
            "radar_state_available": radar_state_available,
            "radar_state": radar_state,
            "skills_freshness": skills_freshness,
        },
        indent=2,
        ensure_ascii=False,
    )
    text, truncated = _truncate_utf8(payload, max_bytes)
    return McpResourceContentDTO(uri=uri, mime_type="application/json", text=text, truncated=truncated)


def read_resource(
    uri: str,
    hub_root: str,
    workspace_root: Optional[str] = None,
    max_bytes: int = DEFAULT_RESOURCE_MAX_BYTES,
) -> McpResourceContentDTO:
    """Reads a strictly allowlisted synapse:// URI with path-traversal defense and UTF-8 byte cap."""
    if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes < 32:
        raise McpResourceError("max_bytes must be an integer >= 32.", code=-32602)

    section, item_id = _validate_and_split_uri(uri)
    hub_path = Path(hub_root)
    ws_path = Path(workspace_root) if workspace_root else Path(os.environ.get("SYNAPSE_PROJECT_ROOT") or os.getcwd())

    if section == "skills":
        if item_id == "index":
            text, truncated = _read_bounded_text(hub_path / "skills_index.json", hub_path, max_bytes)
            return McpResourceContentDTO(uri=uri, mime_type="application/json", text=text, truncated=truncated)
        skills_map = {str(s["id"]): str(s.get("path", "")) for s in _load_skills_entries(hub_path)}
        rel_path = skills_map.get(item_id)
        if not rel_path:
            raise McpResourceNotFoundError(uri)
        text, truncated = _read_bounded_text(hub_path / rel_path, hub_path, max_bytes)
        return McpResourceContentDTO(uri=uri, mime_type="text/markdown", text=text, truncated=truncated)

    if section == "personas":
        if item_id == "index":
            text, truncated = _read_bounded_text(hub_path / "agents_manifest.json", hub_path, max_bytes)
            return McpResourceContentDTO(uri=uri, mime_type="application/json", text=text, truncated=truncated)
        personas_map = {str(p["id"]): str(p.get("file", "")) for p in _load_persona_entries(hub_path)}
        rel_file = personas_map.get(item_id)
        if not rel_file:
            raise McpResourceNotFoundError(uri)
        text, truncated = _read_bounded_text(hub_path / rel_file, hub_path, max_bytes)
        return McpResourceContentDTO(uri=uri, mime_type="text/markdown", text=text, truncated=truncated)

    if section == "reports" and item_id == "health":
        return _read_health_report(uri, ws_path, max_bytes)

    if section == "telemetry" and item_id == "roi":
        return _read_roi_telemetry(uri, ws_path, max_bytes)

    if section == "knowledge":
        if item_id == "freshness":
            return _read_knowledge_freshness(uri, hub_path, ws_path, max_bytes)
        if item_id == "sources":
            return _read_knowledge_sources(uri, hub_path, max_bytes)
        raise McpResourceNotFoundError(uri)

    raise McpResourceNotFoundError(uri)

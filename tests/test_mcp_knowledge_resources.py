#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario TDD suite for MCP knowledge freshness & live-docs resources."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# 1. POSITIVE SCENARIOS
# ---------------------------------------------------------------------------
def test_mcp_knowledge_positive_list_and_read_resources(tmp_path: Path) -> None:
    from tools.mcp.mcp_resources import list_resources, read_resource

    listed = list_resources(hub_root=str(REPO_ROOT), workspace_root=str(tmp_path), page_size=200)
    uris = {r.uri for r in listed.resources}
    assert "synapse://knowledge/freshness" in uris
    assert "synapse://knowledge/sources" in uris

    # Read sources registry resource
    sources_res = read_resource(
        uri="synapse://knowledge/sources",
        hub_root=str(REPO_ROOT),
        workspace_root=str(tmp_path),
    )
    assert sources_res.mime_type == "application/json"
    assert sources_res.truncated is False
    sources_data = json.loads(sources_res.text)
    assert sources_data["schema_version"] == "1.0.0"
    assert len(sources_data["sources"]) >= 20

    # Read freshness resource with populated runtime radar state
    runtime_dir = tmp_path / ".synapse" / "runtime"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "qa_radar_state.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "last_scanned_at": "2026-12-16T02:00:00+00:00",
                "sources_checked": 22,
                "deltas_count": 1,
                "stale_skills_count": 0,
                "sources": {
                    "playwright-releases": {"latest_ref": "v1.54.0"},
                },
            }
        ),
        encoding="utf-8",
    )

    freshness_res = read_resource(
        uri="synapse://knowledge/freshness",
        hub_root=str(REPO_ROOT),
        workspace_root=str(tmp_path),
    )
    assert freshness_res.mime_type == "application/json"
    freshness_data = json.loads(freshness_res.text)
    assert freshness_data["radar_state_available"] is True
    assert freshness_data["radar_state"]["sources_checked"] == 22
    assert freshness_data["skills_freshness"]["checked_skills"] >= 50


# ---------------------------------------------------------------------------
# 2. NEGATIVE SCENARIOS
# ---------------------------------------------------------------------------
def test_mcp_knowledge_negative_unknown_uri_and_missing_state_fallback(tmp_path: Path) -> None:
    from tools.mcp.mcp_resources import McpResourceNotFoundError, read_resource

    # Unknown knowledge sub-resource raises McpResourceNotFoundError
    with pytest.raises(McpResourceNotFoundError):
        read_resource(
            uri="synapse://knowledge/does-not-exist",
            hub_root=str(REPO_ROOT),
            workspace_root=str(tmp_path),
        )

    # Missing runtime state file gracefully falls back without crashing
    res = read_resource(
        uri="synapse://knowledge/freshness",
        hub_root=str(REPO_ROOT),
        workspace_root=str(tmp_path),
    )
    assert res.mime_type == "application/json"
    payload = json.loads(res.text)
    assert payload["radar_state_available"] is False
    assert payload["radar_state"] is None
    assert payload["skills_freshness"]["checked_skills"] >= 50


# ---------------------------------------------------------------------------
# 3. BOUNDARY SCENARIOS
# ---------------------------------------------------------------------------
def test_mcp_knowledge_boundary_max_bytes_truncation(tmp_path: Path) -> None:
    from tools.mcp.mcp_resources import read_resource

    res = read_resource(
        uri="synapse://knowledge/sources",
        hub_root=str(REPO_ROOT),
        workspace_root=str(tmp_path),
        max_bytes=128,
    )
    assert res.truncated is True
    assert len(res.text.encode("utf-8")) <= 128

    fresh_res = read_resource(
        uri="synapse://knowledge/freshness",
        hub_root=str(REPO_ROOT),
        workspace_root=str(tmp_path),
        max_bytes=128,
    )
    assert fresh_res.truncated is True
    assert len(fresh_res.text.encode("utf-8")) <= 128


# ---------------------------------------------------------------------------
# 4. RESILIENCE & COMPATIBILITY SCENARIOS
# ---------------------------------------------------------------------------
def test_mcp_knowledge_resilience_corrupt_radar_state_and_existing_uris(tmp_path: Path) -> None:
    from tools.mcp.mcp_resources import read_resource

    runtime_dir = tmp_path / ".synapse" / "runtime"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "qa_radar_state.json").write_text("{corrupt-json", encoding="utf-8")

    # Corrupt state file must degrade cleanly instead of crashing MCP server
    res = read_resource(
        uri="synapse://knowledge/freshness",
        hub_root=str(REPO_ROOT),
        workspace_root=str(tmp_path),
    )
    payload = json.loads(res.text)
    assert payload["radar_state_available"] is False
    assert payload["radar_state"] is None

    # Existing core MCP resource remains intact
    skills_idx = read_resource(
        uri="synapse://skills/index",
        hub_root=str(REPO_ROOT),
        workspace_root=str(tmp_path),
    )
    assert skills_idx.mime_type == "application/json"
    assert "skills" in json.loads(skills_idx.text)

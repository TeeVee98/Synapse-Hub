#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario TDD tests for tools/mcp/mcp_resources.py (MCP 2025/2026 Resources)."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

HUB_ROOT = str(Path(__file__).resolve().parent.parent.parent)


def test_positive_list_resources_includes_51_skills_15_personas_and_core_uris(tmp_path: Path) -> None:
    """Positive: lists 51 skills, 15 personas/specialists, health report, ROI telemetry, and reads each cleanly."""
    from dataclasses import FrozenInstanceError
    from tools.mcp.mcp_resources import (
        McpResourceContentDTO,
        McpResourceDTO,
        McpResourceListResultDTO,
        McpResourceTemplateDTO,
        list_resource_templates,
        list_resources,
        read_resource,
    )

    # Verify DTO immutability and default field contracts
    dto_res = McpResourceDTO("synapse://skills/index", "idx", "desc", "application/json")
    dto_tmpl = McpResourceTemplateDTO("synapse://skills/{skill_id}", "t", "d", "text/markdown")
    dto_content = McpResourceContentDTO("synapse://skills/index", "application/json", "{}")
    dto_list = McpResourceListResultDTO(resources=(dto_res,), next_cursor=None)
    assert dto_content.truncated is False
    for immutable_dto, field_name in (
        (dto_res, "uri"),
        (dto_tmpl, "uri_template"),
        (dto_content, "text"),
        (dto_list, "next_cursor"),
    ):
        with pytest.raises(FrozenInstanceError):
            setattr(immutable_dto, field_name, "mutated")

    health_file = tmp_path / "PROJECT_HEALTH_REPORT.md"
    health_file.write_text("# Project Health Report\n\nStatus: GREEN\nScore: 98/100\n", encoding="utf-8")

    listing = list_resources(hub_root=HUB_ROOT, workspace_root=str(tmp_path), page_size=200)
    uris = [r.uri for r in listing.resources]
    assert listing.next_cursor is None

    for core_uri in (
        "synapse://skills/index",
        "synapse://personas/index",
        "synapse://reports/health",
        "synapse://telemetry/roi",
    ):
        assert core_uri in uris

    skill_uris = [u for u in uris if u.startswith("synapse://skills/") and u != "synapse://skills/index"]
    persona_uris = [u for u in uris if u.startswith("synapse://personas/") and u != "synapse://personas/index"]
    assert len(skill_uris) == 52
    assert len(persona_uris) == 15

    templates = list_resource_templates()
    template_uris = {t.uri_template for t in templates}
    assert "synapse://skills/{skill_id}" in template_uris
    assert "synapse://personas/{persona_id}" in template_uris

    skills_index = read_resource("synapse://skills/index", hub_root=HUB_ROOT, workspace_root=str(tmp_path))
    assert skills_index.mime_type == "application/json"
    skills_payload = json.loads(skills_index.text)
    assert len(skills_payload["skills"]) == 52

    skill_doc = read_resource(
        "synapse://skills/mcp-server-and-bridge-qa",
        hub_root=HUB_ROOT,
        workspace_root=str(tmp_path),
    )
    assert skill_doc.mime_type == "text/markdown"
    assert "MCP Server" in skill_doc.text
    assert skill_doc.truncated is False

    personas_index = read_resource("synapse://personas/index", hub_root=HUB_ROOT, workspace_root=str(tmp_path))
    assert personas_index.mime_type == "application/json"
    personas_payload = json.loads(personas_index.text)
    assert len(personas_payload["personas"]) == 9
    assert len(personas_payload["specialists"]) == 6

    persona_doc = read_resource("synapse://personas/orchestrator", hub_root=HUB_ROOT, workspace_root=str(tmp_path))
    assert persona_doc.mime_type == "text/markdown"
    assert len(persona_doc.text.strip()) > 20

    specialist_doc = read_resource(
        "synapse://personas/silent-failure-hunter",
        hub_root=HUB_ROOT,
        workspace_root=str(tmp_path),
    )
    assert specialist_doc.mime_type == "text/markdown"
    assert len(specialist_doc.text.strip()) > 20

    health_doc = read_resource("synapse://reports/health", hub_root=HUB_ROOT, workspace_root=str(tmp_path))
    assert health_doc.mime_type == "text/markdown"
    assert "Status: GREEN" in health_doc.text

    roi_doc = read_resource("synapse://telemetry/roi", hub_root=HUB_ROOT, workspace_root=str(tmp_path))
    assert roi_doc.mime_type == "application/json"
    roi_payload = json.loads(roi_doc.text)
    assert "roi" in roi_payload
    assert "telemetry" in roi_payload
    assert "analyzed_commits" in roi_payload["roi"]

    from tools.mcp.mcp_resources import McpResourceNotFoundError, complete_resource_argument

    skill_comp = complete_resource_argument("synapse://skills/{skill_id}", "skill_id", "mcp-", HUB_ROOT)
    assert "mcp-server-and-bridge-qa" in skill_comp["completion"]["values"]
    persona_comp = complete_resource_argument("synapse://personas/{persona_id}", "persona_id", "orch", HUB_ROOT)
    assert persona_comp["completion"]["values"] == ["orchestrator"]
    paged_comp = complete_resource_argument("synapse://skills/{skill_id}", "skill_id", "", HUB_ROOT, limit=5)
    assert len(paged_comp["completion"]["values"]) == 5
    assert paged_comp["completion"]["total"] == 52
    assert paged_comp["completion"]["hasMore"] is True
    with pytest.raises(McpResourceNotFoundError):
        complete_resource_argument("synapse://unknown/{id}", "id", "", HUB_ROOT)


def test_negative_rejects_traversal_unknown_scheme_and_missing_resources(tmp_path: Path, linked_path) -> None:
    """Negative: rejects non-synapse schemes, path traversal, null bytes, symlink escapes, and unknown IDs."""
    from tools.mcp.mcp_resources import (
        McpResourceError,
        McpResourceNotFoundError,
        read_resource,
    )

    invalid_param_uris = [
        "",
        "   ",
        "file:///etc/passwd",
        "http://127.0.0.1/secret",
        "synapse://skills/../../.env",
        "synapse://skills/%2e%2e/AGENTS.md",
        "synapse://skills/..\\AGENTS.md",
        "synapse://personas/orchestrator\x00.md",
    ]
    for bad_uri in invalid_param_uris:
        with pytest.raises(McpResourceError) as exc_info:
            read_resource(bad_uri, hub_root=HUB_ROOT, workspace_root=str(tmp_path))
        assert exc_info.value.code == -32602

    # Specific error messages kill boolean-operator mutations on URI validation guards
    with pytest.raises(McpResourceError, match="non-empty string"):
        read_resource(None, hub_root=HUB_ROOT, workspace_root=str(tmp_path))  # type: ignore[arg-type]
    with pytest.raises(McpResourceError, match="Invalid characters"):
        read_resource("synapse://skills/foo%00bar", hub_root=HUB_ROOT, workspace_root=str(tmp_path))
    with pytest.raises(McpResourceError, match="Invalid characters"):
        read_resource("synapse://skills/foo%5cbar", hub_root=HUB_ROOT, workspace_root=str(tmp_path))
    with pytest.raises(McpResourceError, match="Path traversal"):
        read_resource("synapse://skills/%2e%2e/AGENTS.md", hub_root=HUB_ROOT, workspace_root=str(tmp_path))

    not_found_uris = [
        "synapse://skills/nonexistent-skill-xyz",
        "synapse://personas/nonexistent-persona-xyz",
        "synapse://unknown/section",
    ]
    for missing_uri in not_found_uris:
        with pytest.raises(McpResourceNotFoundError) as exc_info:
            read_resource(missing_uri, hub_root=HUB_ROOT, workspace_root=str(tmp_path))
        assert exc_info.value.code == -32002

    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    secret_file = outside_dir / "secret.txt"
    secret_file.write_text("TOP_SECRET_DATA", encoding="utf-8")

    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    symlink_report = ws_dir / "PROJECT_HEALTH_REPORT.md"
    linked_path(secret_file, symlink_report)

    with pytest.raises(McpResourceError) as exc_info:
        read_resource("synapse://reports/health", hub_root=HUB_ROOT, workspace_root=str(ws_dir))
    assert exc_info.value.code == -32602


def test_boundary_pagination_utf8_byte_cap_and_missing_health_report(tmp_path: Path) -> None:
    """Boundary: deterministic cursor pagination, UTF-8 safe byte truncation, and graceful missing report."""
    from tools.mcp.mcp_resources import (
        McpResourceError,
        list_resources,
        read_resource,
    )

    full_list = list_resources(hub_root=HUB_ROOT, workspace_root=str(tmp_path), page_size=200)
    paged_uris: list[str] = []
    page_sizes: list[int] = []
    cursor: str | None = None
    for _ in range(20):
        page = list_resources(hub_root=HUB_ROOT, workspace_root=str(tmp_path), cursor=cursor, page_size=15)
        page_sizes.append(len(page.resources))
        paged_uris.extend(r.uri for r in page.resources)
        cursor = page.next_cursor
        if cursor is None:
            break

    assert cursor is None
    assert len(page_sizes) >= 4
    assert paged_uris == [r.uri for r in full_list.resources]
    assert len(set(paged_uris)) == len(paged_uris)

    with pytest.raises(McpResourceError) as bad_cursor_exc:
        list_resources(hub_root=HUB_ROOT, workspace_root=str(tmp_path), cursor="not-an-int")
    assert bad_cursor_exc.value.code == -32602

    with pytest.raises(McpResourceError) as bad_page_exc:
        list_resources(hub_root=HUB_ROOT, workspace_root=str(tmp_path), page_size=0)
    assert bad_page_exc.value.code == -32602

    # Missing PROJECT_HEALTH_REPORT.md degrades gracefully without exception
    missing_health = read_resource("synapse://reports/health", hub_root=HUB_ROOT, workspace_root=str(tmp_path))
    assert missing_health.mime_type == "text/markdown"
    assert missing_health.truncated is False
    assert "PROJECT_HEALTH_REPORT.md" in missing_health.text
    assert "analyze_project" in missing_health.text

    # UTF-8 multi-byte safe truncation cap
    multibyte_text = ("Health Check -- emoji \U0001f680 -- utf8 \u00e9\u00e0\u00fc\n") * 25
    (tmp_path / "PROJECT_HEALTH_REPORT.md").write_text(multibyte_text, encoding="utf-8")
    capped = read_resource(
        "synapse://reports/health",
        hub_root=HUB_ROOT,
        workspace_root=str(tmp_path),
        max_bytes=120,
    )
    assert capped.truncated is True
    assert len(capped.text.encode("utf-8")) <= 120
    assert capped.text.endswith("...[truncated]")

    # Non-git workspace ROI returns valid JSON with 0 commits
    roi = read_resource("synapse://telemetry/roi", hub_root=HUB_ROOT, workspace_root=str(tmp_path))
    roi_data = json.loads(roi.text)
    assert roi_data["roi"]["analyzed_commits"] == 0

    # Malformed skills_index.json / agents_manifest.json entries lacking 'id' are filtered out
    fake_hub = tmp_path / "fake_hub"
    fake_hub.mkdir()
    (fake_hub / "skills_index.json").write_text(
        json.dumps({"skills": [{"name": "missing-id"}, "not-a-dict", {"id": "ok-skill", "path": "a.md"}]}),
        encoding="utf-8",
    )
    (fake_hub / "agents_manifest.json").write_text(
        json.dumps({"personas": [{"name": "missing-id"}, "not-a-dict", {"id": "ok-p", "file": "p.md"}], "specialists": []}),
        encoding="utf-8",
    )
    fake_list = list_resources(hub_root=str(fake_hub), workspace_root=str(tmp_path), page_size=50)
    fake_uris = [r.uri for r in fake_list.resources]
    assert "synapse://skills/ok-skill" in fake_uris
    assert "synapse://personas/ok-p" in fake_uris
    assert len([u for u in fake_uris if u.startswith("synapse://skills/") and u != "synapse://skills/index"]) == 1
    assert len([u for u in fake_uris if u.startswith("synapse://personas/") and u != "synapse://personas/index"]) == 1


def test_resilience_mcp_dto_serialization_and_zero_cycle_import(tmp_path: Path) -> None:
    """Resilience / Contract: exact MCP JSON keys, idempotent reads, and zero circular import of mcp_server."""
    from dataclasses import FrozenInstanceError
    from tools.mcp.mcp_resources import (
        McpResourceContentDTO,
        McpResourceDTO,
        McpResourceListResultDTO,
        McpResourceTemplateDTO,
        list_resource_templates,
        list_resources,
        read_resource,
    )

    # Verify DTO immutability and default field contracts
    dto_res = McpResourceDTO("synapse://skills/index", "idx", "desc", "application/json")
    dto_tmpl = McpResourceTemplateDTO("synapse://skills/{skill_id}", "t", "d", "text/markdown")
    dto_content = McpResourceContentDTO("synapse://skills/index", "application/json", "{}")
    dto_list = McpResourceListResultDTO(resources=(dto_res,), next_cursor=None)
    assert dto_content.truncated is False
    for immutable_dto, field_name in (
        (dto_res, "uri"),
        (dto_tmpl, "uri_template"),
        (dto_content, "text"),
        (dto_list, "next_cursor"),
    ):
        with pytest.raises(FrozenInstanceError):
            setattr(immutable_dto, field_name, "mutated")

    listing = list_resources(hub_root=HUB_ROOT, workspace_root=str(tmp_path), page_size=5)
    list_dict = listing.to_mcp_dict()
    assert "resources" in list_dict
    assert "nextCursor" in list_dict
    first = list_dict["resources"][0]
    assert set(first.keys()) == {"uri", "name", "description", "mimeType"}

    tmpl_dict = list_resource_templates()[0].to_mcp_dict()
    assert set(tmpl_dict.keys()) == {"uriTemplate", "name", "description", "mimeType"}

    r1 = read_resource("synapse://skills/index", hub_root=HUB_ROOT, workspace_root=str(tmp_path))
    r2 = read_resource("synapse://skills/index", hub_root=HUB_ROOT, workspace_root=str(tmp_path))
    assert r1.to_mcp_dict() == r2.to_mcp_dict()
    assert set(r1.to_mcp_dict().keys()) == {"uri", "mimeType", "text"}

    # Zero-cycle AST invariant: mcp_resources must never import mcp_server
    src_path = Path(HUB_ROOT) / "tools" / "mcp" / "mcp_resources.py"
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "mcp_server" not in alias.name
        elif isinstance(node, ast.ImportFrom):
            assert "mcp_server" not in (node.module or "")

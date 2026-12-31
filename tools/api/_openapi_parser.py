#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/_openapi_parser.py — Shared OpenAPI & Swagger Specification Parser
-------------------------------------------------------------------------
Internal shared helper module consolidating OpenAPI 3.0 and Swagger 2.0
schema ingestion, $ref dereferencing, endpoint extraction, and boundary
value test scenario synthesis across API testing tools.
"""
import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools

import json
import re
from typing import Dict, Any, List

tools._configure_utf8()


def load_spec(spec_input: Any) -> Dict[str, Any]:
    """
    Loads OpenAPI / Swagger spec from a file path, raw JSON string, or dict.
    """
    if isinstance(spec_input, dict):
        return spec_input
    if isinstance(spec_input, str):
        if os.path.exists(spec_input):
            with open(spec_input, "r", encoding="utf-8") as f:
                loaded: Dict[str, Any] = json.load(f)
                return loaded
        try:
            parsed: Dict[str, Any] = json.loads(spec_input)
            return parsed
        except Exception:
            raise ValueError(f"Unable to parse spec input as JSON file or string: {spec_input[:100]}")
    raise TypeError(f"Expected dict, str path, or JSON string; got {type(spec_input)}")


def resolve_ref(spec_data: Dict[str, Any], ref_str: str) -> Dict[str, Any]:
    """
    Resolves local JSON pointers such as '#/components/schemas/User' or '#/definitions/User'.
    """
    if not ref_str.startswith("#/"):
        return {}
    parts = ref_str[2:].split("/")
    curr = spec_data
    for p in parts:
        if isinstance(curr, dict) and p in curr:
            curr = curr[p]
        else:
            return {}
    return curr if isinstance(curr, dict) else {}


def extract_endpoints(spec_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Parses paths and HTTP operations into a normalized list of API endpoints.
    """
    endpoints = []
    paths = spec_data.get("paths", {})

    for path, methods in paths.items():
        if not isinstance(methods, dict):
            continue
        for method, details in methods.items():
            if method.lower() not in ("get", "post", "put", "delete", "patch", "options", "head"):
                continue
            if not isinstance(details, dict):
                continue

            summary = details.get("summary", details.get("operationId", f"{method.upper()} {path}"))
            operation_id = details.get("operationId", f"{method.lower()}_{path.replace('/', '_').strip('_')}")
            tags = details.get("tags", ["General"])

            # Parameters (Path, Query, Header)
            parameters = details.get("parameters", [])

            # Request Body Schema (OpenAPI 3.0 application/json)
            req_content = details.get("requestBody", {}).get("content", {})
            schema = req_content.get("application/json", {}).get("schema", {})
            if "$ref" in schema:
                schema = resolve_ref(spec_data, schema["$ref"])

            # Swagger 2.0 body parameter fallback
            if not schema:
                for param in parameters:
                    if param.get("in") == "body" and "schema" in param:
                        s = param["schema"]
                        schema = resolve_ref(spec_data, s["$ref"]) if "$ref" in s else s
                        break

            # Response schemas
            responses = details.get("responses", {})

            endpoints.append({
                "path": path,
                "method": method.upper(),
                "summary": summary,
                "operation_id": operation_id,
                "tags": tags,
                "parameters": parameters,
                "request_schema": schema,
                "responses": responses
            })

    return endpoints


def generate_boundary_scenarios(field_name: str, field_schema: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Generates standard positive and boundary value test scenarios for a given field schema.
    """
    boundaries = []
    f_type = field_schema.get("type", "string")

    if f_type == "string":
        min_l = field_schema.get("minLength", 1)
        max_l = field_schema.get("maxLength", 50)
        boundaries.append({"scenario": f"{field_name} Empty String", "value": "", "expected": 400})
        boundaries.append({
            "scenario": f"{field_name} Below MinLength ({min_l - 1} chars)",
            "value": "A" * max(0, min_l - 1),
            "expected": 400 if min_l > 0 else 200
        })
        boundaries.append({
            "scenario": f"{field_name} Exact MaxLength ({max_l} chars)",
            "value": "A" * max_l,
            "expected": 200
        })
        boundaries.append({
            "scenario": f"{field_name} Exceed MaxLength ({max_l + 1} chars)",
            "value": "A" * (max_l + 1),
            "expected": 400
        })
        boundaries.append({
            "scenario": f"{field_name} Special & XSS Payload",
            "value": "<script>alert(1)</script>",
            "expected": 400
        })

    elif f_type in ("integer", "number"):
        minimum = field_schema.get("minimum", 0)
        maximum = field_schema.get("maximum", 1000)
        boundaries.append({"scenario": f"{field_name} Negative Value ({minimum - 1})", "value": minimum - 1, "expected": 400})
        boundaries.append({"scenario": f"{field_name} Boundary Minimum ({minimum})", "value": minimum, "expected": 200})
        boundaries.append({"scenario": f"{field_name} Boundary Maximum ({maximum})", "value": maximum, "expected": 200})
        boundaries.append({"scenario": f"{field_name} Exceed Maximum ({maximum + 1})", "value": maximum + 1, "expected": 400})
        boundaries.append({"scenario": f"{field_name} 32-bit Integer Overflow", "value": 2147483648, "expected": 400})

    elif f_type == "boolean":
        boundaries.append({"scenario": f"{field_name} Invalid String Instead of Boolean", "value": "not_a_bool", "expected": 400})

    return boundaries


_MDX_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_MDX_IMPORT_EXPORT_RE = re.compile(r"^\s*(?:import|export)\s+")
_MDX_JSX_TAG_RE = re.compile(r"</?[A-Z][A-Za-z0-9_.]*(?:\s+[^<>]*)?/?>")


def _format_schema_type(schema: Any) -> str:
    if not isinstance(schema, dict):
        return "any"
    if isinstance(schema.get("$ref"), str):
        return str(schema["$ref"]).split("/")[-1]
    if schema.get("type") == "array":
        return f"array[{_format_schema_type(schema.get('items'))}]"
    return str(schema.get("type") or "any")


def _raw_request_schema(spec_data: Dict[str, Any], path: str, method: str) -> Dict[str, Any]:
    op = spec_data.get("paths", {}).get(path, {}).get(method.lower(), {})
    if not isinstance(op, dict):
        return {}
    content = op.get("requestBody", {}).get("content", {})
    raw = content.get("application/json", {}).get("schema", {})
    return raw if isinstance(raw, dict) else {}


def _render_endpoint_block(spec_data: Dict[str, Any], ep: Dict[str, Any]) -> List[str]:
    lines = [f"### {ep['method']} {ep['path']}"]
    summary = str(ep.get("summary") or "").strip()
    if summary:
        lines.append(summary)
    for param in ep.get("parameters") or []:
        if not isinstance(param, dict):
            continue
        p_type = _format_schema_type(param.get("schema"))
        lines.append(f"- {param.get('name', '')} ({param.get('in', 'query')}, {p_type})")
    req_schema = _raw_request_schema(spec_data, ep["path"], ep["method"])
    if req_schema:
        lines.append(f"Body: {_format_schema_type(req_schema)}")
    responses = ep.get("responses") or {}
    if isinstance(responses, dict) and responses:
        parts = [f"{code} {str(info.get('description') or '').strip()}".strip() for code, info in sorted(responses.items()) if isinstance(info, dict)]
        if parts:
            lines.append("Responses: " + ", ".join(parts))
    return lines


def render_openapi_tag_sections(spec_data: Dict[str, Any]) -> str:
    """Renders OpenAPI paths grouped into Markdown `## <Tag>` / `### <METHOD> <path>` sections."""
    if not isinstance(spec_data, dict):
        return ""
    endpoints = extract_endpoints(spec_data)
    if not endpoints:
        return ""
    by_tag: Dict[str, List[Dict[str, Any]]] = {}
    for ep in endpoints:
        tags = ep.get("tags") or ["General"]
        for tag in tags:
            by_tag.setdefault(str(tag), []).append(ep)
    sections: List[str] = []
    for tag in sorted(by_tag.keys()):
        block = [f"## {tag}"]
        for ep in sorted(by_tag[tag], key=lambda e: (e["path"], e["method"])):
            block.extend(_render_endpoint_block(spec_data, ep))
        sections.append("\n".join(block))
    return "\n\n".join(sections)


def _strip_frontmatter(lines: List[str]) -> List[str]:
    if not lines or lines[0].strip() != "---":
        return lines
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            return lines[idx + 1 :]
    return lines


def strip_mdx_fence_safe(content: str) -> str:
    """Strips YAML frontmatter, JSX tags, and import/export lines strictly outside fenced code blocks."""
    if not content:
        return ""
    lines = _strip_frontmatter(content.splitlines())
    out: List[str] = []
    fence_char = ""
    fence_len = 0
    for line in lines:
        m = _MDX_FENCE_RE.match(line)
        if m:
            tok = m.group(1)
            if not fence_char:
                fence_char, fence_len = tok[0], len(tok)
            elif tok[0] == fence_char and len(tok) >= fence_len and line.strip() == tok:
                fence_char, fence_len = "", 0
            out.append(line)
            continue
        if fence_char:
            out.append(line)
            continue
        if _MDX_IMPORT_EXPORT_RE.match(line):
            continue
        cleaned = _MDX_JSX_TAG_RE.sub("", line).rstrip()
        if cleaned or line.strip() == "":
            out.append(cleaned)
    return "\n".join(out)

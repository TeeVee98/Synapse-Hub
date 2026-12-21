#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Executable smoke & contract tests for L3 runnable skill examples."""

from __future__ import annotations

import contextlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Tuple

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

GRAPHQL_PROBE_PATH = (
    REPO_ROOT
    / "skills"
    / "05-security-and-compliance"
    / "security-dast-sentinel"
    / "examples"
    / "wstg_v42_graphql_dast_probe.py"
)
DSPY_EXAMPLE_PATH = (
    REPO_ROOT
    / "skills"
    / "11-ai-and-prompting"
    / "mipro-prompt-compiler"
    / "examples"
    / "dspy_35_multimodal_history_eval.py"
)
PLAYWRIGHT_EXAMPLE_PATH = (
    REPO_ROOT
    / "skills"
    / "01-web-automation"
    / "e2e-testing-patterns"
    / "examples"
    / "playwright_2026_retries_clock_aria.ts"
)
K6_EXAMPLE_PATH = (
    REPO_ROOT
    / "skills"
    / "04-performance-and-load"
    / "backend-load-and-stress-patterns"
    / "examples"
    / "k6_v24_ed25519_signed_load.js"
)


def _load_python_example(path: Path, module_name: str) -> types.ModuleType:
    """Dynamically imports a standalone L3 Python example file."""
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None, f"Failed to load spec for {path}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextlib.contextmanager
def _mock_graphql_server(
    responder: Callable[[Any], Tuple[int, Any]],
) -> Iterator[Tuple[str, List[Any]]]:
    """Starts an ephemeral loopback HTTP GraphQL mock server without static sleeps."""
    received_payloads: List[Any] = []

    class _GraphQLHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler contract
            content_len = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(content_len).decode("utf-8")
            parsed = json.loads(raw_body)
            received_payloads.append(parsed)

            status_code, response_obj = responder(parsed)
            encoded = json.dumps(response_obj).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _GraphQLHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}/graphql", received_payloads
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5.0)


def _node_major_version() -> int | None:
    """Returns installed Node.js major version, or None if node is unavailable."""
    if not shutil.which("node"):
        return None
    proc = subprocess.run(["node", "--version"], capture_output=True, text=True, check=True)
    match = re.match(r"v(\d+)\.", proc.stdout.strip())
    return int(match.group(1)) if match else None


def test_graphql_dast_probe_detects_all_vulnerabilities_against_live_mock_server() -> None:
    """Positive: vulnerable loopback GraphQL server triggers GQL-01, GQL-02, and GQL-03."""
    probe = _load_python_example(GRAPHQL_PROBE_PATH, "wstg_v42_graphql_dast_probe_vuln")

    def vulnerable_responder(payload: Any) -> Tuple[int, Any]:
        if isinstance(payload, list):
            return 200, [{"data": {"__typename": "Query"}} for _ in payload]
        query = payload.get("query", "")
        if "__schema" in query:
            return 200, {"data": {"__schema": {"types": [{"name": "User"}]}}}
        return 200, {"data": {"node": {"id": "1"}}}

    with _mock_graphql_server(vulnerable_responder) as (endpoint, received):
        findings = probe.run_wstg_apit_01_audit(endpoint)

    assert len(received) == 3
    assert isinstance(received[0], dict) and "__schema" in received[0]["query"]
    assert isinstance(received[1], dict) and received[1]["query"].count("node {") == 12
    assert isinstance(received[2], list) and len(received[2]) == 25

    by_check = {item["check"]: item for item in findings}
    assert set(by_check.keys()) == {"GQL-01", "GQL-02", "GQL-03"}
    assert by_check["GQL-01"]["severity"] == "MEDIUM"
    assert by_check["GQL-02"]["severity"] == "HIGH"
    assert by_check["GQL-03"]["severity"] == "MEDIUM"


def test_graphql_dast_probe_returns_zero_findings_against_hardened_mock_server() -> None:
    """Negative: hardened fail-closed GraphQL server produces zero false positives."""
    probe = _load_python_example(GRAPHQL_PROBE_PATH, "wstg_v42_graphql_dast_probe_safe")

    def hardened_responder(payload: Any) -> Tuple[int, Any]:
        if isinstance(payload, list):
            return 400, {"errors": [{"message": "Array batching disabled"}]}
        query = payload.get("query", "")
        if "__schema" in query:
            return 403, {"errors": [{"message": "Introspection disabled in production"}]}
        return 400, {"errors": [{"message": "Query depth exceeds maximum limit of 6"}]}

    with _mock_graphql_server(hardened_responder) as (endpoint, received):
        findings = probe.run_wstg_apit_01_audit(endpoint)

    assert len(received) == 3
    assert findings == []


def test_graphql_dast_probe_handles_http_200_graphql_errors_and_capped_batch_boundary() -> None:
    """Boundary: HTTP 200 responses with GraphQL errors or capped batch lengths do not false-flag."""
    probe = _load_python_example(GRAPHQL_PROBE_PATH, "wstg_v42_graphql_dast_probe_boundary")

    def boundary_responder(payload: Any) -> Tuple[int, Any]:
        if isinstance(payload, list):
            return 200, [{"data": {"__typename": "Query"}} for _ in range(5)]
        query = payload.get("query", "")
        if "__schema" in query:
            return 200, {"data": None, "errors": [{"message": "Introspection forbidden"}]}
        return 200, {"data": None, "errors": [{"message": "Max depth limit reached"}]}

    with _mock_graphql_server(boundary_responder) as (endpoint, received):
        findings = probe.run_wstg_apit_01_audit(endpoint)

    assert len(received) == 3
    assert findings == []


@pytest.mark.parametrize(
    "forbidden_endpoint",
    [
        "https://untrusted.example.com/graphql",
        "http://10.0.0.1/graphql",
        "",
        "not-a-valid-url",
    ],
)
def test_graphql_dast_probe_blocks_non_allowlisted_and_empty_hosts(forbidden_endpoint: str) -> None:
    """Security boundary: non-allowlisted or empty hosts fail closed before any network I/O."""
    probe = _load_python_example(GRAPHQL_PROBE_PATH, "wstg_v42_graphql_dast_probe_guard")
    with pytest.raises(ValueError, match="non-allowlisted host"):
        probe.run_wstg_apit_01_audit(forbidden_endpoint)


def test_dspy_multimodal_signature_and_immutable_history_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    """Contract: DSPy 3.5.0 signature defines typed Image/History fields and immutable history append."""
    fake_dspy = types.ModuleType("dspy")

    class _Signature:
        pass

    class _Image:
        pass

    class _History:
        def __init__(self, messages: List[Dict[str, str]]) -> None:
            self.messages = list(messages)

    class _FieldSpec:
        def __init__(self, kind: str, desc: str) -> None:
            self.kind = kind
            self.desc = desc

    fake_dspy.Signature = _Signature  # type: ignore[attr-defined]
    fake_dspy.Image = _Image  # type: ignore[attr-defined]
    fake_dspy.History = _History  # type: ignore[attr-defined]
    fake_dspy.InputField = lambda desc="": _FieldSpec("input", desc)  # type: ignore[attr-defined]
    fake_dspy.OutputField = lambda desc="": _FieldSpec("output", desc)  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "dspy", fake_dspy)
    dspy_example = _load_python_example(DSPY_EXAMPLE_PATH, "dspy_35_multimodal_history_eval_test")

    signature_cls = dspy_example.build_multimodal_qa_signature()
    assert issubclass(signature_cls, _Signature)
    assert signature_cls.__name__ == "VisualDefectVerifier"
    assert signature_cls.__doc__ and "hallucinating" in signature_cls.__doc__

    for input_name in ("screenshot", "history", "question"):
        field = getattr(signature_cls, input_name)
        assert isinstance(field, _FieldSpec) and field.kind == "input" and len(field.desc) > 5
    for output_name in ("verdict", "evidence"):
        field = getattr(signature_cls, output_name)
        assert isinstance(field, _FieldSpec) and field.kind == "output" and len(field.desc) > 5

    # Positive + immutability invariant
    prior: List[Dict[str, str]] = [{"question": "Initial banner check?", "verdict": "PASS"}]
    next_history = dspy_example.append_history_turn(prior, "Is checkout button enabled?", "FAIL")
    assert isinstance(next_history, _History)
    assert len(prior) == 1, "append_history_turn must not mutate caller's prior_messages list"
    assert len(next_history.messages) == 2
    assert next_history.messages[-1] == {"question": "Is checkout button enabled?", "verdict": "FAIL"}

    # Empty boundary
    empty_history = dspy_example.append_history_turn([], "First check?", "ABSTAIN")
    assert isinstance(empty_history, _History)
    assert empty_history.messages == [{"question": "First check?", "verdict": "ABSTAIN"}]


def _check_typescript_syntax(path: Path) -> subprocess.CompletedProcess[str]:
    """Parse the example without executing it or resolving Playwright imports."""
    probe = subprocess.run(
        ["node", "-p", "typeof require('node:module').stripTypeScriptTypes"],
        capture_output=True, text=True, check=True,
    )
    if probe.stdout.strip() != "function":
        # Older Node 22 releases only expose the CLI type stripper.
        return subprocess.run(
            ["node", "--experimental-strip-types", "--check", str(path)],
            capture_output=True, text=True, check=False,
        )

    # Node 24.24 can parse .ts as JavaScript under --check. Transform first
    # because the page constructor uses a TypeScript parameter property.
    transform = subprocess.run(
        ["node", "-e", (
            "const { stripTypeScriptTypes } = require('node:module');"
            "const source = require('node:fs').readFileSync(process.argv[1], 'utf8');"
            "process.stdout.write(stripTypeScriptTypes(source, { mode: 'transform' }));"
        ), str(path)],
        capture_output=True, text=True, check=False,
    )
    if transform.returncode:
        return transform
    return subprocess.run(
        ["node", "--input-type=module", "--check"], input=transform.stdout,
        capture_output=True, text=True, check=False,
    )


def test_typescript_syntax_check_rejects_invalid_source(tmp_path: Path) -> None:
    if (_node_major_version() or 0) < 22:
        pytest.skip("TypeScript syntax checks require Node 22+")
    invalid = tmp_path / "broken.ts"
    invalid.write_text("export const label: string = ;", encoding="utf-8")
    proc = _check_typescript_syntax(invalid)
    assert proc.returncode != 0
    assert "SyntaxError" in proc.stderr


def test_playwright_v166_clean_pom_example_syntax_and_contract() -> None:
    """Executable spec: Playwright v1.66 TS example parses cleanly and upholds Clean POM."""
    content = PLAYWRIGHT_EXAMPLE_PATH.read_text(encoding="utf-8")

    # Contract assertions for Playwright v1.66+ features & Clean POM
    assert "retryStrategy: 'deferred'" in content
    assert "export class SettingsPage" in content
    assert "this.page.clock.install(" in content
    assert "this.page.clock.fastForward(" in content
    assert "toMatchAriaSnapshot(" in content
    assert "waitUntil: 'domcontentloaded'" in content
    assert "waitForTimeout" not in content
    assert "networkidle" not in content

    node_major = _node_major_version()
    if node_major is not None and node_major >= 22:
        proc = _check_typescript_syntax(PLAYWRIGHT_EXAMPLE_PATH)
        assert proc.returncode == 0, f"TypeScript syntax check failed:\n{proc.stderr}"


def test_k6_v24_ed25519_example_syntax_and_contract() -> None:
    """Executable spec: Grafana k6 v2.4.0 Ed25519 JS example parses cleanly and enforces SLA gates."""
    content = K6_EXAMPLE_PATH.read_text(encoding="utf-8")

    assert "from 'k6/experimental/webcrypto'" in content
    assert "{ name: 'Ed25519' }" in content
    assert "crypto.subtle.generateKey(" in content
    assert "crypto.subtle.sign(" in content
    assert "crypto.subtle.verify(" in content
    assert "http_req_failed" in content
    assert "http_req_duration" in content
    assert "X-Signature-Ed25519" in content

    node_major = _node_major_version()
    if node_major is not None:
        proc = subprocess.run(
            ["node", "--check", str(K6_EXAMPLE_PATH)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"JavaScript ESM syntax check failed:\n{proc.stderr}"


@pytest.mark.parametrize(
    ("example_path", "parent_skill_md"),
    [
        (
            GRAPHQL_PROBE_PATH,
            REPO_ROOT / "skills" / "05-security-and-compliance" / "security-dast-sentinel" / "SKILL.md",
        ),
        (
            DSPY_EXAMPLE_PATH,
            REPO_ROOT / "skills" / "11-ai-and-prompting" / "mipro-prompt-compiler" / "SKILL.md",
        ),
        (
            PLAYWRIGHT_EXAMPLE_PATH,
            REPO_ROOT / "skills" / "01-web-automation" / "e2e-testing-patterns" / "SKILL.md",
        ),
        (
            K6_EXAMPLE_PATH,
            REPO_ROOT / "skills" / "04-performance-and-load" / "backend-load-and-stress-patterns" / "SKILL.md",
        ),
    ],
)
def test_all_2026_l3_examples_have_utf8_no_bom_spdx_header_and_skill_links(
    example_path: Path,
    parent_skill_md: Path,
) -> None:
    """Integrity: every L3 example is UTF-8 No BOM, MIT-attributed, and linked from L1 SKILL.md."""
    raw = example_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM detected in {example_path}"
    text = raw.decode("utf-8")
    assert "Thế Vị (@TeeVee98)" in text
    assert "SPDX-License-Identifier: MIT" in text

    skill_text = parent_skill_md.read_text(encoding="utf-8")
    expected_link = f"examples/{example_path.name}"
    assert expected_link in skill_text, f"{parent_skill_md} missing link to {expected_link}"

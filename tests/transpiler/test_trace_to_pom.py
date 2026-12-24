#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario TDD Suite for tools/transpiler/trace_to_pom.py
---------------------------------------------------------
Covers:
  1. Positive: Playwright trace .zip & Chrome DevTools Recorder JSON -> Clean POM
  2. Negative: Zip-slip, zip-bomb limits, corrupt archive, invalid JSON, missing file
  3. Boundary: Empty trace, noise-only network, PII & credential redaction, locator precedence
  4. CLI Contract & Idempotency: --input, --format, --target, --output-dir, --json, --gate
"""

from __future__ import annotations

import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import zipfile
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import Dict, List

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.transpiler.trace_to_pom import (
    LOCATOR_PRIORITY_ORDER,
    MAX_TRACE_ZIP_BYTES,
    MAX_TRACE_ZIP_ENTRIES,
    Trace2PomConfigDTO,
    Trace2PomResultDTO,
    TraceActionEventDTO,
    TraceNetworkStubDTO,
    _extract_url_glob,
    _parse_playwright_trace_zip_detailed,
    build_project_ir_from_trace,
    convert_trace_to_pom,
    detect_trace_format,
    parse_devtools_recorder_json,
    parse_playwright_trace_zip,
    rank_best_locator,
)
from tools.transpiler.universal_ir import LocatorStrategy


def _make_playwright_trace_zip(
    zip_path: Path,
    trace_events: List[Dict[str, object]],
    network_events: List[Dict[str, object]] | None = None,
    extra_entries: Dict[str, bytes] | None = None,
) -> Path:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        trace_lines = "\n".join(json.dumps(ev) for ev in trace_events)
        zf.writestr("trace.trace", trace_lines.encode("utf-8"))
        if network_events is not None:
            net_lines = "\n".join(json.dumps(ev) for ev in network_events)
            zf.writestr("trace.network", net_lines.encode("utf-8"))
        if extra_entries:
            for name, payload in extra_entries.items():
                zf.writestr(name, payload)
    return zip_path


def _sample_playwright_trace_events() -> List[Dict[str, object]]:
    return [
        {
            "type": "before",
            "callId": "call@1",
            "apiName": "page.goto",
            "params": {"url": "https://app.example.local/login"},
            "wallTime": 1000.0,
        },
        {
            "type": "before",
            "callId": "call@2",
            "apiName": "locator.fill",
            "params": {
                "selector": "[data-testid='email-input']",
                "value": "qa.engineer@example.local",
            },
            "wallTime": 1050.0,
        },
        {
            "type": "before",
            "callId": "call@3",
            "apiName": "locator.click",
            "params": {
                "selector": "internal:role=button[name='Sign In'i]",
            },
            "wallTime": 1100.0,
        },
    ]


def _sample_playwright_network_events() -> List[Dict[str, object]]:
    return [
        {
            "type": "resource-snapshot",
            "snapshot": {
                "request": {
                    "method": "GET",
                    "url": "https://app.example.local/static/logo.png",
                    "headers": [],
                },
                "response": {
                    "status": 200,
                    "content": {"text": "binary"},
                },
            },
        },
        {
            "type": "resource-snapshot",
            "snapshot": {
                "request": {
                    "method": "POST",
                    "url": "https://www.google-analytics.com/collect",
                    "headers": [],
                },
                "response": {
                    "status": 204,
                    "content": {"text": ""},
                },
            },
        },
        {
            "type": "resource-snapshot",
            "snapshot": {
                "request": {
                    "method": "POST",
                    "url": "https://app.example.local/api/v1/auth/login",
                    "headers": [
                        {"name": "Authorization", "value": "Bearer eyJhbGciOiJIUzI1NiJ9.secret"},
                    ],
                },
                "response": {
                    "status": 200,
                    "content": {
                        "text": json.dumps(
                            {
                                "status": "ok",
                                "token": "live_jwt_token_999",
                                "user": "qa_user",
                            }
                        )
                    },
                },
            },
        },
    ]


def _sample_devtools_recorder_json() -> Dict[str, object]:
    return {
        "title": "Checkout Order Flow",
        "steps": [
            {
                "type": "navigate",
                "url": "https://shop.example.local/checkout",
            },
            {
                "type": "change",
                "target": "main",
                "selectors": [
                    ["#coupon-field"],
                    ["[data-testid='coupon-code']"],
                    ["xpath//input[@id='coupon-field']"],
                ],
                "value": "SAVE20",
            },
            {
                "type": "click",
                "target": "main",
                "selectors": [
                    ["div > button.css-98x1a"],
                    ["aria/Complete Purchase"],
                    ["[data-testid='submit-order']"],
                ],
            },
        ],
    }


# ---------------------------------------------------------------------------
# 1. POSITIVE SCENARIOS (Playwright .zip & DevTools Recorder JSON -> Clean POM)
# ---------------------------------------------------------------------------


def test_trace2pom_positive_playwright_zip_to_clean_pom(tmp_path: Path) -> None:
    zip_path = _make_playwright_trace_zip(
        tmp_path / "login-trace.zip",
        _sample_playwright_trace_events(),
        _sample_playwright_network_events(),
    )

    assert detect_trace_format(str(zip_path)) == "playwright_zip"
    cfg = Trace2PomConfigDTO(
        input_path=str(zip_path),
        input_format="auto",
        target_framework="playwright-ts",
        page_class_prefix="Login",
        sanitize_pii=True,
        emit_network_stubs=True,
        run_lint_gate=True,
    )
    result = convert_trace_to_pom(cfg)

    assert isinstance(result, Trace2PomResultDTO)
    assert result.success is True
    assert result.detected_format == "playwright_zip"
    assert result.error_code is None
    assert result.actions_captured == 3
    assert result.noise_requests_filtered == 2
    assert result.pii_redactions_applied >= 1
    assert result.lint_defects_count == 0
    assert len(result.pages_generated) >= 1
    assert len(result.tests_generated) == 1

    page_code = "\n".join(v for k, v in result.emitted_files.items() if k.startswith("pages/"))
    test_code = "\n".join(v for k, v in result.emitted_files.items() if k.startswith("tests/"))

    assert "getByRole('button'" in page_code
    assert "Sign In" in page_code
    assert "getByTestId('email-input')" in page_code
    assert "page.locator(" not in test_code
    assert "waitForTimeout" not in test_code
    assert "expect(" in test_code
    assert "page.route(" in test_code
    assert "live_jwt_token_999" not in test_code
    assert "eyJhbGciOiJIUzI1NiJ9" not in test_code


def test_trace2pom_positive_devtools_recorder_json_multi_target(tmp_path: Path) -> None:
    json_path = tmp_path / "checkout.recording.json"
    json_path.write_text(json.dumps(_sample_devtools_recorder_json()), encoding="utf-8")

    assert detect_trace_format(str(json_path)) == "devtools_json"

    for framework in ("playwright-ts", "playwright-python", "cypress-js"):
        cfg = Trace2PomConfigDTO(
            input_path=str(json_path),
            input_format="auto",
            target_framework=framework,  # type: ignore[arg-type]
            page_class_prefix="Checkout",
            run_lint_gate=(framework == "playwright-ts"),
        )
        result = convert_trace_to_pom(cfg)

        assert result.success is True, f"Failed for {framework}: {result.error_message}"
        assert result.detected_format == "devtools_json"
        assert result.actions_captured == 3
        assert len(result.emitted_files) >= 2
        if framework == "playwright-ts":
            assert result.lint_defects_count == 0
            page_code = "\n".join(v for k, v in result.emitted_files.items() if k.startswith("pages/"))
            assert "getByTestId('coupon-code')" in page_code
            assert "getByRole('button'" in page_code
            assert "Complete Purchase" in page_code


def test_trace2pom_positive_locator_priority_and_ir_synthesis() -> None:
    assert LOCATOR_PRIORITY_ORDER == (
        "role",
        "test_id",
        "label",
        "placeholder",
        "text",
        "css",
        "xpath",
    )

    # Verify DTO immutability and default contracts (kills frozen/default boolean mutants)
    default_ev = TraceActionEventDTO(action="click", page_url="https://app.local/", selector_candidates=())
    assert default_ev.is_sensitive is False
    with pytest.raises(FrozenInstanceError):
        default_ev.action = "goto"  # type: ignore[misc]

    default_stub = TraceNetworkStubDTO(
        method="GET", url_pattern="**/api/x", status_code=200, sanitized_response_body="{}"
    )
    with pytest.raises(FrozenInstanceError):
        default_stub.status_code = 500  # type: ignore[misc]

    default_cfg = Trace2PomConfigDTO(input_path="dummy.zip")
    assert default_cfg.sanitize_pii is True
    assert default_cfg.emit_network_stubs is True
    assert default_cfg.run_lint_gate is True
    with pytest.raises(FrozenInstanceError):
        default_cfg.sanitize_pii = False  # type: ignore[misc]

    sample_res = Trace2PomResultDTO(
        success=True,
        detected_format="playwright_zip",
        pages_generated=(),
        tests_generated=(),
        emitted_files={},
        actions_captured=0,
        noise_requests_filtered=0,
        pii_redactions_applied=0,
        lint_defects_count=0,
    )
    with pytest.raises(FrozenInstanceError):
        sample_res.success = False  # type: ignore[misc]

    # Verify URL glob extraction for both root-empty path and concrete API path
    assert _extract_url_glob("https://app.example.local") == "**/"
    assert _extract_url_glob("https://app.example.local/api/v1/orders") == "**/api/v1/orders"

    loc_role = rank_best_locator(
        ("xpath//button", "#btn", "[data-testid='pay-btn']", "role=button[name='Pay Now']"),
        element_index=1,
    )
    assert loc_role.strategy == LocatorStrategy.ROLE
    assert loc_role.value == "button[name='Pay Now']"

    loc_testid = rank_best_locator(
        ("div > input.x", "text=Email", "[data-testid='user-email']"),
        element_index=2,
    )
    assert loc_testid.strategy == LocatorStrategy.TEST_ID
    assert loc_testid.value == "user-email"

    loc_label = rank_best_locator(
        ("div > input", "placeholder=Enter name", "label=Full Name"),
        element_index=3,
    )
    assert loc_label.strategy == LocatorStrategy.LABEL
    assert loc_label.value == "Full Name"

    loc_placeholder = rank_best_locator(
        ("div > input", "text=Search", "placeholder=Search products"),
        element_index=4,
    )
    assert loc_placeholder.strategy == LocatorStrategy.PLACEHOLDER
    assert loc_placeholder.value == "Search products"

    events = [
        TraceActionEventDTO(action="goto", page_url="https://app.local/orders", selector_candidates=()),
        TraceActionEventDTO(
            action="click",
            page_url="https://app.local/orders",
            selector_candidates=("[data-testid='new-order']",),
        ),
    ]
    stubs = [
        TraceNetworkStubDTO(
            method="GET",
            url_pattern="**/api/orders",
            status_code=200,
            sanitized_response_body='{"items": []}',
        )
    ]
    ir = build_project_ir_from_trace(events, stubs, Trace2PomConfigDTO(input_path="dummy.zip"))
    assert len(ir.pages) == 1
    assert len(ir.test_cases) == 1
    assert len(ir.test_cases[0].hermetic_fixtures) == 1


# ---------------------------------------------------------------------------
# 2. NEGATIVE SCENARIOS (Zip-Slip, Archive Limits, Corrupt Zip, Invalid JSON)
# ---------------------------------------------------------------------------


def test_trace2pom_negative_zip_slip_blocked(tmp_path: Path) -> None:
    evil_zip = tmp_path / "evil-slip.zip"
    _make_playwright_trace_zip(
        evil_zip,
        _sample_playwright_trace_events(),
        extra_entries={"../../escape.txt": b"pwned"},
    )

    with pytest.raises(ValueError, match="ZIP_SLIP"):
        parse_playwright_trace_zip(str(evil_zip))

    result = convert_trace_to_pom(Trace2PomConfigDTO(input_path=str(evil_zip)))
    assert result.success is False
    assert result.error_code == "ZIP_SLIP_DETECTED"
    assert not (tmp_path.parent / "escape.txt").exists()

    # Absolute POSIX and Windows drive-letter entries must each be blocked independently
    for idx, bad_entry in enumerate(("/etc/passwd", "C:/Windows/evil.txt")):
        abs_zip = _make_playwright_trace_zip(
            tmp_path / f"evil-abs-{idx}.zip",
            _sample_playwright_trace_events(),
            extra_entries={bad_entry: b"nope"},
        )
        with pytest.raises(ValueError, match="ZIP_SLIP"):
            parse_playwright_trace_zip(str(abs_zip))


def test_trace2pom_negative_archive_entry_and_size_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert MAX_TRACE_ZIP_BYTES == 50 * 1024 * 1024
    assert MAX_TRACE_ZIP_ENTRIES == 2000

    # Test entry count limit via monkeypatch for speed
    monkeypatch.setattr("tools.transpiler.trace_to_pom.MAX_TRACE_ZIP_ENTRIES", 2)
    too_many = _make_playwright_trace_zip(
        tmp_path / "many.zip",
        _sample_playwright_trace_events(),
        extra_entries={"a.txt": b"1", "b.txt": b"2"},
    )
    res_entries = convert_trace_to_pom(Trace2PomConfigDTO(input_path=str(too_many)))
    assert res_entries.success is False
    assert res_entries.error_code == "ARCHIVE_LIMIT_EXCEEDED"

    # Test byte size limit via monkeypatch
    monkeypatch.setattr("tools.transpiler.trace_to_pom.MAX_TRACE_ZIP_ENTRIES", 2000)
    monkeypatch.setattr("tools.transpiler.trace_to_pom.MAX_TRACE_ZIP_BYTES", 32)
    oversize = _make_playwright_trace_zip(
        tmp_path / "big.zip",
        _sample_playwright_trace_events(),
    )
    res_bytes = convert_trace_to_pom(Trace2PomConfigDTO(input_path=str(oversize)))
    assert res_bytes.success is False
    assert res_bytes.error_code == "ARCHIVE_LIMIT_EXCEEDED"


def test_trace2pom_negative_corrupt_archive_invalid_json_and_missing_file(tmp_path: Path) -> None:
    corrupt_zip = tmp_path / "corrupt.zip"
    corrupt_zip.write_bytes(b"PK\x03\x04not-a-valid-zip-archive")
    res_corrupt = convert_trace_to_pom(
        Trace2PomConfigDTO(input_path=str(corrupt_zip), input_format="playwright_zip")
    )
    assert res_corrupt.success is False
    assert res_corrupt.error_code == "CORRUPT_ARCHIVE"

    bad_json = tmp_path / "broken.json"
    bad_json.write_text('{"title": "Missing steps"}', encoding="utf-8")
    with pytest.raises(ValueError, match="INVALID_SCHEMA"):
        detect_trace_format(str(bad_json))
    with pytest.raises(ValueError):
        parse_devtools_recorder_json(str(bad_json))
    res_json = convert_trace_to_pom(
        Trace2PomConfigDTO(input_path=str(bad_json), input_format="devtools_json")
    )
    assert res_json.success is False
    assert res_json.error_code == "INVALID_SCHEMA"

    # Format detection: valid zip with non-.zip extension AND invalid bytes with .zip extension
    zip_non_ext = _make_playwright_trace_zip(
        tmp_path / "trace.archive",
        _sample_playwright_trace_events(),
    )
    assert detect_trace_format(str(zip_non_ext)) == "playwright_zip"

    fake_ext_zip = tmp_path / "not-really.zip"
    fake_ext_zip.write_bytes(b"NOT_A_ZIP_HEADER")
    with pytest.raises(ValueError, match="CORRUPT_ARCHIVE"):
        detect_trace_format(str(fake_ext_zip))

    missing = tmp_path / "does_not_exist.zip"
    with pytest.raises(FileNotFoundError):
        detect_trace_format(str(missing))
    with pytest.raises(FileNotFoundError):
        detect_trace_format(str(tmp_path))
    with pytest.raises(FileNotFoundError):
        detect_trace_format("")
    res_missing = convert_trace_to_pom(Trace2PomConfigDTO(input_path=str(missing)))
    assert res_missing.success is False
    assert res_missing.error_code == "FILE_NOT_FOUND"

    # Unsupported target framework
    valid_json = tmp_path / "ok.json"
    valid_json.write_text(json.dumps(_sample_devtools_recorder_json()), encoding="utf-8")
    res_target = convert_trace_to_pom(
        Trace2PomConfigDTO(input_path=str(valid_json), target_framework="unknown-fw")  # type: ignore[arg-type]
    )
    assert res_target.success is False
    assert res_target.error_code == "UNSUPPORTED_TARGET"


# ---------------------------------------------------------------------------
# 3. BOUNDARY SCENARIOS (Empty Trace, Noise-Only, PII Redaction)
# ---------------------------------------------------------------------------


def test_trace2pom_boundary_empty_trace_and_noise_only(tmp_path: Path) -> None:
    empty_zip = _make_playwright_trace_zip(
        tmp_path / "empty.zip",
        [],
        [
            {
                "type": "resource-snapshot",
                "snapshot": {
                    "request": {"method": "GET", "url": "https://cdn.local/app.css", "headers": []},
                    "response": {"status": 200, "content": {"text": "body{}"}},
                },
            },
            {
                "type": "resource-snapshot",
                "snapshot": {
                    "request": {"method": "GET", "url": "https://cdn.local/hero.png", "headers": []},
                    "response": {"status": 200, "content": {"text": ""}},
                },
            },
            {
                "type": "resource-snapshot",
                "snapshot": {
                    "request": {"method": "POST", "url": "https://sentry.io/api/1/envelope", "headers": []},
                    "response": {"status": 200, "content": {"text": ""}},
                },
            },
        ],
    )
    events, stubs, noise_count = parse_playwright_trace_zip(str(empty_zip))
    assert events == []
    assert stubs == []
    assert noise_count == 3

    res_empty = convert_trace_to_pom(Trace2PomConfigDTO(input_path=str(empty_zip)))
    assert res_empty.success is False
    assert res_empty.error_code == "EMPTY_TRACE"

    empty_devtools = tmp_path / "empty-devtools.json"
    empty_devtools.write_text(json.dumps({"title": "Empty", "steps": []}), encoding="utf-8")
    res_empty_dt = convert_trace_to_pom(Trace2PomConfigDTO(input_path=str(empty_devtools)))
    assert res_empty_dt.success is False
    assert res_empty_dt.error_code == "EMPTY_TRACE"

    fallback_loc = rank_best_locator(("", "   "), element_index=0)
    assert fallback_loc.strategy == LocatorStrategy.CSS
    assert fallback_loc.name.startswith("el")


def test_trace2pom_boundary_pii_and_password_redaction(tmp_path: Path) -> None:
    events = [
        {
            "type": "before",
            "apiName": "page.goto",
            "params": {"url": "https://bank.example.local/signin"},
            "wallTime": 100.0,
        },
        {
            "type": "before",
            "apiName": "locator.fill",
            "params": {
                "selector": "[data-testid='password-field']",
                "value": "SuperSecretP@ssw0rd!",
            },
            "wallTime": 110.0,
        },
        {
            "type": "before",
            "apiName": "locator.click",
            "params": {"selector": "role=button[name='Submit']"},
            "wallTime": 120.0,
        },
    ]
    network = [
        {
            "type": "resource-snapshot",
            "snapshot": {
                "request": {
                    "method": "POST",
                    "url": "https://bank.example.local/api/login",
                    "headers": [{"name": "Authorization", "value": "Bearer ultra_secret_jwt"}],
                },
                "response": {
                    "status": 200,
                    "content": {
                        "text": json.dumps(
                            {
                                "password": "RawPassword999",
                                "credit_card": "4111222233334444",
                                "email": "real.person@bank.com",
                            }
                        )
                    },
                },
            },
        }
    ]
    pii_zip = _make_playwright_trace_zip(tmp_path / "pii.zip", events, network)
    # Also verify non-'before' events and non-dict JSON lines are ignored cleanly
    with zipfile.ZipFile(pii_zip, "a", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "extra.trace",
            '\n[1, 2, 3]\n{"type": "after", "apiName": "page.goto", "params": {"url": "https://ignored.local"}}\n',
        )

    parsed_evs, parsed_stubs, _, default_redactions = _parse_playwright_trace_zip_detailed(str(pii_zip))
    assert len(parsed_evs) == 3
    assert default_redactions >= 2
    assert "RawPassword999" not in parsed_stubs[0].sanitized_response_body

    result = convert_trace_to_pom(Trace2PomConfigDTO(input_path=str(pii_zip), sanitize_pii=True))

    assert result.success is True
    assert result.pii_redactions_applied >= 2
    combined_output = "\n".join(result.emitted_files.values())
    assert "SuperSecretP@ssw0rd!" not in combined_output
    assert "RawPassword999" not in combined_output
    assert "4111222233334444" not in combined_output
    assert "ultra_secret_jwt" not in combined_output
    assert "REDACTED_SECRET" in combined_output


# ---------------------------------------------------------------------------
# 4. CLI CONTRACT & DETERMINISTIC IDEMPOTENCY
# ---------------------------------------------------------------------------


def test_trace2pom_cli_contract_json_gate_and_idempotency(tmp_path: Path) -> None:
    zip_path = _make_playwright_trace_zip(
        tmp_path / "cli-trace.zip",
        _sample_playwright_trace_events(),
        _sample_playwright_network_events(),
    )
    out_dir_1 = tmp_path / "out1"
    out_dir_2 = tmp_path / "out2"
    script_path = str(REPO_ROOT / "tools" / "transpiler" / "trace_to_pom.py")

    proc1 = run_cli_inprocess(
        [
            sys.executable,
            script_path,
            "--input",
            str(zip_path),
            "--output-dir",
            str(out_dir_1),
            "--json",
            "--gate",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc1.returncode == 0, f"CLI failed: {proc1.stderr}\n{proc1.stdout}"
    payload1 = json.loads(proc1.stdout)
    assert payload1["success"] is True
    assert payload1["detected_format"] == "playwright_zip"
    assert payload1["lint_defects_count"] == 0
    assert len(payload1["written_files"]) >= 2

    # Verify UTF-8 No BOM on disk
    for rel_path in payload1["written_files"]:
        full_file = out_dir_1 / rel_path
        assert full_file.is_file()
        raw_bytes = full_file.read_bytes()
        assert not raw_bytes.startswith(b"\xef\xbb\xbf"), f"BOM found in {rel_path}"

    # Second run must produce byte-for-byte identical output
    proc2 = run_cli_inprocess(
        [
            sys.executable,
            script_path,
            "--input",
            str(zip_path),
            "--output-dir",
            str(out_dir_2),
            "--json",
            "--gate",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc2.returncode == 0
    payload2 = json.loads(proc2.stdout)
    assert payload1["written_files"] == payload2["written_files"]
    for rel_path in payload1["written_files"]:
        assert (out_dir_1 / rel_path).read_bytes() == (out_dir_2 / rel_path).read_bytes()

    # Negative CLI gate test -> exit code 1 with structured JSON
    bad_file = tmp_path / "invalid.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    proc_fail = run_cli_inprocess(
        [
            sys.executable,
            script_path,
            "--input",
            str(bad_file),
            "--json",
            "--gate",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc_fail.returncode == 1
    fail_payload = json.loads(proc_fail.stdout)
    assert fail_payload["success"] is False
    assert fail_payload["error_code"] is not None


def test_w0_07_build_project_ir_preserves_fill_and_click_steps() -> None:
    """Regression: Extracted _build_ir_test_steps keeps FILL (with PII redaction) and CLICK steps."""
    from tools.transpiler.universal_ir import ActionType

    events = [
        TraceActionEventDTO(action="goto", page_url="https://app.example.local/login", selector_candidates=()),
        TraceActionEventDTO(
            action="fill",
            page_url="https://app.example.local/login",
            selector_candidates=("[data-testid='email-input']",),
            input_value="user@example.local",
        ),
        TraceActionEventDTO(
            action="fill",
            page_url="https://app.example.local/login",
            selector_candidates=("[data-testid='password-input']",),
            input_value="raw-secret",
            is_sensitive=True,
        ),
        TraceActionEventDTO(
            action="click",
            page_url="https://app.example.local/login",
            selector_candidates=("internal:role=button[name='Sign In'i]",),
        ),
    ]
    ir = build_project_ir_from_trace(
        events,
        [],
        Trace2PomConfigDTO(input_path="dummy.zip", sanitize_pii=True, emit_network_stubs=False),
    )
    actions = [step.action for step in ir.test_cases[0].steps]
    assert actions == [ActionType.GOTO, ActionType.FILL, ActionType.FILL, ActionType.CLICK, ActionType.ASSERT]
    assert ir.test_cases[0].steps[1].value == "user@example.local"
    assert ir.test_cases[0].steps[2].value == "REDACTED_SECRET"

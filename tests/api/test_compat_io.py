# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario test suite for tools/api/_compat_io.py and M2 emit/report CLI subcommands."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path

import pytest

from tools.api import _compat_io as cio
from tools.api import _pairwise_core as pc
from tools.api import pairwise_generator as pg
from tools.design.mechanical_ui_gate import MechanicalUIGate


def _approved_baseline(tmp_path: Path) -> tuple[Path, pc.CompatibilityMatrixDTO]:
    proposal = pc.analyze_project_matrix(
        project_name="OmniApp",
        platforms=["web", "mobile", "desktop"],
        features=["payment", "apple_pay", "biometric", "native_window"],
        rng_seed=42,
    )
    prop_path = tmp_path / "proposal.json"
    base_path = tmp_path / "baseline.json"
    pc.write_text_atomic(prop_path, json.dumps(pc.matrix_to_dict(proposal), indent=2))
    locked = pc.approve_baseline(prop_path, base_path, approved_at="2026-12-24T11:00:00Z")
    return base_path, locked


# =============================================================================
# 1. Positive Scenarios — Emitters (All Targets) & Report Aggregator
# =============================================================================
def test_positive_emit_all_targets_and_security_pins(tmp_path: Path) -> None:
    base_path, locked = _approved_baseline(tmp_path)
    out_dir = tmp_path / "emitted"
    written = cio.emit_configs(
        pc.read_json_mapping(base_path),
        out_dir=out_dir,
        targets=("playwright", "github", "gitlab", "appium", "desktop", "markdown"),
        appium_provider="browserstack",
        baseline_path=base_path,
    )
    assert len(written) == 6

    pw_text = (out_dir / "playwright.config.ts").read_text(encoding="utf-8")
    web_cells = [c for c in locked.cells if c.platform == "web"]
    assert web_cells
    for cell in web_cells:
        assert f'name: "{cell.cell_id}"' in pw_text
        assert f'compatCellId: "{cell.cell_id}"' in pw_text
        if cell.target_engine == "playwright:webkit":
            idx = pw_text.index(f'name: "{cell.cell_id}"')
            block = pw_text[idx : idx + 220]
            assert 'browserName: "webkit"' in block
            assert "native Safari requires macOS/iOS runner" not in block
        if cell.target_engine == "native:safari":
            idx = pw_text.index(f'name: "{cell.cell_id}"')
            assert "native Safari requires macOS/iOS runner" in pw_text[max(0, idx - 60) : idx + 220]
            assert 'browserName: "webkit"' in pw_text[idx : idx + 220]
    assert "reporter:" in pw_text and "junit" in pw_text and "json" in pw_text

    gh_text = (out_dir / ".github" / "workflows" / "compat-matrix.yml").read_text(encoding="utf-8")
    assert "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1" in gh_text
    assert "actions/setup-node@8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce" in gh_text
    assert "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9" in gh_text
    assert "strategy:" in gh_text and "matrix:" in gh_text
    assert "compat-" in gh_text and "-results" in gh_text

    gl_text = (out_dir / ".gitlab-ci.compat.yml").read_text(encoding="utf-8")
    assert "mcr.microsoft.com/playwright:v1.52.0-noble" in gl_text
    assert "tags:" in gl_text
    for cell in locked.cells:
        header = f'"compat:{cell.cell_id}":'
        pos = gl_text.index(header)
        job_block = gl_text[pos : pos + 260]
        if cell.os == "linux":
            assert "image:" in job_block
        else:
            assert "tags:" in job_block

    bs_caps = json.loads((out_dir / "appium-caps-matrix.json").read_text(encoding="utf-8"))
    assert bs_caps["provider"] == "browserstack"
    mobile_cells = [c for c in locked.cells if c.platform == "mobile"]
    assert len(bs_caps["profiles"]) == len(mobile_cells)
    for prof in bs_caps["profiles"]:
        caps = prof["capabilities"]
        assert "bstack:options" in caps
        assert caps["bstack:options"]["userName"] == "${BROWSERSTACK_USERNAME}"
        assert caps["bstack:options"]["accessKey"] == "${BROWSERSTACK_ACCESS_KEY}"
        if "ios" in prof["cell_id"]:
            assert caps["platformName"] == "iOS"
            assert caps["appium:automationName"] == "XCUITest"
        else:
            assert caps["platformName"] == "Android"
            assert caps["appium:automationName"] == "UIAutomator2"

    # Verify saucelabs and local providers produce valid W3C envelopes without hardcoded secrets
    sl_json = json.loads(cio.emit_appium_profiles(locked, provider="saucelabs"))
    assert "sauce:options" in sl_json["profiles"][0]["capabilities"]
    assert sl_json["profiles"][0]["capabilities"]["sauce:options"]["username"] == "${SAUCE_USERNAME}"
    local_json = json.loads(cio.emit_appium_profiles(locked, provider="local"))
    assert "appium:automationName" in local_json["profiles"][0]["capabilities"]

    desktop_json = json.loads((out_dir / "desktop-matrix.json").read_text(encoding="utf-8"))
    desktop_cells = [c for c in locked.cells if c.platform == "desktop"]
    assert len(desktop_json["profiles"]) == len(desktop_cells)
    assert all(p["runner_os"] for p in desktop_json["profiles"])
    md_text = (out_dir / "compat-matrix.md").read_text(encoding="utf-8")
    assert "OmniApp" in md_text

    # Markdown-only emit must not create desktop-matrix.json, and non-ASCII values must escape cleanly
    md_only_dir = tmp_path / "md_only"
    md_written = cio.emit_configs(pc.read_json_mapping(base_path), out_dir=md_only_dir, targets=("markdown",), baseline_path=base_path)
    assert len(md_written) == 1
    assert not (md_only_dir / "desktop-matrix.json").exists()
    assert cio._json_str("caf\u00e9") == '"caf\\u00e9"'
    assert cio._yaml_quote("caf\u00e9") == '"caf\\u00e9"'


def test_positive_report_aggregation_junit_pw_appium_dedup_and_html(tmp_path: Path) -> None:
    base_path, locked = _approved_baseline(tmp_path)
    cells = locked.cells
    assert len(cells) >= 3
    c_pw, c_junit, c_appium = cells[0], cells[1], cells[2]

    # 1. Playwright recursive JSON (matches via metadata.compatCellId)
    pw_report = tmp_path / "pw_results.json"
    pw_payload = {
        "config": {
            "projects": [
                {"name": "p0", "metadata": {"compatCellId": c_pw.cell_id}},
            ]
        },
        "suites": [
            {
                "title": "outer",
                "suites": [
                    {
                        "title": "checkout",
                        "specs": [
                            {
                                "title": "pays cleanly",
                                "tests": [
                                    {"projectName": "p0", "status": "expected", "results": [{"duration": 120}]},
                                    {"projectName": "p0", "status": "flaky", "results": [{"duration": 80}]},
                                ],
                            }
                        ],
                    }
                ],
            }
        ],
    }
    pw_report.write_text(json.dumps(pw_payload), encoding="utf-8")

    # 2. Duplicate copy of Playwright JSON should be SHA-256 deduplicated
    pw_dup = tmp_path / "pw_results_copy.json"
    pw_dup.write_text(json.dumps(pw_payload), encoding="utf-8")

    # 3. Nested JUnit XML (matches via property compat_cell_id)
    junit_xml = tmp_path / "nested.xml"
    junit_xml.write_text(
        f"""<?xml version="1.0" encoding="utf-8"?>
<testsuites>
  <testsuite name="suiteA" tests="3" failures="1" errors="0" skipped="1" time="1.5">
    <properties>
      <property name="compat_cell_id" value="{c_junit.cell_id}"/>
    </properties>
    <testcase name="tc_ok" time="0.5"/>
    <testcase name="tc_fail" time="0.7"><failure message="boom assert 1 == 2"/></testcase>
    <testcase name="tc_skip" time="0.3"><skipped/></testcase>
  </testsuite>
</testsuites>""",
        encoding="utf-8",
    )

    # 4. Appium / generic cell JSON + unmapped file
    appium_json = tmp_path / "appium_res.json"
    appium_json.write_text(
        json.dumps({
            "cell_id": c_appium.cell_id,
            "passed": 4,
            "failed": 0,
            "flaky": 0,
            "skipped": 0,
            "duration_ms": 500,
            "failures": [],
        }),
        encoding="utf-8",
    )
    unmapped = tmp_path / "mystery.json"
    unmapped.write_text(json.dumps({"passed": 1, "failed": 0}), encoding="utf-8")

    report = cio.aggregate_matrix_report(
        base_path,
        inputs=[pw_report, pw_dup, junit_xml, appium_json, unmapped],
        merge_strategy="sum",
        gate_tier1=100.0,
        gate_overall=50.0,
    )
    by_id = {c.cell_id: c for c in report.cells}
    # Duplicate file NOT double-counted
    assert by_id[c_pw.cell_id].passed == 1
    assert by_id[c_pw.cell_id].flaky == 1
    assert by_id[c_junit.cell_id].passed == 1
    assert by_id[c_junit.cell_id].failed == 1
    assert by_id[c_junit.cell_id].skipped == 1
    assert by_id[c_junit.cell_id].status == "FAIL"
    assert by_id[c_appium.cell_id].passed == 4
    assert by_id[c_appium.cell_id].status == "PASS"
    assert str(unmapped) in report.unmapped_files
    assert report.missing_cells == len(cells) - 3
    assert report.gate_passed is False

    md = cio.render_report_markdown(report)
    assert c_junit.cell_id in md and "FAIL" in md and "MISSING" in md

    html_doc = cio.render_report_html(report)
    assert '<meta name="viewport"' in html_doc
    gate = MechanicalUIGate(min_contrast=4.5)
    audit = gate.audit_html_content(html_doc)
    assert audit["passed"] is True, f"HTML failed MechanicalUIGate: {audit}"


# =============================================================================
# 2. Negative Scenarios — Unapproved, XXE, Oversized XML, Traversal, Gate Fail
# =============================================================================
def test_negative_emit_blocks_unapproved_and_traversal(tmp_path: Path) -> None:
    proposal = pc.analyze_project_matrix(project_name="BadApp", platforms=["web"], features=["auth_sso"])
    with pytest.raises(pc.ApprovalRequiredError):
        cio.emit_configs(pc.matrix_to_dict(proposal), out_dir=tmp_path / "out")

    base_path, _ = _approved_baseline(tmp_path)
    with pytest.raises(ValueError, match="travers|escap|confine"):
        cio.emit_configs(
            pc.read_json_mapping(base_path),
            out_dir=Path("../escape_dir"),
            baseline_path=base_path,
        )
    with pytest.raises(ValueError, match="provider"):
        cio.emit_appium_profiles(pc.matrix_from_dict(pc.read_json_mapping(base_path)), provider="unknown")


def test_negative_xxe_and_oversized_xml_rejected(tmp_path: Path) -> None:
    base_path, _ = _approved_baseline(tmp_path)
    xxe_file = tmp_path / "xxe.xml"
    xxe_file.write_text(
        '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><testsuite name="x"/>',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="DOCTYPE|ENTITY|XXE"):
        cio.aggregate_matrix_report(base_path, inputs=[xxe_file])

    huge_file = tmp_path / "huge.xml"
    huge_file.write_bytes(b"<testsuite>" + (b"a" * (cio.MAX_XML_BYTES + 16)) + b"</testsuite>")
    with pytest.raises(ValueError, match="size|limit|8"):
        cio.aggregate_matrix_report(base_path, inputs=[huge_file])


# =============================================================================
# 3. Boundary Scenarios — Merge Latest, Failure Cap, XSS Escape, Frozen DTOs
# =============================================================================
def test_boundary_merge_latest_top_failures_cap_xss_and_frozen_dtos(tmp_path: Path) -> None:
    base_path, locked = _approved_baseline(tmp_path)
    cell = locked.cells[0]

    r1 = tmp_path / f"{cell.cell_id}_run1.json"
    r1.write_text(
        json.dumps({
            "cell_id": cell.cell_id,
            "passed": 1,
            "failed": 7,
            "failures": [f"<script>alert({i})</script>" for i in range(7)],
        }),
        encoding="utf-8",
    )
    r2 = tmp_path / f"{cell.cell_id}_run2.json"
    r2.write_text(
        json.dumps({
            "cell_id": cell.cell_id,
            "passed": 5,
            "failed": 0,
            "failures": [],
        }),
        encoding="utf-8",
    )

    rep_sum = cio.aggregate_matrix_report(base_path, inputs=[r1, r2], merge_strategy="sum")
    c_sum = next(c for c in rep_sum.cells if c.cell_id == cell.cell_id)
    assert c_sum.passed == 6 and c_sum.failed == 7
    assert len(c_sum.top_failures) == 5

    # HTML escapes hostile script payloads
    html_out = cio.render_report_html(rep_sum)
    assert "<script>alert" not in html_out
    assert "&lt;script&gt;" in html_out

    rep_latest = cio.aggregate_matrix_report(base_path, inputs=[r1, r2], merge_strategy="latest")
    c_latest = next(c for c in rep_latest.cells if c.cell_id == cell.cell_id)
    assert c_latest.passed == 5 and c_latest.failed == 0 and c_latest.status == "PASS"

    # Frozen DTO immutability
    delta = cio._ParsedDelta("c1", 1, 0, 0, 0, 1.0, ())
    with pytest.raises(FrozenInstanceError):
        setattr(delta, "passed", 2)  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        setattr(c_latest, "status", "FAIL")  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        setattr(rep_latest, "gate_passed", False)  # type: ignore[misc]
    with pytest.raises(ValueError, match="merge"):
        cio.aggregate_matrix_report(base_path, inputs=[], merge_strategy="invalid")


def test_boundary_empty_inputs_and_cell_map_matching(tmp_path: Path) -> None:
    base_path, locked = _approved_baseline(tmp_path)
    empty_rep = cio.aggregate_matrix_report(base_path, inputs=[], gate_tier1=100.0)
    assert empty_rep.executed_cells == 0
    assert empty_rep.missing_cells == len(locked.cells)
    assert empty_rep.gate_passed is False

    # Passing report matched via explicit cell_map
    generic = tmp_path / "custom_job.xml"
    generic.write_text('<testsuite name="ignored" tests="2" failures="0"><testcase name="a"/><testcase name="b"/></testsuite>', encoding="utf-8")
    mapped_rep = cio.aggregate_matrix_report(
        base_path,
        inputs=[generic],
        cell_map={generic.name: locked.cells[0].cell_id},
        gate_tier1=0.0,
        gate_overall=0.0,
    )
    assert mapped_rep.executed_cells == 1
    assert mapped_rep.unmapped_files == ()
    assert mapped_rep.gate_passed is True


# =============================================================================
# 4. CLI Flags Scenarios — emit & report Subcommands
# =============================================================================
def test_cli_emit_and_report_round_trip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    base_path, locked = _approved_baseline(tmp_path)
    out_dir = tmp_path / "ci_out"

    # Fail-closed exit code 2 on unapproved proposal
    prop_path = tmp_path / "proposal.json"
    rc_fail = pg.main(["emit", "--matrix", str(prop_path), "--out-dir", str(out_dir), "--targets", "playwright", "--json"])
    assert rc_fail == 2
    capsys.readouterr()

    # Approved baseline succeeds
    rc_emit = pg.main([
        "emit",
        "--matrix", str(base_path),
        "--baseline", str(base_path),
        "--out-dir", str(out_dir),
        "--targets", "playwright,github,markdown",
        "--json",
    ])
    assert rc_emit == 0
    emit_payload = json.loads(capsys.readouterr().out)
    assert len(emit_payload["files"]) == 3

    # Report CLI with passing results for all cells -> exit 0, plus HTML opt-in
    res_file = tmp_path / "all_pass.json"
    res_rows = [
        {"cell_id": c.cell_id, "passed": 2, "failed": 0, "flaky": 0, "skipped": 0, "duration_ms": 100}
        for c in locked.cells
    ]
    res_file.write_text(json.dumps({"results": res_rows}), encoding="utf-8")
    out_json = tmp_path / "matrix-report.json"
    out_md = tmp_path / "matrix-report.md"
    out_html = tmp_path / "matrix-report.html"
    rc_rep = pg.main([
        "--json",
        "report",
        "--matrix", str(base_path),
        "--inputs", str(res_file),
        "--gate-tier1", "100",
        "--gate-overall", "100",
        "--out-json", str(out_json),
        "--out-md", str(out_md),
        "--html", str(out_html),
    ])
    assert rc_rep == 0
    rep_json = json.loads(capsys.readouterr().out)
    assert rep_json["gate_passed"] is True
    assert out_json.is_file() and out_md.is_file() and out_html.is_file()

    # Gate failure returns exit code 1
    rc_gate_fail = pg.main([
        "report",
        "--matrix", str(base_path),
        "--gate-tier1", "100",
        "--json",
    ])
    assert rc_gate_fail == 1

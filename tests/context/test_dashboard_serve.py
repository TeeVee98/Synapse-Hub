#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""4-Scenario Verification Suite for Enterprise QA Hub Observability Dashboard.

Covers:
  1. Positive: Dynamic manifest version parity, 11 DoD gates, live artifact telemetry ingestion,
     and check_version_sync registration.
  2. Negative: Missing or corrupted artifacts emit explicit UNVERIFIED provenance rather than
     hardcoded demo numbers (1701 / 84.73 / 4.7.2) or fake green PASS gate statuses.
  3. Boundary: HTML rendering reflects real dynamic skill/tool/gate counts and UNVERIFIED badges.
  4. CLI Contract: --json and --export flags produce valid structured output and standalone HTML.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

from tests.helpers.cli_harness import run_cli_inprocess

from tools.hub.check_version_sync import extract_versions
from tools.report import view_locale
from tools.dashboard.serve_dashboard import collect_hub_telemetry, generate_dashboard_html

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _canonical_version() -> str:
    pkg = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))
    return str(pkg["version"])


# ---------------------------------------------------------------------------
# 1. POSITIVE: Manifest Version Parity, 11 Gates & Live Artifact Ingestion
# ---------------------------------------------------------------------------


def test_collect_hub_telemetry(tmp_path: Path) -> None:
    """Positive scenario: verify telemetry collects real manifest metadata, 11 gates, and live artifacts."""
    test_positive_collect_hub_telemetry_honest_parity(tmp_path)


def test_positive_collect_hub_telemetry_honest_parity(tmp_path: Path) -> None:
    """Verify telemetry collects real manifest metadata, 11 gates, and live artifacts."""
    canonical_ver = _canonical_version()
    telemetry = collect_hub_telemetry()
    assert isinstance(telemetry, dict)
    assert telemetry["hub_name"] == "Synapse-Hub Enterprise QA"
    assert telemetry["author"] == "Thế Vị (@TeeVee98)"
    assert telemetry["version"] == canonical_ver
    assert telemetry["version"] != "4.7.2"

    # Must model all 11 DoD Quality Gates with explicit provenance
    assert "quality_gates" in telemetry
    assert len(telemetry["quality_gates"]) == 11
    gate_nums = [g["gate"] for g in telemetry["quality_gates"]]
    assert gate_nums == list(range(1, 12))
    for gate in telemetry["quality_gates"]:
        assert gate["status"] in {"PASS", "FAIL", "SKIPPED", "UNVERIFIED"}
        assert "provenance" in gate
        assert gate["provenance"]["mode"] in {"LIVE_ARTIFACT", "UNVERIFIED"}

    # Skills count must match skills_index.json dynamically
    skills_idx = json.loads((REPO_ROOT / "skills_index.json").read_text(encoding="utf-8"))
    assert telemetry["skills_summary"]["total"] == len(skills_idx["skills"])
    assert telemetry["tools_summary"]["total"] >= 100

    # Dashboard version must be tracked by check_version_sync
    synced_versions = extract_versions(str(REPO_ROOT))
    assert synced_versions.get("tools/dashboard/serve_dashboard.py") == canonical_ver

    # Live artifact ingestion in isolated temp repo
    (tmp_path / "package.json").write_text(json.dumps({"version": "9.9.9"}), encoding="utf-8")
    (tmp_path / "skills_index.json").write_text(
        json.dumps({"skills": [{"id": "s1", "domain": "01-web", "summary": "Test"}]}),
        encoding="utf-8",
    )
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "mutant_baseline.json").write_text(
        json.dumps({"kill_rate_pct": 91.5, "generated_at": "2026-12-11T00:00:00Z", "commit": "abc1234"}),
        encoding="utf-8",
    )
    (reports / "perf_metrics.json").write_text(
        json.dumps({"p95_ms": 12.4, "error_rate_pct": 0.0, "generated_at": "2026-12-11T00:00:00Z"}),
        encoding="utf-8",
    )
    (reports / "verify_all_ratchet.json").write_text(
        json.dumps({
            "timestamp": "2026-12-11T00:00:00Z",
            "commit": "abc1234",
            "gates": {f"gate_{i:02d}": {"status": "PASS"} for i in range(1, 12)},
        }),
        encoding="utf-8",
    )

    live = collect_hub_telemetry(repo_root=str(tmp_path))
    assert live["version"] == "9.9.9"
    assert live["mutation_score"] == 91.5
    assert live["telemetry_provenance"]["mode"] == "LIVE_ARTIFACT"
    assert live["test_suite_summary"]["sla_p95_ms"] == 12.4
    assert all(g["status"] == "PASS" for g in live["quality_gates"])
    assert all(g["provenance"]["mode"] == "LIVE_ARTIFACT" for g in live["quality_gates"])
    assert live["quality_gates"][0]["provenance"]["generated_at"] == "2026-12-11T00:00:00Z"
    assert live["quality_gates"][0]["provenance"]["commit_sha"] == "abc1234"


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Missing or Corrupt Artifacts Emit UNVERIFIED, Never Fake Data
# ---------------------------------------------------------------------------


def test_negative_missing_or_corrupt_artifacts_never_fake_demo_metrics(tmp_path: Path) -> None:
    """When artifacts are missing or corrupted, metrics must be UNVERIFIED with zero fake demo values."""
    (tmp_path / "package.json").write_text(json.dumps({"version": "5.4.2"}), encoding="utf-8")
    empty_telemetry = collect_hub_telemetry(repo_root=str(tmp_path))

    assert empty_telemetry["version"] == "5.4.2"
    assert empty_telemetry["telemetry_provenance"]["mode"] == "UNVERIFIED"
    assert empty_telemetry["mutation_score"] is None
    assert empty_telemetry["test_suite_summary"]["total_passed"] is None
    assert empty_telemetry["test_suite_summary"]["duration_sec"] is None
    assert empty_telemetry["test_suite_summary"]["sla_p95_ms"] is None
    assert empty_telemetry["test_suite_summary"]["status"] == "UNVERIFIED"
    assert len(empty_telemetry["quality_gates"]) == 11
    assert all(g["status"] == "UNVERIFIED" for g in empty_telemetry["quality_gates"])
    assert all(g["provenance"]["mode"] == "UNVERIFIED" for g in empty_telemetry["quality_gates"])
    assert "Measured P95:" not in empty_telemetry["quality_gates"][9]["detail"]

    # Corrupted JSON artifacts must fail safely to UNVERIFIED without raising
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "mutant_baseline.json").write_text("{corrupt json", encoding="utf-8")
    (reports / "verify_all_ratchet.json").write_text("{bad", encoding="utf-8")
    corrupt_telemetry = collect_hub_telemetry(repo_root=str(tmp_path))
    assert corrupt_telemetry["mutation_score"] is None
    assert all(g["status"] == "UNVERIFIED" for g in corrupt_telemetry["quality_gates"])


# ---------------------------------------------------------------------------
# 3. BOUNDARY: HTML Renders Dynamic Counts & Honest UNVERIFIED State
# ---------------------------------------------------------------------------


def test_boundary_generate_dashboard_html(tmp_path: Path) -> None:
    """Verify HTML reflects dynamic 11 gates, real skill counts, and honest UNVERIFIED badges."""
    (tmp_path / "package.json").write_text(json.dumps({"version": _canonical_version()}), encoding="utf-8")
    telemetry = collect_hub_telemetry(repo_root=str(tmp_path))
    html = generate_dashboard_html(telemetry)

    assert html.count(view_locale.SCRIPT) == 1
    before_locale, after_locale = html.split(view_locale.SCRIPT)
    assert "const isVi=" in before_locale
    assert "localTab();" in after_locale.split("</script>", 1)[0]
    assert "<!DOCTYPE html>" in html
    assert "Synapse Hub - Enterprise QA Observability Dashboard" in html
    assert "Thế Vị (@TeeVee98)" in html
    assert f"v{_canonical_version()}" in html
    assert "GATE 1" in html
    assert "GATE 11" in html
    assert "UNVERIFIED" in html
    # Must never leak stale hardcoded numbers when unverified
    assert "1,701" not in html
    assert "84.73%" not in html
    assert "57 Kỹ Năng" not in html
    assert "10 Cổng DoD" not in html


# ---------------------------------------------------------------------------
# 4. CLI CONTRACT: --json and --export Flags
# ---------------------------------------------------------------------------


def test_dashboard_export_file_and_cli_json() -> None:
    """Verify HTML export and CLI --json contract."""
    telemetry = collect_hub_telemetry()
    html = generate_dashboard_html(telemetry)
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(html)
        temp_path = f.name

    try:
        assert os.path.exists(temp_path)
        content = Path(temp_path).read_text(encoding="utf-8")
        assert len(content) > 1000
        assert "Synapse Hub Observability" in content
        assert "GATE 11" in content
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)

    proc = run_cli_inprocess(
        [sys.executable, str(REPO_ROOT / "tools" / "dashboard" / "serve_dashboard.py"), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"CLI --json failed: {proc.stderr}"
    parsed = json.loads(proc.stdout)
    assert parsed["version"] == _canonical_version()
    assert len(parsed["quality_gates"]) == 11


# ---------------------------------------------------------------------------
# M4: Dashboard WAI-ARIA Semantics, Keyboard Navigation & Browser A11y Spec
# ---------------------------------------------------------------------------


def test_dashboard_accessibility_aria_labels_live_regions_and_reduced_motion() -> None:
    """Verify dashboard HTML enforces WAI-ARIA tablist, form labels, live regions, focus-visible, and reduced motion."""
    telemetry = collect_hub_telemetry()
    html = generate_dashboard_html(telemetry)

    # WAI-ARIA tablist / tab / tabpanel semantics & keyboard handler
    assert 'role="tablist"' in html
    assert 'role="tab"' in html
    assert 'aria-selected="true"' in html
    assert 'aria-controls="tab-welcome"' in html
    assert 'role="tabpanel"' in html
    assert 'aria-labelledby="tab-btn-welcome"' in html
    assert "ArrowRight" in html and "ArrowLeft" in html and "Home" in html and "End" in html

    # Explicit <label for="..."> bindings for every interactive search/filter/chat control
    for control_id in (
        "skills-search",
        "skills-domain-select",
        "tools-search",
        "tools-category-select",
        "chat-input",
    ):
        assert f'for="{control_id}"' in html, f"Missing <label for='{control_id}'>"
        assert f'id="{control_id}"' in html, f"Missing control id='{control_id}'"

    # Live regions for dynamic outputs
    assert 'id="console-output"' in html and 'aria-live="polite"' in html
    assert 'role="log"' in html
    assert 'role="status"' in html

    # Accessible focus indicators and reduced motion media query
    assert ":focus-visible" in html
    assert "prefers-reduced-motion: reduce" in html

    # Real Playwright browser accessibility test suite targeting the Synapse Dashboard must exist
    pw_spec = REPO_ROOT / "examples" / "playwright-crm-suite" / "tests" / "dashboard.accessibility.spec.ts"
    assert pw_spec.is_file(), f"Missing real dashboard Playwright accessibility spec: {pw_spec}"
    pw_text = pw_spec.read_text(encoding="utf-8")
    assert "serve_dashboard.py" in pw_text
    assert "ArrowRight" in pw_text
    assert "waitForTimeout" not in pw_text


def test_mutation_hardening_version_fallback_gate_normalization_and_live_pass_html(tmp_path: Path) -> None:
    """Kills mutants across frozen DTOs, version fallback, gate normalization, list artifacts, pytest_summary, and live PASS HTML."""
    from dataclasses import FrozenInstanceError
    import pytest

    from tools.dashboard.serve_dashboard import (
        HubGateStatusDTO,
        TelemetryProvenanceDTO,
        _extract_gate_entry,
        _normalize_gate_status,
        load_gate_statuses_from_artifacts,
        resolve_hub_version,
    )

    # 0. Frozen DTO immutability contracts
    prov_dto = TelemetryProvenanceDTO(mode="UNVERIFIED", source_path=None, generated_at=None, commit_sha=None)
    gate_dto = HubGateStatusDTO(
        gate=1,
        name="G1",
        status="UNVERIFIED",
        assurance_tier="DETERMINISTIC",
        detail="d",
        tool="t",
        cmd="c",
        provenance=prov_dto,
    )
    with pytest.raises(FrozenInstanceError):
        prov_dto.mode = "LIVE_ARTIFACT"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        gate_dto.status = "PASS"  # type: ignore[misc]

    # 1. resolve_hub_version fallback chain: pyproject.toml -> unknown
    assert resolve_hub_version(str(tmp_path)) == "unknown"
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "7.8.9"\n', encoding="utf-8")
    assert resolve_hub_version(str(tmp_path)) == "7.8.9"

    # 2. _normalize_gate_status across all branches
    assert _normalize_gate_status("pass") == "PASS"
    assert _normalize_gate_status("FAILED") == "FAIL"
    assert _normalize_gate_status("skipped") == "SKIPPED"
    assert _normalize_gate_status("weird") == "UNVERIFIED"
    assert _normalize_gate_status(None) == "UNVERIFIED"

    # 3. _extract_gate_entry list & top-level dict branches (multi-item list ensures exact gate_num match)
    assert _extract_gate_entry(
        {"gates": [{"gate": 1, "status": "PASS"}, {"gate": 3, "status": "FAIL"}]}, 3
    ) == {"gate": 3, "status": "FAIL"}
    assert _extract_gate_entry({"gate_05": {"status": "SKIPPED"}}, 5) == {"status": "SKIPPED"}
    assert _extract_gate_entry({"gates": []}, 9) is None

    # 4. Unverified gate detail enrichment for gates 8, 9, 10 without leaking onto other gates
    unverified_gates = load_gate_statuses_from_artifacts(
        str(tmp_path),
        mutation_score=88.5,
        sla_p95_ms=42.0,
        skills_total=51,
    )
    assert "Measured P95:" not in unverified_gates[0].detail
    assert "88.50%" in unverified_gates[7].detail
    assert "51 indexed skills" in unverified_gates[8].detail
    assert "42.0ms" in unverified_gates[9].detail

    # 5. Live pytest_summary.json + all-PASS HTML badge + generated_at/commit_sha provenance
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "pytest_summary.json").write_text(
        json.dumps({
            "total_passed": 420,
            "total_skipped": 2,
            "total_failed": 0,
            "duration_sec": 12.5,
            "generated_at": "2026-12-11T00:00:00Z",
        }),
        encoding="utf-8",
    )
    (reports / "verify_all.json").write_text(
        json.dumps({
            "generated_at": "2026-12-11T00:00:00Z",
            "commit_sha": "deadbeef",
            "gates": [{"gate": i, "status": "PASS", "detail": f"Gate {i} ok"} for i in range(1, 12)],
        }),
        encoding="utf-8",
    )
    live = collect_hub_telemetry(repo_root=str(tmp_path))
    assert live["test_suite_summary"]["total_passed"] == 420
    assert live["test_suite_summary"]["total_skipped"] == 2
    assert live["test_suite_summary"]["total_failed"] == 0
    assert live["test_suite_summary"]["duration_sec"] == 12.5
    assert live["test_suite_summary"]["status"] == "LIVE_ARTIFACT"
    assert live["quality_gates"][0]["provenance"]["generated_at"] == "2026-12-11T00:00:00Z"
    assert live["quality_gates"][0]["provenance"]["commit_sha"] == "deadbeef"
    live_html = generate_dashboard_html(live)
    assert "11/11 PASS" in live_html
    assert "badge-live" in live_html
    assert "420" in live_html
    assert "5-Bucket Token Efficiency Taxonomy" in live_html


def test_dashboard_renders_five_bucket_paired_token_taxonomy_from_sqlite(tmp_path):
    """Verifies dashboard reads .synapse/telemetry.db paired_provider_receipts read-only and renders all 5 separated buckets."""
    from tools.context.token_telemetry import TokenTelemetryStore

    db_path = tmp_path / ".synapse" / "telemetry.db"
    store = TokenTelemetryStore(db_path=str(db_path))
    store.record_paired_receipt(
        {
            "trial_id": "dash_obs_1",
            "category": "ci_log_triage",
            "optimization_toggle": "log_distill",
            "provider": "anthropic",
            "model": "claude-sonnet-5.5",
            "commit_sha": "ed658b26",
            "input_reduction_pct": 42.0,
            "output_reduction_pct": 15.0,
            "cache_hit_ratio_pct": 72.5,
            "latency_delta_ms": -180.0,
            "cost_delta_usd": -0.004,
            "quality_parity_passed": True,
            "accepted": True,
            "taxonomy": {
                "measurement_kind": "paired_provider_observed",
                "provider_observed": True,
                "input_tokens_avoided": 2150,
                "cache_economics": {
                    "prefix_tokens": 3000,
                    "provider_cached_tokens": 2700,
                    "cache_creation_tokens": 0,
                    "cache_hit_ratio_pct": 72.5,
                },
                "output_thinking_tokens_avoided": 310,
                "avoided_disk_io_bytes": 8192,
                "offline_estimated_tokens_saved": 0,
            },
        }
    )

    telemetry = collect_hub_telemetry(repo_root=str(tmp_path))
    tax = telemetry["token_taxonomy"]
    assert tax["status"] == "PROVIDER_OBSERVED"
    assert tax["provider_observed_runs"] == 1
    assert tax["buckets"]["input_tokens_avoided"] == 2150
    assert tax["buckets"]["provider_cached_tokens"] == 2700
    assert tax["buckets"]["output_tokens_avoided"] == 310
    assert tax["buckets"]["avoided_disk_io_bytes"] == 8192

    rendered = generate_dashboard_html(telemetry)
    assert "PROVIDER_OBSERVED" in rendered
    assert "2,150" in rendered
    assert "2,700" in rendered
    assert "72.5%" in rendered


def test_positive_dashboard_slice_function_boundaries():
    import ast
    from pathlib import Path

    source = Path(__file__).resolve().parents[2] / "tools/dashboard/serve_dashboard.py"
    tree = ast.parse(source.read_text("utf8"))
    spans = {n.name: n.end_lineno - n.lineno + 1 for n in tree.body if isinstance(n, ast.FunctionDef)}
    for name in ["generate_dashboard_html"]:
        assert spans[name] <= 100, (name, spans[name])


def test_dashboard_slice_positive_negative_boundary_cli_resilience():
    from tools.dashboard.serve_dashboard import generate_dashboard_html as render

    for payload in ({}, {"quality_gates": None}, {"quality_gates": [None, {"status": "PASS"}]},
                    {"skills_summary": "bad", "tools_summary": [], "token_taxonomy": {"buckets": 2}},
                    {"quality_gates": "invalid", "test_suite_summary": 1, "telemetry_provenance": 1}):
        page = render(payload)
        assert "UNVERIFIED" in page
        assert '<span class="pulse-dot"></span> 1/1 PASS' not in page
    label = "caf\u00e9 </script><div>&"
    data = {"version": label, "quality_gates": [{"name": label, "gate": 1, "status": "PASS"}],
            "mutation_score": 80, "test_suite_summary": {"total_passed": 1234}}
    page = render(data)
    assert page.count("</script>") == 1
    assert "caf\u00e9 &lt;/script&gt;&lt;div&gt;&amp;" in page
    assert "1/1 PASS" in page and "1,234" in page and "80.00%" in page
    assert json.loads(page.split("const data = ", 1)[1].split(";\n", 1)[0]) == data
    for element in ("tab-welcome", "tab-tools", "tab-terminal", "tab-chat", "skills-search"):
        assert page.count(f'id="{element}"') == 1


def test_dashboard_slice_http_contract(monkeypatch):
    from http.server import HTTPServer
    from http.client import HTTPConnection
    from threading import Thread
    from tools.contrib.ui_server import DashboardHTTPHandler
    from tools.dashboard import serve_dashboard as dashboard

    data = {"version": "fixture", "quality_gates": []}
    monkeypatch.setattr(dashboard, "collect_hub_telemetry", lambda: data)
    with HTTPServer(("127.0.0.1", 0), DashboardHTTPHandler) as server:
        server.timeout = 4
        worker = Thread(target=server.handle_request)
        worker.start()
        conn = HTTPConnection(*server.server_address, timeout=4)
        try:
            conn.request("GET", "/index.html")
            response = conn.getresponse()
            assert response.status == 200
            assert response.getheader("Content-Type") == "text/html; charset=utf-8"
            assert response.read().decode("utf8") == dashboard.generate_dashboard_html(data)
        finally:
            conn.close()
            worker.join(timeout=5)
        assert not worker.is_alive()


def test_dashboard_slice_nested_values():
    from tools.dashboard import serve_dashboard as dashboard

    for bad in ("NaN", "Infinity", None, "oops"):
        assert dashboard._number(bad) == 0
    assert dashboard._number("2.5") == 2.5
    summary = {"total": 5, "list": [None, {"name": "real"}], "domains": None}
    data = {"skills_summary": summary, "tools_summary": {"total": 3, "list": "invalid"},
            "telemetry_provenance": {"mode": "fixture"}, "token_taxonomy": {"buckets": None}}
    clean = dashboard._dashboard_data(data)
    assert clean["skills_summary"] == {"total": 5, "list": [{"name": "real"}], "domains": {}}
    assert clean["tools_summary"] == {"total": 3, "list": []}
    assert summary["domains"] is None and summary["list"][0] is None
    assert clean["token_taxonomy"]["buckets"] == {}
    page = dashboard.generate_dashboard_html(data)
    assert "3 CLI Tools | 5 Skills (0 Domains)" in page and "Telemetry mode: fixture" in page
    assert "0 CLI Tools | 0 Skills (0 Domains)" in dashboard.generate_dashboard_html({
        "skills_summary": {"domains": {}}, "tools_summary": {"list": []},
    })


def test_portal_roi_positive_panel_and_unified_export(tmp_path: Path) -> None:
    """Positive: ROI DTO, tab HTML, telemetry inclusion, and hub/roi exports work end-to-end."""
    import subprocess
    from tools.dashboard import (
        PortalRoiPanelDTO,
        UnifiedExportOptionsDTO,
        collect_portal_roi_panel,
        render_portal_roi_tab,
    )
    from tools.dashboard import serve_dashboard as dashboard

    repo = tmp_path / "sample-repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "qa@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "QA Bot"], cwd=repo, check=True)
    test_file = repo / "test_demo.py"
    delay_call = "".join(["ti", "me.", "sl", "eep"]) + "(1)"
    fake_assert = "".join(["ass", "ert ", "Tr", "ue"])
    test_file.write_text(f"import time\ndef test_a():\n    {delay_call}\n    {fake_assert}\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=repo, check=True)
    test_file.write_text("def test_a():\n    assert 1 + 1 == 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "fix sleep and fake pass"], cwd=repo, check=True)

    panel = collect_portal_roi_panel(str(repo))
    assert isinstance(panel, PortalRoiPanelDTO)
    assert panel.available is True
    assert panel.status == "LIVE_ARTIFACT"
    assert panel.repo_name == "sample-repo"
    assert panel.commits_analyzed == 2
    assert panel.fake_passes_blocked == 1
    assert panel.hard_sleeps_removed == 1
    assert panel.secrets_prevented == 0
    assert panel.hours_saved == 2.0

    tab_html = render_portal_roi_tab(panel, default_lang="vi", active=False)
    assert 'id="tab-roi"' in tab_html
    assert 'aria-labelledby="tab-btn-roi"' in tab_html
    assert 'class="tab-content"' in tab_html
    assert "hidden" in tab_html
    assert "sample-repo" in tab_html
    assert "2.0" in tab_html
    assert "LIVE_ARTIFACT" in tab_html
    assert "http://" not in tab_html and "https://" not in tab_html

    telemetry = dashboard.collect_hub_telemetry(str(repo), include_roi=True)
    assert telemetry["roi_summary"]["repo_name"] == "sample-repo"
    assert telemetry["roi_summary"]["available"] is True
    page = dashboard.generate_dashboard_html(telemetry)
    assert 'id="tab-btn-roi"' in page
    assert 'id="tab-roi"' in page

    telemetry_no_roi = dashboard.collect_hub_telemetry(str(repo), include_roi=False)
    assert "roi_summary" not in telemetry_no_roi

    out_hub = tmp_path / "out_hub.html"
    written_hub = dashboard.export_unified_portal_html(
        UnifiedExportOptionsDTO(
            target_dir=str(repo),
            output_path=str(out_hub),
            mode="hub",
            include_roi=True,
            default_lang="vi",
        )
    )
    assert written_hub == str(out_hub.resolve())
    hub_bytes = out_hub.read_bytes()
    assert not hub_bytes.startswith(b"\xef\xbb\xbf")
    hub_text = hub_bytes.decode("utf-8")
    assert '<html lang="vi">' in hub_text
    assert 'id="tab-welcome" class="tab-content active"' in hub_text
    assert 'id="tab-roi"' in hub_text

    out_roi = tmp_path / "nested" / "out_roi.html"
    written_roi = dashboard.export_unified_portal_html(
        UnifiedExportOptionsDTO(
            target_dir=str(repo),
            output_path=str(out_roi),
            mode="roi",
            include_roi=True,
            default_lang="en",
        )
    )
    assert written_roi == str(out_roi.resolve())
    roi_text = out_roi.read_text(encoding="utf-8")
    assert '<html lang="en">' in roi_text
    assert 'id="tab-roi" class="tab-content active"' in roi_text
    assert 'id="tab-btn-roi" class="tab-btn active"' in roi_text
    assert 'id="tab-btn-welcome" class="tab-btn"' in roi_text
    assert 'id="tab-welcome" class="tab-content" role="tabpanel" aria-labelledby="tab-btn-welcome" tabindex="0" hidden' in roi_text


def test_portal_roi_negative_invalid_mode_and_non_git(tmp_path: Path) -> None:
    """Negative: invalid mode/target raise ValueError; non-git dir reports UNVERIFIED without fake counts."""
    import pytest
    from tools.dashboard import (
        UnifiedExportOptionsDTO,
        collect_portal_roi_panel,
        render_portal_roi_tab,
    )
    from tools.dashboard import serve_dashboard as dashboard

    non_git = tmp_path / "not-a-repo"
    non_git.mkdir()
    panel = collect_portal_roi_panel(str(non_git))
    assert panel.available is False
    assert panel.status == "UNVERIFIED"
    assert panel.commits_analyzed == 0
    assert panel.fake_passes_blocked == 0
    assert panel.hard_sleeps_removed == 0
    assert panel.secrets_prevented == 0
    assert panel.hours_saved == 0.0
    assert panel.repo_name == "not-a-repo"

    tab_html = render_portal_roi_tab(panel, default_lang="en", active=True)
    assert 'class="tab-content active"' in tab_html
    assert "hidden" not in tab_html.split(">", 1)[0]
    assert "UNVERIFIED" in tab_html

    with pytest.raises(ValueError, match="mode"):
        dashboard.export_unified_portal_html(
            UnifiedExportOptionsDTO(
                target_dir=str(non_git),
                output_path=str(tmp_path / "bad.html"),
                mode="unknown",  # type: ignore[arg-type]
                include_roi=True,
                default_lang="vi",
            )
        )

    with pytest.raises(ValueError, match="target_dir"):
        dashboard.export_unified_portal_html(
            UnifiedExportOptionsDTO(
                target_dir=str(tmp_path / "missing-dir"),
                output_path=str(tmp_path / "missing.html"),
                mode="target",
                include_roi=False,
                default_lang="en",
            )
        )


def test_portal_roi_boundary_empty_repo_and_xss_escape(tmp_path: Path) -> None:
    """Boundary: 0-commit git repo stays honest; XSS repo names are strictly escaped."""
    import subprocess
    from tools.dashboard import PortalRoiPanelDTO, collect_portal_roi_panel, render_portal_roi_tab

    empty_repo = tmp_path / "empty-git"
    empty_repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=empty_repo, check=True)
    panel = collect_portal_roi_panel(str(empty_repo))
    assert panel.commits_analyzed == 0
    assert panel.fake_passes_blocked == 0
    assert panel.hard_sleeps_removed == 0
    assert panel.secrets_prevented == 0
    assert panel.hours_saved == 0.0

    xss_panel = PortalRoiPanelDTO(
        available=True,
        repo_name='<script>alert("xss")</script>',
        commits_analyzed=0,
        fake_passes_blocked=0,
        hard_sleeps_removed=0,
        secrets_prevented=0,
        hours_saved=0.0,
        status="LIVE_ARTIFACT",
    )
    rendered = render_portal_roi_tab(xss_panel, default_lang="en", active=False)
    assert "<script>" not in rendered
    assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in rendered


def test_portal_roi_cli_export_mode_and_json_contract(tmp_path: Path) -> None:
    """CLI contract: --export --mode roi --lang en and --json expose unified ROI & 11 gates."""
    import subprocess
    import sys
    from tools.dashboard import serve_dashboard as dashboard

    script = str(Path(dashboard.__file__).resolve())
    out_file = tmp_path / "roi_cli.html"
    exp_res = subprocess.run(
        [sys.executable, script, "--export", str(out_file), "--mode", "roi", "--lang", "en"],
        capture_output=True,
        text=True,
    )
    assert exp_res.returncode == 0, exp_res.stderr
    assert out_file.exists()
    raw = out_file.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    html_text = raw.decode("utf-8")
    assert '<html lang="en">' in html_text
    assert 'id="tab-roi" class="tab-content active"' in html_text
    assert 'id="tab-btn-roi" class="tab-btn active"' in html_text

    json_res = subprocess.run(
        [sys.executable, script, "--json"],
        capture_output=True,
        text=True,
    )
    assert json_res.returncode == 0, json_res.stderr
    payload = json.loads(json_res.stdout)
    assert len(payload["quality_gates"]) == 11
    assert "roi_summary" in payload
    assert set(payload["roi_summary"]) == {
        "available",
        "repo_name",
        "commits_analyzed",
        "fake_passes_blocked",
        "hard_sleeps_removed",
        "secrets_prevented",
        "hours_saved",
        "status",
    }


def test_portal_roi_dto_immutability_coercion_and_mapping_guards(tmp_path: Path) -> None:
    """Edge cases: frozen DTOs, numeric coercion, mapping status guards, and missing directory."""
    from dataclasses import FrozenInstanceError
    import pytest
    from tools.contrib.roi_history_analyzer import (
        PortalRoiPanelDTO,
        UnifiedExportOptionsDTO,
        _safe_non_negative_float,
        _safe_non_negative_int,
        collect_portal_roi_panel,
        roi_panel_from_mapping,
    )

    panel = PortalRoiPanelDTO(
        available=True,
        repo_name="demo",
        commits_analyzed=3,
        fake_passes_blocked=1,
        hard_sleeps_removed=1,
        secrets_prevented=0,
        hours_saved=2.0,
        status="LIVE_ARTIFACT",
    )
    opts = UnifiedExportOptionsDTO(
        target_dir=str(tmp_path),
        output_path=str(tmp_path / "p.html"),
        mode="hub",
        include_roi=True,
        default_lang="vi",
    )
    with pytest.raises(FrozenInstanceError):
        panel.available = False  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        opts.mode = "roi"  # type: ignore[misc]

    for bad_int in (True, False, -5, "bad", None):
        assert _safe_non_negative_int(bad_int) == 0
    assert _safe_non_negative_int(0) == 0
    assert _safe_non_negative_int("7") == 7

    for bad_float in (True, False, -1.5, "bad", None):
        assert _safe_non_negative_float(bad_float) == 0.0
    assert _safe_non_negative_float(0.0) == 0.0
    assert _safe_non_negative_float("2.36") == 2.4

    assert roi_panel_from_mapping(None, "fallback").repo_name == "fallback"
    assert roi_panel_from_mapping({"available": False, "repo_name": "r"}).available is False
    bad_status = roi_panel_from_mapping({"available": True, "repo_name": "r", "status": "FAKE"})
    assert bad_status.available is False and bad_status.status == "UNVERIFIED"
    good = roi_panel_from_mapping(
        {
            "available": True,
            "repo_name": "r",
            "commits_analyzed": 4,
            "fake_passes_blocked": 2,
            "hard_sleeps_removed": 1,
            "secrets_prevented": 1,
            "hours_saved": 7.5,
            "status": "LIVE_ARTIFACT",
        }
    )
    assert good.available is True and good.status == "LIVE_ARTIFACT" and good.hours_saved == 7.5

    missing = collect_portal_roi_panel(str(tmp_path / "does-not-exist"))
    assert missing.available is False and missing.status == "UNVERIFIED"
    assert missing.commits_analyzed == 0 and missing.hours_saved == 0.0


def test_portal_polish_i18n_full_catalog_copy_blob_and_log_colors() -> None:
    """Verify 10/10 portal polish: ROI EN body, full descriptions, Blob export, Copy, and detectLineClass."""
    import subprocess
    from tools.contrib.roi_history_analyzer import PortalRoiPanelDTO, render_portal_roi_tab
    from tools.dashboard import serve_dashboard as dashboard

    roi_vi_call = render_portal_roi_tab(
        PortalRoiPanelDTO(
            available=True,
            repo_name="repo",
            commits_analyzed=5,
            fake_passes_blocked=2,
            hard_sleeps_removed=1,
            secrets_prevented=0,
            hours_saved=3.5,
            status="LIVE_ARTIFACT",
        ),
        default_lang="vi",
        active=False,
    )
    assert 'data-vi="Hiệu quả kiểm thử (ROI)">Executive ROI</span>' in roi_vi_call
    assert 'data-vi="Đọc từ Git cục bộ">LIVE_ARTIFACT</span>' in roi_vi_call
    assert "roi-grid" in roi_vi_call
    assert "Test pass ảo đã chặn" in roi_vi_call
    assert "Fake-pass đã chặn" not in roi_vi_call

    telemetry = dashboard.collect_hub_telemetry()
    tools_list = telemetry["tools_summary"]["list"]
    assert tools_list
    truncated = [t["description"] for t in tools_list if t["description"].endswith("..")]
    assert not truncated, f"Found truncated tool descriptions: {truncated[:5]}"

    # 100% of TOOL_CATALOG commands have natural Vietnamese QC descriptions without AI-slop terms.
    from tools.report import view_locale

    catalog = json.loads((REPO_ROOT / "tools" / "TOOL_CATALOG.json").read_text(encoding="utf-8"))
    missing_vi = [
        entry["command"]
        for entry in catalog["tools"]
        if entry["command"] not in view_locale.TOOL_DESCRIPTIONS_VI
        or not view_locale.TOOL_DESCRIPTIONS_VI[entry["command"]].strip()
    ]
    assert not missing_vi, f"Missing Vietnamese descriptions for: {missing_vi[:5]}"
    banned_slop = ("động cơ", "lá chắn", "chưng cất", "đấu trường", "phản tư", "cầu dao", "sổ cái", "bộ môi giới")
    slop_hits = [
        (cmd, txt)
        for cmd, txt in view_locale.TOOL_DESCRIPTIONS_VI.items()
        if any(term in txt.lower() for term in banned_slop)
    ]
    assert not slop_hits, f"AI-slop terms found in TOOL_DESCRIPTIONS_VI: {slop_hits[:5]}"

    cleaned = dashboard._clean_tool_description("ENTERPRISE AUTONOMOUS AGENT Canary & AST API")
    assert cleaned == "Enterprise Autonomous Agent Canary & AST API"

    page = dashboard.generate_dashboard_html(telemetry)
    assert 'id="tab-btn-alm"' not in page
    assert "const toolDetails = " in page
    assert 'data-vi="CỔNG 1">GATE 1</span>' in page
    # This case exercises the empty state even when a local verification report exists.
    page_without_pytest = dashboard.generate_dashboard_html({**telemetry, "test_suite_summary": {}})
    assert "Chưa có kết quả pytest mới (UNVERIFIED)" not in page_without_pytest
    assert "Chưa có kết quả pytest mới (chưa xác minh)" in page_without_pytest
    assert "function copyCommand(" in page
    assert 'class="copy-btn"' in page
    assert "new Blob(" in page
    assert "synapse-hub-portal.html" in page
    assert "window.print()" in page
    assert "TOOL_CATEGORY_VI" in page
    assert "// Synapse Hub Interactive Điều hành kiểm thử Console" not in page
    assert page.count("</script>") == 1

    # Also syntax-check the emitted JS and verify detectLineClass directly in Node.
    script_body = page.split("<script>\n", 1)[1].split("\n    </script>", 1)[0]
    fn_block = script_body[script_body.index("function detectLineClass"):script_body.index("function appendConsoleText")]
    cases = ["[PASS] ok", "[FAIL] broken", "[WARN] note", "0 failed, 3 passed", "plain log"]
    res = subprocess.run(
        ["node", "-e", fn_block + "\nconsole.log(JSON.stringify(" + json.dumps(cases) + ".map(detectLineClass)));"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(res.stdout) == ["line-pass", "line-fail", "line-warn", "line-pass", "line-info"]
    syntax_check = subprocess.run(["node", "--check"], input=script_body, capture_output=True, text=True)
    assert syntax_check.returncode == 0, syntax_check.stderr

    # Functional regression guards for all 8 tabs.
    for token in (
        "SKILL_DOMAIN_VI",
        "labelDomain",
        "stack_triggers",
        "t.role",
        "empty-state",
        "fallbackCopy",
        "lastRenderedJobId",
        "chat-jump-btn",
    ):
        assert token in page, f"Missing expected portal fix marker: {token}"


def test_live_verifier_report_statuses_and_named_gates(tmp_path):
    """The verifier records named, unordered gates, including non-strict outcomes."""
    reports = tmp_path / "reports"
    reports.mkdir()
    payload = {"git_commit": "abc1234", "timestamp": "2026-12-27T08:00:00",
               "pytest_metrics": {"passed": 6, "failed": 1, "skipped": 2, "errors": 1},
               "gates": [{"name": "Gate 10: SLA", "status": "SKIPPED_NO_LOAD_ARTIFACT"},
                         {"name": "Gate 8: Mutation", "status": "HEURISTIC_PASS"},
                         {"name": "Gate 1: Encoding", "status": "PASS", "passed": True},
                         {"name": "Gate 7: Tests", "status": "FAIL", "passed": False},
                         {"name": "Gate 2: Paths", "status": "PASS", "passed": False},
                         {"name": "Gate 3: Wrong\nGate 4: Text", "status": "PASS"}]}
    (reports / "verify_all_report.json").write_text(json.dumps(payload), encoding="utf-8")
    live = collect_hub_telemetry(str(tmp_path))
    gates = live["quality_gates"]
    assert gates[0]["status"] == "PASS"
    assert gates[0]["provenance"]["commit_sha"] == "abc1234"
    assert gates[1]["status"] == gates[2]["status"] == gates[3]["status"] == "UNVERIFIED"
    assert gates[6]["status"] == "FAIL"
    assert gates[7]["status"] == "UNVERIFIED"
    assert "HEURISTIC_PASS" in gates[7]["detail"]
    assert gates[9]["status"] == "SKIPPED"
    assert live["test_suite_summary"]["total_passed"] == 6
    assert live["test_suite_summary"]["total_failed"] == 2
    assert live["mutation_score"] is None
    html = generate_dashboard_html(live)
    assert 'id="tests-passed">6</div>' in html
    assert 'data-state="HEURISTIC"' in html
    assert 'data-state="SKIPPED"' in html
    assert 'data-state="FAIL" open' in html

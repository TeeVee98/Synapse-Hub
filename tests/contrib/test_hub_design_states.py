# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""Design contracts for catalog, contrast and evidence states."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_scorecard_with_no_scan_or_incomplete_findings():
    from tools.report.health_scorecard import generate_html_scorecard
    empty = generate_html_scorecard({})
    assert "No scripts scanned" in empty and "Grade A+" not in empty
    partial = generate_html_scorecard({"total_scripts": 4, "warnings": 2})
    assert "Finding details unavailable" in partial and "No findings in" not in partial
    clean = generate_html_scorecard({"total_scripts": 4, "clean_scripts": 4, "health_score_pct": 99})
    assert "Grade A+" in clean and "No findings in" in clean


def test_no_passing_gates_or_runs_without_evidence():
    from tools.contrib.dashboard_html_renderer import generate_target_project_html
    page = generate_target_project_html("sample", {}, {}, {}, {}, default_lang="en")
    assert "No execution data" in page and "10 / 10" not in page
    assert "UNVERIFIED" in page and "All 10 Gates Fully Passed" not in page
    run = {"available": True, "total": 2, "passed": 1, "errors": 1, "pass_rate": 50}
    page = generate_target_project_html("sample", {}, {}, {}, {}, execution=run, default_lang="en")
    assert "1 FAILED" in page and "50%" in page and "100% PASSED" not in page


@pytest.mark.parametrize("rate", [None, True, "90", -1, 101, float("nan")])
def test_invalid_run_rate_is_neutral(rate):
    from tools.contrib.dashboard_html_renderer import generate_target_project_html
    run = {"available": True, "total": 2, "passed": 1, "pass_rate": rate}
    page = generate_target_project_html("sample", {}, {}, {}, {}, execution=run, default_lang="en")
    assert '<div class="kpi-value" style="color: var(--hub-muted);">—</div>' in page


def test_catalog_missing_invalid_or_empty(tmp_path, monkeypatch):
    from tools.contrib import ui_server
    monkeypatch.setattr(ui_server, "REPO_ROOT", str(tmp_path))
    catalog = tmp_path / "skills_index.json"
    for raw, expected in [(None, None), ("{", None), ("[]", None), ('{"skills":{}}', None),
                          ('{"skills":[]}', 0), ('{"skills":[{},{}]}', 2)]:
        if raw is not None:
            catalog.write_text(raw, encoding="utf-8")
        ui_server._catalog_size.cache_clear()
        assert ui_server._catalog_size() == expected
    ui_server._catalog_size.cache_clear()


def test_palette_modes_escaping_and_feedback_contrast():
    import re
    from scripts.sync_design import compile_css
    css = (ROOT / "assets/design/hub.css").read_text(encoding="utf-8")
    assert compile_css(css, "auto") == css.strip()
    assert "body.vscode-light" in compile_css(css, "editor")
    assert ":root:not(.dark)" in compile_css(css, "vite")
    assert compile_css(css, "format").format() == compile_css(css, "dark")
    with pytest.raises(ValueError):
        compile_css("", "dark")
    with pytest.raises(ValueError):
        compile_css(css, "unknown")

    def luminance(value):
        rgb = (int(value[i:i+2], 16)/255 for i in (0, 2, 4))
        return sum(w * (c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4)
                   for w, c in zip((.2126, .7152, .0722), rgb))

    for mode in css.split("@media"):
        colors = dict(re.findall(r"--hub-([a-z-]+): #([0-9A-F]{6})", mode))
        for key in ("text", "muted", "code", "brand", "pass", "fail", "warn", "active", "ai", "sim"):
            for surface in ("bg", "panel", "card", "rail", key + "-bg" if key + "-bg" in colors else "panel"):
                lo, hi = sorted(map(luminance, [colors[key], colors[surface]]))
                assert (hi+.05)/(lo+.05) >= 4.5, (key, surface)


def test_generator_cli_check_write_and_drift_in_isolated_tree(tmp_path, monkeypatch):
    import shutil
    import sys
    from scripts import sync_design as design
    with pytest.raises(ValueError):
        design.replace_block(design.START * 2 + design.END, "invalid")
    files = list(design.SURFACES) + ["assets/design/hub.css", "desktop/ui/logo.svg", "skills_index.json"]
    files.extend(base + ext for base in ("docs/diagrams/hero-banner", "website/public/hero-emblem")
                 for ext in (".svg", ".vi.svg"))
    for name in files:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, tmp_path / name)
    monkeypatch.setattr(design, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["sync_design.py", "--check"])
    assert design.main() == 0
    css = tmp_path / "desktop/ui/app.css"
    original = css.read_text(encoding="utf-8")
    css.write_text(original.replace(design.START, design.START + "bad"), encoding="utf-8")
    assert design.main() == 1 and "bad" in css.read_text(encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["sync_design.py"])
    assert design.main() == 0
    assert css.read_text(encoding="utf-8") == original


def test_quality_labels_preserve_unknown_values_as_text():
    from tools.dashboard.serve_dashboard import _qc_status, render_quality_command_center_html
    assert "qc-warn" in _qc_status("HOLD")
    assert "qc-pass" in _qc_status("passed")
    assert "qc-fail" in _qc_status("failed")
    assert "qc-muted" in _qc_status(None)
    assert "&lt;script&gt;" in _qc_status("<script>")
    page = render_quality_command_center_html({"project": "Example", "stale": True})
    assert 'class="qc-warn">HOLD' in page and "STALE" in page


def test_logo_sources_are_validated_before_writing(tmp_path, monkeypatch):
    from scripts import sync_design as design
    for path in ("desktop/ui/logo.svg", "assets/design/hub.css"):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / path).read_bytes())
    for name in ("tools/dashboard/serve_dashboard.py", "tools/contrib/dashboard_html_renderer.py"):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(design.START + design.END, encoding="utf-8")
        monkeypatch.setattr(design, "SURFACES", {name: "dark"})
        with pytest.raises(ValueError, match="Missing logo marker"):
            list(design.outputs(tmp_path))


def test_missing_benchmark_does_not_display_invented_scores(tmp_path):
    from tools.contrib.dashboard_generator import load_benchmark_report
    missing = load_benchmark_report(str(tmp_path))
    assert missing["resolution_rate"] == missing["mutation_score"] == "—"
    folder = tmp_path / "reports"
    folder.mkdir()
    (folder / "BENCHMARK_REPORT.md").write_text(
        "| **AST Mutation Score** | **79.2%** |", encoding="utf-8")
    partial = load_benchmark_report(str(tmp_path))
    assert partial["mutation_score"] == "79.2%" and partial["mttr"] == "—"


def test_benchmark_column_selection_and_invalid_measurements(tmp_path):
    from tools.contrib.dashboard_generator import load_benchmark_report
    folder = tmp_path / "reports"
    folder.mkdir()
    (folder / "BENCHMARK_REPORT.md").write_text(
        "| Core Benchmark Metric | Unassisted Baseline | Synapse Hub Swarm | Impact |\n"
        "| **Autonomous Resolution Rate** | **10%** | **81.5%** | **71.5%** |\n"
        "| **Mean Time to Resolution (MTTR)** | 12s | **1.5s (P90: 3s)** | 8x |\n"
        "| **AST Mutation Score** | **99%** | **101%** | — |\n"
        "| **Action Safety Firewall Clearance** | 91% | **99%** | — |\n"
        "| **Average Token Cost** | 18 tokens | <img> | — |\n", encoding="utf-8")
    data = load_benchmark_report(str(tmp_path))
    assert data["resolution_rate"] == "81.5%" and data["mttr"] == "1.5s"
    assert data["firewall"] == "99%"
    assert data["mutation_score"] == data["avg_tokens"] == "—"


def test_hub_design_tokens_match_antigravity_theme_bundle():
    import json
    import re
    from scripts.sync_design import compile_css

    css = (ROOT / "assets/design/hub.css").read_text(encoding="utf-8")
    bundle = json.loads((ROOT / "assets/theme/theme-bundle.json").read_text(encoding="utf-8"))
    dark_css, _, light_css = css.partition("@media (prefers-color-scheme: light)")
    token_map = {
        "bg": ("seeds", "background"),
        "panel": ("seeds", "sidebar"),
        "rail": ("seeds", "sidebarStrong"),
        "card": ("seeds", "card"),
        "text": ("seeds", "foreground"),
        "muted": ("syntax", "punctuation"),
        "sim": ("syntax", "punctuation"),
        "brand": ("seeds", "primary"),
        "on-brand": ("seeds", "primaryForeground"),
        "code": ("seeds", "codeForeground"),
        "pass": ("seeds", "success"),
        "fail": ("seeds", "error"),
        "warn": ("seeds", "warning"),
        "active": ("seeds", "link"),
        "ai": ("syntax", "keyword"),
    }
    for mode, block in (("dark", dark_css), ("light", light_css)):
        theme = bundle["themes"][f"themes/synapse-neural-qa-{mode}.json"]
        parsed = dict(re.findall(r"--hub-([a-z-]+): (#[0-9A-Fa-f]{6})", block))
        for hub_key, (section, src_key) in token_map.items():
            assert parsed.get(hub_key, "").upper() == theme[section][src_key].upper(), (
                f"{mode} --hub-{hub_key} drifted from theme-bundle {section}.{src_key}"
            )

    assert compile_css(css, "auto-format").format() == compile_css(css, "auto")

    stale_hexes = ("#0F172E", "#0A1125", "#14212E", "#EDF5FF", "#0E2139", "#E4EBF9", "#E3EBF1")
    for rel in (
        "tools/contrib/slide_deck_exporter.py",
        "tools/contrib/vpat_exporter.py",
        "tools/api/_compat_io.py",
    ):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "/* hub:start */" in text, rel
        assert "--hub-bg" in text and "--hub-pass" in text and "--hub-fail" in text, rel
        upper = text.upper()
        for stale in stale_hexes:
            assert stale not in upper, f"stale {stale} still present in {rel}"


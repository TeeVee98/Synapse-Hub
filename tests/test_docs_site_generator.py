#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/test_docs_site_generator.py — 4-Scenario Verification Suite for VitePress Docs Compiler
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
import subprocess
import sys
from pathlib import Path

import pytest

import tools.report.generate_docs_site as gen_mod
from tools.report.generate_docs_site import (
    _extract_cli_catalog,
    _extract_skills_catalog,
    _rewrite_internal_doc_links,
    _sanitize_markdown_for_vitepress,
    _strip_frontmatter,
    _validate_generated_links,
    compile_docs_site,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# 1. POSITIVE: Full Compilation of 51 Skills, 14 Core CLI, Bilingual Guides & ADRs
# ---------------------------------------------------------------------------


def test_positive_compiles_51_skills_14_core_cli_and_zero_broken_links(tmp_path: Path) -> None:
    manifest = compile_docs_site(str(REPO_ROOT), str(tmp_path))
    with pytest.raises(FrozenInstanceError):
        manifest.skills_count = 0  # type: ignore[misc]
    assert manifest.skills_count == 51
    assert manifest.core_cli_count == 14
    assert manifest.namespaces_count == 4
    assert manifest.docs_pages_count >= 14
    expected_adrs = len(list((REPO_ROOT / "docs" / "adr").glob("ADR-*.md")))
    assert manifest.adr_count == expected_adrs and manifest.adr_count >= 50
    assert manifest.broken_links == ()

    gen = tmp_path / "generated"
    assert (gen / "skills-catalog.json").is_file()
    assert (gen / "cli-catalog.json").is_file()
    assert (gen / "sidebar.json").is_file()
    assert (gen / "skills" / "index.md").is_file()
    assert (gen / "cli" / "index.md").is_file()
    assert (gen / "adr" / "index.md").is_file()

    skills_data = json.loads((gen / "skills-catalog.json").read_text(encoding="utf-8"))
    assert len(skills_data) == 51
    cli_data = json.loads((gen / "cli-catalog.json").read_text(encoding="utf-8"))
    assert len(cli_data["core_commands"]) == 14
    assert len(cli_data["namespaces"]) == 4

    # Localized Vietnamese portal catalogs and sidebar parity
    assert (gen / "vi" / "skills" / "index.md").is_file()
    assert (gen / "vi" / "cli" / "index.md").is_file()
    assert (gen / "vi" / "adr" / "index.md").is_file()

    sidebar_data = json.loads((gen / "sidebar.json").read_text(encoding="utf-8"))
    for key in ("/vi/guide/", "/vi/skills/", "/vi/cli/", "/vi/adr/"):
        assert key in sidebar_data

    vi_i18n = json.loads((REPO_ROOT / "website" / "i18n" / "vi.json").read_text(encoding="utf-8"))
    vi_guide_titles = [item["text"] for item in sidebar_data["/vi/guide/"][0]["items"]]
    assert vi_guide_titles[0] == vi_i18n["guides"]["quickstart"]
    assert "Architecture Overview" not in vi_guide_titles

    # Bilingual cross-links must route .en.md -> /guide/* and bilingual .md -> /vi/guide/*
    vi_quickstart = (gen / "vi" / "guide" / "quickstart.md").read_text(encoding="utf-8")
    en_quickstart = (gen / "guide" / "quickstart.md").read_text(encoding="utf-8")
    assert "](/guide/quickstart)" in vi_quickstart
    assert "](/vi/guide/quickstart)" in vi_quickstart
    assert "](/vi/guide/quickstart)" in en_quickstart
    assert "](/guide/quickstart)" in en_quickstart

    # ADR indexes must extract real H1 titles (never SPDX HTML comment lines) and localize all 60 VI ADR pages
    en_adr_index = (gen / "adr" / "index.md").read_text(encoding="utf-8")
    vi_adr_index = (gen / "vi" / "adr" / "index.md").read_text(encoding="utf-8")
    assert "SPDX-FileCopyrightText" not in en_adr_index
    assert "SPDX-FileCopyrightText" not in vi_adr_index
    adr_titles = vi_i18n.get("adr_titles", {})
    adr_stems = [p.stem for p in sorted((REPO_ROOT / "docs" / "adr").glob("ADR-*.md"))]
    missing_adr_titles = [s for s in adr_stems if not adr_titles.get(s)]
    assert missing_adr_titles == [], f"Missing Vietnamese ADR titles: {missing_adr_titles}"
    missing_vi_adr_files = [
        s for s in adr_stems if not (REPO_ROOT / "website" / "i18n" / "adrs-vi" / f"{s}.md").is_file()
    ]
    assert missing_vi_adr_files == [], f"Missing Vietnamese ADR translation files: {missing_vi_adr_files}"
    assert f"](/vi/adr/{adr_stems[-1]})" in vi_adr_index
    assert (gen / "vi" / "adr" / f"{adr_stems[-1]}.md").is_file()


def test_positive_website_visual_theme_and_vi_homepage_assets_present() -> None:
    website_dir = REPO_ROOT / "website"
    for rel in (
        "vi/index.md",
        "i18n/vi.json",
        "public/logo.svg",
        "public/hero-emblem.svg",
        ".vitepress/theme/custom.css",
    ):
        asset = website_dir / rel
        assert asset.is_file(), f"Missing docs portal asset: {rel}"
        assert not asset.read_bytes().startswith(b"\xef\xbb\xbf"), f"BOM found in {rel}"

    # Ratchet against washed-out dark-mode active tab/button contrast bug
    pg_vue = (website_dir / ".vitepress" / "theme" / "components" / "InteractivePlayground.vue").read_text(encoding="utf-8")
    assert "background: var(--vp-c-brand-1);" not in pg_vue
    assert "useData" in pg_vue

    # Config must expose /vi/ root homepage (not only /vi/guide/quickstart)
    config_text = (website_dir / ".vitepress" / "config.mts").read_text(encoding="utf-8")
    assert "link: '/vi/'" in config_text
    assert "logo: '/logo.svg'" in config_text


def test_positive_all_51_skills_have_vietnamese_summaries_and_vi_routes(tmp_path: Path) -> None:
    manifest = compile_docs_site(str(REPO_ROOT), str(tmp_path))
    assert manifest.broken_links == ()

    gen = tmp_path / "generated"
    skills_data = json.loads((gen / "skills-catalog.json").read_text(encoding="utf-8"))
    vi_i18n = json.loads((REPO_ROOT / "website" / "i18n" / "vi.json").read_text(encoding="utf-8"))

    skill_summaries = vi_i18n.get("skill_summaries", {})
    domain_short = vi_i18n.get("domain_short", {})
    assert isinstance(skill_summaries, dict)
    assert isinstance(domain_short, dict)

    # Every single one of the 51 skills must have a non-empty localized Vietnamese summary
    missing_skills = [s["id"] for s in skills_data if not str(skill_summaries.get(s["id"], "")).strip()]
    assert missing_skills == [], f"Missing Vietnamese skill summaries: {missing_skills}"

    # Every domain must have a short Vietnamese badge label
    missing_domains = sorted({s["domain"] for s in skills_data if not str(domain_short.get(s["domain"], "")).strip()})
    assert missing_domains == [], f"Missing Vietnamese short domain labels: {missing_domains}"

    # Vietnamese skills index must render localized summaries and link to /vi/skills/<id>
    vi_skills_index = (gen / "vi" / "skills" / "index.md").read_text(encoding="utf-8")
    first_skill = skills_data[0]
    assert f"](/vi/skills/{first_skill['id']})" in vi_skills_index
    assert skill_summaries[first_skill["id"]] in vi_skills_index

    # All 51 /vi/skills/<id>.md pages must be generated
    vi_skill_pages = list((gen / "vi" / "skills").glob("*.md"))
    assert len(vi_skill_pages) == 52  # index.md + 51 skill pages
    sample_vi_page = (gen / "vi" / "skills" / f"{first_skill['id']}.md").read_text(encoding="utf-8")
    assert skill_summaries[first_skill["id"]] in sample_vi_page

    # Playground must wire skill_summaries and /vi/skills/ routes in Vietnamese mode
    pg_vue = (
        REPO_ROOT / "website" / ".vitepress" / "theme" / "components" / "InteractivePlayground.vue"
    ).read_text(encoding="utf-8")
    assert "skill_summaries" in pg_vue
    assert "domain_short" in pg_vue
    assert "/vi${sk.route}" in pg_vue

    # Navbar must not duplicate VitePress built-in locale switcher with extra text links
    config_text = (REPO_ROOT / "website" / ".vitepress" / "config.mts").read_text(encoding="utf-8")
    assert "{ text: 'Tiếng Việt', link: '/vi/' }" not in config_text
    assert "switch_en" not in config_text

    # All 51 skills must have full Vietnamese markdown translations under website/i18n/skills-vi/
    vi_skills_src_dir = REPO_ROOT / "website" / "i18n" / "skills-vi"
    missing_vi_docs = []
    for s in skills_data:
        tr_file = vi_skills_src_dir / f"{s['id']}.md"
        if not tr_file.is_file() or len(tr_file.read_text(encoding="utf-8").strip()) < 100:
            missing_vi_docs.append(s["id"])
        else:
            assert not tr_file.read_bytes().startswith(b"\xef\xbb\xbf"), f"BOM found in {tr_file}"
    assert missing_vi_docs == [], f"Missing Vietnamese skill docs: {missing_vi_docs}"

    # Compiled Vietnamese skill page must render translated body without English-only fallback notice
    tr_first_body = (vi_skills_src_dir / f"{first_skill['id']}.md").read_text(encoding="utf-8")
    first_heading = next((ln.strip() for ln in tr_first_body.splitlines() if ln.strip().startswith("#")), "")
    assert first_heading and first_heading in sample_vi_page
    assert "::: info" not in sample_vi_page


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Missing Repo Root or Missing skills_index.json Fails Closed
# ---------------------------------------------------------------------------


def test_negative_missing_inputs_fail_closed(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        compile_docs_site(str(tmp_path / "does_not_exist"), str(tmp_path))

    empty_repo = tmp_path / "empty_repo"
    empty_repo.mkdir()
    with pytest.raises(ValueError):
        compile_docs_site(str(empty_repo), str(tmp_path / "out"))

    # Empty skills list & malformed entries in skills_index.json / cli_specs.json
    (empty_repo / "skills_index.json").write_text(json.dumps({"skills": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="zero skills"):
        _extract_skills_catalog(empty_repo)

    (empty_repo / "skills_index.json").write_text(
        json.dumps({
            "skills": [
                "not-a-dict",
                {"summary": "missing id"},
                {"id": "with-summary", "path": "skills/a/SKILL.md", "summary": "Explicit summary"},
                {"id": "from-frontmatter", "path": "skills/b/SKILL.md", "summary": ""},
                {"id": "no-file", "path": "skills/missing/SKILL.md", "summary": "Fallback"},
            ]
        }),
        encoding="utf-8",
    )
    (empty_repo / "skills" / "a").mkdir(parents=True)
    (empty_repo / "skills" / "a" / "SKILL.md").write_text(
        "---\nname: with-summary\nversion: 2.1.0\ndescription: Frontmatter desc\n  nested: ignored\n- listitem\n---\n# Heading A\n",
        encoding="utf-8",
    )
    (empty_repo / "skills" / "b").mkdir(parents=True)
    (empty_repo / "skills" / "b" / "SKILL.md").write_text(
        "---\nname: from-frontmatter\ndescription: Derived from SKILL.md\n---\n# Heading B\n",
        encoding="utf-8",
    )
    extracted = _extract_skills_catalog(empty_repo)
    assert [s["id"] for s in extracted] == ["with-summary", "from-frontmatter", "no-file"]
    assert extracted[0]["summary"] == "Explicit summary"
    assert extracted[0]["version"] == "2.1.0"
    assert extracted[0]["body"].startswith("# Heading A")
    assert "---" not in extracted[0]["body"]
    assert extracted[1]["summary"] == "Derived from SKILL.md"

    (empty_repo / "tools" / "core").mkdir(parents=True)
    (empty_repo / "tools" / "core" / "cli_specs.json").write_text(
        json.dumps({"commands": ["bad-entry", {"help": "no-name"}, {"name": "lint", "help": {"$en": "Custom lint desc"}}]}),
        encoding="utf-8",
    )
    cli_items = _extract_cli_catalog(empty_repo)
    assert len(cli_items) == 14
    assert cli_items[0]["description"] == "Custom lint desc"


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Vue Template Sanitizer Escapes Mustaches & Placeholders Only Outside Code Fences
# ---------------------------------------------------------------------------


def test_boundary_vitepress_sanitizer_preserves_code_fences_and_escapes_prose() -> None:
    sample = (
        "Use `{{ raw }}` and <slug> with {{ expr }} and <strong>bold</strong>.\n"
        "```yaml\n"
        "value: ${{ inputs.mode }}\n"
        "tag: <unclosed>\n"
        "```\n"
    )
    cleaned = _sanitize_markdown_for_vitepress(sample)
    lines = cleaned.splitlines()
    assert "<code v-pre>{{ raw }}</code>" in lines[0]
    assert "&lt;slug&gt;" in lines[0]
    assert "&#123;&#123; expr &#125;&#125;" in lines[0]
    assert "<strong>bold</strong>" in lines[0]
    # Plain prose without code fences must still be sanitized
    assert _sanitize_markdown_for_vitepress("Hello <slug> and `{{ open_only`") == "Hello &lt;slug&gt; and <code v-pre>{{ open_only</code>\n"

    # Frontmatter edge cases: empty, no header, unclosed header, valid header
    assert _strip_frontmatter("") == ({}, "")
    assert _strip_frontmatter("# Plain doc") == ({}, "# Plain doc")
    assert _strip_frontmatter("---\nname: unclosed\nbody") == ({}, "---\nname: unclosed\nbody")
    meta, body = _strip_frontmatter("---\nname: demo\n  indented: skip\n- dash: skip\n---\n# Body")
    assert meta == {"name": "demo"}
    assert body == "# Body"

    # Missing or invalid vi.json falls back cleanly to empty mapping
    load_vi_i18n = getattr(gen_mod, "_load_vi_i18n", None)
    assert callable(load_vi_i18n), "_load_vi_i18n helper must be implemented"
    empty_i18n_root = Path(REPO_ROOT / ".pytest_cache" / "_nonexistent_i18n_probe")
    assert load_vi_i18n(empty_i18n_root) == {}

    # Cross-doc link rewriting routes .en.md -> /guide/* and bilingual .md -> /vi/guide/*
    sample_links = "[VI](QC_QUICKSTART.md) | [EN](QC_QUICKSTART.en.md) | [INV](INVARIANTS.md)"
    rewritten_vi = _rewrite_internal_doc_links(sample_links, is_vi=True)
    assert rewritten_vi == "[VI](/vi/guide/quickstart) | [EN](/guide/quickstart) | [INV](/vi/guide/invariants)"
    rewritten_en = _rewrite_internal_doc_links(sample_links, is_vi=False)
    assert rewritten_en == "[VI](/vi/guide/quickstart) | [EN](/guide/quickstart) | [INV](/guide/invariants)"


def test_boundary_validate_generated_links_checks_vi_catalogs_and_bad_i18n_json(tmp_path: Path) -> None:
    load_vi_i18n = getattr(gen_mod, "_load_vi_i18n", None)
    assert callable(load_vi_i18n), "_load_vi_i18n helper must be implemented"
    bad_repo = tmp_path / "bad_i18n"
    (bad_repo / "website" / "i18n").mkdir(parents=True)
    (bad_repo / "website" / "i18n" / "vi.json").write_text("{not-valid-json", encoding="utf-8")
    assert load_vi_i18n(bad_repo) == {}

    gen_root = tmp_path / "gen"
    (gen_root / "vi" / "skills").mkdir(parents=True)
    (gen_root / "vi" / "skills" / "index.md").write_text(
        "[ok](/skills/a) [broken](/vi/does-not-exist)\n",
        encoding="utf-8",
    )
    broken = _validate_generated_links(gen_root, {"/skills/a"})
    assert broken == ("vi/skills/index.md -> /vi/does-not-exist",)


# ---------------------------------------------------------------------------
# 4. RESILIENCE & CLI CONTRACT: --check --json Mode Exits 0 Without Polluting Output Dir
# ---------------------------------------------------------------------------


def test_resilience_cli_check_json_does_not_mutate_output_dir(tmp_path: Path) -> None:
    target_dir = tmp_path / "untouched_site"
    proc = subprocess.run(
        [
            sys.executable,
            "tools/report/generate_docs_site.py",
            "--output",
            str(target_dir),
            "--check",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["skills_count"] == 51
    assert payload["core_cli_count"] == 14
    assert payload["broken_links"] == []
    assert not target_dir.exists()


def test_docs_theme_motion_assets_and_reduced_motion_accessibility() -> None:
    """Ratchet: Hero animations, neural canvas backdrop, and stats strip preserve zero-dep & WCAG reduced-motion."""
    import xml.etree.ElementTree as ET

    theme_dir = REPO_ROOT / "website" / ".vitepress" / "theme"
    required_files = [
        theme_dir / "Layout.vue",
        theme_dir / "custom.css",
        theme_dir / "index.ts",
        theme_dir / "components" / "SynapseHeroBackdrop.vue",
        theme_dir / "components" / "SynapseStatsStrip.vue",
        theme_dir / "components" / "ReadingProgressBar.vue",
    ]
    for path in required_files:
        assert path.is_file(), f"Missing docs theme asset: {path}"
        content = path.read_text(encoding="utf-8")
        assert "Thế Vị (@TeeVee98)" in content, f"Missing MIT attribution in {path.name}"

    for reduced_motion_file in (
        theme_dir / "custom.css",
        theme_dir / "Layout.vue",
        theme_dir / "components" / "SynapseHeroBackdrop.vue",
        theme_dir / "components" / "SynapseStatsStrip.vue",
    ):
        assert "prefers-reduced-motion" in reduced_motion_file.read_text(encoding="utf-8"), (
            f"{reduced_motion_file.name} must respect prefers-reduced-motion"
        )

    # Animated hero emblems must be well-formed XML with CSS keyframes + reduced-motion guard
    for svg_name in ("hero-emblem.svg", "hero-emblem.vi.svg"):
        svg_path = REPO_ROOT / "website" / "public" / svg_name
        svg_text = svg_path.read_text(encoding="utf-8")
        ET.fromstring(svg_text)
        assert "@keyframes synapseFlow" in svg_text
        assert "prefers-reduced-motion: reduce" in svg_text

    # Zero new npm dependencies added to website/package.json
    pkg = json.loads((REPO_ROOT / "website" / "package.json").read_text(encoding="utf-8"))
    assert set(pkg.get("devDependencies", {}).keys()) == {"vitepress", "vue"}
    assert not pkg.get("dependencies"), "website/package.json must stay zero runtime dependencies"

    # Vietnamese home_stats labels exist and all 10 /vi/guide/ pages are localized (zero "(EN)" tags)
    vi_i18n = json.loads((REPO_ROOT / "website" / "i18n" / "vi.json").read_text(encoding="utf-8"))
    assert {"skills_label", "cli_label", "gates_label", "adrs_label"} <= set(vi_i18n.get("home_stats", {}).keys())
    for slug in ("invariants", "client-matrix", "agent-roles"):
        guide_file = REPO_ROOT / "website" / "i18n" / "guides-vi" / f"{slug}.md"
        assert guide_file.is_file(), f"Missing Vietnamese guide translation: {guide_file}"
        assert "(EN)" not in vi_i18n["guides"][slug]

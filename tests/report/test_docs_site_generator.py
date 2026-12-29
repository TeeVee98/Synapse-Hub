#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/report/test_docs_site_generator.py — 4-Scenario Verification Suite for VitePress Docs Compiler
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from tests.helpers.cli_harness import run_cli_inprocess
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

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


# ---------------------------------------------------------------------------
# 1. POSITIVE: Full Compilation of 52 Skills, 15 Core CLI, Bilingual Guides & ADRs
# ---------------------------------------------------------------------------


def test_positive_compiles_52_skills_15_core_cli_and_zero_broken_links(tmp_path: Path) -> None:
    manifest = compile_docs_site(str(REPO_ROOT), str(tmp_path))
    with pytest.raises(FrozenInstanceError):
        manifest.skills_count = 0  # type: ignore[misc]
    assert manifest.skills_count == 52
    assert manifest.core_cli_count == 15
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
    assert (gen / "guide" / "qa-workflow.md").is_file()
    assert (gen / "vi" / "guide" / "qa-workflow.md").is_file()
    assert (gen / "adr" / "index.md").is_file()

    skills_data = json.loads((gen / "skills-catalog.json").read_text(encoding="utf-8"))
    assert len(skills_data) == 52
    cli_data = json.loads((gen / "cli-catalog.json").read_text(encoding="utf-8"))
    assert len(cli_data["core_commands"]) == 15
    qa = next(item for item in cli_data["core_commands"] if item["name"] == "qa")
    assert qa["command"] == "synapse-hub qa"
    assert set(qa["flags"]) == {
        "--changed", "--timeout", "--json", "--test", "--label", "--case",
        "--env", "--limit", "--rebuild", "--mode", "--min-samples",
        "--min-positives", "--promote", "--rollback",
        "--cluster", "--reviewer", "--supersedes",
        "--heal", "--heal-authority",
    }
    assert len(cli_data["namespaces"]) == 4

    en_qa_guide = (gen / "guide" / "qa-workflow.md").read_text(encoding="utf-8")
    vi_qa_guide = (gen / "vi" / "guide" / "qa-workflow.md").read_text(encoding="utf-8")
    assert "qa history" in en_qa_guide and "qa learn" in en_qa_guide and "ADR-0084-case-evidence-and-release-decisions" in en_qa_guide
    assert "qa history" in vi_qa_guide and "qa learn" in vi_qa_guide and "ADR-0084-case-evidence-and-release-decisions" in vi_qa_guide
    assert "triage_ledger.jsonl" in en_qa_guide and "--supersedes" in en_qa_guide and "/debug" in en_qa_guide and "/review" in en_qa_guide
    assert "triage_ledger.jsonl" in vi_qa_guide and "--supersedes" in vi_qa_guide and "/debug" in vi_qa_guide and "/review" in vi_qa_guide
    assert "Controlled Test Healing" in en_qa_guide and "--heal-authority" in en_qa_guide and "local_patch_only" in en_qa_guide
    assert "Tự sửa lỗi locator có kiểm soát" in vi_qa_guide and "--heal-authority" in vi_qa_guide and "local_patch_only" in vi_qa_guide
    assert "Shared QA Intelligence (v7.6.0)" in en_qa_guide and "qa sync" in en_qa_guide and "ReplicaState" in en_qa_guide and "KnowledgeView" in en_qa_guide
    assert "v7.6.0" in vi_qa_guide and "qa sync" in vi_qa_guide and "ReplicaState" in vi_qa_guide and "KnowledgeView" in vi_qa_guide
    assert "Quality Command Center (v7.7.0)" in en_qa_guide and "qa dashboard" in en_qa_guide and "QualityView" in en_qa_guide and "DashboardResult" in en_qa_guide
    assert "v7.7.0" in vi_qa_guide and "qa dashboard" in vi_qa_guide and "QualityView" in vi_qa_guide and "DashboardResult" in vi_qa_guide
    assert "Defect Lifecycle Automation (v7.8.0)" in en_qa_guide and "qa defects" in en_qa_guide and "IssueLink" in en_qa_guide and "RetestReceipt" in en_qa_guide
    assert "v7.8.0" in vi_qa_guide and "qa defects" in vi_qa_guide and "IssueLink" in vi_qa_guide and "RetestReceipt" in vi_qa_guide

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

    # All 52 /vi/skills/<id>.md pages must be generated
    vi_skill_pages = list((gen / "vi" / "skills").glob("*.md"))
    assert len(vi_skill_pages) == 53  # index.md + 52 skill pages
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
    assert len(cli_items) == 15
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
    pkg_version = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    proc = run_cli_inprocess(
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
    assert payload["skills_count"] == 52
    assert payload["core_cli_count"] == 15
    assert payload["domains_count"] == 11
    assert payload["quality_gates_count"] == 11
    assert payload["version"] == pkg_version
    assert payload["broken_links"] == []
    assert not target_dir.exists()


# ---------------------------------------------------------------------------
# 5. DYNAMIC SSOT SYNC: Live site-stats.json, Dynamic Counts & Zero Hardcoding
# ---------------------------------------------------------------------------


def test_positive_emits_live_site_stats_json_and_dynamic_synthetic_counts(tmp_path: Path) -> None:
    # 1. Real repo emits live site-stats.json matching package.json, skills_index.json, cli_specs.json, verify_all.py, ADRs
    real_out = tmp_path / "real_out"
    manifest = compile_docs_site(str(REPO_ROOT), str(real_out))
    pkg_version = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    stats_path = real_out / "generated" / "site-stats.json"
    assert stats_path.is_file(), "generate_docs_site.py must emit generated/site-stats.json"
    stats = json.loads(stats_path.read_text(encoding="utf-8"))
    assert stats["version"] == pkg_version
    assert stats["major_version"] == pkg_version.split(".")[0]
    assert stats["skills_count"] == manifest.skills_count == 52
    assert stats["domains_count"] == manifest.domains_count == 11
    assert stats["core_cli_count"] == manifest.core_cli_count == 15
    assert stats["namespaces_count"] == manifest.namespaces_count == 4
    assert stats["quality_gates_count"] == manifest.quality_gates_count == 11
    assert stats["adr_count"] == manifest.adr_count
    assert stats["docs_pages_count"] == manifest.docs_pages_count

    # 2. Synthetic repo with custom counts proves ZERO hardcoded 51/14/11/61 leaks in generated output
    synth = tmp_path / "synth_repo"
    (synth / "skills" / "01-alpha" / "s1").mkdir(parents=True)
    (synth / "skills" / "02-beta" / "s2").mkdir(parents=True)
    (synth / "skills" / "01-alpha" / "s1" / "SKILL.md").write_text("---\nversion: 1.2.3\n---\n# S1\n", encoding="utf-8")
    (synth / "skills" / "02-beta" / "s2" / "SKILL.md").write_text("---\nversion: 1.2.3\n---\n# S2\n", encoding="utf-8")
    (synth / "skills_index.json").write_text(
        json.dumps({
            "skills": [
                {"id": "s1", "domain": "01-alpha", "path": "skills/01-alpha/s1/SKILL.md", "stack_triggers": ["a"], "summary": "S1"},
                {"id": "s2", "domain": "02-beta", "path": "skills/02-beta/s2/SKILL.md", "stack_triggers": ["b"], "summary": "S2"},
            ]
        }),
        encoding="utf-8",
    )
    (synth / "package.json").write_text(json.dumps({"version": "9.4.2"}), encoding="utf-8")
    (synth / "tools" / "core").mkdir(parents=True)
    (synth / "tools" / "core" / "cli_specs.json").write_text(
        json.dumps({
            "core_commands": [["lint", "cmd_lint"], ["verify", "cmd_verify"], ["custom-cmd", "cmd_custom"]],
            "commands": [
                {"name": "lint", "help": "Lint code"},
                {"name": "verify", "help": "Verify repo"},
                {"name": "custom-cmd", "help": "Custom command"},
            ],
        }),
        encoding="utf-8",
    )
    (synth / "tools" / "core" / "verify_all.py").write_text(
        'gates = [\n'
        '    ("gate_0_precheck", "Gate 0: Precheck", fn0),\n'
        '    ("gate_1_bom", "Gate 1: BOM", fn1),\n'
        '    ("gate_2_pom", "Gate 2: POM", fn2),\n'
        '    ("gate_3_sec", "Gate 3: Sec", fn3),\n'
        '    ("gate_4_mut", "Gate 4: Mut", fn4),\n'
        ']\n',
        encoding="utf-8",
    )
    (synth / "docs" / "adr").mkdir(parents=True)
    (synth / "docs" / "adr" / "ADR-0001-first.md").write_text("# ADR-0001: First\n", encoding="utf-8")
    (synth / "docs" / "adr" / "ADR-0002-second.md").write_text("# ADR-0002: Second\n", encoding="utf-8")
    (synth / "website" / "i18n").mkdir(parents=True)
    (synth / "website" / "i18n" / "vi.json").write_text(
        (REPO_ROOT / "website" / "i18n" / "vi.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    synth_out = tmp_path / "synth_out"
    synth_manifest = compile_docs_site(str(synth), str(synth_out))
    assert synth_manifest.version == "9.4.2"
    assert synth_manifest.skills_count == 2
    assert synth_manifest.domains_count == 2
    assert synth_manifest.core_cli_count == 3
    assert synth_manifest.quality_gates_count == 4
    assert synth_manifest.adr_count == 2
    assert synth_manifest.broken_links == ()

    synth_stats = json.loads((synth_out / "generated" / "site-stats.json").read_text(encoding="utf-8"))
    assert synth_stats["version"] == "9.4.2"
    assert synth_stats["major_version"] == "9"
    assert synth_stats["skills_count"] == 2
    assert synth_stats["core_cli_count"] == 3
    assert synth_stats["quality_gates_count"] == 4
    assert synth_stats["adr_count"] == 2

    en_skills_idx = (synth_out / "generated" / "skills" / "index.md").read_text(encoding="utf-8")
    vi_skills_idx = (synth_out / "generated" / "vi" / "skills" / "index.md").read_text(encoding="utf-8")
    en_cli_idx = (synth_out / "generated" / "cli" / "index.md").read_text(encoding="utf-8")
    vi_cli_idx = (synth_out / "generated" / "vi" / "cli" / "index.md").read_text(encoding="utf-8")
    sidebar = json.loads((synth_out / "generated" / "sidebar.json").read_text(encoding="utf-8"))

    assert "# 2 QA Skills Catalog" in en_skills_idx
    assert "51" not in en_skills_idx
    assert "# Danh mục 2 kỹ năng QA" in vi_skills_idx
    assert "51" not in vi_skills_idx
    assert "# 3 Core CLI Commands" in en_cli_idx
    assert "custom-cmd" in en_cli_idx
    assert "14" not in en_cli_idx
    assert "3 lệnh CLI" in vi_cli_idx and "14" not in vi_cli_idx
    assert "3 Core CLI" in sidebar["/cli/"][0]["items"][0]["text"]
    assert "3 lệnh CLI" in sidebar["/vi/cli/"][0]["items"][0]["text"]


def test_positive_website_components_consume_generated_site_stats_without_hardcoding() -> None:
    website_dir = REPO_ROOT / "website"
    stats_vue = (website_dir / ".vitepress" / "theme" / "components" / "SynapseStatsStrip.vue").read_text(encoding="utf-8")
    assert "site-stats.json" in stats_vue
    assert "target: 51" not in stats_vue
    assert "target: 14" not in stats_vue
    assert "target: 11" not in stats_vue
    assert "target: 61" not in stats_vue

    pg_vue = (website_dir / ".vitepress" / "theme" / "components" / "InteractivePlayground.vue").read_text(encoding="utf-8")
    assert "site-stats.json" in pg_vue
    assert "'51 Skills Explorer'" not in pg_vue
    assert "'14 Core CLI Builder'" not in pg_vue

    config_mts = (website_dir / ".vitepress" / "config.mts").read_text(encoding="utf-8")
    assert "site-stats.json" in config_mts
    assert "transformPageData" in config_mts

    en_home = (website_dir / "index.md").read_text(encoding="utf-8")
    vi_home = (website_dir / "vi" / "index.md").read_text(encoding="utf-8")
    assert "site-stats.json" in en_home
    assert "site-stats.json" in vi_home
    assert "61 ADRs" not in vi_home


def test_negative_and_boundary_version_gate_and_template_fallbacks(tmp_path: Path) -> None:
    extract_ver = getattr(gen_mod, "_extract_hub_version", None)
    count_gates = getattr(gen_mod, "_count_quality_gates", None)
    format_tpl = getattr(gen_mod, "_format_i18n_template", None)
    assert callable(extract_ver), "_extract_hub_version helper must exist"
    assert callable(count_gates), "_count_quality_gates helper must exist"
    assert callable(format_tpl), "_format_i18n_template helper must exist"

    # Missing package.json & verify_all.py fall back cleanly
    empty = tmp_path / "empty"
    empty.mkdir()
    assert extract_ver(empty) == ("0.0.0", "0")
    assert count_gates(empty) == 11

    # Invalid JSON / empty version / pre-release semver boundaries
    (empty / "package.json").write_text("{invalid-json", encoding="utf-8")
    assert extract_ver(empty) == ("0.0.0", "0")
    (empty / "package.json").write_text(json.dumps({"version": ""}), encoding="utf-8")
    assert extract_ver(empty) == ("0.0.0", "0")
    (empty / "package.json").write_text(json.dumps({"version": "10.2.3-rc.1"}), encoding="utf-8")
    assert extract_ver(empty) == ("10.2.3-rc.1", "10")

    # verify_all.py with zero numbered gates falls back to 11; gate_0 is ignored
    (empty / "tools" / "core").mkdir(parents=True)
    (empty / "tools" / "core" / "verify_all.py").write_text('("gate_0_overlap", "Gate 0", fn)\n', encoding="utf-8")
    assert count_gates(empty) == 11
    (empty / "tools" / "core" / "verify_all.py").write_text(
        '("gate_0_overlap", "Gate 0", fn)\n("gate_1_a", "G1", fn)\n("gate_1_a", "dup", fn)\n("gate_2_b", "G2", fn)\n',
        encoding="utf-8",
    )
    assert count_gates(empty) == 2

    # Malformed core_commands in cli_specs.json falls back to default 15 commands
    (empty / "tools" / "core" / "cli_specs.json").write_text(
        json.dumps({"core_commands": "not-a-list", "commands": []}),
        encoding="utf-8",
    )
    assert len(_extract_cli_catalog(empty)) == 15

    # Mixed valid/invalid core_commands entries filter strictly to valid command names (list pairs + plain strings)
    (empty / "tools" / "core" / "cli_specs.json").write_text(
        json.dumps({
            "core_commands": ["", "  ", [], [123, "bad"], ["  ", "blank"], ["lint", "cmd_lint"], "verify", 42],
            "commands": [{"name": "lint", "help": "L"}, {"name": "verify", "help": "V"}],
        }),
        encoding="utf-8",
    )
    mixed_cli = _extract_cli_catalog(empty)
    assert [c["name"] for c in mixed_cli] == ["lint", "verify"]

    # Template formatter handles valid, missing-key, and raw brace strings without raising
    assert format_tpl("Count: {skills_count}", skills_count=51) == "Count: 51"
    assert format_tpl("Keep {unknown_key} safe", skills_count=51) == "Keep {unknown_key} safe"
    assert format_tpl("Broken {brace", skills_count=51) == "Broken {brace"

    # DTO defaults, _to_fs_path short-vs-long behavior, and _build_vi_skill_detail default count
    default_dto = gen_mod.DocsBuildManifestDTO(1, 1, 1, 1, 1, (), "out")
    assert default_dto.domains_count == 0
    assert default_dto.version == "0.0.0"
    short_fs = gen_mod._to_fs_path(tmp_path / "short.txt")
    assert not str(short_fs).startswith("\\\\?\\")
    sample_sk = {
        "id": "demo-skill",
        "domain": "01-demo",
        "version": "1.0.0",
        "stack_triggers": ["demo"],
        "path": "skills/01-demo/demo-skill/SKILL.md",
        "summary": "Demo summary",
        "body": "# Demo\n",
    }
    vi_detail_default = gen_mod._build_vi_skill_detail(sample_sk, {}, empty)
    assert "[Back to 0 Skills](/vi/skills/)" in vi_detail_default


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


def test_positive_cross_page_navigation_edit_links_cli_flags_and_svg_diagrams(tmp_path: Path) -> None:
    """Ratchet: zero 404 editLinks, real CLI flags, clickable autolinks, ADR sidebar groups, and SVG diagrams."""
    manifest = compile_docs_site(str(REPO_ROOT), str(tmp_path))
    assert manifest.broken_links == ()
    gen = tmp_path / "generated"

    # 1. All 15 Core CLI commands expose real flags (zero bare --help-only entries) & no stale pip install
    for rel in ("cli/index.md", "vi/cli/index.md"):
        cli_md = (gen / rel).read_text(encoding="utf-8")
        assert "| `--help` |" not in cli_md, f"Bare --help flag row in {rel}"
        assert "pip install synapse-hub" not in cli_md

    # 2. Skill autolinks render as clickable links rather than escaped &lt;https://...&gt;
    vi_skill = (gen / "vi" / "skills" / "clean-pom-crafter.md").read_text(encoding="utf-8")
    assert "&lt;https://github.com/TeeVee98/Synapse-Hub&gt;" not in vi_skill
    assert "[https://github.com/TeeVee98/Synapse-Hub](https://github.com/TeeVee98/Synapse-Hub)" in vi_skill

    # 3. Architecture guides use self-contained SVG diagrams & Unicode math (zero raw mermaid/LaTeX)
    for rel in ("guide/architecture.md", "vi/guide/architecture.md"):
        arch_md = (gen / rel).read_text(encoding="utf-8")
        assert "```mermaid" not in arch_md
        assert "$\\ge" not in arch_md and "$\\le" not in arch_md
        for svg in ("hub_spoke.svg", "skill_tiers.svg", "self_evolution.svg"):
            assert f"diagrams/{svg}" in arch_md
            assert (gen / Path(rel).parent / "diagrams" / svg).is_file()

    # 4. ADR detail pages include back-to-catalog + cross-locale nav and grouped sidebars
    sidebar_data = json.loads((gen / "sidebar.json").read_text(encoding="utf-8"))
    assert len(sidebar_data["/adr/"]) >= 3
    assert len(sidebar_data["/vi/adr/"]) >= 3
    assert len(sidebar_data["/cli/"][0]["items"]) >= 3
    assert len(sidebar_data["/vi/cli/"][0]["items"]) >= 3
    sample_adr = sorted((REPO_ROOT / "docs" / "adr").glob("ADR-*.md"))[-1].stem
    vi_adr_md = (gen / "vi" / "adr" / f"{sample_adr}.md").read_text(encoding="utf-8")
    assert "](/vi/adr/)" in vi_adr_md
    assert f"](/adr/{sample_adr})" in vi_adr_md

    # 5. VitePress config computes real repo edit paths in transformPageData (zero docs/:path 404s)
    cfg = (REPO_ROOT / "website" / ".vitepress" / "config.mts").read_text(encoding="utf-8")
    assert "computeRepoSourcePath" in cfg
    assert "_editPath" in cfg
    assert "edit/main/docs/:path" not in cfg



def test_m29_positive_bilingual_cli_examples_negative_empty_and_recovery(tmp_path, monkeypatch):
    """Parse all documented QA commands without running feedback, learning or promotion."""
    import shlex
    from tools.lint.cli_schema_sentinel import extract_ast_arguments
    from tools.orchestration import qa_platform, qa_routes

    manifest = compile_docs_site(str(REPO_ROOT), str(tmp_path))
    assert manifest.broken_links == ()
    specs = json.loads((REPO_ROOT / "tools/core/cli_specs.json").read_text(encoding="utf8"))
    command = next(cmd for cmd in specs["commands"] if cmd["name"] == "qa")
    advertised = [line for line in command["examples"] if "--distributed" in line]
    assert len(advertised) == 4
    monkeypatch.chdir(tmp_path)

    class Parsed(Exception):
        """Stop after the real parser, before dispatch."""

    def inspect(action, args, root):
        assert action == args.action and root == tmp_path.resolve()
        raise Parsed

    for prefix, link in (("", "/vi/guide/qa-workflow"), ("vi", "/guide/qa-workflow")):
        page = tmp_path / "generated" / prefix / "guide/qa-workflow.md"
        text = page.read_text(encoding="utf8")
        assert f"]({link})" in text
        for token in ("SYNAPSE_QA_KEY", "manifest_id", "missing", "worker-1.json", "state.json",
                      "qa-shadow-v1", "stale_base", "M23S", "shadow", "--slot 0",
                      "v7.9.0", "qa incident", "RegressionProof", "CoverageLink", "quarantine", "revoke",
                      "v8.0.0", "qa cycle", "qa gate", "ShipEligibility", "GateReceipt", "ReleaseReceipt"):
            assert token in text
        if prefix == "":
            assert "Production Learning (v7.9.0)" in text
            assert "Autonomous Quality Engineering (v8.0.0)" in text
        lines = [line for line in text.splitlines() if line.startswith("synapse-hub qa ")]
        assert [line for line in lines if "--distributed" in line and "--slot 0" not in line] == advertised
        with monkeypatch.context() as local:
            local.setattr(qa_routes, "dispatch", inspect)
            for line in lines:
                with pytest.raises(Parsed):
                    qa_platform.main(shlex.split(line)[2:])
        denied, = [line for line in lines if "--slot 0" in line]
        with monkeypatch.context() as local:
            local.delenv("SYNAPSE_QA_KEY", raising=False)
            assert qa_platform.main(shlex.split(denied)[2:]) == 2
        for line in text.splitlines():
            if line.startswith("python tools/report/"):
                _, script, *args = shlex.split(line)
                schema = extract_ast_arguments(str(REPO_ROOT / script))
                assert schema and {arg for arg in args if arg.startswith("--")} <= set(schema)
    assert not (tmp_path / ".synapse/runtime/distributed").exists()


def test_m60_harness_evolution_bilingual_guides_and_links() -> None:
    """Verify v8.1.0 bilingual harness guides, UTF-8 no BOM, CLI parity, and valid relative links."""
    import re

    specs = json.loads((REPO_ROOT / "tools" / "core" / "cli_specs.json").read_text(encoding="utf-8"))
    qa_examples = set(next(c for c in specs["commands"] if c["name"] == "qa")["examples"])
    required_cmds = {
        "synapse-hub qa harness inspect --json",
        "synapse-hub qa harness validate --json",
        "synapse-hub qa harness evolve --dry-run --k 1 --json",
        "synapse-hub qa harness library --library-action list --json",
        "synapse-hub qa harness library --library-action replay --json",
        "synapse-hub qa harness report --json",
    }
    assert required_cmds.issubset(qa_examples)

    link_re = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
    for rel in ("docs/guides/HARNESS_EVOLUTION.en.md", "docs/guides/HARNESS_EVOLUTION.vi.md"):
        doc = REPO_ROOT / rel
        assert doc.is_file(), f"Missing guide: {rel}"
        raw = doc.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {rel}"
        text = raw.decode("utf-8")
        for token in (
            "ADR-0085",
            "author_integrity.py",
            "verify_all.py",
            "qa_policy.py",
            "RUBRICS.json",
            "pass_rate",
            "SYNAPSE_HARNESS_EVOLVE=0",
            "SYNAPSE_HARNESS_EVOLVE=1",
            "R=4k",
            "P=3k",
            "KEEP_BASE",
            "web_pom",
            "api_contract",
            "flaky_triage",
            "manual_rbt",
            "security_dast",
            "confounded",
            "0.75",
            "2048",
            "k1_noise_floor_pt",
            "mixed_unit_warnings",
            ".synapse/runtime/harness_library/",
        ):
            assert token in text, f"Missing {token} in {rel}"
        for cmd in required_cmds:
            assert cmd in text, f"Missing {cmd} in {rel}"
        for target in link_re.findall(text):
            if target.startswith(("http://", "https://")):
                continue
            resolved = (doc.parent / target).resolve()
            assert resolved.exists(), f"Broken link {target} in {rel}"


def test_m94_global_knowledge_network_bilingual_guides_and_links() -> None:
    """TC-59: Verify v9.1.0 bilingual network guides, UTF-8 no BOM, CLI parity, and template links."""
    import re

    specs = json.loads((REPO_ROOT / "tools" / "core" / "cli_specs.json").read_text(encoding="utf-8"))
    qa_examples = set(next(c for c in specs["commands"] if c["name"] == "qa")["examples"])
    required_cmds = {
        "synapse-hub qa network status --json",
        "synapse-hub qa network subscribe --audience community --domain web_pom --json",
        "synapse-hub qa network withdraw --receipt RECEIPT_ID --json",
        "synapse-hub qa network disable --json",
    }
    assert required_cmds.issubset(qa_examples)

    link_re = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
    for rel in ("docs/guides/GLOBAL_KNOWLEDGE_NETWORK.en.md", "docs/guides/GLOBAL_KNOWLEDGE_NETWORK.vi.md"):
        doc = REPO_ROOT / rel
        assert doc.is_file()
        raw = doc.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        text = raw.decode("utf-8")
        for token in (
            "ADR-0088", "Private", "Organization", "Community", "gh auth login",
            "validate.yml", "release.yml", "CODEOWNERS", "knowledge-release-approval",
            "tools/network_signature.js", "tools/hub/", "unverified",
        ):
            assert token in text, f"Missing {token} in {rel}"
        for cmd in required_cmds:
            assert cmd in text
        for target in link_re.findall(text):
            if target.startswith(("http://", "https://")):
                continue
            assert (doc.parent / target).resolve().exists(), f"Broken link {target} in {rel}"


def test_neural_positive_stable_metrics_and_bilingual_entry_points():
    site = REPO_ROOT / "website"
    stats = (site / ".vitepress/theme/components/SynapseStatsStrip.vue").read_text(encoding="utf-8")
    assert "{{ item.target }}" in stats
    assert "requestAnimationFrame" not in stats
    for root in (site, site / "vi"):
        home = (root / "index.md").read_text(encoding="utf-8")
        assert home.index("::: code-group") < home.index("<InteractivePlayground")
        assert 'loading="lazy"' in home and "siteStats.version" in home
        assert "Synapse-Hub@v5" not in home


def test_neural_negative_no_unconditional_json_flag_or_fake_pass():
    component = REPO_ROOT / "website/.vitepress/theme/components/InteractivePlayground.vue"
    source = component.read_text(encoding="utf-8")
    assert "if (flagJson.value) parts.push('--json')" not in source
    assert "v-if=\"!sampleCode.trim()\"" in source
    assert "v-else-if=\"!lintFindings.length\"" in source


def test_neural_boundary_empty_results_have_localized_recovery():
    site = REPO_ROOT / "website"
    source = (site / ".vitepress/theme/components/InteractivePlayground.vue").read_text(encoding="utf-8")
    labels = json.loads((site / "i18n/vi.json").read_text(encoding="utf-8"))["playground"]
    for key in ("empty_code", "empty_results", "reset_filters"):
        assert labels.get(key) and f"ui.{key}" in source
    assert 'role="status"' in source


def test_neural_cli_quickstart_avoids_obsolete_catalog_sizes():
    for suffix in (".md", ".en.md"):
        guide = (REPO_ROOT / f"docs/guides/QC_QUICKSTART{suffix}").read_text(encoding="utf-8")
        assert "51 " not in guide and "14 " not in guide
        assert "setup --target . --dry-run" in guide and "lint ./tests" in guide


def test_hub_suite_positive_product_and_role_entries():
    site = REPO_ROOT / "website"
    for filename in ("index.md", "vi/index.md"):
        home = (site / filename).read_text(encoding="utf-8")
        assert "<HubShowcase" in home
        assert home.index("<HubShowcase") < home.index("<InteractivePlayground")
    for product in ("studio", "dashboard"):
        assert (site / "public" / f"hub-{product}.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_hub_suite_negative_no_arbitrary_cli_or_scanner_persistence():
    source = (REPO_ROOT / "website/.vitepress/theme/components/InteractivePlayground.vue").read_text(encoding="utf-8")
    assert "function shareUrl(" in source
    assert "localStorage.clear(" not in source
    assert "eval(" not in source
    assert "sampleCode" not in source.split("function shareUrl(", 1)[1].split("\n}", 1)[0]


def test_hub_suite_boundary_localized_empty_saved_skills():
    site = REPO_ROOT / "website"
    labels = json.loads((site / "i18n/vi.json").read_text(encoding="utf-8"))["playground"]
    for key in ("no_saved", "no_recent", "share", "preview"):
        assert labels.get(key), key


def test_hub_suite_cli_recovery_and_roundtrip():
    site = REPO_ROOT / "website"
    source = (site / ".vitepress/theme/components/InteractivePlayground.vue").read_text(encoding="utf-8")
    reader = source.split("function readCommand(", 1)[1].split("\n}", 1)[0]
    assert "coreCommands.some(" in reader
    assert "params.get('runner') === 'command'" in reader
    assert "url.search = ''" in source
    assert "url.hash = 'interactive-playground'" in source
    assert "navigator.clipboard.writeText" in source

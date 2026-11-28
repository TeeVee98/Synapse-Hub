#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario Battery for Context-Aware Skill & TOOL_CATALOG Domain Auto-Routing."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_context_domain_routing_positive() -> None:
    """Positive: Detects Playwright, API/OpenAPI, Security/Auth, Perf/k6, and Manual BRD domains."""
    from tools.core.skill_router import load_tool_catalog, resolve_context_skills_and_tools

    catalog = load_tool_catalog(str(REPO_ROOT))
    assert isinstance(catalog.get("tools"), list)
    assert len(catalog["tools"]) >= 50

    pw_res = resolve_context_skills_and_tools(
        task="Refactor login page locators",
        target_files=["tests/e2e/login.spec.ts", "pages/LoginPage.ts"],
        diff_text="+ import { test, expect } from '@playwright/test';\n+ await page.locator('#submit').click();",
        repo_root=str(REPO_ROOT),
    )
    assert "01-web-automation" in pw_res["matched_domains"]
    assert any(s["id"] == "clean-pom-crafter" for s in pw_res["recommended_skills"])
    assert any("infer_linter.py" in t["file"] for t in pw_res["recommended_tools"])

    api_res = resolve_context_skills_and_tools(
        task="Validate OpenAPI v3 checkout endpoints",
        target_files=["openapi/checkout.yaml", "tests/api/test_orders.py"],
        diff_text="+ paths:\n+   /api/v1/orders:",
        repo_root=str(REPO_ROOT),
    )
    assert "03-api-and-contracts" in api_res["matched_domains"]
    assert any("api_drift_sentinel.py" in t["file"] for t in api_res["recommended_tools"])

    sec_res = resolve_context_skills_and_tools(
        task="Harden JWT RBAC authorization check",
        target_files=["src/auth/jwt_guard.py"],
        diff_text="+ def enforce_rbac(token):\n+     pass",
        repo_root=str(REPO_ROOT),
    )
    assert "05-security-and-compliance" in sec_res["matched_domains"]
    assert any("asvs_auditor.py" in t["file"] for t in sec_res["recommended_tools"])

    perf_res = resolve_context_skills_and_tools(
        task="Add k6 load test SLA check",
        target_files=["tests/perf/checkout_load.js"],
        diff_text="+ import http from 'k6/http';",
        repo_root=str(REPO_ROOT),
    )
    assert "04-performance-and-load" in perf_res["matched_domains"]
    assert any("benchmark_perf_runner.py" in t["file"] for t in perf_res["recommended_tools"])

    man_res = resolve_context_skills_and_tools(
        task="Review manual regression test workbook",
        target_files=["docs/checkout_brd.md", "docs/checkout_cases.xlsx"],
        diff_text="+ AC-01: User submits valid email",
        repo_root=str(REPO_ROOT),
    )
    assert "02-test-design" in man_res["matched_domains"]
    assert any(s["id"] == "rbt-manual-testing" for s in man_res["recommended_skills"])


def test_context_domain_routing_negative_plain_repo() -> None:
    """Negative: Generic non-domain files return empty recommendations without noise/bloat."""
    from tools.core.skill_router import resolve_context_skills_and_tools

    plain_res = resolve_context_skills_and_tools(
        task="Fix rounding bug in tax calculator",
        target_files=["src/calculator.py", "tests/test_calculator.py"],
        diff_text="+ def round_cents(value: float) -> float:\n+     return round(value, 2)",
        repo_root=str(REPO_ROOT),
    )
    assert plain_res["matched_domains"] == []
    assert plain_res["recommended_skills"] == []
    assert plain_res["recommended_tools"] == []


def test_context_domain_routing_boundary_caps_and_missing_root(tmp_path: Path) -> None:
    """Boundary: Strict max_skills/max_tools caps hold even when multi-domain inputs collide."""
    from tools.core.skill_router import load_tool_catalog, resolve_context_skills_and_tools

    empty_cat = load_tool_catalog(str(tmp_path))
    assert empty_cat == {"tools": []}

    bad_cat_dir = tmp_path / "bad_cat"
    (bad_cat_dir / "tools").mkdir(parents=True)
    (bad_cat_dir / "tools" / "TOOL_CATALOG.json").write_text('{"tools": "not_a_list"}', encoding="utf-8")
    assert load_tool_catalog(str(bad_cat_dir)) == {"tools": []}
    (bad_cat_dir / "skills_index.json").write_text('{"skills": ["bad_entry", {}]}', encoding="utf-8")
    (bad_cat_dir / "tools" / "TOOL_CATALOG.json").write_text('{"tools": ["bad_tool", {}]}', encoding="utf-8")
    malformed_res = resolve_context_skills_and_tools(
        task="Audit OWASP ASVS security",
        target_files=[],
        diff_text="",
        repo_root=str(bad_cat_dir),
    )
    assert "05-security-and-compliance" in malformed_res["matched_domains"]
    assert malformed_res["recommended_skills"] == []
    assert malformed_res["recommended_tools"] == []

    task_only = resolve_context_skills_and_tools(
        task="Audit OWASP ASVS controls",
        target_files=None,
        diff_text="",
        repo_root=str(REPO_ROOT),
    )
    assert "05-security-and-compliance" in task_only["matched_domains"]

    file_only = resolve_context_skills_and_tools(
        task="",
        target_files=["tests/e2e/login.spec.ts"],
        diff_text="",
        repo_root=str(REPO_ROOT),
    )
    assert "01-web-automation" in file_only["matched_domains"]

    zero_cap = resolve_context_skills_and_tools(
        task="Audit OWASP ASVS",
        target_files=["src/auth/jwt_guard.py"],
        max_skills=0,
        max_tools=0,
        repo_root=str(REPO_ROOT),
    )
    assert zero_cap["recommended_skills"] == []
    assert zero_cap["recommended_tools"] == []

    capped = resolve_context_skills_and_tools(
        task="Audit playwright api security perf manual flow",
        target_files=[
            "tests/e2e/app.spec.ts",
            "openapi/spec.yaml",
            "src/auth/oauth_guard.py",
            "tests/perf/load.jmx",
            "docs/suite.xlsx",
        ],
        max_skills=2,
        max_tools=2,
        repo_root=str(REPO_ROOT),
    )
    assert len(capped["recommended_skills"]) <= 2
    assert len(capped["recommended_tools"]) <= 2

    empty_res = resolve_context_skills_and_tools(task="", target_files=[], diff_text="", repo_root=str(tmp_path))
    assert empty_res["matched_domains"] == []
    assert empty_res["recommended_skills"] == []
    assert empty_res["recommended_tools"] == []


def test_context_domain_routing_diff_only_signal_and_paths_exist() -> None:
    """Resilience & Integration: Diff-only domain signals work and every suggested path exists on disk."""
    from tools.core.skill_router import resolve_context_skills_and_tools

    diff_only = resolve_context_skills_and_tools(
        task="Update UI helper",
        target_files=["src/helper.ts"],
        diff_text="+ import { expect } from '@playwright/test';\n+ await page.getByRole('button').click();",
        repo_root=str(REPO_ROOT),
    )
    assert "01-web-automation" in diff_only["matched_domains"]
    for s in diff_only["recommended_skills"]:
        assert (REPO_ROOT / s["path"]).is_file(), f"Missing SKILL.md: {s['path']}"
    for t in diff_only["recommended_tools"]:
        assert (REPO_ROOT / t["file"]).is_file(), f"Missing tool file: {t['file']}"


def test_m11_section4_balanced_domain_routing_and_false_positive_guards() -> None:
    """M11: Multi-domain balance, flaky pytest triage, doc/xlsx/scripts non-triggers, slash priority, and catalog validity."""
    from tools.core.skill_router import (
        evaluate_skill_first_trigger,
        load_skills_index,
        load_tool_catalog,
        resolve_context_skills_and_tools,
    )

    valid_skill_ids = {s["id"] for s in load_skills_index(str(REPO_ROOT)).get("skills", []) if isinstance(s, dict)}
    valid_tool_files = {t["file"] for t in load_tool_catalog(str(REPO_ROOT)).get("tools", []) if isinstance(t, dict)}

    # 1. Web + JWT multi-domain diff retains auth skill and security representation within 3/3 caps
    mixed = resolve_context_skills_and_tools(
        task="Harden session JWT validation and Playwright login page test",
        target_files=["tests/e2e/login.spec.ts", "src/auth/session.py"],
        diff_text="+ import { expect } from '@playwright/test';\n+ jwt.decode(token, verify=True)",
        repo_root=str(REPO_ROOT),
    )
    assert "01-web-automation" in mixed["matched_domains"]
    assert "05-security-and-compliance" in mixed["matched_domains"]
    skill_ids = [s["id"] for s in mixed["recommended_skills"]]
    assert len(skill_ids) <= 3
    assert "auth-session-and-cookie-manager" in skill_ids, skill_ids
    assert any(s["domain"] == "01-web-automation" for s in mixed["recommended_skills"]), mixed["recommended_skills"]
    assert any(
        s["domain"] == "05-security-and-compliance" or s["id"] == "auth-session-and-cookie-manager"
        for s in mixed["recommended_skills"]
    )
    assert len(mixed["recommended_tools"]) <= 3
    assert any("tools/security/" in t["file"] for t in mixed["recommended_tools"]), mixed["recommended_tools"]
    for s in mixed["recommended_skills"]:
        assert s["id"] in valid_skill_ids
    for t in mixed["recommended_tools"]:
        assert t["file"] in valid_tool_files

    # 2. Flaky pytest failure routes to triage/healing domain and tools
    flaky_ctx = resolve_context_skills_and_tools(
        task="Triage flaky pytest checkout failure",
        target_files=["tests/test_checkout.py"],
        diff_text="+ FAILED tests/test_checkout.py::test_pay - intermittent timeout",
        repo_root=str(REPO_ROOT),
    )
    assert "06-healing-and-resilience" in flaky_ctx["matched_domains"], flaky_ctx
    assert any(
        s["id"] in ("flaky-test-sentinel-and-quarantine", "systematic-debugging", "failure-autopsy-and-healing")
        for s in flaky_ctx["recommended_skills"]
    ), flaky_ctx["recommended_skills"]
    assert any(
        t["file"] in ("tools/report/pinpoint_failure.py", "tools/lint/flaky_detector.py")
        for t in flaky_ctx["recommended_tools"]
    ), flaky_ctx["recommended_tools"]

    flaky_trigger = evaluate_skill_first_trigger(
        prompt="Triage flaky pytest checkout failure",
        target_files=["tests/test_checkout.py"],
        repo_root=str(REPO_ROOT),
    )
    assert flaky_trigger["is_triggered"] is True
    assert flaky_trigger["recommended_skill"] in (
        "flaky-test-sentinel-and-quarantine",
        "systematic-debugging",
        "failure-autopsy-and-healing",
    ), flaky_trigger

    # 3. Negative false-positive guards: user manual, budget.xlsx, scripts/license.py, README typo
    for prompt, files in (
        ("update the user manual", []),
        ("update the user manual", ["docs/user_manual.md"]),
        ("Update Q4 budget workbook", ["docs/budget.xlsx"]),
        ("Fix header in scripts/license.py", ["scripts/license.py"]),
        ("Fix typo in README", ["README.md"]),
    ):
        trig = evaluate_skill_first_trigger(prompt=prompt, target_files=files, repo_root=str(REPO_ROOT))
        assert trig["is_triggered"] is False, (prompt, files, trig)
        ctx = resolve_context_skills_and_tools(task=prompt, target_files=files, repo_root=str(REPO_ROOT))
        assert ctx["matched_domains"] == [], (prompt, files, ctx)
        assert ctx["recommended_skills"] == [], (prompt, files, ctx)
        assert ctx["recommended_tools"] == [], (prompt, files, ctx)

    # Contrast: BRD .xlsx with REQ-123 triggers test design / RBT manual testing
    brd_ctx = resolve_context_skills_and_tools(
        task="Audit BRD login workbook",
        target_files=["docs/login_brd.xlsx"],
        diff_text="REQ-123: User signs in with valid email",
        repo_root=str(REPO_ROOT),
    )
    assert "02-test-design" in brd_ctx["matched_domains"]
    assert any(s["id"] == "rbt-manual-testing" for s in brd_ctx["recommended_skills"])

    # 4. Explicit slash commands retain priority over domain candidates
    slash_manual = evaluate_skill_first_trigger(
        prompt="/manual Audit REQ-123 workbook",
        target_files=["docs/login_brd.xlsx"],
        repo_root=str(REPO_ROOT),
    )
    assert slash_manual["is_triggered"] is True
    assert slash_manual["recommended_skill"] == "manual"

    slash_rbt = evaluate_skill_first_trigger(
        prompt="/rbt-manual-testing Audit REQ-123 workbook",
        target_files=["docs/login_brd.xlsx"],
        repo_root=str(REPO_ROOT),
    )
    assert slash_rbt["is_triggered"] is True
    assert slash_rbt["recommended_skill"] == "rbt-manual-testing"


#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario Battery for Context-Aware Skill & TOOL_CATALOG Domain Auto-Routing."""

from __future__ import annotations

from pathlib import Path
from tests.helpers.cli_harness import run_cli_inprocess

REPO_ROOT = Path(__file__).resolve().parents[2]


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


def test_wave2_m4_fileless_vs_file_present_fusion_positive() -> None:
    """Positive (M4): Bilingual utterance fusion keeps file-present routing aligned with specific VI intent."""
    from tools.core.skill_router import evaluate_skill_first_trigger, get_utterance_router_index

    idx = get_utterance_router_index()
    # raw_query parameter enables dual-leg bilingual scoring without diluting VI utterances
    raw_vi = "Tách locator khỏi file spec thành Page Class dùng chung cho Playwright"
    bilingual_hits = idx.match_routes(
        f"{raw_vi} pom page locator playwright",
        top_k=5,
        raw_query=raw_vi,
    )
    assert bilingual_hits
    assert bilingual_hits[0].skill_id == "clean-pom-crafter"

    # File-less vs domain-matched target_files parity across distinct sibling skills
    parity_cases = (
        (
            "Mở trình duyệt đang chạy và kiểm tra trực tiếp locator Playwright cho nút lưu",
            ["tests/e2e/checkout.spec.ts"],
            "playwright-live-interaction",
        ),
        (
            "Đo chỉ số LCP và INP trên trang thanh toán khi giả lập mạng chậm 3G",
            ["tests/perf/checkout_perf.js"],
            "web-vitals-and-performance-profiler",
        ),
        (
            "Khởi tạo dữ liệu thử nghiệm PostgreSQL, kiểm tra trạng thái bản ghi rồi rollback sau test",
            ["tests/data/seed_orders.py"],
            "db-state-verifier-and-seeder",
        ),
        (
            "Cách ly các bài test flaky trên CI và đặt tiêu chí tốt nghiệp đưa lại regression",
            ["tests/resilience/test_ci_stability.py"],
            "flaky-test-sentinel-and-quarantine",
        ),
        (
            "Viết Jenkinsfile chạy song song bộ test Katalon rồi dọn workspace sau build",
            ["jenkins/Jenkinsfile.groovy"],
            "ci-cd-pipeline-templates",
        ),
    )
    for prompt_text, target_files, expected_skill in parity_cases:
        res_fileless = evaluate_skill_first_trigger(
            prompt=prompt_text, target_files=[], repo_root=str(REPO_ROOT)
        )
        res_with_files = evaluate_skill_first_trigger(
            prompt=prompt_text, target_files=target_files, repo_root=str(REPO_ROOT)
        )
        assert res_fileless["recommended_skill"] == expected_skill, (prompt_text, res_fileless)
        assert res_with_files["recommended_skill"] == expected_skill, (
            f"File-present drifted: expected {expected_skill}, got {res_with_files['recommended_skill']} for {prompt_text}"
        )


def test_wave2_m4_fileless_vs_file_present_negative_exemptions() -> None:
    """Negative (M4): Out-of-domain files and conceptual VI inquiries stay exempt; explicit slash beats files."""
    from tools.core.skill_router import evaluate_skill_first_trigger

    out_of_scope = evaluate_skill_first_trigger(
        prompt="Cập nhật ghi chú phát hành trong tài liệu",
        target_files=["CHANGELOG.md"],
        repo_root=str(REPO_ROOT),
    )
    assert out_of_scope["is_triggered"] is False
    assert out_of_scope["recommended_skill"] is None

    inq_with_file = evaluate_skill_first_trigger(
        prompt="Clean POM là gì?",
        target_files=["pages/LoginPage.ts"],
        repo_root=str(REPO_ROOT),
    )
    assert inq_with_file["intent"] == "INQUIRY"
    assert inq_with_file["is_triggered"] is False

    slash_over_file = evaluate_skill_first_trigger(
        prompt="/ship Đóng công việc và thu dọn worktree",
        target_files=["pages/LoginPage.ts"],
        repo_root=str(REPO_ROOT),
    )
    assert slash_over_file["is_triggered"] is True
    assert slash_over_file["recommended_skill"] == "ship"


def test_wave2_m4_fileless_vs_file_present_boundary_and_cli() -> None:
    """Boundary & CLI (M4): Empty raw_query stays safe and CLI --files --json preserves domain-aligned skill."""
    import json
    import sys
    from tools.core.skill_router import get_utterance_router_index

    idx = get_utterance_router_index()
    assert idx.match_routes("", raw_query="") == []
    assert idx.match_routes("   ", raw_query=None) == []

    script = REPO_ROOT / "tools" / "core" / "skill_router.py"
    proc = run_cli_inprocess(
        [
            sys.executable,
            str(script),
            "--prompt",
            "Đo chỉ số LCP và INP trên trang thanh toán khi giả lập mạng chậm 3G",
            "--files",
            "tests/perf/checkout_perf.js",
            "--json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["is_triggered"] is True
    assert data["recommended_skill"] == "web-vitals-and-performance-profiler"


def test_wave2_m4_mutation_hardening_dual_leg_intent_and_file_ranker() -> None:
    """Mutation-hardening (M4): Exercises dual-leg fallback, inquiry non-diagnostic guard, and _rank_file_matched_candidates."""
    from unittest.mock import patch
    from tools.core.skill_router import (
        BoundedRouteMatchDTO,
        _rank_file_matched_candidates,
        classify_intent,
        get_utterance_router_index,
    )

    idx = get_utterance_router_index()
    # 1. Dual-leg fallback when canonical query matches nothing but raw_query matches a VI utterance
    raw_only = idx.match_routes(
        "zzzz_unmatched_token_xyz",
        top_k=5,
        raw_query="Tách locator ra khỏi file spec thành Page Class dùng chung cho Playwright",
    )
    assert raw_only and raw_only[0].skill_id == "clean-pom-crafter"

    # When raw_query is None or identical to query, _score_query_docs runs exactly once
    with patch.object(idx, "_score_query_docs", wraps=idx._score_query_docs) as spy:
        idx.match_routes("Playwright", raw_query=None)
        assert spy.call_count == 1
        idx.match_routes("Playwright", raw_query="Playwright")
        assert spy.call_count == 2

    # 2. Non-conceptual read-only inquiry verbs without diagnostic verbs stay INQUIRY
    assert classify_intent("Show me the files in this folder") == "INQUIRY"
    assert classify_intent("List all available test suites") == "INQUIRY"

    # classify_intent uses canonical_nfc_text and passes restore_diacritics=False
    class _FakeAnalysis:
        canonical_nfc_text = "viết test mới"

    with patch("tools.core.skill_router.canonicalize_vietnamese_orthography", return_value=_FakeAnalysis()) as mock_can:
        assert classify_intent("noop placeholder") == "ACTION"
        assert mock_can.call_args.kwargs.get("restore_diacritics") is False

    # 3. _rank_file_matched_candidates boundary math for rm=None, sub-threshold rm, and qualified rm
    skill_a = {"id": "alpha-skill", "domain": "01-web-automation", "stack_triggers": [], "summary": ""}
    skill_b = {"id": "beta-skill", "domain": "01-web-automation", "stack_triggers": [], "summary": ""}
    skill_c = {"id": "gamma-skill", "domain": "01-web-automation", "stack_triggers": [], "summary": ""}

    rm_low = BoundedRouteMatchDTO("beta-skill", "01-web-automation", 0.10, 0.30, ("low",))
    rm_high = BoundedRouteMatchDTO("gamma-skill", "01-web-automation", 0.25, 0.70, ("high",))

    ranked_none, score_none, conf_none, utts_none = _rank_file_matched_candidates([skill_a], set(), set(), {})
    assert ranked_none[0]["id"] == "alpha-skill"
    assert score_none == 0.0
    assert conf_none == 0.0
    assert utts_none == []

    ranked_low, score_low, conf_low, _ = _rank_file_matched_candidates(
        [skill_a, skill_b], set(), set(), {"beta-skill": rm_low}
    )
    assert ranked_low[0]["id"] == "beta-skill"
    assert score_low == round(0.30 * 3.0, 4)
    assert conf_low == 0.30

    ranked_high, score_high, conf_high, utts_high = _rank_file_matched_candidates(
        [skill_a, skill_b, skill_c], set(), set(), {"beta-skill": rm_low, "gamma-skill": rm_high}
    )
    assert ranked_high[0]["id"] == "gamma-skill"
    assert score_high == round(0.70 * 10.0, 4)
    assert conf_high == 0.70
    assert utts_high == ["high"]




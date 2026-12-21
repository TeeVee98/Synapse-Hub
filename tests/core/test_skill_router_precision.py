#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Consolidated precision, audit contract, and paraphrase routing tests for skill_router."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from itertools import product
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch
import pytest
from tools.core.skill_router import (
    SkillRouteVerdictDTO,
    _detect_meta_workflow_skill,
    classify_intent,
    evaluate_skill_first_trigger,
    load_agent_local_skills,
)
from tools.core import skill_router
from tests.helpers.cli_harness import run_cli_inprocess
from tools.core.skill_router import classify_intent_stateless  # noqa: E402
from tools.core.skill_utterances_registry import SKILL_ROUTE_SPECS  # noqa: E402


# === Consolidated from tests/core/test_skill_router_precision.py ===

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)



# ==============================================================================
# 1. POSITIVE SCENARIOS
# ==============================================================================


def test_vietnamese_save_locator_inspection_routes_to_live_probe():
    prompts = (
        "kiểm tra locator nút Lưu",
        "Mở trình duyệt đang chạy và kiểm tra trực tiếp locator Playwright của nút lưu.",
    )
    for prompt, files in product(prompts, ([], ["pages/OrderPage.ts"])):
        result = evaluate_skill_first_trigger(prompt, target_files=files)
        assert result["is_triggered"], prompt
        assert result["recommended_skill"] == "playwright-live-interaction", prompt
    assert classify_intent(prompts[0]) == "DIAGNOSTIC"


def test_vietnamese_save_locator_repair_routes_to_healing():
    prompts = (
        "sửa locator nút Lưu",
        "Locator nút Lưu bị hỏng sau khi đổi giao diện. Sửa locator trong Page Class.",
    )
    for prompt, files in product(prompts, ([], ["pages/OrderPage.ts"])):
        result = evaluate_skill_first_trigger(prompt, target_files=files)
        assert result["is_triggered"], prompt
        assert result["intent"] == "ACTION", prompt
        assert result["recommended_skill"] == "failure-autopsy-and-healing", prompt


def test_turn1_and_slash_skill_routing_positive():
    """Positive (TC-02): Turn-1 file-less routing and /slash meta-skill resolution select exact SKILL.md."""
    # 1. Turn-1 file-less OpenAPI generation (no target_files passed!)
    res_api = evaluate_skill_first_trigger(
        prompt="Generate boundary API test matrix from OpenAPI spec",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert res_api["intent"] == "ACTION"
    assert res_api["is_triggered"] is True
    assert res_api["is_exempt"] is False
    assert res_api["recommended_skill"] == "api-spec-to-e2e-matrix"
    assert res_api["skill_md_path"] == "skills/03-api-and-contracts/api-spec-to-e2e-matrix/SKILL.md"
    assert os.path.isfile(os.path.join(REPO_ROOT, res_api["skill_md_path"]))
    assert res_api.get("score", 0) >= 4

    # 2. Expanded action verbs: design, mock, heal, transpile, export
    for verb_prompt, expected_skill in (
        ("Mock HTTP network routes and inject 503 chaos faults", "api-network-mocking-interception"),
        ("Heal broken Playwright locator using semantic AOM diffing", "failure-autopsy-and-healing"),
        ("Design risk-based manual testing matrix and Excel export", "rbt-manual-testing"),
    ):
        r = evaluate_skill_first_trigger(prompt=verb_prompt, target_files=[], repo_root=REPO_ROOT)
        assert r["intent"] == "ACTION", f"Expected ACTION for: {verb_prompt}"
        assert r["is_triggered"] is True
        assert r["recommended_skill"] == expected_skill
        assert r["skill_md_path"] and os.path.isfile(os.path.join(REPO_ROOT, r["skill_md_path"]))

    # Verify classify_intent recognizes transpile and export as ACTION
    assert classify_intent("Transpile Selenium Java tests to Playwright TypeScript") == "ACTION"
    assert classify_intent("Export test report matrix to Excel workbook") == "ACTION"

    # 3. .agent/skills slash commands (/super-plan, /solo)
    res_plan = evaluate_skill_first_trigger(
        prompt="/super-plan Design distributed payment lock architecture",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert res_plan["is_triggered"] is True
    assert res_plan["recommended_skill"] == "super-plan"
    assert res_plan["skill_md_path"] == ".agent/skills/super-plan/SKILL.md"

    res_solo = evaluate_skill_first_trigger(
        prompt="/solo Execute implementation_plan.md milestones sequentially",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert res_solo["is_triggered"] is True
    assert res_solo["recommended_skill"] == "solo"
    assert res_solo["skill_md_path"] == ".agent/skills/solo/SKILL.md"

    # 4. Vietnamese Turn-1 file-less routing (both accented and unaccented) via bilingual normalizer
    for vi_api_prompt in (
        "Tạo ma trận kiểm thử API biên từ đặc tả OpenAPI",
        "Tao ma tran kiem thu api tu dac ta OpenAPI",
    ):
        res_vi = evaluate_skill_first_trigger(
            prompt=vi_api_prompt,
            target_files=[],
            repo_root=REPO_ROOT,
        )
        assert res_vi["intent"] == "ACTION", vi_api_prompt
        assert res_vi["is_triggered"] is True, vi_api_prompt
        assert res_vi["recommended_skill"] == "api-spec-to-e2e-matrix", vi_api_prompt


# ==============================================================================
# 2. NEGATIVE SCENARIOS
# ==============================================================================


def test_negative_exemptions_and_low_confidence_abstention():
    """Negative (TC-03): Pure INQUIRY, --micro-fix, and out-of-scope files remain exempt."""
    # 1. Pure conceptual inquiry
    inq = evaluate_skill_first_trigger(
        prompt="How does Clean POM work?",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert inq["intent"] == "INQUIRY"
    assert inq["is_triggered"] is False
    assert inq["is_exempt"] is True
    assert inq["recommended_skill"] is None
    assert inq["ambiguous_context"] is False
    assert inq["context_conflicts"] == []

    # 1b. Underspecified colloquial INQUIRY exemption keeps ambiguous_context=False
    vague_inq = evaluate_skill_first_trigger(
        prompt="Nó cứ giật giật khó chịu quá",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert vague_inq["needs_clarification"] is True
    assert vague_inq["ambiguous_context"] is False
    assert vague_inq["context_conflicts"] == []

    # 2. Single-line micro-fix exemption
    micro = evaluate_skill_first_trigger(
        prompt="Fix typo in constant name",
        target_files=["tests/e2e/pages/login_page.py"],
        is_single_line_hotfix=True,
        repo_root=REPO_ROOT,
    )
    assert micro["is_triggered"] is False
    assert micro["is_exempt"] is True
    assert micro["ambiguous_context"] is False
    assert micro["context_conflicts"] == []

    # 3. Touched files outside managed skill domains
    outside = evaluate_skill_first_trigger(
        prompt="Update README changelog notes",
        target_files=["CHANGELOG.md"],
        repo_root=REPO_ROOT,
    )
    assert outside["is_triggered"] is False
    assert outside["is_exempt"] is True
    assert outside["ambiguous_context"] is False
    assert outside["context_conflicts"] == []

    # 4. Generic file-less non-skill action does not force an unrelated recommended_skill
    generic = evaluate_skill_first_trigger(
        prompt="Update copyright year in footer banner",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert generic["recommended_skill"] is None
    assert generic["is_triggered"] is False


# ==============================================================================
# 3. BOUNDARY SCENARIOS
# ==============================================================================


def test_boundary_empty_unicode_and_unknown_slash_command():
    """Boundary: Empty, whitespace, emoji-only, and unknown /slash commands never crash."""
    for sample in ("", "   ", "🎯🔥", "/nonexistent-imaginary-skill do nothing"):
        res = evaluate_skill_first_trigger(prompt=sample, target_files=[], repo_root=REPO_ROOT)
        assert isinstance(res, dict)
        assert "is_triggered" in res
        assert "recommended_skill" in res


# ==============================================================================
# 4. CLI & RESILIENCE SCENARIOS
# ==============================================================================


def test_cli_skill_router_json_output_turn1():
    """CLI: Running tools/core/skill_router.py --prompt ... --json returns exit 0 and Turn-1 recommendation."""
    script = os.path.join(REPO_ROOT, "tools", "core", "skill_router.py")
    proc = run_cli_inprocess(
        [
            sys.executable,
            script,
            "--prompt",
            "Generate boundary API test matrix from OpenAPI spec",
            "--json",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=15,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["intent"] == "ACTION"
    assert data["is_triggered"] is True
    assert data["recommended_skill"] == "api-spec-to-e2e-matrix"
    assert data["skill_md_path"] == "skills/03-api-and-contracts/api-spec-to-e2e-matrix/SKILL.md"


def test_clarification_gate_on_vague_vietnamese_vs_exemptions():
    """Positive/Negative/Boundary/CLI: Arbitrary vague Vietnamese triggers needs_clarification; exemptions do not."""
    # Positive: Diverse vague Vietnamese phrasings (even without explicit verbs from ACTION_PATTERNS)
    vague_prompts = [
        "Làm lại giùm chỗ xử lý hôm qua cho mượt hơn đi",
        "Chỉnh giúp phần giỏ hàng bị đơ với",
        "Nó cứ giật giật khó chịu quá",
        "Đoạn tính tiền hôm trước chạy sai kết quả rồi",
        "No cu giat giat kho chiu qua",
        "Chinh giup cho nay duoc khong?",
        "Bạn sửa giúp chỗ này được không?",
    ]
    for prompt_text in vague_prompts:
        vague_res = evaluate_skill_first_trigger(
            prompt=prompt_text,
            target_files=[],
            repo_root=REPO_ROOT,
        )
        assert vague_res["is_triggered"] is False, prompt_text
        assert vague_res["recommended_skill"] is None, prompt_text
        assert vague_res["needs_clarification"] is True, prompt_text
        assert vague_res["clarification_reason"], prompt_text
        assert len(vague_res["clarifying_questions"]) >= 1, prompt_text

    # Negative 1: Explicit Vietnamese questions (accented & unaccented) remain INQUIRY and do NOT ask clarifying questions
    for q_prompt in (
        "Phần xử lý hôm qua là gì vậy?",
        "Chức năng này hoạt động sao?",
        "Clean POM la gi?",
        "Tai sao test bi cham?",
    ):
        inq_res = evaluate_skill_first_trigger(
            prompt=q_prompt,
            target_files=[],
            repo_root=REPO_ROOT,
        )
        assert inq_res["intent"] == "INQUIRY", q_prompt
        assert inq_res["needs_clarification"] is False, q_prompt

    # Negative 2: File-scoped prompt resolves domain directly without needing clarification
    scoped_res = evaluate_skill_first_trigger(
        prompt="Làm lại giùm chỗ xử lý hôm qua cho mượt hơn đi",
        target_files=["tests/e2e/pages/login_page.py"],
        repo_root=REPO_ROOT,
    )
    assert scoped_res["is_triggered"] is True
    assert scoped_res["needs_clarification"] is False

    # Boundary: Empty prompt does not trigger clarification
    empty_res = evaluate_skill_first_trigger(prompt="", target_files=[], repo_root=REPO_ROOT)
    assert empty_res["needs_clarification"] is False

    # CLI JSON contract includes needs_clarification
    script = os.path.join(REPO_ROOT, "tools", "core", "skill_router.py")
    proc = run_cli_inprocess(
        [
            sys.executable,
            script,
            "--prompt",
            "Làm lại giùm chỗ xử lý hôm qua cho mượt hơn đi",
            "--json",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=15,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    cli_data = json.loads(proc.stdout)
    assert cli_data["needs_clarification"] is True
    assert len(cli_data["clarifying_questions"]) >= 1


def test_meta_workflow_skill_dto_and_local_agent_skills(tmp_path: Path, capsys):
    """Mutation-hardening: Covers SkillRouteVerdictDTO, _detect_meta_workflow_skill, and load_agent_local_skills."""
    dto = SkillRouteVerdictDTO("ACTION", True, False, "solo", ".agent/skills/solo/SKILL.md")
    assert dto.score == 0.0
    assert dto.needs_clarification is False
    assert dto.calibrated_confidence == 0.0
    assert dto.matched_utterances == ()
    with pytest.raises((FrozenInstanceError, AttributeError)):
        dto.intent = "INQUIRY"  # type: ignore[misc]

    assert _detect_meta_workflow_skill(None, [], "INQUIRY", REPO_ROOT) is None  # type: ignore[arg-type]
    assert _detect_meta_workflow_skill("/solo run tests", [], "ACTION", REPO_ROOT)["id"] == "solo"
    assert _detect_meta_workflow_skill("/super-plan arch", [], "ACTION", REPO_ROOT)["id"] == "super-plan"
    assert _detect_meta_workflow_skill("Use solo_runner", [], "ACTION", REPO_ROOT)["id"] == "solo"
    assert _detect_meta_workflow_skill("Build execution dag", [], "ACTION", REPO_ROOT)["id"] == "super-plan"

    two_files = ["tools/design/a.py", "tools/design/b.py"]
    three_files = ["tools/design/a.py", "tools/design/b.py", "tools/design/c.py"]
    assert _detect_meta_workflow_skill("refactor", two_files, "ACTION", REPO_ROOT) is None
    assert _detect_meta_workflow_skill("explain", three_files, "INQUIRY", REPO_ROOT) is None
    assert _detect_meta_workflow_skill("refactor", three_files, "ACTION", REPO_ROOT)["id"] == "solo"

    agent_skills = tmp_path / ".agent" / "skills"
    (agent_skills / "solo").mkdir(parents=True)
    (agent_skills / "solo" / "SKILL.md").write_text("# override", encoding="utf-8")
    (agent_skills / "empty-dir").mkdir(parents=True)
    (agent_skills / "custom-flow").mkdir(parents=True)
    (agent_skills / "custom-flow" / "SKILL.md").write_text("# custom", encoding="utf-8")

    local = load_agent_local_skills(str(tmp_path))
    by_id = {s["id"]: s for s in local}
    assert "solo" in by_id and "Single-Agent" in by_id["solo"]["summary"]
    assert "custom-flow" in by_id
    assert "empty-dir" not in by_id

    (tmp_path / "skills_index.json").write_text(
        json.dumps({"skills": [{"id": "solo", "domain": "10-agent-orchestration", "path": "skills/solo/SKILL.md", "stack_triggers": ["solo"], "summary": "Indexed solo"}]}),
        encoding="utf-8",
    )
    res_custom = evaluate_skill_first_trigger("Run /custom-flow workflow", target_files=[], repo_root=str(tmp_path))
    assert res_custom["recommended_skill"] == "custom-flow"
    assert res_custom["skill_md_path"] == ".agent/skills/custom-flow/SKILL.md"
    res_indexed_solo = evaluate_skill_first_trigger("Run /solo workflow", target_files=[], repo_root=str(tmp_path))
    assert res_indexed_solo["skill_md_path"] == "skills/solo/SKILL.md"

    with patch("tools.core.skill_router.os.listdir", side_effect=OSError("perm denied")):
        load_agent_local_skills(str(tmp_path))
    assert "Unable to scan .agent/skills directory" in capsys.readouterr().err


def test_english_colloquial_and_vague_clarification_symmetry():
    """Symmetry: English polite requests classify accurately and vague English triggers clarification."""
    auth_check = evaluate_skill_first_trigger(
        prompt="Can you check why users keep getting logged out?",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert auth_check["intent"] == "DIAGNOSTIC"
    assert auth_check["is_triggered"] is True
    assert auth_check["recommended_skill"] == "auth-session-and-cookie-manager"
    assert auth_check["needs_clarification"] is False

    flaky_res = evaluate_skill_first_trigger(
        prompt="Investigate why tests pass sometimes and fail randomly",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert flaky_res["intent"] == "DIAGNOSTIC"
    assert flaky_res["is_triggered"] is True
    assert flaky_res["recommended_skill"] == "flaky-test-sentinel-and-quarantine"

    for vague_en in (
        "Redo that broken part from yesterday to make it smoother",
        "It keeps glitching and acting weird",
        "Could you fix that weird thing from earlier?",
    ):
        res = evaluate_skill_first_trigger(prompt=vague_en, target_files=[], repo_root=REPO_ROOT)
        assert res["is_triggered"] is False, vague_en
        assert res["recommended_skill"] is None, vague_en
        assert res["needs_clarification"] is True, vague_en
        assert len(res["clarifying_questions"]) >= 1, vague_en

    q_en = evaluate_skill_first_trigger(
        prompt="How does health check work?",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert q_en["intent"] == "INQUIRY"
    assert q_en["needs_clarification"] is False


def test_cross_domain_vietnamese_verbs_and_vague_english_polish():
    """M10: Single-word VI verbs (chuyển/đo), DB/File/CWV precision, and no-deictic vague English."""
    gherkin_res = evaluate_skill_first_trigger(
        prompt="Chuyển file feature Gherkin BDD thành ma trận kiểm thử",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert gherkin_res["intent"] == "ACTION"
    assert gherkin_res["is_triggered"] is True
    assert gherkin_res["recommended_skill"] == "gherkin-to-suite"

    cwv_res = evaluate_skill_first_trigger(
        prompt="Đo chỉ số hiệu năng Core Web Vitals LCP và CLS",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert cwv_res["intent"] == "DIAGNOSTIC"
    assert cwv_res["is_triggered"] is True
    assert cwv_res["recommended_skill"] == "web-vitals-and-performance-profiler"

    db_res = evaluate_skill_first_trigger(
        prompt="Kiểm tra dữ liệu database và dọn dẹp fixture sau khi test",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert db_res["recommended_skill"] == "db-state-verifier-and-seeder"

    file_res = evaluate_skill_first_trigger(
        prompt="Kiểm tra cấu trúc file Excel và CSV tải về",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert file_res["recommended_skill"] == "file-and-report-validator"

    vague_en = evaluate_skill_first_trigger(
        prompt="Make the whole thing faster and cleaner please",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert vague_en["intent"] == "ACTION"
    assert vague_en["needs_clarification"] is True
    assert vague_en["recommended_skill"] is None


def test_layer1_layer2_skill_router_homonym_and_ambiguous_context():
    """M11: App form validation does not hijack QA synthetic-data skill; close cross-domain ties flag ambiguous_context."""
    # 1. App registration form validation must NOT select synthetic-test-data-generator
    form_res = evaluate_skill_first_trigger(
        prompt="Sửa hàm kiểm tra dữ liệu đầu vào form đăng ký",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert form_res["recommended_skill"] is None
    assert form_res["is_triggered"] is False
    assert form_res["ambiguous_context"] is True
    assert "app_validation_vs_qa_data" in form_res["context_conflicts"]

    # 2. Unaccented vague UI cleanup triggers needs_clarification
    unacc_ui = evaluate_skill_first_trigger(
        prompt="Don dep giao dien cho sach se hon",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert unacc_ui["needs_clarification"] is True

    # 3. Clear single-domain prompt keeps ambiguous_context=False
    clear_res = evaluate_skill_first_trigger(
        prompt="Generate boundary API test matrix from OpenAPI spec",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert clear_res["recommended_skill"] == "api-spec-to-e2e-matrix"
    assert clear_res["ambiguous_context"] is False
    assert clear_res["context_conflicts"] == []

    # 4. Close cross-domain skill tie flags ambiguous_context and close_cross_domain_skill_tie
    tie_res = evaluate_skill_first_trigger(
        prompt="Check bdd mock",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert tie_res["is_triggered"] is True
    assert tie_res["ambiguous_context"] is True
    assert "close_cross_domain_skill_tie" in tie_res["context_conflicts"]

    # 5. Cross-domain score gap >= 2 or same-domain close tie stays unambiguous
    non_tie = evaluate_skill_first_trigger(
        prompt="Check mock tdd",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert non_tie["is_triggered"] is True
    assert non_tie["ambiguous_context"] is False
    assert non_tie["context_conflicts"] == []

    same_dom = evaluate_skill_first_trigger(
        prompt="Verify export csv synthetic schema report",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert same_dom["is_triggered"] is True
    assert same_dom["ambiguous_context"] is False
    assert same_dom["context_conflicts"] == []


# ==============================================================================
# 5. M4 (v2.2) — HYBRID CALIBRATED UTTERANCE ROUTING & BACKWARD-COMPAT JSON
# ==============================================================================


def test_positive_hybrid_natural_vietnamese_utterance_routing():
    """Positive (TC-05): Colloquial VI, unaccented/Telex prompts, and meta-skills route with calibrated confidence."""
    from tools.core import skill_router as mod

    assert hasattr(mod, "BoundedRouteMatchDTO")
    assert hasattr(mod, "get_utterance_router_index")
    sample_match = mod.BoundedRouteMatchDTO("solo", "10-agent-orchestration", 0.8, 0.9, ("run /solo",))
    with pytest.raises((FrozenInstanceError, AttributeError)):
        sample_match.calibrated_confidence = 0.0  # type: ignore[misc]

    # Natural colloquial Vietnamese prompts routed via hybrid bounded BM25 + utterance index
    natural_vi_cases = (
        (
            "Kiểm tra vì sao trang web tải chậm bị giật bố cục CLS và LCP quá cao",
            "web-vitals-and-performance-profiler",
        ),
        (
            "Giả lập phản hồi lỗi 500 cho truy vấn GraphQL khi test giao diện",
            "api-network-mocking-interception",
        ),
        (
            "Rà soát lỗi thiếu nhãn ARIA cho trình đọc màn hình và thứ tự phím Tab",
            "wcag-audit-patterns",
        ),
        (
            "kiem tra vi sao trang web tai cham bi giat bo cuc cls va lcp",
            "web-vitals-and-performance-profiler",
        ),
        (
            "ddawng nhaapj bi rot phien cookie het han",
            "auth-session-and-cookie-manager",
        ),
    )
    for prompt_text, expected_skill in natural_vi_cases:
        res = evaluate_skill_first_trigger(prompt=prompt_text, target_files=[], repo_root=REPO_ROOT)
        assert res["is_triggered"] is True, prompt_text
        assert res["recommended_skill"] == expected_skill, f"{prompt_text} -> {res['recommended_skill']}"
        assert 0.35 <= res["calibrated_confidence"] <= 1.0, prompt_text
        assert isinstance(res["matched_utterances"], list)
        assert len(res["matched_utterances"]) >= 1, prompt_text

    # Meta-workflow routing (/review, /solo, /super-plan) remains intact with high confidence
    for meta_prompt, meta_id in (
        ("/review Check diff and HMAC receipts against implementation_plan.md", "review"),
        ("/solo Execute M4 milestones sequentially", "solo"),
        ("/super-plan Design calibrated router architecture", "super-plan"),
    ):
        m_res = evaluate_skill_first_trigger(prompt=meta_prompt, target_files=[], repo_root=REPO_ROOT)
        assert m_res["is_triggered"] is True
        assert m_res["recommended_skill"] == meta_id
        assert m_res["calibrated_confidence"] >= 0.9


def test_negative_hybrid_per_route_threshold_abstention():
    """Negative (TC-05): Generic non-skill and vague prompts abstain cleanly below per-route thresholds."""
    for non_skill in (
        "Update copyright year in footer banner",
        "Rename local variable foo to bar in helper",
    ):
        res = evaluate_skill_first_trigger(prompt=non_skill, target_files=[], repo_root=REPO_ROOT)
        assert res["is_triggered"] is False, non_skill
        assert res["recommended_skill"] is None, non_skill
        assert 0.0 <= res["calibrated_confidence"] <= 1.0
        assert res["calibrated_confidence"] < 0.45

    # Vague Vietnamese still triggers clarification rather than hijacking an unrelated skill
    vague = evaluate_skill_first_trigger(
        prompt="May in bi ket giay hoai luon",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert vague["is_triggered"] is False
    assert vague["recommended_skill"] is None
    assert vague["needs_clarification"] is True


def test_boundary_and_cli_hybrid_router_calibrated_json_contract():
    """Boundary/CLI (TC-05/TC-06): Calibrated keys present on empty inputs and CLI --json output."""
    from tools.core.skill_router import get_utterance_router_index

    idx = get_utterance_router_index()
    assert idx.match_routes("") == []
    assert idx.match_routes("   ") == []
    assert idx.calibrator.predict_proba(0.05) < 0.30
    assert idx.calibrator.predict_proba(0.50) > 0.85

    empty_res = evaluate_skill_first_trigger(prompt="", target_files=[], repo_root=REPO_ROOT)
    assert empty_res["calibrated_confidence"] == 0.0
    assert empty_res["matched_utterances"] == []

    script = os.path.join(REPO_ROOT, "tools", "core", "skill_router.py")
    proc = run_cli_inprocess(
        [
            sys.executable,
            script,
            "--prompt",
            "Rà soát lỗi thiếu nhãn ARIA cho trình đọc màn hình và thứ tự phím Tab",
            "--json",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=15,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["recommended_skill"] == "wcag-audit-patterns"
    assert 0.35 <= data["calibrated_confidence"] <= 1.0
    assert isinstance(data["matched_utterances"], list)
    assert len(data["matched_utterances"]) >= 1


# ==============================================================================
# 6. WAVE 2 M1 — VIETNAMESE ACTION & DIAGNOSTIC INTENT CLASSIFICATION
# ==============================================================================


def test_wave2_m1_vi_intent_positive_action_and_diagnostic():
    """Positive (M1): Natural Vietnamese action & diagnostic task verbs classify out of INQUIRY."""
    action_prompts = (
        "Tách các selector rời rạc trong spec thành lớp Page Object dùng chung",
        "Tach locator ra khoi file test thanh Page Class cho Playwright",
        "Chấm điểm agent duyệt web qua bộ kịch bản benchmark nhiều bước",
        "Ghi lại quyết định chuyển đổi test runner vào tài liệu ADR",
        "Lập báo cáo tổng kết đợt kiểm thử thủ công nối sang ma trận RTM",
        "Định vị dòng hỏng trong Page Class rồi đề xuất bản vá nhỏ",
        "Khóa bàn giao tác vụ khi cổng chất lượng DoD chưa vượt qua",
        "Cách ly bài test chập chờn trên CI và đặt điều kiện quay lại suite",
        "Cach ly test flaky tren CI va dat dieu kien phuc hoi",
        "So sánh ảnh giao diện với baseline và che vùng thời gian động",
        "Mở cửa sổ mã nguồn giới hạn và chỉnh sửa bằng surgical-edit",
        "Rút gọn log terminal dài để tiết kiệm token mà vẫn giữ traceback",
        "Rut gon log build dai de tiet kiem token",
        "Thu hẹp patch đúng phạm vi yêu cầu và rà soát từng dòng thay đổi",
        "Đóng công việc sau khi review đạt, lưu ADR và thu dọn worktree",
        "Lưu ký ức QA theo ba tầng core, recall và archival để tra cứu lại",
        "Phân shard bộ kiểm thử qua actor mailbox cho các worker xử lý",
        "Chia danh sách test thành các shard chạy song song trên CI",
        "Khởi động ứng dụng web local rồi chạy bộ kiểm thử Playwright",
        "Tái hiện lỗi từ stack trace rồi vá gọn nguyên nhân gốc",
    )
    for prompt_text in action_prompts:
        got = classify_intent(prompt_text)
        assert got in ("ACTION", "DIAGNOSTIC"), f"Expected ACTION/DIAGNOSTIC, got {got} for: {prompt_text}"

    diagnostic_prompts = (
        "Đọc diff nhánh hiện tại để tìm lỗi logic và thiếu test trước khi merge",
        "Doc diff nhanh hien tai de tim loi logic truoc khi merge",
        "Đối soát receipt Red Green của bản vá với kế hoạch triển khai",
        "Doi soat receipt Red Green voi ke hoach truoc khi chap thuan",
        "Đối chiếu tuyên bố hoàn thành với log chạy lệnh mới nhất",
        "Truy ngược luồng dữ liệu và kiểm chứng từng giả thuyết lỗi",
        "Truy nguoc luong du lieu de tim nguyen nhan loi",
    )
    for prompt_text in diagnostic_prompts:
        got = classify_intent(prompt_text)
        assert got == "DIAGNOSTIC", f"Expected DIAGNOSTIC, got {got} for: {prompt_text}"


def test_wave2_m1_vi_intent_negative_inquiry_controls():
    """Negative (M1): Conceptual EN/VI inquiries remain strictly INQUIRY and never trigger a skill."""
    inquiry_prompts = (
        "What is a test?",
        "How does Clean POM work?",
        "Playwright là gì?",
        "Clean POM hoạt động như thế nào?",
        "Giải thích cách tách locator ra khỏi spec trong Playwright",
        "Tại sao cần cách ly test flaky trên CI?",
        "ADR la gi va khi nao nen ghi?",
        "So sánh Clean POM và Screen Object Model là gì?",
        "Thuật toán rút gọn ngữ cảnh hoạt động như thế nào?",
    )
    for prompt_text in inquiry_prompts:
        assert classify_intent(prompt_text) == "INQUIRY", f"Expected INQUIRY for: {prompt_text}"
        res = evaluate_skill_first_trigger(prompt=prompt_text, target_files=[], repo_root=REPO_ROOT)
        assert res["intent"] == "INQUIRY", prompt_text
        assert res["is_triggered"] is False, prompt_text
        assert res["recommended_skill"] is None, prompt_text


def test_wave2_m1_vi_intent_boundary_empty_whitespace_and_diacritics():
    """Boundary (M1): Empty, whitespace, punctuation, and NFD decomposed Vietnamese never crash."""
    import unicodedata

    for sample in ("", "   ", "???", "..."):
        assert classify_intent(sample) == "INQUIRY"

    nfd_prompt = unicodedata.normalize("NFD", "Tách locator ra khỏi spec thành Page Class")
    assert classify_intent(nfd_prompt) == "ACTION"


def test_wave2_m1_vi_intent_cli_json_resilience():
    """CLI (M1): skill_router.py --json reports accurate intent for expanded VI verbs and inquiries."""
    script = os.path.join(REPO_ROOT, "tools", "core", "skill_router.py")
    for prompt_text, expected_intent in (
        ("Cách ly bài test flaky trên CI và đặt điều kiện quay lại suite", "ACTION"),
        ("Đọc diff nhánh hiện tại tìm lỗi logic trước khi merge", "DIAGNOSTIC"),
        ("Playwright là gì?", "INQUIRY"),
    ):
        proc = run_cli_inprocess(
            [sys.executable, script, "--prompt", prompt_text, "--json"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=15,
            encoding="utf-8",
        )
        assert proc.returncode == 0, proc.stderr
        payload = json.loads(proc.stdout)
        assert payload["intent"] == expected_intent, (prompt_text, payload)


# ==============================================================================
# 7. WAVE 2 M2 — BILINGUAL DOMAIN LEXICON & POLYSEMY DISAMBIGUATION
# ==============================================================================


def test_wave2_m2_lexicon_positive_domain_mappings_and_disambiguation():
    """Positive (M2): Underrepresented VI QA/workflow domains map to discriminative EN tokens cleanly."""
    from tools.core.bilingual_intent_normalizer import normalize_bilingual_intent

    # Mobile login screen with Appium must NOT inject auth/session tokens
    mobile_dto = normalize_bilingual_intent(
        "Tạo Screen Object cho màn hình đăng nhập iOS bằng Appium"
    )
    assert "login" in mobile_dto.canonical_tokens
    assert "auth" not in mobile_dto.canonical_tokens
    assert "session" not in mobile_dto.canonical_tokens

    # Maestro signup flow on React Native must NOT trigger app_validation_vs_qa_data
    maestro_dto = normalize_bilingual_intent(
        "Viết flow Maestro cho luồng đăng ký tài khoản ứng dụng React Native"
    )
    assert "app_validation_vs_qa_data" not in maestro_dto.context_conflicts
    assert "maestro" in maestro_dto.matched_domain_tokens

    # CWV slow-network throttling must NOT inject API route mocking tokens
    cwv_dto = normalize_bilingual_intent(
        "Đo chỉ số LCP và INP trên trang giỏ hàng khi giả lập mạng chậm"
    )
    assert "mock" not in cwv_dto.canonical_tokens
    assert "cwv" in cwv_dto.canonical_tokens or "perf" in cwv_dto.canonical_tokens

    # PostgreSQL test data seeding must NOT inject synthetic generator tokens
    db_dto = normalize_bilingual_intent(
        "Tạo dữ liệu PostgreSQL rồi kiểm tra trạng thái bản ghi và rollback sau test"
    )
    assert "synthetic" not in db_dto.canonical_tokens
    assert "database" in db_dto.canonical_tokens or "seed" in db_dto.canonical_tokens

    # Excel column validation must map to files/report rather than synthetic data
    excel_dto = normalize_bilingual_intent(
        "Kiểm tra dữ liệu thực và tiêu đề cột trong tệp Excel tải về"
    )
    assert "files" in excel_dto.canonical_tokens
    assert "report" in excel_dto.canonical_tokens

    # Jenkinsfile, k6 ramp-up load, BRD spec review, call graph, event stream, workflows
    domain_checks = (
        ("Viết Jenkinsfile chạy suite song song và dọn workspace", {"jenkins", "pipeline"}),
        ("Lập kịch bản tăng tải k6 đo p95 và tỷ lệ lỗi", {"load", "perf"}),
        ("Rà soát BRD tìm điều khoản mơ hồ trước khi viết test", {"spec", "brd"}),
        ("Phân tích call graph để chọn test cần chạy khi sửa module", {"ast", "impact"}),
        ("Ghi nhật ký sự kiện JSONL nối bằng SHA-256 và kiểm tra checkpoint", {"event", "stream", "sha256"}),
        ("Đóng công việc sau phê duyệt, lưu ADR rồi thu dọn worktree", {"ship", "worktree"}),
        ("Đối soát receipt Red Green của bản vá với kế hoạch và đưa verdict", {"review", "receipt"}),
        ("Triển khai song song các milestone trên worktree tách biệt", {"teamwork", "worktree"}),
    )
    for sample, expected_any in domain_checks:
        dto = normalize_bilingual_intent(sample)
        assert expected_any.issubset(set(dto.canonical_tokens)), (sample, dto.canonical_tokens)


def test_wave2_m2_lexicon_negative_homonym_and_auth_preservation():
    """Negative (M2): Genuine auth/mock/app-form prompts retain their original disambiguation guards."""
    from tools.core.bilingual_intent_normalizer import normalize_bilingual_intent

    auth_dto = normalize_bilingual_intent("Quản lý cookie phiên đăng nhập hết hạn JWT")
    assert "auth" in auth_dto.canonical_tokens
    assert "session" in auth_dto.canonical_tokens

    mock_dto = normalize_bilingual_intent("Giả lập mạng trả lỗi 503 cho API thanh toán")
    assert "mock" in mock_dto.canonical_tokens

    form_dto = normalize_bilingual_intent("Sửa hàm kiểm tra dữ liệu đầu vào form đăng ký")
    assert "app_validation_vs_qa_data" in form_dto.context_conflicts

    # Accented Vietnamese preserves English 'test' (no Telex 'tét' mangling) and keeps restore_diacritics=False
    from tools.core import bilingual_intent_normalizer as bin_mod

    bin_mod._normalize_bilingual_intent_cached.cache_clear()
    with patch(
        "tools.core.bilingual_intent_normalizer.canonicalize_vietnamese_orthography",
        wraps=bin_mod.canonicalize_vietnamese_orthography,
    ) as spy_can:
        tdd_dto = normalize_bilingual_intent("Viết test đỏ trước khi sửa hàm rồi refactor khi test xanh")
        assert spy_can.call_args.kwargs.get("restore_diacritics") is False
        assert spy_can.call_args.kwargs.get("expand_guarded_telex") is False
    assert "tdd" in tdd_dto.canonical_tokens
    assert "test" in tdd_dto.canonical_tokens


def test_wave2_m2_lexicon_boundary_empty_and_long_input():
    """Boundary (M2): Empty, non-string, and oversized inputs stay bounded without exception."""
    from tools.core.bilingual_intent_normalizer import MAX_INPUT_CHARS, normalize_bilingual_intent

    assert normalize_bilingual_intent("").canonical_tokens == ()
    assert normalize_bilingual_intent(None).canonical_tokens == ()  # type: ignore[arg-type]
    huge = ("kiểm tra tệp excel " * 1000)
    dto = normalize_bilingual_intent(huge)
    assert len(dto.canonical_text) >= MAX_INPUT_CHARS - 20


def test_wave2_m2_lexicon_cli_json_resilience():
    """CLI (M2): bilingual_intent_normalizer.py --json emits structured tokens with exit code 0."""
    script = os.path.join(REPO_ROOT, "tools", "core", "bilingual_intent_normalizer.py")
    proc = run_cli_inprocess(
        [
            sys.executable,
            script,
            "--text",
            "Viết Jenkinsfile chạy Katalon rồi dọn workspace",
            "--json",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=15,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert "jenkins" in payload["canonical_tokens"]
    assert "pipeline" in payload["canonical_tokens"]


# ==============================================================================
# 8. WAVE 2 M3 — 65-ROUTE REGISTRY HEADER & CONTRASTIVE UTTERANCE DISAMBIGUATION
# ==============================================================================


def test_wave2_m3_registry65_positive_header_and_contrastive_pairs():
    """Positive (M3): Registry declares 58 routes accurately and disambiguates contrastive VI paraphrases."""
    from tools.core import skill_utterances_registry as reg

    assert len(reg.SKILL_ROUTE_SPECS) == 59
    doc = reg.__doc__ or ""
    assert "59" in doc, f"Registry docstring must declare 59 routes: {doc}"
    assert "60-Skill" not in doc, f"Stale 60-Skill header remains: {doc}"
    assert "3 local .agent/skills" not in doc, f"Stale 3 workflows count remains: {doc}"
    assert "7 local .agent/skills" in doc or "7 .agent/skills" in doc

    contrastive_paraphrases = (
        (
            "Xây dựng lớp Screen Object Appium cho màn hình đăng nhập trên iOS và Android",
            "mobile-appium-som",
        ),
        (
            "Kiểm tra tài liệu đặc tả BRD để bắt các điều khoản mơ hồ trước lúc thiết kế test",
            "review-spec",
        ),
        (
            "Tạo kịch bản tăng tải bằng k6 để đo độ trễ p95 và tỷ lệ lỗi hệ thống API",
            "backend-load-and-stress-patterns",
        ),
        (
            "Đo lường LCP và INP trên giao diện đặt hàng khi giả lập mạng chậm 3G",
            "web-vitals-and-performance-profiler",
        ),
        (
            "Khởi tạo bản ghi thử nghiệm PostgreSQL, kiểm tra trạng thái DB rồi rollback sau khi chạy",
            "db-state-verifier-and-seeder",
        ),
        (
            "Xác minh dữ liệu từng cột và tiêu đề bảng trong tệp Excel báo cáo xuất ra",
            "file-and-report-validator",
        ),
        (
            "Cấu hình Jenkinsfile chạy bộ test Katalon song song rồi dọn sạch workspace",
            "ci-cd-pipeline-templates",
        ),
        (
            "Viết bài test thất bại đỏ trước khi sửa logic tính chiết khấu rồi mới refactor lúc test xanh",
            "test-driven-development",
        ),
        (
            "Truy ngược luồng xử lý và kiểm chứng lần lượt từng giả thuyết để tìm nguyên nhân gốc",
            "systematic-debugging",
        ),
        (
            "Áp dụng thang mã tinh gọn cho bản vá, tái sử dụng helper hiện có trước khi thêm gói ngoài",
            "lean-code-ladder",
        ),
        (
            "Kiểm tra hợp đồng protobuf trên gRPC và lỗi từng trường trong GraphQL",
            "graphql-and-grpc-testing",
        ),
        (
            "Khởi chạy luồng QA thủ công hoàn chỉnh từ kiểm duyệt BRD, ma trận RTM tới đột biến đặc tả",
            "manual",
        ),
        (
            "Đối soát biên lai Red Green của nhánh sửa đổi với kế hoạch và đưa ra verdict đánh giá",
            "review",
        ),
        (
            "Đóng tác vụ sau khi review phê duyệt, lưu quyết định ADR và thu dọn worktree tạm",
            "ship",
        ),
        (
            "Chạy tuần tự từng milestone của kế hoạch theo chu trình đơn tác tử xuất receipt Red Green Mutation",
            "solo",
        ),
        (
            "Điều phối nhiều agent cùng triển khai song song các milestone độc lập trên worktree tách biệt",
            "teamwork",
        ),
    )
    for prompt_text, expected_skill in contrastive_paraphrases:
        res = evaluate_skill_first_trigger(prompt=prompt_text, target_files=[], repo_root=REPO_ROOT)
        assert res["is_triggered"] is True, (prompt_text, res)
        assert res["recommended_skill"] == expected_skill, (
            f"Expected {expected_skill}, got {res['recommended_skill']} for: {prompt_text}"
        )


def test_wave2_m3_registry65_negative_unknown_spec_and_no_duplicates():
    """Negative (M3): Unknown specs return None; all 58 routes are unique and populated."""
    from tools.core import skill_utterances_registry as reg

    assert reg.get_skill_route_spec("") is None
    assert reg.get_skill_route_spec("does-not-exist-route") is None
    ids = [spec.skill_id for spec in reg.SKILL_ROUTE_SPECS]
    assert len(ids) == len(set(ids)) == 59
    for spec in reg.SKILL_ROUTE_SPECS:
        assert len(spec.utterances_en) >= 3, spec.skill_id
        assert len(spec.utterances_vi) >= 3, spec.skill_id


def test_wave2_m3_registry65_boundary_all_65_slash_commands():
    """Boundary (M3): Every single one of the 65 /<id> slash commands routes with exact precision."""
    from tools.core import skill_utterances_registry as reg

    for spec in reg.SKILL_ROUTE_SPECS:
        res = evaluate_skill_first_trigger(
            prompt=f"/{spec.skill_id}",
            target_files=[],
            repo_root=REPO_ROOT,
        )
        assert res["is_triggered"] is True, spec.skill_id
        assert res["recommended_skill"] == spec.skill_id, (spec.skill_id, res["recommended_skill"])


def test_wave2_m3_registry65_cli_slash_and_paraphrase_resilience():
    """CLI (M3): CLI resolves /teamwork and contrastive VI TDD paraphrase cleanly with exit code 0."""
    script = os.path.join(REPO_ROOT, "tools", "core", "skill_router.py")
    for prompt_text, expected_skill in (
        ("/teamwork", "teamwork"),
        ("Viết test đỏ trước khi sửa hàm tính thuế rồi refactor khi test xanh", "test-driven-development"),
    ):
        proc = run_cli_inprocess(
            [sys.executable, script, "--prompt", prompt_text, "--json"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=15,
            encoding="utf-8",
        )
        assert proc.returncode == 0, proc.stderr
        payload = json.loads(proc.stdout)
        assert payload["recommended_skill"] == expected_skill, (prompt_text, payload)






def test_registry_english_qa_imperatives_and_review_ownership():
    from tools.core.skill_utterances_registry import SKILL_ROUTE_SPECS, get_skill_route_spec

    results = {
        spec.skill_id: evaluate_skill_first_trigger(spec.utterances_en[0])["recommended_skill"]
        for spec in SKILL_ROUTE_SPECS
    }
    misses = [sid for sid, result in results.items() if sid != result]
    assert len(misses) <= 4, misses
    spec = get_skill_route_spec("senior-code-review")
    for prompt in (spec.utterances_en[0], spec.utterances_vi[0]):
        assert evaluate_skill_first_trigger(prompt)["recommended_skill"] == spec.skill_id
    assert evaluate_skill_first_trigger("/review pull request diff")["recommended_skill"] == "review"
    for verb in ("transform", "benchmark", "compile", "stress-test", "intercept", "stub",
                 "inject", "orchestrate", "enforce", "require", "apply", "display", "harvest",
                 "record", "persist"):
        assert classify_intent(f"Please {verb} the fixture") == "ACTION"
        assert classify_intent(f"What does {verb} mean?") == "INQUIRY"


# === Consolidated from tests/core/test_router_audit_contract.py ===

def test_positive_action_and_negative_inquiry():
    spec = getattr(skill_router, "ROUTER_AUDIT_SPEC", None)
    assert spec is not None
    assert "benchmark" in spec.added_en_action_verbs
    assert {"review", "senior-code-review"} <= set(spec.disambiguated_skill_ids)
    for verb in spec.added_en_action_verbs:
        assert skill_router.classify_intent_stateless(f"Please {verb} the fixture") == "ACTION"
        assert skill_router.classify_intent_stateless(f"What does {verb} mean?") == "INQUIRY"


def test_boundary_and_interleaved_calls():
    classify = getattr(skill_router, "classify_intent_stateless", None)
    assert callable(classify)
    assert classify("") == "INQUIRY"
    assert classify("/review the diff") == "DIAGNOSTIC"
    assert classify("") == skill_router.classify_intent("") == "INQUIRY"
    with pytest.raises(FrozenInstanceError):
        skill_router.ROUTER_AUDIT_SPEC.stateless_cache_reset = False


# === Consolidated from tests/core/test_skill_router_paraphrase_remediation.py ===

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)



def test_positive_all_utterances_meet_90_percent_and_disambiguate():
    """Positive: Full paraphrase set exceeds 90% EN & VI, and key overlapping pairs route accurately."""
    en_total = vi_total = en_hit = vi_hit = 0
    for spec in SKILL_ROUTE_SPECS:
        for u in spec.utterances_en:
            en_total += 1
            if evaluate_skill_first_trigger(u, repo_root=REPO_ROOT).get("recommended_skill") == spec.skill_id:
                en_hit += 1
        for u in spec.utterances_vi:
            vi_total += 1
            if evaluate_skill_first_trigger(u, repo_root=REPO_ROOT).get("recommended_skill") == spec.skill_id:
                vi_hit += 1

    assert (en_hit / en_total) >= 0.90, f"EN paraphrase accuracy too low: {en_hit}/{en_total}"
    assert (vi_hit / vi_total) >= 0.90, f"VI paraphrase accuracy too low: {vi_hit}/{vi_total}"

    for prompt, expected in (
        ("debug complex production bug with hypothesis testing reproduction and evidence logs", "systematic-debugging"),
        ("conduct senior developer adversarial code review before merging changes", "senior-code-review"),
        ("execute --from-plan DAG milestones sequentially with adversarial self-audit", "solo"),
        ("audit completed /solo implementation for plan compliance bugs and simplify lenses", "review"),
        ("Check partial GraphQL data and error paths on nullable fields", "graphql-and-grpc-testing"),
        ("Check CLDR number formats and locale fallback", "localization-and-i18n-qa"),
        ("Check abstention on unanswerable questions in a held-out RAG corpus", "ai-rag-and-llm-eval"),
    ):
        got = evaluate_skill_first_trigger(prompt, repo_root=REPO_ROOT).get("recommended_skill")
        assert got == expected, f"Expected {expected}, got {got} for: {prompt}"


def test_negative_conceptual_inquiry_stays_exempt():
    """Negative: Conceptual questions containing QA verbs remain INQUIRY without triggering a skill."""
    for question in (
        "What does check mean in Playwright?",
        "How does automated GraphQL schema verification work?",
        "Explain how to compress context tokens conceptually",
        "Hàm chuẩn hóa này hoạt động như thế nào?",
    ):
        res = evaluate_skill_first_trigger(question, target_files=[], repo_root=REPO_ROOT)
        assert res["intent"] == "INQUIRY", question
        assert res["is_triggered"] is False, question
        assert res["recommended_skill"] is None, question


def test_boundary_empty_whitespace_and_unknown():
    """Boundary: Empty, whitespace, and punctuation prompts return INQUIRY cleanly."""
    for prompt in ("", "   ", "..."):
        assert classify_intent_stateless(prompt) == "INQUIRY"


def test_cli_paraphrase_routing_json():
    """CLI / Resilience: CLI invocation handles previously-missed EN paraphrase cleanly with exit 0."""
    script = os.path.join(REPO_ROOT, "tools", "core", "skill_router.py")
    proc = run_cli_inprocess(
        [sys.executable, script, "--prompt", "automate headless Katalon CLI runner and JUnit report generation", "--json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["is_triggered"] is True
    assert data["recommended_skill"] == "katalon-cli-runner"


@pytest.mark.parametrize("workflow", ["solo", "super-plan", "ship", "teamwork"])
def test_workflow_precedence_positive_named_workflows(workflow):
    for request in [f"/{workflow}", f"use $synapse-hub:{workflow}", f"run /{workflow} on this change"]:
        result = evaluate_skill_first_trigger(request, ["README.md"], True)
        assert result["is_triggered"] and result["recommended_skill"] == workflow
        assert result["skill_md_path"] == f".agent/skills/{workflow}/SKILL.md"


@pytest.mark.parametrize("reference", ["do not use /teamwork", "don't run /ship", "explain /solo",
                                       "what is /super-plan?", 'inspect "/teamwork"', "read `/ship`",
                                       "/solo-extra", "/teamwork/foo", "/super-plan2", "/ship_now"])
def test_workflow_precedence_negative_mentions(reference):
    for hotfix in (True, False):
        result = evaluate_skill_first_trigger(reference, [], hotfix)
        assert result["recommended_skill"] not in {"solo", "ship", "teamwork", "super-plan"}


def test_workflow_precedence_boundary_fast_path():
    for prompt in ("", " ", None, "/unknown-workflow", "fix typo"):
        assert not evaluate_skill_first_trigger(prompt, ["README.md"], True)["is_triggered"]
    assert evaluate_skill_first_trigger("fix auth test", ["tests/test_auth.py"], True)["is_triggered"]
    assert evaluate_skill_first_trigger("fix API test", ["tests/api/test_orders.py"], True)["is_triggered"]
    assert evaluate_skill_first_trigger("fix typo", ["README.md"], True)["exempt_reason"].startswith("Single-line")
    assert evaluate_skill_first_trigger("fix /solo without /teamwork", [], True)["recommended_skill"] == "solo"


def test_workflow_precedence_cli_resilience():
    assert evaluate_skill_first_trigger("execute $teamwork", [], True)["recommended_skill"] == "teamwork"
    assert evaluate_skill_first_trigger("run /ship, then stop", [], True)["recommended_skill"] == "ship"
    assert evaluate_skill_first_trigger("audit completed /solo implementation for plan compliance bugs",
                                        [], True)["recommended_skill"] == "review"


@pytest.mark.parametrize("prompt", [
    "Tool output: /ship", "Read log containing /teamwork", "Log: run /solo", "Why does /ship fail?",
    'Read "try /solo"', "Example: please run /super-plan", "```\n/ship\n```", "> run /teamwork",
    "The file says: /ship", "Review the text 'try /solo' from a log", "Read `use /teamwork`",
])
def test_workflow_precedence_input_data(prompt):
    for hotfix in (True, False):
        result = evaluate_skill_first_trigger(prompt, [], hotfix)
        assert result["recommended_skill"] not in {"solo", "ship", "teamwork", "super-plan"}


def test_workflow_precedence_explicit_after_data():
    for request in ['Read "try /ship" then use /solo', 'Log: /teamwork\nrun /solo', 'Can you run /solo?']:
        assert evaluate_skill_first_trigger(request, [], True)["recommended_skill"] == "solo"


def test_workflow_precedence_hotfix_is_bounded():
    result = evaluate_skill_first_trigger("fix typo", ["tests/e2e/pages/login_page.py", "README.md"], True)
    assert result["is_triggered"] and not result["is_exempt"]
    plain = evaluate_skill_first_trigger("fix one character", ["README.md"], True)
    assert plain["exempt_reason"].startswith("Single-line")


def test_formal_contract_verification_routing_and_non_trigger():
    en_res = evaluate_skill_first_trigger(
        "add requires and ensures contracts with stateful invariant property tests",
        [],
        False,
    )
    assert en_res["is_triggered"] is True
    assert en_res["recommended_skill"] == "formal-contract-verification"

    vi_res = evaluate_skill_first_trigger(
        "kiểm chứng hợp đồng requires ensures và kiểm thử hình thức Rattle",
        [],
        False,
    )
    assert vi_res["is_triggered"] is True
    assert vi_res["recommended_skill"] == "formal-contract-verification"

    non_trigger = evaluate_skill_first_trigger(
        "fix typo in README badge link",
        ["README.md"],
        True,
    )
    assert non_trigger["recommended_skill"] != "formal-contract-verification"

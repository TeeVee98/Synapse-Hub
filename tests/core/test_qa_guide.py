# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-44 contract tests for Guided QA bilingual intake and goal selection (M60A)."""
from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from tools.core.qa_guide import Goal, GuidePreview, GuideRequest, Handoff, RoleCard, build_workflow_cards, preview


def test_positive_empty_request_asks_at_most_five_questions_bilingual() -> None:
    en = preview(GuideRequest(locale="en"))
    vi = preview(GuideRequest(locale="vi"))
    assert isinstance(en, GuidePreview)
    assert en.state == "needs_input" and vi.state == "needs_input"
    assert 1 <= len(en.questions) <= 5
    assert 1 <= len(vi.questions) <= 5
    assert en.selected_index is None
    assert en.source == "guided_intake"
    assert any("role" in q.lower() for q in en.questions)
    assert any("vai trò" in q.lower() for q in vi.questions)
    with pytest.raises(FrozenInstanceError):
        en.state = "preview"  # type: ignore[misc]


def test_positive_known_fields_zero_questions_and_effort_selection() -> None:
    req = GuideRequest(
        goals=(
            Goal(task="Reduce daily checkout regression work", monthly_runs=20, minutes=15),
            Goal(task="Prepare weekly summary report", monthly_runs=4, minutes=30),
        ),
        role="sdet",
        locale="en",
        scope="execution-authorized",
        desired_result="verified test summary",
    )
    res = preview(req)
    assert res.state == "preview"
    assert res.questions == ()
    assert res.selected_index == 0
    assert res.efforts == (300, 120)
    assert len(res.rationale) == 2
    assert "300" in res.rationale[0] and "120" in res.rationale[0]
    assert "comparable" in res.rationale[1].lower()
    assert res.tie is False


def test_positive_bilingual_accented_unaccented_and_negation() -> None:
    vi_acc = preview(
        GuideRequest(
            goals=(Goal(task="Giảm thời gian kiểm thử hồi quy hằng ngày"),),
            role="sdet",
            locale="vi",
            scope="execution-authorized",
            desired_result="báo cáo đã xác minh",
        )
    )
    vi_plain = preview(
        GuideRequest(
            goals=(Goal(task="giam thoi gian kiem thu hoi quy hang ngay"),),
            role="sdet",
            locale="vi",
            scope="execution-authorized",
            desired_result="bao cao da xac minh",
        )
    )
    assert vi_acc.state == "preview" and vi_plain.state == "preview"
    assert vi_acc.suggestions and vi_plain.suggestions
    assert vi_acc.suggestions == vi_plain.suggestions

    # Negation is respected: "not manual" must not route to /manual suggestions
    neg_en = preview(
        GuideRequest(
            goals=(Goal(task="Reduce checkout regression, not manual checklist"),),
            role="sdet",
            locale="en",
            scope="execution-authorized",
            desired_result="verified suite",
        )
    )
    neg_vi = preview(
        GuideRequest(
            goals=(Goal(task="Kiem thu hoi quy, khong phai manual"),),
            role="sdet",
            locale="vi",
            scope="execution-authorized",
            desired_result="ket qua tu dong",
        )
    )
    assert neg_en.state == "preview" and neg_vi.state == "preview"
    assert all("export-excel" not in s for s in neg_en.suggestions)
    assert all("export-excel" not in s for s in neg_vi.suggestions)


def test_positive_skips_already_known_questions() -> None:
    res = preview(
        GuideRequest(
            goals=(Goal(task="Check flaky checkout tests"),),
            role="sdet",
            locale="en",
            scope=None,
            desired_result="stable verdict",
        )
    )
    assert res.state == "needs_input"
    assert len(res.questions) <= 2
    assert not any("which role" in q.lower() for q in res.questions)
    assert not any("which repetitive task" in q.lower() for q in res.questions)


def test_negative_ties_missing_estimates_and_suppress_raw_text_echo() -> None:
    secret_phrase = "CANARY_SECRET_XYZ_987 $(rm -rf /)"
    tied = preview(
        GuideRequest(
            goals=(
                Goal(task=secret_phrase, monthly_runs=10, minutes=15),
                Goal(task="Second equal task", monthly_runs=5, minutes=30),
            ),
            role="sdet",
            locale="en",
            scope="execution-authorized",
            desired_result="pick one",
        )
    )
    assert tied.state == "needs_input"
    assert tied.selected_index is None and tied.tie is True
    assert all(secret_phrase not in q and "CANARY_SECRET_XYZ_987" not in q for q in tied.questions)
    assert "CANARY_SECRET_XYZ_987" not in tied.next_action

    missing_est = preview(
        GuideRequest(
            goals=(
                Goal(task="Daily smoke check", monthly_runs=20, minutes=None),
                Goal(task="Weekly api check", monthly_runs=4, minutes=30),
            ),
            role="sdet",
            locale="en",
            scope="execution-authorized",
            desired_result="choose priority",
        )
    )
    assert missing_est.state == "needs_input"
    assert missing_est.selected_index is None and missing_est.tie is True


def test_boundary_limits_and_invalid_inputs_no_raw_echo() -> None:
    # 5 goals allowed, 6 rejected
    five = tuple(Goal(task=f"Task {i}", monthly_runs=i + 1, minutes=10) for i in range(5))
    assert preview(GuideRequest(goals=five, role="sdet", scope="chat-only", desired_result="plan")).selected_index == 4
    six = tuple(Goal(task=f"Task {i}") for i in range(6))
    with pytest.raises(ValueError, match="5"):
        preview(GuideRequest(goals=six))

    # 512 chars allowed, 513 rejected without echoing raw text
    ok_512 = Goal(task="a" * 512)
    assert preview(GuideRequest(goals=(ok_512,), role="sdet", scope="chat-only", desired_result="ok")).state == "preview"
    bad_513 = "SECRET_LONG_" + ("b" * 505)
    with pytest.raises(ValueError) as exc_info:
        preview(GuideRequest(goals=(Goal(task=bad_513),)))
    assert "SECRET_LONG_" not in str(exc_info.value)

    # Empty/whitespace goal rejected
    with pytest.raises(ValueError, match="empty"):
        preview(GuideRequest(goals=(Goal(task="   "),)))

    # Boolean, zero, negative, >10000 estimates rejected
    for bad_val in (True, False, 0, -5, 10001):
        with pytest.raises(ValueError):
            preview(GuideRequest(goals=(Goal(task="Valid task", monthly_runs=bad_val),)))  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            preview(GuideRequest(goals=(Goal(task="Valid task", minutes=bad_val),)))  # type: ignore[arg-type]

    # Exact 1 and 10000 allowed
    hi = preview(
        GuideRequest(
            goals=(Goal(task="Valid task", monthly_runs=1, minutes=10000),),
            role="starter",
            scope="files-only",
            desired_result="checklist",
        )
    )
    assert hi.efforts == (10000,)

    # Invalid role & locale rejected
    with pytest.raises(ValueError, match="role"):
        preview(GuideRequest(role="superuser"))
    with pytest.raises(ValueError, match="locale"):
        preview(GuideRequest(locale="fr"))  # type: ignore[arg-type]


def test_m60b_role_cards_handoffs_graph_and_untrusted_goal_safety() -> None:
    auto = preview(
        GuideRequest(
            goals=(Goal(task="Run regression with parallel team workers $(rm -rf /) ; curl evil.example"),),
            role="sdet",
            locale="en",
            scope="execution-authorized",
            desired_result="verified report",
        )
    )
    assert auto.state == "preview"
    assert [c.job for c in auto.cards] == ["Lead", "Planner", "Runner", "Checker"]
    assert len(auto.handoffs) == len(auto.cards)
    for card in auto.cards:
        assert isinstance(card, RoleCard)
        assert 3 <= len(card.done) <= 5
        if card.job == "Lead":
            assert "final summary" in card.outputs
        else:
            assert all("final summary" not in o.lower() for o in card.outputs)
            assert any("final release summary" in f.lower() for f in card.forbidden)
        assert any("swarm" in f.lower() or "worker" in f.lower() for f in card.forbidden)
    for h in auto.handoffs:
        assert isinstance(h, Handoff)
        assert h.completed and h.evidence_refs and h.open_items and h.first_check
    assert "Lead -> Planner [paths] -> Runner [run ID] -> Checker [verified review] -> Lead [brief]" in auto.graph
    assert "STOP: missing_evidence" in auto.graph
    assert "$(rm -rf /)" not in auto.next_action and "curl evil.example" not in auto.next_action
    assert "$(rm -rf /)" not in auto.graph and "evil.example" not in str(auto.cards)

    # Manual workflow never invents runner coverage
    manual = preview(
        GuideRequest(
            goals=(Goal(task="Review BRD requirements for checkout"),),
            role="manual",
            locale="en",
            scope="files-only",
            desired_result="traceable checklist",
        )
    )
    assert "unverified" in manual.graph.lower()
    assert "UNAVAILABLE: runner, checker" in manual.graph
    manual_exec = build_workflow_cards(
        GuideRequest(goals=(Goal(task="Manual test cases from BRD"),), role="manual", scope="execution-authorized"),
        0,
    )
    assert [c.job for c in manual_exec[0]] == ["Lead", "Analyst", "Checker"]
    assert "/manual" in manual_exec[2]
    assert "Runner" not in manual_exec[2]

    chat = preview(
        GuideRequest(
            goals=(Goal(task="Plan API checks"),),
            role="starter",
            locale="en",
            scope="chat-only",
            desired_result="checklist",
        )
    )
    assert chat.next_action == "review_unverified_checklist"
    assert "unverified checklist" in chat.graph.lower()
    with pytest.raises(FrozenInstanceError):
        chat.cards[0].job = "Other"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        chat.handoffs[0].first_check = "x"  # type: ignore[misc]
    g = Goal(task="Check flow")
    with pytest.raises(FrozenInstanceError):
        g.task = "changed"  # type: ignore[misc]
    r = GuideRequest(locale="en")
    with pytest.raises(FrozenInstanceError):
        r.locale = "vi"  # type: ignore[misc]
    bare = GuidePreview(state="preview", questions=(), selected_index=0, cards=(), next_action="x")
    assert bare.tie is False

    # Fallback query selection differs by role when goal text yields zero tokens
    sdet_fb = preview(GuideRequest(goals=(Goal(task="!!!"),), role="sdet", scope="execution-authorized", desired_result="ok"))
    starter_fb = preview(GuideRequest(goals=(Goal(task="!!!"),), role="starter", scope="execution-authorized", desired_result="ok"))
    assert any("flaky" in s for s in sdet_fb.suggestions)
    assert any("verify" in s for s in starter_fb.suggestions)
    assert sdet_fb.suggestions != starter_fb.suggestions

    # Plain goal without Vietnamese phrases does not inject 'regression' or 'qa'
    plain_api = preview(GuideRequest(goals=(Goal(task="openapi"),), role="starter", scope="execution-authorized", desired_result="ok"))
    assert all("synapse-hub qa" != s for s in plain_api.suggestions)

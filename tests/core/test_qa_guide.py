# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-44 contract tests for Guided QA bilingual intake and goal selection (M60A)."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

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


def test_w4_04_boundary_cli_and_resilience_guide_scope_and_brief_env_blocked(tmp_path: Path) -> None:
    """W4-04 (RC-054, RC-055): Scope checks precede manual goal, unknown scopes fail closed, qa_brief filters env and blocked."""
    import hashlib
    import json
    from tools.orchestration.qa_brief import compare_weeks
    from tools.orchestration.qa_case import canonical_project_id

    # RC-054: manual role with chat-only / files-only must NOT return synapse-hub manual
    man_chat = preview(
        GuideRequest(
            goals=(Goal(task="Review BRD requirements"),),
            role="manual",
            locale="en",
            scope="chat-only",
            desired_result="checklist",
        )
    )
    assert man_chat.state == "preview"
    assert man_chat.next_action == "review_unverified_checklist"
    assert "unverified checklist" in man_chat.graph.lower()

    man_files = preview(
        GuideRequest(
            goals=(Goal(task="Review BRD requirements"),),
            role="manual",
            locale="en",
            scope="files-only",
            desired_result="checklist",
        )
    )
    assert man_files.state == "preview"
    assert man_files.next_action == "synapse-hub qa review"

    # RC-054 Negative/Boundary: unknown scope fails closed; blank/None stays needs_input
    with pytest.raises(ValueError, match="scope"):
        preview(
            GuideRequest(
                goals=(Goal(task="Run regression"),),
                role="sdet",
                scope="unknown",
                desired_result="verified report",
            )
        )
    assert preview(GuideRequest(goals=(Goal(task="Run regression"),), role="sdet", scope="   ", desired_result="ok")).state == "needs_input"

    # RC-055: adding an indexed dev run to a clean 5+5 staging repo with history.sqlite3 stays complete
    day_ns = 86_400 * 1_000_000_000
    now_ns = 1_766_500_000 * 1_000_000_000
    w_mid = now_ns - 7 * day_ns
    w_start = now_ns - 14 * day_ns
    ws = tmp_path / "env_ws"
    store = ws / ".synapse/runtime/qa"
    store.mkdir(parents=True)
    (store / "history.sqlite3").write_bytes(b"")
    proj = canonical_project_id(ws)

    def _emit(started: int, *, env: str, status: str) -> str:
        payload = {
            "schema": 2,
            "started_ns": started,
            "status": status,
            "counts": {"passed": 1 if status == "passed" else 0, "failed": 0, "skipped": 1 if status == "blocked" else 0},
            "results": [{"path": "tests/t.py", "engine": "pytest", "status": status, "duration_ms": 10}],
            "project": proj,
            "env": env,
            "revision": "r1",
            "producer": "local",
            "trust": "local",
            "exclude_from_product_stats": False,
        }
        raw = json.dumps(payload).encode("utf-8")
        rid = f"{started}-{hashlib.sha256(raw).hexdigest()[:20]}"
        (store / f"{rid}.json").write_bytes(raw)
        return rid

    staging_ids: list[str] = []
    for i in range(5):
        staging_ids.append(_emit(w_start + (i + 1) * 1000, env="staging", status="passed"))
    for i in range(5):
        staging_ids.append(_emit(w_mid + (i + 1) * 1000, env="staging", status="failed"))
    _emit(w_mid + 9000, env="dev", status="passed")

    def _loader(root: Path, rid: str) -> dict[str, object]:
        return json.loads((root / ".synapse/runtime/qa" / f"{rid}.json").read_text(encoding="utf-8"))

    res_env = compare_weeks(
        ws,
        "staging",
        now_ns,
        review_fn=_loader,
        list_runs_fn=lambda _r, limit, env: [{"run_id": rid} for rid in staging_ids],
    )
    assert res_env.incomplete is False
    assert res_env.support == (5, 5)
    assert len(res_env.proposals) >= 1

    # RC-055: corrupt local JSON still marks incomplete=True even when DB exists
    (store / f"{w_mid + 50000}-{'d' * 20}.json").write_text("{corrupt", encoding="utf-8", newline="\n")
    res_corrupt = compare_weeks(
        ws,
        "staging",
        now_ns,
        review_fn=_loader,
        list_runs_fn=lambda _r, limit, env: [{"run_id": rid} for rid in staging_ids],
    )
    assert res_corrupt.incomplete is True and res_corrupt.proposals == ()

    # RC-055: 5+5 blocked runs report prev_blocked/curr_blocked, incomplete=True, proposals=()
    blk_ws = tmp_path / "blk_ws"
    blk_store = blk_ws / ".synapse/runtime/qa"
    blk_store.mkdir(parents=True)
    blk_proj = canonical_project_id(blk_ws)
    for base in (w_start, w_mid):
        for i in range(5):
            payload = {
                "schema": 2,
                "started_ns": base + (i + 1) * 1000,
                "status": "blocked",
                "counts": {"passed": 0, "failed": 0, "skipped": 1},
                "results": [{"path": "tests/t.py", "engine": "pytest", "status": "blocked", "duration_ms": 10}],
                "project": blk_proj,
                "env": "staging",
                "revision": "r1",
                "producer": "local",
                "trust": "local",
                "exclude_from_product_stats": False,
            }
            raw = json.dumps(payload).encode("utf-8")
            rid = f"{payload['started_ns']}-{hashlib.sha256(raw).hexdigest()[:20]}"
            (blk_store / f"{rid}.json").write_bytes(raw)
    res_blk = compare_weeks(blk_ws, "staging", now_ns, review_fn=_loader, list_runs_fn=lambda _r, limit, env: [])
    assert res_blk.incomplete is True
    assert res_blk.proposals == ()
    assert res_blk.metrics["prev_blocked"] == 5
    assert res_blk.metrics["curr_blocked"] == 5

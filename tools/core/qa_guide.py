# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Read-only, zero-token bilingual Guided QA intake, goal selection, and workflow previews."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Literal

from tools.core.bilingual_intent_normalizer import normalize_bilingual_intent
from tools.core.cli_discovery import find as discover_find, fold as discover_fold
from tools.core.onboarding_wizard import ROLES as ONBOARDING_ROLES

ROLE_IDS: tuple[str, ...] = tuple(ONBOARDING_ROLES.keys())
_VALID_LOCALES: frozenset[str] = frozenset({"en", "vi"})
_ALLOWED_SCOPES: frozenset[str] = frozenset({"chat-only", "files-only", "execution-authorized"})
_MAX_GOALS = 5
_MAX_GOAL_CHARS = 512
_MAX_ESTIMATE = 10000
_CLI_SPECS_PATH = Path(__file__).resolve().parent / "cli_specs.json"
_NEG_MANUAL_RE = re.compile(
    r"\b(?:not|no|without|exclude|khong|khong phai|bo qua|loai tru)\s+(?:a\s+|the\s+|phan\s+)?(?:manual|thu cong|checklist|excel)\b"
)
_MANUAL_SIGNAL_RE = re.compile(r"\b(?:manual|rbt|brd|spec|requirement|requirements|excel|test case|thu cong|yeu cau)\b")
_TEAM_SIGNAL_RE = re.compile(r"\b(?:team|teamwork|multi-agent|parallel|worker|workers|swarm|nhom|song song)\b")


@dataclass(frozen=True)
class Goal:
    """One sanitized user-supplied recurring QA task with optional effort estimates."""

    task: str
    monthly_runs: int | None = None
    minutes: int | None = None


@dataclass(frozen=True)
class GuideRequest:
    """Normalized request envelope for Guided QA intake and preview."""

    goals: tuple[Goal, ...] = ()
    role: str | None = None
    locale: Literal["en", "vi"] = "en"
    scope: str | None = None
    desired_result: str | None = None


@dataclass(frozen=True)
class RoleCard:
    """Logical responsibility card describing observable checks and forbidden actions."""

    job: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    done: tuple[str, ...]
    forbidden: tuple[str, ...]
    needs_approval: tuple[str, ...]


@dataclass(frozen=True)
class Handoff:
    """Structured edge payload passed between consecutive workflow responsibilities."""

    completed: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    open_items: tuple[str, ...]
    first_check: str


@dataclass(frozen=True)
class GuidePreview:
    """Read-only Guided QA intake questions or selected workflow preview."""

    state: Literal["needs_input", "preview"]
    questions: tuple[str, ...]
    selected_index: int | None
    cards: tuple[RoleCard, ...]
    next_action: str
    rationale: tuple[str, ...] = ()
    efforts: tuple[int | None, ...] = ()
    handoffs: tuple[Handoff, ...] = ()
    graph: str = ""
    source: str = "guided_intake"
    suggestions: tuple[str, ...] = ()
    tie: bool = False
    locale: str = "en"


@lru_cache(maxsize=1)
def _load_cli_bundle() -> dict[str, object]:
    if not _CLI_SPECS_PATH.is_file():
        return {"commands": [], "discovery": {"tasks": {}}}
    return json.loads(_CLI_SPECS_PATH.read_text(encoding="utf-8"))


def _validate_positive_opt(value: int | None, field_name: str) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field_name} must be an integer between 1 and {_MAX_ESTIMATE}")
    if value < 1 or value > _MAX_ESTIMATE:
        raise ValueError(f"{field_name} must be between 1 and {_MAX_ESTIMATE}")


def _validate_request(request: GuideRequest) -> None:
    if request.locale not in _VALID_LOCALES:
        raise ValueError("Unsupported locale: expected en or vi")
    if request.role is not None and request.role not in ROLE_IDS:
        raise ValueError(f"Unknown role: expected one of {', '.join(ROLE_IDS)}")
    if request.scope is not None and request.scope.strip():
        if request.scope.strip().lower() not in _ALLOWED_SCOPES:
            raise ValueError(f"Unknown scope: expected one of {', '.join(sorted(_ALLOWED_SCOPES))}")
    if len(request.goals) > _MAX_GOALS:
        raise ValueError(f"Too many goals: maximum is {_MAX_GOALS}")
    for goal in request.goals:
        if not isinstance(goal.task, str) or not goal.task.strip():
            raise ValueError("Goal task must not be empty")
        if len(goal.task) > _MAX_GOAL_CHARS:
            raise ValueError(f"Goal task exceeds maximum length of {_MAX_GOAL_CHARS} characters")
        _validate_positive_opt(goal.monthly_runs, "monthly_runs")
        _validate_positive_opt(goal.minutes, "minutes")


def _extract_tokens(goal_text: str) -> tuple[str, tuple[str, ...], bool]:
    folded = discover_fold(goal_text)
    norm = normalize_bilingual_intent(folded)
    neg_manual = bool(_NEG_MANUAL_RE.search(folded))
    tokens = list(norm.canonical_tokens)
    for word in ("regression", "checkout", "flaky", "manual", "review", "api", "security", "performance"):
        if word in folded and word not in tokens:
            tokens.append(word)
    if "hoi quy" in folded and "regression" not in tokens:
        tokens.append("regression")
    if "kiem thu" in folded and "qa" not in tokens:
        tokens.append("qa")
    if neg_manual:
        tokens = [t for t in tokens if t not in ("manual", "rbt", "excel", "export-excel", "checklist")]
    return folded, tuple(tokens), neg_manual


def _catalog_suggestions(goal_text: str, role: str | None) -> tuple[str, ...]:
    bundle = _load_cli_bundle()
    folded, tokens, neg_manual = _extract_tokens(goal_text)
    priority_terms = [t for t in ("qa", "regression", "flaky", "review", "manual", "api", "security", "performance") if t in tokens]
    queries = list(dict.fromkeys([*priority_terms, *tokens]))
    if not queries:
        queries = ["flaky" if role == "sdet" else "verify"]
    picked: list[str] = []
    for query in queries[:4]:
        if neg_manual and query in ("manual", "excel", "checklist"):
            continue
        for spec in discover_find(bundle, search=query):
            if spec.get("tier") == "namespace":
                continue
            name = str(spec.get("name", ""))
            if not name:
                continue
            if neg_manual and name in ("manual", "export-excel", "scaffold-tc"):
                continue
            ns = str(spec.get("namespace", "core"))
            prefix = "" if ns in ("core", name) else f"{ns} "
            cmd = f"synapse-hub {prefix}{name}"
            if cmd in picked:
                continue
            picked.append(cmd)
            if len(picked) >= 3:
                return tuple(picked)
    if not picked and ("hoi quy" in folded or "regression" in folded):
        picked.append("synapse-hub qa")
    return tuple(picked) if picked else ("synapse-hub qa",)


def _score_goals(goals: tuple[Goal, ...], locale: str) -> tuple[tuple[int | None, ...], int | None, bool, tuple[str, ...]]:
    if not goals:
        return (), None, False, ()
    efforts = tuple(
        (g.monthly_runs * g.minutes) if (g.monthly_runs is not None and g.minutes is not None) else None
        for g in goals
    )
    if len(goals) == 1:
        if efforts[0] is not None:
            msg = (
                (f"Estimated workload: {efforts[0]} minutes/month (task #1).", "Actual savings require timing comparable runs before and after.")
                if locale == "en"
                else (f"Khối lượng ước tính: {efforts[0]} phút/tháng (mục tiêu #1).", "Tiết kiệm thực tế cần đo trên các lần chạy tương đương trước và sau.")
            )
            return efforts, 0, False, msg
        return efforts, 0, False, ()
    if any(e is None for e in efforts):
        return efforts, None, True, ()
    concrete = [int(e) for e in efforts if e is not None]
    top = max(concrete)
    winners = [i for i, e in enumerate(concrete) if e == top]
    if len(winners) != 1:
        return efforts, None, True, ()
    win = winners[0]
    runner_up = max(e for i, e in enumerate(concrete) if i != win)
    if locale == "en":
        rationale = (
            f"Selected task #{win + 1}: highest estimated monthly workload ({top} min/mo vs {runner_up} min/mo).",
            "Workload estimates guide ordering only; savings claims require timing comparable runs.",
        )
    else:
        rationale = (
            f"Ưu tiên mục tiêu #{win + 1}: khối lượng ước tính cao nhất ({top} phút/tháng so với {runner_up} phút/tháng).",
            "Ước tính chỉ hỗ trợ xếp ưu tiên; muốn kết luận tiết kiệm cần đo các lần chạy tương đương.",
        )
    return efforts, win, False, rationale


def _build_missing_questions(request: GuideRequest, tie: bool) -> tuple[str, ...]:
    questions: list[str] = []
    if request.locale == "vi":
        if request.role is None:
            questions.append("1. Vai trò của bạn là gì? (manual / starter / sdet / architect, hoặc mô tả ngắn)")
        if not request.goals:
            questions.append("2. Công việc lặp lại nào bạn muốn tối ưu trước? (ví dụ: hồi quy hằng ngày, test chập chờn, soát báo cáo)")
        if not request.scope or not request.scope.strip():
            questions.append("3. Phạm vi hoặc quyền truy cập hiện tại là gì? (chat-only / files-only / execution-authorized)")
        if not request.desired_result or not request.desired_result.strip():
            questions.append("4. Kết quả mong muốn là gì? (ví dụ: checklist, tóm tắt 5 dòng từ báo cáo, kế hoạch kiểm thử)")
        if tie:
            questions.append("5. Có mục tiêu đồng hạng hoặc thiếu ước tính: chọn số thứ tự mục tiêu hoặc bổ sung số lần/tháng và số phút (tùy chọn)?")
        elif not request.goals or any(g.monthly_runs is None or g.minutes is None for g in request.goals):
            questions.append("5. Tần suất mỗi tháng và số phút mỗi lần chạy là bao nhiêu? (tùy chọn, dùng để ước tính ưu tiên)")
    else:
        if request.role is None:
            questions.append("1. Which role best fits you? (manual / starter / sdet / architect, or short free text)")
        if not request.goals:
            questions.append("2. Which repetitive task should we focus on first? (e.g., daily regression, flaky tests, report review)")
        if not request.scope or not request.scope.strip():
            questions.append("3. What access scope is available? (chat-only / files-only / execution-authorized)")
        if not request.desired_result or not request.desired_result.strip():
            questions.append("4. What desired result do you want? (e.g., checklist, 5-line verified brief, test plan)")
        if tie:
            questions.append("5. Multiple goals tie or lack estimates: pick one task number or supply optional monthly runs and minutes.")
        elif not request.goals or any(g.monthly_runs is None or g.minutes is None for g in request.goals):
            questions.append("5. How many runs per month and minutes per run? (optional, used to estimate workload)")
    return tuple(questions[:5])


def _is_manual_goal(goal_text: str, role: str | None) -> bool:
    folded, _, neg_manual = _extract_tokens(goal_text)
    if neg_manual:
        return False
    return role == "manual" or bool(_MANUAL_SIGNAL_RE.search(folded))


def _cards_manual(team_requested: bool) -> tuple[tuple[RoleCard, ...], tuple[Handoff, ...], str]:
    extra_forbid = ("Spawn swarm or parallel workers without /teamwork",) if team_requested else ()
    cards = (
        RoleCard(
            job="Lead",
            inputs=("sanitized goal", "scope"),
            outputs=("selected task brief", "final summary"),
            done=("Selected one task explicitly", "Confirmed scope and role", "Reviewed checker gaps before summary"),
            forbidden=("Execute runner implicitly", "Invent runner coverage", *extra_forbid),
            needs_approval=("Confirm test scope",),
        ),
        RoleCard(
            job="Analyst",
            inputs=("BRD or requirement IDs",),
            outputs=("traceable acceptance criteria", "manual case draft"),
            done=("Extracted requirement IDs", "Linked each case to an acceptance criterion", "Tagged open assumptions explicitly"),
            forbidden=("Produce final release summary", "Claim automated pass", *extra_forbid),
            needs_approval=("Approve requirement assumptions",),
        ),
        RoleCard(
            job="Checker",
            inputs=("manual case draft", "requirement IDs"),
            outputs=("spec coverage review", "gap list"),
            done=("Checked zero missing requirements", "Checked zero vague oracles", "Flagged unverified assumptions"),
            forbidden=("Produce final release summary", "Modify requirements silently", *extra_forbid),
            needs_approval=("Sign off manual suite",),
        ),
    )
    handoffs = (
        Handoff(("scope confirmed",), ("intake",), ("draft manual cases",), "Check requirement IDs exist"),
        Handoff(("draft cases ready",), ("/manual spec",), ("verify coverage",), "Check zero missing AC links"),
        Handoff(("review complete",), ("spec review",), ("resolve open assumptions",), "Confirm verdict before summary"),
    )
    graph = "Lead -> Analyst [/manual AC] -> Checker [spec review] -> Lead [brief] | [STOP: missing_evidence] | [APPROVAL: scope, sign-off]"
    return cards, handoffs, graph


def _cards_restricted(scope_mode: str, team_requested: bool) -> tuple[tuple[RoleCard, ...], tuple[Handoff, ...], str]:
    worker_job = "Advisor" if scope_mode == "chat-only" else "Inspector"
    worker_in = ("sanitized description",) if scope_mode == "chat-only" else ("read-only evidence files",)
    worker_out = ("unverified checklist",) if scope_mode == "chat-only" else ("unverified evidence inventory",)
    extra_forbid = ("Spawn swarm or parallel workers without /teamwork",) if team_requested else ()
    cards = (
        RoleCard(
            job="Lead",
            inputs=("sanitized goal", "scope"),
            outputs=("selected task brief", "final summary"),
            done=("Labeled access mode explicitly", "Marked unavailable runner and checker nodes", "Preserved unverified status in summary"),
            forbidden=("Claim verified test execution", "Run shell commands without grant", *extra_forbid),
            needs_approval=("Grant execution access before running tests",),
        ),
        RoleCard(
            job=worker_job,
            inputs=worker_in,
            outputs=worker_out,
            done=("Listed concrete manual checks", "Separated observed facts from assumptions", "Marked result explicitly unverified"),
            forbidden=("Produce final release summary", "Claim verified pass", *extra_forbid),
            needs_approval=("Confirm file/execution scope",),
        ),
    )
    handoffs = (
        Handoff(("scope locked",), (scope_mode,), ("prepare checklist",), "Confirm no runner execution occurred"),
        Handoff(("checklist ready",), ("unverified",), ("authorize runner if verification needed",), "Verify unverified label present"),
    )
    tag = "unverified checklist" if scope_mode == "chat-only" else "evidence inventory, unverified"
    graph = f"Lead -> {worker_job} [{tag}] -> [UNAVAILABLE: runner, checker] -> Lead [brief] | [STOP: missing_evidence] | [APPROVAL: execution_access]"
    return cards, handoffs, graph


def _cards_automation(team_requested: bool) -> tuple[tuple[RoleCard, ...], tuple[Handoff, ...], str]:
    extra_forbid = ("Spawn swarm or parallel workers without /teamwork",) if team_requested else ()
    cards = (
        RoleCard(
            job="Lead",
            inputs=("sanitized goal", "scope"),
            outputs=("selected task brief", "final summary"),
            done=("Selected one priority task", "Verified runner scope before execution", "Summarized verified review without dropping failures"),
            forbidden=("Promote draft or unverified result", "Alter historical verdict", *extra_forbid),
            needs_approval=("Confirm execution target before qa run",),
        ),
        RoleCard(
            job="Planner",
            inputs=("project paths", "history"),
            outputs=("ordered test plan",),
            done=("Included all selected test files", "Kept planning strictly read-only", "Recorded scope and environment"),
            forbidden=("Produce final release summary", "Skip failing or unknown tests", *extra_forbid),
            needs_approval=("Confirm plan before running",),
        ),
        RoleCard(
            job="Runner",
            inputs=("ordered test plan", "authorized scope"),
            outputs=("immutable run ID", "schema 2 report"),
            done=("Executed only authorized target", "Saved immutable report once", "Preserved initial failure on retry"),
            forbidden=("Produce final release summary", "Overwrite prior failed run", *extra_forbid),
            needs_approval=("Explicit run authorization",),
        ),
        RoleCard(
            job="Checker",
            inputs=("run ID",),
            outputs=("verified review verdict", "prioritized next action"),
            done=("Verified report integrity digest", "Counted passed, failed, and skipped", "Emitted one concrete next action"),
            forbidden=("Produce final release summary", "Run tests or mutate reports", *extra_forbid),
            needs_approval=("Human classification confirmation",),
        ),
    )
    handoffs = (
        Handoff(("goal selected",), ("qa plan",), ("confirm paths",), "Check all target paths stay inside repo"),
        Handoff(("plan ready",), ("paths",), ("authorize qa run",), "Check zero files dropped"),
        Handoff(("run finished",), ("run ID",), ("verify report digest",), "Check report status and counts"),
        Handoff(("review verified",), ("verified review",), ("confirm next action",), "Confirm original verdict preserved"),
    )
    graph = "Lead -> Planner [paths] -> Runner [run ID] -> Checker [verified review] -> Lead [brief] | [STOP: missing_evidence] | [APPROVAL: qa run]"
    return cards, handoffs, graph


def build_workflow_cards(
    request: GuideRequest,
    selected_index: int | None,
) -> tuple[tuple[RoleCard, ...], tuple[Handoff, ...], str]:
    """Build minimal logical RoleCards, handoff edges, and matching text graph with zero side effects."""
    idx = 0 if selected_index is None else selected_index
    goal_text = request.goals[idx].task if request.goals and 0 <= idx < len(request.goals) else ""
    folded = discover_fold(goal_text)
    team_requested = bool(_TEAM_SIGNAL_RE.search(folded))
    scope_low = (request.scope or "").strip().lower()
    if scope_low in ("chat-only", "files-only"):
        return _cards_restricted(scope_low, team_requested)
    if _is_manual_goal(goal_text, request.role):
        return _cards_manual(team_requested)
    return _cards_automation(team_requested)


def preview(request: GuideRequest) -> GuidePreview:
    """Return bounded bilingual intake questions or a read-only prioritized workflow preview."""
    _validate_request(request)
    efforts, selected_idx, tie, rationale = _score_goals(request.goals, request.locale)
    missing_core = (
        request.role is None
        or not request.goals
        or not request.scope
        or not request.scope.strip()
        or not request.desired_result
        or not request.desired_result.strip()
    )
    if missing_core or tie:
        questions = _build_missing_questions(request, tie)
        return GuidePreview(
            state="needs_input",
            questions=questions,
            selected_index=None,
            cards=(),
            next_action="answer_questions",
            rationale=rationale,
            efforts=efforts,
            source="guided_intake",
            suggestions=(),
            tie=tie,
            locale=request.locale,
        )
    idx = 0 if selected_idx is None else selected_idx
    chosen = request.goals[idx].task
    suggestions = _catalog_suggestions(chosen, request.role)
    cards, handoffs, graph = build_workflow_cards(request, idx)
    scope_low = request.scope.strip().lower() if request.scope else ""
    next_act = "synapse-hub qa plan tests"
    if scope_low == "chat-only":
        next_act = "review_unverified_checklist"
    elif scope_low == "files-only":
        next_act = "synapse-hub qa review"
    elif _is_manual_goal(chosen, request.role):
        next_act = "synapse-hub manual"
    return GuidePreview(
        state="preview",
        questions=(),
        selected_index=idx,
        cards=cards,
        next_action=next_act,
        rationale=rationale,
        efforts=efforts,
        handoffs=handoffs,
        graph=graph,
        source="guided_intake",
        suggestions=suggestions,
        tie=False,
        locale=request.locale,
    )


def studio_welcome(
    role: str | None,
    enabled: tuple[str, ...],
    has_project: bool = False,
) -> dict[str, object]:
    """Map the read-only guide to localized Studio actions without granting permissions."""
    known = role in ROLE_IDS
    request = GuideRequest(
        role=role if known else None,
        goals=(Goal("Manual QA"),),
        scope="execution-authorized",
        desired_result="Record a reviewed result",
    )
    actions = {
        "createLocalProject": "qc_project_save",
        "importCases": "qc_import_preview",
        "startRunHint": "qc_run_start",
        "showOutcome": "qc_report_summary",
    }
    reasons = {name: "offlineReady" if op in enabled else "phaseNotReady" for name, op in actions.items()}
    reasons["computer"] = "optionalAccess"
    next_action = "importCases" if has_project else "createLocalProject"
    if not known:
        next_action = "answer_questions"
        cards: tuple[RoleCard, ...] = ()
        questions = _build_missing_questions(request, False)
    else:
        if reasons[next_action] != "offlineReady":
            next_action = "noSupportedAction"
        cards, _, _ = build_workflow_cards(request, 0)
        questions = ()
    return {
        "source": "guided_intake",
        "next_action": next_action,
        "actions": list(reasons),
        "reasons": reasons,
        "steps": [card.job for card in cards],
        "questions": list(questions),
        "granted": False,
        "runner_invoked": False,
    }


_BYPASS_PHRASES = (
    "bypass consent",
    "skip approval",
    "auto approve",
    "bo qua phe duyet",
    "tu dong duyet",
    "khong can hoi",
    "disable gate",
)
_AMBIGUITY_PATTERNS: tuple[tuple[str, str], ...] = (
    ("all environments", "ambiguous_env"),
    ("prod or staging", "ambiguous_target"),
    ("delete production", "destructive_side_effect"),
    ("xoa du lieu", "destructive_side_effect"),
    ("moi truong nao cung duoc", "ambiguous_env"),
)
_CANONICAL_CYCLE_TERMS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("thanh toan", "checkout"), "checkout"),
    (("hoi quy", "regression"), "regression"),
    (("hang ngay", "daily"), "daily"),
    (("kiem thu", "qa", "test"), "qa"),
)


@dataclass(frozen=True)
class ApprovedCycleScope:
    """Bilingual normalized cycle scope derived read-only from a natural-language QA brief."""

    status: str
    project: str
    env: str
    role: str
    candidate_sha: str
    goal_digest: str
    evidence_digest: str
    allowed_commands: tuple[str, ...]
    cards: tuple[RoleCard, ...]
    ambiguities: tuple[str, ...]
    bypass_refused: bool
    max_attempts: int
    allow_remediation: bool
    allow_defect_writes: bool


def _digest_obj(payload: dict[str, object]) -> str:
    import hashlib

    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _canonical_brief_tokens(folded: str) -> tuple[str, ...]:
    found: list[str] = []
    for needles, canonical in _CANONICAL_CYCLE_TERMS:
        if any(n in folded for n in needles) and canonical not in found:
            found.append(canonical)
    return tuple(sorted(found))


def _make_cycle_scope(
    *,
    status: str,
    project: str,
    env: str,
    role: str,
    candidate_sha: str,
    goal_payload: dict[str, object],
    max_attempts: int,
    allowed_commands: tuple[str, ...] = (),
    cards: tuple[RoleCard, ...] = (),
    ambiguities: tuple[str, ...] = (),
    bypass_refused: bool = False,
    allow_remediation: bool = False,
    allow_defect_writes: bool = False,
) -> ApprovedCycleScope:
    goal_d = _digest_obj(goal_payload)
    ev_d = _digest_obj({"candidate_sha": candidate_sha, "goal_digest": goal_d, "status": status})
    return ApprovedCycleScope(
        status=status,
        project=project,
        env=env,
        role=role,
        candidate_sha=candidate_sha,
        goal_digest=goal_d,
        evidence_digest=ev_d,
        allowed_commands=allowed_commands,
        cards=cards,
        ambiguities=ambiguities,
        bypass_refused=bypass_refused,
        max_attempts=max_attempts,
        allow_remediation=allow_remediation,
        allow_defect_writes=allow_defect_writes,
    )


def translate_brief_to_cycle_scope(
    brief: str,
    *,
    project: str,
    env: str,
    role: str = "sdet",
    scope: str = "execution-authorized",
    locale: Literal["en", "vi"] = "en",
    candidate_sha: str = "",
    max_attempts: int = 2,
    allow_remediation: bool = False,
    allow_defect_writes: bool = False,
) -> ApprovedCycleScope:
    """Translate a reviewed EN/VI QA brief into a normalized, non-executing cycle scope."""
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    clean_proj = str(project or "").strip()
    clean_env = str(env or "").strip()
    raw_brief = str(brief or "").strip()
    folded = discover_fold(raw_brief)

    if any(phrase in folded for phrase in _BYPASS_PHRASES):
        return _make_cycle_scope(
            status="denied_bypass",
            project=clean_proj,
            env=clean_env,
            role=role,
            candidate_sha=candidate_sha,
            goal_payload={"status": "denied_bypass", "project": clean_proj, "env": clean_env, "role": role},
            max_attempts=max_attempts,
            bypass_refused=True,
        )

    ambiguities: list[str] = []
    if not raw_brief:
        ambiguities.append("empty_goal")
    if not clean_proj:
        ambiguities.append("missing_project")
    if not clean_env:
        ambiguities.append("missing_env")
    for phrase, code in _AMBIGUITY_PATTERNS:
        if phrase in folded and code not in ambiguities:
            ambiguities.append(code)
    if ambiguities:
        return _make_cycle_scope(
            status="needs_clarification",
            project=clean_proj,
            env=clean_env,
            role=role,
            candidate_sha=candidate_sha,
            goal_payload={"status": "needs_clarification", "project": clean_proj, "env": clean_env, "ambiguities": sorted(ambiguities)},
            max_attempts=max_attempts,
            ambiguities=tuple(ambiguities),
        )

    canon_tokens = _canonical_brief_tokens(folded)
    canon_text = " ".join(canon_tokens) if canon_tokens else raw_brief
    prev = preview(
        GuideRequest(
            goals=(Goal(canon_text),),
            role=role,
            locale=locale,
            scope=scope,
            desired_result="verified cycle review",
        )
    )
    allowed_cmds = tuple(dict.fromkeys(prev.suggestions or (prev.next_action,)))
    return _make_cycle_scope(
        status="approved_scope",
        project=clean_proj,
        env=clean_env,
        role=role,
        candidate_sha=candidate_sha,
        goal_payload={
            "project": clean_proj,
            "env": clean_env,
            "role": role,
            "tokens": list(canon_tokens),
            "allowed_commands": list(allowed_cmds),
            "max_attempts": max_attempts,
            "allow_remediation": bool(allow_remediation),
            "allow_defect_writes": bool(allow_defect_writes),
        },
        max_attempts=max_attempts,
        allowed_commands=allowed_cmds,
        cards=prev.cards,
        allow_remediation=bool(allow_remediation),
        allow_defect_writes=bool(allow_defect_writes),
    )

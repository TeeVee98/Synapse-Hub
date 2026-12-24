# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Constrained locator candidate selection and single-literal patch validation."""
from __future__ import annotations

import ast
from collections.abc import Collection, Sequence
from dataclasses import dataclass
import difflib
import hashlib
from pathlib import Path
import re

from tools.orchestration.qa_diagnosis import Diagnosis
from tools.orchestration.qa_execution import confined

SUPPORTED_RUNNERS: frozenset[str] = frozenset({"playwright", "pytest-playwright"})
MIN_MATCH_SCORE = 0.70
MIN_WINNER_MARGIN = 0.15

_BASE_PAGE_NAMES = frozenset({
    "basepage.ts",
    "basepage.js",
    "basepage.py",
    "base_page.py",
    "base_page.ts",
    "base_page.js",
    "base.page.ts",
    "base.page.js",
})
_UNMASKED_HTML_RE = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(\s+[^>]*)?>")
_SENSITIVE_DOM_RE = re.compile(
    r"""(?ix)(?:bearer\s+\S+|-----begin[^-]*private\s+key|"""
    r"""(?:password|passwd|pwd|secret|api[_-]?key|authorization|token)\s*[:=]\s*\S+|"""
    r"""(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{8,}|"""
    r"""[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})"""
)
_UNSAFE_FORCED_RE = re.compile(
    r"(?i)(?:\bforce\s*[:=]\s*true\b|waitForTimeout\s*\(|wait_for_timeout\s*\(|"
    r"\btime\.sleep\s*\(|\bThread\.sleep\s*\()"
)
_DISABLED_ASSERT_RE = re.compile(
    r"(?i)(?:\bpytest\.skip\s*\(|\bpytest\.xfail\s*\(|\btest\.skip\s*\(|\btest\.fixme\s*\(|"
    r"\.skip\s*\(|\bunittest\.skip)"
)
_BRITTLE_XPATH_RE = re.compile(
    r"(?i)(?:\bxpath\s*=|//[^\s'\"`]+\[\d+\]|:nth-child\s*\(|:nth-of-type\s*\()"
)
_ASSERT_LINE_RE = re.compile(r"^\s*(?:await\s+)?(?:assert\b|expect\s*\()")
_FIELD_WEIGHTS: tuple[tuple[str, float], ...] = (
    ("role", 0.25),
    ("label", 0.30),
    ("name", 0.30),
    ("testid", 0.35),
    ("placeholder", 0.20),
    ("context", 0.15),
    ("frame", 0.25),
    ("component", 0.25),
)


@dataclass(frozen=True)
class DomNode:
    """Masked DOM/accessibility tree node captured from a trusted reproduction."""

    node_id: str
    role: str = ""
    label: str = ""
    name: str = ""
    testid: str = ""
    placeholder: str = ""
    context: str = ""
    visible: bool = True
    enabled: bool = True
    frame: str = "main"
    component: str = ""


@dataclass(frozen=True)
class BrokenLocatorSpec:
    """Semantic descriptor of the stale locator being considered for repair."""

    old_locator: str
    role: str = ""
    label: str = ""
    name: str = ""
    testid: str = ""
    placeholder: str = ""
    context: str = ""
    frame: str = "main"
    component: str = ""


@dataclass(frozen=True)
class LocatorCandidate:
    """Immutable constrained locator repair candidate and eligibility decision."""

    target: str
    old_hash: str
    patch_hash: str
    eligible: bool
    runner: str = ""
    old_locator: str = ""
    new_locator: str = ""
    strategy: str = ""
    match_score: float = 0.0
    reasons: tuple[str, ...] = ()
    patched_source: str = ""
    base_revision: str = ""
    source_digest: str = ""
    span: tuple[int, int] = (0, 0)


@dataclass(frozen=True)
class VerifiedTarget:
    """Live browser uniqueness/visibility/enabledness receipt without clicking."""

    revision: str
    target_digest: str
    accepted: bool
    reason: str = ""
    match_count: int = 0
    frame: str = "main"
    component: str = ""


@dataclass(frozen=True)
class BoundPatch:
    """Source-binding verification receipt refusing stale or widened patches."""

    revision: str
    source_digest: str
    accepted: bool
    span: tuple[int, int] = (0, 0)
    reason: str = ""


def _short_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _reject(
    target: str,
    runner: str,
    old_locator: str,
    *reasons: str,
    score: float = 0.0,
) -> LocatorCandidate:
    return LocatorCandidate(
        target=target,
        old_hash=_short_hash(old_locator),
        patch_hash=_short_hash(""),
        eligible=False,
        runner=runner,
        old_locator=old_locator,
        match_score=round(score, 4),
        reasons=tuple(reasons),
    )


def _is_test_file(path: Path) -> bool:
    name = path.name.lower()
    if name.startswith("test_") and name.endswith(".py"):
        return True
    if name.endswith("_test.py"):
        return True
    return any(name.endswith(sfx) for sfx in (".spec.ts", ".spec.js", ".spec.mjs", ".spec.mts"))


def _has_unmasked_dom(nodes: Sequence[DomNode]) -> bool:
    for node in nodes:
        for val in (node.node_id, node.role, node.label, node.name, node.testid, node.placeholder, node.context, node.frame, node.component):
            if val and (_UNMASKED_HTML_RE.search(val) or _SENSITIVE_DOM_RE.search(val)):
                return True
    return False


def _score_node(spec: BrokenLocatorSpec, node: DomNode) -> float:
    if not node.visible or not node.enabled:
        return 0.0
    want_frame = spec.frame.strip().lower()
    if want_frame and want_frame != node.frame.strip().lower():
        return 0.0
    want_comp = spec.component.strip().lower()
    if want_comp and want_comp != node.component.strip().lower():
        return 0.0
    total_weight = 0.0
    matched_weight = 0.0
    for field_name, weight in _FIELD_WEIGHTS:
        want = str(getattr(spec, field_name)).strip().lower()
        if not want:
            continue
        total_weight += weight
        got = str(getattr(node, field_name)).strip().lower()
        if got == want:
            matched_weight += weight
    if total_weight <= 0.0:
        return 0.0
    return matched_weight / total_weight


def _extract_receiver_prefix(old_locator: str) -> str:
    for prefix in ("this.page.", "self.page.", "page."):
        if old_locator.startswith(prefix):
            return prefix
    return ""


def _quote_ts(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


def _quote_py(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _synthesize_locator(node: DomNode, runner: str, old_locator: str) -> tuple[str, str]:
    prefix = _extract_receiver_prefix(old_locator)
    is_py = runner == "pytest-playwright"
    frame_val = node.frame.strip()
    comp_val = node.component.strip()
    if frame_val and frame_val.lower() != "main":
        prefix += f"frame_locator({_quote_py(frame_val)})." if is_py else f"frameLocator({_quote_ts(frame_val)})."
    if comp_val:
        prefix += f"locator({_quote_py(comp_val)})." if is_py else f"locator({_quote_ts(comp_val)})."
    if node.role and node.name:
        if is_py:
            return "role", f"{prefix}get_by_role({_quote_py(node.role)}, name={_quote_py(node.name)}, exact=True)"
        return "role", f"{prefix}getByRole({_quote_ts(node.role)}, {{ name: {_quote_ts(node.name)}, exact: true }})"
    if node.label:
        if is_py:
            return "label", f"{prefix}get_by_label({_quote_py(node.label)}, exact=True)"
        return "label", f"{prefix}getByLabel({_quote_ts(node.label)}, {{ exact: true }})"
    if node.testid:
        if is_py:
            return "testid", f"{prefix}get_by_test_id({_quote_py(node.testid)})"
        return "testid", f"{prefix}getByTestId({_quote_ts(node.testid)})"
    if node.placeholder:
        if is_py:
            return "placeholder", f"{prefix}get_by_placeholder({_quote_py(node.placeholder)}, exact=True)"
        return "placeholder", f"{prefix}getByPlaceholder({_quote_ts(node.placeholder)}, {{ exact: true }})"
    return "", ""


def _is_expect_root(node: ast.AST) -> bool:
    cur: ast.AST = node
    while True:
        if isinstance(cur, ast.Name):
            return cur.id == "expect"
        if isinstance(cur, ast.Call):
            cur = cur.func
        elif isinstance(cur, ast.Attribute):
            cur = cur.value
        else:
            return False


def _extract_assertions(src: str) -> list[str]:
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return [
            re.sub(r"\s+", " ", line.strip())
            for line in src.splitlines()
            if _ASSERT_LINE_RE.match(line)
        ]
    nested_calls: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Call):
            nested_calls.add(id(node.func.value))
    out = [
        ast.dump(node)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assert)
        or (isinstance(node, ast.Call) and id(node) not in nested_calls and _is_expect_root(node))
    ]
    return sorted(out)


def verify_unchanged_assertions(before_test_src: str, after_test_src: str) -> bool:
    """Confirm business assertions exist and remain identical across a repair."""
    before = _extract_assertions(before_test_src)
    after = _extract_assertions(after_test_src)
    return bool(before) and before == after


def _check_python_ast_equivalence(old_source: str, new_source: str, old_locator: str, new_locator: str) -> str | None:
    try:
        old_tree = ast.parse(old_source)
        new_tree = ast.parse(new_source)
    except SyntaxError:
        return "python_syntax_invalid"
    normalized_old = old_source.replace(old_locator, new_locator, 1)
    try:
        expected_tree = ast.parse(normalized_old)
    except SyntaxError:
        return "python_syntax_invalid"
    if ast.dump(expected_tree) != ast.dump(new_tree):
        return "arbitrary_diff"
    if ast.dump(old_tree) == ast.dump(new_tree):
        return "no_effective_change"
    return None


def _check_unsafe_diff_line(old_line: str, new_line: str, old_locator: str, new_locator: str) -> list[str]:
    reasons: list[str] = []
    if _DISABLED_ASSERT_RE.search(new_line):
        reasons.append("disabled_assertion")
    if _UNSAFE_FORCED_RE.search(new_line):
        reasons.append("forced_click_or_sleep_forbidden")
    if _BRITTLE_XPATH_RE.search(new_line):
        reasons.append("brittle_xpath_forbidden")
    if _ASSERT_LINE_RE.match(old_line) or _ASSERT_LINE_RE.match(new_line):
        reasons.append("business_assertion_modified")
    if old_line.replace(old_locator, new_locator, 1) != new_line:
        reasons.append("arbitrary_diff")
    return reasons


def validate_locator_patch(
    old_source: str,
    new_source: str,
    *,
    runner: str,
    old_locator: str,
    new_locator: str,
) -> tuple[bool, tuple[str, ...]]:
    """Validate that a patch edits only one locator literal without unsafe patterns."""
    if not old_source or not new_source:
        return False, ("empty_source",)
    old_lines = old_source.splitlines()
    new_lines = new_source.splitlines()
    if len(old_lines) != len(new_lines):
        return False, ("arbitrary_diff",)
    changed = [
        (old_ln, new_ln)
        for old_ln, new_ln in zip(old_lines, new_lines)
        if old_ln != new_ln
    ]
    if len(changed) != 1:
        return False, ("arbitrary_diff" if len(changed) > 1 else "no_effective_change",)
    old_line, new_line = changed[0]
    reasons = _check_unsafe_diff_line(old_line, new_line, old_locator, new_locator)
    if runner == "pytest-playwright" and "disabled_assertion" not in reasons:
        ast_err = _check_python_ast_equivalence(old_source, new_source, old_locator, new_locator)
        if ast_err and ast_err not in reasons:
            reasons.append(ast_err)
    return (not reasons), tuple(reasons)


def _check_preconditions(
    root: Path,
    target: str,
    runner: str,
    spec: BrokenLocatorSpec,
    dom_nodes: Sequence[DomNode],
    diagnosis: Diagnosis | None,
    reviewed_page_objects: Collection[str] | None,
    trusted_reproduction: bool,
) -> tuple[Path | None, tuple[str, ...]]:
    if runner not in SUPPORTED_RUNNERS:
        return None, ("unsupported_driver",)
    if not trusted_reproduction:
        return None, ("untrusted_reproduction",)
    if diagnosis is not None and diagnosis.category != "automation":
        return None, (f"diagnosis_not_automation:{diagnosis.category}",)
    if not spec.old_locator.strip():
        return None, ("missing_old_locator",)
    try:
        resolved = confined(root, target)
    except ValueError:
        return None, ("invalid_target_path",)
    if resolved.name.lower() in _BASE_PAGE_NAMES:
        return None, ("shared_base_page_forbidden",)
    if _is_test_file(resolved):
        return None, ("not_page_object",)
    normalized_target = target.replace("\\", "/")
    if reviewed_page_objects is not None:
        allowed = {item.replace("\\", "/") for item in reviewed_page_objects}
        if normalized_target not in allowed:
            return None, ("unreviewed_page_object",)
    if not dom_nodes:
        return None, ("empty_dom",)
    if _has_unmasked_dom(dom_nodes):
        return None, ("unmasked_dom_data",)
    if not resolved.is_file():
        return None, ("target_missing",)
    return resolved, ()


def _pick_unique_node(spec: BrokenLocatorSpec, dom_nodes: Sequence[DomNode]) -> tuple[DomNode | None, float, str | None]:
    scored = sorted(
        ((_score_node(spec, node), node) for node in dom_nodes),
        key=lambda item: (-item[0], item[1].node_id),
    )
    best_score, best_node = scored[0]
    if best_score < MIN_MATCH_SCORE:
        return None, best_score, "no_confident_match"
    if len(scored) > 1 and (best_score - scored[1][0]) < MIN_WINNER_MARGIN:
        return None, best_score, "ambiguous_target"
    return best_node, best_score, None


def _node_matches_strategy(item: DomNode, node: DomNode, strategy: str) -> bool:
    if not item.visible or not item.enabled:
        return False
    if item.frame != node.frame:
        return False
    if node.component and item.component != node.component:
        return False
    if strategy == "role":
        return item.role.strip().lower() == node.role.strip().lower() and item.name.strip().lower() == node.name.strip().lower()
    if strategy == "label":
        return item.label.strip().lower() == node.label.strip().lower()
    if strategy == "testid":
        return item.testid.strip().lower() == node.testid.strip().lower()
    if strategy == "placeholder":
        return item.placeholder.strip().lower() == node.placeholder.strip().lower()
    return False


def _strategy_matches_count(node: DomNode, strategy: str, dom_nodes: Sequence[DomNode]) -> int:
    return sum(1 for item in dom_nodes if _node_matches_strategy(item, node, strategy))


def _changed_span(old_source: str, new_source: str) -> tuple[int, int]:
    for idx, (o_line, n_line) in enumerate(zip(old_source.splitlines(), new_source.splitlines()), start=1):
        if o_line != n_line:
            return (idx, idx)
    return (0, 0)


def verify_locator_in_browser(
    page: object,
    *,
    role: str = "",
    name: str = "",
    label: str = "",
    testid: str = "",
    placeholder: str = "",
    frame: str = "main",
    component: str = "",
    trusted_origins: Collection[str] | None = None,
    revision: str = "",
) -> VerifiedTarget:
    """Verify exact target uniqueness, visibility and enabled state in a real browser page."""
    url = str(getattr(page, "url", "") or "")
    if trusted_origins is not None and not any(url.startswith(orig) for orig in trusted_origins):
        return VerifiedTarget(revision=revision, target_digest="", accepted=False, reason="untrusted_origin", frame=frame, component=component)
    scope: object = page if frame == "main" else getattr(page, "frame_locator")(frame)
    if component:
        scope = getattr(scope, "locator")(component)
    if role and name:
        loc = getattr(scope, "get_by_role")(role, name=name, exact=True)
    elif label:
        loc = getattr(scope, "get_by_label")(label, exact=True)
    elif testid:
        loc = getattr(scope, "get_by_test_id")(testid)
    elif placeholder:
        loc = getattr(scope, "get_by_placeholder")(placeholder, exact=True)
    else:
        return VerifiedTarget(revision=revision, target_digest="", accepted=False, reason="missing_selector_spec", frame=frame, component=component)
    count = int(loc.count())
    digest = _short_hash(f"{revision}|{frame}|{component}|{role}|{name}|{label}|{testid}|{placeholder}")
    if count == 0:
        return VerifiedTarget(revision=revision, target_digest=digest, accepted=False, reason="target_not_found", match_count=0, frame=frame, component=component)
    if count > 1:
        return VerifiedTarget(revision=revision, target_digest=digest, accepted=False, reason="ambiguous_target", match_count=count, frame=frame, component=component)
    if not bool(loc.is_visible()):
        return VerifiedTarget(revision=revision, target_digest=digest, accepted=False, reason="target_hidden", match_count=1, frame=frame, component=component)
    if not bool(loc.is_enabled()):
        return VerifiedTarget(revision=revision, target_digest=digest, accepted=False, reason="target_disabled", match_count=1, frame=frame, component=component)
    return VerifiedTarget(revision=revision, target_digest=digest, accepted=True, reason="verified_unique_browser_target", match_count=1, frame=frame, component=component)


def verify_bound_patch(
    root: Path,
    candidate: LocatorCandidate,
    *,
    expected_revision: str | None = None,
) -> BoundPatch:
    """Confirm candidate patch remains bound to the exact unchanged source file and revision."""
    if not candidate.eligible or not candidate.patched_source:
        return BoundPatch(revision=candidate.base_revision, source_digest="", accepted=False, span=candidate.span, reason="candidate_ineligible")
    if expected_revision is not None and candidate.base_revision and candidate.base_revision != expected_revision:
        return BoundPatch(revision=expected_revision, source_digest=candidate.source_digest, accepted=False, span=candidate.span, reason="stale_base_revision")
    try:
        target_path = confined(Path(root).resolve(), candidate.target)
    except ValueError:
        return BoundPatch(revision=candidate.base_revision, source_digest="", accepted=False, span=candidate.span, reason="invalid_target_path")
    if not target_path.is_file():
        return BoundPatch(revision=candidate.base_revision, source_digest="", accepted=False, span=candidate.span, reason="target_missing")
    current_digest = hashlib.sha256(target_path.read_bytes()).hexdigest()
    if candidate.source_digest and current_digest != candidate.source_digest:
        return BoundPatch(revision=candidate.base_revision, source_digest=current_digest, accepted=False, span=candidate.span, reason="stale_source_digest")
    current_src = target_path.read_text(encoding="utf-8")
    valid, reasons = validate_locator_patch(
        current_src, candidate.patched_source,
        runner=candidate.runner, old_locator=candidate.old_locator, new_locator=candidate.new_locator,
    )
    if not valid:
        return BoundPatch(revision=candidate.base_revision, source_digest=current_digest, accepted=False, span=candidate.span, reason=reasons[0] if reasons else "patch_invalid")
    span = _changed_span(current_src, candidate.patched_source)
    if candidate.span != (0, 0) and span != candidate.span:
        return BoundPatch(revision=candidate.base_revision, source_digest=current_digest, accepted=False, span=span, reason="widened_patch_span")
    return BoundPatch(revision=candidate.base_revision, source_digest=current_digest, accepted=True, span=span, reason="bound_source_verified")


def select_locator_candidate(
    root: Path,
    *,
    target: str,
    runner: str,
    spec: BrokenLocatorSpec,
    dom_nodes: Sequence[DomNode],
    diagnosis: Diagnosis | None = None,
    reviewed_page_objects: Collection[str] | None = None,
    trusted_reproduction: bool = True,
    base_revision: str = "",
) -> LocatorCandidate:
    """Select one unambiguous, policy-compliant locator candidate without mutating disk."""
    resolved, err_reasons = _check_preconditions(
        root, target, runner, spec, dom_nodes, diagnosis, reviewed_page_objects, trusted_reproduction
    )
    if resolved is None:
        return _reject(target, runner, spec.old_locator, *err_reasons)

    raw_bytes = resolved.read_bytes()
    source_digest = hashlib.sha256(raw_bytes).hexdigest()
    old_source = raw_bytes.decode("utf-8")
    if old_source.count(spec.old_locator) != 1:
        reason = "old_locator_not_found" if spec.old_locator not in old_source else "ambiguous_old_locator"
        return _reject(target, runner, spec.old_locator, reason)

    best_node, best_score, pick_err = _pick_unique_node(spec, dom_nodes)
    if best_node is None:
        return _reject(target, runner, spec.old_locator, pick_err or "no_confident_match", score=best_score)

    strategy, new_locator = _synthesize_locator(best_node, runner, spec.old_locator)
    if not new_locator:
        return _reject(target, runner, spec.old_locator, "unsupported_dom_node", score=best_score)
    if _strategy_matches_count(best_node, strategy, dom_nodes) != 1:
        return _reject(target, runner, spec.old_locator, "ambiguous_target", score=best_score)

    new_source = old_source.replace(spec.old_locator, new_locator, 1)
    valid, patch_reasons = validate_locator_patch(
        old_source, new_source, runner=runner, old_locator=spec.old_locator, new_locator=new_locator
    )
    if not valid:
        return _reject(target, runner, spec.old_locator, *patch_reasons, score=best_score)

    diff_text = "".join(
        difflib.unified_diff(
            old_source.splitlines(keepends=True),
            new_source.splitlines(keepends=True),
            fromfile=f"a/{target}",
            tofile=f"b/{target}",
        )
    )
    return LocatorCandidate(
        target=target.replace("\\", "/"),
        old_hash=_short_hash(spec.old_locator),
        patch_hash=_short_hash(diff_text),
        eligible=True,
        runner=runner,
        old_locator=spec.old_locator,
        new_locator=new_locator,
        strategy=strategy,
        match_score=round(best_score, 4),
        reasons=("verified_single_target",),
        patched_source=new_source,
        base_revision=base_revision,
        source_digest=source_digest,
        span=_changed_span(old_source, new_source),
    )


def apply_candidate_to_sandbox(sandbox_root: Path, candidate: LocatorCandidate) -> Path:
    """Apply an eligible, source-bound candidate patch strictly inside a disposable sandbox root."""
    if not candidate.eligible or not candidate.patched_source:
        raise ValueError("Cannot apply an ineligible locator candidate")
    target_path = confined(sandbox_root.resolve(), candidate.target)
    if target_path.name.lower() in _BASE_PAGE_NAMES:
        raise ValueError("Cannot modify shared BasePage in sandbox")
    if not target_path.is_file():
        raise ValueError(f"Sandbox target file missing: {candidate.target}")
    bound = verify_bound_patch(sandbox_root, candidate)
    if not bound.accepted:
        raise ValueError(f"Stale source binding: {bound.reason}")
    target_path.write_text(candidate.patched_source, encoding="utf-8", newline="\n")
    return target_path

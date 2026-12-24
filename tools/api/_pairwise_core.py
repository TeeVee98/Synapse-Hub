# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""PICT-grade constraint-aware pairwise solver and feature/sprint matrix planner."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess  # Bounded PICT binary invocation with shell=False (owner:@TeeVee98 review:2027-06-30)  # nosec B404
import tempfile
from typing import Dict, List, Mapping, Optional, Sequence, Set, Tuple, Union

ScalarValue = Union[str, int, float, bool]
TupleKey = Tuple[Tuple[str, ScalarValue], ...]
SCHEMA_VERSION, MAX_DSL_DEPTH, MAX_DSL_TOKENS, PICT_TIMEOUT_SEC = "1.0.0", 32, 256, 30
VALID_BACKENDS = ("stdlib", "pict", "auto")
VALID_PLATFORMS = ("web", "mobile", "desktop")
_KEYWORDS = frozenset({"IF", "THEN", "ELSE", "AND", "OR", "NOT", "IN", "TRUE", "FALSE"})
_TOKEN_RE = re.compile(
    r"""\s*(?:(?P<BRACKET>\[[A-Za-z_][A-Za-z0-9_.-]*\])|(?P<STRING>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|(?P<OP><>|!=|<=|>=|=|<|>)|(?P<NUMBER>-?\d+(?:\.\d+)?)|(?P<IDENT>[A-Za-z_][A-Za-z0-9_-]*)|(?P<LPAREN>\()|(?P<RPAREN>\))|(?P<LBRACE>\{)|(?P<RBRACE>\})|(?P<COMMA>,)|(?P<SEMI>;))""",
    re.VERBOSE,
)
_CELL_SLUG_RE = re.compile(r"[^a-z0-9]+")


class ConstraintSyntaxError(ValueError):
    """Raised when a declarative constraint expression cannot be parsed safely."""


class UnsatisfiableConstraintError(ValueError):
    """Raised when constraints or seeds admit zero valid test configurations."""


class ApprovalRequiredError(ValueError):
    """Raised when config emission is attempted on an unapproved or tampered matrix."""


@dataclass(frozen=True)
class ConstraintRuleDTO:
    raw: str
    ast_kind: str
    referenced_params: Tuple[str, ...]


@dataclass(frozen=True)
class _ExprNode:
    kind: str
    param: str = ""
    op: str = ""
    value: ScalarValue = ""
    values: Tuple[ScalarValue, ...] = ()
    children: Tuple[_ExprNode, ...] = ()


@dataclass(frozen=True)
class CompiledConstraint:
    rule: ConstraintRuleDTO
    node_kind: str
    raw: str
    root: _ExprNode


@dataclass(frozen=True)
class PairwiseRequestDTO:
    parameters: Tuple[Tuple[str, Tuple[ScalarValue, ...]], ...]
    constraints: Tuple[str, ...] = ()
    seeds: Tuple[Tuple[Tuple[str, ScalarValue], ...], ...] = ()
    weights: Tuple[Tuple[str, Tuple[Tuple[ScalarValue, float], ...]], ...] = ()
    submodels: Tuple[Tuple[Tuple[str, ...], int], ...] = ()
    negative_values: Tuple[Tuple[str, Tuple[ScalarValue, ...]], ...] = ()
    strength: int = 2
    rng_seed: Optional[int] = None
    backend: str = "stdlib"
    node_budget: int = 50000


@dataclass(frozen=True)
class PairwiseResultDTO:
    total_full_permutations: int
    valid_pairs_count: int
    excluded_pairs_count: int
    pairwise_test_count: int
    reduction_pct: float
    backend_used: str
    test_cases: Tuple[Tuple[Tuple[str, ScalarValue], ...], ...]


@dataclass(frozen=True)
class FeatureRiskDTO:
    feature: str
    platforms: Tuple[str, ...]
    required_engines: Tuple[str, ...]
    risk_tier: str
    rationale: str


@dataclass(frozen=True)
class MatrixCellDTO:
    cell_id: str
    platform: str
    os: str
    browser_or_runtime: str
    target_engine: str
    device_or_profile: str
    viewport_or_arch: str
    tier: str
    runner_os: str
    coverage_reason: str
    why_selected: Tuple[str, ...]


@dataclass(frozen=True)
class MatrixStatsDTO:
    total_full_permutations: int
    valid_pairs_count: int
    excluded_pairs_count: int
    cell_count: int
    reduction_pct: float
    tier1_count: int
    tier2_count: int
    tier3_count: int


@dataclass(frozen=True)
class CompatibilityMatrixDTO:
    schema_version: str
    kind: str
    project_name: str
    platforms: Tuple[str, ...]
    features: Tuple[str, ...]
    sprint_id: Optional[str]
    approved: bool
    approved_at: Optional[str]
    baseline_sha256: Optional[str]
    cells: Tuple[MatrixCellDTO, ...]
    excluded_rules: Tuple[str, ...]
    stats: MatrixStatsDTO


FEATURE_RISK_CATALOG: Dict[str, FeatureRiskDTO] = {
    "auth_sso": FeatureRiskDTO("auth_sso", ("web", "mobile"), ("playwright:chromium", "native:safari"), "tier1", "Cross-site cookies, ITP, and OAuth redirect behavior differ across engines."),
    "payment": FeatureRiskDTO("payment", ("web", "mobile"), ("playwright:chromium", "native:safari"), "tier1", "Checkout, 3DS iframes, and autofill require real Safari and Chromium verification."),
    "apple_pay": FeatureRiskDTO("apple_pay", ("web", "mobile"), ("native:safari", "appium:xcuitest"), "tier1", "Apple Pay JS and PassKit only execute on real macOS/iOS Safari or XCUITest."),
    "media_webrtc": FeatureRiskDTO("media_webrtc", ("web", "mobile"), ("playwright:chromium", "playwright:firefox", "native:safari"), "tier1", "Codecs, autoplay policies, and camera/mic permissions vary by browser and OS."),
    "file_upload": FeatureRiskDTO("file_upload", ("web", "desktop"), ("playwright:chromium", "native:edge", "desktop:windows"), "tier2", "OS file dialogs, drag-drop paths, and MIME checks vary across platforms."),
    "biometric": FeatureRiskDTO("biometric", ("mobile",), ("appium:xcuitest", "appium:uiautomator2"), "tier1", "Face ID/Touch ID and BiometricPrompt require native mobile engines."),
    "push_notifications": FeatureRiskDTO("push_notifications", ("mobile", "web"), ("appium:xcuitest", "appium:uiautomator2"), "tier1", "APNs and FCM permission prompts differ between iOS and Android."),
    "deep_link": FeatureRiskDTO("deep_link", ("mobile",), ("appium:xcuitest", "appium:uiautomator2"), "tier2", "Universal Links and Android App Links behave differently per OS."),
    "native_window": FeatureRiskDTO("native_window", ("desktop",), ("desktop:windows", "desktop:macos", "desktop:linux"), "tier1", "Window chrome, menus, DPI scaling, and tray APIs are OS-native."),
    "ipc_bridge": FeatureRiskDTO("ipc_bridge", ("desktop",), ("desktop:windows", "desktop:macos"), "tier1", "IPC serialization and sandbox permissions differ between Windows and macOS."),
    "offline_sync": FeatureRiskDTO("offline_sync", ("web", "mobile", "desktop"), ("playwright:chromium", "appium:uiautomator2", "desktop:windows"), "tier2", "Service worker, SQLite, and offline reconnect logic vary across runtimes."),
    "i18n_rtl": FeatureRiskDTO("i18n_rtl", ("web", "mobile", "desktop"), ("playwright:chromium", "playwright:webkit"), "tier2", "Font metrics, line wrapping, and RTL direction need cross-engine layout checks."),
    "responsive_ui": FeatureRiskDTO("responsive_ui", ("web",), ("playwright:chromium", "playwright:webkit"), "tier2", "Viewport breakpoints and mobile touch targets need desktop and mobile profiles."),
    "accessibility": FeatureRiskDTO("accessibility", ("web", "desktop"), ("playwright:chromium", "desktop:windows"), "tier2", "Keyboard focus order and screen reader trees vary across OS/browser stacks."),
}

_FILE_FEATURE_RULES: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (("payment", "checkout", "billing", "stripe"), "payment"),
    (("apple_pay", "applepay", "passkit"), "apple_pay"),
    (("auth", "login", "sso", "oauth", "session"), "auth_sso"),
    (("webrtc", "video", "audio", "media", "camera"), "media_webrtc"),
    (("upload", "export", "download", "attachment"), "file_upload"),
    (("faceid", "biometric", "touchid", "keystore"), "biometric"),
    (("push", "notif", "fcm", "apns"), "push_notifications"),
    (("deeplink", "deep_link", "applink", "universal"), "deep_link"),
    (("window", "tray", "dpi", "tauri", "electron", "desktop"), "native_window"),
    (("ipc", "bridge", "preload", "invoke"), "ipc_bridge"),
    (("offline", "sync", "sw.js", "service-worker"), "offline_sync"),
    (("i18n", "locale", "rtl", "translation"), "i18n_rtl"),
    (("css", "layout", "responsive", "theme"), "responsive_ui"),
    (("aria", "a11y", "accessibility"), "accessibility"),
)


@dataclass(frozen=True)
class _Token:
    kind: str
    value: str


def _tokenize_dsl(raw: str) -> List[_Token]:
    text = raw.strip()
    if not text:
        raise ConstraintSyntaxError("Constraint expression cannot be empty")
    tokens: List[_Token] = []
    pos = 0
    while pos < len(text):
        match = _TOKEN_RE.match(text, pos)
        if not match or match.end() == pos:
            snippet = text[pos : pos + 20]
            raise ConstraintSyntaxError(f"Unexpected token near {snippet!r}")
        pos = match.end()
        kind = match.lastgroup or ""
        lexeme = match.group(kind)
        if kind == "IDENT":
            upper = lexeme.upper()
            tokens.append(_Token(upper, upper) if upper in _KEYWORDS else _Token("IDENT", lexeme))
        elif kind == "BRACKET":
            tokens.append(_Token("IDENT", lexeme[1:-1]))
        else:
            tokens.append(_Token(kind, lexeme))
        if len(tokens) > MAX_DSL_TOKENS:
            raise ConstraintSyntaxError(f"Constraint exceeds max token limit ({MAX_DSL_TOKENS})")
    if tokens and tokens[-1].kind == "SEMI":
        tokens.pop()
    if not tokens:
        raise ConstraintSyntaxError("Constraint expression contains no clauses")
    if any(tok.kind == "SEMI" for tok in tokens):
        raise ConstraintSyntaxError("Multiple semicolon-separated statements are not allowed")
    return tokens


def _parse_literal(tok: _Token) -> ScalarValue:
    if tok.kind == "STRING":
        return tok.value[1:-1].replace('\\"', '"').replace("\\'", "'").replace("\\\\", "\\")
    if tok.kind == "NUMBER":
        return float(tok.value) if "." in tok.value else int(tok.value)
    if tok.kind in ("TRUE", "FALSE"):
        return tok.kind == "TRUE"
    raise ConstraintSyntaxError(f"Expected literal value, got {tok.value!r}")


class _ConstraintParser:
    def __init__(self, tokens: Sequence[_Token], valid_params: Optional[Set[str]]) -> None:
        self._tokens, self._pos, self._depth = tokens, 0, 0
        self._valid_params = valid_params
        self.params: Set[str] = set()

    def _peek(self) -> Optional[_Token]:
        return self._tokens[self._pos] if self._pos < len(self._tokens) else None

    def _take(self, expected: Optional[str] = None) -> _Token:
        tok = self._peek()
        if tok is None:
            raise ConstraintSyntaxError(f"Unexpected end of constraint (expected {expected or 'token'})")
        if expected and tok.kind != expected:
            raise ConstraintSyntaxError(f"Expected {expected}, got {tok.value!r}")
        self._pos += 1
        return tok

    def _enter(self) -> None:
        self._depth += 1
        if self._depth > MAX_DSL_DEPTH:
            raise ConstraintSyntaxError(f"Constraint nesting exceeds max depth ({MAX_DSL_DEPTH})")

    def parse(self) -> _ExprNode:
        tok = self._peek()
        node = self._parse_if() if (tok and tok.kind == "IF") else self._parse_or()
        trailing = self._peek()
        if trailing is not None:
            raise ConstraintSyntaxError(f"Unexpected trailing token {trailing.value!r}")
        return node

    def _parse_if(self) -> _ExprNode:
        self._enter()
        self._take("IF")
        cond = self._parse_or()
        self._take("THEN")
        then_expr = self._parse_or()
        nxt = self._peek()
        if nxt and nxt.kind == "ELSE":
            self._take("ELSE")
            else_expr = self._parse_or()
            self._depth -= 1
            return _ExprNode(kind="if_then_else", children=(cond, then_expr, else_expr))
        self._depth -= 1
        return _ExprNode(kind="if_then", children=(cond, then_expr))

    def _parse_or(self) -> _ExprNode:
        left = self._parse_and()
        while (nxt := self._peek()) and nxt.kind == "OR":
            self._take("OR")
            left = _ExprNode(kind="or", children=(left, self._parse_and()))
        return left

    def _parse_and(self) -> _ExprNode:
        left = self._parse_not()
        while (nxt := self._peek()) and nxt.kind == "AND":
            self._take("AND")
            left = _ExprNode(kind="and", children=(left, self._parse_not()))
        return left

    def _parse_not(self) -> _ExprNode:
        nxt = self._peek()
        if nxt and nxt.kind == "NOT":
            self._enter()
            self._take("NOT")
            child = self._parse_not()
            self._depth -= 1
            return _ExprNode(kind="not", children=(child,))
        return self._parse_primary()

    def _parse_primary(self) -> _ExprNode:
        tok = self._peek()
        if tok is None:
            raise ConstraintSyntaxError("Unexpected end of expression")
        if tok.kind == "LPAREN":
            self._enter()
            self._take("LPAREN")
            inner = self._parse_or()
            self._take("RPAREN")
            self._depth -= 1
            return inner
        if tok.kind != "IDENT":
            raise ConstraintSyntaxError(f"Expected parameter name, got {tok.value!r}")
        param = self._take("IDENT").value
        if self._valid_params is not None and param not in self._valid_params:
            raise ConstraintSyntaxError(f"Unknown parameter {param!r} in constraint")
        self.params.add(param)
        op_tok = self._take()
        if op_tok.kind == "IN":
            return self._parse_in(param)
        if op_tok.kind != "OP":
            raise ConstraintSyntaxError(f"Expected operator after {param!r}, got {op_tok.value!r}")
        return _ExprNode(kind="cmp", param=param, op=op_tok.value, value=_parse_literal(self._take()))

    def _parse_in(self, param: str) -> _ExprNode:
        opener = self._take()
        if opener.kind not in ("LBRACE", "LPAREN"):
            raise ConstraintSyntaxError("IN operator requires '{...}' or '(...)' set")
        close_kind = "RBRACE" if opener.kind == "LBRACE" else "RPAREN"
        values: List[ScalarValue] = []
        if (nxt := self._peek()) and nxt.kind != close_kind:
            values.append(_parse_literal(self._take()))
            while (sep := self._peek()) and sep.kind == "COMMA":
                self._take("COMMA")
                values.append(_parse_literal(self._take()))
        self._take(close_kind)
        if not values:
            raise ConstraintSyntaxError(f"IN set for {param!r} cannot be empty")
        return _ExprNode(kind="in", param=param, values=tuple(values))


def _compile_one(raw: str, valid_params: Optional[Sequence[str]] = None) -> CompiledConstraint:
    parser = _ConstraintParser(_tokenize_dsl(raw), set(valid_params) if valid_params is not None else None)
    root = parser.parse()
    rule = ConstraintRuleDTO(raw=raw.strip(), ast_kind=root.kind, referenced_params=tuple(sorted(parser.params)))
    return CompiledConstraint(rule=rule, node_kind=root.kind, raw=rule.raw, root=root)


def parse_constraint(raw: str, valid_params: Optional[Sequence[str]] = None) -> ConstraintRuleDTO:
    """Parse and validate one declarative constraint expression into a typed DTO."""
    return _compile_one(raw, valid_params).rule


def compile_constraints(rules: Sequence[str], valid_params: Sequence[str]) -> Tuple[CompiledConstraint, ...]:
    """Compile all declarative constraints against declared parameter names."""
    return tuple(_compile_one(rule, valid_params) for rule in rules)


def _scalar_eq(left: ScalarValue, right: ScalarValue) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left is right
    return left == right


def _compare_values(left: ScalarValue, op: str, right: ScalarValue) -> bool:
    if op == "=":
        return _scalar_eq(left, right)
    if op in ("<>", "!="):
        return not _scalar_eq(left, right)
    numeric = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (left, right))
    a: Union[float, str] = float(left) if numeric else str(left)
    b: Union[float, str] = float(right) if numeric else str(right)
    if op == "<":
        return a < b  # type: ignore[operator]
    if op == "<=":
        return a <= b  # type: ignore[operator]
    if op == ">":
        return a > b  # type: ignore[operator]
    return a >= b  # type: ignore[operator]


def _eval_node(node: _ExprNode, assignment: Mapping[str, ScalarValue]) -> bool:
    k = node.kind
    if k == "cmp":
        return _compare_values(assignment[node.param], node.op, node.value)
    if k == "in":
        return any(_scalar_eq(assignment[node.param], v) for v in node.values)
    if k == "not":
        return not _eval_node(node.children[0], assignment)
    if k == "and":
        return _eval_node(node.children[0], assignment) and _eval_node(node.children[1], assignment)
    if k == "or":
        return _eval_node(node.children[0], assignment) or _eval_node(node.children[1], assignment)
    if k == "if_then":
        return (not _eval_node(node.children[0], assignment)) or _eval_node(node.children[1], assignment)
    return _eval_node(node.children[1], assignment) if _eval_node(node.children[0], assignment) else _eval_node(node.children[2], assignment)


def evaluate_constraints(compiled: Sequence[CompiledConstraint], assignment: Mapping[str, ScalarValue]) -> bool:
    """Evaluate all constraints whose referenced parameters are present in assignment."""
    return all(
        _eval_node(item.root, assignment)
        for item in compiled
        if all(p in assignment for p in item.rule.referenced_params)
    )


def _negative_ok(assignment: Mapping[str, ScalarValue], neg_sets: Mapping[str, Tuple[ScalarValue, ...]]) -> bool:
    hits = sum(
        1 for param, neg_vals in neg_sets.items()
        if param in assignment and any(_scalar_eq(assignment[param], nv) for nv in neg_vals)
    )
    return hits <= 1


class _SearchBudget:
    def __init__(self, limit: int) -> None:
        self.remaining = max(100, limit)

    def tick(self) -> None:
        self.remaining -= 1
        if self.remaining <= 0:
            raise UnsatisfiableConstraintError("Constraint search exceeded deterministic node budget")


def _can_extend(
    partial: Dict[str, ScalarValue],
    domains: Mapping[str, Tuple[ScalarValue, ...]],
    compiled: Sequence[CompiledConstraint],
    neg_sets: Mapping[str, Tuple[ScalarValue, ...]],
    budget: _SearchBudget,
    order_keys: Sequence[str],
    rng: Optional[random.Random],
) -> Optional[Dict[str, ScalarValue]]:
    budget.tick()
    if not evaluate_constraints(compiled, partial) or not _negative_ok(partial, neg_sets):
        return None
    unassigned = [k for k in order_keys if k not in partial]
    if not unassigned:
        return dict(partial)
    next_key = min(
        unassigned,
        key=lambda k: (
            -sum(1 for c in compiled if k in c.rule.referenced_params and any(p in partial for p in c.rule.referenced_params)),
            len(domains[k]),
            k,
        ),
    )
    candidates = list(domains[next_key])
    if rng is not None:
        rng.shuffle(candidates)
    for val in candidates:
        partial[next_key] = val
        found = _can_extend(partial, domains, compiled, neg_sets, budget, order_keys, rng)
        if found is not None:
            return found
        del partial[next_key]
    return None


def _build_target_tuples(
    domains: Mapping[str, Tuple[ScalarValue, ...]],
    strength: int,
    submodels: Sequence[Tuple[Tuple[str, ...], int]],
) -> Tuple[List[TupleKey], Set[TupleKey]]:
    all_keys = tuple(sorted(domains.keys()))
    primary = [
        tuple(zip(combo, vals))
        for combo in itertools.combinations(all_keys, min(strength, len(all_keys)))
        for vals in itertools.product(*(domains[k] for k in combo))
    ] if all_keys else []
    extra: Set[TupleKey] = set()
    for group, sub_t in submodels:
        valid_group = tuple(sorted(k for k in group if k in domains))
        for combo in itertools.combinations(valid_group, min(max(1, sub_t), len(valid_group))):
            for vals in itertools.product(*(domains[k] for k in combo)):
                extra.add(tuple(zip(combo, vals)))
    return primary, extra


def _count_gain(candidate: Mapping[str, ScalarValue], uncovered: Set[TupleKey], combos_by_len: Mapping[int, List[Tuple[str, ...]]]) -> int:
    return sum(
        1 for combos in combos_by_len.values() for combo in combos
        if all(k in candidate for k in combo) and tuple((k, candidate[k]) for k in combo) in uncovered
    )


def _mark_covered(row: Mapping[str, ScalarValue], uncovered: Set[TupleKey], combos_by_len: Mapping[int, List[Tuple[str, ...]]]) -> None:
    for combos in combos_by_len.values():
        for combo in combos:
            uncovered.discard(tuple((k, row[k]) for k in combo))


def _format_pict_value(val: ScalarValue) -> str:
    return "true" if val is True else ("false" if val is False else str(val))


def _run_pict_backend(request: PairwiseRequestDTO, domains: Mapping[str, Tuple[ScalarValue, ...]]) -> List[Dict[str, ScalarValue]]:
    pict_bin = shutil.which("pict")
    if not pict_bin:
        raise RuntimeError("Requested backend 'pict' is not installed on PATH")
    lines = [f"{k}: {', '.join(_format_pict_value(v) for v in domains[k])}" for k in sorted(domains.keys())]
    lines.extend(c if c.endswith(";") else f"{c};" for c in request.constraints)
    with tempfile.TemporaryDirectory(prefix="synapse-pict-") as tmp_dir:
        model_path = Path(tmp_dir) / "model.txt"
        model_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        proc = subprocess.run(  # Bounded PICT binary invocation with shell=False (owner:@TeeVee98 review:2027-06-30)  # nosec B603
            [pict_bin, str(model_path)], shell=False, capture_output=True, text=True, timeout=PICT_TIMEOUT_SEC, check=False,
        )
    if proc.returncode != 0:
        raise UnsatisfiableConstraintError(f"PICT execution failed: {proc.stderr.strip() or proc.stdout.strip()}")
    rows_raw = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    if len(rows_raw) < 2:
        return []
    headers = rows_raw[0].split("\t")
    lookup = {k: {_format_pict_value(v): v for v in vals} for k, vals in domains.items()}
    return [{h: lookup[h].get(parts[i], parts[i]) for i, h in enumerate(headers) if i < len(parts)} for ln in rows_raw[1:] for parts in [ln.split("\t")]]


def _build_weighted_row(
    seed_partial: TupleKey,
    domains: Mapping[str, Tuple[ScalarValue, ...]],
    compiled: Sequence[CompiledConstraint],
    neg_sets: Mapping[str, Tuple[ScalarValue, ...]],
    weights: Mapping[str, Mapping[ScalarValue, float]],
    uncovered: Set[TupleKey],
    combos_by_len: Mapping[int, List[Tuple[str, ...]]],
    order_keys: Sequence[str],
    budget: _SearchBudget,
    rng: Optional[random.Random],
) -> Dict[str, ScalarValue]:
    partial: Dict[str, ScalarValue] = dict(seed_partial)
    for key in order_keys:
        if key in partial:
            continue
        best_val, best_score = domains[key][0], (-1, -1.0)
        vals = list(domains[key])
        if rng is not None:
            rng.shuffle(vals)
        for val in vals:
            partial[key] = val
            if evaluate_constraints(compiled, partial) and _negative_ok(partial, neg_sets):
                score = (_count_gain(partial, uncovered, combos_by_len), float(weights.get(key, {}).get(val, 0.0)))
                if score > best_score:
                    best_score, best_val = score, val
            del partial[key]
        partial[key] = best_val
    completed = _can_extend(partial, domains, compiled, neg_sets, budget, order_keys, rng)
    if completed is not None:
        return completed
    fallback = _can_extend(dict(seed_partial), domains, compiled, neg_sets, budget, order_keys, rng)
    if fallback is None:
        raise UnsatisfiableConstraintError("Failed to extend valid tuple under active constraints")
    return fallback


def solve_pairwise(request: PairwiseRequestDTO) -> PairwiseResultDTO:
    """Solve a deterministic constraint-aware t-way combinatorial matrix."""
    if request.strength < 1:
        raise ValueError("strength must be >= 1")
    if request.backend not in VALID_BACKENDS:
        raise ValueError(f"Unsupported backend {request.backend!r}; choose from {VALID_BACKENDS}")
    domains: Dict[str, Tuple[ScalarValue, ...]] = {k: tuple(v) for k, v in request.parameters}
    if not domains or any(len(v) == 0 for v in domains.values()):
        return PairwiseResultDTO(0, 0, 0, 0, 0.0, "stdlib", ())
    order_keys = tuple(sorted(domains.keys()))
    compiled = compile_constraints(request.constraints, order_keys)
    neg_sets = {k: tuple(v) for k, v in request.negative_values if k in domains}
    weights_map = {k: dict(pairs) for k, pairs in request.weights}
    full_total = 1
    for vals in domains.values():
        full_total *= len(vals)
    if request.backend == "pict" or (request.backend == "auto" and shutil.which("pict") is not None):
        pict_rows = _run_pict_backend(request, domains)
        primary_tuples, _ = _build_target_tuples(domains, request.strength, ())
        red = round((1.0 - len(pict_rows) / full_total) * 100, 1) if full_total else 0.0
        return PairwiseResultDTO(full_total, len(primary_tuples), 0, len(pict_rows), red, "pict", tuple(tuple(sorted(r.items())) for r in pict_rows))

    rng = random.Random(request.rng_seed) if request.rng_seed is not None else None  # Deterministic non-crypto tie-breaking (owner:@TeeVee98 review:2027-06-30)  # nosec B311
    budget = _SearchBudget(request.node_budget)
    if _can_extend({}, domains, compiled, neg_sets, budget, order_keys, None) is None:
        raise UnsatisfiableConstraintError(f"Unsatisfiable constraint model: {'; '.join(c.raw for c in compiled) or 'negative value rules'}")
    rows: List[Dict[str, ScalarValue]] = []
    for seed in request.seeds:
        seed_map = dict(seed)
        if not evaluate_constraints(compiled, seed_map) or not _negative_ok(seed_map, neg_sets):
            raise UnsatisfiableConstraintError(f"Seed row violates constraints: {seed_map}")
        filled = _can_extend(seed_map, domains, compiled, neg_sets, budget, order_keys, None)
        if filled is None:
            raise UnsatisfiableConstraintError(f"Seed row cannot be completed: {seed_map}")
        rows.append(filled)
    primary_tuples, extra_tuples = _build_target_tuples(domains, request.strength, request.submodels)
    valid_primary = [t for t in primary_tuples if _can_extend(dict(t), domains, compiled, neg_sets, budget, order_keys, None) is not None]
    excluded_primary = len(primary_tuples) - len(valid_primary)
    valid_extra = [t for t in sorted(extra_tuples) if _can_extend(dict(t), domains, compiled, neg_sets, budget, order_keys, None) is not None]
    uncovered: Set[TupleKey] = set(valid_primary) | set(valid_extra)
    combos_by_len = {a: list(itertools.combinations(order_keys, a)) for a in {len(t) for t in uncovered}}
    for row in rows:
        _mark_covered(row, uncovered, combos_by_len)
    for tup in valid_primary + valid_extra:
        if tup in uncovered:
            row = _build_weighted_row(tup, domains, compiled, neg_sets, weights_map, uncovered, combos_by_len, order_keys, budget, rng)
            rows.append(row)
            _mark_covered(row, uncovered, combos_by_len)
    reduction = round((1.0 - len(rows) / full_total) * 100, 1) if full_total else 0.0
    return PairwiseResultDTO(full_total, len(valid_primary), excluded_primary, len(rows), reduction, "stdlib", tuple(tuple(sorted(r.items())) for r in rows))


def _slug(value: str) -> str:
    return _CELL_SLUG_RE.sub("_", value.strip().lower()).strip("_") or "item"


def _detect_platforms(project_dir: Optional[Path]) -> Tuple[str, ...]:
    if project_dir is None or not project_dir.exists():
        return ("web",)
    found: List[str] = []
    if any((project_dir / f).exists() for f in ("playwright.config.ts", "playwright.config.js", "cypress.config.ts", "index.html")):
        found.append("web")
    pkg = project_dir / "package.json"
    if pkg.is_file():
        text = pkg.read_text(encoding="utf-8", errors="ignore").lower()
        for toks, plat in ((("react", "next", "vue", "vite", "playwright"), "web"), (("electron", "tauri"), "desktop"), (("react-native", "expo", "appium"), "mobile")):
            if any(tok in text for tok in toks) and plat not in found:
                found.append(plat)
    if any((project_dir / d).exists() for d in ("android", "ios", ".maestro", "app.json")) and "mobile" not in found:
        found.append("mobile")
    if any((project_dir / d).exists() for d in ("src-tauri", "desktop")) and "desktop" not in found:
        found.append("desktop")
    return tuple(found) if found else ("web",)


def _platform_axes(platform: str) -> Tuple[Dict[str, Tuple[ScalarValue, ...]], List[str], List[Dict[str, ScalarValue]]]:
    if platform == "web":
        return (
            {"os": ("linux", "windows", "macos", "ios"), "engine": ("playwright:chromium", "playwright:firefox", "playwright:webkit", "native:safari", "native:edge"), "viewport": ("desktop_1440x900", "laptop_1280x720", "mobile_390x844")},
            ['IF [engine] = "native:safari" THEN [os] IN {"macos", "ios"};', 'IF [engine] = "native:edge" THEN [os] IN {"windows", "macos"};', 'IF [os] = "ios" THEN [engine] = "native:safari" AND [viewport] = "mobile_390x844";', 'IF [os] IN {"linux", "windows"} THEN [viewport] <> "mobile_390x844";'],
            [{"os": "linux", "engine": "playwright:chromium", "viewport": "desktop_1440x900"}, {"os": "macos", "engine": "native:safari", "viewport": "desktop_1440x900"}],
        )
    if platform == "mobile":
        return (
            {"os": ("ios", "android"), "engine": ("appium:xcuitest", "appium:uiautomator2"), "device": ("iphone_15", "pixel_8")},
            ['IF [os] = "ios" THEN [engine] = "appium:xcuitest" AND [device] = "iphone_15";', 'IF [os] = "android" THEN [engine] = "appium:uiautomator2" AND [device] = "pixel_8";'],
            [{"os": "ios", "engine": "appium:xcuitest", "device": "iphone_15"}, {"os": "android", "engine": "appium:uiautomator2", "device": "pixel_8"}],
        )
    return (
        {"os": ("windows", "macos", "linux"), "engine": ("desktop:windows", "desktop:macos", "desktop:linux"), "arch": ("x64", "arm64"), "dpi_scale": ("100%", "150%")},
        ['IF [os] = "windows" THEN [engine] = "desktop:windows";', 'IF [os] = "macos" THEN [engine] = "desktop:macos";', 'IF [os] = "linux" THEN [engine] = "desktop:linux";', 'IF [os] = "linux" THEN [arch] = "x64";'],
        [{"os": "windows", "engine": "desktop:windows", "arch": "x64", "dpi_scale": "150%"}, {"os": "macos", "engine": "desktop:macos", "arch": "arm64", "dpi_scale": "100%"}],
    )


def _runner_for_os(os_name: str) -> str:
    return "windows-latest" if os_name == "windows" else ("macos-latest" if os_name in ("macos", "ios") else "ubuntu-latest")


def _row_rationale(platform: str, engine: str, features: Sequence[str], is_seed: bool) -> Tuple[str, Tuple[str, ...]]:
    reasons: List[str] = []
    tier = "tier1" if is_seed else "tier2"
    for feat in features:
        risk = FEATURE_RISK_CATALOG.get(feat)
        if risk and platform in risk.platforms and (engine in risk.required_engines or risk.risk_tier == "tier1"):
            reasons.append(f"{feat}: {risk.rationale}")
            if risk.risk_tier == "tier1" and engine in risk.required_engines:
                tier = "tier1"
    if not reasons:
        reasons.append(f"Pairwise baseline coverage for {platform} ({engine}).")
        tier = "tier3" if (not is_seed and engine == "playwright:firefox") else tier
    return tier, tuple(reasons)


def _compute_stats(cells: Sequence[MatrixCellDTO], full: int, valid: int, excluded: int) -> MatrixStatsDTO:
    reduction = round((1.0 - len(cells) / full) * 100, 1) if full > 0 else 0.0
    return MatrixStatsDTO(full, valid, excluded, len(cells), reduction, sum(c.tier == "tier1" for c in cells), sum(c.tier == "tier2" for c in cells), sum(c.tier == "tier3" for c in cells))


def analyze_project_matrix(
    project_dir: Optional[Path] = None,
    *,
    project_name: Optional[str] = None,
    platforms: Sequence[str] = (),
    features: Sequence[str] = (),
    custom_constraints: Sequence[str] = (),
    strength: int = 2,
    rng_seed: int = 42,
    backend: str = "stdlib",
) -> CompatibilityMatrixDTO:
    """Analyze project stack and feature risks into an unapproved Baseline Matrix proposal."""
    resolved_platforms = tuple(p.lower() for p in platforms if p.strip()) or _detect_platforms(project_dir)
    for plat in resolved_platforms:
        if plat not in VALID_PLATFORMS:
            raise ValueError(f"Unsupported platform {plat!r}; choose from {VALID_PLATFORMS}")
    clean_features = tuple(dict.fromkeys(f.strip().lower() for f in features if f.strip()))
    name = project_name or (project_dir.resolve().name if project_dir else "SynapseProject")
    cells: List[MatrixCellDTO] = []
    all_rules: List[str] = list(custom_constraints)
    total_full = total_valid = total_excl = 0
    seen_ids: Set[str] = set()
    for plat in resolved_platforms:
        axes, plat_rules, seeds = _platform_axes(plat)
        all_rules.extend(plat_rules)
        req = PairwiseRequestDTO(tuple(axes.items()), tuple(plat_rules), tuple(tuple(sorted(s.items())) for s in seeds), strength=strength, rng_seed=rng_seed, backend=backend)
        result = solve_pairwise(req)
        total_full += result.total_full_permutations
        total_valid += result.valid_pairs_count
        total_excl += result.excluded_pairs_count
        seed_keys = {tuple(sorted(s.items())) for s in seeds}
        for row_tuple in result.test_cases:
            row = dict(row_tuple)
            os_name, engine = str(row["os"]), str(row["engine"])
            profile = str(row.get("device", row.get("viewport", row.get("arch", "default"))))
            vp_arch = str(row.get("dpi_scale", row.get("viewport", row.get("arch", "default"))))
            base_id = f"{plat}__{_slug(os_name)}__{_slug(engine)}__{_slug(profile)}"
            cell_id = base_id if base_id not in seen_ids else f"{base_id}_{len(seen_ids)}"
            seen_ids.add(cell_id)
            is_seed = row_tuple in seed_keys
            tier, reasons = _row_rationale(plat, engine, clean_features, is_seed)
            cells.append(MatrixCellDTO(cell_id, plat, os_name, engine.split(":", 1)[-1], engine, profile, vp_arch, tier, _runner_for_os(os_name), "seed_tier1" if is_seed else f"pairwise_{strength}way", reasons))
    stats = _compute_stats(cells, total_full, total_valid, total_excl)
    return CompatibilityMatrixDTO(SCHEMA_VERSION, "proposal", name, resolved_platforms, clean_features, None, False, None, None, tuple(cells), tuple(dict.fromkeys(all_rules)), stats)


def map_changed_files_to_features(changed_files: Sequence[str]) -> Tuple[str, ...]:
    """Map changed repository file paths to feature risk tags deterministically."""
    matched: List[str] = []
    for raw_path in changed_files:
        norm = raw_path.replace("\\", "/").lower()
        for tokens, feat in _FILE_FEATURE_RULES:
            if any(tok in norm for tok in tokens) and feat not in matched:
                matched.append(feat)
    return tuple(matched)


def _canonical_hash_payload(payload: Mapping[str, object]) -> str:
    stripped = {k: v for k, v in payload.items() if k not in ("approved", "approved_at", "baseline_sha256", "kind")}
    return hashlib.sha256(json.dumps(stripped, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")).hexdigest()


def matrix_to_dict(matrix: CompatibilityMatrixDTO) -> Dict[str, object]:
    """Serialize a CompatibilityMatrixDTO to a plain JSON-compatible dict."""
    return {
        "schema_version": matrix.schema_version, "kind": matrix.kind, "project_name": matrix.project_name,
        "platforms": list(matrix.platforms), "features": list(matrix.features), "sprint_id": matrix.sprint_id,
        "approved": matrix.approved, "approved_at": matrix.approved_at, "baseline_sha256": matrix.baseline_sha256,
        "cells": [{**c.__dict__, "why_selected": list(c.why_selected)} for c in matrix.cells],
        "excluded_rules": list(matrix.excluded_rules), "stats": dict(matrix.stats.__dict__),
    }


def _as_str_tuple(raw: object) -> Tuple[str, ...]:
    return tuple(str(x) for x in raw) if isinstance(raw, list) else ()


def _as_int(raw: object, default: int = 0) -> int:
    return raw if isinstance(raw, int) and not isinstance(raw, bool) else default


def matrix_from_dict(payload: Mapping[str, object]) -> CompatibilityMatrixDTO:
    """Deserialize and validate a CompatibilityMatrixDTO from a JSON mapping."""
    raw_cells = payload.get("cells")
    if not isinstance(raw_cells, list):
        raise ValueError("Matrix payload must contain a 'cells' list")
    cells: List[MatrixCellDTO] = []
    for item in raw_cells:
        if not isinstance(item, dict):
            raise ValueError("Each cell entry must be an object")
        cells.append(MatrixCellDTO(
            str(item.get("cell_id", "")), str(item.get("platform", "")), str(item.get("os", "")),
            str(item.get("browser_or_runtime", "")), str(item.get("target_engine", "")), str(item.get("device_or_profile", "")),
            str(item.get("viewport_or_arch", "")), str(item.get("tier", "tier2")), str(item.get("runner_os", "ubuntu-latest")),
            str(item.get("coverage_reason", "")), _as_str_tuple(item.get("why_selected")),
        ))
    sm = payload.get("stats") if isinstance(payload.get("stats"), dict) else {}
    red_raw = sm.get("reduction_pct", 0.0) if isinstance(sm, dict) else 0.0
    red = float(red_raw) if isinstance(red_raw, (int, float)) and not isinstance(red_raw, bool) else 0.0
    smap = sm if isinstance(sm, dict) else {}
    stats = MatrixStatsDTO(_as_int(smap.get("total_full_permutations")), _as_int(smap.get("valid_pairs_count")), _as_int(smap.get("excluded_pairs_count")), _as_int(smap.get("cell_count"), len(cells)), red, _as_int(smap.get("tier1_count")), _as_int(smap.get("tier2_count")), _as_int(smap.get("tier3_count")))
    return CompatibilityMatrixDTO(
        str(payload.get("schema_version", SCHEMA_VERSION)), str(payload.get("kind", "proposal")), str(payload.get("project_name", "")),
        _as_str_tuple(payload.get("platforms")), _as_str_tuple(payload.get("features")),
        str(payload["sprint_id"]) if payload.get("sprint_id") else None, bool(payload.get("approved", False)),
        str(payload["approved_at"]) if payload.get("approved_at") else None,
        str(payload["baseline_sha256"]) if payload.get("baseline_sha256") else None,
        tuple(cells), _as_str_tuple(payload.get("excluded_rules")), stats,
    )


def render_matrix_summary_markdown(matrix: CompatibilityMatrixDTO) -> str:
    """Render a compact Markdown summary of a proposal, baseline, or sprint matrix."""
    status = "APPROVED" if matrix.approved else "PROPOSAL (awaiting approval)"
    lines = [
        f"# Compatibility Matrix — {matrix.project_name} ({matrix.kind.upper()})", "",
        f"- **Status:** {status} | **Sprint:** {matrix.sprint_id or 'baseline'} | **Cells:** {len(matrix.cells)} | **Reduction:** {matrix.stats.reduction_pct}%",
        f"- **Platforms:** {', '.join(matrix.platforms)} | **Features:** {', '.join(matrix.features) or 'general'}", "",
        "| Cell ID | Platform | OS | Target Engine | Profile | Tier | Runner | Rationale |",
        "| :--- | :--- | :--- | :--- | :--- | :---: | :--- | :--- |",
    ]
    lines.extend(
        f"| `{c.cell_id}` | {c.platform} | {c.os} | `{c.target_engine}` | {c.device_or_profile} | `{c.tier}` | `{c.runner_os}` | {'; '.join(c.why_selected).replace('|', '/')} |"
        for c in matrix.cells
    )
    return "\n".join(lines) + "\n"


def approve_baseline(proposal_path: Path, baseline_path: Path, *, approved_at: Optional[str] = None) -> CompatibilityMatrixDTO:
    """Lock an analyzed proposal into an approved SHA-256 baseline file."""
    proposal = matrix_from_dict(read_json_mapping(proposal_path))
    digest = _canonical_hash_payload(matrix_to_dict(proposal))
    timestamp = approved_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    locked = replace(proposal, kind="baseline", sprint_id=None, approved=True, approved_at=timestamp, baseline_sha256=digest)
    write_text_atomic(baseline_path, json.dumps(matrix_to_dict(locked), indent=2) + "\n")
    return locked


def verify_approved_matrix(matrix_dict: Mapping[str, object], baseline_path: Optional[Path] = None) -> CompatibilityMatrixDTO:
    """Fail-closed integrity check verifying user approval and canonical SHA-256."""
    dto = matrix_from_dict(matrix_dict)
    if not dto.approved or not dto.baseline_sha256:
        raise ApprovalRequiredError("Matrix is not approved; run 'approve' before emitting configs")
    if dto.kind == "baseline":
        if _canonical_hash_payload(matrix_dict) != dto.baseline_sha256:
            raise ApprovalRequiredError("Baseline integrity hash mismatch (file was tampered)")
        return dto
    if dto.kind == "sprint" and baseline_path is not None:
        base_dto = verify_approved_matrix(read_json_mapping(baseline_path))
        if dto.baseline_sha256 != base_dto.baseline_sha256:
            raise ApprovalRequiredError("Sprint matrix baseline_sha256 does not match locked baseline")
    elif dto.kind != "sprint":
        raise ApprovalRequiredError(f"Unsupported matrix kind for emission: {dto.kind!r}")
    return dto


def _sprint_score(sprint_id: str, cell_id: str) -> str:
    return hashlib.sha256(f"{sprint_id}:{cell_id}".encode("utf-8")).hexdigest()


def plan_sprint_matrix(
    baseline_path: Path,
    *,
    sprint_id: str,
    features: Sequence[str] = (),
    changed_files: Sequence[str] = (),
    max_secondary_cells: int = 4,
    out_path: Optional[Path] = None,
) -> CompatibilityMatrixDTO:
    """Derive a feature-scoped, deterministically rotated matrix for one sprint."""
    clean_sprint = sprint_id.strip()
    if not clean_sprint:
        raise ValueError("sprint_id cannot be empty")
    baseline = verify_approved_matrix(read_json_mapping(baseline_path))
    combined = list(dict.fromkeys([f.strip().lower() for f in features if f.strip()] + list(map_changed_files_to_features(changed_files))))
    impacted_platforms: Set[str] = set()
    required_engines: Set[str] = set()
    for feat in combined:
        risk = FEATURE_RISK_CATALOG.get(feat)
        if risk:
            impacted_platforms.update(risk.platforms)
            required_engines.update(risk.required_engines)
    impacted_platforms = impacted_platforms or set(baseline.platforms)
    primary: List[MatrixCellDTO] = []
    secondary: List[MatrixCellDTO] = []
    for cell in baseline.cells:
        if cell.platform not in impacted_platforms:
            continue
        if cell.tier == "tier1" or cell.target_engine in required_engines:
            primary.append(replace(cell, why_selected=cell.why_selected + (f"Sprint {clean_sprint} impacted features: {', '.join(combined) or 'general'}.",)))
        else:
            secondary.append(cell)
    secondary.sort(key=lambda c: _sprint_score(clean_sprint, c.cell_id))
    chosen_secondary = [replace(c, why_selected=c.why_selected + (f"Sprint {clean_sprint} deterministic rotation slot.",)) for c in secondary[: max(0, max_secondary_cells)]]
    selected = tuple(primary + chosen_secondary)
    stats = _compute_stats(selected, baseline.stats.total_full_permutations, baseline.stats.valid_pairs_count, baseline.stats.excluded_pairs_count)
    sprint_dto = replace(baseline, kind="sprint", platforms=tuple(p for p in baseline.platforms if p in impacted_platforms), features=tuple(combined), sprint_id=clean_sprint, cells=selected, stats=stats)
    if out_path is not None:
        write_text_atomic(out_path, json.dumps(matrix_to_dict(sprint_dto), indent=2) + "\n")
    return sprint_dto


def confine_output_path(target: Path, base_dir: Optional[Path] = None) -> Path:
    """Resolve target path and reject parent traversal or symlink escapes from base_dir."""
    if any(part == ".." for part in target.parts):
        raise ValueError(f"Path traversal rejected: {target}")
    resolved = target.resolve() if target.is_absolute() else ((base_dir or Path.cwd()) / target).resolve()
    if base_dir is not None and not resolved.is_relative_to(base_dir.resolve()):
        raise ValueError(f"Output path escapes confined directory {base_dir.resolve()}: {resolved}")
    return resolved


def write_text_atomic(path: Path, content: str) -> None:
    """Atomically write UTF-8 (no BOM) text to disk via a sibling temp file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".synapse_tmp_", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def read_json_mapping(path: Path) -> Dict[str, object]:
    """Load a UTF-8 JSON file and confirm its root is a JSON object."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return raw

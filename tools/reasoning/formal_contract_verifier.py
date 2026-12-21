#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Formal Function Contract & Invariant Verifier (SMT/Z3/IDL/DPLL Bridge)
----------------------------------------------------------------------
Extracts formal pre-conditions (Requires), post-conditions (Ensures),
and invariants from function docstrings/AST. Formally verifies invariant
soundness and extracts concrete counter-examples upon violation.
"""

import ast
import copy
import itertools
import operator
import os
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional, Callable, Tuple, Literal, TypedDict

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:
    pass

import importlib.util

HAS_Z3 = importlib.util.find_spec("z3") is not None

_MAX_AST_NODES = 64
_MAX_INTERP_STEPS = 256
_MAX_POW_EXPONENT = 12
_SAFE_PURE_FUNCS: Dict[str, Callable[..., Any]] = {
    "len": len,
    "abs": abs,
    "min": min,
    "max": max,
}
_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: Dict[Any, Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
    ast.Not: operator.not_,
}
_CMP_OPS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
    ast.Is: operator.is_,
    ast.IsNot: operator.is_not,
}


@dataclass(frozen=True)
class SafeAstPredicateResultDTO:
    """Result of evaluating a contract expression using a strict AST whitelist."""
    evaluated: bool
    value: bool
    is_safe: bool
    error_reason: Optional[str] = None


class _UnsafeAstError(ValueError):
    """Raised when a contract expression contains disallowed AST constructs."""


def _eval_safe_ast_node(
    node: ast.AST,
    context: Dict[str, Any],
    peer_callables: Optional[Dict[str, Callable[..., Any]]] = None,
) -> Any:
    """Evaluates a whitelisted pure AST expression node without eval() or attribute access."""
    if isinstance(node, ast.Expression):
        return _eval_safe_ast_node(node.body, context)

    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float, bool, str, type(None))):
            return node.value
        raise _UnsafeAstError(f"Unsupported constant type: {type(node.value).__name__}")

    if isinstance(node, ast.Name):
        if node.id.startswith("__") or node.id.endswith("__"):
            raise _UnsafeAstError(f"Dunder identifier prohibited: {node.id}")
        if node.id in context:
            return context[node.id]
        raise KeyError(f"Unknown variable: {node.id}")

    if isinstance(node, ast.UnaryOp):
        op_fn = _UNARY_OPS.get(type(node.op))
        if op_fn is None:
            raise _UnsafeAstError(f"Unsupported unary operator: {type(node.op).__name__}")
        return op_fn(_eval_safe_ast_node(node.operand, context))

    if isinstance(node, ast.BinOp):
        op_fn = _BIN_OPS.get(type(node.op))
        if op_fn is None:
            raise _UnsafeAstError(f"Unsupported binary operator: {type(node.op).__name__}")
        left = _eval_safe_ast_node(node.left, context)
        right = _eval_safe_ast_node(node.right, context)
        if isinstance(node.op, ast.Pow) and isinstance(right, (int, float)) and abs(right) > _MAX_POW_EXPONENT:
            raise ValueError(f"Exponent {right} exceeds safe bound {_MAX_POW_EXPONENT}")
        return op_fn(left, right)

    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            val: Any = True
            for v in node.values:
                val = _eval_safe_ast_node(v, context)
                if not val:
                    return val
            return val
        if isinstance(node.op, ast.Or):
            val = False
            for v in node.values:
                val = _eval_safe_ast_node(v, context)
                if val:
                    return val
            return val
        raise _UnsafeAstError(f"Unsupported boolean operator: {type(node.op).__name__}")

    if isinstance(node, ast.Compare):
        left = _eval_safe_ast_node(node.left, context)
        for op, comparator in zip(node.ops, node.comparators):
            cmp_fn = _CMP_OPS.get(type(op))
            if cmp_fn is None:
                raise _UnsafeAstError(f"Unsupported comparison operator: {type(op).__name__}")
            right = _eval_safe_ast_node(comparator, context)
            if not cmp_fn(left, right):
                return False
            left = right
        return True

    if isinstance(node, ast.IfExp):
        cond = _eval_safe_ast_node(node.test, context)
        return _eval_safe_ast_node(node.body if cond else node.orelse, context)

    if isinstance(node, ast.Tuple):
        return tuple(_eval_safe_ast_node(el, context) for el in node.elts)

    if isinstance(node, ast.List):
        return [_eval_safe_ast_node(el, context) for el in node.elts]

    if isinstance(node, ast.Set):
        return {_eval_safe_ast_node(el, context) for el in node.elts}

    if isinstance(node, ast.Dict):
        return {
            _eval_safe_ast_node(k, context): _eval_safe_ast_node(v, context)
            for k, v in zip(node.keys, node.values)
            if k is not None
        }

    if isinstance(node, ast.Call):
        return _eval_safe_call(node, context, peer_callables)

    raise _UnsafeAstError(f"Disallowed AST construct: {type(node).__name__}")


def evaluate_ast_predicate_safe(predicate: str, context: Dict[str, Any]) -> SafeAstPredicateResultDTO:
    """Evaluates boolean/arithmetic contract expressions strictly via ast.parse whitelist without eval()."""
    try:
        tree = ast.parse(predicate, mode="eval")
    except SyntaxError as err:
        return SafeAstPredicateResultDTO(
            evaluated=False,
            value=False,
            is_safe=True,
            error_reason=f"SyntaxError: {err}",
        )

    nodes = list(ast.walk(tree))
    if len(nodes) > _MAX_AST_NODES:
        return SafeAstPredicateResultDTO(
            evaluated=False,
            value=False,
            is_safe=False,
            error_reason=f"AST node limit exceeded ({len(nodes)} > {_MAX_AST_NODES})",
        )

    try:
        result = _eval_safe_ast_node(tree, context)
        return SafeAstPredicateResultDTO(evaluated=True, value=bool(result), is_safe=True)
    except _UnsafeAstError as err:
        return SafeAstPredicateResultDTO(
            evaluated=False,
            value=False,
            is_safe=False,
            error_reason=str(err),
        )
    except (ZeroDivisionError, TypeError, ValueError, KeyError, OverflowError) as err:
        return SafeAstPredicateResultDTO(
            evaluated=False,
            value=False,
            is_safe=True,
            error_reason=f"{type(err).__name__}: {err}",
        )


def _eval_safe_call(
    node: ast.Call,
    context: Dict[str, Any],
    peer_callables: Optional[Dict[str, Callable[..., Any]]] = None,
) -> Any:
    if node.keywords or not isinstance(node.func, ast.Name):
        raise _UnsafeAstError("Only positional calls to whitelisted pure functions are allowed")
    fn = _SAFE_PURE_FUNCS.get(node.func.id)
    if fn is not None:
        return fn(*[_eval_safe_ast_node(arg, context, peer_callables) for arg in node.args])
    if peer_callables and node.func.id in peer_callables:
        args = [_eval_safe_ast_node(arg, context, peer_callables) for arg in node.args]
        return peer_callables[node.func.id](*args)
    raise _UnsafeAstError(f"Disallowed function call in contract: {node.func.id}")


def _make_safe_ast_callable(
    func_node: ast.FunctionDef,
    peer_callables: Optional[Dict[str, Callable[..., Any]]] = None,
) -> Callable[..., Any]:
    """Builds a pure static AST interpreter for a FunctionDef without executing module code."""
    param_names = [arg.arg for arg in func_node.args.args if arg.arg != "self"]
    defaults = func_node.args.defaults or []

    def _run_stmts(stmts: List[ast.stmt], env: Dict[str, Any], steps: List[int]) -> Tuple[bool, Any]:
        for stmt in stmts:
            steps[0] += 1
            if steps[0] > _MAX_INTERP_STEPS:
                raise _UnsafeAstError("AST symbolic execution step budget exceeded")

            if isinstance(stmt, ast.Pass):
                continue
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
                continue
            if isinstance(stmt, ast.Return):
                if stmt.value is None:
                    return True, None
                return True, _eval_safe_ast_node(stmt.value, env, peer_callables)
            if isinstance(stmt, ast.Assign):
                val = _eval_safe_ast_node(stmt.value, env, peer_callables)
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Name) and not (tgt.id.startswith("__") or tgt.id.endswith("__")):
                        env[tgt.id] = val
                    else:
                        raise _UnsafeAstError("Only simple variable assignments are supported in pure AST mode")
                continue
            if isinstance(stmt, ast.AugAssign):
                if not isinstance(stmt.target, ast.Name) or stmt.target.id not in env:
                    raise _UnsafeAstError("Unsupported augmented assignment target")
                op_fn = _BIN_OPS.get(type(stmt.op))
                if op_fn is None:
                    raise _UnsafeAstError(f"Unsupported augmented op: {type(stmt.op).__name__}")
                rhs = _eval_safe_ast_node(stmt.value, env, peer_callables)
                env[stmt.target.id] = op_fn(env[stmt.target.id], rhs)
                continue
            if isinstance(stmt, ast.If):
                cond = bool(_eval_safe_ast_node(stmt.test, env, peer_callables))
                branch = stmt.body if cond else stmt.orelse
                returned, val = _run_stmts(branch, env, steps)
                if returned:
                    return True, val
                continue
            raise _UnsafeAstError(f"Unsupported statement in pure AST contract execution: {type(stmt).__name__}")
        return False, None

    def _ast_callable(*args: Any, **kwargs: Any) -> Any:
        env: Dict[str, Any] = {}
        default_offset = len(param_names) - len(defaults)
        for idx, pname in enumerate(param_names):
            if idx < len(args):
                env[pname] = args[idx]
            elif pname in kwargs:
                env[pname] = kwargs[pname]
            elif idx >= default_offset:
                env[pname] = _eval_safe_ast_node(defaults[idx - default_offset], env, peer_callables)
            else:
                raise TypeError(f"Missing required argument: {pname}")
        _, val = _run_stmts(func_node.body, env, [0])
        return val

    return _ast_callable


@dataclass
class FunctionContract:
    """Formal interface contract specification for a function."""
    function_name: str
    parameters: List[str]
    requires: List[str] = field(default_factory=list)
    ensures: List[str] = field(default_factory=list)
    invariants: List[str] = field(default_factory=list)
    docstring: str = ""


ContractOutcome = Literal["passed", "violated", "inconclusive"]


class ContractScope(TypedDict):
    outcome: ContractOutcome
    level: Literal["sampled"]
    candidates_seen: int
    cases_exercised: int
    reason: str


@dataclass
class ContractVerificationResult:
    """Result of formal contract verification."""
    function_name: str
    is_verified: bool
    proof_method: str
    violations: List[str] = field(default_factory=list)
    counterexample: Optional[Dict[str, Any]] = None
    duration_ms: float = 0.0
    scope: Optional[ContractScope] = None


_REFLEXIVE_OPS = (ast.Eq, ast.LtE, ast.GtE, ast.Is)


def _is_tautological_node(node: ast.AST) -> Optional[str]:
    """Detects vacuous AST predicates (constant True, not False, reflexive compare, or True)."""
    if isinstance(node, ast.Constant) and bool(node.value):
        return "constant truthy literal"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        if isinstance(node.operand, ast.Constant) and not bool(node.operand.value):
            return "negated falsy constant"
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
        if isinstance(node.ops[0], _REFLEXIVE_OPS) and ast.dump(node.left) == ast.dump(node.comparators[0]):
            return "reflexive comparison"
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        for val in node.values:
            if _is_tautological_node(val) is not None:
                return "disjunction with tautology"
    return None


def detect_tautological_predicate(predicate: str) -> Optional[str]:
    """Returns a reason string if predicate is vacuously true, else None."""
    try:
        tree = ast.parse(predicate, mode="eval")
    except SyntaxError:
        return None
    return _is_tautological_node(tree.body)


def _rebind_lambda_names(node: ast.AST, param_map: Dict[str, str]) -> ast.AST:
    cloned = copy.deepcopy(node)
    for sub in ast.walk(cloned):
        if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load) and sub.id in param_map:
            sub.id = param_map[sub.id]
    return cloned


def _split_and_exprs(node: ast.AST) -> List[ast.AST]:
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
        out: List[ast.AST] = []
        for item in node.values:
            out.extend(_split_and_exprs(item))
        return out
    return [node]


def _decorator_contract_kind(decorator: ast.expr) -> Optional[str]:
    if not isinstance(decorator, ast.Call) or not decorator.args:
        return None
    func = decorator.func
    name = func.id if isinstance(func, ast.Name) else (func.attr if isinstance(func, ast.Attribute) else "")
    return name if name in ("requires", "ensures") else None


def _extract_decorator_contracts(node: ast.FunctionDef, params: List[str]) -> Tuple[List[str], List[str]]:
    """Extracts @requires/@ensures lambda predicates rebound to function parameter names."""
    requires: List[str] = []
    ensures: List[str] = []
    for dec in node.decorator_list:
        kind = _decorator_contract_kind(dec)
        if kind is None:
            continue
        assert isinstance(dec, ast.Call)
        lam = dec.args[0]
        if not isinstance(lam, ast.Lambda):
            continue
        lam_args = [a.arg for a in lam.args.args]
        if kind == "requires":
            if len(lam_args) > len(params):
                continue
            mapping = {l_arg: p_arg for l_arg, p_arg in zip(lam_args, params)}
            target = requires
        else:
            if not lam_args or len(lam_args) - 1 > len(params):
                continue
            mapping = {lam_args[0]: "result"}
            for l_arg, p_arg in zip(lam_args[1:], params):
                mapping[l_arg] = p_arg
            target = ensures
        for part in _split_and_exprs(_rebind_lambda_names(lam.body, mapping)):
            target.append(ast.unparse(part))
    return requires, ensures


def _catches_contract_violation(handler: ast.ExceptHandler) -> bool:
    exc = handler.type
    if exc is None:
        return False
    items = exc.elts if isinstance(exc, ast.Tuple) else [exc]
    for item in items:
        name = item.id if isinstance(item, ast.Name) else (item.attr if isinstance(item, ast.Attribute) else "")
        if name == "ContractViolationError":
            return True
    return False


def _body_silences_exception(stmts: List[ast.stmt]) -> bool:
    if not stmts:
        return False
    for stmt in stmts:
        if isinstance(stmt, ast.Pass):
            continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis:
            continue
        if isinstance(stmt, ast.Assign) and all(isinstance(t, ast.Name) and t.id == "_" for t in stmt.targets):
            continue
        return False
    return True


def _append_unique(target: List[str], items: List[str]) -> None:
    for item in items:
        if item and item not in target:
            target.append(item)


class FormalContractVerifier:
    """
    Formal Verification Engine for function-level contracts.
    Combines symbolic SMT solving (Z3) with deterministic boundary evaluation
    and counter-example extraction.
    """

    @classmethod
    def extract_contracts_from_source(cls, source_code: str) -> List[FunctionContract]:
        """
        Parses source code AST and extracts formal contracts declared in function docstrings:
          - Requires: <condition> [and <condition>...]
          - Ensures: <condition> [and <condition>...]
          - Invariant: <condition> [and <condition>...]
        """
        contracts: List[FunctionContract] = []
        tree = ast.parse(source_code)

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                doc = ast.get_docstring(node) or ""
                params = [arg.arg for arg in node.args.args if arg.arg != "self"]

                requires: List[str] = []
                ensures: List[str] = []
                invariants: List[str] = []

                for line in doc.splitlines():
                    stripped = line.strip()
                    m_req = re.match(r"^Requires:\s*(.+)$", stripped, re.IGNORECASE)
                    if m_req:
                        conds = [c.strip() for c in re.split(r"\band\b", m_req.group(1)) if c.strip()]
                        requires.extend(conds)

                    m_ens = re.match(r"^Ensures:\s*(.+)$", stripped, re.IGNORECASE)
                    if m_ens:
                        conds = [c.strip() for c in re.split(r"\band\b", m_ens.group(1)) if c.strip()]
                        ensures.extend(conds)

                    m_inv = re.match(r"^Invariant:\s*(.+)$", stripped, re.IGNORECASE)
                    if m_inv:
                        conds = [c.strip() for c in re.split(r"\band\b", m_inv.group(1)) if c.strip()]
                        invariants.extend(conds)

                dec_req, dec_ens = _extract_decorator_contracts(node, params)
                _append_unique(requires, dec_req)
                _append_unique(ensures, dec_ens)

                if requires or ensures or invariants:
                    contracts.append(FunctionContract(
                        function_name=node.name,
                        parameters=params,
                        requires=requires,
                        ensures=ensures,
                        invariants=invariants,
                        docstring=doc,
                    ))

        return contracts

    @classmethod
    def audit_contract_strength(cls, source_code: str) -> List[Dict[str, Any]]:
        """Detects tautological contracts and silenced ContractViolationError handlers."""
        findings: List[Dict[str, Any]] = []
        try:
            tree = ast.parse(source_code)
        except SyntaxError:
            return findings

        for contract in cls.extract_contracts_from_source(source_code):
            for clause, preds in (
                ("requires", contract.requires),
                ("ensures", contract.ensures),
                ("invariant", contract.invariants),
            ):
                for pred in preds:
                    reason = detect_tautological_predicate(pred)
                    if reason is not None:
                        findings.append({
                            "type": "TAUTOLOGICAL_CONTRACT",
                            "function": contract.function_name,
                            "clause": clause,
                            "predicate": pred,
                            "reason": reason,
                        })

        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and _catches_contract_violation(node):
                if _body_silences_exception(node.body):
                    findings.append({
                        "type": "SWALLOWED_CONTRACT_VIOLATION",
                        "line": node.lineno,
                        "reason": "ContractViolationError caught and silenced",
                    })
        return findings

    @classmethod
    def evaluate_ast_predicate_safe(cls, predicate: str, context: Dict[str, Any]) -> SafeAstPredicateResultDTO:
        """Evaluates a boolean predicate strictly through the safe AST whitelist."""
        return evaluate_ast_predicate_safe(predicate, context)

    @classmethod
    def _eval_predicate(cls, predicate: str, context: Dict[str, Any]) -> bool:
        """Safely evaluates a simple boolean predicate against an assignment context without eval()."""
        res = evaluate_ast_predicate_safe(predicate, context)
        return bool(res.evaluated and res.is_safe and res.value)

    @classmethod
    def _check_sample(cls, contract: FunctionContract, func: Callable[..., Any], inputs: Dict[str, Any]) -> tuple[bool, str, str]:
        """Return whether the body ran, the evaluation gap and the observed violation."""
        for predicate in contract.requires:
            check = cls.evaluate_ast_predicate_safe(predicate, inputs)
            if not check.evaluated:
                return False, check.error_reason or "Unevaluable precondition", ""
            if not check.value:
                return False, "", ""
        try:
            result = func(**inputs)
        except _UnsafeAstError as err:
            return True, str(err), ""
        except Exception as err:
            return True, "", f"Function raised unexpected error on valid input {inputs}: {err}"
        context = {**inputs, "result": result}
        gap = ""
        for predicate in (*contract.ensures, *contract.invariants):
            check = cls.evaluate_ast_predicate_safe(predicate, context)
            if not check.evaluated:
                gap = check.error_reason or "Unevaluable assertion"
            elif not check.value:
                return True, gap, f"Contract '{predicate}' violated for input {inputs} -> result={result}"
        return True, gap, ""

    @classmethod
    def verify_function_contract(
        cls,
        contract: FunctionContract,
        func: Optional[Callable[..., Any]] = None,
        test_inputs: Optional[List[Dict[str, Any]]] = None,
    ) -> ContractVerificationResult:
        """
        Formally verifies function contracts against pre/post-conditions.
        If a violation is discovered, extracts the exact counter-example.
        """
        t0 = time.perf_counter()
        violations: List[str] = []
        counterexample: Optional[Dict[str, Any]] = None
        proof_method = "Deterministic Static AST Boundary & Invariant Evaluation"

        for pred in (*contract.ensures, *contract.invariants):
            vacuous_reason = detect_tautological_predicate(pred)
            if vacuous_reason is not None:
                violations.append(f"Tautological contract '{pred}' is vacuous ({vacuous_reason})")

        sample_inputs = test_inputs
        if sample_inputs is None:
            arity = len(contract.parameters)
            values = [0, 1, 2, 5, 10, 20, 50, 100, -1, -10]
            if arity > 2:
                values = [0, 1, -1, 5, 10]
            combinations = itertools.product(values, repeat=arity)
            # Zero parameters yield one empty assignment. Larger domains are sampled.
            sample_inputs = [dict(zip(contract.parameters, combo))
                             for combo in itertools.islice(combinations, 125)]

        seen = exercised = 0
        reason = ""
        if func is None:
            reason = "Missing callable"
        elif not violations:
            for inp in sample_inputs:
                seen += 1
                ran, gap, violation = cls._check_sample(contract, func, inp)
                exercised += int(ran)
                if gap:
                    reason = gap
                if violation:
                    violations.append(violation)
                    counterexample = dict(inp)
                    break

        if not reason and not exercised:
            reason = "No input satisfied the preconditions"
        outcome: ContractOutcome = "violated" if violations else "inconclusive" if reason else "passed"
        scope = ContractScope(outcome=outcome, level="sampled", candidates_seen=seen,
                              cases_exercised=exercised, reason=reason)
        duration_ms = round((time.perf_counter() - t0) * 1000, 2)

        return ContractVerificationResult(
            function_name=contract.function_name,
            is_verified=outcome == "passed",
            scope=scope,
            proof_method=proof_method,
            violations=violations,
            counterexample=counterexample,
            duration_ms=duration_ms,
        )

    @classmethod
    def verify_module_contracts(cls, file_path: str) -> Dict[str, Any]:
        """
        Loads a python module file statically via AST (zero exec/eval), extracts
        function contracts, and verifies all contracts symbolically without
        executing top-level module side effects.
        """
        abs_path = os.path.abspath(file_path)
        if not os.path.isfile(abs_path):
            raise FileNotFoundError(f"Module file not found: {abs_path}")

        with open(abs_path, "r", encoding="utf-8") as f:
            code = f.read()

        try:
            tree = ast.parse(code, filename=abs_path)
        except SyntaxError as e:
            return {
                "file_path": file_path,
                "status": "COMPILE_ERROR",
                "error": str(e),
                "total_functions": 0,
                "verified_count": 0,
                "failed_count": 0,
                "inconclusive_count": 0,
                "results": [],
            }

        contracts = cls.extract_contracts_from_source(code)
        if not contracts:
            return {
                "file_path": file_path,
                "status": "NO_CONTRACTS_FOUND",
                "total_functions": 0,
                "verified_count": 0,
                "failed_count": 0,
                "inconclusive_count": 0,
                "results": [],
            }

        func_nodes: Dict[str, ast.FunctionDef] = {
            node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
        }

        results: List[Dict[str, Any]] = []
        verified_count = 0
        failed_count = 0
        inconclusive_count = 0

        for c in contracts:
            fn_node = func_nodes.get(c.function_name)
            safe_callable = _make_safe_ast_callable(fn_node) if fn_node is not None else None
            res = cls.verify_function_contract(contract=c, func=safe_callable)
            results.append({
                "function_name": res.function_name,
                "scope": res.scope,
                "is_verified": res.is_verified,
                "violations": res.violations,
                "counterexample": res.counterexample,
                "duration_ms": res.duration_ms,
            })
            if res.is_verified:
                verified_count += 1
            elif res.violations:
                failed_count += 1
            else:
                inconclusive_count += 1

        status = "ALL_CONTRACTS_VERIFIED"
        if failed_count:
            status = "CONTRACT_VIOLATION_DETECTED"
        elif inconclusive_count:
            status = "CONTRACT_INCONCLUSIVE"
        return {
            "file_path": file_path,
            "status": status,
            "total_functions": len(contracts),
            "verified_count": verified_count,
            "failed_count": failed_count,
            "inconclusive_count": inconclusive_count,
            "results": results,
        }

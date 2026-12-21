# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Record and query local, append-only evidence for named Python contract properties."""

import argparse
import ast
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.reasoning import formal_contract_verifier as verifier


def _covered_path(root: Path, name: str) -> Path:
    path = root / name
    if Path(name).is_absolute() or not path.resolve().is_relative_to(root) or ".." in Path(name).parts:
        raise ValueError(f"Covered path outside repository: {name}")
    return path


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_ast_digest(node: ast.AST) -> str:
    """Hashes canonical AST structure ignoring comments, whitespace, and line numbers."""
    return _digest(ast.dump(node, include_attributes=False).encode("utf-8"))


def _index_functions(source: bytes) -> dict[str, ast.FunctionDef]:
    tree = ast.parse(source)
    return {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}


def _extract_opaque_contract_digest(source: bytes, fn_name: str, fn_node: ast.FunctionDef) -> str | None:
    """Hashes signature + declared contract clauses only (AnTT opaque-by-default boundary)."""
    contracts = verifier.FormalContractVerifier.extract_contracts_from_source(source.decode("utf-8"))
    contract = next((c for c in contracts if c.function_name == fn_name), None)
    if contract is None:
        return None
    sig_payload = {
        "name": fn_node.name,
        "args": ast.dump(fn_node.args, include_attributes=False),
        "returns": ast.dump(fn_node.returns, include_attributes=False) if fn_node.returns is not None else "",
        "requires": contract.requires,
        "ensures": contract.ensures,
        "invariants": contract.invariants,
    }
    return _digest(json.dumps(sig_payload, sort_keys=True).encode("utf-8"))


def _collect_local_callees(fn_node: ast.FunctionDef) -> set[str]:
    callees: set[str] = set()
    for node in ast.walk(fn_node):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id != fn_node.name:
            callees.add(node.func.id)
    return callees


def _symbol_snapshot(root: Path, module: str, function: str, extra_covers: list[str]) -> dict[str, str]:
    snapshot = {
        "@verifier": _digest(Path(verifier.__file__).read_bytes()),
        "@ledger": _digest(Path(__file__).read_bytes()),
    }
    source = _covered_path(root, module).read_bytes()
    funcs = _index_functions(source)
    target = funcs.get(function)
    if target is None:
        raise ValueError(f"Function '{function}' not found in {module}")
    snapshot[f"{module}::{function}"] = _canonical_ast_digest(target)
    for callee_name in sorted(_collect_local_callees(target)):
        callee_node = funcs.get(callee_name)
        if callee_node is None:
            continue
        contract_digest = _extract_opaque_contract_digest(source, callee_name, callee_node)
        if contract_digest is not None:
            snapshot[f"{module}::{callee_name}#contract"] = contract_digest
        else:
            snapshot[f"{module}::{callee_name}"] = _canonical_ast_digest(callee_node)
    for name in extra_covers:
        if name != module:
            snapshot[name] = _digest(_covered_path(root, name).read_bytes())
    return snapshot


def _resolve_snapshot_entry(root: Path, name: str) -> str:
    if name == "@verifier":
        return _digest(Path(verifier.__file__).read_bytes())
    if name == "@ledger":
        return _digest(Path(__file__).read_bytes())
    if "::" in name:
        mod_rel, sym_spec = name.split("::", 1)
        is_opaque = sym_spec.endswith("#contract")
        fn_name = sym_spec[: -len("#contract")] if is_opaque else sym_spec
        source = _covered_path(root, mod_rel).read_bytes()
        fn_node = _index_functions(source).get(fn_name)
        if fn_node is None:
            raise ValueError(f"Missing symbol: {name}")
        if is_opaque:
            opaque_digest = _extract_opaque_contract_digest(source, fn_name, fn_node)
            if opaque_digest is None:
                raise ValueError(f"Contract removed from symbol: {name}")
            return opaque_digest
        return _canonical_ast_digest(fn_node)
    return _digest(_covered_path(root, name).read_bytes())


def _snapshot(root: Path, names: list[str]) -> dict[str, str]:
    snapshot = {"@verifier": _digest(Path(verifier.__file__).read_bytes()),
                "@ledger": _digest(Path(__file__).read_bytes())}
    for name in names:
        snapshot[name] = _digest(_covered_path(root, name).read_bytes())
    return snapshot


def _measure(source: bytes, function: str, predicate: str | None) -> Any:
    tree = ast.parse(source)
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == function]
    if len(nodes) != 1:
        raise ValueError("Expected one uniquely named function")
    peer_nodes = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name != function}
    contracts = verifier.FormalContractVerifier.extract_contracts_from_source(source.decode("utf-8"))
    contract = next((c for c in contracts if c.function_name == function), None)
    if contract is None:
        raise ValueError("Function has no declared contract")
    if predicate is not None:
        if predicate not in (*contract.ensures, *contract.invariants):
            raise ValueError("Predicate does not match a declared postcondition or invariant")
        contract = replace(contract, ensures=[predicate], invariants=[])
    peer_callables = {name: verifier._make_safe_ast_callable(p_node) for name, p_node in peer_nodes.items()}
    return verifier.FormalContractVerifier.verify_function_contract(
        contract, verifier._make_safe_ast_callable(nodes[0], peer_callables=peer_callables))


def record(root: Path, db: Path, args: argparse.Namespace) -> dict[str, Any]:
    module = Path(args.module).as_posix()
    names = sorted({Path(n).as_posix() for n in (module, *args.covers)})
    if any(n in {"@ledger", "@verifier"} for n in names):
        raise ValueError("Reserved fingerprint name")
    granularity = getattr(args, "granularity", "file") or "file"
    source = _covered_path(root, module).read_bytes()
    if granularity == "symbol":
        before = _symbol_snapshot(root, module, args.function, names)
    else:
        before = _snapshot(root, names)
        if before[module] != _digest(source):
            raise ValueError("Source changed before measurement")
    result = _measure(source, args.function, args.predicate)
    binding: dict[str, Any] = dict(module=module, function=args.function, predicate=args.predicate, covers=names)
    if granularity == "symbol":
        binding["granularity"] = "symbol"
    entry = dict(id=args.id, recorded_at=datetime.now(timezone.utc).isoformat(),
                 binding=binding, snapshot=before, scope=result.scope,
                 state=result.scope["outcome"], counterexample=result.counterexample,
                 digest=_digest(json.dumps(before, sort_keys=True).encode()))
    db.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("CREATE TABLE IF NOT EXISTS evidence (id TEXT NOT NULL, payload TEXT NOT NULL)")
        conn.execute("CREATE INDEX IF NOT EXISTS by_property ON evidence(id)")
        last = conn.execute("SELECT payload FROM evidence WHERE id=? ORDER BY rowid DESC LIMIT 1",
                            (args.id,)).fetchone()
        if last and json.loads(last[0])["binding"] != binding:
            raise ValueError("Property ID already has a different binding")
        after = _symbol_snapshot(root, module, args.function, names) if granularity == "symbol" else _snapshot(root, names)
        if after != before:
            raise ValueError("Covered inputs changed during measurement")
        conn.execute("INSERT INTO evidence VALUES (?, ?)", (args.id, json.dumps(entry)))
    return entry


def _current(root: Path, row: dict[str, Any]) -> dict[str, Any]:
    changed = []
    for name, old_hash in row["snapshot"].items():
        try:
            matches = _resolve_snapshot_entry(root, name) == old_hash
        except (OSError, ValueError, SyntaxError, UnicodeError):
            matches = False
        if not matches:
            changed.append(name)
    return {**row, "state": "stale" if changed else row["state"], "changed": changed}


def inspect(root: Path, db: Path, key: str | None, history: bool) -> dict[str, Any]:
    rows = []
    if db.exists():
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            if key is None:
                query = "SELECT payload FROM evidence WHERE rowid IN (SELECT max(rowid) FROM evidence GROUP BY id) ORDER BY id"
                rows = conn.execute(query).fetchall()
            else:
                query = "SELECT payload FROM evidence WHERE id=? ORDER BY rowid"
                if not history:
                    query += " DESC LIMIT 1"
                rows = conn.execute(query, (key,)).fetchall()
    entries = [json.loads(payload) for payload, in rows]
    if history:
        return {"id": key, "history": entries}
    if key is not None:
        return _current(root, entries[0]) if entries else {"id": key, "state": "unknown"}
    properties = [_current(root, row) for row in entries]
    return {"properties": properties, "state": "passed" if properties and all(
        row["state"] == "passed" for row in properties) else "needs_evidence"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    commands = parser.add_subparsers(dest="command", required=True)
    rec = commands.add_parser("record")
    rec.add_argument("id")
    rec.add_argument("module")
    rec.add_argument("function")
    rec.add_argument("--predicate")
    rec.add_argument("--covers", nargs="*", default=[])
    rec.add_argument("--granularity", choices=("file", "symbol"), default="file")
    status_parser = commands.add_parser("status")
    status_parser.add_argument("id", nargs="?")
    history_parser = commands.add_parser("history")
    history_parser.add_argument("id")
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        if args.id is not None and not args.id.strip():
            raise ValueError("Property ID must contain text")
        db = _covered_path(root, ".synapse/property-evidence.sqlite3")
        if args.command == "record":
            output = record(root, db, args)
        else:
            output = inspect(root, db, args.id, args.command == "history")
    except (OSError, ValueError, UnicodeError, SyntaxError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    print(json.dumps(output, sort_keys=True))
    return int(output.get("state", "passed") != "passed")


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Universal Test Impact Analyzer (Graphify AST-Powered)
---------------------------------------------------
Analyzes which Test Cases are directly or transitively impacted
when Page Classes or Helper classes are modified, saving CI/CD execution time.
Supports dynamic target repository resolution (CLI flag, CWD auto-detect, ENV var).

Usage:
  python3 tools/test_impact.py --file Keywords/pages/CommonCategoryPage.groovy
  python3 tools/test_impact.py --git-diff
  python3 tools/test_impact.py "D:/target-project" --git-diff
"""
import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:
    pass


import os
import sys
import hashlib
import json
import glob
import re
import argparse
import subprocess
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath
from typing import Any, List, Mapping, Optional, Dict, Sequence, Tuple

# Enforce UTF-8 stdout encoding for Windows console compatibility
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HUB_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))


def resolve_target_repo(cli_target: Any=None, cli_repo: Any=None) -> Any:
    """
    Resolves the target repository path for test impact analysis:
    1. Explicit CLI flag: --repo / --path or positional target.
    2. Environment variable: TARGET_PROJECT_DIR.
    3. Current Working Directory (if different from Hub).
    4. Default fallback: QA Hub root (parent of tools/).
    """
    chosen = cli_repo or cli_target
    if chosen:
        resolved = os.path.abspath(chosen)
        if not os.path.exists(resolved):
            raise FileNotFoundError(f"Target repository path not found: {resolved}")
        return resolved

    env_dir = os.environ.get("TARGET_PROJECT_DIR")
    if env_dir and os.path.exists(env_dir):
        return os.path.abspath(env_dir)

    cwd = os.path.abspath(os.getcwd())
    if cwd.lower() != HUB_ROOT.lower():
        return cwd

    return HUB_ROOT


def build_fallback_graph(repo_root: Any) -> Any:
    """
    Builds a lightweight in-memory AST/token dependency graph when graphify-out/graph.json is absent.
    Scans Keywords/ (or src/) for classes and Scripts/ (or tests/) for references.
    """
    nodes = []
    edges = []
    class_map = {}

    # 1. Scan Keywords / src classes
    class_files = []
    for ext in ("*.groovy", "*.java", "*.ts", "*.py"):
        for sub in ("Keywords", "src", "pages", "helpers"):
            for f in glob.glob(os.path.join(repo_root, sub, "**", ext), recursive=True):
                class_files.append(f)
                cls_name = os.path.splitext(os.path.basename(f))[0]
                rel_path = os.path.relpath(f, repo_root).replace("\\", "/")
                class_map[cls_name] = rel_path
                nodes.append({"id": cls_name, "label": cls_name, "file": rel_path})

    # Inter-class dependencies (e.g. PlanningPage extends BasePage)
    for f in class_files:
        cls_name = os.path.splitext(os.path.basename(f))[0]
        try:
            with open(f, "r", encoding="utf-8", errors="ignore") as fp:
                content = fp.read()
            for other_cls in class_map:
                if other_cls != cls_name and re.search(r"\b" + re.escape(other_cls) + r"\b", content):
                    edges.append({"source": cls_name, "target": other_cls})
        except (OSError, UnicodeDecodeError):
            content = ""

    # 2. Scan Scripts / tests
    script_patterns = [
        os.path.join(repo_root, "Scripts", "**", "*.groovy"),
        os.path.join(repo_root, "tests", "**", "*.spec.ts"),
        os.path.join(repo_root, "tests", "**", "*.test.ts"),
        os.path.join(repo_root, "tests", "**", "test_*.py"),
    ]
    for pat in script_patterns:
        for f in glob.glob(pat, recursive=True):
            rel_path = os.path.relpath(f, repo_root).replace("\\", "/")
            parent_dir = os.path.basename(os.path.dirname(f))
            file_base = os.path.splitext(os.path.basename(f))[0]
            if file_base.startswith("Script") and parent_dir and parent_dir != "Scripts":
                script_label = parent_dir
            else:
                script_label = file_base

            nodes.append({"id": rel_path, "label": script_label, "file": rel_path})

            try:
                with open(f, "r", encoding="utf-8", errors="ignore") as fp:
                    content = fp.read()
                for cls_name in class_map:
                    # Word-boundary match: "BorrowPage" must not hit inside
                    # "ApprovalBorrowPage" (substring match over-counted).
                    if re.search(r"\b" + re.escape(cls_name) + r"\b", content):
                        edges.append({"source": rel_path, "target": cls_name})
            except (OSError, UnicodeDecodeError):
                content = ""

    return {"nodes": nodes, "edges": edges}


def merge_graphs(primary: Any, fallback: Any) -> Any:
    """Unions two graph dicts (nodes by id, edges by (source, target)).

    The Graphify graph can silently miss edges (its Groovy extractor fails on
    GString/closure-heavy files), so the grep-based fallback graph is always
    merged in. Over-inclusion is the safe direction for impact analysis.
    """
    merged: Dict[str, List[Any]] = {"nodes": [], "edges": []}
    seen_nodes, seen_edges = set(), set()
    for node in list(primary.get("nodes", [])) + list(fallback.get("nodes", [])):
        node_id = node.get("id")
        if node_id and node_id not in seen_nodes:
            seen_nodes.add(node_id)
            merged["nodes"].append(node)
    for edge in list(primary.get("edges", [])) + list(fallback.get("edges", [])):
        key = (edge.get("source"), edge.get("target"))
        if key not in seen_edges:
            seen_edges.add(key)
            merged["edges"].append(edge)
    return merged


def load_graph(repo_root: Any=None) -> Any:
    root = repo_root or HUB_ROOT
    graph_data = None
    graph_path = os.path.join(root, "graphify-out", "graph.json")
    if os.path.exists(graph_path):
        with open(graph_path, "r", encoding="utf-8") as fp:
            graph_data = json.load(fp)
    else:
        hub_graph = os.path.join(HUB_ROOT, "graphify-out", "graph.json")
        if os.path.exists(hub_graph):
            with open(hub_graph, "r", encoding="utf-8") as fp:
                graph_data = json.load(fp)

    # Always union the ground-truth fallback graph: when the target repo has a
    # (possibly incomplete) graphify-out/graph.json the grep scan below is the
    # only thing guaranteeing script->class edges actually exist.
    fallback = build_fallback_graph(root)
    if graph_data is None:
        return fallback
    return merge_graphs(graph_data, fallback)


def get_git_modified_files(repo_root: Any=None) -> Any:
    root = repo_root or HUB_ROOT
    try:
        res = subprocess.run(
            ["git", "-C", root, "diff", "--name-only", "HEAD"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=True,
            timeout=30.0
        )
        files = [line.strip() for line in res.stdout.splitlines() if line.strip()]
        return files
    except Exception as e:
        print(f"⚠️  Failed to retrieve git diff from {root}: {e}")
        return []


def get_total_test_cases(workspace_dir: Any=None, graph_data: Any=None, override_total: Any=None) -> Any:
    """Dynamically counts test cases in repository or knowledge graph."""
    if override_total is not None and override_total > 0:
        return override_total

    root = workspace_dir or HUB_ROOT

    # 1. Scan filesystem for test scripts
    test_patterns = [
        os.path.join(root, "Scripts", "**", "*.groovy"),
        os.path.join(root, "Test Cases", "**", "*.tc"),
        os.path.join(root, "tests", "**", "*.spec.ts"),
        os.path.join(root, "tests", "**", "*.test.ts"),
        os.path.join(root, "tests", "**", "*.spec.js"),
        os.path.join(root, "tests", "**", "*.test.js"),
        os.path.join(root, "tests", "**", "test_*.py"),
        os.path.join(root, "tests", "**", "*_test.py"),
    ]
    files = set()
    for pat in test_patterns:
        files.update(glob.glob(pat, recursive=True))
    if files:
        # Katalon-style repos list one TC twice (Scripts/<TC_x>/ScriptN.groovy
        # AND Test Cases/.../TC_x.tc) — dedupe by the TC identifier so the
        # denominator counts logical test cases, not file copies.
        identities = set()
        for f in files:
            rel = os.path.relpath(f, root).replace("\\", "/")
            match = re.search(r"TC[_-]\d+", rel)
            identities.add(("tc", match.group(0)) if match else ("file", rel))
        return len(identities)

    # 2. Count test case nodes in graph if available
    if graph_data and "nodes" in graph_data:
        tc_nodes = [
            n for n in graph_data["nodes"]
            if any(k in str(n.get("label", "")).lower() or k in str(n.get("name", "")).lower()
                   for k in ["tc-", "testcase", "test_case", "spec"])
        ]
        if tc_nodes:
            return len(tc_nodes)

    return 0


def analyze_impact(graph_data: Any, target_files: Any) -> Any:
    nodes = {n["id"]: n for n in graph_data.get("nodes", [])}
    edges = graph_data.get("edges", [])

    # Map target files to node IDs
    target_node_ids = set()
    for tf in target_files:
        norm_tf = tf.replace("\\", "/")
        base_name = os.path.basename(norm_tf)
        class_name = os.path.splitext(base_name)[0]

        for n_id, n in nodes.items():
            n_file = (n.get("file") or "").replace("\\", "/")
            if norm_tf in n_file or n_id == class_name or n.get("label") == class_name:
                target_node_ids.add(n_id)

    if not target_node_ids:
        return []

    # Build reverse dependency graph (who calls target)
    callers: Dict[Any, Any] = {}
    for edge in edges:
        src = edge.get("source")
        tgt = edge.get("target")
        if tgt not in callers:
            callers[tgt] = set()
        callers[tgt].add(src)

    # BFS to find all upstream impacted nodes
    visited = set()
    queue = list(target_node_ids)
    while queue:
        curr = queue.pop(0)
        if curr in visited:
            continue
        visited.add(curr)
        for parent in callers.get(curr, []):
            if parent not in visited:
                queue.append(parent)

    # Filter for Test Case nodes
    impacted_test_cases = set()
    for node_id in visited:
        node = nodes.get(node_id, {})
        file_path = node.get("file", "")
        label = node.get("label", node_id)

        if "Scripts/" in file_path or "tests/" in file_path or "Test Cases/" in file_path or "TC-" in label or "TC_" in label or "TC" in label:
            impacted_test_cases.add(label)

    return sorted(list(impacted_test_cases))


def get_impacted_test_files(target_files: List[str], repo_root: Optional[str] = None) -> List[str]:
    """
    Returns relative file paths of all test scripts directly or transitively
    impacted by modifications to the given target files.
    """
    root = repo_root or HUB_ROOT
    graph_data = load_graph(root)
    nodes = {n["id"]: n for n in graph_data.get("nodes", [])}
    edges = graph_data.get("edges", [])

    target_node_ids = set()
    impacted_files = set()

    for tf in target_files:
        norm_tf = tf.replace("\\", "/")
        if "tests/" in norm_tf or "Scripts/" in norm_tf or "Test Cases/" in norm_tf or norm_tf.endswith(("_test.py", ".spec.ts", ".test.ts", ".groovy")):
            impacted_files.add(norm_tf)

        base_name = os.path.basename(norm_tf)
        class_name = os.path.splitext(base_name)[0]
        for n_id, n in nodes.items():
            n_file = (n.get("file") or "").replace("\\", "/")
            if norm_tf in n_file or n_id == class_name or n.get("label") == class_name:
                target_node_ids.add(n_id)

    if not target_node_ids and not impacted_files:
        return []

    callers: Dict[Any, Any] = {}
    for edge in edges:
        src = edge.get("source")
        tgt = edge.get("target")
        if tgt not in callers:
            callers[tgt] = set()
        callers[tgt].add(src)

    visited = set()
    queue = list(target_node_ids)
    while queue:
        curr = queue.pop(0)
        if curr in visited:
            continue
        visited.add(curr)
        for parent in callers.get(curr, []):
            if parent not in visited:
                queue.append(parent)

    for node_id in visited:
        node = nodes.get(node_id, {})
        file_path = (node.get("file") or "").replace("\\", "/")
        if "Scripts/" in file_path or "tests/" in file_path or "Test Cases/" in file_path:
            impacted_files.add(file_path)

    return sorted(list(impacted_files))



_DEP_MANIFEST_NAMES = frozenset({
    "pyproject.toml",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "cargo.toml",
    "cargo.lock",
    "pipfile",
    "pipfile.lock",
    "poetry.lock",
    "uv.lock",
})
_VALID_CHANGE_TYPES = frozenset({"modified", "added", "deleted", "renamed", "dependency", "business"})
_BUSINESS_EXTS = frozenset({".md", ".feature", ".xlsx", ".csv", ".txt", ".rst"})


@dataclass(frozen=True)
class ChangeEntry:
    """Normalized relative change entry participating in an ImpactInventory."""

    path: str
    change_type: str
    old_path: str = ""


@dataclass(frozen=True)
class ImpactInventory:
    """Immutable direct/indirect/trace impact set with reasoned full-suite fallback."""

    base_rev: str
    candidate_sha: str
    entries: Tuple[ChangeEntry, ...]
    direct_tests: Tuple[str, ...]
    indirect_tests: Tuple[str, ...]
    trace_tests: Tuple[str, ...]
    unmatched_changes: Tuple[str, ...]
    fallback_full_suite: bool
    fallback_reason: str
    evidence_digest: str
    status: str


def validate_relative_change_path(raw: str) -> str:
    """Validate and POSIX-normalize a repository-relative change path."""
    if not isinstance(raw, str):
        raise ValueError("Change path must be a string")
    text = raw.strip()
    if not text or any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ValueError("Change path must be non-empty printable text")
    if text.startswith("-"):
        raise ValueError(f"Invalid change path flag prefix: {text}")
    norm = text.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        raise ValueError(f"Absolute change path is rejected: {text}")
    parts = norm.split("/")
    if any(p == ".." for p in parts):
        raise ValueError(f"Parent traversal in change path is rejected: {text}")
    cleaned = str(PurePosixPath(norm))
    if not cleaned or cleaned in (".", ".."):
        raise ValueError(f"Invalid relative change path: {text}")
    return cleaned


def _classify_change_type(path: str, explicit: str = "") -> str:
    name = PurePosixPath(path).name.lower()
    if name in _DEP_MANIFEST_NAMES or (name.startswith("requirements") and name.endswith(".txt")):
        return "dependency"
    if explicit in _VALID_CHANGE_TYPES:
        return explicit
    ext = PurePosixPath(path).suffix.lower()
    if ext in _BUSINESS_EXTS:
        return "business"
    return "modified"


def _normalize_single_change(item: Any) -> ChangeEntry:
    old_path = ""
    explicit = ""
    if isinstance(item, ChangeEntry):
        path = validate_relative_change_path(item.path)
        old_path = validate_relative_change_path(item.old_path) if item.old_path else ""
        explicit = item.change_type
    elif isinstance(item, Mapping):
        raw_path = item.get("path")
        if not isinstance(raw_path, str):
            raise ValueError("Change record requires string 'path'")
        path = validate_relative_change_path(raw_path)
        if item.get("old_path"):
            old_path = validate_relative_change_path(str(item["old_path"]))
        explicit = str(item.get("change_type") or "").strip().lower()
        if old_path and not explicit:
            explicit = "renamed"
    elif isinstance(item, str) and " -> " in item:
        left, right = item.split(" -> ", 1)
        old_path = validate_relative_change_path(left)
        path = validate_relative_change_path(right)
        explicit = "renamed"
    elif isinstance(item, str):
        path = validate_relative_change_path(item)
    else:
        raise ValueError("Unsupported change inventory item")
    return ChangeEntry(path=path, change_type=_classify_change_type(path, explicit), old_path=old_path)


def normalize_change_inventory(
    changes: Sequence[Any],
    *,
    base_rev: str = "",
    candidate_sha: str = "",
) -> List[ChangeEntry]:
    """Normalize string/rename/dict change records into validated ChangeEntry objects."""
    _ = (base_rev, candidate_sha)
    out: Dict[Tuple[str, str, str], ChangeEntry] = {}
    for item in changes:
        entry = _normalize_single_change(item)
        out[(entry.path, entry.change_type, entry.old_path)] = entry
    return [out[k] for k in sorted(out)]


def _is_test_node_path(file_path: str) -> bool:
    norm = file_path.replace("\\", "/")
    return (
        "Scripts/" in norm
        or "tests/" in norm
        or "Test Cases/" in norm
        or norm.endswith(("_test.py", ".spec.ts", ".test.ts", ".groovy"))
    )


def _compute_direct_indirect(
    graph_data: Mapping[str, Any],
    lookup_paths: Sequence[str],
    allowed_tests: set[str],
) -> Tuple[set[str], set[str], set[str]]:
    nodes_raw = graph_data.get("nodes")
    edges_raw = graph_data.get("edges")
    if not isinstance(nodes_raw, list) or not isinstance(edges_raw, list):
        raise ValueError("invalid_graph")
    nodes = {n["id"]: n for n in nodes_raw if isinstance(n, Mapping) and "id" in n}
    callers: Dict[Any, set[Any]] = {}
    for edge in edges_raw:
        if not isinstance(edge, Mapping):
            raise ValueError("invalid_graph")
        tgt = edge.get("target")
        src = edge.get("source")
        callers.setdefault(tgt, set()).add(src)

    direct: set[str] = set()
    indirect: set[str] = set()
    matched_paths: set[str] = set()
    for lp in lookup_paths:
        target_ids = set()
        class_name = os.path.splitext(os.path.basename(lp))[0]
        if _is_test_node_path(lp) and (not allowed_tests or lp in allowed_tests):
            direct.add(lp)
            matched_paths.add(lp)
        for n_id, node in nodes.items():
            n_file = str(node.get("file") or "").replace("\\", "/")
            if lp in n_file or n_id == class_name or node.get("label") == class_name:
                target_ids.add(n_id)
        if not target_ids:
            continue
        direct_callers = set()
        for tid in target_ids:
            direct_callers.update(callers.get(tid, set()))
        visited = set(target_ids)
        queue = list(direct_callers)
        hops = {cid: 1 for cid in direct_callers}
        while queue:
            curr = queue.pop(0)
            if curr in visited:
                continue
            visited.add(curr)
            depth = hops.get(curr, 1)
            n_file = str(nodes.get(curr, {}).get("file") or "").replace("\\", "/")
            if n_file and _is_test_node_path(n_file) and (not allowed_tests or n_file in allowed_tests):
                matched_paths.add(lp)
                if depth == 1:
                    direct.add(n_file)
                else:
                    indirect.add(n_file)
            for parent in callers.get(curr, set()):
                if parent not in visited:
                    hops[parent] = depth + 1
                    queue.append(parent)
    indirect.difference_update(direct)
    return direct, indirect, matched_paths


def _collect_trace_matches(
    entries: Sequence[ChangeEntry],
    trace_links: Mapping[str, Sequence[str]] | None,
    allowed: set[str],
) -> Tuple[set[str], set[str]]:
    if not trace_links:
        return set(), set()
    norm_links = {
        validate_relative_change_path(k): [validate_relative_change_path(v) for v in vals]
        for k, vals in trace_links.items()
    }
    trace_all: set[str] = set()
    matched: set[str] = set()
    for entry in entries:
        keys = (entry.path, entry.old_path) if entry.old_path else (entry.path,)
        for k in keys:
            linked = norm_links.get(k)
            if not linked:
                continue
            matched.add(entry.path)
            trace_all.update(t for t in linked if not allowed or t in allowed)
    return trace_all, matched


def build_impact_inventory(
    repo_root: str,
    changes: Sequence[Any],
    *,
    base_rev: str = "",
    candidate_sha: str = "",
    trace_links: Mapping[str, Sequence[str]] | None = None,
    all_tests: Sequence[str] | None = None,
    graph_data: Mapping[str, Any] | None = None,
) -> ImpactInventory:
    """Compute a deterministic ImpactInventory with direct/indirect/trace union and fallback."""
    entries = normalize_change_inventory(changes, base_rev=base_rev, candidate_sha=candidate_sha)
    allowed = {validate_relative_change_path(t) for t in (all_tests or ())}
    if not entries:
        digest = hashlib.sha256(
            json.dumps(
                {"base_rev": base_rev, "candidate_sha": candidate_sha, "entries": [], "status": "no_changes"},
                sort_keys=True, separators=(",", ":"), ensure_ascii=True,
            ).encode("utf-8")
        ).hexdigest()
        return ImpactInventory(
            base_rev=base_rev, candidate_sha=candidate_sha, entries=(),
            direct_tests=(), indirect_tests=(), trace_tests=(), unmatched_changes=(),
            fallback_full_suite=False, fallback_reason="", evidence_digest=digest, status="no_changes",
        )

    direct_all: set[str] = set()
    indirect_all: set[str] = set()
    trace_all, matched_changes = _collect_trace_matches(entries, trace_links, allowed)

    loaded_graph = graph_data if graph_data is not None else load_graph(repo_root)
    code_paths = [e.path for e in entries if e.change_type != "business"]
    code_lookups = [p for e in entries if e.change_type != "business" for p in ((e.path, e.old_path) if e.old_path else (e.path,))]
    graph_error = ""
    graph_empty = False
    if code_lookups:
        try:
            g_direct, g_indirect, g_matched = _compute_direct_indirect(loaded_graph, code_lookups, allowed)
            graph_empty = not loaded_graph.get("nodes")
            direct_all.update(g_direct)
            indirect_all.update(g_indirect)
            matched_changes.update(
                e.path for e in entries if e.path in g_matched or (e.old_path and e.old_path in g_matched)
            )
        except ValueError:
            graph_error = "invalid_graph"

    unmatched = tuple(sorted(e.path for e in entries if e.path not in matched_changes))
    has_dep = any(e.change_type == "dependency" for e in entries)
    has_unmatched_del = any(e.change_type == "deleted" and e.path in unmatched for e in entries)
    fallback_reason = ""
    if graph_error:
        fallback_reason = graph_error
    elif has_dep:
        fallback_reason = "dependency_change"
    elif has_unmatched_del:
        fallback_reason = "deleted_unknown_dependents"
    elif code_paths and graph_empty:
        fallback_reason = "missing_graph"
    elif unmatched:
        fallback_reason = "unmatched_changes"

    fallback = bool(fallback_reason)
    status = "fallback_full_suite" if fallback else "scoped"
    payload = {
        "base_rev": base_rev,
        "candidate_sha": candidate_sha,
        "entries": [asdict(e) for e in entries],
        "direct_tests": sorted(direct_all),
        "indirect_tests": sorted(indirect_all),
        "trace_tests": sorted(trace_all),
        "unmatched_changes": list(unmatched),
        "fallback_full_suite": fallback,
        "fallback_reason": fallback_reason,
        "status": status,
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    return ImpactInventory(
        base_rev=base_rev,
        candidate_sha=candidate_sha,
        entries=tuple(entries),
        direct_tests=tuple(sorted(direct_all)),
        indirect_tests=tuple(sorted(indirect_all)),
        trace_tests=tuple(sorted(trace_all)),
        unmatched_changes=unmatched,
        fallback_full_suite=fallback,
        fallback_reason=fallback_reason,
        evidence_digest=digest,
        status=status,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Universal Test Impact Analyzer")
    parser.add_argument("target", nargs="?", default=None, help="Target repository path to analyze")
    parser.add_argument("--repo", "--path", dest="repo_path", default=None, help="Target repository path")
    parser.add_argument("--file", "-f", nargs="+", help="Target modified files (e.g. Keywords/pages/CommonCategoryPage.groovy)")
    parser.add_argument("--git-diff", action="store_true", help="Analyze git modified files automatically")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    parser.add_argument("--total", "-t", type=int, default=None, help="Explicit total test case count override")
    args = parser.parse_args()

    try:
        target_repo = resolve_target_repo(cli_target=args.target, cli_repo=args.repo_path)
    except FileNotFoundError as e:
        print(f"❌ Error: {e}")
        return 1

    target_files = []
    if args.file:
        target_files.extend(args.file)
    if args.git_diff or not target_files:
        git_files = get_git_modified_files(target_repo)
        target_files.extend([f for f in git_files if "Keywords/" in f or "pages/" in f or "src/" in f])

    if not target_files:
        print("ℹ️  No Page Class / Keywords files specified or modified in git.")
        return 0

    graph_data = load_graph(target_repo)
    impacted_tcs = analyze_impact(graph_data, target_files)

    total_tcs = get_total_test_cases(target_repo, graph_data, args.total)
    if total_tcs == 0:
        total_tcs = max(len(impacted_tcs), 1)

    impacted_count = len(impacted_tcs)
    saved_count = max(0, total_tcs - impacted_count)
    reduction_pct = (saved_count / total_tcs * 100) if total_tcs else 0

    if args.json:
        result = {
            "target_repository": target_repo,
            "target_files": target_files,
            "impacted_count": impacted_count,
            "total_test_cases": total_tcs,
            "time_saved_percent": round(reduction_pct, 1),
            "impacted_test_cases": impacted_tcs
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    print("\n" + "=" * 70)
    print("  UNIVERSAL TEST IMPACT ANALYZER (GRAPHIFY AST KNOWLEDGE GRAPH)")
    print("=" * 70)
    print(f"📁 Target Repository : {target_repo}")
    print("🔍 Modified / inspected target files:")
    for tf in target_files:
        print(f"   • {tf}")

    print("\n📊 Test Impact Assessment:")
    print(f"   - Directly impacted Test Cases        : {impacted_count} / {total_tcs} TCs")
    print(f"   - Test Cases unaffected (Skipped)     : {saved_count} TCs")
    print(f"   - CI/CD execution time reduction       : {reduction_pct:.1f}%")

    if impacted_tcs:
        print("\n📋 Candidate Test Cases for re-test:")
        for idx, tc in enumerate(impacted_tcs[:20], 1):
            print(f"   {idx:2d}. {tc}")
        if len(impacted_tcs) > 20:
            print(f"   ... and {len(impacted_tcs) - 20} additional Test Cases.")

    print("\n" + "=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())

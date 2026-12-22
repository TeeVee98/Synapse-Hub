#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/lint/cli_schema_sentinel.py — ACI Tool Call Schema & Contract Drift Validator
-----------------------------------------------------------------------------------
Inspired by Automattic Studio evals, UNICEF ADT-Studio, and Antfu CLI patterns.
Statically analyzes Python AST argparse definitions across tools/ to detect contract
drift against tools/tools_schema.json (missing flags, renamed args, phantom args).
Supports --sync to automatically reconcile schema definitions directly from code truth.
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import asdict, dataclass
import json
import os
import re
import io
import sys
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple

_OVERLAP_STOPWORDS = frozenset({"tools", "synapse", "hub", "module", "and", "the", "for", "with", "from", "into"})


@dataclass(frozen=True)
class ToolOverlapFindingDTO:
    canonical_tool: str
    overlapping_tool: str
    similarity_score: float
    shared_group: str
    recommendation: str


@dataclass(frozen=True)
class CommandMetadataDTO:
    name: str
    namespace: str
    domain_group: str
    tier: str
    audience: str
    aliases: Tuple[str, ...]
    alias_policy: str
    summary_en: str
    summary_vi: str
    examples: Tuple[str, ...]
    engine: str


@dataclass(frozen=True)
class CliMetadataDriftReportDTO:
    canonical_count: int
    accepted_names_count: int
    alias_count: int
    namespace_counts: Dict[str, int]
    missing_metadata_commands: Tuple[str, ...]
    conflicting_aliases: Tuple[str, ...]
    docs_in_sync: bool
    passed: bool


_REQUIRED_CMD_META_KEYS = (
    "namespace",
    "domain_group",
    "tier",
    "audience",
    "alias_policy",
    "summary_en",
    "summary_vi",
    "examples",
    "engine",
)
_VALID_NAMESPACES = frozenset({"core", "hub", "admin", "eval", "lab"})
_VALID_ALIAS_POLICIES = frozenset({"canonical", "convenience", "legacy_compat"})


def _parse_command_metadata(raw_cmd: Dict[str, Any]) -> CommandMetadataDTO:
    aliases_raw = raw_cmd.get("aliases") or []
    examples_raw = raw_cmd.get("examples") or []
    return CommandMetadataDTO(
        name=str(raw_cmd.get("name", "")),
        namespace=str(raw_cmd.get("namespace", "")),
        domain_group=str(raw_cmd.get("domain_group", "")),
        tier=str(raw_cmd.get("tier", "")),
        audience=str(raw_cmd.get("audience", "")),
        aliases=tuple(str(a) for a in aliases_raw if isinstance(a, str) and a),
        alias_policy=str(raw_cmd.get("alias_policy", "")),
        summary_en=str(raw_cmd.get("summary_en", "")),
        summary_vi=str(raw_cmd.get("summary_vi", "")),
        examples=tuple(str(e) for e in examples_raw if isinstance(e, str) and e),
        engine=str(raw_cmd.get("engine", "python")),
    )


_VI_DIACRITICS_RE = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ"
    r"ÀÁẠẢÃÂẦẤẬẨẪĂẰẮẶẲẴÈÉẸẺẼÊỀẾỆỂỄÌÍỊỈĨÒÓỌỎÕÔỒỐỘỔỖƠỜỚỢỞỠÙÚỤỦŨƯỪỨỰỬỮỲÝỴỶỸĐ]"
)
_STALE_GATES_RE = re.compile(r"\b10\s+(?:Quality\s+Gates|Cổng(?:\s+Chất\s+Lượng|\s+DoD)?)\b", re.IGNORECASE)


def render_cli_reference_markdown(specs: Dict[str, Any], lang: str = "en") -> str:
    """Renders deterministic complete bilingual CLI reference markdown from cli_specs.json."""
    active_lang = "vi" if lang == "vi" else "en"
    docs_i18n = specs.get("docs_i18n") or {}
    loc: Dict[str, Any] = docs_i18n.get(active_lang) or docs_i18n.get("en") or {}
    commands = [_parse_command_metadata(c) for c in specs.get("commands", []) if isinstance(c, dict)]
    allowed = specs.get("allowed_subcommands") or []
    core_names = [str(item[0]) for item in specs.get("core_commands", []) if isinstance(item, (list, tuple)) and item]
    core_set = set(core_names)

    ns_counts: Dict[str, int] = {}
    for cmd in commands:
        if cmd.tier != "namespace":
            ns_counts[cmd.namespace] = ns_counts.get(cmd.namespace, 0) + 1

    alias_rows: List[Tuple[str, str, str, str]] = []
    for cmd in sorted(commands, key=lambda c: c.name):
        for al in sorted(cmd.aliases):
            alias_rows.append((al, cmd.name, cmd.namespace, cmd.alias_policy))

    def _desc(cmd: CommandMetadataDTO) -> str:
        text = cmd.summary_vi if active_lang == "vi" else cmd.summary_en
        return text.replace("|", "\\|").replace("\n", " ").strip()

    def _ex(cmd: CommandMetadataDTO) -> str:
        sample = cmd.examples[0] if cmd.examples else f"synapse-hub {cmd.name} --help"
        return f"`{sample}`"

    title = str(loc.get("title", "# Synapse Hub CLI Reference"))
    lang_switch = str(loc.get("lang_switch", ""))
    intro = str(loc.get("intro", ""))
    col_cmd = str(loc.get("col_cmd", "Command"))
    col_domain = str(loc.get("col_domain", "Domain"))
    col_engine = str(loc.get("col_engine", "Engine"))
    col_desc = str(loc.get("col_desc", "Summary"))
    col_example = str(loc.get("col_example", "Example"))
    cmd_word = str(loc.get("cmd_word", "commands"))
    ns_label = str(loc.get("namespaces_label", "Namespaces"))
    via_label = str(loc.get("via_label", "via"))

    lines: List[str] = [
        "<!-- AUTO-GENERATED FROM tools/core/cli_specs.json via cli_schema_sentinel.py --sync-cli-docs -->",
        title,
        "",
        lang_switch,
        "",
        intro,
        "",
        "---",
        "",
        str(loc.get("summary_heading", "## 1. Surface Overview")),
        "",
        f"### Command Inventory ({len(commands)} Canonical Commands, {len(allowed)} Names Including Aliases via `synapse-hub --help --all`)"
        if active_lang == "en"
        else f"### {loc.get('inventory_title', 'Danh Mục Lệnh')} ({len(commands)} {loc.get('canonical_label', 'Lệnh Chuẩn')}, {len(allowed)} {loc.get('accepted_label', 'Tên Khả Dụng')} {via_label} `synapse-hub --help --all`)",
        "",
        f"- **Core CLI**: `{len(core_names)}` {cmd_word} (`{', '.join(core_names)}`)",
        f"- **{ns_label}**: `hub` (`{ns_counts.get('hub', 0)}`), `admin` (`{ns_counts.get('admin', 0)}`), `eval` (`{ns_counts.get('eval', 0)}`), `lab` (`{ns_counts.get('lab', 0)}`)",
        "",
        "---",
        "",
        str(loc.get("core_heading", "## 2. Core CLI")),
        "",
        f"| {col_cmd} | {col_engine} | {col_desc} | {col_example} |",
        "| :--- | :--- | :--- | :--- |",
    ]

    cmd_by_name = {c.name: c for c in commands}
    for cname in core_names:
        c = cmd_by_name.get(cname)
        if c is not None:
            lines.append(f"| `{c.name}` | `{c.engine}` | {_desc(c)} | {_ex(c)} |")

    meta_cmds = sorted((c for c in commands if c.namespace == "core" and c.name not in core_set), key=lambda c: c.name)
    for c in meta_cmds:
        lines.append(f"| `{c.name}` | `{c.engine}` | {_desc(c)} | {_ex(c)} |")

    lines.extend(["", "---", "", str(loc.get("ns_heading", "## 3. Namespaces")), ""])
    ns_titles: Dict[str, str] = loc.get("ns_titles") or {}
    for ns_key in ("hub", "admin", "eval", "lab"):
        lines.append(str(ns_titles.get(ns_key, f"### `{ns_key}`")))
        lines.append("")
        lines.append(f"| {col_cmd} | {col_domain} | {col_engine} | {col_desc} | {col_example} |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        ns_members = sorted(
            (c for c in commands if c.namespace == ns_key),
            key=lambda c: (0 if c.tier == "namespace" else 1, c.domain_group, c.name),
        )
        for c in ns_members:
            lines.append(f"| `{c.name}` | `{c.domain_group}` | `{c.engine}` | {_desc(c)} | {_ex(c)} |")
        lines.append("")

    _append_cli_reference_appendix(lines, loc, alias_rows)
    lines.append("")
    return "\n".join(lines)


def _append_cli_reference_appendix(
    lines: List[str],
    loc: Dict[str, Any],
    alias_rows: List[Tuple[str, str, str, str]],
) -> None:
    """Append cookbook recipes, alias index, exit codes, and environment variable tables."""
    lines.extend(["---", "", str(loc.get("cookbook_heading", "## 4. Quick Cookbook Recipes")), ""])
    for recipe_title, recipe_cmd in loc.get("recipes") or []:
        lines.append(f"- **{recipe_title}**: `{recipe_cmd}`")

    col_alias = str(loc.get("col_alias", "Alias"))
    col_canonical = str(loc.get("col_canonical", "Canonical Command"))
    col_ns = str(loc.get("col_ns", "Namespace"))
    col_policy = str(loc.get("col_policy", "Alias Policy"))
    lines.extend([
        "",
        "---",
        "",
        str(loc.get("alias_heading", "## 5. Alias Index")),
        "",
        f"| {col_alias} | {col_canonical} | {col_ns} | {col_policy} |",
        "| :--- | :--- | :--- | :--- |",
    ])
    for al, canonical, ns_val, policy in alias_rows:
        lines.append(f"| `{al}` | `{canonical}` | `{ns_val}` | `{policy}` |")

    exit_rows = loc.get("exit_codes_rows") or []
    if exit_rows:
        ec_cols = loc.get("exit_codes_cols") or ["Exit Code", "Meaning", "Typical Scenarios"]
        lines.extend([
            "",
            "---",
            "",
            str(loc.get("exit_codes_heading", "## 6. Standard Exit Codes")),
            "",
            f"| {ec_cols[0]} | {ec_cols[1]} | {ec_cols[2]} |",
            "| :--- | :--- | :--- |",
        ])
        for row in exit_rows:
            lines.append(f"| {row[0]} | {row[1]} | {row[2]} |")

    env_rows = loc.get("env_vars_rows") or []
    if env_rows:
        ev_cols = loc.get("env_vars_cols") or ["Variable", "Values", "Behavior"]
        lines.extend([
            "",
            "---",
            "",
            str(loc.get("env_vars_heading", "## 7. Environment Variables")),
            "",
            f"| {ev_cols[0]} | {ev_cols[1]} | {ev_cols[2]} |",
            "| :--- | :--- | :--- |",
        ])
        for row in env_rows:
            lines.append(f"| {row[0]} | {row[1]} | {row[2]} |")


def validate_cli_metadata_and_docs(
    specs_path: str,
    docs_vi_path: Optional[str] = None,
    docs_en_path: Optional[str] = None,
    sync_docs: bool = False,
) -> CliMetadataDriftReportDTO:
    """Validates cli_specs.json metadata completeness, alias uniqueness, and bilingual docs parity."""
    if not os.path.isfile(specs_path):
        raise FileNotFoundError(f"CLI specs file not found: {specs_path}")
    with open(specs_path, "r", encoding="utf-8") as fh:
        specs = json.load(fh)
    raw_cmds = specs.get("commands") or []
    allowed = specs.get("allowed_subcommands") or []

    missing_meta: List[str] = []
    conflicting: List[str] = []
    seen_names: Dict[str, str] = {}
    ns_counts: Dict[str, int] = {}
    derived_allowed: Set[str] = set()

    for raw in raw_cmds:
        if not isinstance(raw, dict) or not raw.get("name"):
            missing_meta.append("<unnamed>")
            continue
        name = str(raw["name"])
        derived_allowed.add(name)
        if name in seen_names:
            conflicting.append(f"duplicate:{name}")
        seen_names[name] = name

        bad_keys = [k for k in _REQUIRED_CMD_META_KEYS if k not in raw or raw[k] in (None, "")]
        if raw.get("namespace") not in _VALID_NAMESPACES:
            bad_keys.append("invalid_namespace")
        if raw.get("alias_policy") not in _VALID_ALIAS_POLICIES:
            bad_keys.append("invalid_alias_policy")
        sen = str(raw.get("summary_en", "")).strip()
        svi = str(raw.get("summary_vi", "")).strip()
        if svi and (svi == sen or not _VI_DIACRITICS_RE.search(svi)):
            bad_keys.append("summary_vi_missing_localization_or_diacritics")
        if _STALE_GATES_RE.search(sen) or _STALE_GATES_RE.search(svi):
            bad_keys.append("stale_10_quality_gates_text")
        if raw.get("namespace") == "core":
            exs = [str(e).strip() for e in (raw.get("examples") or []) if str(e).strip()]
            if not exs or all(e.endswith("--help") for e in exs):
                bad_keys.append("core_placeholder_help_example")
        if bad_keys:
            missing_meta.append(f"{name}({','.join(bad_keys)})")

        ns_val = str(raw.get("namespace", "unknown"))
        ns_counts[ns_val] = ns_counts.get(ns_val, 0) + 1

        for al in raw.get("aliases") or []:
            al_str = str(al)
            derived_allowed.add(al_str)
            if al_str in seen_names:
                conflicting.append(f"{al_str}->{name}(conflicts:{seen_names[al_str]})")
            else:
                seen_names[al_str] = name

    if sorted(derived_allowed) != allowed:
        conflicting.append("allowed_subcommands_drift")

    docs_in_sync = True
    targets: List[Tuple[str, str]] = []
    if docs_vi_path:
        targets.append((docs_vi_path, "vi"))
    if docs_en_path:
        targets.append((docs_en_path, "en"))

    for doc_path, lang_code in targets:
        expected_md = render_cli_reference_markdown(specs, lang=lang_code)
        if sync_docs:
            os.makedirs(os.path.dirname(os.path.abspath(doc_path)), exist_ok=True)
            with open(doc_path, "w", encoding="utf-8", newline="\n") as out_fh:
                out_fh.write(expected_md)
        else:
            if not os.path.isfile(doc_path):
                docs_in_sync = False
            else:
                with open(doc_path, "r", encoding="utf-8") as in_fh:
                    actual_md = in_fh.read()
                if actual_md != expected_md:
                    docs_in_sync = False

    canonical_count = len(raw_cmds)
    accepted_count = len(allowed)
    alias_count = max(0, accepted_count - canonical_count)
    passed = (not missing_meta) and (not conflicting) and docs_in_sync
    return CliMetadataDriftReportDTO(
        canonical_count=canonical_count,
        accepted_names_count=accepted_count,
        alias_count=alias_count,
        namespace_counts=ns_counts,
        missing_metadata_commands=tuple(sorted(missing_meta)),
        conflicting_aliases=tuple(sorted(conflicting)),
        docs_in_sync=docs_in_sync,
        passed=passed,
    )


def _extract_overlap_tokens(tool_entry: Dict[str, Any]) -> Set[str]:
    desc = str(tool_entry.get("description", ""))
    file_path = str(tool_entry.get("file", ""))
    stem = os.path.splitext(os.path.basename(file_path))[0]
    combined = f"{desc} {stem.replace('_', ' ')}"
    return {
        tok
        for tok in re.findall(r"[a-z0-9]+", combined.lower())
        if len(tok) > 2 and tok not in _OVERLAP_STOPWORDS
    }


def detect_tool_overlaps(
    catalog_path: str,
    threshold: float = 0.80,
    cross_category_threshold: float = 0.90,
) -> List[ToolOverlapFindingDTO]:
    """Detects overlapping tool descriptions and duplicate capabilities in TOOL_CATALOG.json."""
    if threshold <= 0.0 or threshold > 1.0:
        raise ValueError("threshold must be within (0.0, 1.0].")
    if cross_category_threshold <= 0.0 or cross_category_threshold > 1.0:
        raise ValueError("cross_category_threshold must be within (0.0, 1.0].")
    if not os.path.isfile(catalog_path):
        raise FileNotFoundError(f"Catalog file not found: {catalog_path}")

    with open(catalog_path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    tools = raw.get("tools", []) if isinstance(raw, dict) else []
    active_tools = [t for t in tools if isinstance(t, dict) and not t.get("superseded_by")]

    findings: List[ToolOverlapFindingDTO] = []
    tokenized = [(_extract_overlap_tokens(t), t) for t in active_tools]
    for i in range(len(tokenized)):
        toks_a, tool_a = tokenized[i]
        if not toks_a:
            continue
        for j in range(i + 1, len(tokenized)):
            toks_b, tool_b = tokenized[j]
            if not toks_b:
                continue
            same_cat = tool_a.get("category") == tool_b.get("category")
            active_threshold = threshold if same_cat else cross_category_threshold
            union_size = len(toks_a | toks_b)
            if union_size == 0:
                continue
            sim = round(len(toks_a & toks_b) / float(union_size), 4)
            if sim >= active_threshold:
                group = (
                    str(tool_a.get("canonical_group") or tool_a.get("category") or "general")
                    if same_cat
                    else "cross-category"
                )
                file_a = str(tool_a.get("file", ""))
                file_b = str(tool_b.get("file", ""))
                findings.append(
                    ToolOverlapFindingDTO(
                        canonical_tool=file_a,
                        overlapping_tool=file_b,
                        similarity_score=sim,
                        shared_group=group,
                        recommendation=f"Consolidate or mark '{file_b}' superseded_by '{file_a}'.",
                    )
                )
    return findings

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Enforce UTF-8 stdout/stderr encoding
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


def _parse_add_argument_call(
    node: ast.Call,
    module_constants: Dict[str, Any],
    module_dict_keys: Dict[str, List[Any]],
    module_sequences: Dict[str, List[Any]],
) -> Optional[Tuple[str, Dict[str, Any]]]:
    """Extracts (canonical_arg_name, metadata) from an argparse add_argument AST Call."""
    arg_names = [
        arg_node.value
        for arg_node in node.args
        if isinstance(arg_node, ast.Constant) and isinstance(arg_node.value, str)
    ]
    if not arg_names:
        return None

    canonical = next((n for n in arg_names if n.startswith("--")), None) or next(
        (n for n in arg_names if n.startswith("-")), arg_names[0]
    )
    if not canonical or canonical in ("-h", "--help"):
        return None

    is_positional = not canonical.startswith("-")
    meta: Dict[str, Any] = {"type": "string"}

    action = None
    arg_type = None
    default_val = None
    req_val = None
    choices_val = None
    help_val = None
    nargs_val = None

    for kw in node.keywords:
        if kw.arg == "action" and isinstance(kw.value, ast.Constant):
            action = kw.value.value
        elif kw.arg == "type" and isinstance(kw.value, ast.Name):
            arg_type = kw.value.id
        elif kw.arg == "default":
            if isinstance(kw.value, ast.Constant):
                default_val = kw.value.value
            elif isinstance(kw.value, ast.Name) and kw.value.id in module_constants:
                default_val = module_constants[kw.value.id]
        elif kw.arg == "required" and isinstance(kw.value, ast.Constant):
            req_val = kw.value.value
        elif kw.arg == "choices":
            if isinstance(kw.value, (ast.List, ast.Tuple)):
                choices_val = [
                    elt.value for elt in kw.value.elts if isinstance(elt, ast.Constant)
                ]
            elif isinstance(kw.value, ast.Name):
                choices_val = module_sequences.get(kw.value.id)
            elif (
                isinstance(kw.value, ast.Call)
                and isinstance(kw.value.func, ast.Name)
                and kw.value.func.id == "list"
                and len(kw.value.args) == 1
                and isinstance(kw.value.args[0], ast.Name)
            ):
                choices_val = module_sequences.get(kw.value.args[0].id)
            elif (
                isinstance(kw.value, ast.Call)
                and isinstance(kw.value.func, ast.Name)
                and kw.value.func.id == "list"
                and len(kw.value.args) == 1
                and isinstance(kw.value.args[0], ast.Call)
                and isinstance(kw.value.args[0].func, ast.Attribute)
                and kw.value.args[0].func.attr == "keys"
                and isinstance(kw.value.args[0].func.value, ast.Name)
                and kw.value.args[0].func.value.id in module_dict_keys
            ):
                choices_val = list(module_dict_keys[kw.value.args[0].func.value.id])
        elif kw.arg == "help" and isinstance(kw.value, ast.Constant):
            help_val = kw.value.value
        elif kw.arg == "nargs" and isinstance(kw.value, ast.Constant):
            nargs_val = kw.value.value

    if action in ("store_true", "store_false"):
        meta["type"] = "boolean"
        meta["default"] = False if action == "store_true" else True
    elif action == "count":
        meta["type"] = "integer"
    elif action == "append":
        meta["type"] = "array"
    elif arg_type == "int":
        meta["type"] = "integer"
    elif arg_type == "float":
        meta["type"] = "number"
    elif arg_type == "bool":
        meta["type"] = "boolean"
    elif nargs_val in ("*", "+") or (isinstance(nargs_val, int) and nargs_val > 1):
        meta["type"] = "array"

    if choices_val is not None:
        meta["choices"] = choices_val

    if default_val is not None:
        meta["default"] = default_val

    if req_val is not None:
        meta["required"] = bool(req_val)
    elif is_positional:
        meta["required"] = nargs_val not in ("?", "*") and default_val is None
    else:
        meta["required"] = False

    if help_val:
        meta["help"] = help_val

    return canonical, meta


def _extract_module_ast_literals(
    tree: ast.Module,
) -> Tuple[Dict[str, Any], Dict[str, List[Any]], Dict[str, List[Any]]]:
    """Extracts top-level literal constants, sequences, and dict key lists from a module AST."""
    module_constants: Dict[str, Any] = {}
    module_dict_keys: Dict[str, List[Any]] = {}
    module_sequences: Dict[str, List[Any]] = {}
    for stmt in tree.body:
        binding = _extract_simple_assignment(stmt)
        if binding is None:
            continue
        target_name, val_node = binding
        if isinstance(val_node, ast.Constant):
            module_constants[target_name] = val_node.value
            continue
        if isinstance(val_node, (ast.List, ast.Tuple)) and all(isinstance(i, ast.Constant) for i in val_node.elts):
            module_sequences[target_name] = [i.value for i in val_node.elts if isinstance(i, ast.Constant)]
            continue
        if isinstance(val_node, ast.Dict):
            keys = [k.value for k in val_node.keys if isinstance(k, ast.Constant)]
            if len(keys) == len(val_node.keys):
                module_dict_keys[target_name] = keys
    return module_constants, module_dict_keys, module_sequences


def _extract_simple_assignment(stmt: ast.stmt) -> Optional[Tuple[str, ast.expr]]:
    """Returns (name, value_expr) for single-target module assignments."""
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
        return stmt.targets[0].id, stmt.value
    if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
        return stmt.target.id, stmt.value
    return None


def _extract_subparser_bindings(
    tree: ast.Module,
    subcommands: Dict[str, Dict[str, Dict[str, Any]]],
) -> Tuple[set[str], Dict[str, str]]:
    """Extracts add_subparsers() and add_parser() variable bindings from a module AST."""
    subparsers_vars: set[str] = set()
    subparser_var_to_cmd: Dict[str, str] = {}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
            continue
        val = node.value
        if not (isinstance(val, ast.Call) and isinstance(val.func, ast.Attribute)):
            continue
        var_name = node.targets[0].id
        if val.func.attr == "add_subparsers":
            subparsers_vars.add(var_name)
        elif val.func.attr == "add_parser" and val.args and isinstance(val.args[0], ast.Constant) and isinstance(val.args[0].value, str):
            cmd_name = val.args[0].value
            subparser_var_to_cmd[var_name] = cmd_name
            subcommands.setdefault(cmd_name, {})
    # A subcommand without flags need not assign the parser to a variable.
    for stmt in ast.walk(tree):
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            call = stmt.value
            if (isinstance(call.func, ast.Attribute) and call.func.attr == "add_parser"
                    and isinstance(call.func.value, ast.Name) and call.func.value.id in subparsers_vars
                    and call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str)):
                subcommands.setdefault(call.args[0].value, {})
    return subparsers_vars, subparser_var_to_cmd


def extract_ast_subparsers(
    py_path: str, *, entrypoint: Optional[str] = None, sibling_entries: Tuple[str, ...] = (),
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Dict[str, Any]]]]:
    """
    Parses a Python file AST into (root_args, subcommands_args_map).
    Maps subcommand parser variables created via *.add_subparsers().add_parser(name)
    to their dedicated subcommand argument schemas.
    """
    if not os.path.isfile(py_path):
        return {}, {}

    try:
        with open(py_path, "r", encoding="utf-8", errors="replace") as f:
            source = f.read()
        tree = ast.parse(source, filename=py_path)
    except Exception:
        return {}, {}

    module_constants, module_dict_keys, module_sequences = _extract_module_ast_literals(tree)

    # Keep parser helpers in the default command. Only carve out explicitly registered CLIs.
    if entrypoint:
        tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == entrypoint]
        if not tree.body:
            raise ValueError(f"Missing CLI entrypoint: {entrypoint}")
    elif sibling_entries:
        tree.body = [node for node in tree.body
                     if not (isinstance(node, ast.FunctionDef) and node.name in sibling_entries)]

    root_args: Dict[str, Dict[str, Any]] = {}
    subcommands: Dict[str, Dict[str, Dict[str, Any]]] = {}
    subparsers_vars, subparser_var_to_cmd = _extract_subparser_bindings(tree, subcommands)

    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
        ):
            parsed = _parse_add_argument_call(node, module_constants, module_dict_keys, module_sequences)
            if not parsed:
                continue
            canonical, meta = parsed
            recv = node.func.value
            if isinstance(recv, ast.Name) and recv.id in subparser_var_to_cmd:
                cmd_name = subparser_var_to_cmd[recv.id]
                subcommands.setdefault(cmd_name, {})[canonical] = meta
            else:
                root_args[canonical] = meta

    return root_args, subcommands


def extract_ast_arguments(py_path: str) -> Dict[str, Dict[str, Any]]:
    """
    Parses a Python file AST to extract all argparse arguments and their metadata.
    Returns dict mapping canonical argument name to its schema metadata.
    """
    root_args, subcommands = extract_ast_subparsers(py_path)
    return _merge_arguments(root_args, subcommands)


def _merge_arguments(
    root_args: Dict[str, Dict[str, Any]], subcommands: Dict[str, Dict[str, Dict[str, Any]]],
) -> Dict[str, Dict[str, Any]]:
    merged = dict(root_args)
    for sub_args in subcommands.values():
        merged.update(sub_args)
    return merged


def has_argparse_entrypoint(py_path: str) -> bool:
    """Checks if a python file initializes an ArgumentParser."""
    if not os.path.isfile(py_path):
        return False
    try:
        with open(py_path, "r", encoding="utf-8", errors="replace") as f:
            source = f.read()
        tree = ast.parse(source, filename=py_path)
    except Exception:
        return False

    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "ArgumentParser"
        ):
            return True
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "ArgumentParser"
        ):
            return True
    return False


def _resolve_excluded_paths(raw_excluded: Any, schema_dir: str) -> set[str]:
    """Normalizes excluded_internal_tools entries (list or dict) to absolute paths."""
    if isinstance(raw_excluded, dict):
        entries = list(raw_excluded.keys())
    elif isinstance(raw_excluded, (list, tuple, set)):
        entries = list(raw_excluded)
    else:
        return set()

    resolved: set[str] = set()
    for item in entries:
        if not isinstance(item, str) or not item.strip():
            continue
        if os.path.isabs(item):
            resolved.add(os.path.abspath(item))
        else:
            repo_candidate = os.path.abspath(os.path.join(_REPO_ROOT, item))
            schema_candidate = os.path.abspath(os.path.join(schema_dir, item))
            cwd_candidate = os.path.abspath(item)
            for candidate in (cwd_candidate, repo_candidate, schema_candidate):
                resolved.add(candidate)
    return resolved


def _compare_arg_fields(
    tool_name: str,
    arg_name: str,
    ast_meta: Dict[str, Any],
    schema_meta: Any,
) -> List[Dict[str, Any]]:
    """Compares type, required, default, and choices between AST and schema metadata."""
    if not isinstance(schema_meta, dict):
        return []

    diffs: List[Dict[str, Any]] = []

    if "type" in schema_meta:
        ast_type = ast_meta.get("type", "string")
        if schema_meta.get("type") != ast_type:
            diffs.append({
                "tool": tool_name,
                "arg": arg_name,
                "field": "type",
                "schema_value": schema_meta.get("type"),
                "ast_value": ast_type,
            })

    ast_req = bool(ast_meta.get("required", False))
    schema_req = bool(schema_meta.get("required", False))
    if schema_req != ast_req:
        diffs.append({
            "tool": tool_name,
            "arg": arg_name,
            "field": "required",
            "schema_value": schema_req,
            "ast_value": ast_req,
        })

    if "default" in schema_meta:
        if schema_meta.get("default") != ast_meta.get("default"):
            diffs.append({
                "tool": tool_name,
                "arg": arg_name,
                "field": "default",
                "schema_value": schema_meta.get("default"),
                "ast_value": ast_meta.get("default"),
            })
    elif "default" in ast_meta and not (
        ast_meta.get("type") == "boolean" and ast_meta.get("default") is False
    ):
        diffs.append({
            "tool": tool_name,
            "arg": arg_name,
            "field": "default",
            "schema_value": None,
            "ast_value": ast_meta.get("default"),
        })

    ast_choices = ast_meta.get("choices")
    schema_choices = schema_meta.get("choices")
    if ast_choices != schema_choices:
        diffs.append({
            "tool": tool_name,
            "arg": arg_name,
            "field": "choices",
            "schema_value": schema_choices,
            "ast_value": ast_choices,
        })

    return diffs


def _unregistered_scripts(tools_dir: str, registered_paths: Set[str]) -> Iterator[Tuple[str, str]]:
    for root, _, files in os.walk(tools_dir):
        for filename in files:
            if not filename.endswith(".py"):
                continue
            path = os.path.abspath(os.path.join(root, filename))
            if path in registered_paths or not has_argparse_entrypoint(path):
                continue
            try:
                relative = os.path.relpath(path, _REPO_ROOT)
            except ValueError:
                relative = os.path.relpath(path, tools_dir)
            yield path, relative.replace(os.sep, "/")


def _check_command_arguments(
    tool_name: str, script_rel_path: str, tool_info: Dict[str, Any],
    root_args: Dict[str, Any], ast_subcommands: Dict[str, Any], sync: bool,
    drifts: List[Dict[str, Any]], field_drifts: List[Dict[str, Any]],
) -> None:
    """Check one parser, preserving scoped subcommand names when specified."""
    schema_args = tool_info.get("args", {})
    schema_subcommands = tool_info.get("subcommands")
    if isinstance(schema_subcommands, dict):
        ast_names = set(root_args.keys())
        schema_names = set(schema_args.keys()) if isinstance(schema_args, dict) else set(schema_args or [])

        missing_in_schema = sorted(list(ast_names - schema_names))
        phantom_in_schema = sorted(list(schema_names - ast_names))
        tool_field_drifts: List[Dict[str, Any]] = []
        if isinstance(schema_args, dict):
            for arg_name in sorted(ast_names & schema_names):
                tool_field_drifts.extend(
                    _compare_arg_fields(tool_name, arg_name, root_args[arg_name], schema_args[arg_name])
                )

        missing_subcommands = sorted(list(set(ast_subcommands.keys()) - set(schema_subcommands.keys())))
        phantom_subcommands = sorted(list(set(schema_subcommands.keys()) - set(ast_subcommands.keys())))

        for sub_name in sorted(set(ast_subcommands.keys()) & set(schema_subcommands.keys())):
            sub_ast_args = ast_subcommands[sub_name]
            sub_entry = schema_subcommands.get(sub_name, {})
            sub_schema_args = sub_entry.get("args", {}) if isinstance(sub_entry, dict) else {}
            sub_ast_names = set(sub_ast_args.keys())
            sub_schema_names = set(sub_schema_args.keys()) if isinstance(sub_schema_args, dict) else set()

            for m in sorted(sub_ast_names - sub_schema_names):
                missing_in_schema.append(f"{sub_name}:{m}")
            for p in sorted(sub_schema_names - sub_ast_names):
                phantom_in_schema.append(f"{sub_name}:{p}")
            if isinstance(sub_schema_args, dict):
                for arg_name in sorted(sub_ast_names & sub_schema_names):
                    tool_field_drifts.extend(
                        _compare_arg_fields(
                            tool_name,
                            f"{sub_name}:{arg_name}",
                            sub_ast_args[arg_name],
                            sub_schema_args[arg_name],
                        )
                    )

        if (
            missing_in_schema
            or phantom_in_schema
            or missing_subcommands
            or phantom_subcommands
            or tool_field_drifts
        ):
            drift_entry: Dict[str, Any] = {
                "tool": tool_name,
                "script": script_rel_path,
                "missing_in_schema": missing_in_schema,
                "phantom_in_schema": phantom_in_schema,
                "missing_subcommands": missing_subcommands,
                "phantom_subcommands": phantom_subcommands,
                "ast_arguments": sorted(list(ast_names)),
            }
            if tool_field_drifts:
                drift_entry["field_drifts"] = tool_field_drifts
                field_drifts.extend(tool_field_drifts)
            drifts.append(drift_entry)

            if sync:
                tool_info["args"] = root_args
                synced_subs: Dict[str, Any] = {}
                for sub_name, sub_args in ast_subcommands.items():
                    prev_sub = schema_subcommands.get(sub_name, {})
                    new_sub = dict(prev_sub) if isinstance(prev_sub, dict) else {}
                    new_sub["args"] = sub_args
                    synced_subs[sub_name] = new_sub
                tool_info["subcommands"] = synced_subs
        return

    ast_args = _merge_arguments(root_args, ast_subcommands)

    ast_names = set(ast_args.keys())
    if isinstance(schema_args, dict):
        schema_names = set(schema_args.keys())
    elif isinstance(schema_args, (list, tuple, set)):
        schema_names = set(schema_args)
    else:
        schema_names = set()

    missing_in_schema = sorted(list(ast_names - schema_names))
    phantom_in_schema = sorted(list(schema_names - ast_names))
    tool_field_drifts = []
    if isinstance(schema_args, dict):
        for arg_name in sorted(ast_names & schema_names):
            tool_field_drifts.extend(
                _compare_arg_fields(tool_name, arg_name, ast_args[arg_name], schema_args[arg_name])
            )

    if missing_in_schema or phantom_in_schema or tool_field_drifts:
        drift_entry = {
            "tool": tool_name,
            "script": script_rel_path,
            "missing_in_schema": missing_in_schema,
            "phantom_in_schema": phantom_in_schema,
            "ast_arguments": sorted(list(ast_names)),
        }
        if tool_field_drifts:
            drift_entry["field_drifts"] = tool_field_drifts
            field_drifts.extend(tool_field_drifts)
        drifts.append(drift_entry)

        if sync:
            # Synchronize schema from AST code truth
            tool_info["args"] = ast_args


def validate_schema_drift(
    schema_path: str = "tools/tools_schema.json",
    tools_dir: str = "tools",
    tool_scope: Optional[str] = None,
    sync: bool = False,
    expand_all: bool = False,
    fail_unregistered: bool = False,
) -> Tuple[Dict[str, Any], int]:
    """
    Validates tools_schema.json against AST code truth.
    Returns (report_dict, exit_code).
    """
    if not os.path.isfile(schema_path):
        return {
            "status": "DRIFT_DETECTED",
            "tools_checked": 0,
            "drift_count": 0,
            "drifts": [],
            "field_drifts": [],
            "unregistered_public": [],
            "excluded_internal_count": 0,
            "message": f"Schema file not found at: {schema_path}",
        }, 1

    try:
        with open(schema_path, "r", encoding="utf-8") as f:
            schema_data = json.load(f)
    except Exception as e:
        return {
            "status": "DRIFT_DETECTED",
            "tools_checked": 0,
            "drift_count": 0,
            "drifts": [],
            "field_drifts": [],
            "unregistered_public": [],
            "excluded_internal_count": 0,
            "message": f"Malformed schema JSON: {e}",
        }, 1

    tools_dict = schema_data.get("tools", {})
    tools_to_check = [tool_scope] if tool_scope and tool_scope in tools_dict else list(tools_dict.keys())
    raw_excluded = schema_data.get("excluded_internal_tools", {})
    excluded_internal_count = len(raw_excluded) if isinstance(raw_excluded, (dict, list, tuple, set)) else 0
    excluded_abs_paths = _resolve_excluded_paths(
        raw_excluded, os.path.dirname(os.path.abspath(schema_path))
    )

    drifts: List[Dict[str, Any]] = []
    field_drifts: List[Dict[str, Any]] = []
    tools_checked = 0

    for tool_name in tools_to_check:
        tool_info = tools_dict[tool_name]
        script_rel_path = tool_info.get("path", "")
        script_abs_path = os.path.abspath(script_rel_path)
        if not os.path.isfile(script_abs_path) and not os.path.isabs(script_rel_path):
            repo_candidate = os.path.abspath(os.path.join(_REPO_ROOT, script_rel_path))
            if os.path.isfile(repo_candidate):
                script_abs_path = repo_candidate

        if not os.path.isfile(script_abs_path):
            raw_schema_args = tool_info.get("args", {})
            phantom_args = list(raw_schema_args.keys()) if isinstance(raw_schema_args, dict) else list(raw_schema_args)
            drifts.append({
                "tool": tool_name,
                "script": script_rel_path,
                "missing_in_schema": [],
                "phantom_in_schema": phantom_args,
                "field_drifts": [],
                "ast_arguments": [],
                "error": "Script file does not exist",
            })
            continue

        tools_checked += 1
        siblings = tuple(t["entrypoint"] for t in tools_dict.values()
                         if t.get("path") == script_rel_path and t.get("entrypoint"))
        try:
            root_args, ast_subcommands = extract_ast_subparsers(
                script_abs_path, entrypoint=tool_info.get("entrypoint"), sibling_entries=siblings,
            )
        except ValueError as error:
            drifts.append({"tool": tool_name, "script": script_rel_path, "error": str(error),
                           "missing_in_schema": [], "phantom_in_schema": []})
            continue

        _check_command_arguments(tool_name, script_rel_path, tool_info, root_args, ast_subcommands,
                                 sync, drifts, field_drifts)

    unregistered_tools: List[str] = []
    unregistered_public: List[str] = []
    if (expand_all or fail_unregistered) and os.path.isdir(tools_dir):
        registered_paths = set()
        for t in tools_dict.values():
            p = t.get("path", "")
            if p:
                registered_paths.add(os.path.abspath(p))
                if not os.path.isabs(p):
                    registered_paths.add(os.path.abspath(os.path.join(_REPO_ROOT, p)))

        for full_p, rel_p in _unregistered_scripts(tools_dir, registered_paths):
            unregistered_tools.append(rel_p)
            if full_p not in excluded_abs_paths:
                unregistered_public.append(rel_p)
        unregistered_tools.sort()
        unregistered_public.sort()

        if fail_unregistered and unregistered_public:
            for unreg in unregistered_public:
                drifts.append({
                    "tool": unreg,
                    "script": unreg,
                    "error": "UNREGISTERED_TOOL",
                    "missing_in_schema": [],
                    "phantom_in_schema": [],
                    "message": f"Script '{unreg}' contains CLI argparse entry point but is not registered in {schema_path}."
                })

    if sync and drifts:
        os.makedirs(os.path.dirname(os.path.abspath(schema_path)), exist_ok=True)
        with open(schema_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(schema_data, f, indent=2, ensure_ascii=False)
            f.write("\n")

    drift_count = len(drifts)
    status = "PASS" if drift_count == 0 else "DRIFT_DETECTED"
    exit_code = 0 if (status == "PASS" or sync) else 1

    report: Dict[str, Any] = {
        "status": status,
        "tools_checked": tools_checked,
        "drift_count": drift_count,
        "drifts": drifts,
        "field_drifts": field_drifts,
        "unregistered_public": unregistered_public,
        "excluded_internal_count": excluded_internal_count,
    }
    if expand_all:
        report["unregistered_tools"] = unregistered_tools

    return report, exit_code


def build_parser() -> argparse.ArgumentParser:
    """Builds CLI parser for cli_schema_sentinel."""
    parser = argparse.ArgumentParser(
        description="ACI Tool Call Schema & Contract Drift Validator (Studio/ADT pattern)"
    )
    parser.add_argument(
        "--schema",
        type=str,
        default="tools/tools_schema.json",
        help="Path to authoritative schema (default: tools/tools_schema.json)",
    )
    parser.add_argument(
        "--tools-dir",
        type=str,
        default="tools",
        help="Directory containing Python tool scripts (default: tools)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify schema parity without modifying files (exits 1 on drift)",
    )
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Synchronize tools_schema.json arguments from AST code truth",
    )
    parser.add_argument(
        "--tool",
        type=str,
        default=None,
        help="Scope check or sync to a specific tool identifier",
    )
    parser.add_argument(
        "--expand-all",
        action="store_true",
        help="Discover unregistered tools with argparse entry points",
    )
    parser.add_argument(
        "--fail-unregistered",
        action="store_true",
        help="Fail with exit code 1 if any script with argparse in tools-dir is missing from schema",
    )
    parser.add_argument(
        "--check-overlap",
        action="store_true",
        help="Check TOOL_CATALOG.json for overlapping tool surfaces",
    )
    parser.add_argument(
        "--catalog",
        type=str,
        default=os.path.join(_REPO_ROOT, "tools", "TOOL_CATALOG.json"),
        help="Path to TOOL_CATALOG.json for --check-overlap",
    )
    parser.add_argument(
        "--check-cli-metadata",
        action="store_true",
        help="Validate single-source cli_specs.json metadata completeness and alias uniqueness",
    )
    parser.add_argument(
        "--sync-cli-docs",
        action="store_true",
        help="Auto-generate bilingual docs/CLI_REFERENCE.md and docs/CLI_REFERENCE.en.md from cli_specs.json",
    )
    parser.add_argument(
        "--check-cli-docs",
        action="store_true",
        help="Verify docs/CLI_REFERENCE.md and docs/CLI_REFERENCE.en.md match cli_specs.json (exits 1 on drift)",
    )
    parser.add_argument(
        "--cli-specs",
        type=str,
        default=os.path.join(_REPO_ROOT, "tools", "core", "cli_specs.json"),
        help="Path to tools/core/cli_specs.json",
    )
    parser.add_argument(
        "--docs-vi",
        type=str,
        default=os.path.join(_REPO_ROOT, "docs", "CLI_REFERENCE.md"),
        help="Path to Vietnamese CLI reference output",
    )
    parser.add_argument(
        "--docs-en",
        type=str,
        default=os.path.join(_REPO_ROOT, "docs", "CLI_REFERENCE.en.md"),
        help="Path to English CLI reference output",
    )
    parser.add_argument("--json", action="store_true", help="Emit machine-readable drift report")
    return parser


def _handle_overlap_cli(catalog_path: str, as_json: bool) -> int:
    findings = detect_tool_overlaps(catalog_path)
    overlap_report = {
        "status": "PASS" if not findings else "OVERLAP_DETECTED",
        "catalog": catalog_path,
        "overlap_count": len(findings),
        "overlaps": [asdict(f) for f in findings],
    }
    if as_json:
        print(json.dumps(overlap_report, indent=2))
        return 0 if not findings else 1
    if not findings:
        print("[PASS] Zero overlapping front-door tools detected.")
        return 0
    for f in findings:
        print(f"[OVERLAP {f.similarity_score}] {f.canonical_tool} <-> {f.overlapping_tool}: {f.recommendation}")
    return 1


def _print_schema_drift_text(report: Dict[str, Any], sync_mode: bool) -> None:
    if report["status"] == "PASS":
        print(f"[PASS] Zero contract drift across {report['tools_checked']} checked tool(s).")
    else:
        print(f"[DRIFT DETECTED] Found {report['drift_count']} drifted tool contract(s):")
        for d in report["drifts"]:
            print(f"  Tool: {d['tool']} ({d['script']})")
            if d.get("missing_in_schema"):
                print(f"    Missing in schema: {d['missing_in_schema']}")
            if d.get("phantom_in_schema"):
                print(f"    Phantom in schema: {d['phantom_in_schema']}")
            for fd in d.get("field_drifts", []):
                print(f"    Field drift ({fd['arg']}.{fd['field']}): schema={fd['schema_value']!r} vs ast={fd['ast_value']!r}")
            if d.get("message"):
                print(f"    Notice: {d['message']}")
        if not sync_mode:
            print("Run with --sync to automatically reconcile schema from AST truth.")

    unregistered = report.get("unregistered_tools") or []
    if unregistered:
        print(f"\nUnregistered CLI tools ({len(unregistered)}):")
        for t in unregistered:
            print(f"  - {t}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.check_overlap:
        return _handle_overlap_cli(args.catalog, args.json)

    if args.check_cli_metadata or args.sync_cli_docs or args.check_cli_docs:
        check_docs = bool(args.sync_cli_docs or args.check_cli_docs)
        meta_report = validate_cli_metadata_and_docs(
            specs_path=args.cli_specs,
            docs_vi_path=args.docs_vi if check_docs else None,
            docs_en_path=args.docs_en if check_docs else None,
            sync_docs=bool(args.sync_cli_docs),
        )
        if args.json:
            print(json.dumps(asdict(meta_report), indent=2))
        else:
            status = "PASS" if meta_report.passed else "DRIFT_DETECTED"
            print(
                f"[{status}] CLI metadata: {meta_report.canonical_count} canonical, "
                f"{meta_report.alias_count} aliases ({meta_report.accepted_names_count} accepted), "
                f"docs_in_sync={meta_report.docs_in_sync}"
            )
            if meta_report.missing_metadata_commands:
                print(f"  Missing metadata: {list(meta_report.missing_metadata_commands)[:10]}")
            if meta_report.conflicting_aliases:
                print(f"  Conflicting aliases: {list(meta_report.conflicting_aliases)[:10]}")
        return 0 if meta_report.passed else 1

    report, exit_code = validate_schema_drift(
        schema_path=args.schema,
        tools_dir=args.tools_dir,
        tool_scope=args.tool,
        sync=args.sync,
        expand_all=args.expand_all,
        fail_unregistered=args.fail_unregistered,
    )

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print_schema_drift_text(report, args.sync)

    return exit_code if args.check else (0 if report["status"] == "PASS" or args.sync else 1)


if __name__ == "__main__":
    sys.exit(main())

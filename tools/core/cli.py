#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Enterprise Agent-QA CLI Entrypoint
----------------------------------
Provides a centralized command-line interface for the Synapse Hub ecosystem.
Dispatches commands to underlying specialized tools in tools/.
"""
from __future__ import annotations

import os
import io
import sys
import json
from typing import TYPE_CHECKING, Any, List, NamedTuple, Optional, Sequence, Tuple

if TYPE_CHECKING:
    import argparse

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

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
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)


def _ensure_tools_imported() -> None:
    """Lazily imports the tools package only when subcommand dispatch or full parser needs it."""
    if "tools" not in sys.modules:
        try:
            import tools  # noqa: F401
        except ImportError:
            pass


def resolve_language(explicit_lang: Optional[str] = None) -> str:
    from tools.core.i18n import resolve_language as _resolve_language
    return _resolve_language(explicit_lang)


def t(key: str, lang: Optional[str] = None, **kwargs: Any) -> str:
    from tools.core.i18n import t as _t
    return _t(key, lang=lang or resolve_language(), **kwargs)


def persist_language_preference(lang: str, target_dir: Optional[str] = None) -> str:
    from tools.core.i18n import persist_language_preference as _persist
    return _persist(lang, target_dir=target_dir)

# ANSI Color formatting
def _is_color_allowed() -> bool:
    if os.environ.get("NO_COLOR") is not None or os.environ.get("TERM") == "dumb":
        return False
    if os.environ.get("FORCE_COLOR") in ("1", "true", "TRUE"):
        return True
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()

_use_color = _is_color_allowed()
CYAN = "\033[96m" if _use_color else ""
GREEN = "\033[92m" if _use_color else ""
YELLOW = "\033[93m" if _use_color else ""
RED = "\033[91m" if _use_color else ""
BOLD = "\033[1m" if _use_color else ""
RESET = "\033[0m" if _use_color else ""

def cmd_set_lang(args: Any) -> None:
    """Sets and persists the CLI interface language preference."""
    target_lang = getattr(args, "language", None)
    if not target_lang:
        cur = resolve_language()
        if cur == "vi":
            print("Ngôn ngữ giao diện hiện tại: Tiếng Việt (vi). Cú pháp: synapse-hub set-lang <en|vi>")
        else:
            print("Current interface language: English (en). Usage: synapse-hub set-lang <en|vi>")
        sys.exit(0)
    target_lang = str(target_lang).strip().lower()
    if target_lang not in ("en", "vi"):
        cur = resolve_language()
        if cur == "vi":
            print(f"❌ Lỗi: Mã ngôn ngữ '{target_lang}' không được hỗ trợ. Vui lòng chọn 'en' hoặc 'vi'.")
        else:
            print(f"❌ Error: Invalid language '{target_lang}'. Supported: 'en', 'vi'.")
        sys.exit(2)

    target_dir = os.getcwd() if getattr(args, "local", False) else None
    cfg_file = persist_language_preference(target_lang, target_dir=target_dir)
    os.environ["SYNAPSE_LANG"] = target_lang

    lang_names = {
        "en": "English" if target_lang == "en" else "Tiếng Anh",
        "vi": "Vietnamese" if target_lang == "en" else "Tiếng Việt"
    }
    lang_name = lang_names.get(target_lang, target_lang)
    print(t("lang_saved", lang=target_lang, lang_name=lang_name, lang_code=target_lang, config_path=cfg_file))
    print(f"\n{t('tip_lang_switch', lang=target_lang)}")
    sys.exit(0)

def _resolve_manifest_path(repo_root: Optional[str] = None) -> Optional[str]:
    """
    Fallback manifest resolution:
      1. REPO_ROOT/skills_manifest.json
      2. tools/skills_manifest.json
      3. importlib.resources.files("tools").joinpath("skills_manifest.json")
    """
    root = repo_root or REPO_ROOT
    candidate1 = os.path.join(root, "skills_manifest.json")
    if os.path.isfile(candidate1):
        return candidate1
    candidate2 = os.path.join(SCRIPT_DIR, "skills_manifest.json")
    if os.path.isfile(candidate2):
        return candidate2
    candidate2_alt = os.path.join(root, "tools", "skills_manifest.json")
    if os.path.isfile(candidate2_alt):
        return candidate2_alt
    try:
        import importlib.resources as pkg_resources
        resource = pkg_resources.files("tools").joinpath("skills_manifest.json")
        if resource.is_file():
            try:
                r_str = str(resource)
                if os.path.isfile(r_str):
                    return r_str
            except (TypeError, ValueError) as str_err:
                res_str_err = str(str_err)
            with pkg_resources.as_file(resource) as p:
                return str(p)
    except (ImportError, AttributeError, TypeError) as res_err:
        res_load_err = str(res_err)
    return None

def _read_catalog_metadata(path: Any) -> Any:
    """Read catalog metadata when a distribution includes the file."""
    if path:
        try:
            with open(path, encoding="utf-8") as stream:
                data = json.load(stream)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError) as error:
            print(f"Catalog metadata unavailable at {path}: {error}", file=sys.stderr)
    return {}


def cmd_version(args: Any) -> None:
    """Display the current Hub version and available catalog metadata."""
    catalog = _read_catalog_metadata(_resolve_manifest_path())
    version = catalog.get("version", "5.0.0")
    skills = catalog.get("skills")
    count = catalog.get("totalSkills", "unknown")
    if not isinstance(skills, list) and count == "unknown":
        skills = _read_catalog_metadata(os.path.join(REPO_ROOT, "skills_index.json")).get("skills")
    if isinstance(skills, list):
        count = len(skills)
    profiles = catalog.get("profiles")
    profile_count = len(profiles) if isinstance(profiles, dict) else "unknown"
    print(f"Synapse Hub CLI v{version}")
    print(f"Catalog: {count} Standardized Skills | {profile_count} Profiles")
    print("Created by: Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>")
    print("License   : MIT (Attribution Required)")

def cmd_verify_author(args: Any) -> None:
    """Validates author attribution and MIT provenance integrity across the repository."""
    from author_integrity import verify_author_attribution, get_canonical_watermark, enforce_author_attribution
    valid, violations = verify_author_attribution()
    if valid:
        print(f"✅ Author attribution & provenance verified: {get_canonical_watermark()}")
        sys.exit(0)
    else:
        enforce_author_attribution(strict=True)

def _strip_interface_lang_flags(args: list[Any]) -> list[Any]:
    """Strips global interface language flags (--lang/ -l {en,vi}) from forwarded args.

    CRITICAL DOMAIN INVARIANT: Only strips when the language value is in ('en', 'vi').
    Preserves tool-specific flags like '--lang=python' or '--lang cypress'.
    """
    if not args:
        return []
    filtered = []
    skip_next = False
    for i, a in enumerate(args):
        if skip_next:
            skip_next = False
            continue
        if a in ("--lang", "-l") and i + 1 < len(args) and args[i + 1].strip().lower() in ("en", "vi"):
            skip_next = True
            continue
        if a.startswith(("--lang=", "-l=")):
            val = a.split("=", 1)[1].strip().lower()
            if val in ("en", "vi"):
                continue
        filtered.append(a)
    return filtered

def _forwarded_prog_name(raw_prog: str, subcmd: Optional[str]) -> str:
    """Normalizes forwarded sys.argv[0] so subcommand --help shows 'synapse-hub <cmd>' instead of 'cli.py'."""
    base = os.path.basename(raw_prog) if raw_prog else ""
    if not raw_prog or base in ("cli.py", "__main__.py"):
        return f"synapse-hub {subcmd}" if subcmd else "synapse-hub"
    return raw_prog


def _forward_subcommand_args(args_or_name: Any=None) -> list[Any]:
    """Safely extracts and forwards arguments intended for the underlying subcommand tool."""
    subcmd = args_or_name if isinstance(args_or_name, str) else getattr(args_or_name, "subcommand", None)
    if subcmd and subcmd in sys.argv:
        raw_args = sys.argv[sys.argv.index(subcmd) + 1:]
    else:
        raw_args = sys.argv[2:] if len(sys.argv) > 2 else []

    prog = _forwarded_prog_name(sys.argv[0] if sys.argv else "", subcmd)
    return [prog] + _strip_interface_lang_flags(raw_args)

# Declarative Lazy-Import Subcommand Registry (replaces 121 repetitive cmd_* wrappers)


class CliDispatchResultDTO(NamedTuple):
    subcommand: str
    exit_code: int
    degraded_code: Optional[str] = None
    diagnostic_message: Optional[str] = None


class PythonFastDispatchPlan(NamedTuple):
    mode: str
    subcommand: Optional[str] = None
    module_path: Optional[str] = None
    entrypoint: Optional[str] = None
    forwarded_args: Tuple[str, ...] = ()
    offline: bool = False
    quiet: bool = False
    cli_lang: Optional[str] = None


_CLI_BUNDLE_CACHE: Optional[dict[str, Any]] = None
_SUBCOMMAND_REGISTRY_CACHE: Optional[dict[str, tuple[str, str, str]]] = None
_CORE_COMMAND_SPECS_CACHE: Optional[list[tuple[Any, ...]]] = None
_ADVANCED_HIGHLIGHT_SPECS_CACHE: Optional[list[tuple[Any, ...]]] = None
_COMMAND_SPEC_INDEX_CACHE: Optional[dict[str, dict[str, Any]]] = None


def _load_cli_bundle_from_path(spec_path: str) -> dict[str, Any]:
    """Loads and validates declarative CLI registry, highlights, and command parser specs from a JSON manifest."""
    try:
        with open(spec_path, "r", encoding="utf-8") as sf:
            data = json.load(sf)
    except (OSError, ValueError) as err:
        raise RuntimeError(f"SYNAPSE_CLI_MANIFEST_ERROR: Failed to load CLI manifest '{spec_path}': {err}") from err
    if not isinstance(data, dict) or not all(
        k in data for k in ("registry", "core_commands", "advanced_highlights")
    ):
        raise RuntimeError(
            f"SYNAPSE_CLI_MANIFEST_ERROR: CLI manifest '{spec_path}' is missing required schema keys."
        )
    return data


def _load_cli_bundle() -> dict[str, Any]:
    """Loads and validates declarative CLI registry, highlights, and command parser specs from cli_specs.json."""
    return _load_cli_bundle_from_path(os.path.join(SCRIPT_DIR, "cli_specs.json"))


def _get_cli_bundle() -> dict[str, Any]:
    """Returns cached validated CLI bundle."""
    global _CLI_BUNDLE_CACHE
    if _CLI_BUNDLE_CACHE is None:
        _CLI_BUNDLE_CACHE = _load_cli_bundle()
    return _CLI_BUNDLE_CACHE


def _get_subcommand_registry() -> dict[str, tuple[str, str, str]]:
    global _SUBCOMMAND_REGISTRY_CACHE
    if _SUBCOMMAND_REGISTRY_CACHE is None:
        bundle = _get_cli_bundle()
        _SUBCOMMAND_REGISTRY_CACHE = {
            k: (v[0], v[1], v[2]) for k, v in bundle["registry"].items()
        }
    return _SUBCOMMAND_REGISTRY_CACHE


def _get_core_command_specs() -> list[tuple[Any, ...]]:
    global _CORE_COMMAND_SPECS_CACHE
    if _CORE_COMMAND_SPECS_CACHE is None:
        _CORE_COMMAND_SPECS_CACHE = [tuple(x) for x in _get_cli_bundle()["core_commands"]]
    return _CORE_COMMAND_SPECS_CACHE


def _get_advanced_highlight_specs() -> list[tuple[Any, ...]]:
    global _ADVANCED_HIGHLIGHT_SPECS_CACHE
    if _ADVANCED_HIGHLIGHT_SPECS_CACHE is None:
        _ADVANCED_HIGHLIGHT_SPECS_CACHE = [tuple(x) for x in _get_cli_bundle()["advanced_highlights"]]
    return _ADVANCED_HIGHLIGHT_SPECS_CACHE


def _get_command_spec_index() -> dict[str, dict[str, Any]]:
    global _COMMAND_SPEC_INDEX_CACHE
    if _COMMAND_SPEC_INDEX_CACHE is None:
        idx: dict[str, dict[str, Any]] = {}
        for spec in _get_cli_bundle().get("commands", []):
            name = spec.get("name")
            if isinstance(name, str) and name:
                idx[name] = spec
            for alias in spec.get("aliases", []):
                if isinstance(alias, str) and alias and alias not in idx:
                    idx[alias] = spec
        _COMMAND_SPEC_INDEX_CACHE = idx
    return _COMMAND_SPEC_INDEX_CACHE


def dispatch_subcommand(subcmd: str, argv: Sequence[str]) -> CliDispatchResultDTO:
    """Dispatches a registered CLI subcommand with explicit argv forwarding and safe sys.argv restoration."""
    _ensure_tools_imported()
    spec = _get_subcommand_registry().get(subcmd)
    if spec is None:
        return CliDispatchResultDTO(
            subcommand=subcmd,
            exit_code=2,
            degraded_code="SYNAPSE_CLI_UNKNOWN_COMMAND",
            diagnostic_message=f"Unknown CLI subcommand '{subcmd}'.",
        )
    module_path, entrypoint, _tier = spec
    import importlib
    saved_argv = list(sys.argv)
    try:
        mod = importlib.import_module(module_path)
        fn = getattr(mod, entrypoint)
    except (ImportError, AttributeError) as err:
        return CliDispatchResultDTO(
            subcommand=subcmd,
            exit_code=1,
            degraded_code="SYNAPSE_CLI_IMPORT_ERROR",
            diagnostic_message=(
                f"Failed to load '{module_path}.{entrypoint}': {err}. "
                "If running from the lean npm core package (@teevee98/synapse-hub), "
                "install the full Python extras via `pip install synapse-hub`."
            ),
        )
    try:
        sys.argv = [saved_argv[0] if saved_argv else "agent-qa"] + _strip_interface_lang_flags(list(argv))
        res = fn()
        code = res if isinstance(res, int) else 0
        return CliDispatchResultDTO(subcommand=subcmd, exit_code=code)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        return CliDispatchResultDTO(subcommand=subcmd, exit_code=code)
    finally:
        sys.argv = saved_argv


def _make_lazy_handler(module_path: str, entrypoint: str = 'main') -> Any:
    """Creates a lazy-import CLI subcommand handler forwarding arguments to module.entrypoint()."""
    def _handler(args: Any) -> None:
        import importlib
        saved_argv = list(sys.argv)
        try:
            try:
                mod = importlib.import_module(module_path)
                fn = getattr(mod, entrypoint)
            except (ModuleNotFoundError, ImportError, AttributeError) as err:
                subcmd = getattr(args, "subcommand", module_path.split(".")[-1])
                print(
                    f"[OPTIONAL EXTRAS] Subcommand '{subcmd}' ({module_path}) is not bundled in the lean npm core package: {err}",
                    file=sys.stderr,
                )
                print(
                    "  Install the full Python suite (`pip install synapse-hub`) or clone https://github.com/TeeVee98/Synapse-Hub to run optional extras.",
                    file=sys.stderr,
                )
                sys.exit(2)
            sys.argv = _forward_subcommand_args(args)
            res = fn()
            code = res if isinstance(res, int) else 0
        finally:
            sys.argv = saved_argv
        sys.exit(code)
    _handler.__name__ = f'lazy_{module_path.split(".")[-1]}'
    return _handler

def _dispatch(cmd_name: str) -> Any:
    """Returns a lazy CLI handler for a registered subcommand name (static-AST F821 safe)."""
    mod_path, ep, _tier = _get_subcommand_registry()[cmd_name]
    return _make_lazy_handler(mod_path, ep)

def cmd_fix(args: Any) -> None:
    """Automatically fixes common test defects (hard sleep, unawaited expect, swallowed catch)."""
    from infer_linter import main as lint_main
    forwarded = _forward_subcommand_args(args)
    if "--fix" not in forwarded:
        forwarded.append("--fix")
    sys.argv = forwarded
    sys.exit(lint_main())


def _run_workflow_entrypoint(args: Any, entrypoint: str) -> None:
    from tools.orchestration import workflow_cli

    sys.argv = _forward_subcommand_args(args)
    res = getattr(workflow_cli, entrypoint)()
    sys.exit(res if isinstance(res, int) else 0)


def cmd_debug(args: Any) -> None:
    """Executes the /debug root-cause triage workflow via tools/orchestration/workflow_cli.py."""
    _forward_subcommand_args  # preserve help delegation AST marker
    _run_workflow_entrypoint(args, "debug_main")


def cmd_manual(args: Any) -> None:
    """Executes the /manual QA & ISO 29119-3 workflow via tools/orchestration/workflow_cli.py."""
    _forward_subcommand_args  # preserve help delegation AST marker
    _run_workflow_entrypoint(args, "manual_main")


def cmd_ship(args: Any) -> None:
    """Executes the /ship post-review DoD closure workflow via tools/orchestration/workflow_cli.py."""
    _forward_subcommand_args  # preserve help delegation AST marker
    _run_workflow_entrypoint(args, "ship_main")


def cmd_teamwork(args: Any) -> None:
    """Executes the /teamwork parallel broker & DAG workflow via tools/orchestration/workflow_cli.py."""
    _forward_subcommand_args  # preserve help delegation AST marker
    _run_workflow_entrypoint(args, "teamwork_main")


CORE_12_COMMANDS: tuple[str, ...] = (
    "lint",
    "fix",
    "verify",
    "mutate",
    "distill",
    "analyze",
    "export-excel",
    "scaffold-tc",
    "mcp-serve",
    "lsp",
    "doctor",
    "new",
)

CORE_CLI_COMMANDS: tuple[str, ...] = CORE_12_COMMANDS + (
    "init",
    "roi",
)

NAMESPACE_GATEWAYS: tuple[str, ...] = ("hub", "admin", "eval", "lab")

_CLI_FALLBACK_HELP = {
    "cmd_lsp": {
        "en": "Start the JSON-RPC 2.0 stdio Universal QA Language Server (JetBrains/Neovim/VS Code)",
        "vi": "Khởi động Universal QA Language Server (LSP 3.17 stdio cho JetBrains/Neovim/VS Code)",
    },
    "cmd_hub": {
        "en": "Hub-internal governance, rules/catalog sync, skill validation & release (`synapse-hub hub --list`)",
        "vi": "Nhóm lệnh nội bộ Hub: đồng bộ quy tắc/catalog, kiểm định skill & phát hành (`synapse-hub hub --list`)",
    },
    "cmd_admin": {
        "en": "Workspace setup, git hooks, worktrees, caches, memory & security ops (`synapse-hub admin --list`)",
        "vi": "Nhóm lệnh quản trị workspace: cài đặt, git hooks, worktree, bộ nhớ & bảo mật (`synapse-hub admin --list`)",
    },
    "cmd_eval": {
        "en": "Empirical benchmarks, FPR, LLM/RAG evaluation & AUT harness (`synapse-hub eval --list`)",
        "vi": "Nhóm lệnh đánh giá: benchmark, FPR, đánh giá LLM/RAG & AUT harness (`synapse-hub eval --list`)",
    },
    "cmd_lab": {
        "en": "Domain-grouped QA specialist commands (`synapse-hub lab --list --group <domain>`)",
        "vi": "Nhóm lệnh QA chuyên sâu theo lĩnh vực (`synapse-hub lab --list --group <domain>`)",
    },
    "cmd_roi": {
        "en": "100% local Executive ROI Dashboard from git commit history (fake passes, sleeps, secrets)",
        "vi": "Executive ROI Dashboard 100% cục bộ từ lịch sử commit git (fake pass, sleep cứng, rò rỉ bí mật)",
    },
    "cmd_fpr_bench": {
        "en": "Run empirical real-world False-Positive Rate (FPR <= 5.0%) & latency benchmark",
        "vi": "Chạy benchmark tỷ lệ cảnh báo giả (FPR <= 5.0%) và độ trễ thực tế",
    },
}


def resolve_namespace_commands(
    namespace: Optional[str] = None,
    domain_group: Optional[str] = None,
    search_term: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Filters canonical CLI commands from cli_specs.json by namespace, domain_group, and tokenized keyword search."""
    cli_bundle = _get_cli_bundle()
    ns_norm = namespace.strip().lower() if isinstance(namespace, str) and namespace.strip() else None
    dom_norm = domain_group.strip().lower() if isinstance(domain_group, str) and domain_group.strip() else None
    term_norm = search_term.strip().lower() if isinstance(search_term, str) and search_term.strip() else None
    tokens = [tok for tok in term_norm.split() if tok] if term_norm else []

    scored: list[tuple[int, dict[str, Any]]] = []
    for spec in cli_bundle.get("commands", []):
        if not isinstance(spec, dict) or not spec.get("name"):
            continue
        spec_name = str(spec["name"]).lower()
        spec_ns = str(spec.get("namespace", "lab")).lower()
        spec_dom = str(spec.get("domain_group", spec_ns)).lower()
        spec_tier = str(spec.get("tier", "specialist")).lower()
        if ns_norm is not None:
            if spec_ns != ns_norm or spec_tier == "namespace":
                continue
        if dom_norm is not None and spec_dom != dom_norm and spec_ns != dom_norm:
            continue
        rank = 0
        if term_norm is not None:
            aliases_lower = [str(a).lower() for a in spec.get("aliases") or []]
            haystack = " ".join([
                spec_name,
                " ".join(aliases_lower),
                str(spec.get("summary_en", "")),
                str(spec.get("summary_vi", "")),
                spec_ns,
                spec_dom,
            ]).lower()
            if term_norm == spec_name:
                rank = 0
            elif term_norm in aliases_lower:
                rank = 1
            elif term_norm in haystack:
                rank = 2
            elif len(tokens) > 1 and all(tok in haystack for tok in tokens):
                rank = 3
            else:
                continue
        scored.append((rank, spec))
    scored.sort(key=lambda pair: (pair[0], str(pair[1].get("namespace", "")), str(pair[1].get("domain_group", "")), str(pair[1].get("name", ""))))
    return [spec for _, spec in scored]


def _emit_legacy_alias_hint_if_needed(
    subcmd: Optional[str],
    forwarded_args: Sequence[str],
    quiet: bool = False,
) -> None:
    """Emits a non-breaking stderr migration hint when a legacy_compat alias is invoked in text mode."""
    if not subcmd or quiet or os.environ.get("SYNAPSE_QUIET") or os.environ.get("SYNAPSE_NO_ALIAS_HINT"):
        return
    if any(
        tok in ("--json", "--sarif", "--format", "--md", "--markdown", "-q", "--quiet", "-h", "--help")
        or tok.startswith("--format=")
        for tok in forwarded_args
    ):
        return
    spec = _get_command_spec_index().get(subcmd)
    if not spec:
        return
    canonical = str(spec.get("name", ""))
    if not canonical or canonical == subcmd:
        return
    if spec.get("alias_policy") != "legacy_compat":
        return
    if canonical in ("mcp", "mcp-serve", "mcp-excel", "mcp-docx", "lsp"):
        return
    ns = str(spec.get("namespace", "lab"))
    preferred = f"synapse-hub {ns} {canonical}" if ns in ("hub", "admin", "eval", "lab") else f"synapse-hub {canonical}"
    sys.stderr.write(
        f"[HINT] '{subcmd}' is a compatibility alias for '{canonical}' (still active). "
        f"Prefer `{preferred}` (set SYNAPSE_NO_ALIAS_HINT=1 to silence).\n"
    )


def _dispatch_namespace_command(
    args: Any,
    *,
    namespace: str,
    cmd_attr: str,
    args_attr: str,
    list_attr: str = "list_ns",
) -> int:
    """Shared router for hub, admin, eval, and lab namespaces with domain grouping and search."""
    cli_bundle = _get_cli_bundle()
    target_cmd = getattr(args, cmd_attr, None)
    list_flag = bool(getattr(args, list_attr, False))
    json_flag = bool(getattr(args, "json_output", False))
    group_filter = getattr(args, "group_filter", None)
    search_term = getattr(args, "search_term", None)

    if list_flag or not target_cmd or group_filter or search_term:
        if target_cmd and not list_flag and not group_filter and not search_term:
            pass
        else:
            ns_specs = resolve_namespace_commands(
                namespace=namespace,
                domain_group=group_filter,
                search_term=search_term,
            )
            ns_names = sorted(str(s["name"]) for s in ns_specs)
            by_domain: dict[str, list[str]] = {}
            for s in ns_specs:
                dom = str(s.get("domain_group", namespace))
                by_domain.setdefault(dom, []).append(str(s["name"]))
            for dom in by_domain:
                by_domain[dom].sort()

            if namespace == "lab":
                core_set = set(CORE_CLI_COMMANDS) | set(NAMESPACE_GATEWAYS) | {"help", "version", "set-lang"}
                all_lab_specs = [
                    spec for spec in cli_bundle.get("commands", [])
                    if spec.get("name") not in core_set
                ]
                payload: dict[str, Any] = {
                    "namespace": "lab",
                    "core_commands_count": len(CORE_CLI_COMMANDS),
                    "lab_commands_count": len(ns_names) if (group_filter or search_term) else len(all_lab_specs),
                    "filtered_count": len(ns_names),
                    "legacy_aliases_preserved": True,
                    "lsp_registered": any(s.get("name") == "lsp" for s in cli_bundle.get("commands", [])),
                    "core_commands": list(CORE_CLI_COMMANDS),
                    "lab_commands": ns_names,
                    "domain_groups": by_domain,
                }
            else:
                payload = {
                    "namespace": namespace,
                    "commands_count": len(ns_names),
                    "legacy_aliases_preserved": True,
                    "commands": ns_names,
                    "domain_groups": by_domain,
                }

            if json_flag:
                print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
                return 0

            header_title = f"Synapse Hub `{namespace}` Namespace ({len(ns_names)} command(s))"
            print(f"\n{BOLD}{CYAN}{header_title}{RESET}")
            print(f"Usage: synapse-hub {namespace} <command> [args...]  (legacy top-level names remain 100% active)\n")
            if not ns_specs:
                print("  No commands matched your filter.\n")
                return 0
            for dom in sorted(by_domain):
                print(f"  {BOLD}{YELLOW}[{dom}]{RESET} ({len(by_domain[dom])})")
                names_in_dom = by_domain[dom]
                for idx in range(0, len(names_in_dom), 4):
                    row = "  ".join(f"{name:<22}" for name in names_in_dom[idx:idx + 4])
                    print(f"    {row}")
            print()
            return 0

    matched_spec = None
    for spec in cli_bundle.get("commands", []):
        if spec.get("name") == target_cmd or target_cmd in (spec.get("aliases") or []):
            matched_spec = spec
            break
    if matched_spec is None:
        sys.stderr.write(
            f"[ERROR] Unknown {namespace} command: '{target_cmd}'. "
            f"Run 'synapse-hub {namespace} --list' to view available tools.\n"
        )
        sys.exit(2)

    handler_name = matched_spec["handler"]
    handler_fn = globals().get(handler_name) or _dispatch(handler_name)
    extra_args = list(getattr(args, args_attr, None) or [])
    sys.argv = [sys.argv[0], target_cmd] + _strip_interface_lang_flags(extra_args)
    args.subcommand = target_cmd
    res = handler_fn(args)
    sys.exit(res if isinstance(res, int) else 0)


def cmd_hub(args: Any) -> Any:
    """Namespace router for Hub-internal governance, rules/catalog sync & release tools."""
    return _dispatch_namespace_command(args, namespace="hub", cmd_attr="hub_cmd", args_attr="hub_args")


def cmd_admin(args: Any) -> Any:
    """Namespace router for workspace setup, hooks, worktrees, caches & security ops."""
    return _dispatch_namespace_command(args, namespace="admin", cmd_attr="admin_cmd", args_attr="admin_args")


def cmd_eval(args: Any) -> Any:
    """Namespace router for empirical benchmarks, FPR, LLM/RAG evaluation & AUT harness."""
    return _dispatch_namespace_command(args, namespace="eval", cmd_attr="eval_cmd", args_attr="eval_args")


def cmd_roi(args: Any) -> None:
    """Runs the 100% local git-history Executive ROI Dashboard."""
    import importlib
    mod = importlib.import_module("tools.contrib.roi_history_analyzer")
    sys.argv = _forward_subcommand_args("roi")
    res = mod.main()
    sys.exit(res if isinstance(res, int) else 0)


def cmd_lsp(args: Any) -> None:
    """Starts the zero-dependency Universal QA Language Server (LSP 3.17 over stdio)."""
    import importlib
    mod = importlib.import_module("tools.mcp.qa_lsp_server")
    sys.argv = _forward_subcommand_args("lsp")
    res = mod.main()
    sys.exit(res if isinstance(res, int) else 0)


def cmd_fpr_bench(args: Any) -> None:
    """Runs the empirical real-world False-Positive Rate & latency benchmark runner."""
    import importlib
    mod = importlib.import_module("benchmarks.real_world_fpr_runner")
    sys.argv = _forward_subcommand_args("fpr-bench")
    res = mod.main()
    sys.exit(res if isinstance(res, int) else 0)


def cmd_lab(args: Any) -> Any:
    """Domain-grouped router exposing specialized QA tools via `synapse-hub lab <cmd>`."""
    return _dispatch_namespace_command(
        args,
        namespace="lab",
        cmd_attr="lab_cmd",
        args_attr="lab_args",
        list_attr="list_lab",
    )

def cmd_clean(args: Any) -> None:
    """Cleans temporary build files, __pycache__, and compiled bytecode across the repository."""
    import shutil
    removed_count = 0
    print("🧹 Cleaning temporary build artifacts and bytecode caches...")
    for root, dirs, files in os.walk(REPO_ROOT):
        for d in list(dirs):
            if d == "__pycache__":
                full_dir = os.path.join(root, d)
                try:
                    shutil.rmtree(full_dir)
                    removed_count += 1
                    dirs.remove(d)
                except Exception as e:
                    print(f"⚠️  Could not remove {full_dir}: {e}")
        for f in files:
            if f.endswith((".pyc", ".pyo", ".tmp")):
                try:
                    os.remove(os.path.join(root, f))
                    removed_count += 1
                except OSError as err:
                    getattr(args, "verbose", False) and print(f"Notice: Could not remove {f}: {err}")
    print(f"✅ Cleanup finished: {removed_count} build artifacts and caches removed.")

def cmd_uninstall(args: Any) -> None:
    """Reverts and cleans configuration files and Git hooks installed by setup in target project."""
    from setup_project import uninstall_setup, resolve_target_repo
    target = getattr(args, "target", None)
    target_repo = resolve_target_repo(cli_target=target)
    sys.exit(uninstall_setup(target_repo, dry_run=bool(getattr(args, "dry_run", False))))

def cmd_transpile(args: Any) -> None:
    from omni_transpiler import transpile_file
    res = transpile_file(args.source, args.to, args.out)
    print(f"✅ Transpiled '{args.source}' -> {args.to} ({len(res)} files):")
    for p, code in res.items():
        print(f"  • {p} ({len(code.splitlines())} lines)")
        if not args.out:
            print("---")
            print(code)
            print("---")

def cmd_omni_scan(args: Any) -> None:
    from omni_transpiler import scan_repository
    inv = scan_repository(args.path)
    if getattr(args, "json", False):
        print(json.dumps(inv, indent=2))
    else:
        print("======================================================================")
        print("  OMNI-AUTOMATION POLYGLOT REPOSITORY INVENTORY (0-TOKEN AST SCAN)")
        print("======================================================================")
        print(f"📁 Target Directory   : {inv['repository']}")
        print(f"📄 Scanned Files      : {inv['total_files_scanned']}")
        print(f"🌐 Languages Detected : {inv['languages']}")
        print(f"⚡ Frameworks         : {inv['frameworks']}")
        print(f"🏛️ Page Classes Found : {len(inv['pages'])}")
        print(f"🎯 Total Locators     : {inv['total_locators']}")
        print(f"⚙️ Action Methods     : {inv['total_methods']}")
        print(f"🧪 Test Cases Found   : {len(inv['test_cases'])}")
        print("======================================================================")

def cmd_migrate(args: Any) -> None:
    """Migrates an entire legacy test suite (Katalon, Cypress, Selenium) to modern target (Playwright TS)."""
    from omni_transpiler import transpile_file
    src = getattr(args, "src", None)
    dest = getattr(args, "dest", None) or "playwright_suite"
    target = getattr(args, "target", "playwright-ts")
    if not src:
        print("❌ Error: --src parameter is required for migrate.")
        sys.exit(1)

    if os.path.isdir(src):
        migrated_count = 0
        test_exts = {".groovy", ".java", ".js", ".ts", ".py"}
        for root, _, files in os.walk(src):
            for f in files:
                if os.path.splitext(f)[1].lower() in test_exts:
                    file_path = os.path.join(root, f)
                    try:
                        transpile_file(file_path, target, output_dir=dest, hermetic=True)
                        migrated_count += 1
                    except (OSError, ValueError, SyntaxError) as e:
                        print(f"  ⚠️ Skipping {f}: {e}")
        print(f"✅ [MIGRATION COMPLETE] {migrated_count} test files converted to {target} in '{dest}'.")
    else:
        transpile_file(src, target, output_dir=dest, hermetic=True)
        print(f"✅ [MIGRATION COMPLETE] '{src}' -> {target} in '{dest}'.")

def cmd_new(args: Any) -> None:
    """Scaffolds a new QA test project from standardized templates in 5 seconds."""
    from tools.core.scaffold import main as scaffold_main
    sys.argv = _forward_subcommand_args(args)
    scaffold_main()
    sys.exit(0)

def get_registered_commands(parser: Optional[argparse.ArgumentParser] = None, lang: str = "en") -> list[dict[str, Any]]:
    """
    Dynamically introspects the CLI parser subparsers action and extracts
    all registered commands, aliases, and localized descriptions directly from the registry.
    """
    import argparse as _argparse
    if parser is None:
        parser = build_parser(lang)

    subparsers_action = None
    for action in parser._actions:
        if isinstance(action, _argparse._SubParsersAction):
            subparsers_action = action
            break

    if not subparsers_action:
        return []

    help_map = {a.dest: a.help for a in getattr(subparsers_action, "_choices_actions", [])}
    spec_by_name = {
        str(s.get("name", "")): s
        for s in _get_cli_bundle().get("commands", [])
        if isinstance(s, dict) and s.get("name")
    }

    commands = []
    seen_parsers = set()
    for name, subp in subparsers_action.choices.items():
        if id(subp) in seen_parsers:
            continue
        seen_parsers.add(id(subp))
        aliases = [n for n, s in subparsers_action.choices.items() if s is subp and n != name]
        meta = spec_by_name.get(name, {})
        summary = meta.get("summary_vi") if lang == "vi" else meta.get("summary_en")
        help_text = help_map.get(name) or summary or getattr(subp, "description", None) or getattr(subp, "help", "") or ""
        commands.append({
            "name": name,
            "aliases": aliases,
            "help": help_text,
            "prog": getattr(subp, "prog", f"synapse-hub {name}"),
            "namespace": meta.get("namespace", "lab"),
            "domain_group": meta.get("domain_group", meta.get("namespace", "lab")),
            "tier": meta.get("tier", "specialist"),
            "audience": meta.get("audience", "sdet"),
            "alias_policy": meta.get("alias_policy", "canonical" if not aliases else "legacy_compat"),
            "engine": meta.get("engine", "python"),
            "examples": meta.get("examples", []),
        })
    commands.sort(key=lambda c: c["name"])
    return commands

def cmd_help(args: Any) -> None:
    """Displays command-line help, keyword search, group filter, and legacy alias index."""
    parser = getattr(args, "_parser", None)
    if not parser:
        hp = _ensure_help_parser_synced()
        lang = getattr(args, "lang", None) or resolve_language(hp._extract_cli_lang())
        parser = build_parser(lang)

    lang = getattr(parser, "lang", "en")
    search_term = getattr(args, "search_term", None)
    group_filter = getattr(args, "group_filter", None)
    show_legacy = bool(getattr(args, "show_legacy", False))
    as_json = bool(getattr(args, "json_output", False))

    if show_legacy:
        commands = get_registered_commands(parser, lang)
        alias_entries = []
        for cmd in commands:
            for al in sorted(cmd.get("aliases", [])):
                alias_entries.append({
                    "alias": al,
                    "canonical": cmd["name"],
                    "namespace": cmd["namespace"],
                    "alias_policy": cmd["alias_policy"],
                })
        if as_json:
            print(json.dumps(alias_entries, indent=2, ensure_ascii=False))
            sys.exit(0)
        print(f"\n{BOLD}{CYAN}Synapse Hub Legacy & Convenience Aliases ({len(alias_entries)} active, 1:1 mapped){RESET}\n")
        for item in alias_entries:
            print(f"  {YELLOW}{item['alias']:<24}{RESET} -> {GREEN}{item['canonical']:<22}{RESET} [{item['namespace']} / {item['alias_policy']}]")
        print()
        sys.exit(0)

    if search_term or group_filter:
        matched_specs = resolve_namespace_commands(
            namespace=None,
            domain_group=group_filter,
            search_term=search_term,
        )
        results = [
            {
                "name": s["name"],
                "namespace": s.get("namespace", "lab"),
                "domain_group": s.get("domain_group", "test"),
                "aliases": s.get("aliases", []),
                "help": s.get("summary_vi") if lang == "vi" else s.get("summary_en", ""),
                "examples": s.get("examples", []),
            }
            for s in matched_specs
        ]
        if as_json:
            print(json.dumps(results, indent=2, ensure_ascii=False))
            sys.exit(0)
        label = f"search='{search_term or '*'}', group='{group_filter or '*'}'"
        print(f"\n{BOLD}{CYAN}Synapse Hub Command Discovery ({len(results)} matched; {label}){RESET}\n")
        if not results:
            print("  No matching commands found. Try `synapse-hub --help` or `synapse-hub lab --list`.\n")
            sys.exit(0)
        for item in results:
            ns_tag = f"[{item['namespace']}/{item['domain_group']}]"
            print(f"  {BOLD}{GREEN}{item['name']:<22}{RESET} {CYAN}{ns_tag:<20}{RESET} {item['help']}")
        print()
        sys.exit(0)

    if as_json:
        commands = get_registered_commands(parser, lang)
        print(json.dumps(commands, indent=2, ensure_ascii=False))
        sys.exit(0)

    if getattr(args, "md_output", False):
        commands = get_registered_commands(parser, lang)
        lines = [
            "| Command | Aliases | Description | Namespace |",
            "| :--- | :--- | :--- | :--- |",
        ]
        for cmd in commands:
            aliases_str = ", ".join(f"`{a}`" for a in cmd["aliases"]) if cmd["aliases"] else "—"
            desc = cmd["help"].replace("\n", " ").strip()
            lines.append(f"| `{cmd['name']}` | {aliases_str} | {desc} | `{cmd['namespace']}` |")
        print("\n".join(lines))
        sys.exit(0)

    if parser:
        parser.print_help()
        sys.exit(0)
    print("Run 'synapse-hub --help' to view command-line usage.")
    sys.exit(0)

def cmd_update(args: Any) -> None:
    from dataclasses import asdict
    import update_sentinel

    if args.auto:
        update_sentinel.run_auto_update_hook()
        sys.exit(0)
    if args.check or args.status:
        current = update_sentinel.read_status(update_sentinel.HUB_ROOT)
        payload = asdict(current)
        if args.check:
            available, local, remote = update_sentinel.check_for_updates(force=True, notify=False)
            payload = asdict(update_sentinel.read_status(update_sentinel.HUB_ROOT))
            payload.update(local_version=local, observed_version=remote)
            if available:
                payload["state"] = "available"
            elif not remote and payload["state"] != "offline":
                payload["state"] = "unknown"
        if args.json:
            print(json.dumps(payload))
        else:
            print(f"Installed {payload['local_version']}, upstream {payload['observed_version'] or 'unknown'}, status {payload['state']}.")
        code = {"current": 0, "available": 1}.get(payload["state"], 2) if args.check else 0
        sys.exit(code)
    outcome = update_sentinel.execute_update(silent=args.json)
    if args.json:
        print(json.dumps(asdict(outcome)))
    sys.exit(0 if outcome.success else 1)

def cmd_release(args: Any) -> None:
    """1-Click atomic release: bumps version across all files, runs 11 Quality Gates, tags & pushes to trigger NPM/PyPI Trusted Publishing."""
    from bump_version import main as bump_main
    forwarded = _forward_subcommand_args(args)
    if "--no-push" not in forwarded and "--push" not in forwarded:
        forwarded.append("--push")
    if "--commit" not in forwarded and "--no-commit" not in forwarded:
        forwarded.append("--commit")
    sys.argv = forwarded
    sys.exit(bump_main())

def cmd_ui(args: Any) -> None:
    """Launches the interactive QA Mission Control Web UI."""
    from tools import contrib

    try:
        run_server = contrib.ui_server.run_server
    except ModuleNotFoundError as exc:
        if exc.name != "tools.contrib.ui_server":
            raise
        print("The ui command requires optional.zip over core.zip or the full Synapse Hub installation.",
              file=sys.stderr)
        sys.exit(2)
    target = getattr(args, "target", None) or getattr(args, "repo", None)
    run_server(host=args.host, port=args.port, open_browser=not args.no_browser, target_dir=target)

def cmd_knowledge_lake(args: Any) -> None:
    """Queries Federated Knowledge Lake patterns cleanly with bounded SQLite lifecycle."""
    from tools.hub.federated_knowledge_lake import FederatedKnowledgeLake
    db_path = getattr(args, "db_path", None)
    query_text = getattr(args, "query", "") or ""
    with FederatedKnowledgeLake(db_path=db_path) as lake:
        matches = lake.query(search_text=query_text if query_text else None)
    payload = {"status": "OK", "query": query_text, "count": len(matches), "matches": matches}
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"Federated Knowledge Lake: {len(matches)} pattern(s) matched.")
    sys.exit(0)

def cmd_harvest_journey(args: Any) -> None:
    """Clusters JSON telemetry events into Clean POM journeys without side effects."""
    from tools.core.journey_harvester import JourneyHarvester
    events_file = getattr(args, "events_file", "") or ""
    suite_name = getattr(args, "suite_name", "HarvestedJourney") or "HarvestedJourney"
    events: List[Any] = []
    if events_file:
        if not os.path.isfile(events_file):
            msg = f"Events file not found: {events_file}"
            if getattr(args, "json", False):
                print(json.dumps({"status": "ERROR", "error": msg}), file=sys.stderr)
            else:
                print(msg, file=sys.stderr)
            sys.exit(1)
        with open(events_file, "r", encoding="utf-8") as fh:
            loaded = json.load(fh)
            events = loaded if isinstance(loaded, list) else loaded.get("events", [])
    harvester = JourneyHarvester()
    ingested = harvester.ingest_events(events) if events else 0
    journeys = harvester.cluster_journeys() if ingested else []
    payload = {
        "status": "OK",
        "suite_name": suite_name,
        "events_ingested": ingested,
        "journeys_count": len(journeys),
    }
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"JourneyHarvester: ingested {ingested} events into {len(journeys)} journey(s).")
    sys.exit(0)

def _optional_command_module(module: str, args: Any) -> Any:
    import importlib

    try:
        return importlib.import_module(module)
    except ImportError as exc:
        message = f"Cannot load {module}. Install the full suite with pip install synapse-hub. Details: {exc}"
        if getattr(args, "json", False):
            print(json.dumps({"status": "UNAVAILABLE", "error": message}))
        else:
            print(f"[OPTIONAL EXTRAS] {message}", file=sys.stderr)
        sys.exit(2)


def cmd_grid(args: Any) -> None:
    """Inspects SynapseGrid distributed execution readiness without blocking."""
    SynapseGrid = _optional_command_module("tools.orchestration.synapse_grid", args).SynapseGrid
    workers = max(1, int(getattr(args, "workers", 2) or 2))
    grid = SynapseGrid(worker_count=workers)
    payload = {"status": "READY", "max_workers": grid.worker_count, "queued_tasks": len(grid.tasks)}
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2))
    else:
        print(f"SynapseGrid ready with {grid.worker_count} worker(s).")
    sys.exit(0)

def cmd_schedule(args: Any) -> None:
    """Inspects QATaskScheduler tasks without starting background daemon loops."""
    QATaskScheduler = _optional_command_module("tools.orchestration.qa_task_scheduler", args).QATaskScheduler
    scheduler = QATaskScheduler()
    tasks = scheduler.list_tasks()
    payload = {"status": "READY", "task_count": len(tasks), "tasks": tasks}
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"QATaskScheduler ready ({len(tasks)} registered tasks).")
    sys.exit(0)

def cmd_flow(args: Any) -> None:
    """Compiles and dry-runs a deterministic Synapse Flow StateGraph."""
    flow = _optional_command_module("tools.hub.synapse_flow", args)
    graph = flow.StateGraph()
    graph.add_node("verify", lambda state: {**state, "verified": True})
    graph.set_entry_point("verify")
    graph.add_edge("verify", flow.END)
    with graph.compile() as compiled:
        final_state = compiled.invoke({})
    payload = {"status": "OK", "state": final_state}
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"SynapseFlow compiled and verified: {final_state}")
    sys.exit(0)

def _hub_version() -> str:
    manifest_path = _resolve_manifest_path()
    version = "5.11.0"
    if manifest_path and os.path.exists(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                version = json.load(f).get("version", version)
        except (OSError, json.JSONDecodeError):
            version = "5.11.0"
    return version


_HELP_PARSER_SYNCED = False
_HELP_PARSER_EXPORTS = {
    "sync_cli_help_context",
    "_extract_cli_lang",
    "_render_tiered_cli_help",
    "SynapseArgumentParser",
    "_lh",
    "_resolve_spec_text",
    "_resolve_spec_value",
    "_register_commands_from_specs",
    "_register_core_and_setup_commands",
    "_register_testing_and_execution_commands",
    "_register_audit_and_inspection_commands",
    "_register_platform_and_tools_commands",
    "_handle_interactive_wizard",
}


def _ensure_help_parser_synced() -> Any:
    """Lazily imports and binds cli_help_parser only when full parser/help is requested."""
    global _HELP_PARSER_SYNCED
    _ensure_tools_imported()
    from tools.core import cli_help_parser as _hp

    if not _HELP_PARSER_SYNCED:
        _hp.sync_cli_help_context(
            cyan=CYAN,
            green=GREEN,
            yellow=YELLOW,
            red=RED,
            bold=BOLD,
            reset=RESET,
            cli_bundle=_get_cli_bundle(),
            cli_fallback_help=_CLI_FALLBACK_HELP,
            core_specs=_get_core_command_specs(),
            advanced_specs=_get_advanced_highlight_specs(),
            dispatch_fn=_dispatch,
            resolve_manifest_fn=_resolve_manifest_path,
            handlers_ns=globals(),
        )
        _HELP_PARSER_SYNCED = True
    return _hp


def __getattr__(name: str) -> Any:
    """PEP 562 lazy attribute resolver preserving 100% legacy tools.core.cli surface."""
    if name == "_CLI_BUNDLE":
        return _get_cli_bundle()
    if name == "SUBCOMMAND_REGISTRY":
        return _get_subcommand_registry()
    if name == "CORE_COMMAND_SPECS":
        return _get_core_command_specs()
    if name == "ADVANCED_HIGHLIGHT_SPECS":
        return _get_advanced_highlight_specs()
    if name in _HELP_PARSER_EXPORTS:
        hp = _ensure_help_parser_synced()
        return getattr(hp, name)
    registry = _get_subcommand_registry()
    if name in registry:
        mod_path, ep, _tier = registry[name]
        handler = _make_lazy_handler(mod_path, ep)
        globals()[name] = handler
        return handler
    raise AttributeError(f"module '{__name__}' has no attribute '{name}'")


_FULL_PARSER_ONLY_SUBCOMMANDS = frozenset({
    "help", "update", "set-lang", "clean", "uninstall", "transpile",
    "omni-scan", "migrate", "ui", "knowledge-lake", "harvest-journey",
    "grid", "schedule", "flow", "lab", "hub", "admin", "eval", "roi",
    "fix", "debug", "manual",
    "ship", "teamwork", "lsp", "fpr-bench", "new", "release", "verify-author",
})


def resolve_python_fast_dispatch(argv: Sequence[str]) -> PythonFastDispatchPlan:
    """Classifies raw CLI argv before constructing argparse subparsers."""
    for tok in argv:
        if not isinstance(tok, str):
            raise ValueError(f"CLI argv tokens must be strings, got {type(tok).__name__}")

    offline = False
    quiet = False
    cli_lang: Optional[str] = None
    idx = 0
    total = len(argv)

    while idx < total:
        tok = argv[idx]
        if tok in ("--help", "-h", "--all", "-a"):
            return PythonFastDispatchPlan(mode="full_parser", offline=offline, quiet=quiet, cli_lang=cli_lang)
        if tok in ("--version", "-v", "-V"):
            return PythonFastDispatchPlan(
                mode="fast_version_flag",
                subcommand="--version",
                offline=offline,
                quiet=quiet,
                cli_lang=cli_lang,
            )
        if tok in ("--offline", "--offline-deterministic"):
            offline = True
            idx += 1
            continue
        if tok in ("-q", "--quiet"):
            quiet = True
            idx += 1
            continue
        if tok in ("-l", "--lang") and idx + 1 < total:
            val = argv[idx + 1].strip().lower()
            if val in ("en", "vi"):
                cli_lang = val
                idx += 2
                continue
            return PythonFastDispatchPlan(mode="full_parser", offline=offline, quiet=quiet, cli_lang=cli_lang)
        if tok.startswith(("--lang=", "-l=")):
            val = tok.split("=", 1)[1].strip().lower()
            if val in ("en", "vi"):
                cli_lang = val
                idx += 1
                continue
            return PythonFastDispatchPlan(mode="full_parser", offline=offline, quiet=quiet, cli_lang=cli_lang)
        if tok.startswith("-"):
            return PythonFastDispatchPlan(mode="full_parser", offline=offline, quiet=quiet, cli_lang=cli_lang)
        break

    if idx >= total:
        return PythonFastDispatchPlan(mode="full_parser", offline=offline, quiet=quiet, cli_lang=cli_lang)

    subcmd = argv[idx]
    rest = list(argv[idx + 1:])

    if subcmd == "version":
        if not rest:
            return PythonFastDispatchPlan(
                mode="fast_version_subcommand",
                subcommand="version",
                offline=offline,
                quiet=quiet,
                cli_lang=cli_lang,
            )
        return PythonFastDispatchPlan(mode="full_parser", offline=offline, quiet=quiet, cli_lang=cli_lang)

    if subcmd in _FULL_PARSER_ONLY_SUBCOMMANDS:
        return PythonFastDispatchPlan(mode="full_parser", offline=offline, quiet=quiet, cli_lang=cli_lang)

    spec = _get_command_spec_index().get(subcmd)
    if spec is None:
        return PythonFastDispatchPlan(mode="full_parser", offline=offline, quiet=quiet, cli_lang=cli_lang)

    handler_name = spec.get("handler", "")
    registry = _get_subcommand_registry()
    reg_entry = registry.get(handler_name)
    if reg_entry is None:
        return PythonFastDispatchPlan(mode="full_parser", offline=offline, quiet=quiet, cli_lang=cli_lang)

    # Preserve custom argparse subcommand help when a command defines explicit parser args
    if spec.get("args") and any(tok in ("-h", "--help") for tok in rest):
        return PythonFastDispatchPlan(mode="full_parser", offline=offline, quiet=quiet, cli_lang=cli_lang)

    forwarded = tuple(_strip_interface_lang_flags(rest))
    return PythonFastDispatchPlan(
        mode="direct_subcommand",
        subcommand=subcmd,
        module_path=reg_entry[0],
        entrypoint=reg_entry[1],
        forwarded_args=forwarded,
        offline=offline,
        quiet=quiet,
        cli_lang=cli_lang,
    )


def _execute_direct_dispatch_plan(plan: PythonFastDispatchPlan) -> int:
    """Executes a verified single-command direct dispatch without constructing argparse subparsers."""
    import importlib

    _ensure_tools_imported()
    if plan.cli_lang:
        os.environ["SYNAPSE_LANG"] = plan.cli_lang

    protocol_commands = {"mcp", "mcp-serve", "mcp-excel", "mcp-docx", "lsp"}
    machine_output = any(
        flag in ("--json", "--sarif", "--format") or flag.startswith("--format=")
        for flag in plan.forwarded_args
    )
    is_help_flag = any(tok in ("-h", "--help") for tok in plan.forwarded_args)
    if plan.offline:
        os.environ["AGENT_QA_OFFLINE"] = "1"
        active_lang = plan.cli_lang or os.environ.get("SYNAPSE_LANG", "en")
        offline_stream = sys.stderr if (machine_output or plan.subcommand in protocol_commands) else sys.stdout
        if active_lang == "vi":
            print("🔒 [CHẾ ĐỘ OFFLINE] Chế độ cục bộ 100% không mạng. Sử dụng AST & Heuristics nội bộ.", file=offline_stream)
        else:
            print("🔒 [OFFLINE MODE] Air-Gapped Deterministic Mode Active. 100% Local AST & Heuristics (Zero External API calls).", file=offline_stream)

    from author_integrity import assert_integrity_or_raise
    assert_integrity_or_raise()

    if plan.quiet:
        os.environ["SYNAPSE_QUIET"] = "1"
    else:
        _emit_legacy_alias_hint_if_needed(plan.subcommand, plan.forwarded_args, quiet=plan.quiet)
        if plan.subcommand not in protocol_commands | {"update", "version", "help", "completion", "daemon"} and not machine_output and not is_help_flag:
            try:
                import update_sentinel
                update_sentinel.check_for_updates(force=False, notify=True)
            except (ImportError, OSError, TimeoutError) as err:
                import logging
                logging.getLogger("cli").debug("Update check skipped: %s", err)

    assert plan.module_path is not None and plan.entrypoint is not None
    saved_argv = list(sys.argv)
    try:
        try:
            mod = importlib.import_module(plan.module_path)
            fn = getattr(mod, plan.entrypoint)
        except (ModuleNotFoundError, ImportError, AttributeError) as err:
            if isinstance(err, ModuleNotFoundError):
                from tools.core.cli_runtime import format_missing_profile_layer_error

                guidance = format_missing_profile_layer_error(str(plan.subcommand or ""), err.name or plan.module_path)
                if guidance is not None:
                    print(guidance, file=sys.stderr)
                    return 2
            print(
                f"[OPTIONAL EXTRAS] Subcommand '{plan.subcommand}' ({plan.module_path}) is not bundled in the lean npm core package: {err}",
                file=sys.stderr,
            )
            print(
                "  Install the full Python suite (`pip install synapse-hub`) or clone https://github.com/TeeVee98/Synapse-Hub to run optional extras.",
                file=sys.stderr,
            )
            return 2
        prog = _forwarded_prog_name(saved_argv[0] if saved_argv else "", plan.subcommand)
        sys.argv = [prog] + list(plan.forwarded_args)
        res = fn()
        return res if isinstance(res, int) else 0
    finally:
        sys.argv = saved_argv


def build_parser(active_lang: str) -> Any:
    """Builds and configures the root SynapseArgumentParser with all arguments and subcommands."""
    hp = _ensure_help_parser_synced()
    from tools.core.cli_help_parser import SynapseArgumentParser as _SynapseArgumentParser
    parser = _SynapseArgumentParser(
        prog="synapse-hub",
        description=t("hub_cli_description", lang=active_lang),
        lang=active_lang
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"Synapse Hub CLI v{_hub_version()}",
        help=t("opt_version", lang=parser.lang)
    )
    parser.add_argument(
        "--all", "-a",
        action="store_true",
        dest="show_all",
        help=t("opt_all", lang=parser.lang)
    )
    parser.add_argument(
        "--legacy",
        action="store_true",
        dest="show_legacy",
        help="Show legacy/compatibility aliases mapped 1:1 to canonical commands"
    )
    parser.add_argument(
        "--offline", "--offline-deterministic",
        action="store_true",
        dest="offline",
        help=t("opt_offline", lang=parser.lang).replace("%", "%%")
    )
    parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        dest="quiet",
        help=t("opt_quiet", lang=parser.lang)
    )
    parser.add_argument(
        "-l", "--lang",
        choices=["en", "vi"],
        type=str.lower,
        default=None,
        dest="lang",
        help=t("opt_lang", lang=parser.lang)
    )
    class _LangSubParser(_SynapseArgumentParser):
        def __init__(self, *sp_args: Any, **sp_kwargs: Any) -> None:
            sp_kwargs.setdefault("lang", parser.lang)
            super().__init__(*sp_args, **sp_kwargs)

    subparsers = parser.add_subparsers(
        dest="subcommand",
        help=t("subcommands_help", lang=parser.lang),
        parser_class=_LangSubParser,
    )

    # Modular command registration (Refactored Command Dispatcher Pattern)
    hp._register_core_and_setup_commands(subparsers, lang=parser.lang)
    hp._register_testing_and_execution_commands(subparsers, lang=parser.lang)
    hp._register_audit_and_inspection_commands(subparsers, lang=parser.lang)
    hp._register_platform_and_tools_commands(subparsers, lang=parser.lang)
    return parser

def main() -> Any:
    fast_plan = resolve_python_fast_dispatch(sys.argv[1:])
    if fast_plan.mode == "fast_version_flag":
        print(f"Synapse Hub CLI v{_hub_version()}")
        sys.exit(0)
    if fast_plan.mode == "fast_version_subcommand":
        if fast_plan.offline:
            os.environ["AGENT_QA_OFFLINE"] = "1"
            active_lang = fast_plan.cli_lang or os.environ.get("SYNAPSE_LANG", "en")
            if active_lang == "vi":
                print("🔒 [CHẾ ĐỘ OFFLINE] Chế độ cục bộ 100% không mạng. Sử dụng AST & Heuristics nội bộ.")
            else:
                print("🔒 [OFFLINE MODE] Air-Gapped Deterministic Mode Active. 100% Local AST & Heuristics (Zero External API calls).")
        cmd_version(None)
        sys.exit(0)
    if fast_plan.mode == "direct_subcommand":
        sys.exit(_execute_direct_dispatch_plan(fast_plan))

    hp = _ensure_help_parser_synced()
    cli_lang = hp._extract_cli_lang()
    active_lang = resolve_language(cli_lang)
    parser = build_parser(active_lang)
    args, unknown = parser.parse_known_args()
    if args.subcommand == "update" and (unknown or sum((args.status, args.auto, args.check)) > 1):
        parser.error("Choose one supported update action")
    machine_output = any(flag in ("--json", "--sarif", "--format") or flag.startswith("--format=")
                         for flag in sys.argv[1:])
    is_help_flag = any(tok in ("-h", "--help") for tok in sys.argv[1:])
    protocol_commands = {"mcp", "mcp-serve", "mcp-excel", "mcp-docx", "lsp"}
    if getattr(args, "offline", False):
        os.environ["AGENT_QA_OFFLINE"] = "1"
        offline_stream = sys.stderr if (machine_output or args.subcommand in protocol_commands) else sys.stdout
        if active_lang == "vi":
            print("🔒 [CHẾ ĐỘ OFFLINE] Chế độ cục bộ 100% không mạng. Sử dụng AST & Heuristics nội bộ.", file=offline_stream)
        else:
            print("🔒 [OFFLINE MODE] Air-Gapped Deterministic Mode Active. 100% Local AST & Heuristics (Zero External API calls).", file=offline_stream)
    if getattr(args, "show_all", False) or "--all" in sys.argv or "-a" in sys.argv:
        parser.print_help()
        print(f"\n💡 {t('tip_welcome', lang=parser.lang)}")
        return
    if cli_lang and not args.subcommand and not unknown and not is_help_flag:
        cfg_path = persist_language_preference(cli_lang)
        lang_names = {
            "en": "English" if cli_lang == "en" else "Tiếng Anh",
            "vi": "Vietnamese" if cli_lang == "en" else "Tiếng Việt"
        }
        lang_name = lang_names.get(cli_lang, cli_lang)
        print(t("lang_saved", lang=cli_lang, lang_name=lang_name, lang_code=cli_lang, config_path=cfg_path))
        print(f"\n{t('tip_lang_switch', lang=cli_lang)}")
        return
    if not args.subcommand:
        if unknown:
            parser.error(f"unrecognized arguments: {' '.join(unknown)}")
        return hp._handle_interactive_wizard(parser, args)
    if args.subcommand == "help":
        args._parser = parser

    from author_integrity import assert_integrity_or_raise
    assert_integrity_or_raise()

    if getattr(args, "quiet", False):
        os.environ["SYNAPSE_QUIET"] = "1"
    elif args.subcommand not in protocol_commands | {"update", "version", "help", "completion", "daemon"} and not machine_output and not is_help_flag:
        try:
            import update_sentinel
            update_sentinel.check_for_updates(force=False, notify=True)
        except (ImportError, OSError, TimeoutError) as err:
            import logging
            logging.getLogger("cli").debug("Update check skipped: %s", err)
    try:
        args.func(args)
    except ModuleNotFoundError as exc:
        from tools.core.cli_runtime import format_missing_profile_layer_error

        guidance = format_missing_profile_layer_error(str(args.subcommand), exc.name)
        if guidance is None:
            raise
        print(guidance, file=sys.stderr)
        sys.exit(2)

if __name__ == "__main__":
    main()

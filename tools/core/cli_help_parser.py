#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/core/cli_help_parser.py — Tiered Help Renderer, SynapseArgumentParser & Spec Registration
-----------------------------------------------------------------------------------------------
Extracted from tools/core/cli.py behind a 100% backward-compatible facade.
"""

from __future__ import annotations

import argparse
import difflib
import os
import re
import sys
from typing import Any, Callable, NoReturn, Optional

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.i18n import resolve_language, t

# Runtime context bindings synced from tools.core.cli
CYAN = ""
GREEN = ""
YELLOW = ""
RED = ""
BOLD = ""
RESET = ""
_CLI_BUNDLE: Any = {}
_CLI_FALLBACK_HELP: Any = {}
CORE_COMMAND_SPECS: Any = ()
ADVANCED_HIGHLIGHT_SPECS: Any = ()
_dispatch: Any = None
_resolve_manifest_path: Any = None
_handlers_ns: dict[str, Any] = {}


def sync_cli_help_context(
    *,
    cyan: str,
    green: str,
    yellow: str,
    red: str,
    bold: str,
    reset: str,
    cli_bundle: Any,
    cli_fallback_help: Any,
    core_specs: Any,
    advanced_specs: Any,
    dispatch_fn: Callable[..., Any],
    resolve_manifest_fn: Callable[..., Any],
    handlers_ns: Optional[dict[str, Any]] = None,
) -> None:
    global CYAN, GREEN, YELLOW, RED, BOLD, RESET
    global _CLI_BUNDLE, _CLI_FALLBACK_HELP, CORE_COMMAND_SPECS, ADVANCED_HIGHLIGHT_SPECS
    global _dispatch, _resolve_manifest_path, _handlers_ns
    CYAN, GREEN, YELLOW, RED, BOLD, RESET = cyan, green, yellow, red, bold, reset
    _CLI_BUNDLE = cli_bundle
    _CLI_FALLBACK_HELP = cli_fallback_help
    CORE_COMMAND_SPECS = core_specs
    ADVANCED_HIGHLIGHT_SPECS = advanced_specs
    _dispatch = dispatch_fn
    _resolve_manifest_path = resolve_manifest_fn
    if handlers_ns is not None:
        _handlers_ns = handlers_ns


def _hub_version() -> Any:
    manifest_path = _resolve_manifest_path()
    version = "5.4.2"
    if manifest_path and os.path.exists(manifest_path):
        try:
            import json
            with open(manifest_path, "r", encoding="utf-8") as f:
                version = json.load(f).get("version", version)
        except (OSError, json.JSONDecodeError):
            version = "5.4.2"
    return version

def _extract_cli_lang(argv: Optional[list[Any]] = None) -> Optional[str]:
    """Scans argv (or sys.argv) early for explicit --lang {en,vi} or -l {en,vi} flag."""
    target_args = argv if argv is not None else sys.argv
    for i, arg in enumerate(target_args):
        if arg in ("--lang", "-l") and i + 1 < len(target_args):
            val = target_args[i + 1].strip().lower()
            if val in ("en", "vi"):
                os.environ["SYNAPSE_LANG"] = val
                return val
        elif arg.startswith(("--lang=", "-l=")):
            val = arg.split("=", 1)[1].strip().lower()
            if val in ("en", "vi"):
                os.environ["SYNAPSE_LANG"] = val
                return val
    return None

def _spec_lookup_map() -> dict[str, dict[str, Any]]:
    """Returns canonical command spec dict indexed by command name."""
    out: dict[str, dict[str, Any]] = {}
    for spec in (_CLI_BUNDLE or {}).get("commands", []):
        if isinstance(spec, dict) and spec.get("name"):
            out[str(spec["name"])] = spec
    return out


def _namespace_member_counts() -> dict[str, int]:
    """Computes live member counts per namespace directly from cli_specs.json metadata."""
    counts: dict[str, int] = {"core": 0, "hub": 0, "admin": 0, "eval": 0, "lab": 0}
    for spec in (_CLI_BUNDLE or {}).get("commands", []):
        if not isinstance(spec, dict) or not spec.get("name"):
            continue
        if spec.get("tier") == "namespace":
            continue
        ns = str(spec.get("namespace", "lab"))
        counts[ns] = counts.get(ns, 0) + 1
    return counts


def _docs_ui_text(lang: str, key: str, default: str) -> str:
    docs_i18n = (_CLI_BUNDLE or {}).get("docs_i18n", {})
    loc = docs_i18n.get("vi" if lang == "vi" else "en") or docs_i18n.get("en") or {}
    val = loc.get(key)
    return str(val) if isinstance(val, str) and val else default


def _render_canonical_all_help(lang: str, parser: Optional[argparse.ArgumentParser] = None) -> str:
    """Renders --help --all as clean canonical commands grouped by namespace & domain (without alias wall)."""
    spec_list = [s for s in (_CLI_BUNDLE or {}).get("commands", []) if isinstance(s, dict) and s.get("name")]
    alias_total = sum(len(s.get("aliases") or []) for s in spec_list)
    by_ns: dict[str, list[dict[str, Any]]] = {"core": [], "hub": [], "admin": [], "eval": [], "lab": []}
    for spec in spec_list:
        ns = str(spec.get("namespace", "lab"))
        by_ns.setdefault(ns, []).append(spec)

    pos_title = getattr(getattr(parser, "_positionals", None), "title", None) or "positional arguments"
    opt_title = getattr(getattr(parser, "_optionals", None), "title", None) or "general options"
    help_desc = "show this help message and exit"
    if parser is not None:
        for act in getattr(parser, "_actions", []):
            if getattr(act, "dest", None) == "help" and getattr(act, "help", None):
                help_desc = str(act.help)
                break

    lines = [
        f"\n{BOLD}{CYAN}Synapse Hub CLI — Canonical Command Catalog ({len(spec_list)} canonical commands){RESET}",
        "Usage: agent-qa <command> [options]  |  synapse-hub <hub|admin|eval|lab> <command> [options]\n",
        f"{pos_title}:",
        f"  {t('subcommands_help', lang=lang)}\n",
    ]
    ns_order = ("core", "hub", "admin", "eval", "lab")
    for ns in ns_order:
        items = sorted(
            by_ns.get(ns, []),
            key=lambda s: (0 if s.get("tier") in ("core", "namespace") else 1, str(s.get("domain_group", "")), str(s.get("name", ""))),
        )
        if not items:
            continue
        lines.append(f"{BOLD}{YELLOW}[{ns.upper()}]{RESET} ({len(items)})")
        for spec in items:
            name = str(spec["name"])
            dom = str(spec.get("domain_group", ns))
            resolved_help = _resolve_spec_text(spec.get("help"), lang) if spec.get("help") else ""
            if isinstance(resolved_help, str) and resolved_help.strip():
                desc = resolved_help.replace("%%", "%").strip()
            else:
                desc = str(spec.get("summary_vi") if lang == "vi" else spec.get("summary_en") or "").strip()
            dom_tag = f"[{dom}]" if ns == "lab" and spec.get("tier") != "namespace" else ""
            lines.append(f"  {GREEN}{name:<22}{RESET} {CYAN}{dom_tag:<14}{RESET} {desc}")
        lines.append("")

    opt_legacy = _docs_ui_text(lang, "opt_legacy", "Show legacy/compatibility aliases mapped 1:1 to canonical commands")
    iso_note = _docs_ui_text(
        lang,
        "alias_isolated_note",
        "Compatibility aliases ({count}) are isolated from canonical --all output.",
    ).format(count=alias_total)
    iso_tip = _docs_ui_text(
        lang,
        "alias_isolated_tip",
        "Run `agent-qa help --legacy` for the 1:1 alias index, or `agent-qa help --search <term>` to find a tool.",
    )
    lines.extend([
        f"{opt_title}:",
        f"  -h, --help      {help_desc}",
        f"  -a, --all       {t('opt_all', lang=lang)}",
        f"  --legacy        {opt_legacy}",
        f"  --version       {t('opt_version', lang=lang)}",
        f"  --offline       {t('opt_offline', lang=lang)}",
        f"  -q, --quiet     {t('opt_quiet', lang=lang)}",
        f"  -l, --lang      {t('opt_lang', lang=lang)}",
        "",
        f"{YELLOW}{iso_note}{RESET}",
        f"  {iso_tip}",
        f"  {t('tip_lang_switch', lang=lang)}\n",
    ])
    return "\n".join(lines)


def _render_legacy_aliases_help() -> str:
    """Renders the 1:1 legacy & convenience alias index."""
    spec_list = [s for s in (_CLI_BUNDLE or {}).get("commands", []) if isinstance(s, dict) and s.get("name")]
    rows: list[tuple[str, str, str, str]] = []
    for spec in sorted(spec_list, key=lambda s: str(s["name"])):
        for al in sorted(spec.get("aliases") or []):
            rows.append((str(al), str(spec["name"]), str(spec.get("namespace", "lab")), str(spec.get("alias_policy", "legacy_compat"))))
    lines = [f"\n{BOLD}{CYAN}Synapse Hub Legacy & Convenience Aliases ({len(rows)} active, 1:1 mapped){RESET}\n"]
    for al, canonical, ns, policy in rows:
        lines.append(f"  {YELLOW}{al:<24}{RESET} -> {GREEN}{canonical:<22}{RESET} [{ns} / {policy}]")
    lines.append("")
    return "\n".join(lines)


def _render_tiered_cli_help(lang: str) -> str:
    """Renders the localized, concise task-oriented CLI help banner for Core CLI + 4 Namespaces."""
    spec_map = _spec_lookup_map()
    ns_counts = _namespace_member_counts()
    lines = [
        f"\n{BOLD}{CYAN}======================================================================{RESET}",
        f"{BOLD}{CYAN}  🧠 {t('banner_title', lang=lang)}    {RESET}",
        f"{BOLD}{CYAN}======================================================================{RESET}",
        f"{t('version_info', lang=lang, version=_hub_version())}\n",
        f"{BOLD}{t('usage_title', lang=lang)}{RESET}",
        f"{t('usage_syntax', lang=lang)}\n",
        f"{BOLD}{t('core_commands_title', lang=lang)}{RESET}",
    ]

    for cmd, msg_key in CORE_COMMAND_SPECS:
        spec = spec_map.get(cmd, {})
        desc = str(spec.get("summary_vi") if lang == "vi" else spec.get("summary_en") or "").strip()
        if not desc:
            desc = t(msg_key, lang=lang)
            if desc == msg_key and msg_key in _CLI_FALLBACK_HELP:
                desc = _CLI_FALLBACK_HELP[msg_key].get(lang, _CLI_FALLBACK_HELP[msg_key]["en"])
        desc = desc.replace("10 Quality Gates", "11 Quality Gates").replace("10 Cổng Chất Lượng", "11 Cổng Chất Lượng")
        lines.append(f"  {BOLD}{GREEN}{cmd:<14}{RESET} {desc}")

    cmds_unit = _docs_ui_text(lang, "cmds_unit", "cmds")
    lines.append(f"\n{BOLD}{t('advanced_highlights_title', lang=lang)}{RESET}")
    for cmd, msg_key in ADVANCED_HIGHLIGHT_SPECS:
        spec = spec_map.get(cmd, {})
        desc = str(spec.get("summary_vi") if lang == "vi" else spec.get("summary_en") or "").strip()
        if not desc:
            desc = t(msg_key, lang=lang)
            if desc == msg_key and msg_key in _CLI_FALLBACK_HELP:
                desc = _CLI_FALLBACK_HELP[msg_key].get(lang, _CLI_FALLBACK_HELP[msg_key]["en"])
        count_badge = f"({ns_counts.get(cmd, 0)} {cmds_unit})" if cmd in ns_counts else ""
        lines.append(f"  {CYAN}{cmd:<14}{RESET} {desc} {YELLOW}{count_badge}{RESET}".rstrip())

    docs_i18n = (_CLI_BUNDLE or {}).get("docs_i18n", {})
    recipes = (docs_i18n.get(lang) or docs_i18n.get("en") or {}).get("recipes") or []
    if recipes:
        header = _docs_ui_text(lang, "workflows_title", "I want to... (Quick Workflows):")
        lines.append(f"\n{BOLD}{header}{RESET}")
        for r_title, r_cmd in recipes[:4]:
            lines.append(f"  • {r_title}: {GREEN}{r_cmd}{RESET}")

    opt_legacy = _docs_ui_text(lang, "opt_legacy", "Show legacy/compatibility aliases mapped 1:1 to canonical commands")
    tip_discover = _docs_ui_text(
        lang,
        "tip_discover",
        "👉 Discover commands by task/domain: agent-qa help --search <term> | agent-qa help --group <group>",
    )
    lines.append(f"\n{BOLD}{t('general_options_title', lang=lang)}{RESET}")
    lines.append(f"  {BOLD}-a, --all{RESET}      {t('opt_all', lang=lang)}")
    lines.append(f"  {BOLD}--legacy{RESET}       {opt_legacy}")
    lines.append(f"  {BOLD}--version{RESET}      {t('opt_version', lang=lang)}")
    lines.append(f"  {BOLD}--offline{RESET}      {t('opt_offline', lang=lang)}")
    lines.append(f"  {BOLD}-q, --quiet{RESET}    {t('opt_quiet', lang=lang)}")
    lines.append(f"  {BOLD}--lang {{en,vi}}{RESET} {t('opt_lang', lang=lang)}")

    lines.append(f"\n{YELLOW}{t('tips_header', lang=lang)}{RESET}")
    lines.append(f"  {t('tip_all', lang=lang)}")
    lines.append(f"  {tip_discover}")
    lines.append(f"  {t('tip_cmd', lang=lang)}")
    lines.append(f"  {t('tip_welcome', lang=lang)}")
    lines.append(f"  {t('tip_lang_switch', lang=lang)}\n")
    return "\n".join(lines)

class SynapseArgumentParser(argparse.ArgumentParser):
    """Enhanced ArgumentParser providing bilingual support and fuzzy Did-You-Mean suggestions."""

    def __init__(self, *args: Any, lang: Optional[str] = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.lang = lang or resolve_language(_extract_cli_lang())
        self._localize_argparse_groups()

    def _localize_argparse_groups(self) -> None:
        """Applies active language localization to built-in argparse section titles and help."""
        if self.lang == "vi":
            if self.prog == "agent-qa":
                self._positionals.title = "Tham số và lệnh khả dụng"
                self._optionals.title = "Tùy chọn chung"
            else:
                self._positionals.title = "Tham số vị trí"
                self._optionals.title = "Tùy chọn"
            for a in self._actions:
                if a.dest == "help":
                    a.help = "Hiển thị hướng dẫn sử dụng và thoát"
        else:
            if self.prog == "agent-qa":
                self._positionals.title = "positional arguments"
                self._optionals.title = "general options"
            else:
                self._positionals.title = "positional arguments"
                self._optionals.title = "options"
            for a in self._actions:
                if a.dest == "help":
                    a.help = "show this help message and exit"

    def error(self, message: str) -> NoReturn:
        m = re.search(r"(?:argument\s+)?subcommand:\s+invalid choice:\s+'([^']+)'", message)
        if m:
            bad_choice = m.group(1)
            choices = []
            for action in self._actions:
                if isinstance(action, argparse._SubParsersAction):
                    choices = list(action.choices.keys())
                    break
            matches = difflib.get_close_matches(bad_choice, choices, n=3, cutoff=0.4)
            err_msg = t("typo_error", lang=self.lang, choice=bad_choice)
            sys.stderr.write(f"\n{BOLD}{RED}{err_msg}{RESET}\n")
            if matches:
                suggestions = ", ".join(f"{BOLD}{GREEN}{c}{RESET}" for c in matches)
                sug_msg = t("typo_suggest", lang=self.lang, suggestions=suggestions)
                hint_msg = t("typo_help_hint", lang=self.lang, first_match=matches[0])
                sys.stderr.write(f"{sug_msg}\n\n")
                sys.stderr.write(f"{hint_msg}\n\n")
            else:
                list_msg = t("typo_list_hint", lang=self.lang)
                sys.stderr.write(f"{list_msg}\n\n")
            sys.exit(2)
        super().error(message)

    def _delegate_subcommand_help(self) -> None:
        """Attempts to delegate help display to underlying tool if handler forwards args."""
        custom_actions = [a for a in self._actions if not isinstance(a, argparse._HelpAction)]
        if custom_actions:
            return

        if "--help" in sys.argv or "-h" in sys.argv:
            subcmd = self.prog.split()[-1] if " " in self.prog else self.prog
            if subcmd in ("mcp-excel", "mcp-docx", "mcp-serve"):
                return
            handler = self._defaults.get("func")
            if handler and "_forward_subcommand_args" in getattr(getattr(handler, "__code__", None), "co_names", ()):
                try:
                    ns = argparse.Namespace(subcommand=subcmd)
                    handler(ns)
                except SystemExit as exc:
                    sys.exit(exc.code if exc.code is not None else 0)
                except Exception as _err:
                    import logging
                    logging.getLogger("cli").debug("Argparse error formatting: %s", _err)

    def format_help(self) -> Any:
        self._localize_argparse_groups()

        # If this is a subcommand parser (e.g. agent-qa mutate --help)
        if self.prog != "agent-qa":
            self._delegate_subcommand_help()
            base_help = super().format_help()
            subcmd = self.prog.split()[-1] if " " in self.prog else self.prog
            spec_map = _spec_lookup_map()
            spec = spec_map.get(subcmd)
            alias_note = ""
            if spec and spec.get("aliases"):
                alias_csv = ", ".join(str(a) for a in spec["aliases"])
                also_lbl = _docs_ui_text(self.lang, "also_accepted", "Also accepted")
                alias_note = f"\n{also_lbl}: {alias_csv}\n"
            switch_tip = f"\n{YELLOW}{t('tip_lang_switch', lang=self.lang)}{RESET}\n"
            return base_help + alias_note + switch_tip

        if "--legacy" in sys.argv:
            return _render_legacy_aliases_help()

        # Check if full canonical catalog is requested via --all or -a
        if "--all" in sys.argv or "-a" in sys.argv:
            return _render_canonical_all_help(self.lang, parser=self)

        return _render_tiered_cli_help(self.lang)

def _lh(en_text: str, vi_text: str, lang: str) -> str:
    """Selects localized text based on the active language code ('en' or 'vi')."""
    return vi_text if lang == "vi" else en_text

_TYPE_MAP = {"int": int, "float": float, "str": str}

def _resolve_spec_text(expr: Any, lang: str) -> Any:
    """Resolves localized help/description text from declarative cli_specs.json."""
    if isinstance(expr, dict):
        if "$t" in expr:
            val = t(expr["$t"], lang=lang)
        elif "$en" in expr:
            val = expr["$vi"] if lang == "vi" else expr["$en"]
        else:
            return expr
        return val.replace("%", "%%") if expr.get("$pct") else val
    return expr

def _resolve_spec_value(val: Any) -> Any:
    """Resolves symbolic defaults/types from declarative cli_specs.json."""
    if isinstance(val, str):
        if val.startswith("$") and val[1:] in _TYPE_MAP:
            return _TYPE_MAP[val[1:]]
        if val == "$cwd":
            return os.getcwd()
    return val

def _register_commands_from_specs(subparsers: Any, group: Optional[str] = None, lang: Optional[str] = None) -> None:
    """Registers CLI subparsers declaratively from cli_specs.json."""
    active_lang = lang or resolve_language(_extract_cli_lang())
    for spec in _CLI_BUNDLE["commands"]:
        if group is not None and spec.get("group") != group:
            continue
        kw: dict[str, Any] = {}
        if "aliases" in spec:
            kw["aliases"] = spec["aliases"]
        if "help" in spec:
            kw["help"] = _resolve_spec_text(spec["help"], active_lang)
        if "description" in spec:
            kw["description"] = _resolve_spec_text(spec["description"], active_lang)
        sub_p = subparsers.add_parser(spec["name"], **kw)
        for arg in spec.get("args", []):
            flags = arg["flags"]
            akw = {}
            for k, v in arg.items():
                if k == "flags":
                    continue
                akw[k] = _resolve_spec_text(v, active_lang) if k == "help" else _resolve_spec_value(v)
            sub_p.add_argument(*flags, **akw)
        if spec["name"] == "update":
            sub_p.add_argument("--status", action="store_true", help="Read cached update status without contacting the registry")
            sub_p.add_argument("--json", action="store_true", help="Emit machine-readable update status")
        handler_name = spec["handler"]
        handler_fn = _handlers_ns.get(handler_name) or globals().get(handler_name) or _dispatch(handler_name)
        sub_p.set_defaults(func=handler_fn)

def _register_core_and_setup_commands(subparsers: Any, lang: Optional[str] = None) -> None:
    """Registers core environment, setup, and informational subcommands."""
    _register_commands_from_specs(subparsers, group="core_and_setup", lang=lang)

def _register_testing_and_execution_commands(subparsers: Any, lang: Optional[str] = None) -> None:
    """Registers QA execution, linting, mutation, healing, and CI gating subcommands."""
    _register_commands_from_specs(subparsers, group="testing_and_execution", lang=lang)

def _register_audit_and_inspection_commands(subparsers: Any, lang: Optional[str] = None) -> None:
    """Registers codebase analysis, security audit, and artifact inspection subcommands."""
    _register_commands_from_specs(subparsers, group="audit_and_inspection", lang=lang)

def _register_platform_and_tools_commands(subparsers: Any, lang: Optional[str] = None) -> None:
    """Registers protocol generators, converters, MCP servers, and utility subcommands."""
    _register_commands_from_specs(subparsers, group="platform_and_tools", lang=lang)

def _handle_interactive_wizard(parser: Any, args: Any) -> Any:
    """Offers a friendly quick-start menu if running in an interactive terminal."""
    is_interactive = hasattr(sys.stdin, "isatty") and sys.stdin.isatty() and not os.environ.get("CI") and not os.environ.get("SYNAPSE_NON_INTERACTIVE")
    if is_interactive:
        print(f"\n{BOLD}{CYAN}======================================================================{RESET}")
        print(f"{BOLD}{CYAN}    🧠 SYNAPSE HUB — INTERACTIVE TERMINAL WIZARD                      {RESET}")
        print(f"{BOLD}{CYAN}======================================================================{RESET}")
        if parser.lang == "vi":
            print("Chào bạn! Hãy chọn nhanh một tác vụ để bắt đầu (hoặc nhấn Enter để xem Trợ Giúp):")
            print(f"  {BOLD}1.{RESET} 🩺 {BOLD}Doctor{RESET}       - Kiểm tra chẩn đoán môi trường (Node, Python, Chrome, Git)")
            print(f"  {BOLD}2.{RESET} 🚀 {BOLD}Setup{RESET}        - Thiết lập bảo vệ 1-click cho dự án kiểm thử mục tiêu")
            print(f"  {BOLD}3.{RESET} ⚙️  {BOLD}Init-Config{RESET}  - Khởi tạo file cấu hình .synapse.json chuẩn hóa cho dự án Spoke")
            print(f"  {BOLD}4.{RESET} 🔍 {BOLD}Lint{RESET}         - Quét phát hiện test pass ảo, 0 assert, sleep cứng")
            print(f"  {BOLD}5.{RESET} 🛡️  {BOLD}Verify{RESET}       - Chạy kiểm tra 11 Cổng Chất Lượng DoD")
            print(f"  {BOLD}6.{RESET} 📊 {BOLD}Export-Excel{RESET} - Xuất test cases Markdown sang file Excel (.xlsx)")
            print(f"  {BOLD}7.{RESET} 🌐 {BOLD}Welcome{RESET}      - Mở trang Landing Page trực quan")
            print(f"  {BOLD}8.{RESET} ❓ {BOLD}Help{RESET}         - Xem danh sách đầy đủ tất cả các lệnh CLI")
            print(f"{BOLD}{CYAN}======================================================================{RESET}")
            prompt = f"Nhập lựa chọn {BOLD}[1-8]{RESET} (mặc định: 8): "
        else:
            print("Welcome! Select a quick workflow to begin (or press Enter to view Help):")
            print(f"  {BOLD}1.{RESET} 🩺 {BOLD}Doctor{RESET}       - Diagnostic environment check (Node, Python, Chrome, Git)")
            print(f"  {BOLD}2.{RESET} 🚀 {BOLD}Setup{RESET}        - 1-click bootstrap & protection for target test project")
            print(f"  {BOLD}3.{RESET} ⚙️  {BOLD}Init-Config{RESET}  - Initialize standardized .synapse.json config for Spoke project")
            print(f"  {BOLD}4.{RESET} 🔍 {BOLD}Lint{RESET}         - AST scan catching fake-passes, 0 asserts, hard sleeps")
            print(f"  {BOLD}5.{RESET} 🛡️  {BOLD}Verify{RESET}       - Execute 11 Quality Gates Definition of Done (DoD)")
            print(f"  {BOLD}6.{RESET} 📊 {BOLD}Export-Excel{RESET} - Export Markdown test cases to enterprise Excel (.xlsx)")
            print(f"  {BOLD}7.{RESET} 🌐 {BOLD}Welcome{RESET}      - Launch interactive visual landing page")
            print(f"  {BOLD}8.{RESET} ❓ {BOLD}Help{RESET}         - Display full list of CLI commands")
            print(f"{BOLD}{CYAN}======================================================================{RESET}")
            prompt = f"Enter choice {BOLD}[1-8]{RESET} (default: 8): "
        try:
            choice = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            sys.exit(0)

        dispatch_map = {
            "1": ("doctor", _dispatch("cmd_doctor")),
            "2": ("setup", _dispatch("cmd_setup")),
            "3": ("init-config", _dispatch("cmd_init_config")),
            "4": ("lint", _dispatch("cmd_lint")),
            "5": ("verify", _dispatch("cmd_verify")),
            "6": ("export-excel", _dispatch("cmd_export_excel")),
            "7": ("welcome", _dispatch("cmd_welcome")),
        }
        if choice in dispatch_map:
            subcmd, handler = dispatch_map[choice]
            args.subcommand = subcmd
            return handler(args)

    parser.print_help()
    show_all = getattr(args, "show_all", False) or "--all" in sys.argv or "-a" in sys.argv
    if show_all:
        print(f"\n💡 {t('tip_welcome', lang=parser.lang)}")
    sys.exit(0)

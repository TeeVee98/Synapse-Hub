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

try:
    from tools.core.i18n import resolve_language, t
except ImportError:
    def resolve_language(lang: Optional[str] = None) -> str:
        return "en"
    def t(key: str, lang: Optional[str] = None, **kwargs: Any) -> str:
        return key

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
_dispatch: Optional[Callable[..., Any]] = None
_resolve_manifest_path: Optional[Callable[..., Any]] = None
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

def _render_tiered_cli_help(lang: str) -> str:
    """Renders the localized, tiered CLI help banner for Core & Daily Workflows."""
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
        desc = t(msg_key, lang=lang)
        if desc == msg_key and msg_key in _CLI_FALLBACK_HELP:
            desc = _CLI_FALLBACK_HELP[msg_key].get(lang, _CLI_FALLBACK_HELP[msg_key]["en"])
        desc = desc.replace("10 Quality Gates", "11 Quality Gates").replace("10 Cổng Chất Lượng", "11 Cổng Chất Lượng")
        lines.append(f"  {BOLD}{GREEN}{cmd:<14}{RESET} {desc}")

    lines.append(f"\n{BOLD}{t('advanced_highlights_title', lang=lang)}{RESET}")
    for cmd, msg_key in ADVANCED_HIGHLIGHT_SPECS:
        desc = t(msg_key, lang=lang)
        if desc == msg_key and msg_key in _CLI_FALLBACK_HELP:
            desc = _CLI_FALLBACK_HELP[msg_key].get(lang, _CLI_FALLBACK_HELP[msg_key]["en"])
        lines.append(f"  {CYAN}{cmd:<14}{RESET} {desc}")

    lines.append(f"\n{BOLD}{t('general_options_title', lang=lang)}{RESET}")
    lines.append(f"  {BOLD}-a, --all{RESET}      {t('opt_all', lang=lang)}")
    lines.append(f"  {BOLD}--version{RESET}      {t('opt_version', lang=lang)}")
    lines.append(f"  {BOLD}--offline{RESET}      {t('opt_offline', lang=lang)}")
    lines.append(f"  {BOLD}-q, --quiet{RESET}    {t('opt_quiet', lang=lang)}")
    lines.append(f"  {BOLD}--lang {{en,vi}}{RESET} {t('opt_lang', lang=lang)}")

    lines.append(f"\n{YELLOW}{t('tips_header', lang=lang)}{RESET}")
    lines.append(f"  {t('tip_all', lang=lang)}")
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
            switch_tip = f"\n{YELLOW}{t('tip_lang_switch', lang=self.lang)}{RESET}\n"
            return base_help + switch_tip

        # Check if full list is requested via --all or -a
        if "--all" in sys.argv or "-a" in sys.argv:
            base_help = super().format_help()
            switch_tip = f"\n{YELLOW}{t('tip_lang_switch', lang=self.lang)}{RESET}\n"
            return base_help + switch_tip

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

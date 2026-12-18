#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/core/cli_completion.py — Dynamic Shell Autocompletion Generator
----------------------------------------------------------------------
Generates Bash, Zsh, Fish, and PowerShell completion scripts directly from
tools/core/cli_specs.json covering all canonical commands, 4 namespaces,
and all 4 Synapse Hub CLI binary names.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

def _ensure_utf8_stream(stream: Any) -> None:
    """Configures UTF-8 output encoding when supported by the host stream."""
    if isinstance(stream, io.TextIOWrapper):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            return


_ensure_utf8_stream(sys.stdout)
_ensure_utf8_stream(sys.stderr)

SUPPORTED_SHELLS: Tuple[str, ...] = ("bash", "zsh", "fish", "powershell")
CLI_BINARIES: Tuple[str, ...] = ("synapse-hub", "synapse", "agent-qa", "agent-skills")
NAMESPACES: Tuple[str, ...] = ("hub", "admin", "eval", "lab")
GLOBAL_FLAGS: Tuple[str, ...] = (
    "-h",
    "--help",
    "-a",
    "--all",
    "--legacy",
    "--version",
    "-v",
    "--offline",
    "-q",
    "--quiet",
    "-l",
    "--lang",
)


def load_cli_specs(specs_path: Optional[str] = None) -> Dict[str, Any]:
    """Loads CLI specifications from tools/core/cli_specs.json."""
    target = specs_path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "cli_specs.json")
    try:
        with open(target, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def extract_completion_model(specs: Mapping[str, Any]) -> Dict[str, Any]:
    """Extracts canonical top-level commands, namespace members, and summaries."""
    top_commands: List[str] = []
    ns_commands: Dict[str, List[str]] = {ns: [] for ns in NAMESPACES}
    summaries: Dict[str, str] = {}

    for raw in specs.get("commands", []) or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name", "")).strip()
        if not name:
            continue
        top_commands.append(name)
        ns = str(raw.get("namespace", "lab")).strip().lower()
        tier = str(raw.get("tier", "")).strip().lower()
        if ns in ns_commands and tier != "namespace":
            ns_commands[ns].append(name)
        summaries[name] = str(raw.get("summary_en", "")).replace("'", "").replace('"', "").strip()

    top_commands = sorted(set(top_commands))
    for ns in ns_commands:
        ns_commands[ns] = sorted(set(ns_commands[ns]))

    return {
        "binaries": list(CLI_BINARIES),
        "namespaces": list(NAMESPACES),
        "global_flags": list(GLOBAL_FLAGS),
        "top_commands": top_commands,
        "ns_commands": ns_commands,
        "summaries": summaries,
    }


def _render_bash(model: Mapping[str, Any]) -> str:
    top_str = " ".join(model["top_commands"])
    flags_str = " ".join(model["global_flags"])
    ns_cases = []
    for ns in NAMESPACES:
        members = " ".join(model["ns_commands"].get(ns, []))
        ns_cases.append(f'        {ns})\n            COMPREPLY=( $(compgen -W "{members} --list --group --search --json" -- "$cur") )\n            return 0\n            ;;')
    bins = " ".join(CLI_BINARIES)
    return "\n".join([
        "# Bash completion for Synapse Hub CLI (synapse-hub)",
        "# Eval via: eval \"$(synapse-hub completion bash)\"",
        "_synapse_hub_completions() {",
        "    local cur prev first",
        "    COMPREPLY=()",
        '    cur="${COMP_WORDS[COMP_CWORD]}"',
        '    prev="${COMP_WORDS[COMP_CWORD-1]}"',
        '    first="${COMP_WORDS[1]:-}"',
        "",
        '    if [[ "$prev" == "--lang" || "$prev" == "-l" ]]; then',
        '        COMPREPLY=( $(compgen -W "en vi" -- "$cur") )',
        "        return 0",
        "    fi",
        '    if [[ "$prev" == "completion" ]]; then',
        '        COMPREPLY=( $(compgen -W "bash zsh fish powershell" -- "$cur") )',
        "        return 0",
        "    fi",
        "",
        "    if [[ $COMP_CWORD -eq 1 ]]; then",
        '        if [[ "$cur" == -* ]]; then',
        f'            COMPREPLY=( $(compgen -W "{flags_str}" -- "$cur") )',
        "        else",
        f'            COMPREPLY=( $(compgen -W "{top_str}" -- "$cur") )',
        "        fi",
        "        return 0",
        "    fi",
        "",
        '    case "$first" in',
        *ns_cases,
        "        completion)",
        '            COMPREPLY=( $(compgen -W "bash zsh fish powershell --json" -- "$cur") )',
        "            return 0",
        "            ;;",
        "    esac",
        "}",
        f"complete -F _synapse_hub_completions {bins}",
        "",
    ])


def _render_zsh(model: Mapping[str, Any]) -> str:
    bins = " ".join(CLI_BINARIES)
    top_entries = []
    for cmd in model["top_commands"]:
        desc = model["summaries"].get(cmd, cmd).replace(":", "\\:")
        top_entries.append(f"        '{cmd}:{desc}'")
    ns_branches = []
    for ns in NAMESPACES:
        members = " ".join(model["ns_commands"].get(ns, []))
        ns_branches.append(f"        {ns})\n            compadd -- {members} --list --group --search --json\n            ;;")
    return "\n".join([
        f"#compdef {bins}",
        "# Zsh completion for Synapse Hub CLI (synapse-hub)",
        "# Eval via: eval \"$(synapse-hub completion zsh)\"",
        "_synapse_hub() {",
        "    local -a _commands",
        "    if (( CURRENT == 2 )); then",
        "        _commands=(",
        *top_entries,
        "        )",
        "        _describe 'command' _commands",
        "        return",
        "    fi",
        '    case "$words[2]" in',
        *ns_branches,
        "        completion)",
        "            compadd -- bash zsh fish powershell --json",
        "            ;;",
        "    esac",
        "}",
        f"compdef _synapse_hub {bins}",
        "",
    ])


def _render_fish(model: Mapping[str, Any]) -> str:
    lines = [
        "# Fish completion for Synapse Hub CLI (synapse-hub)",
        "# Load via: synapse-hub completion fish | source",
    ]
    ns_union = " ".join(NAMESPACES)
    for binary in CLI_BINARIES:
        lines.append(f"complete -c {binary} -f")
        for flag in model["global_flags"]:
            if flag.startswith("--"):
                lines.append(f"complete -c {binary} -n '__fish_use_subcommand' -l {flag[2:]}")
        for cmd in model["top_commands"]:
            desc = model["summaries"].get(cmd, cmd)
            lines.append(f"complete -c {binary} -n '__fish_use_subcommand' -a '{cmd}' -d '{desc}'")
        for ns in NAMESPACES:
            for sub in model["ns_commands"].get(ns, []):
                desc = model["summaries"].get(sub, sub)
                lines.append(f"complete -c {binary} -n '__fish_seen_subcommand_from {ns}' -a '{sub}' -d '{desc}'")
        lines.append(
            f"complete -c {binary} -n '__fish_seen_subcommand_from completion' -a 'bash zsh fish powershell'"
        )
        lines.append(
            f"complete -c {binary} -n '__fish_seen_subcommand_from {ns_union}' -l list -d 'List namespace commands'"
        )
    lines.append("")
    return "\n".join(lines)


def _render_powershell(model: Mapping[str, Any]) -> str:
    bins_ps = ", ".join(f"'{b}'" for b in CLI_BINARIES)
    top_ps = ", ".join(f"'{c}'" for c in model["top_commands"])
    flags_ps = ", ".join(f"'{f}'" for f in model["global_flags"])
    ns_map_entries = []
    for ns in NAMESPACES:
        members_ps = ", ".join(f"'{m}'" for m in model["ns_commands"].get(ns, []))
        ns_map_entries.append(f"        '{ns}' = @({members_ps}, '--list', '--group', '--search', '--json')")
    return "\n".join([
        "# PowerShell completion for Synapse Hub CLI (synapse-hub)",
        "# Load via: synapse-hub completion powershell | Out-String | Invoke-Expression",
        f"Register-ArgumentCompleter -Native -CommandName @({bins_ps}) -ScriptBlock {{",
        "    param($wordToComplete, $commandAst, $cursorPosition)",
        "    $tokens = $commandAst.CommandElements | ForEach-Object { $_.Extent.Text }",
        f"    $topCommands = @({top_ps})",
        f"    $globalFlags = @({flags_ps})",
        "    $namespaceMap = @{",
        *ns_map_entries,
        "        'completion' = @('bash', 'zsh', 'fish', 'powershell', '--json')",
        "    }",
        "    if ($tokens.Count -le 2 -and ($tokens.Count -eq 1 -or $wordToComplete -ne '')) {",
        "        $pool = if ($wordToComplete -like '-*') { $globalFlags } else { $topCommands }",
        "        return $pool | Where-Object { $_ -like \"$wordToComplete*\" } | ForEach-Object {",
        "            [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)",
        "        }",
        "    }",
        "    $sub = if ($tokens.Count -ge 2) { $tokens[1] } else { '' }",
        "    if ($namespaceMap.ContainsKey($sub)) {",
        "        return $namespaceMap[$sub] | Where-Object { $_ -like \"$wordToComplete*\" } | ForEach-Object {",
        "            [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)",
        "        }",
        "    }",
        "}",
        "",
    ])


def generate_completion_script(shell: str, specs: Mapping[str, Any]) -> str:
    """Generates a shell completion script for bash, zsh, fish, or powershell."""
    normalized = str(shell or "").strip().lower()
    if normalized not in SUPPORTED_SHELLS:
        raise ValueError(f"Unsupported shell '{shell}'. Choose one of: {', '.join(SUPPORTED_SHELLS)}")
    model = extract_completion_model(specs)
    if normalized == "bash":
        return _render_bash(model)
    if normalized == "zsh":
        return _render_zsh(model)
    if normalized == "fish":
        return _render_fish(model)
    return _render_powershell(model)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="synapse-hub completion",
        description="Generate shell completion scripts (bash, zsh, fish, powershell)",
    )
    parser.add_argument(
        "shell",
        choices=list(SUPPORTED_SHELLS),
        help="Target shell (bash, zsh, fish, powershell)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON payload containing the completion script",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    specs = load_cli_specs()
    script = generate_completion_script(args.shell, specs)
    if args.json:
        model = extract_completion_model(specs)
        payload = {
            "shell": args.shell,
            "binaries": model["binaries"],
            "commands_count": len(model["top_commands"]),
            "namespaces": model["namespaces"],
            "script": script,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(script, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())

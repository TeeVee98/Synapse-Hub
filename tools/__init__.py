# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub — Enterprise AI Agent Quality Engineering & Automated Testing Tooling Suite.
========================================================================================
Author: Thế Vị (@TeeVee98)
Repository: https://github.com/TeeVee98/Synapse-Hub
License: MIT

Dynamically discovers all domain subpackages under `tools/` (core, lint, heal,
context, security, api, perf, design, report, transpiler, orchestration, mcp,
contrib, manual, reasoning, runtime, alm, ai, dashboard, catalogs) without
requiring a stale hardcoded tool map.
"""

__version__ = "5.7.1"
__author__ = "Thế Vị (@TeeVee98)"

import os
import sys
import importlib
from typing import TYPE_CHECKING, Any, Dict, List

if TYPE_CHECKING:
    from importlib.abc import Loader, MetaPathFinder
else:
    Loader = object
    MetaPathFinder = object

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))

# Priority-ordered domain packages (all 20 subpackages discovered dynamically)
_PREFERRED_DOMAIN_ORDER = [
    "core", "lint", "heal", "context", "security", "api", "perf", "design",
    "report", "transpiler", "orchestration", "mcp", "contrib", "manual",
    "reasoning", "runtime", "alm", "ai", "dashboard", "catalogs",
]


def _discover_domains_and_tools() -> tuple[List[str], Dict[str, str]]:
    """Dynamically discovers all domain subpackages and maps bare tool stems to their domain."""
    if not os.path.isdir(_TOOLS_DIR):
        return [], {}
    discovered_dirs = {
        entry for entry in os.listdir(_TOOLS_DIR)
        if os.path.isdir(os.path.join(_TOOLS_DIR, entry))
        and not entry.startswith(("_", "."))
        and entry not in ("templates", "benchmarks-tests")
    }
    domains = [d for d in _PREFERRED_DOMAIN_ORDER if d in discovered_dirs]
    for extra in sorted(discovered_dirs - set(domains)):
        domains.append(extra)

    tool_map: Dict[str, str] = {}
    for domain in domains:
        domain_dir = os.path.join(_TOOLS_DIR, domain)
        try:
            for fname in sorted(os.listdir(domain_dir)):
                if fname.endswith(".py") and not fname.startswith("_"):
                    stem = fname[:-3]
                    if stem not in tool_map:
                        tool_map[stem] = domain
        except OSError:
            continue
    return domains, tool_map


_DOMAINS_CACHE: List[str] | None = None
_TOOL_DOMAIN_MAP_CACHE: Dict[str, str] | None = None

# Zero-syscall pure-string sys.path bootstrap for known domain subpackages
for _d in _PREFERRED_DOMAIN_ORDER:
    _dp = os.path.join(_TOOLS_DIR, _d)
    if _dp not in sys.path:
        sys.path.insert(0, _dp)

if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)


def _ensure_discovered() -> tuple[List[str], Dict[str, str]]:
    """Lazily discovers all domain directories and tool stems at most once per process."""
    global _DOMAINS_CACHE, _TOOL_DOMAIN_MAP_CACHE
    if _DOMAINS_CACHE is None or _TOOL_DOMAIN_MAP_CACHE is None:
        domains, tool_map = _discover_domains_and_tools()
        for dom in domains:
            dom_path = os.path.join(_TOOLS_DIR, dom)
            if dom_path not in sys.path:
                sys.path.insert(0, dom_path)
        _DOMAINS_CACHE = domains
        _TOOL_DOMAIN_MAP_CACHE = tool_map
    return _DOMAINS_CACHE, _TOOL_DOMAIN_MAP_CACHE


def resolve_tool_path(tool_name: str, domain: str = "") -> str:
    """Resolves the absolute filesystem path of a tool script across all domain subpackages."""
    domains, tool_map = _ensure_discovered()
    clean_name = tool_name[:-3] if tool_name.endswith(".py") else tool_name
    d = domain or tool_map.get(clean_name, "")
    if d:
        candidate = os.path.join(_TOOLS_DIR, d, f"{clean_name}.py")
        if os.path.isfile(candidate):
            return candidate
    for dom in domains:
        candidate = os.path.join(_TOOLS_DIR, dom, f"{clean_name}.py")
        if os.path.isfile(candidate):
            tool_map[clean_name] = dom
            return candidate
    p_direct = os.path.join(_TOOLS_DIR, f"{clean_name}.py")
    if os.path.exists(p_direct):
        return p_direct
    return os.path.join(_TOOLS_DIR, d, f"{clean_name}.py") if d else p_direct


class _AliasLoader(Loader):
    def __init__(self, target_module: Any) -> None:
        self.target_module = target_module

    def create_module(self, spec: Any) -> Any:
        return self.target_module

    def exec_module(self, module: Any) -> None:
        pass


class _ToolsDomainRedirectFinder(MetaPathFinder):
    """Dynamic MetaPathFinder providing transparent redirection from tools.<tool> to tools.<domain>.<tool>."""
    def find_spec(self, fullname: Any, path: Any, target: Any=None) -> Any:
        if not fullname.startswith("tools."):
            return None
        parts = fullname.split(".")
        if len(parts) != 2:
            return None
        tool_name = parts[1]
        if tool_name in _PREFERRED_DOMAIN_ORDER:
            return None
        domains, tool_map = _ensure_discovered()
        if tool_name not in tool_map or tool_name in domains:
            return None
        target_name = f"tools.{tool_map[tool_name]}.{tool_name}"
        try:
            target_module = importlib.import_module(target_name)
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            return None
        tools_mod = sys.modules.get("tools")
        if tools_mod is not None:
            setattr(tools_mod, tool_name, target_module)
        from importlib import util as _importlib_util
        return _importlib_util.spec_from_loader(fullname, _AliasLoader(target_module))


if not any(isinstance(finder, _ToolsDomainRedirectFinder) for finder in sys.meta_path):
    sys.meta_path.insert(0, _ToolsDomainRedirectFinder())


def __getattr__(name: str) -> Any:
    """Dynamic attribute resolver for bare tools.<name> access and deferred discovery caches."""
    domains, tool_map = _ensure_discovered()
    if name == "_DOMAINS":
        return domains
    if name == "_TOOL_DOMAIN_MAP":
        return tool_map
    if name == "__all__":
        return domains + list(tool_map.keys()) + ["resolve_tool_path"]
    if name in tool_map:
        domain = tool_map[name]
        mod = importlib.import_module(f"tools.{domain}.{name}")
        globals()[name] = mod
        return mod
    if name in domains:
        mod = importlib.import_module(f"tools.{name}")
        globals()[name] = mod
        return mod
    raise AttributeError(f"module 'tools' has no attribute '{name}'")


def __dir__() -> Any:
    domains, tool_map = _ensure_discovered()
    return sorted(list(globals().keys()) + list(tool_map.keys()) + domains)


# Domain packages, bare tool aliases, and filesystem discovery are exposed lazily via PEP 562
# __getattr__ and _ToolsDomainRedirectFinder so lean npm core installs never fail on omitted extras
# and cold CLI startup performs zero os.listdir() scans until first lookup.

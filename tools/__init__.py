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

__version__ = "10.6.0"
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
    "core", "hub", "lint", "heal", "context", "security", "api", "perf", "design",
    "report", "transpiler", "orchestration", "mcp", "contrib", "manual",
    "reasoning", "runtime", "alm", "ai", "dashboard", "catalogs",
]


def _configure_utf8() -> None:
    """Configure real console streams independently and leave redirected objects alone."""
    from io import TextIOWrapper

    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            try:
                stream.reconfigure(encoding="utf-8")
            except (OSError, ValueError) as exc:
                import logging
                logging.getLogger(__name__).debug("Cannot reconfigure console stream: %s", exc)


def _lazy_domain(namespace: Dict[str, Any]) -> tuple[Any, Any]:
    """Share PEP 562 lookups without eagerly importing optional domain modules."""
    names = frozenset(namespace["__all__"])
    domain = namespace["__name__"].split(".")[-1]
    aliases = namespace.get("_LAZY_ALIASES", {})
    symbols = namespace.get("_LAZY_SYMBOLS", {})

    def get_member(name: str) -> Any:
        if name not in names:
            raise AttributeError(f"module {namespace['__name__']!r} has no attribute {name!r}")
        if name in symbols:
            module, attr = symbols[name]
            value = getattr(importlib.import_module(module), attr)
        else:
            value = importlib.import_module(aliases.get(name, f"tools.{domain}.{name}"))
        namespace[name] = value
        return value

    def members() -> List[str]:
        return sorted(names.union(namespace))

    return get_member, members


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


# Retired standalone files. Keep imports lazy and discovery limited to physical tools.
_MERGED_TOOLS = {
    "codemod_tool_imports": ("core", "tools.lint.auto_fixer"),
    "synapse_doctor": ("orchestration", "tools.core.check_env"),
    "fsm_middleware": ("core", "tools.core.fsm_enforcer"),
    "session_vault": ("core", "tools.transpiler.traffic_session_converter"),
    "auto_sanity_engine": ("design", "tools.design.testcase_transpiler"),
    "live_visual_healer": ("heal", "tools.heal.heuristic_locator_matcher"),
    "output_formatter": ("report", "tools.core.cli_runtime"),
    "testrail_exporter": ("contrib", "tools.contrib.tms_export_core"),
    "xray_exporter": ("contrib", "tools.contrib.tms_export_core"),
}
_MERGED_IMPORTS = {
    alias: target
    for name, (domain, target) in _MERGED_TOOLS.items()
    for alias in (name, f"tools.{name}", f"tools.{domain}.{name}")
}


def resolve_tool_path(tool_name: str, domain: str = "") -> str:
    """Resolves the absolute filesystem path of a tool script across all domain subpackages."""
    domains, tool_map = _ensure_discovered()
    clean_name = tool_name[:-3] if tool_name.endswith(".py") else tool_name
    merged = _MERGED_TOOLS.get(clean_name)
    if merged and (not domain or domain == merged[0]):
        _, domain, clean_name = merged[1].split(".")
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
    def __init__(self, target_module: Any, entry: Any = None) -> None:
        self.entry = entry
        self.target_module = target_module
        self.target_spec = target_module.__spec__

    def create_module(self, spec: Any) -> Any:
        return self.target_module if self.entry is None else None

    def exec_module(self, module: Any) -> None:
        if self.entry is None:
            # Preserve identity for library aliases, including shared state and patches.
            module.__spec__ = self.target_spec
            return
        module.__file__ = self.target_module.__file__
        module.main = self.entry
        module.__getattr__ = lambda name: getattr(self.target_module, name)
        module.__all__ = [name for name in vars(self.target_module) if not name.startswith("_")]

    def get_filename(self, fullname: str) -> str:
        """Give runpy a real spec.origin for sys.argv[0] when invoked with -m."""
        return self.target_module.__file__

    def get_code(self, fullname: str) -> Any:
        """Run the original module command without executing the host CLI."""
        if self.entry is not None:
            source = "from importlib import import_module\nraise SystemExit(import_module(__spec__.name).main())"
        elif fullname.rsplit(".", 1)[-1] == "live_visual_healer":
            # This module historically only defined the library when invoked with -m.
            source = "from tools.heal.heuristic_locator_matcher import LiveVisualHealer, record_healing_event"
        else:
            raise ImportError(f"{fullname} has no module command")
        return compile(source, self.target_module.__file__, "exec")


class _ToolsDomainRedirectFinder(MetaPathFinder):
    """Dynamic MetaPathFinder providing transparent redirection from tools.<tool> to tools.<domain>.<tool>."""
    def find_spec(self, fullname: Any, path: Any, target: Any=None) -> Any:
        if fullname == "tools.computer_use" or fullname.startswith("tools.computer_use."):
            if not os.path.isdir(os.path.join(_TOOLS_DIR, "computer_use")):
                cached_root = _resolve_materialized_cu_root()
                if cached_root:
                    sub_parts = fullname.split(".")[1:]
                    cand_dir = os.path.join(cached_root, "tools", *sub_parts)
                    cand_init = os.path.join(cand_dir, "__init__.py")
                    cand_py = cand_dir + ".py"
                    from importlib.util import spec_from_file_location
                    if os.path.isfile(cand_init):
                        return spec_from_file_location(fullname, cand_init, submodule_search_locations=[cand_dir])
                    if os.path.isfile(cand_py):
                        return spec_from_file_location(fullname, cand_py)
        merged = _MERGED_IMPORTS.get(fullname)
        if merged:
            from importlib.util import spec_from_loader
            module = importlib.import_module(merged)
            # Multiple old CLIs may share a target while retaining distinct main functions.
            entry = getattr(module, fullname.rsplit(".", 1)[-1] + "_main", None)
            loader = getattr(module, "_LegacyCliLoader", None)
            return spec_from_loader(fullname, loader(fullname, module) if loader else _AliasLoader(module, entry))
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


_CU_MATERIALIZED_ROOT: str | None = None


def _resolve_materialized_cu_root() -> str:
    """Lazily verify and materialize the offline CU payload archive when absent on disk."""
    global _CU_MATERIALIZED_ROOT
    if _CU_MATERIALIZED_ROOT and os.path.isdir(_CU_MATERIALIZED_ROOT):
        return _CU_MATERIALIZED_ROOT
    pkg_root = os.path.dirname(_TOOLS_DIR)
    if not os.path.isfile(os.path.join(pkg_root, "package.json")) and not os.path.isfile(
        os.path.join(_TOOLS_DIR, "core", "cu_runtime.tar.xz")
    ):
        # Non-npm distributions can supply Computer Use as an optional layer.
        return ""
    try:
        from pathlib import Path
        from tools.core.cu_payload import ensure_cu_runtime_materialized
        assets = ensure_cu_runtime_materialized(Path(pkg_root))
        _CU_MATERIALIZED_ROOT = assets.cache_dir
        if assets.cache_dir not in sys.path:
            sys.path.append(assets.cache_dir)
        return assets.cache_dir
    except Exception as exc:
        # Returning an empty path would let another finder load an editable checkout.
        raise ImportError(f"Cannot load the bundled Computer Use runtime: {exc}") from exc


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
    if name in _MERGED_TOOLS:
        return importlib.import_module(f"tools.{name}")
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

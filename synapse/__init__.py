# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub — Enterprise AI Agent Quality Engineering Operating System
======================================================================
Official High-Level Python API and Modular SDK for Synapse Hub.
Uses PEP 562 lazy attribute loading so importing `synapse` avoids eagerly
pulling all 13 domain subpackages and visual-healing engines.

Author: Thế Vị (@TeeVee98)
Repository: https://github.com/TeeVee98/Synapse-Hub
License: MIT
"""

from __future__ import annotations

import importlib
from typing import Dict, List, Tuple

__version__ = "5.14.0"
__author__ = "Thế Vị (@TeeVee98)"

_LAZY_SUBPACKAGES: Dict[str, str] = {
    "api": "tools.api",
    "context": "tools.context",
    "contrib": "tools.contrib",
    "core": "tools.core",
    "design": "tools.design",
    "heal": "tools.heal",
    "lint": "tools.lint",
    "mcp": "tools.mcp",
    "orchestration": "tools.orchestration",
    "perf": "tools.perf",
    "report": "tools.report",
    "security": "tools.security",
    "transpiler": "tools.transpiler",
}

_LAZY_ALIASES: Dict[str, str] = {
    "sentinels": "lint",
    "healing": "heal",
}

_LAZY_CLASSES: Dict[str, Tuple[str, str]] = {
    "SessionVault": ("tools.core.session_vault", "SessionVault"),
    "VisualSoMHelper": ("tools.heal.visual_som_helper", "VisualSoMHelper"),
    "LiveVisualHealer": ("tools.heal.live_visual_healer", "LiveVisualHealer"),
}


def resolve_lazy_synapse_attribute(name: str) -> object:
    """PEP 562 lazy attribute loader for synapse/__init__.py preserving all __all__ exports and aliases."""
    if not isinstance(name, str) or not name:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    if name in _LAZY_ALIASES:
        target = _LAZY_ALIASES[name]
        value = resolve_lazy_synapse_attribute(target)
        globals()[name] = value
        return value

    if name in _LAZY_SUBPACKAGES:
        module = importlib.import_module(_LAZY_SUBPACKAGES[name])
        globals()[name] = module
        return module

    if name in _LAZY_CLASSES:
        mod_path, attr_name = _LAZY_CLASSES[name]
        try:
            mod = importlib.import_module(mod_path)
            value = getattr(mod, attr_name, None)
        except ImportError:
            value = None
        globals()[name] = value
        return value

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __getattr__(name: str) -> object:
    return resolve_lazy_synapse_attribute(name)


def __dir__() -> List[str]:
    return sorted(set(globals().keys()) | set(__all__))


__all__ = [
    "__version__",
    "__author__",
    "resolve_lazy_synapse_attribute",
    "SessionVault",
    "VisualSoMHelper",
    "LiveVisualHealer",
    "core",
    "lint",
    "sentinels",
    "heal",
    "healing",
    "context",
    "security",
    "api",
    "perf",
    "report",
    "design",
    "transpiler",
    "orchestration",
    "mcp",
    "contrib",
]

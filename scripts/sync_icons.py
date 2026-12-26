# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""Compile only the icons each surface uses. No runtime fetch or DOM pass."""
import argparse
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "templates/ui/index.html", "templates/welcome.html.tmpl",
    "website/index.md", "website/vi/index.md",
    "tools/computer_use/chat_window.py", "tools/dashboard/serve_dashboard.py",
    "tools/contrib/dashboard_html_renderer.py", "tools/report/health_scorecard.py",
    "tools/report/failure_autopsy.py", "editors/vscode/src/dashboard.js",
)
SLOT = re.compile(r'<svg data-hub-icon="([a-z][A-Za-z0-9]*)"[^>]*>(?:<path d="[^"]*"/>)?</svg>')
DESKTOP = re.compile(r'const icons = \{[^{}]*\};')


def svg(name: str, paths: dict) -> str:
    path = paths.get(name)
    if not re.fullmatch("[a-z][A-Za-z0-9]*", name) or not isinstance(path, str):
        raise ValueError(f"Unknown icon: {name}")
    if not re.fullmatch(r"[Mm][MmAaCcHhLlQqSsTtVvZz0-9., +\-]+", path):
        raise ValueError(f"Invalid SVG path for {name}")
    return (f'<svg data-hub-icon="{name}" viewBox="0 0 24 24" aria-hidden="true" '
            f'focusable="false"><path d="{path}"/></svg>')


def render(source: str, paths: dict) -> str:
    text, count = SLOT.subn(lambda match: svg(match[1], paths), source)
    if count != source.count("<svg data-hub-icon="):
        raise ValueError("Malformed Hub icon slot")
    return text


def render_desktop(source: str, paths: dict) -> str:
    if not paths:
        raise ValueError("Empty icon catalog")
    for key in paths:
        svg(key, paths)
    block = "const icons = " + json.dumps(paths, indent=2) + ";"
    text, count = DESKTOP.subn(lambda _: block, source)
    if count != 1:
        raise ValueError("Expected one Studio icon catalog")
    return text


def sync(root: Path, check: bool) -> int:
    paths = json.loads((root / "assets/design/icons.json").read_text(encoding="utf-8"))
    changes = {}
    for name in ("desktop/ui/app.js", *FILES):
        path = root / name
        original = path.read_text(encoding="utf-8")
        compiled = render_desktop(original, paths) if name == "desktop/ui/app.js" else render(original, paths)
        if compiled != original:
            changes[path] = compiled
    for path, text in changes.items():
        print(path.relative_to(root))
        if not check:
            path.write_text(text, encoding="utf-8")
    if not changes:
        print("Hub icons in sync")
    return int(check and bool(changes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    raise SystemExit(sync(ROOT, parser.parse_args().check))

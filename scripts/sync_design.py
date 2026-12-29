# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""Compile Hub styles into self-contained outputs. No runtime file or network access."""
import argparse
import base64
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START = "/* hub:start */"
END = "/* hub:end */"
# Formats refer to the surrounding host string, not the CSS syntax.
SURFACES = {
    "desktop/ui/app.css": "auto",
    "tools/computer_use/chat_window.py": "auto",
    "website/.vitepress/theme/custom.css": "vite",
    "tools/dashboard/serve_dashboard.py": "dark",
    "tools/contrib/dashboard_html_renderer.py": "dark",
    "tools/report/failure_autopsy.py": "format",
    "tools/report/health_scorecard.py": "format",
    "editors/vscode/src/dashboard.js": "editor",
    "tools/contrib/slide_deck_exporter.py": "format",
    "tools/contrib/vpat_exporter.py": "auto-format",
    "tools/api/_compat_io.py": "auto",
}


def replace_block(source: str, css: str) -> str:
    """Refuse missing, ambiguous or reversed boundaries before writing anything."""
    if source.count(START) != 1 or source.count(END) != 1 or source.index(START) >= source.index(END):
        raise ValueError("Expected one ordered Hub style block")
    return source.split(START)[0] + START + "\n" + css + "\n" + END + source.split(END)[1]


def compile_css(source: str, mode: str) -> str:
    dark, marker, light = source.strip().partition("@media (prefers-color-scheme: light)")
    if not marker:
        raise ValueError("Missing light palette")
    if mode == "auto":
        return source.strip()
    if mode in ("vite", "editor"):
        selector = ":root:not(.dark)" if mode == "vite" else "body.vscode-light"
        return dark + light.strip()[1:-1].strip().replace(":root", selector)
    if mode == "format":
        return dark.rstrip().replace("{", "{{").replace("}", "}}")
    if mode == "auto-format":
        return source.strip().replace("{", "{{").replace("}", "}}")
    if mode != "dark":
        raise ValueError("Unknown theme mode")
    return dark.rstrip()


def outputs(root: Path):
    css = (root / "assets/design/hub.css").read_text(encoding="utf-8")
    logo = base64.b64encode((root / "desktop/ui/logo.svg").read_bytes()).decode("ascii")
    image = f'<img width="34" height="34" alt="" src="data:image/svg+xml;base64,{logo}">'
    for name, mode in SURFACES.items():
        path = root / name
        text = replace_block(path.read_text(encoding="utf-8"), compile_css(css, mode))
        if name.startswith(("templates/", "tools/report/", "tools/dashboard/", "tools/computer_use/")) or name.endswith("dashboard_html_renderer.py"):
            text, matches = re.subn(r"<!-- hub:logo -->.*?<!-- /hub:logo -->",
                                    "<!-- hub:logo -->" + image + "<!-- /hub:logo -->", text)
            if not matches:
                raise ValueError(f"Missing logo marker in {name}")
        yield path, text
    catalog = json.loads((root / "skills_index.json").read_text(encoding="utf-8"))
    count = len(catalog["skills"])
    for base in ("docs/diagrams/hero-banner", "website/public/hero-emblem"):
        for suffix in (".svg", ".vi.svg"):
            path = root / (base + suffix)
            text = path.read_text(encoding="utf-8")
            yield path, re.sub(r"\b\d+(?= (?:QA Skills|Testing Skills|Skills|Kỹ Năng|kỹ năng))", str(count), text, flags=re.I)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail on drift without writing")
    args = parser.parse_args()
    changes = [(p, s) for p, s in outputs(ROOT) if p.read_text(encoding="utf-8") != s]
    for path, text in changes:
        print(path.relative_to(ROOT))
        if not args.check:
            path.write_text(text, encoding="utf-8")
    if not changes:
        print("Hub design in sync")
    return int(args.check and bool(changes))


if __name__ == "__main__":
    raise SystemExit(main())

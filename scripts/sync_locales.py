# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""Compile offline skill labels for standalone chat and HTML reports."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def label(labels, key):
    value = labels.get(key)
    if not isinstance(value, str) or not value.strip() or "<" in value:
        raise ValueError(f"Missing or unsafe translation: {key}")
    return value


def catalog(root):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from desktop.package import parse_vi_labels

    en, vi, descriptions = {}, {}, {}
    source = (root / "desktop/ui/en.js").read_text(encoding="utf-8")
    english, _ = json.JSONDecoder().raw_decode(source[source.index("{"):])
    vietnamese = parse_vi_labels(root / "desktop/strings.vi.md")
    manifest = json.loads((root / "skills_index.json").read_text(encoding="utf-8"))
    names = [item["id"] for item in manifest["skills"]]
    names.extend(sorted(p.parent.name for p in (root / ".agent/skills").glob("*/SKILL.md")))
    for name in names:
        key = name.replace("-", "_")
        en[name] = label(english, "skill_" + key)
        vi[name] = label(vietnamese, "skill_" + key)
        descriptions[name] = label(vietnamese, "skillBenefit_" + key)
    return en, vi, descriptions


def replace(text, start, end, entries):
    if text.count(start) != 1:
        raise ValueError(f"Expected one marker: {start}")
    before, after = text.split(start)
    if end not in after:
        raise ValueError(f"Missing marker: {end}")
    return before + start + json.dumps(entries, indent=2, ensure_ascii=start.startswith("const ")) + end + after.split(end, 1)[1]


def write(pages, check):
    drift = False
    for path, text in pages.items():
        if path.read_text(encoding="utf-8") == text:
            continue
        print(path)
        drift = True
        if not check:
            path.write_text(text, encoding="utf-8")
    if not drift:
        print("Hub locales in sync")
    return int(check and drift)


def compile_pages(root):
    en, vi, descriptions = catalog(root)
    window = root / "tools/computer_use/chat_window.py"
    report = root / "tools/contrib/dashboard_html_renderer.py"
    chat = window.read_text(encoding="utf-8")
    for key, mapping in (("skillVi", vi), ("skillEn", en), ("skillDetails", descriptions)):
        chat = replace(chat, "const " + key + "=", ";\n", mapping)
    html = replace(report.read_text(encoding="utf-8"), "SKILL_DESCRIPTIONS_VI: Dict[str, str] = ",
                   "\n\n\ndef _skill_descriptions", descriptions)
    portal = root / "tools/dashboard/serve_dashboard.py"
    names = {key: [en[key], vi[key]] for key in en}
    dashboard = replace(portal.read_text(encoding="utf-8"), "_SKILL_NAMES = ", "\n\n\n_PAGE_SCRIPT", names)
    return {window: chat, report: html, portal: dashboard}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    raise SystemExit(write(compile_pages(ROOT), parser.parse_args().check))

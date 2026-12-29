# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Read-only client discovery, example projects and host previews."""
import argparse
import json
from pathlib import Path
from typing import Any, Optional, Sequence

from tools.core.scaffold import TEMPLATE_MAP, resolve_template_source, scaffold_project

ROOT = Path(__file__).resolve().parents[2]
DESCRIPTIONS = {
    "playwright": "Playwright TypeScript CRM",
    "playwright-python": "Playwright Python with a simulated page",
    "pytest": "Pytest API contracts",
    "cypress": "Cypress JavaScript checkout",
    "selenium": "Selenium Python",
    "katalon": "Katalon Studio Groovy",
    "mobile": "Appium Python (mock by default) and Maestro",
    "performance": "k6, Locust and JMeter load tests",
}


def inventory(root: Path) -> dict[str, Any]:
    """Report bundled entry points without importing plugins or probing a network."""
    specs = json.loads(Path(__file__).with_name("cli_specs.json").read_text(encoding="utf-8"))
    templates = {}
    for name in TEMPLATE_MAP:
        try:
            resolve_template_source(root, name)
            templates[name] = True
        except FileNotFoundError:
            templates[name] = False
    # These non-registry CLI handlers delegate to optional modules.
    local_handlers = {
        "new": "tools.core.scaffold", "release": "tools.hub.bump_version",
        "knowledge-lake": "tools.hub.federated_knowledge_lake", "flow": "tools.hub.synapse_flow",
        "fpr-bench": "benchmarks.real_world_fpr_runner", "grid": "tools.orchestration.synapse_grid",
        "schedule": "tools.orchestration.qa_task_scheduler",
    }
    commands = {}
    for spec in specs["commands"]:
        entry = specs["registry"].get(spec["handler"])
        module_name = entry[0] if entry else local_handlers.get(spec["name"], "tools.core.cli")
        module = root.joinpath(*module_name.split("."))
        present = module.with_suffix(".py").is_file() or (module / "__init__.py").is_file()
        if module_name == "tools.computer_use":
            archive = root / "tools/core/cu_runtime.tar.xz"
            present = present or (archive.is_file() and archive.stat().st_size > 0)
        commands[spec["name"]] = {"available": present, "module": module_name,
                                  "reason": "" if present else "Module absent from this installation"}
    return {"commands": commands, "templates": templates}


def capabilities_main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="List installed CLI modules and templates, without probing external dependencies.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    info = inventory(ROOT)
    if args.json:
        print(json.dumps(info, indent=2))
    else:
        for name, row in sorted(info["commands"].items()):
            print(f"{name}: {row['reason'] or 'installed'} ({row['module']})")
        for name, found in info["templates"].items():
            print(f"Template {name}: {'installed' if found else 'missing'}")
    return 0


def examples_main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Find examples or scaffold a copy into a new directory.")
    parser.add_argument("--copy", choices=sorted(TEMPLATE_MAP), metavar="TEMPLATE")
    parser.add_argument("destination", nargs="?")
    parser.add_argument("--search", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.copy:
        if not args.destination or args.search or args.json:
            parser.error("--copy TEMPLATE DESTINATION requires a destination and no listing flags")
        dest = Path(args.destination)
        return scaffold_project(dest.name, template=args.copy, target_dir=str(dest.parent))
    if args.destination:
        parser.error("destination requires --copy TEMPLATE")
    query = args.search.casefold().strip()
    rows = [{"name": key, "description": label} for key, label in DESCRIPTIONS.items()
            if query in f"{key} {label}".casefold()]
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            print(f"{row['name']}: {row['description']}")
    return 0


def upgrade_main(argv: Optional[Sequence[str]] = None) -> int:
    """Preview installed-version changes using the existing host synchronizer."""
    from tools.core.host_sync import _format_report_text, sync_global_hosts

    parser = argparse.ArgumentParser(description="Preview host changes for the installed version without applying them.")
    parser.add_argument("--preview", action="store_true", required=True)
    parser.add_argument("--hosts", default="auto", help="Comma-separated host names")
    parser.add_argument("--home", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = sync_global_hosts(home_dir=args.home, hosts=[h.strip() for h in args.hosts.split(",")], dry_run=True)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report.to_dict(), indent=2) if args.json else _format_report_text(report, "PREVIEW"))
    return int(any(host.status == "error" for host in report.hosts))

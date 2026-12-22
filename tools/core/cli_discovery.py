# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Read-only CLI discovery. Suggestions and examples only come from the shipped catalog."""

from __future__ import annotations

import difflib
import json
import unicodedata
from typing import Any

Spec = dict[str, Any]


def fold(value: str) -> str:
    """Make accents, case and runs of whitespace optional in task searches."""
    text = unicodedata.normalize("NFD", value.casefold()).replace("\u0111", "d")
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def _rank(spec: Spec, term: str, tasks: Spec) -> int | None:
    name = spec["name"]
    if not term or term == name:
        return 0
    aliases = spec.get("aliases", [])
    if term in aliases:
        return 1
    if term in tasks.get(name, []):
        return 2
    text = fold(" ".join([name, *aliases, spec.get("summary_en", ""), spec.get("summary_vi", ""),
                          spec.get("namespace", "lab"), spec.get("domain_group", "test")]))
    if term in text:
        return 3
    if all(word in text for word in term.split()):
        return 4
    return None


def find(bundle: Spec, namespace: str | None = None, group: str | None = None,
         search: str | None = None) -> list[Spec]:
    scope = (namespace or "").strip().lower()
    domain = (group or "").strip().lower()
    term = fold(search or "")
    tasks = bundle.get("discovery", {}).get("tasks", {})
    matches = []
    for spec in bundle["commands"]:
        ns = spec.get("namespace", "lab")
        if scope and (ns != scope or spec.get("tier") == "namespace"):
            continue
        if domain and domain not in (ns, spec.get("domain_group")):
            continue
        rank = _rank(spec, term, tasks)
        if rank is not None:
            matches.append((rank, ns, spec.get("domain_group", ""), spec["name"], spec))
    return [row[-1] for row in sorted(matches)]


def _path(item: Spec) -> str:
    ns = item["namespace"]
    prefix = "" if ns in ("core", item["name"]) else ns + " "
    return "synapse-hub " + prefix + item["name"]


def _hints(specs: list[Spec], term: str) -> list[str]:
    if not 3 <= len(term) <= 64:
        return []
    names = {key: spec["name"] for spec in specs for key in [spec["name"], *spec.get("aliases", [])]}
    nearest = difflib.get_close_matches(term.lower(), sorted(names), n=3, cutoff=0.72)
    return list(dict.fromkeys(names[key] for key in nearest))


def _render(rows: list[Spec], ui: Spec, details: bool) -> None:
    if not details:
        print(f"{ui['title']} ({len(rows)})")
        for row in rows:
            print(f"  {_path(row)}  [{row['domain_group']}]  {row['help']}")
        print(f"\n{ui['hint']}: synapse-hub help {rows[0]['name']}")
        return
    row = rows[0]
    print(_path(row) + " --help")
    print(row["help"])
    if row["aliases"]:
        print(f"{ui['aliases']}: {', '.join(row['aliases'])}")
    if row["examples"]:
        print(f"\n{ui['examples']}")
        for example in row["examples"]:
            print(f"  {example}")


def _start(bundle: Spec, lang: str, machine: bool) -> None:
    catalog = {s["name"]: s for s in bundle["commands"]}
    tracks = []
    for track in bundle["discovery"]["tracks"]:
        steps = [{"name": name, "help": catalog[name]["summary_" + lang],
                  "example": catalog[name]["examples"][index]} for name, index in track["steps"]]
        tracks.append({"id": track["id"], "title": track[lang], "steps": steps})
    if machine:
        print(json.dumps(tracks, indent=2, ensure_ascii=False))
        return
    print(bundle["discovery"][lang]["preview"])
    for i, track in enumerate(tracks, 1):
        print(f"\n{i}. {track['title']}")
        for step in track["steps"]:
            print(f"   {step['example']}")
    print("\nsynapse-hub help verify")


def discover(bundle: Spec, args: Any, lang: str) -> int:
    """Return an exact topic or ranked search results. Never dispatch a command."""
    topic = getattr(args, "topic", None) or []
    search = getattr(args, "search_term", None)
    group = getattr(args, "group_filter", None)
    ui = bundle["discovery"][lang]
    machine = getattr(args, "json_output", False)
    start = getattr(args, "show_start", False)
    invalid = (getattr(args, "show_legacy", False) or len(topic) > 2 or any(not s.strip() for s in topic)
               or (start and (topic or search is not None or group is not None))
               or (search is not None and (topic or not search.strip()))
               or (group is not None and not group.strip()))
    if invalid:
        print("[]" if machine else ui["invalid"])
        return 2
    if start:
        _start(bundle, lang, machine)
        return 0

    scope = topic[0] if len(topic) == 2 else None
    term = topic[-1].strip().lower() if topic else search
    specs = find(bundle, scope, group, term if not topic else None)
    if topic:
        specs = [s for s in specs if term == s["name"] or term in s.get("aliases", [])]
    rows = [dict(name=s["name"], namespace=s["namespace"], domain_group=s["domain_group"],
                 aliases=s.get("aliases", []), help=s["summary_" + lang], examples=s["examples"]) for s in specs]
    if machine:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    elif rows:
        _render(rows, ui, bool(topic))
        if topic:
            print("\n" + ("Node.js" if specs[0]["engine"] == "native-js" else "Python 3.10+"))
    else:
        scope_specs = find(bundle, scope, group)
        print(ui["empty"])
        if group and not scope_specs:
            groups = sorted({s[k] for s in bundle["commands"] for k in ("namespace", "domain_group")})
            print(f"{ui['groups']}: {', '.join(groups)}")
        for name in _hints(scope_specs, term or ""):
            print(f"  synapse-hub help {name}")
    return 2 if topic and not rows else 0

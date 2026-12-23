# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Behavioral contracts for CLI discovery without invoking any target command."""

import json
from types import SimpleNamespace
from typing import Any

import pytest

from tools.core import cli


def lookup(capsys: pytest.CaptureFixture[str], *topic: str, lang: str = "en",
           search: str | None = None, group: str | None = None, machine: bool = False,
           status: int = 0, **options: Any) -> Any:
    parser = cli.build_parser(lang) if options.get("show_legacy") else SimpleNamespace(lang=lang)
    args = SimpleNamespace(_parser=parser, topic=list(topic),
                           search_term=search, group_filter=group, json_output=machine, **options)
    with pytest.raises(SystemExit) as exit_info:
        cli.cmd_help(args)
    assert exit_info.value.code == status
    output = capsys.readouterr()
    if machine:
        assert not output.err
        return json.loads(output.out)
    return output.out + output.err


@pytest.mark.parametrize("query,first", [
    ("  xuat   excel ", "export-excel"), ("XU\u1ea4T EXCEL", "export-excel"),
    ("xua\u0302\u0301t excel", "export-excel"), ("dong bo quy tac", "sync-rules"),
    ("kiem tra moi truong", "doctor"), ("cai dat du an", "setup"),
    ("check project health", "doctor"), ("summarize ci logs", "distill"),
    ("kiem thu chap chon", "flaky"), ("jira", "sync-jira"), ("help", "help"),
])
def test_positive_task_lookup(query: str, first: str) -> None:
    hits = cli.resolve_namespace_commands(search_term=query)
    assert hits and hits[0]["name"] == first
    assert len({s["name"] for s in hits}) == len(hits)


def test_cli_command_details_and_alias(capsys: pytest.CaptureFixture[str]) -> None:
    text = lookup(capsys, "jira")
    assert "synapse-hub lab sync-jira --help" in text
    assert "synapse-hub lab sync-jira test-conn --dry-run" in text
    assert "jira-sync" in text and "Python 3.10+" in text
    assert "synapse-hub core" not in lookup(capsys, "verify")
    assert "synapse-hub lab lab" not in lookup(capsys, "lab")
    assert "synapse-hub lab --list" in lookup(capsys, "lab")
    assert "synapse-hub lab heal stats" in lookup(capsys, "lab", "heal")
    assert "synapse-hub verify --tier fast" in lookup(capsys, "verify")
    assert "synapse-hub help verify" in lookup(capsys, search="verify")


def test_integration_structured_topic(capsys: pytest.CaptureFixture[str]) -> None:
    rows = lookup(capsys, "init-config", machine=True)
    assert [r["name"] for r in rows] == ["init"]
    assert set(rows[0]) == {"name", "aliases", "help", "examples", "namespace", "domain_group"}
    assert rows == lookup(capsys, "init", machine=True)
    assert lookup(capsys, search="verfiy", machine=True) == []
    assert lookup(capsys, "verfiy", machine=True, status=2) == []


def test_negative_never_execute_guessed_commands(capsys: pytest.CaptureFixture[str]) -> None:
    assert "synapse-hub help verify" in lookup(capsys, "verfiy", status=2)
    assert "synapse-hub help verify" in lookup(capsys, search="verfiy")
    assert "synapse-hub help verify" not in lookup(capsys, search="verfiy", group="security")
    assert "synapse-hub help verify" not in lookup(capsys, "admin", "verfiy", status=2)
    assert lookup(capsys, "admin", "heal", machine=True, status=2) == []
    assert lookup(capsys, "lab", "sync-jira", "extra", machine=True, status=2) == []
    assert lookup(capsys, "ver", machine=True, status=2) == []
    assert "synapse-hub help release" not in lookup(capsys, search="zzzzzzzzzzzzzzzzzz")


def test_boundary_blank_request_does_not_dump_catalog(capsys: pytest.CaptureFixture[str]) -> None:
    assert lookup(capsys, search="   ", machine=True, status=2) == []
    assert lookup(capsys, group="", machine=True, status=2) == []
    assert lookup(capsys, "", machine=True, status=2) == []
    assert lookup(capsys, "verify", search="doctor", machine=True, status=2) == []
    assert lookup(capsys, "setup", group="lab", machine=True, status=2) == []


def test_localized_group_filter_and_hints(capsys: pytest.CaptureFixture[str]) -> None:
    text = lookup(capsys, search="xuat excel", lang="vi")
    assert "synapse-hub export-excel" in text and "Xu\u1ea5t" in text
    assert "matched" not in text and "Examples" not in text
    assert "synapse-hub help verify" in lookup(capsys, search="verfiy", lang="vi")
    assert "No matching" not in lookup(capsys, search="zzzzzzzzzz", lang="vi")
    assert "security" in lookup(capsys, group="securty")
    items = lookup(capsys, group="security", machine=True)
    assert items and all(item["domain_group"] == "security" for item in items)
    assert not cli.resolve_namespace_commands(namespace="lab", search_term="xuat excel")


def test_conflicting_help_views_are_rejected(capsys: pytest.CaptureFixture[str]) -> None:
    assert lookup(capsys, show_start=True, show_legacy=True, machine=True, status=2) == []
    assert lookup(capsys, "verify", show_legacy=True, machine=True, status=2) == []
    assert lookup(capsys, search="doctor", show_start=True, machine=True, status=2) == []


def test_exact_alias_precedes_summary_even_for_short_queries() -> None:
    from tools.core.cli_discovery import find

    catalog = {"commands": [
        {"name": "inspect", "summary_en": "verify this"},
        {"name": "verify"},
        {"name": "alternate", "aliases": ["verify"]},
    ]}
    assert [r["name"] for r in find(catalog, search="verify")] == ["verify", "alternate", "inspect"]
    assert len(find(catalog)) == 3


def test_human_output_by_default(capsys: pytest.CaptureFixture[str]) -> None:
    from tools.core.cli_discovery import discover

    assert discover(cli._get_cli_bundle(), SimpleNamespace(topic=["verify"]), "en") == 0
    assert "synapse-hub verify --help" in capsys.readouterr().out


@pytest.mark.parametrize("query", [
    "h\u01b0\u1edbng d\u1eabn qa",
    "t\u01b0 v\u1ea5n ki\u1ec3m th\u1eed",
    "huong dan qa",
    "tong ket tuan",
    "guided qa",
    "weekly qa review",
])
def test_m60g_guided_qa_bilingual_discovery_and_stable_start_tracks(
    query: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    hits = cli.resolve_namespace_commands(search_term=query)
    assert hits and hits[0]["name"] == "qa"
    tracks = lookup(capsys, show_start=True, machine=True)
    assert [t["id"] for t in tracks] == ["automation", "assistant", "manual"]
    assert all(len(t["steps"]) >= 2 for t in tracks)


def test_m93_network_docs_reference_and_zero_dispatch() -> None:
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    for rel in ("docs/CLI_REFERENCE.md", "docs/CLI_REFERENCE.en.md"):
        txt = (root / rel).read_text(encoding="utf-8")
        assert "| `qa` |" in txt
        assert "synapse-hub qa plan tests --changed src/cart.py" in txt
    specs = json.loads((root / "tools" / "core" / "cli_specs.json").read_text(encoding="utf-8"))
    qa_examples = set(next(c for c in specs["commands"] if c["name"] == "qa")["examples"])
    assert "synapse-hub qa network status --json" in qa_examples
    assert "synapse-hub qa network disable --json" in qa_examples
    hits = cli.resolve_namespace_commands(search_term="qa")
    assert any(h["name"] == "qa" for h in hits)

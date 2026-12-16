# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT

import json
from pathlib import Path
from tests.helpers.cli_harness import run_cli_inprocess
import sys



def run(*args, expected=0):
    proc = run_cli_inprocess([sys.executable, "-c", "from benchmarks.qa_eval.blind_comparison import main; raise SystemExit(main())", *map(str, args)], capture_output=True, text=True)
    assert proc.returncode == expected, (proc.stdout, proc.stderr)
    return json.loads(proc.stdout)


def prepare(root, name="run"):
    source = root / "cases.json"
    source.write_text(json.dumps({"rubric": "Prefer the supported conclusion", "cases": [
        {"id": "secret-case-1", "brief": "Judge evidence", "on": "witnessed", "off": "assumed"},
        {"id": "secret-case-2", "brief": "Check scope", "on": "narrow", "off": "broad"},
        {"id": "secret-case-3", "brief": "Missing result", "on": None, "off": "attempt"},
    ]}))
    out = root / name
    run("prepare", source, out, "--seed", "83")
    return out, [json.loads((out / ("reviewer-" + i + ".json")).read_text(encoding="utf-8")) for i in "12"]


def test_positive_blind_pairing_and_negative_order_bias(tmp_path: Path):
    out, forms = prepare(tmp_path)
    _, replay = prepare(tmp_path, "repeat")
    assert forms == replay
    votes = []
    for form in forms:
        assert "secret-case" not in json.dumps(form)
        assert form["rubric"] == "Prefer the supported conclusion"
        assert len(form["items"]) == 2
        for item in form["items"]:
            assert set(item) == {"token", "brief", "A", "B"}
            choice = ("A" if item["A"] == "witnessed" else "B") if item["brief"] == "Judge evidence" else "A"
            votes.append({"token": item["token"], "choice": choice})
    assert len({v["token"] for v in votes}) == 4
    for first in forms[0]["items"]:
        second = next(t for t in forms[1]["items"] if t["brief"] == first["brief"])
        assert (first["A"], first["B"]) == (second["B"], second["A"])
    ballot = tmp_path / "votes.json"
    ballot.write_text(json.dumps(votes))
    score = run("score", out, ballot)
    assert (score["total"], score["on_wins"], score["off_wins"], score["ties"],
            score["order_flips"], score["failed"], score["incomplete"]) == (3, 1, 0, 1, 1, 1, 0)
    assert score["paired"] == 2 and score["p_two_sided"] == 1.0


def test_boundary_missing_and_invalid_cli_ballots(tmp_path: Path):
    out, forms = prepare(tmp_path)
    vote = {"token": forms[0]["items"][0]["token"], "choice": "tie"}
    p = tmp_path / "votes.json"
    p.write_text(json.dumps([vote]))
    result = run("score", out, p)
    assert result["incomplete"] == 2 and result["total"] == 3
    assert result["p_two_sided"] is None
    for invalid in ([vote, vote], [{"token": "wrong", "choice": "A"}], [{**vote, "choice": "on"}]):
        p.write_text(json.dumps(invalid))
        assert run("score", out, p, expected=2)["error"]
    assert run("prepare", tmp_path / "cases.json", out, "--seed", 83, expected=2)["error"]


def test_resilience_fails_closed_on_packet_drift(tmp_path: Path):
    out, _ = prepare(tmp_path)
    (out / "reviewer-1.json").write_text("{}")
    votes = tmp_path / "votes.json"
    votes.write_text("[]")
    assert "changed" in run("score", out, votes, expected=2)["error"]


def test_invalid_input_preserves_destination_and_protocol_is_pinned(tmp_path: Path):
    import pytest
    from benchmarks.qa_eval import blind_comparison as blind
    case = dict(id="one", brief="A question", on="first", off="second")
    source = tmp_path / "input"
    dest = tmp_path / "new"
    for spec in ({}, {"rubric": " ", "cases": [case]}, {"rubric": "r", "cases": []},
                 {"rubric": "r", "cases": [case, case]},
                 *({"rubric": "r", "cases": [{**case, **updates}]}
                   for updates in ({"id": " "}, {"brief": ""}, {"on": 4}))):
        source.write_text(json.dumps(spec))
        with pytest.raises(ValueError):
            blind.prepare(source, dest, 4)
        assert not dest.exists()
    out, forms = prepare(tmp_path)
    private = out / "private.json"
    manifest = json.loads(private.read_text())
    manifest["protocol"] = "obsolete"
    private.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="protocol"):
        blind.score(out, [])
    assert forms[0]["protocol"] == "synapse-blind-paired-v1"


def test_distinct_panel_requires_two_different_presentation_ids(tmp_path: Path):
    from benchmarks.qa_eval import blind_comparison as blind
    import pytest
    out, _ = prepare(tmp_path)
    private = out / "private.json"
    manifest = json.loads(private.read_text())
    trials = manifest["assignments"]["secret-case-1"]["trials"]
    trials.pop(next(iter(trials)))
    private.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="pair"):
        blind.score(out, [])


def test_presentation_cannot_supply_votes_for_two_briefs(tmp_path: Path):
    import pytest
    from benchmarks.qa_eval import blind_comparison as blind
    out, _ = prepare(tmp_path)
    p = out / "private.json"
    manifest = json.loads(p.read_text())
    entries = manifest["assignments"]
    entries["secret-case-2"]["trials"] = entries["secret-case-1"]["trials"]
    p.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="reused"):
        blind.score(out, [])


def test_blind_protocol_counts_only_observed_flips_and_varies_first_position(tmp_path: Path):
    from benchmarks.qa_eval import blind_comparison as blind
    spec = {"rubric": "Check the example", "cases": [{"id": "case", "brief": "Résumé",
                                                      "on": "oui", "off": "non"}]}
    source = tmp_path / "cases.json"
    source.write_text(json.dumps(spec))
    seen = set()
    for seed in range(8):
        folder = tmp_path / str(seed)
        blind.prepare(source, folder, seed)
        packet = (folder / "reviewer-1.json").read_text(encoding="utf-8")
        assert "Résumé" in packet
        seen.add(json.loads(packet)["items"][0]["A"])
        result = blind.score(folder, [])
        assert result["incomplete"] == 1 and result["order_flips"] == 0
    assert seen == {"oui", "non"}
    source.write_text(json.dumps({"cases": spec["cases"], "rubric": spec["rubric"]}))
    blind.prepare(source, tmp_path / "reordered", 0)
    assert (tmp_path / "reordered/private.json").read_bytes() == (tmp_path / "0/private.json").read_bytes()

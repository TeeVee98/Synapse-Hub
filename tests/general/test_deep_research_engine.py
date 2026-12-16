# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Verify offline research expansion, evidence usefulness, and source budgeting."""

from dataclasses import FrozenInstanceError
from datetime import date
import importlib
import json
from pathlib import Path
from tests.helpers.cli_harness import run_cli_inprocess
import sys

import pytest


MODULE = "tools.context.deep_research_engine"
ROOT = Path(__file__).resolve().parents[2]
QUERY = "SQLite WAL checkpoint interval"


@pytest.fixture
def engine():
    assert importlib.util.find_spec(MODULE) is not None, "Offline research module is unavailable"
    return importlib.import_module(MODULE)


def test_deep_research_rubric_and_budget(engine):
    """Positive direct evidence outranks filler, with bounded expansion and cited learning."""
    direct = engine.EvidenceChunk("direct", "https://db.example.edu/wal", "SQLite WAL checkpoint interval defaults to 1000 pages.")
    support = engine.EvidenceChunk("support", "https://db.example.org", "SQLite WAL supports 2 checkpoint modes.")
    filler = engine.EvidenceChunk("filler", "https://research.example.gov", "A look at the SQLite WAL checkpoint interval.")
    unrelated = engine.EvidenceChunk("unrelated", "https://music.example.edu", "A microphone samples audio at 48000 Hz.")
    rubric = engine.UsefulnessRubricFilter()
    assert tuple(rubric.score(QUERY, chunk).usefulness_level for chunk in (direct, support, filler, unrelated)) == (3, 2, 1, 0)
    assert rubric.score(QUERY, direct).rubric_score == 1.0
    assert rubric.score(QUERY, unrelated).rubric_score == 0.0
    assert rubric.score("", direct).usefulness_level == 0

    visited = []

    def search(query):
        visited.append(query)
        return [filler, unrelated, support, direct]

    fence = chr(96) * 3
    payload = f"Analysis\n{fence}json\n" + '{"queries":["WAL limits","WAL metrics","discard",],}' + f"\n{fence}"
    result = engine.DeepResearchTree().research(
        QUERY, search, depth=2, breadth=2, max_context_words=200,
        expand=lambda _query, _learnings: payload,
    )
    assert visited == [QUERY, "WAL limits", "WAL metrics"]
    assert result.visited_queries == tuple(visited)
    assert result.kept_chunks == result.learnings_count == 2
    assert result.words_used == sum(len(item.learning.split()) for item in result.learnings)
    assert result.words_used <= 200
    assert result.learnings[0].citations == (direct.source_url,)
    assert result.learnings[0].learning.endswith(f"[{direct.source_url}]")
    assert result.learnings[0].depth == 1
    assert result.learnings[0].query == QUERY
    for frozen, field in ((direct, "text"), (rubric.score(QUERY, direct), "text"), (result.learnings[0], "query"), (result, "words_used")):
        with pytest.raises(FrozenInstanceError):
            setattr(frozen, field, None)


def test_negative_query_payload_and_opt_in_gateway(engine):
    extract = engine.extract_queries
    assert extract('{"queries": [{"query":"With comma, ] intact"}, {"query":null}, "  valid  ", "VALID",],}') == (
        "With comma, ] intact", "valid",
    )
    assert extract('{"followUpQuestions": ["Related query"]}') == ("Related query",)
    assert extract('["First", "Second"]') == ("First", "Second")
    assert extract("### Follow-ups\n- First path\n2. Second path") == ("First path", "Second path")
    assert extract('{"queries":null}') == ()
    assert extract("broken text with no query rows") == ()

    chunk = engine.EvidenceChunk("id", "https://example.edu", "Related text")
    calls = []
    scorer = lambda query, evidence: calls.append((query, evidence.chunk_id)) or 3
    assert engine.UsefulnessRubricFilter(gateway=scorer).score("other", chunk).usefulness_level == 0
    assert calls == []
    assert engine.UsefulnessRubricFilter(gateway=scorer, allow_gateway=True).score("other", chunk).usefulness_level == 3
    assert calls == [("other", "id")]
    with pytest.raises(ValueError, match="gateway"):
        engine.UsefulnessRubricFilter(allow_gateway=True)
    with pytest.raises(ValueError, match="0 through 3"):
        engine.UsefulnessRubricFilter(gateway=lambda _q, _e: True, allow_gateway=True).score("other", chunk)


def test_source_curator_credibility_recency_and_evidence_density(engine):
    curator = engine.SourceCurator()
    make = engine.EvidenceChunk
    stale = make("stale", "https://research.example.edu", "A verified 1 second rate.", date(2022, 1, 1))
    strong = make("strong", "https://data.example.gov", "The latency is 1 second and 50% of 200 samples.", date(2024, 1, 1))
    weak = make("weak", "https://results.example.edu", "No evidence included.", date(2024, 1, 1))
    unknown = make("unknown", "https://data.example.gov.invalid", "Measures 2 seconds.", date(2026, 1, 1))
    assert tuple(item.chunk_id for item in curator.rank([unknown, weak, stale, strong])) == ("strong", "weak", "stale", "unknown")
    assert curator.credibility_score("https://host.example.org") > curator.credibility_score("http://host.example.com")
    assert curator.credibility_score("https://user@db.example.edu") == 0.0
    assert curator.credibility_score("https://[invalid") == 0.0
    assert curator.credibility_score("file:///report") == 0.0
    assert curator.credibility_score("https://bad host.example.edu") == 0.0


def test_boundary_search_caps_budget_and_deduplication(engine):
    tree = engine.DeepResearchTree()
    calls = []
    search = lambda query: calls.append(query) or ()
    assert tree.research("root", search, depth=0).visited_queries == ()
    assert tree.research("root", search, breadth=0).visited_queries == ()
    assert tree.research("root", search, max_context_words=0).visited_queries == ()
    assert tree.research("  ", search).visited_queries == ()
    assert calls == []
    with pytest.raises(ValueError, match="non-negative"):
        tree.research("root", search, depth=-1)
    with pytest.raises(ValueError, match="queries"):
        tree.research("root", search, expand=lambda _query, _notes: None)
    calls.clear()
    result = tree.research(
        "root", search, depth=100, breadth=100,
        expand=lambda query, _notes: [query.upper(), *(f"{query}-{idx}" for idx in range(8))],
    )
    assert len(result.visited_queries) == 1 + 5 + 25 + 125
    assert len(set(result.visited_queries)) == len(calls)
    assert result.learnings == () and result.words_used == 0
    assert len(tree.research("root", search, depth=2, breadth=2).visited_queries) == 3

    evidence = engine.EvidenceChunk("one", "https://example.com", "SQLite uses 2 modes.")
    oversize = engine.EvidenceChunk("huge", "https://example.edu", "SQLite has 1 mode " + "word " * engine.MAX_CONTEXT_WORDS)
    result = tree.research("SQLite", lambda _: (oversize, evidence), depth=1, max_context_words=10**6)
    assert result.kept_chunks == 1
    assert result.words_used == 5
    assert not tree.research("SQLite", lambda _: (evidence,), depth=1, max_context_words=4).learnings
    assert tree.research("SQLite", lambda _: (evidence,), depth=1, max_context_words=5).words_used == 5


def test_cli_json_offline_research_and_invalid_null_chunk():
    args = [sys.executable, "-m", MODULE, "--json"]
    payload = {
        "query": QUERY, "depth": 1, "max_context_words": 30,
        "chunks": [{"chunk_id": "db", "source_url": "https://example.edu/db", "text": "SQLite WAL checkpoint interval defaults to 1000 pages."}],
    }
    completed = run_cli_inprocess(args, cwd=ROOT, input=json.dumps(payload), capture_output=True, text=True, check=False)
    assert completed.returncode == 0, completed.stderr
    output = json.loads(completed.stdout)
    assert output["learnings_count"] == 1
    assert output["learnings"][0]["citations"] == ["https://example.edu/db"]
    invalid = run_cli_inprocess(args, cwd=ROOT, input=json.dumps(payload | {"chunks": [None]}), capture_output=True, text=True, check=False)
    assert invalid.returncode == 2
    assert json.loads(invalid.stdout)["error"]


def test_negative_curator_rejects_bad_scheme_or_missing_host_and_scores_transport(engine):
    score = engine.SourceCurator.credibility_score
    assert score("ftp://archive.example.edu/report") == 0.0
    assert score("https:///missing-host") == 0.0
    assert score("https://source.example.org/reference") == 0.75
    assert score("https://example.com/reference") == 0.55
    assert score("http://source.example.org/reference") == 0.35
    assert score("http://source.example.gov/reference") == 0.35


def test_positive_governed_research_tracks_primary_authority_and_raw_quotes(engine):
    """Positive: broad complexity routing, slow-model cap, primary-source ranking, raw quotes, high-stakes check."""
    broad_query = "Compare PostgreSQL vs SQLite WAL architecture, throughput benchmarks, and replication tradeoffs"
    broad_tracks = engine.plan_research_tracks(broad_query, complexity="broad", step_budget=10)
    assert 3 <= len(broad_tracks) <= 5
    assert len({t.track_id for t in broad_tracks}) == len(broad_tracks)
    assert len({t.source_scope for t in broad_tracks}) == len(broad_tracks)
    assert all(8 <= t.step_budget <= 12 for t in broad_tracks)

    capped_tracks = engine.plan_research_tracks(
        broad_query, complexity="broad", slow_or_high_thinking=True, step_budget=10,
    )
    assert 2 <= len(capped_tracks) <= 3

    curator = engine.SourceCurator()
    assert curator.classify_source_tier("https://www.nist.gov/specs/wal") == "primary_official"
    assert curator.classify_source_tier("https://docs.python.org/3/library/sqlite3.html") == "primary_official"
    assert curator.classify_source_tier("https://papers.example.com/sqlite-wal.pdf") == "primary_pdf"
    assert curator.classify_source_tier("https://blog.example.com/wal-summary") == "secondary_summary"
    assert curator.classify_source_tier("ftp://bad.example.com/file.pdf") == "unverified"
    assert curator.classify_source_tier("https://user@docs.example.gov/spec") == "unverified"

    assert curator.primary_authority_score("https://www.nist.gov/specs/wal") > curator.primary_authority_score(
        "https://blog.example.com/wal-summary"
    )
    assert curator.primary_authority_score("https://papers.example.com/sqlite-wal.pdf") > curator.primary_authority_score(
        "https://blog.example.com/wal-summary"
    )
    assert curator.primary_authority_score("ftp://bad.example.com/spec") == 0.0

    # Legacy credibility_score contract remains untouched
    assert curator.credibility_score("https://blog.example.com/wal-summary") == 0.55

    secondary = engine.EvidenceChunk(
        "sec-1",
        "https://blog.example.com/wal-summary",
        "PostgreSQL and SQLite WAL architecture benchmarks show 1200 writes per second.",
        date(2025, 1, 1),
    )
    primary_pdf = engine.EvidenceChunk(
        "pdf-1",
        "https://archive.example.com/reports/wal-study.pdf",
        "PostgreSQL vs SQLite WAL architecture measured 4500 writes per second under fsync.",
        date(2024, 6, 1),
        raw_quote="measured 4500 writes per second under fsync",
    )
    official = engine.EvidenceChunk(
        "gov-1",
        "https://docs.sqlite.org/wal.html",
        "SQLite WAL architecture supports 1000 page automatic checkpoints and concurrent readers.",
        date(2024, 1, 1),
    )

    result = engine.DeepResearchTree().research_governed(
        broad_query,
        lambda _q: (secondary, primary_pdf, official),
        complexity="broad",
        slow_or_high_thinking=True,
        step_budget=9,
        high_stakes=True,
    )
    assert isinstance(result, engine.DeepResearchResultDTO)
    assert result.model_capped is True
    assert 2 <= len(result.track_outcomes) <= 3
    assert result.learnings_count >= 2
    assert result.learnings[0].source_tier in ("primary_official", "primary_pdf")
    assert any(item.raw_quote == "measured 4500 writes per second under fsync" for item in result.learnings)
    assert all(item.raw_quote for item in result.learnings)
    assert result.high_stakes_verified is True
    assert result.followup_passes_used <= 1

    with pytest.raises(FrozenInstanceError):
        setattr(broad_tracks[0], "step_budget", 99)
    with pytest.raises(FrozenInstanceError):
        setattr(result.track_outcomes[0], "status", "failed")


def test_negative_governed_step_budget_exhaustion_straggler_and_invalid_bounds(engine):
    """Negative: invalid step budgets raise ValueError; exhausted tracks emit partial findings + gaps; stragglers cancel."""
    with pytest.raises(ValueError, match="8 and 12"):
        engine.plan_research_tracks("SQLite WAL", step_budget=7)
    with pytest.raises(ValueError, match="8 and 12"):
        engine.plan_research_tracks("SQLite WAL", step_budget=13)
    with pytest.raises(ValueError, match="8 and 12"):
        engine.plan_research_tracks("SQLite WAL", step_budget=True)

    tree = engine.DeepResearchTree()
    with pytest.raises(ValueError, match="8 and 12"):
        tree.research_governed("SQLite WAL", lambda _q: (), step_budget=5)

    step_counter = {"count": 0}

    def noisy_search(q: str):
        step_counter["count"] += 1
        if "known limitations" in q.casefold() or "alternatives" in q.casefold():
            raise TimeoutError("Simulated straggler stall")
        return (
            engine.EvidenceChunk(
                f"c-{step_counter['count']}",
                "https://docs.example.gov/wal",
                f"SQLite WAL architecture benchmark {q} defaults to {step_counter['count']}00 pages.",
            ),
        )

    def endless_expand(q: str, _learnings):
        return [f"{q} deep-step-{idx}" for idx in range(1, 20)]

    result = tree.research_governed(
        "Compare SQLite WAL architecture, benchmarks, and tradeoffs",
        noisy_search,
        complexity="broad",
        step_budget=8,
        allow_followup=True,
        expand=endless_expand,
    )
    statuses = {outcome.status for outcome in result.track_outcomes}
    assert "partial_budget_exhausted" in statuses
    assert "cancelled_straggler" in statuses
    assert all(outcome.steps_used <= 8 for outcome in result.track_outcomes)
    assert result.learnings_count >= 1
    assert len(result.remaining_gaps) >= 1
    assert result.followup_passes_used == 1

    # High-stakes without any primary source cannot claim high_stakes_verified
    secondary_only = engine.EvidenceChunk(
        "blog-only",
        "https://blog.example.com/post",
        "SQLite WAL defaults to 1000 pages according to a blog post.",
    )
    unverified_hs = tree.research_governed(
        "SQLite WAL",
        lambda _q: (secondary_only,),
        complexity="narrow",
        step_budget=8,
        allow_followup=False,
        high_stakes=True,
    )
    assert unverified_hs.high_stakes_verified is False
    assert unverified_hs.followup_passes_used == 0
    assert any("primary" in gap.casefold() for gap in unverified_hs.remaining_gaps)


def test_boundary_governed_narrow_vs_broad_empty_query_and_single_followup_cap(engine):
    """Boundary: empty query, narrow <=2 tracks, exact min/max step bounds 8 and 12, and followup <= 1."""
    default_dto = engine.DeepResearchResultDTO((), (), 0, 0)
    assert default_dto.high_stakes_verified is False
    assert default_dto.model_capped is False

    assert engine.plan_research_tracks("   ", step_budget=8) == ()
    short_narrow = engine.plan_research_tracks("SQLite WAL default", complexity="narrow", step_budget=8)
    assert len(short_narrow) == 1
    assert all(t.step_budget == 8 for t in short_narrow)

    longer_narrow = engine.plan_research_tracks("SQLite WAL checkpoint page threshold", complexity="narrow", step_budget=8)
    assert len(longer_narrow) == 2

    auto_narrow = engine.plan_research_tracks("SQLite WAL", step_budget=12)
    assert len(auto_narrow) == 1
    assert all(t.step_budget == 12 for t in auto_narrow)

    auto_broad_words = engine.plan_research_tracks("one two three four five six seven eight", step_budget=10)
    assert len(auto_broad_words) >= 4
    auto_broad_comma = engine.plan_research_tracks("SQLite, Postgres", step_budget=10)
    assert len(auto_broad_comma) >= 4

    auto_broad = engine.plan_research_tracks(
        "Comprehensive comparison of distributed consensus tradeoffs and benchmarks",
        step_budget=10,
    )
    assert 4 <= len(auto_broad) <= 5

    tree = engine.DeepResearchTree()
    empty_res = tree.research_governed("   ", lambda _q: (), step_budget=8)
    assert empty_res.visited_queries == ()
    assert empty_res.track_outcomes == ()
    assert empty_res.followup_passes_used == 0

    # Even with repeated empty results across all tracks, follow-up never exceeds 1
    no_hit = tree.research_governed(
        "Compare consensus protocols and replication tradeoffs",
        lambda _q: (),
        complexity="broad",
        step_budget=8,
        allow_followup=True,
    )
    assert no_hit.followup_passes_used <= 1
    assert len(no_hit.remaining_gaps) >= 1


def test_cli_json_governed_research_mode():
    """CLI contract: governed mode emits track_outcomes, remaining_gaps, followup_passes_used, and validates bounds."""
    args = [sys.executable, "-m", MODULE, "--json"]
    payload = {
        "query": "Compare SQLite WAL architecture, benchmarks, and tradeoffs",
        "governed": True,
        "complexity": "broad",
        "slow_or_high_thinking": True,
        "step_budget": 9,
        "high_stakes": True,
        "chunks": [
            {
                "chunk_id": "official-1",
                "source_url": "https://docs.sqlite.org/wal.html",
                "text": "SQLite WAL architecture benchmarks support 1000 page checkpoints and tradeoffs.",
            }
        ],
    }
    completed = run_cli_inprocess(args, cwd=ROOT, input=json.dumps(payload), capture_output=True, text=True, check=False)
    assert completed.returncode == 0, completed.stderr
    output = json.loads(completed.stdout)
    assert output["model_capped"] is True
    assert 2 <= len(output["track_outcomes"]) <= 3
    assert output["high_stakes_verified"] is True
    assert output["followup_passes_used"] <= 1
    assert output["learnings_count"] >= 1

    bad_budget = run_cli_inprocess(
        args,
        cwd=ROOT,
        input=json.dumps(payload | {"step_budget": 20}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_budget.returncode == 2
    assert "error" in json.loads(bad_budget.stdout)

# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Traverse offline research queries and collect bounded, cited evidence."""

from __future__ import annotations

import argparse
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import date
import json
import re
import sys
from typing import Literal, Any
from urllib.parse import urlsplit


MAX_CONTEXT_WORDS = 25000
MAX_DEPTH = 4
MAX_BREADTH = 5
MAX_QUERY_PAYLOAD_CHARS = 32768
MIN_TRACK_STEPS = 8
MAX_TRACK_STEPS = 12
UsefulnessLevel = Literal[0, 1, 2, 3]
SourceTier = Literal["primary_official", "primary_pdf", "secondary_summary", "unverified"]
ComplexityTier = Literal["narrow", "broad"]
TrackStatus = Literal["completed", "partial_budget_exhausted", "cancelled_straggler", "failed"]


@dataclass(frozen=True)
class EvidenceChunk:
    chunk_id: str
    source_url: str
    text: str
    published_at: date | None = None
    source_tier: SourceTier | None = None
    raw_quote: str = ""


@dataclass(frozen=True)
class ScoredEvidenceChunkDTO:
    chunk_id: str
    source_url: str
    text: str
    usefulness_level: UsefulnessLevel
    rubric_score: float
    credibility_score: float


@dataclass(frozen=True)
class ResearchLearningDTO:
    depth: int
    query: str
    learning: str
    citations: tuple[str, ...]
    usefulness_level: UsefulnessLevel
    source_tier: SourceTier = "unverified"
    raw_quote: str = ""
    track_id: str = ""


@dataclass(frozen=True)
class ResearchTrackSpecDTO:
    track_id: str
    sub_question: str
    source_scope: str
    step_budget: int


@dataclass(frozen=True)
class ResearchTrackOutcomeDTO:
    track_id: str
    sub_question: str
    status: TrackStatus
    steps_used: int
    step_budget: int
    findings_count: int
    remaining_gaps: tuple[str, ...] = ()


@dataclass(frozen=True)
class DeepResearchResultDTO:
    visited_queries: tuple[str, ...]
    learnings: tuple[ResearchLearningDTO, ...]
    kept_chunks: int
    words_used: int
    track_outcomes: tuple[ResearchTrackOutcomeDTO, ...] = ()
    remaining_gaps: tuple[str, ...] = ()
    followup_passes_used: int = 0
    high_stakes_verified: bool = False
    model_capped: bool = False

    @property
    def learnings_count(self) -> int:
        return len(self.learnings)


_WORD = re.compile(r"[^\W_]+")
_FACT = re.compile(
    r"\b(?:\d+(?:[.,]\d+)?|defaults? to|requires?|supports?|measured|observed|increased|decreased)\b",
    re.IGNORECASE,
)
_STOPWORDS = {"a", "an", "at", "for", "how", "in", "is", "of", "on", "the", "to", "what", "when", "which", "with"}
_FENCED_QUERY_BLOCK = re.compile(r"\x60{3}(?:json)?[ \t]*\r?\n(.*?)\x60{3}", re.IGNORECASE | re.DOTALL)
_JSON_STRING_OR_COMMA = re.compile(r'"(?:[^"\\]|\\.)*"|,(?=\s*[}\]])')
_QUERY_LIST_ITEM = re.compile(r"^[ \t]*(?:[-*]|\d+\.)[ \t]+(.+)$", re.MULTILINE)
_DEFAULT_FACETS = ("evidence", "limitations", "implementation", "measurements", "tradeoffs")
_BROAD_CUES = frozenset({
    "compare", "comparison", "vs", "versus", "architecture", "tradeoff", "tradeoffs",
    "survey", "overview", "ecosystem", "benchmark", "benchmarks", "comprehensive",
    "upgrade", "migration", "replication", "consensus", "distributed",
})
_TRACK_TEMPLATES: tuple[tuple[str, str], ...] = (
    ("primary_official_docs", "official documentation and specification"),
    ("specifications_and_pdfs", "formal RFCs and PDF measurements"),
    ("benchmarks_and_measurements", "empirical benchmarks and metrics"),
    ("limitations_and_edge_cases", "known limitations and failure modes"),
    ("tradeoffs_and_alternatives", "architectural tradeoffs and alternatives"),
)
_OFFICIAL_HOSTS = ("rfc-editor.org", "ietf.org", "w3.org", "iso.org", "nist.gov", "arxiv.org")
_OFFICIAL_HOST_PREFIXES = ("docs.", "developer.", "spec.", "standards.")
_OFFICIAL_PATH_MARKERS = ("/rfc/", "/spec/", "/specs/", "/docs/", "/standard/")
_QUOTED_SEGMENT = re.compile(r'"([^"]{12,240})"')


def _validate_step_budget(step_budget: int) -> int:
    if type(step_budget) is not int or not (MIN_TRACK_STEPS <= step_budget <= MAX_TRACK_STEPS):
        raise ValueError(f"step_budget must be an integer between {MIN_TRACK_STEPS} and {MAX_TRACK_STEPS}")
    return step_budget


def _infer_complexity(query: str) -> ComplexityTier:
    words = _WORD.findall(query.casefold())
    if len(words) >= 8 or "," in query or ";" in query:
        return "broad"
    if set(words) & _BROAD_CUES:
        return "broad"
    return "narrow"


def plan_research_tracks(
    query: str,
    *,
    complexity: ComplexityTier | None = None,
    slow_or_high_thinking: bool = False,
    step_budget: int = 10,
) -> tuple[ResearchTrackSpecDTO, ...]:
    """Decompose query into <=2 tracks (narrow), 3..5 tracks (broad), or 2..3 tracks on high-thinking models."""
    validated_budget = _validate_step_budget(step_budget)
    normalized = " ".join(query.split())
    if not normalized:
        return ()
    if complexity is not None and complexity not in ("narrow", "broad"):
        raise ValueError("complexity must be 'narrow' or 'broad'")
    tier: ComplexityTier = complexity or _infer_complexity(normalized)
    if tier == "narrow":
        target_count = 1 if len(normalized.split()) <= 3 else 2
    else:
        target_count = 3 if slow_or_high_thinking else 4
        if not slow_or_high_thinking and len(normalized.split()) >= 10:
            target_count = 5
    specs: list[ResearchTrackSpecDTO] = []
    for idx in range(target_count):
        scope, facet_desc = _TRACK_TEMPLATES[idx]
        sub_q = normalized if (tier == "narrow" and idx == 0) else f"{normalized} {facet_desc}"
        specs.append(ResearchTrackSpecDTO(f"T{idx + 1}", sub_q, scope, validated_budget))
    return tuple(specs)


def _extract_raw_quote(text: str, explicit_quote: str = "") -> str:
    cleaned_explicit = " ".join(explicit_quote.split())
    if cleaned_explicit:
        return cleaned_explicit[:240]
    cleaned = " ".join(text.split())
    if not cleaned:
        return ""
    quoted = _QUOTED_SEGMENT.search(cleaned)
    if quoted:
        return quoted.group(1).strip()
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    for sentence in sentences:
        if _FACT.search(sentence):
            return sentence[:240]
    return cleaned[:240]


def classify_source_tier(url: str, *, text: str = "") -> SourceTier:
    """Classify source URL/content into primary_official, primary_pdf, secondary_summary, or unverified."""
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
    except ValueError:
        return "unverified"
    if parsed.scheme not in {"https", "http"} or not host or parsed.username is not None:
        return "unverified"
    if any(ch.isspace() for ch in url):
        return "unverified"
    host_cf = host.rstrip(".").casefold()
    path_cf = (parsed.path or "").casefold()
    if path_cf.endswith(".pdf"):
        return "primary_pdf"
    if parsed.scheme == "https" and (
        host_cf.endswith((".gov", ".edu", ".ac.uk", ".int", ".mil"))
        or any(host_cf == h or host_cf.endswith(f".{h}") for h in _OFFICIAL_HOSTS)
        or host_cf.startswith(_OFFICIAL_HOST_PREFIXES)
        or any(marker in path_cf for marker in _OFFICIAL_PATH_MARKERS)
    ):
        return "primary_official"
    if text and "official specification" in text.casefold() and parsed.scheme == "https":
        return "primary_official"
    return "secondary_summary"


def primary_authority_score(
    url: str,
    *,
    text: str = "",
    source_tier: SourceTier | None = None,
) -> float:
    """Rank primary official docs and PDFs ahead of secondary snippets without altering legacy credibility_score."""
    tier = source_tier or classify_source_tier(url, text=text)
    if tier == "unverified":
        return 0.0
    base_scores: dict[SourceTier, float] = {
        "primary_official": 0.94,
        "primary_pdf": 0.88,
        "secondary_summary": 0.45,
        "unverified": 0.0,
    }
    density_bonus = min(0.05, _evidence_density(text) * 0.1) if text else 0.0
    quote_bonus = 0.01 if ('"' in text) else 0.0
    return round(min(1.0, base_scores[tier] + density_bonus + quote_bonus), 4)


def _distinct_queries(values: Iterable[object]) -> tuple[str, ...]:
    queries: dict[str, str] = {}
    for item in values:
        candidate = item.get("query") if isinstance(item, dict) else item
        if isinstance(candidate, str):
            query = " ".join(candidate.split())
            if query:
                queries.setdefault(query.casefold(), query)
    return tuple(queries.values())


def extract_queries(payload: str) -> tuple[str, ...]:
    """Read JSON query lists or Markdown bullets, repairing JSON trailing commas."""
    text = payload[:MAX_QUERY_PAYLOAD_CHARS].strip()
    for block in (*_FENCED_QUERY_BLOCK.findall(text), text):
        start = re.search(r"[\[{]", block)
        if start is None:
            continue
        candidate = _JSON_STRING_OR_COMMA.sub(lambda match: "" if match[0] == "," else match[0], block[start.start():])
        try:
            decoded, _ = json.JSONDecoder().raw_decode(candidate)
        except (ValueError, RecursionError):
            continue
        if isinstance(decoded, dict):
            decoded = decoded.get("queries", decoded.get("followUpQuestions"))
        if isinstance(decoded, list):
            return _distinct_queries(decoded)
    return _distinct_queries(_QUERY_LIST_ITEM.findall(text))


def _evidence_density(text: str) -> float:
    return len(_FACT.findall(text)) / max(1, len(text.split()))


class SourceCurator:
    """Rank web source metadata by credibility, publication date, and evidence density."""

    @staticmethod
    def credibility_score(url: str) -> float:
        try:
            parsed = urlsplit(url)
            host = parsed.hostname or ""
        except ValueError:
            return 0.0
        if parsed.scheme not in {"https", "http"} or not host or parsed.username is not None:
            return 0.0
        if any(character.isspace() for character in url):
            return 0.0
        host = host.rstrip(".").casefold()
        if parsed.scheme == "https" and host.endswith((".gov", ".edu", ".ac.uk")):
            return 1.0
        if parsed.scheme == "https" and host.endswith(".org"):
            return 0.75
        return 0.55 if parsed.scheme == "https" else 0.35

    @staticmethod
    def classify_source_tier(url: str, *, text: str = "") -> SourceTier:
        return classify_source_tier(url, text=text)

    @staticmethod
    def primary_authority_score(
        url: str,
        *,
        text: str = "",
        source_tier: SourceTier | None = None,
    ) -> float:
        return primary_authority_score(url, text=text, source_tier=source_tier)

    def rank(self, chunks: Sequence[EvidenceChunk]) -> tuple[EvidenceChunk, ...]:
        return tuple(sorted(
            chunks,
            key=lambda chunk: (
                -self.credibility_score(chunk.source_url),
                -(chunk.published_at or date.min).toordinal(),
                -_evidence_density(chunk.text),
                chunk.source_url,
                chunk.chunk_id,
            ),
        ))

    def rank_primary_first(self, chunks: Sequence[EvidenceChunk]) -> tuple[EvidenceChunk, ...]:
        return tuple(sorted(
            chunks,
            key=lambda chunk: (
                -self.primary_authority_score(chunk.source_url, text=chunk.text, source_tier=chunk.source_tier),
                -self.credibility_score(chunk.source_url),
                -(chunk.published_at or date.min).toordinal(),
                -_evidence_density(chunk.text),
                chunk.source_url,
                chunk.chunk_id,
            ),
        ))


UsefulnessGateway = Callable[[str, EvidenceChunk], UsefulnessLevel]


class UsefulnessRubricFilter:
    """Grade chunks from unrelated material to direct factual answers."""

    def __init__(self, *, gateway: UsefulnessGateway | None = None, allow_gateway: bool = False):
        if allow_gateway and gateway is None:
            raise ValueError("An enabled gateway requires a scorer")
        self.gateway = gateway if allow_gateway else None

    @staticmethod
    def _offline_level(query: str, text: str) -> UsefulnessLevel:
        query_terms = set(_WORD.findall(query.casefold())) - _STOPWORDS
        evidence_terms = set(_WORD.findall(text.casefold()))
        shared = query_terms & evidence_terms
        if not shared:
            return 0
        if not _FACT.search(text):
            return 1
        return 3 if len(shared) / len(query_terms) >= 0.8 else 2

    def score(self, query: str, chunk: EvidenceChunk) -> ScoredEvidenceChunkDTO:
        level = self._offline_level(query, chunk.text) if self.gateway is None else self.gateway(query, chunk)
        if type(level) is not int or level not in (0, 1, 2, 3):
            raise ValueError("Usefulness must be an integer from 0 through 3")
        return ScoredEvidenceChunkDTO(
            chunk.chunk_id, chunk.source_url, chunk.text, level, level / 3,
            SourceCurator.credibility_score(chunk.source_url),
        )


Search = Callable[[str], Sequence[EvidenceChunk]]
Expand = Callable[[str, tuple[ResearchLearningDTO, ...]], Sequence[str] | str]


def _follow_ups(query: str, learnings: tuple[ResearchLearningDTO, ...], expand: Expand | None) -> tuple[str, ...]:
    if expand is None:
        words = set(query.casefold().split())
        return tuple(f"{query} {facet}" for facet in _DEFAULT_FACETS if facet not in words)
    supplied = expand(query, learnings)
    if isinstance(supplied, str):
        return extract_queries(supplied)
    if not isinstance(supplied, Sequence):
        raise ValueError("Expansion must return queries or a text payload")
    return _distinct_queries(supplied)


class DeepResearchTree:
    """Expand queries by level with a global budget and duplicate detection."""

    def __init__(self, rubric: UsefulnessRubricFilter | None = None, curator: SourceCurator | None = None):
        self.rubric = rubric or UsefulnessRubricFilter()
        self.curator = curator or SourceCurator()

    def research(
        self, query: str, search: Search, *, expand: Expand | None = None,
        depth: int = 2, breadth: int = 3, max_context_words: int = MAX_CONTEXT_WORDS,
    ) -> DeepResearchResultDTO:
        if min(depth, breadth, max_context_words) < 0:
            raise ValueError("Depth, breadth, and context limit must be non-negative")
        query = " ".join(query.split())
        if not query or not min(depth, breadth, max_context_words):
            return DeepResearchResultDTO((), (), 0, 0)
        depth = min(depth, MAX_DEPTH)
        breadth = min(breadth, MAX_BREADTH)
        budget = min(max_context_words, MAX_CONTEXT_WORDS)
        pending = deque([(query, 1)])
        scheduled = {query.casefold()}
        visited = []
        kept_ids: set[str] = set()
        learnings = []
        words_used = 0

        while pending and words_used < budget:
            current, level = pending.popleft()
            visited.append(current)
            ranked = self.curator.rank(search(current))
            scored = sorted(
                (self.rubric.score(current, chunk) for chunk in ranked),
                key=lambda chunk: -chunk.usefulness_level,
            )
            for chunk in scored:
                if chunk.usefulness_level < 2 or not chunk.credibility_score or chunk.chunk_id in kept_ids:
                    continue
                note = f"{chunk.text.strip()} [{chunk.source_url}]"
                words = len(note.split())
                if words_used + words > budget:
                    continue
                learnings.append(ResearchLearningDTO(level, current, note, (chunk.source_url,), chunk.usefulness_level))
                kept_ids.add(chunk.chunk_id)
                words_used += words

            if level < depth and words_used < budget:
                next_queries = (
                    candidate for candidate in _follow_ups(current, tuple(learnings), expand)
                    if candidate.casefold() not in scheduled
                )
                for child in tuple(next_queries)[:breadth]:
                    scheduled.add(child.casefold())
                    pending.append((child, level + 1))

        return DeepResearchResultDTO(tuple(visited), tuple(learnings), len(kept_ids), words_used)

    def _collect_governed_chunks(
        self,
        current_query: str,
        raw_chunks: Sequence[EvidenceChunk],
        *,
        level: int,
        track_id: str,
        kept_ids: set[str],
        learnings: list[ResearchLearningDTO],
        words_used: int,
        budget: int,
    ) -> tuple[int, int]:
        ranked = self.curator.rank_primary_first(raw_chunks)
        chunk_by_id = {c.chunk_id: c for c in ranked}
        scored = sorted(
            (self.rubric.score(current_query, chunk) for chunk in ranked),
            key=lambda item: (
                -self.curator.primary_authority_score(
                    item.source_url,
                    text=item.text,
                    source_tier=chunk_by_id[item.chunk_id].source_tier,
                ),
                -item.usefulness_level,
            ),
        )
        added = 0
        for item in scored:
            if item.usefulness_level < 2 or not item.credibility_score or item.chunk_id in kept_ids:
                continue
            note = f"{item.text.strip()} [{item.source_url}]"
            word_count = len(note.split())
            if words_used + word_count > budget:
                continue
            orig = chunk_by_id[item.chunk_id]
            tier = orig.source_tier or self.curator.classify_source_tier(item.source_url, text=item.text)
            quote = _extract_raw_quote(item.text, orig.raw_quote)
            learnings.append(
                ResearchLearningDTO(
                    level, current_query, note, (item.source_url,), item.usefulness_level,
                    source_tier=tier, raw_quote=quote, track_id=track_id,
                )
            )
            kept_ids.add(item.chunk_id)
            words_used += word_count
            added += 1
        return added, words_used

    def _execute_track(
        self,
        track: ResearchTrackSpecDTO,
        search: Search,
        *,
        expand: Expand | None,
        visited: list[str],
        kept_ids: set[str],
        learnings: list[ResearchLearningDTO],
        words_used: int,
        budget: int,
        straggler_checker: Callable[[ResearchTrackSpecDTO, int], bool] | None,
        majority_done: bool,
    ) -> tuple[ResearchTrackOutcomeDTO, int]:
        pending = deque([track.sub_question])
        scheduled = {track.sub_question.casefold()}
        steps_used = 0
        findings = 0
        track_gaps: list[str] = []
        status: TrackStatus = "completed"

        while pending and steps_used < track.step_budget and words_used < budget:
            if straggler_checker is not None and majority_done and straggler_checker(track, steps_used):
                status = "cancelled_straggler"
                track_gaps.append(f"Track {track.track_id} cancelled as straggler for: {track.sub_question}")
                break
            current = pending.popleft()
            visited.append(current)
            steps_used += 1
            try:
                raw_chunks = search(current)
            except TimeoutError:
                status = "cancelled_straggler"
                track_gaps.append(f"Track {track.track_id} cancelled as straggler (timeout) for: {track.sub_question}")
                break
            except (OSError, RuntimeError) as exc:
                status = "failed"
                track_gaps.append(f"Track {track.track_id} failed ({exc}) for: {track.sub_question}")
                break
            added, words_used = self._collect_governed_chunks(
                current, raw_chunks, level=1, track_id=track.track_id,
                kept_ids=kept_ids, learnings=learnings, words_used=words_used, budget=budget,
            )
            findings += added
            if expand is not None and steps_used < track.step_budget and words_used < budget:
                candidates = _follow_ups(current, tuple(learnings), expand)
                for child in candidates:
                    if child.casefold() not in scheduled:
                        scheduled.add(child.casefold())
                        pending.append(child)

        if status == "completed" and (pending or findings == 0):
            if pending and steps_used >= track.step_budget:
                status = "partial_budget_exhausted"
                track_gaps.append(
                    f"Track {track.track_id} exhausted {track.step_budget} steps with unvisited leads for: {track.sub_question}"
                )
            elif findings == 0:
                track_gaps.append(f"Track {track.track_id} found no verified evidence for: {track.sub_question}")

        outcome = ResearchTrackOutcomeDTO(
            track_id=track.track_id,
            sub_question=track.sub_question,
            status=status,
            steps_used=steps_used,
            step_budget=track.step_budget,
            findings_count=findings,
            remaining_gaps=tuple(track_gaps),
        )
        return outcome, words_used

    def research_governed(
        self,
        query: str,
        search: Search,
        *,
        complexity: ComplexityTier | None = None,
        slow_or_high_thinking: bool = False,
        step_budget: int = 10,
        allow_followup: bool = True,
        high_stakes: bool = False,
        max_context_words: int = MAX_CONTEXT_WORDS,
        expand: Expand | None = None,
        straggler_checker: Callable[[ResearchTrackSpecDTO, int], bool] | None = None,
    ) -> DeepResearchResultDTO:
        """Execute bounded parallel-style tracks (8..12 steps), cancel stragglers, and permit <=1 gap-closure follow-up."""
        validated_budget = _validate_step_budget(step_budget)
        if max_context_words < 0:
            raise ValueError("max_context_words must be non-negative")
        normalized = " ".join(query.split())
        if not normalized or max_context_words == 0:
            return DeepResearchResultDTO((), (), 0, 0)

        tracks = plan_research_tracks(
            normalized,
            complexity=complexity,
            slow_or_high_thinking=slow_or_high_thinking,
            step_budget=validated_budget,
        )
        effective_complexity = complexity or _infer_complexity(normalized)
        model_capped = bool(slow_or_high_thinking and effective_complexity == "broad")
        budget = min(max_context_words, MAX_CONTEXT_WORDS)

        visited: list[str] = []
        kept_ids: set[str] = set()
        learnings: list[ResearchLearningDTO] = []
        outcomes: list[ResearchTrackOutcomeDTO] = []
        gaps: list[str] = []
        words_used = 0
        completed_tracks = 0

        for track in tracks:
            majority_done = completed_tracks > (len(tracks) // 2)
            outcome, words_used = self._execute_track(
                track, search, expand=expand, visited=visited, kept_ids=kept_ids,
                learnings=learnings, words_used=words_used, budget=budget,
                straggler_checker=straggler_checker, majority_done=majority_done,
            )
            outcomes.append(outcome)
            if outcome.status == "completed":
                completed_tracks += 1
            gaps.extend(outcome.remaining_gaps)

        followup_passes_used = 0
        if allow_followup and gaps and words_used < budget:
            followup_passes_used = 1
            followup_query = f"{normalized} verify unresolved gaps"
            visited.append(followup_query)
            try:
                followup_chunks = search(followup_query)
            except (TimeoutError, OSError, RuntimeError):
                followup_chunks = ()
            _, words_used = self._collect_governed_chunks(
                followup_query, followup_chunks, level=2, track_id="FOLLOWUP-1",
                kept_ids=kept_ids, learnings=learnings, words_used=words_used, budget=budget,
            )

        has_primary = any(item.source_tier in ("primary_official", "primary_pdf") for item in learnings)
        high_stakes_verified = bool(high_stakes and has_primary)
        if high_stakes and not has_primary:
            gaps.append("High-stakes verification requires at least one primary official or PDF source")

        ordered_learnings = tuple(sorted(
            learnings,
            key=lambda item: (
                -self.curator.primary_authority_score(
                    item.citations[0] if item.citations else "",
                    text=item.learning,
                    source_tier=item.source_tier,
                ),
                -item.usefulness_level,
                item.track_id,
            ),
        ))
        return DeepResearchResultDTO(
            visited_queries=tuple(visited),
            learnings=ordered_learnings,
            kept_chunks=len(kept_ids),
            words_used=words_used,
            track_outcomes=tuple(outcomes),
            remaining_gaps=tuple(dict.fromkeys(gaps)),
            followup_passes_used=followup_passes_used,
            high_stakes_verified=high_stakes_verified,
            model_capped=model_capped,
        )


def research_governed(
    query: str,
    search: Search,
    *,
    complexity: ComplexityTier | None = None,
    slow_or_high_thinking: bool = False,
    step_budget: int = 10,
    allow_followup: bool = True,
    high_stakes: bool = False,
    max_context_words: int = MAX_CONTEXT_WORDS,
) -> DeepResearchResultDTO:
    """Module-level convenience wrapper executing governed multi-track research."""
    return DeepResearchTree().research_governed(
        query,
        search,
        complexity=complexity,
        slow_or_high_thinking=slow_or_high_thinking,
        step_budget=step_budget,
        allow_followup=allow_followup,
        high_stakes=high_stakes,
        max_context_words=max_context_words,
    )


def _read_chunk(raw: object) -> EvidenceChunk:
    required = ("chunk_id", "source_url", "text")
    if not isinstance(raw, dict) or not all(isinstance(raw.get(field), str) for field in required):
        raise ValueError("Each chunk requires string chunk_id, source_url, and text fields")
    published = raw.get("published_at")
    if published is not None and not isinstance(published, str):
        raise ValueError("published_at must be an ISO date")
    raw_quote = raw.get("raw_quote", "")
    if not isinstance(raw_quote, str):
        raise ValueError("raw_quote must be a string")
    return EvidenceChunk(
        raw["chunk_id"], raw["source_url"], raw["text"],
        date.fromisoformat(published) if published else None,
        raw_quote=raw_quote,
    )


def _run_cli_request(request: dict[str, object], chunks: tuple[EvidenceChunk, ...]) -> DeepResearchResultDTO:
    query = str(request["query"])
    if bool(request.get("governed")):
        step_budget = request.get("step_budget", 10)
        max_words = request.get("max_context_words", MAX_CONTEXT_WORDS)
        if type(max_words) is not int:
            raise ValueError("max_context_words must be an integer")
        complexity = request.get("complexity")
        if complexity is not None and complexity not in ("narrow", "broad"):
            raise ValueError("complexity must be 'narrow' or 'broad'")
        return DeepResearchTree().research_governed(
            query,
            lambda _query: chunks,
            complexity=complexity,
            slow_or_high_thinking=bool(request.get("slow_or_high_thinking", False)),
            step_budget=step_budget if isinstance(step_budget, int) else int(str(step_budget)),  # validated inside research_governed
            allow_followup=bool(request.get("allow_followup", True)),
            high_stakes=bool(request.get("high_stakes", False)),
            max_context_words=max_words,
        )
    limits_raw = {name: request[name] for name in ("depth", "breadth", "max_context_words") if name in request}
    if any(type(value) is not int for value in limits_raw.values()):
        raise ValueError("Research limits must be integers")
    limits: dict[str, Any] = {k: int(v) for k, v in limits_raw.items() if isinstance(v, int)}
    return DeepResearchTree().research(query, lambda _query: chunks, **limits)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the research report as JSON")
    args = parser.parse_args(argv)
    try:
        request = json.load(sys.stdin)
        if not isinstance(request, dict) or not isinstance(request.get("query"), str):
            raise ValueError("Input requires a query string")
        records = request.get("chunks", [])
        if not isinstance(records, list):
            raise ValueError("chunks must be an array")
        chunks = tuple(_read_chunk(record) for record in records)
        result = _run_cli_request(request, chunks)
    except (ValueError, RecursionError) as error:
        print(json.dumps({"error": str(error)}) if args.json else str(error))
        return 2
    if args.json:
        print(json.dumps(asdict(result) | {"learnings_count": result.learnings_count}))
    else:
        print(f"Collected {result.learnings_count} cited learnings using {result.words_used} words.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Orthogonal INV/DOM Propose-Probe-Compose engine supporting agg and seq modes."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from tools.harness import leak_tripwire
from tools.harness.adapter_qa import ProbeResult
from tools.harness.budget_ledger import BudgetLedger, BudgetTracker
from tools.harness.evidence_tree import EvidencePack
from tools.harness.experience_library import ExperienceLibrary
from tools.harness.surface import (
    HarnessSurface,
    SurfaceSpec,
    SurfaceViolationError,
    diversity,
    read_surface,
    write_surface,
)

ProposerFn = Callable[[str, int, Mapping[str, str], int], Mapping[str, str]]
ProbeFn = Callable[[str, Mapping[str, str]], ProbeResult]


@dataclass(frozen=True)
class ReplayBound:
    """Verification summary of prefix-safe causal library replay across a task stream."""

    prefix_size: int
    leaked_future: int
    deterministic: bool
    index_digest: str = ""
    retrieval_sets: dict[str, tuple[str, ...]] | None = None
    admitted_count: int = 0
    confounded_count: int = 0
    collisions_rejected: int = 0
    canaries_blocked: int = 0


@dataclass(frozen=True)
class EvolutionRun:
    """Audit result of a Propose-Probe-Compose evolution run."""

    mode: str
    k: int
    finals: tuple[str, ...]
    fell_back: tuple[str, ...]
    diversity_jaccard: float
    budget: BudgetLedger | None = None
    candidates: dict[str, dict[str, str]] | None = None
    probes: dict[str, ProbeResult] | None = None
    retries_preserved: int = 0
    retrieved_entry_ids: tuple[str, ...] = ()


def demo_proposer_fn(role: str, replica: int, current: Mapping[str, str], attempt: int) -> dict[str, str]:
    """Deterministic zero-token proposer for dry-run and CI verification."""
    if role == "inv":
        base_helper = str(current.get("tools/harness/helper.py", "def ok() -> bool:\n    return True\n"))
        return {"tools/harness/helper.py": f"{base_helper}# inv invariant check r{replica}\n"}
    if role == "dom":
        base_agents = str(current.get("AGENTS.md", "## 0. PRECEDENCE\nRules.\n\n## 2. RECOMMENDED\n"))
        return {"AGENTS.md": f"{base_agents}# dom guidance r{replica}\n"}
    return {}


def demo_probe_fn(label: str, candidate_tree: Mapping[str, str]) -> ProbeResult:
    """Deterministic zero-token probe returning clean passing scores for dry-run checks."""
    score = 88.0 if label.startswith("base-") else (92.0 if label.startswith("compose-") else 90.0)
    return ProbeResult(label=label, passed=True, pytest_ok=True, verify_ok=True, mutation_score=score)


def _apply_partial_edits(
    spec: SurfaceSpec,
    current: dict[str, str],
    proposed: Mapping[str, str],
) -> tuple[dict[str, str], dict[str, str], bool]:
    kept_edits: dict[str, str] = {}
    had_invalid = False
    for raw_path, raw_content in proposed.items():
        try:
            write_surface(spec, current, {raw_path: raw_content})
        except SurfaceViolationError:
            had_invalid = True
            continue
        kept_edits[str(raw_path).replace("\\", "/")] = str(raw_content)
    merged = read_surface(current, kept_edits) if kept_edits else dict(current)
    return merged, kept_edits, had_invalid


def _run_stage_with_retry(
    role: str,
    replica: int,
    spec: SurfaceSpec,
    seed_tree: dict[str, str],
    proposer_fn: ProposerFn,
) -> tuple[dict[str, str], bool, int]:
    first_edits = proposer_fn(role, replica, seed_tree, 0)
    merged, kept, had_invalid = _apply_partial_edits(spec, seed_tree, first_edits)
    retries_preserved = 0
    if not had_invalid:
        return merged, False, 0
    if kept:
        retries_preserved = 1
    retry_edits = proposer_fn(role, replica, merged, 1)
    if retry_edits:
        merged2, kept2, bad2 = _apply_partial_edits(spec, merged, retry_edits)
        if not bad2 and kept2:
            return merged2, False, retries_preserved
        if bad2 and not kept and not kept2:
            return dict(seed_tree), True, retries_preserved
        return merged2, bad2 and not kept, retries_preserved
    if kept:
        return merged, False, retries_preserved
    return dict(seed_tree), True, retries_preserved


def _coerce_spec(surface: HarnessSurface | SurfaceSpec) -> SurfaceSpec:
    if isinstance(surface, SurfaceSpec):
        return surface
    return SurfaceSpec(
        name=surface.name,
        always_on_paths=("AGENTS.md",),
        skill_roots=("skills",),
        script_roots=("tools/harness", "scripts"),
        always_on_max=surface.always_on_max,
        immutable_paths=surface.immutable_paths,
    )


def _ensure_tracker(ledger_or_budget: BudgetLedger | BudgetTracker, mode: str, k: int) -> BudgetTracker:
    if isinstance(ledger_or_budget, BudgetTracker):
        return ledger_or_budget
    return BudgetTracker(mode, k=k)


def _run_replica(
    idx: int,
    *,
    spec: SurfaceSpec,
    seed_tree: dict[str, str],
    proposer: ProposerFn,
    prober: ProbeFn,
    tracker: BudgetTracker,
) -> tuple[dict[str, dict[str, str]], dict[str, ProbeResult], list[str], int, dict[str, str]]:
    cands: dict[str, dict[str, str]] = {}
    probes: dict[str, ProbeResult] = {}
    fell_back: list[str] = []
    preserved = 0

    cands[f"base-{idx}"] = dict(seed_tree)
    tracker.record_rollout(f"base-{idx}")
    probes[f"base-{idx}"] = prober(f"base-{idx}", seed_tree)

    tracker.record_session(f"inv-{idx}")
    inv_tree, inv_fb, inv_pres = _run_stage_with_retry("inv", idx, spec, seed_tree, proposer)
    preserved += inv_pres
    if inv_fb:
        fell_back.append(f"inv-{idx}")
    cands[f"inv-{idx}"] = inv_tree
    tracker.record_rollout(f"inv-{idx}")
    probes[f"inv-{idx}"] = prober(f"inv-{idx}", inv_tree)

    tracker.record_session(f"dom-{idx}")
    dom_tree, dom_fb, dom_pres = _run_stage_with_retry("dom", idx, spec, seed_tree, proposer)
    preserved += dom_pres
    if dom_fb:
        fell_back.append(f"dom-{idx}")
    cands[f"dom-{idx}"] = dom_tree
    tracker.record_rollout(f"dom-{idx}")
    probes[f"dom-{idx}"] = prober(f"dom-{idx}", dom_tree)

    comp_seed = read_surface(seed_tree, {**inv_tree, **dom_tree})
    tracker.record_session(f"compose-{idx}")
    comp_tree, comp_fb, comp_pres = _run_stage_with_retry("compose", idx, spec, comp_seed, proposer)
    preserved += comp_pres
    if comp_fb:
        fell_back.append(f"compose-{idx}")
    cands[f"compose-{idx}"] = comp_tree
    tracker.record_rollout(f"compose-{idx}")
    probes[f"compose-{idx}"] = prober(f"compose-{idx}", comp_tree)

    return cands, probes, fell_back, preserved, comp_tree


def _check_replay_hits(hits: Sequence[Any], seq: int, domain: str) -> int:
    return sum(
        1 for entry in hits
        if entry.task_seq >= seq or entry.verdict == "confounded" or entry.domain != domain
    )


def replay_library_stream(
    tasks: Sequence[Mapping[str, Any]],
    *,
    library_root: Path,
    surface: HarnessSurface | SurfaceSpec,
    loop_mode: str = "agg",
    existing_descriptions: Mapping[str, str] | None = None,
    top_k: int = 5,
) -> ReplayBound:
    """Replay causal lessons strictly in task_seq order with prefix-only retrieval checks."""
    lib = ExperienceLibrary(
        library_root,
        loop_mode=loop_mode,
        existing_descriptions=existing_descriptions,
    )
    clean_leak = leak_tripwire.LeakVerdict(clean=True, hits=(), mode="full")
    ordered = sorted(tasks, key=lambda item: (int(item["task_seq"]), str(item["lesson"].task_id)))
    retrieval_sets: dict[str, tuple[str, ...]] = {}
    counts = {"admitted": 0, "confounded": 0, "collisions": 0, "canaries": 0}
    leaked_future = 0

    for item in ordered:
        seq = int(item["task_seq"])
        lesson = item["lesson"]
        now = item.get("now")
        hits = lib.retrieve_top_k(lesson.domain, lesson.cue, k=top_k, before_task_seq=seq, now=now)
        leaked_future += _check_replay_hits(hits, seq, lesson.domain)
        retrieval_sets[lesson.task_id] = tuple(e.entry_id for e in hits)
        adm = lib.record(
            lesson,
            task_seq=seq,
            surface=surface,
            leak=item.get("leak", clean_leak),
            verifier_backed=bool(item.get("verifier_backed", True)),
            now=now,
        )
        bucket = (
            "admitted" if adm.admitted
            else "confounded" if adm.archived_telemetry
            else "collisions" if adm.reason == "gate9_collision"
            else "canaries" if adm.quarantined
            else ""
        )
        if bucket:
            counts[bucket] += 1

    return ReplayBound(
        prefix_size=len(ordered),
        leaked_future=leaked_future,
        deterministic=(leaked_future == 0),
        index_digest=lib.index_digest(),
        retrieval_sets=retrieval_sets,
        admitted_count=counts["admitted"],
        confounded_count=counts["confounded"],
        collisions_rejected=counts["collisions"],
        canaries_blocked=counts["canaries"],
    )


def propose_probe_compose(
    pack: EvidencePack,
    ledger: BudgetLedger | BudgetTracker,
    surface: HarnessSurface | SurfaceSpec,
    *,
    base_tree: Mapping[str, str] | None = None,
    mode: str = "agg",
    k: int = 1,
    proposer_fn: ProposerFn | None = None,
    probe_fn: ProbeFn | None = None,
    library: ExperienceLibrary | None = None,
    domain: str = "",
    cue: str = "",
    before_task_seq: int | None = None,
) -> EvolutionRun:
    """Run orthogonal INV/DOM Propose-Probe-Compose enforcing R=4k, P=3k and retry preservation."""
    if not pack.root_path:
        raise ValueError("EvidencePack must specify root_path")
    if mode not in ("agg", "seq"):
        raise ValueError(f"Unsupported loop mode: {mode}")
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise ValueError("k must be a positive integer")
    retrieved_ids: tuple[str, ...] = ()
    if library is not None:
        if library.loop_mode != mode:
            raise ValueError(f"Library loop_mode '{library.loop_mode}' must match evolution mode '{mode}'")
        retrieved = library.retrieve_top_k(domain, cue, k=5, before_task_seq=before_task_seq)
        retrieved_ids = tuple(e.entry_id for e in retrieved)
    spec = _coerce_spec(surface)
    tracker = _ensure_tracker(ledger, mode, k)
    proposer = proposer_fn if proposer_fn is not None else demo_proposer_fn
    prober = probe_fn if probe_fn is not None else demo_probe_fn
    current_base = read_surface(base_tree or {})

    all_cands: dict[str, dict[str, str]] = {}
    all_probes: dict[str, ProbeResult] = {}
    all_fell_back: list[str] = []
    finals: list[str] = []
    total_preserved = 0
    diversity_pool: list[dict[str, str]] = []

    for idx in range(1, k + 1):
        cands, probes, fell_back, preserved, final_tree = _run_replica(
            idx, spec=spec, seed_tree=current_base, proposer=proposer, prober=prober, tracker=tracker
        )
        all_cands.update(cands)
        all_probes.update(probes)
        all_fell_back.extend(fell_back)
        total_preserved += preserved
        finals.append(f"compose-{idx}")
        diversity_pool.extend([cands[f"inv-{idx}"], cands[f"dom-{idx}"]])
        if mode == "seq":
            current_base = final_tree

    final_ledger = tracker.finalize(enforce_identity=True)
    return EvolutionRun(
        mode=mode,
        k=k,
        finals=tuple(finals),
        fell_back=tuple(all_fell_back),
        diversity_jaccard=diversity(diversity_pool),
        budget=final_ledger,
        candidates=all_cands,
        probes=all_probes,
        retries_preserved=total_preserved,
        retrieved_entry_ids=retrieved_ids,
    )

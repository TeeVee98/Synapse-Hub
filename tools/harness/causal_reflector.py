# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Causal edit reflection extracting helped, hurt, no observed effect, and confounded lessons."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Mapping

from tools.harness import leak_tripwire, prompt_packs
from tools.harness.adapter_qa import ProbeResult
from tools.harness.selection import SelectionVerdict, _is_valid_score

VERDICTS: tuple[str, ...] = ("helped", "hurt", "no observed effect", "confounded")
NO_ENTRY = "NO_ENTRY"
_VALID_VERDICTS: frozenset[str] = frozenset(VERDICTS)


@dataclass(frozen=True)
class CausalLesson:
    """Immutable causal attribution derived by diffing one candidate edit against base."""

    task_id: str
    verdict: str
    cue: str
    lesson: str
    evidence: str
    domain: str = ""
    component: str = ""
    candidate_label: str = ""
    isolated: bool = False
    delta_mutation: float | None = None
    adopted: bool = False
    source_hash: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.task_id, str) or not self.task_id.strip():
            raise ValueError("CausalLesson task_id must be a non-empty string")
        if self.verdict not in _VALID_VERDICTS:
            raise ValueError(f"Unsupported causal verdict: {self.verdict}")


def _normalize_tree(tree: Mapping[str, str]) -> dict[str, str]:
    return {str(k).replace("\\", "/"): str(v) for k, v in tree.items()}


def diff_surface_components(
    base_tree: Mapping[str, str],
    candidate_tree: Mapping[str, str],
) -> tuple[str, ...]:
    """Return sorted POSIX component paths added, removed, or modified relative to base."""
    base_norm = _normalize_tree(base_tree)
    cand_norm = _normalize_tree(candidate_tree)
    all_keys = sorted(set(base_norm) | set(cand_norm))
    return tuple(k for k in all_keys if base_norm.get(k) != cand_norm.get(k))


def _is_scored(probe: ProbeResult | None) -> bool:
    if probe is None:
        return False
    return (
        isinstance(probe.verify_ok, bool)
        and isinstance(probe.pytest_ok, bool)
        and _is_valid_score(probe.mutation_score)
    )


def _tier1_passed(probe: ProbeResult) -> bool:
    return probe.verify_ok is True and probe.pytest_ok is True


def _pick_base_probe(probes: Mapping[str, ProbeResult]) -> ProbeResult | None:
    base_keys = sorted(k for k in probes if k == "base" or k.startswith("base-"))
    if not base_keys:
        return None
    return probes[base_keys[0]]


def _check_text_clean(fields: Mapping[str, str]) -> None:
    term_verdict = leak_tripwire.check_proposer_prompt_terms(fields)
    tree_verdict = leak_tripwire.scan_tree_for_leaks(fields, mode="full")
    hits = term_verdict.hits + tree_verdict.hits
    if hits:
        raise ValueError(f"CausalLesson leak detected: {', '.join(hits)}")


def _classify_isolated(base_probe: ProbeResult, cand_probe: ProbeResult) -> tuple[str, float]:
    base_t1 = _tier1_passed(base_probe)
    cand_t1 = _tier1_passed(cand_probe)
    delta = round(float(cand_probe.mutation_score) - float(base_probe.mutation_score), 4)  # type: ignore[arg-type]
    if cand_t1 and not base_t1:
        return "helped", delta
    if base_t1 and not cand_t1:
        return "hurt", delta
    if cand_t1 and base_t1:
        if delta > 0.0:
            return "helped", delta
        if delta < 0.0:
            return "hurt", delta
        return "no observed effect", delta
    if delta < 0.0:
        return "hurt", delta
    return "no observed effect", delta


def _safe_cue(cue: str, domain: str) -> str:
    cleaned = cue.strip() if cue and cue.strip() else f"{domain.replace('_', ' ')} harness edit"
    _check_text_clean({"cue": cleaned})
    return cleaned


def _format_evidence(
    verdict: str,
    comp_count: int,
    base_t1: bool,
    cand_t1: bool,
    delta: float,
    adopted: bool,
) -> str:
    b_tag = "pass" if base_t1 else "fail"
    c_tag = "pass" if cand_t1 else "fail"
    adopt_tag = "adopted" if adopted else "rejected"
    return (
        f"verdict={verdict}; components={comp_count}; "
        f"tier1={b_tag}->{c_tag}; delta_pts={delta:+.1f}; status={adopt_tag}"
    )


def _format_lesson(verdict: str, changed: tuple[str, ...], domain: str) -> str:
    if verdict == "confounded":
        return f"Multi-component {domain} change across {len(changed)} files lacks isolated proof."
    target = changed[0]
    if verdict == "helped":
        return f"Isolated {domain} edit to {target} improved verification outcome relative to base."
    if verdict == "hurt":
        return f"Isolated {domain} edit to {target} regressed verification outcome relative to base."
    return f"Isolated {domain} edit to {target} produced no observed change relative to base."


def _compute_source_hash(task_id: str, label: str, changed: tuple[str, ...], verdict: str) -> str:
    raw = json.dumps([task_id, label, list(changed), verdict], ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def extract_causal_lessons(
    task_id: str,
    domain: str,
    base_tree: Mapping[str, str],
    candidate_trees: Mapping[str, Mapping[str, str]],
    probes: Mapping[str, ProbeResult],
    *,
    selection_verdict: SelectionVerdict | None = None,
    isolated_proofs: Mapping[str, bool] | None = None,
    cue: str = "",
) -> tuple[CausalLesson, ...] | str:
    """Extract causal edit lessons for non-base candidates or return NO_ENTRY."""
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("task_id must be a non-empty string")
    prompt_packs.get_prompt_pack(domain)
    safe_cue = _safe_cue(cue, domain)
    base_probe = _pick_base_probe(probes)
    if not _is_scored(base_probe):
        return NO_ENTRY
    assert base_probe is not None

    proofs = isolated_proofs or {}
    chosen_label = selection_verdict.chosen_label if selection_verdict is not None else ""
    lessons: list[CausalLesson] = []

    for label in sorted(candidate_trees):
        if label == "base" or label.startswith("base-"):
            continue
        changed = diff_surface_components(base_tree, candidate_trees[label])
        if not changed:
            continue
        cand_probe = probes.get(label)
        if not _is_scored(cand_probe):
            continue
        assert cand_probe is not None

        has_isolation = len(changed) == 1 or proofs.get(label, False) is True
        delta = round(float(cand_probe.mutation_score) - float(base_probe.mutation_score), 4)  # type: ignore[arg-type]
        if not has_isolation:
            verdict = "confounded"
            component = ""
        else:
            verdict, delta = _classify_isolated(base_probe, cand_probe)
            component = changed[0]

        adopted = label == chosen_label
        lesson_text = _format_lesson(verdict, changed, domain)
        evidence_text = _format_evidence(
            verdict,
            len(changed),
            _tier1_passed(base_probe),
            _tier1_passed(cand_probe),
            delta,
            adopted,
        )
        _check_text_clean({"cue": safe_cue, "lesson": lesson_text, "evidence": evidence_text})
        lessons.append(
            CausalLesson(
                task_id=task_id.strip(),
                verdict=verdict,
                cue=safe_cue,
                lesson=lesson_text,
                evidence=evidence_text,
                domain=domain,
                component=component,
                candidate_label=label,
                isolated=has_isolation,
                delta_mutation=delta,
                adopted=adopted,
                source_hash=_compute_source_hash(task_id.strip(), label, changed, verdict),
            )
        )

    return tuple(lessons) if lessons else NO_ENTRY

# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-40 integration tests for M70 prefix-safe library replay and evidence-tree wiring."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import pytest

from tools.harness import budget_ledger
from tools.harness import causal_reflector as cr
from tools.harness import evidence_tree as et
from tools.harness import experience_library as el
from tools.harness import leak_tripwire
from tools.harness import loop
from tools.harness.surface import SurfaceSpec


def _surface() -> SurfaceSpec:
    return SurfaceSpec(
        name="replay-surface",
        always_on_paths=("AGENTS.md",),
        skill_roots=("skills",),
        script_roots=("tools/harness", "scripts"),
        always_on_max=4096,
    )


def _make_lesson(
    idx: int,
    *,
    domain: str = "web_pom",
    verdict: str = "helped",
    component: str = "tools/harness/helper.py",
    cue: str | None = None,
    lesson_text: str | None = None,
) -> cr.CausalLesson:
    return cr.CausalLesson(
        task_id=f"task-{idx}",
        verdict=verdict,
        cue=cue if cue is not None else f"{domain} wait pattern item {idx}",
        lesson=lesson_text if lesson_text is not None else f"Verified {domain} isolated adjustment number {idx}.",
        evidence=f"verdict={verdict}; components=1; tier1=pass->pass; delta_pts=+2.0; status=adopted",
        domain=domain,
        component=component if verdict != "confounded" else "",
        candidate_label="inv-1",
        isolated=(verdict != "confounded"),
        delta_mutation=2.0,
        adopted=(verdict == "helped"),
        source_hash=f"{idx:016x}",
    )


def _build_tc40_lesson(i: int, dom: str) -> cr.CausalLesson:
    if i % 10 == 0:
        return _make_lesson(i, domain=dom, verdict="confounded", component="")
    if i % 10 == 3:
        return _make_lesson(i, domain=dom, lesson_text=f"Leak CANARY_SECRET_{i} in fixture.")
    if i % 10 == 5:
        return _make_lesson(i, domain=dom, lesson_text="Stabilize browser locator clicks against hydration flicker.")
    if i % 10 == 7 and i > 10:
        dup = _make_lesson(
            1,
            domain="web_pom",
            cue="web_pom wait pattern item 1",
            lesson_text="Verified web_pom isolated adjustment number 1.",
        )
        return cr.CausalLesson(
            task_id=f"task-{i}",
            verdict=dup.verdict,
            cue=dup.cue,
            lesson=dup.lesson,
            evidence=dup.evidence,
            domain=dup.domain,
            component=dup.component,
            candidate_label=dup.candidate_label,
            isolated=dup.isolated,
            delta_mutation=dup.delta_mutation,
            adopted=dup.adopted,
            source_hash=f"{i:016x}",
        )
    return _make_lesson(i, domain=dom)


def _build_tc40_stream() -> list[dict[str, object]]:
    domains = ("web_pom", "api_contract", "flaky_triage", "manual_rbt", "security_dast")
    base_ts = 1_700_000_000
    return [
        {"task_seq": i, "lesson": _build_tc40_lesson(i, domains[(i - 1) % len(domains)]), "now": base_ts + i}
        for i in range(1, 101)
    ]


def test_m70_tc40_100_task_prefix_safe_double_replay_determinism(tmp_path: Path) -> None:
    surf = _surface()
    existing = {"colliding_skill": "Stabilize browser locator clicks against hydration flicker."}
    tasks = _build_tc40_stream()
    # Reverse order intentionally to prove future-task injection cannot leak backwards
    shuffled = list(reversed(tasks))

    r1 = loop.replay_library_stream(
        shuffled,
        library_root=tmp_path / "run1",
        surface=surf,
        loop_mode="agg",
        existing_descriptions=existing,
        top_k=5,
    )
    r2 = loop.replay_library_stream(
        tasks,
        library_root=tmp_path / "run2",
        surface=surf,
        loop_mode="agg",
        existing_descriptions=existing,
        top_k=5,
    )
    assert isinstance(r1, loop.ReplayBound)
    assert r1.prefix_size == 100
    assert r1.leaked_future == 0
    assert r1.deterministic is True
    assert r1.confounded_count == 10
    assert r1.canaries_blocked == 10
    assert r1.collisions_rejected == 10
    assert r1.admitted_count == 61  # 100 - 10 confounded - 10 canary - 10 collision - 9 duplicates
    assert r1.index_digest == r2.index_digest
    assert r1.retrieval_sets == r2.retrieval_sets

    # Verify disk artifacts contain zero canary strings and zero confounded entries in entries.json
    lib_dir = tmp_path / "run1" / "agg"
    index_text = (lib_dir / "INDEX.md").read_text(encoding="utf-8")
    exp_text = (lib_dir / "EXPERIENCE.md").read_text(encoding="utf-8")
    entries_text = (lib_dir / "entries.json").read_text(encoding="utf-8")
    assert "CANARY_SECRET_" not in index_text + exp_text + entries_text
    assert '"verdict": "confounded"' not in entries_text
    assert (lib_dir / "telemetry" / "confounded.jsonl").is_file()

    # Check agg vs seq isolation
    r_seq = loop.replay_library_stream(
        tasks[:5],
        library_root=tmp_path / "run1",
        surface=surf,
        loop_mode="seq",
        existing_descriptions=existing,
    )
    assert r_seq.prefix_size == 5
    assert r_seq.index_digest != r1.index_digest

    with pytest.raises(FrozenInstanceError):
        r1.leaked_future = 1  # type: ignore[misc]


def test_m70_evidence_tree_library_section_and_confounded_fail_closed(tmp_path: Path) -> None:
    entry = el.LibraryEntry(
        entry_id="e1",
        task_id="t1",
        task_seq=1,
        domain="web_pom",
        verdict="helped",
        component="AGENTS.md",
        cue="wait pattern",
        lesson="Use explicit wait events.",
        evidence="verdict=helped; components=1; tier1=pass->pass; delta_pts=+2.0; status=adopted",
        created_at=1_700_000_000,
        source_hash="0" * 16,
        loop_mode="agg",
    )
    rendered = et.render_library_section((entry,))
    assert list(rendered.keys()) == ["e1.md"]
    assert "Use explicit wait events." in rendered["e1.md"]
    assert et.render_library_section(()) == {}

    pack = et.build_evidence_tree(
        tmp_path / "ctx",
        "t2",
        sections={"task": {"goal.md": "Fix locator wait."}},
        library_entries=(entry,),
    )
    lib_file = Path(pack.root_path) / "library" / "e1.md"
    assert lib_file.is_file()
    assert lib_file.read_text(encoding="utf-8").startswith(et.EVIDENCE_HEADER)

    bad = el.LibraryEntry(
        entry_id="e2",
        task_id="t2",
        task_seq=2,
        domain="web_pom",
        verdict="confounded",
        component="",
        cue="mixed",
        lesson="Mixed change.",
        evidence="verdict=confounded",
        created_at=1_700_000_001,
        source_hash="1" * 16,
        loop_mode="agg",
    )
    with pytest.raises(ValueError, match="confounded"):
        et.render_library_section((bad,))
    with pytest.raises(ValueError, match="confounded"):
        et.build_evidence_tree(
            tmp_path / "ctx_bad",
            "t3",
            sections={"task": {"goal.md": "Fix wait."}},
            library_entries=(bad,),
        )


def test_m70_propose_probe_compose_wires_prefix_safe_library_and_mode_guard(tmp_path: Path) -> None:
    surf = _surface()
    lib_agg = el.ExperienceLibrary(tmp_path / "lib", loop_mode="agg")
    clean_leak = leak_tripwire.LeakVerdict(clean=True, hits=(), mode="full")
    a1 = lib_agg.record(_make_lesson(1, domain="web_pom"), task_seq=1, surface=surf, leak=clean_leak, now=1_700_000_001)
    lib_agg.record(_make_lesson(5, domain="web_pom"), task_seq=5, surface=surf, leak=clean_leak, now=1_700_000_005)
    lib_agg.record(_make_lesson(2, domain="api_contract"), task_seq=2, surface=surf, leak=clean_leak, now=1_700_000_002)

    pack = et.build_evidence_tree(
        tmp_path / "ctx",
        "t3",
        sections={"task": {"goal.md": "Stabilize wait."}},
        library_entries=lib_agg.retrieve_top_k("web_pom", "wait pattern", before_task_seq=5),
    )
    base_tree = {
        "AGENTS.md": "## 0. PRECEDENCE\nRules.\n\n## 2. RECOMMENDED\nUse skill alpha.\n",
        "skills/alpha/SKILL.md": "---\nname: alpha\ndescription: Smoke.\n---\nUse tools/harness/helper.py.\n",
        "tools/harness/helper.py": "def ok() -> bool:\n    return True\n",
    }
    tracker = budget_ledger.BudgetTracker("agg", k=1)
    ev = loop.propose_probe_compose(
        pack,
        tracker,
        surf,
        base_tree=base_tree,
        mode="agg",
        k=1,
        library=lib_agg,
        domain="web_pom",
        cue="wait pattern",
        before_task_seq=5,
    )
    assert ev.retrieved_entry_ids == (a1.entry_id,)

    lib_seq = el.ExperienceLibrary(tmp_path / "lib", loop_mode="seq")
    with pytest.raises(ValueError, match="loop_mode"):
        loop.propose_probe_compose(
            pack,
            budget_ledger.BudgetTracker("agg", k=1),
            surf,
            base_tree=base_tree,
            mode="agg",
            k=1,
            library=lib_seq,
            domain="web_pom",
            cue="wait pattern",
            before_task_seq=5,
        )

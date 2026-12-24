# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for M69 TTL-bounded causal experience library and admission guard."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import pytest

from tools.harness import causal_reflector as cr
from tools.harness import experience_library as el
from tools.harness import leak_tripwire
from tools.harness.surface import HarnessSurface, SurfaceSpec


def _lesson(
    *,
    task_id: str = "t1",
    verdict: str = "helped",
    domain: str = "web_pom",
    component: str = "tools/harness/helper.py",
    cue: str = "locator hydration event wait",
    lesson: str = "Isolated web_pom edit stabilized hydration wait handling.",
    evidence: str = "verdict=helped; components=1; tier1=pass->pass; delta_pts=+4.0; status=adopted",
) -> cr.CausalLesson:
    return cr.CausalLesson(
        task_id=task_id,
        verdict=verdict,
        cue=cue,
        lesson=lesson,
        evidence=evidence,
        domain=domain,
        component=component,
        candidate_label="inv-1",
        isolated=(verdict != "confounded"),
        delta_mutation=4.0,
        adopted=(verdict == "helped"),
        source_hash="a1b2c3d4e5f60718",
    )


def _surface() -> SurfaceSpec:
    return SurfaceSpec(
        name="qa-surface",
        always_on_paths=("AGENTS.md",),
        skill_roots=("skills",),
        script_roots=("tools/harness", "scripts"),
        always_on_max=4096,
    )


def _clean_leak() -> leak_tripwire.LeakVerdict:
    return leak_tripwire.LeakVerdict(clean=True, hits=(), mode="full")


def test_m69_positive_admit_persist_retrieve_and_constants() -> None:
    assert el.TTL_SECONDS == 90 * 86400
    assert el.MAX_ENTRIES == 2048
    assert el.COLLISION_THRESHOLD == 0.75
    assert el.MAX_LESSON_BYTES == 4096

    surf = _surface()
    les = _lesson()
    adm = el.admit_lesson(les, surf, _clean_leak(), existing_descriptions={"unrelated": "database migration checks"})
    assert isinstance(adm, el.LibraryAdmission)
    assert adm.admitted is True
    assert adm.reason == "admitted"
    assert adm.quarantined is False
    assert adm.archived_telemetry is False
    assert 0.0 <= adm.collision_score < 0.75
    assert el.admit_lesson(les, surf, _clean_leak(), existing_descriptions=None).collision_score == 0.0
    assert el.admit_lesson(_lesson(component="AGENTS.md"), surf, _clean_leak()).admitted is True
    assert el.admit_lesson(_lesson(component="skills/alpha/SKILL.md"), surf, _clean_leak()).admitted is True
    with pytest.raises(FrozenInstanceError):
        adm.admitted = False  # type: ignore[misc]
    entry = el.LibraryEntry("e1", "t1", 1, "web_pom", "helped", "AGENTS.md", "c", "l", "e", 1, "h", "agg")
    with pytest.raises(FrozenInstanceError):
        entry.domain = "other"  # type: ignore[misc]


def test_m69_negative_rejects_unverified_dirty_confounded_offsurface_sensitive_oversize_and_collision() -> None:
    surf = _surface()
    les = _lesson()

    # Unverified lesson rejected
    r_unv = el.admit_lesson(les, surf, _clean_leak(), verifier_backed=False)
    assert r_unv.admitted is False and r_unv.reason == "not_verifier_backed"

    # Dirty LeakVerdict rejected and quarantined
    dirty_leak = leak_tripwire.LeakVerdict(clean=False, hits=("x:1:canary",), mode="full")
    r_dirty = el.admit_lesson(les, surf, dirty_leak)
    assert r_dirty.admitted is False and r_dirty.reason == "leak_verdict_dirty" and r_dirty.quarantined is True

    # Confounded lesson telemetry-only, never admitted
    conf = _lesson(verdict="confounded", component="")
    r_conf = el.admit_lesson(conf, surf, _clean_leak())
    assert r_conf.admitted is False
    assert r_conf.reason == "confounded_telemetry_only"
    assert r_conf.archived_telemetry is True

    # No observed effect not admitted
    noop = _lesson(verdict="no observed effect")
    r_noop = el.admit_lesson(noop, surf, _clean_leak())
    assert r_noop.admitted is False and r_noop.reason == "no_observed_effect"

    # Immutable core, empty component, custom immutable path, or off-surface path rejected and quarantined
    r_empty = el.admit_lesson(_lesson(component=""), surf, _clean_leak())
    assert r_empty.admitted is False and r_empty.reason == "off_surface_component" and r_empty.quarantined is True
    r_core = el.admit_lesson(_lesson(component="tools/core/verify_all.py"), surf, _clean_leak())
    assert r_core.admitted is False and r_core.reason == "off_surface_component" and r_core.quarantined is True
    custom_surf = SurfaceSpec("custom", ("AGENTS.md",), ("skills",), ("tools/harness",), immutable_paths=("tools/harness/locked.py",))
    r_imm = el.admit_lesson(_lesson(component="tools/harness/locked.py"), custom_surf, _clean_leak())
    assert r_imm.admitted is False and r_imm.reason == "off_surface_component" and r_imm.quarantined is True
    r_trav = el.admit_lesson(_lesson(component="../outside.py"), surf, _clean_leak())
    assert r_trav.admitted is False and r_trav.reason == "off_surface_component" and r_trav.quarantined is True
    r_off = el.admit_lesson(_lesson(component="docs/random.md"), surf, _clean_leak())
    assert r_off.admitted is False and r_off.reason == "off_surface_component"

    # Internal leak / sensitive pattern / oversize rejected and quarantined
    r_sens = el.admit_lesson(
        _lesson(lesson="Use api_key=abc1234567890 in headers."),
        surf,
        _clean_leak(),
    )
    assert r_sens.admitted is False and r_sens.quarantined is True
    r_big = el.admit_lesson(
        _lesson(lesson="a" * (el.MAX_LESSON_BYTES + 1)),
        surf,
        _clean_leak(),
    )
    assert r_big.admitted is False and r_big.reason == "oversized_lesson" and r_big.quarantined is True
    r_term = el.admit_lesson(
        _lesson(cue="improve grader score"),
        surf,
        _clean_leak(),
    )
    assert r_term.admitted is False and r_term.reason == "leak_detected" and r_term.quarantined is True

    # Gate 9 collision >= 0.75 rejected
    existing = {"existing_skill": les.lesson}
    r_col = el.admit_lesson(les, surf, _clean_leak(), existing_descriptions=existing)
    assert r_col.admitted is False
    assert r_col.reason == "gate9_collision"
    assert r_col.collision_score >= 0.75

    # HarnessSurface summary also accepted
    summary = HarnessSurface(name="summary", always_on_max=4096)
    assert el.admit_lesson(les, summary, _clean_leak()).admitted is True


def test_m69_positive_library_persistence_dedup_prefix_isolation_and_topk(tmp_path: Path) -> None:
    surf = _surface()
    lib_agg = el.ExperienceLibrary(tmp_path / "lib", loop_mode="agg")
    lib_seq = el.ExperienceLibrary(tmp_path / "lib", loop_mode="seq")

    a1 = lib_agg.record(
        _lesson(task_id="t1", domain="web_pom", cue="locator click retry", lesson="Stabilized click retry."),
        task_seq=1,
        surface=surf,
        leak=_clean_leak(),
        now=1_000_000,
    )
    assert a1.admitted is True
    # Duplicate ignored deterministically
    a1_dup = lib_agg.record(
        _lesson(task_id="t1b", domain="web_pom", cue="locator click retry", lesson="Stabilized click retry."),
        task_seq=2,
        surface=surf,
        leak=_clean_leak(),
        now=1_000_001,
    )
    assert a1_dup.admitted is False and a1_dup.reason == "duplicate_entry"

    # Confounded archived separately in telemetry/confounded.jsonl
    c1 = lib_agg.record(
        _lesson(task_id="t2", verdict="confounded", component="", cue="mixed edits", lesson="Mixed edit."),
        task_seq=3,
        surface=surf,
        leak=_clean_leak(),
        now=1_000_002,
    )
    assert c1.archived_telemetry is True
    assert (tmp_path / "lib" / "agg" / "telemetry" / "confounded.jsonl").is_file()

    # Cross-domain entry
    lib_agg.record(
        _lesson(task_id="t3", domain="api_contract", cue="openapi drift", lesson="Caught missing field."),
        task_seq=4,
        surface=surf,
        leak=_clean_leak(),
        now=1_000_003,
    )
    # Later web_pom entry
    lib_agg.record(
        _lesson(task_id="t4", domain="web_pom", cue="table scroll pagination", lesson="Fixed scroll check."),
        task_seq=10,
        surface=surf,
        leak=_clean_leak(),
        now=1_000_010,
    )

    assert (tmp_path / "lib" / "agg" / "INDEX.md").is_file()
    assert (tmp_path / "lib" / "agg" / "EXPERIENCE.md").is_file()
    assert (tmp_path / "lib" / "agg" / "components" / "web_pom" / f"{a1.entry_id}.md").is_file()

    # agg vs seq strictly isolated
    assert lib_seq.retain(100) == ()
    # retain strictly < max_task_seq
    assert len(lib_agg.retain(10)) == 2
    assert len(lib_agg.retain(11)) == 3
    # Cross-domain and future excluded; confounded never returned
    hits = lib_agg.retrieve_top_k("web_pom", "locator click", k=5, before_task_seq=10, now=1_000_020)
    assert len(hits) == 1
    assert hits[0].entry_id == a1.entry_id
    assert all(h.domain == "web_pom" and h.verdict != "confounded" and h.task_seq < 10 for h in hits)

    with pytest.raises(ValueError, match="loop_mode"):
        el.ExperienceLibrary(tmp_path / "bad", loop_mode="parallel")


def test_m69_boundary_ttl_90d_and_cap_2048_pruning(tmp_path: Path) -> None:
    surf = _surface()
    lib = el.ExperienceLibrary(tmp_path / "lib", loop_mode="agg")
    t0 = 1_700_000_000
    old = lib.record(
        _lesson(task_id="old", cue="old cue", lesson="Old verified note."),
        task_seq=1,
        surface=surf,
        leak=_clean_leak(),
        now=t0,
    )
    fresh = lib.record(
        _lesson(task_id="fresh", cue="fresh cue", lesson="Fresh verified note."),
        task_seq=2,
        surface=surf,
        leak=_clean_leak(),
        now=t0 + el.TTL_SECONDS - 10,
    )
    assert old.admitted is True and fresh.admitted is True
    # Boundary: at t0 + TTL_SECONDS, old expires, fresh remains
    pruned = lib.prune(now=t0 + el.TTL_SECONDS)
    assert pruned == 1
    assert [e.entry_id for e in lib.retain(10)] == [fresh.entry_id]
    assert not (tmp_path / "lib" / "agg" / "components" / "web_pom" / f"{old.entry_id}.md").exists()

    # Cap enforcement using small explicit max_entries parameter check
    lib_capped = el.ExperienceLibrary(tmp_path / "capped", loop_mode="agg", max_entries=2)
    ids = []
    for i in range(4):
        adm = lib_capped.record(
            _lesson(task_id=f"c{i}", cue=f"cue item {i}", lesson=f"Distinct verified note number {i}."),
            task_seq=i + 1,
            surface=surf,
            leak=_clean_leak(),
            now=t0 + i,
        )
        assert adm.admitted is True
        ids.append(adm.entry_id)
    remaining = [e.entry_id for e in lib_capped.retain(100)]
    assert remaining == ids[-2:]
    assert len(lib_capped.retrieve_top_k("web_pom", "note", k=1)) == 1
    with pytest.raises(ValueError, match="max_entries"):
        el.ExperienceLibrary(tmp_path / "badcap", max_entries=0)


def test_w4_07_boundary_cli_and_resilience_ttl_before_dedup_body_dedup_incremental_and_loop_wiring(
    tmp_path: Path,
) -> None:
    """W4-07 (RC-062, RC-063): TTL before dedup, duplicate body across cues, incremental _persist, and loop lesson wiring."""
    import os
    from tools.harness import budget_ledger, evidence_tree, loop

    surf = _surface()
    t0 = 1_700_000_000
    lib = el.ExperienceLibrary(tmp_path / "lib", loop_mode="agg")

    # RC-062: expired entry (created_at <= now - ttl_seconds) MUST NOT block re-admission without prune()
    les_exp = _lesson(task_id="exp-1", cue="cue alpha", lesson="Unique expired lesson body alpha.")
    first = lib.record(les_exp, task_seq=1, surface=surf, leak=_clean_leak(), now=t0)
    assert first.admitted is True
    readmitted = lib.record(les_exp, task_seq=2, surface=surf, leak=_clean_leak(), now=t0 + el.TTL_SECONDS)
    assert readmitted.admitted is True and readmitted.reason == "admitted"

    # RC-062: identical lesson body under distinct cue ('c1' vs 'c2') MUST be rejected
    c1 = lib.record(
        _lesson(task_id="b1", cue="c1", lesson="Always isolate retry clocks explicitly."),
        task_seq=3,
        surface=surf,
        leak=_clean_leak(),
        now=t0 + el.TTL_SECONDS + 1,
    )
    assert c1.admitted is True
    c2 = lib.record(
        _lesson(task_id="b2", cue="c2", lesson="Always isolate retry clocks explicitly."),
        task_seq=4,
        surface=surf,
        leak=_clean_leak(),
        now=t0 + el.TTL_SECONDS + 2,
    )
    assert c2.admitted is False and c2.reason in ("duplicate_lesson_body", "gate9_collision")

    # RC-062: incremental _persist must NOT rewrite untouched component markdown files
    c1_md = tmp_path / "lib" / "agg" / "components" / "web_pom" / f"{c1.entry_id}.md"
    old_ns = 1_700_000_000_000_000_000
    os.utime(c1_md, ns=(old_ns, old_ns))
    c3 = lib.record(
        _lesson(task_id="b3", cue="totally different cue", lesson="Prefer explicit schema field checks on HTTP endpoints."),
        task_seq=5,
        surface=surf,
        leak=_clean_leak(),
        now=t0 + el.TTL_SECONDS + 3,
    )
    assert c3.admitted is True
    assert c1_md.stat().st_mtime_ns == old_ns

    # RC-063: propose_probe_compose injects retrieved lessons into pack/library/, passes retrieved_lessons kwarg,
    # records extracted causal lessons, and verifies cache prefix anchor
    pack = evidence_tree.build_evidence_tree(tmp_path / "ctx", "t-w407", sections={"task": {"g.md": "check\n"}})
    seen_lessons: list[tuple[el.LibraryEntry, ...]] = []

    def _proposer(
        role: str,
        replica: int,
        current: dict[str, str],
        attempt: int,
        *,
        retrieved_lessons: tuple[el.LibraryEntry, ...] = (),
    ) -> dict[str, str]:
        if role == "inv" and attempt == 0:
            seen_lessons.append(retrieved_lessons)
            return {"tools/harness/helper.py": "def ok() -> bool:\n    return bool(1)\n"}
        return {}

    base_tree = {
        "AGENTS.md": "## 0. PRECEDENCE\nRules.\n\n## 1. ALWAYS\nSafe.\n\n## 1.1 PRE-FLIGHT\nVerify.\n\n## 2. RECOMMENDED\nUse skill alpha.\n",
        "skills/alpha/SKILL.md": "---\nname: alpha\ndescription: Smoke.\n---\nUse tools/harness/helper.py.\n",
        "tools/harness/helper.py": "def ok() -> bool:\n    return True\n",
    }
    lib_loop = el.ExperienceLibrary(tmp_path / "loop_lib", loop_mode="agg")
    seed_adm = lib_loop.record(
        _lesson(task_id="seed-1", domain="web_pom", cue="locator hydration", lesson="Use web-first assertions for hydration."),
        task_seq=1,
        surface=surf,
        leak=_clean_leak(),
        now=t0,
    )
    assert seed_adm.admitted is True
    probes_map = {
        "base-1": loop.ProbeResult("base-1", True, True, True, 80.0),
        "inv-1": loop.ProbeResult("inv-1", True, True, True, 90.0),
        "dom-1": loop.ProbeResult("dom-1", True, True, True, 80.0),
        "compose-1": loop.ProbeResult("compose-1", True, True, True, 90.0),
    }
    ev = loop.propose_probe_compose(
        pack,
        budget_ledger.BudgetTracker("agg", k=1),
        surf,
        base_tree=base_tree,
        mode="agg",
        k=1,
        proposer_fn=_proposer,
        probe_fn=lambda lbl, _t: probes_map[lbl],
        library=lib_loop,
        domain="web_pom",
        cue="locator hydration",
        before_task_seq=5,
    )
    assert ev.retrieved_entry_ids == (seed_adm.entry_id,)
    assert seen_lessons and [e.entry_id for e in seen_lessons[0]] == [seed_adm.entry_id]
    assert (Path(pack.root_path) / "library" / f"{seed_adm.entry_id}.md").is_file()
    assert ev.recorded_entry_ids
    assert ev.cache_prefix_verified is True

    # Missing ## 1.1 sets cache_prefix_verified=False
    ev_no_prefix = loop.propose_probe_compose(
        pack,
        budget_ledger.BudgetTracker("agg", k=1),
        surf,
        base_tree={**base_tree, "AGENTS.md": "## 0. PRECEDENCE\nRules.\n"},
        mode="agg",
        k=1,
        probe_fn=lambda lbl, _t: probes_map[lbl],
    )
    assert ev_no_prefix.cache_prefix_verified is False

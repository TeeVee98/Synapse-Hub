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


def test_w4_05_mutant_killers_for_merge_and_adapter_qa(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Strengthen assertions for W4-05 _merge_surface_diff, stop-early improvement, _resolve_sandbox_base, default_qa_runner, and _default_exec."""
    import sys
    import tempfile
    from tools.harness import adapter_qa

    # _merge_surface_diff removes keys deleted by a branch
    seed = {"a.py": "1", "del.py": "old"}
    inv = {"a.py": "1"}  # deleted del.py
    dom = {"a.py": "1", "del.py": "old", "b.md": "dom"}
    merged = loop._merge_surface_diff(seed, inv, dom)
    assert "del.py" not in merged and merged["b.md"] == "dom"

    # propose_probe_compose does NOT stop early when compose-1 improves over base-1 (or base mutation_score is None)
    pack = et.build_evidence_tree(tmp_path / "ctx_imp", "t-imp", sections={"task": {"g.md": "ok\n"}})
    base_tree = {
        "AGENTS.md": "## 0. PRECEDENCE\nRules.\n",
        "skills/alpha/SKILL.md": "---\nname: alpha\ndescription: Smoke.\n---\nUse tools/harness/helper.py.\n",
        "tools/harness/helper.py": "def ok() -> bool:\n    return True\n",
    }
    imp_res = loop.propose_probe_compose(
        pack,
        budget_ledger.BudgetTracker("agg", k=2, max_keep_base_streak=1),
        _surface(),
        base_tree=base_tree,
        mode="agg",
        k=2,
        probe_fn=lambda lbl, _t: adapter_qa.ProbeResult(lbl, True, True, True, 95.0 if lbl.startswith("compose-") else 85.0),
    )
    assert len(imp_res.finals) == 2

    none_base_res = loop.propose_probe_compose(
        pack,
        budget_ledger.BudgetTracker("agg", k=2, max_keep_base_streak=1),
        _surface(),
        base_tree=base_tree,
        mode="agg",
        k=2,
        probe_fn=lambda lbl, _t: adapter_qa.ProbeResult(lbl, True, True, True, None if lbl.startswith("base-") else 85.0),
    )
    assert len(none_base_res.finals) == 2

    # _resolve_sandbox_base returns None for short temp and very long temp whose parent is also too long
    monkeypatch.setattr(tempfile, "gettempdir", lambda: "C:/t")
    assert adapter_qa._resolve_sandbox_base(None) is None
    monkeypatch.setattr(tempfile, "gettempdir", lambda: "C:/" + ("x" * 100) + "/sub")
    assert adapter_qa._resolve_sandbox_base(None) is None
    monkeypatch.undo()

    # default_qa_runner empty tree and syntax error set all tri-state booleans False
    empty_out = adapter_qa.default_qa_runner("b", {}, {}, {"root": tmp_path})
    assert empty_out["passed"] is False and empty_out["pytest_ok"] is False and empty_out["verify_ok"] is False
    syn_out = adapter_qa.default_qa_runner("b", {"bad.py": "def (:\n"}, {}, {"root": tmp_path})
    assert syn_out["passed"] is False and syn_out["pytest_ok"] is False and syn_out["verify_ok"] is False

    # _default_exec preserves stdout and stderr
    rc, out, err = adapter_qa._default_exec(
        [sys.executable, "-c", "import sys; sys.stdout.write('ok_out'); sys.stderr.write('ok_err')"],
        tmp_path,
        {},
        5.0,
    )
    assert rc == 0 and out == "ok_out" and err == "ok_err"


def test_w4_07_mutant_killers_expired_unlink_persist_and_cap_overflow(tmp_path: Path) -> None:
    """Kill remaining W4-07 survivors in experience_library.py (expired unlink, persist on non-admit, cap overflow)."""
    surf = _surface()
    clean = leak_tripwire.LeakVerdict(clean=True, hits=(), mode="full")
    t0 = 1_700_000_000

    # (a) Confounded record triggers unlink/persist of expired entry
    lib_a = el.ExperienceLibrary(tmp_path / "lib_a", loop_mode="agg")
    exp_a = lib_a.record(_make_lesson(1, lesson_text="Expired body a."), task_seq=1, surface=surf, leak=clean, now=t0)
    md_a = tmp_path / "lib_a" / "agg" / "components" / "web_pom" / f"{exp_a.entry_id}.md"
    assert md_a.is_file()
    lib_a.record(_make_lesson(2, verdict="confounded", component=""), task_seq=2, surface=surf, leak=clean, now=t0 + el.TTL_SECONDS)
    assert not md_a.exists()
    assert exp_a.entry_id not in (tmp_path / "lib_a" / "agg" / "entries.json").read_text(encoding="utf-8")

    # (b) Unadmitted record (verifier_backed=False) triggers persist of expired entry
    lib_b = el.ExperienceLibrary(tmp_path / "lib_b", loop_mode="agg")
    exp_b = lib_b.record(_make_lesson(1, lesson_text="Expired body b."), task_seq=1, surface=surf, leak=clean, now=t0)
    md_b = tmp_path / "lib_b" / "agg" / "components" / "web_pom" / f"{exp_b.entry_id}.md"
    lib_b.record(_make_lesson(2, lesson_text="Unverified."), task_seq=2, surface=surf, leak=clean, verifier_backed=False, now=t0 + el.TTL_SECONDS)
    assert not md_b.exists()
    assert exp_b.entry_id not in (tmp_path / "lib_b" / "agg" / "entries.json").read_text(encoding="utf-8")

    # (c) duplicate_entry AND (d) duplicate_lesson_body trigger persist of expired entry
    lib_c = el.ExperienceLibrary(tmp_path / "lib_c", loop_mode="agg")
    exp_c = lib_c.record(_make_lesson(1, lesson_text="Expired body c."), task_seq=1, surface=surf, leak=clean, now=t0)
    md_c = tmp_path / "lib_c" / "agg" / "components" / "web_pom" / f"{exp_c.entry_id}.md"
    kept_c = lib_c.record(_make_lesson(2, cue="shared cue", lesson_text="Active body c."), task_seq=2, surface=surf, leak=clean, now=t0 + 10)
    dup_res = lib_c.record(_make_lesson(3, cue="shared cue", lesson_text="Active body c."), task_seq=3, surface=surf, leak=clean, now=t0 + el.TTL_SECONDS)
    assert dup_res.reason == "duplicate_entry"
    assert not md_c.exists()
    assert exp_c.entry_id not in (tmp_path / "lib_c" / "agg" / "entries.json").read_text(encoding="utf-8")
    assert kept_c.entry_id in (tmp_path / "lib_c" / "agg" / "entries.json").read_text(encoding="utf-8")

    lib_d = el.ExperienceLibrary(tmp_path / "lib_d", loop_mode="agg")
    exp_d = lib_d.record(_make_lesson(1, lesson_text="Expired body d."), task_seq=1, surface=surf, leak=clean, now=t0)
    md_d = tmp_path / "lib_d" / "agg" / "components" / "web_pom" / f"{exp_d.entry_id}.md"
    lib_d.record(_make_lesson(2, cue="cue one", lesson_text="Shared active body d."), task_seq=2, surface=surf, leak=clean, now=t0 + 10)
    bdup_res = lib_d.record(_make_lesson(3, cue="cue two", lesson_text="Shared active body d."), task_seq=3, surface=surf, leak=clean, now=t0 + el.TTL_SECONDS)
    assert bdup_res.reason == "duplicate_lesson_body"
    assert not md_d.exists()
    assert exp_d.entry_id not in (tmp_path / "lib_d" / "agg" / "entries.json").read_text(encoding="utf-8")

    # Cap overflow unlinks oldest component markdown while keeping newest 2
    lib_cap = el.ExperienceLibrary(tmp_path / "lib_cap", loop_mode="agg", max_entries=2)
    ids = [
        lib_cap.record(_make_lesson(i, cue=f"cap cue {i}", lesson_text=f"Cap distinct note number {i}."), task_seq=i, surface=surf, leak=clean, now=t0 + i).entry_id
        for i in (1, 2, 3)
    ]
    comp_dir = tmp_path / "lib_cap" / "agg" / "components" / "web_pom"
    assert not (comp_dir / f"{ids[0]}.md").exists()
    assert (comp_dir / f"{ids[1]}.md").is_file()
    assert (comp_dir / f"{ids[2]}.md").is_file()


def test_w4_08_mutant_killers_federation_and_double_replay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill remaining W4-08 survivors in federation.py and qa_optional_routes.py double-order replay."""
    from types import SimpleNamespace
    from tools.harness import federation as fed
    from tools.orchestration import qa_optional_routes

    assert fed.FederationBundle("b", 0, 0, "d").leaks_rejected == 0
    imp = fed.import_anonymized_bundle(
        {"bundle_id": "fed-nc", "lessons": [{"entry_id": "e1", "domain": "web_pom", "cue": "c", "lesson": "ok", "evidence": "e"}]},
        surface=_surface(),
        target_project="p",
        opt_in=True,
        verify_digest=False,
    )
    assert imp.lesson_count == 1 and imp.executables_rejected == 0 and imp.leaks_rejected == 0

    args = SimpleNamespace(library_action="replay", loop_mode="agg", domain=None, prefix_limit=None, library_root=".synapse/runtime/harness_library")
    seq_calls = iter([
        loop.ReplayBound(1, 0, True, index_digest="aaa", retrieval_sets={"a": ()}),
        loop.ReplayBound(1, 0, True, index_digest="bbb", retrieval_sets={"a": ()}),
    ])
    monkeypatch.setattr(loop, "replay_library_stream", lambda *a, **kw: next(seq_calls))
    res_dig, _ = qa_optional_routes._run_harness_library(args, tmp_path)
    assert res_dig["valid"] is False

    fwd_leak = iter([
        loop.ReplayBound(1, 1, True, index_digest="aaa", retrieval_sets={"a": ()}),
        loop.ReplayBound(1, 0, True, index_digest="aaa", retrieval_sets={"a": ()}),
    ])
    monkeypatch.setattr(loop, "replay_library_stream", lambda *a, **kw: next(fwd_leak))
    assert qa_optional_routes._run_harness_library(args, tmp_path)[0]["valid"] is False

    rev_leak = iter([
        loop.ReplayBound(1, 0, True, index_digest="aaa", retrieval_sets={"a": ()}),
        loop.ReplayBound(1, 1, True, index_digest="aaa", retrieval_sets={"a": ()}),
    ])
    monkeypatch.setattr(loop, "replay_library_stream", lambda *a, **kw: next(rev_leak))
    assert qa_optional_routes._run_harness_library(args, tmp_path)[0]["valid"] is False

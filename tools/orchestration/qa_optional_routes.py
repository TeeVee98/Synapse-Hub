# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Optional qa CLI route implementations for harness evolution and global knowledge network."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from tools.orchestration.qa_routes import _optional_module


_DEFAULT_ALWAYS_ON_MAX = 16384


def _resolve_always_on_max(root: Path) -> int:
    import json

    cfg_path = root / "synapse.config.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return _DEFAULT_ALWAYS_ON_MAX
        if isinstance(cfg, dict) and isinstance(cfg.get("harness"), dict):
            raw = cfg["harness"].get("always_on_max")
            if not isinstance(raw, bool) and isinstance(raw, int) and raw >= 1:
                return raw
    return _DEFAULT_ALWAYS_ON_MAX


def _collect_repo_harness_surface(root: Path, *, max_files: int = 200, max_bytes: int = 1024 * 1024) -> dict[str, str]:
    tree: dict[str, str] = {}
    total_bytes = 0
    candidates: list[Path] = []
    agents_md = root / "AGENTS.md"
    if agents_md.is_file() and not agents_md.is_symlink():
        candidates.append(agents_md)
    harness_dir = root / "tools" / "harness"
    if harness_dir.is_dir():
        for full in sorted(harness_dir.rglob("*.py")):
            if not full.is_symlink() and full.is_file() and "__pycache__" not in full.parts:
                candidates.append(full)
    for full in candidates:
        if len(tree) >= max_files:
            raise ValueError(f"Harness surface exceeds file limit ({max_files})")
        raw = full.read_bytes()
        total_bytes += len(raw)
        if total_bytes > max_bytes:
            raise ValueError(f"Harness surface exceeds byte limit ({max_bytes})")
        tree[full.relative_to(root).as_posix()] = raw.decode("utf-8", errors="replace")
    return tree


def _collect_harness_tree(surface_dir: Path, *, max_files: int = 200, max_bytes: int = 1024 * 1024) -> dict[str, str]:
    import os

    skip = {".git", ".synapse", "node_modules", "__pycache__", ".venv", "venv"}
    tree: dict[str, str] = {}
    total_bytes = 0
    for base, dirs, files in os.walk(surface_dir):
        dirs[:] = sorted(d for d in dirs if d not in skip and not d.startswith("."))
        for fname in sorted(files):
            if len(tree) >= max_files:
                raise ValueError(f"Harness surface exceeds file limit ({max_files})")
            full = Path(base) / fname
            if full.is_symlink() or not full.is_file():
                continue
            raw = full.read_bytes()
            total_bytes += len(raw)
            if total_bytes > max_bytes:
                raise ValueError(f"Harness surface exceeds byte limit ({max_bytes})")
            rel = full.relative_to(surface_dir).as_posix()
            tree[rel] = raw.decode("utf-8", errors="replace")
    return tree


def _run_harness_evolve(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    import os
    import tempfile
    adapter_qa = _optional_module("tools.harness.adapter_qa", "qa harness evolve")
    budget_ledger = _optional_module("tools.harness.budget_ledger", "qa harness evolve")
    evidence_tree = _optional_module("tools.harness.evidence_tree", "qa harness evolve")
    loop = _optional_module("tools.harness.loop", "qa harness evolve")
    selection = _optional_module("tools.harness.selection", "qa harness evolve")
    surface = _optional_module("tools.harness.surface", "qa harness evolve")

    k = int(getattr(args, "k", 1))
    if isinstance(getattr(args, "k", 1), bool) or not (1 <= k <= 4):
        raise ValueError("k must be an integer between 1 and 4")
    loop_mode = str(getattr(args, "loop_mode", "agg") or "agg")
    if loop_mode not in ("agg", "seq"):
        raise ValueError(f"Unsupported loop mode: {loop_mode}")
    max_cost = float(getattr(args, "max_cost_usd", 1.0))
    if max_cost < 0.0:
        raise ValueError("max_cost_usd must be non-negative")
    seed = int(getattr(args, "seed", 42))
    want_live = bool(getattr(args, "live", False))
    want_dry = bool(getattr(args, "dry_run", False))
    if want_live and want_dry:
        raise ValueError("Cannot combine --live and --dry-run")
    if want_live:
        if os.environ.get("SYNAPSE_HARNESS_EVOLVE", "").strip() != "1":
            raise ValueError("Live harness evolution requires both --live and SYNAPSE_HARNESS_EVOLVE=1")
        raise ValueError("Live harness evolution requires a configured provider adapter")

    spec = surface.SurfaceSpec(
        name="dry-run-surface",
        always_on_paths=("AGENTS.md",),
        skill_roots=("skills",),
        script_roots=("tools/harness",),
        always_on_max=4096,
    )
    base_tree = {
        "AGENTS.md": "## 0. PRECEDENCE\nRules.\n\n## 1. ALWAYS\nSafe.\n\n## 1.1 PRE-FLIGHT\nCheck.\n\n## 2. RECOMMENDED\nUse skill alpha.\n",
        "skills/alpha/SKILL.md": "---\nname: alpha\ndescription: Smoke.\n---\nUse tools/harness/helper.py.\n",
        "tools/harness/helper.py": "def ok() -> bool:\n    return True\n",
    }
    tracker = budget_ledger.BudgetTracker(loop_mode, k=k, max_cost_usd=max_cost)
    with tempfile.TemporaryDirectory() as tmp_dir:
        pack = evidence_tree.build_evidence_tree(
            Path(tmp_dir),
            "dry-run",
            sections={"task": {"goal.md": "Verify harness dry-run.\n"}},
        )

        def _dry_probe(lbl: str, tree: dict[str, str]) -> Any:
            out = adapter_qa.default_qa_runner(lbl, tree, {}, {"root": Path(tmp_dir)})
            return adapter_qa.ProbeResult(
                label=lbl,
                passed=out.get("passed"),
                pytest_ok=out.get("pytest_ok"),
                verify_ok=out.get("verify_ok"),
                mutation_score=out.get("mutation_score"),
                error=str(out.get("error") or ""),
            )

        ev = loop.propose_probe_compose(
            pack, tracker, spec, base_tree=base_tree, mode=loop_mode, k=k, probe_fn=_dry_probe,
        )
    scores = [
        selection.CandidateScore(
            label=lbl,
            is_base=lbl.startswith("base-"),
            verify_ok=pr.verify_ok,
            pytest_ok=pr.pytest_ok,
            mutation_score=pr.mutation_score,
        )
        for lbl, pr in sorted((ev.probes or {}).items())
    ]
    verdict = selection.select_best_candidate(scores, seed=seed, min_mutation=80.0)
    payload: dict[str, Any] = {
        "op": "evolve",
        "dry_run": True,
        "valid": True,
        "evolution_run": {
            "mode": ev.mode,
            "k": ev.k,
            "finals": list(ev.finals),
            "fell_back": list(ev.fell_back),
            "diversity_jaccard": ev.diversity_jaccard,
            "retries_preserved": ev.retries_preserved,
            "cache_prefix_verified": ev.cache_prefix_verified,
        },
        "budget_ledger": asdict(ev.budget) if ev.budget is not None else {},
        "selection_verdict": asdict(verdict),
    }
    return payload, 0


def _build_demo_replay_tasks(
    domain: str | None,
    causal_reflector: Any,
    prompt_packs: Any,
) -> list[dict[str, Any]]:
    base_ts = 1_700_000_000
    sample_tasks: list[dict[str, Any]] = []
    domains = (str(domain),) if domain else prompt_packs.VALID_DOMAINS
    for idx, dom in enumerate(domains, 1):
        les = causal_reflector.CausalLesson(
            task_id=f"demo-{idx}",
            verdict="helped",
            cue=f"{dom} baseline check",
            lesson=f"Isolated {dom} adjustment stabilized verification outcome.",
            evidence="verdict=helped; components=1; tier1=pass->pass; delta_pts=+2.0; status=adopted",
            domain=dom,
            component="tools/harness/helper.py",
            candidate_label="inv-1",
            isolated=True,
            delta_mutation=2.0,
            adopted=True,
            source_hash=f"{idx:016x}",
        )
        sample_tasks.append({"task_seq": idx, "lesson": les, "now": base_ts + idx})
    conf_idx = len(sample_tasks) + 1
    sample_tasks.append({
        "task_seq": conf_idx,
        "lesson": causal_reflector.CausalLesson(
            task_id=f"demo-{conf_idx}",
            verdict="confounded",
            cue="mixed multi edit",
            lesson="Multi-component change lacks isolated proof.",
            evidence="verdict=confounded; components=2; tier1=pass->pass; delta_pts=+1.0; status=adopted",
            domain=domains[0],
            component="",
            candidate_label="compose-1",
            isolated=False,
            delta_mutation=1.0,
            adopted=True,
            source_hash=f"{conf_idx:016x}",
        ),
        "now": base_ts + conf_idx,
    })
    return sample_tasks


def _run_harness_library(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    import tempfile
    causal_reflector = _optional_module("tools.harness.causal_reflector", "qa harness library")
    experience_library = _optional_module("tools.harness.experience_library", "qa harness library")
    loop = _optional_module("tools.harness.loop", "qa harness library")
    prompt_packs = _optional_module("tools.harness.prompt_packs", "qa harness library")
    surface = _optional_module("tools.harness.surface", "qa harness library")
    from tools.orchestration.qa_execution import confined

    action = str(getattr(args, "library_action", "list") or "list")
    if action not in ("list", "prune", "replay"):
        raise ValueError(f"Unsupported library action: {action}")
    loop_mode = str(getattr(args, "loop_mode", "agg") or "agg")
    if loop_mode not in ("agg", "seq"):
        raise ValueError(f"Unsupported loop mode: {loop_mode}")
    domain = getattr(args, "domain", None)
    if domain is not None:
        prompt_packs.get_prompt_pack(str(domain))
    prefix_limit = getattr(args, "prefix_limit", None)
    if prefix_limit is not None and (isinstance(prefix_limit, bool) or not isinstance(prefix_limit, int) or prefix_limit < 1):
        raise ValueError("prefix_limit must be a positive integer")
    rel_lib = str(getattr(args, "library_root", ".synapse/runtime/harness_library") or ".synapse/runtime/harness_library")
    lib_root = confined(root, rel_lib)

    if action == "replay":
        surf = surface.SurfaceSpec(
            name="cli-replay-surface",
            always_on_paths=("AGENTS.md",),
            skill_roots=("skills",),
            script_roots=("tools/harness",),
            always_on_max=4096,
        )
        sample_tasks = _build_demo_replay_tasks(domain, causal_reflector, prompt_packs)
        with tempfile.TemporaryDirectory() as tmp_dir:
            rb_fwd = loop.replay_library_stream(sample_tasks, library_root=Path(tmp_dir) / "fwd", surface=surf, loop_mode=loop_mode)
            rb_rev = loop.replay_library_stream(list(reversed(sample_tasks)), library_root=Path(tmp_dir) / "rev", surface=surf, loop_mode=loop_mode)
        double_ok = (
            rb_fwd.leaked_future == 0
            and rb_rev.leaked_future == 0
            and rb_fwd.deterministic
            and rb_rev.deterministic
            and rb_fwd.index_digest == rb_rev.index_digest
            and rb_fwd.retrieval_sets == rb_rev.retrieval_sets
        )
        return {
            "op": "library",
            "library_action": "replay",
            "valid": double_ok,
            "replay_bound": asdict(rb_fwd),
        }, 0

    entries_file = lib_root / loop_mode / "entries.json"
    if not entries_file.is_file():
        return {
            "op": "library",
            "library_action": action,
            "valid": True,
            "library": {
                "loop_mode": loop_mode,
                "library_root": rel_lib,
                "index_exists": False,
                "entry_count": 0,
                "removed": 0,
            },
            "entries": [],
        }, 0

    lib = experience_library.ExperienceLibrary(lib_root, loop_mode=loop_mode)
    removed = lib.prune() if action == "prune" else 0
    rows = lib.retain(prefix_limit) if prefix_limit is not None else lib.retain(10**12)
    if domain is not None:
        rows = tuple(r for r in rows if r.domain == domain)
    return {
        "op": "library",
        "library_action": action,
        "valid": True,
        "library": {
            "loop_mode": loop_mode,
            "library_root": rel_lib,
            "index_exists": (lib_root / loop_mode / "INDEX.md").is_file(),
            "entry_count": len(rows),
            "removed": removed,
        },
        "entries": [asdict(r) for r in rows],
    }, 0


def _run_harness_report(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    import json
    import math
    from tools.orchestration.qa_execution import confined

    runs_rel = getattr(args, "runs_file", None)
    runs: list[dict[str, Any]] = []
    if runs_rel:
        runs_path = confined(root, str(runs_rel))
        if not runs_path.is_file():
            raise ValueError(f"Missing harness runs file: {runs_rel}")
        loaded = json.loads(runs_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, list):
            raise ValueError("Harness runs file must contain a JSON array")
        runs = [item for item in loaded if isinstance(item, dict)]

    total = len(runs)
    fell_back_count = sum(1 for r in runs if bool(r.get("fell_back")))
    keep_base_count = sum(1 for r in runs if bool(r.get("keep_base")))
    unscored_none_count = 0
    k1_deltas: list[float] = []
    units_seen: set[str] = set()
    ratio_seen = False
    pct_seen = False
    for r in runs:
        unit_raw = str(r.get("unit", "") or "").strip().lower()
        if unit_raw:
            units_seen.add(unit_raw)
        score = r.get("mutation_score")
        delta = r.get("delta_mutation")
        if (
            score is None
            or delta is None
            or r.get("verify_ok") is None
            or r.get("pytest_ok") is None
        ):
            unscored_none_count += 1
            continue
        if (
            isinstance(score, bool)
            or not isinstance(score, (int, float))
            or not math.isfinite(float(score))
            or isinstance(delta, bool)
            or not isinstance(delta, (int, float))
            or not math.isfinite(float(delta))
        ):
            unscored_none_count += 1
            continue
        val = float(delta)
        if 0.0 < abs(val) <= 1.0 and unit_raw in ("ratio", "proportion", ""):
            ratio_seen = True
        elif abs(val) > 1.0:
            pct_seen = True
        k_raw = r.get("k", 1)
        if not isinstance(k_raw, bool) and k_raw == 1:
            k1_deltas.append(val)

    warnings: list[str] = []
    if len(units_seen) > 1:
        warnings.append(f"Mixed units declared across runs: {', '.join(sorted(units_seen))}")
    if ratio_seen and pct_seen:
        warnings.append("Possible mixed proportion (0..1) and percentage-point (>1) deltas detected")

    noise_floor = round(max(k1_deltas) - min(k1_deltas), 4) if len(k1_deltas) >= 2 else None
    report = {
        "runs_evaluated": total,
        "fell_back_count": fell_back_count,
        "fell_back_rate": round(fell_back_count / total, 4) if total else 0.0,
        "keep_base_count": keep_base_count,
        "keep_base_rate": round(keep_base_count / total, 4) if total else 0.0,
        "unscored_none_count": unscored_none_count,
        "k1_scored_count": len(k1_deltas),
        "k1_noise_floor_pt": noise_floor,
        "mixed_unit_warnings": warnings,
    }
    return {"op": "report", "valid": True, "harness_report": report}, 0


def _run_harness_promote(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    import json
    import os
    promotion_bridge = _optional_module("tools.harness.promotion_bridge", "qa harness promote")
    from tools.orchestration.qa_execution import confined

    draft_rel = getattr(args, "draft_file", None)
    if not draft_rel:
        raise ValueError("qa harness promote requires --draft-file")
    draft_path = confined(root, str(draft_rel))
    if not draft_path.is_file():
        raise ValueError(f"Missing promotion draft file: {draft_rel}")
    raw = json.loads(draft_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Promotion draft file must contain a JSON object")
    draft = promotion_bridge.PromotionDraft(
        draft_id=str(raw.get("draft_id", "")),
        candidate_digest=str(raw.get("candidate_digest", "")),
        policy_hash=str(raw.get("policy_hash", "")),
        receipt_hmac=str(raw.get("receipt_hmac", "")),
        changed_files=tuple(str(p) for p in raw.get("changed_files", ())),
        contains_executable_plugin_or_hook=bool(raw.get("contains_executable_plugin_or_hook", False)),
        source_sha=str(raw.get("source_sha", "")),
        solo_receipt_digest=str(raw.get("solo_receipt_digest", "")),
        pr_title=str(raw.get("pr_title", "")),
        pr_body=str(raw.get("pr_body", "")),
        draft_only=bool(raw.get("draft_only", True)),
    )
    key = os.environ.get("SYNAPSE_PROMOTION_HMAC_KEY", "").encode("utf-8")
    exp_policy = str(getattr(args, "policy_hash", "") or "") or None
    ok, reasons = promotion_bridge.verify_promotion_draft(draft, hmac_key=key, expected_policy_hash=exp_policy)
    return {
        "op": "promote",
        "valid": ok,
        "promotion_check": {
            "draft_id": draft.draft_id,
            "draft_only": draft.draft_only,
            "auto_merged": False,
            "reasons": list(reasons),
        },
    }, (0 if ok else 2)


def _run_harness_federate(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    import json
    federation = _optional_module("tools.harness.federation", "qa harness federate")
    surface = _optional_module("tools.harness.surface", "qa harness federate")
    from tools.orchestration.qa_execution import confined

    if not bool(getattr(args, "opt_in", False)):
        raise ValueError("qa harness federate requires explicit --opt-in")
    bundle_rel = getattr(args, "bundle_file", None)
    if not bundle_rel:
        raise ValueError("qa harness federate requires --bundle-file")
    bundle_path = confined(root, str(bundle_rel))
    if not bundle_path.is_file():
        raise ValueError(f"Missing federation bundle file: {bundle_rel}")
    raw = json.loads(bundle_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Federation bundle file must contain a JSON object")
    surf = surface.SurfaceSpec("federate-cli", ("AGENTS.md",), ("skills",), ("tools/harness",), always_on_max=4096)
    target = str(getattr(args, "project", "local") or "local")
    imported = federation.import_anonymized_bundle(raw, surface=surf, target_project=target, opt_in=True)
    if imported.lesson_count > 0:
        import re
        safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", imported.bundle_id).strip("._") or imported.digest_sha256[:16]
        q_dir = confined(root, ".synapse/runtime/harness_library/quarantine")
        q_dir.mkdir(parents=True, exist_ok=True)
        q_path = q_dir / f"{safe_id}.json"
        q_path.write_bytes((json.dumps(asdict(imported), indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return {
        "op": "federate",
        "valid": True,
        "federation": asdict(imported),
    }, 0


def _run_harness_pilot(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    import json
    import math
    from tools.orchestration.qa_execution import confined
    harness_pilot = _optional_module("tools.report.harness_pilot", "qa harness pilot")

    manifest_rel = getattr(args, "manifest_file", None)
    if not manifest_rel:
        raise ValueError("qa harness pilot requires --manifest-file")
    manifest_path = confined(root, str(manifest_rel))
    if not manifest_path.is_file():
        raise ValueError(f"Missing pilot manifest file: {manifest_rel}")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Pilot manifest file must contain a JSON object")
    rep = harness_pilot.evaluate_pilot_manifest(raw)
    return {
        "op": "pilot",
        "valid": rep.verdict == "ALLOW",
        "pilot_report": asdict(rep),
    }, (0 if rep.verdict == "ALLOW" else 2)


def run_harness(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Read-only inspection, validation, dry-run evolution, library, report, and governance ops."""
    from dataclasses import asdict
    from tools.orchestration.qa_execution import confined

    try:
        leak_tripwire = _optional_module("tools.harness.leak_tripwire", "qa harness")
        runmark = _optional_module("tools.harness.runmark", "qa harness")
        surface = _optional_module("tools.harness.surface", "qa harness")
    except ValueError as exc:
        raise ValueError("qa harness requires the full Synapse Hub installation with tools/harness") from exc

    op = str(getattr(args, "harness_op", "inspect") or "inspect")
    if op == "evolve":
        return _run_harness_evolve(args, root)
    if op == "library":
        return _run_harness_library(args, root)
    if op == "report":
        return _run_harness_report(args, root)
    if op == "promote":
        return _run_harness_promote(args, root)
    if op == "federate":
        return _run_harness_federate(args, root)
    if op == "pilot":
        return _run_harness_pilot(args, root)
    if op not in ("inspect", "validate"):
        raise ValueError(f"Unsupported harness operation: {op}")
    rel_root = str(getattr(args, "surface_root", ".") or ".")
    target_dir = root.resolve() if rel_root in (".", "") else confined(root, rel_root)
    if not target_dir.is_dir():
        raise ValueError(f"Missing harness surface directory: {rel_root}")
    policy_hash = str(getattr(args, "policy_hash", "v8.1.0-default") or "").strip()
    mode = str(getattr(args, "mode", "full") or "full")
    if target_dir == root.resolve() and (target_dir / "tools" / "harness").is_dir():
        tree = _collect_repo_harness_surface(target_dir)
    else:
        tree = _collect_harness_tree(target_dir)
    ident = runmark.compute_run_identity(tree, {"op": op, "surface_root": rel_root}, policy_hash)
    leak = leak_tripwire.scan_tree_for_leaks(tree, mode=mode)
    hs_contract = surface.HarnessSurface(name=target_dir.name or "surface", always_on_max=_resolve_always_on_max(root))
    surface_errors: list[str] = []
    census: dict[str, int] = {"files": len(tree), "always_on_chars": 0, "skills": 0, "scripts": 0}
    try:
        census = surface.validate_surface(hs_contract, tree)
    except surface.SurfaceViolationError as exc:
        surface_errors.append(str(exc))
    valid = not surface_errors and leak.clean
    payload: dict[str, Any] = {
        "op": op,
        "valid": valid,
        "harness_surface": {**census, "errors": surface_errors},
        "run_identity": asdict(ident),
        "leak_verdict": asdict(leak),
    }
    return payload, (0 if (valid or op == "inspect") else 2)




def _render_network(net: dict[str, Any]) -> str:
    return (
        f"QA network {net.get('operation', 'status')}  "
        f"mode={net.get('mode', 'private')}  provider={net.get('provider', 'local')}  "
        f"state={net.get('state', 'private')}  reason={net.get('reason_code', 'ok')}"
    )


def _load_network_policy(args: Any, root: Path) -> Any:
    import json
    network_policy = _optional_module("tools.orchestration.network_policy", "qa network")
    from tools.orchestration.qa_execution import confined

    pol_rel = getattr(args, "policy_file", None)
    if not pol_rel:
        return network_policy.resolve_sharing_policy(None)
    pol_path = confined(root, str(pol_rel))
    if not pol_path.is_file():
        return network_policy.resolve_sharing_policy(None)
    raw = json.loads(pol_path.read_text(encoding="utf-8"))
    return network_policy.resolve_sharing_policy(raw if isinstance(raw, dict) else None)


def _run_network_preview(args: Any, pol: Any, root: Path | None = None) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    import json
    network_bundle = _optional_module("tools.orchestration.network_bundle", "qa network preview")
    network_consent = _optional_module("tools.orchestration.network_consent", "qa network preview")
    from tools.orchestration.qa_execution import confined

    lesson_arg = getattr(args, "lesson", None)
    try:
        if lesson_arg:
            local_data: dict[str, Any] = {
                "domain": str(getattr(args, "domain", "web_pom") or "web_pom"),
                "trigger": str(getattr(args, "trigger", "after_list_refresh") or "after_list_refresh"),
                "check": str(getattr(args, "check", "repeat_permission_check") or "repeat_permission_check"),
                "expected": str(getattr(args, "expected", "forbidden_action_stays_denied") or "forbidden_action_stays_denied"),
                "support_band": str(getattr(args, "support_band", "single") or "single"),
            }
            if root is not None:
                lpath = confined(root, str(lesson_arg))
                if lpath.is_file():
                    loaded = json.loads(lpath.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        local_data = loaded
            card, proj_reason = network_bundle.project_lesson(str(lesson_arg), pol, local_lesson=local_data)
            if card is None:
                return _network_envelope("preview", pol, "rejected", proj_reason), 2
        else:
            card = network_bundle.LessonCard(
                schema=network_bundle.CATALOG_VERSION,
                domain=str(getattr(args, "domain", "web_pom") or "web_pom"),
                trigger=str(getattr(args, "trigger", "after_list_refresh") or "after_list_refresh"),
                check=str(getattr(args, "check", "repeat_permission_check") or "repeat_permission_check"),
                expected=str(getattr(args, "expected", "forbidden_action_stays_denied") or "forbidden_action_stays_denied"),
                support_band=str(getattr(args, "support_band", "single") or "single"),
            )
        audience = str(getattr(args, "audience", "community") or "community")
        vis = "private" if audience == "organization" else "public"
        repo_name = pol.audience_repo_id or ("TeeVee98/Synapse-Knowledge" if vis == "public" else "org/private-knowledge")
        preview = network_consent.build_disclosure_preview(
            card, pol, repository_full_name=repo_name, visibility=vis,
            account="local-user", attribution="local-user", branch="contrib/card-preview",
        )
    except (ValueError, OSError):
        return _network_envelope("preview", pol, "rejected", "invalid_or_unmapped_card"), 2
    return _network_envelope(
        "preview", pol, "preview_only", "offline_preview",
        card=asdict(card), digest=preview.digest, endpoint_id=preview.endpoint_id,
        visibility_warning=preview.visibility_warning, persistence_notice=preview.persistence_notice,
    ), 0


def _run_network_subscribe(args: Any, pol: Any) -> tuple[dict[str, Any], int]:
    network_bundle = _optional_module("tools.orchestration.network_bundle", "qa network subscribe")
    audience = str(getattr(args, "audience", "community") or "community").strip().lower()
    domain = str(getattr(args, "domain", "web_pom") or "web_pom").strip()
    if audience == "private":
        return _network_envelope("subscribe", pol, "rejected", "private_audience_not_subscribable"), 2
    if domain not in network_bundle.ALLOWED_DOMAINS:
        return _network_envelope("subscribe", pol, "rejected", "invalid_domain"), 2
    return _network_envelope(
        "subscribe", pol, "subscribed_receive_only", "receive_only_preference",
        mode=audience, domain=domain, receive=True, contribute=False,
    ), 0


def _run_network_submit(args: Any, pol: Any) -> tuple[dict[str, Any], int]:
    from datetime import datetime, timezone
    import json
    import os
    network_bundle = _optional_module("tools.orchestration.network_bundle", "qa network submit")
    network_consent = _optional_module("tools.orchestration.network_consent", "qa network submit")
    network_policy = _optional_module("tools.orchestration.network_policy", "qa network submit")
    grant_raw_path = os.environ.get("SYNAPSE_NETWORK_GRANT_PATH", "").strip()
    if not grant_raw_path or not network_policy.can_contribute(pol):
        return _network_envelope("submit", pol, "denied", "consent_or_policy_required"), 2
    gpath = Path(grant_raw_path)
    if not gpath.is_file():
        return _network_envelope("submit", pol, "denied", "consent_or_policy_required"), 2
    try:
        data = json.loads(gpath.read_text(encoding="utf-8"))
        card = network_bundle.LessonCard(**data["card"])
        g_raw = dict(data["grant"])
        g_raw["planned_writes"] = tuple(g_raw.get("planned_writes", ()))
        grant = network_consent.ContributionGrant(**g_raw)
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if network_consent.authorize_card(card, grant, now_utc, policy=pol):
            return _network_envelope("submit", pol, "ready_to_submit", "grant_verified", digest=grant.digest), 0
    except (OSError, ValueError, KeyError, TypeError):
        return _network_envelope("submit", pol, "denied", "consent_or_policy_required"), 2
    return _network_envelope("submit", pol, "denied", "consent_or_policy_required"), 2


def _run_network_pull(args: Any, pol: Any, root: Path) -> tuple[dict[str, Any], int]:
    from datetime import datetime, timezone
    import json
    import os
    network_client = _optional_module("tools.orchestration.network_client", "qa network pull")
    network_inbox = _optional_module("tools.orchestration.network_inbox", "qa network pull")
    network_policy = _optional_module("tools.orchestration.network_policy", "qa network pull")
    if not network_policy.can_receive(pol):
        return _network_envelope("pull", pol, "denied", "policy_receive_disabled"), 2
    rel_env = os.environ.get("SYNAPSE_NETWORK_RELEASE_DIR", "").strip()
    if not rel_env or not Path(rel_env).is_dir():
        return _network_envelope("pull", pol, "unavailable", "transport_not_configured"), 2
    rel_dir = Path(rel_env)
    domain = str(getattr(args, "domain", "web_pom") or "web_pom").strip()
    inbox = network_inbox.QuarantineInbox(root / ".synapse/runtime/network_inbox", project_scope="default")
    cursor = inbox.load_cursor(pol.mode, pol.audience_repo_id, domain)
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        batch = network_client.pull_signed_release(
            manifest_bytes=(rel_dir / "manifest.json").read_bytes(),
            signature_b64=(rel_dir / "manifest.sig").read_text(encoding="utf-8").strip(),
            revoked_bytes=(rel_dir / "revoked.json").read_bytes(),
            domain_assets={f"{domain}.json": (rel_dir / f"{domain}.json").read_bytes()},
            subscribed_domains=(domain,),
            pinned_keys=json.loads((rel_dir / "pinned_keys.json").read_text(encoding="utf-8")),
            cursor=cursor, inbox=inbox, now_utc=now_utc,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        return _network_envelope("pull", pol, "rejected", str(exc) or "invalid_release"), 2
    return _network_envelope(
        "pull", pol, "quarantined", "release_staged",
        accepted=batch.accepted, rejected=batch.rejected, sequence=batch.sequence,
    ), 0


def _run_network_verify(args: Any, pol: Any, root: Path) -> tuple[dict[str, Any], int]:
    from datetime import datetime, timezone
    import os
    experience_library = _optional_module("tools.harness.experience_library", "qa network verify")
    network_admission = _optional_module("tools.orchestration.network_admission", "qa network verify")
    network_bundle = _optional_module("tools.orchestration.network_bundle", "qa network verify")
    network_inbox = _optional_module("tools.orchestration.network_inbox", "qa network verify")
    item_dig = str(getattr(args, "item", "") or "").strip().lower()
    domain = str(getattr(args, "domain", "web_pom") or "web_pom").strip()
    inbox = network_inbox.QuarantineInbox(root / ".synapse/runtime/network_inbox", project_scope="default")
    rows = [r for r in inbox.list_quarantined(domain) if r.get("digest") == item_dig]
    if not rows:
        return _network_envelope("verify", pol, "unverified", "not_in_quarantine"), 1
    card = network_bundle.LessonCard(**rows[0]["card"])
    cursor = inbox.load_cursor(pol.mode, pol.audience_repo_id, domain)
    recipe = (lambda _c: True) if os.environ.get("SYNAPSE_NETWORK_RECIPE_OK", "").strip() == "1" else None
    lib = experience_library.ExperienceLibrary(root / ".synapse/runtime/harness_library", loop_mode="agg")
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    st = network_admission.admit_locally(
        card, f"cli:{item_dig[:12]}", cursor, policy=pol, inbox=inbox,
        recipe_runner=recipe, now_utc=now_utc, library=lib,
    )
    return _network_envelope("verify", pol, st.local_verdict, st.reason, digest=st.lesson_digest), (0 if st.usable else 1)


def _run_network_disable(pol: Any, root: Path) -> tuple[dict[str, Any], int]:
    inbox_root = root / ".synapse/runtime/network_inbox"
    if inbox_root.is_dir():
        network_inbox = _optional_module("tools.orchestration.network_inbox", "qa network disable")
        network_inbox.QuarantineInbox(inbox_root, project_scope="default").clear_all()
    lib_root = root / ".synapse/runtime/harness_library"
    if lib_root.is_dir():
        experience_library = _optional_module("tools.harness.experience_library", "qa network disable")
        experience_library.ExperienceLibrary(lib_root, loop_mode="agg").clear_network_refs()
    return _network_envelope("disable", pol, "disabled", "network_disabled", mode="private", provider="local"), 0


def _network_envelope(
    operation: str,
    pol: Any,
    state: str,
    reason: str,
    **extra: Any,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "operation": operation,
        "mode": extra.pop("mode", pol.mode),
        "provider": extra.pop("provider", pol.provider),
        "state": state,
        "reason_code": reason,
    }
    body.update(extra)
    return {"network_v1": body}


def run_network(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Explicit Global Knowledge Network CLI dispatcher keeping Private defaults offline."""
    import os
    network_client = _optional_module("tools.orchestration.network_client", "qa network")

    op = str(getattr(args, "network_op", "status") or "status")
    pol = _load_network_policy(args, root)
    if op == "status":
        reason = "private_default" if pol.mode == "private" else "policy_loaded"
        return _network_envelope("status", pol, pol.mode, reason, receive=pol.receive, contribute=pol.contribute), 0
    if op == "preview":
        return _run_network_preview(args, pol, root)
    if op == "subscribe":
        return _run_network_subscribe(args, pol)
    if op == "submit":
        return _run_network_submit(args, pol)
    if op == "pull":
        return _run_network_pull(args, pol, root)
    if op == "verify":
        return _run_network_verify(args, pol, root)
    if op == "withdraw":
        owner_auth = os.environ.get("SYNAPSE_NETWORK_OWNER_AUTHORIZED", "").strip() == "1"
        try:
            rcpt = network_client.request_withdrawal(
                str(getattr(args, "receipt", "") or ""), policy=pol, owner_authorized=owner_auth, sequence=1,
            )
        except PermissionError:
            return _network_envelope("withdraw", pol, "denied", "owner_authorization_required"), 2
        return _network_envelope("withdraw", pol, rcpt.state, rcpt.reason), 0
    if op == "disable":
        return _run_network_disable(pol, root)
    raise ValueError(f"Unsupported network operation: {op}")



# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Optional qa CLI route implementations for harness evolution and global knowledge network."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from tools.orchestration.qa_routes import _optional_module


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

    pack = evidence_tree.EvidencePack(task_id="dry-run", root_path=str(root), deliverables_mode="full", redacted=True)
    spec = surface.SurfaceSpec(
        name="dry-run-surface",
        always_on_paths=("AGENTS.md",),
        skill_roots=("skills",),
        script_roots=("tools/harness",),
        always_on_max=4096,
    )
    base_tree = {
        "AGENTS.md": "## 0. PRECEDENCE\nRules.\n\n## 2. RECOMMENDED\nUse skill alpha.\n",
        "skills/alpha/SKILL.md": "---\nname: alpha\ndescription: Smoke.\n---\nUse tools/harness/helper.py.\n",
        "tools/harness/helper.py": "def ok() -> bool:\n    return True\n",
    }
    tracker = budget_ledger.BudgetTracker(loop_mode, k=k, max_cost_usd=max_cost)
    ev = loop.propose_probe_compose(pack, tracker, spec, base_tree=base_tree, mode=loop_mode, k=k)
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
        },
        "budget_ledger": asdict(ev.budget) if ev.budget is not None else {},
        "selection_verdict": asdict(verdict),
    }
    return payload, 0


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
        base_ts = 1_700_000_000
        sample_tasks = []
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
        with tempfile.TemporaryDirectory() as tmp_dir:
            rb = loop.replay_library_stream(sample_tasks, library_root=Path(tmp_dir), surface=surf, loop_mode=loop_mode)
        return {
            "op": "library",
            "library_action": "replay",
            "valid": rb.leaked_future == 0 and rb.deterministic,
            "replay_bound": asdict(rb),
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
        if isinstance(delta, bool) or not isinstance(delta, (int, float)):
            unscored_none_count += 1
            continue
        val = float(delta)
        if 0.0 < abs(val) <= 1.0 and unit_raw in ("ratio", "proportion", ""):
            ratio_seen = True
        elif abs(val) > 1.0:
            pct_seen = True
        if r.get("k", 1) == 1:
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
    return {
        "op": "federate",
        "valid": True,
        "federation": asdict(imported),
    }, 0


def _run_harness_pilot(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    import json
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
    tree = _collect_harness_tree(target_dir)
    ident = runmark.compute_run_identity(tree, {"op": op, "surface_root": rel_root}, policy_hash)
    leak = leak_tripwire.scan_tree_for_leaks(tree, mode=mode)
    hs_contract = surface.HarnessSurface(name=target_dir.name or "surface", always_on_max=8192)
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


def _run_network_preview(args: Any, pol: Any) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    network_bundle = _optional_module("tools.orchestration.network_bundle", "qa network preview")
    network_consent = _optional_module("tools.orchestration.network_consent", "qa network preview")

    try:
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
        preview = network_consent.build_disclosure_preview(
            card,
            pol,
            repository_full_name="TeeVee98/Synapse-Knowledge" if vis == "public" else "org/private-knowledge",
            visibility=vis,
            account="local-user",
            attribution="local-user",
            branch="contrib/card-preview",
        )
    except ValueError:
        return {
            "network_v1": {
                "operation": "preview",
                "mode": pol.mode,
                "provider": pol.provider,
                "state": "rejected",
                "reason_code": "invalid_or_unmapped_card",
            }
        }, 2
    return {
        "network_v1": {
            "operation": "preview",
            "mode": pol.mode,
            "provider": pol.provider,
            "state": "preview_only",
            "reason_code": "offline_preview",
            "card": asdict(card),
            "digest": preview.digest,
            "visibility_warning": preview.visibility_warning,
            "persistence_notice": preview.persistence_notice,
        }
    }, 0


def run_network(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Explicit Global Knowledge Network CLI dispatcher keeping Private defaults offline."""
    network_client = _optional_module("tools.orchestration.network_client", "qa network")
    network_policy = _optional_module("tools.orchestration.network_policy", "qa network")

    op = str(getattr(args, "network_op", "status") or "status")
    pol = _load_network_policy(args, root)
    if op == "status":
        return {
            "network_v1": {
                "operation": "status",
                "mode": pol.mode,
                "provider": pol.provider,
                "receive": pol.receive,
                "contribute": pol.contribute,
                "state": pol.mode,
                "reason_code": "private_default" if pol.mode == "private" else "policy_loaded",
            }
        }, 0
    if op == "preview":
        return _run_network_preview(args, pol)
    if op == "subscribe":
        return {
            "network_v1": {
                "operation": "subscribe",
                "mode": str(getattr(args, "audience", "community") or "community"),
                "provider": pol.provider,
                "domain": str(getattr(args, "domain", "web_pom") or "web_pom"),
                "receive": True,
                "contribute": False,
                "state": "subscribed_receive_only",
                "reason_code": "receive_only_preference",
            }
        }, 0
    if op == "submit":
        return {
            "network_v1": {
                "operation": "submit",
                "mode": pol.mode,
                "provider": pol.provider,
                "state": "denied",
                "reason_code": "consent_or_policy_required",
            }
        }, 2
    if op == "pull":
        if not network_policy.can_receive(pol):
            return {
                "network_v1": {
                    "operation": "pull",
                    "mode": pol.mode,
                    "provider": pol.provider,
                    "state": "denied",
                    "reason_code": "policy_receive_disabled",
                }
            }, 2
        return {
            "network_v1": {
                "operation": "pull",
                "mode": pol.mode,
                "provider": pol.provider,
                "state": "unavailable",
                "reason_code": "transport_not_configured",
            }
        }, 2
    if op == "verify":
        return {
            "network_v1": {
                "operation": "verify",
                "mode": pol.mode,
                "provider": pol.provider,
                "state": "unverified",
                "reason_code": "not_in_quarantine",
            }
        }, 1
    if op == "withdraw":
        rcpt = network_client.request_withdrawal(
            str(getattr(args, "receipt", "") or ""),
            policy=pol,
            owner_authorized=False,
            sequence=0,
        )
        return {
            "network_v1": {
                "operation": "withdraw",
                "mode": pol.mode,
                "provider": pol.provider,
                "state": rcpt.state,
                "reason_code": rcpt.reason,
            }
        }, 0
    if op == "disable":
        return {
            "network_v1": {
                "operation": "disable",
                "mode": "private",
                "provider": "local",
                "state": "disabled",
                "reason_code": "network_disabled",
            }
        }, 0
    raise ValueError(f"Unsupported network operation: {op}")



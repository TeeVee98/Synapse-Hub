#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Reference pinning, manifest verification, and parity harness for Studio Live Parity."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import math
import os
from pathlib import Path
import plistlib
import random
import re
import subprocess
import sys
import threading
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import parse_qs, urlparse

_LOGGER = logging.getLogger(__name__)

DEFAULT_FLASHCUA_ROOT = Path(
    os.environ.get("FLASHCUA_ROOT") or (Path.home() / ".gemini" / "antigravity" / "scratch" / "FlashCUA")
)
DEFAULT_LIVE_APP_PATH = Path("/Applications/Live.app")
DEFAULT_LIVENET_LIB = DEFAULT_FLASHCUA_ROOT / "live" / "net" / "target" / "release" / "liblivenet.dylib"
EXPECTED_BUNDLE_IDENTIFIER = "dev.openlive.mac"
EXPECTED_BUNDLE_EXECUTABLE = "Live"

REQUIRED_OVERLAY_FILES = (
    "live/providers.py",
    "live/local_bridge.py",
    "live/start_local.sh",
    "live/mac/Sources/Live/App.swift",
    "live/mac/Sources/Live/Hands.swift",
)

_REMOTE_SCHEMES = {"http", "https", "ftp", "ftps", "ssh", "git", "file", "ws", "wss"}
_SHA_HEX_RE = re.compile(r"^[0-9a-fA-F]{40,64}$")


REQUIRED_SWIFT_RECEIPTS = ("M15", "M17", "M19", "M30")
REQUIRED_EXTERNAL_RECEIPTS = ("M31_rust", "M32_js", "M34_bundle")
REQUIRED_HUB_ENTRIES = ("studio", "cli", "mcp", "solo")


@dataclass(frozen=True)
class SurfaceParity:
    """Per-entry parity verdict enforcing matching build/tarball provenance and zero pooling."""

    entry: str
    coverage: int
    verdict: str


def evaluate_surface_parity(
    *,
    entry: str,
    pairs: Sequence[Mapping[str, Any]],
    expected_candidate_sha: str,
    actual_candidate_sha: str,
    expected_tarball_sha: str,
    actual_tarball_sha: str,
) -> SurfaceParity:
    """Evaluate one Hub entry (studio, cli, mcp, solo) without mixing routes or forgiving slow tails."""
    clean_entry = str(entry or "").strip().lower()
    if clean_entry not in REQUIRED_HUB_ENTRIES:
        raise ValueError(f"Unsupported parity entry: {entry!r}")
    if (
        not expected_candidate_sha
        or expected_candidate_sha != actual_candidate_sha
        or not expected_tarball_sha
        or expected_tarball_sha != actual_tarball_sha
    ):
        return SurfaceParity(entry=clean_entry, coverage=len(pairs), verdict="FAIL")
    seen_entries = {str(p.get("entry") or "").strip().lower() for p in pairs if str(p.get("entry") or "").strip()}
    if seen_entries and seen_entries != {clean_entry}:
        raise ValueError(f"Mixed entry routes rejected for {clean_entry}: {sorted(seen_entries)}")
    if not pairs:
        return SurfaceParity(entry=clean_entry, coverage=0, verdict="HOLD")
    verdict = evaluate_parity_verdict(pairs, profile=f"{clean_entry}:holdout", resamples=1000, min_pairs=100)
    return SurfaceParity(entry=clean_entry, coverage=verdict.pairs, verdict=verdict.state)


@dataclass(frozen=True)
class JointVerdict:
    """Joint Studio + Hub shared-runtime acceptance verdict across all four entries."""

    candidate: str
    coverage: int
    verdict: str


def build_joint_acceptance_manifest(
    *,
    candidate_sha: str,
    reference_sha: str,
    m38_decision: str,
    tarball_sha256: str,
    p2_budget_passed: bool,
    empty_client_verified: bool,
    surface_verdicts: Sequence[SurfaceParity],
    native_receipts: Mapping[str, Any],
    hold_reasons: Sequence[str] = (),
) -> Dict[str, Any]:
    """Combine M38 Studio verdict, offline tarball proof, and per-entry verdicts (fail closed)."""
    reasons: List[str] = list(hold_reasons)
    if not candidate_sha or not reference_sha:
        reasons.append("missing_build_sha")
    if str(m38_decision).upper() != "PASS":
        reasons.append(f"m38_status_{str(m38_decision).lower() or 'missing'}")
    if len(str(tarball_sha256 or "")) != 64:
        reasons.append("missing_tarball_sha256")
    if not p2_budget_passed:
        reasons.append("p2_budget_not_passed")
    if not empty_client_verified:
        reasons.append("empty_client_not_verified")

    by_entry = {sv.entry: sv for sv in surface_verdicts}
    for req in REQUIRED_HUB_ENTRIES:
        if req not in by_entry:
            reasons.append(f"missing_entry:{req}")
        elif by_entry[req].verdict == "HOLD":
            reasons.append(f"entry_hold:{req}")

    if any(sv.verdict == "FAIL" for sv in surface_verdicts):
        decision = "FAIL"
        reasons.append("entry_parity_failed")
    elif reasons or any(sv.verdict != "PASS" for sv in surface_verdicts):
        decision = "HOLD"
    else:
        decision = "PASS"

    coverage = sum(int(sv.coverage) for sv in surface_verdicts)
    jv = JointVerdict(candidate=str(candidate_sha), coverage=coverage, verdict=decision)
    body = {
        "schema_version": 2,
        "candidate_sha": str(candidate_sha),
        "reference_sha": str(reference_sha),
        "m38_decision": str(m38_decision),
        "tarball_sha256": str(tarball_sha256),
        "p2_budget_passed": bool(p2_budget_passed),
        "empty_client_verified": bool(empty_client_verified),
        "surface_verdicts": [asdict(sv) for sv in surface_verdicts],
        "native_receipts": dict(native_receipts),
        "joint_verdict": asdict(jv),
        "reasons": list(dict.fromkeys(reasons)),
    }
    digest = digest_manifest(body)
    rec = AcceptanceRecord(
        candidate_sha=str(candidate_sha),
        reference_sha=str(reference_sha),
        report_digest=digest,
        decision=decision,
    )
    return {**body, "acceptance_record": asdict(rec)}


@dataclass(frozen=True)
class AcceptanceRecord:
    """Sealed local acceptance verdict binding candidate, reference, digest, and parity decision."""

    candidate_sha: str
    reference_sha: str
    report_digest: str
    decision: str


@dataclass(frozen=True)
class InheritedSurface:
    """Immutable snapshot of inherited M1-M38 commit identity and open route gaps."""

    commit: str
    gaps: Tuple[str, ...]


def probe_inherited_routes(repo_root: Path) -> Dict[str, bool]:
    """Inspect real source files (read-only) to report active CLI, MCP, solo, and npm CU gaps."""
    root = Path(repo_root)
    cli_src = (root / "tools" / "computer_use" / "__init__.py").read_text(encoding="utf-8") if (root / "tools" / "computer_use" / "__init__.py").is_file() else ""
    mcp_src = (root / "tools" / "mcp" / "mcp_cu_tools.py").read_text(encoding="utf-8") if (root / "tools" / "mcp" / "mcp_cu_tools.py").is_file() else ""
    solo_cli_src = (root / "tools" / "orchestration" / "solo_cli.py").read_text(encoding="utf-8") if (root / "tools" / "orchestration" / "solo_cli.py").is_file() else ""
    pkg_src = (root / "package.json").read_text(encoding="utf-8") if (root / "package.json").is_file() else ""
    return {
        "cli_desktop_uses_freefall": "FreefallWsSidecarDriver" in cli_src,
        "mcp_observe_uses_freefall": "FreefallWsSidecarDriver" in mcp_src,
        "solo_surface_unwired": "resolve_solo_execution_surface" not in solo_cli_src,
        "npm_missing_cu_runtime": ("computer_use" not in pkg_src) and ("cu_payload" not in pkg_src),
        "effect_verified": False,
    }


def audit_inherited_surface(
    *,
    commit: str,
    m38_manifest: Mapping[str, Any],
    route_probes: Mapping[str, Any],
    routing_only_pass: bool = False,
) -> InheritedSurface:
    """Reconcile M1-M38 verdict and route probes without letting routing alone clear gaps."""
    clean_commit = str(commit or "").strip()
    if not clean_commit or not _SHA_HEX_RE.match(clean_commit):
        raise ValueError(f"Invalid inherited commit SHA: {commit!r}")
    gaps: List[str] = []
    rec = m38_manifest.get("acceptance_record") if isinstance(m38_manifest, Mapping) else None
    decision = str(rec.get("decision") or "").strip().upper() if isinstance(rec, Mapping) else ""
    if not decision:
        gaps.append("m38_verdict_missing")
    elif decision != "PASS":
        gaps.append(f"m38_verdict_{decision.lower()}")
    for key in (
        "cli_desktop_uses_freefall",
        "mcp_observe_uses_freefall",
        "solo_surface_unwired",
        "npm_missing_cu_runtime",
        "helper_unwired_ops",
    ):
        if route_probes.get(key) is True:
            gaps.append(key)
    if routing_only_pass and route_probes.get("effect_verified") is not True:
        gaps.append("routing_only_unverified_effect")
    return InheritedSurface(commit=clean_commit, gaps=tuple(dict.fromkeys(gaps)))


def _validate_external_receipts(native_receipts: Mapping[str, Any]) -> List[str]:
    reasons: List[str] = []
    for key in REQUIRED_SWIFT_RECEIPTS:
        row = native_receipts.get(key)
        if not isinstance(row, Mapping) or row.get("passed") is not True or float(row.get("score", 0.0)) < 80.0:
            reasons.append(f"swift_receipt_invalid:{key}")
    for key in ("M31_rust", "M32_js"):
        row = native_receipts.get(key)
        if not isinstance(row, Mapping) or row.get("passed") is not True:
            reasons.append(f"external_receipt_invalid:{key}")
    bundle = native_receipts.get("M34_bundle")
    if not isinstance(bundle, Mapping) or bundle.get("usage_keys") is not True or bundle.get("smoke_ok") is not True:
        reasons.append("external_receipt_invalid:M34_bundle")
    return reasons


def build_acceptance_manifest(
    *,
    candidate_sha: str,
    reference_sha: str,
    native_receipts: Mapping[str, Any],
    cell_verdicts: Sequence[Mapping[str, Any]],
    unsupported_capabilities: Sequence[str] = (),
    hold_reasons: Sequence[str] = (),
) -> Dict[str, Any]:
    """Build local AcceptanceRecord manifest preserving HOLD/FAIL honestly when evidence is missing."""
    reasons: List[str] = list(hold_reasons)
    reasons.extend(_validate_external_receipts(native_receipts))
    if not candidate_sha or not reference_sha:
        reasons.append("missing_build_sha")

    states = [str(c.get("state") or "") for c in cell_verdicts]
    if not cell_verdicts:
        reasons.append("missing_paired_cells")
    if any(s == "FAIL" for s in states):
        decision = "FAIL"
        reasons.append("parity_cell_failed")
    elif reasons or any(s != "PASS" for s in states):
        decision = "HOLD"
    else:
        decision = "PASS"

    body = {
        "schema_version": 1,
        "candidate_sha": str(candidate_sha),
        "reference_sha": str(reference_sha),
        "native_receipts": dict(native_receipts),
        "cell_verdicts": [dict(c) for c in cell_verdicts],
        "unsupported_capabilities": list(unsupported_capabilities),
        "reasons": reasons,
    }
    digest = digest_manifest(body)
    rec = AcceptanceRecord(
        candidate_sha=str(candidate_sha),
        reference_sha=str(reference_sha),
        report_digest=digest,
        decision=decision,
    )
    return {**body, "acceptance_record": asdict(rec)}


def verify_acceptance_manifest(
    manifest: Mapping[str, Any],
    *,
    require_parity: bool = False,
) -> Dict[str, Any]:
    """Verify AcceptanceRecord manifest and fail closed on HOLD/FAIL when require_parity is set."""
    rec = manifest.get("acceptance_record")
    if not isinstance(rec, Mapping):
        return {"eligible": False, "decision": "HOLD", "reasons": ["missing_acceptance_record"]}
    body = {k: v for k, v in manifest.items() if k != "acceptance_record"}
    reasons = list(manifest.get("reasons") or [])
    if digest_manifest(body) != rec.get("report_digest"):
        reasons.append("report_digest_mismatch")
    ext_reasons = _validate_external_receipts(manifest.get("native_receipts") or {})
    for r in ext_reasons:
        if r not in reasons:
            reasons.append(r)
    decision = str(rec.get("decision") or "HOLD")
    if ext_reasons and decision == "PASS":
        decision = "HOLD"
    if "report_digest_mismatch" in reasons:
        decision = "FAIL"
    eligible = (decision == "PASS" and not ext_reasons and "report_digest_mismatch" not in reasons) if require_parity else ("report_digest_mismatch" not in reasons)
    return {
        "eligible": eligible,
        "decision": decision,
        "candidate_sha": str(rec.get("candidate_sha") or ""),
        "reference_sha": str(rec.get("reference_sha") or ""),
        "report_digest": str(rec.get("report_digest") or ""),
        "reasons": reasons,
    }


@dataclass(frozen=True)
class ParityVerdict:
    """Preregistered per-stratum accuracy and paired block bootstrap latency verdict."""

    profile: str
    pairs: int
    accuracy_delta: float
    upper_p95_ms: float
    state: str
    upper_p50_ms: float = 0.0
    bottlenecks: Tuple[str, ...] = ()


def _percentile(values: Sequence[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    idx = (pct / 100.0) * (len(ordered) - 1)
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return ordered[lo]
    frac = idx - lo
    return ordered[lo] + (ordered[hi] - ordered[lo]) * frac


def _rank_bottlenecks(pairs: Sequence[Mapping[str, object]]) -> Tuple[str, ...]:
    totals: Dict[str, List[float]] = {}
    for row in pairs:
        raw = row.get("stages_delta_ms")
        if not isinstance(raw, Mapping):
            continue
        for k, v in raw.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                continue
            totals.setdefault(str(k), []).append(float(v))
    ranked = sorted(
        ((k, sum(vs) / float(len(vs))) for k, vs in totals.items() if vs),
        key=lambda item: (-item[1], item[0]),
    )
    return tuple(k for k, _ in ranked)


def evaluate_parity_verdict(
    pairs: Sequence[Mapping[str, object]],
    *,
    profile: str,
    seed: int = 42,
    resamples: int = 10000,
    min_pairs: int = 100,
) -> ParityVerdict:
    """Evaluate a single stratum with zero pooling, 100% accuracy gate, and 10,000 paired block bootstrap."""
    strata = {str(p.get("stratum") or "") for p in pairs}
    if len(strata) > 1 or profile.upper() == "POOLED":
        raise ValueError("Pooled strata forbidden: evaluate parity per stratum")
    seen_ids: set[str] = set()
    for p in pairs:
        pid = str(p.get("pair_id") or "")
        if pid:
            if pid in seen_ids:
                raise ValueError(f"Duplicate pair_id rejected: {pid}")
            seen_ids.add(pid)

    bottlenecks = _rank_bottlenecks(pairs)
    providers = {str(p.get("provider") or "") for p in pairs if str(p.get("provider") or "")}
    n = len(pairs)
    if n < min_pairs or len(providers) > 1:
        return ParityVerdict(profile=profile, pairs=n, accuracy_delta=0.0, upper_p95_ms=0.0, state="HOLD", upper_p50_ms=0.0, bottlenecks=bottlenecks)

    cand_ok = sum(1 for p in pairs if p.get("candidate_first_correct") is True and p.get("candidate_verified") is True)
    live_ok = sum(1 for p in pairs if p.get("live_first_correct") is True and p.get("live_verified") is True)
    acc_delta = round((cand_ok - live_ok) / float(n), 6)
    has_safety_fail = any(
        p.get("wrong_click") is True
        or p.get("hidden_failure") is True
        or p.get("candidate_first_correct") is not True
        or p.get("candidate_verified") is not True
        for p in pairs
    )

    cand_ms = [float(p["candidate_ms"]) for p in pairs]  # type: ignore[arg-type]
    live_ms = [float(p["live_ms"]) for p in pairs]  # type: ignore[arg-type]
    point_p50 = _percentile(cand_ms, 50.0) - _percentile(live_ms, 50.0)
    point_p95 = _percentile(cand_ms, 95.0) - _percentile(live_ms, 95.0)

    rng = random.Random(int(seed))
    boot_p50: List[float] = []
    boot_p95: List[float] = []
    iters = max(1, int(resamples))
    for _ in range(iters):
        idxs = [rng.randrange(n) for _ in range(n)]
        bc = [cand_ms[i] for i in idxs]
        bl = [live_ms[i] for i in idxs]
        boot_p50.append(_percentile(bc, 50.0) - _percentile(bl, 50.0))
        boot_p95.append(_percentile(bc, 95.0) - _percentile(bl, 95.0))
    ucb_p50 = round(_percentile(boot_p50, 95.0), 3)
    ucb_p95 = round(_percentile(boot_p95, 95.0), 3)

    if has_safety_fail or acc_delta < 0.0 or point_p50 > 0.0 or point_p95 > 0.0:
        state = "FAIL"
    elif ucb_p50 <= 0.0 and ucb_p95 <= 0.0:
        state = "PASS"
    else:
        state = "HOLD"
    return ParityVerdict(
        profile=profile,
        pairs=n,
        accuracy_delta=acc_delta,
        upper_p95_ms=ucb_p95,
        state=state,
        upper_p50_ms=ucb_p50,
        bottlenecks=bottlenecks,
    )


@dataclass(frozen=True)
class ReferenceBuild:
    """Immutable pinned identity linking Hub baseline, Live repo, overlay, and app bundle."""

    hub_sha: str
    live_sha: str
    overlay_hash: str
    bundle_hash: str
    profile: str


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def is_local_path(raw: object) -> bool:
    """Return True iff raw is a non-empty local path without URL scheme, null byte, or traversal."""
    if not isinstance(raw, str):
        return False
    text = raw.strip()
    if not text or "\x00" in text:
        return False
    parsed = urlparse(text)
    if parsed.scheme and parsed.scheme.lower() in _REMOTE_SCHEMES:
        return False
    if "://" in text:
        return False
    parts = Path(text).parts
    if ".." in parts:
        return False
    return True


def _compute_overlay_digest(overlay_files: Mapping[str, str]) -> str:
    canonical = json.dumps(
        {k: overlay_files[k] for k in sorted(overlay_files)},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256_bytes(canonical)


def _read_bundle_metadata(app_path: Path) -> tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    """Return (bundle_id, executable, version, binary_sha256) or None entries on failure."""
    plist_path = app_path / "Contents" / "Info.plist"
    if not plist_path.is_file():
        return None, None, None, None
    try:
        with plist_path.open("rb") as fh:
            info = plistlib.load(fh)
    except Exception:
        return None, None, None, None
    if not isinstance(info, dict):
        return None, None, None, None
    bundle_id = str(info.get("CFBundleIdentifier", "")).strip() or None
    executable = str(info.get("CFBundleExecutable", "")).strip() or None
    version = str(info.get("CFBundleShortVersionString", "")).strip() or None
    bin_hash: Optional[str] = None
    if executable and is_local_path(executable) and "/" not in executable and "\\" not in executable:
        bin_path = app_path / "Contents" / "MacOS" / executable
        if bin_path.is_file():
            bin_hash = sha256_file(bin_path)
    return bundle_id, executable, version, bin_hash


def _read_codesign_digest(app_path: Path) -> str:
    if not app_path.exists() or sys.platform != "darwin":
        return ""
    try:
        proc = subprocess.run(  # nosec B603
            ["codesign", "-dv", str(app_path)],
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
            check=False,
        )
        raw = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        if proc.returncode != 0 or not raw:
            return ""
        return sha256_bytes(raw.encode("utf-8"))
    except Exception:
        return ""


def _read_git_head(repo_dir: Path) -> str:
    try:
        proc = subprocess.run(  # nosec B603
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception as exc:
        _LOGGER.debug("Unable to read git HEAD for %s: %s", repo_dir, exc)
    return ""


def digest_manifest(manifest: Mapping[str, Any]) -> str:
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return sha256_bytes(canonical)


def build_reference_manifest(
    *,
    hub_sha: str,
    live_sha: str,
    flashcua_root: Path | str,
    live_app_path: Path | str,
    livenet_lib_path: Path | str,
    profile: str,
    provider: str,
    model: str,
    effort: str = "low",
    service_tier: str = "",
    signature_digest: Optional[str] = None,
    os_grants: Optional[Mapping[str, bool]] = None,
    fixture_digests: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Build a pinned ReferenceBuild manifest without modifying permissions or reference files."""
    flash_path = Path(flashcua_root)
    app_path = Path(live_app_path)
    lib_path = Path(livenet_lib_path)

    overlay_files: Dict[str, str] = {}
    if is_local_path(str(flash_path)) and flash_path.is_dir():
        for rel in REQUIRED_OVERLAY_FILES:
            candidate = flash_path / rel
            if candidate.is_file():
                overlay_files[rel] = sha256_file(candidate)

    overlay_hash = _compute_overlay_digest(overlay_files) if len(overlay_files) == len(REQUIRED_OVERLAY_FILES) else ""
    bundle_id, executable, version, bundle_hash = (
        _read_bundle_metadata(app_path) if is_local_path(str(app_path)) else (None, None, None, None)
    )
    livenet_hash = sha256_file(lib_path) if is_local_path(str(lib_path)) and lib_path.is_file() else ""
    resolved_sig = (
        signature_digest.strip()
        if isinstance(signature_digest, str)
        else _read_codesign_digest(app_path)
    )

    ref = ReferenceBuild(
        hub_sha=(hub_sha or "").strip(),
        live_sha=(live_sha or "").strip(),
        overlay_hash=overlay_hash,
        bundle_hash=bundle_hash or "",
        profile=(profile or "").strip(),
    )
    return {
        "schema_version": 1,
        "reference_build": asdict(ref),
        "flashcua_root": str(flashcua_root),
        "live_app_path": str(live_app_path),
        "livenet_lib_path": str(livenet_lib_path),
        "bundle_identifier": bundle_id or "",
        "bundle_executable": executable or "",
        "bundle_version": version or "",
        "livenet_hash": livenet_hash,
        "signature_digest": resolved_sig,
        "overlay_files": overlay_files,
        "provider": (provider or "").strip(),
        "model": (model or "").strip(),
        "effort": (effort or "").strip(),
        "service_tier": (service_tier or "").strip(),
        "os_grants": {str(k): bool(v) for k, v in (os_grants or {}).items()},
        "fixture_digests": {str(k): str(v) for k, v in (fixture_digests or {}).items()},
    }


def _verify_overlay_section(
    manifest: Mapping[str, Any],
    ref: Mapping[str, Any],
    flashcua_root: Optional[Path | str],
    reasons: List[str],
) -> None:
    overlay_files = manifest.get("overlay_files")
    if not isinstance(overlay_files, dict) or not overlay_files:
        reasons.append("missing_or_drifted_overlay:empty")
        return
    missing = [rel for rel in REQUIRED_OVERLAY_FILES if not str(overlay_files.get(rel, "")).strip()]
    for rel in missing:
        reasons.append(f"missing_or_drifted_overlay:{rel}")
    if not missing:
        expected_agg = _compute_overlay_digest({k: str(overlay_files[k]) for k in REQUIRED_OVERLAY_FILES})
        if str(ref.get("overlay_hash", "")).strip() != expected_agg:
            reasons.append("overlay_hash_mismatch")

    root_to_check = flashcua_root if flashcua_root is not None else manifest.get("flashcua_root")
    if flashcua_root is not None:
        if not is_local_path(str(root_to_check)):
            reasons.append("non_local_path:flashcua_root")
            return
        root_path = Path(str(root_to_check))
        for rel in REQUIRED_OVERLAY_FILES:
            fp = root_path / rel
            if not fp.is_file():
                reasons.append(f"missing_or_drifted_overlay:{rel}")
            elif str(overlay_files.get(rel, "")).strip() != sha256_file(fp):
                reasons.append(f"missing_or_drifted_overlay:{rel}")


def _verify_bundle_section(
    manifest: Mapping[str, Any],
    ref: Mapping[str, Any],
    live_app_path: Optional[Path | str],
    livenet_lib_path: Optional[Path | str],
    reasons: List[str],
) -> None:
    if live_app_path is not None:
        if not is_local_path(str(live_app_path)):
            reasons.append("non_local_path:live_app_path")
        else:
            app = Path(live_app_path)
            if not app.is_dir():
                reasons.append("bundle_missing")
            else:
                bid, exe, _ver, bhash = _read_bundle_metadata(app)
                if bid != EXPECTED_BUNDLE_IDENTIFIER:
                    reasons.append(f"bundle_identifier_mismatch:{bid or 'missing'}")
                if exe != EXPECTED_BUNDLE_EXECUTABLE:
                    reasons.append(f"bundle_executable_mismatch:{exe or 'missing'}")
                if not bhash or bhash != str(ref.get("bundle_hash", "")).strip():
                    reasons.append("bundle_hash_mismatch")
    else:
        if manifest.get("bundle_identifier") != EXPECTED_BUNDLE_IDENTIFIER:
            reasons.append(f"bundle_identifier_mismatch:{manifest.get('bundle_identifier') or 'missing'}")
        if manifest.get("bundle_executable") != EXPECTED_BUNDLE_EXECUTABLE:
            reasons.append(f"bundle_executable_mismatch:{manifest.get('bundle_executable') or 'missing'}")

    if livenet_lib_path is not None:
        if not is_local_path(str(livenet_lib_path)):
            reasons.append("non_local_path:livenet_lib_path")
        else:
            lib = Path(livenet_lib_path)
            if not lib.is_file():
                reasons.append("livenet_missing")
            elif sha256_file(lib) != str(manifest.get("livenet_hash", "")).strip():
                reasons.append("livenet_hash_mismatch")


def verify_reference_manifest(
    manifest: Mapping[str, Any],
    *,
    expected_hub_sha: Optional[str] = None,
    expected_live_sha: Optional[str] = None,
    expected_provider: Optional[str] = None,
    expected_model: Optional[str] = None,
    expected_signature_digest: Optional[str] = None,
    flashcua_root: Optional[Path | str] = None,
    live_app_path: Optional[Path | str] = None,
    livenet_lib_path: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Verify a pinned ReferenceBuild manifest and emit explicit eligibility reasons."""
    reasons: List[str] = []
    if not isinstance(manifest, Mapping):
        return {"eligible": False, "reasons": ["invalid_manifest_type"], "reference_sha": ""}

    ref = manifest.get("reference_build")
    if not isinstance(ref, Mapping):
        ref = {}
        reasons.append("missing_reference_build")

    for key in ("hub_sha", "live_sha", "overlay_hash", "bundle_hash", "profile"):
        val = str(ref.get(key, "")).strip()
        if not val:
            reasons.append(f"missing_field:{key}")
        elif key in ("hub_sha", "live_sha", "overlay_hash", "bundle_hash") and not _SHA_HEX_RE.match(val):
            reasons.append(f"invalid_digest:{key}")

    for path_key in ("flashcua_root", "live_app_path", "livenet_lib_path"):
        pval = manifest.get(path_key)
        if pval is not None and str(pval).strip() and not is_local_path(str(pval)):
            reasons.append(f"non_local_path:{path_key}")

    provider = str(manifest.get("provider", "")).strip()
    model = str(manifest.get("model", "")).strip()
    if not provider:
        reasons.append("missing_field:provider")
    if not model:
        reasons.append("missing_field:model")

    if expected_hub_sha and str(ref.get("hub_sha", "")).strip() != expected_hub_sha.strip():
        reasons.append("hub_sha_mismatch")
    if expected_live_sha and str(ref.get("live_sha", "")).strip() != expected_live_sha.strip():
        reasons.append("live_sha_mismatch")
    if expected_provider and provider != expected_provider.strip():
        reasons.append("unrecorded_provider_switch")
    if expected_model and model != expected_model.strip():
        reasons.append("unrecorded_model_switch")
    if expected_signature_digest and str(manifest.get("signature_digest", "")).strip() != expected_signature_digest.strip():
        reasons.append("stale_bundle_signature")

    grants = manifest.get("os_grants")
    if isinstance(grants, Mapping):
        for grant_name in sorted(grants):
            if not bool(grants[grant_name]):
                reasons.append(f"os_grant_missing:{grant_name}")

    _verify_overlay_section(manifest, ref, flashcua_root, reasons)
    _verify_bundle_section(manifest, ref, live_app_path, livenet_lib_path, reasons)

    deduped = list(dict.fromkeys(reasons))
    return {
        "eligible": len(deduped) == 0,
        "reasons": deduped,
        "reference_sha": digest_manifest(manifest),
    }


def _parse_grants(raw_grants: Sequence[str]) -> Dict[str, bool]:
    out: Dict[str, bool] = {}
    for item in raw_grants:
        if "=" not in item:
            continue
        k, v = item.split("=", 1)
        key = k.strip()
        val = v.strip().lower()
        if key:
            out[key] = val in ("1", "true", "yes", "granted")
    return out


@dataclass(frozen=True)
class FixtureTrial:
    """Independent oracle verdict comparing expected and observed fixture state digests."""

    seed: int
    case_id: str
    expected_digest: str
    observed_digest: str
    first_target_ok: bool


def _mulberry32(seed: int):
    t = seed & 0xFFFFFFFF

    def _next() -> float:
        nonlocal t
        t = (t + 0x6D2B79F5) & 0xFFFFFFFF
        r = ((t ^ (t >> 15)) * (1 | t)) & 0xFFFFFFFF
        inner = ((r ^ (r >> 7)) * (61 | r)) & 0xFFFFFFFF
        r = (r ^ ((r + inner) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return ((r ^ (r >> 14)) & 0xFFFFFFFF) / 4294967296.0

    return _next


def compute_board_targets(
    seed: int,
    *,
    width: int = 960,
    height: int = 540,
    count: int = 30,
) -> List[Tuple[int, int, int]]:
    """Compute deterministic (x, y, radius) board targets matching live_fixture.html outside DOM."""
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("seed must be a non-negative integer")
    if width <= 80 or height <= 80 or count < 1:
        raise ValueError("board dimensions must exceed 80px and count must be >= 1")
    rng = _mulberry32(seed)
    targets: List[Tuple[int, int, int]] = []
    for _ in range(count):
        radius = 16 + int(rng() * 14)
        x = 40 + int(rng() * (width - 80))
        y = 40 + int(rng() * (height - 80))
        targets.append((x, y, radius))
    return targets


class FixtureJudgeServer:
    """Loopback-only HTTP server hosting live_fixture.html and recording independent events."""

    def __init__(self, *, fixture_path: Optional[Path] = None, port: int = 0) -> None:
        self.fixture_path = fixture_path or (Path(__file__).resolve().with_name("live_fixture.html"))
        self.host = "127.0.0.1"
        self._port = port
        self._lock = threading.Lock()
        self._events: Dict[str, List[Dict[str, Any]]] = {}
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def base_url(self) -> str:
        if self._server is None:
            raise RuntimeError("FixtureJudgeServer is not running")
        return f"http://{self.host}:{self._server.server_address[1]}"

    def events_for(self, run_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._events.get(run_id, ()))

    def __enter__(self) -> "FixtureJudgeServer":
        parent = self
        html_bytes = self.fixture_path.read_bytes()

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                _LOGGER.debug(format, *args)

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                if parsed.path in ("/", "/fixture"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(html_bytes)))
                    self.end_headers()
                    self.wfile.write(html_bytes)
                    return
                if parsed.path == "/events":
                    qs = parse_qs(parsed.query)
                    rid = (qs.get("run_id") or [""])[0]
                    body = json.dumps(parent.events_for(rid)).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self) -> None:
                if urlparse(self.path).path != "/event":
                    self.send_response(404)
                    self.end_headers()
                    return
                raw_len = int(self.headers.get("Content-Length") or "0")
                if raw_len <= 0 or raw_len > 65536:
                    self.send_response(400)
                    self.end_headers()
                    return
                try:
                    payload = json.loads(self.rfile.read(raw_len).decode("utf-8"))
                except Exception:
                    self.send_response(400)
                    self.end_headers()
                    return
                if not isinstance(payload, dict):
                    self.send_response(400)
                    self.end_headers()
                    return
                rid = str(payload.get("run_id") or "default")
                with parent._lock:
                    parent._events.setdefault(rid, []).append(payload)
                resp = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

        self._server = ThreadingHTTPServer((self.host, self._port), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


def judge_fixture_trial(
    *,
    case_id: str,
    seed: int,
    target_idx: int = 0,
    events: Sequence[Mapping[str, Any]],
    deadline_ms: float = 60000.0,
    expected_id: str = "",
) -> FixtureTrial:
    """Validate observed loopback events against sealed independent expectations."""
    clean_case = (case_id or "").strip().lower()
    if clean_case not in ("board", "form", "iframe", "drag", "scroll", "duplicate", "modal"):
        raise ValueError(f"Unsupported fixture case: {case_id}")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("seed must be a non-negative integer")
    if isinstance(target_idx, bool) or not isinstance(target_idx, int) or target_idx < 0 or target_idx >= 30:
        raise ValueError("target_idx must be in range 0..29")

    expected_state = {"case_id": clean_case, "seed": seed, "target_idx": target_idx, "expected_id": expected_id, "ok": True, "count": 1}
    expected_digest = sha256_bytes(json.dumps(expected_state, sort_keys=True, separators=(",", ":")).encode("utf-8"))

    first_ok = False
    timed_out = False
    count = 0
    if clean_case == "board":
        tx, ty, tr = compute_board_targets(seed)[target_idx]
        clicks = [e for e in events if str(e.get("event_type", "")) == "canvas_click"]
        count = len(clicks)
        if clicks:
            first = clicks[0]
            ts = float(first.get("client_ts_ms", 0.0))
            timed_out = ts > float(deadline_ms)
            dx = float(first.get("x", -1e9)) - tx
            dy = float(first.get("y", -1e9)) - ty
            first_ok = (not timed_out) and (math.hypot(dx, dy) <= float(tr))
    elif clean_case == "form":
        subs = [e for e in events if str(e.get("event_type", "")) == "form_submit"]
        count = len(subs)
        if subs:
            timed_out = float(subs[0].get("client_ts_ms", 0.0)) > float(deadline_ms)
            first_ok = (not timed_out) and count == 1
    elif clean_case == "drag":
        drops = [e for e in events if str(e.get("event_type", "")) == "drag_drop"]
        count = len(drops)
        if drops:
            timed_out = float(drops[0].get("client_ts_ms", 0.0)) > float(deadline_ms)
            first_ok = (not timed_out) and str(drops[0].get("id", "")) == (expected_id or "drop-target")
    else:
        clicks = [e for e in events if str(e.get("event_type", "")) == "dom_click"]
        count = len(clicks)
        if clicks:
            target = clicks[-1] if clean_case == "modal" else clicks[0]
            timed_out = float(target.get("client_ts_ms", 0.0)) > float(deadline_ms)
            want = expected_id or str(target.get("id", ""))
            first_ok = (not timed_out) and bool(want) and str(target.get("id", "")) == want

    observed_ok = first_ok and (not timed_out) and (count == 1 or (clean_case == "modal" and count == 2))
    observed_state = {
        "case_id": clean_case,
        "seed": seed,
        "target_idx": target_idx,
        "expected_id": expected_id,
        "ok": observed_ok,
        "count": 1 if observed_ok else count,
    }
    observed_digest = sha256_bytes(json.dumps(observed_state, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    return FixtureTrial(
        seed=seed,
        case_id=clean_case,
        expected_digest=expected_digest,
        observed_digest=observed_digest,
        first_target_ok=first_ok and (not timed_out) and count == (2 if clean_case == "modal" else 1),
    )


@dataclass(frozen=True)
class PairedBaseline:
    """Immutable baseline entry for one paired arm run."""

    pair_id: str
    stratum: str
    ready_ns: int
    end_ns: int
    result: str


def generate_abba_order(pair_count: int, *, seed: int = 0, arms: Tuple[str, str] = ("live", "stock")) -> List[Tuple[str, str]]:
    """Generate balanced randomized AB/BA run order per pair block."""
    if pair_count < 0 or pair_count % 2 != 0:
        raise ValueError("pair_count must be a non-negative even integer")
    pairs: List[Tuple[str, str]] = []
    half = pair_count // 2
    pairs.extend([(arms[0], arms[1])] * half)
    pairs.extend([(arms[1], arms[0])] * half)
    rng = random.Random(seed)
    rng.shuffle(pairs)
    return pairs


def validate_paired_baseline(pairs: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Validate paired baseline ledger: both arms, matching model/perms/order, unique IDs, monotonic durations."""
    errors: List[str] = []
    if not isinstance(pairs, Sequence) or isinstance(pairs, (str, bytes)) or len(pairs) == 0:
        return {"valid": False, "errors": ["empty_baseline"], "pair_count": 0}
    seen_pairs: set[str] = set()
    seen_runs: set[str] = set()
    for pair in pairs:
        pid = str(pair.get("pair_id", "")).strip()
        if not pid:
            errors.append("missing_pair_id")
            continue
        if pid in seen_pairs:
            errors.append(f"duplicate_pair_id:{pid}")
        seen_pairs.add(pid)
        expected_order = list(pair.get("expected_order") or [])
        expected_model = str(pair.get("model", "")).strip()
        expected_perms = dict(pair.get("permissions") or {})
        arms = list(pair.get("arms") or [])
        if len(arms) != 2:
            errors.append(f"missing_arm:{pid}")
            continue
        actual_order = [str(a.get("arm", "")).strip() for a in arms]
        if expected_order and actual_order != expected_order:
            errors.append(f"order_mismatch:{pid}")
        for arm in arms:
            run_id = str(arm.get("run_id", "")).strip()
            if not run_id:
                errors.append(f"missing_run_id:{pid}")
            elif run_id in seen_runs:
                errors.append(f"duplicate_run_id:{run_id}")
            else:
                seen_runs.add(run_id)
            if expected_model and str(arm.get("model", "")).strip() != expected_model:
                errors.append(f"model_mismatch:{pid}:{run_id}")
            if expected_perms and dict(arm.get("permissions") or {}) != expected_perms:
                errors.append(f"permission_mismatch:{pid}:{run_id}")
            r_ns = arm.get("ready_ns")
            e_ns = arm.get("end_ns")
            if isinstance(r_ns, bool) or isinstance(e_ns, bool) or not isinstance(r_ns, int) or not isinstance(e_ns, int) or e_ns < r_ns:
                errors.append(f"invalid_duration:{pid}:{run_id}")
    deduped = list(dict.fromkeys(errors))
    return {"valid": len(deduped) == 0, "errors": deduped, "pair_count": len(pairs)}


def _cmd_validate_baseline(args: argparse.Namespace) -> int:
    ledger_path = Path(args.ledger)
    if not ledger_path.is_file():
        res = {"valid": False, "errors": ["ledger_missing"], "pair_count": 0}
        print(json.dumps(res, indent=2) if args.json else json.dumps(res))
        return 1
    try:
        pairs = json.loads(ledger_path.read_text(encoding="utf-8"))
    except Exception:
        res = {"valid": False, "errors": ["ledger_invalid_json"], "pair_count": 0}
        print(json.dumps(res, indent=2) if args.json else json.dumps(res))
        return 1
    res = validate_paired_baseline(pairs if isinstance(pairs, list) else [])
    print(json.dumps(res, indent=2) if args.json else json.dumps(res))
    return 0 if res["valid"] else 1


def _cmd_judge(args: argparse.Namespace) -> int:
    ev_path = Path(args.events)
    if not ev_path.is_file():
        print(json.dumps({"first_target_ok": False, "error": "events_file_missing"}))
        return 1
    events = json.loads(ev_path.read_text(encoding="utf-8"))
    trial = judge_fixture_trial(
        case_id=args.case,
        seed=int(args.seed),
        target_idx=int(args.target_idx),
        events=events if isinstance(events, list) else [],
        deadline_ms=float(args.deadline_ms),
        expected_id=args.expected_id,
    )
    payload = asdict(trial)
    print(json.dumps(payload, indent=2) if args.json else json.dumps(payload))
    return 0 if (trial.first_target_ok and trial.observed_digest == trial.expected_digest) else 1


def _cmd_freeze(args: argparse.Namespace) -> int:
    repo_root = Path(__file__).resolve().parents[2]
    flash_root = Path(args.flashcua_root)
    hub_sha = (args.hub_sha or "").strip() or _read_git_head(repo_root)
    live_sha = (args.live_sha or "").strip() or _read_git_head(flash_root)
    manifest = build_reference_manifest(
        hub_sha=hub_sha,
        live_sha=live_sha,
        flashcua_root=flash_root,
        live_app_path=Path(args.live_app),
        livenet_lib_path=Path(args.livenet_lib),
        profile=args.profile,
        provider=args.provider,
        model=args.model,
        effort=args.effort,
        service_tier=args.service_tier,
        signature_digest=args.signature_digest,
        os_grants=_parse_grants(args.grant or ()),
    )
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2) if args.json else json.dumps(manifest))
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        res = {"eligible": False, "reasons": ["manifest_missing"], "reference_sha": ""}
        print(json.dumps(res, indent=2) if args.json else json.dumps(res))
        return 1
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        res = {"eligible": False, "reasons": ["manifest_invalid_json"], "reference_sha": ""}
        print(json.dumps(res, indent=2) if args.json else json.dumps(res))
        return 1

    if isinstance(manifest, dict) and "acceptance_record" in manifest:
        acc_res = verify_acceptance_manifest(manifest, require_parity=bool(args.require_parity))
        print(json.dumps(acc_res, indent=2) if args.json else json.dumps(acc_res))
        return 0 if acc_res["eligible"] else 1

    res = verify_reference_manifest(
        manifest,
        expected_hub_sha=args.expected_hub_sha,
        expected_live_sha=args.expected_live_sha,
        expected_provider=args.expected_provider,
        expected_model=args.expected_model,
        expected_signature_digest=args.expected_signature_digest,
        flashcua_root=args.flashcua_root,
        live_app_path=args.live_app,
        livenet_lib_path=args.livenet_lib,
    )
    print(json.dumps(res, indent=2) if args.json else json.dumps(res))
    return 0 if res["eligible"] else 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Synapse Studio Live Parity Manifest & Verification CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_freeze = sub.add_parser("freeze", help="Freeze ReferenceBuild manifest JSON")
    p_freeze.add_argument("--output", required=True)
    p_freeze.add_argument("--hub-sha", default="")
    p_freeze.add_argument("--live-sha", default="")
    p_freeze.add_argument("--flashcua-root", default=str(DEFAULT_FLASHCUA_ROOT))
    p_freeze.add_argument("--live-app", default=str(DEFAULT_LIVE_APP_PATH))
    p_freeze.add_argument("--livenet-lib", default=str(DEFAULT_LIVENET_LIB))
    p_freeze.add_argument("--signature-digest", default=None)
    p_freeze.add_argument("--profile", default="local-default")
    p_freeze.add_argument("--provider", default="codex")
    p_freeze.add_argument("--model", default="gpt-6.1-terra")
    p_freeze.add_argument("--effort", default="low")
    p_freeze.add_argument("--service-tier", default="fast")
    p_freeze.add_argument("--grant", action="append", default=[])
    p_freeze.add_argument("--json", action="store_true")

    p_verify = sub.add_parser("verify", help="Verify ReferenceBuild or acceptance manifest")
    p_verify.add_argument("--manifest", required=True)
    p_verify.add_argument("--expected-hub-sha", default=None)
    p_verify.add_argument("--expected-live-sha", default=None)
    p_verify.add_argument("--expected-provider", default=None)
    p_verify.add_argument("--expected-model", default=None)
    p_verify.add_argument("--expected-signature-digest", default=None)
    p_verify.add_argument("--flashcua-root", default=None)
    p_verify.add_argument("--live-app", default=None)
    p_verify.add_argument("--livenet-lib", default=None)
    p_verify.add_argument("--require-parity", action="store_true")
    p_verify.add_argument("--json", action="store_true")

    p_judge = sub.add_parser("judge", help="Judge fixture events against sealed independent oracle")
    p_judge.add_argument("--case", required=True)
    p_judge.add_argument("--seed", type=int, required=True)
    p_judge.add_argument("--target-idx", type=int, default=0)
    p_judge.add_argument("--events", required=True)
    p_judge.add_argument("--deadline-ms", type=float, default=60000.0)
    p_judge.add_argument("--expected-id", default="")
    p_judge.add_argument("--json", action="store_true")

    p_base = sub.add_parser("validate-baseline", help="Validate symmetric paired baseline ledger")
    p_base.add_argument("--ledger", required=True)
    p_base.add_argument("--json", action="store_true")

    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.command == "freeze":
        return _cmd_freeze(args)
    if args.command == "judge":
        return _cmd_judge(args)
    if args.command == "validate-baseline":
        return _cmd_validate_baseline(args)
    return _cmd_verify(args)


if __name__ == "__main__":
    raise SystemExit(main())

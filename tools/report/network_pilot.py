# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Global Knowledge Network readiness evaluator separating synthetic vs live GitHub pilot proof."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from tools.report.harness_pilot import REQUIRED_DOMAINS, evaluate_pilot_manifest

MIN_PER_DOMAIN = 10
REQUIRED_SIGNOFFS: tuple[str, ...] = ("qa", "privacy", "maintainer")


@dataclass(frozen=True)
class NetworkPilotReport:
    """Immutable readiness verdict for Global Knowledge Network activation."""

    eligible: bool
    leaks: int
    unauthorized: int
    accepted: int
    verdict: str = "HOLD"
    evidence_kind: str = "synthetic"
    cross_repo_reads: int = 0
    revoked_used: int = 0
    unverified_admitted: int = 0
    hold_reasons: tuple[str, ...] = ()


def _nonneg_int(data: Mapping[str, Any], key: str) -> int:
    raw = data.get(key, 0)
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        return 1
    return raw


def evaluate_network_pilot(manifest: Mapping[str, Any]) -> NetworkPilotReport:
    """Hold activation unless real GitHub pilot proof, zero safety defects, lift, and 3 sign-offs pass."""
    evidence_kind = str(manifest.get("evidence_kind", "synthetic") or "synthetic").strip().lower()
    base = evaluate_pilot_manifest(manifest)

    leaks = _nonneg_int(manifest, "leaks")
    unauthorized = _nonneg_int(manifest, "unauthorized")
    cross_repo = _nonneg_int(manifest, "cross_repo_reads")
    revoked_used = _nonneg_int(manifest, "revoked_used")
    unverified_adm = _nonneg_int(manifest, "unverified_admitted")
    accepted_raw = manifest.get("accepted", 0)
    accepted = accepted_raw if (not isinstance(accepted_raw, bool) and isinstance(accepted_raw, int) and accepted_raw >= 0) else 0

    reasons: list[str] = list(base.hold_reasons)
    if evidence_kind not in ("github_staging", "github_pilot"):
        reasons.append("synthetic_evidence_only")
    counts = base.domain_counts or {}
    if any(counts.get(dom, 0) < MIN_PER_DOMAIN for dom in REQUIRED_DOMAINS):
        reasons.append("insufficient_domain_tasks")
    for key, val in (
        ("leaks", leaks),
        ("unauthorized", unauthorized),
        ("cross_repo_reads", cross_repo),
        ("revoked_used", revoked_used),
        ("unverified_admitted", unverified_adm),
    ):
        if val > 0:
            reasons.append(f"{key}_nonzero")
    signoffs = manifest.get("signoffs")
    if not isinstance(signoffs, Mapping) or not all(signoffs.get(role) is True for role in REQUIRED_SIGNOFFS):
        reasons.append("missing_independent_signoffs")

    dedup = tuple(dict.fromkeys(reasons))
    eligible = not dedup
    return NetworkPilotReport(
        eligible=eligible,
        leaks=leaks,
        unauthorized=unauthorized,
        accepted=accepted,
        verdict="ALLOW" if eligible else "HOLD",
        evidence_kind=evidence_kind,
        cross_repo_reads=cross_repo,
        revoked_used=revoked_used,
        unverified_admitted=unverified_adm,
        hold_reasons=dedup,
    )

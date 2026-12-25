# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
"""Frozen v10.0.0 SupportContract and read-only R100 ReleaseRecord helpers (M56/M60)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Mapping, Sequence


def _parse_utc(value: str) -> float | None:
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _canonical_sha256(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class SupportContract:
    """Frozen v10.0.0 release support surface bound to one candidate SHA (M56)."""

    candidate_sha: str
    evidence_digest: str
    status: str
    enabled_count: int
    policy_version: str = "v10.0.0"
    required_capabilities: tuple[str, ...] = ()
    optional_capabilities: tuple[str, ...] = ()
    supported_platforms: tuple[str, ...] = ()
    supported_providers: tuple[str, ...] = ()
    manual_mode_guaranteed: bool = True
    frozen_digest: str = ""
    hold_reasons: tuple[str, ...] = ()


def freeze_support_contract(
    candidate_sha: str,
    *,
    required_capabilities: Sequence[str],
    optional_capabilities: Sequence[str] = (),
    supported_platforms: Sequence[str] = (),
    supported_providers: Sequence[str] = (),
    adoption_decision: Mapping[str, Any] | Any = None,
    manual_mode_guaranteed: bool = True,
) -> SupportContract:
    """Freeze required vs optional capabilities before acceptance measurement."""
    from tools.orchestration.qa_workflow_bridge import compute_support_surface_binding

    sha = str(candidate_sha or "").strip()
    req = tuple(sorted({str(x).strip() for x in required_capabilities if str(x).strip()}))
    opt = tuple(sorted({str(x).strip() for x in optional_capabilities if str(x).strip() and str(x).strip() not in req}))
    plats = tuple(sorted({str(x).strip() for x in supported_platforms if str(x).strip()}))
    provs = tuple(sorted({str(x).strip() for x in supported_providers if str(x).strip()}))
    reasons: list[str] = []
    if not sha:
        reasons.append("missing_candidate_sha")
    if not req:
        reasons.append("empty_required_capabilities")
    if not manual_mode_guaranteed:
        reasons.append("manual_mode_not_guaranteed")
    if adoption_decision is not None:
        ad_status = adoption_decision.get("status") if isinstance(adoption_decision, Mapping) else getattr(adoption_decision, "status", "")
        if str(ad_status).lower() == "suspend":
            reasons.append("adoption_suspended")
    frozen = compute_support_surface_binding(sha, req, opt, plats)
    status = "hold" if reasons else "frozen"
    ev_dig = _canonical_sha256({"frozen_digest": frozen, "status": status, "reasons": reasons, "providers": list(provs)})
    return SupportContract(
        candidate_sha=sha,
        evidence_digest=ev_dig,
        status=status,
        enabled_count=len(req) + len(opt),
        required_capabilities=req,
        optional_capabilities=opt,
        supported_platforms=plats,
        supported_providers=provs,
        manual_mode_guaranteed=bool(manual_mode_guaranteed),
        frozen_digest=frozen,
        hold_reasons=tuple(reasons),
    )


def verify_support_contract(
    contract: SupportContract,
    *,
    observed_required: Mapping[str, bool],
    candidate_sha: str,
    proposed_required: Sequence[str] | None = None,
) -> SupportContract:
    """Verify frozen contract without permitting post-measurement scope reclassification."""
    sha = str(candidate_sha or "").strip()
    reasons: list[str] = list(contract.hold_reasons)
    if sha != contract.candidate_sha:
        reasons.append("candidate_sha_mismatch")
    if not contract.manual_mode_guaranteed and "manual_mode_not_guaranteed" not in reasons:
        reasons.append("manual_mode_not_guaranteed")
    failed = [cap for cap in contract.required_capabilities if observed_required.get(cap) is not True]
    for cap in failed:
        reasons.append(f"required_failed:{cap}")
    reclassified = False
    if proposed_required is not None:
        prop_set = {str(x).strip() for x in proposed_required if str(x).strip()}
        dropped = sorted(set(contract.required_capabilities) - prop_set)
        if dropped:
            reclassified = True
            reasons.append("post_measurement_reclassification_rejected")
    dedup = tuple(dict.fromkeys(reasons))
    if reclassified:
        status = "rejected_scope_alteration"
    elif dedup:
        status = "hold"
    else:
        status = "verified"
    ev_dig = _canonical_sha256({
        "frozen_digest": contract.frozen_digest,
        "candidate_sha": sha,
        "status": status,
        "reasons": list(dedup),
    })
    return SupportContract(
        candidate_sha=contract.candidate_sha,
        evidence_digest=ev_dig,
        status=status,
        enabled_count=contract.enabled_count,
        policy_version=contract.policy_version,
        required_capabilities=contract.required_capabilities,
        optional_capabilities=contract.optional_capabilities,
        supported_platforms=contract.supported_platforms,
        supported_providers=contract.supported_providers,
        manual_mode_guaranteed=contract.manual_mode_guaranteed,
        frozen_digest=contract.frozen_digest,
        hold_reasons=dedup,
    )


_REQUIRED_RELEASE_RECEIPTS: tuple[str, ...] = (
    "BaselineReceipt",
    "ControlTrial",
    "ReviewQueue",
    "SelectionTrial",
    "BuildReport",
    "SyncReceiptView",
    "NetworkDecision",
    "AdoptionDecision",
    "RollbackDrill",
)
_BLOCKING_RECEIPT_STATES = frozenset({
    "hold", "blocked", "failed", "suspend", "denied", "pending_field_observation", "",
})


@dataclass(frozen=True)
class ReleaseRecord:
    """Strictly read-only R100 go-or-hold release recommendation record (M60)."""

    candidate_sha: str
    evidence_digest: str
    status: str
    authorized: bool
    decision: str = "HOLD"
    support_matrix: dict[str, Any] = field(default_factory=dict)
    owners: dict[str, str] = field(default_factory=dict)
    blockers: tuple[str, ...] = ()
    waivers: tuple[str, ...] = ()
    verified_utc: str = ""
    expires_utc: str = ""
    rollback_ref: str = ""
    follow_up_utc: str = ""
    network_authorized: bool = False
    connector_authorized: bool = False
    read_only: bool = True


def _validate_receipt_entry(key: str, rec: Any, sha: str) -> list[str]:
    if not isinstance(rec, Mapping):
        return [f"missing_receipt:{key}"]
    out: list[str] = []
    if str(rec.get("candidate_sha") or "").strip() != sha:
        out.append(f"sha_mismatch:{key}")
    if str(rec.get("status") or "").strip().lower() in _BLOCKING_RECEIPT_STATES:
        out.append(f"receipt_not_ready:{key}")
    if key == "BuildReport" and rec.get("reconciled") is not True:
        out.append("build_report_unreconciled")
    if key == "SelectionTrial" and int(rec.get("missed_critical") or 0) > 0:
        out.append("selection_missed_critical")
    if key == "SyncReceiptView" and int(rec.get("disputed") or 0) > 0:
        out.append("sync_disputed_items")
    if key == "RollbackDrill" and int(rec.get("recovery_minutes") or 0) > 30:
        out.append("rollback_recovery_too_slow")
    return out


def build_release_record(
    *,
    candidate_sha: str,
    receipts: Mapping[str, Mapping[str, Any]],
    support_matrix: Mapping[str, Any],
    owners: Mapping[str, str],
    qa_lead_approved: bool,
    service_owner_approved: bool,
    network_approved: bool = False,
    connector_approved: bool = False,
    rollback_ref: str = "",
    verified_utc: str = "",
    expires_utc: str = "",
    follow_up_utc: str = "",
    waivers: Sequence[str] = (),
    explicit_denial: bool = False,
    now_utc: str | None = None,
) -> ReleaseRecord:
    """Assemble a read-only R100 go/hold/deny recommendation (never executes release)."""
    sha = str(candidate_sha or "").strip()
    blockers: list[str] = []
    if not sha:
        blockers.append("missing_candidate_sha")
    if not isinstance(support_matrix, Mapping) or not support_matrix:
        blockers.append("missing_support_matrix")
    clean_owners = {str(k).strip(): str(v).strip() for k, v in (owners or {}).items() if str(k).strip() and str(v).strip()}
    if not clean_owners:
        blockers.append("missing_owners")
    if not str(rollback_ref).strip():
        blockers.append("missing_rollback_ref")
    if not str(verified_utc).strip() or not str(expires_utc).strip() or not str(follow_up_utc).strip():
        blockers.append("missing_timestamps")
    else:
        ref_now = _parse_utc(now_utc) if now_utc else datetime.now(timezone.utc).timestamp()
        exp_ts = _parse_utc(expires_utc)
        if exp_ts is None or ref_now is None:
            blockers.append("invalid_timestamps")
        elif exp_ts <= ref_now:
            blockers.append("release_record_expired")

    recs = receipts if isinstance(receipts, Mapping) else {}
    for key in _REQUIRED_RELEASE_RECEIPTS:
        blockers.extend(_validate_receipt_entry(key, recs.get(key), sha))
    if not qa_lead_approved:
        blockers.append("missing_qa_lead_approval")
    if not service_owner_approved:
        blockers.append("missing_service_owner_approval")

    dedup = tuple(dict.fromkeys(blockers))
    if explicit_denial:
        status, decision, authorized = "denied", "DENY", False
    elif dedup:
        status, decision, authorized = "hold", "HOLD", False
    else:
        status, decision, authorized = "ready", "RECOMMEND_GO", True

    raw_net = recs.get("NetworkDecision")
    net_rec: Mapping[str, Any] = raw_net if isinstance(raw_net, Mapping) else {}
    raw_sync = recs.get("SyncReceiptView")
    sync_rec: Mapping[str, Any] = raw_sync if isinstance(raw_sync, Mapping) else {}
    net_auth = bool(authorized and network_approved and str(net_rec.get("verdict") or "").upper() == "ALLOW")
    conn_auth = bool(authorized and connector_approved and int(sync_rec.get("disputed") or 0) == 0)
    clean_waivers = tuple(str(w).strip() for w in waivers if str(w).strip())
    ev_dig = _canonical_sha256({
        "candidate_sha": sha,
        "status": status,
        "decision": decision,
        "authorized": authorized,
        "blockers": list(dedup),
        "network_authorized": net_auth,
        "connector_authorized": conn_auth,
    })
    return ReleaseRecord(
        candidate_sha=sha,
        evidence_digest=ev_dig,
        status=status,
        authorized=authorized,
        decision=decision,
        support_matrix=dict(support_matrix or {}),
        owners=clean_owners,
        blockers=dedup,
        waivers=clean_waivers,
        verified_utc=str(verified_utc).strip(),
        expires_utc=str(expires_utc).strip(),
        rollback_ref=str(rollback_ref).strip(),
        follow_up_utc=str(follow_up_utc).strip(),
        network_authorized=net_auth,
        connector_authorized=conn_auth,
        read_only=True,
    )

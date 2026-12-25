# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""SHA-256 hash-chained redacted evidence collector built on QaEventStream."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Dict, List, Mapping, Optional, Tuple

_RAW_COORD_LOCATOR_RE = re.compile(
    r"(?:^coord:|^mouse_click:|\b\d{1,5}\s*,\s*\d{1,5}\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class EvidenceVerdict:
    """Verified QA evidence verdict enforcing hash-chain integrity and semantic POM export."""

    run_id: str
    chain_valid: bool
    effect_verified: bool
    exportable: bool
    reason: str = ""


def evaluate_evidence_verdict(
    *,
    run_id: str,
    chain_valid: bool,
    effect_verified: bool,
    grant_valid: bool,
    screenshot_digest_ok: bool,
    assertion_passed: bool,
    exported_locators: Tuple[str, ...] = (),
) -> EvidenceVerdict:
    """Block verified/exportable status on broken chain, tamper, stale grant, missing proof, or raw coords."""
    if not chain_valid:
        return EvidenceVerdict(run_id, False, bool(effect_verified), False, "broken_evidence_chain")
    if not grant_valid:
        return EvidenceVerdict(run_id, True, bool(effect_verified), False, "stale_grant")
    if not screenshot_digest_ok:
        return EvidenceVerdict(run_id, True, bool(effect_verified), False, "tampered_screenshot")
    if not effect_verified:
        return EvidenceVerdict(run_id, True, False, False, "missing_postcondition")
    if not assertion_passed:
        return EvidenceVerdict(run_id, True, True, False, "failed_assertion")
    for loc in exported_locators:
        if _RAW_COORD_LOCATOR_RE.search(str(loc or "").strip()):
            return EvidenceVerdict(run_id, True, True, False, "raw_coordinates_not_exportable")
    return EvidenceVerdict(run_id, True, True, True, "verified")

from tools.computer_use.contracts import (
    CuActionReceiptDTO,
    CuErrorCode,
    CuMode,
    ExecutionSurface,
)
from tools.computer_use.policy_guard import redact_sensitive_summary
from tools.orchestration.qa_event_stream import QaEventStream


class CuEvidenceCollector:
    """Records redacted action receipts into an immutable hash-chained JSONL timeline."""

    def __init__(self, *, output_dir: Path, session_id: str = "cu-session") -> None:
        self.output_dir = Path(output_dir).resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.session_id = session_id
        self.stream_file = self.output_dir / "events.jsonl"
        self._stream = QaEventStream(repo_root=str(self.output_dir))
        self._stream.init_stream(session_id, str(self.stream_file))
        self._by_action_id: Dict[str, CuActionReceiptDTO] = {}
        self.receipts: List[CuActionReceiptDTO] = []

    def record_action(
        self,
        *,
        action_id: str,
        action: str,
        selector: str,
        value: str,
        mode: CuMode,
        surface: ExecutionSurface,
        ok: bool,
        latency_ms: float,
        screenshot_path: Optional[str] = None,
        error_code: Optional[CuErrorCode] = None,
        replay: Optional[Dict[str, object]] = None,
    ) -> CuActionReceiptDTO:
        """Append redacted event to hash-chained timeline with action_id deduplication."""
        existing = self._by_action_id.get(action_id)
        if existing is not None:
            return existing

        summary = redact_sensitive_summary(action, value, selector)
        payload: Dict[str, object] = {
            "action_id": action_id,
            "action": action,
            "selector": selector,
            "summary": summary,
            "mode": mode,
            "surface": surface,
            "ok": ok,
            "latency_ms": round(latency_ms, 3),
            "error_code": error_code,
        }
        if replay is not None:
            payload["replay"] = replay
        if screenshot_path:
            payload["screenshot_path"] = screenshot_path

        event_result = self._stream.record_event(
            str(self.stream_file),
            "CU_ACTION",
            "computer_use",
            payload,
        )
        event_hash = str(event_result.get("event_hash", ""))
        if not event_hash:
            event_hash = hashlib.sha256(
                json.dumps(payload, sort_keys=True).encode("utf-8")
            ).hexdigest()

        receipt = CuActionReceiptDTO(
            action_id=action_id,
            ok=ok,
            mode=mode,
            surface=surface,
            latency_ms=latency_ms,
            evidence_sha256=event_hash,
            redacted_summary=summary,
            error_code=error_code,
        )
        self._by_action_id[action_id] = receipt
        self.receipts.append(receipt)
        return receipt

    def attach_verified_step_evidence(
        self,
        *,
        action_id: str,
        action: str,
        selector: str,
        value: str,
        mode: CuMode,
        surface: ExecutionSurface,
        ok: bool,
        latency_ms: float,
        masked_crop_hash: str = "",
        state_delta_hash: str = "",
        provider_id: str = "",
        timing_ms: Optional[Mapping[str, float]] = None,
        error_code: Optional[CuErrorCode] = None,
    ) -> CuActionReceiptDTO:
        """Append sanitized step bound to masked crop hash, state delta, provider, and timing."""
        replay_meta: Dict[str, object] = {
            "masked_crop_hash": str(masked_crop_hash),
            "state_delta_hash": str(state_delta_hash),
            "provider_id": str(provider_id),
            "timing_ms": dict(timing_ms or {}),
        }
        existing = self._by_action_id.get(action_id)
        if existing is not None:
            return existing
        summary = redact_sensitive_summary(action, value, selector)
        payload: Dict[str, object] = {
            "action_id": action_id,
            "action": action,
            "selector": selector,
            "summary": summary,
            "mode": mode,
            "surface": surface,
            "ok": ok,
            "latency_ms": round(latency_ms, 3),
            "error_code": error_code,
            "masked_crop_hash": str(masked_crop_hash),
            "state_delta_hash": str(state_delta_hash),
            "provider_id": str(provider_id),
            "timing_ms": dict(timing_ms or {}),
            "replay": replay_meta,
        }
        event_result = self._stream.record_event(str(self.stream_file), "CU_ACTION", "computer_use", payload)
        event_hash = str(event_result.get("event_hash", "")) or hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode("utf-8")
        ).hexdigest()
        receipt = CuActionReceiptDTO(
            action_id=action_id,
            ok=ok,
            mode=mode,
            surface=surface,
            latency_ms=latency_ms,
            evidence_sha256=event_hash,
            redacted_summary=summary,
            error_code=error_code,
        )
        self._by_action_id[action_id] = receipt
        self.receipts.append(receipt)
        return receipt

    def verify_chain(self) -> bool:
        """Verify continuous SHA-256 hash chain across all recorded entries."""
        try:
            result = self._stream.verify_stream(str(self.stream_file))
        except (AttributeError, TypeError, OSError, ValueError):
            return False
        return bool(result.get("verified") and (
            not self.receipts or result.get("final_event_hash") == self.receipts[-1].evidence_sha256
        ))

    def dump_jsonl(self) -> str:
        """Return full JSONL audit timeline text."""
        if not self.stream_file.is_file():
            return ""
        return self.stream_file.read_text(encoding="utf-8")

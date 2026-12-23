# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""SHA-256 hash-chained redacted evidence collector built on QaEventStream."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Dict, List, Optional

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

    def verify_chain(self) -> bool:
        """Verify continuous SHA-256 hash chain across all recorded entries."""
        if not self.stream_file.is_file():
            return False
        prev_hash: Optional[str] = None
        for line in self.stream_file.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            if not isinstance(entry, dict):
                return False
            if prev_hash is not None and entry.get("prev_hash") != prev_hash:
                return False
            cur_hash = entry.get("event_hash")
            if not isinstance(cur_hash, str) or len(cur_hash) != 64:
                return False
            prev_hash = cur_hash
        return prev_hash is not None

    def dump_jsonl(self) -> str:
        """Return full JSONL audit timeline text."""
        if not self.stream_file.is_file():
            return ""
        return self.stream_file.read_text(encoding="utf-8")

# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Project-scoped quarantine inbox with atomic cursors, revocation persistence, and size bounds."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Mapping, Sequence

from tools.orchestration.network_bundle import canonical_card_bytes, card_digest, parse_card_json_bytes
from tools.orchestration.network_policy import FeedCursor

MAX_PACK_BYTES = 1024 * 1024  # 1 MiB per selected domain pack


@dataclass(frozen=True)
class QuarantineBatch:
    """Summary of one verified release pull stored in project-local quarantine."""

    audience: str
    accepted: int
    rejected: int
    sequence: int
    revoked_applied: int = 0
    cursor_digest: str = ""


def _parse_utc(value: str) -> datetime | None:
    raw = str(value or "").strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def handle_not_modified(*, cached_expires_utc: str, now_utc: str) -> bool:
    """Verify HTTP 304 cannot renew an already-expired cached release manifest."""
    exp = _parse_utc(cached_expires_utc)
    now = _parse_utc(now_utc)
    if exp is None or now is None or now > exp:
        raise ValueError("HTTP 304 cannot renew an expired or invalid cached manifest")
    return True


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, val in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key rejected: {key}")
        obj[key] = val
    return obj


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, sort_keys=True, indent=2, ensure_ascii=True).encode("utf-8")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / "pending"
        pending.write_bytes(raw)
        os.replace(pending, path)


class QuarantineInbox:
    """Stores unverified downloaded domain cards isolated by project_scope."""

    def __init__(self, root_dir: Path, *, project_scope: str) -> None:
        if not isinstance(project_scope, str) or not project_scope.strip():
            raise ValueError("project_scope must be a non-empty string")
        self.project_scope = project_scope.strip()
        self.root_dir = Path(root_dir).resolve() / self.project_scope
        self._revoked_file = self.root_dir / "revoked.json"
        self._cards_file = self.root_dir / "quarantine.json"
        self._cursors_file = self.root_dir / "cursors.json"
        self._receipts_file = self.root_dir / "historical_receipts.json"

    def revoked_digests(self) -> set[str]:
        if not self._revoked_file.is_file():
            return set()
        raw = json.loads(self._revoked_file.read_text(encoding="utf-8"))
        return {str(x).lower() for x in raw} if isinstance(raw, list) else set()

    def apply_revocations(self, digests: Sequence[str]) -> int:
        current = self.revoked_digests()
        incoming = {str(d).strip().lower() for d in digests if str(d).strip()}
        merged = sorted(current | incoming)
        added = len(merged) - len(current)
        _atomic_write_json(self._revoked_file, merged)
        # Drop any previously quarantined card matching a newly revoked digest
        cards = self._load_cards()
        kept = [c for c in cards if c.get("digest") not in set(merged)]
        if len(kept) != len(cards):
            _atomic_write_json(self._cards_file, kept)
        return added

    def _load_cards(self) -> list[dict[str, Any]]:
        if not self._cards_file.is_file():
            return []
        raw = json.loads(self._cards_file.read_text(encoding="utf-8"))
        return [c for c in raw if isinstance(c, dict)] if isinstance(raw, list) else []

    def stage_pack(
        self,
        domain: str,
        pack_bytes: bytes,
        *,
        expected_sha256: str,
        sequence: int,
        expires_utc: str,
    ) -> tuple[int, int]:
        """Validate pack size, SHA-256 digest, and each card before persisting to quarantine."""
        if not isinstance(pack_bytes, (bytes, bytearray)) or len(pack_bytes) > MAX_PACK_BYTES:
            raise ValueError(f"Domain pack exceeds size limit ({MAX_PACK_BYTES} bytes)")
        actual_sha = hashlib.sha256(pack_bytes).hexdigest()
        if not expected_sha256 or actual_sha != expected_sha256:
            raise ValueError("Domain pack sha256 digest mismatch (possible cache substitution)")
        parsed = json.loads(pack_bytes.decode("utf-8"), object_pairs_hook=_reject_duplicate_pairs)
        raw_cards = parsed.get("cards", []) if isinstance(parsed, Mapping) else []
        if not isinstance(raw_cards, list):
            raise ValueError("Domain pack cards must be a list")

        revoked = self.revoked_digests()
        existing = self._load_cards()
        by_digest = {c["digest"]: c for c in existing if "digest" in c}
        accepted = 0
        rejected = 0
        for item in raw_cards:
            try:
                encoded = json.dumps(item, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
                card = parse_card_json_bytes(encoded)
                if card.domain != domain:
                    rejected += 1
                    continue
                dig = card_digest(card)
                if dig in revoked:
                    rejected += 1
                    continue
                by_digest[dig] = {
                    "digest": dig,
                    "domain": card.domain,
                    "card": json.loads(canonical_card_bytes(card).decode("utf-8")),
                    "sequence": int(sequence),
                    "manifest_expires_utc": expires_utc,
                    "verification_status": "unverified",
                    "project_scope": self.project_scope,
                }
                accepted += 1
            except ValueError:
                rejected += 1
        _atomic_write_json(self._cards_file, [by_digest[k] for k in sorted(by_digest)])
        return accepted, rejected

    def list_quarantined(self, domain: str | None = None) -> tuple[dict[str, Any], ...]:
        revoked = self.revoked_digests()
        rows = [
            c for c in self._load_cards()
            if c.get("digest") not in revoked and (domain is None or c.get("domain") == domain)
        ]
        return tuple(rows)

    def clear_all(self) -> None:
        """Delete quarantined cards and cursors upon opt-out cleanup."""
        for f in (self._cards_file, self._cursors_file):
            if f.is_file():
                f.unlink()

    def load_cursor(self, audience: str, repository_id: str, domain: str) -> FeedCursor:
        key = f"{audience}:{repository_id}:{domain}"
        if not self._cursors_file.is_file():
            return FeedCursor(audience, repository_id, domain, 0, "")
        data = json.loads(self._cursors_file.read_text(encoding="utf-8"))
        row = data.get(key) if isinstance(data, dict) else None
        if not isinstance(row, dict):
            return FeedCursor(audience, repository_id, domain, 0, "")
        return FeedCursor(**row)

    def save_cursor(self, cursor: FeedCursor) -> None:
        key = f"{cursor.audience}:{cursor.repository_id}:{cursor.domain}"
        data = json.loads(self._cursors_file.read_text(encoding="utf-8")) if self._cursors_file.is_file() else {}
        if not isinstance(data, dict):
            data = {}
        data[key] = asdict(cursor)
        _atomic_write_json(self._cursors_file, data)

    def record_historical_receipt(self, receipt: Mapping[str, Any]) -> None:
        """Append an immutable historical admission/withdrawal receipt preserved across clear_all."""
        current = list(self.list_historical_receipts())
        current.append(dict(receipt))
        _atomic_write_json(self._receipts_file, current)

    def list_historical_receipts(self) -> tuple[dict[str, Any], ...]:
        if not self._receipts_file.is_file():
            return ()
        raw = json.loads(self._receipts_file.read_text(encoding="utf-8"))
        return tuple(r for r in raw if isinstance(r, dict)) if isinstance(raw, list) else ()

    def is_stale_replay(self, audience: str, repository_id: str, domain: str, sequence: int) -> bool:
        """Return True when an incoming release sequence falls behind the stored cursor."""
        if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
            return True
        cur = self.load_cursor(audience, repository_id, domain)
        return cur.sequence > 0 and sequence < cur.sequence

# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""Application choice resolution and ambiguity guards for instant_launcher."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Callable, Dict, Optional, Sequence, Tuple

from tools.computer_use.grounding.ax_matcher import fold_diacritics, normalize_unicode_nfc


@dataclass(frozen=True)
class AppChoice:
    """Resolved installed/running application identity enforcing explicit ambiguity handling."""

    bundle_id: str
    location_hash: str
    pid: Optional[int]
    match_kind: str
    ambiguity_count: int
    candidates: Tuple[str, ...] = ()


def _match_catalog_entries(
    query: str,
    entries: Sequence[Dict[str, object]],
) -> Tuple[str, list[Dict[str, object]]]:
    q_nfc = normalize_unicode_nfc(query)
    q_low = q_nfc.casefold()
    by_bid = [e for e in entries if str(e.get("bundle_id") or "").strip().casefold() == q_low]
    if by_bid:
        return "bundle_id", by_bid
    exact = [
        e for e in entries
        if q_nfc in {
            normalize_unicode_nfc(str(e.get("display_name") or "")),
            normalize_unicode_nfc(str(e.get("localized_name") or "")),
        }
    ]
    if exact:
        return "exact_unicode", exact
    q_fold = fold_diacritics(q_nfc)
    folded = [
        e for e in entries
        if q_fold and q_fold in {
            fold_diacritics(str(e.get("display_name") or "")),
            fold_diacritics(str(e.get("localized_name") or "")),
        }
    ]
    if folded:
        return "folded_alias", folded
    return "", []


def resolve_app_choice(
    query: str,
    *,
    catalog: Sequence[Dict[str, object]],
    running: Sequence[Dict[str, object]] = (),
    refresh_fn: Optional[Callable[[], Sequence[Dict[str, object]]]] = None,
) -> Optional[AppChoice]:
    """Resolve an app unambiguously, refreshing stale catalog once on miss, never guessing fuzzy collisions."""
    clean = (query or "").strip()
    if not clean:
        return None
    kind, hits = _match_catalog_entries(clean, catalog)
    if not hits and refresh_fn is not None:
        kind, hits = _match_catalog_entries(clean, refresh_fn())
    if not hits:
        return None
    if len(hits) > 1:
        cands = tuple(str(h.get("bundle_id") or h.get("display_name") or "") for h in hits)
        return AppChoice(
            bundle_id="",
            location_hash="",
            pid=None,
            match_kind="ambiguous",
            ambiguity_count=len(hits),
            candidates=cands,
        )
    entry = hits[0]
    bid = str(entry.get("bundle_id") or "")
    path_str = str(entry.get("path") or "")
    loc_hash = hashlib.sha256(path_str.encode("utf-8")).hexdigest() if path_str else ""
    pid: Optional[int] = None
    for proc in running:
        raw_pid = proc.get("pid")
        if bid and str(proc.get("bundle_id") or "") == bid and isinstance(raw_pid, int) and not isinstance(raw_pid, bool):
            pid = raw_pid
            break
    return AppChoice(
        bundle_id=bid,
        location_hash=loc_hash,
        pid=pid,
        match_kind=kind,
        ambiguity_count=1,
        candidates=(bid,),
    )

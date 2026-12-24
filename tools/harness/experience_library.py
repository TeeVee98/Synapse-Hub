# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TTL-bounded causal experience library with Gate 9 collision guard and top-K retrieval."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import time
from typing import Any, Mapping

from tools.core import repair_memory
from tools.harness import leak_tripwire
from tools.harness.causal_reflector import CausalLesson
from tools.harness.surface import (
    HarnessSurface,
    SurfaceSpec,
    SurfaceViolationError,
    _CORE_LOCKED_FILES,
    _in_roots,
    _normalize_rel_path,
)
from tools.lint import skill_collision_guard

TTL_SECONDS = repair_memory.MAX_AGE  # 90 * 86400 (ADR-0079)
MAX_ENTRIES = repair_memory.MAX_EVENTS  # 2048
COLLISION_THRESHOLD = 0.75
MAX_LESSON_BYTES = repair_memory.MAX_PATCH_BYTES  # 4096
_VALID_MODES: frozenset[str] = frozenset({"agg", "seq"})


@dataclass(frozen=True)
class LibraryAdmission:
    """Admission decision for one causal lesson entering the experience library."""

    entry_id: str
    admitted: bool
    reason: str
    collision_score: float
    quarantined: bool = False
    archived_telemetry: bool = False


@dataclass(frozen=True)
class LibraryEntry:
    """Persisted non-confounded causal experience entry."""

    entry_id: str
    task_id: str
    task_seq: int
    domain: str
    verdict: str
    component: str
    cue: str
    lesson: str
    evidence: str
    created_at: int
    source_hash: str
    loop_mode: str


_ID_ALPHABET = "ghijklmnopqrstuvwxyz"


def _body_digest(text: str) -> str:
    norm = " ".join(str(text).lower().split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def compute_entry_id(lesson: CausalLesson) -> str:
    """Compute a stable canary-safe deduplication identifier from semantic lesson fields."""
    payload = json.dumps(
        [lesson.domain, lesson.verdict, lesson.component, lesson.cue.strip(), lesson.lesson.strip()],
        ensure_ascii=True,
    ).encode("utf-8")
    digest = int.from_bytes(hashlib.sha256(payload).digest()[:10], "big")
    chars: list[str] = []
    base = len(_ID_ALPHABET)
    for _ in range(12):
        digest, rem = divmod(digest, base)
        chars.append(_ID_ALPHABET[rem])
    return "el-" + "".join(chars)


def _component_on_surface(component: str, surface: HarnessSurface | SurfaceSpec) -> bool:
    if not component:
        return False
    try:
        norm = _normalize_rel_path(component)
    except SurfaceViolationError:
        return False
    if norm in _CORE_LOCKED_FILES:
        return False
    if norm == "AGENTS.md":
        return True
    if norm in surface.immutable_paths:
        return False
    if isinstance(surface, SurfaceSpec):
        return (
            norm in surface.always_on_paths
            or _in_roots(norm, surface.skill_roots)
            or _in_roots(norm, surface.script_roots)
        )
    return True


def _max_collision_score(text: str, existing_descriptions: Mapping[str, str] | None) -> float:
    if not existing_descriptions:
        return 0.0
    tokens_map = {"__candidate__": skill_collision_guard.tokenize(text)}
    if not tokens_map["__candidate__"]:
        return 0.0
    for key in sorted(existing_descriptions):
        toks = skill_collision_guard.tokenize(str(existing_descriptions[key]))
        if toks:
            tokens_map[f"ref:{key}"] = toks
    if len(tokens_map) == 1:
        return 0.0
    vectors = skill_collision_guard.build_tfidf_vectors(tokens_map)
    cand_vec = vectors["__candidate__"]
    return max(
        (skill_collision_guard.cosine_similarity(cand_vec, vec) for k, vec in vectors.items() if k != "__candidate__"),
        default=0.0,
    )


def admit_lesson(
    lesson: CausalLesson,
    surface: HarnessSurface | SurfaceSpec,
    leak: leak_tripwire.LeakVerdict,
    *,
    existing_descriptions: Mapping[str, str] | None = None,
    verifier_backed: bool = True,
    collision_threshold: float = COLLISION_THRESHOLD,
) -> LibraryAdmission:
    """Gate one CausalLesson on verification, anti-leak, surface scope, causality, and Gate 9 collision."""
    entry_id = compute_entry_id(lesson)
    if verifier_backed is not True:
        return LibraryAdmission(entry_id, False, "not_verifier_backed", 0.0)
    if leak.clean is not True:
        return LibraryAdmission(entry_id, False, "leak_verdict_dirty", 0.0, quarantined=True)
    if lesson.verdict == "confounded":
        return LibraryAdmission(entry_id, False, "confounded_telemetry_only", 0.0, archived_telemetry=True)
    if lesson.verdict == "no observed effect":
        return LibraryAdmission(entry_id, False, "no_observed_effect", 0.0)

    combined = f"{lesson.cue}\n{lesson.lesson}\n{lesson.evidence}"
    if len(combined.encode("utf-8")) > MAX_LESSON_BYTES:
        return LibraryAdmission(entry_id, False, "oversized_lesson", 0.0, quarantined=True)
    if repair_memory._SENSITIVE.search(combined):
        return LibraryAdmission(entry_id, False, "sensitive_pattern", 0.0, quarantined=True)
    fields = {"cue": lesson.cue, "lesson": lesson.lesson, "evidence": lesson.evidence}
    if not leak_tripwire.is_clean_text(fields, check_prompt_terms=True).clean:
        return LibraryAdmission(entry_id, False, "leak_detected", 0.0, quarantined=True)
    if not _component_on_surface(lesson.component, surface):
        return LibraryAdmission(entry_id, False, "off_surface_component", 0.0, quarantined=True)

    score = _max_collision_score(lesson.lesson, existing_descriptions)
    if score >= float(collision_threshold):
        return LibraryAdmission(entry_id, False, "gate9_collision", round(score, 6))
    return LibraryAdmission(entry_id, True, "admitted", round(score, 6))


class ExperienceLibrary:
    """Mode-isolated, TTL-bounded causal experience store with deterministic markdown indexes."""

    def __init__(
        self,
        root_dir: Path,
        *,
        loop_mode: str = "agg",
        existing_descriptions: Mapping[str, str] | None = None,
        max_entries: int = MAX_ENTRIES,
        ttl_seconds: int = TTL_SECONDS,
    ) -> None:
        if loop_mode not in _VALID_MODES:
            raise ValueError(f"Unsupported loop_mode: {loop_mode}")
        if isinstance(max_entries, bool) or not isinstance(max_entries, int) or max_entries < 1:
            raise ValueError("max_entries must be a positive integer")
        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or ttl_seconds < 1:
            raise ValueError("ttl_seconds must be a positive integer")
        self.loop_mode = loop_mode
        self.root_dir = Path(root_dir).resolve() / loop_mode
        self.existing_descriptions = dict(existing_descriptions) if existing_descriptions else {}
        self.max_entries = max_entries
        self.ttl_seconds = ttl_seconds
        self._entries_file = self.root_dir / "entries.json"
        self._index_file = self.root_dir / "INDEX.md"
        self._experience_file = self.root_dir / "EXPERIENCE.md"
        self._telemetry_file = self.root_dir / "telemetry" / "confounded.jsonl"
        self._network_refs_file = self.root_dir / "network_refs.json"
        self._entries: list[LibraryEntry] = self._load_entries()

    def network_refs_count(self) -> int:
        """Return count of bounded local-verified network references without affecting offline entries."""
        if not self._network_refs_file.is_file():
            return 0
        raw = json.loads(self._network_refs_file.read_text(encoding="utf-8"))
        return len(raw) if isinstance(raw, list) else 0

    def record_network_ref(self, ref: Mapping[str, Any]) -> None:
        """Append one deduplicated network lesson reference without touching offline entries."""
        dig = str(ref.get("lesson_digest", "") or "").strip()
        if not dig:
            raise ValueError("Network reference requires lesson_digest")
        raw = json.loads(self._network_refs_file.read_text(encoding="utf-8")) if self._network_refs_file.is_file() else []
        items = [r for r in raw if isinstance(r, dict)] if isinstance(raw, list) else []
        if any(r.get("lesson_digest") == dig for r in items):
            return
        items.append(dict(ref))
        self._write_text(self._network_refs_file, json.dumps(items, indent=2, sort_keys=True) + "\n")

    def clear_network_refs(self) -> int:
        """Delete persisted network references on opt-out without creating missing directories."""
        if not self._network_refs_file.is_file():
            return 0
        count = self.network_refs_count()
        self._network_refs_file.unlink()
        return count

    def _load_entries(self) -> list[LibraryEntry]:
        if not self._entries_file.is_file():
            return []
        raw = json.loads(self._entries_file.read_text(encoding="utf-8"))
        return [LibraryEntry(**item) for item in raw]

    def _write_text(self, path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.replace("\r\n", "\n").encode("utf-8"))

    def _append_telemetry(self, lesson: CausalLesson, task_seq: int, now: int) -> None:
        self._telemetry_file.parent.mkdir(parents=True, exist_ok=True)
        row = {
            "entry_id": compute_entry_id(lesson),
            "task_id": lesson.task_id,
            "task_seq": task_seq,
            "domain": lesson.domain,
            "verdict": lesson.verdict,
            "source_hash": lesson.source_hash,
            "observed_at": now,
        }
        existing = self._telemetry_file.read_text(encoding="utf-8") if self._telemetry_file.is_file() else ""
        self._write_text(self._telemetry_file, existing + json.dumps(row, sort_keys=True) + "\n")

    def _persist(
        self,
        *,
        added_entry: LibraryEntry | None = None,
        removed_entries: tuple[LibraryEntry, ...] = (),
        full_sync: bool = False,
    ) -> None:
        self._entries.sort(key=lambda e: (e.task_seq, e.created_at, e.entry_id))
        serialized = json.dumps([asdict(e) for e in self._entries], indent=2, sort_keys=True) + "\n"
        self._write_text(self._entries_file, serialized)

        valid_rel: set[Path] = set()
        index_lines = [f"# Experience Library Index ({self.loop_mode})", ""]
        exp_lines = [f"# Experience Summaries ({self.loop_mode})", ""]
        for entry in self._entries:
            rel = Path("components") / entry.domain / f"{entry.entry_id}.md"
            valid_rel.add(rel)
            if full_sync or (added_entry is not None and entry.entry_id == added_entry.entry_id):
                comp_body = (
                    f"# {entry.entry_id}\n\n"
                    f"- domain: {entry.domain}\n"
                    f"- verdict: {entry.verdict}\n"
                    f"- component: {entry.component}\n"
                    f"- cue: {entry.cue}\n"
                    f"- evidence: {entry.evidence}\n\n"
                    f"{entry.lesson}\n"
                )
                self._write_text(self.root_dir / rel, comp_body)
            index_lines.append(f"- [{entry.entry_id}]({rel.as_posix()}) | {entry.domain} | {entry.verdict} | {entry.cue}")
            exp_lines.append(f"## {entry.entry_id} ({entry.domain})\n{entry.lesson}\n")

        if full_sync:
            comp_root = self.root_dir / "components"
            if comp_root.is_dir():
                for existing_md in sorted(comp_root.rglob("*.md")):
                    if existing_md.relative_to(self.root_dir) not in valid_rel:
                        existing_md.unlink()
        else:
            for rem in removed_entries:
                rem_path = self.root_dir / "components" / rem.domain / f"{rem.entry_id}.md"
                if rem_path.is_file():
                    rem_path.unlink()

        self._write_text(self._index_file, "\n".join(index_lines) + "\n")
        self._write_text(self._experience_file, "\n".join(exp_lines) + "\n")

    def index_digest(self) -> str:
        """Return SHA-256 digest of INDEX.md or empty digest when no entries are persisted."""
        if not self._index_file.is_file():
            return hashlib.sha256(b"").hexdigest()
        return hashlib.sha256(self._index_file.read_bytes()).hexdigest()

    def record(
        self,
        lesson: CausalLesson,
        *,
        task_seq: int,
        surface: HarnessSurface | SurfaceSpec,
        leak: leak_tripwire.LeakVerdict,
        verifier_backed: bool = True,
        collision_threshold: float = COLLISION_THRESHOLD,
        now: int | None = None,
    ) -> LibraryAdmission:
        """Validate, deduplicate, archive confounded telemetry, or persist an admitted lesson."""
        ts = int(time.time()) if now is None else int(now)
        expired_removed = self._apply_retention(ts)
        adm = admit_lesson(
            lesson,
            surface,
            leak,
            existing_descriptions=self.existing_descriptions,
            verifier_backed=verifier_backed,
            collision_threshold=collision_threshold,
        )
        if adm.archived_telemetry:
            if expired_removed:
                self._persist(removed_entries=expired_removed)
            self._append_telemetry(lesson, task_seq, ts)
            return adm
        if not adm.admitted:
            if expired_removed:
                self._persist(removed_entries=expired_removed)
            return adm
        if any(e.entry_id == adm.entry_id for e in self._entries):
            if expired_removed:
                self._persist(removed_entries=expired_removed)
            return LibraryAdmission(adm.entry_id, False, "duplicate_entry", adm.collision_score)
        body_hash = _body_digest(lesson.lesson)
        if any(_body_digest(e.lesson) == body_hash for e in self._entries):
            if expired_removed:
                self._persist(removed_entries=expired_removed)
            return LibraryAdmission(adm.entry_id, False, "duplicate_lesson_body", adm.collision_score)
        entry = LibraryEntry(
            entry_id=adm.entry_id,
            task_id=lesson.task_id,
            task_seq=int(task_seq),
            domain=lesson.domain,
            verdict=lesson.verdict,
            component=lesson.component,
            cue=lesson.cue,
            lesson=lesson.lesson,
            evidence=lesson.evidence,
            created_at=ts,
            source_hash=lesson.source_hash,
            loop_mode=self.loop_mode,
        )
        self._entries.append(entry)
        cap_removed = self._apply_retention(ts)
        all_removed = expired_removed + cap_removed
        self._persist(added_entry=entry, removed_entries=all_removed)
        return adm

    def _apply_retention(self, now: int) -> tuple[LibraryEntry, ...]:
        cutoff = now - self.ttl_seconds
        expired = [e for e in self._entries if e.created_at <= cutoff]
        kept = [e for e in self._entries if e.created_at > cutoff]
        kept.sort(key=lambda e: (e.task_seq, e.created_at, e.entry_id))
        overflow: list[LibraryEntry] = []
        if len(kept) > self.max_entries:
            overflow = kept[: len(kept) - self.max_entries]
            kept = kept[-self.max_entries :]
        self._entries = kept
        return tuple(expired + overflow)

    def prune(self, *, now: int | None = None) -> int:
        """Remove expired or over-cap entries and refresh markdown indexes."""
        ts = int(time.time()) if now is None else int(now)
        removed = self._apply_retention(ts)
        if removed or self._entries_file.is_file():
            self._persist(removed_entries=removed, full_sync=True)
        return len(removed)

    def retain(self, max_task_seq: int) -> tuple[LibraryEntry, ...]:
        """Return admitted entries strictly earlier than max_task_seq."""
        return tuple(
            e for e in sorted(self._entries, key=lambda x: (x.task_seq, x.created_at, x.entry_id))
            if e.task_seq < max_task_seq and e.verdict != "confounded"
        )

    def retrieve_top_k(
        self,
        domain: str,
        cue: str,
        *,
        k: int = 5,
        before_task_seq: int | None = None,
        now: int | None = None,
    ) -> tuple[LibraryEntry, ...]:
        """Retrieve top-K non-confounded entries matching domain and strictly earlier prefix."""
        if k <= 0:
            return ()
        candidates = [
            e for e in self._entries
            if e.domain == domain
            and e.verdict != "confounded"
            and (before_task_seq is None or e.task_seq < before_task_seq)
            and (now is None or e.created_at > now - self.ttl_seconds)
        ]
        if not candidates:
            return ()
        query_tokens = skill_collision_guard.tokenize(cue)
        if not query_tokens:
            candidates.sort(key=lambda e: (-e.task_seq, e.entry_id))
            return tuple(candidates[:k])
        docs = {"__query__": query_tokens}
        for e in candidates:
            docs[e.entry_id] = skill_collision_guard.tokenize(f"{e.cue} {e.lesson}")
        vectors = skill_collision_guard.build_tfidf_vectors(docs)
        qvec = vectors["__query__"]
        scored = [
            (skill_collision_guard.cosine_similarity(qvec, vectors[e.entry_id]), e)
            for e in candidates
        ]
        scored.sort(key=lambda pair: (-pair[0], -pair[1].task_seq, pair[1].entry_id))
        return tuple(e for _, e in scored[:k])

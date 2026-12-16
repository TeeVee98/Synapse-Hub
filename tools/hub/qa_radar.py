#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""tools/hub/qa_radar.py — Zero-Token Global QA Knowledge Radar Engine.

Monitors allowlisted global QC/QA upstream sources (GitHub Releases, Atom/RSS feeds,
and llms.txt documentation endpoints) using 100% Python stdlib with zero LLM tokens
when upstream state is unchanged, and evaluates local SKILL.md freshness TTLs.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import logging
import os
import re
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools
from tools.lint.validate_skills_schema import SkillFreshnessReportDTO, validate_skills_freshness

tools._configure_utf8()
logger = logging.getLogger("synapse.qa_radar")

SourceKind = Literal["github_release", "atom_rss", "llms_txt", "spec_url"]

ALLOWED_SOURCE_KINDS = frozenset({"github_release", "atom_rss", "llms_txt", "spec_url"})
FORBIDDEN_HOSTS = frozenset({"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"})
MAX_RESPONSE_BYTES = 512 * 1024
MAX_SUMMARY_CHARS = 600
MAX_DEEP_DOC_CHARS = 4000
DEFAULT_REGISTRY_PATH = Path(_REPO_ROOT) / "docs" / "knowledge_sources.json"
DEFAULT_STATE_PATH = Path(_REPO_ROOT) / ".synapse" / "runtime" / "qa_radar_state.json"
DEFAULT_SKILLS_DIR = Path(_REPO_ROOT) / "skills"


@dataclass(frozen=True)
class KnowledgeSourceDTO:
    source_id: str
    domain: str
    source_kind: SourceKind
    feed_url: str
    live_docs_url: Optional[str]
    target_skills: Tuple[str, ...]
    check_cadence_days: int = 7


@dataclass(frozen=True)
class RadarDeltaEventDTO:
    source_id: str
    domain: str
    previous_ref: Optional[str]
    latest_ref: str
    release_url: str
    published_at: str
    impacted_skills: Tuple[str, ...]
    summary_excerpt: str
    deep_doc_excerpt: str = ""


@dataclass(frozen=True)
class RadarScanReportDTO:
    scanned_at: str
    sources_checked: int
    deltas: Tuple[RadarDeltaEventDTO, ...]
    stale_skills: Tuple[SkillFreshnessReportDTO, ...]
    errors: Tuple[str, ...]


def validate_allowlisted_https_url(
    url: str,
    allowed_hosts: Optional[Sequence[str]] = None,
) -> str:
    """Validates that a URL uses HTTPS, targets a public host, and matches allowed hosts."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("URL must be a non-empty string")
    cleaned = url.strip()
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        raise ValueError(f"Only HTTPS URLs are permitted, got scheme '{parsed.scheme}'")
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise ValueError(f"URL missing hostname: '{cleaned}'")
    if hostname in FORBIDDEN_HOSTS or hostname.endswith(".local") or hostname.endswith(".internal"):
        raise ValueError(f"Forbidden local/internal host: '{hostname}'")

    try:
        ip_obj = ipaddress.ip_address(hostname)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise ValueError(f"Private or non-routable IP address rejected: '{hostname}'")

    if allowed_hosts is not None:
        normalized = {h.strip().lower() for h in allowed_hosts if h.strip()}
        if hostname not in normalized:
            raise ValueError(f"Host '{hostname}' is not in the configured allowlist")
    return cleaned


def load_knowledge_sources(registry_path: Path) -> Tuple[KnowledgeSourceDTO, ...]:
    """Loads and validates allowlisted HTTPS QA sources from JSON registry."""
    path = Path(registry_path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    sources_raw = raw.get("sources")
    if not isinstance(sources_raw, list):
        raise ValueError(f"Invalid knowledge source registry at {path}: 'sources' must be a list")

    sources: List[KnowledgeSourceDTO] = []
    seen_ids = set()
    for item in sources_raw:
        if not isinstance(item, dict):
            raise ValueError("Each source entry must be a JSON object")
        source_id = str(item.get("source_id") or "").strip()
        if not source_id:
            raise ValueError("Source entry missing 'source_id'")
        if source_id in seen_ids:
            raise ValueError(f"Duplicate source_id detected: '{source_id}'")
        seen_ids.add(source_id)

        source_kind = str(item.get("source_kind") or "").strip()
        if source_kind not in ALLOWED_SOURCE_KINDS:
            raise ValueError(f"Invalid source_kind '{source_kind}' for '{source_id}'")

        feed_url = validate_allowlisted_https_url(str(item.get("feed_url") or ""))
        live_docs_raw = item.get("live_docs_url")
        live_docs_url = (
            validate_allowlisted_https_url(str(live_docs_raw))
            if live_docs_raw is not None and str(live_docs_raw).strip()
            else None
        )
        target_skills_raw = item.get("target_skills")
        if not isinstance(target_skills_raw, list) or not target_skills_raw:
            raise ValueError(f"Source '{source_id}' must declare at least one target skill")
        target_skills = tuple(str(s).strip() for s in target_skills_raw if str(s).strip())
        cadence_raw = item.get("check_cadence_days", 7)
        if isinstance(cadence_raw, bool) or not isinstance(cadence_raw, int) or cadence_raw < 1:
            raise ValueError(f"Invalid check_cadence_days for '{source_id}': {cadence_raw!r}")

        sources.append(
            KnowledgeSourceDTO(
                source_id=source_id,
                domain=str(item.get("domain") or "general").strip(),
                source_kind=source_kind,  # type: ignore[arg-type]
                feed_url=feed_url,
                live_docs_url=live_docs_url,
                target_skills=target_skills,
                check_cadence_days=cadence_raw,
            )
        )
    return tuple(sources)


def _sleep_backoff(seconds: float) -> None:
    """Bounded interruptible wait used between retry attempts."""
    if seconds > 0:
        threading.Event().wait(seconds)


class _SafeHttpsRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Enforces HTTPS + public-host validation on every redirect hop."""

    def redirect_request(  # type: ignore[override]
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        validate_allowlisted_https_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _urlopen_allowlisted(req: urllib.request.Request, timeout: float = 8.0) -> Any:
    opener = urllib.request.build_opener(_SafeHttpsRedirectHandler)
    return opener.open(req, timeout=timeout)


def _fetch_remote_bytes(
    source: KnowledgeSourceDTO,
    etag: Optional[str],
    timeout_seconds: float,
    max_retries: int,
) -> Tuple[Optional[bytes], Optional[str], bool]:
    """Fetches upstream bytes with bounded sync exponential backoff.

    Returns ``(payload_bytes, new_etag, not_modified)``.
    """
    validate_allowlisted_https_url(source.feed_url)
    headers = {
        "User-Agent": "Synapse-Hub-QA-Radar/1.0 (+https://github.com/TeeVee98/Synapse-Hub)",
        "Accept": "application/vnd.github+json, application/atom+xml, application/xml, text/plain, */*",
    }
    if etag:
        headers["If-None-Match"] = etag
    parsed = urllib.parse.urlparse(source.feed_url)
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    if gh_token and (parsed.hostname or "").lower() == "api.github.com":
        headers["Authorization"] = f"Bearer {gh_token}"

    last_error: Optional[Exception] = None
    for attempt in range(max_retries + 1):
        req = urllib.request.Request(source.feed_url, headers=headers, method="GET")
        try:
            with _urlopen_allowlisted(req, timeout=timeout_seconds) as resp:
                raw = resp.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raw = raw[:MAX_RESPONSE_BYTES]
                resp_headers = getattr(resp, "headers", None)
                new_etag = resp_headers.get("ETag") if resp_headers is not None else None
                return raw, new_etag, False
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                return None, etag, True
            last_error = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                _sleep_backoff(min(4.0, 0.5 * (2**attempt)))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt < max_retries:
                _sleep_backoff(min(4.0, 0.5 * (2**attempt)))
                continue
            raise

    if last_error is not None:
        raise last_error
    raise RuntimeError(f"Failed to fetch source '{source.source_id}'")


def _load_fixture_bytes(source: KnowledgeSourceDTO, fixtures_dir: Path) -> bytes:
    """Loads deterministic offline fixture payload for a source."""
    for ext in (".json", ".xml", ".atom", ".txt", ".md"):
        cand = fixtures_dir / f"{source.source_id}{ext}"
        if cand.is_file():
            raw = cand.read_bytes()
            return raw[:MAX_RESPONSE_BYTES]
    raise FileNotFoundError(f"No offline fixture found for source '{source.source_id}' in {fixtures_dir}")


def _clean_excerpt(text: str) -> str:
    collapsed = re.sub(r"\s+", " ", text or "").strip()
    return collapsed[:MAX_SUMMARY_CHARS]


def _extract_readable_doc_text(raw_bytes: bytes) -> str:
    """Converts fetched HTML/Markdown/llms.txt bytes into bounded clean text."""
    text = raw_bytes.decode("utf-8", errors="replace")
    text = re.sub(r"(?is)<(?:script|style|noscript)[^>]*>.*?</(?:script|style|noscript)>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    # Strip benign browser/Docusaurus zero-width formatting artifacts from HTML pages
    text = re.sub(r"[\u200b\u200c\u200d\u2060\ufeff]", "", text)
    collapsed = re.sub(r"\s+", " ", text).strip()
    return collapsed[:MAX_DEEP_DOC_CHARS]


def fetch_targeted_deep_doc(
    source: KnowledgeSourceDTO,
    offline_fixtures_dir: Optional[Path] = None,
    timeout_seconds: float = 8.0,
    max_retries: int = 1,
) -> str:
    """Fetches a bounded excerpt from source.live_docs_url (or offline doc fixture) on delta."""
    if offline_fixtures_dir is not None:
        base = Path(offline_fixtures_dir)
        for ext in (".md", ".txt", ".html"):
            cand = base / f"{source.source_id}_doc{ext}"
            if cand.is_file():
                return _extract_readable_doc_text(cand.read_bytes()[:MAX_RESPONSE_BYTES])
        return ""

    if not source.live_docs_url:
        return ""
    try:
        doc_source = KnowledgeSourceDTO(
            source_id=f"{source.source_id}_doc",
            domain=source.domain,
            source_kind="llms_txt",
            feed_url=source.live_docs_url,
            live_docs_url=source.live_docs_url,
            target_skills=source.target_skills,
            check_cadence_days=source.check_cadence_days,
        )
        raw, _, not_modified = _fetch_remote_bytes(
            source=doc_source,
            etag=None,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
        if not_modified or not raw:
            return ""
        return _extract_readable_doc_text(raw)
    except Exception as exc:
        logger.debug("Optional deep-doc fetch skipped for %s: %s", source.source_id, exc)
        return ""


def _parse_github_release(payload: bytes, source: KnowledgeSourceDTO) -> Tuple[str, str, str, str]:
    data = json.loads(payload.decode("utf-8", errors="replace"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object for GitHub release '{source.source_id}'")
    tag = str(data.get("tag_name") or data.get("name") or "").strip()
    if not tag:
        raise ValueError(f"GitHub release payload for '{source.source_id}' missing 'tag_name'")
    release_url = str(data.get("html_url") or source.live_docs_url or source.feed_url).strip()
    published_at = str(data.get("published_at") or data.get("created_at") or "").strip()
    summary = _clean_excerpt(str(data.get("body") or data.get("name") or tag))
    return tag, release_url, published_at, summary


def _parse_atom_or_rss(payload: bytes, source: KnowledgeSourceDTO) -> Tuple[str, str, str, str]:
    text = payload.decode("utf-8", errors="replace")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError(f"XML DOCTYPE/ENTITY declarations rejected for '{source.source_id}'")
    root = ET.fromstring(text)

    # Atom entry support
    atom_entries = root.findall("{http://www.w3.org/2005/Atom}entry") or root.findall("entry")
    if atom_entries:
        entry = atom_entries[0]
        entry_id = (
            entry.findtext("{http://www.w3.org/2005/Atom}id")
            or entry.findtext("id")
            or entry.findtext("{http://www.w3.org/2005/Atom}title")
            or entry.findtext("title")
            or ""
        ).strip()
        title = (
            entry.findtext("{http://www.w3.org/2005/Atom}title")
            or entry.findtext("title")
            or entry_id
        ).strip()
        updated = (
            entry.findtext("{http://www.w3.org/2005/Atom}updated")
            or entry.findtext("updated")
            or entry.findtext("{http://www.w3.org/2005/Atom}published")
            or ""
        ).strip()
        link_el = entry.find("{http://www.w3.org/2005/Atom}link")
        if link_el is None:
            link_el = entry.find("link")
        link_href = ""
        if link_el is not None:
            link_href = (link_el.attrib.get("href") or link_el.text or "").strip()
        ref = entry_id or hashlib.sha256(title.encode("utf-8")).hexdigest()[:16]
        return ref, (link_href or source.live_docs_url or source.feed_url), updated, _clean_excerpt(title)

    # RSS <channel><item> support
    rss_items = root.findall(".//item")
    if rss_items:
        item = rss_items[0]
        guid = (item.findtext("guid") or item.findtext("link") or item.findtext("title") or "").strip()
        title = (item.findtext("title") or guid).strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        link = (item.findtext("link") or source.live_docs_url or source.feed_url).strip()
        return guid, link, pub_date, _clean_excerpt(title)

    raise ValueError(f"Empty Atom/RSS feed for '{source.source_id}': no entries found")


def _parse_text_digest(payload: bytes, source: KnowledgeSourceDTO) -> Tuple[str, str, str, str]:
    decoded = payload.decode("utf-8", errors="replace").strip()
    if not decoded:
        raise ValueError(f"Empty response payload for '{source.source_id}'")
    readable = _extract_readable_doc_text(payload)
    digest_source = readable if (decoded.lstrip().startswith("<") and readable) else decoded
    digest = f"sha256:{hashlib.sha256(digest_source.encode('utf-8')).hexdigest()[:16]}"
    if decoded.lstrip().startswith("<"):
        excerpt = _clean_excerpt(readable)
    else:
        first_lines = " ".join(line.strip() for line in decoded.splitlines()[:5] if line.strip())
        excerpt = _clean_excerpt(first_lines)
    return digest, (source.live_docs_url or source.feed_url), "", excerpt


def _load_radar_state(state_path: Path) -> Dict[str, Any]:
    if not state_path.is_file():
        return {"schema_version": "1.0.0", "sources": {}}
    try:
        loaded = json.loads(state_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict) and isinstance(loaded.get("sources"), dict):
            return loaded
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Recovering from unreadable radar state at %s: %s", state_path, exc)
    return {"schema_version": "1.0.0", "sources": {}}


def _write_radar_state_atomic(state_path: Path, state: Dict[str, Any]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".qa_radar_", suffix=".tmp", dir=str(state_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp_name, state_path)
    except Exception:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def _collect_stale_skills(
    skills_dir: Path,
    reference_date: Optional[str] = None,
) -> Tuple[SkillFreshnessReportDTO, ...]:
    if not skills_dir.is_dir():
        return ()
    summary = validate_skills_freshness(skills_dir, reference_date=reference_date)
    stale: List[SkillFreshnessReportDTO] = []
    for entry in summary.get("reports", []):
        if entry.get("status") == "stale":
            stale.append(
                SkillFreshnessReportDTO(
                    skill_id=str(entry["skill_id"]),
                    skill_path=str(entry["skill_path"]),
                    baseline_version=entry.get("baseline_version"),
                    last_verified=entry.get("last_verified"),
                    freshness_ttl_days=entry.get("freshness_ttl_days"),
                    days_since_verified=entry.get("days_since_verified"),
                    status="stale",
                    errors=tuple(entry.get("errors") or ()),
                )
            )
    return tuple(stale)


def scan_knowledge_sources(
    registry_path: Path,
    state_path: Path,
    skills_dir: Path,
    offline_fixtures_dir: Optional[Path] = None,
    timeout_seconds: float = 8.0,
    max_retries: int = 2,
    reference_date: Optional[str] = None,
) -> RadarScanReportDTO:
    """Scans allowlisted upstream sources and computes delta events + stale skills."""
    scanned_at = datetime.now(timezone.utc).isoformat()
    sources = load_knowledge_sources(registry_path)
    state = _load_radar_state(state_path)
    state_sources: Dict[str, Dict[str, Any]] = dict(state.get("sources", {}))

    deltas: List[RadarDeltaEventDTO] = []
    errors: List[str] = []

    for source in sources:
        prev_entry = state_sources.get(source.source_id, {})
        prev_ref = prev_entry.get("latest_ref") if isinstance(prev_entry, dict) else None
        prev_etag = prev_entry.get("etag") if isinstance(prev_entry, dict) else None
        new_etag = prev_etag

        try:
            if offline_fixtures_dir is not None:
                payload: Optional[bytes] = _load_fixture_bytes(source, Path(offline_fixtures_dir))
                not_modified = False
            else:
                payload, new_etag, not_modified = _fetch_remote_bytes(
                    source=source,
                    etag=prev_etag,
                    timeout_seconds=timeout_seconds,
                    max_retries=max_retries,
                )

            if not_modified or payload is None:
                continue

            if source.source_kind == "github_release":
                latest_ref, release_url, published_at, summary = _parse_github_release(payload, source)
            elif source.source_kind == "atom_rss":
                latest_ref, release_url, published_at, summary = _parse_atom_or_rss(payload, source)
            else:
                latest_ref, release_url, published_at, summary = _parse_text_digest(payload, source)

            state_sources[source.source_id] = {
                "latest_ref": latest_ref,
                "release_url": release_url,
                "published_at": published_at,
                "etag": new_etag,
                "last_checked_at": scanned_at,
            }
            if prev_ref != latest_ref:
                deep_doc = fetch_targeted_deep_doc(
                    source=source,
                    offline_fixtures_dir=offline_fixtures_dir,
                    timeout_seconds=timeout_seconds,
                    max_retries=min(1, max_retries),
                )
                deltas.append(
                    RadarDeltaEventDTO(
                        source_id=source.source_id,
                        domain=source.domain,
                        previous_ref=prev_ref,
                        latest_ref=latest_ref,
                        release_url=release_url,
                        published_at=published_at,
                        impacted_skills=source.target_skills,
                        summary_excerpt=summary,
                        deep_doc_excerpt=deep_doc,
                    )
                )
        except Exception as exc:
            errors.append(f"{source.source_id}: {exc}")

    stale_skills = _collect_stale_skills(Path(skills_dir), reference_date=reference_date)
    new_state = {
        "schema_version": "1.0.0",
        "last_scanned_at": scanned_at,
        "sources_checked": len(sources),
        "deltas_count": len(deltas),
        "stale_skills_count": len(stale_skills),
        "sources": state_sources,
    }
    _write_radar_state_atomic(Path(state_path), new_state)

    return RadarScanReportDTO(
        scanned_at=scanned_at,
        sources_checked=len(sources),
        deltas=tuple(deltas),
        stale_skills=stale_skills,
        errors=tuple(errors),
    )


def report_to_dict(report: RadarScanReportDTO) -> Dict[str, Any]:
    return {
        "scanned_at": report.scanned_at,
        "sources_checked": report.sources_checked,
        "deltas": [asdict(d) for d in report.deltas],
        "stale_skills": [asdict(s) for s in report.stale_skills],
        "errors": list(report.errors),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Synapse Hub Zero-Token Global QA Knowledge Radar Engine"
    )
    parser.add_argument("--registry", type=str, default=str(DEFAULT_REGISTRY_PATH))
    parser.add_argument("--state", type=str, default=str(DEFAULT_STATE_PATH))
    parser.add_argument("--skills-dir", type=str, default=str(DEFAULT_SKILLS_DIR))
    parser.add_argument("--offline-fixtures", type=str, default=None)
    parser.add_argument("--check-stale", action="store_true", help="Only evaluate local skill freshness TTL without network I/O")
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument("--max-retries", type=int, default=2)
    parser.add_argument("--reference-date", type=str, default=None)
    parser.add_argument("--out", type=str, default=None, help="Optional JSON output path")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    if args.check_stale:
        stale = _collect_stale_skills(Path(args.skills_dir), reference_date=args.reference_date)
        report = RadarScanReportDTO(
            scanned_at=datetime.now(timezone.utc).isoformat(),
            sources_checked=0,
            deltas=(),
            stale_skills=stale,
            errors=(),
        )
    else:
        report = scan_knowledge_sources(
            registry_path=Path(args.registry),
            state_path=Path(args.state),
            skills_dir=Path(args.skills_dir),
            offline_fixtures_dir=Path(args.offline_fixtures) if args.offline_fixtures else None,
            timeout_seconds=args.timeout,
            max_retries=args.max_retries,
            reference_date=args.reference_date,
        )

    payload = report_to_dict(report)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(
            f"QA Radar scanned {report.sources_checked} sources | "
            f"deltas={len(report.deltas)} | stale_skills={len(report.stale_skills)} | errors={len(report.errors)}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

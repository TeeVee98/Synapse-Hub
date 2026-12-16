#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""tools/hub/knowledge_promoter.py — Bottom-Up Field Learning Knowledge Promoter.

Queries high-confidence cross-project consensus patterns from FederatedKnowledgeLake,
applies deterministic PII/secret/internal-URL redaction, gates every candidate through
SkillSpector (fail-closed), and emits Draft-PR-ready skill enhancement proposals.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Sequence, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools
from tools.hub.skillspector import (
    Recommendation,
    calculate_risk_score,
    scan_text_patterns,
    scan_unicode_and_steganography,
)

tools._configure_utf8()

SecurityVerdict = Literal["APPROVE", "REVIEW", "REJECT"]

DEFAULT_LAKE_DB = Path(os.path.expanduser("~")) / ".agent_memory" / "federated_qa_lake.db"
DEFAULT_SKILLS_INDEX = Path(_REPO_ROOT) / "skills_index.json"

DOMAIN_TO_SKILL: Dict[str, str] = {
    "locator_heal": "failure-autopsy-and-healing",
    "flaky_quarantine": "flaky-test-sentinel-and-quarantine",
    "auth": "auth-session-and-cookie-manager",
    "pom": "clean-pom-crafter",
    "e2e": "e2e-testing-patterns",
    "api": "api-spec-to-e2e-matrix",
    "security": "security-dast-sentinel",
    "performance": "web-vitals-and-performance-profiler",
    "accessibility": "wcag-audit-patterns",
    "mobile": "mobile-appium-som",
}

# Ordered deterministic redaction patterns (most specific first)
REDACTION_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{8,}"), "[REDACTED_BEARER_TOKEN]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"\bsk-(?:live-|test-|proj-)?[A-Za-z0-9_\-]{12,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"), "[REDACTED_JWT]"),
    (
        re.compile(
            r"https?://(?:localhost|127\.0\.0\.1|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
            r"192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}|"
            r"[A-Za-z0-9.\-]+\.(?:local|internal|corp|lan))(?::\d+)?(?:/[^\s\"'<>]*)?",
            re.IGNORECASE,
        ),
        "[REDACTED_INTERNAL_URL]",
    ),
    (
        re.compile(
            r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|"
            r"172\.(?:1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}|127\.0\.0\.1)\b"
        ),
        "[REDACTED_PRIVATE_IP]",
    ),
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
)

INVISIBLE_STEGO_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u202a-\u202e\u2066-\u2069]")


@dataclass(frozen=True)
class PromotedPatternDTO:
    domain: str
    knowledge_key: str
    target_skill_id: str
    redacted_guidance: str
    consensus_confidence: float
    occurrences: int
    redactions_applied: int
    skillspector_verdict: SecurityVerdict
    accepted: bool
    blocked_reasons: Tuple[str, ...] = ()


def redact_sensitive_payload(raw_text: str) -> Tuple[str, int]:
    """Deterministically scrubs secrets, tokens, emails, private IPs, and internal URLs."""
    text = str(raw_text or "")
    total_redactions = 0
    for pattern, replacement in REDACTION_PATTERNS:
        text, count = pattern.subn(replacement, text)
        total_redactions += count
    return text, total_redactions


def _load_valid_skill_ids(skills_index_path: Path) -> Set[str]:
    if not skills_index_path.is_file():
        return set()
    try:
        data = json.loads(skills_index_path.read_text(encoding="utf-8"))
        return {str(s["id"]) for s in data.get("skills", []) if isinstance(s, dict) and s.get("id")}
    except (OSError, json.JSONDecodeError):
        return set()


def _resolve_target_skill(domain: str, valid_skill_ids: Set[str]) -> str:
    norm = domain.strip().lower()
    mapped = DOMAIN_TO_SKILL.get(norm, "failure-autopsy-and-healing")
    if valid_skill_ids and mapped not in valid_skill_ids:
        return sorted(valid_skill_ids)[0]
    return mapped


def _map_recommendation(rec: Recommendation) -> SecurityVerdict:
    if rec == Recommendation.SAFE:
        return "APPROVE"
    if rec == Recommendation.CAUTION:
        return "REVIEW"
    return "REJECT"


def _decode_action_payload(raw_payload: str) -> str:
    try:
        parsed = json.loads(raw_payload)
        if isinstance(parsed, str):
            return parsed
        return json.dumps(parsed, ensure_ascii=False)
    except (TypeError, json.JSONDecodeError):
        return str(raw_payload)


def promote_consensus_patterns(
    lake_db_path: Path,
    skills_index_path: Path,
    min_confidence: float = 0.85,
    min_occurrences: int = 3,
) -> Tuple[PromotedPatternDTO, ...]:
    """Promotes high-confidence consensus patterns from FederatedKnowledgeLake safely."""
    db_path = Path(lake_db_path)
    if not db_path.is_file():
        return ()

    valid_skill_ids = _load_valid_skill_ids(Path(skills_index_path))
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    try:
        cur = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='federated_knowledge'"
        )
        if cur.fetchone() is None:
            return ()

        rows = conn.execute(
            """
            SELECT domain, knowledge_key, action_payload, confidence, occurrences
            FROM federated_knowledge
            ORDER BY domain ASC, knowledge_key ASC
            """
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return ()

    # Aggregate weighted consensus per (domain, knowledge_key)
    grouped: Dict[Tuple[str, str], List[Tuple[str, float, int]]] = {}
    for domain, k_key, action_raw, conf, occ in rows:
        grouped.setdefault((str(domain), str(k_key)), []).append(
            (_decode_action_payload(str(action_raw)), float(conf), max(1, int(occ)))
        )

    results: List[PromotedPatternDTO] = []
    for (domain, k_key), entries in sorted(grouped.items()):
        total_occ = sum(occ for _, _, occ in entries)
        if total_occ < min_occurrences:
            continue

        # Select winning action by confidence-weighted votes
        action_weights: Dict[str, float] = {}
        weighted_conf_sum = 0.0
        for action_text, conf, occ in entries:
            action_weights[action_text] = action_weights.get(action_text, 0.0) + (conf * occ)
            weighted_conf_sum += conf * occ

        avg_conf = round(weighted_conf_sum / total_occ, 4)
        if avg_conf < min_confidence:
            continue

        winning_action = max(action_weights.items(), key=lambda kv: kv[1])[0]
        redacted_text, redaction_count = redact_sensitive_payload(winning_action)
        target_skill_id = _resolve_target_skill(domain, valid_skill_ids)

        blocked_reasons: List[str] = []
        findings = []
        findings.extend(scan_text_patterns(f"federated://{domain}/{k_key}", redacted_text))
        findings.extend(scan_unicode_and_steganography(f"federated://{domain}/{k_key}", redacted_text))
        risk_score, _, rec = calculate_risk_score(findings)
        verdict = _map_recommendation(rec)

        if INVISIBLE_STEGO_RE.search(redacted_text):
            risk_score = max(risk_score, 35)
            verdict = "REJECT"
            blocked_reasons.append("Invisible Unicode steganography detected in consensus pattern")

        if verdict != "APPROVE" or risk_score > 0:
            rule_ids = sorted({f.rule_id for f in findings})
            blocked_reasons.append(
                f"SkillSpector fail-closed block (verdict={verdict}, risk_score={risk_score}, rules={rule_ids})"
            )

        accepted = len(blocked_reasons) == 0 and verdict == "APPROVE" and risk_score == 0
        results.append(
            PromotedPatternDTO(
                domain=domain,
                knowledge_key=k_key,
                target_skill_id=target_skill_id,
                redacted_guidance=redacted_text,
                consensus_confidence=avg_conf,
                occurrences=total_occ,
                redactions_applied=redaction_count,
                skillspector_verdict=verdict,
                accepted=accepted,
                blocked_reasons=tuple(blocked_reasons),
            )
        )

    return tuple(results)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Synapse Hub Bottom-Up Field Learning Knowledge Promoter"
    )
    parser.add_argument("--lake-db", type=str, default=str(DEFAULT_LAKE_DB))
    parser.add_argument("--skills-index", type=str, default=str(DEFAULT_SKILLS_INDEX))
    parser.add_argument("--min-confidence", type=float, default=0.85)
    parser.add_argument("--min-occurrences", type=int, default=3)
    parser.add_argument("--out", type=str, default=None)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    candidates = promote_consensus_patterns(
        lake_db_path=Path(args.lake_db),
        skills_index_path=Path(args.skills_index),
        min_confidence=args.min_confidence,
        min_occurrences=args.min_occurrences,
    )
    accepted_count = sum(1 for c in candidates if c.accepted)
    payload: Dict[str, Any] = {
        "candidates_total": len(candidates),
        "accepted_count": accepted_count,
        "rejected_count": len(candidates) - accepted_count,
        "patterns": [asdict(c) for c in candidates],
    }

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(
            f"Knowledge Promoter complete | total={payload['candidates_total']} "
            f"accepted={payload['accepted_count']} rejected={payload['rejected_count']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

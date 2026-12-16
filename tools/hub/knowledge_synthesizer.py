#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""tools/hub/knowledge_synthesizer.py — Guarded Skill Knowledge Patch Synthesizer.

Converts verified QA Radar delta events into bounded, citation-grounded SKILL.md
update proposals gated fail-closed by SkillSpector (71-vector anti-poisoning),
HTTPS citation allowlisting, and Agent Skills schema validation.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Sequence, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools
from tools.hub.qa_radar import (
    DEFAULT_REGISTRY_PATH,
    DEFAULT_SKILLS_DIR,
    RadarDeltaEventDTO,
    load_knowledge_sources,
    validate_allowlisted_https_url,
)
from tools.hub.skillspector import (
    Recommendation,
    calculate_risk_score,
    scan_text_patterns,
    scan_unicode_and_steganography,
)
from tools.lint.validate_skills_schema import (
    parse_yaml_frontmatter,
    validate_synapse_policy_extensions,
    validate_upstream_schema,
)

tools._configure_utf8()

SecurityVerdict = Literal["APPROVE", "REVIEW", "REJECT"]

MAX_EXCERPT_CHARS = 500
INVISIBLE_STEGO_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u202a-\u202e\u2066-\u2069]")


@dataclass(frozen=True)
class KnowledgePatchProposalDTO:
    skill_id: str
    skill_path: str
    source_id: str
    citations: Tuple[str, ...]
    updated_last_verified: str
    proposed_markdown_section: str
    risk_score: int
    skillspector_verdict: SecurityVerdict
    schema_valid: bool
    accepted: bool
    blocked_reasons: Tuple[str, ...] = ()


def extract_allowlisted_hosts(registry_path: Path) -> Tuple[str, ...]:
    """Derives the set of allowed citation hostnames from docs/knowledge_sources.json."""
    hosts: Set[str] = set()
    for source in load_knowledge_sources(registry_path):
        for candidate in (source.feed_url, source.live_docs_url):
            if not candidate:
                continue
            host = (urllib.parse.urlparse(candidate).hostname or "").strip().lower()
            if host:
                hosts.add(host)
                if host == "api.github.com":
                    hosts.add("github.com")
    return tuple(sorted(hosts))


def _sanitize_summary_for_markdown(raw_summary: str) -> str:
    collapsed = re.sub(r"\s+", " ", raw_summary or "").strip()
    if len(collapsed) > MAX_EXCERPT_CHARS:
        collapsed = collapsed[: MAX_EXCERPT_CHARS - 3].rstrip() + "..."
    return collapsed


def _update_frontmatter_last_verified(content: str, verified_date: str) -> str:
    match = re.match(r"^(---\s*\n)(.*?)(\n---\s*\n.*)$", content, re.DOTALL)
    if not match:
        return content
    prefix, fm_body, rest = match.group(1), match.group(2), match.group(3)
    if re.search(r"^last_verified\s*:", fm_body, re.MULTILINE):
        updated_fm = re.sub(
            r"^last_verified\s*:.*$",
            f'last_verified: "{verified_date}"',
            fm_body,
            count=1,
            flags=re.MULTILINE,
        )
    else:
        updated_fm = fm_body.rstrip() + f'\nlast_verified: "{verified_date}"'
    return prefix + updated_fm + rest


def _map_recommendation(rec: Recommendation) -> SecurityVerdict:
    if rec == Recommendation.SAFE:
        return "APPROVE"
    if rec == Recommendation.CAUTION:
        return "REVIEW"
    return "REJECT"


def synthesize_guarded_patch(
    delta: RadarDeltaEventDTO,
    skill_path: Path,
    allowlisted_hosts: Sequence[str],
    verified_date: Optional[str] = None,
) -> KnowledgePatchProposalDTO:
    """Builds a minimal, cited skill update proposal gated fail-closed by SkillSpector & schema."""
    path = Path(skill_path)
    skill_id = path.parent.name
    effective_date = verified_date or date.today().isoformat()
    blocked_reasons: List[str] = []

    # 1. Citation allowlist & HTTPS verification (fail-closed)
    citations: Tuple[str, ...] = ()
    if not delta.release_url or not delta.release_url.strip():
        blocked_reasons.append("Missing mandatory citation release_url")
    else:
        try:
            validated_url = validate_allowlisted_https_url(delta.release_url, allowed_hosts=allowlisted_hosts)
            citations = (validated_url,)
        except ValueError as exc:
            blocked_reasons.append(f"Citation URL rejected by allowlist: {exc}")

    # 2. Anti-poisoning security scan on raw untrusted upstream text (SkillSpector + zero-width guard)
    raw_untrusted = f"{delta.latest_ref}\n{delta.summary_excerpt}"
    findings = []
    findings.extend(scan_text_patterns(str(path), raw_untrusted))
    findings.extend(scan_unicode_and_steganography(str(path), raw_untrusted))
    risk_score, _, rec = calculate_risk_score(findings)
    verdict = _map_recommendation(rec)

    stego_hits = INVISIBLE_STEGO_RE.findall(raw_untrusted)
    if stego_hits:
        risk_score = max(risk_score, 35)
        verdict = "REJECT"
        blocked_reasons.append(
            f"Zero-width or bidi Unicode steganography detected ({len(stego_hits)} hidden characters)"
        )

    if verdict != "APPROVE" or risk_score > 0:
        finding_ids = sorted({f.rule_id for f in findings})
        blocked_reasons.append(
            f"SkillSpector fail-closed block (verdict={verdict}, risk_score={risk_score}, rules={finding_ids})"
        )

    # 3. Build bounded, cited Markdown advisory section
    safe_excerpt = _sanitize_summary_for_markdown(delta.summary_excerpt)
    citation_url = citations[0] if citations else "UNVERIFIED"
    proposed_section = (
        f"### Upstream Knowledge Advisory ({delta.source_id} @ {delta.latest_ref})\n"
        f"- **Verified Date:** `{effective_date}`\n"
        f"- **Source Citation:** [{delta.source_id} {delta.latest_ref}]({citation_url})\n"
        f"- **Summary:** {safe_excerpt or 'Upstream release delta detected.'}\n"
    )

    # Second-pass SkillSpector check on synthesized markdown output
    synth_findings = []
    synth_findings.extend(scan_text_patterns(str(path), proposed_section))
    synth_findings.extend(scan_unicode_and_steganography(str(path), proposed_section))
    synth_score, _, synth_rec = calculate_risk_score(synth_findings)
    if synth_score > risk_score:
        risk_score = synth_score
        verdict = _map_recommendation(synth_rec)
    if synth_rec != Recommendation.SAFE or synth_score > 0:
        blocked_reasons.append(f"Synthesized patch failed SkillSpector scan (score={synth_score})")

    # 4. In-memory full skill schema verification
    schema_valid = False
    if not path.is_file():
        blocked_reasons.append(f"Target skill file does not exist: {path}")
    else:
        original_content = path.read_text(encoding="utf-8")
        candidate_content = _update_frontmatter_last_verified(original_content, effective_date)
        candidate_content = candidate_content.rstrip() + "\n\n" + proposed_section
        skill_data, _, fm_errors = parse_yaml_frontmatter(candidate_content)
        if skill_data is None or fm_errors:
            blocked_reasons.append(f"Candidate frontmatter parse error: {fm_errors}")
        else:
            skill_id = str(skill_data.get("name") or skill_id)
            l1_ok, l1_errs = validate_upstream_schema(skill_data, file_content=candidate_content)
            l2_ok, l2_errs = validate_synapse_policy_extensions(
                skill_data,
                file_content=candidate_content,
                file_path=str(path),
                check_links=False,
            )
            schema_valid = bool(l1_ok and l2_ok)
            if not schema_valid:
                blocked_reasons.append(f"Candidate failed skill schema validation: {l1_errs + l2_errs}")

    accepted = (
        len(blocked_reasons) == 0
        and verdict == "APPROVE"
        and risk_score == 0
        and schema_valid is True
    )

    return KnowledgePatchProposalDTO(
        skill_id=skill_id,
        skill_path=str(path),
        source_id=delta.source_id,
        citations=citations,
        updated_last_verified=effective_date,
        proposed_markdown_section=proposed_section,
        risk_score=risk_score,
        skillspector_verdict=verdict,
        schema_valid=schema_valid,
        accepted=accepted,
        blocked_reasons=tuple(blocked_reasons),
    )


def _index_skill_paths(skills_dir: Path) -> Dict[str, Path]:
    mapping: Dict[str, Path] = {}
    root = Path(skills_dir)
    if not root.is_dir():
        return mapping
    for skill_md in sorted(root.rglob("SKILL.md")):
        mapping[skill_md.parent.name] = skill_md
    return mapping


def synthesize_from_radar_report(
    radar_report: Dict[str, Any],
    registry_path: Path,
    skills_dir: Path,
    apply_changes: bool = False,
    verified_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Synthesizes guarded patch proposals for all deltas in a QA Radar JSON report."""
    allowlisted_hosts = extract_allowlisted_hosts(registry_path)
    skill_paths = _index_skill_paths(skills_dir)
    proposals: List[KnowledgePatchProposalDTO] = []

    for raw_delta in radar_report.get("deltas", []):
        if not isinstance(raw_delta, dict):
            continue
        impacted = tuple(str(s) for s in raw_delta.get("impacted_skills", []) if str(s).strip())
        delta = RadarDeltaEventDTO(
            source_id=str(raw_delta.get("source_id") or ""),
            domain=str(raw_delta.get("domain") or ""),
            previous_ref=raw_delta.get("previous_ref"),
            latest_ref=str(raw_delta.get("latest_ref") or ""),
            release_url=str(raw_delta.get("release_url") or ""),
            published_at=str(raw_delta.get("published_at") or ""),
            impacted_skills=impacted,
            summary_excerpt=str(raw_delta.get("summary_excerpt") or ""),
        )
        for skill_id in delta.impacted_skills:
            target_path = skill_paths.get(skill_id)
            if target_path is None:
                continue
            proposal = synthesize_guarded_patch(
                delta=delta,
                skill_path=target_path,
                allowlisted_hosts=allowlisted_hosts,
                verified_date=verified_date,
            )
            proposals.append(proposal)
            if apply_changes and proposal.accepted:
                current = target_path.read_text(encoding="utf-8")
                marker = f"### Upstream Knowledge Advisory ({proposal.source_id} @ {delta.latest_ref})"
                if marker not in current:
                    updated = _update_frontmatter_last_verified(current, proposal.updated_last_verified)
                    updated = updated.rstrip() + "\n\n" + proposal.proposed_markdown_section
                    target_path.write_text(updated, encoding="utf-8")

    accepted_count = sum(1 for p in proposals if p.accepted)
    rejected_count = len(proposals) - accepted_count
    return {
        "proposals_total": len(proposals),
        "accepted_count": accepted_count,
        "rejected_count": rejected_count,
        "applied": bool(apply_changes),
        "proposals": [asdict(p) for p in proposals],
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Synapse Hub Guarded Skill Knowledge Patch Synthesizer"
    )
    parser.add_argument("--radar-report", type=str, required=True, help="Path to qa_radar.py JSON report")
    parser.add_argument("--registry", type=str, default=str(DEFAULT_REGISTRY_PATH))
    parser.add_argument("--skills-dir", type=str, default=str(DEFAULT_SKILLS_DIR))
    parser.add_argument("--dry-run", action="store_true", default=True, help="Synthesize without mutating files")
    parser.add_argument("--apply", action="store_true", default=False, help="Apply accepted patches to SKILL.md files")
    parser.add_argument("--verified-date", type=str, default=None)
    parser.add_argument("--out", type=str, default=None)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    radar_data = json.loads(Path(args.radar_report).read_text(encoding="utf-8"))
    result = synthesize_from_radar_report(
        radar_report=radar_data,
        registry_path=Path(args.registry),
        skills_dir=Path(args.skills_dir),
        apply_changes=bool(args.apply),
        verified_date=args.verified_date,
    )

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(
            f"Synthesizer complete | total={result['proposals_total']} "
            f"accepted={result['accepted_count']} rejected={result['rejected_count']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

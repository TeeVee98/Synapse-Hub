#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/report/sarif_exporter.py — Standardized OASIS SARIF v2.1.0 Exporter
-------------------------------------------------------------------------
Exports Synapse Hub 11 Quality Gates, infer_linter, and security audit
findings into OASIS SARIF v2.1.0 format with deterministic SHA-256
partialFingerprints for GitHub Code Scanning, GitLab SAST, and DevSecOps.

Usage:
  python3 tools/report/sarif_exporter.py --input <verify_all_report.json> --output <report.sarif>
  python3 tools/report/sarif_exporter.py --input <results.json> --output <report.sarif> --json
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from typing import Any, Dict, List, Optional, Sequence

SARIF_SCHEMA_V2_1_0 = "https://docs.oasis-open.org/sarif/sarif/v2.1.0/cos01/schemas/sarif-schema-2.1.0.json"
TOOL_NAME = "Synapse-Hub-Quality-Sentinel"
TOOL_VERSION = "5.11.0"
TOOL_INFORMATION_URI = "https://github.com/TeeVee98/Synapse-Hub"


@dataclass(frozen=True)
class SarifExportResultDTO:
    """Structured summary of an OASIS SARIF v2.1.0 export operation."""

    output_path: str
    findings_count: int
    rules_count: int
    schema_version: str
    fingerprints_generated: int


def _rule(
    rule_id: str,
    name: str,
    short_desc: str,
    full_desc: str,
    level: str,
    help_uri: str,
    help_md: str,
    tags: Sequence[str],
    security_severity: Optional[str] = None,
) -> Dict[str, Any]:
    props: Dict[str, Any] = {"tags": list(tags)}
    if security_severity is not None:
        props["security-severity"] = security_severity
    return {
        "id": rule_id,
        "name": name,
        "shortDescription": {"text": short_desc},
        "fullDescription": {"text": full_desc},
        "defaultConfiguration": {"level": level},
        "helpUri": help_uri,
        "help": {"text": full_desc, "markdown": help_md},
        "properties": props,
    }


# Canonical 12-rule catalog covering all Synapse Hub 11 Quality Gates & static sentinels
RULE_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "SYNAPSE001_FAKE_PASS": _rule(
        "SYNAPSE001",
        "FakePassNoAssertion",
        "Test contains zero assertions or tautological fake passes.",
        "A test execution block completed with 0 assertions or tautological checks, violating Truth Anchor.",
        "error",
        "https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/reference/QUALITY_GATES.en.md",
        "**Remediation:** Add concrete behavioral assertions verifying expected DOM state, HTTP payload, or return values.",
        ("quality", "truth-anchor", "external/cwe/cwe-398"),
    ),
    "SYNAPSE002_SWALLOWED_EXCEPTION": _rule(
        "SYNAPSE002",
        "SwallowedException",
        "Silent catch block or suppressed exception.",
        "An exception was swallowed using empty except/catch or dummy assignment, masking real AUT defects.",
        "error",
        "https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/reference/QUALITY_GATES.en.md",
        "**Remediation:** Propagate the exception, narrow the caught exception type, or assert the expected error explicitly.",
        ("reliability", "truth-anchor", "external/cwe/cwe-390"),
    ),
    "SYNAPSE003_STATIC_SLEEP": _rule(
        "SYNAPSE003",
        "StaticSleepAntiPattern",
        "Static sleep detected in test automation script.",
        "Static sleeps (`time.sleep`, `Thread.sleep`, `waitForTimeout`) cause flakiness and slow CI runs.",
        "warning",
        "https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/reference/QUALITY_GATES.en.md",
        "**Remediation:** Replace fixed sleeps with web-first assertions (`expect(locator).toBeVisible()`) or explicit event waits.",
        ("flakiness", "performance"),
    ),
    "SYNAPSE004_CLEAN_POM_VIOLATION": _rule(
        "SYNAPSE004",
        "CleanPomFlatArchitectureViolation",
        "Raw selector in test script or deep Page Class inheritance.",
        "Test scripts must only invoke business methods on Page Classes extending BasePage directly.",
        "error",
        "https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/reference/QUALITY_GATES.en.md",
        "**Remediation:** Move CSS/XPath or semantic locators into a Page Class extending `BasePage` and call a domain workflow method.",
        ("architecture", "maintainability", "clean-pom"),
    ),
    "SYNAPSE005_CREDENTIAL_LEAK": _rule(
        "SYNAPSE005",
        "HardcodedCredentialDetected",
        "Hardcoded secret, private key, or plaintext password detected.",
        "Sensitive credentials committed in code or test fixtures violate Gate 6 Credential Security.",
        "error",
        "https://github.com/TeeVee98/Synapse-Hub/blob/main/SECURITY.md",
        "**Remediation:** Rotate the exposed secret immediately and inject credentials via environment variables or CI secret fixtures.",
        ("security", "external/cwe/cwe-798"),
        security_severity="9.0",
    ),
    "SYNAPSE006_UTF8_BOM_ENCODING": _rule(
        "SYNAPSE006",
        "Utf8BomOrMojibakeEncoding",
        "UTF-8 BOM byte prefix or corrupted mojibake encoding detected.",
        "Source and test files must be 100% UTF-8 without BOM (0xEF 0xBB 0xBF) to ensure cross-platform tool compatibility.",
        "error",
        "https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/reference/QUALITY_GATES.en.md",
        "**Remediation:** Re-save the file using UTF-8 without BOM and strip corrupted control characters.",
        ("portability", "encoding"),
    ),
    "SYNAPSE007_PATH_PORTABILITY": _rule(
        "SYNAPSE007",
        "HardcodedMachinePathViolation",
        "Machine-specific absolute filesystem path detected.",
        "Hardcoded workstation paths (drive-root or user-home prefixes) break CI runners and teammate environments.",
        "error",
        "https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/reference/QUALITY_GATES.en.md",
        "**Remediation:** Use repository-relative paths (`Path(__file__).resolve()`) or environment variables.",
        ("portability", "reliability"),
    ),
    "SYNAPSE008_TEMP_BLACKLIST_OR_CRUMBS": _rule(
        "SYNAPSE008",
        "TemporaryArtifactOrDebugCrumb",
        "Blacklisted temporary artifact or ephemeral @crumbs marker detected.",
        "Temporary dumps, heap snapshots, or debug breadcrumbs must be purged before commit.",
        "warning",
        "https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/reference/QUALITY_GATES.en.md",
        "**Remediation:** Remove temporary files and strip `@crumbs` markers via `python3 tools/core/debug_crumbs.py --strip`.",
        ("hygiene", "maintainability"),
    ),
    "SYNAPSE009_UNAWAITED_EXPECT": _rule(
        "SYNAPSE009",
        "UnawaitedAsyncAssertion",
        "Missing await on async assertion or Playwright action.",
        "An unawaited `expect(...)` promise silently resolves as a false pass in TypeScript/JavaScript E2E tests.",
        "error",
        "https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/reference/QUALITY_GATES.en.md",
        "**Remediation:** Prefix async assertions with `await` (e.g., `await expect(page).toHaveURL(...)`).",
        ("quality", "async", "external/cwe/cwe-398"),
    ),
    "SYNAPSE010_SURVIVED_MUTANT": _rule(
        "SYNAPSE010",
        "SurvivedAssertionMutant",
        "Assertion sensitivity mutant survived test execution.",
        "Mutating code under test did not fail the test suite, indicating weak assertion coverage.",
        "warning",
        "https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/reference/QUALITY_GATES.en.md",
        "**Remediation:** Strengthen test assertions to cover boundary values and negative branches.",
        ("testing", "mutation"),
    ),
    "SYNAPSE011_STATIC_AST_DEFECT": _rule(
        "SYNAPSE011",
        "StaticAstOrLinterDefect",
        "Python AST syntax error, undefined symbol, or static linter defect.",
        "Static analysis detected a syntax error, undefined variable (F821), or strict linter defect.",
        "error",
        "https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/reference/QUALITY_GATES.en.md",
        "**Remediation:** Resolve the syntax, undefined identifier, or static defect reported on this line.",
        ("correctness", "static-analysis", "external/cwe/cwe-476"),
    ),
    "SYNAPSE012_QUALITY_GATE_FAILURE": _rule(
        "SYNAPSE012",
        "QualityGateVerificationFailed",
        "Synapse Hub DoD Quality Gate failed verification.",
        "One or more Definition-of-Done Quality Gates failed during CI verification.",
        "error",
        "https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/reference/QUALITY_GATES.en.md",
        "**Remediation:** Inspect the failing gate details in `reports/verify_all_report.json` and remediate before merge.",
        ("quality-gate", "governance"),
    ),
}

_KNOWN_RULE_IDS = {r["id"]: r for r in RULE_DEFINITIONS.values()}


def _normalize_uri(file_path: str, repo_root: str = "") -> str:
    raw = (file_path or "repository").strip()
    if repo_root and os.path.isabs(raw):
        try:
            raw = os.path.relpath(raw, repo_root)
        except ValueError:
            raw = os.path.basename(raw)
    norm = raw.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm or "repository"


def _normalize_level(level: str) -> str:
    low = (level or "error").strip().lower()
    if low in ("error", "warning", "note"):
        return low
    if low in ("critical", "high", "fail"):
        return "error"
    if low in ("medium", "warn"):
        return "warning"
    return "note"


def compute_partial_fingerprint(rule_id: str, file_uri: str, start_line: int, message: str) -> str:
    """Computes a deterministic SHA-256 fingerprint for GitHub Code Scanning alert deduplication."""
    canonical = f"{rule_id}|{file_uri}|{max(1, int(start_line))}|{message.strip()}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def build_sarif_log(results: List[Dict[str, Any]], rules: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Assembles a valid OASIS SARIF v2.1.0 document."""
    if rules is None:
        rules = list(RULE_DEFINITIONS.values())

    run: Dict[str, Any] = {
        "tool": {
            "driver": {
                "name": TOOL_NAME,
                "version": TOOL_VERSION,
                "informationUri": TOOL_INFORMATION_URI,
                "rules": rules,
            }
        },
        "results": results,
        "invocations": [
            {
                "executionSuccessful": True,
                "endTimeUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        ],
    }

    return {
        "$schema": SARIF_SCHEMA_V2_1_0,
        "version": "2.1.0",
        "runs": [run],
    }


def format_result(
    rule_id: str,
    message: str,
    file_path: str,
    start_line: int = 1,
    start_column: int = 1,
    level: str = "error",
    repo_root: str = "",
) -> Dict[str, Any]:
    """Formats a single diagnostic finding into a SARIF result item with partialFingerprints."""
    norm_rule = rule_id if rule_id in _KNOWN_RULE_IDS else "SYNAPSE012"
    file_uri = _normalize_uri(file_path, repo_root=repo_root)
    line_num = max(1, int(start_line)) if start_line is not None else 1
    col_num = max(1, int(start_column)) if start_column is not None else 1
    norm_level = _normalize_level(level)
    fingerprint = compute_partial_fingerprint(norm_rule, file_uri, line_num, message)

    return {
        "ruleId": norm_rule,
        "level": norm_level,
        "message": {"text": message},
        "partialFingerprints": {
            "primaryLocationLineHash": fingerprint,
        },
        "locations": [
            {
                "physicalLocation": {
                    "artifactLocation": {
                        "uri": file_uri,
                        "uriBaseId": "%SRCROOT%",
                    },
                    "region": {
                        "startLine": line_num,
                        "startColumn": col_num,
                    },
                }
            }
        ],
    }


def export_sarif(findings: List[Dict[str, Any]], output_path: str, repo_root: str = "") -> str:
    """Exports structured findings list to a SARIF v2.1.0 JSON file."""
    if not output_path or not str(output_path).strip():
        raise ValueError("output_path must be a non-empty file path")

    sarif_results: List[Dict[str, Any]] = []
    for item in findings:
        if not isinstance(item, dict):
            continue
        sarif_results.append(
            format_result(
                rule_id=str(item.get("rule_id", item.get("type", "SYNAPSE001"))),
                message=str(item.get("message", "Quality violation detected")),
                file_path=str(item.get("file_path", item.get("file", "repository"))),
                start_line=int(item["line"]) if item.get("line") is not None else 1,
                start_column=int(item["column"]) if item.get("column") is not None else 1,
                level=str(item.get("level", item.get("severity", "error"))),
                repo_root=repo_root,
            )
        )

    sarif_data = build_sarif_log(sarif_results)
    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir and not os.path.exists(out_dir):
        os.makedirs(out_dir, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(sarif_data, f, indent=2, ensure_ascii=False)

    return output_path


_NON_FAILING_GATE_STATUSES = frozenset({
    "PASS",
    "HEURISTIC_PASS",
    "SKIPPED",
    "SKIPPED_BY_CONFIG",
    "SKIPPED_NO_LOAD_ARTIFACT",
})


def export_verify_report_to_sarif(
    report_doc: Dict[str, Any],
    output_path: str,
    repo_root: str = "",
) -> SarifExportResultDTO:
    """Compiles verify_all_report.json findings (and failed gate summaries) into OASIS SARIF v2.1.0."""
    if not output_path or not str(output_path).strip():
        raise ValueError("output_path must be a non-empty file path")
    if not isinstance(report_doc, dict):
        raise ValueError("report_doc must be a JSON object mapping")

    findings: List[Dict[str, Any]] = []
    raw_findings = report_doc.get("findings", report_doc.get("defects", []))
    if isinstance(raw_findings, list):
        findings.extend([item for item in raw_findings if isinstance(item, dict)])

    # If a gate failed without emitting file-scoped findings, synthesize a gate-level SARIF finding
    gates_covered = {str(f.get("gate_key", "")) for f in findings}
    gates_list = report_doc.get("gates", [])
    if isinstance(gates_list, list):
        for gate in gates_list:
            if not isinstance(gate, dict) or gate.get("passed", True):
                continue
            gate_status = str(gate.get("status", "FAIL") or "FAIL").strip().upper()
            if gate_status in _NON_FAILING_GATE_STATUSES:
                continue
            gate_name = str(gate.get("name", "Quality Gate"))
            if any(k and k in gate_name.lower() for k in gates_covered):
                continue
            if not findings:
                findings.append(
                    {
                        "gate_key": gate_name,
                        "rule_id": "SYNAPSE012",
                        "message": f"{gate_name} failed ({gate.get('status', 'FAIL')}).",
                        "file_path": "synapse.config.json" if os.path.isfile(os.path.join(repo_root or ".", "synapse.config.json")) else "README.md",
                        "line": 1,
                        "level": "error",
                    }
                )

    written_path = export_sarif(findings, output_path, repo_root=repo_root)
    return SarifExportResultDTO(
        output_path=written_path,
        findings_count=len(findings),
        rules_count=len(RULE_DEFINITIONS),
        schema_version="2.1.0",
        fingerprints_generated=len(findings),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Export Synapse Hub QA Findings to OASIS SARIF v2.1.0")
    parser.add_argument("--input", help="Path to input JSON findings or verify_all_report.json file")
    parser.add_argument("--output", default="reports/synapse_quality.sarif", help="Path to output SARIF file")
    parser.add_argument("--repo-root", default="", help="Optional repository root for normalizing relative URIs")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON summary to stdout")
    args = parser.parse_args()

    result: SarifExportResultDTO
    if args.input and os.path.exists(args.input):
        with open(args.input, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and ("gates" in data or "findings" in data):
            result = export_verify_report_to_sarif(data, args.output, repo_root=args.repo_root)
        else:
            raw_list = data if isinstance(data, list) else data.get("defects", [])
            findings = raw_list if isinstance(raw_list, list) else []
            written = export_sarif(findings, args.output, repo_root=args.repo_root)
            result = SarifExportResultDTO(
                output_path=written,
                findings_count=len(findings),
                rules_count=len(RULE_DEFINITIONS),
                schema_version="2.1.0",
                fingerprints_generated=len(findings),
            )
    else:
        written = export_sarif([], args.output, repo_root=args.repo_root)
        result = SarifExportResultDTO(
            output_path=written,
            findings_count=0,
            rules_count=len(RULE_DEFINITIONS),
            schema_version="2.1.0",
            fingerprints_generated=0,
        )

    if args.as_json:
        print(json.dumps(asdict(result), indent=2))
    else:
        print(f"[SARIF EXPORT] Successfully exported {result.findings_count} finding(s) to: {result.output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

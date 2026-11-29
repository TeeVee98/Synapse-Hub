#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Custom Security Headers Auditor (Sample 3rd-Party Plugin Tool)
-------------------------------------------------------------
Audits a JSON map of HTTP response headers for presence and non-empty values across 5 OWASP ASVS headers:
- Strict-Transport-Security (HSTS)
- X-Content-Type-Options
- X-Frame-Options
- Content-Security-Policy (CSP)
- Referrer-Policy
"""

import argparse
import json
import os
import sys
from dataclasses import dataclass
from typing import Any, Dict, List, Literal

MANDATORY_HEADERS = {
    "strict-transport-security": {
        "severity": "HIGH",
        "description": "Protects against protocol downgrade attacks and cookie hijacking.",
        "recommended": "max-age=31536000; includeSubDomains",
    },
    "x-content-type-options": {
        "severity": "MEDIUM",
        "description": "Prevents MIME-type sniffing.",
        "recommended": "nosniff",
    },
    "x-frame-options": {
        "severity": "MEDIUM",
        "description": "Mitigates clickjacking attacks.",
        "recommended": "DENY",
    },
    "content-security-policy": {
        "severity": "HIGH",
        "description": "Restricts sources of executable scripts, objects, and styles.",
        "recommended": "default-src 'self'",
    },
    "referrer-policy": {
        "severity": "LOW",
        "description": "Protects referrer data from leaking across origins.",
        "recommended": "strict-origin-when-cross-origin",
    },
}


@dataclass(frozen=True)
class PluginHeaderAuditDTO:
    score: float
    status: Literal["COMPLIANT", "NON_COMPLIANT", "INPUT_ERROR"]
    total_rules: int
    missing_headers: int
    empty_value_headers: int
    fixture_source: str


def audit_headers(headers: Dict[str, Any], fixture_source: str = "") -> Dict[str, Any]:
    normalized = {str(k).lower(): v for k, v in headers.items()}
    findings: List[Dict[str, Any]] = []
    missing_count = 0
    empty_count = 0

    for h_name, meta in MANDATORY_HEADERS.items():
        if h_name not in normalized:
            missing_count += 1
            findings.append({
                "header": h_name,
                "status": "MISSING",
                "severity": meta["severity"],
                "description": meta["description"],
                "recommendation": meta["recommended"],
            })
        else:
            raw_val = normalized[h_name]
            if not isinstance(raw_val, str) or not raw_val.strip():
                empty_count += 1
                findings.append({
                    "header": h_name,
                    "status": "EMPTY_VALUE",
                    "severity": meta["severity"],
                    "description": meta["description"],
                    "recommendation": meta["recommended"],
                })
            else:
                findings.append({
                    "header": h_name,
                    "status": "PRESENT",
                    "severity": "INFO",
                    "value": raw_val,
                })

    failed_rules = missing_count + empty_count
    score = round(max(0.0, 100.0 - (failed_rules * 20.0)), 1)
    status = "COMPLIANT" if score >= 80.0 else "NON_COMPLIANT"

    return {
        "score": score,
        "status": status,
        "total_rules": len(MANDATORY_HEADERS),
        "missing_headers": missing_count,
        "empty_value_headers": empty_count,
        "fixture_source": fixture_source,
        "findings": findings,
    }


def _emit_input_error(message: str, fixture_source: str) -> int:
    error_payload = {
        "score": 0.0,
        "status": "INPUT_ERROR",
        "total_rules": len(MANDATORY_HEADERS),
        "missing_headers": len(MANDATORY_HEADERS),
        "empty_value_headers": 0,
        "fixture_source": fixture_source,
        "error": message,
    }
    print(json.dumps(error_payload, indent=2), file=sys.stderr)
    return 2


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit HTTP Security Headers from a JSON fixture")
    parser.add_argument("--headers", required=True, help="Path to JSON file containing response headers")
    parser.add_argument("--report", default="security_headers_report.json", help="Output JSON report path")
    args = parser.parse_args()

    if not args.headers or not os.path.isfile(args.headers):
        return _emit_input_error(f"Headers fixture file not found: {args.headers}", str(args.headers or ""))

    try:
        with open(args.headers, "r", encoding="utf-8") as f:
            headers_data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        return _emit_input_error(f"Failed to read headers JSON '{args.headers}': {exc}", args.headers)

    if not isinstance(headers_data, dict):
        return _emit_input_error("Headers JSON root must be an object mapping header names to values.", args.headers)

    results = audit_headers(headers_data, fixture_source=args.headers)

    print("==========================================================")
    print("      HTTP SECURITY HEADERS AUDIT (OWASP ASVS)           ")
    print("==========================================================")
    print(f"Compliance Score    : {results['score']}%")
    print(f"Audit Status        : {results['status']}")
    print(f"Missing Headers     : {results['missing_headers']}")
    print(f"Empty Value Headers : {results['empty_value_headers']}")

    for finding in results["findings"]:
        icon = "[PASS]" if finding["status"] == "PRESENT" else "[WARN]"
        print(f" {icon} {finding['header']}: {finding['status']}")

    with open(args.report, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"\nReport written to: {args.report}")
    print("==========================================================")

    return 0 if results["status"] == "COMPLIANT" else 1


if __name__ == "__main__":
    sys.exit(main())

---
name: custom-security-headers-audit
description: Audits a JSON map of HTTP response headers for presence and non-empty values across 5 mandatory security headers (HSTS, X-Content-Type-Options, X-Frame-Options, CSP, Referrer-Policy).
version: 1.0.0
category: verification_and_resilience
---

# Custom Security Headers Audit Skill

## Overview
Audits a local JSON fixture of captured HTTP response headers against 5 mandatory OWASP ASVS security headers and fails closed when the input file is missing or unreadable.

## Key Capabilities
- Checks presence and non-empty string values for 5 headers: `Strict-Transport-Security`, `X-Content-Type-Options`, `X-Frame-Options`, `Content-Security-Policy`, and `Referrer-Policy`.
- Flags absent headers as `MISSING` and blank/whitespace values as `EMPTY_VALUE`.
- Fails closed with exit code `2` and `status: "INPUT_ERROR"` on stderr when `--headers` is missing, unreadable, or invalid JSON (zero mock fallback).

## Usage
Execute the bundled audit tool from the plugin root directory against a captured headers JSON fixture:

<!-- classification: illustrative -->
```bash
python3 tools/custom_security_headers.py \
  --headers skills/custom-security-headers-audit/examples/audit_fixture.json \
  --report report.json
```

## Evidence & Verification
- Emits a structured JSON audit report (`score`, `status`, `missing_headers`, `empty_value_headers`, `fixture_source`, `findings`) with rule severity labels (`HIGH`, `MEDIUM`, `LOW`).
- Zero external runtime dependencies (relies purely on the Python standard library).

#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Runnable OWASP WSTG-APIT-01 GraphQL DAST Probe (localhost/staging allowlisted targets only)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List

ALLOWED_HOSTS = frozenset({"localhost", "127.0.0.1", "staging-api.synapse.local"})


def _post_graphql(endpoint: str, payload: Any, timeout: float = 5.0) -> Dict[str, Any]:
    host = (urllib.parse.urlparse(endpoint).hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise ValueError(f"Refusing DAST probe against non-allowlisted host: {host!r}")
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec B310
            return {"status": resp.status, "body": json.loads(resp.read(65536).decode("utf-8", errors="replace"))}
    except urllib.error.HTTPError as exc:
        return {"status": exc.code, "body": exc.read(4096).decode("utf-8", errors="replace")}


def run_wstg_apit_01_audit(endpoint: str) -> List[Dict[str, Any]]:
    """Executes WSTG-APIT-01 introspection, depth-limit, and alias-batching checks."""
    findings: List[Dict[str, Any]] = []

    # 1. GQL-01: Introspection check
    intro = _post_graphql(endpoint, {"query": "{ __schema { types { name } } }"})
    intro_body = intro.get("body", {})
    if isinstance(intro_body, dict) and isinstance(intro_body.get("data"), dict) and intro_body["data"].get("__schema"):
        findings.append({"check": "GQL-01", "severity": "MEDIUM", "detail": "GraphQL introspection enabled"})

    # 2. GQL-02: Excessive depth DoS probe (depth = 12)
    deep_query = "{ " + "node { " * 12 + "id" + " }" * 12 + " }"
    depth_res = _post_graphql(endpoint, {"query": deep_query})
    if depth_res["status"] == 200 and isinstance(depth_res.get("body"), dict) and not depth_res["body"].get("errors"):
        findings.append({"check": "GQL-02", "severity": "HIGH", "detail": "Deep nested query executed without depth cap"})

    # 3. GQL-03: Batching amplification probe (25 batched queries)
    batch_res = _post_graphql(endpoint, [{"query": "{ __typename }"} for _ in range(25)])
    if batch_res["status"] == 200 and isinstance(batch_res.get("body"), list) and len(batch_res["body"]) == 25:
        findings.append({"check": "GQL-03", "severity": "MEDIUM", "detail": "Unbounded GraphQL array batching allowed"})

    return findings

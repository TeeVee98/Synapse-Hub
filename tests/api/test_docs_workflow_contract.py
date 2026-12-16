#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/api/test_docs_workflow_contract.py — 4-Scenario Security & Hygiene Contract Suite
for .github/workflows/deploy_docs.yml and .gitignore (pure stdlib).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEPLOY_DOCS_YML = REPO_ROOT / ".github" / "workflows" / "deploy_docs.yml"
GITIGNORE = REPO_ROOT / ".gitignore"
ROOT_PKG_JSON = REPO_ROOT / "package.json"

PINNED_SHA_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
USES_LINE_RE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)")


# ---------------------------------------------------------------------------
# 1. POSITIVE: Privilege-Separated Build -> Deploy & Hermetic npm ci
# ---------------------------------------------------------------------------


def test_positive_deploy_docs_privilege_separated_and_locked() -> None:
    text = DEPLOY_DOCS_YML.read_text(encoding="utf-8")
    assert "build-docs:" in text
    assert "deploy-docs:" in text
    assert "needs: [build-docs]" in text
    assert "persist-credentials: false" in text
    assert "npm ci --prefix website --ignore-scripts --no-audit --no-fund" in text
    assert "generate_docs_site.py --output website --check --json" in text
    assert "environment:\n      name: github-pages" in text
    assert "github.ref == 'refs/heads/main' && github.event_name != 'pull_request'" in text
    # Dynamic SSOT triggers: version bumps (package.json) and quality gate updates (verify_all.py) auto-deploy docs
    assert text.count("'package.json'") >= 2
    assert text.count("'tools/core/verify_all.py'") >= 2


# ---------------------------------------------------------------------------
# 2. NEGATIVE: 40-Hex SHA Action Pinning & No Top-Level Write Permissions
# ---------------------------------------------------------------------------


def test_negative_deploy_docs_enforces_sha_pinning_and_readonly_top_level() -> None:
    text = DEPLOY_DOCS_YML.read_text(encoding="utf-8")
    top_section = text.split("jobs:", 1)[0]
    assert "pages: write" not in top_section
    assert "contents: write" not in top_section

    unpinned: List[str] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        m = USES_LINE_RE.match(line)
        if m:
            ref = m.group(1).strip().strip("\"'")
            if not ref.startswith("./") and not PINNED_SHA_RE.fullmatch(ref):
                unpinned.append(f"{line_no}:{ref}")
    assert unpinned == [], f"Unpinned actions in deploy_docs.yml: {unpinned}"


# ---------------------------------------------------------------------------
# 3. BOUNDARY: .gitignore Ignores All VitePress Generated Caches & node_modules
# ---------------------------------------------------------------------------


def test_boundary_gitignore_excludes_website_build_artifacts() -> None:
    gi = GITIGNORE.read_text(encoding="utf-8")
    for pattern in (
        "website/node_modules/",
        "website/.vitepress/dist/",
        "website/.vitepress/cache/",
        "website/generated/",
    ):
        assert pattern in gi, f"Missing .gitignore rule: {pattern}"


# ---------------------------------------------------------------------------
# 4. RESILIENCE: Root package.json Remains Isolated From Website Dependencies
# ---------------------------------------------------------------------------


def test_resilience_root_package_json_excludes_website_and_vitepress() -> None:
    pkg_text = ROOT_PKG_JSON.read_text(encoding="utf-8")
    assert '"vitepress"' not in pkg_text
    assert '"website"' not in pkg_text

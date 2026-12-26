# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""M1 baseline contract tests for Synapse QA/QC desktop workbench."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sqlite3

import pytest

from desktop import service, workspace
from tools.computer_use.chat_ui import ChatState

REPO_ROOT = Path(__file__).resolve().parents[2]
ADR_PATH = REPO_ROOT / "docs" / "adr" / "ADR-0090-qa-desktop-workflows.md"
INDEX_HTML = REPO_ROOT / "desktop" / "ui" / "index.html"
APP_JS = REPO_ROOT / "desktop" / "ui" / "app.js"

REQUIRED_LEGACY_TABS = (
    "dashboard",
    "chat",
    "skills",
    "review",
    "results",
    "reports",
    "performance",
    "projects",
    "sources",
)


def _seed_synthetic_vault(root: Path, *, with_data: bool = True) -> dict[str, object]:
    """Create a synthetic encrypted QA vault using the authoritative desktop.service API."""
    resolved = root.resolve()
    service.request(resolved, {"op": "view"})
    if with_data:
        cfg = json.loads((resolved / "sources.json").read_text(encoding="utf-8"))
        cfg["sources"]["1"] = {"repo": 42, "kind": "junit", "artifacts": ["known"]}
        cfg["sources"]["2"] = {"repo": 77, "kind": "k6", "artifacts": ["load"]}
        service.control.save(resolved / "sources.json", cfg)
        with service.vault(resolved, cfg) as store:
            xml_body = (
                b'<testsuite tests="3" failures="3" errors="0" skipped="0">'
                b'<testcase name="Checkout" time=".1"><failure message="Bad state"/></testcase>'
                b'<testcase name="Coupon" time=".2"><failure message="Expired"/></testcase>'
                b'<testcase name="Cart" time=".3"><failure message="Empty"/></testcase>'
                b"</testsuite>"
            )
            store.record(1, "ci", "run-1", "rev-1", 1, 1, 4, "a", list(service.off.junit(xml_body)))
            store.record(1, "ci", "run-2", "rev-1", 1, 2, 4, "b", list(service.off.junit(xml_body)))
    db_path = resolved / "private/observations.sqlite3"
    return {
        "root": resolved,
        "db_path": db_path,
        "db_sha256": hashlib.sha256(db_path.read_bytes()).hexdigest(),
        "sources_sha256": hashlib.sha256((resolved / "sources.json").read_bytes()).hexdigest(),
        "row_count": _store_row_count(db_path),
    }


def _store_row_count(db_path: Path) -> int:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0])
    finally:
        conn.close()


def test_qc_baseline_positive_adr_and_readonly_view_preserves_vault(tmp_path: Path) -> None:
    """Positive: ADR-0090 records workbench decisions and view leaves vault bytes identical."""
    assert ADR_PATH.is_file(), f"Missing ADR-0090: {ADR_PATH}"
    adr_text = ADR_PATH.read_text(encoding="utf-8")
    assert "ADR-0090" in adr_text
    assert "Branch B" in adr_text
    assert "m23s-collector" in adr_text
    assert "credential" in adr_text.lower()
    assert "rollback" in adr_text.lower()
    assert "Thế Vị (@TeeVee98)" in adr_text

    before = _seed_synthetic_vault(tmp_path / "vault", with_data=True)
    root = Path(str(before["root"]))
    snap = service.request(root, {"op": "view", "source": 0})
    assert isinstance(snap, dict)
    assert snap["observations"] == 6
    assert snap["queue"]["pending"] == 6
    assert len(snap["entries"]) == 2

    after_db = hashlib.sha256(Path(str(before["db_path"])).read_bytes()).hexdigest()
    after_src = hashlib.sha256((root / "sources.json").read_bytes()).hexdigest()
    assert after_db == before["db_sha256"]
    assert after_src == before["sources_sha256"]
    assert _store_row_count(Path(str(before["db_path"]))) == before["row_count"]


def test_qc_baseline_negative_rejects_vault_ops_in_workspace_and_invalid_service_op(
    tmp_path: Path,
) -> None:
    """Negative: workspace worker refuses vault read/write verbs and service rejects invalid ops."""
    state = ChatState(tmp_path / "ws", None, None)
    try:
        for forbidden_op in ("view", "list", "set", "project", "add", "remove", "github", "shell"):
            with pytest.raises(ValueError):
                workspace.dispatch(state, {"op": forbidden_op, "body": {}})
    finally:
        state.close_workspace()

    before = _seed_synthetic_vault(tmp_path / "vault", with_data=False)
    root = Path(str(before["root"]))
    with pytest.raises(ValueError):
        service.request(root, {"op": "execute_project_code"})


def test_qc_baseline_boundary_empty_vault_and_all_legacy_tabs_present(tmp_path: Path) -> None:
    """Boundary: empty synthetic vault renders cleanly and all 10 legacy tabs + Settings exist."""
    before = _seed_synthetic_vault(tmp_path / "empty_vault", with_data=False)
    snap = service.request(Path(str(before["root"])), {"op": "view", "source": 0})
    assert snap["entries"] == []
    assert snap["queue"]["rows"] == []
    assert snap["queue"]["pending"] == 0

    html = INDEX_HTML.read_text(encoding="utf-8")
    js = APP_JS.read_text(encoding="utf-8")
    for tab in REQUIRED_LEGACY_TABS:
        assert f'id="{tab}"' in html, f"Missing section #{tab}"
        assert f'"{tab}"' in js, f"Missing tab route '{tab}' in app.js"
    assert 'id="computer"' not in html
    assert 'computer:"navAutomation"' not in js
    assert 'id="settings"' in html


def test_qc_baseline_resilience_adr_encoding_and_serve_isolation(tmp_path: Path) -> None:
    """Resilience: ADR-0090 is UTF-8 No BOM and workspace stdio loop handles bad JSON cleanly."""
    assert ADR_PATH.is_file(), f"Missing ADR-0090: {ADR_PATH}"
    raw = ADR_PATH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")

    out = io.BytesIO()
    state = ChatState(tmp_path / "ws", None, None)
    rc = workspace.serve(state, io.BytesIO(b"{not-json\n"), out)
    assert rc == 0
    reply = json.loads(out.getvalue().decode("ascii"))
    assert reply == {"error": "invalid"}

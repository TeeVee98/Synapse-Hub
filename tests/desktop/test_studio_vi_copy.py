# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Verify QC terminology, dynamic values and locale packaging in Studio."""
import json
import re
import unicodedata
from pathlib import Path

import pytest

from desktop.package import parse_vi_labels, write_vi_js

ROOT = Path(__file__).resolve().parents[2] / "desktop"
VI = parse_vi_labels(ROOT / "strings.vi.md")
EN_FILE = ROOT / "ui/en.js"
EN = json.JSONDecoder().raw_decode(EN_FILE.read_text().split("= ", 1)[1])[0]


def test_positive_review_and_execution_are_distinct():
    assert VI["review"] == "Phân loại lỗi"
    assert VI["pending"] == "Chờ phân loại"
    assert VI["pendingRun"] == "Chưa chạy"
    assert VI["markFailed"] == "Không đạt"
    assert VI["error"] == "Lỗi thực thi"
    assert len({VI[k] for k in ("markPassed", "markFailed", "markBlocked", "markSkipped", "pendingRun")}) == 5


def test_negative_no_literal_internal_terms():
    text = " ".join(VI.values()).lower()
    for term in ("lượt lỗi", "chỉ thị nhúng", "phán quyết", "tất định", "lượt thử", "bộ định vị", "thành viên"):
        assert term not in text
    assert "test case" in VI["newCase"].lower()
    assert "đồng bộ" in VI["syncHeading"].lower()


def test_boundary_interpolation_and_unicode():
    # English skill descriptions can also come from the packaged skill manifest.
    benefits = {"skillBenefit_" + key[6:] for key in EN if key.startswith("skill_")}
    assert set(VI) == set(EN) | benefits
    for key, label in VI.items():
        assert unicodedata.is_normalized("NFC", label), key
        assert sorted(re.findall(r"{\w+}", label)) == sorted(re.findall(r"{\w+}", EN.get(key, ""))), key


def test_resilience_packaging_rejects_duplicate_and_missing_labels(tmp_path):
    strings = tmp_path / "strings.vi.md"
    dest = tmp_path / "vi.js"
    strings.write_text("| step | Bước |\n| step | Bước |\n")
    with pytest.raises(ValueError, match="Duplicate"):
        write_vi_js(dest, strings, EN_FILE)
    strings.write_text("| step | Bước |\n")
    with pytest.raises(ValueError, match="Missing"):
        write_vi_js(dest, strings, EN_FILE)
    assert not dest.exists()


def test_project_and_report_actions_match_the_current_screen():
    assert VI["createProjectAction"] == "Tạo dự án"
    assert VI["createImportAction"] == "Tạo dự án và nhập test case"
    assert VI["settingsStorageSection"] == "Dung lượng lưu trữ"
    assert "thủ công" not in VI["loadReportHint"]
    assert "kiểm thử tải" in VI["loadReportHint"]
    assert "đường dẫn" in VI["regressionPaths"]
    assert "vault" not in VI["reviewSource"].lower()
    assert VI["failureCount"].count("{count}") == 1


def test_admin_labels_describe_evidence_and_actions():
    assert VI["lookupRequirement"] == "Tra cứu"
    assert VI["gapMissingCase"] == "Chưa liên kết test case"
    assert VI["cycleDecline"] == "Tạm dừng"
    assert VI["cycleGoal"] == "Dự án"
    assert VI["recentLimit"] == "Mẫu gồm tối đa {count} kết quả gần nhất."
    assert "test case" in VI["outcomeGap"]
    assert "HOLD" not in VI["sharePendingHint"]
    assert VI["vaultGap"] != VI["emptyReports"]
    assert VI["lookupMissing"] != VI["lookupConflict"]
    assert "đồng bộ" not in VI["syncQueue"].lower()


def test_admin_renderer_handles_rejected_requests_and_sorted_ids():
    import subprocess

    subprocess.run(
        ["node", str(Path(__file__).with_name("studio_admin_contract.mjs"))],
        check=True, timeout=15,
    )

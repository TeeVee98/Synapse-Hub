#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import pytest
from tools.security.cvss_calculator import (
    calculate_cvss,
    calculate_cvss_v31,
    calculate_cvss_v40,
    get_severity_rating,
    cvss_roundup,
)


def test_cvss_roundup():
    assert cvss_roundup(4.02) == 4.1
    assert cvss_roundup(4.0) == 4.0
    assert cvss_roundup(0.0) == 0.0
    assert cvss_roundup(9.82) == 9.9


def test_severity_ratings():
    assert get_severity_rating(0.0) == "NONE"
    assert get_severity_rating(2.5) == "LOW"
    assert get_severity_rating(5.5) == "MEDIUM"
    assert get_severity_rating(7.5) == "HIGH"
    assert get_severity_rating(9.8) == "CRITICAL"


def test_cvss_v31_critical_standard():
    vec = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"
    res = calculate_cvss_v31(vec)
    assert res["version"] == "3.1"
    assert res["base_score"] == 9.8
    assert res["severity"] == "CRITICAL"
    assert res["impact_sub_score"] > 0.9
    assert res["exploitability"] > 3.8


def test_cvss_v31_scope_changed():
    vec = "CVSS:3.1/AV:N/AC:L/PR:H/UI:N/S:C/C:H/I:H/A:H"
    res = calculate_cvss_v31(vec)
    assert res["version"] == "3.1"
    assert res["base_score"] == 9.1
    assert res["severity"] == "CRITICAL"


def test_cvss_v31_medium_and_temporal():
    vec = "CVSS:3.1/AV:N/AC:L/PR:L/UI:R/S:U/C:L/I:L/A:N/E:P/RL:O"
    res = calculate_cvss_v31(vec)
    assert res["base_score"] == 4.6
    assert res["temporal_score"] <= res["base_score"]
    assert res["severity"] == "MEDIUM"


def test_cvss_v31_zero_impact():
    vec = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N"
    res = calculate_cvss_v31(vec)
    assert res["base_score"] == 0.0
    assert res["severity"] == "NONE"


def test_cvss_v40_calculation():
    vec = "CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N"
    res = calculate_cvss_v40(vec)
    assert res["version"] == "4.0"
    assert res["base_score"] == 10.0
    assert res["severity"] == "CRITICAL"


def test_cvss_unified_dispatcher():
    res_31 = calculate_cvss("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H")
    assert res_31["version"] == "3.1"
    assert res_31["base_score"] == 9.8

    res_40 = calculate_cvss("CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N")
    assert res_40["version"] == "4.0"
    assert res_40["base_score"] == 10.0


def test_cvss_invalid_vectors():
    with pytest.raises(ValueError, match="Invalid CVSS prefix"):
        calculate_cvss_v31("INVALID_VECTOR")

    with pytest.raises(ValueError):
        calculate_cvss_v31("CVSS:3.1/AV:N/AC:L")  # Missing mandatory metrics

    with pytest.raises(ValueError):
        calculate_cvss_v40("CVSS:4.0/AV:INVALID")


def test_cvss_v40_boundaries_error_branches_and_cli(tmp_path, monkeypatch, capsys):
    """Covers v3.1/v4.0 boundary vectors, parser errors, batch --file, --out-file, and quality gates."""
    import json
    import sys
    import tools.security.cvss_calculator as mod

    # Boundary: v4.0 zero impact -> 0.0 NONE; passive/active UI + E metric
    zero_v4 = calculate_cvss_v40("CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:N/VI:N/VA:N/SC:N/SI:N/SA:N")
    assert zero_v4["base_score"] == 0.0 and zero_v4["severity"] == "NONE"

    passive_v4 = calculate_cvss_v40("CVSS:4.0/AV:L/AC:H/AT:P/PR:L/UI:P/VC:L/VI:N/VA:N/SC:L/SI:N/SA:N/E:P")
    assert 0.1 <= passive_v4["base_score"] <= 10.0 and "/E:P" in passive_v4["vector"]

    active_v4 = calculate_cvss_v40("CVSS:4.0/AV:P/AC:L/AT:N/PR:N/UI:A/VC:L/VI:L/VA:N/SC:N/SI:N/SA:N")
    assert 0.1 <= active_v4["base_score"] <= 10.0

    # Negative: wrong version & missing mandatory metrics & invalid values
    with pytest.raises(ValueError):
        calculate_cvss_v31("CVSS:4.0/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H")
    with pytest.raises(ValueError):
        calculate_cvss_v31("CVSS:3.1/AV:Z/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H")
    with pytest.raises(ValueError):
        calculate_cvss_v40("CVSS:3.1/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N")
    with pytest.raises(ValueError):
        calculate_cvss_v40("CVSS:4.0/AV:N/AC:L")
    with pytest.raises(ValueError):
        mod.parse_vector_string("CVSS:3.1/MALFORMED_TOKEN")

    # CLI: missing args, invalid vector, --json, text scorecard + temporal, gates
    monkeypatch.setattr(sys, "argv", ["cvss_calculator.py"])
    assert mod.main() == 2

    monkeypatch.setattr(sys, "argv", ["cvss_calculator.py", "BAD_VEC"])
    assert mod.main() == 2
    capsys.readouterr()

    crit_vec = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H/E:P/RL:O"
    monkeypatch.setattr(sys, "argv", ["cvss_calculator.py", crit_vec, "--json"])
    assert mod.main() == 0
    assert json.loads(capsys.readouterr().out)["base_score"] == 9.8

    monkeypatch.setattr(sys, "argv", ["cvss_calculator.py", crit_vec, "--gate-critical"])
    assert mod.main() == 1
    assert "CVSS VULNERABILITY SCORECARD" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["cvss_calculator.py", "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N", "--gate-high"])
    assert mod.main() == 1

    # CLI: batch --file missing, valid batch with --out-file + gates
    monkeypatch.setattr(sys, "argv", ["cvss_calculator.py", "--file", str(tmp_path / "missing.json")])
    assert mod.main() == 2

    in_file = tmp_path / "findings.json"
    out_file = tmp_path / "scored.json"
    in_file.write_text(
        json.dumps([
            {"id": "F1", "cvss_vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"},
            {"id": "F2", "vector": "BAD_VECTOR"},
            {"id": "F3"},
        ]),
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "argv", ["cvss_calculator.py", "--file", str(in_file), "--out-file", str(out_file), "--gate-critical"])
    assert mod.main() == 1
    scored = json.loads(out_file.read_text(encoding="utf-8"))
    assert scored["total"] == 3 and "cvss_error" in scored["findings"][1]

    monkeypatch.setattr(sys, "argv", ["cvss_calculator.py", "--file", str(in_file), "--gate-high"])
    assert mod.main() == 1

    low_file = tmp_path / "low.json"
    low_file.write_text(json.dumps({"findings": [{"vector": "CVSS:3.1/AV:P/AC:H/PR:H/UI:R/S:U/C:L/I:N/A:N"}]}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["cvss_calculator.py", "--file", str(low_file)])
    assert mod.main() == 0

# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Check that build staging and UI fixture generation are isolated and strict."""
from pathlib import Path
import subprocess
import sys

import pytest


def test_failure_cleans_only_our_staging_area(tmp_path, monkeypatch):
    from desktop import package
    host = tmp_path / "host"
    host.mkdir()
    (tmp_path / "ui").mkdir()
    (tmp_path / "strings.vi.md").write_text("| key | example |\n", encoding="utf-8")
    monkeypatch.setattr(package, "HERE", tmp_path)
    monkeypatch.setattr(package, "HOST", host)
    monkeypatch.setattr(sys, "argv", ["package.py"])
    seen = []

    def fail(cli, work):
        assert Path(work).is_dir()
        seen.append(work)
        (host / "engine/build").write_bytes(b"partial")
        raise RuntimeError("Packaging failed")

    monkeypatch.setattr(package, "package", fail)
    with pytest.raises(RuntimeError, match="Packaging failed"):
        package.main()
    assert len(seen) == 1 and not seen[0].exists() and not (host / "engine").exists()
    (host / "engine").mkdir()
    retained = host / "engine/other"
    retained.write_bytes(b"existing")
    with pytest.raises(ValueError, match="in use"):
        package.main()
    assert retained.read_bytes() == b"existing" and len(seen) == 1


def test_stage_ui_fixture_validates_parity_without_mutating_source(tmp_path, monkeypatch):
    from desktop import package

    ui_src = tmp_path / "ui"
    ui_src.mkdir()
    (ui_src / "index.html").write_text("<!doctype html><title>QA</title>\n", encoding="utf-8")
    (ui_src / "en.js").write_text('const EN = {\n  "alpha": "Alpha",\n  "beta": "Beta"\n};\n', encoding="utf-8")
    strings_md = tmp_path / "strings.vi.md"
    strings_md.write_text(
        "| key | label |\n| --- | --- |\n| alpha | An-pha |\n| beta | Be-ta |\n| skill_extra | Ky nang |\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(package, "HERE", tmp_path)

    stage_dir = tmp_path / "staged"
    count = package.stage_ui_fixture(stage_dir)

    assert count == 2
    assert (stage_dir / "index.html").is_file()
    assert (stage_dir / "vi.js").is_file()
    vi_text = (stage_dir / "vi.js").read_text(encoding="utf-8")
    assert '"alpha": "An-pha"' in vi_text
    assert '"beta": "Be-ta"' in vi_text
    assert '"skill_extra": "Ky nang"' in vi_text
    assert not (ui_src / "vi.js").exists()


def test_locale_parity_rejects_missing_empty_and_duplicate_keys(tmp_path):
    from desktop import package

    en_js = tmp_path / "en.js"
    en_js.write_text('const EN = {\n  "alpha": "Alpha",\n  "beta": "Beta"\n};\n', encoding="utf-8")

    missing = tmp_path / "missing.md"
    missing.write_text("| alpha | An-pha |\n", encoding="utf-8")
    with pytest.raises(ValueError, match="beta"):
        package.validate_locale_parity(en_js, missing)

    empty = tmp_path / "empty.md"
    empty.write_text("| alpha | An-pha |\n| beta |   |\n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty|beta"):
        package.validate_locale_parity(en_js, empty)

    duplicate = tmp_path / "dup.md"
    duplicate.write_text("| alpha | One |\n| alpha | Two |\n| beta | Be-ta |\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate|alpha"):
        package.validate_locale_parity(en_js, duplicate)

    malformed = tmp_path / "malformed.md"
    malformed.write_text("| broken_row_without_separator\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Malformed"):
        package.parse_vi_labels(malformed)


def test_real_desktop_locale_parity_and_stage_cli(tmp_path):
    from desktop import package

    real_en = package.HERE / "ui" / "en.js"
    real_vi = package.HERE / "strings.vi.md"
    real_vi_js = package.HERE / "ui" / "vi.js"
    existed_before = real_vi_js.exists()

    en_keys = package.parse_en_keys(real_en)
    missing = package.validate_locale_parity(real_en, real_vi)
    assert len(en_keys) > 100
    assert missing == []

    dest = tmp_path / "cli-stage"
    proc = subprocess.run(
        [sys.executable, str(package.HERE / "package.py"), "--stage-ui", str(dest)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "vi.js" in proc.stdout or (dest / "vi.js").is_file()
    assert (dest / "vi.js").is_file()
    assert (dest / "index.html").is_file()
    assert real_vi_js.exists() == existed_before
    if not existed_before:
        assert not real_vi_js.exists()


def test_stage_ui_fixture_preserves_utf8_no_bom_and_handles_boundary_json(tmp_path, monkeypatch):
    from desktop import package

    ui_src = tmp_path / "ui"
    ui_src.mkdir()
    (ui_src / "en.js").write_text('const EN = {\n  "greet": "Hello\\u2026"\n};\n', encoding="utf-8")
    (tmp_path / "strings.vi.md").write_text("| greet | Xin chào… |\n", encoding="utf-8")
    monkeypatch.setattr(package, "HERE", tmp_path)

    dest = tmp_path / "utf8-stage"
    package.stage_ui_fixture(dest)
    raw = (dest / "vi.js").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8")
    assert text.startswith("const VI = ") and text.endswith(";\n")
    assert "Xin chào…" in text

    bad_en = tmp_path / "bad_en.js"
    bad_en.write_text("window.foo = 1;\n", encoding="utf-8")
    with pytest.raises(ValueError, match="EN"):
        package.parse_en_keys(bad_en)


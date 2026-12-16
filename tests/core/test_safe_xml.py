#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_safe_xml.py — 4-Scenario Verification Suite for Centralized XXE-Safe XML Parser
"""

from __future__ import annotations

import io
from pathlib import Path
import tempfile
import pytest

from tools.core import safe_xml


def test_safe_xml_positive_parse_and_fromstring() -> None:
    """Positive: Parses clean JUnit XML from string, bytes, and file path."""
    xml_str = '<testsuite name="hub" tests="1"><testcase name="test_ok"/></testsuite>'
    elem = safe_xml.safe_fromstring(xml_str)
    assert elem.tag == "testsuite"
    assert elem.attrib["name"] == "hub"

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "junit.xml"
        p.write_text(xml_str, encoding="utf-8")
        tree = safe_xml.safe_parse(p)
        assert tree.getroot().attrib["tests"] == "1"


def test_safe_xml_negative_rejects_xxe_doctype_and_entity(monkeypatch) -> None:
    """Negative: Blocks DOCTYPE/ENTITY XXE payloads in both defusedxml and stdlib fallback modes."""
    xxe_payload = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE foo [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>'
        "<root>&xxe;</root>"
    )
    with pytest.raises(ValueError, match="XXE"):
        safe_xml.safe_fromstring(xxe_payload)

    # Verify stdlib fallback path also blocks XXE fail-closed
    monkeypatch.setattr(safe_xml, "_DEFUSED_ET", None)
    with pytest.raises(ValueError, match="XXE"):
        safe_xml.safe_fromstring(xxe_payload)

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "evil.xml"
        p.write_text(xxe_payload, encoding="utf-8")
        with pytest.raises(ValueError, match="XXE"):
            safe_xml.safe_parse(p)


def test_safe_xml_boundary_malformed_and_invalid_source() -> None:
    """Boundary: Malformed XML raises ParseError and unsupported source types raise TypeError."""
    with pytest.raises(safe_xml.ParseError):
        safe_xml.safe_fromstring("<unclosed>")

    with pytest.raises(TypeError):
        safe_xml.safe_parse(12345)


def test_safe_xml_resilience_streams_and_stdlib_fallback(monkeypatch) -> None:
    """Resilience: Handles BytesIO/StringIO streams cleanly with and without defusedxml."""
    payload = b"<report><item id='1'/></report>"
    t1 = safe_xml.safe_parse(io.BytesIO(payload))
    assert t1.getroot().tag == "report"

    monkeypatch.setattr(safe_xml, "_DEFUSED_ET", None)
    t2 = safe_xml.safe_parse(io.StringIO("<report><item id='2'/></report>"))
    assert t2.getroot().find("item").attrib["id"] == "2"
    el = safe_xml.safe_fromstring(payload)
    assert el.tag == "report"

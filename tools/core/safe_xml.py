#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/core/safe_xml.py — Centralized XXE-Safe XML Parser for Synapse Hub
------------------------------------------------------------------------
Provides drop-in `safe_parse()` and `safe_fromstring()` helpers replacing scattered
raw `xml.etree.ElementTree.parse` / `fromstring` calls across `tools/`.
Uses `defusedxml.ElementTree` when installed (pinned in `requirements.lock`), and
enforces a fail-closed DOCTYPE / ENTITY rejection guard when falling back to Python's
standard library `xml.etree.ElementTree` in zero-dependency air-gapped client mode.
"""

from __future__ import annotations

import io
import os
import re
from typing import Any, Union, cast
import xml.etree.ElementTree as _STDLIB_ET

try:
    from defusedxml import ElementTree as _DEFUSED_ET
except ImportError:
    _DEFUSED_ET = None

ParseError = _STDLIB_ET.ParseError

_FORBIDDEN_XML_DECL_RE = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


def _reject_xxe_payload(raw: bytes) -> None:
    if _FORBIDDEN_XML_DECL_RE.search(raw):
        raise ValueError("Forbidden XML DOCTYPE/ENTITY declaration detected (XXE protection)")


def safe_fromstring(text: Union[str, bytes]) -> _STDLIB_ET.Element:
    """Safely parses an XML string/bytes payload while rejecting DOCTYPE/ENTITY (XXE)."""
    raw = text.encode("utf-8", errors="replace") if isinstance(text, str) else bytes(text)
    _reject_xxe_payload(raw)
    if _DEFUSED_ET is not None:
        return cast(_STDLIB_ET.Element, _DEFUSED_ET.fromstring(raw))
    return _STDLIB_ET.fromstring(raw)  # XXE-guarded stdlib fallback (owner:@TeeVee98 review:2027-06-30)  # nosec B314


def safe_parse(source: Union[str, os.PathLike[str], Any]) -> _STDLIB_ET.ElementTree[Any]:
    """Safely parses an XML file path or file-like object while rejecting DOCTYPE/ENTITY (XXE)."""
    if isinstance(source, (str, os.PathLike)):
        with open(source, "rb") as fh:
            raw = fh.read()
        _reject_xxe_payload(raw)
        if _DEFUSED_ET is not None:
            return cast("_STDLIB_ET.ElementTree[Any]", _DEFUSED_ET.parse(io.BytesIO(raw)))
        return _STDLIB_ET.parse(io.BytesIO(raw))  # XXE-guarded stdlib fallback (owner:@TeeVee98 review:2027-06-30)  # nosec B314

    if hasattr(source, "read"):
        data = source.read()
        raw = data.encode("utf-8", errors="replace") if isinstance(data, str) else bytes(data)
        _reject_xxe_payload(raw)
        if _DEFUSED_ET is not None:
            return cast("_STDLIB_ET.ElementTree[Any]", _DEFUSED_ET.parse(io.BytesIO(raw)))
        return _STDLIB_ET.parse(io.BytesIO(raw))  # XXE-guarded stdlib fallback (owner:@TeeVee98 review:2027-06-30)  # nosec B314

    raise TypeError(f"Unsupported XML source type: {type(source).__name__}")

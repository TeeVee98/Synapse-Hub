# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Bounded display text. No logs, attachments, arbitrary object dumps or executable markup."""
import re


class FailureRow(tuple):
    """Keep the observation tuple and its identity independent of private display text."""

    detail: dict[str, str]


_SECRET = re.compile(
    r"(?i)\b(?:authorization|bearer|cookie|password|passwd|pwd|secret|(?:api|private|access)[_-]?key|"
    r"(?:access[_-]?|refresh[_-]?|id[_-]?)?token|session(?:id)?|client[_-]?secret|signature)\b"
    r"""["']?\s*(?:[:=]|\s)\s*.*"""
)
_PRIVATE = re.compile(
    r"(?i)https?://\S+|(?:/(?:Users|home)/|[A-Z]:\\Users\\)[^/\\\n]+|"
    r"[^\s@]{1,128}@[^\s@]{1,128}|(?:gh[pousr]_|github_pat_|sk-)[\w-]+|"
    r"\b(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]{32,}\b|\b(?:\d[ -]?){12,19}\b"
)
_CONTROL = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|[\x00-\x09\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")


def clean(value, limit):
    if not isinstance(value, str):
        return ""
    text = _CONTROL.sub("", value[:8192].replace("\r", "\n"))
    if "PRIVATE KEY-----" in text:
        return "[redacted]"
    text = _PRIVATE.sub("[redacted]", _SECRET.sub("[redacted]", text)).strip()
    return text if len(text) <= limit else text[:limit - 1] + "…"


def annotate(row, title, error):
    if row[2] not in ("error", "fail") or row[1] > 1 or row[4] == "stub":
        return row
    if isinstance(error, list):
        error = next((item for item in error if item), None)
    if isinstance(error, dict):
        error = error.get("message") or error.get("value") or error.get("error")
    name = clean(title, 200).replace("\n", " ")
    message = clean(error, 2400)
    if not name and not message:
        return row
    result = FailureRow(row)
    result.detail = {"title": name, "message": message}
    return result


def xml_row(row, case):
    node = case.find("error" if row[2] == "error" else "failure")
    error = (node.get("message") or node.text) if node is not None else None
    return annotate(row, case.get("name"), error)

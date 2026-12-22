# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Private, bounded report excerpts for the local reviewer."""
import base64
import json
import secrets

from scripts import m23s_exports as exports
from tests.report.test_m23s_offline import packed, xml


def excerpt():
    from scripts import m23s_excerpt
    return m23s_excerpt


def test_positive_junit_and_allure_messages_stay_out_of_tuple():
    rows = list(exports.junit(xml()))[0][1]
    assert not hasattr(rows[0], "detail")
    assert rows[1].detail == {"title": "failure", "message": "Timeout customer-secret"}
    assert "Timeout" not in repr(rows[1])
    obj = {"uuid": "u", "historyId": "h", "status": "broken", "start": 0, "stop": 4,
           "name": "Mobile checkout", "statusDetails": {"message": "Missing view", "trace": "do not collect"}}
    row = exports.allure(json.dumps(obj))[1][0][1][0]
    assert row.detail == {"title": "Mobile checkout", "message": "Missing view"}
    assert row == ("h", 0, "error", 4, "unknown")


def test_resilience_browser_exact_attempt_and_plain_message():
    attempts = [{"status": "failed", "retry": 0, "duration": 1, "errors": [{"message": "Expected 2\nReceived 3"}]},
                {"status": "failed", "retry": 1, "duration": 2, "errors": ["second"]}]
    body = {"tests": [{"testId": "internal", "title": "Cart size", "results": attempts}]}
    manifest = {"files": [{"fileId": "x"}], "stats": {"total": 1}}
    raw = base64.b64encode(packed({"report.json": json.dumps(manifest), "x.json": json.dumps(body)}))
    first, retry = exports.browser(raw)[1]
    assert first.detail == {"title": "Cart size", "message": "Expected 2\nReceived 3"}
    assert not hasattr(retry, "detail")


def test_negative_do_not_capture_non_failures_stubs_or_arbitrary_objects():
    m = excerpt()
    for state, tier in (("pass", "live"), ("skip", "live"), ("fail", "stub")):
        row = ("k", 0, state, 4, tier)
        assert m.annotate(row, "title", "message") is row
    row = ("k", 1, "fail", 1, "live")
    assert m.annotate(row, None, {"trace": "secret"}) is row
    assert m.annotate(row, "Title", {"value": "missing"}).detail["message"] == "missing"
    assert m.annotate(row, "Title", None).detail == {"title": "Title", "message": ""}
    assert m.annotate(row, "", {"message": "oops"}).detail == {"title": "", "message": "oops"}


def test_boundary_redact_limit_and_never_follow_links():
    m = excerpt()
    user_path = "/".join(("", "Users", "private", "client"))
    sensitive = secrets.token_hex(8)
    sample = "\x1b[31mAssertionError\x1b[0m\nAuthorization: Bearer alpha\nCookie: b=xyz\n" \
             f"password={sensitive}\nemail test@example.invalid\n{user_path}\n" \
             "https://example.com/path?key=visible\napi_key: abc\n\u202e" + "!" * 9000
    row = m.annotate(("k", 0, "fail", 4, "live"), "X" * 500, sample)
    assert len(row.detail["title"]) == 200 and len(row.detail["message"]) == 2400
    assert row.detail["message"].startswith("AssertionError\n")
    for fragment in ("alpha", "xyz", sensitive, "test@", "private", "visible", "abc", "\u202e", "\x1b"):
        assert fragment not in row.detail["message"]
    assert m.clean(None, 5) == "" and m.clean("  x  ", 10) == "x"
    assert m.clean("hello", 5) == "hello"
    assert m.clean("world!", 5) == "worl…"


def test_negative_redact_display_title_and_handle_unstructured_errors():
    m = excerpt()
    entry = m.annotate(("k", 1, "error", 2, "live"), "Check demo@example.invalid\nitem",
                       [None, {"message": "Missing item", "trace": "unrelated"}])
    assert entry.detail == {"title": "Check [redacted] item", "message": "Missing item"}

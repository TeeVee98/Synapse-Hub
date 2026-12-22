# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Input boundaries for private evidence."""
import base64
import json

import pytest

from scripts import m23s_offline as m
from tests.report.test_m23s_offline import packed, xml


def test_junit_without_case_identity():
    with pytest.raises(ValueError):
        list(m.junit(xml().replace(b'name="failure"', b'name=""')))


@pytest.mark.parametrize("field", ["uuid", "historyId"])
def test_allure_missing_event_or_case(field):
    row = {"uuid": "a", "historyId": "b", "start": 7, "stop": 9, "status": "passed", field: ""}
    with pytest.raises(ValueError):
        m.allure(json.dumps(row).encode())


def test_allure_explicit_retry_is_not_first():
    row = {"uuid": "a", "historyId": "b", "start": 7, "stop": 9, "status": "failed",
           "parameters": [{"name": "Project", "value": "abc"}, {"name": "Retry", "value": "2"}]}
    assert m.allure(json.dumps(row).encode()) == ("a", [(0, [("b", 3, "fail", 2, "unknown")])])


def test_browser_empty_identifier_rejected():
    test = {"testId": "", "results": [{"status": "passed", "duration": 1, "retry": 0}]}
    data = packed({"report.json": json.dumps({"files": [{"fileId": "aa"}], "stats": {"total": 1}}),
                   "aa.json": json.dumps({"tests": [test]})})
    with pytest.raises(ValueError):
        m.browser(base64.b64encode(data))

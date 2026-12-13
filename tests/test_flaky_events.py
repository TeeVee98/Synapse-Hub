# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
import pytest


def metadata(**kw):
    return dict(
        {
            "repo_id": "gh:42",
            "workflow": "suite",
            "run_id": "1",
            "attempt": 1,
            "pr": 1,
            "sha": "a" * 40,
            "env_key": "linux",
            "framework": "pytest",
            "trusted": True,
            "completed": True,
            "started_utc": "2026-12-01T00:00:00Z",
            "completed_utc": "2026-12-01T00:01:00Z",
            "shard": "1",
            "shards": 1,
            "definition": "a" * 64,
        },
        **kw,
    )


def xml(inner="", name="test_pay"):
    return f'<testsuite tests="1"><testcase classname="tests.test_pay" name="{name}">{inner}</testcase></testsuite>'


def parse(tmp_path, content, **kw):
    from tools.lint import flaky_events

    path = tmp_path / "junit.xml"
    path.write_text(content)
    return flaky_events.ingest_junit(path, metadata(**kw))


def test_positive(tmp_path):
    passed = parse(tmp_path, xml())[0]
    failed = parse(tmp_path, xml('<failure type="AssertionError">user@example.org CANARY apiKey=unsafe</failure>'))[0]
    assert passed.outcome == "PASS" and failed.outcome == "FAIL"
    assert passed.test_key == failed.test_key and failed.failure_hash
    assert "CANARY" not in repr(failed) and "example.org" not in repr(failed)
    assert "AssertionError" in failed.safe_excerpt


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "<bad>",
        "<testsuite/>",
        "<!DOCTYPE x><testsuite/>",
        "<testsuite><testcase/></testsuite>",
        xml().replace('tests="1"', 'tests="2"'),
    ],
)
def test_negative_xml(tmp_path, bad):
    with pytest.raises(ValueError):
        parse(tmp_path, bad)


@pytest.mark.parametrize(
    "fields",
    [
        {"attempt": 0},
        {"trusted": "yes"},
        {"run_id": None},
        {"sha": ""},
        {"completed": False},
        {"started_utc": "bad"},
        {"pr": True},
        {"shards": 0},
    ],
)
def test_boundary_meta(tmp_path, fields):
    with pytest.raises(ValueError):
        parse(tmp_path, xml(), **fields)


def test_resilience_identity(tmp_path):
    a = parse(tmp_path, xml("<skipped/>", "case[x]"))[0]
    b = parse(tmp_path, xml("<error/>", "case[y]"))[0]
    assert a.outcome == "SKIP" and b.outcome == "INFRA" and a.test_key != b.test_key
    assert a.test_key != parse(tmp_path, xml(name="case[x]"), repo_id="gh:55")[0].test_key
    assert parse(tmp_path, xml("<flakyFailure/>"))[0].retried


@pytest.mark.parametrize("extra", ["<failure/><skipped/>", "<error/><failure/>"])
def test_negative_conflicting_outcomes(tmp_path, extra):
    with pytest.raises(ValueError):
        parse(tmp_path, xml(extra))


def test_immutable_defaults_and_identity(tmp_path):
    from dataclasses import asdict, FrozenInstanceError
    from tools.lint import flaky_events as events
    import hashlib

    case = parse(tmp_path, xml(), pr=None)[0]
    assert case.pr is None
    defaults = dict(retried=False, lane="main", headless=True, critical=False, freeze=False)
    row = asdict(case)
    for k, v in defaults.items():
        assert row.pop(k) == v
    assert events.RunEvent(**row) == case
    with pytest.raises(FrozenInstanceError):
        case.lane = "lab"
    assert events.fingerprint("\u00e9", "case") == hashlib.sha256(b'["\\u00e9","case"]').hexdigest()


@pytest.mark.parametrize(
    "fields",
    [
        {"started_utc": "2026-12-01 00:00:00Z"},
        {"run_id": "bad id"},
        {"attempt": 2**63},
        {"attempt": True},
        {"shards": 257},
        {"lane": "invalid"},
        {"definition": "x" * 40},
        {"critical": 1},
    ],
)
def test_invalid_wire_format(tmp_path, fields):
    with pytest.raises(ValueError):
        parse(tmp_path, xml(), **fields)


def test_nested_partial_suite(tmp_path):
    bad = '<testsuites tests="1"><testsuite tests="2"><testsuite tests="1"><testcase classname="t" name="x"/></testsuite></testsuite></testsuites>'
    with pytest.raises(ValueError):
        parse(tmp_path, bad)

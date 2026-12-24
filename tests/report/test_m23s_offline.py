# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Offline observation contracts. Fixture results are never pilot evidence."""
import base64
import io
import json
import os
import zipfile

import pytest


def engine():
    from scripts import m23s_offline

    return m23s_offline


def packed(files):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as archive:
        for path, body in files.items():
            archive.writestr(path, body)
    return raw.getvalue()


def xml(total=3):
    return (f'<testsuites><testsuite tests="{total}" failures="1" errors="0" skipped="0">'
            '<testcase classname="client-private" name="customer-secret" time="1.25"/>'
            '<testcase classname="client-private" name="failure" time="0.1">'
            '<failure message="Timeout customer-secret"/></testcase></testsuite></testsuites>').encode()


def report():
    attempts = [{"status": "failed", "duration": 4, "retry": 0, "errors": ["Timeout secret"]},
                {"status": "passed", "duration": 6, "retry": 1}]
    body = {"tests": [{"testId": "customer-secret", "results": attempts}]}
    manifest = {"files": [{"fileId": "aa"}], "stats": {"total": 1}}
    return b"data:application/zip;base64," + base64.b64encode(packed({
        "report.json": json.dumps(manifest), "aa.json": json.dumps(body)}))


def assert_private_windows_acl(path):
    """Read the actual file ACL. Windows mode bits do not reflect access by other users."""
    import ctypes
    import re

    api = ctypes.windll.advapi32
    descriptor = ctypes.create_string_buffer(65536)
    size = ctypes.c_ulong()
    owner_and_dacl = 0x1 | 0x4
    assert api.GetFileSecurityW(str(path), owner_and_dacl, descriptor, len(descriptor), ctypes.byref(size))
    text = ctypes.c_wchar_p()
    assert api.ConvertSecurityDescriptorToStringSecurityDescriptorW(
        descriptor, 1, owner_and_dacl, ctypes.byref(text), None)
    try:
        owner, acl = text.value.removeprefix("O:").split("D:", 1)
        grants = re.findall(r"[(]A;[^()]*;([^;()]+)[)]", acl)
        assert grants and set(grants) <= {owner, "OW", "SY", "BA"}
    finally:
        ctypes.windll.kernel32.LocalFree(text)


def test_positive_count_delta_preserves_parent_rows_and_never_labels_failures(tmp_path):
    m = engine()
    vault = tmp_path / "vault"
    raw = packed({"mac-parallel-1.xml": xml(), "raw.log": "customer-secret"})
    with m.Store(vault) as store:
        store.archive(1, "private-run", "private-revision", 1, 1, "handle", raw)
        store.archive(1, "private-run", "private-revision", 1, 1, "handle", raw)
        assert store.known(["handle", "new"]) == [True, False]
        assert store.db.execute("select declared, observed, delta from batches").fetchall() == [(3, 2, 1)]
        assert store.db.execute("select outcome, duration, attempt from observations order by duration").fetchall() == [
            ("fail", 100, 0), ("pass", 1250, 0)]
        assert store.summary()["unreviewed_failures"] == 1
        assert store.summary()["ready"] is False
    with m.Store(vault) as store:
        assert store.known(["handle"]) == [True]
        store.archive(1, "private-run", "private-revision", 2, 1, "other", raw)
        assert store.db.execute("select count(distinct case_id), count(*) from observations").fetchone() == (2, 4)
    for path in vault.iterdir():
        assert path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1
        if os.name == "nt":
            assert_private_windows_acl(path)
        else:
            assert not (path.stat().st_mode & 0o077)
        for forbidden in (b"customer-secret", b"private-run", b"private-revision", b"client-private"):
            assert forbidden not in path.read_bytes()


def test_positive_retry_recovery_and_source_isolation(tmp_path):
    m = engine()
    with m.Store(tmp_path) as store:
        store.archive(2, "r", "v", 0, 0, "a", packed({"index.html": report()}))
        assert store.db.execute("select outcome, attempt from observations order by attempt").fetchall() == [
            ("fail", 1), ("pass", 2)]
        assert store.summary()["retried"] == 1
        assert store.summary()["unreviewed_failures"] == 1
        assert store.summary()["observations"] == 2
        assert store.identity(1, "abc") != store.identity(2, "abc")
        assert store.identity(2, "abc") == store.identity(2, "abc")


def test_negative_reject_unsafe_xml_invalid_and_partial_archives(tmp_path):
    m = engine()
    with m.Store(tmp_path) as store:
        for raw in (b'<!DOCTYPE foo><foo/>', xml().replace(b'1.25', b'-1'),
                    xml().replace(b'1.25', b'nan'), xml().replace(b'tests="3"', b'tests="1"'),
                    xml().replace(b'failures="1"', b'failures="0"')):
            with pytest.raises(ValueError):
                store.archive(1, "r", "s", 1, 2, "bad", packed({"a.xml": xml(), "b.xml": raw}))
        assert store.known(["bad"]) == [False]
        assert store.summary()["observations"] == 0


def test_boundary_empty_and_missing_documents(tmp_path):
    m = engine()
    with m.Store(tmp_path) as store:
        assert store.summary()["observations"] == 0
        assert store.known([]) == []
        for files in ({}, {"other.txt": "raw"}):
            with pytest.raises(ValueError):
                store.archive(1, "r", "s", 1, 1, "missing", packed(files))
        with pytest.raises(ValueError):
            store.archive(9, "r", "s", 1, 1, "bad", packed({"a.xml": xml()}))
        assert store.summary()["ready"] is False


def test_resilience_local_scan_excludes_links_replays_and_other_paths(tmp_path):
    m = engine()
    root = tmp_path / "approved"
    root.mkdir()
    samples = root / "allure-results"
    samples.mkdir()
    body = {"uuid": "event", "historyId": "private", "status": "failed", "start": 1,
            "stop": 15, "labels": [{"name": "tag", "value": "StubAPI"}]}
    (samples / "case-result.json").write_text(json.dumps(body))
    (samples / "copy-result.json").write_text(json.dumps(body))
    (samples / "invalid-result.json").write_text("null")
    outside = tmp_path / "other.json"
    outside.write_text(json.dumps(dict(body, uuid="external")))
    link = samples / "link-result.json"
    try:
        link.symlink_to(outside)
    except OSError as exc:
        if os.name == "nt" and getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows unprivileged file symlink creation requires Developer Mode or SeCreateSymbolicLinkPrivilege")
        raise
    with m.Store(tmp_path / "db") as store:
        for _ in range(2):
            counts = store.scan({3: root})
            assert counts["invalid"] == 1
            assert counts["excluded"] == 1
        assert store.db.execute("select duration, tier, attempt from observations").fetchall() == [(14, "stub", 0)]
        assert store.summary()["unreviewed_failures"] == 0
        assert store.summary()["observations"] == 1


def test_resilience_local_junit_and_html_are_idempotent(tmp_path):
    m = engine()
    root = tmp_path / "root"
    (root / "reports").mkdir(parents=True)
    (root / "reports/mac-serial.xml").write_bytes(xml(2))
    (root / "playwright-report").mkdir()
    (root / "playwright-report/index.html").write_bytes(report())
    with m.Store(tmp_path / "db") as store:
        for _ in range(2):
            assert store.scan({1: root, 2: root})["invalid"] == 0
        assert store.summary()["observations"] == 4
        assert store.summary()["count_gaps"] == 0

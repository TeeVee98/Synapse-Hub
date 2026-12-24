# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Acceptance contract for versioned QA case identity and parameter privacy."""
from __future__ import annotations

from dataclasses import FrozenInstanceError, asdict
import importlib
import json
from pathlib import Path
from typing import Any

import pytest

_MODULE_PATH = Path(__file__).resolve().parents[2] / "tools" / "orchestration" / "qa_case.py"


def _qa_case() -> Any:
    assert _MODULE_PATH.is_file(), "tools/orchestration/qa_case.py is not implemented yet"
    return importlib.import_module("tools.orchestration.qa_case")


def test_positive_distinct_identities_and_secret_redaction() -> None:
    qc = _qa_case()
    secret = b"test-project-secret-key-001"
    canary_a = "user_token_CANARY_ALPHA_999"
    canary_b = "user_token_CANARY_BETA_888"

    py_a = qc.parse_pytest_node_id(
        project="proj-shop",
        file_path="tests/test_tax.py",
        classname="tests.test_tax.TestTax",
        raw_name=f"test_tax[{canary_a}]",
        secret=secret,
    )
    py_b = qc.parse_pytest_node_id(
        project="proj-shop",
        file_path="tests/test_tax.py",
        classname="tests.test_tax.TestTax",
        raw_name=f"test_tax[{canary_b}]",
        secret=secret,
    )
    assert isinstance(py_a, qc.CaseIdentity)
    assert py_a.incomplete is False
    assert py_a.version == qc.IDENTITY_VERSION == "v1"
    assert py_a.case_id != py_b.case_id
    assert py_a.title == "test_tax"
    assert py_a.param_token.startswith("hmac:")
    assert py_a.param_token != py_b.param_token
    serialized = json.dumps([asdict(py_a), asdict(py_b)])
    assert canary_a not in serialized
    assert canary_b not in serialized

    # Identical labels across different suites remain distinct
    pw_suite_a = qc.parse_playwright_case(
        project="proj-shop",
        file_path="tests/cart.spec.ts",
        suite="chromium > Checkout",
        title="submits order",
        repeat_index=0,
        secret=secret,
    )
    pw_suite_b = qc.parse_playwright_case(
        project="proj-shop",
        file_path="tests/cart.spec.ts",
        suite="chromium > Billing",
        title="submits order",
        repeat_index=0,
        secret=secret,
    )
    assert pw_suite_a.case_id != pw_suite_b.case_id

    # Same case across revisions shares case_id; different envs stay separate in CaseKey
    key_r1_linux = qc.make_case_key(py_a, env="linux-py312", revision="abc1111")
    key_r2_linux = qc.make_case_key(py_a, env="linux-py312", revision="def2222")
    key_r1_win = qc.make_case_key(py_a, env="win-py312", revision="abc1111")
    assert isinstance(key_r1_linux, qc.CaseKey)
    assert key_r1_linux.case_id == key_r2_linux.case_id == py_a.case_id
    assert key_r1_linux != key_r2_linux
    assert key_r1_linux.env != key_r1_win.env
    assert canary_a not in json.dumps(asdict(key_r1_linux))
    with pytest.raises(FrozenInstanceError):
        key_r1_linux.env = "mutated"  # type: ignore[misc]

    # Explicit public parameter ID is preserved without HMAC obscuring
    pub = qc.build_case_identity(
        project="proj-shop",
        engine="pytest",
        path="tests/test_tax.py",
        suite="TestTax",
        title="test_rate",
        raw_param="sensitive-raw-value",
        public_param_id="vat_vn_10",
        secret=secret,
    )
    assert pub.param_token == "id:vat_vn_10"
    assert "sensitive-raw-value" not in json.dumps(asdict(pub))

    # Reviewed aliases map a renamed test back to its original case_id
    renamed = qc.build_case_identity(
        project="proj-shop",
        engine="pytest",
        path="tests/test_billing.py",
        suite="TestBilling",
        title="test_invoice_tax",
        secret=secret,
        aliases={"pytest:tests/test_billing.py::TestBilling::test_invoice_tax": py_a.case_id},
    )
    assert renamed.case_id == py_a.case_id
    assert qc.reject_indistinguishable_duplicates([py_a, py_b, pw_suite_a, pw_suite_b]) == (
        py_a,
        py_b,
        pw_suite_a,
        pw_suite_b,
    )


def test_positive_canonical_helpers() -> None:
    qc = _qa_case()
    assert qc.canonical_rel_path("./tests\\unit\\test_a.py") == "tests/unit/test_a.py"
    pid_explicit = qc.canonical_project_id("/tmp/project", explicit="Shop API")
    assert pid_explicit == "shop-api"
    pid_path_a = qc.canonical_project_id(Path("/workspace/my-repo"))
    pid_path_b = qc.canonical_project_id(Path("/workspace/my-repo"))
    assert pid_path_a == pid_path_b and pid_path_a.startswith("my-repo-")


@pytest.mark.parametrize("bad_path", [None, "", "../escape.py", "tests/../../x.py", "/abs/test_a.py", "C:/abs/test_a.py", "tests/\ta.py", "tests/\x00a.py"])
def test_negative_rejects_invalid_paths(bad_path: Any) -> None:
    qc = _qa_case()
    with pytest.raises(ValueError):
        qc.canonical_rel_path(bad_path)


def test_negative_rejects_invalid_identity_fields_and_duplicates() -> None:
    qc = _qa_case()
    secret = b"secret-neg"
    with pytest.raises(ValueError):
        qc.build_case_identity(project="p", engine="cypress", path="tests/a.py", suite="", title="t", secret=secret)
    with pytest.raises(ValueError):
        qc.build_case_identity(project="", engine="pytest", path="tests/a.py", suite="", title="t", secret=secret)
    with pytest.raises(ValueError):
        qc.build_case_identity(project="p", engine="pytest", path="tests/a.py", suite="", title="t", repeat_index=-1, secret=secret)
    with pytest.raises(ValueError):
        qc.build_case_identity(project="p", engine="pytest", path="tests/a.py", suite="", title="t\nline", secret=secret)
    with pytest.raises(ValueError):
        qc.derive_param_token("raw", secret=secret, public_param_id="bad id with spaces!")
    with pytest.raises(ValueError):
        qc.derive_param_token("raw", secret=secret, public_param_id="../escape")

    dup_a = qc.parse_pytest_node_id(project="p", file_path="tests/test_x.py", classname="S", raw_name="test_one", secret=secret)
    dup_b = qc.parse_pytest_node_id(project="p", file_path="tests/test_x.py", classname="S", raw_name="test_one", secret=secret)
    with pytest.raises(ValueError, match="duplicate"):
        qc.reject_indistinguishable_duplicates([dup_a, dup_b])

    with pytest.raises(ValueError):
        qc.make_case_key(dup_a, env="", revision="rev1")
    with pytest.raises(ValueError):
        qc.make_case_key(dup_a, env="linux", revision="")
    with pytest.raises(ValueError):
        qc.make_case_key(dup_a, env="bad\nenv", revision="rev1")


def test_boundary_long_params_nested_brackets_and_repeat_index() -> None:
    qc = _qa_case()
    secret = b"secret-boundary"
    with pytest.raises(ValueError):
        qc.split_test_name("   ")
    assert qc.split_test_name("test_fn[a[1]]") == ("test_fn", "a[1]")
    assert qc.split_test_name("test_fn[]") == ("test_fn", "")
    assert qc.split_test_name("test_plain") == ("test_plain", None)

    prefix = "p" * 200
    long_a = prefix + "_SECRET_TAIL_ONE_" + ("x" * 60)
    long_b = prefix + "_SECRET_TAIL_TWO_" + ("y" * 60)
    id_a = qc.parse_pytest_node_id(project="p", file_path="tests/test_l.py", classname="", raw_name=f"test_long[{long_a}]", secret=secret)
    id_b = qc.parse_pytest_node_id(project="p", file_path="tests/test_l.py", classname="", raw_name=f"test_long[{long_b}]", secret=secret)
    assert id_a.case_id != id_b.case_id
    assert prefix[:50] not in id_a.canonical_label

    # Empty brackets vs no parameter are distinct
    no_param = qc.parse_pytest_node_id(project="p", file_path="tests/test_l.py", classname="", raw_name="test_edge", secret=secret)
    empty_param = qc.parse_pytest_node_id(project="p", file_path="tests/test_l.py", classname="", raw_name="test_edge[]", secret=secret)
    assert no_param.case_id != empty_param.case_id
    assert no_param.param_token == ""
    assert empty_param.param_token.startswith("hmac:")

    # Repeat index distinguishes repeated executions
    rep_0 = qc.parse_playwright_case(project="p", file_path="tests/a.spec.ts", suite="s", title="t", repeat_index=0, secret=secret)
    rep_1 = qc.parse_playwright_case(project="p", file_path="tests/a.spec.ts", suite="s", title="t", repeat_index=1, secret=secret)
    assert rep_0.case_id != rep_1.case_id

    # Long title truncated for display label while full title stays hashed
    long_title_1 = "test_" + ("a" * 220) + "_1"
    long_title_2 = "test_" + ("a" * 220) + "_2"
    lt_1 = qc.build_case_identity(project="p", engine="pytest", path="tests/test_t.py", suite="", title=long_title_1, secret=secret)
    lt_2 = qc.build_case_identity(project="p", engine="pytest", path="tests/test_t.py", suite="", title=long_title_2, secret=secret)
    assert len(lt_1.title) == 180
    assert lt_1.case_id != lt_2.case_id

    # Frozen dataclasses cannot be mutated
    with pytest.raises(FrozenInstanceError):
        lt_1.title = "mutated"  # type: ignore[misc]


def test_resilience_deterministic_replay_and_read_only_secret(tmp_path: Path) -> None:
    qc = _qa_case()
    # Read-only secret lookup (default create=False) creates zero files under .synapse
    ro_a = qc.project_secret(tmp_path)
    ro_b = qc.project_secret(tmp_path, create=False)
    assert ro_a == ro_b and len(ro_a) >= 16
    assert not (tmp_path / ".synapse").exists()

    # Creating secret persists it and reuses across create=True and create=False
    created = qc.project_secret(tmp_path, create=True)
    key_file = tmp_path / ".synapse/runtime/qa/.identity.key"
    assert key_file.is_file()
    assert qc.project_secret(tmp_path, create=True) == created
    assert qc.project_secret(tmp_path, create=False) == created

    # Different secrets isolate raw parameter tokens
    tok_1 = qc.derive_param_token("canary", secret=b"key-one")
    tok_2 = qc.derive_param_token("canary", secret=b"key-two")
    assert tok_1 != tok_2
    assert qc.derive_param_token("canary", secret=b"key-one") == tok_1
    assert qc.derive_param_token(None, secret=b"key-one") == ""

    # Corrupted key file is rejected cleanly instead of silently rotating
    key_file.write_bytes(b"short")
    with pytest.raises(ValueError, match="identity key"):
        project_secret_call = qc.project_secret(tmp_path, create=False)
        assert project_secret_call is None
    key_file.unlink()
    key_file.mkdir()
    with pytest.raises(ValueError, match="identity key"):
        qc.project_secret(tmp_path, create=False)


def test_w5_01_private_view_projection_and_non_string_path_guards() -> None:
    """W5-01 (RC-007, RC-023): Kill qa_case surviving mutants on frozen DTOs, suite dot splitting, projection, and path type."""
    qc = _qa_case()
    secret = b"w5-01-display-secret-key"

    # PrivateCaseView is frozen and defaults sanitized=False
    view = qc.PrivateCaseView(revision="rev1", schema_id="v1", accepted=True)
    assert view.sanitized is False
    with pytest.raises(FrozenInstanceError):
        view.accepted = False  # type: ignore[misc]

    # CaseIdentity defaults incomplete=False
    ident = qc.build_case_identity(
        project="proj", engine="pytest", path="tests/test_a.py", suite="Suite", title="test_ok", secret=secret,
    )
    assert ident.incomplete is False

    # sanitize_display_name splits dots only for kind='suite' without spaces
    suite_redacted = qc.sanitize_display_name("pkg.CUST_ALPHA.Suite", secret=secret, kind="suite")
    assert suite_redacted.startswith("pkg.suite_") and suite_redacted.endswith(".Suite")
    assert "CUST_ALPHA" not in suite_redacted
    case_dotted = qc.sanitize_display_name("pkg.CUST_ALPHA.test_fn", secret=secret, kind="case")
    assert case_dotted.startswith("case_") and "." not in case_dotted
    suite_spaced = qc.sanitize_display_name("pkg.CUST_ALPHA suite", secret=secret, kind="suite")
    assert suite_spaced.startswith("suite_") and "." not in suite_spaced
    assert qc.sanitize_display_name("plain.title", secret=secret, kind="case") == "plain.title"

    # sanitize_report_projection retains non-empty case/attempt names and suites while redacting private tokens
    raw_report = {
        "results": [
            {
                "cases": [{"name": "test_public_case"}, {"name": "test_CUST_SECRET"}],
                "attempts": [
                    {"name": "test_public_attempt", "suite": "tests.public_suite"},
                    {"name": "test_CUST_SECRET", "suite": "tests.CUST_SECRET.Suite"},
                ],
            }
        ]
    }
    proj = qc.sanitize_report_projection(raw_report, secret=secret)
    row = proj["results"][0]
    assert row["cases"][0]["name"] == "test_public_case"
    assert row["cases"][1]["name"].startswith("case_")
    assert row["attempts"][0]["name"] == "test_public_attempt"
    assert row["attempts"][0]["suite"] == "tests.public_suite"
    assert row["attempts"][1]["name"].startswith("case_")
    assert row["attempts"][1]["suite"].startswith("tests.suite_")
    assert "CUST_SECRET" not in json.dumps(proj)

    # Non-string path rejected cleanly
    with pytest.raises(ValueError, match="relative"):
        qc.canonical_rel_path(12345)  # type: ignore[arg-type]

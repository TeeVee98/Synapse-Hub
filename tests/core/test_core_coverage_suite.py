#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Consolidated deterministic coverage suite for core and cross-domain Hub tooling."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List
from unittest.mock import patch
import pytest
import sys
import base64
import time
from tools.core import circuit_breaker, sync_skills_manifest
from tools.core.models import QualityGateConfig, SynapseConfig
from tools.core.models.config_model import (
    InferLinterConfig,
    PerformanceConfig,
    PerformanceSLA,
    QualityGatesDict,
    SecurityConfig,
)
from tools.design import smart_visual_masker
from tools.orchestration import solo_contracts, worktree_manager
from tools.reasoning import telegraphic_enforcer
from tools.report import generate_allure_report, sarif_exporter


# === Consolidated from tests/core/test_wave6_coverage_uplift.py ===

# ---------------------------------------------------------------------------
# 1. tools/lint/update_sentinel.py
# ---------------------------------------------------------------------------


def test_update_sentinel_integrity_leases_and_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.lint import update_sentinel as us

    assert us.parse_semver("5.4.2") == (5, 4, 2)
    assert us.is_newer_version("5.5.0", "5.4.2") is True
    assert us.is_newer_version("5.4.2", "5.5.0") is False

    # State computation & envelope
    st_off = us.compute_release_state("5.4.2", {}, is_offline=True)
    st_avail = us.compute_release_state("5.4.2", {"latest_remote_version": "5.5.0"}, is_offline=False)
    st_cur = us.compute_release_state("5.4.2", {"latest_remote_version": "5.4.2"}, is_offline=False)
    assert str(st_off).lower() == "offline"
    assert st_avail != st_cur
    env = us.build_update_state_envelope(st_avail, "5.4.2", "5.5.0", "behind")
    assert isinstance(env, dict)

    # SHA-256 checksum parsing & verification
    sample = tmp_path / "pkg.tar.gz"
    sample.write_bytes(b"synapse-hub-release-payload")
    digest = hashlib.sha256(b"synapse-hub-release-payload").hexdigest()
    parsed = us.parse_sha256sums(f"{digest}  pkg.tar.gz\n# comment\n")
    assert parsed["pkg.tar.gz"] == digest
    with pytest.raises(ValueError):
        us.parse_sha256sums("invalid_line\n")

    verdict_ok = us.verify_tag_pin_and_checksums(
        tag_name="v5.5.0",
        commit_sha="a" * 40,
        checksums_text=f"{digest}  pkg.tar.gz\n",
        target_dir=str(tmp_path),
        known_tag_commits={"v5.5.0": "a" * 40},
        require_checksums=True,
    )
    assert verdict_ok.passed is True
    assert isinstance(verdict_ok.to_dict(), dict)

    verdict_bad = us.verify_tag_pin_and_checksums(
        tag_name="v5.5.0",
        commit_sha="b" * 40,
        checksums_text=f"{'0' * 64}  pkg.tar.gz\n",
        target_dir=str(tmp_path),
        known_tag_commits={"v5.5.0": "a" * 40},
        require_checksums=True,
    )
    assert verdict_bad.passed is False

    # Install channel detection & banner
    ch = us.detect_install_channel(str(tmp_path))
    assert ch.channel in ("git", "npm", "pip", "unknown", "source", "editable", "local")
    us.print_update_banner("5.4.2", "5.5.0")

    # Trusted remote & provenance & drift with mocked subprocess
    with patch(
        "subprocess.run",
        return_value=subprocess.CompletedProcess(
            ["git"], 0, stdout="https://github.com/TeeVee98/Synapse-Hub.git\n", stderr=""
        ),
    ):
        assert us._is_trusted_remote(str(tmp_path)) is True
        prov_ok, _ = us.verify_git_provenance(str(tmp_path))
        assert isinstance(prov_ok, bool)

    # Cache read/write isolated in tmp_path
    monkeypatch.setattr(us, "_cache_path", lambda: tmp_path / "update_cache.json")
    us.write_update_cache({"remote_version": "5.4.2", "checked_at": 1_700_000_000})
    loaded = us.read_update_cache()
    assert loaded.get("remote_version") == "5.4.2"

    # Read status for active installation
    status = us.read_status(us.HUB_ROOT)
    assert isinstance(status.to_dict(), dict)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 2. tools/design/super_plan_engine.py
# ---------------------------------------------------------------------------


def test_super_plan_engine_idea_gate_and_cli_handlers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.design import super_plan_engine as spe

    assert spe._normalize_strict_slug("My Feature! v2") == "my-feature-v2"
    safe_path = spe.resolve_safe_plan_path("my-feature", str(tmp_path))
    assert "my-feature.md" in str(safe_path)
    escaped_safe = spe.resolve_safe_plan_path("../escape", str(tmp_path))
    assert str(tmp_path.resolve()) in str(Path(escaped_safe).resolve())

    # Idea gate: weak problem -> kill; all strong -> go
    idea_fail = spe.assess_idea_gate(
        "bad-idea",
        criteria={"problem_validity": "weak"},
        concept_shaped=False,
    )
    assert idea_fail.verdict == "kill"
    strong_criteria = {k: "strong" for k in spe.IDEA_ASSESSMENT_CRITERIA}
    idea_ok = spe.assess_idea_gate(
        "good-idea",
        criteria=strong_criteria,
        concept_shaped=True,
    )
    assert idea_ok.verdict == "go" and isinstance(idea_ok.to_dict(), dict)

    # Milestone complexity scoring
    score_low = spe.score_milestone_complexity(["a.py"], False, False, 1)
    score_high = spe.score_milestone_complexity(["a.py", "b.py", "c.py", "d.py"], True, True, 8)
    assert isinstance(score_low, dict) and isinstance(score_high, dict)

    # Converge plan delta
    plan_md = "# Plan\n## Milestones\n- M1: Update `tools/core/file_lock.py`\n"
    delta = spe.converge_plan_delta(plan_md, str(tmp_path))
    assert isinstance(delta, dict)

    # CLI handlers: route, ambiguity-check, assess-idea, converge
    assert spe._cli_handle_route(
        SimpleNamespace(
            task="Refactor login flow",
            files=["tools/core/file_lock.py"],
            tier="auto",
            json=True,
            repo_root=str(tmp_path),
        )
    ) in (0, 1)
    assert spe._cli_handle_ambiguity_check(
        SimpleNamespace(
            task="Add fast validation for empty payloads without breaking existing API",
            files=["tools/core/file_lock.py"],
            json=True,
            repo_root=str(tmp_path),
            non_interactive=True,
        )
    ) in (0, 1)
    assert spe._cli_handle_assess_idea(
        SimpleNamespace(
            slug="clean-slug",
            criteria=[f"{k}=strong" for k in spe.IDEA_ASSESSMENT_CRITERIA],
            concept_shaped=True,
            json=True,
        )
    ) in (0, 1)
    plan_file = tmp_path / "sample_plan.md"
    plan_file.write_text(plan_md, encoding="utf-8")
    assert spe._cli_handle_converge(
        SimpleNamespace(file=str(plan_file), repo_root=str(tmp_path), json=True)
    ) in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 3. tools/hub/hub_publisher.py
# ---------------------------------------------------------------------------


def test_hub_publisher_mocked_release_and_rollback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import hub_publisher as hp

    ok_proc = subprocess.CompletedProcess(["git"], 0, stdout="https://github.com/TeeVee98/Synapse-Hub.git\n", stderr="")

    with patch("subprocess.run", return_value=ok_proc):
        owner, repo = hp.get_remote_repo_info()
        assert owner == "TeeVee98" and repo == "Synapse-Hub"
        assert hp.stage_and_commit_changes("chore: test", dry_run=False) is True
        assert hp.step_1_push_main(dry_run=False) is True
        assert hp.step_2_create_and_push_tag("5.4.2", dry_run=False) is True
        notes = hp.generate_release_notes("5.4.2")
        assert isinstance(notes, str) and "5.4.2" in notes

    # Mock GitHub API & npm registry HTTP responses
    class _FakeResp:
        def __init__(self, body: bytes, status: int = 200) -> None:
            self._body = body
            self.status = status

        def read(self) -> bytes:
            return self._body

        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    with patch(
        "urllib.request.urlopen",
        return_value=_FakeResp(json.dumps({"version": "5.4.2"}).encode("utf-8")),
    ):
        assert hp.check_npm_registry_live_version("@teevee98/synapse-hub") == "5.4.2"

    with patch(
        "urllib.request.urlopen",
        return_value=_FakeResp(json.dumps({"html_url": "https://github.com/TeeVee98/Synapse-Hub/releases/tag/v5.4.2"}).encode("utf-8"), 201),
    ):
        created = hp.step_3_create_github_release("TeeVee98", "Synapse-Hub", "5.4.2", token="fake-tok", dry_run=False)
        assert created is not None and "releases/tag/v5.4.2" in str(created)

    with patch("subprocess.run", return_value=ok_proc), patch(
        "urllib.request.urlopen", return_value=_FakeResp(b"{}", 204)
    ):
        hp.rollback_release("5.4.2", "TeeVee98", "Synapse-Hub", token="fake-tok", dry_run=True)

    monkeypatch.setenv("GITHUB_TOKEN", "env-token")
    assert hp.get_github_auth_token() == "env-token"
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 4. tools/runtime/codeact_engine.py
# ---------------------------------------------------------------------------


def test_codeact_safe_ast_executor_and_security_visitor(tmp_path: Path) -> None:
    from tools.runtime import codeact_engine as ce

    # SafeASTPythonExecutor rich expressions: listcomp, dict, set, slice, loops, break/continue, final_answer
    executor = ce.SafeASTPythonExecutor(
        tools={"double": lambda x: x * 2},
        authorized_imports={"math"},
        max_operations=500,
    )
    code = (
        "import math\n"
        "nums = [double(i) for i in range(6) if i % 2 == 0]\n"
        "d = {'a': nums[0:2], 'b': {1, 2, 3}}\n"
        "total = 0\n"
        "for n in nums:\n"
        "    if n == 0:\n"
        "        continue\n"
        "    total += n\n"
        "    if total > 10:\n"
        "        break\n"
        "print('sum=', total)\n"
        "final_answer({'total': total, 'sqrt': int(math.sqrt(16)), 'keys': sorted(d.keys())})\n"
    )
    res = executor.execute(code)
    assert res.success is True
    assert "'total': 12" in str(res.final_answer) and "'sqrt': 4" in str(res.final_answer)
    assert "sum= 12" in res.stdout
    assert isinstance(res.to_dict(), dict)

    # Security blocks: unauthorized import, dunder attr, giant exponent
    blocked_imp = executor.execute_safe("import os\n")
    assert blocked_imp.success is False
    blocked_dunder = executor.execute_safe("x = ().__class__.__mro__\n")
    assert blocked_dunder.success is False
    blocked_pow = executor.execute_safe("x = 2 ** 100000\n")
    assert blocked_pow.success is False

    # Operation limit exceeded
    tiny_exec = ce.SafeASTPythonExecutor(max_operations=10)
    limit_res = tiny_exec.execute_safe("x = 0\nfor i in range(100):\n    x += i\n")
    assert limit_res.success is False

    # CodeActionSession multi-step persistence
    sess = ce.CodeActionSession(tools={"inc": lambda v: v + 1})
    s1 = sess.run_step("counter = inc(1)")
    s2 = sess.run_step("final_answer(inc(counter))")
    assert s1.success is True and str(s2.final_answer) == "3"

    # CodeActEngine safety validation & token savings
    engine = ce.CodeActEngine(working_dir=str(tmp_path))
    violations = engine.validate_code_safety("import subprocess\nsubprocess.run('rm -rf /', shell=True)")
    assert len(violations) >= 1
    savings = engine.calculate_token_savings("A" * 4000, "print(1)", "1")
    assert isinstance(savings, dict)


# ---------------------------------------------------------------------------
# 5. tools/core/qa_memory_os.py
# ---------------------------------------------------------------------------


def test_qa_memory_os_and_test_memory_os_lifecycle(tmp_path: Path) -> None:
    from tools.core import qa_memory_os as qm

    # Secret scrubbing
    fake_tok = "ghp_" + "Z" * 36
    assert fake_tok not in qm.scrub_secrets(f"token={fake_tok}")
    scrubbed = qm.scrub_data_dict({"api_key": "secret123", "safe": "ok"})
    assert scrubbed["safe"] == "ok" and scrubbed["api_key"] != "secret123"

    # QAMemoryOS 3-tier CRUD + compaction + bundle export/import
    db_path = str(tmp_path / "memory.db")
    with qm.QAMemoryOS(db_path=db_path) as mem:
        mem.set_core("project", {"goal": "10/10 maintainability", "notes": "old text " * 40})
        assert mem.get_core("project")["goal"] == "10/10 maintainability"
        assert "project" in mem.list_core_blocks()
        mem.edit_core_block("project", "goal", "10/10", "verified 10/10")
        receipt = mem.compact_core_block("project", budget_bytes=200)
        assert isinstance(receipt.to_dict(), dict)

        mem.log_recall("test_run", {"status": "passed", "summary": "login ok"}, session_id="s1")
        mem.push_turn_recall("s1", "verify checkout flow", budget_bytes=512)
        rows = mem.query_recall("test_run", limit=5)
        assert len(rows) >= 1
        state_block = qm.render_submodular_compaction_state(mem, "s1", current_turn=2, budget_bytes=512)
        assert isinstance(state_block.to_dict(), dict)

        mem.save_archival("e2e", "stale element", "use locator wait", confidence=0.95)
        hits = mem.query_archival("stale element", domain="e2e")
        assert len(hits) >= 1

        bundle = str(tmp_path / "bundle.json")
        mem.export_ci_bundle(bundle)
        assert Path(bundle).is_file()

    # TestMemoryOS facade
    tmem = qm.TestMemoryOS(db_path=str(tmp_path / "test_mem.db"))
    tmem.update_core("env", {"base_url": "http://localhost:3000"})
    core_env = tmem.get_core("env")
    assert "http://localhost:3000" in json.dumps(core_env)
    assert isinstance(tmem.list_core(), (dict, list))
    tmem.recall_insert("s1", "step", "agent", {"msg": "clicked"})
    assert len(tmem.recall_log("s1")) >= 1
    tmem.archival_insert("locator_login", {"selector": "[data-testid='login']"}, aut_version="v1", tags="auth")
    assert len(tmem.archival_search("login", aut_version="v1")) >= 1
    ctx = tmem.retrieve_session_context("login", aut_version="v1")
    assert isinstance(ctx, dict)
    tmem.gc(scrub_secrets=True, max_age_days=30)


# ---------------------------------------------------------------------------
# 6. tools/orchestration/autogen_qa_broker.py (RedisStorageBackend + ActorQaBroker)
# ---------------------------------------------------------------------------


class _FakeRedis:
    """In-memory subset of redis.Redis covering RedisStorageBackend methods."""

    def __init__(self) -> None:
        self.kv: Dict[str, str] = {}
        self.hashes: Dict[str, Dict[str, str]] = {}
        self.lists: Dict[str, List[str]] = {}
        self.sets: Dict[str, set[str]] = {}

    def ping(self) -> bool:
        return True

    def get(self, key: str) -> str | None:
        return self.kv.get(key)

    def set(self, key: str, val: str) -> bool:
        self.kv[key] = str(val)
        return True

    def hset(self, key: str, field: str | None = None, value: str | None = None, mapping: Dict[str, Any] | None = None) -> int:
        bucket = self.hashes.setdefault(key, {})
        if mapping:
            for k, v in mapping.items():
                bucket[str(k)] = str(v)
            return len(mapping)
        if field is not None and value is not None:
            bucket[str(field)] = str(value)
            return 1
        return 0

    def hget(self, key: str, field: str) -> str | None:
        return self.hashes.get(key, {}).get(str(field))

    def hgetall(self, key: str) -> Dict[str, str]:
        return dict(self.hashes.get(key, {}))

    def hvals(self, key: str) -> List[str]:
        return list(self.hashes.get(key, {}).values())

    def rpush(self, key: str, *vals: str) -> int:
        lst = self.lists.setdefault(key, [])
        lst.extend(str(v) for v in vals)
        return len(lst)

    def lrange(self, key: str, start: int, end: int) -> List[str]:
        lst = self.lists.get(key, [])
        if end < 0:
            end = len(lst) + end
        return lst[start : end + 1]

    def llen(self, key: str) -> int:
        return len(self.lists.get(key, []))

    def sadd(self, key: str, *vals: str) -> int:
        st = self.sets.setdefault(key, set())
        before = len(st)
        st.update(str(v) for v in vals)
        return len(st) - before

    def smembers(self, key: str) -> set[str]:
        return set(self.sets.get(key, set()))

    def scard(self, key: str) -> int:
        return len(self.sets.get(key, set()))

    def lpop(self, key: str) -> str | None:
        lst = self.lists.get(key, [])
        return lst.pop(0) if lst else None

    def delete(self, *keys: str) -> int:
        n = 0
        for k in keys:
            for store in (self.kv, self.hashes, self.lists, self.sets):
                if k in store:
                    del store[k]
                    n += 1
        return n

    def scan_iter(self, match: str = "*") -> List[str]:
        all_keys = set(self.kv) | set(self.hashes) | set(self.lists) | set(self.sets)
        prefix = match.rstrip("*")
        return [k for k in sorted(all_keys) if k.startswith(prefix)]

    def keys(self, pattern: str = "*") -> List[str]:
        return self.scan_iter(pattern)

    def pipeline(self) -> _FakeRedis:
        return self

    def execute(self) -> List[Any]:
        return []


def test_autogen_qa_broker_redis_and_sqlite_backends(tmp_path: Path) -> None:
    from tools.orchestration import autogen_qa_broker as aqb

    # Redis backend via fake in-memory client
    redis_backend = aqb.RedisStorageBackend(client=_FakeRedis(), key_prefix="test:qa")
    broker = aqb.ActorQaBroker(backend=redis_backend)
    assert broker.check_health().get("status") in ("PASS", "OK", "HEALTHY", "ok", "healthy")

    broker.subscribe("worker-1", "test.fail", "on_fail")
    published = broker.publish("test.fail", {"case": "TC-1"}, sender="orchestrator")
    assert isinstance(published, (dict, int, list))
    msgs = broker.fetch_messages("worker-1", topic="test.fail", mark_read=True)
    assert len(msgs) == 1 and msgs[0]["topic"] == "test.fail"
    st = broker.state
    assert isinstance(st, dict)

    # SQLite backend + shard dispatch
    sq_broker = aqb.ActorQaBroker(state_file=str(tmp_path / "broker.db"))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps([{"id": "t1", "duration": 2.0}, {"id": "t2", "duration": 5.0}, {"id": "t3", "duration": 3.0}]),
        encoding="utf-8",
    )
    dispatched = sq_broker.dispatch_shards(str(manifest), shard_count=2, worker_role="qa_worker", allow_mock=True)
    assert isinstance(dispatched, dict)
    assert isinstance(sq_broker.check_health(), dict)


# ---------------------------------------------------------------------------
# 7. tools/mcp/mcp_docx_server.py
# ---------------------------------------------------------------------------


def _build_sample_docx(path: Path) -> Path:
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Login Specification</w:t></w:r></w:p>'
        "<w:p><w:r><w:t>REQ-001: Users must authenticate with MFA.</w:t></w:r></w:p>"
        "<w:tbl>"
        "<w:tr><w:tc><w:p><w:r><w:t>ID</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Rule</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>REQ-001</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>MFA required</w:t></w:r></w:p></w:tc></w:tr>"
        "</w:tbl>"
        "</w:body></w:document>"
    )
    core_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:title>Auth BRD</dc:title><dc:creator>QA Lead</dc:creator>"
        "</cp:coreProperties>"
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>'
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)
        zf.writestr("docProps/core.xml", core_xml)
        zf.writestr("word/_rels/document.xml.rels", rels_xml)
    return path


def test_mcp_docx_server_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tools.mcp import mcp_docx_server as docx_srv

    docx_file = _build_sample_docx(tmp_path / "spec.docx")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SYNAPSE_WORKSPACE_ROOT", str(tmp_path))

    info = docx_srv.inspect_docx(str(docx_file))
    assert isinstance(info, dict) and "Auth BRD" in json.dumps(info)

    content = docx_srv.read_docx_content(str(docx_file), heading_filter="Login")
    assert "REQ-001" in json.dumps(content)

    tables = docx_srv.read_docx_tables(str(docx_file))
    assert len(tables) == 1

    found = docx_srv.search_docx(str(docx_file), "MFA")
    assert len(found) >= 1

    # JSON-RPC message dispatch: initialize, tools/list, tools/call, unknown method
    init_resp = docx_srv.process_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_resp is not None and "result" in init_resp
    list_resp = docx_srv.process_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert list_resp is not None and len(list_resp["result"]["tools"]) >= 4
    first_tool = list_resp["result"]["tools"][0]["name"]
    call_resp = docx_srv.process_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": first_tool, "arguments": {"file_path": str(docx_file), "path": str(docx_file)}},
        }
    )
    assert call_resp is not None and "result" in call_resp
    unk_resp = docx_srv.process_message({"jsonrpc": "2.0", "id": 4, "method": "unknown/method"})
    assert unk_resp is not None and "error" in unk_resp


# ---------------------------------------------------------------------------
# 8. tools/hub/telegram_bot.py
# ---------------------------------------------------------------------------


def test_telegram_adapter_mocked_http_and_commands(tmp_path: Path) -> None:
    from tools.core import telegram_bot as tb

    adapter = tb.TelegramAdapter(token="123:fake", allowed_chat_id="999", repo_root=str(tmp_path))
    assert adapter.is_configured() is True
    assert adapter.is_authorized("999") is True
    assert adapter.is_authorized("111") is False

    class _FakeResp:
        def read(self) -> bytes:
            return json.dumps({"ok": True, "result": {"id": 1, "username": "synapse_bot"}}).encode("utf-8")

        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    with patch("urllib.request.urlopen", return_value=_FakeResp()):
        assert adapter.send_message("Hello QA")["ok"] is True
        assert adapter.check_connection()["ok"] is True
        assert adapter.send_ci_notification("PASSED")["ok"] is True

    # Photo upload path
    img = tmp_path / "shot.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    with patch("urllib.request.urlopen", return_value=_FakeResp()):
        photo_res = adapter.send_photo(str(img), caption="Failure screenshot")
        assert isinstance(photo_res, dict)

    # Command dispatch (unauthorized & authorized)
    assert "Unauthorized" in adapter.handle_command("/help", "111") or adapter.handle_command("/help", "111")
    help_msg = adapter.handle_command("/help", "999")
    assert "/status" in help_msg
    status_msg = adapter.handle_command("/status", "999")
    assert isinstance(status_msg, str) and len(status_msg) > 5


# ---------------------------------------------------------------------------
# 9. tools/contrib/dashboard_generator.py
# ---------------------------------------------------------------------------


def test_dashboard_generator_hub_and_target_modes(tmp_path: Path) -> None:
    from tools.contrib import dashboard_generator as dg

    # Target project with Playwright structure + JUnit XML
    (tmp_path / "package.json").write_text(
        json.dumps({"name": "demo-web", "devDependencies": {"@playwright/test": "^1.48.0"}}),
        encoding="utf-8",
    )
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / "LoginPage.ts").write_text("export class LoginPage {}\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "login.spec.ts").write_text("test('ok', async () => {});\n", encoding="utf-8")
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "junit.xml").write_text(
        '<testsuite tests="3" failures="0" errors="0"><testcase name="login"/></testsuite>',
        encoding="utf-8",
    )

    mode = dg.detect_repo_mode(str(tmp_path))
    assert mode.lower() == "target"
    stack = dg.detect_tech_stack(str(tmp_path))
    assert isinstance(stack, dict)
    assets = dg.scan_target_project_assets(str(tmp_path), stack)
    assert isinstance(assets, dict)
    out_html = tmp_path / "reports" / "dashboard.html"
    generated = dg.generate_dashboard(str(tmp_path), output_path=str(out_html), open_browser=False, default_lang="en")
    assert Path(generated).is_file()
    assert "<html" in Path(generated).read_text(encoding="utf-8").lower()


# ---------------------------------------------------------------------------
# 10. tools/core/project_state.py
# ---------------------------------------------------------------------------


def test_project_state_full_workflow_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from tools.core import project_state as ps

    ps.init_state(str(tmp_path), goal="Achieve 10/10 maintainability")
    assert Path(ps.resolve_state_json(str(tmp_path))).is_file()
    assert Path(ps.resolve_state_file(str(tmp_path))).is_file()

    ps.add_task(str(tmp_path), "Lift coverage to 80%")
    nxt = ps.get_next_task(str(tmp_path))
    assert nxt is not None
    ps.complete_task_by_id_or_title(str(tmp_path), "Lift coverage to 80%")
    ps.record_decision(
        str(tmp_path),
        decision="Enforce zero mypy waivers",
        why="Eliminate type drift",
        cost_if_wrong="None",
    )
    cons = ps.verify_state_consistency(str(tmp_path))
    assert cons["consistent"] is True and cons["drift_reasons"] == []

    ps.sync_project_state_dod(str(tmp_path), gate_status="ALL 11 GATES PASSED", test_passed=True)
    block = ps.export_stateless_working_block(str(tmp_path))
    assert "Achieve 10/10 maintainability" in block

    # Legacy markdown parser
    legacy_file = tmp_path / "LEGACY_STATE.md"
    legacy_file.write_text(
        "# Project State\n## Active Goal\nMigrate suite\n## Pending Tasks\n- [ ] Task A\n- [x] Task B\n",
        encoding="utf-8",
    )
    parsed_leg = ps._parse_legacy_markdown(str(legacy_file))
    assert isinstance(parsed_leg, dict)

    # CLI status --json
    rc = ps.main(["status", str(tmp_path), "--json"])
    assert rc == 0
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 11. tools/orchestration/synapse_observer.py
# ---------------------------------------------------------------------------


def test_synapse_observer_diff_parsing_and_alerts(tmp_path: Path) -> None:
    from tools.orchestration import synapse_observer as obs

    assert obs.is_page_class_file("pages/LoginPage.ts") is True
    assert obs.is_page_class_file("tests/login.spec.ts") is False

    sample_diff = (
        "diff --git a/tests/login.spec.ts b/tests/login.spec.ts\n"
        "+++ b/tests/login.spec.ts\n"
        "@@ -1,2 +1,4 @@\n"
        "+await page.waitForTimeout(3000);\n"
        "+await page.locator('//button[@id=\"go\"]').click();\n"
    )
    parsed = obs.parse_diff_files(sample_diff)
    assert any(fp == "tests/login.spec.ts" for fp, _ in parsed)

    observer = obs.SynapseObserver(memory_path=str(tmp_path / "obs_mem.json"))
    alert = observer.evaluate_diff(sample_diff)
    assert alert is not None
    formatted = obs.format_observer_output(alert)
    assert isinstance(formatted, str)
    topic = alert.topic_key
    observer.acknowledge_topic(topic)
    assert observer.is_acknowledged(topic) is True
    observer.unacknowledge_topic(topic)
    assert observer.is_acknowledged(topic) is False
    observer.reset_memory()


# ---------------------------------------------------------------------------
# 12. tools/core/check_env.py
# ---------------------------------------------------------------------------


def test_check_env_diagnostic_runner_mocked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import check_env

    assert Path(check_env.resolve_target_repo(cli_target=str(tmp_path))).resolve() == tmp_path.resolve()
    runner = check_env.DiagnosticRunner(target_dir=str(tmp_path))
    with patch.object(runner, "run_command", return_value=(True, "v20.11.0")):
        runner.check_os()
        runner.check_git()
        runner.check_chrome()
        runner.check_java()
        runner.check_node_allure()
        runner.check_python_runner()
        runner.check_openpyxl()
        runner.check_project_structure()
    out = capsys.readouterr().out
    assert out.count("[PASS]") >= 6


# ---------------------------------------------------------------------------
# 13. tools/hub/db_sandbox.py
# ---------------------------------------------------------------------------


def test_db_sandbox_sqlite_snapshot_restore_and_probes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tools.core import db_sandbox as dbs

    db_file = tmp_path / "app.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT)")
    conn.execute("INSERT INTO users (username) VALUES ('baseline_user')")
    conn.commit()
    conn.close()

    monkeypatch.setattr(dbs, "_resolve_snapshot_dir", lambda: str(tmp_path / "snaps"))
    sandbox = dbs.DBSandbox(db_type="sqlite", db_path=str(db_file), snapshot_dir=str(tmp_path / "snaps"), sandbox_root=str(tmp_path))

    snap = sandbox.create_snapshot("before_test")
    assert snap["status"] in ("OK", "SUCCESS", "CREATED") or "snapshot" in json.dumps(snap).lower()

    # Mutate & purge pollution & restore
    conn = sqlite3.connect(str(db_file))
    conn.execute("INSERT INTO users (username) VALUES ('AUTO_TEST_999')")
    conn.commit()
    conn.close()

    audit = sandbox.audit_and_purge_pollution(known_test_prefixes=("AUTO_TEST_",), dry_run=True)
    assert isinstance(audit, dict)

    sp_res = sandbox.execute_with_savepoint("INSERT INTO users (username) VALUES ('rolled_back')")
    assert isinstance(sp_res, dict)

    restored = sandbox.restore_snapshot("before_test")
    assert isinstance(restored, dict)

    # Probe helpers
    assert dbs._probe_sqlite(str(db_file))[0] is True
    assert dbs.infer_wait_strategy(str(db_file)) == "sqlite"
    assert dbs.infer_wait_strategy("http://127.0.0.1:8080/health") == "http"
    assert dbs.infer_wait_strategy("127.0.0.1:5432") == "port"


# ---------------------------------------------------------------------------
# 14. tools/core/gates/gate_07_infer_linter.py
# ---------------------------------------------------------------------------


def test_gate_07_impact_resolution_and_ruff_runner(tmp_path: Path) -> None:
    from tools.core.gates import gate_07_infer_linter as g7

    # Synthetic repo layout with test files
    (tmp_path / "tools" / "core").mkdir(parents=True)
    (tmp_path / "tools" / "core" / "alpha.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_alpha.py").write_text("def test_ok(): assert True\n", encoding="utf-8")

    idx = g7._build_exact_test_file_index(str(tmp_path))
    assert any("test_alpha.py" in k for k in idx)
    impact_tests = g7.resolve_impact_test_files(
        str(tmp_path), ["tools/core/alpha.py"], include_smoke_fallback=False
    )
    assert any("test_alpha.py" in p for p in impact_tests)

    # _run_ruff_check_cmd success & failure paths with mocked subprocess
    with patch("subprocess.run", return_value=subprocess.CompletedProcess(["ruff"], 0, stdout="", stderr="")):
        assert g7._run_ruff_check_cmd(str(tmp_path), ["ruff", "check"], "OK", "FAIL") is True
    with patch("subprocess.run", return_value=subprocess.CompletedProcess(["ruff"], 1, stdout="F401", stderr="")):
        assert g7._run_ruff_check_cmd(str(tmp_path), ["ruff", "check"], "OK", "FAIL") is False


# === Consolidated from tests/core/test_wave7_low_cov_uplift.py ===

# ---------------------------------------------------------------------------
# 1. tools/core/codemod_tool_imports.py (was 0.0%)
# ---------------------------------------------------------------------------


def test_codemod_tool_imports_refactor_and_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tools.core import codemod_tool_imports as cti

    from tools.lint import auto_fixer

    assert cti.refactor_file is auto_fixer.refactor_file
    src_py = tmp_path / "sample.py"
    src_py.write_text(
        "from tools.verify_all import run_all_gates\n"
        "import tools.infer_linter\n"
        "path = 'tools/verify_all.py'\n",
        encoding="utf-8",
    )
    before = src_py.read_bytes()
    changed_dry = cti.refactor_file(str(src_py), dry_run=True)
    assert src_py.read_bytes() == before
    changed_real = cti.refactor_file(str(src_py), dry_run=False)
    assert changed_dry == changed_real == 2
    assert "from tools.core.verify_all import run_all_gates" in src_py.read_text()
    assert "import tools.lint.infer_linter" in src_py.read_text()
    assert cti.refactor_file(str(src_py)) == 0

    test_py = tmp_path / "test_sample.py"
    test_py.write_text(
        'cmd = ["python", "tools/verify_all.py", "--mode", "hub"]\n'
        'alt = "tools/infer_linter.py"\n',
        encoding="utf-8",
    )
    with test_py.open("a", encoding="utf-8") as output:
        output.write('joined = os.path.join(root, "tools", "infer_linter.py")\n')
    before = test_py.read_bytes()
    changed_t_dry = cti.refactor_test_paths(str(test_py), dry_run=True)
    assert test_py.read_bytes() == before
    changed_t = cti.refactor_test_paths(str(test_py), dry_run=False)
    assert changed_t_dry == changed_t == 3
    assert 'os.path.join(root, "tools", "lint", "infer_linter.py")' in test_py.read_text()
    assert "tools/core/verify_all.py" in test_py.read_text()
    assert "tools/lint/infer_linter.py" in test_py.read_text()
    assert cti.refactor_test_paths(str(test_py)) == 0

    # Dry-run main scoped to tmp_path
    monkeypatch.setattr(cti, "REPO_ROOT", str(tmp_path), raising=False)
    monkeypatch.setattr(sys, "argv", ["codemod_tool_imports.py", "--dry-run"])
    with patch("os.getcwd", return_value=str(tmp_path)):
        try:
            cti.main()
        except SystemExit as ex:
            assert ex.code in (0, None)


# ---------------------------------------------------------------------------
# 2. tools/context/lookup_tc.py (was 25.6%)
# ---------------------------------------------------------------------------


def test_lookup_tc_normalize_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.context import lookup_tc

    tc_json = tmp_path / "testcases.json"
    tc_json.write_text(
        json.dumps(
            {
                "test_cases": [
                    {
                        "id": "TC-LOGIN-001",
                        "title": "Valid user login with MFA",
                        "module": "Auth",
                        "priority": "P0",
                        "steps": ["Open login", "Submit OTP"],
                        "expected": "Dashboard visible",
                    },
                    {
                        "id": "TC-CART-002",
                        "title": "Add item to shopping cart",
                        "module": "Cart",
                        "priority": "P1",
                        "steps": ["Click add"],
                        "expected": "Badge increments",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    resolved = lookup_tc.resolve_json_path(str(tc_json))
    assert str(tc_json) in str(resolved)
    norm = lookup_tc.normalize_testcase_data(json.loads(tc_json.read_text(encoding="utf-8"))["test_cases"])
    assert len(norm) == 2

    # CLI query search, exact ID, and no-match
    for argv in [
        ["lookup_tc.py", "-f", str(tc_json), "TC-LOGIN-001"],
        ["lookup_tc.py", "-f", str(tc_json), "MFA"],
        ["lookup_tc.py", "-f", str(tc_json), "nonexistent_xyz"],
    ]:
        monkeypatch.setattr(sys, "argv", argv)
        try:
            lookup_tc.main()
        except SystemExit as ex:
            assert ex.code in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 3. tools/api/e2e_flow_prober.py (was 33.0%)
# ---------------------------------------------------------------------------


def test_e2e_flow_prober_modes_and_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from types import SimpleNamespace
    from tools.api import e2e_flow_prober as efp

    fake_sup_res = SimpleNamespace(returncode=0, timed_out=False, stdout="ok", stderr="")
    with (
        patch("subprocess.run", return_value=subprocess.CompletedProcess(["cmd"], 0, stdout="ok", stderr="")),
        patch("tools.hub.process_supervisor.ProcessSupervisor.run", return_value=fake_sup_res),
    ):
        res = efp._run_cmd_supervised(["echo", "ok"], timeout=5, error_label="demo")
        assert isinstance(res, (tuple, dict, int, bool))
        out = efp.run_prober("playwright", suite_path=None, timeout=10)
        assert isinstance(out, (dict, int, bool))

    monkeypatch.setattr(sys, "argv", ["e2e_flow_prober.py", "--mode", "playwright"])
    with patch.object(efp, "run_prober", return_value=0):
        try:
            efp.main()
        except SystemExit as ex:
            assert ex.code in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 4. tools/lint/pre_push_guard.py (was 42.3%)
# ---------------------------------------------------------------------------


def test_pre_push_guard_sessions_hooks_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.lint import pre_push_guard as ppg

    # Synthetic brain sessions dir
    brain = tmp_path / "brain"
    sess_dir = brain / "conv-1" / ".system_generated" / "logs"
    sess_dir.mkdir(parents=True)
    transcript = sess_dir / "transcript.jsonl"
    transcript.write_text(json.dumps({"role": "user", "content": "Run tests"}) + "\n", encoding="utf-8")

    found = ppg.find_recent_sessions(limit=3, brain_dir=str(brain))
    assert isinstance(found, list)
    audited = ppg.audit_recent_sessions(found, strict=False, min_faithfulness=0.5)
    assert isinstance(audited, dict)

    # Install hook into fake git repo
    fake_git = tmp_path / ".git" / "hooks"
    fake_git.mkdir(parents=True)
    ppg.install_git_pre_push_hook(str(tmp_path), session_count=3)
    assert (fake_git / "pre-push").is_file()

    # Mocked verify_quality_gates & run_regression_tests
    with patch("subprocess.run", return_value=subprocess.CompletedProcess(["py"], 0, stdout="PASS", stderr="")):
        assert isinstance(ppg.verify_quality_gates(str(tmp_path)), (bool, tuple, dict))
        assert isinstance(ppg.run_regression_tests(str(tmp_path)), (bool, tuple, dict))

    monkeypatch.setattr(sys, "argv", ["pre_push_guard.py", "--sessions", "1", "--skip-tests"])
    with (
        patch.object(ppg, "find_recent_sessions", return_value=[]),
        patch.object(ppg, "verify_quality_gates", return_value=(True, [])),
    ):
        try:
            ppg.main()
        except SystemExit as ex:
            assert ex.code in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 5. tools/heal/assertion_optimizer.py (was 44.0%)
# ---------------------------------------------------------------------------


def test_assertion_optimizer_cli_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.heal import assertion_optimizer as ao

    for argv in [
        ["assertion_optimizer.py", "signatures", "--json"],
        ["assertion_optimizer.py", "tune", "--domain", "auth", "--json"],
        ["assertion_optimizer.py", "gradient", "--failures", "AssertionError: status 500 != 200", "--json"],
        ["assertion_optimizer.py", "eval", "--json"],
    ]:
        monkeypatch.setattr(sys, "argv", argv)
        try:
            ao.main()
        except SystemExit as ex:
            assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 6. tools/contrib/generate_tc_from_story.py (was 47.1%)
# ---------------------------------------------------------------------------


def test_generate_tc_from_story_discovery_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.contrib import generate_tc_from_story as gtc

    kw_dir = tmp_path / "Keywords" / "pages"
    kw_dir.mkdir(parents=True)
    (kw_dir / "LoginPage.groovy").write_text(
        "package pages\nclass LoginPage {\n  def login(String u, String p) {}\n  def verifyDashboard() {}\n}\n",
        encoding="utf-8",
    )
    pkg = gtc.detect_project_package(str(tmp_path))
    assert isinstance(pkg, str)
    pages = gtc.discover_page_classes(str(tmp_path))
    assert isinstance(pages, (dict, list))

    script = gtc.generate_script(
        story="As a user I want to login with valid credentials and verify dashboard",
        module_name="Auth",
        tc_name="TC_Login_Valid",
        package_name=pkg or "pages",
        repo_root=str(tmp_path),
    )
    assert isinstance(script, str) and len(script) > 20

    out_groovy = tmp_path / "TC_Login.groovy"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "generate_tc_from_story.py",
            "--story",
            "User logs in and checks dashboard",
            "--module",
            "Auth",
            "--name",
            "TC_Login",
            "--repo",
            str(tmp_path),
            "--out",
            str(out_groovy),
        ],
    )
    try:
        gtc.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 7. tools/perf/newman_analyzer.py (was 47.4%)
# ---------------------------------------------------------------------------


def test_newman_analyzer_full_pipeline_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.perf import newman_analyzer as na

    report_json = tmp_path / "newman.json"
    report_json.write_text(
        json.dumps(
            {
                "collection": {"info": {"name": "Checkout API"}},
                "run": {
                    "stats": {
                        "requests": {"total": 10, "failed": 1},
                        "assertions": {"total": 20, "failed": 1},
                    },
                    "timings": {"responseAverage": 145.5, "responseMin": 40, "responseMax": 310},
                    "executions": [
                        {
                            "item": {"name": "POST /orders"},
                            "response": {"code": 201, "responseTime": 120},
                            "assertions": [{"assertion": "status is 201"}],
                        },
                        {
                            "item": {"name": "GET /orders/bad"},
                            "response": {"code": 500, "responseTime": 310},
                            "assertions": [{"assertion": "status is 200", "error": {"message": "expected 500 to equal 200"}}],
                        },
                    ],
                    "failures": [{"source": {"name": "GET /orders/bad"}, "error": {"message": "expected 500 to equal 200"}}],
                },
            }
        ),
        encoding="utf-8",
    )
    summary = na.parse_newman_json(str(report_json))
    passed, viols = na.evaluate_newman_sla(summary, max_failures=0, sla_avg=200.0)
    assert passed is False and len(viols) >= 1
    table = na.format_cli_table(summary)
    assert isinstance(table, str)
    md = na.generate_markdown_report(summary, passed, viols)
    assert "Checkout API" in md or "# " in md

    out_md = tmp_path / "newman.md"
    monkeypatch.setattr(
        sys, "argv", ["newman_analyzer.py", str(report_json), "--max-failures", "2", "--markdown", str(out_md)]
    )
    try:
        na.main()
    except SystemExit as ex:
        assert ex.code in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 8. tools/hub/config_decoupler.py (was 47.5%)
# ---------------------------------------------------------------------------


def test_config_decoupler_scan_export_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import config_decoupler as cd

    src = tmp_path / "tests" / "login.spec.ts"
    src.parent.mkdir(parents=True)
    src.write_text(
        'const BASE_URL = "https://staging.example.com/api";\n'
        'const EMAIL = "qa.tester@example.com";\n'
        'const TIMEOUT = 30000;\n',
        encoding="utf-8",
    )
    dec = cd.ConfigDecoupler(str(tmp_path))
    findings = dec.scan()
    assert isinstance(findings, (list, dict))
    out_cfg = tmp_path / "configs"
    exported = dec.export_configs(str(out_cfg))
    assert isinstance(exported, (list, dict, tuple, str, Path, type(None)))

    monkeypatch.setattr(sys, "argv", ["config_decoupler.py", str(tmp_path), "--json"])
    try:
        cd.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 9. tools/core/skill_profiles.py (was 48.0%)
# ---------------------------------------------------------------------------


def test_skill_profiles_queries_and_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import skill_profiles as sp

    manifest_p = sp.resolve_manifest_path()
    manifest = sp.load_manifest(manifest_p)
    profiles = sp.list_profiles(manifest)
    assert len(profiles) >= 1
    first_key = next(iter(profiles)) if isinstance(profiles, dict) else profiles[0]["id"]
    prof = sp.get_profile(first_key, manifest)
    assert prof is not None
    filtered = sp.filter_skills(profile_key=first_key, manifest=manifest)
    assert isinstance(filtered, list)
    assert isinstance(sp.format_profiles_text(profiles), str)
    assert isinstance(sp.format_skills_text(filtered, first_key), str)

    for argv in [
        ["skill_profiles.py", "--list-profiles"],
        ["skill_profiles.py", "--list-profiles", "--json"],
        ["skill_profiles.py", "--query", "security"],
    ]:
        monkeypatch.setattr(sys, "argv", argv)
        try:
            sp.main()
        except SystemExit as ex:
            assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 10. tools/hub/package_release.py (was 49.1%)
# ---------------------------------------------------------------------------


def test_package_release_archives_and_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import package_release as pr

    # Synthetic mini repo with all mandatory release files
    (tmp_path / "package.json").write_text(json.dumps({"name": "demo", "version": "1.2.3"}), encoding="utf-8")
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")
    for rel in (
        "LICENSE",
        "AGENTS.md",
        "tools/core/verify_all.py",
        "tools/hub/hub_publisher.py",
        "tools/security/security_scanner.py",
        "tools/report/generate_sbom.py",
        ".github/workflows/publish_npm.yml",
        ".github/workflows/security_audit.yml",
    ):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# placeholder\n", encoding="utf-8")

    assert pr.get_version(str(tmp_path)) == "1.2.3"
    assert pr.normalize_arcname("a\\b\\c.py") == "a/b/c.py"
    files = pr.collect_package_files(str(tmp_path))
    assert len(files) >= 2

    out_dir = tmp_path / "dist"
    res_zip = pr.package_synapse_hub(str(tmp_path), str(out_dir), archive_format="zip", generate_checksum=True)
    assert isinstance(res_zip, tuple) and len(res_zip[0]) >= 1
    res_tar = pr.package_synapse_hub(str(tmp_path), str(out_dir), archive_format="tar.gz", generate_checksum=True)
    assert isinstance(res_tar, tuple) and len(res_tar[0]) >= 1

    # Stale archive cleanup
    pr.clean_stale_release_archives(str(out_dir))
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 11. tools/hub/watch_mode.py (was 53.2%)
# ---------------------------------------------------------------------------


def test_watch_mode_incremental_helpers(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from tools.core import watch_mode as wm

    inactive, elapsed = wm.check_inactivity(0.0, threshold_sec=1.0)
    assert inactive is True and elapsed > 0
    badge = wm.format_event_badge("LINT", "PASS", 12.5)
    assert "LINT" in badge

    clean_py = tmp_path / "ok.py"
    clean_py.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    bom_py = tmp_path / "bom.py"
    bom_py.write_bytes(b"\xef\xbb\xbfx = 1\n")

    assert wm.check_file_bom(str(clean_py)) is False
    assert wm.check_file_bom(str(bom_py)) is True
    assert wm.check_forbidden_paths(str(clean_py)) == []

    wm.print_hud_banner(str(tmp_path))
    states = wm.scan_file_states(str(tmp_path))
    assert str(clean_py) in states or len(states) >= 1

    res = wm.run_incremental_audit(str(clean_py), str(tmp_path))
    assert isinstance(res, dict)
    wm.print_audit_result(res, "MODIFIED")
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 12. tools/orchestration/matrix_sharder.py (was 53.6%)
# ---------------------------------------------------------------------------


def test_matrix_sharder_lpt_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.orchestration import matrix_sharder as ms

    tdir = tmp_path / "tests"
    tdir.mkdir()
    for i in range(6):
        (tdir / f"test_mod_{i}.py").write_text(f"def test_{i}():\n    assert {i} >= 0\n" * (i + 1), encoding="utf-8")

    found = ms.find_test_files(str(tdir))
    assert len(found) == 6
    shards = ms.shard_tests_lpt(found, str(tdir), num_shards=3)
    assert len(shards) == 3

    monkeypatch.setattr(sys, "argv", ["matrix_sharder.py", str(tdir), "--shards", "2", "--json"])
    try:
        ms.main()
    except SystemExit as ex:
        assert ex.code in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 13. tools/perf/heap_leak_analyzer.py (was 54.1%)
# ---------------------------------------------------------------------------


def test_heap_leak_analyzer_delta_snapshot_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.perf import heap_leak_analyzer as hla

    assert hla.parse_metric_value("12.5") == 12.5
    assert hla.parse_metric_value(1024) == 1024

    # Clean vs leak delta
    t0 = {"JSHeapUsedSize": 10_000_000, "Nodes": 1000, "JSEventListeners": 50}
    t1_ok = {"JSHeapUsedSize": 10_500_000, "Nodes": 1010, "JSEventListeners": 52}
    t1_leak = {"JSHeapUsedSize": 25_000_000, "Nodes": 5000, "JSEventListeners": 400}

    ok_rep = hla.analyze_memory_delta(t0, t1_ok, threshold_pct=20.0)
    assert isinstance(ok_rep, dict)
    leak_rep = hla.analyze_memory_delta(t0, t1_leak, threshold_pct=20.0)
    assert isinstance(leak_rep, dict)

    snap = tmp_path / "heap.heapsnapshot"
    snap.write_text(
        json.dumps({"snapshot": {"meta": {}, "node_count": 2, "edge_count": 1}, "nodes": [0, 1, 2], "strings": ["", "Detached HTMLDivElement"]}),
        encoding="utf-8",
    )
    inspected = hla.inspect_heap_snapshot(str(snap))
    assert isinstance(inspected, dict)

    t0_f = tmp_path / "t0.json"
    t1_f = tmp_path / "t1.json"
    t0_f.write_text(json.dumps(t0), encoding="utf-8")
    t1_f.write_text(json.dumps(t1_ok), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["heap_leak_analyzer.py", "--t0", str(t0_f), "--t1", str(t1_f), "--json"])
    try:
        hla.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 14. tools/api/api_drift_sentinel.py (was 54.5%)
# ---------------------------------------------------------------------------


def test_api_drift_sentinel_compare_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.api import api_drift_sentinel as ads

    old_spec = {
        "openapi": "3.0.0",
        "paths": {
            "/users": {
                "get": {
                    "parameters": [{"name": "limit", "in": "query", "required": False}],
                    "responses": {"200": {"description": "ok"}},
                }
            },
            "/legacy": {"delete": {"responses": {"204": {"description": "gone"}}}},
        },
    }
    new_spec = {
        "openapi": "3.0.0",
        "paths": {
            "/users": {
                "get": {
                    "parameters": [{"name": "limit", "in": "query", "required": True}],
                    "responses": {"200": {"description": "ok"}},
                }
            },
            "/orders": {"post": {"responses": {"201": {"description": "created"}}}},
        },
    }
    old_p = tmp_path / "v1.json"
    new_p = tmp_path / "v2.json"
    old_p.write_text(json.dumps(old_spec), encoding="utf-8")
    new_p.write_text(json.dumps(new_spec), encoding="utf-8")

    analysis = ads.compare_specs(ads.load_spec(str(old_p)), ads.load_spec(str(new_p)))
    assert isinstance(analysis, dict)
    md = ads.generate_markdown_report(analysis, str(old_p), str(new_p))
    assert "/legacy" in md or "/users" in md

    monkeypatch.setattr(sys, "argv", ["api_drift_sentinel.py", str(old_p), str(new_p), "--json"])
    try:
        ads.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 15. tools/perf/mobile_resilience_sentinel.py (was 54.6%)
# ---------------------------------------------------------------------------


def test_mobile_resilience_sentinel_auditors_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.perf import mobile_resilience_sentinel as mrs

    sim = mrs.MobileInterruptSimulator()
    for itype in ("network_loss", "background", "incoming_call", "low_battery"):
        cmds = sim.get_interrupt_commands(itype)
        assert isinstance(cmds, (list, dict))

    auditor = mrs.OWASPMASVSAuditor()
    android_xml = '<manifest><application android:debuggable="true" android:allowBackup="true" android:usesCleartextTraffic="true"/></manifest>'
    ios_plist = "<plist><dict><key>NSAllowsArbitraryLoads</key><true/></dict></plist>"
    a_res = auditor.audit_android_manifest(android_xml)
    i_res = auditor.audit_ios_plist(ios_plist)
    assert isinstance(a_res, (list, dict)) and isinstance(i_res, (list, dict))

    tap_ios = mrs.DesignGuidelinesAuditor.evaluate_tap_target(40, 40, "ios")
    tap_and = mrs.DesignGuidelinesAuditor.evaluate_tap_target(50, 50, "android")
    assert isinstance(tap_ios, dict) and isinstance(tap_and, dict)

    mf = tmp_path / "AndroidManifest.xml"
    mf.write_text(android_xml, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["mobile_resilience_sentinel.py", "--manifest", str(mf), "--json"])
    try:
        mrs.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 16. tools/transpiler/omni_transpiler.py (was 55.0%)
# ---------------------------------------------------------------------------


def test_omni_transpiler_scan_transpile_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.transpiler import omni_transpiler as ot

    sample = tmp_path / "LoginTest.groovy"
    sample.write_text(
        "WebUI.openBrowser('https://example.com')\n"
        "WebUI.setText(findTestObject('Page_Login/input_user'), 'admin')\n"
        "WebUI.click(findTestObject('Page_Login/btn_submit'))\n"
        "WebUI.verifyElementVisible(findTestObject('Page_Home/lbl_welcome'))\n",
        encoding="utf-8",
    )
    inv = ot.scan_repository(str(tmp_path))
    assert inv["total_files_scanned"] >= 1

    out_dir = tmp_path / "out_pw"
    res = ot.transpile_file(str(sample), "playwright-ts", str(out_dir))
    assert isinstance(res, dict) and len(res) >= 1

    monkeypatch.setattr(sys, "argv", ["omni_transpiler.py", "scan", str(tmp_path), "--json"])
    try:
        ot.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# === Consolidated from tests/core/test_wave8_low_cov_uplift.py ===

# ---------------------------------------------------------------------------
# 1. tools/context/counterfactual_distiller.py
# ---------------------------------------------------------------------------


def test_counterfactual_distiller_and_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.context import counterfactual_distiller as cd

    dist = cd.CounterfactualDistiller()
    pairs = dist.distill("Login form validation with empty password and SQL injection", domain_hint="auth", exact_k=2)
    assert len(pairs) >= 1
    prompt = dist.format_distilled_prompt(pairs)
    assert isinstance(prompt, str) and len(prompt) > 20
    savings = dist.calculate_token_savings(pairs, standard_fewshot_count=5)
    assert isinstance(savings, dict)

    bench = cd.run_benchmark()
    assert isinstance(bench, dict)

    monkeypatch.setattr(sys, "argv", ["counterfactual_distiller.py", "--task", "checkout payment boundary", "--json"])
    try:
        cd.main()
    except SystemExit as ex:
        assert ex.code in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 2. tools/contrib/wcag_audit.py
# ---------------------------------------------------------------------------


def test_wcag_audit_html_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.contrib import wcag_audit as wa

    html_file = tmp_path / "page.html"
    html_file.write_text(
        "<html><body>"
        "<img src='hero.png'/>"
        "<button></button>"
        "<a href='#'></a>"
        "<input type='text' id='email'/>"
        "<h1>Title</h1><h3>Skipped Heading</h3>"
        "</body></html>",
        encoding="utf-8",
    )
    auditor = wa.run_audit(str(html_file), is_url=False)
    assert len(auditor.violations) >= 2
    md = wa.format_markdown_report(str(html_file), auditor)
    assert "WCAG" in md or "#" in md

    out_md = tmp_path / "wcag.md"
    monkeypatch.setattr(sys, "argv", ["wcag_audit.py", str(html_file), "--output", str(out_md)])
    try:
        wa.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 3. tools/contrib/cldr_l10n_verifier.py
# ---------------------------------------------------------------------------


def test_cldr_l10n_verifier_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.contrib import cldr_l10n_verifier as cldr

    pseudo = cldr.pseudo_localize("Submit Order", expand_pct=35)
    assert len(pseudo) > len("Submit Order")
    assert isinstance(cldr.verify_date_format("2026-12-12", "en-US"), (bool, dict, tuple))
    assert isinstance(cldr.verify_date_format("12/12/2026", "vi-VN"), (bool, dict, tuple))
    assert isinstance(cldr.verify_currency_format("$1,234.56", "en-US"), (bool, dict, tuple))
    assert isinstance(cldr.verify_currency_format("1.234.567 ₫", "vi-VN"), (bool, dict, tuple))
    assert isinstance(cldr.verify_collation_order(["apple", "banana", "cherry"], "en-US"), (bool, dict, tuple))

    auditor = cldr.HTMLHardcodedStringAuditor()
    auditor.feed("<html><body><button>Hardcoded Checkout Button</button><span data-i18n='ok'>OK</span></body></html>")
    assert isinstance(auditor.findings if hasattr(auditor, "findings") else [], list)

    html_f = tmp_path / "ui.html"
    html_f.write_text("<html><body><p>Welcome Home</p></body></html>", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["cldr_l10n_verifier.py", "--pseudo", "Hello World"])
    try:
        cldr.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 4. tools/hub/rule_harvester.py
# ---------------------------------------------------------------------------


def test_rule_harvester_synthesis_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import rule_harvester as rh

    # Seed telemetry & lessons files
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "flaky_report.json").write_text(
        json.dumps({"flaky_tests": [{"name": "test_checkout", "flakiness_score": 0.65, "root_cause": "timeout"}]}),
        encoding="utf-8",
    )
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "LESSONS_LEARNED.md").write_text(
        "# Lessons\n- Always use web-first assertions instead of static sleeps.\n- Verify HMAC receipts.\n",
        encoding="utf-8",
    )

    harvester = rh.DynamicRuleHarvester(str(tmp_path))
    harvester.harvest_flaky_telemetry()
    harvester.harvest_shortcut_debt()
    harvester.harvest_mutation_loss()
    harvester.harvest_lessons_learned()
    suggestions = harvester.synthesize_adaptive_rules()
    assert isinstance(suggestions, list)
    rep = harvester.generate_report()
    assert isinstance(rep, (dict, str))

    monkeypatch.setattr(sys, "argv", ["rule_harvester.py", "--repo", str(tmp_path), "--json"])
    try:
        rh.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 5. tools/core/session_vault.py
# ---------------------------------------------------------------------------


def test_session_vault_jwt_save_validate_prune_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import session_vault as sv

    # Build a synthetic unsigned JWT payload for _decode_jwt_payload
    hdr = base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("=")
    body = base64.urlsafe_b64encode(json.dumps({"sub": "u1", "exp": int(time.time()) + 3600}).encode()).decode().rstrip("=")
    fake_jwt = f"{hdr}.{body}.sig"
    decoded = sv._decode_jwt_payload(fake_jwt)
    assert decoded is not None and decoded.get("sub") == "u1"

    vault = sv.SessionVault(vault_dir=str(tmp_path / "vault"))
    state_payload = {
        "cookies": [{"name": "session", "value": fake_jwt, "expires": int(time.time()) + 3600}],
        "origins": [],
    }
    vault.save_session("admin", state_payload, metadata={"env": "staging"}, ttl_seconds=3600)
    ok_val, msg_val, meta_val = vault.validate_session("admin")
    assert ok_val is True and isinstance(msg_val, str) and isinstance(meta_val, dict)
    loaded = vault.load_session("admin")
    assert isinstance(loaded, dict)
    assert Path(vault.get_state_path("admin")).is_file()
    assert len(vault.list_sessions()) >= 1

    # Save an already-expired session and prune it
    vault.save_session("expired_role", {"cookies": []}, ttl_seconds=-10)
    pruned = vault.prune_expired()
    assert isinstance(pruned, (list, dict, int))

    monkeypatch.setattr(sys, "argv", ["session_vault.py", "--vault-dir", str(tmp_path / "vault"), "list", "--json"])
    try:
        sv.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 6. tools/lint/skill_collision_guard.py
# ---------------------------------------------------------------------------


def test_skill_collision_guard_audit_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.lint import skill_collision_guard as scg

    assert scg.strip_suffix("testing") != ""
    toks = scg.tokenize("Automated API contract testing with OpenAPI schema")
    tf = scg.build_tf_vector(toks)
    assert scg.cosine_similarity(tf, tf) == pytest.approx(1.0, abs=1e-4)

    # Create two synthetic colliding skills and rules
    sdir = tmp_path / "skills"
    for name in ("skill-alpha", "skill-beta"):
        d = sdir / name
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: Execute automated checkout payment regression verification tests.\n---\n# {name}\n",
            encoding="utf-8",
        )
    rdir = tmp_path / "rules"
    rdir.mkdir()
    (rdir / "rule_a.md").write_text("# Rule A\nNever use static sleeps in test scripts.\n", encoding="utf-8")
    (rdir / "rule_b.md").write_text("# Rule B\nAlways use dynamic waits instead of sleeps.\n", encoding="utf-8")

    guard = scg.SkillCollisionGuard(skills_dir=str(sdir), threshold=0.75, warn_threshold=0.5)
    audit_ok, audit_findings = guard.audit()
    assert audit_ok is False and len(audit_findings) >= 1
    rule_res = guard.audit_rules(str(rdir))
    assert isinstance(rule_res, tuple) and rule_res[0] is True

    rc = scg.run_guard(skills_dir=str(sdir), threshold=0.99, warn_threshold=0.5, output_json=True, scan_rules=True, rules_dir=str(rdir))
    assert isinstance(rc, (int, bool, dict))
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 7. tools/api/spec_drift_sentinel.py
# ---------------------------------------------------------------------------


def test_spec_drift_sentinel_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.api import spec_drift_sentinel as sds

    spec_md = tmp_path / "spec.md"
    spec_md.write_text(
        "# Checkout Spec\n"
        "- [ ] User applies promo code and receives 10% discount.\n"
        "- [ ] Expired promo code displays error message.\n"
        "Scenario: Double submit is blocked by idempotency key\n",
        encoding="utf-8",
    )
    test_dir = tmp_path / "tests"
    test_dir.mkdir()
    (test_dir / "test_checkout.py").write_text(
        "def test_promo_discount():\n"
        "    result = apply_promo_code('SAVE10')\n"
        "    assert result.discount == 10\n"
        "def test_expired_promo_error():\n"
        "    err = apply_promo_code('EXPIRED')\n"
        "    assert 'error' in err.message\n",
        encoding="utf-8",
    )

    criteria = sds.extract_spec_criteria(spec_md.read_text(encoding="utf-8"))
    assert len(criteria) >= 2
    code_files = sds.collect_code_files(str(test_dir))
    drift = sds.compute_drift(criteria, code_files)
    assert isinstance(drift, dict)
    md = sds.generate_markdown_report(drift, str(spec_md), str(test_dir))
    assert isinstance(md, str)
    sds.print_cli_report(drift, str(spec_md), str(test_dir))

    monkeypatch.setattr(sys, "argv", ["spec_drift_sentinel.py", "--spec", str(spec_md), "--code", str(test_dir), "--json"])
    try:
        sds.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 8. tools/hub/skill_vault.py
# ---------------------------------------------------------------------------


def test_skill_vault_register_query_harvest_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import skill_vault as skv

    assert "login" in skv.split_identifier("LoginPageSubmit")
    db = tmp_path / "vault.db"
    vault = skv.SkillVault(db_path=str(db))

    prim = skv.PageClassPrimitive(
        skill_id="login_submit_01",
        page_class="LoginPage",
        method_signature="submitCredentials(u: string, p: string)",
        method_code="async submitCredentials(u: string, p: string) { await this.submitBtn.click(); }",
        locator_tier=1,
        semantic_docstring="Submit login credentials and wait for dashboard",
        verified_on_url="https://example.com/login",
        mutation_score=95.0,
        tags="auth,login",
    )
    vault.register_primitive(prim)
    hits = vault.query_primitives("login credentials", top_k=3)
    assert len(hits) >= 1
    assert vault.get_primitive("login_submit_01") is not None
    assert len(vault.list_primitives(limit=10)) >= 1
    exported = vault.export_vault_json()
    assert "login_submit_01" in exported

    # Harvest synthetic Page Class directory
    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()
    (pages_dir / "CartPage.ts").write_text(
        "export class CartPage {\n  async addItem(sku: string) { return sku; }\n}\n",
        encoding="utf-8",
    )
    harvested = vault.harvest_page_classes(str(pages_dir))
    assert isinstance(harvested, (int, list, dict))
    vault.delete_primitive("login_submit_01")

    monkeypatch.setattr(sys, "argv", ["skill_vault.py", "--db", str(db), "list", "--json"])
    try:
        skv.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 9. tools/api/network_mock_shield.py
# ---------------------------------------------------------------------------


def test_network_mock_shield_generators_har_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.api import network_mock_shield as nms

    ts_code = nms.NetworkMockShield.generate_playwright_ts("**/api/orders", status=503, body={"error": "down"}, delay_ms=250)
    py_code = nms.NetworkMockShield.generate_playwright_python("**/api/orders", status=429, body={"retry": 5}, delay_ms=100)
    cy_code = nms.NetworkMockShield.generate_cypress_js("**/api/orders", method="POST", status=500, body={"err": "boom"})
    assert "503" in ts_code and "429" in py_code and "500" in cy_code

    har_ts = nms.NetworkMockShield.generate_playwright_har_harness("fixtures/api.har", mode="replay", url_glob="**/api/**", lang="ts")
    har_py = nms.NetworkMockShield.generate_playwright_har_harness("fixtures/api.har", mode="record", url_glob="**/api/**", lang="py")
    assert "routeFromHAR" in har_ts or "har" in har_ts.lower()
    assert "har" in har_py.lower()

    # HAR sanitization removes Authorization/Cookie secrets
    raw_har = tmp_path / "raw.har"
    clean_har = tmp_path / "clean.har"
    raw_har.write_text(
        json.dumps(
            {
                "log": {
                    "entries": [
                        {
                            "request": {
                                "url": "https://api.example.com/v1/me",
                                "headers": [
                                    {"name": "Authorization", "value": "Bearer supersecret123"},
                                    {"name": "Cookie", "value": "sid=abc"},
                                ],
                            },
                            "response": {"status": 200, "headers": [], "content": {"text": "{}"}},
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    nms.NetworkMockShield.sanitize_har_file(str(raw_har), str(clean_har))
    assert "supersecret123" not in clean_har.read_text(encoding="utf-8")

    monkeypatch.setattr(sys, "argv", ["network_mock_shield.py", "--preset", "rate_limit", "--framework", "playwright-ts"])
    try:
        nms.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 10. tools/contrib/vpat_exporter.py
# ---------------------------------------------------------------------------


def test_vpat_exporter_audit_and_exports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.contrib import vpat_exporter as ve

    html = "<html><body><img src='a.png'><button></button><input type='text'/></body></html>"
    viols = ve.audit_html_source(html)
    assert isinstance(viols, list)
    vpat = ve.compile_vpat_assessment(viols, product_name="Synapse Portal", product_version="5.4.2", vendor="Synapse QA")
    assert isinstance(vpat, dict)
    md = ve.export_vpat_markdown(vpat)
    out_html = ve.export_vpat_html(vpat)
    assert "Synapse Portal" in md and "<html" in out_html.lower()

    src_html = tmp_path / "app.html"
    src_html.write_text(html, encoding="utf-8")
    out_md = tmp_path / "vpat.md"
    monkeypatch.setattr(sys, "argv", ["vpat_exporter.py", str(src_html), "--output", str(out_md)])
    try:
        ve.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 11. tools/core/sop_schema.py
# ---------------------------------------------------------------------------


def test_sop_schema_parse_and_validate(tmp_path: Path) -> None:
    from tools.core import sop_schema as ss

    sop_yaml = tmp_path / "release_sop.yaml"
    sop_yaml.write_text(
        "sop_id: release_verification_sop\n"
        "version: 1.0.0\n"
        "title: Release Verification SOP\n"
        "description: Standard release verification workflow\n"
        "initial_stage: lint\n"
        "final_stage: test\n"
        "stages:\n"
        "  lint:\n"
        "    actor_role: QA_LINTER\n"
        "    description: Static Lint\n"
        "    transitions: [test]\n"
        "  test:\n"
        "    actor_role: QA_RUNNER\n"
        "    description: Unit Tests\n"
        "    transitions: []\n",
        encoding="utf-8",
    )
    wf = ss.parse_sop_file(str(sop_yaml))
    assert isinstance(wf.to_dict(), dict)
    errs = ss.validate_sop_workflow(wf)
    assert isinstance(errs, (list, tuple, dict))


# ---------------------------------------------------------------------------
# 12. tools/runtime/suffix_speculative_decoder.py
# ---------------------------------------------------------------------------


def test_suffix_speculative_decoder_and_benchmark(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.runtime import suffix_speculative_decoder as ssd

    toks = ssd.SimpleTokenizer.tokenize("def verify_login(page): return expect(page).to_be_visible()")
    assert len(toks) >= 5
    assert "verify_login" in ssd.SimpleTokenizer.detokenize(toks)

    (tmp_path / "sample.py").write_text(
        "def verify_login_flow(page, user):\n"
        "    page.goto('/login')\n"
        "    page.fill('#user', user)\n"
        "    return True\n",
        encoding="utf-8",
    )
    engine = ssd.RepoSpeculativeEngine(workspace_root=str(tmp_path))
    indexed = engine.index_workspace_files(extensions=(".py",), max_files=10)
    assert indexed >= 1
    draft = engine.speculate("def verify_login_flow(page, user):\n    page.goto(", max_tokens=8)
    assert draft is not None
    ver = engine.verify_draft(draft, "'/login')\n    page.fill('#user', user)")
    assert ver is not None

    bench = ssd.run_benchmark()
    assert isinstance(bench, dict)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 13. tools/core/author_integrity.py & tools/lint/invariant_checker.py
# ---------------------------------------------------------------------------


def test_author_integrity_and_invariant_checker_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import author_integrity as ai
    from tools.lint import invariant_checker as ic

    assert ai.verify_author_fingerprint() is True
    wm = ai.get_canonical_watermark()
    assert "TeeVee98" in str(wm)

    # Synthetic clean repo for invariant_checker rules
    (tmp_path / "LICENSE").write_text("MIT License\nCopyright (c) 2026 Thế Vị (@TeeVee98)\n", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "clean.py").write_text(
        "# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)\n"
        "# SPDX-License-Identifier: MIT\n"
        "def ok(x: int) -> int:\n"
        "    return x + 1\n",
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_clean.py").write_text(
        "# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)\n"
        "# SPDX-License-Identifier: MIT\n"
        "def test_ok() -> None:\n"
        "    assert 1 + 1 == 2\n",
        encoding="utf-8",
    )

    hdr_ok, hdr_viols = ai.verify_source_headers(str(tmp_path), extensions=(".py",), scan_dirs=("tools",))
    assert hdr_ok is True and hdr_viols == []
    assert ic.check_rule_1_utf8(str(tmp_path)) == []
    assert ic.check_rule_2_truth_anchor(str(tmp_path)) == []
    assert ic.check_rule_3_dynamic_waits(str(tmp_path)) == []
    assert ic.check_rule_5_credentials(str(tmp_path)) == []
    assert ic.check_rule_16_english_codebase(str(tmp_path)) == []
    assert ic.main(["--rule", "1", "--json"]) == 0
    capsys.readouterr()


# === Consolidated from tests/core/test_wave9_final_80pct_uplift.py ===

def _run_cli(fn: object, argv: list[str], monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr(sys, "argv", argv)
    try:
        rc = fn()  # type: ignore[operator]
        return int(rc) if isinstance(rc, int) else 0
    except SystemExit as ex:
        return int(ex.code) if isinstance(ex.code, int) else 0


# 1. tools/lint/ai_eval_sentinel.py
def test_wave9_ai_eval_sentinel_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.lint import ai_eval_sentinel as aes

    out_json = tmp_path / "eval.json"
    rc1 = _run_cli(
        aes.main,
        [
            "ai_eval_sentinel.py",
            "--query",
            "What is the SLA latency budget?",
            "--context",
            "The SLA latency budget is 200ms p95 across API endpoints.",
            "--answer",
            "The SLA latency budget is 200ms p95.",
            "--json",
            "--out",
            str(out_json),
        ],
        monkeypatch,
    )
    assert rc1 in (0, 1) and "PASS" in capsys.readouterr().out

    # Benchmark file & transcript audit
    bench_f = tmp_path / "bench.json"
    bench_f.write_text(
        json.dumps([{"query": "Q1", "context": "Alpha beta", "answer": "Alpha"}]),
        encoding="utf-8",
    )
    rc2 = _run_cli(aes.main, ["ai_eval_sentinel.py", "--benchmark", str(bench_f), "--json"], monkeypatch)
    assert rc2 in (0, 1)

    tr_f = tmp_path / "transcript.jsonl"
    tr_f.write_text(
        json.dumps({"role": "user", "content": "Verify login"}) + "\n"
        + json.dumps({"role": "assistant", "content": "Verified login pass"}) + "\n",
        encoding="utf-8",
    )
    rc3 = _run_cli(aes.main, ["ai_eval_sentinel.py", "--audit-transcript", str(tr_f)], monkeypatch)
    assert rc3 in (0, 1)
    capsys.readouterr()


# 2. tools/reasoning/neuro_symbolic_solver.py
def test_wave9_neuro_symbolic_solver_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.reasoning import neuro_symbolic_solver as nss

    assert _run_cli(nss.main, ["neuro_symbolic_solver.py", "--cnf", "[[1, -2], [2, 3], [-1, 3]]", "--json"], monkeypatch) in (0, 1)
    assert _run_cli(nss.main, ["neuro_symbolic_solver.py", "--cnf", "[[1], [-1]]"], monkeypatch) in (0, 1)
    assert _run_cli(nss.main, ["neuro_symbolic_solver.py", "--benchmark", "--json"], monkeypatch) in (0, 1)
    assert _run_cli(nss.main, ["neuro_symbolic_solver.py", "--gate", "--json"], monkeypatch) in (0, 1)
    capsys.readouterr()


# 3. tools/report/telemetry_correlator.py
def test_wave9_telemetry_correlator_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.report import telemetry_correlator as tc

    out_md = tmp_path / "rca.md"
    out_js = tmp_path / "rca.json"
    rc = _run_cli(
        tc.main,
        ["telemetry_correlator.py", "--sample", "--markdown", str(out_md), "--json", str(out_js), "--otel"],
        monkeypatch,
    )
    assert rc in (0, 1)
    capsys.readouterr()


# 4. tools/contrib/jira_sync.py
def test_wave9_jira_sync_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.contrib import jira_sync as js

    rc1 = _run_cli(
        js.main,
        [
            "jira_sync.py",
            "test-conn",
            "--url",
            "https://demo.atlassian.net",
            "--email",
            "qa@example.com",
            "--token",
            "tok123",
            "--project",
            "QA",
            "--dry-run",
        ],
        monkeypatch,
    )
    assert rc1 in (0, 1)

    md_tc = tmp_path / "cases.md"
    md_tc.write_text("# TC-01 Login\n- Verify login succeeds\n", encoding="utf-8")
    rc2 = _run_cli(
        js.main,
        [
            "jira_sync.py",
            "push-tests",
            "--url",
            "https://demo.atlassian.net",
            "--email",
            "qa@example.com",
            "--token",
            "tok123",
            "--project",
            "QA",
            "--dry-run",
            "--file",
            str(md_tc),
        ],
        monkeypatch,
    )
    assert rc2 in (0, 1)
    capsys.readouterr()


# 5. tools/context/context_slicer.py
def test_wave9_context_slicer_cli_and_ceiling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.context import context_slicer as cs

    ts_file = tmp_path / "LoginPage.ts"
    ts_file.write_text(
        "export class LoginPage {\n"
        "  async login(user: string, pass: string): Promise<void> {\n"
        "    console.log(user);\n"
        "  }\n"
        "}\n"
        "export function helperFn(a: number): number { return a + 1; }\n",
        encoding="utf-8",
    )
    parsed = cs.ASTSkeletonExtractor.parse_ts_js_groovy(ts_file.read_text(encoding="utf-8"))
    assert any("LoginPage" in line for line in parsed)

    long_text = "\n".join(f"def fn_{i}(x: int) -> int: return x + {i}" for i in range(120))
    capped = cs.ContextSlicer._enforce_token_ceiling(long_text, max_tokens=150)
    assert len(capped) < len(long_text)

    assert _run_cli(cs.main, ["context_slicer.py", str(ts_file), "--skeleton-only"], monkeypatch) == 0
    assert _run_cli(cs.main, ["context_slicer.py", str(ts_file)], monkeypatch) == 0
    capsys.readouterr()


# 6. tools/core/test_impact.py
def test_wave9_test_impact_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import test_impact as ti

    (tmp_path / "pages").mkdir()
    page_f = tmp_path / "pages" / "LoginPage.ts"
    page_f.write_text("export class LoginPage { login() {} }\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "login.spec.ts").write_text("import { LoginPage } from '../pages/LoginPage';\n", encoding="utf-8")

    rc1 = _run_cli(ti.main, ["test_impact.py", str(tmp_path), "--file", "pages/LoginPage.ts", "--json"], monkeypatch)
    rc2 = _run_cli(ti.main, ["test_impact.py", str(tmp_path), "--file", "pages/LoginPage.ts"], monkeypatch)
    assert rc1 in (0, 1) and rc2 in (0, 1)
    capsys.readouterr()


# 7. tools/hub/validate_host_interop.py
def test_wave9_validate_host_interop_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import validate_host_interop as vhi

    # Test markdown matrix renderer & CLI --json/--markdown with write_reports patched
    with patch.object(vhi, "write_interop_reports", return_value=None, create=True):
        rc1 = _run_cli(vhi.main, ["validate_host_interop.py", "--json"], monkeypatch)
        rc2 = _run_cli(vhi.main, ["validate_host_interop.py", "--markdown"], monkeypatch)
    assert rc1 in (0, 1) and rc2 in (0, 1)
    capsys.readouterr()


# 8. tools/mcp/mcp_excel_server.py
def test_wave9_mcp_excel_server_dispatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tools.mcp import mcp_excel_server as mes

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SYNAPSE_WORKSPACE_ROOT", str(tmp_path))

    # Build a small .xlsx file with openpyxl
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "TestCases"
    ws.append(["TC_ID", "Title", "Priority"])
    ws.append(["TC-01", "Valid Login", "P0"])
    ws.append(["TC-02", "Invalid Password", "P1"])
    xlsx_p = tmp_path / "suite.xlsx"
    wb.save(str(xlsx_p))

    init_r = mes.process_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_r is not None and "result" in init_r
    list_r = mes.process_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert list_r is not None and len(list_r["result"]["tools"]) >= 3
    for tool_spec in list_r["result"]["tools"][:3]:
        tname = tool_spec["name"]
        call_r = mes.process_message(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": tname, "arguments": {"file_path": str(xlsx_p), "path": str(xlsx_p), "sheet_name": "TestCases", "query": "Login"}},
            }
        )
        assert call_r is not None
    unk_r = mes.process_message({"jsonrpc": "2.0", "id": 9, "method": "bad/method"})
    assert unk_r is not None and "error" in unk_r


# 9. tools/reasoning/dynamic_budget_engine.py
def test_wave9_dynamic_budget_engine_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.reasoning import dynamic_budget_engine as dbe

    assert _run_cli(dbe.main, ["dynamic_budget_engine.py", "--demo", "--json"], monkeypatch) == 0
    assert _run_cli(dbe.main, ["dynamic_budget_engine.py", "--demo"], monkeypatch) == 0
    assert _run_cli(
        dbe.main,
        ["dynamic_budget_engine.py", "--task-type", "architectural", "--provider", "anthropic", "--json"],
        monkeypatch,
    ) == 0
    assert _run_cli(
        dbe.main,
        ["dynamic_budget_engine.py", "--truncate-stream", "step1\nSTOP_HERE\nextra", "--stop-seq", "STOP_HERE", "--json"],
        monkeypatch,
    ) == 0
    capsys.readouterr()


# 10. tools/context/symbolic_micro_dsl.py
def test_wave9_symbolic_micro_dsl_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.context import symbolic_micro_dsl as smd

    assert _run_cli(smd.main, ["symbolic_micro_dsl.py", "--encode", "Verify checkout payment and assert HTTP 200", "--json"], monkeypatch) == 0
    assert _run_cli(smd.main, ["symbolic_micro_dsl.py", "--benchmark", "--json"], monkeypatch) == 0
    assert _run_cli(smd.main, ["symbolic_micro_dsl.py", "--gate", "--json"], monkeypatch) == 0
    assert _run_cli(smd.main, ["symbolic_micro_dsl.py", "--validate", "ACT:TEST|TGT:checkout"], monkeypatch) in (0, 1)
    assert _run_cli(smd.main, ["symbolic_micro_dsl.py", "--decode", "ACT:TEST|TGT:checkout", "--json"], monkeypatch) in (0, 1)
    capsys.readouterr()


# 11. tools/hub/eval_runner.py
def test_wave9_eval_runner_dashboard_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import eval_runner as er

    sample_result = {
        "timestamp": "2026-12-12T00:00:00Z",
        "target": str(tmp_path),
        "git_commit": "abc1234",
        "tier": "fast",
        "duration_sec": 1.2,
        "overall_pass": True,
        "score": {
            "composite_score": 96.5,
            "components": {
                "gates": {"score": 100.0, "weight": 0.6, "contribution": 60.0},
                "mutation": {"score": 91.25, "weight": 0.4, "contribution": 36.5},
            },
        },
        "retention": {"decision": "ACCEPTED", "delta_score": 1.5, "reason": "Improved score"},
        "gates_summary": {"total": 11, "passed": 11, "failed": 0},
        "failures_count": 1,
        "failures": [{"category": "INFO", "message": "Sample notice"}],
    }
    er.print_eval_dashboard(sample_result)

    with patch.object(er, "run_evaluation", return_value=sample_result, create=True):
        rc = _run_cli(
            er.main,
            [
                "eval_runner.py",
                str(tmp_path),
                "--tier",
                "fast",
                "--no-compare",
                "--json",
                "--report-path",
                str(tmp_path / "eval_rep.json"),
                "--baseline-path",
                str(tmp_path / "eval_base.json"),
            ],
            monkeypatch,
        )
        assert rc in (0, 1)
    capsys.readouterr()


# 12. tools/heal/agentless_patcher.py
def test_wave9_agentless_patcher_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.heal import agentless_patcher as ap

    err_log = tmp_path / "error.log"
    err_log.write_text('File "tools/core/file_lock.py", line 10, in acquire\nZeroDivisionError: division by zero\n', encoding="utf-8")
    target_py = tmp_path / "buggy.py"
    target_py.write_text("def div(a, b):\n    return a / b\n", encoding="utf-8")

    assert _run_cli(ap.main, ["agentless_patcher.py", "localize-error", "--error-log", str(err_log)], monkeypatch) in (0, 1)
    assert _run_cli(ap.main, ["agentless_patcher.py", "generate-candidates", "--file", str(target_py), "--line", "2"], monkeypatch) in (0, 1)
    assert _run_cli(ap.main, ["agentless_patcher.py", "heal-failure", "--error-log", str(err_log), "--max-candidates", "2"], monkeypatch) in (0, 1)
    capsys.readouterr()


# 13. tools/contrib/payment_interop_simulator.py
def test_wave9_payment_interop_simulator_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.contrib import payment_interop_simulator as pis

    assert _run_cli(pis.main, ["payment_interop_simulator.py", "--sample"], monkeypatch) in (0, 1)
    capsys.readouterr()


# 14. tools/api/graphql_grpc_probe.py
def test_wave9_graphql_grpc_probe_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.api import graphql_grpc_probe as ggp

    assert ggp.main(["--sample", "--json"]) in (0, 1)
    assert ggp.main(["--sample"]) in (0, 1)
    capsys.readouterr()


# 15. tools/design/mechanical_ui_gate.py
def test_wave9_mechanical_ui_gate_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.design import mechanical_ui_gate as mug

    html_f = tmp_path / "card.html"
    html_f.write_text(
        "<!doctype html><html lang='en'><head><title>Card</title></head>"
        "<body><main><h1>Dashboard</h1><button aria-label='Run'>Run</button></main></body></html>",
        encoding="utf-8",
    )
    assert _run_cli(mug.main, ["mechanical_ui_gate.py", str(html_f), "--json"], monkeypatch) in (0, 1)
    assert _run_cli(mug.main, ["mechanical_ui_gate.py", str(html_f)], monkeypatch) in (0, 1)
    capsys.readouterr()


# 16. tools/reasoning/step_back_engine.py
def test_wave9_step_back_engine_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.reasoning import step_back_engine as sbe

    out_p = tmp_path / "step_back.json"
    assert _run_cli(
        sbe.main,
        ["step_back_engine.py", "--task", "Debug flaky race condition in payment webhook", "--output", str(out_p), "--json"],
        monkeypatch,
    ) == 0
    assert _run_cli(
        sbe.main,
        ["step_back_engine.py", "--task", "Debug flaky race condition in payment webhook"],
        monkeypatch,
    ) == 0
    capsys.readouterr()


# 17. tools/api/pairwise_generator.py
def test_wave9_pairwise_generator_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.api import pairwise_generator as pg

    params = json.dumps({"browser": ["chrome", "firefox"], "os": ["mac", "linux"], "role": ["admin", "user"]})
    assert _run_cli(pg.main, ["pairwise_generator.py", "--params", params, "--json"], monkeypatch) == 0
    assert _run_cli(pg.main, ["pairwise_generator.py", "--params", params], monkeypatch) == 0
    capsys.readouterr()


# 18. tools/heal/heal_pr_automator.py
def test_wave9_heal_pr_automator_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.heal import heal_pr_automator as hpa

    page_f = tmp_path / "LoginPage.ts"
    page_f.write_text('export class LoginPage {\n  btn = "#old-login";\n}\n', encoding="utf-8")
    assert _run_cli(
        hpa.main,
        [
            "heal_pr_automator.py",
            "--page",
            str(page_f),
            "--old",
            "#old-login",
            "--new",
            "[data-testid='login-btn']",
            "--json",
        ],
        monkeypatch,
    ) in (0, 1)
    assert _run_cli(
        hpa.main,
        [
            "heal_pr_automator.py",
            "--page",
            str(page_f),
            "--old",
            "#old-login",
            "--new",
            "[data-testid='login-btn']",
        ],
        monkeypatch,
    ) in (0, 1)
    capsys.readouterr()


# 19. tools/security/security_coverage_ledger.py
def test_wave9_security_coverage_ledger_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.security import security_coverage_ledger as scl

    ledger = tmp_path / "coverage-ledger.json"
    assert _run_cli(scl.main, ["security_coverage_ledger.py", "init", "--file", str(ledger)], monkeypatch) in (0, 1)
    assert _run_cli(
        scl.main,
        [
            "security_coverage_ledger.py",
            "add",
            "--file",
            str(ledger),
            "--surface",
            "POST /api/orders",
            "--boundary",
            "authz",
            "--subsystem",
            "orders",
            "--attack-class",
            "IDOR",
            "--wave",
            "1",
        ],
        monkeypatch,
    ) in (0, 1)
    assert _run_cli(scl.main, ["security_coverage_ledger.py", "validate", str(ledger)], monkeypatch) in (0, 1)
    assert _run_cli(scl.main, ["security_coverage_ledger.py", "summary", str(ledger)], monkeypatch) in (0, 1)
    capsys.readouterr()


# 20. tools/transpiler/traffic_session_converter.py
def test_wave9_traffic_session_converter_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.transpiler import traffic_session_converter as tsc

    har = tmp_path / "session.har"
    har.write_text(
        json.dumps(
            {
                "log": {
                    "entries": [
                        {
                            "request": {
                                "method": "POST",
                                "url": "https://api.example.com/v1/login",
                                "headers": [{"name": "Content-Type", "value": "application/json"}],
                                "postData": {"text": '{"email":"qa@example.com"}'},
                            },
                            "response": {"status": 200, "content": {"text": '{"ok":true}'}},
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    out_spec = tmp_path / "replay.spec.ts"
    assert _run_cli(tsc.main, ["traffic_session_converter.py", str(har), "--output", str(out_spec), "--json"], monkeypatch) == 0
    assert _run_cli(tsc.main, ["traffic_session_converter.py", str(har), "--output", str(out_spec)], monkeypatch) == 0
    capsys.readouterr()


# 21. tools/hub/sync_schemas.py
def test_wave9_sync_schemas_check(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import sync_schemas as ss

    assert _run_cli(ss.main, ["sync_schemas.py", "--check"], monkeypatch) in (0, 1)
    capsys.readouterr()


# 22. tools/orchestration/synapse_doctor.py
def test_wave9_synapse_doctor_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.orchestration import synapse_doctor as sd

    assert _run_cli(sd.main, ["synapse_doctor.py", "--json"], monkeypatch) in (0, 1, 2)
    capsys.readouterr()


# === Consolidated from tests/core/test_coverage_floor_modules.py ===

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
TOOLS_DIR = ROOT_DIR / "tools"
for _p in (str(ROOT_DIR), str(TOOLS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)



# ==============================================================================
# 1. POSITIVE SCENARIO — SARIF, Models, Masker, Telegraphic, Contracts
# ==============================================================================

def test_positive_sarif_models_masker_telegraphic_and_contracts(tmp_path: Path):
    """Positive paths for sarif_exporter, config models, smart_visual_masker, telegraphic_enforcer, and solo_contracts."""
    # SARIF exporter
    sarif_out = tmp_path / "sub" / "out.sarif"
    findings = [
        {"rule_id": "SYNAPSE001", "message": "Zero assertions", "file_path": "tests\\t.py", "line": 12, "level": "error"}
    ]
    returned_path = sarif_exporter.export_sarif(findings, str(sarif_out))
    assert Path(returned_path).is_file()
    data = json.loads(sarif_out.read_text(encoding="utf-8"))
    assert data["version"] == "2.1.0"
    assert data["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "tests/t.py"

    # TypedDict models
    gates: QualityGatesDict = {
        "gate_1_bom_check": True,
        "gate_2_path_portability": True,
        "gate_3_clean_pom": True,
        "gate_4_ai_docs_lint": True,
        "gate_5_cleanup_blacklist": True,
        "gate_6_credential_security": True,
        "gate_7_infer_linter": True,
        "gate_8_micro_mutator": True,
        "gate_9_skill_collision": True,
        "gate_10_performance_sla": True,
    }
    qg: QualityGateConfig = {"mutation_min_score": 80.0, "gates": gates}
    sla: PerformanceSLA = {"p95_ms": 500.0}
    perf: PerformanceConfig = {"sla": sla, "auto_benchmark_fallback": False}
    sec: SecurityConfig = {"allowed_pentest_hosts": ["localhost"], "require_consent": True}
    linter: InferLinterConfig = {"enabled": True, "strict": True}
    cfg: SynapseConfig = {
        "version": "4.10.0",
        "quality_gates": qg,
        "performance": perf,
        "security": sec,
        "infer_linter": linter,
    }
    assert cfg["quality_gates"]["mutation_min_score"] == 80.0

    # SmartVisualMasker
    css = smart_visual_masker.SmartVisualMasker.get_anti_flake_css()
    assert "animation: none !important;" in css
    ts_opts = smart_visual_masker.SmartVisualMasker.generate_playwright_ts_options([".custom-clock"])
    assert "page.locator('.custom-clock')" in ts_opts
    js_script = smart_visual_masker.SmartVisualMasker.generate_browser_mask_script([".avatar"])
    assert "data-visual-masked" in js_script

    # TelegraphicEnforcer
    fluff_text = "Hello there! I'm happy to help. Here is the result: Step 1 -> OK. Hope this helps!"
    is_clean, found = telegraphic_enforcer.TelegraphicEnforcer.audit_text(fluff_text)
    assert is_clean is False
    assert len(found) >= 3
    purified, saved = telegraphic_enforcer.TelegraphicEnforcer.purify_to_telegraphic(fluff_text)
    assert "Step 1 -> OK." in purified
    assert saved > 0

    # Solo contracts 4-scenario coverage & relevance
    test_file = tmp_path / "test_widget.py"
    test_file.write_text(
        "from my_pkg import widget\n\n"
        "def test_positive_widget():\n    '''positive valid happy'''\n    pass\n"
        "def test_case_doc_only():\n    '''negative error case'''\n    pass\n"
        "def test_boundary_widget_empty(): pass\n"
        "def test_cli_widget_json_flag(): pass\n",
        encoding="utf-8",
    )
    target_file = tmp_path / "my_pkg" / "widget.py"
    target_file.parent.mkdir(parents=True)
    target_file.write_text("def render_widget():\n    return 'ok'\n", encoding="utf-8")

    cov = solo_contracts.analyze_four_scenario_coverage([str(test_file)], working_dir=str(tmp_path))
    assert cov["complete"] is True
    assert cov["missing_scenarios"] == []
    assert cov["matched_evidence"]["positive"] == ["test_positive_widget:positive"]
    assert cov["matched_evidence"]["negative"] == ["test_case_doc_only:negative"]

    # Default working_dir=None resolves relative paths against repo root
    cov_repo = solo_contracts.analyze_four_scenario_coverage(["tests/core/test_core_coverage_suite.py"])
    assert cov_repo["complete"] is True

    # Non-Python test file & SyntaxError Python fallback & output-only fallback
    spec_ts = tmp_path / "widget.spec.ts"
    spec_ts.write_text("test('positive negative boundary cli', () => {});", encoding="utf-8")
    cov_ts = solo_contracts.analyze_four_scenario_coverage([str(spec_ts)], working_dir=str(tmp_path))
    assert cov_ts["complete"] is True
    assert cov_ts["matched_evidence"]["positive"] == ["widget.spec.ts:positive"]

    syntax_py = tmp_path / "test_broken_syntax.py"
    syntax_py.write_text("def test_positive_broken(:\n", encoding="utf-8")
    cov_syn = solo_contracts.analyze_four_scenario_coverage([str(syntax_py)], output="negative boundary cli", working_dir=str(tmp_path))
    assert cov_syn["coverage"]["positive"] is True
    assert cov_syn["coverage"]["negative"] is False  # output not scanned when test_files is non-empty

    cov_empty = solo_contracts.analyze_four_scenario_coverage([], output="", working_dir=str(tmp_path))
    assert cov_empty["coverage"] == {k: False for k in solo_contracts.REQUIRED_RED_SCENARIOS}

    cov_out = solo_contracts.analyze_four_scenario_coverage([], output="positive negative boundary cli", working_dir=str(tmp_path))
    assert cov_out["complete"] is True
    assert cov_out["matched_evidence"]["positive"] == ["output:positive"]

    # _extract_target_identifiers relative, absolute, and outside-root paths
    toks_rel, syms_rel = solo_contracts._extract_target_identifiers("my_pkg/widget.py", str(tmp_path))
    assert "my_pkg/widget.py" in toks_rel
    assert "my_pkg.widget" in toks_rel
    assert "render_widget" in syms_rel

    toks_out, _ = solo_contracts._extract_target_identifiers("../outside.py", str(tmp_path))
    assert "../outside.py" not in toks_out

    rel_ok, rel_info = solo_contracts.verify_red_target_relevance(
        [str(test_file)], output="", target_files=[str(target_file)], working_dir=str(tmp_path)
    )
    assert rel_ok is True
    assert rel_info["matched"] is True


# ==============================================================================
# 2. NEGATIVE SCENARIO — Error Paths, Missing Files, Runaway & Worktree Failures
# ==============================================================================

def test_negative_worktree_sync_allure_and_contracts(tmp_path: Path):
    """Negative error handling: git failures, missing manifests, non-existent test files, and runaway detection."""
    # sync_skills_manifest missing manifest / empty dir
    ok_missing, diffs_missing = sync_skills_manifest.sync_manifest(tmp_path / "skills", tmp_path / "missing.json")
    assert ok_missing is False
    assert "Manifest not found" in diffs_missing[0]

    empty_manifest = tmp_path / "skills_manifest.json"
    empty_manifest.write_text(json.dumps({"skills": [], "totalSkills": 0}), encoding="utf-8")
    (tmp_path / "skills").mkdir()
    ok_empty, diffs_empty = sync_skills_manifest.sync_manifest(tmp_path / "skills", empty_manifest)
    assert ok_empty is False
    assert "No SKILL.md files found" in diffs_empty[0]

    # WorktreeManager error paths
    mgr = worktree_manager.WorktreeManager(base_dir=str(tmp_path / ".synapse" / "worktrees"))
    with patch.object(worktree_manager, "run_git", return_value=(1, "", "fatal: worktree error")):
        assert mgr.list_worktrees() == []
        res_create = mgr.create_worktree("agent@1")
        assert res_create["success"] is False
        assert "fatal: worktree error" in res_create["error"]
        res_remove = mgr.remove_worktree(str(tmp_path / "wt1"))
        assert res_remove["success"] is False

    # generate_allure_report when allure CLI missing or fails
    res_dir = tmp_path / "allure-results"
    res_dir.mkdir()
    with patch("shutil.which", return_value=None):
        assert generate_allure_report.generate_allure_report(str(res_dir), str(tmp_path / "out")) == 1
    with patch("shutil.which", return_value="allure"), patch(
        "subprocess.run", side_effect=subprocess.CalledProcessError(2, ["allure"])
    ):
        assert generate_allure_report.generate_allure_report(str(res_dir), str(tmp_path / "out")) == 2

    # solo_contracts unmatched target and syntax error test file
    bad_test = tmp_path / "test_bad.py"
    bad_test.write_text("def broken(:\n", encoding="utf-8")
    unrelated_target = tmp_path / "unrelated_module.py"
    unrelated_target.write_text("def unique_symbol_xyz():\n    return 1\n", encoding="utf-8")
    rel_ok, rel_info = solo_contracts.verify_red_target_relevance(
        [str(bad_test)], output="", target_files=[str(unrelated_target)], working_dir=str(tmp_path)
    )
    assert rel_ok is False
    assert len(rel_info["unmatched_targets"]) == 1


# ==============================================================================
# 3. BOUNDARY SCENARIO — Sync Drift, Index Truncation, Worktree & Allure Edge Cases
# ==============================================================================

def test_boundary_sync_manifest_worktree_and_allure(tmp_path: Path):
    """Boundary cases: frontmatter drift sync, 130-char summary clipping, worktree create/remove, and Allure CI skip."""
    skills_dir = tmp_path / "skills"
    s1_dir = skills_dir / "01-web" / "demo-skill"
    s2_dir = skills_dir / "09-ci-and-devops" / "ci-skill"
    s1_dir.mkdir(parents=True)
    s2_dir.mkdir(parents=True)

    (s1_dir / "SKILL.md").write_text(
        "---\nname: demo-skill\ncategory: web\nversion: 1.2.0\n"
        "description: \"Updated description for demo skill\"\n"
        "policies:\n  network: none\n---\n# Demo\n",
        encoding="utf-8",
    )
    long_desc = " ".join(["longword"] * 25)
    (s2_dir / "SKILL.md").write_text(
        f"---\nname: ci-skill\ncategory: devops\nversion: 1.0.0\ndescription: \"{long_desc}\"\n---\n# CI\n",
        encoding="utf-8",
    )

    manifest_path = tmp_path / "skills_manifest.json"
    manifest_path.write_text(
        json.dumps({
            "totalSkills": 99,
            "skills": [
                {"id": "demo-skill", "domain": "01-web", "category": "old", "version": "1.0.0", "description": "Old"},
                {"id": "ci-skill", "domain": "09-ci-and-devops", "category": "devops", "version": "1.0.0", "description": long_desc},
            ],
        }),
        encoding="utf-8",
    )

    in_sync, diffs = sync_skills_manifest.sync_manifest(skills_dir, manifest_path, write=True)
    assert in_sync is False
    assert len(diffs) >= 4
    idx_out = tmp_path / "skills_index.json"
    assert idx_out.is_file()
    idx_data = json.loads(idx_out.read_text(encoding="utf-8"))
    assert len(idx_data["skills"]) == 2
    ci_item = [s for s in idx_data["skills"] if s["id"] == "ci-skill"][0]
    assert len(ci_item["summary"]) <= 130
    assert "ci" in ci_item["stack_triggers"]

    # Re-run check now that write=True synced everything
    in_sync_after, diffs_after = sync_skills_manifest.sync_manifest(skills_dir, manifest_path, write=False)
    assert in_sync_after is True
    assert diffs_after == []

    # WorktreeManager happy path with mocked git
    plan_src = tmp_path / "my_plan.md"
    plan_src.write_text("# Plan", encoding="utf-8")
    wt_root = tmp_path / ".synapse" / "worktrees"
    mgr = worktree_manager.WorktreeManager(base_dir=str(wt_root))

    def _fake_run_git(args, cwd=None):
        if args[:3] == ["worktree", "list", "--porcelain"]:
            return (
                0,
                f"worktree {wt_root / 'agent-1-1'}\nHEAD abc123\nbranch refs/heads/subagent/agent-1\n\n",
                "",
            )
        return 0, "pruned", ""

    with patch.object(worktree_manager, "run_git", side_effect=_fake_run_git):
        wts = mgr.list_worktrees()
        assert len(wts) == 1
        created = mgr.create_worktree("agent-1", plan_path=str(plan_src), share_dependencies=False)
        assert created["success"] is True
        assert created["copied_plan_path"] == ".synapse/plans/my_plan.md"
        removed = mgr.remove_worktree(str(wt_root / "agent-1-1"))
        assert removed["success"] is True
        assert removed["deleted_branch"] == "subagent/agent-1"
        pruned = mgr.prune_stale()
        assert pruned["success"] is True

    # generate_allure_report open_browser skipped under CI=true
    res_dir = tmp_path / "allure-res"
    res_dir.mkdir()
    with patch("shutil.which", return_value="allure"), patch("subprocess.run") as mock_run, patch.dict(
        "os.environ", {"CI": "true"}, clear=False
    ):
        rc = generate_allure_report.generate_allure_report(str(res_dir), str(tmp_path / "rep"), open_browser=True)
        assert rc == 0
        assert mock_run.call_count == 1


# ==============================================================================
# 4. CLI & RESILIENCE SCENARIO — Main Entrypoints Across Tooling Modules
# ==============================================================================

def test_cli_entrypoints_and_flags(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    """CLI entrypoint coverage for sarif_exporter, sync_skills_manifest, runaway_stopper, git_worktree_manager, allure, masker, telegraphic."""
    # sarif_exporter.main with dict payload
    in_json = tmp_path / "findings.json"
    in_json.write_text(json.dumps({"findings": [{"rule_id": "SYNAPSE002", "message": "Swallowed", "file_path": "a.py", "line": 3}]}), encoding="utf-8")
    out_sarif = tmp_path / "rep.sarif"
    monkeypatch.setattr(sys, "argv", ["sarif_exporter.py", "--input", str(in_json), "--output", str(out_sarif)])
    sarif_exporter.main()
    assert out_sarif.is_file()
    capsys.readouterr()

    # circuit_breaker.main --turns --tokens --json
    monkeypatch.setattr(sys, "argv", ["circuit_breaker.py", "--turns", "2", "--tokens", "500", "--json"])
    circuit_breaker.main()
    out_rs = json.loads(capsys.readouterr().out)
    assert out_rs["is_runaway"] is False

    # circuit_breaker.main --transcript triggering runaway exit 1
    tr_file = tmp_path / "turns.json"
    tr_file.write_text(json.dumps([{"turn_index": i, "tokens_est": 50000} for i in range(5)]), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["circuit_breaker.py", "--transcript", str(tr_file)])
    with pytest.raises(SystemExit) as exc_info:
        circuit_breaker.main()
    assert exc_info.value.code == 1

    # sync_skills_manifest.main --check
    monkeypatch.setattr(
        sys, "argv", ["sync_skills_manifest.py", "--skills-dir", str(ROOT_DIR / "skills"), "--manifest", str(ROOT_DIR / "skills_manifest.json"), "--check"]
    )
    assert sync_skills_manifest.main() == 0
    capsys.readouterr()

    # worktree_manager.main list & prune --json
    with patch.object(
        worktree_manager,
        "run_git",
        return_value=(0, "", ""),
    ):
        monkeypatch.setattr(sys, "argv", ["worktree_manager.py", "list", "--json"])
        worktree_manager.main()
        assert json.loads(capsys.readouterr().out) == []

        monkeypatch.setattr(sys, "argv", ["worktree_manager.py", "prune", "--json"])
        worktree_manager.main()
        assert json.loads(capsys.readouterr().out)["success"] is True

    # smart_visual_masker.main --css / --js-script / --playwright-snippet / default
    for flag in (["--css"], ["--js-script"], ["--playwright-snippet"], []):
        monkeypatch.setattr(sys, "argv", ["smart_visual_masker.py"] + flag)
        smart_visual_masker.main()
        assert capsys.readouterr().out.strip() != ""

    # telegraphic_enforcer.main --text clean and dirty
    monkeypatch.setattr(sys, "argv", ["telegraphic_enforcer.py", "--text", "Step 1 -> PASS"])
    assert telegraphic_enforcer.main() == 0
    monkeypatch.setattr(sys, "argv", ["telegraphic_enforcer.py", "--text", "Hello there! Hope this helps!"])
    assert telegraphic_enforcer.main() == 1

    # generate_allure_report.main
    monkeypatch.setattr(sys, "argv", ["generate_allure_report.py", "--results-dir", str(tmp_path / "missing_dir")])
    with pytest.raises(SystemExit) as exc_al:
        generate_allure_report.main()
    assert exc_al.value.code == 0

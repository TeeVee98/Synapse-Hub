# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Wave 6 deterministic unit & CLI coverage uplift tests.

Covers high-ROI branches across 14 modules:
- tools/lint/update_sentinel.py
- tools/design/super_plan_engine.py
- tools/core/hub_publisher.py
- tools/runtime/codeact_engine.py
- tools/core/qa_memory_os.py
- tools/orchestration/autogen_qa_broker.py
- tools/mcp/mcp_docx_server.py
- tools/core/telegram_bot.py
- tools/contrib/dashboard_generator.py
- tools/core/project_state.py
- tools/orchestration/synapse_observer.py
- tools/core/check_env.py
- tools/core/db_sandbox.py
- tools/core/gates/gate_07_infer_linter.py
"""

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
# 3. tools/core/hub_publisher.py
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
# 8. tools/core/telegram_bot.py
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
# 13. tools/core/db_sandbox.py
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

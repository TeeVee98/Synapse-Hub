# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

import io
import json
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from importlib.util import find_spec
from unittest.mock import Mock

import pytest

from tools.orchestration import multi_model_gateway as gateway
from tools.orchestration.narration_guard import NarrationGuard


@pytest.fixture
def pool_type():
    assert find_spec("tools.orchestration.stream_admission_pool"), "FIFO stream admission is required"
    from tools.orchestration.stream_admission_pool import StreamAdmissionPool
    return StreamAdmissionPool


def test_positive_concurrent_fifo_and_idempotent_release(pool_type, monkeypatch):
    pool = pool_type(1)
    first = pool.acquire(timeout=0)
    queued = threading.Event()
    original_wait = pool._condition.wait

    def observe_wait(timeout=None):
        queued.set()
        return original_wait(timeout)

    monkeypatch.setattr(pool._condition, "wait", observe_wait)
    order = []

    def work(identity):
        with pool.acquire(timeout=3):
            order.append(identity)

    with ThreadPoolExecutor(max_workers=3) as executor:
        a = executor.submit(work, "a")
        assert queued.wait(2)
        queued.clear()
        b = executor.submit(work, "b")
        assert queued.wait(2)
        assert (pool.stats().active, pool.stats().queued) == (1, 2)
        rendezvous = threading.Barrier(2)

        def release_together():
            rendezvous.wait(2)
            first.release()

        releaser = executor.submit(release_together)
        release_together()
        releaser.result(2)
        a.result(3)
        b.result(3)
    assert order == ["a", "b"]
    stats = pool.stats()
    assert (stats.limit, stats.active, stats.queued, stats.admitted_total, stats.cancelled_total) == (1, 0, 0, 3, 0)
    with pytest.raises(FrozenInstanceError):
        stats.limit = 0


def test_negative_timeout_and_live_limit_decrease(pool_type):
    pool = pool_type(1)
    a = pool.acquire(timeout=0)
    pool.set_limit(2)
    b = pool.acquire(timeout=0)
    pool.set_limit(1)
    for expected_active in (2, 1):
        assert pool.stats().active == expected_active
        with pytest.raises(TimeoutError):
            pool.acquire(timeout=0)
        a.release()
    b.release()
    with pytest.raises(RuntimeError):
        with pool.acquire(timeout=0):
            raise RuntimeError("consumer error")
    assert (pool.stats().active, pool.stats().cancelled_total, pool.stats().admitted_total) == (0, 2, 3)


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_boundary_invalid_capacity(pool_type, limit):
    with pytest.raises(ValueError):
        pool_type(limit)
    pool = pool_type(1)
    with pytest.raises(ValueError):
        pool.set_limit(limit)
    assert pool.stats().limit == 1


def test_gateway_cloud_private_dns_fails_before_socket(monkeypatch):
    import urllib.request

    monkeypatch.delenv("SYNAPSE_OFFLINE", raising=False)
    monkeypatch.delenv("AGENT_QA_OFFLINE", raising=False)
    monkeypatch.setattr(urllib.request, "_opener", None)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))])
    connect = Mock(side_effect=AssertionError("private socket opened"))
    monkeypatch.setattr(socket, "create_connection", connect)
    registry = gateway.ModelRegistry()
    spec = registry.get_model("gpt-6.2-sol")
    req = gateway.StdlibGatewayRequestDTO(spec.model_id, "system", "prompt", network_opt_in=True)
    ok, _, _, code, *_ = gateway._invoke_single_candidate(spec, req, registry, 3)
    assert (ok, code) == (False, "NETWORK_TRANSPORT_ERROR")
    assert urllib.request._opener is None
    chunks = gateway.stream_stdlib_gateway_call(spec.model_id, "system", "prompt", network_opt_in=True, timeout_sec=1)
    assert chunks[-1].error_code == "NETWORK_TRANSPORT_ERROR"
    assert urllib.request._opener is None
    connect.assert_not_called()


def test_gateway_local_loopback_stream_lifetime_and_narration(pool_type, monkeypatch):
    pool = pool_type(1)
    guard = NarrationGuard(("ask",))
    monkeypatch.delenv("SYNAPSE_OFFLINE", raising=False)
    monkeypatch.delenv("AGENT_QA_OFFLINE", raising=False)
    monkeypatch.setenv("SYNAPSE_LOCAL_LLM_URL", "http://127.0.0.1:11434/v1")
    deliver = False

    def open_stream(req, timeout):
        assert req.full_url.startswith("http://127.0.0.1:11434/")
        assert req.type == "http" and pool.stats().active == 1
        deltas = [{"reasoning_content": "thinking"}, {"tool_calls": [{"function": {"name": "ask"}}]}]
        if deliver:
            deltas.append({"content": "Please choose."})
        data = b"".join(("data: " + json.dumps({"choices": [{"delta": delta}]}) + "\n").encode() for delta in deltas)

        class Stream(io.BytesIO):
            def close(self):
                assert pool.stats().active == 1
                super().close()

        return Stream(data)

    monkeypatch.setattr("urllib.request.urlopen", open_stream)

    def call():
        return gateway.stream_stdlib_gateway_call("ollama-qwen3-coder", "system", "prompt",
                                                  network_opt_in=True, timeout_sec=1, admission_pool=pool, narration_guard=guard)

    for _ in range(2):
        chunks = call()
        assert chunks[-1].error_code == "NARRATION_WITHOUT_DELIVERY"
        assert not any(chunk.tool_calls for chunk in chunks)
    assert any(chunk.tool_calls for chunk in call())
    deliver = True
    assert "".join(chunk.delta_text for chunk in call()) == "Please choose."
    assert pool.stats().active == 0 and pool.stats().admitted_total == 4

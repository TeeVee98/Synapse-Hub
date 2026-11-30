# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

import io
import socket
import urllib.error
from importlib.util import find_spec
from unittest.mock import Mock

import pytest


@pytest.fixture
def guard():
    assert find_spec("tools.security.ssrf_connection_guard"), "Public transport guard is required"
    from tools.security import ssrf_connection_guard
    return ssrf_connection_guard


def resolve_to(monkeypatch, *addresses):
    answer = [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM,
               6, "", (ip, 443)) for ip in addresses]
    resolver = Mock(return_value=answer)
    monkeypatch.setattr(socket, "getaddrinfo", resolver)
    return resolver


def test_positive_all_answers_and_loopback_policy(guard, monkeypatch):
    resolve_to(monkeypatch, "1.1.1.1", "8.8.8.8", "1.1.1.1")
    check = guard.verify_public_url_target("https://example.test:443/path")
    assert (check.allowed, check.hostname, check.resolved_ips, check.blocked_reason) == (
        True, "example.test", ("1.1.1.1", "8.8.8.8"), None)
    resolve_to(monkeypatch, "1.1.1.1", "127.0.0.1")
    assert not guard.verify_public_url_target("http://mixed.test").allowed
    assert guard.verify_public_url_target("http://localhost", allow_loopback=True).allowed
    resolve_to(monkeypatch, "10.0.0.1")
    assert not guard.verify_public_url_target("http://private.test", allow_loopback=True).allowed


@pytest.mark.parametrize("address", ["10.1.2.3", "100.64.0.1", "169.254.169.254", "127.0.0.1",
                                    "::1", "::ffff:127.0.0.1", "224.0.0.1", "ff02::1", "::", "bad"])
def test_negative_nonpublic_address(guard, address):
    assert not guard.is_public_ip(address)
    assert guard.is_public_ip("::ffff:8.8.8.8")


@pytest.mark.parametrize("url", ["", "file:///tmp/file", "http://", "https://host:65536",
                                "http://name:pass@site.test", "https://[invalid", None])
def test_boundary_malformed_urls(guard, url):
    check = guard.verify_public_url_target(url)
    assert check.allowed is False and check.blocked_reason


def test_negative_dns_empty_and_lookup_error(guard, monkeypatch):
    resolver = resolve_to(monkeypatch)
    assert not guard.verify_public_url_target("https://empty.test").allowed
    resolver.side_effect = socket.gaierror("unavailable")
    assert not guard.verify_public_url_target("https://missing.test").allowed


def test_resilience_socket_uses_checked_address_and_original_host(guard, monkeypatch):
    resolver = resolve_to(monkeypatch, "8.8.8.8")
    sock = Mock()
    sock.makefile.return_value = io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
    connect = Mock(return_value=sock)
    monkeypatch.setattr(socket, "create_connection", connect)
    with guard.safe_urlopen("http://public.test/read?q=1", timeout=2) as response:
        assert response.read() == b"ok"
    assert resolver.call_count == 1
    assert connect.call_args.args[0] == ("8.8.8.8", 80)
    assert b"Host: public.test" in sock.sendall.call_args_list[0].args[0]


def test_negative_redirect_never_forwards_credentials(guard, monkeypatch):
    resolve_to(monkeypatch, "8.8.8.8")
    sock = Mock()
    sock.makefile.return_value = io.BytesIO(
        b"HTTP/1.1 302 Found\r\nLocation: http://other.test/\r\nContent-Length: 0\r\n\r\n")
    connect = Mock(return_value=sock)
    monkeypatch.setattr(socket, "create_connection", connect)
    with pytest.raises(urllib.error.URLError):
        guard.safe_urlopen("http://public.test/start", timeout=2)
    assert connect.call_count == 1


def test_boundary_real_path_for_missing_descendants(guard, tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "root-other"
    outside.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)
    escaped = root / "link" / "missing" / "leaf"
    assert guard.real_source_path(str(escaped)) == str(outside / "missing" / "leaf")
    assert not guard.is_within(str(escaped), str(root))
    assert guard.is_within(str(root / "future"), str(root))
    assert guard.is_within(str(root), str(root))
    monkeypatch.chdir(root)
    assert not guard.is_within("", str(root))
    assert not guard.is_within("future", "")


def test_negative_safe_urlopen_propagates_connect_oserror(guard, monkeypatch):
    resolve_to(monkeypatch, "8.8.8.8")
    monkeypatch.setattr(socket, "create_connection", Mock(side_effect=OSError("dial refused")))
    with pytest.raises(OSError, match="dial refused"):
        guard.safe_urlopen("http://public.test/read", timeout=2)


@pytest.mark.parametrize(("url", "port"), [
    ("https://endpoint.test", 443), ("http://endpoint.test", 80), ("https://endpoint.test:9443", 9443),
])
def test_positive_dns_service_matches_transport(guard, monkeypatch, url, port):
    from dataclasses import FrozenInstanceError

    resolver = resolve_to(monkeypatch, "1.1.1.1")
    check = guard.verify_public_url_target(url)
    assert check.allowed and resolver.call_args.args == ("endpoint.test", port)
    with pytest.raises(FrozenInstanceError):
        check.allowed = False


@pytest.mark.parametrize("url", ["ftp://public.test/file", "http:///path", "https://a:b@public.test"])
def test_negative_invalid_authority_rejected_before_dns(guard, monkeypatch, url):
    resolver = resolve_to(monkeypatch, "8.8.8.8")
    assert not guard.verify_public_url_target(url).allowed
    resolver.assert_not_called()


def test_concurrent_gateway_address_checks_are_request_scoped(guard, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    hosts = {"first.test": "1.1.1.1", "second.test": "127.0.0.1"}
    rendezvous = Barrier(2)

    def lookup(host, port, **kwargs):
        rendezvous.wait(timeout=3)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (hosts[host], port))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    with ThreadPoolExecutor(max_workers=2) as executor:
        public, private = executor.map(guard.verify_public_url_target, ["https://" + host for host in hosts])
    assert public.allowed and public.resolved_ips == ("1.1.1.1",)
    assert not private.allowed and private.resolved_ips == ("127.0.0.1",)

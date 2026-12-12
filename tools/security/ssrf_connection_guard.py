# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Validate every DNS answer and connect only to vetted numeric addresses."""

from __future__ import annotations

from dataclasses import dataclass
import http.client
import ipaddress
import os
from pathlib import Path
import socket
from typing import Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request


@dataclass(frozen=True)
class PublicAddressCheckDTO:
    allowed: bool
    hostname: str
    resolved_ips: tuple[str, ...]
    blocked_reason: str | None = None


def _address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        return address.ipv4_mapped
    return address


def is_public_ip(value: str) -> bool:
    try:
        address = _address(value)
    except ValueError:
        return False
    return address.is_global and not address.is_multicast and not address.is_reserved


def verify_public_url_target(url: str, allow_loopback: bool = False) -> PublicAddressCheckDTO:
    hostname = ""
    try:
        target = urlsplit(url)
        hostname = target.hostname or ""
        if target.scheme not in ("https", "http") or not hostname or target.username is not None:
            raise ValueError("Expected an HTTP(S) host without user information")
        port = target.port if target.port is not None else (443 if target.scheme == "https" else 80)
        answers = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        ips = tuple(dict.fromkeys(str(entry[4][0]) for entry in answers))
        if not ips:
            raise ValueError("Host has no addresses")
        for ip in ips:
            if not (is_public_ip(ip) or (allow_loopback and _address(ip).is_loopback)):
                return PublicAddressCheckDTO(False, hostname, ips, "Host resolves to a non-public address")
    except (ValueError, OSError, TypeError) as error:
        return PublicAddressCheckDTO(False, hostname, (), str(error))
    return PublicAddressCheckDTO(True, hostname, ips)


def safe_urlopen(request: str | Request, timeout: float = 30.0) -> http.client.HTTPResponse:
    """Open a direct pinned connection. Reject redirects before replaying any headers or body."""
    req = Request(request) if isinstance(request, str) else request
    check = verify_public_url_target(req.full_url)
    if not check.allowed:
        raise URLError(check.blocked_reason or "Blocked non-public target")
    target = urlsplit(req.full_url)
    connection_type = http.client.HTTPSConnection if target.scheme == "https" else http.client.HTTPConnection
    connection = connection_type(check.hostname, target.port, timeout=timeout)

    def connect_checked(
        endpoint: Tuple[str, int],
        socket_timeout: Optional[float],
        source_address: Optional[Tuple[str, int]] = None,
    ) -> socket.socket:
        # Keep the original host on the connection for Host, SNI and certificate verification.
        last_error: OSError = OSError("No resolved addresses")
        for ip in check.resolved_ips:
            try:
                return socket.create_connection((ip, endpoint[1]), socket_timeout, source_address)
            except OSError as error:
                last_error = error
        raise last_error

    setattr(connection, "_create_connection", connect_checked)
    try:
        headers = dict(req.header_items())
        headers["Connection"] = "close"
        connection.request(req.get_method(), req.selector, body=req.data, headers=headers)
        response = connection.getresponse()
        if response.status >= 300:
            response.close()
            raise HTTPError(req.full_url, response.status, response.reason, response.headers, None)
        # Mirror stdlib AbstractHTTPHandler.do_open: mark connection sock closed while
        # response.fp retains its own socket reference until response.close().
        if connection.sock is not None:
            connection.sock.close()
            connection.sock = None
        return response
    except BaseException:
        connection.close()
        raise


def real_source_path(target_path: str) -> str:
    """Resolve symlinks in existing ancestors before joining any missing components."""
    path = Path(target_path)
    try:
        return str(path.resolve(strict=True))
    except FileNotFoundError:
        if path.is_symlink():
            return real_source_path(str(path.parent / os.readlink(path)))
        return os.path.normpath(os.path.join(real_source_path(str(path.parent)), path.name))


def is_within(target_path: str, root_path: str) -> bool:
    if not isinstance(target_path, str) or not isinstance(root_path, str) or not target_path or not root_path:
        return False
    try:
        return Path(real_source_path(target_path)).is_relative_to(real_source_path(root_path))
    except (OSError, ValueError, RuntimeError):
        return False

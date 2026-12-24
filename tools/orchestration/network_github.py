# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""GitHubProvider binding resolution and safe credential-isolated REST transport."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
import shutil
import subprocess
from typing import Any, Callable, Mapping
from urllib.parse import urlparse
import urllib.request

from tools.orchestration.network_policy import FeedCursor

_ALLOWED_HOSTS: frozenset[str] = frozenset({
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "github.com",
})
DEFAULT_TIMEOUT_S = 10.0
MAX_REDIRECTS = 3


@dataclass(frozen=True)
class HttpResponse:
    """Normalized HTTP response returned by real or injected transports."""

    status: int
    body: bytes
    headers: Mapping[str, str]


@dataclass(frozen=True)
class GitHubBinding:
    """Validated immutable binding to an approved GitHub knowledge repository."""

    repository_id: str
    visibility: str
    account: str
    owner: str = ""
    repo: str = ""
    fork_parent: str = ""


TransportFn = Callable[[str, str, dict[str, str], bytes | None, float], HttpResponse]
ClockFn = Callable[[], float]


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Disable urllib auto-redirects so Authorization headers never follow cross-host hops."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        _ = (req, fp, code, msg, headers, newurl)
        return None


def resolve_github_token(
    *,
    env: Mapping[str, str] | None = None,
    gh_runner: Callable[[], str] | None = None,
) -> str:
    """Resolve GitHub token from environment variables or optional gh CLI helper."""
    src = env if env is not None else os.environ
    for key in ("GH_TOKEN", "GITHUB_TOKEN"):
        val = str(src.get(key, "") or "").strip()
        if val:
            return val
    if gh_runner is not None:
        try:
            return str(gh_runner() or "").strip()
        except OSError:
            return ""
    gh_bin = shutil.which("gh")
    if not gh_bin:
        return ""
    try:
        proc = subprocess.run(
            [gh_bin, "auth", "token"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return (proc.stdout or "").strip() if proc.returncode == 0 else ""


def _default_transport(
    url: str,
    method: str,
    headers: dict[str, str],
    body: bytes | None,
    timeout: float,
) -> HttpResponse:
    opener = urllib.request.build_opener(_NoRedirectHandler())
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with opener.open(req, timeout=timeout) as resp:  # nosec B310
        return HttpResponse(status=int(resp.status), body=resp.read(), headers=dict(resp.headers.items()))


def _validate_host(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"Only HTTPS GitHub endpoints are allowed: {url}")
    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_HOSTS:
        raise ValueError(f"Unapproved GitHub redirect host rejected: {host}")
    return host


def _check_status(status: int, headers: Mapping[str, str]) -> None:
    if status == 403:
        raise PermissionError("GitHub access denied (403)")
    if status == 404:
        raise FileNotFoundError("GitHub repository or asset not found (404)")
    if status == 429:
        retry = headers.get("Retry-After", "unknown")
        raise RuntimeError(f"GitHub rate limit hit (429), Retry-After={retry}")


class GitHubProvider:
    """Approved-repository GitHub KnowledgeProvider with zero credential forwarding."""

    def __init__(
        self,
        *,
        approved_repo_id: str,
        expected_owner: str,
        expected_repo: str,
        expected_visibility: str,
        expected_fork_parent: str = "",
        account: str = "",
        token: str = "",
        transport: TransportFn | None = None,
        clock: ClockFn | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        self.approved_repo_id = str(approved_repo_id)
        self.expected_owner = str(expected_owner)
        self.expected_repo = str(expected_repo)
        self.expected_visibility = str(expected_visibility).lower()
        self.expected_fork_parent = str(expected_fork_parent)
        self.account = str(account)
        self._token = str(token)
        self._transport = transport or _default_transport
        self._clock = clock
        self.timeout_s = float(timeout_s)

    def _base_headers(self, *, host: str, send_auth: bool) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "Synapse-Hub-Knowledge/9.1",
        }
        if send_auth and self._token and host == "api.github.com":
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def request_bytes(
        self,
        url: str,
        *,
        method: str = "GET",
        body: bytes | None = None,
        send_auth: bool = True,
    ) -> bytes:
        """Issue bounded HTTPS request following reviewed GitHub redirects without forwarding auth."""
        current_url = url
        origin_host = _validate_host(current_url)
        start = self._clock() if self._clock is not None else None
        for _ in range(MAX_REDIRECTS + 1):
            host = _validate_host(current_url)
            allow_auth = send_auth and (host == origin_host) and (host == "api.github.com")
            remaining = self.timeout_s
            if start is not None and self._clock is not None:
                remaining = self.timeout_s - (self._clock() - start)
                if remaining <= 0.0:
                    raise TimeoutError("GitHub request timeout budget exceeded")
            resp = self._transport(current_url, method, self._base_headers(host=host, send_auth=allow_auth), body, remaining)
            if resp.status in (301, 302, 303, 307, 308):
                loc = resp.headers.get("Location") or resp.headers.get("location") or ""
                if not loc:
                    raise ValueError("Redirect response missing Location header")
                _validate_host(loc)
                current_url = loc
                method = "GET"
                body = None
                continue
            _check_status(resp.status, resp.headers)
            if resp.status >= 400:
                raise RuntimeError(f"GitHub request failed with HTTP {resp.status}")
            return resp.body
        raise RuntimeError("Exceeded maximum allowed GitHub redirects")

    def resolve_authenticated_account(self) -> str:
        """Verify live /user login against pinned account when a token is configured."""
        if not self._token:
            return self.account
        raw = self.request_bytes("https://api.github.com/user", send_auth=True)
        data = json.loads(raw.decode("utf-8"))
        login = str(data.get("login", "") or "") if isinstance(data, dict) else ""
        if self.account and login and login != self.account:
            raise PermissionError(f"GitHub authenticated account mismatch: expected {self.account}, got {login}")
        return login or self.account

    def resolve_binding(self) -> GitHubBinding:
        """Validate live repository ID, owner, visibility, and fork parent against pinned config."""
        url = f"https://api.github.com/repos/{self.expected_owner}/{self.expected_repo}"
        need_auth = self.expected_visibility == "private"
        raw = self.request_bytes(url, send_auth=need_auth)
        data = json.loads(raw.decode("utf-8"))
        repo_id = str(data.get("id", ""))
        if repo_id != self.approved_repo_id:
            raise ValueError(f"GitHub repository_id mismatch: expected {self.approved_repo_id}, got {repo_id}")
        owner = str((data.get("owner") or {}).get("login", ""))
        if owner != self.expected_owner:
            raise ValueError(f"GitHub owner transfer rejected: expected {self.expected_owner}, got {owner}")
        visibility = "private" if data.get("private") is True else "public"
        if visibility != self.expected_visibility:
            raise ValueError(f"GitHub visibility drift rejected: expected {self.expected_visibility}, got {visibility}")
        parent_full = str(((data.get("parent") or {}).get("full_name")) or "")
        if self.expected_fork_parent and parent_full != self.expected_fork_parent:
            raise ValueError(f"GitHub fork parent mismatch: expected {self.expected_fork_parent}, got {parent_full}")
        return GitHubBinding(
            repository_id=repo_id,
            visibility=visibility,
            account=self.account or owner,
            owner=owner,
            repo=str(data.get("name", self.expected_repo)),
            fork_parent=parent_full,
        )

    def preview(self, lesson_ref: str, audience: str) -> dict[str, str]:
        return {"lesson_ref": str(lesson_ref), "audience": str(audience), "provider": "github"}

    def submit(self, card: Any, grant: Any, **kwargs: Any) -> dict[str, Any]:
        from dataclasses import asdict
        from tools.orchestration import network_client

        if all(k in kwargs for k in ("policy", "receipt_dir", "now_utc", "branch")):
            status = network_client.submit_approved_contribution(
                card,
                grant,
                policy=kwargs["policy"],
                provider=self,
                receipt_dir=kwargs["receipt_dir"],
                now_utc=kwargs["now_utc"],
                branch=kwargs["branch"],
                used_digests=kwargs.get("used_digests"),
            )
            return asdict(status)
        binding = self.resolve_binding()
        return {"state": "pending_client_submit", "repository_id": binding.repository_id}

    def pull(self, cursor: FeedCursor) -> dict[str, Any]:
        binding = self.resolve_binding()
        url = f"https://api.github.com/repos/{binding.owner}/{binding.repo}/releases/latest"
        raw = self.request_bytes(url, send_auth=(binding.visibility == "private"))
        data = json.loads(raw.decode("utf-8"))
        assets = data.get("assets", []) if isinstance(data, dict) else []
        tag_name = str(data.get("tag_name", "") or "") if isinstance(data, dict) else ""
        return {
            "repository_id": binding.repository_id,
            "sequence": cursor.sequence,
            "tag_name": tag_name,
            "assets": list(assets) if isinstance(assets, list) else [],
        }

    def withdraw(self, receipt_id: str, grant: Any, **kwargs: Any) -> dict[str, Any]:
        from dataclasses import asdict
        from tools.orchestration import network_client

        _ = grant
        if "policy" in kwargs:
            rcpt = network_client.request_withdrawal(
                receipt_id,
                policy=kwargs["policy"],
                owner_authorized=bool(kwargs.get("owner_authorized", False)),
                sequence=int(kwargs.get("sequence", 1)),
                pr_number=int(kwargs.get("pr_number", 0)),
                remote_pr_state=str(kwargs.get("remote_pr_state", "")),
            )
            return asdict(rcpt)
        binding = self.resolve_binding()
        return {"state": "requested", "receipt_id": str(receipt_id), "repository_id": binding.repository_id}

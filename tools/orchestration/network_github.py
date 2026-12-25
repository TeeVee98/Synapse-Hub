# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""GitHubProvider binding resolution and safe credential-isolated REST transport."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
import shutil
import subprocess
from typing import Any, Callable, Mapping, Sequence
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


_NEXT_LINK_RE = re.compile(r'<([^>]+)>\s*;\s*rel="next"')


def _parse_next_link(link_header: str) -> str | None:
    match = _NEXT_LINK_RE.search(str(link_header or ""))
    return match.group(1).strip() if match else None


def _validate_github_issue_response(data: Any, expected_repo: str) -> dict[str, Any]:
    if not isinstance(data, Mapping):
        raise ValueError("Invalid GitHub issue response payload")
    number = data.get("number")
    html_url = str(data.get("html_url") or "")
    state = str(data.get("state") or "")
    if type(number) is not int or number < 1 or not state:
        raise ValueError("GitHub issue response missing valid number or state")
    parsed_url = urlparse(html_url)
    expected_prefix = f"/{expected_repo}/issues/"
    if parsed_url.scheme != "https" or (parsed_url.hostname or "").lower() != "github.com":
        raise ValueError(f"Unexpected GitHub issue html_url host: {html_url}")
    if not parsed_url.path.lower().startswith(expected_prefix.lower()):
        raise ValueError(f"GitHub issue html_url does not match authorized repository: {html_url}")
    return dict(data)


class GitHubIssuesClient:
    """Isolated GitHub Issues REST client (never reuses lesson-repo tokens or grants)."""

    def __init__(
        self,
        *,
        allowed_repos: frozenset[str],
        token: str | None = None,
        env: Mapping[str, str] | None = None,
        transport: TransportFn | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        normalized = frozenset(r.strip().lower() for r in allowed_repos if r.strip() and "/" in r)
        if not normalized:
            raise ValueError("allowed_repos must contain at least one owner/repo entry")
        self.allowed_repos = normalized
        src = env if env is not None else os.environ
        resolved_token = str(token if token is not None else src.get("SYNAPSE_ISSUE_GITHUB_TOKEN", "")).strip()
        if not resolved_token:
            raise PermissionError("Missing issue-scoped GitHub token (SYNAPSE_ISSUE_GITHUB_TOKEN)")
        self._token = resolved_token
        self._transport = transport or _default_transport
        self.timeout_s = float(timeout_s)

    def _require_repo(self, owner: str, repo: str) -> str:
        full = f"{owner.strip()}/{repo.strip()}"
        if full.lower() not in self.allowed_repos:
            raise PermissionError(f"Repository '{full}' is not in GitHub issues allowlist")
        return full

    def _headers(self) -> dict[str, str]:
        return {
            "Accept": "application/vnd.github+json",
            "User-Agent": "Synapse-Hub-Issues/9.7",
            "Authorization": f"Bearer {self._token}",
        }

    def _request_json(
        self,
        url: str,
        *,
        repo_full: str,
        method: str = "GET",
        payload: Mapping[str, Any] | None = None,
    ) -> tuple[Any, Mapping[str, str]]:
        parsed = urlparse(url)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() != "api.github.com":
            raise ValueError(f"Disallowed GitHub issues endpoint: {url}")
        raw_body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        resp = self._transport(url, method, self._headers(), raw_body, self.timeout_s)
        if resp.status in (301, 302, 303, 307, 308):
            loc = resp.headers.get("Location") or resp.headers.get("location") or ""
            loc_parsed = urlparse(loc)
            repo_prefix = f"/repos/{repo_full}/"
            if (
                loc_parsed.scheme != "https"
                or (loc_parsed.hostname or "").lower() != "api.github.com"
                or not loc_parsed.path.lower().startswith(repo_prefix.lower())
            ):
                raise ValueError(f"Cross-repository redirect rejected: {loc}")
            raise ValueError(f"Unexpected redirect rejected for GitHub issues write/read: {loc}")
        if resp.status in (401, 403):
            raise RuntimeError(f"GitHub Issues API Error [{resp.status}] Permission denied")
        if resp.status in (429, 502, 503, 504):
            raise RuntimeError(f"GitHub Issues API Error [{resp.status}] Throttled")
        if resp.status >= 400:
            raise RuntimeError(f"GitHub Issues API Error [{resp.status}] Request failed")
        return (json.loads(resp.body.decode("utf-8")) if resp.body else {}), resp.headers

    def preview_issue_request(self, owner: str, repo: str, title: str, labels: Sequence[str]) -> dict[str, Any]:
        full = self._require_repo(owner, repo)
        return {
            "offline": True,
            "method": "POST",
            "endpoint": f"/repos/{full}/issues",
            "title": str(title),
            "labels": list(labels),
        }

    def search_issue_by_token(self, owner: str, repo: str, token: str, *, max_pages: int = 5) -> str | None:
        full = self._require_repo(owner, repo)
        url: str | None = f"https://api.github.com/repos/{full}/issues?state=all&per_page=100"
        pages = 0
        while url and pages < max(1, int(max_pages)):
            data, headers = self._request_json(url, repo_full=full, method="GET")
            if not isinstance(data, list):
                raise ValueError("Expected list from GitHub issues search endpoint")
            for item in data:
                validated = _validate_github_issue_response(item, full)
                names = {str(lbl.get("name", "")) for lbl in (validated.get("labels") or ()) if isinstance(lbl, Mapping)}
                if token in names:
                    return f"{full}#{validated['number']}"
            link_hdr = headers.get("Link") or headers.get("link") or ""
            next_url = _parse_next_link(link_hdr)
            if next_url:
                nxt = urlparse(next_url)
                if nxt.scheme != "https" or (nxt.hostname or "").lower() != "api.github.com" or not nxt.path.lower().startswith(f"/repos/{full.lower()}/"):
                    raise ValueError(f"Cross-repository redirect rejected in Link header: {next_url}")
            url = next_url
            pages += 1
        return None

    def create_issue(self, owner: str, repo: str, title: str, body: str, labels: Sequence[str]) -> dict[str, Any]:
        full = self._require_repo(owner, repo)
        url = f"https://api.github.com/repos/{full}/issues"
        data, _ = self._request_json(url, repo_full=full, method="POST", payload={"title": title, "body": body, "labels": list(labels)})
        return _validate_github_issue_response(data, full)

    def get_issue(self, owner: str, repo: str, number: int) -> dict[str, Any]:
        full = self._require_repo(owner, repo)
        data, _ = self._request_json(f"https://api.github.com/repos/{full}/issues/{int(number)}", repo_full=full, method="GET")
        return _validate_github_issue_response(data, full)

    def update_issue_state(self, owner: str, repo: str, number: int, state: str) -> dict[str, Any]:
        full = self._require_repo(owner, repo)
        if state not in ("open", "closed"):
            raise ValueError(f"Unsupported GitHub issue state: {state}")
        data, _ = self._request_json(
            f"https://api.github.com/repos/{full}/issues/{int(number)}",
            repo_full=full,
            method="PATCH",
            payload={"state": state},
        )
        return _validate_github_issue_response(data, full)

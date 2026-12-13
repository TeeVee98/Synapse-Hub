# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Protected, bounded issue transports with no redirects or implicit credentials."""

from __future__ import annotations
import base64
from http.client import HTTPSConnection, HTTPException
import json
import os
import re
from typing import Any, Callable
from urllib.parse import urlencode
from tools.report.flaky_outbox import IssueDraft, DeliveryError, deliver

Transport = Callable[[str, str, dict[str, Any] | None], Any]


def protected_transport(provider: str) -> Transport:
    if provider == "github":
        host = "api.github.com"
        auth = "Bearer " + os.environ["GITHUB_TOKEN"]
    elif provider == "jira":
        host = os.environ["SYNAPSE_JIRA_HOST"]
        if not re.fullmatch(r"[A-Za-z0-9.-]+", host):
            raise ValueError("Invalid Jira host")
        raw = os.environ["JIRA_EMAIL"] + ":" + os.environ["JIRA_API_TOKEN"]
        auth = "Basic " + base64.b64encode(raw.encode()).decode()
    else:
        raise ValueError("Unknown tracker")

    def request(method: str, path: str, payload: dict[str, Any] | None) -> Any:
        conn = HTTPSConnection(host, timeout=5)
        try:
            headers = {
                "Authorization": auth,
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "Synapse-Hub",
            }
            conn.request(method, path, json.dumps(payload).encode() if payload else None, headers)
            response = conn.getresponse()
            if not 200 <= response.status < 300:
                retry = response.getheader("Retry-After") or "60"
                raise DeliveryError(
                    status=response.status, retry_after=int(retry) if retry.isdigit() and len(retry) < 8 else 60
                )
            data = response.read(2_097_153)
            if len(data) > 2_097_152:
                raise DeliveryError("Response too large")
            return json.loads(data) if data else {}
        except (HTTPException, ValueError, OSError, RecursionError):
            raise DeliveryError() from None
        finally:
            conn.close()

    return request


class IssueTracker:
    def __init__(self, provider: str, destination: str, request: Transport):
        pattern = {"github": r"[A-Za-z0-9_-]+/[A-Za-z0-9_-][A-Za-z0-9_.-]*", "jira": r"[A-Z][A-Z0-9_]*"}.get(provider)
        if not pattern or not re.fullmatch(pattern, destination):
            raise ValueError("Invalid destination")
        self.github = provider == "github"
        self.destination = destination
        self.provider = provider
        self.request = request
        self.path = f"/repos/{destination}/issues" if self.github else "/rest/api/2/issue"

    def _read(self, path: str) -> Any:
        for attempt in range(3):
            try:
                return self.request("GET", path, None)
            except DeliveryError as exc:
                if exc.status not in (0, 502, 503, 504) or attempt == 2:
                    raise
        raise DeliveryError()

    def find(self, key: str) -> list[str]:
        if not re.fullmatch("[0-9a-f]{64}", key):
            raise ValueError("Invalid marker")
        marker = "synapse-" + key
        matches = set()
        cursor = ""
        for page in range(1, 21):
            if self.github:
                data = self._read(self.path + f"?state=all&per_page=100&page={page}")
                if not isinstance(data, list):
                    raise DeliveryError()
                for row in data:
                    if not isinstance(row, dict) or type(row.get("number")) is not int:
                        raise DeliveryError()
                    body = row.get("body")
                    if body is not None and not isinstance(body, str):
                        raise DeliveryError()
                    if "pull_request" not in row and marker in (body or "").splitlines():
                        matches.add(str(row["number"]))
                if len(data) < 100:
                    return sorted(matches)
            else:
                query = {
                    "jql": f'project = "{self.destination}" AND labels = "{marker}"',
                    "maxResults": "100",
                    "fields": "key",
                }
                if cursor:
                    query["nextPageToken"] = cursor
                data = self._read("/rest/api/3/search/jql?" + urlencode(query))
                if not isinstance(data, dict) or not isinstance(data.get("issues"), list):
                    raise DeliveryError()
                for issue in data["issues"]:
                    if not isinstance(issue, dict) or not re.fullmatch(
                        self.destination + r"-[0-9]+", str(issue.get("key"))
                    ):
                        raise DeliveryError()
                    matches.add(issue["key"])
                next_token = data.get("nextPageToken")
                cursor = next_token if isinstance(next_token, str) else ""
                if not cursor:
                    if data.get("isLast") is False or data.get("total", 0) > len(matches):
                        raise DeliveryError()
                    return sorted(matches)
        raise DeliveryError("Incomplete issue lookup")

    def create(self, draft: IssueDraft) -> str:
        if (draft.provider, draft.destination) != (self.provider, self.destination):
            raise DeliveryError("Tracker changed")
        body = (
            {"title": draft.title, "body": draft.body}
            if self.github
            else {
                "fields": {
                    "project": {"key": self.destination},
                    "summary": draft.title,
                    "description": draft.body,
                    "issuetype": {"name": "Bug"},
                    "labels": ["synapse-" + draft.dedupe_key],
                }
            }
        )
        result = self.request("POST", self.path, body)
        if not isinstance(result, dict):
            raise DeliveryError()
        ref = str(result.get("number" if self.github else "key"))
        self._validate(ref)
        return ref

    def _validate(self, ref: str) -> None:
        if not re.fullmatch(r"[0-9]+" if self.github else self.destination + r"-[0-9]+", ref):
            raise DeliveryError()

    def update(self, ref: str, draft: IssueDraft) -> None:
        self._validate(ref)
        suffix = "comments" if self.github else "comment"
        self.request("POST", f"{self.path}/{ref}/{suffix}", {"body": draft.body})


def dispatch_issue(draft: IssueDraft, dry_run: bool = True) -> str | None:
    if dry_run:
        return None
    return deliver(IssueTracker(draft.provider, draft.destination, protected_transport(draft.provider)), draft, False)

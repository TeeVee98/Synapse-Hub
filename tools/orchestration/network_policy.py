# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Sharing policy, immutable repository identity, and Local/GitHub KnowledgeProvider registry."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, runtime_checkable

ALLOWED_MODES: frozenset[str] = frozenset({"private", "organization", "community"})
ALLOWED_PROVIDERS: frozenset[str] = frozenset({"local", "github"})


@dataclass(frozen=True)
class RepositoryIdentity:
    """Immutable identity binding a knowledge repository to owner and visibility."""

    repository_id: str
    owner: str
    repo: str
    visibility: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}"


@dataclass(frozen=True)
class SharingPolicy:
    """Resolved sharing policy defaulting to Private with independent receive/contribute grants."""

    mode: str
    receive: bool
    contribute: bool
    policy_epoch: int
    audience_repo_id: str = ""
    provider: str = "local"
    managed_disabled: bool = False


@dataclass(frozen=True)
class FeedCursor:
    """Project-scoped pull cursor tracking verified release sequence and digest."""

    audience: str
    repository_id: str
    domain: str
    sequence: int
    checkpoint_digest: str


@runtime_checkable
class KnowledgeProvider(Protocol):
    """Protocol implemented by LocalProvider and GitHubProvider."""

    def preview(self, lesson_ref: str, audience: str) -> Any: ...
    def submit(self, card: Any, grant: Any) -> Any: ...
    def pull(self, cursor: FeedCursor) -> Any: ...
    def withdraw(self, receipt_id: str, grant: Any) -> Any: ...


class LocalProvider:
    """Offline default provider denying all remote transport operations."""

    def preview(self, lesson_ref: str, audience: str) -> dict[str, str]:
        return {"lesson_ref": str(lesson_ref), "audience": str(audience), "provider": "local"}

    def submit(self, card: Any, grant: Any) -> Any:
        raise PermissionError("LocalProvider denies remote submit transport operations")

    def pull(self, cursor: FeedCursor) -> Any:
        raise PermissionError("LocalProvider denies remote pull transport operations")

    def withdraw(self, receipt_id: str, grant: Any) -> Any:
        raise PermissionError("LocalProvider denies remote withdraw transport operations")


class RecordingFakeProvider:
    """In-memory test double recording provider calls for conformance checks."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def preview(self, lesson_ref: str, audience: str) -> dict[str, str]:
        self.calls.append(("preview", (lesson_ref, audience)))
        return {"lesson_ref": str(lesson_ref), "audience": str(audience), "provider": "github"}

    def submit(self, card: Any, grant: Any) -> dict[str, Any]:
        self.calls.append(("submit", (card, grant)))
        return {"state": "submitted"}

    def pull(self, cursor: FeedCursor) -> dict[str, Any]:
        self.calls.append(("pull", (cursor,)))
        return {"sequence": cursor.sequence}

    def withdraw(self, receipt_id: str, grant: Any) -> dict[str, Any]:
        self.calls.append(("withdraw", (receipt_id, grant)))
        return {"state": "requested"}


def _private_default(epoch: int = 1, managed_disabled: bool = False) -> SharingPolicy:
    return SharingPolicy(
        mode="private",
        receive=False,
        contribute=False,
        policy_epoch=max(1, epoch),
        audience_repo_id="",
        provider="local",
        managed_disabled=managed_disabled,
    )


def resolve_sharing_policy(raw: Mapping[str, Any] | None) -> SharingPolicy:
    """Resolve untrusted or missing settings fail-closed to Private."""
    if not isinstance(raw, Mapping):
        return _private_default()
    epoch_raw = raw.get("policy_epoch", 1)
    epoch = int(epoch_raw) if (not isinstance(epoch_raw, bool) and isinstance(epoch_raw, int) and epoch_raw >= 1) else 1
    managed_off = raw.get("managed_disabled") is True
    if managed_off or raw.get("opt_out") is True:
        return _private_default(epoch=epoch, managed_disabled=managed_off)
    mode = str(raw.get("mode", "private") or "private").strip().lower()
    if mode not in ALLOWED_MODES or mode == "private":
        return _private_default(epoch=epoch)
    provider = str(raw.get("provider", "local") or "local").strip().lower()
    if provider not in ALLOWED_PROVIDERS:
        return _private_default(epoch=epoch)
    repo_id = str(raw.get("audience_repo_id", "") or "").strip()
    if mode == "organization" and not repo_id:
        return _private_default(epoch=epoch)
    receive = raw.get("receive") is True
    contribute = raw.get("contribute") is True
    if not receive and not contribute:
        return _private_default(epoch=epoch)
    return SharingPolicy(
        mode=mode,
        receive=receive,
        contribute=contribute,
        policy_epoch=epoch,
        audience_repo_id=repo_id,
        provider=provider if provider == "github" else "local",
        managed_disabled=False,
    )


def can_receive(policy: SharingPolicy) -> bool:
    """Return True only when policy permits remote pack downloads."""
    return (
        not policy.managed_disabled
        and policy.mode in ("organization", "community")
        and policy.receive is True
        and policy.provider == "github"
    )


def can_contribute(policy: SharingPolicy) -> bool:
    """Return True only when policy permits explicit contribution workflows."""
    return (
        not policy.managed_disabled
        and policy.mode in ("organization", "community")
        and policy.contribute is True
        and policy.provider == "github"
    )


def build_provider_registry(
    *,
    github_provider: KnowledgeProvider | None = None,
    extra_providers: Mapping[str, KnowledgeProvider] | None = None,
) -> dict[str, KnowledgeProvider]:
    """Build explicit registry containing only approved local and optional github providers."""
    if extra_providers:
        unknown = sorted(set(extra_providers) - ALLOWED_PROVIDERS)
        if unknown:
            raise ValueError(f"Unknown knowledge provider(s): {', '.join(unknown)}")
    registry: dict[str, KnowledgeProvider] = {"local": LocalProvider()}
    if github_provider is not None:
        registry["github"] = github_provider
    if extra_providers:
        registry.update(extra_providers)
    return registry


def select_provider(policy: SharingPolicy, registry: Mapping[str, KnowledgeProvider]) -> KnowledgeProvider:
    """Select approved provider from trusted registry, keeping Private strictly local."""
    if policy.provider not in ALLOWED_PROVIDERS:
        raise ValueError(f"Unknown knowledge provider: {policy.provider}")
    if policy.managed_disabled or policy.mode == "private" or (not policy.receive and not policy.contribute):
        return registry["local"]
    if policy.provider not in registry:
        raise ValueError(f"Configured provider unavailable: {policy.provider}")
    return registry[policy.provider]

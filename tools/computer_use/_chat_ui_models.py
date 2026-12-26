# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""Value objects, validators, and voice intent staging for chat_ui."""

from __future__ import annotations

from dataclasses import dataclass
import re
import secrets
from typing import Optional
from urllib.parse import urlsplit

from tools.computer_use.contracts import CuMode
from tools.computer_use.session_daemon import _safe_input


class Rejected(ValueError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def _segment(name: str) -> None:
    if not name or name.startswith(".") or re.search(r"[/\\:\x00-\x1f]", name):
        raise Rejected(403, "Invalid filename")


def _web_url(url: str) -> None:
    if not url:
        return
    parsed = urlsplit(url)
    if parsed.port == 0 or parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
        raise Rejected(400, "Use an HTTP or HTTPS URL without credentials")
    if not _safe_input(url) or re.search(r"[\s\\]", url):
        raise Rejected(400, "Unsafe URL")


@dataclass(frozen=True)
class VoiceIntent:
    """Reviewable push-to-talk transcript draft requiring confirmation before dispatch."""

    language: str
    draft_id: str
    final: bool
    confirmed: bool
    transcript: str = ""


def stage_voice_intent(
    *,
    language: str,
    transcript: str,
    final: bool,
    mic_granted: bool,
    cancelled: bool = False,
) -> VoiceIntent:
    """Stage a bounded VI/EN transcript without launching automated input."""
    if cancelled:
        raise InterruptedError("Voice capture cancelled")
    if not mic_granted:
        raise PermissionError("Denied microphone permission")
    if language not in ("vi", "en"):
        raise ValueError("Unsupported voice language")
    clean = (transcript or "").strip()
    if not clean:
        raise ValueError("Empty silence transcript rejected")
    return VoiceIntent(
        language=language,
        draft_id=secrets.token_hex(8),
        final=bool(final),
        confirmed=False,
        transcript=clean[:16000],
    )


def confirm_voice_intent(
    intent: VoiceIntent,
    *,
    user_confirmed: bool,
    edited_text: Optional[str] = None,
) -> tuple[VoiceIntent, str]:
    """Require final transcript and explicit confirmation before routing to goal handler."""
    if not intent.final:
        raise ValueError("Cannot dispatch partial speech before final transcript")
    if not user_confirmed:
        raise ValueError("Explicit confirmation required for voice intent")
    text = (intent.transcript if edited_text is None else edited_text).strip()
    if not text:
        raise ValueError("Confirmed voice text cannot be empty")
    confirmed = VoiceIntent(
        language=intent.language,
        draft_id=intent.draft_id,
        final=True,
        confirmed=True,
        transcript=text[:16000],
    )
    return confirmed, confirmed.transcript


@dataclass(frozen=True)
class PanelRoundTrip:
    """Shared compact/full Studio state cursor linking run ownership, route, and pending approval."""

    run_seq: int
    route: str
    cursor: int
    pending_id: Optional[str] = None


@dataclass(frozen=True)
class Run:
    goal: str
    url: str
    source: str
    mode: CuMode
    turns: int
    testcase: Optional[str]


@dataclass(frozen=True)
class RunView:
    """Sanitized live execution timing and outcome snapshot exposed to Studio."""

    run_seq: int
    phase: str
    first_action_ms: Optional[float]
    verify_ms: Optional[float]
    outcome: str

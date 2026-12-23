# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Pluggable Vietnamese-first STT providers using pure-stdlib HTTP."""

from __future__ import annotations

import io
import json
import os
import time
import urllib.error
import urllib.request
import wave
from typing import Callable, Dict, Optional
from urllib.parse import urlparse

from tools.computer_use.contracts import CuTranscriptDTO

MAX_TALK_S: int = 120
DEFAULT_QA_INITIAL_PROMPT: str = (
    "Synapse Hub QA automation: Playwright, pytest, Excel, Jira, GitHub, locator, test case, bug report."
)

HttpJsonTransport = Callable[[str, Dict[str, str], bytes, float], Dict[str, object]]


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Fail closed on HTTP redirects to prevent SSRF off loopback."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        raise ValueError(f"HTTP redirect rejected for STT safety (code={code})")


def _validate_loopback_url(endpoint_url: str) -> str:
    """Allow strictly http://127.0.0.1:<port>/... or http://localhost:<port>/..."""
    parsed = urlparse((endpoint_url or "").strip())
    if parsed.scheme != "http":
        raise ValueError("Loopback whisper.cpp endpoint must use http:// scheme")
    host = (parsed.hostname or "").lower()
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise ValueError(f"Loopback STT rejects non-loopback host: '{host}'")
    return endpoint_url.strip()


def _wrap_wav(pcm16: bytes, sample_rate: int) -> bytes:
    """Wrap mono signed PCM16 bytes in a minimal WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16)
    return buf.getvalue()


def _build_multipart(fields: Dict[str, str], file_bytes: bytes) -> tuple[bytes, str]:
    """Build deterministic multipart/form-data payload using stdlib only."""
    boundary = "----SynapseCuSttBoundary7MA4YWxkTrZu0gW"
    parts: list[bytes] = []
    for key, val in fields.items():
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
                f"{val}\r\n"
            ).encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
            f"Content-Type: audio/wav\r\n\r\n"
        ).encode("utf-8")
    )
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _default_no_proxy_transport(
    url: str,
    headers: Dict[str, str],
    body: bytes,
    timeout: float,
) -> Dict[str, object]:
    """Execute HTTP POST via stdlib with proxies and redirects disabled."""
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _NoRedirectHandler(),
    )
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with opener.open(req, timeout=timeout) as resp:  # nosec B310
        raw = resp.read().decode("utf-8")
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("STT endpoint returned non-object JSON payload")
    return parsed


def _enforce_audio_limit(pcm16: bytes, sample_rate: int) -> None:
    """Reject PCM16 payloads exceeding MAX_TALK_S seconds."""
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")
    max_bytes = MAX_TALK_S * sample_rate * 2
    if len(pcm16) > max_bytes:
        raise ValueError(f"Audio payload exceeds MAX_TALK_S={MAX_TALK_S}s limit")


class LoopbackWhisperCppSTT:
    """Strict loopback whisper.cpp HTTP STT client forwarding Vietnamese language hint."""

    def __init__(
        self,
        *,
        endpoint_url: str = "http://127.0.0.1:8178/inference",
        timeout_s: float = 15.0,
        transport: Optional[HttpJsonTransport] = None,
    ) -> None:
        self.endpoint_url = _validate_loopback_url(endpoint_url)
        self.timeout_s = max(1.0, timeout_s)
        self._transport: HttpJsonTransport = transport or _default_no_proxy_transport

    async def transcribe(
        self,
        pcm16: bytes,
        sample_rate: int,
        *,
        language: str = "vi",
        initial_prompt: str = "",
    ) -> CuTranscriptDTO:
        """Transcribe PCM16 audio via loopback whisper.cpp server."""
        _enforce_audio_limit(pcm16, sample_rate)
        lang = (language or "vi").strip() or "vi"
        if not pcm16:
            return CuTranscriptDTO(
                text="",
                language=lang,
                backend="whisper_cpp_loopback",
                tail_latency_ms=0.0,
                used_early_transcript=False,
            )
        prompt = (initial_prompt or DEFAULT_QA_INITIAL_PROMPT).strip()
        wav_bytes = _wrap_wav(pcm16, sample_rate)
        body, content_type = _build_multipart(
            {
                "language": lang,
                "prompt": prompt,
                "response_format": "json",
            },
            wav_bytes,
        )
        t0 = time.perf_counter()
        payload = self._transport(
            self.endpoint_url,
            {"Content-Type": content_type},
            body,
            self.timeout_s,
        )
        text = str(payload.get("text", "")).strip()
        return CuTranscriptDTO(
            text=text,
            language=lang,
            backend="whisper_cpp_loopback",
            tail_latency_ms=(time.perf_counter() - t0) * 1000.0,
            used_early_transcript=False,
        )


class CloudHttpSTT:
    """Opt-in HTTPS STT client reading credentials strictly from env vars."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        api_key_env: str,
        model: str = "whisper-1",
        timeout_s: float = 20.0,
        transport: Optional[HttpJsonTransport] = None,
    ) -> None:
        parsed = urlparse((endpoint_url or "").strip())
        if parsed.scheme != "https":
            raise ValueError("CloudHttpSTT endpoint must use https:// scheme")
        self.endpoint_url = endpoint_url.strip()
        self.api_key_env = api_key_env.strip()
        self.model = model.strip() or "whisper-1"
        self.timeout_s = max(1.0, timeout_s)
        self._transport: HttpJsonTransport = transport or _default_no_proxy_transport

    async def transcribe(
        self,
        pcm16: bytes,
        sample_rate: int,
        *,
        language: str = "vi",
        initial_prompt: str = "",
    ) -> CuTranscriptDTO:
        """Transcribe PCM16 audio via HTTPS Whisper-compatible endpoint."""
        _enforce_audio_limit(pcm16, sample_rate)
        lang = (language or "vi").strip() or "vi"
        if not pcm16:
            return CuTranscriptDTO(
                text="",
                language=lang,
                backend="cloud_http_stt",
                tail_latency_ms=0.0,
                used_early_transcript=False,
            )
        token = os.environ.get(self.api_key_env, "").strip()
        if not token:
            raise ValueError(f"Missing STT credential env var: '{self.api_key_env}'")
        prompt = (initial_prompt or DEFAULT_QA_INITIAL_PROMPT).strip()
        wav_bytes = _wrap_wav(pcm16, sample_rate)
        body, content_type = _build_multipart(
            {
                "model": self.model,
                "language": lang,
                "prompt": prompt,
                "response_format": "json",
            },
            wav_bytes,
        )
        t0 = time.perf_counter()
        payload = self._transport(
            self.endpoint_url,
            {
                "Content-Type": content_type,
                "Authorization": f"Bearer {token}",
            },
            body,
            self.timeout_s,
        )
        text = str(payload.get("text", "")).strip()
        return CuTranscriptDTO(
            text=text,
            language=lang,
            backend="cloud_http_stt",
            tail_latency_ms=(time.perf_counter() - t0) * 1000.0,
            used_early_transcript=False,
        )

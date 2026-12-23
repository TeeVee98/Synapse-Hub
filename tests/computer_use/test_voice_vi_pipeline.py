# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Unit tests for M6 Vietnamese voice QA pipeline (EnergyVAD, EarlyTranscriber, STT)."""

from __future__ import annotations

import asyncio
import importlib
from pathlib import Path
import struct
from types import ModuleType
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
VAD_PATH = REPO_ROOT / "tools" / "computer_use" / "voice" / "vad.py"
STT_PATH = REPO_ROOT / "tools" / "computer_use" / "voice" / "stt_providers.py"


def _load_vad() -> ModuleType:
    assert VAD_PATH.is_file(), f"Missing module: {VAD_PATH}"
    return importlib.import_module("tools.computer_use.voice.vad")


def _load_stt() -> ModuleType:
    assert STT_PATH.is_file(), f"Missing module: {STT_PATH}"
    return importlib.import_module("tools.computer_use.voice.stt_providers")


def _pcm16_frame(amplitude: int, samples: int = 320) -> bytes:
    """Create a 20ms @ 16kHz signed PCM16 frame."""
    return struct.pack(f"<{samples}h", *([amplitude] * samples))


def test_voice_vi_positive_vad_early_transcriber_and_language_hint() -> None:
    """Positive: VAD detects speech/end-of-utterance and STT always forwards language=vi + prompt."""
    vad_mod = _load_vad()
    stt_mod = _load_stt()

    vad = vad_mod.EnergyVAD(sample_rate=16000, frame_ms=20)
    # 5 quiet frames, 6 speech frames, 20 silence frames -> speech ends
    for _ in range(5):
        assert vad.process_frame(_pcm16_frame(10)) == "silence"
    speech_events = [vad.process_frame(_pcm16_frame(4000)) for _ in range(6)]
    assert "speech" in speech_events

    end_events = [vad.process_frame(_pcm16_frame(5)) for _ in range(30)]
    assert "speech_end" in end_events

    early = vad_mod.EarlyTranscriber(pause_ms=250)
    assert early.should_prefetch(silence_ms=100, has_speech=True) is False
    assert early.should_prefetch(silence_ms=260, has_speech=True) is True
    assert early.should_prefetch(silence_ms=300, has_speech=False) is False

    captured: list[dict[str, object]] = []

    def fake_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> dict[str, object]:
        captured.append({"url": url, "headers": headers, "body": body, "timeout": timeout})
        return {"text": "chay lai test dang nhap"}

    provider = stt_mod.LoopbackWhisperCppSTT(
        endpoint_url="http://127.0.0.1:8178/inference",
        transport=fake_transport,
    )
    dto = asyncio.run(
        provider.transcribe(_pcm16_frame(2000, samples=1600), 16000, language="vi")
    )
    assert dto.text == "chay lai test dang nhap"
    assert dto.language == "vi"
    assert len(captured) == 1
    body_bytes = captured[0]["body"]
    assert isinstance(body_bytes, bytes)
    assert b"vi" in body_bytes
    assert b"Playwright" in body_bytes or b"pytest" in body_bytes


def test_voice_vi_negative_rejects_non_loopback_and_redirect() -> None:
    """Negative: LoopbackWhisperCppSTT rejects remote URLs and proxy/redirect smuggling."""
    stt_mod = _load_stt()

    with pytest.raises(ValueError):
        stt_mod.LoopbackWhisperCppSTT(endpoint_url="https://evil.example/inference")

    with pytest.raises(ValueError):
        stt_mod.LoopbackWhisperCppSTT(endpoint_url="http://0.0.0.0:8178/inference")

    with pytest.raises(ValueError):
        stt_mod.LoopbackWhisperCppSTT(endpoint_url="http://127.0.0.1.evil.com/inference")

    cloud = stt_mod.CloudHttpSTT(
        endpoint_url="https://api.example.com/v1/audio/transcriptions",
        api_key_env="SYNAPSE_TEST_MISSING_STT_KEY",
    )
    with pytest.raises(ValueError):
        asyncio.run(cloud.transcribe(_pcm16_frame(1000, samples=160), 16000, language="vi"))


def test_voice_vi_boundary_oversized_audio_empty_and_noise_escape() -> None:
    """Boundary: rejects >120s audio, handles empty audio cleanly, escapes sustained noise."""
    vad_mod = _load_vad()
    stt_mod = _load_stt()

    provider = stt_mod.LoopbackWhisperCppSTT(endpoint_url="http://127.0.0.1:8178/inference")
    empty_dto = asyncio.run(provider.transcribe(b"", 16000, language="vi"))
    assert empty_dto.text == ""
    assert empty_dto.language == "vi"

    # 121 seconds @ 16kHz PCM16 mono = 121 * 16000 * 2 bytes
    oversized = b"\x00" * (121 * 16000 * 2)
    with pytest.raises(ValueError):
        asyncio.run(provider.transcribe(oversized, 16000, language="vi"))

    # Sustained moderate noise should trigger noise_escape reset rather than stuck speech
    vad = vad_mod.EnergyVAD(sample_rate=16000, frame_ms=20, noise_escape_frames=10)
    states = [vad.process_frame(_pcm16_frame(2500)) for _ in range(15)]
    assert "noise_escape" in states


def test_voice_vi_cli_resilience_cloud_payload_and_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Resilience & Contract: CloudHttpSTT sends language=vi & initial_prompt with no static sleep."""
    stt_mod = _load_stt()
    assert stt_mod.MAX_TALK_S == 120

    seen: list[bytes] = []

    def fake_transport(_url: str, _headers: dict[str, str], body: bytes, _timeout: float) -> dict[str, object]:
        seen.append(body)
        return {"text": "xuat bao cao Excel"}

    monkeypatch.setenv("SYNAPSE_TEST_STT_ENV", "stub-runtime-token")
    cloud = stt_mod.CloudHttpSTT(
        endpoint_url="https://api.example.com/v1/audio/transcriptions",
        api_key_env="SYNAPSE_TEST_STT_ENV",
        transport=fake_transport,
    )
    dto = asyncio.run(
        cloud.transcribe(_pcm16_frame(2500, samples=1600), 16000, language="vi", initial_prompt="Jira Playwright")
    )
    assert dto.text == "xuat bao cao Excel"
    assert dto.language == "vi"
    assert len(seen) == 1
    assert b'name="language"' in seen[0]
    assert b"vi" in seen[0]
    assert b"Jira Playwright" in seen[0]

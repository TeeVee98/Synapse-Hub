# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Zero-dependency EnergyVAD (with noise escape) and EarlyTranscriber lookahead."""

from __future__ import annotations

import array
import math
from typing import Literal

VadEvent = Literal["silence", "speech", "speech_end", "noise_escape"]


def pcm16_rms(frame: bytes) -> float:
    """Compute RMS amplitude for signed little-endian PCM16 samples."""
    if len(frame) < 2:
        return 0.0
    usable = len(frame) - (len(frame) % 2)
    samples = array.array("h")
    samples.frombytes(frame[:usable])
    if not samples:
        return 0.0
    acc = sum(float(s) * float(s) for s in samples)
    return math.sqrt(acc / float(len(samples)))


class EnergyVAD:
    """Adaptive RMS energy VAD inspired by Freefall's Voice Activity Detector."""

    def __init__(
        self,
        *,
        sample_rate: int = 16000,
        frame_ms: int = 20,
        min_threshold: float = 350.0,
        start_frames: int = 3,
        end_silence_ms: int = 350,
        noise_escape_frames: int = 600,
    ) -> None:
        self.sample_rate = max(8000, sample_rate)
        self.frame_ms = max(5, frame_ms)
        self.min_threshold = max(1.0, min_threshold)
        self.start_frames = max(1, start_frames)
        self.end_silence_frames = max(1, int(math.ceil(end_silence_ms / float(self.frame_ms))))
        self.noise_escape_frames = max(self.start_frames + 1, noise_escape_frames)

        self._noise_floor = 50.0
        self._in_speech = False
        self._above_run = 0
        self._below_run = 0
        self._speech_run = 0

    def reset(self) -> None:
        """Reset transient utterance counters while keeping noise floor estimate."""
        self._in_speech = False
        self._above_run = 0
        self._below_run = 0
        self._speech_run = 0

    def process_frame(self, pcm16_frame: bytes) -> VadEvent:
        """Consume one PCM16 frame and emit VAD lifecycle events."""
        rms = pcm16_rms(pcm16_frame)
        threshold = max(self.min_threshold, self._noise_floor * 3.0)

        if rms >= threshold:
            self._above_run += 1
            self._below_run = 0
            if not self._in_speech and self._above_run >= self.start_frames:
                self._in_speech = True
                self._speech_run = self._above_run
                return "speech"
            if self._in_speech:
                self._speech_run += 1
                if self._speech_run >= self.noise_escape_frames:
                    self._noise_floor = max(self._noise_floor, rms * 0.9)
                    self.reset()
                    return "noise_escape"
                return "speech"
            return "silence"

        # Below threshold
        self._above_run = 0
        if not self._in_speech:
            self._noise_floor = (0.95 * self._noise_floor) + (0.05 * rms)
            return "silence"

        self._below_run += 1
        self._speech_run += 1
        if self._below_run >= self.end_silence_frames:
            self.reset()
            return "speech_end"
        return "speech"


class EarlyTranscriber:
    """Pause-lookahead trigger enabling early STT prefetch before utterance closes."""

    def __init__(self, *, pause_ms: int = 250) -> None:
        self.pause_ms = max(50, pause_ms)

    def should_prefetch(self, *, silence_ms: int, has_speech: bool) -> bool:
        """Return True once trailing silence hits the lookahead window after speech."""
        if not has_speech:
            return False
        return silence_ms >= self.pause_ms

#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""DSPy 3.5.0 reference pattern: typed dspy.Image + dspy.History multimodal QA signature."""

from __future__ import annotations

from typing import Dict, List


def build_multimodal_qa_signature() -> object:
    """Defines a DSPy 3.5.0 signature accepting visual evidence + multi-turn conversation history."""
    import dspy  # type: ignore[import-not-found]

    class VisualDefectVerifier(dspy.Signature):
        """Verify UI screenshot defect against prior investigation history without hallucinating."""

        screenshot: dspy.Image = dspy.InputField(desc="Captured UI screenshot under inspection.")
        history: dspy.History = dspy.InputField(desc="Prior QA triage turns.")
        question: str = dspy.InputField(desc="Current verification assertion question.")
        verdict: str = dspy.OutputField(desc="PASS, FAIL, or ABSTAIN if evidence is insufficient.")
        evidence: str = dspy.OutputField(desc="Exact visual detail observed in the screenshot.")

    return VisualDefectVerifier


def append_history_turn(prior_messages: List[Dict[str, str]], question: str, verdict: str) -> object:
    """Constructs an immutable next-turn dspy.History payload for multi-turn evaluation."""
    import dspy  # type: ignore[import-not-found]

    return dspy.History(messages=[*prior_messages, {"question": question, "verdict": verdict}])

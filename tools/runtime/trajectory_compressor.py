#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
tools/runtime/trajectory_compressor.py — Tier 4 Trajectory & Observation Compressor
-----------------------------------------------------------------------------------
Prevents O(N^2) trajectory explosion across multi-turn agent loops by automatically
masking verbose tool observations from earlier turns (T <= current_turn - 2).

Key Mechanics:
  1. Offloads raw tool stdout/reads to disk: `.synapse/observations/<tool_call_id>.log`.
  2. Substitutes historical tool outputs with high-signal, 1-line Pointer Masks:
     `[Observation Masked: read_file('auth.ts') -> 220 lines. Raw: file://.synapse/observations/123.log]`
  3. Preserves full raw diagnostic provenance on disk while cutting context bloat by 80–90%.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import io
import sys
from typing import Any, Dict, List, Tuple

# Enforce UTF-8 stdout encoding
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.core.token_estimator import estimate_with_provenance

DEFAULT_LOG_DIR = os.path.join(_REPO_ROOT, ".synapse", "observations")

_HIGH_PRIORITY_FAILURE_RE = re.compile(
    r"\b(?:traceback|assertionerror|exception|typeerror|valueerror|keyerror|runtimeerror|timeout)\b",
    re.IGNORECASE,
)
_GENERAL_FAILURE_RE = re.compile(
    r"(?:\b(?:fail(?:ed|ure)?|error|fatal|panic)\b|\bexit\s+code\s+[1-9]\d*\b)",
    re.IGNORECASE,
)


class TrajectoryCompressor:
    """Compresses agent trajectories and tool observations to maintain O(1) context scaling."""

    MAX_INLINE_LINES = 15
    MAX_INLINE_CHARS = 400

    @classmethod
    def ensure_storage_dir(cls, log_dir: str = DEFAULT_LOG_DIR) -> str:
        os.makedirs(log_dir, exist_ok=True)
        return log_dir

    @classmethod
    def _summarize_observation(cls, raw_output: str, lines: List[str]) -> str:
        """Extracts prioritized failure diagnostics before falling back to pass/line-count summaries."""
        high_line = next((line.strip() for line in lines if _HIGH_PRIORITY_FAILURE_RE.search(line)), "")
        if high_line:
            return f"FAIL: {high_line[:100]}"
        gen_line = next((line.strip() for line in lines if _GENERAL_FAILURE_RE.search(line)), "")
        if gen_line:
            return f"FAIL: {gen_line[:100]}"
        if _GENERAL_FAILURE_RE.search(raw_output):
            return "FAIL: Execution failed"
        if re.search(r"\bpass(?:ed)?\b", raw_output, re.IGNORECASE):
            return "Execution passed"
        return f"{len(lines)} lines extracted"

    @classmethod
    def mask_tool_observation(
        cls,
        tool_name: str,
        tool_args: Dict[str, Any],
        raw_output: str,
        turn_index: int = 1,
        log_dir: str = DEFAULT_LOG_DIR
    ) -> Dict[str, Any]:
        """
        Evaluates a tool output. If exceeding line/char threshold, saves raw output to disk
        and returns an ultra-compact pointer mask with unified tokenizer provenance.
        """
        lines = raw_output.splitlines()
        char_count = len(raw_output)
        raw_prov = estimate_with_provenance(raw_output)

        if len(lines) <= cls.MAX_INLINE_LINES and char_count <= cls.MAX_INLINE_CHARS:
            return {
                "masked": False,
                "content": raw_output,
                "saved_tokens": 0,
                "log_file": None,
                "measurement_kind": "offline_estimate",
                "estimator_exactness_label": raw_prov.exactness_label,
                "estimator_engine": raw_prov.engine,
            }

        cls.ensure_storage_dir(log_dir)
        content_hash = hashlib.sha256(raw_output.encode("utf-8")).hexdigest()[:12]
        file_name = f"turn_{turn_index}_{tool_name}_{content_hash}.log"
        file_path = os.path.join(log_dir, file_name)

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(raw_output)

        arg_summary = ", ".join(f"{k}={v}" for k, v in list(tool_args.items())[:2]) if tool_args else "none"
        summary = cls._summarize_observation(raw_output, lines)

        mask_text = (
            f"[Observation Masked: {tool_name}({arg_summary}) -> {len(lines)} lines. "
            f"Summary: {summary}. Full log: file://{file_path}]"
        )

        mask_prov = estimate_with_provenance(mask_text)
        saved_tokens = max(0, raw_prov.token_count - mask_prov.token_count)

        return {
            "masked": True,
            "content": mask_text,
            "saved_tokens": saved_tokens,
            "log_file": file_path,
            "original_lines": len(lines),
            "original_chars": char_count,
            "measurement_kind": "offline_estimate",
            "estimator_exactness_label": raw_prov.exactness_label,
            "estimator_engine": raw_prov.engine,
        }

    @classmethod
    def compress_conversation_messages(
        cls,
        messages: List[Dict[str, Any]],
        keep_recent_turns: int = 2,
        log_dir: str = DEFAULT_LOG_DIR,
        mask_system_roles: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """
        Compresses an entire message trajectory.
        Older tool/observation turns (prior to keep_recent_turns) have their outputs automatically masked.
        Preserves 'system' messages by default unless mask_system_roles=True.
        """
        compressed = []
        total_saved_tokens = 0
        total_msgs = len(messages)
        cutoff_index = max(0, total_msgs - (keep_recent_turns * 2))
        maskable_roles = ("tool", "observation", "system") if mask_system_roles else ("tool", "observation")

        for idx, msg in enumerate(messages):
            role = msg.get("role")
            content = msg.get("content", "")

            if role in maskable_roles and idx < cutoff_index and isinstance(content, str):
                tool_name = msg.get("name", "tool_call")
                tool_args = msg.get("args", {})
                res = cls.mask_tool_observation(tool_name, tool_args, content, turn_index=idx, log_dir=log_dir)
                if res["masked"]:
                    total_saved_tokens += res["saved_tokens"]
                    new_msg = dict(msg)
                    new_msg["content"] = res["content"]
                    compressed.append(new_msg)
                    continue

            compressed.append(msg)

        return compressed, total_saved_tokens


def main() -> int:
    parser = argparse.ArgumentParser(description="Tier 4 Trajectory & Observation Compressor")
    parser.add_argument("--demo", action="store_true", help="Run trajectory compression demo")
    args = parser.parse_args()

    if args.demo:
        sample_log = "\n".join([f"2026-11-22 [INFO] Executing step {i}: Verifying DOM node element #{i}..." for i in range(1, 101)])
        sample_log += "\n[PASSED] Test completed successfully in 3.42s."

        res = TrajectoryCompressor.mask_tool_observation("run_command", {"CommandLine": "npm test"}, sample_log, turn_index=1)
        print("=== Demo Trajectory Observation Masking ===")
        print(f"Original Characters : {res['original_chars']:,} chars (~{int(res['original_chars']/3.8)} tokens)")
        print(f"Masked Characters   : {len(res['content'])} chars (~{int(len(res['content'])/3.8)} tokens)")
        print(f"Tokens Saved        : ~{res['saved_tokens']:,} tokens")
        print("\nMasked Representation in Prompt:")
        print(f"  {res['content']}")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())

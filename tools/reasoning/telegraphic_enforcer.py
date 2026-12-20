#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
tools/reasoning/telegraphic_enforcer.py — Tier 5 Telegraphic Reasoning Enforcer
--------------------------------------------------------------------------------
Detects and purges conversational fluff, pleasantries, and verbose phrasing from AI
thoughts and direct outputs. Enforces concise keyword and arrow-based telegraphic notation.

Targeted Fluff:
  - Greetings: "Xin chào", "Hello", "Chào bạn", "Tôi hy vọng bạn khỏe"
  - Apologies: "Tôi xin lỗi", "I apologize", "Rất tiếc về sự cố này"
  - Filler lead-ins: "Dưới đây là kết quả của việc...", "Chắc chắn rồi, tôi sẽ...",
    "Sure thing! Here is what I did...", "Hope this helps!"
"""

from __future__ import annotations

import argparse
import re
import io
import sys
from typing import Dict, List, Tuple

try:
    from tools.core.token_estimator import count_tokens
except ImportError:
    def count_tokens(text: str, model_hint: str = "cl100k") -> int:
        if not text:
            return 0
        return max(1, int(len(text) / 3.85))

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

FLUFF_PATTERNS = [
    re.compile(r"^(?:xin\s+chào[^\n.!?]*[.!?]?|chào\s+bạn[^\n.!?]*[.!?]?|hello\s+there[^\n.!?]*[.!?]?|hi\s+there[^\n.!?]*[.!?]?|sure\s+thing[^\n.!?]*[.!?]?)\s*", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^(?:okay,\s+i\s+will|sure,\s+let\s+me|certainly!?|of\s+course!?|i\s+will\s+now|được\s+rồi,\s+tôi\s+sẽ|chắc\s+chắn\s+rồi[,!]?)\s*", re.IGNORECASE | re.MULTILINE),
    re.compile(r"(?:let\s+me\s+go\s+ahead\s+and)\s*", re.IGNORECASE),
    re.compile(r"(?:tôi\s+rất\s+vui\s+được\s+hỗ\s+trợ[^\n.!?]*[.!?]?|i'm\s+happy\s+to\s+help[^\n.!?]*[.!?]?)\s*", re.IGNORECASE),
    re.compile(r"(?:dưới\s+đây\s+là\s+kết\s+quả[^\n.!?:]*[:.]?|here\s+is\s+the\s+result[^\n.!?:]*[:.]?|as\s+requested[^\n.!?:]*[:.]?)\s*", re.IGNORECASE),
    re.compile(r"(?:hy\s+vọng\s+điều\s+này\s+giúp\s+ích[^\n.!?]*[.!?]?|hope\s+this\s+helps[^\n.!?]*[.!?]?|let\s+me\s+know\s+if\s+you\s+need[^\n.!?]*[.!?]?)\s*", re.IGNORECASE),
    re.compile(r"(?:tôi\s+rất\s+xin\s+lỗi[^\n.!?]*[.!?]?|i\s+sincerely\s+apologize[^\n.!?]*[.!?]?)\s*", re.IGNORECASE),
]

_FENCED_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)


class TelegraphicEnforcer:
    """Detects and strips verbose conversational filler to minimize output tokens."""

    @staticmethod
    def _mask_fenced_blocks(text: str) -> Tuple[str, Dict[str, str]]:
        """Replaces triple-backtick fenced code blocks with inert sentinel tokens."""
        blocks: Dict[str, str] = {}

        def _replace(match: re.Match[str]) -> str:
            token = f"__SYNAPSE_FENCE_{len(blocks)}__"
            blocks[token] = match.group(0)
            return token

        return _FENCED_BLOCK_RE.sub(_replace, text), blocks

    @staticmethod
    def _restore_fenced_blocks(text: str, blocks: Dict[str, str]) -> str:
        """Restores triple-backtick fenced code blocks verbatim."""
        restored = text
        for token, original in blocks.items():
            restored = restored.replace(token, original)
        return restored

    @classmethod
    def audit_text(cls, text: str) -> Tuple[bool, List[str]]:
        """Audits text for conversational fluff violations outside fenced code blocks."""
        masked, _blocks = cls._mask_fenced_blocks(text)
        found: List[str] = []
        for pat in FLUFF_PATTERNS:
            matches = pat.findall(masked)
            if matches:
                found.extend([m.strip() for m in matches if m.strip()])
        return len(found) == 0, found

    @classmethod
    def purify_to_telegraphic(cls, text: str) -> Tuple[str, int]:
        """Strips conversational fluff outside code fences and reports exact BPE tokens saved."""
        if not text or not text.strip():
            return "", 0

        masked, blocks = cls._mask_fenced_blocks(text)
        purified = masked
        for pat in FLUFF_PATTERNS:
            purified = pat.sub("", purified)

        # Clean multiple newlines and spaces outside fenced code blocks
        purified = re.sub(r"\n{3,}", "\n\n", purified).strip()
        purified = cls._restore_fenced_blocks(purified, blocks)
        tokens_saved = max(0, count_tokens(text) - count_tokens(purified))

        return purified, tokens_saved

    @classmethod
    def purify_conversation_history(
        cls,
        messages: List[Dict[str, str]],
        keep_recent_turns: int = 1,
    ) -> Tuple[List[Dict[str, str]], int]:
        """Strips filler from older assistant messages while preserving recent turns and non-assistant roles."""
        if not messages:
            return [], 0

        assistant_indices = [idx for idx, msg in enumerate(messages) if msg.get("role") == "assistant"]
        keep_count = max(0, keep_recent_turns)
        protected = set(assistant_indices[-keep_count:]) if keep_count > 0 else set()

        result: List[Dict[str, str]] = []
        total_saved = 0
        for idx, msg in enumerate(messages):
            copied = dict(msg)
            if copied.get("role") == "assistant" and idx not in protected:
                content = copied.get("content", "")
                if isinstance(content, str) and content.strip():
                    purified, saved = cls.purify_to_telegraphic(content)
                    copied["content"] = purified
                    total_saved += saved
            result.append(copied)

        return result, total_saved


def main() -> int:
    parser = argparse.ArgumentParser(description="Tier 5 Telegraphic Reasoning Enforcer")
    parser.add_argument("--demo", action="store_true", help="Run telegraphic purification demo")
    parser.add_argument("--text", help="Raw text to audit")
    args = parser.parse_args()

    if args.demo:
        sample = (
            "Xin chào bạn! Tôi rất vui được hỗ trợ bạn hôm nay.\n\n"
            "Chắc chắn rồi, dưới đây là kết quả của việc phân tích log hệ thống:\n"
            "- Step 1: Kiểm tra cấu hình -> OK\n"
            "- Step 2: Chạy kiểm thử -> FAILED ở line 42 do NullPointerException.\n\n"
            "Hy vọng điều này giúp ích cho bạn! Let me know if you need any further assistance!"
        )
        clean, saved = TelegraphicEnforcer.purify_to_telegraphic(sample)
        print("=== Demo Telegraphic Reasoning Purification ===")
        print("--- Original Output (Conversational Fluff) ---")
        print(sample)
        print(f"\n--- Purified Output (Telegraphic Syntax, Saved ~{saved} tokens) ---")
        print(clean)
        return 0

    if args.text:
        is_clean, violations = TelegraphicEnforcer.audit_text(args.text)
        if is_clean:
            print("PASS: Text is strictly telegraphic and fluff-free.")
            return 0
        else:
            print(f"FAIL: Detected conversational fluff ({len(violations)}): {violations}", file=sys.stderr)
            return 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())

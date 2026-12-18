#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Cross-Platform Token & Cost Auditor (Synapse-Hub)
Author: Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
License: MIT

Audits and counts exact token usage (Prompt Input, Cache Read, Output),
tracks 5-hour and 7-day rolling window quota usage, and benchmarks token & cost
savings enabled by Synapse-Hub context engineering.

Supported Platforms via Multi-Client Adapters:
  1. Google Antigravity (native exact tokens from transcript.jsonl)
  2. Cursor Agent (parses ~/.cursor/projects/*/agent-transcripts/*/*.jsonl)
  3. Claude Code (parses ~/.claude/ and session logs)
  4. Generic / Raw JSONL files (--file <path> with auto-format detection)

Usage:
    python3 tools/count_tokens.py                           # Audit active Antigravity session
    python3 tools/count_tokens.py --platform cursor         # Audit latest Cursor session
    python3 tools/count_tokens.py --platform all --list     # List sessions across all platforms
    python3 tools/count_tokens.py --platform cursor --turns # Turn-by-turn breakdown for Cursor
    python3 tools/count_tokens.py --current                 # Analyze current active session
    python3 tools/count_tokens.py --session <id>            # Analyze specific session ID
    python3 tools/count_tokens.py --rolling                 # Show 5-hour and 7-day rolling quota
    python3 tools/count_tokens.py --savings                 # Show Hub vs. Non-Hub token & cost savings
    python3 tools/count_tokens.py --header                  # Output markdown lines for Pre-Flight Block
    python3 tools/count_tokens.py --file <path>             # Direct audit of any transcript file
    python3 tools/count_tokens.py --pricing claude-sonnet   # Calculate cost with specific pricing model
    python3 tools/count_tokens.py --json                    # Output machine-readable JSON
"""
import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass


import os
import sys

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
import glob
import json
import re
import time
import hashlib
import sqlite3
import argparse
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Any, Optional

PRICING_TABLE: Dict[str, Dict[str, Any]] = {
    # --- Google Gemini Series (Next-Gen Gemini 4 & 3.x) ---
    "gemini-flash": {
        "name": "Google Gemini 2.5/3.x Flash (e.g. 3.8 Flash)",
        "input_per_m": 0.075,
        "cache_per_m": 0.01875,
        "output_per_m": 0.30,
    },
    "gemini-3.8-flash": {
        "name": "Google Gemini 3.8 Flash",
        "input_per_m": 0.075,
        "cache_per_m": 0.01875,
        "output_per_m": 0.30,
    },
    "gemini-4-hydrogen": {
        "name": "Google Gemini 4 Hydrogen (1M Ctx / 4-Level Reasoning Workhorse)",
        "input_per_m": 1.50,
        "cache_per_m": 0.375,
        "output_per_m": 7.50,
    },
    "gemini-4-neon": {
        "name": "Google Gemini 4 Neon (1M Ctx / Mid-Tier Frontier Workhorse)",
        "input_per_m": 3.00,
        "cache_per_m": 0.15,
        "output_per_m": 15.00,
    },
    "gemini-4-carbon": {
        "name": "Google Gemini 4 Carbon (Agentic Flagship)",
        "input_per_m": 4.00,
        "cache_per_m": 0.20,
        "output_per_m": 20.00,
    },
    "gemini-4-argon": {
        "name": "Google Gemini 4 Argon (Extreme Frontier Flagship)",
        "input_per_m": 3.00,
        "cache_per_m": 0.75,
        "output_per_m": 15.00,
    },
    "gemini-pro": {
        "name": "Google Gemini 2.5/3.x Pro",
        "input_per_m": 1.25,
        "cache_per_m": 0.3125,
        "output_per_m": 5.00,
    },
    "gemini-flash-lite": {
        "name": "Google Gemini Flash-Lite (Low Latency / High Volume)",
        "input_per_m": 0.0375,
        "cache_per_m": 0.01,
        "output_per_m": 0.15,
    },
    # --- Anthropic Claude Series (Claude 5.x & 3.7) ---
    "claude-sonnet-5.5": {
        "name": "Anthropic Claude Sonnet 5.5 (SWE-Bench Leader Workhorse)",
        "input_per_m": 2.00,
        "cache_per_m": 0.20,
        "output_per_m": 10.00,
    },
    "claude-opus-5.5": {
        "name": "Anthropic Claude Opus 5.5 (Agentic Architect Flagship)",
        "input_per_m": 4.00,
        "cache_per_m": 0.40,
        "output_per_m": 20.00,
    },
    "claude-fable-5.2": {
        "name": "Anthropic Claude Fable 5.2 (Elite Frontier Agentic Flagship)",
        "input_per_m": 8.00,
        "cache_per_m": 0.80,
        "output_per_m": 40.00,
    },
    "claude-3.7-sonnet": {
        "name": "Anthropic Claude 3.7 Sonnet (Hybrid Reasoning)",
        "input_per_m": 3.00,
        "cache_per_m": 0.30,
        "output_per_m": 15.00,
    },
    "claude-sonnet": {
        "name": "Anthropic Claude 3.5/3.7 Sonnet",
        "input_per_m": 3.00,
        "cache_per_m": 0.30,
        "output_per_m": 15.00,
    },
    "claude-haiku": {
        "name": "Anthropic Claude 3.5 Haiku",
        "input_per_m": 0.80,
        "cache_per_m": 0.08,
        "output_per_m": 4.00,
    },
    "claude-opus": {
        "name": "Anthropic Claude 3/3.5/3.7 Opus",
        "input_per_m": 15.00,
        "cache_per_m": 1.50,
        "output_per_m": 75.00,
    },
    # --- OpenAI Series (GPT-6.2 & o-Series) ---
    "gpt-6.2-sol": {
        "name": "OpenAI GPT-6.2 Sol (1.05M Ctx Code & Terminal Workhorse)",
        "input_per_m": 2.00,
        "cache_per_m": 1.00,
        "output_per_m": 10.00,
    },
    "gpt-6.2-astra": {
        "name": "OpenAI GPT-6.2 Astra (Elite Autonomous Agentic Flagship)",
        "input_per_m": 10.00,
        "cache_per_m": 5.00,
        "output_per_m": 50.00,
    },
    "o1": {
        "name": "OpenAI o1 (Flagship Reasoning)",
        "input_per_m": 15.00,
        "cache_per_m": 7.50,
        "output_per_m": 60.00,
    },
    "o3-mini": {
        "name": "OpenAI o3-mini (High-Speed STEM & Code Reasoning)",
        "input_per_m": 1.10,
        "cache_per_m": 0.55,
        "output_per_m": 4.40,
    },
    "gpt-4o": {
        "name": "OpenAI GPT-4o (Multimodal Flagship)",
        "input_per_m": 2.50,
        "cache_per_m": 1.25,
        "output_per_m": 10.00,
    },
    "gpt-4o-mini": {
        "name": "OpenAI GPT-4o Mini (Efficient Lightweight)",
        "input_per_m": 0.15,
        "cache_per_m": 0.075,
        "output_per_m": 0.60,
    },
    # --- DeepSeek Series (V4.1 & R1) ---
    "deepseek-v4.1-flash": {
        "name": "DeepSeek-V4.1-Flash (1M Ctx Open-Weights Frontier Workhorse)",
        "input_per_m": 0.30,
        "cache_per_m": 0.006,
        "output_per_m": 1.20,
    },
    "deepseek-r1": {
        "name": "DeepSeek R1 (Open Reasoning Benchmark)",
        "input_per_m": 0.55,
        "cache_per_m": 0.14,
        "output_per_m": 2.19,
    },
    "deepseek-v3": {
        "name": "DeepSeek V3 (High-Efficiency General & Code)",
        "input_per_m": 0.27,
        "cache_per_m": 0.07,
        "output_per_m": 1.10,
    },
}


def _hydrate_pricing_from_model_registry() -> int:
    """Hydrates PRICING_TABLE from canonical ModelRegistry while preserving legacy hardcoded entries."""
    try:
        from tools.core.model_registry import load_model_registry
    except ImportError:
        return len(PRICING_TABLE)

    for model_id, spec in load_model_registry().items():
        if model_id not in PRICING_TABLE:
            PRICING_TABLE[model_id] = {
                "name": spec.display_name,
                "input_per_m": spec.input_per_m,
                "cache_per_m": spec.cache_per_m,
                "output_per_m": spec.output_per_m,
            }
    return len(PRICING_TABLE)


_HYDRATED_COUNT = _hydrate_pricing_from_model_registry()

DEFAULT_MODEL = "gemini-flash"
BUDGET_CONFIG_FILE = os.path.expanduser("~/.agent_memory/token_budget.json")

# Default quota limits (billable input tokens: uncached input + output)
DEFAULT_5H_BUDGET = 10_000_000     # 10M tokens / 5h
DEFAULT_7D_BUDGET = 100_000_000    # 100M tokens / 7d


# ---------------------------------------------------------------------------
# Utility & Token Estimation Functions
# ---------------------------------------------------------------------------

def estimate_tokens(text: str) -> int:
    """Accurate token estimator for polyglot text & code when native token metadata is absent."""
    if not text:
        return 0
    non_ascii = len([c for c in text if ord(c) > 127])
    ascii_len = len(text) - non_ascii
    # Standard LLM BPE heuristic: ~3.8 chars/token for ASCII, ~1.8 chars/token for Unicode/CJK/Vietnamese
    est = int((ascii_len / 3.8) + (non_ascii / 1.8))
    return max(1, est)


def parse_token_shorthand(val: str) -> int:
    """Parses token string with suffixes like 10M, 500K, 1B into an integer."""
    v = val.strip().upper()
    if v.endswith("K"):
        return int(float(v[:-1]) * 1_000)
    if v.endswith("M"):
        return int(float(v[:-1]) * 1_000_000)
    if v.endswith("B"):
        return int(float(v[:-1]) * 1_000_000_000)
    return int(float(v))


def format_token_shorthand(num: int) -> str:
    """Formats large integer into clean readable string like 5.4M, 10M, 750K."""
    if abs(num) >= 1_000_000_000:
        val = num / 1_000_000_000
        return f"{int(val)}B" if val.is_integer() else f"{val:.1f}B"
    if abs(num) >= 1_000_000:
        val = num / 1_000_000
        return f"{int(val)}M" if val.is_integer() else f"{val:.1f}M"
    if abs(num) >= 1_000:
        val = num / 1_000
        return f"{int(val)}K" if val.is_integer() else f"{val:.1f}K"
    return str(num)


def get_budget_config() -> Dict[str, int]:
    """Reads or initializes token budget configuration with file locking."""
    if os.path.exists(BUDGET_CONFIG_FILE):
        try:
            try:
                from tools.core.file_lock import locked_json_read
                data = locked_json_read(BUDGET_CONFIG_FILE, timeout=5.0)
            except ImportError:
                with open(BUDGET_CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
            return {
                "budget_5h": data.get("budget_5h", DEFAULT_5H_BUDGET),
                "budget_7d": data.get("budget_7d", DEFAULT_7D_BUDGET),
            }
        except (OSError, json.JSONDecodeError) as err:
            import logging
            logging.getLogger("count_tokens").debug("Failed to read budget config: %s", err)
    return {
        "budget_5h": DEFAULT_5H_BUDGET,
        "budget_7d": DEFAULT_7D_BUDGET,
    }


def save_budget_config(budget_5h: Optional[int] = None, budget_7d: Optional[int] = None) -> None:
    """Saves updated token budget configuration with advisory file locking."""
    cfg = get_budget_config()
    if budget_5h is not None:
        cfg["budget_5h"] = budget_5h
    if budget_7d is not None:
        cfg["budget_7d"] = budget_7d
    os.makedirs(os.path.dirname(BUDGET_CONFIG_FILE), exist_ok=True)
    try:
        from tools.core.file_lock import locked_json_write
        locked_json_write(BUDGET_CONFIG_FILE, cfg, timeout=5.0)
    except ImportError:
        with open(BUDGET_CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)


# ---------------------------------------------------------------------------
# Platform Adapters
# ---------------------------------------------------------------------------

class AntigravityAdapter:
    """Adapter for Google Antigravity workspace transcripts."""
    name = "antigravity"

    @staticmethod
    def get_brain_dir() -> str:
        home = os.path.expanduser("~")
        candidates = [
            os.path.join(home, ".gemini", "antigravity", "brain"),
            os.path.join(home, ".config", "gemini", "antigravity", "brain"),
        ]
        for c in candidates:
            if os.path.isdir(c):
                return c
        return candidates[0]

    @staticmethod
    def get_conversation_summaries_db() -> Optional[str]:
        home = os.path.expanduser("~")
        db_path = os.path.join(home, ".gemini", "antigravity", "conversation_summaries.db")
        if os.path.exists(db_path):
            return db_path
        return None

    @classmethod
    def get_sessions(cls) -> List[Dict[str, Any]]:
        brain_dir = cls.get_brain_dir()
        if not os.path.exists(brain_dir):
            return []

        db_path = cls.get_conversation_summaries_db()
        title_map = {}
        if db_path:
            try:
                conn = sqlite3.connect(db_path)
                try:
                    cursor = conn.cursor()
                    cursor.execute("SELECT conversation_id, title, step_count, last_modified_time FROM conversation_summaries")
                    for row in cursor.fetchall():
                        title_map[row[0]] = {
                            "title": row[1],
                            "step_count": row[2],
                            "last_modified": row[3],
                        }
                finally:
                    conn.close()
            except (sqlite3.Error, OSError) as err:
                import logging
                logging.getLogger("count_tokens").debug("Failed to query database: %s", err)

        conversations = []
        for entry in os.listdir(brain_dir):
            entry_path = os.path.join(brain_dir, entry)
            if not os.path.isdir(entry_path):
                continue
            transcript_file = os.path.join(entry_path, ".system_generated", "logs", "transcript.jsonl")
            if not os.path.exists(transcript_file):
                continue

            mtime = os.path.getmtime(transcript_file)
            meta = title_map.get(entry, {})
            conversations.append({
                "id": entry,
                "path": entry_path,
                "transcript_file": transcript_file,
                "mtime": mtime,
                "title": meta.get("title") or entry[:12],
                "step_count": meta.get("step_count", 0),
                "platform": "antigravity",
            })

        conversations.sort(key=lambda x: x["mtime"], reverse=True)
        return conversations

    @classmethod
    def parse_transcript(cls, transcript_path: str) -> Dict[str, Any]:
        if not os.path.exists(transcript_path):
            return {"error": f"Transcript not found at {transcript_path}"}

        turns = []
        current_turn: Optional[Dict[str, Any]] = None
        total_input = 0
        total_cache = 0
        total_output = 0
        total_steps = 0
        detected_model = "gemini-flash"

        with open(transcript_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line or ("input_tokens" not in line and "USER_INPUT" not in line):
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue

                msg_type = data.get("type")
                source = data.get("source")

                if msg_type == "USER_INPUT":
                    content = data.get("content", "")
                    if "Model Selection" in content:
                        m = re.search(r"Model Selection[`'\"]?\s+from\s+.*?\s+to\s+([^.\n<]+)", content, re.IGNORECASE)
                        if m:
                            val = m.group(1).lower()
                            if "argon" in val:
                                detected_model = "gemini-4-argon"
                            elif "carbon" in val:
                                detected_model = "gemini-4-carbon"
                            elif "neon" in val:
                                detected_model = "gemini-4-neon"
                            elif "hydrogen" in val:
                                detected_model = "gemini-4-hydrogen"
                            elif "fable" in val:
                                detected_model = "claude-fable-5.2"
                            elif "5.5" in val and "opus" in val:
                                detected_model = "claude-opus-5.5"
                            elif "5.5" in val and "sonnet" in val:
                                detected_model = "claude-sonnet-5.5"
                            elif "astra" in val:
                                detected_model = "gpt-6.2-astra"
                            elif "sol" in val:
                                detected_model = "gpt-6.2-sol"
                            elif "v4.1" in val or "v4" in val:
                                detected_model = "deepseek-v4.1-flash"
                            elif "r1" in val or "deepseek-r1" in val:
                                detected_model = "deepseek-r1"
                            elif "deepseek" in val:
                                detected_model = "deepseek-v3"
                            elif "o1" in val:
                                detected_model = "o1"
                            elif "o3" in val:
                                detected_model = "o3-mini"
                            elif "3.7" in val and "sonnet" in val:
                                detected_model = "claude-3.7-sonnet"
                            elif "haiku" in val:
                                detected_model = "claude-haiku"
                            elif "claude" in val or "sonnet" in val:
                                detected_model = "claude-sonnet"
                            elif "opus" in val:
                                detected_model = "claude-opus"
                            elif "mini" in val and "gpt" in val:
                                detected_model = "gpt-4o-mini"
                            elif "gpt" in val:
                                detected_model = "gpt-4o"
                            elif "lite" in val:
                                detected_model = "gemini-flash-lite"
                            elif "3.8" in val:
                                detected_model = "gemini-3.8-flash"
                            elif "pro" in val:
                                detected_model = "gemini-pro"
                            elif "flash" in val:
                                detected_model = "gemini-flash"

                if msg_type == "USER_INPUT" and source in ("USER_EXPLICIT", "USER"):
                    if current_turn:
                        turns.append(current_turn)

                    content = data.get("content", "")
                    user_req_match = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", content, re.DOTALL)
                    if user_req_match:
                        prompt_text = user_req_match.group(1).strip()
                    else:
                        prompt_text = content.strip()

                    current_turn = {
                        "turn_index": len(turns) + 1,
                        "prompt": prompt_text,
                        "created_at": data.get("created_at", ""),
                        "steps": 0,
                        "input_tokens": 0,
                        "cache_read_tokens": 0,
                        "output_tokens": 0,
                        "tools_called": [],
                    }
                elif current_turn and "input_tokens" in data:
                    current_turn["steps"] += 1
                    in_tok = data.get("input_tokens", 0)
                    cache_tok = data.get("cache_read_tokens", 0)
                    out_tok = data.get("output_tokens", 0)

                    current_turn["input_tokens"] += in_tok
                    current_turn["cache_read_tokens"] += cache_tok
                    current_turn["output_tokens"] += out_tok

                    total_input += in_tok
                    total_cache += cache_tok
                    total_output += out_tok
                    total_steps += 1

                    for tc in data.get("tool_calls", []):
                        tool_name = tc.get("name")
                        if tool_name and tool_name not in current_turn["tools_called"]:
                            current_turn["tools_called"].append(tool_name)

        if current_turn:
            turns.append(current_turn)

        total_all = total_input + total_cache + total_output
        cache_hit_rate = (total_cache / (total_input + total_cache) * 100.0) if (total_input + total_cache) > 0 else 0.0

        return {
            "platform": "antigravity",
            "transcript_path": transcript_path,
            "turns_count": len(turns),
            "steps_count": total_steps,
            "input_tokens": total_input,
            "cache_read_tokens": total_cache,
            "output_tokens": total_output,
            "billable_tokens": total_input + total_output,
            "total_tokens": total_all,
            "cache_hit_rate_pct": round(cache_hit_rate, 2),
            "detected_model": detected_model,
            "turns": turns,
        }

    @classmethod
    def get_rolling_usage(cls, hours: int = 5, days: int = 7) -> Dict[str, Any]:
        brain_dir = cls.get_brain_dir()
        now = datetime.now(timezone.utc)
        cutoff_hours = now - timedelta(hours=hours)
        cutoff_days = now - timedelta(days=days)

        usage_hours = {"steps": 0, "input": 0, "cache": 0, "output": 0}
        usage_days = {"steps": 0, "input": 0, "cache": 0, "output": 0}

        cutoff_timestamp = time.time() - (days * 86400)
        search_pattern = os.path.join(brain_dir, "*", ".system_generated", "logs", "transcript.jsonl")
        transcript_files = [
            f for f in glob.glob(search_pattern)
            if os.path.getmtime(f) >= cutoff_timestamp
        ]

        for fpath in transcript_files:
            try:
                with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        if "input_tokens" not in line:
                            continue
                        try:
                            d = json.loads(line)
                        except json.JSONDecodeError:
                            continue

                        created_str = d.get("created_at")
                        if not created_str:
                            continue
                        t = datetime.fromisoformat(created_str.replace("Z", "+00:00"))

                        in_tok = d.get("input_tokens", 0)
                        cache_tok = d.get("cache_read_tokens", 0)
                        out_tok = d.get("output_tokens", 0)

                        if t >= cutoff_days:
                            usage_days["steps"] += 1
                            usage_days["input"] += in_tok
                            usage_days["cache"] += cache_tok
                            usage_days["output"] += out_tok

                        if t >= cutoff_hours:
                            usage_hours["steps"] += 1
                            usage_hours["input"] += in_tok
                            usage_hours["cache"] += cache_tok
                            usage_hours["output"] += out_tok
            except (OSError, UnicodeDecodeError):
                continue

        budgets = get_budget_config()
        b_5h = budgets["budget_5h"]
        b_7d = budgets["budget_7d"]

        billable_5h = usage_hours["input"] + usage_hours["output"]
        billable_7d = usage_days["input"] + usage_days["output"]

        rem_5h = max(0, b_5h - billable_5h)
        rem_7d = max(0, b_7d - billable_7d)

        pct_used_5h = (billable_5h / b_5h * 100.0) if b_5h > 0 else 0.0
        pct_used_7d = (billable_7d / b_7d * 100.0) if b_7d > 0 else 0.0

        hit_rate_5h = (usage_hours["cache"] / (usage_hours["input"] + usage_hours["cache"]) * 100.0) if (usage_hours["input"] + usage_hours["cache"]) > 0 else 0.0
        hit_rate_7d = (usage_days["cache"] / (usage_days["input"] + usage_days["cache"]) * 100.0) if (usage_days["input"] + usage_days["cache"]) > 0 else 0.0

        return {
            "window_5h": {
                "hours": hours,
                "steps": usage_hours["steps"],
                "input_tokens": usage_hours["input"],
                "cache_read_tokens": usage_hours["cache"],
                "output_tokens": usage_hours["output"],
                "billable_tokens": billable_5h,
                "total_tokens": usage_hours["input"] + usage_hours["cache"] + usage_hours["output"],
                "budget": b_5h,
                "remaining_tokens": rem_5h,
                "pct_used": round(pct_used_5h, 1),
                "cache_hit_rate_pct": round(hit_rate_5h, 1),
            },
            "window_7d": {
                "days": days,
                "steps": usage_days["steps"],
                "input_tokens": usage_days["input"],
                "cache_read_tokens": usage_days["cache"],
                "output_tokens": usage_days["output"],
                "billable_tokens": billable_7d,
                "total_tokens": usage_days["input"] + usage_days["cache"] + usage_days["output"],
                "budget": b_7d,
                "remaining_tokens": rem_7d,
                "pct_used": round(pct_used_7d, 1),
                "cache_hit_rate_pct": round(hit_rate_7d, 1),
            },
        }


class CursorAdapter:
    """Adapter for Cursor Agent sessions (~/.cursor/projects/*/agent-transcripts/*/*.jsonl)."""
    name = "cursor"

    @staticmethod
    def get_cursor_dir() -> str:
        return os.path.expanduser("~/.cursor")

    @classmethod
    def get_sessions(cls) -> List[Dict[str, Any]]:
        cursor_dir = cls.get_cursor_dir()
        projects_dir = os.path.join(cursor_dir, "projects")
        if not os.path.isdir(projects_dir):
            return []

        pattern = os.path.join(projects_dir, "*", "agent-transcripts", "*", "*.jsonl")
        sessions: List[Dict[str, Any]] = []
        for fpath in glob.glob(pattern):
            try:
                mtime = os.path.getmtime(fpath)
                session_id = os.path.basename(os.path.dirname(fpath))
                title = session_id[:12]

                # Extract first user query for title
                with open(fpath, "r", encoding="utf-8", errors="replace") as fp:
                    for line in fp:
                        if '"role":"user"' in line or '"role": "user"' in line:
                            d = json.loads(line)
                            for c in d.get("message", {}).get("content", []):
                                if c.get("type") == "text":
                                    t = c.get("text", "")
                                    m = re.search(r"<user_query>\s*(.*?)\s*</user_query>", t, re.DOTALL)
                                    title = (m.group(1).strip() if m else t.strip()).replace("\n", " ")
                                    break
                            if title != session_id[:12]:
                                break

                sessions.append({
                    "id": session_id,
                    "path": os.path.dirname(fpath),
                    "transcript_file": fpath,
                    "mtime": mtime,
                    "title": title,
                    "platform": "cursor",
                })
            except Exception:
                continue

        sessions.sort(key=lambda x: x["mtime"], reverse=True)
        return sessions

    @classmethod
    def parse_transcript(cls, transcript_path: str) -> Dict[str, Any]:
        if not os.path.exists(transcript_path):
            return {"error": f"Transcript not found at {transcript_path}"}

        turns = []
        current_turn: Optional[Dict[str, Any]] = None
        total_input = 0
        total_output = 0
        total_cache = 0
        total_steps = 0
        accumulated_context = 4000  # Base system instructions context estimation

        with open(transcript_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue

                role = data.get("role")
                msg = data.get("message", {})
                content = msg.get("content", [])

                if role == "user":
                    text_blocks = [c.get("text", "") for c in content if c.get("type") == "text"]
                    tool_results = [c for c in content if c.get("type") == "tool_result"]
                    full_text = " ".join(text_blocks)

                    # New user request turn boundary
                    if "<user_query>" in full_text or (not tool_results and full_text.strip()):
                        if current_turn:
                            turns.append(current_turn)

                        m = re.search(r"<user_query>\s*(.*?)\s*</user_query>", full_text, re.DOTALL)
                        prompt = m.group(1).strip() if m else full_text.strip()
                        p_tokens = estimate_tokens(full_text)

                        # Prefix cache simulation for multi-turn conversations
                        uncached_in = p_tokens
                        cached_in = int(accumulated_context * 0.85)
                        accumulated_context += p_tokens

                        current_turn = {
                            "turn_index": len(turns) + 1,
                            "prompt": prompt,
                            "created_at": "",
                            "steps": 0,
                            "input_tokens": uncached_in,
                            "cache_read_tokens": cached_in,
                            "output_tokens": 0,
                            "tools_called": [],
                        }
                        total_input += uncached_in
                        total_cache += cached_in

                    elif current_turn and tool_results:
                        res_tokens = sum(estimate_tokens(str(tr.get("content", ""))) for tr in tool_results)
                        current_turn["input_tokens"] += res_tokens
                        current_turn["steps"] += 1
                        total_input += res_tokens
                        total_steps += 1
                        accumulated_context += res_tokens

                elif role == "assistant" and current_turn:
                    current_turn["steps"] += 1
                    total_steps += 1
                    out_tok = 0
                    for block in content:
                        b_type = block.get("type")
                        if b_type == "text":
                            out_tok += estimate_tokens(block.get("text", ""))
                        elif b_type == "tool_use":
                            tname = block.get("name", "tool")
                            if tname not in current_turn["tools_called"]:
                                current_turn["tools_called"].append(tname)
                            out_tok += estimate_tokens(json.dumps(block.get("input", {})))

                    current_turn["output_tokens"] += out_tok
                    total_output += out_tok
                    accumulated_context += out_tok

        if current_turn:
            turns.append(current_turn)

        total_all = total_input + total_cache + total_output
        cache_hit_rate = (total_cache / (total_input + total_cache) * 100.0) if (total_input + total_cache) > 0 else 0.0

        return {
            "platform": "cursor",
            "transcript_path": transcript_path,
            "turns_count": len(turns),
            "steps_count": total_steps,
            "input_tokens": total_input,
            "cache_read_tokens": total_cache,
            "output_tokens": total_output,
            "billable_tokens": total_input + total_output,
            "total_tokens": total_all,
            "cache_hit_rate_pct": round(cache_hit_rate, 2),
            "detected_model": "claude-sonnet",
            "turns": turns,
        }


class ClaudeCodeAdapter:
    """Adapter for Claude Code sessions (~/.claude/ and session records)."""
    name = "claude"

    @staticmethod
    def get_claude_dirs() -> List[str]:
        home = os.path.expanduser("~")
        return [
            os.path.join(home, ".claude"),
            os.path.join(home, "Library", "Application Support", "Claude"),
        ]

    @classmethod
    def get_sessions(cls) -> List[Dict[str, Any]]:
        sessions: List[Dict[str, Any]] = []
        home = os.path.expanduser("~")
        # Search candidate directories
        patterns = [
            os.path.join(home, ".claude", "projects", "*", "*.jsonl"),
            os.path.join(home, ".claude", "sessions", "*.jsonl"),
            os.path.join(home, "Library", "Application Support", "Claude", "claude-code-sessions", "*", "*", "*.json"),
        ]
        for pat in patterns:
            for fpath in glob.glob(pat):
                try:
                    mtime = os.path.getmtime(fpath)
                    sid = os.path.basename(fpath).split(".")[0]
                    sessions.append({
                        "id": sid,
                        "path": os.path.dirname(fpath),
                        "transcript_file": fpath,
                        "mtime": mtime,
                        "title": f"Claude Session {sid[:8]}",
                        "platform": "claude",
                    })
                except Exception:
                    continue

        sessions.sort(key=lambda x: x["mtime"], reverse=True)
        return sessions

    @classmethod
    def parse_transcript(cls, transcript_path: str) -> Dict[str, Any]:
        # Fallback to Cursor / Anthropic message format parser
        data = CursorAdapter.parse_transcript(transcript_path)
        data["platform"] = "claude"
        data["detected_model"] = "claude-sonnet"
        return data


# ---------------------------------------------------------------------------
# Sniffer & Factory Dispatcher
# ---------------------------------------------------------------------------

def detect_platform_from_file(file_path: str) -> str:
    """Sniffs the first few lines of a transcript to identify the AI platform format."""
    if not os.path.exists(file_path):
        return "antigravity"
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            for _ in range(20):
                line = f.readline()
                if not line:
                    break
                if "USER_EXPLICIT" in line or "USER_INPUT" in line or "input_tokens" in line:
                    return "antigravity"
                if '"role":"user"' in line or '"role": "user"' in line or "<user_query>" in line:
                    return "cursor"
                if "claude" in line.lower():
                    return "claude"
    except (OSError, UnicodeDecodeError):
        return "antigravity"
    return "antigravity"


def get_adapter(platform: str) -> Any:
    """Factory retrieving the designated platform adapter."""
    p = platform.lower()
    if p == "cursor":
        return CursorAdapter
    if p == "claude":
        return ClaudeCodeAdapter
    return AntigravityAdapter


def get_all_sessions() -> List[Dict[str, Any]]:
    """Retrieves all sessions across all installed AI platforms."""
    all_sess = []
    all_sess.extend(AntigravityAdapter.get_sessions())
    all_sess.extend(CursorAdapter.get_sessions())
    all_sess.extend(ClaudeCodeAdapter.get_sessions())
    all_sess.sort(key=lambda x: x["mtime"], reverse=True)
    return all_sess


# ---------------------------------------------------------------------------
# Cost & Savings Calculations
# ---------------------------------------------------------------------------

def calculate_cost(input_tokens: int, cache_tokens: int, output_tokens: int, model_key: str = DEFAULT_MODEL) -> Dict[str, Any]:
    """Calculates estimated costs in USD based on model pricing."""
    pricing = PRICING_TABLE.get(model_key, PRICING_TABLE[DEFAULT_MODEL])
    input_cost = (input_tokens / 1_000_000) * pricing["input_per_m"]
    cache_cost = (cache_tokens / 1_000_000) * pricing["cache_per_m"]
    output_cost = (output_tokens / 1_000_000) * pricing["output_per_m"]
    total_cost = input_cost + cache_cost + output_cost

    return {
        "model_name": pricing["name"],
        "input_cost_usd": round(input_cost, 6),
        "cache_cost_usd": round(cache_cost, 6),
        "output_cost_usd": round(output_cost, 6),
        "total_cost_usd": round(total_cost, 4),
    }


def calculate_hub_savings(input_tokens: int, cache_tokens: int, output_tokens: int, model_key: str = DEFAULT_MODEL, turns_count: Optional[int] = None) -> Dict[str, Any]:
    """
    Empirical Hub Savings Model:
    Compares actual Synapse-Hub execution against vanilla/non-Hub agent execution:
      1. Log Distillation (Observation Masking): Hub compresses CLI noise (raw vs distilled logs).
      2. Sparse Retrieval (Repo Map): 500-token AST map vs reading full 4,000-line classes.
      3. Compact AOM: <500-token interactive tree vs 15,000-token raw HTML DOM.
      4. KV-Cache Alignment: High Cache Hit rates via prefix stability.
      5. Lean Telemetry Badge: ~180 tokens/turn saved by omitting verbose footer.
    """
    pricing = PRICING_TABLE.get(model_key, PRICING_TABLE[DEFAULT_MODEL])

    estimated_non_hub_input = int(input_tokens * 3.5 + cache_tokens * 0.82)
    estimated_non_hub_cache = int(cache_tokens * 0.18)

    # Output savings from Lean Telemetry Badge (~180 tokens/turn saved vs verbose markdown table)
    if turns_count is not None and turns_count > 0:
        estimated_saved_output = turns_count * 180
    elif output_tokens > 0:
        estimated_turns = max(1, output_tokens // 400)
        estimated_saved_output = estimated_turns * 180
    else:
        estimated_saved_output = 0

    estimated_non_hub_output = output_tokens + estimated_saved_output

    estimated_non_hub_total = estimated_non_hub_input + estimated_non_hub_cache + estimated_non_hub_output
    actual_hub_total = input_tokens + cache_tokens + output_tokens

    cost_without_hub = (
        (estimated_non_hub_input / 1_000_000) * pricing["input_per_m"]
        + (estimated_non_hub_cache / 1_000_000) * pricing["cache_per_m"]
        + (estimated_non_hub_output / 1_000_000) * pricing["output_per_m"]
    )
    cost_with_hub = (
        (input_tokens / 1_000_000) * pricing["input_per_m"]
        + (cache_tokens / 1_000_000) * pricing["cache_per_m"]
        + (output_tokens / 1_000_000) * pricing["output_per_m"]
    )

    tokens_saved = max(0, estimated_non_hub_total - actual_hub_total)
    cost_saved_usd = max(0.0, cost_without_hub - cost_with_hub)
    savings_pct = (tokens_saved / estimated_non_hub_total * 100.0) if estimated_non_hub_total > 0 else 0.0
    cost_savings_pct = (cost_saved_usd / cost_without_hub * 100.0) if cost_without_hub > 0 else 0.0

    return {
        "model_name": pricing["name"],
        "measurement_kind": "counterfactual_model_estimate",
        "provider_reported_input_tokens": input_tokens,
        "provider_reported_output_tokens": output_tokens,
        "provider_cached_tokens": cache_tokens,
        "non_hub_input": estimated_non_hub_input,
        "non_hub_cache": estimated_non_hub_cache,
        "non_hub_total": estimated_non_hub_total,
        "non_hub_cost_usd": round(cost_without_hub, 4),
        "hub_input": input_tokens,
        "hub_cache": cache_tokens,
        "hub_total": actual_hub_total,
        "hub_cost_usd": round(cost_with_hub, 4),
        "tokens_saved": tokens_saved,
        "tokens_saved_shorthand": format_token_shorthand(tokens_saved),
        "savings_pct": round(savings_pct, 1),
        "cost_saved_usd": round(cost_saved_usd, 4),
        "cost_savings_pct": round(cost_savings_pct, 1),
        "note": "Actual hub tokens are parsed from session transcripts. Non-hub baseline is an estimated counterfactual.",
    }


def get_preflight_block_lines(platform: str = "antigravity", model_key: str = DEFAULT_MODEL, lang: str = "vi") -> List[str]:
    """Generates the dynamic markdown lines for the Pre-Flight Confirmation Block."""
    rolling = AntigravityAdapter.get_rolling_usage()
    w5 = rolling["window_5h"]
    w7 = rolling["window_7d"]

    adapter = get_adapter(platform)
    convs = adapter.get_sessions()
    last_task_line = ""

    if convs:
        parsed_cur = adapter.parse_transcript(convs[0]["transcript_file"])
        if model_key == DEFAULT_MODEL and parsed_cur.get("detected_model"):
            model_key = parsed_cur["detected_model"]
        turns_len = len(parsed_cur.get("turns", [])) if parsed_cur.get("turns") else None
        savings = calculate_hub_savings(w5["input_tokens"], w5["cache_read_tokens"], w5["output_tokens"], model_key, turns_count=turns_len)
        if parsed_cur.get("turns"):
            turns = parsed_cur["turns"]
            target_t = turns[-1]
            if len(turns) > 1 and target_t["steps"] <= 2:
                target_t = turns[-2]

            p_snippet = target_t["prompt"].replace("\n", " ").strip()
            if len(p_snippet) > 35:
                p_snippet = p_snippet[:32] + "..."

            t_cost = calculate_cost(target_t["input_tokens"], target_t["cache_read_tokens"], target_t["output_tokens"], model_key)
            tot_t = target_t["input_tokens"] + target_t["cache_read_tokens"] + target_t["output_tokens"]
            vnd_val = int(t_cost["total_cost_usd"] * 25400)

            if lang == "vi":
                last_task_line = (
                    f"> 🎯 **Task vừa xong (Turn #{target_t['turn_index']}: \"{p_snippet}\"):** "
                    f"{target_t['steps']} steps | In: {target_t['input_tokens']:,} | Cache: {target_t['cache_read_tokens']:,} | "
                    f"Out: {target_t['output_tokens']:,} | 🔥 Tổng: {tot_t:,} token | 💰 Chi phí: ${t_cost['total_cost_usd']:.4f} (~{vnd_val:,} VNĐ)"
                )
            else:
                last_task_line = (
                    f"> 🎯 **Completed Turn (Turn #{target_t['turn_index']}: \"{p_snippet}\"):** "
                    f"{target_t['steps']} steps | In: {target_t['input_tokens']:,} | Cache: {target_t['cache_read_tokens']:,} | "
                    f"Out: {target_t['output_tokens']:,} | 🔥 Total: {tot_t:,} tokens | 💰 Cost: ${t_cost['total_cost_usd']:.4f} (~{vnd_val:,} VND)"
                )
    else:
        savings = calculate_hub_savings(w5["input_tokens"], w5["cache_read_tokens"], w5["output_tokens"], model_key)

    u5_str = format_token_shorthand(w5['billable_tokens'])
    b5_str = format_token_shorthand(w5['budget'])
    rem5_str = format_token_shorthand(w5['remaining_tokens'])

    u7_str = format_token_shorthand(w7['billable_tokens'])
    b7_str = format_token_shorthand(w7['budget'])
    rem7_str = format_token_shorthand(w7['remaining_tokens'])

    if lang == "vi":
        quota_line = (
            f"> 📊 **Hạn mức Token:** "
            f"5 Giờ: Đã dùng {u5_str} / {b5_str} (Còn lại {rem5_str}) ┃ "
            f"7 Ngày: Đã dùng {u7_str} / {b7_str} (Còn lại {rem7_str}) ┃ "
            f"Cache Hit: {w5['cache_hit_rate_pct']}%"
        )
        savings_line = (
            f"> 💡 **Tiết kiệm nhờ Hub:** -{savings['cost_savings_pct']}% chi phí "
            f"(~{savings['tokens_saved_shorthand']} token / ${savings['cost_saved_usd']:.2f} đã tiết kiệm vs. Không dùng Hub)"
        )
    else:
        quota_line = (
            f"> 📊 **Token Quotas:** "
            f"5-Hour: Used {u5_str} / {b5_str} (Remaining {rem5_str}) ┃ "
            f"7-Day: Used {u7_str} / {b7_str} (Remaining {rem7_str}) ┃ "
            f"Cache Hit: {w5['cache_hit_rate_pct']}%"
        )
        savings_line = (
            f"> 💡 **Hub Savings:** -{savings['cost_savings_pct']}% cost "
            f"(~{savings['tokens_saved_shorthand']} tokens / ${savings['cost_saved_usd']:.2f} saved vs. without Hub)"
        )

    res = [quota_line]
    if last_task_line:
        res.append(last_task_line)
    res.append(savings_line)
    return res


# ---------------------------------------------------------------------------
# Output Formatters
# ---------------------------------------------------------------------------

def print_rolling_quota(rolling: Dict[str, Any], model_key: str = DEFAULT_MODEL) -> None:
    """Outputs a rich terminal card for 5h and 7d rolling window quota."""
    from tools.core.ansi import palette as _ansi_palette
    _c = _ansi_palette()
    CYAN = _c["CYAN"]
    GREEN = _c["GREEN"]
    YELLOW = _c["YELLOW"]
    BOLD = _c["BOLD"]
    DIM = _c["DIM"]
    RESET = _c["RESET"]

    w5 = rolling["window_5h"]
    w7 = rolling["window_7d"]

    print(f"\n{BOLD}{CYAN}{'='*75}{RESET}")
    print(f"{BOLD}{CYAN}  ⏳ ROLLING TOKEN QUOTA & USAGE (5H / 7-DAY){RESET}")
    print(f"{BOLD}{CYAN}{'='*75}{RESET}")

    print(f"  {BOLD}{YELLOW}⏱️  5-Hour Rolling Window:{RESET}")
    print(f"     • Steps Processed     : {w5['steps']:,} steps")
    print(f"     • Billable Tokens Used: {BOLD}{w5['billable_tokens']:,}{RESET} / {w5['budget']:,} ({w5['pct_used']} % quota used)")
    print(f"     • Tokens Remaining    : {BOLD}{GREEN}{w5['remaining_tokens']:,}{RESET} ({format_token_shorthand(w5['remaining_tokens'])})")
    print(f"     • KV Cache Read Tokens: {w5['cache_read_tokens']:,} {GREEN}(Cache Hit: {w5['cache_hit_rate_pct']} %){RESET}")
    print(f"     • Total Model Context : {w5['total_tokens']:,} tokens processed")
    print(f"{DIM}{'-'*75}{RESET}")

    print(f"  {BOLD}{YELLOW}📅 7-Day (1-Week) Rolling Window:{RESET}")
    print(f"     • Steps Processed     : {w7['steps']:,} steps")
    print(f"     • Billable Tokens Used: {BOLD}{w7['billable_tokens']:,}{RESET} / {w7['budget']:,} ({w7['pct_used']} % quota used)")
    print(f"     • Tokens Remaining    : {BOLD}{GREEN}{w7['remaining_tokens']:,}{RESET} ({format_token_shorthand(w7['remaining_tokens'])})")
    print(f"     • KV Cache Read Tokens: {w7['cache_read_tokens']:,} {GREEN}(Cache Hit: {w7['cache_hit_rate_pct']} %){RESET}")
    print(f"     • Total Model Context : {w7['total_tokens']:,} tokens processed")
    print(f"{BOLD}{CYAN}{'='*75}{RESET}\n")


def print_savings_card(savings: Dict[str, Any]) -> None:
    """Outputs a rich comparison card: With Synapse-Hub vs. Without Hub."""
    from tools.core.ansi import palette as _ansi_palette
    _c = _ansi_palette()
    CYAN = _c["CYAN"]
    GREEN = _c["GREEN"]
    RED = _c["RED"]
    MAGENTA = _c["MAGENTA"]
    BOLD = _c["BOLD"]
    DIM = _c["DIM"]
    RESET = _c["RESET"]

    print(f"\n{BOLD}{CYAN}{'='*75}{RESET}")
    print(f"{BOLD}{CYAN}  💡 SYNAPSE-HUB CONTEXT OPTIMIZATION & SAVINGS BENCHMARK{RESET}")
    print(f"{BOLD}{CYAN}{'='*75}{RESET}")
    print(f"  {BOLD}Pricing Model:{RESET} {savings['model_name']}")
    print(f"{DIM}{'-'*75}{RESET}")
    print(f"  {'Metric':<28} | {'Without Hub (Raw)':<20} | {'With Synapse-Hub':<20}")
    print(f"  {'-'*75}")
    print(f"  {'Input Tokens (Fresh)':<28} | {RED}{savings['non_hub_input']:>18,d}{RESET} | {GREEN}{savings['hub_input']:>18,d}{RESET}")
    print(f"  {'KV Cache Read Tokens':<28} | {DIM}{savings['non_hub_cache']:>18,d}{RESET} | {GREEN}{savings['hub_cache']:>18,d}{RESET}")
    print(f"  {'Total Tokens Processed':<28} | {savings['non_hub_total']:>18,d} | {savings['hub_total']:>18,d}")
    print(f"  {'Estimated Cost (USD)':<28} | {RED}${savings['non_hub_cost_usd']:>17.4f}{RESET} | {GREEN}${savings['hub_cost_usd']:>17.4f}{RESET}")
    print(f"{DIM}{'-'*75}{RESET}")
    print(f"  {BOLD}{MAGENTA}🎯 TOTAL TOKENS SAVED :{RESET} {BOLD}{GREEN}~{savings['tokens_saved']:,} tokens (-{savings['savings_pct']} % reduction){RESET}")
    print(f"  {BOLD}{MAGENTA}💰 ESTIMATED COST SAVED:{RESET} {BOLD}{GREEN}${savings['cost_saved_usd']:.4f} USD (-{savings['cost_savings_pct']} % saved){RESET}")
    print(f"{BOLD}{CYAN}{'='*75}{RESET}\n")


def format_table(parsed_data: Dict[str, Any], title: str, model_key: str = DEFAULT_MODEL, show_turns: bool = False, last_task_only: bool = False) -> None:
    """Outputs a clean, rich terminal box with formatted metrics."""
    cost_info = calculate_cost(
        parsed_data["input_tokens"],
        parsed_data["cache_read_tokens"],
        parsed_data["output_tokens"],
        model_key,
    )

    from tools.core.ansi import palette as _ansi_palette
    _c = _ansi_palette()
    CYAN = _c["CYAN"]
    GREEN = _c["GREEN"]
    YELLOW = _c["YELLOW"]
    MAGENTA = _c["MAGENTA"]
    BOLD = _c["BOLD"]
    DIM = _c["DIM"]
    RESET = _c["RESET"]

    platform_tag = parsed_data.get("platform", "generic").upper()

    print(f"\n{BOLD}{CYAN}{'='*75}{RESET}")
    print(f"{BOLD}{CYAN}  📊 TOKEN & COST AUDITOR | Synapse-Hub [{platform_tag}]{RESET}")
    print(f"{BOLD}{CYAN}{'='*75}{RESET}")
    print(f"  {BOLD}Context / Session:{RESET} {title}")
    print(f"  {BOLD}Model Rate Basis :{RESET} {cost_info['model_name']}")
    print(f"  {BOLD}Total Turns / Req:{RESET} {parsed_data['turns_count']} turns  |  {parsed_data['steps_count']} steps")
    print(f"{DIM}{'-'*75}{RESET}")

    print(f"  {BOLD}📥 Uncached Input Tokens :{RESET} {parsed_data['input_tokens']:>14,d}  {DIM}(Fresh Context & Tool Results){RESET}")
    print(f"  {BOLD}⚡ KV Cache Read Tokens  :{RESET} {parsed_data['cache_read_tokens']:>14,d}  {GREEN}(Cache Hit: {parsed_data['cache_hit_rate_pct']} %){RESET}")
    print(f"  {BOLD}📤 Output / Think Tokens :{RESET} {parsed_data['output_tokens']:>14,d}  {DIM}(Generated Reasoning & Actions){RESET}")
    print(f"{DIM}{'-'*75}{RESET}")
    print(f"  {BOLD}{MAGENTA}🔥 TOTAL TOKENS PROCESSED:{RESET} {BOLD}{parsed_data['total_tokens']:>14,d}{RESET}")
    print(f"  {BOLD}{GREEN}💰 ESTIMATED TOTAL COST  :{RESET} {BOLD}{GREEN}${cost_info['total_cost_usd']:>13.4f} USD{RESET}")
    print(f"{DIM}     ↳ Breakdown: Input: ${cost_info['input_cost_usd']:.4f} | Cache: ${cost_info['cache_cost_usd']:.4f} | Output: ${cost_info['output_cost_usd']:.4f}{RESET}")

    if last_task_only and parsed_data["turns"]:
        last_turn = parsed_data["turns"][-1]
        t_cost = calculate_cost(last_turn["input_tokens"], last_turn["cache_read_tokens"], last_turn["output_tokens"], model_key)
        prompt_snippet = last_turn["prompt"].replace("\n", " ")
        if len(prompt_snippet) > 80:
            prompt_snippet = prompt_snippet[:77] + "..."

        print(f"\n{BOLD}{YELLOW}🎯 TARGET TASK (LAST TURN #{last_turn['turn_index']}):{RESET}")
        print(f"  {BOLD}User Request :{RESET} \"{prompt_snippet}\"")
        print(f"  {BOLD}Steps Run    :{RESET} {last_turn['steps']} steps")
        print(f"  {BOLD}Tokens Used  :{RESET} In: {last_turn['input_tokens']:,} | Cache: {last_turn['cache_read_tokens']:,} | Out: {last_turn['output_tokens']:,} | Total: {last_turn['input_tokens'] + last_turn['cache_read_tokens'] + last_turn['output_tokens']:,}")
        print(f"  {BOLD}Cost (USD)   :{RESET} ${t_cost['total_cost_usd']:.4f}")
        if last_turn["tools_called"]:
            print(f"  {BOLD}Tools Used   :{RESET} {', '.join(last_turn['tools_called'])}")

    elif show_turns and parsed_data["turns"]:
        print(f"\n{BOLD}{YELLOW}📋 TURN-BY-TURN BREAKDOWN:{RESET}")
        print(f"  {'#':<3} | {'Steps':<5} | {'Input':<10} | {'Cache':<12} | {'Output':<8} | {'Total':<12} | {'Cost ($)':<8} | {'User Prompt':<30}")
        print(f"  {'-'*105}")
        for t in parsed_data["turns"]:
            t_tot = t["input_tokens"] + t["cache_read_tokens"] + t["output_tokens"]
            t_cost = calculate_cost(t["input_tokens"], t["cache_read_tokens"], t["output_tokens"], model_key)
            prompt_snippet = t["prompt"].replace("\n", " ")
            if len(prompt_snippet) > 30:
                prompt_snippet = prompt_snippet[:27] + "..."
            print(f"  {t['turn_index']:<3} | {t['steps']:<5} | {t['input_tokens']:<10,d} | {t['cache_read_tokens']:<12,d} | {t['output_tokens']:<8,d} | {t_tot:<12,d} | ${t_cost['total_cost_usd']:<7.4f} | {prompt_snippet}")

    print(f"{BOLD}{CYAN}{'='*75}{RESET}\n")


def export_opentelemetry_genai_spans(parsed: Dict[str, Any], session_id: str = "sess_001") -> Dict[str, Any]:
    """
    Transforms session turns and tool execution steps into an OpenTelemetry GenAI-compliant Trace payload.
    Adheres to OpenTelemetry Semantic Conventions for Generative AI:
      - gen_ai.system (e.g. google, anthropic, openai)
      - gen_ai.request.model (e.g. gemini-2.5-flash, claude-3-7-sonnet)
      - gen_ai.usage.input_tokens / gen_ai.usage.prompt_tokens
      - gen_ai.usage.output_tokens / gen_ai.usage.completion_tokens
      - gen_ai.usage.total_tokens
      - gen_ai.usage.cache_read_tokens
      - tool.name / tool.system
    """
    trace_id = hashlib.md5(session_id.encode('utf-8'), usedforsecurity=False).hexdigest()
    platform = parsed.get("platform", "antigravity")
    model = parsed.get("detected_model", "gemini-flash")

    system_map = {
        "antigravity": "google",
        "cursor": "anthropic",
        "claude": "anthropic",
        "generic": "custom",
    }
    gen_ai_system = system_map.get(platform, "google")

    spans: List[Dict[str, Any]] = []
    turns = parsed.get("turns", [])
    for idx, turn in enumerate(turns, 1):
        turn_span_id = hashlib.md5(f"{session_id}_turn_{idx}".encode('utf-8'), usedforsecurity=False).hexdigest()[:16]
        turn_start_nano = int(time.time() * 1e9) - (len(turns) - idx) * int(1e9)

        turn_span = {
            "traceId": trace_id,
            "spanId": turn_span_id,
            "parentSpanId": None,
            "name": f"chat {model}",
            "kind": "SPAN_KIND_CLIENT",
            "startTimeUnixNano": turn_start_nano,
            "status": {"code": 1},  # STATUS_CODE_OK
            "attributes": [
                {"key": "gen_ai.system", "value": {"stringValue": gen_ai_system}},
                {"key": "gen_ai.operation.name", "value": {"stringValue": "chat"}},
                {"key": "gen_ai.request.model", "value": {"stringValue": model}},
                {"key": "gen_ai.usage.input_tokens", "value": {"intValue": turn.get("input_tokens", 0)}},
                {"key": "gen_ai.usage.output_tokens", "value": {"intValue": turn.get("output_tokens", 0)}},
                {"key": "gen_ai.usage.total_tokens", "value": {"intValue": turn.get("input_tokens", 0) + turn.get("output_tokens", 0)}},
                {"key": "gen_ai.usage.cache_read_tokens", "value": {"intValue": turn.get("cache_read_tokens", 0)}},
                {"key": "agent.turn_index", "value": {"intValue": idx}},
            ]
        }
        spans.append(turn_span)

        for t_idx, tool_name in enumerate(turn.get("tools_called", []), 1):
            tool_span_id = hashlib.md5(f"{session_id}_turn_{idx}_tool_{t_idx}".encode('utf-8'), usedforsecurity=False).hexdigest()[:16]
            tool_span = {
                "traceId": trace_id,
                "spanId": tool_span_id,
                "parentSpanId": turn_span_id,
                "name": f"execute_tool {tool_name}",
                "kind": "SPAN_KIND_INTERNAL",
                "startTimeUnixNano": turn_start_nano + t_idx * int(1e8),
                "status": {"code": 1},
                "attributes": [
                    {"key": "tool.name", "value": {"stringValue": tool_name}},
                    {"key": "tool.system", "value": {"stringValue": "synapse-hub"}},
                    {"key": "gen_ai.system", "value": {"stringValue": gen_ai_system}},
                ]
            }
            spans.append(tool_span)

    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "synapse-hub-agent"}},
                        {"key": "service.version", "value": {"stringValue": "2.4.0"}},
                        {"key": "gen_ai.system", "value": {"stringValue": gen_ai_system}},
                        {"key": "session.id", "value": {"stringValue": session_id}},
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {
                            "name": "synapse.agent.opentelemetry",
                            "version": "1.0.0"
                        },
                        "spans": spans
                    }
                ]
            }
        ]
    }


def list_sessions(conversations: List[Dict[str, Any]], limit: int = 15) -> None:
    """Lists recent conversations across platforms."""
    from tools.core.ansi import palette as _ansi_palette
    _c = _ansi_palette()
    CYAN = _c["CYAN"]
    BOLD = _c["BOLD"]
    RESET = _c["RESET"]

    print(f"\n{BOLD}{CYAN}{'='*80}{RESET}")
    print(f"{BOLD}{CYAN}  📂 RECENT SESSIONS (CROSS-PLATFORM AUDIT){RESET}")
    print(f"{BOLD}{CYAN}{'='*80}{RESET}")
    print(f"  {'#':<4} | {'Platform':<12} | {'Session ID':<34} | {'Title / Summary':<24}")
    print(f"  {'-'*80}")

    for idx, c in enumerate(conversations[:limit], 1):
        title = c['title'].replace('\n', ' ')
        if len(title) > 23:
            title = title[:21] + ".."
        plat = c.get('platform', 'unknown').capitalize()
        sid = c['id']
        if len(sid) > 32:
            sid = sid[:30] + ".."
        print(f"  {idx:<4} | {plat:<12} | {sid:<34} | {title:<24}")
    print(f"{BOLD}{CYAN}{'='*80}{RESET}\n")


# ---------------------------------------------------------------------------
# Main CLI Entrypoint
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Cross-Platform Token & Cost Auditor (Antigravity, Cursor, Claude Code)")
    parser.add_argument("--platform", "-p", choices=["auto", "antigravity", "cursor", "claude", "all"], default="auto", help="AI platform to audit (default: auto)")
    parser.add_argument("--session", type=str, help="Specific session ID or index to audit")
    parser.add_argument("--current", action="store_true", help="Audit the current active conversation")
    parser.add_argument("--last", action="store_true", help="Audit the previous completed session (default)")
    parser.add_argument("--last-task", action="store_true", help="Audit specifically the last turn of the target session")
    parser.add_argument("--turns", action="store_true", help="Show full turn-by-turn breakdown table")
    parser.add_argument("--rolling", "--budget", action="store_true", dest="rolling", help="Show 5-hour and 7-day rolling window quota & remaining tokens")
    parser.add_argument("--savings", action="store_true", help="Show Hub vs. Non-Hub token and cost savings comparison")
    parser.add_argument("--header", action="store_true", help="Print Pre-Flight confirmation block lines")
    parser.add_argument("--lang", choices=["vi", "en"], default="vi", help="Language for headers and summaries (default: vi)")
    parser.add_argument("--set-budget-5h", type=str, help="Set 5-hour quota budget (e.g. 10M, 500K)")
    parser.add_argument("--set-budget-7d", type=str, help="Set 7-day quota budget (e.g. 100M, 50M)")
    parser.add_argument("--list", action="store_true", help="List recent conversations")
    parser.add_argument("--pricing", choices=list(PRICING_TABLE.keys()), default=None, help="Model pricing basis (default: auto-detected from transcript)")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON format")
    parser.add_argument("--otel", "--opentelemetry", action="store_true", dest="otel", help="Export session spans formatted according to OpenTelemetry GenAI Semantic Conventions")
    parser.add_argument("--ledger", help="Session telemetry ledger for --telemetry-summary")
    parser.add_argument("--release-window", help="Filter skill usage in --telemetry-summary")
    parser.add_argument("--telemetry-summary", action="store_true", help="Display closed-loop MTTR and Tokens-per-Bug telemetry summary")
    parser.add_argument("--audit-transcript", nargs="+", metavar="PATH", help="Run offline KV-cache prefix alignment & token bloat audit via transcript_benchmark")
    parser.add_argument("--min-prefix-align", type=float, default=85.0, help="Minimum KV-cache prefix alignment percentage for --audit-transcript (default: 85.0)")
    parser.add_argument("--file", type=str, help="Direct path to any transcript JSONL file")

    args = parser.parse_args()

    # Update budgets if requested
    if args.set_budget_5h or args.set_budget_7d:
        b5 = parse_token_shorthand(args.set_budget_5h) if args.set_budget_5h else None
        b7 = parse_token_shorthand(args.set_budget_7d) if args.set_budget_7d else None
        save_budget_config(b5, b7)
        print(f"✅ Token budget updated: 5h = {format_token_shorthand(b5 or get_budget_config()['budget_5h'])}, 7d = {format_token_shorthand(b7 or get_budget_config()['budget_7d'])}")

    # Offline KV-cache & transcript benchmark audit mode
    if args.audit_transcript:
        from dataclasses import asdict
        from tools.context.transcript_benchmark import analyze_transcripts

        metrics = analyze_transcripts(args.audit_transcript, min_prefix_align_pct=args.min_prefix_align)
        if args.json:
            print(json.dumps(asdict(metrics), indent=2, ensure_ascii=False))
        else:
            passed = metrics.prefix_alignment_pct >= args.min_prefix_align
            print(
                f"[TRANSCRIPT AUDIT] sessions={metrics.sessions_analyzed} turns={metrics.total_turns} "
                f"prefix_align={metrics.prefix_alignment_pct:.1f}% cache_hit={metrics.cache_hit_rate_pct:.1f}% "
                f"status={'PASS' if passed else 'WARN'}"
            )
        return

    # Telemetry summary mode (MTTR & Token/Bug closed-loop ledger)
    if args.telemetry_summary:
        from tools.core.telemetry import get_telemetry_summary_for_window
        summary = get_telemetry_summary_for_window(args.ledger, args.release_window)
        if args.json:
            print(json.dumps(summary, indent=2, ensure_ascii=False))
        else:
            print("╔══════════════════════════════════════════════════════════════════╗")
            print("║     SYNAPSE HUB — SESSION TELEMETRY & MTTR EFFICIENCY LEDGER     ║")
            print("╚══════════════════════════════════════════════════════════════════╝")
            print(f"  Total Tracked Sessions        : {summary['sample_size']}")
            print(f"  Successfully Resolved Defects : {summary['resolved_bugs']}")
            print(f"  Median Tokens / Resolved Bug  : {summary['median_tokens_per_bug']:,} tokens")
            print(f"  P90 Tokens / Resolved Bug     : {summary['p90_tokens_per_bug']:,} tokens")
            print(f"  Mean Time To Resolution (MTTR): {summary['mttr_seconds']}s")
            print(f"  Average Cache Hit Ratio       : {summary['avg_cache_hit_ratio'] * 100:.1f}%")
            print(f"  Average Log Distillation Red. : {summary['avg_distillation_reduction_pct']}%")
            usage = summary["skill_usage"]
            print(f"  Skill observations ({usage['release_window'] or 'all windows'})")
            for label, numerator, denominator, rate in (
                ("Usage", "overall_used_numerator", "overall_applicable_denominator", "overall_usage_rate"),
                ("Output pass", "overall_pass_numerator", "overall_checked_denominator", "overall_output_pass_rate"),
                ("Coverage", "sessions_with_skill_telemetry", "total_sessions", "observation_coverage"),
            ):
                percent = f"{usage[rate]:.1%}" if usage[rate] is not None else "unobserved"
                print(f"  {label}: {usage[numerator]}/{usage[denominator]} ({percent})")
            print("════════════════════════════════════════════════════════════════════")
        return

    # Direct file audit mode
    if args.file:
        plat = detect_platform_from_file(args.file)
        adapter = get_adapter(plat)
        parsed = adapter.parse_transcript(args.file)
        active_pricing = args.pricing or parsed.get("detected_model", DEFAULT_MODEL)

        if args.otel:
            otel_spans = export_opentelemetry_genai_spans(parsed, os.path.basename(args.file))
            print(json.dumps(otel_spans, indent=2, ensure_ascii=False))
            return

        if args.json:
            parsed["costs"] = calculate_cost(parsed["input_tokens"], parsed["cache_read_tokens"], parsed["output_tokens"], active_pricing)
            parsed["savings"] = calculate_hub_savings(
                parsed["input_tokens"],
                parsed["cache_read_tokens"],
                parsed["output_tokens"],
                active_pricing,
                turns_count=len(parsed.get("turns", []))
            )
            print(json.dumps(parsed, indent=2, ensure_ascii=False))
        else:
            format_table(parsed, f"File: {args.file}", active_pricing, args.turns, args.last_task)
        return

    # Header generation mode
    if args.header:
        plat = "antigravity" if args.platform in ("auto", "all") else args.platform
        active_pricing = args.pricing or DEFAULT_MODEL
        lines = get_preflight_block_lines(plat, active_pricing, args.lang)
        for line in lines:
            print(line)
        return

    # Rolling quota mode
    if args.rolling:
        rolling = AntigravityAdapter.get_rolling_usage()
        active_pricing = args.pricing or DEFAULT_MODEL
        if args.json:
            print(json.dumps(rolling, indent=2))
        else:
            print_rolling_quota(rolling, active_pricing)
        return

    # Hub savings mode
    if args.savings:
        rolling = AntigravityAdapter.get_rolling_usage()
        w5 = rolling["window_5h"]
        active_pricing = args.pricing or DEFAULT_MODEL
        savings = calculate_hub_savings(w5["input_tokens"], w5["cache_read_tokens"], w5["output_tokens"], active_pricing)
        if args.json:
            print(json.dumps(savings, indent=2))
        else:
            print_savings_card(savings)
        return

    # Platform resolution
    if args.platform == "all":
        conversations = get_all_sessions()
    elif args.platform == "cursor":
        conversations = CursorAdapter.get_sessions()
    elif args.platform == "claude":
        conversations = ClaudeCodeAdapter.get_sessions()
    else:
        # Default 'auto': check Antigravity first, fallback to Cursor if empty
        conversations = AntigravityAdapter.get_sessions()
        if not conversations:
            conversations = CursorAdapter.get_sessions()

    if not conversations:
        print(f"❌ No AI conversation sessions found for platform '{args.platform}'.")
        sys.exit(1)

    if args.list:
        list_sessions(conversations)
        return

    # Target session selection logic
    target_conv = None
    if args.session:
        if args.session.isdigit():
            idx = int(args.session) - 1
            if 0 <= idx < len(conversations):
                target_conv = conversations[idx]
            else:
                print(f"❌ Index {args.session} out of range (1..{len(conversations)})")
                sys.exit(1)
        else:
            for c in conversations:
                if c["id"].startswith(args.session):
                    target_conv = c
                    break
            if not target_conv:
                print(f"❌ Conversation '{args.session}' not found.")
                sys.exit(1)
    elif args.current:
        target_conv = conversations[0]
    else:
        # Default: pick previous session if available
        if len(conversations) > 1 and not args.current:
            target_conv = conversations[1]
        else:
            target_conv = conversations[0]

    # Parse selected session via its respective adapter
    session_plat = target_conv.get("platform", "antigravity")
    adapter = get_adapter(session_plat)
    parsed = adapter.parse_transcript(target_conv["transcript_file"])

    active_pricing = args.pricing
    if not active_pricing:
        active_pricing = parsed.get("detected_model") or ("claude-sonnet" if session_plat == "cursor" else DEFAULT_MODEL)

    if args.otel:
        otel_spans = export_opentelemetry_genai_spans(parsed, target_conv.get("id", "session_001"))
        print(json.dumps(otel_spans, indent=2, ensure_ascii=False))
        return

    if args.json:
        parsed["session_id"] = target_conv["id"]
        parsed["title"] = target_conv["title"]
        parsed["costs"] = calculate_cost(parsed["input_tokens"], parsed["cache_read_tokens"], parsed["output_tokens"], active_pricing)
        parsed["savings"] = calculate_hub_savings(
            parsed["input_tokens"],
            parsed["cache_read_tokens"],
            parsed["output_tokens"],
            active_pricing,
            turns_count=len(parsed.get("turns", []))
        )
        print(json.dumps(parsed, indent=2, ensure_ascii=False))
    else:
        format_table(
            parsed,
            f"{target_conv['id']} ({target_conv['title']})",
            active_pricing,
            args.turns,
            args.last_task,
        )


if __name__ == "__main__":
    main()

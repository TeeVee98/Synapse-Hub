#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/hub/telegram_bot.py — Remote Mobile Command, Control & Notification Adapter
----------------------------------------------------------------------------------
Connects Synapse Hub to Telegram Bot API (via zero-dependency stdlib urllib):
  1. Low-Noise CI/CD Alerting:
     - Default `--notify-policy failures-only` suppresses noisy green builds,
       cancelled/skipped runs, docs-only PRs, and bot/Dependabot PRs.
     - Supports `--has-changes` for actionable silent updates (e.g. Nightly PR opened).
     - Renders concise Vietnamese HTML cards with workflow name, failed jobs,
       concise JUnit RCA (scanning artifacts/ and reports/), and Actions link.
  2. Remote Command & Control:
     - /start, /help   : Shows compact command menu.
     - /status         : Displays live hub version, skill count, git SHA, and platform.
     - /ci             : Previews the formatted CI/CD status card.
     - /verify         : Runs Quality Gates DoD (verify_all.py --tier fast) with honest results.
     - /exam           : Runs The Exam (eval_runner.py) and returns composite score s(e).
     - /evolve         : Runs 1 round of Algorithm 1 tournament (self_evolving_loop.py).
     - /tokens         : Displays model routing and KV cache FinOps config.
     - /nightly        : Runs complete autonomous nightly evolution summary.
  3. Security & RBAC:
     - Enforces strict TELEGRAM_CHAT_ID whitelist; unauthorized senders are blocked.
  4. Offline Simulation:
     - Supports `--simulate "<command>"` for verification without an active Bot Token.

Usage:
  python3 tools/hub/telegram_bot.py --poll
  python3 tools/hub/telegram_bot.py --notify "Alert message"
  python3 tools/hub/telegram_bot.py --ci-notify --ci-status failure --workflow "Quality Gates CI"
  python3 tools/hub/telegram_bot.py --simulate "/status"
  python3 tools/hub/telegram_bot.py --status
"""

from __future__ import annotations

import argparse
import glob
import html as html_lib
import json
import logging
import os
import platform
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

_CORE_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_ROOT = os.path.dirname(_CORE_DIR)
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools

tools._configure_utf8()

logger = logging.getLogger("synapse.telegram_bot")

DEFAULT_API_BASE = "https://api.telegram.org/bot"

FAILURE_STATUSES = frozenset({"failure", "failed", "fail", "error", "timed_out"})
CANCELLED_STATUSES = frozenset({"cancelled", "canceled", "skipped"})
BOT_ACTORS = frozenset({
    "dependabot[bot]",
    "renovate[bot]",
    "github-actions[bot]",
    "synapse-bot[bot]",
    "release-please[bot]",
})


def load_local_env(repo_root: str) -> None:
    """Loads environment variables from local .env file if present."""
    env_file = os.path.join(repo_root, ".env")
    if os.path.exists(env_file):
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        k, v = k.strip(), v.strip().strip("'\"")
                        if k and k not in os.environ:
                            os.environ[k] = v
        except Exception as e:
            logger.debug("Failed to read .env: %s", e)


def format_timestamp(dt: Optional[datetime] = None) -> str:
    """Formats timestamp in GMT+7 (Vietnam Time) by default.
    Configurable via SYNAPSE_TZ_OFFSET (default 7) and SYNAPSE_TZ_NAME (default 'GMT+7').
    Example: '2026-11-23 08:53:03 (GMT+7)'
    """
    offset_hours = 7
    env_offset = os.environ.get("SYNAPSE_TZ_OFFSET")
    if env_offset:
        try:
            offset_hours = int(env_offset)
        except ValueError:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass

    tz = timezone(timedelta(hours=offset_hours))
    if dt is not None:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        target_dt = dt.astimezone(tz)
    else:
        target_dt = datetime.now(tz)

    tz_label = os.environ.get("SYNAPSE_TZ_NAME")
    if not tz_label:
        if offset_hours == 0:
            tz_label = "UTC"
        else:
            sign = "+" if offset_hours > 0 else ""
            tz_label = f"GMT{sign}{offset_hours}"

    return target_dt.strftime(f"%Y-%m-%d %H:%M:%S ({tz_label})")


def should_send_ci_notification(
    status: str,
    *,
    policy: str = "failures-only",
    event: Optional[str] = None,
    actor: Optional[str] = None,
    docs_only: bool = False,
    has_changes: bool = False,
) -> Tuple[bool, str]:
    """Determines whether a CI/CD notification should be dispatched under noise-reduction rules.

    Returns a (should_send, reason) tuple.
    """
    norm_policy = (policy or "failures-only").strip().lower()
    if norm_policy == "off":
        return False, "policy_off"

    norm_status = (status or "").strip().lower()
    eff_event = (event if event is not None else os.environ.get("GITHUB_EVENT_NAME", "")).strip().lower()
    eff_actor = (actor if actor is not None else os.environ.get("GITHUB_ACTOR", "")).strip().lower()

    if norm_policy == "always":
        return True, "policy_always"

    if norm_status in CANCELLED_STATUSES:
        return False, "run_cancelled_or_skipped"

    if docs_only:
        return False, "docs_only_pr"

    if eff_event == "pull_request" and (eff_actor in BOT_ACTORS or eff_actor.endswith("[bot]")):
        return False, "bot_pr"

    if norm_status in FAILURE_STATUSES:
        return True, "ci_failure"

    if has_changes:
        return True, "actionable_update"

    return False, "success_suppressed"


def _truncate_text(text: str, max_len: int) -> str:
    """Truncates single-line text cleanly with an ellipsis when exceeding max_len."""
    clean = " ".join((text or "").split())
    if len(clean) <= max_len:
        return clean
    return clean[: max(1, max_len - 1)].rstrip() + "…"


class TelegramAdapter:
    """Zero-dependency HTTP client and command router for Telegram Bot API."""

    def __init__(
        self,
        token: Optional[str] = None,
        allowed_chat_id: Optional[str] = None,
        repo_root: str = _REPO_ROOT,
    ):
        self.repo_root = os.path.abspath(repo_root)
        load_local_env(self.repo_root)
        self.token = token.strip() if token is not None else os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        if allowed_chat_id is not None:
            self.allowed_chat_id = allowed_chat_id.strip()
        else:
            self.allowed_chat_id = (
                os.environ.get("TELEGRAM_CHAT_ID", "")
                or os.environ.get("TELEGRAM_ALLOWED_USERS", "")
            ).strip()
        self.api_url = f"{DEFAULT_API_BASE}{self.token}" if self.token else ""

    def is_configured(self) -> bool:
        """Returns True if bot token and allowed chat ID are configured."""
        return bool(self.token and self.allowed_chat_id)

    # --- HTTP API Primitives (stdlib urllib) ---

    def _post(self, method: str, data: Dict[str, Any], timeout: float = 30.0) -> Dict[str, Any]:
        """Sends an HTTP POST request to the Telegram Bot API."""
        if not self.token:
            return {"ok": False, "description": "TELEGRAM_BOT_TOKEN is not configured."}

        url = f"{self.api_url}/{method}"
        encoded_data = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=encoded_data,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # validated scheme outbound HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
                raw_body = resp.read().decode("utf-8")
                return json.loads(raw_body)
        except urllib.error.HTTPError as e:
            err_msg = e.read().decode("utf-8") if e.fp else str(e)
            logger.error("Telegram API HTTPError (%d): %s", e.code, err_msg)
            return {"ok": False, "error_code": e.code, "description": err_msg}
        except Exception as e:
            logger.error("Telegram request failed: %s", e)
            return {"ok": False, "description": str(e)}

    def send_message(
        self,
        text: str,
        chat_id: Optional[str] = None,
        parse_mode: str = "HTML",
        reply_markup: Optional[Dict[str, Any]] = None,
        disable_notification: bool = False,
    ) -> Dict[str, Any]:
        """Sends a text message to the specified chat or default allowed chat."""
        target_chat = chat_id or self.allowed_chat_id
        if not target_chat:
            return {"ok": False, "description": "No target chat ID specified."}

        payload: Dict[str, Any] = {
            "chat_id": target_chat,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": True,
        }
        if disable_notification:
            payload["disable_notification"] = True
        if reply_markup:
            payload["reply_markup"] = reply_markup
        return self._post("sendMessage", payload)

    def send_photo(
        self,
        photo_path: str,
        caption: str = "",
        chat_id: Optional[str] = None,
        disable_notification: bool = False,
    ) -> Dict[str, Any]:
        """Uploads and sends a photo file via multipart/form-data."""
        target_chat = chat_id or self.allowed_chat_id
        if not self.token or not target_chat:
            return {"ok": False, "description": "Bot token or chat ID missing."}
        if not os.path.exists(photo_path):
            return {"ok": False, "description": f"Photo path does not exist: {photo_path}"}

        boundary = f"----WebKitFormBoundary{uuid.uuid4().hex}"
        body = bytearray()

        def _add_field(name: str, val: str) -> None:
            body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode("utf-8"))

        _add_field("chat_id", target_chat)
        if disable_notification:
            _add_field("disable_notification", "true")
        if caption:
            _add_field("caption", caption[:1024])  # Telegram caption max 1024 chars
            _add_field("parse_mode", "HTML")

        filename = os.path.basename(photo_path)
        mime = "image/png" if filename.lower().endswith(".png") else "image/jpeg"
        body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"{filename}\"\r\nContent-Type: {mime}\r\n\r\n".encode("utf-8"))
        with open(photo_path, "rb") as pf:
            body.extend(pf.read())
        body.extend(f"\r\n--{boundary}--\r\n".encode("utf-8"))

        url = f"{self.api_url}/sendPhoto"
        req = urllib.request.Request(
            url,
            data=bytes(body),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30.0) as resp:  # validated scheme outbound HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            logger.error("Failed to send photo: %s", e)
            return {"ok": False, "description": str(e)}

    def _collect_junit_reports(self) -> List[str]:
        """Collects candidate JUnit XML reports across standard report and CI artifact paths."""
        seen: set[str] = set()
        candidates: List[str] = []

        try:
            from tools.report.pinpoint_failure import find_latest_report

            latest_xml = find_latest_report(self.repo_root)
            if latest_xml and os.path.isfile(latest_xml):
                abs_latest = os.path.abspath(latest_xml)
                seen.add(abs_latest)
                candidates.append(abs_latest)
        except Exception as e:
            logger.debug("find_latest_report failed: %s", e)

        search_patterns = [
            os.path.join(self.repo_root, "artifacts", "**", "*.xml"),
            os.path.join(self.repo_root, "reports", "**", "*.xml"),
            os.path.join(self.repo_root, "test-results", "**", "*.xml"),
        ]
        discovered: List[str] = []
        for pat in search_patterns:
            discovered.extend(glob.glob(pat, recursive=True))
        discovered.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True)

        for path in discovered:
            abs_p = os.path.abspath(path)
            if abs_p not in seen and os.path.isfile(abs_p):
                seen.add(abs_p)
                candidates.append(abs_p)
            if len(candidates) >= 5:
                break

        return candidates

    def extract_rca_summary(self) -> str:
        """Extracts concise Root Cause Analysis from JUnit/test failure reports."""
        rca_lines: List[str] = []
        seen_tests: set[str] = set()
        try:
            from tools.core.safe_xml import safe_parse

            for xml_path in self._collect_junit_reports():
                try:
                    tree = safe_parse(xml_path)
                    root = tree.getroot()
                except Exception as parse_err:
                    logger.debug("Skipping non-JUnit XML %s: %s", xml_path, parse_err)
                    continue
                for tc in root.findall(".//testcase"):
                    fail = tc.find("failure")
                    if fail is None:
                        fail = tc.find("error")
                    if fail is None:
                        continue
                    tname = (tc.attrib.get("name") or "unknown_test").strip()
                    if tname in seen_tests:
                        continue
                    seen_tests.add(tname)
                    raw_msg = (fail.attrib.get("message") or fail.text or "Assertion error").strip()
                    first_line = _truncate_text(raw_msg.splitlines()[0] if raw_msg else "Failed", 95)
                    rca_lines.append(
                        f"• <code>{html_lib.escape(tname)}</code> — {html_lib.escape(first_line)}"
                    )
                    if len(rca_lines) >= 3:
                        return "\n".join(rca_lines)
        except Exception as e:
            logger.debug("Failed to extract RCA: %s", e)
        return "\n".join(rca_lines)

    def find_latest_screenshot(self) -> Optional[str]:
        """Finds the most recent test failure screenshot image across repo artifacts."""
        search_patterns = [
            os.path.join(self.repo_root, "reports", "screenshots", "**", "*.png"),
            os.path.join(self.repo_root, "artifacts", "**", "*.png"),
            os.path.join(self.repo_root, "test-results", "**", "*.png"),
            os.path.join(self.repo_root, "Reports", "**", "*.png"),
        ]
        candidates = []
        for pat in search_patterns:
            candidates.extend(glob.glob(pat, recursive=True))
        if not candidates:
            return None
        candidates.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True)
        return candidates[0] if candidates else None

    def _read_hub_metadata(self) -> Dict[str, Any]:
        """Reads live version, skill count, model tiers, and cache threshold from repo files."""
        meta: Dict[str, Any] = {
            "version": "unknown",
            "skills_count": 0,
            "models": {},
            "min_cache_pct": 85.0,
        }

        cfg_path = os.path.join(self.repo_root, "synapse.config.json")
        if os.path.isfile(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as fh:
                    cfg = json.load(fh)
                meta["version"] = str(cfg.get("version") or "unknown")
                models = cfg.get("model_router", {}).get("models", {})
                if isinstance(models, dict):
                    meta["models"] = models
                min_pct = cfg.get("telemetry", {}).get("min_kv_cache_hit_rate_pct")
                if isinstance(min_pct, (int, float)):
                    meta["min_cache_pct"] = float(min_pct)
            except Exception as e:
                logger.debug("Failed to read synapse.config.json: %s", e)

        skills_path = os.path.join(self.repo_root, "skills_index.json")
        if os.path.isfile(skills_path):
            try:
                with open(skills_path, "r", encoding="utf-8") as fh:
                    sdata = json.load(fh)
                skills = sdata.get("skills", [])
                if isinstance(skills, list):
                    meta["skills_count"] = len(skills)
            except Exception as e:
                logger.debug("Failed to read skills_index.json: %s", e)

        return meta

    def _format_ref_label(self, branch: str, event: str) -> str:
        """Formats branch or PR reference into a compact human-readable label."""
        if event.lower() == "pull_request":
            head_ref = os.environ.get("GITHUB_HEAD_REF", "").strip()
            pr_num = branch.split("/", 1)[0] if branch.endswith("/merge") and branch.split("/", 1)[0].isdigit() else ""
            if pr_num and head_ref:
                return f"PR #{pr_num} ({head_ref})"
            if pr_num:
                return f"PR #{pr_num}"
            if head_ref:
                return f"PR ({head_ref})"
        return branch or "main"

    def build_ci_message(
        self,
        status: str = "success",
        *,
        workflow: Optional[str] = None,
        failed_jobs: Optional[List[str]] = None,
        summary: Optional[str] = None,
    ) -> str:
        """Constructs a clean, scannable Vietnamese HTML notification card for CI/CD runs."""
        norm_status = (status or "").lower().strip()
        is_cancelled = norm_status in CANCELLED_STATUSES
        is_failure = norm_status in FAILURE_STATUSES

        repo = os.environ.get("GITHUB_REPOSITORY", "TeeVee98/Synapse-Hub")
        wf_name = (workflow or os.environ.get("GITHUB_WORKFLOW", "")).strip() or repo.split("/")[-1]
        branch = os.environ.get("GITHUB_REF_NAME", "main")
        event = os.environ.get("GITHUB_EVENT_NAME", "push")
        actor = os.environ.get("GITHUB_ACTOR", "TeeVee98")
        server_url = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
        run_id = os.environ.get("GITHUB_RUN_ID", "")
        run_url = f"{server_url}/{repo}/actions/runs/{run_id}" if run_id else f"{server_url}/{repo}/actions"

        if is_failure:
            header = f"🔴 <b>CI thất bại — {html_lib.escape(wf_name)}</b>"
        elif is_cancelled:
            header = f"⚪ <b>Đã hủy — {html_lib.escape(wf_name)}</b>"
        else:
            label = "Cập nhật" if summary else "CI đạt"
            header = f"🟢 <b>{label} — {html_lib.escape(wf_name)}</b>"

        from tools.hub.eval_runner import get_git_commit

        short_sha = get_git_commit(self.repo_root)
        commit_msg = ""
        try:
            res = subprocess.run(
                ["git", "log", "-1", "--pretty=%s"],
                cwd=self.repo_root,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=2.0,
            )
            if res.returncode == 0 and res.stdout.strip():
                commit_msg = res.stdout.strip()
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass

        ref_label = self._format_ref_label(branch, event)
        now_str = format_timestamp()

        msg_parts: List[str] = [
            header,
            f"<code>{html_lib.escape(ref_label)}</code> · <code>{html_lib.escape(short_sha)}</code> · @{html_lib.escape(actor)}",
        ]

        detail_line = (summary or "").strip() or commit_msg
        if detail_line:
            msg_parts.append(f"<i>{html_lib.escape(_truncate_text(detail_line, 95))}</i>")

        clean_jobs = [j.strip() for j in (failed_jobs or []) if j and j.strip()]
        if clean_jobs:
            jobs_html = ", ".join(f"<code>{html_lib.escape(j)}</code>" for j in clean_jobs[:6])
            msg_parts.append(f"\n<b>Job lỗi:</b> {jobs_html}")

        if is_failure:
            rca_text = self.extract_rca_summary()
            if rca_text:
                msg_parts.append(f"\n<b>Nguyên nhân (RCA):</b>\n{rca_text}")

        msg_parts.append(f"\n🕒 <code>{now_str}</code> · <a href=\"{html_lib.escape(run_url, quote=True)}\">Mở log Actions</a>")
        return "\n".join(msg_parts)

    def send_ci_notification(
        self,
        status: str = "success",
        *,
        workflow: Optional[str] = None,
        failed_jobs: Optional[List[str]] = None,
        summary: Optional[str] = None,
        notify_policy: str = "always",
        docs_only: bool = False,
        has_changes: bool = False,
        silent: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Sends a CI/CD Telegram notification if permitted by notify_policy."""
        should_send, reason = should_send_ci_notification(
            status,
            policy=notify_policy,
            docs_only=docs_only,
            has_changes=has_changes,
        )
        if not should_send:
            return {"ok": True, "skipped": True, "reason": reason}

        norm_status = (status or "").lower().strip()
        is_failure = norm_status in FAILURE_STATUSES
        use_silent = silent if silent is not None else (not is_failure)

        final_msg = self.build_ci_message(
            status=status,
            workflow=workflow,
            failed_jobs=failed_jobs,
            summary=summary,
        )

        if is_failure:
            screenshot_path = self.find_latest_screenshot()
            if screenshot_path and os.path.exists(screenshot_path):
                photo_res = self.send_photo(
                    screenshot_path,
                    caption=final_msg,
                    disable_notification=use_silent,
                )
                if photo_res.get("ok"):
                    return photo_res

        return self.send_message(final_msg, disable_notification=use_silent)

    def get_updates(self, offset: int = 0, timeout: int = 15) -> List[Dict[str, Any]]:
        """Polls for incoming messages via getUpdates."""
        payload = {"offset": offset, "timeout": timeout, "allowed_updates": ["message"]}
        res = self._post("getUpdates", payload, timeout=float(timeout + 5))
        return res.get("result", []) if res.get("ok") else []

    def check_connection(self) -> Dict[str, Any]:
        """Validates bot credentials using getMe."""
        if not self.token:
            return {"ok": False, "configured": False, "description": "TELEGRAM_BOT_TOKEN is missing"}
        res = self._post("getMe", {})
        if res.get("ok"):
            res["configured"] = True
        return res

    # --- Authorization Guard ---

    def is_authorized(self, sender_id: str) -> bool:
        """Enforces RBAC: Only messages from allowed_chat_id are accepted."""
        if not self.allowed_chat_id:
            return False
        allowed_list = [cid.strip() for cid in self.allowed_chat_id.split(",")]
        return str(sender_id) in allowed_list

    # --- Remote Command Handlers ---

    def handle_command(self, command: str, sender_id: str) -> str:
        """Routes and executes a remote command, returning an HTML-formatted reply."""
        clean_cmd = command.strip().split()[0].lower() if command else ""

        if not self.is_authorized(sender_id):
            return (
                "🚫 <b>Không có quyền truy cập</b>\n"
                f"Chat ID <code>{html_lib.escape(str(sender_id))}</code> không nằm trong danh sách cho phép."
            )

        handlers = {
            "/start": self._cmd_help,
            "/help": self._cmd_help,
            "/status": self._cmd_status,
            "/verify": self._cmd_verify,
            "/gates": self._cmd_verify,
            "/exam": self._cmd_exam,
            "/eval": self._cmd_exam,
            "/evolve": self._cmd_evolve,
            "/tokens": self._cmd_tokens,
            "/nightly": self._cmd_nightly,
            "/ci": self.build_ci_message,
            "/ci_report": self.build_ci_message,
        }
        handler = handlers.get(clean_cmd)
        if handler is not None:
            return handler()

        return (
            f"❓ Lệnh không hỗ trợ: <code>{html_lib.escape(command)}</code>\n"
            "Gõ /help để xem danh sách lệnh."
        )

    def _cmd_help(self) -> str:
        return (
            "🎛️ <b>Synapse Hub — Điều khiển nhanh</b>\n\n"
            "• /status — Trạng thái Hub, commit và phiên bản\n"
            "• /ci — Xem thẻ trạng thái CI/CD gần nhất\n"
            "• /verify — Chạy nhanh Quality Gates DoD\n"
            "• /exam — Chấm điểm chuẩn s(e)\n"
            "• /evolve — Chạy 1 vòng tự tối ưu (Algorithm 1)\n"
            "• /tokens — Cấu hình model & KV cache FinOps\n"
            "• /nightly — Tổng hợp tiến hóa đêm\n"
            "• /help — Hiện danh sách lệnh này"
        )

    def _cmd_status(self) -> str:
        from tools.hub.eval_runner import get_git_commit

        commit = get_git_commit(self.repo_root)
        now_str = format_timestamp()
        meta = self._read_hub_metadata()
        runtime = f"Python {sys.version_info.major}.{sys.version_info.minor} · {platform.system()}"

        state_file = os.path.join(self.repo_root, "project_state.json")
        overall = "READY"
        tasks_done = "0/0"
        if os.path.exists(state_file):
            try:
                with open(state_file, "r", encoding="utf-8") as f:
                    sdata = json.load(f)
                    overall = str(sdata.get("overall_status", "READY"))
                    tlist = sdata.get("tasks", [])
                    done_cnt = sum(1 for t in tlist if isinstance(t, dict) and t.get("status") == "DONE")
                    tasks_done = f"{done_cnt}/{len(tlist)}"
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass

        return (
            "📊 <b>Trạng thái Synapse Hub</b>\n\n"
            f"• <b>Phiên bản:</b> <code>v{html_lib.escape(meta['version'])}</code> ({html_lib.escape(overall)})\n"
            f"• <b>Commit:</b> <code>{html_lib.escape(commit)}</code> · Task: <code>{tasks_done}</code>\n"
            f"• <b>Skills:</b> <code>{meta['skills_count']}</code> · <code>{html_lib.escape(runtime)}</code>\n"
            f"🕒 <code>{now_str}</code>"
        )

    def _cmd_verify(self) -> str:
        from tools.core.verify_all import LAST_GATE_METRICS, run_all_gates

        t0 = time.time()
        rc = run_all_gates(self.repo_root, mode="HUB", fast=True, tier="fast", output_format="text")
        elapsed = round(time.time() - t0, 2)

        g8 = LAST_GATE_METRICS.get("gate_8", {})
        raw_mut = g8.get("mutation_score")
        mut_label = f"{float(raw_mut):0.2f}%" if isinstance(raw_mut, (int, float)) else "N/A"

        failed_gates = [
            k
            for k, v in LAST_GATE_METRICS.items()
            if isinstance(v, dict) and str(v.get("status", "")).upper() in ("FAIL", "FAILED", "ERROR")
        ]

        icon = "✅" if rc == 0 else "🔴"
        status_text = "Đạt chuẩn DoD" if rc == 0 else f"Thất bại (mã thoát {rc})"

        lines = [
            f"{icon} <b>Kiểm định Quality Gates (Fast)</b>\n",
            f"• <b>Kết quả:</b> <b>{status_text}</b>",
            f"• <b>Thời gian:</b> <code>{elapsed}s</code> · <b>Mutation:</b> <code>{mut_label}</code>",
        ]
        if failed_gates:
            gates_html = ", ".join(f"<code>{html_lib.escape(g)}</code>" for g in failed_gates[:6])
            lines.append(f"• <b>Cổng lỗi:</b> {gates_html}")
        elif rc != 0:
            lines.append("• <b>Chi tiết:</b> Kiểm tra log verify_all để xem cổng bị chặn.")

        return "\n".join(lines)

    def _cmd_exam(self) -> str:
        from tools.hub.eval_runner import EvalRunner

        runner = EvalRunner(repo_root=self.repo_root, tier="fast")
        res = runner.evaluate(compare_baseline=True, silent=True)

        score = res.get("score", {}).get("composite_score", 0.0)
        components = res.get("score", {}).get("components", {})
        retention = res.get("retention", {})
        decision = retention.get("decision", "ACCEPTED")
        delta = retention.get("delta_score", 0.0)

        icon = "🏆" if "ACCEPTED" in decision else "🔴"
        return (
            f"{icon} <b>Kết quả The Exam</b>\n\n"
            f"• <b>Điểm s(e):</b> <b>{score:0.2f}/100</b> (<code>{delta:+0.2f}</code>) · <b>{html_lib.escape(str(decision))}</b>\n"
            f"• Gates: <code>{components.get('gates', {}).get('contribution', 0.0):0.1f}</code> · "
            f"Tests: <code>{components.get('tests', {}).get('contribution', 0.0):0.1f}</code> · "
            f"Mutation: <code>{components.get('mutation', {}).get('contribution', 0.0):0.1f}</code> · "
            f"Harness: <code>{components.get('harness', {}).get('contribution', 0.0):0.1f}</code>\n"
            f"<i>{html_lib.escape(str(retention.get('note', 'Đạt điều kiện giữ chuẩn.')))}</i>"
        )

    def _cmd_evolve(self) -> str:
        from tools.hub.self_evolving_loop import SelfEvolvingLoop

        loop = SelfEvolvingLoop(repo_root=self.repo_root, candidate_count=8, tier="fast")
        res = loop.run_tournament_round(round_num=1)

        b_score = res.get("baseline_score", 0.0)
        n_score = res.get("new_score", 0.0)
        delta = res.get("delta_score", 0.0)
        winner = res.get("winner_selected")
        strat = res.get("winner_strategy", "None")

        lines = [
            "🧬 <b>Vòng tự tối ưu (Algorithm 1)</b>\n",
            f"• <b>Điểm:</b> <code>{b_score:0.2f}</code> → <b>{n_score:0.2f}</b> (<code>{delta:+0.2f}</code>)",
        ]
        for c in res.get("candidates", [])[:5]:
            badge = "🏆" if (winner and c["id"] == winner) else ("✅" if c["retention_passed"] else "❌")
            lines.append(
                f"• {badge} <code>{html_lib.escape(str(c['id']))}</code> "
                f"({html_lib.escape(str(c['strategy'])[:22])}): <code>{c['score']:0.2f}</code>"
            )

        if winner:
            lines.append(f"\n🎉 Chọn <code>{html_lib.escape(str(winner))}</code> ({html_lib.escape(str(strat))}).")
        else:
            lines.append("\n🛡️ Giữ nguyên mốc hiện tại (chưa có ứng viên vượt trội).")

        return "\n".join(lines)

    def _cmd_tokens(self) -> str:
        meta = self._read_hub_metadata()
        models = meta.get("models", {})
        model_summary = ", ".join(f"{k}: {v}" for k, v in models.items()) if models else "Cấu hình mặc định"
        min_cache = meta.get("min_cache_pct", 85.0)
        return (
            "💰 <b>Cấu hình Token &amp; KV Cache (FinOps)</b>\n\n"
            f"• <b>Model router:</b> <code>{html_lib.escape(model_summary)}</code>\n"
            f"• <b>Ngưỡng KV Cache:</b> <code>≥ {min_cache:0.1f}%</code>\n"
            "• <b>Prefix:</b> <code>Immutable Anchor Prefix (AGENTS.md Sec 0.2)</code>"
        )

    def _cmd_nightly(self) -> str:
        exam_summary = self._cmd_exam()
        evolve_summary = self._cmd_evolve()
        return (
            "🌙 <b>Tổng hợp Nightly Evolution</b>\n\n"
            f"{exam_summary}\n\n"
            f"{evolve_summary}"
        )

    # --- Live Polling Daemon ---

    def _handle_incoming_update(self, update: Dict[str, Any]) -> None:
        """Processes a single Telegram message update from long-polling."""
        message = update.get("message", {})
        text = message.get("text", "")
        if not text.startswith("/"):
            return

        chat = message.get("chat", {})
        sender_id = str(chat.get("id", ""))
        username = chat.get("username", "Unknown")
        print(f"📩 [{datetime.now().strftime('%H:%M:%S')}] Received from @{username} ({sender_id}): {text}")

        clean_cmd = text.strip().split()[0].lower()
        if clean_cmd in ("/evolve", "/nightly"):
            self.send_message(
                "⏳ Đang chạy vòng tự tối ưu, chờ khoảng ~35s nhé...",
                chat_id=sender_id,
                disable_notification=True,
            )
        reply_html = self.handle_command(text, sender_id)
        self.send_message(reply_html, chat_id=sender_id)
        print(f"   ↳ Replied to {sender_id}.")

    def start_polling(self, interval_sec: float = 2.0) -> None:
        """Starts the long-polling loop to listen for incoming Telegram commands."""
        print(f"🤖 Telegram Bot Daemon started for chat: {self.allowed_chat_id or 'ALL'}")
        print("   Listening for remote commands (/verify, /exam, /evolve, /status, /tokens)...")

        offset = 0
        while True:
            try:
                for update in self.get_updates(offset=offset, timeout=10):
                    offset = max(offset, update.get("update_id", 0) + 1)
                    self._handle_incoming_update(update)
                time.sleep(interval_sec)  # synapse-ignore: HARD_DELAY_ANTI_PATTERN
            except KeyboardInterrupt:
                print("\n🛑 Telegram Bot Daemon stopped by user.")
                break
            except Exception as e:
                logger.error("Polling error: %s", e)
                time.sleep(5.0)  # synapse-ignore: EXCESSIVE_HARD_DELAY, HARD_DELAY_ANTI_PATTERN


def send_telegram_notification(
    message: str,
    token: Optional[str] = None,
    chat_id: Optional[str] = None,
    disable_notification: bool = False,
) -> bool:
    """Convenience utility function to send a push notification from anywhere in the codebase."""
    adapter = TelegramAdapter(token=token, allowed_chat_id=chat_id)
    if not adapter.token or not adapter.allowed_chat_id:
        logger.debug("Telegram credentials not configured; notification skipped.")
        return False
    res = adapter.send_message(message, disable_notification=disable_notification)
    return res.get("ok", False)


def main() -> int:
    parser = argparse.ArgumentParser(description="Synapse Hub Telegram Mobile Control Adapter")
    parser.add_argument("--poll", action="store_true", help="Start long-polling listener daemon")
    parser.add_argument("--notify", type=str, default="", help="Send a one-off push notification")
    parser.add_argument("--ci-notify", action="store_true", help="Send automated GitHub Actions CI/CD notification")
    parser.add_argument("--ci-status", type=str, default="success", help="CI build status ('success', 'failure', or 'cancelled')")
    parser.add_argument(
        "--notify-policy",
        type=str,
        choices=["failures-only", "always", "off"],
        default="failures-only",
        help="Notification filter policy for --ci-notify (default: failures-only)",
    )
    parser.add_argument("--workflow", type=str, default="", help="Workflow display name override")
    parser.add_argument("--failed-jobs", type=str, default="", help="Comma-separated list of failed job names")
    parser.add_argument("--summary", type=str, default="", help="Short failure or update summary line")
    parser.add_argument("--docs-only", action="store_true", help="Mark run as docs-only PR to suppress notification")
    parser.add_argument("--has-changes", action="store_true", help="Signal actionable update (e.g. PR opened) under failures-only policy")
    parser.add_argument("--silent", action="store_true", help="Send Telegram notification silently (disable_notification=true)")
    parser.add_argument("--simulate", type=str, default="", help="Simulate a remote command offline (/verify, /exam, /evolve)")
    parser.add_argument("--status", action="store_true", help="Check Telegram Bot API connection status")
    parser.add_argument("--chat-id", type=str, default=None, help="Target chat ID override")
    args = parser.parse_args()

    adapter = TelegramAdapter(allowed_chat_id=args.chat_id)

    if args.ci_notify:
        if not adapter.is_configured():
            print("[INFO] Telegram credentials missing; CI notification bypassed.")
            return 0
        parsed_jobs = [j.strip() for j in args.failed_jobs.split(",") if j.strip()] if args.failed_jobs else None
        res = adapter.send_ci_notification(
            status=args.ci_status,
            workflow=args.workflow or None,
            failed_jobs=parsed_jobs,
            summary=args.summary or None,
            notify_policy=args.notify_policy,
            docs_only=args.docs_only,
            has_changes=args.has_changes,
            silent=True if args.silent else None,
        )
        if res.get("skipped"):
            print(f"CI notification skipped ({res.get('reason')}).")
            return 0
        print(f"CI notification sent: {res.get('ok')}")
        return 0

    if args.status:
        conn = adapter.check_connection()
        print(json.dumps(conn, indent=2))
        return 0 if conn.get("ok") else 1

    if args.simulate:
        sim_id = adapter.allowed_chat_id or "simulated_owner"
        adapter.allowed_chat_id = sim_id
        reply = adapter.handle_command(args.simulate, sender_id=sim_id)
        from tools.core.ansi import palette as _ansi_palette
        _c = _ansi_palette()
        clean_text = reply.replace("<b>", _c["BOLD"]).replace("</b>", _c["RESET"])
        clean_text = clean_text.replace("<code>", _c["CYAN"]).replace("</code>", _c["RESET"])
        clean_text = clean_text.replace("<i>", _c["ITALIC"]).replace("</i>", _c["RESET"])
        print("\n" + "=" * 60)
        print("  📱 TELEGRAM MESSAGE PREVIEW (SIMULATED)")
        print("=" * 60)
        print(clean_text)
        print("=" * 60 + "\n")
        return 0

    if args.notify:
        formatted_msg = args.notify.replace("\\n", "\n")
        if not adapter.is_configured():
            print("[WARN] TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is not set in environment.")
            print(f"Simulated notification output:\n{formatted_msg}")
            return 0
        res = adapter.send_message(formatted_msg, disable_notification=args.silent)
        print(f"Notification sent: {res.get('ok')}")
        return 0 if res.get("ok") else 1

    if args.poll:
        if not adapter.is_configured():
            print("[ERROR] Cannot start polling: TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID missing.")
            print("Set environment variables:")
            print("  export TELEGRAM_BOT_TOKEN='your_bot_token_from_botfather'")
            print("  export TELEGRAM_CHAT_ID='your_telegram_numeric_id'")
            return 1
        adapter.start_polling()
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())

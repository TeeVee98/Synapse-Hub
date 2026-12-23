# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Zero-token VI/EN instant URL and allowlisted desktop app launcher (<5ms resolve)."""

from __future__ import annotations

from dataclasses import dataclass
import os
import re
import shutil
import subprocess
import sys
import time
from typing import Callable, Dict, Literal, Optional, Tuple
from urllib.parse import quote_plus, urlsplit
import webbrowser

from tools.computer_use.contracts import CuMode
from tools.computer_use.grounding.ax_matcher import fold_diacritics

InstantKind = Literal["open_url_system", "open_app"]
CommandRunner = Callable[[list[str]], tuple[int, str]]

_WS_RE = re.compile(r"\s+")
_EXPLICIT_URL_RE = re.compile(r"https?://[^\s<>'\"`]+", re.IGNORECASE)
_BARE_DOMAIN_RE = re.compile(
    r"^(?:localhost(?::\d{1,5})?|(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24})(?:/[^\s<>'\"`]*)?$",
    re.IGNORECASE,
)
_DOMAIN_IN_TEXT_RE = re.compile(
    r"(?<![@/\w])((?:localhost:\d{1,5}|(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:com|net|org|io|dev|ai|vn|edu|gov|co|app|me|tv|gg)(?:\.[a-z]{2,3})?)(?:/[^\s<>'\"`,;]*)?)",
    re.IGNORECASE,
)
_OPEN_PREFIX_RE = re.compile(
    r"^(?:hay\s+|vui\s+long\s+|please\s+|lam\s+on\s+)?"
    r"(?:mo|vao|chay|bat|khoi\s+chay|khoi\s+dong|truy\s+cap|open|launch|start|go\s+to|navigate\s+to|visit)\s+"
    r"(.+)$",
    re.IGNORECASE,
)
_TRAILING_NOISE_RE = re.compile(
    r"(?:\s+(?:giup\s+toi|giup\s+minh|giup\s+t|cho\s+toi|cho\s+minh|cho\s+t|giup|nhe|nha|di|thu|"
    r"please|tren\s+trinh\s+duyet\s+cua\s+may|tren\s+trinh\s+duyet|tren\s+may\s+tinh|tren\s+may|"
    r"in\s+browser|on\s+browser|in\s+the\s+browser|on\s+my\s+computer|app|ung\s+dung|phan\s+mem))+$",
    re.IGNORECASE,
)
_LEADING_NOISE_RE = re.compile(
    r"^(?:trang\s+web|trang|website|site|web|ung\s+dung|phan\s+mem|app|the)\s+",
    re.IGNORECASE,
)
_YT_SEARCH_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:mo|vao|open|visit|go\s+to)?\s*(?:youtube|yt)\s+(?:tim\s+kiem|tim|search|play|phat|xem)\s+(.+)$", re.IGNORECASE),
    re.compile(r"^(?:tim\s+kiem|tim|search|play|phat|xem)\s+(.+?)\s+(?:tren|on|in)\s+(?:youtube|yt)$", re.IGNORECASE),
)
_GOOGLE_SEARCH_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:mo|vao|open|visit|go\s+to)?\s*google\s+(?:tim\s+kiem|tim|search)\s+(.+)$", re.IGNORECASE),
    re.compile(r"^(?:tim\s+kiem|tim|search|google)\s+(.+?)(?:\s+(?:tren|on|in)\s+google)?$", re.IGNORECASE),
)
_MULTI_STEP_MARKERS: Tuple[str, ...] = (
    ",", ";", " and ", " then ", " va ", " roi ", " sau do ", " sau khi ",
    " kiem tra ", " assert ", " verify ", " test ", " click ", " bam ", " nhan ",
    " dien ", " nhap ", " fill ", " type ", " login ", " dang nhap ", " comment ",
    " bug ", " report ", " bao cao ", " export ", " xuat ", " xoa ", " delete ",
    " submit ", " gui ",
)
_SHELL_META_RE = re.compile(r"[;&|`$<>\\]")


@dataclass(frozen=True)
class InstantCommand:
    kind: InstantKind
    target: str
    display_name: str
    summary: str
    query: str = ""


@dataclass(frozen=True)
class _AppSpec:
    display_name: str
    darwin: Tuple[str, ...] = ()
    win32: Tuple[str, ...] = ()
    linux: Tuple[str, ...] = ()


@dataclass(frozen=True)
class _SiteSpec:
    display_name: str
    url: str
    search_template: str = ""


_APPS: Dict[str, _AppSpec] = {
    "excel": _AppSpec("Microsoft Excel", ("Microsoft Excel",), ("excel.exe",), ("libreoffice", "localc")),
    "word": _AppSpec("Microsoft Word", ("Microsoft Word",), ("winword.exe",), ("libreoffice", "lowriter")),
    "powerpoint": _AppSpec("Microsoft PowerPoint", ("Microsoft PowerPoint",), ("powerpnt.exe",), ("libreoffice", "loimpress")),
    "numbers": _AppSpec("Numbers", ("Numbers",), (), ()),
    "pages": _AppSpec("Pages", ("Pages",), (), ()),
    "keynote": _AppSpec("Keynote", ("Keynote",), (), ()),
    "chrome": _AppSpec("Google Chrome", ("Google Chrome",), ("chrome.exe",), ("google-chrome", "chromium")),
    "safari": _AppSpec("Safari", ("Safari",), (), ()),
    "firefox": _AppSpec("Firefox", ("Firefox",), ("firefox.exe",), ("firefox",)),
    "edge": _AppSpec("Microsoft Edge", ("Microsoft Edge",), ("msedge.exe",), ("microsoft-edge",)),
    "arc": _AppSpec("Arc", ("Arc",), (), ()),
    "brave": _AppSpec("Brave Browser", ("Brave Browser",), ("brave.exe",), ("brave-browser",)),
    "calculator": _AppSpec("Calculator", ("Calculator",), ("calc.exe",), ("gnome-calculator", "kcalc")),
    "notes": _AppSpec("Notes", ("Notes",), ("notepad.exe",), ("gedit",)),
    "finder": _AppSpec("Finder", ("Finder",), ("explorer.exe",), ("nautilus", "xdg-open")),
    "calendar": _AppSpec("Calendar", ("Calendar",), (), ()),
    "mail": _AppSpec("Mail", ("Mail",), (), ()),
    "preview": _AppSpec("Preview", ("Preview",), (), ()),
    "terminal": _AppSpec("Terminal", ("Terminal",), ("wt.exe", "cmd.exe"), ("gnome-terminal", "xterm")),
    "vscode": _AppSpec("Visual Studio Code", ("Visual Studio Code",), ("Code.exe", "code.cmd"), ("code",)),
    "slack": _AppSpec("Slack", ("Slack",), ("slack.exe",), ("slack",)),
    "zalo": _AppSpec("Zalo", ("Zalo",), ("Zalo.exe",), ()),
    "telegram": _AppSpec("Telegram", ("Telegram",), ("Telegram.exe",), ("telegram-desktop",)),
    "spotify": _AppSpec("Spotify", ("Spotify",), ("Spotify.exe",), ("spotify",)),
    "postman": _AppSpec("Postman", ("Postman",), ("Postman.exe",), ("postman",)),
    "docker": _AppSpec("Docker", ("Docker",), ("Docker Desktop.exe",), ()),
    "settings": _AppSpec("System Settings", ("System Settings", "System Preferences"), ("ms-settings:",), ("gnome-control-center",)),
    "textedit": _AppSpec("TextEdit", ("TextEdit",), ("notepad.exe",), ("gedit",)),
    "activity_monitor": _AppSpec("Activity Monitor", ("Activity Monitor",), ("taskmgr.exe",), ("gnome-system-monitor",)),
}

APP_ALIASES: Dict[str, _AppSpec] = {
    "excel": _APPS["excel"],
    "microsoft excel": _APPS["excel"],
    "ms excel": _APPS["excel"],
    "bang tinh": _APPS["excel"],
    "word": _APPS["word"],
    "microsoft word": _APPS["word"],
    "ms word": _APPS["word"],
    "powerpoint": _APPS["powerpoint"],
    "microsoft powerpoint": _APPS["powerpoint"],
    "ms powerpoint": _APPS["powerpoint"],
    "ppt": _APPS["powerpoint"],
    "numbers": _APPS["numbers"],
    "pages": _APPS["pages"],
    "keynote": _APPS["keynote"],
    "chrome": _APPS["chrome"],
    "google chrome": _APPS["chrome"],
    "safari": _APPS["safari"],
    "firefox": _APPS["firefox"],
    "edge": _APPS["edge"],
    "microsoft edge": _APPS["edge"],
    "arc": _APPS["arc"],
    "brave": _APPS["brave"],
    "calculator": _APPS["calculator"],
    "calc": _APPS["calculator"],
    "may tinh": _APPS["calculator"],
    "notes": _APPS["notes"],
    "ghi chu": _APPS["notes"],
    "notepad": _APPS["notes"],
    "finder": _APPS["finder"],
    "file explorer": _APPS["finder"],
    "explorer": _APPS["finder"],
    "thu muc": _APPS["finder"],
    "calendar": _APPS["calendar"],
    "lich": _APPS["calendar"],
    "mail": _APPS["mail"],
    "preview": _APPS["preview"],
    "terminal": _APPS["terminal"],
    "iterm": _APPS["terminal"],
    "vscode": _APPS["vscode"],
    "vs code": _APPS["vscode"],
    "visual studio code": _APPS["vscode"],
    "slack": _APPS["slack"],
    "zalo": _APPS["zalo"],
    "telegram": _APPS["telegram"],
    "spotify": _APPS["spotify"],
    "postman": _APPS["postman"],
    "docker": _APPS["docker"],
    "docker desktop": _APPS["docker"],
    "system settings": _APPS["settings"],
    "system preferences": _APPS["settings"],
    "settings": _APPS["settings"],
    "cai dat": _APPS["settings"],
    "textedit": _APPS["textedit"],
    "text edit": _APPS["textedit"],
    "activity monitor": _APPS["activity_monitor"],
    "task manager": _APPS["activity_monitor"],
}

_ALLOWED_APP_TARGETS: frozenset[str] = frozenset(
    name
    for spec in _APPS.values()
    for name in (*spec.darwin, *spec.win32, *spec.linux)
)

SITE_ALIASES: Dict[str, _SiteSpec] = {
    "youtube": _SiteSpec("YouTube", "https://www.youtube.com", "https://www.youtube.com/results?search_query={q}"),
    "yt": _SiteSpec("YouTube", "https://www.youtube.com", "https://www.youtube.com/results?search_query={q}"),
    "google": _SiteSpec("Google", "https://www.google.com", "https://www.google.com/search?q={q}"),
    "gmail": _SiteSpec("Gmail", "https://mail.google.com"),
    "github": _SiteSpec("GitHub", "https://github.com"),
    "facebook": _SiteSpec("Facebook", "https://www.facebook.com"),
    "fb": _SiteSpec("Facebook", "https://www.facebook.com"),
    "chatgpt": _SiteSpec("ChatGPT", "https://chatgpt.com"),
    "claude": _SiteSpec("Claude", "https://claude.ai"),
    "gemini": _SiteSpec("Gemini", "https://gemini.google.com"),
    "notion": _SiteSpec("Notion", "https://www.notion.so"),
    "figma": _SiteSpec("Figma", "https://www.figma.com"),
    "jira": _SiteSpec("Jira", "https://www.atlassian.com/software/jira"),
    "docs": _SiteSpec("Google Docs", "https://docs.google.com"),
    "google docs": _SiteSpec("Google Docs", "https://docs.google.com"),
    "sheets": _SiteSpec("Google Sheets", "https://sheets.google.com"),
    "google sheets": _SiteSpec("Google Sheets", "https://sheets.google.com"),
    "drive": _SiteSpec("Google Drive", "https://drive.google.com"),
    "google drive": _SiteSpec("Google Drive", "https://drive.google.com"),
    "translate": _SiteSpec("Google Translate", "https://translate.google.com"),
    "google translate": _SiteSpec("Google Translate", "https://translate.google.com"),
    "google dich": _SiteSpec("Google Translate", "https://translate.google.com"),
    "maps": _SiteSpec("Google Maps", "https://maps.google.com"),
    "google maps": _SiteSpec("Google Maps", "https://maps.google.com"),
    "wikipedia": _SiteSpec("Wikipedia", "https://vi.wikipedia.org"),
    "wiki": _SiteSpec("Wikipedia", "https://vi.wikipedia.org"),
    "vnexpress": _SiteSpec("VnExpress", "https://vnexpress.net"),
    "dantri": _SiteSpec("Dan Tri", "https://dantri.com.vn"),
    "shopee": _SiteSpec("Shopee", "https://shopee.vn"),
    "lazada": _SiteSpec("Lazada", "https://www.lazada.vn"),
    "tiktok": _SiteSpec("TikTok", "https://www.tiktok.com"),
    "x": _SiteSpec("X", "https://x.com"),
    "twitter": _SiteSpec("X", "https://x.com"),
    "linkedin": _SiteSpec("LinkedIn", "https://www.linkedin.com"),
    "reddit": _SiteSpec("Reddit", "https://www.reddit.com"),
    "stackoverflow": _SiteSpec("Stack Overflow", "https://stackoverflow.com"),
    "stack overflow": _SiteSpec("Stack Overflow", "https://stackoverflow.com"),
}

_ALLOWED_PLATFORM_ORDER: Tuple[str, ...] = ("darwin", "win32", "linux")


def _clean_text(text: str) -> str:
    return _WS_RE.sub(" ", fold_diacritics(text or "")).strip()


def _validate_http_url(url: str) -> Optional[str]:
    candidate = (url or "").strip().rstrip(".,;")
    if not candidate or re.search(r"[\s\\\x00-\x1f]", candidate):
        return None
    parsed = urlsplit(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
        return None
    if parsed.port == 0:
        return None
    host = parsed.hostname.lower()
    if host != "localhost" and "." not in host:
        return None
    return candidate


def _normalize_target_phrase(phrase: str) -> str:
    cleaned = _WS_RE.sub(" ", phrase).strip(" .!?\"'")
    cleaned = _TRAILING_NOISE_RE.sub("", cleaned).strip(" .!?\"'")
    cleaned = _LEADING_NOISE_RE.sub("", cleaned).strip(" .!?\"'")
    return cleaned


def _strip_trailing_noise_raw(raw: str) -> str:
    return _WS_RE.sub(" ", raw).strip(" .!?\"'")


def _has_multi_step_marker(folded: str) -> bool:
    padded = f" {folded} "
    return any(marker in padded for marker in _MULTI_STEP_MARKERS)


def _extract_raw_query(raw_stripped: str, pat: re.Pattern[str], fallback: str) -> str:
    """Recover original Vietnamese diacritics for a matched search query by word span."""
    m_raw = pat.match(raw_stripped)
    if m_raw is not None:
        return m_raw.group(1).strip(" '\"?.!")
    # Fold word-by-word to align raw tokens with the folded query words.
    raw_words = raw_stripped.split()
    fold_words = [_clean_text(w) for w in raw_words]
    target_words = fallback.split()
    n = len(target_words)
    if n > 0:
        for i in range(len(fold_words) - n + 1):
            if fold_words[i:i + n] == target_words:
                return " ".join(raw_words[i:i + n]).strip(" '\"?.!")
    return fallback


def _match_search(folded: str, raw: str) -> Optional[InstantCommand]:
    # Preserve original diacritics for search queries when possible.
    raw_stripped = _strip_trailing_noise_raw(raw)
    raw_stripped = re.sub(
        r"\s+(?:giúp\s+tôi|giúp\s+mình|giúp\s+t|cho\s+tôi|cho\s+mình|cho\s+t|nhé|nha|đi|giup\s+toi|giup\s+t|cho\s+toi|cho\s+t|nhe|nha|di|please|trên\s+trình\s+duyệt|tren\s+trinh\s+duyet)$",
        "",
        raw_stripped,
        flags=re.IGNORECASE,
    ).strip()
    for pat in _YT_SEARCH_PATTERNS:
        m_fold = pat.match(folded)
        if m_fold is not None:
            query = _extract_raw_query(raw_stripped, pat, m_fold.group(1).strip(" '\"?.!"))
            if query and not _SHELL_META_RE.search(query):
                url = SITE_ALIASES["youtube"].search_template.format(q=quote_plus(query))
                return InstantCommand("open_url_system", url, "YouTube", f"Search YouTube: {query}", query=query)
    for pat in _GOOGLE_SEARCH_PATTERNS:
        m_fold = pat.match(folded)
        if m_fold is None:
            continue
        query = _extract_raw_query(raw_stripped, pat, m_fold.group(1).strip(" '\"?.!"))
        if not query or _SHELL_META_RE.search(query):
            continue
        # Do not hijack bare app/site opens like "google chrome" or "google docs".
        if f"google {query.lower()}" in APP_ALIASES or f"google {query.lower()}" in SITE_ALIASES:
            continue
        url = SITE_ALIASES["google"].search_template.format(q=quote_plus(query))
        return InstantCommand("open_url_system", url, "Google", f"Search Google: {query}", query=query)
    return None


def _pick_app_target(spec: _AppSpec, platform: str) -> str:
    if platform == "darwin":
        return spec.darwin[0] if spec.darwin else spec.display_name
    if platform == "win32":
        return spec.win32[0] if spec.win32 else spec.display_name
    return spec.linux[0] if spec.linux else spec.display_name


def _resolve_target(target_phrase: str, raw_after_prefix: str, platform: str) -> Optional[InstantCommand]:
    if not target_phrase or _SHELL_META_RE.search(target_phrase):
        return None
    app = APP_ALIASES.get(target_phrase)
    if app is not None:
        return InstantCommand(
            kind="open_app",
            target=_pick_app_target(app, platform),
            display_name=app.display_name,
            summary=f"Open {app.display_name}",
        )
    site = SITE_ALIASES.get(target_phrase)
    if site is not None:
        return InstantCommand(
            kind="open_url_system",
            target=site.url,
            display_name=site.display_name,
            summary=f"Open {site.display_name}",
        )
    m_url = _EXPLICIT_URL_RE.fullmatch(raw_after_prefix.strip())
    if m_url is not None:
        valid = _validate_http_url(m_url.group(0))
        if valid is not None:
            host = urlsplit(valid).hostname or valid
            return InstantCommand("open_url_system", valid, host, f"Open {valid}")
    token = raw_after_prefix.strip().rstrip(".,;")
    if token and _BARE_DOMAIN_RE.fullmatch(token) and not _SHELL_META_RE.search(token):
        scheme = "http://" if token.lower().startswith("localhost") else "https://"
        valid = _validate_http_url(scheme + token)
        if valid is not None:
            host = urlsplit(valid).hostname or valid
            return InstantCommand("open_url_system", valid, host, f"Open {valid}")
    return None


def resolve_instant_command(
    goal: str,
    *,
    has_testcase: bool = False,
    has_url: bool = False,
    platform: Optional[str] = None,
) -> Optional[InstantCommand]:
    """Resolve a simple single-step VI/EN open/launch/search request in <1ms with zero LLM tokens."""
    if has_testcase or has_url:
        return None
    raw = (goal or "").strip()
    if not raw or raw.startswith(("[", "{")) or _SHELL_META_RE.search(raw):
        return None
    plat = platform or sys.platform
    folded = _clean_text(raw)
    if not folded or _has_multi_step_marker(folded):
        return None

    # First check explicit search intents (YouTube / Google).
    search_cmd = _match_search(folded, raw)
    if search_cmd is not None:
        return search_cmd

    # Check open/launch prefix forms (e.g. "mở youtube", "mở excel giúp tôi", "open github.com").
    match = _OPEN_PREFIX_RE.match(folded)
    if match is not None:
        after_folded = _normalize_target_phrase(match.group(1))
        raw_norm = _WS_RE.sub(" ", raw).strip()
        # Preserve original URL path case while retaining any stray extra tokens.
        raw_after_match = re.sub(
            r"^(?:hãy\s+|hay\s+|vui\s+lòng\s+|vui\s+long\s+|please\s+|làm\s+ơn\s+|lam\s+on\s+)?"
            r"(?:mở|mo|vào|vao|chạy|chay|bật|bat|khởi\s+chạy|khoi\s+chay|khởi\s+động|khoi\s+dong|"
            r"truy\s+cập|truy\s+cap|open|launch|start|go\s+to|navigate\s+to|visit)\s+",
            "",
            raw_norm,
            flags=re.IGNORECASE,
        ).strip()
        return _resolve_target(after_folded, raw_after_match, plat)

    # Check bare single site/app alias or explicit URL/domain (e.g. "youtube", "excel", "github.com").
    bare = _normalize_target_phrase(folded)
    if bare in APP_ALIASES or bare in SITE_ALIASES:
        return _resolve_target(bare, bare, plat)
    if _EXPLICIT_URL_RE.fullmatch(raw) or _BARE_DOMAIN_RE.fullmatch(raw):
        return _resolve_target(bare, raw, plat)
    return None


def extract_implied_url(goal: str) -> str:
    """Infer a starting HTTP(S) URL from natural text so Playwright skips about:blank."""
    raw = (goal or "").strip()
    if not raw or raw.startswith(("[", "{")):
        return ""
    m_url = _EXPLICIT_URL_RE.search(raw)
    if m_url is not None:
        valid = _validate_http_url(m_url.group(0))
        if valid is not None:
            return valid
    m_dom = _DOMAIN_IN_TEXT_RE.search(raw)
    if m_dom is not None:
        token = m_dom.group(1).rstrip(".,;")
        scheme = "http://" if token.lower().startswith("localhost") else "https://"
        valid = _validate_http_url(scheme + token)
        if valid is not None:
            return valid
    folded = _clean_text(raw)
    for alias in sorted(SITE_ALIASES.keys(), key=len, reverse=True):
        if len(alias) <= 2:
            continue
        if re.search(rf"\b{re.escape(alias)}\b", folded):
            return SITE_ALIASES[alias].url
    return ""


def _default_runner(argv: list[str]) -> tuple[int, str]:
    proc = subprocess.run(
        argv,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=5,
        check=False,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, (proc.stderr or proc.stdout or "").strip()


def _exec_open_url(cmd: InstantCommand, plat: str, runner: Optional[CommandRunner], t0: float) -> dict[str, object]:
    valid_url = _validate_http_url(cmd.target)
    if valid_url is None:
        return {
            "ok": False,
            "action": cmd.kind,
            "target": cmd.target,
            "error": "Blocked unsafe URL scheme or format.",
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    exec_fn = runner or _default_runner
    try:
        if plat == "darwin":
            rc, err = exec_fn(["/usr/bin/open", valid_url])
        elif plat == "win32":
            if runner is not None:
                rc, err = exec_fn(["cmd", "/c", "start", "", valid_url])
            else:
                os.startfile(valid_url)  # type: ignore[attr-defined]
                rc, err = 0, ""
        else:
            opener = shutil.which("xdg-open")
            if opener:
                rc, err = exec_fn([opener, valid_url])
            elif runner is None and webbrowser.open(valid_url):
                rc, err = 0, ""
            else:
                rc, err = 1, "No URL opener available on this system."
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "ok": False,
            "action": cmd.kind,
            "target": valid_url,
            "error": f"Failed to open URL ({type(exc).__name__}).",
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    if rc != 0:
        return {
            "ok": False,
            "action": cmd.kind,
            "target": valid_url,
            "error": err or f"Unable to open {valid_url}.",
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    return {
        "ok": True,
        "simulated": False,
        "action": cmd.kind,
        "target": valid_url,
        "summary": cmd.summary,
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def _exec_open_app(cmd: InstantCommand, plat: str, runner: Optional[CommandRunner], t0: float) -> dict[str, object]:
    if cmd.target not in _ALLOWED_APP_TARGETS:
        return {
            "ok": False,
            "action": cmd.kind,
            "target": cmd.target,
            "error": "Blocked application outside the safe allowlist.",
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    exec_fn = runner or _default_runner
    try:
        if plat == "darwin":
            rc, err = exec_fn(["/usr/bin/open", "-a", cmd.target])
        elif plat == "win32":
            if runner is not None:
                rc, err = exec_fn([cmd.target])
            else:
                os.startfile(cmd.target)  # type: ignore[attr-defined]
                rc, err = 0, ""
        else:
            exe = cmd.target if runner is not None else shutil.which(cmd.target)
            if not exe:
                return {
                    "ok": False,
                    "action": cmd.kind,
                    "target": cmd.target,
                    "error": f"Application '{cmd.display_name}' is not installed.",
                    "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                }
            rc, err = exec_fn([exe])
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "ok": False,
            "action": cmd.kind,
            "target": cmd.target,
            "error": f"Failed to launch {cmd.display_name} ({type(exc).__name__}).",
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    if rc != 0:
        return {
            "ok": False,
            "action": cmd.kind,
            "target": cmd.target,
            "error": err or f"Application '{cmd.display_name}' is not installed or could not be opened.",
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    return {
        "ok": True,
        "simulated": False,
        "action": cmd.kind,
        "target": cmd.target,
        "summary": cmd.summary,
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def execute_instant_command(
    cmd: InstantCommand,
    *,
    mode: CuMode = "drive",
    platform: Optional[str] = None,
    runner: Optional[CommandRunner] = None,
) -> dict[str, object]:
    """Execute an allowlisted InstantCommand safely with zero shell interpolation."""
    t0 = time.perf_counter()
    if mode != "drive":
        return {
            "ok": True,
            "simulated": True,
            "action": cmd.kind,
            "target": cmd.target,
            "summary": cmd.summary,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    plat = platform or sys.platform
    if cmd.kind == "open_url_system":
        return _exec_open_url(cmd, plat, runner, t0)
    return _exec_open_app(cmd, plat, runner, t0)

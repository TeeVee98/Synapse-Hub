# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Zero-token VI/EN instant URL and allowlisted desktop app launcher (<5ms resolve)."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Callable, Dict, Literal, Optional, Sequence, Tuple, Union
from urllib.parse import quote_plus, urlsplit
import webbrowser

from tools.computer_use.contracts import CuMode
from tools.computer_use.grounding.ax_matcher import fold_diacritics, normalize_unicode_nfc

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
    " submit ", " gui ", " ve ", " draw ", " inspect ", " quan sat ", " liet ke ", " cuon ", " scroll ",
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
class AppChoice:
    """Resolved installed/running application identity enforcing explicit ambiguity handling."""

    bundle_id: str
    location_hash: str
    pid: Optional[int]
    match_kind: str
    ambiguity_count: int
    candidates: Tuple[str, ...] = ()


def _match_catalog_entries(
    query: str,
    entries: Sequence[Dict[str, object]],
) -> Tuple[str, list[Dict[str, object]]]:
    q_nfc = normalize_unicode_nfc(query)
    q_low = q_nfc.casefold()
    by_bid = [e for e in entries if str(e.get("bundle_id") or "").strip().casefold() == q_low]
    if by_bid:
        return "bundle_id", by_bid
    exact = [
        e for e in entries
        if q_nfc in {
            normalize_unicode_nfc(str(e.get("display_name") or "")),
            normalize_unicode_nfc(str(e.get("localized_name") or "")),
        }
    ]
    if exact:
        return "exact_unicode", exact
    q_fold = fold_diacritics(q_nfc)
    folded = [
        e for e in entries
        if q_fold and q_fold in {
            fold_diacritics(str(e.get("display_name") or "")),
            fold_diacritics(str(e.get("localized_name") or "")),
        }
    ]
    if folded:
        return "folded_alias", folded
    return "", []


def resolve_app_choice(
    query: str,
    *,
    catalog: Sequence[Dict[str, object]],
    running: Sequence[Dict[str, object]] = (),
    refresh_fn: Optional[Callable[[], Sequence[Dict[str, object]]]] = None,
) -> Optional[AppChoice]:
    """Resolve an app unambiguously, refreshing stale catalog once on miss, never guessing fuzzy collisions."""
    clean = (query or "").strip()
    if not clean:
        return None
    kind, hits = _match_catalog_entries(clean, catalog)
    if not hits and refresh_fn is not None:
        kind, hits = _match_catalog_entries(clean, refresh_fn())
    if not hits:
        return None
    if len(hits) > 1:
        cands = tuple(str(h.get("bundle_id") or h.get("display_name") or "") for h in hits)
        return AppChoice(
            bundle_id="",
            location_hash="",
            pid=None,
            match_kind="ambiguous",
            ambiguity_count=len(hits),
            candidates=cands,
        )
    entry = hits[0]
    bid = str(entry.get("bundle_id") or "")
    path_str = str(entry.get("path") or "")
    loc_hash = hashlib.sha256(path_str.encode("utf-8")).hexdigest() if path_str else ""
    pid: Optional[int] = None
    for proc in running:
        if bid and str(proc.get("bundle_id") or "") == bid and isinstance(proc.get("pid"), int):
            pid = int(proc["pid"])
            break
    return AppChoice(
        bundle_id=bid,
        location_hash=loc_hash,
        pid=pid,
        match_kind=kind,
        ambiguity_count=1,
        candidates=(bid,),
    )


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
    "libreoffice": _AppSpec("LibreOffice", ("LibreOffice",), ("soffice.exe",), ("libreoffice",)),
    "libreoffice_calc": _AppSpec("LibreOffice Calc", (), ("scalc.exe",), ("localc",)),
    "libreoffice_writer": _AppSpec("LibreOffice Writer", (), ("swriter.exe",), ("lowriter",)),
    "libreoffice_impress": _AppSpec("LibreOffice Impress", (), ("simpress.exe",), ("loimpress",)),
    "paint": _AppSpec("Paint", (), ("mspaint.exe",), ()),
    "wordpad": _AppSpec("WordPad", (), ("wordpad.exe",), ()),
    "explorer": _AppSpec("File Explorer", ("Finder",), ("explorer.exe",), ("nautilus", "xdg-open")),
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
    "libreoffice": _APPS["libreoffice"],
    "libre office": _APPS["libreoffice"],
    **{prefix + " " + app: _APPS["libreoffice_" + app]
       for prefix in ("libreoffice", "libre office") for app in ("calc", "writer", "impress")},
    "paint": _APPS["paint"],
    "microsoft paint": _APPS["paint"],
    "ms paint": _APPS["paint"],
    "mspaint": _APPS["paint"],
    "wordpad": _APPS["wordpad"],
    "word pad": _APPS["wordpad"],
    "calculator": _APPS["calculator"],
    "calc": _APPS["calculator"],
    "may tinh": _APPS["calculator"],
    "notes": _APPS["notes"],
    "ghi chu": _APPS["notes"],
    "notepad": _APPS["notes"],
    "finder": _APPS["finder"],
    "file explorer": _APPS["explorer"],
    "explorer": _APPS["explorer"],
    "thu muc": _APPS["explorer"],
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
_DESKTOP_ONLY_RE = re.compile(
    r"\b(?:chup\s+man\s+hinh|screenshot|capture\s+screen|danh\s+sach\s+ung\s+dung|list\s+apps|"
    r"open\s+apps|running\s+apps|cmd\+|command\+|ctrl\+|alt\+|opt\+|hotkey|shortcut|phim\s+tat)\b",
    re.IGNORECASE,
)
_APP_CACHE_TTL_S = 60.0
_APP_CACHE: Optional[Tuple[float, str, Tuple[Path, ...], Dict[str, Tuple[str, str]]]] = None


def _linked_directory(path: Path) -> bool:
    """Reject junctions as well as symlinks in trusted bundle trees."""
    return path.is_symlink() or (os.name == "nt" and path.resolve() != path.absolute())


def _macos_app_roots() -> Tuple[Path, ...]:
    return (
        Path("/Applications"),
        Path("/System/Applications"),
        Path("/System/Applications/Utilities"),
        Path.home() / "Applications",
    )


def _register_bundle_aliases(out: Dict[str, Tuple[str, str]], stem: str, bundle_path: str) -> None:
    norm = _clean_text(stem)
    if not norm:
        return
    entry = (stem, bundle_path)
    out.setdefault(norm, entry)
    compact = norm.replace(" ", "")
    if compact and compact != norm:
        out.setdefault(compact, entry)
    for prefix in ("microsoft ", "google ", "adobe "):
        if norm.startswith(prefix) and len(norm) > len(prefix) + 2:
            short = norm[len(prefix):].strip()
            out.setdefault(short, entry)


_GUI_CACHE: Dict[Union[str, Tuple[str, object, Optional[str]]], Tuple[float, Dict[str, Tuple[str, str]]]] = {}


def _registered(plat: str, roots: Optional[Sequence[Path]] = None, force: bool = False) -> Dict[str, Tuple[str, str]]:
    from tools.computer_use.desktop_catalog import LINUX_ROOTS, linux_entry, windows_registrations
    now = time.monotonic()
    if roots is None and not force and plat in _GUI_CACHE and now - _GUI_CACHE[plat][0] < 60:
        return _GUI_CACHE[plat][1]
    found: Dict[str, Tuple[str, str]] = {}
    if plat == "win32":
        for name, exe in windows_registrations():
            found[fold_diacritics(name)] = (name, exe)
    elif plat == "linux":
        for root in (LINUX_ROOTS if roots is None else roots):
            for path in sorted(root.glob("*.desktop")):
                entry = linux_entry(path, roots)
                if entry:
                    for alias in (entry[0], entry[1], path.stem):
                        found.setdefault(fold_diacritics(alias), (entry[0], str(path)))
    if roots is None:
        _GUI_CACHE[plat] = (now, found)
    return found


def windows_executable(exe: str) -> Optional[Path]:
    """Resolve only known executable names under protected Windows installation roots."""
    if sys.platform != "win32" or not exe.lower().endswith(".exe") or not is_allowed_app_target(exe, platform="win32"):
        return None
    low = exe.lower()
    if low not in {n.lower() for spec in _APPS.values() for n in spec.win32} and low not in {v[1].lower() for v in _registered("win32").values()}:
        return None
    import winreg
    raw_roots = [os.environ[key] for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)")
                 if os.environ.get(key)]
    if os.environ.get("LOCALAPPDATA"):
        raw_roots.append(str(Path(os.environ["LOCALAPPDATA"]) / "Programs"))
    roots = [Path(r).resolve() for r in raw_roots]
    sys_root = Path(os.environ["SystemRoot"]).resolve()
    system = sys_root / "System32"
    paths = [system / exe, sys_root / exe]
    if low == "wordpad.exe":
        paths.extend(root / "Windows NT" / "Accessories" / "wordpad.exe" for root in roots)
    if low in {"scalc.exe", "soffice.exe", "swriter.exe", "simpress.exe"}:
        paths.extend(root / "LibreOffice" / "program" / exe for root in roots)
    if low == "code.exe" and os.environ.get("LOCALAPPDATA"):
        paths.append(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Microsoft VS Code" / "Code.exe")
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + exe
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view) as handle:
                    raw, _kind = winreg.QueryValueEx(handle, "")
                    paths.append(Path(os.path.expandvars(str(raw).strip('"'))))
            except OSError:
                continue
    for path in paths:
        if path.is_absolute() and path.is_file():
            resolved = path.resolve()
            if resolved.name.lower() == low and any(resolved.is_relative_to(r) for r in [sys_root, system, *roots]):
                return resolved
    return None


def windows_inventory() -> list[str]:
    """Filter the resolver's cross-platform alias catalog against this installation."""
    return sorted({v[0] for v in _registered("win32").values()} | {("Notepad" if spec.win32[0] == "notepad.exe" else spec.display_name)
                   for spec in _APPS.values() if spec.win32 and windows_executable(spec.win32[0])})


def discover_installed_apps(
    platform: Optional[str] = None,
    *,
    roots: Optional[Tuple[Path, ...]] = None,
    force: bool = False,
) -> Dict[str, Tuple[str, str]]:
    """Discover installed desktop apps dynamically (60s TTL cache, zero shell calls)."""
    global _APP_CACHE
    plat = platform or sys.platform
    if plat != "darwin":
        key = (plat, shutil.which, os.getenv("PATH"))
        if roots is None and not force and key in _GUI_CACHE and time.monotonic() - _GUI_CACHE[key][0] < 60:
            return _GUI_CACHE[key][1].copy()
        executables = {}
        out: Dict[str, Tuple[str, str]] = {}
        for alias, spec in APP_ALIASES.items():
            candidates = spec.win32 if plat == "win32" else spec.linux
            for exe in candidates:
                if plat != "win32" and exe not in executables:
                    executables[exe] = shutil.which(exe)
                if plat == "win32" or executables[exe]:
                    out.setdefault(alias, (spec.display_name, exe))
                    break
        for alias, app in _registered(plat, roots, force).items():
            out.setdefault(alias, app)
        if roots is None:
            _GUI_CACHE[key] = (time.monotonic(), out.copy())
        return out

    scan_roots = roots if roots is not None else _macos_app_roots()
    now = time.monotonic()
    if (
        not force
        and roots is None
        and _APP_CACHE is not None
        and _APP_CACHE[1] == plat
        and _APP_CACHE[2] == scan_roots
        and now - _APP_CACHE[0] < _APP_CACHE_TTL_S
    ):
        return _APP_CACHE[3]

    discovered: Dict[str, Tuple[str, str]] = {}
    for root in scan_roots:
        if _linked_directory(root) or not root.is_dir():
            continue
        try:
            items = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for item in items:
            if _linked_directory(item) or not item.is_dir():
                continue
            if item.suffix == ".app":
                _register_bundle_aliases(discovered, item.stem, str(item.resolve()))
                continue
            try:
                sub_items = sorted(item.iterdir(), key=lambda p: p.name.lower())
            except OSError:
                continue
            for sub in sub_items:
                if _linked_directory(sub) or not sub.is_dir() or sub.suffix != ".app":
                    continue
                _register_bundle_aliases(discovered, sub.stem, str(sub.resolve()))
    if roots is None:
        _APP_CACHE = (now, plat, scan_roots, discovered)
    return discovered


def is_allowed_app_target(
    target: str,
    *,
    platform: Optional[str] = None,
    roots: Optional[Tuple[Path, ...]] = None,
) -> bool:
    """Allow curated app targets or verified non-symlink .app bundles in trusted roots."""
    plat = platform or sys.platform
    if plat == "linux" and target and target.endswith(".desktop"):
        from tools.computer_use.desktop_catalog import linux_entry
        return linux_entry(Path(target), roots) is not None
    if not target or _SHELL_META_RE.search(target):
        return False
    if plat == "win32" and target in {app[1] for app in _registered(plat).values()}:
        return True
    if target in _ALLOWED_APP_TARGETS:
        return True
    plat = platform or sys.platform
    if plat != "darwin" or not target.endswith(".app"):
        return False
    cand = Path(target)
    if _linked_directory(cand) or not cand.is_dir():
        return False
    resolved = cand.resolve()
    allowed_roots = roots if roots is not None else _macos_app_roots()
    for root in allowed_roots:
        if _linked_directory(root) or not root.is_dir():
            continue
        try:
            resolved.relative_to(root.resolve())
            return True
        except ValueError:
            continue
    return False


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


def _resolve_target(
    target_phrase: str,
    raw_after_prefix: str,
    platform: str,
    *,
    installed_apps: Optional[Dict[str, Tuple[str, str]]] = None,
) -> Optional[InstantCommand]:
    if not target_phrase or _SHELL_META_RE.search(target_phrase):
        return None
    # Priority 1: dynamically discovered installed desktop app (matches Discord, ChatGPT, Antigravity, etc.).
    discovered = installed_apps if installed_apps is not None else discover_installed_apps(platform)
    found_app = discovered.get(target_phrase)
    if found_app is not None:
        display_name, bundle_target = found_app
        return InstantCommand(
            kind="open_app",
            target=bundle_target,
            display_name=display_name,
            summary=f"Open {display_name}",
        )
    # Priority 2: curated cross-platform app aliases.
    app = APP_ALIASES.get(target_phrase)
    if app is not None:
        return InstantCommand(
            kind="open_app",
            target=_pick_app_target(app, platform),
            display_name=app.display_name,
            summary=f"Open {app.display_name}",
        )
    # Priority 3: explicit HTTP(S) URL.
    m_url = _EXPLICIT_URL_RE.fullmatch(raw_after_prefix.strip())
    if m_url is not None:
        valid = _validate_http_url(m_url.group(0))
        if valid is not None:
            host = urlsplit(valid).hostname or valid
            return InstantCommand("open_url_system", valid, host, f"Open {valid}")
    # Priority 4: bare domain.
    token = raw_after_prefix.strip().rstrip(".,;")
    if token and _BARE_DOMAIN_RE.fullmatch(token) and not _SHELL_META_RE.search(token):
        scheme = "http://" if token.lower().startswith("localhost") else "https://"
        valid = _validate_http_url(scheme + token)
        if valid is not None:
            host = urlsplit(valid).hostname or valid
            return InstantCommand("open_url_system", valid, host, f"Open {valid}")
    # Priority 5: curated web site aliases.
    site = SITE_ALIASES.get(target_phrase)
    if site is not None:
        return InstantCommand(
            kind="open_url_system",
            target=site.url,
            display_name=site.display_name,
            summary=f"Open {site.display_name}",
        )
    return None


def _strip_open_verb_raw(raw_norm: str) -> str:
    return re.sub(
        r"^(?:hãy\s+|hay\s+|vui\s+lòng\s+|vui\s+long\s+|please\s+|làm\s+ơn\s+|lam\s+on\s+)?"
        r"(?:mở|mo|vào|vao|chạy|chay|bật|bat|khởi\s+chạy|khoi\s+chay|khởi\s+động|khoi\s+dong|"
        r"truy\s+cập|truy\s+cap|open|launch|start|go\s+to|navigate\s+to|visit)\s+",
        "",
        raw_norm,
        flags=re.IGNORECASE,
    ).strip()


def resolve_instant_command(
    goal: str,
    *,
    has_testcase: bool = False,
    has_url: bool = False,
    platform: Optional[str] = None,
    installed_apps: Optional[Dict[str, Tuple[str, str]]] = None,
) -> Optional[InstantCommand]:
    """Resolve a simple single-step VI/EN open/launch/search request in <2ms with zero LLM tokens."""
    if has_testcase or has_url:
        return None
    raw = (goal or "").strip()
    if not raw or raw.startswith(("[", "{")) or _SHELL_META_RE.search(raw):
        return None
    plat = platform or sys.platform
    folded = _clean_text(raw)
    if not folded or _has_multi_step_marker(folded):
        return None

    search_cmd = _match_search(folded, raw)
    if search_cmd is not None:
        return search_cmd

    discovered = installed_apps if installed_apps is not None else discover_installed_apps(plat)
    match = _OPEN_PREFIX_RE.match(folded)
    if match is not None:
        after_folded = _normalize_target_phrase(match.group(1))
        raw_after = _strip_open_verb_raw(_WS_RE.sub(" ", raw).strip())
        return _resolve_target(after_folded, raw_after, plat, installed_apps=discovered)

    bare = _normalize_target_phrase(folded)
    if bare in discovered or bare in APP_ALIASES or bare in SITE_ALIASES:
        return _resolve_target(bare, bare, plat, installed_apps=discovered)
    if _EXPLICIT_URL_RE.fullmatch(raw) or _BARE_DOMAIN_RE.fullmatch(raw):
        return _resolve_target(bare, raw, plat, installed_apps=discovered)
    return None


def is_unresolved_open_request(
    goal: str,
    *,
    has_testcase: bool = False,
    has_url: bool = False,
    platform: Optional[str] = None,
    installed_apps: Optional[Dict[str, Tuple[str, str]]] = None,
) -> Optional[str]:
    """Return requested target name when an explicit single-step open command cannot be matched."""
    if has_testcase or has_url:
        return None
    raw = (goal or "").strip()
    if not raw or raw.startswith(("[", "{")):
        return None
    folded = _clean_text(raw)
    if not folded or _has_multi_step_marker(folded):
        return None
    if resolve_instant_command(goal, has_testcase=False, has_url=False, platform=platform, installed_apps=installed_apps) is not None:
        return None
    match = _OPEN_PREFIX_RE.match(folded)
    if match is None:
        return None
    name = _normalize_target_phrase(match.group(1))
    if not name or _EXPLICIT_URL_RE.search(name) or _BARE_DOMAIN_RE.fullmatch(name):
        return None
    return name


def detect_desktop_app_intent(
    goal: str,
    *,
    platform: Optional[str] = None,
    installed_apps: Optional[Dict[str, Tuple[str, str]]] = None,
) -> Optional[Tuple[str, str]]:
    """Return (display_name, target) when a multi-step goal targets a desktop app instead of a URL."""
    raw = (goal or "").strip()
    if not raw or raw.startswith(("[", "{")):
        return None
    if _EXPLICIT_URL_RE.search(raw) or _DOMAIN_IN_TEXT_RE.search(raw):
        return None
    plat = platform or sys.platform
    folded = _clean_text(raw)
    if plat == "win32":
        from tools.computer_use.drivers.paint_plan import subject
        if subject(raw):
            return ("Paint", "mspaint.exe")
    if _DESKTOP_ONLY_RE.search(folded):
        return ("Desktop", "")
    discovered = installed_apps if installed_apps is not None else discover_installed_apps(plat)
    browser_names = {"chrome", "google chrome", "safari", "firefox", "edge", "microsoft edge", "arc", "brave"}
    for alias in sorted(discovered.keys(), key=len, reverse=True):
        if len(alias) < 3 or alias in browser_names:
            continue
        if re.search(rf"\b{re.escape(alias)}\b", folded):
            return discovered[alias]
    for alias in sorted(APP_ALIASES.keys(), key=len, reverse=True):
        if len(alias) < 3 or alias in browser_names:
            continue
        if re.search(rf"\b{re.escape(alias)}\b", folded):
            spec = APP_ALIASES[alias]
            return (spec.display_name, _pick_app_target(spec, plat))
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


def _win_startfile(target: str) -> None:
    """Invoke os.startfile on Windows without platform-specific type-ignore waivers."""
    opener = getattr(os, "startfile", None)
    if opener is None:
        raise OSError("os.startfile is unavailable on this platform")
    opener(target)


def _dispatch_url_opener(valid_url: str, plat: str, runner: Optional[CommandRunner]) -> tuple[int, str]:
    exec_fn = runner or _default_runner
    if plat == "darwin":
        return exec_fn(["/usr/bin/open", valid_url])
    if plat == "win32":
        if runner is not None:
            return exec_fn(["cmd", "/c", "start", "", valid_url])
        _win_startfile(valid_url)
        return 0, ""
    opener = shutil.which("xdg-open")
    if opener:
        return exec_fn([opener, valid_url])
    if runner is None and webbrowser.open(valid_url):
        return 0, ""
    return 1, "No URL opener available on this system."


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
    try:
        rc, err = _dispatch_url_opener(valid_url, plat, runner)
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
    if not is_allowed_app_target(cmd.target, platform=plat):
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
                executable = windows_executable(cmd.target)
                if not executable:
                    raise FileNotFoundError(cmd.target)
                _win_startfile(str(executable))
                rc, err = 0, ""
        else:
            exe = cmd.target if runner is not None or cmd.target.endswith(".desktop") else shutil.which(cmd.target)
            if not exe:
                return {
                    "ok": False,
                    "action": cmd.kind,
                    "target": cmd.target,
                    "error": f"Application '{cmd.display_name}' is not installed.",
                    "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                }
            if cmd.target.endswith(".desktop"):
                argv = ["/usr/bin/gio", "launch", cmd.target]
                if runner is None:
                    result = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL, timeout=5, check=False)
                    rc, err = result.returncode, "Desktop launcher failed."
                else:
                    rc, err = exec_fn(argv)
            elif runner is None:
                subprocess.Popen([exe], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
                rc, err = 0, ""
            else:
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

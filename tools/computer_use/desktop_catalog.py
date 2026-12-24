# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Discover GUI launchers from OS-managed application registrations."""
import configparser
import os
from pathlib import Path
import re
import shlex
import sys
from typing import Iterator, Optional, Sequence, Tuple


LINUX_ROOTS = (Path("/usr/share/applications"), Path("/usr/local/share/applications"),
               Path("/var/lib/snapd/desktop/applications"), Path("/var/lib/flatpak/exports/share/applications"))


def linux_entry(path: Path, roots: Optional[Sequence[Path]] = None) -> Optional[Tuple[str, str]]:
    if path.suffix != ".desktop" or path.is_symlink() or not path.is_absolute():
        return None
    if path.parent not in (roots if roots is not None else LINUX_ROOTS) or path.parent.is_symlink():
        return None
    try:
        if not path.is_file() or path.stat().st_size > 262144:
            return None
        parser = configparser.ConfigParser(interpolation=None, strict=True)
        setattr(parser, "optionxform", str)
        parser.read(path, encoding="utf-8")
        entry = parser["Desktop Entry"]
        if entry["Type"] != "Application" or any(entry.getboolean(k) for k in ("Hidden", "Terminal", "NoDisplay")):
            return None
        name = entry["Name"].strip()
        args = shlex.split(entry["Exec"])
        if not name or not args or not re.fullmatch(r"[\w./+-]+", args[0]):
            return None
        if Path(args[0]).name in {"sh", "bash", "zsh", "fish", "dash", "env", "python", "python3", "node", "pkexec", "sudo"}:
            return None
        return name, Path(args[0]).name
    except (OSError, ValueError, configparser.Error, KeyError):
        return None


def windows_registrations() -> Iterator[Tuple[str, str]]:
    if sys.platform != "win32":
        return
    import winreg
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
    raw_roots = [os.environ[k] for k in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432") if os.environ.get(k)]
    if os.environ.get("LOCALAPPDATA"):
        raw_roots.append(str(Path(os.environ["LOCALAPPDATA"]) / "Programs"))
    roots = [Path(r).resolve() for r in raw_roots]
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view) as parent:
                    for i in range(winreg.QueryInfoKey(parent)[0]):
                        try:
                            exe = winreg.EnumKey(parent, i).lower()
                            if not re.fullmatch(r"[\w. +()-]+\.exe", exe) or re.search(
                                    r"unins|update|install|setup|helper|python|pwsh|powershell|terminal|winget|wsl|unopkg|diagcmd|node\.exe|script", exe):
                                continue
                            with winreg.OpenKey(parent, exe) as handle:
                                path = Path(os.path.expandvars(winreg.QueryValueEx(handle, "")[0].strip('"')))
                            if path.is_absolute() and path.is_file() and path.resolve().name.lower() == exe and any(
                                    path.resolve().is_relative_to(r) for r in roots):
                                yield path.stem, exe
                        except (ValueError, AttributeError, OSError):
                            continue
            except OSError:
                continue

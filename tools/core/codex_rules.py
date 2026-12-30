# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Preview and replace only verified Codex instructions under an explicit home."""

import difflib
import hashlib
from pathlib import Path
import tempfile
from typing import Literal

from tools.core import setup_project
from tools.core.file_lock import FileLock
from tools.core.sync_agent_rules import render_codex_global

START = setup_project._MD_BRIDGE_START
END = setup_project._MD_BRIDGE_END


# Unmarked Codex templates shipped before sync-hosts (line count, SHA-256 of LF text
# without the final newline). Never adopt a user's edits based on a heading alone.
_LEGACY_CODEX_TEMPLATES = (
    (103, "b84bf997a46525d49eba1598ee460b06f49cc23c752a784281f1855e90d65422"),  # v8.1.0 Guided QA
    (95, "b43102769f3d80f4ab3ecc2cbb2cc47a47b4ba14ad7dc433ef1bc041d0905243"),  # 6379090c
    (94, "6e6d688525e37cac9b8e20978fb4561ec55f9ab3eba21b7407c66a2bbd7a7118"),  # 7eb72082
    (104, "7163c3b2c445a83f89d5e45c42be069e9034de246deb35a6ad777328eaab1384"),  # Universal Humanize Gate
    (104, "4f9144986f6260d20bf1efca6c7b514ac7e84c1a0134cbb956d10661617ac5b4"),  # Silent Chat Humanize Gate
)


def migrate_codex_prefix(prefix: str, replacement: str) -> str:
    """Wrap a stock legacy template in place, or drop it if a managed copy follows."""
    lines = prefix.splitlines(keepends=True)
    for index, line in enumerate(lines):
        if not line.startswith("# AGENTS.md "):
            continue
        for count, digest in _LEGACY_CODEX_TEMPLATES:
            candidate = "".join(lines[index : index + count]).replace("\r\n", "\n").removesuffix("\n")
            if hashlib.sha256(candidate.encode("utf-8")).hexdigest() == digest:
                suffix = "".join(lines[index + count :])
                if not replacement and suffix in ("\r\n", "\n"):
                    # The old appender inserted a blank line before the managed copy.
                    suffix = ""
                return "".join(lines[:index]) + replacement + suffix
    return prefix


def _read(path: Path) -> bytes:
    if path.resolve() != path or path.is_symlink():
        raise ValueError("Refusing linked Codex instructions")
    return path.read_bytes() if path.exists() else b""


def verified_body(path: Path, raw: bytes) -> str:
    """Never use user text as diff input until the whole block is recognized."""
    text = raw.decode("utf-8-sig")
    if START not in text and END not in text:
        return ""
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError(f"Ambiguous rule markers in {path.name}")
    before, rest = text.split(START)
    body, after = rest.split(END)
    if (before and not before.endswith("\n")) or (after and not after.startswith(("\n", "\r\n"))):
        raise ValueError("Rule markers must occupy separate lines")
    body = body.replace("\r\n", "\n")
    for mode in ("full", "compact"):
        if body == "\n" + render_codex_global(mode):
            return body[1:]
    raise ValueError("Edited Codex rules require manual reconciliation")


def _proposal(raw: bytes, current: str, desired: str) -> bytes:
    eol = "\r\n" if b"\r\n" in raw else "\n"
    block = f"{START}\n{desired}{END}".replace("\n", eol)
    text = raw.decode()
    if current:
        return (text.partition(START)[0] + block + text.partition(END)[2]).encode()
    prefix = text.removeprefix("\ufeff")
    replacement = migrate_codex_prefix(prefix, block + (eol if prefix.endswith("\n") else ""))
    if replacement != prefix:
        return (text[:len(text) - len(prefix)] + replacement).encode()
    separator = "" if not text or text.endswith("\n") else eol
    return (text + separator + block + eol).encode()


def _commit(path: Path, raw: bytes, candidate: bytes) -> str:
    backup = ""
    if path.exists():
        folder = path.parent / "synapse-backups"
        if folder.resolve() != folder:
            raise ValueError("Refusing linked backup directory")
        folder.mkdir(mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, prefix="AGENTS-", delete=False) as stream:
            stream.write(raw)
            backup = stream.name
        if Path(backup).read_bytes() != raw:
            raise OSError("Backup verification failed")
    if _read(path) != raw:
        raise ValueError("Codex instructions changed during apply")
    setup_project._replace_bytes(path, candidate)
    if _read(path) != candidate:
        raise OSError("Rule verification failed")
    return backup


def select_rules(
    home: Path, mode: Literal["full", "compact"], expected: str | None, preview: bool
) -> dict[str, object]:
    """Apply a reviewed proposal only if the input still matches its preview."""
    path = home / ".codex/AGENTS.md"
    if _read(path.with_name("AGENTS.override.md")).strip():
        raise ValueError("An active AGENTS.override.md shadows global rules")
    raw = _read(path)
    digest = hashlib.sha256(raw).hexdigest()
    current = verified_body(path, raw)
    desired = render_codex_global(mode)
    candidate = _proposal(raw, current, desired)
    diff = difflib.unified_diff(current.splitlines(True), desired.splitlines(True), "managed", mode)
    result: dict[str, object] = {
        "mode": mode,
        "changed": candidate != raw,
        "diff": "".join(diff),
        "digest": digest,
        "warning": "Keep required QA gates in project rules." if mode == "compact" else "",
    }
    if preview:
        return result
    if expected != digest:
        raise ValueError("Review --dry-run and supply its current --expected-digest")
    if candidate != raw:
        with FileLock(str(home / ".synapse-hub-host-sync.lock"), timeout=2):
            if _read(path) != raw or _read(path.with_name("AGENTS.override.md")).strip():
                raise ValueError("Codex instructions changed since preview")
            result["backup"] = _commit(path, raw, candidate)
            result["digest"] = hashlib.sha256(candidate).hexdigest()
    return result

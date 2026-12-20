# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Measure a pair of explicit instruction roots offline, without reading user settings."""

import argparse
from collections.abc import Callable
from dataclasses import asdict, dataclass
import json
from pathlib import Path


@dataclass(frozen=True)
class InstructionBaseline:
    snapshot: str
    encoding: str
    total_bytes: int
    global_tokens: int | None
    project_tokens: int | None
    total_tokens: int | None
    global_override: bool
    project_override: bool


def _layer(root: Path) -> tuple[bytes, bool]:
    for name in ("AGENTS.override.md", "AGENTS.md"):
        path = root / name
        if path.is_file():
            raw = path.read_bytes()
            if raw.strip():
                return raw, name == "AGENTS.override.md"
    return b"", False


def measure(home: Path, project: Path, snapshot: str, *,
            counter: Callable[[str], int] | None = None, encoding: str = "custom") -> InstructionBaseline:
    """Use the first nonempty instruction file at each distinct root."""
    if not snapshot.strip():
        raise ValueError("A snapshot identifier is required")
    base, global_override = _layer(home)
    local, project_override = (b"", False) if home.resolve() == project.resolve() else _layer(project)
    texts = base.decode(), local.decode()
    counts = tuple(map(counter, texts)) if counter else (None, None)
    return InstructionBaseline(snapshot, encoding if counter else "unavailable", len(base) + len(local),
                               *counts, sum(counts) if counter else None, global_override, project_override)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    parser.add_argument("project", type=Path)
    parser.add_argument("--snapshot", required=True)
    args = parser.parse_args()
    try:
        import tiktoken
    except ImportError:
        result = measure(args.home, args.project, args.snapshot)
    else:
        codec = tiktoken.get_encoding("cl100k_base")
        result = measure(args.home, args.project, args.snapshot, encoding=codec.name,
                         counter=lambda text: len(codec.encode_ordinary(text)))
    print(json.dumps(asdict(result), sort_keys=True))


if __name__ == "__main__":
    main()

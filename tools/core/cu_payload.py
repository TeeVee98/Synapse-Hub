#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Deterministic stdlib offline Computer Use payload builder, verifier, and lazy cache materializer."""

from __future__ import annotations

import argparse
import base64
import gzip
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
from threading import Event
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

PAYLOAD_REL = "tools/core/cu_runtime.tar.xz"
MANIFEST_MEMBER = "CU_PAYLOAD_MANIFEST.json"
THEME_BUNDLE = "assets/theme/theme-bundle.json"
COMPACT_JSON_FILES: Tuple[str, ...] = (
    THEME_BUNDLE,
    "tools/tools_schema.json",
    "tools/core/cli_specs.json",
    "skills_manifest.json",
    "skills_index.json",
    "models_manifest.json",
    "playbooks/standards/reasoning/atomic_modules.json",
    "playbooks/standards/reasoning/graph-memory-sleep-consolidation/examples/sample_graph.json",
    "playbooks/standards/reasoning/prover-verifier-games/examples/debate_sample.json",
)
_STAGE_DIR_REL = Path(".synapse/runtime/cu_pack_stage")


@dataclass(frozen=True)
class InstalledRuntime:
    """Immutable descriptor of a deterministic offline CU payload archive."""

    integrity: str
    files: int
    payload_rel: str = PAYLOAD_REL


@dataclass(frozen=True)
class ResolvedAssets:
    """Immutable descriptor of verified CU assets materialized in a private cache."""

    origin: str
    digest: str
    cache_dir: str
    files: int


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _collect_payload_files(repo_root: Path) -> List[Tuple[str, bytes]]:
    items: List[Tuple[str, bytes]] = []
    cu_dir = repo_root / "tools" / "computer_use"
    if cu_dir.is_dir():
        for p in sorted(cu_dir.rglob("*")):
            if not p.is_file() or "__pycache__" in p.parts or p.name.endswith((".pyc", ".pyo")):
                continue
            items.append((p.relative_to(repo_root).as_posix(), p.read_bytes()))
    mac_dir = repo_root / "desktop" / "mac"
    if mac_dir.is_dir():
        for p in sorted(mac_dir.glob("*.swift")):
            if p.is_file():
                items.append((p.relative_to(repo_root).as_posix(), p.read_bytes()))
    items.sort(key=lambda pair: pair[0])
    return items


def build_cu_payload_archive(repo_root: Path, out_path: Path) -> InstalledRuntime:
    """Build a reproducible tar.xz containing tools/computer_use + desktop/mac/*.swift + SHA-256 manifest."""
    root = Path(repo_root)
    entries = _collect_payload_files(root)
    manifest = {
        "schema_version": 1,
        "files": {rel: _sha256_bytes(data) for rel, data in entries},
    }
    manifest_bytes = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    all_members = sorted([*entries, (MANIFEST_MEMBER, manifest_bytes)], key=lambda pair: pair[0])

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz", preset=9) as tf:
        for rel, data in all_members:
            info = tarfile.TarInfo(name=rel)
            info.size = len(data)
            info.mtime = 0
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(data))
    archive_bytes = buf.getvalue()
    out_path.write_bytes(archive_bytes)
    return InstalledRuntime(integrity=_sha256_bytes(archive_bytes), files=len(entries), payload_rel=PAYLOAD_REL)


def _is_safe_member_name(name: str) -> bool:
    if not name or "\x00" in name or name.startswith(("/", "\\")):
        return False
    norm = name.replace("\\", "/")
    parts = norm.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return False
    if ":" in parts[0]:
        return False
    return True


def verify_cu_payload_archive(archive_path: Path, *, expected_sha256: str) -> bool:
    """Verify archive digest, safe member paths (zero symlinks/traversal), and per-file SHA-256 manifest."""
    path = Path(archive_path)
    want = (expected_sha256 or "").strip().lower()
    if not want or not path.is_file() or path.is_symlink():
        return False
    if _sha256_file(path).lower() != want:
        return False
    try:
        with tarfile.open(path, "r:xz") as tf:
            members = tf.getmembers()
            by_name: Dict[str, bytes] = {}
            for m in members:
                if not m.isfile() or m.issym() or m.islnk() or not _is_safe_member_name(m.name):
                    return False
                fobj = tf.extractfile(m)
                if fobj is None:
                    return False
                by_name[m.name] = fobj.read()
        raw_manifest = by_name.get(MANIFEST_MEMBER)
        if raw_manifest is None:
            return False
        manifest = json.loads(raw_manifest.decode("utf-8"))
        files_map = manifest.get("files") if isinstance(manifest, dict) else None
        if not isinstance(files_map, dict) or not files_map:
            return False
        if set(by_name.keys()) != set(files_map.keys()) | {MANIFEST_MEMBER}:
            return False
        for rel, expected in files_map.items():
            if _sha256_bytes(by_name[rel]) != str(expected).lower():
                return False
        return True
    except (OSError, ValueError, tarfile.TarError):
        return False


def ensure_cu_runtime_materialized(
    pkg_root: Path,
    *,
    cache_root: Optional[Path] = None,
) -> ResolvedAssets:
    """Verify and atomically materialize cu_runtime.tar.xz into a private versioned cache directory."""
    root = Path(pkg_root).resolve()
    pkg_file = root / "package.json"
    if not pkg_file.is_file():
        raise FileNotFoundError("package.json missing for CU payload resolution")
    pkg = json.loads(pkg_file.read_text(encoding="utf-8"))
    meta = pkg.get("synapseCuPayload") if isinstance(pkg, dict) else None
    if not isinstance(meta, dict):
        raise FileNotFoundError("synapseCuPayload metadata missing in package.json")
    rel = str(meta.get("file") or "")
    expected_sha = str(meta.get("sha256") or "").strip().lower()
    expected_files = int(meta.get("files") or 0)
    if not _is_safe_member_name(rel) or len(expected_sha) != 64:
        raise ValueError("Invalid synapseCuPayload metadata")
    archive = (root / rel).resolve()
    try:
        archive.relative_to(root)
    except ValueError as exc:
        raise ValueError("Payload path escapes package root") from exc
    if not verify_cu_payload_archive(archive, expected_sha256=expected_sha):
        raise ValueError("CU payload integrity verification failed")

    base_cache = Path(cache_root) if cache_root is not None else (
        Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "synapse-hub"
    )
    target_dir = base_cache / f"cu-runtime-{expected_sha[:16]}"
    stamp_file = target_dir / ".verified_sha256"
    if target_dir.is_dir() and stamp_file.is_file() and stamp_file.read_text(encoding="utf-8").strip() == expected_sha:
        return ResolvedAssets(origin="cache", digest=expected_sha, cache_dir=str(target_dir), files=expected_files)

    base_cache.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(base_cache, 0o700)
        except OSError:
            pass

    from tools.core.file_lock import FileLock

    lock_path = base_cache / f".cu-runtime-{expected_sha[:16]}.lock"
    with FileLock(str(lock_path), timeout=60.0):
        if target_dir.is_dir() and stamp_file.is_file() and stamp_file.read_text(encoding="utf-8").strip() == expected_sha:
            return ResolvedAssets(origin="cache", digest=expected_sha, cache_dir=str(target_dir), files=expected_files)
        tmp_dir = Path(tempfile.mkdtemp(prefix=".cu-stage-", dir=str(base_cache)))
        try:
            if os.name != "nt":
                os.chmod(tmp_dir, 0o700)
            with tarfile.open(archive, "r:xz") as tf:
                for m in tf.getmembers():
                    if not m.isfile() or m.issym() or m.islnk() or not _is_safe_member_name(m.name):
                        raise ValueError(f"Unsafe archive member rejected: {m.name}")
                    if m.name == MANIFEST_MEMBER:
                        continue
                    dest = (tmp_dir / m.name).resolve()
                    dest.relative_to(tmp_dir.resolve())
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    fobj = tf.extractfile(m)
                    if fobj is None:
                        raise ValueError(f"Unreadable archive member: {m.name}")
                    dest.write_bytes(fobj.read())
            (tmp_dir / ".verified_sha256").write_text(expected_sha, encoding="utf-8")
            if target_dir.exists():
                shutil.rmtree(target_dir, ignore_errors=True)
            tmp_dir.replace(target_dir)
        except Exception:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise
    return ResolvedAssets(origin="materialized", digest=expected_sha, cache_dir=str(target_dir), files=expected_files)


def _publish_json(target: Path, data: bytes, metadata: Path) -> None:
    """Switch complete snapshots without truncating files held by CLI readers."""
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        temp = Path(folder) / "snapshot"
        temp.write_bytes(data)
        shutil.copystat(metadata, temp)
        for attempt in range(5):
            try:
                os.replace(temp, target)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                # A Windows reader can temporarily deny file replacement.
                Event().wait(0.01 * (attempt + 1))


def _restore_pack_unlocked(root: Path, stage_dir: Path) -> None:
    """Restore original pretty JSON files and remove staged transient archive (caller holds lock)."""
    saved_manifest = stage_dir / "saved_files.json"
    if saved_manifest.is_file():
        for rel in json.loads(saved_manifest.read_text(encoding="utf-8")):
            backup = stage_dir / rel
            if backup.is_file():
                _publish_json(root / rel, backup.read_bytes(), backup)
    payload_file = root / PAYLOAD_REL
    if payload_file.exists():
        payload_file.unlink()
    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)


def _read_pack_refcount(ref_file: Path) -> Tuple[int, float]:
    """Read refcount and last update timestamp; return (0, 0.0) if missing or invalid."""
    if not ref_file.is_file():
        return 0, 0.0
    try:
        raw = json.loads(ref_file.read_text(encoding="utf-8"))
        count = int(raw.get("count", 0))
        updated_at = float(raw.get("updated_at", 0.0))
        return count, updated_at
    except (OSError, ValueError, TypeError):
        return 0, 0.0


def _import_file_lock() -> type:
    """Import FileLock safely whether invoked as a module or standalone script."""
    repo_dir = str(Path(__file__).resolve().parents[2])
    if repo_dir not in sys.path:
        sys.path.insert(0, repo_dir)
    from tools.core.file_lock import FileLock

    return FileLock


def _embed_portal_art(bundle: Path, metadata: Dict[str, Any]) -> None:
    """Ship the original New Chat illustrations offline within the npm size budget."""
    script = bundle.parents[2] / "tools/portal.js"
    if script.is_file():
        source = script.read_text(encoding="utf-8").encode("utf-8")
        packed = gzip.compress(source, compresslevel=9, mtime=0)
        metadata["portalScriptGzip"] = base64.b64encode(packed).decode("ascii")
    for mode in ("dark", "light"):
        art = bundle.with_name(f"verify-{mode}.svg")
        if art.is_file():
            encoded = gzip.compress(art.read_bytes(), compresslevel=9, mtime=0)
            metadata.setdefault("portalHomeGzip", {})[mode] = base64.b64encode(encoded).decode("ascii")


def _pack_stage_dir(root: Path) -> Path:
    """Keep nested backup paths usable in deep Windows checkouts."""
    stage = root / _STAGE_DIR_REL
    if os.name != "nt":
        return stage
    path = os.path.abspath(stage)
    prefix = "\\\\?\\"
    if path.startswith(prefix):
        return Path(path)
    if path.startswith("\\\\"):
        return Path(prefix + "UNC" + path[1:])
    return Path(prefix + path)


def stage_pack(repo_root: Path) -> None:
    """Temporarily compact JSON metadata and stage cu_runtime.tar.xz for npm pack (ref-counted, silent stdout)."""
    root = Path(repo_root)
    stage_dir = _pack_stage_dir(root)
    lock_cls = _import_file_lock()
    lock_path = root / ".synapse" / "runtime" / "cu_pack_stage.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_cls(str(lock_path), timeout=30.0):
        ref_file = stage_dir / "refcount.json"
        count, updated_at = _read_pack_refcount(ref_file)
        if (
            (stage_dir / "saved_files.json").is_file()
            and (root / PAYLOAD_REL).is_file()
            and count >= 1
            and (time.time() - updated_at) < 120.0
        ):
            ref_file.write_text(json.dumps({"count": count + 1, "updated_at": time.time()}), encoding="utf-8")
            return
        if stage_dir.exists():
            _restore_pack_unlocked(root, stage_dir)
        stage_dir.mkdir(parents=True, exist_ok=True)
        saved: List[str] = []
        for rel in (*COMPACT_JSON_FILES, "package.json"):
            src = root / rel
            if not src.is_file():
                continue
            dst = stage_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            saved.append(rel)
        (stage_dir / "saved_files.json").write_text(json.dumps(saved), encoding="utf-8")

        # Lossless JSON whitespace compaction (semantics unchanged)
        for rel in COMPACT_JSON_FILES:
            src = root / rel
            if not src.is_file():
                continue
            parsed = json.loads(src.read_text(encoding="utf-8"))
            if rel == THEME_BUNDLE:
                _embed_portal_art(src, parsed)
            compact = json.dumps(parsed, ensure_ascii=False, separators=(",", ":"))
            _publish_json(src, compact.encode("utf-8"), src)

        runtime_info = build_cu_payload_archive(root, root / PAYLOAD_REL)
        pkg_path = root / "package.json"
        pkg_data = json.loads(pkg_path.read_text(encoding="utf-8"))
        pkg_data["synapseCuPayload"] = {
            "file": PAYLOAD_REL,
            "sha256": runtime_info.integrity,
            "files": runtime_info.files,
        }
        _publish_json(pkg_path, json.dumps(pkg_data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), pkg_path)
        ref_file.write_text(json.dumps({"count": 1, "updated_at": time.time()}), encoding="utf-8")


def restore_pack(repo_root: Path) -> None:
    """Restore original pretty JSON files and remove staged transient archive when last holder exits."""
    root = Path(repo_root)
    stage_dir = _pack_stage_dir(root)
    lock_cls = _import_file_lock()
    lock_path = root / ".synapse" / "runtime" / "cu_pack_stage.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_cls(str(lock_path), timeout=30.0):
        ref_file = stage_dir / "refcount.json"
        count, updated_at = _read_pack_refcount(ref_file)
        if count > 1 and (time.time() - updated_at) < 120.0:
            ref_file.write_text(json.dumps({"count": count - 1, "updated_at": time.time()}), encoding="utf-8")
            return
        _restore_pack_unlocked(root, stage_dir)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Offline CU payload helper")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_stage = sub.add_parser("stage-pack")
    p_stage.add_argument("--root", default=".")
    p_rest = sub.add_parser("restore-pack")
    p_rest.add_argument("--root", default=".")
    p_ver = sub.add_parser("verify-archive")
    p_ver.add_argument("archive")
    p_ver.add_argument("--sha256", required=True)
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.cmd == "stage-pack":
        stage_pack(Path(args.root))
        return 0
    if args.cmd == "restore-pack":
        restore_pack(Path(args.root))
        return 0
    ok = verify_cu_payload_archive(Path(args.archive), expected_sha256=args.sha256)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

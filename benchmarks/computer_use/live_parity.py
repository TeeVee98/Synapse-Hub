#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Reference pinning, manifest verification, and parity harness for Studio Live Parity."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence
from urllib.parse import urlparse

DEFAULT_FLASHCUA_ROOT = Path(
    os.environ.get("FLASHCUA_ROOT") or (Path.home() / ".gemini" / "antigravity" / "scratch" / "FlashCUA")
)
DEFAULT_LIVE_APP_PATH = Path("/Applications/Live.app")
DEFAULT_LIVENET_LIB = DEFAULT_FLASHCUA_ROOT / "live" / "net" / "target" / "release" / "liblivenet.dylib"
EXPECTED_BUNDLE_IDENTIFIER = "dev.openlive.mac"
EXPECTED_BUNDLE_EXECUTABLE = "Live"

REQUIRED_OVERLAY_FILES = (
    "live/providers.py",
    "live/local_bridge.py",
    "live/start_local.sh",
    "live/mac/Sources/Live/App.swift",
    "live/mac/Sources/Live/Hands.swift",
)

_REMOTE_SCHEMES = {"http", "https", "ftp", "ftps", "ssh", "git", "file", "ws", "wss"}
_SHA_HEX_RE = re.compile(r"^[0-9a-fA-F]{40,64}$")


@dataclass(frozen=True)
class ReferenceBuild:
    """Immutable pinned identity linking Hub baseline, Live repo, overlay, and app bundle."""

    hub_sha: str
    live_sha: str
    overlay_hash: str
    bundle_hash: str
    profile: str


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def is_local_path(raw: object) -> bool:
    """Return True iff raw is a non-empty local path without URL scheme, null byte, or traversal."""
    if not isinstance(raw, str):
        return False
    text = raw.strip()
    if not text or "\x00" in text:
        return False
    parsed = urlparse(text)
    if parsed.scheme and parsed.scheme.lower() in _REMOTE_SCHEMES:
        return False
    if "://" in text:
        return False
    parts = Path(text).parts
    if ".." in parts:
        return False
    return True


def _compute_overlay_digest(overlay_files: Mapping[str, str]) -> str:
    canonical = json.dumps(
        {k: overlay_files[k] for k in sorted(overlay_files)},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256_bytes(canonical)


def _read_bundle_metadata(app_path: Path) -> tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    """Return (bundle_id, executable, version, binary_sha256) or None entries on failure."""
    plist_path = app_path / "Contents" / "Info.plist"
    if not plist_path.is_file():
        return None, None, None, None
    try:
        with plist_path.open("rb") as fh:
            info = plistlib.load(fh)
    except Exception:
        return None, None, None, None
    if not isinstance(info, dict):
        return None, None, None, None
    bundle_id = str(info.get("CFBundleIdentifier", "")).strip() or None
    executable = str(info.get("CFBundleExecutable", "")).strip() or None
    version = str(info.get("CFBundleShortVersionString", "")).strip() or None
    bin_hash: Optional[str] = None
    if executable and is_local_path(executable) and "/" not in executable and "\\" not in executable:
        bin_path = app_path / "Contents" / "MacOS" / executable
        if bin_path.is_file():
            bin_hash = sha256_file(bin_path)
    return bundle_id, executable, version, bin_hash


def _read_codesign_digest(app_path: Path) -> str:
    if not app_path.exists() or sys.platform != "darwin":
        return ""
    try:
        proc = subprocess.run(  # nosec B603
            ["codesign", "-dv", str(app_path)],
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
            check=False,
        )
        raw = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        if proc.returncode != 0 or not raw:
            return ""
        return sha256_bytes(raw.encode("utf-8"))
    except Exception:
        return ""


def _read_git_head(repo_dir: Path) -> str:
    try:
        proc = subprocess.run(  # nosec B603
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return ""


def digest_manifest(manifest: Mapping[str, Any]) -> str:
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return sha256_bytes(canonical)


def build_reference_manifest(
    *,
    hub_sha: str,
    live_sha: str,
    flashcua_root: Path | str,
    live_app_path: Path | str,
    livenet_lib_path: Path | str,
    profile: str,
    provider: str,
    model: str,
    effort: str = "low",
    service_tier: str = "",
    signature_digest: Optional[str] = None,
    os_grants: Optional[Mapping[str, bool]] = None,
    fixture_digests: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Build a pinned ReferenceBuild manifest without modifying permissions or reference files."""
    flash_path = Path(flashcua_root)
    app_path = Path(live_app_path)
    lib_path = Path(livenet_lib_path)

    overlay_files: Dict[str, str] = {}
    if is_local_path(str(flash_path)) and flash_path.is_dir():
        for rel in REQUIRED_OVERLAY_FILES:
            candidate = flash_path / rel
            if candidate.is_file():
                overlay_files[rel] = sha256_file(candidate)

    overlay_hash = _compute_overlay_digest(overlay_files) if len(overlay_files) == len(REQUIRED_OVERLAY_FILES) else ""
    bundle_id, executable, version, bundle_hash = (
        _read_bundle_metadata(app_path) if is_local_path(str(app_path)) else (None, None, None, None)
    )
    livenet_hash = sha256_file(lib_path) if is_local_path(str(lib_path)) and lib_path.is_file() else ""
    resolved_sig = (
        signature_digest.strip()
        if isinstance(signature_digest, str)
        else _read_codesign_digest(app_path)
    )

    ref = ReferenceBuild(
        hub_sha=(hub_sha or "").strip(),
        live_sha=(live_sha or "").strip(),
        overlay_hash=overlay_hash,
        bundle_hash=bundle_hash or "",
        profile=(profile or "").strip(),
    )
    return {
        "schema_version": 1,
        "reference_build": asdict(ref),
        "flashcua_root": str(flashcua_root),
        "live_app_path": str(live_app_path),
        "livenet_lib_path": str(livenet_lib_path),
        "bundle_identifier": bundle_id or "",
        "bundle_executable": executable or "",
        "bundle_version": version or "",
        "livenet_hash": livenet_hash,
        "signature_digest": resolved_sig,
        "overlay_files": overlay_files,
        "provider": (provider or "").strip(),
        "model": (model or "").strip(),
        "effort": (effort or "").strip(),
        "service_tier": (service_tier or "").strip(),
        "os_grants": {str(k): bool(v) for k, v in (os_grants or {}).items()},
        "fixture_digests": {str(k): str(v) for k, v in (fixture_digests or {}).items()},
    }


def _verify_overlay_section(
    manifest: Mapping[str, Any],
    ref: Mapping[str, Any],
    flashcua_root: Optional[Path | str],
    reasons: List[str],
) -> None:
    overlay_files = manifest.get("overlay_files")
    if not isinstance(overlay_files, dict) or not overlay_files:
        reasons.append("missing_or_drifted_overlay:empty")
        return
    missing = [rel for rel in REQUIRED_OVERLAY_FILES if not str(overlay_files.get(rel, "")).strip()]
    for rel in missing:
        reasons.append(f"missing_or_drifted_overlay:{rel}")
    if not missing:
        expected_agg = _compute_overlay_digest({k: str(overlay_files[k]) for k in REQUIRED_OVERLAY_FILES})
        if str(ref.get("overlay_hash", "")).strip() != expected_agg:
            reasons.append("overlay_hash_mismatch")

    root_to_check = flashcua_root if flashcua_root is not None else manifest.get("flashcua_root")
    if flashcua_root is not None:
        if not is_local_path(str(root_to_check)):
            reasons.append("non_local_path:flashcua_root")
            return
        root_path = Path(str(root_to_check))
        for rel in REQUIRED_OVERLAY_FILES:
            fp = root_path / rel
            if not fp.is_file():
                reasons.append(f"missing_or_drifted_overlay:{rel}")
            elif str(overlay_files.get(rel, "")).strip() != sha256_file(fp):
                reasons.append(f"missing_or_drifted_overlay:{rel}")


def _verify_bundle_section(
    manifest: Mapping[str, Any],
    ref: Mapping[str, Any],
    live_app_path: Optional[Path | str],
    livenet_lib_path: Optional[Path | str],
    reasons: List[str],
) -> None:
    if live_app_path is not None:
        if not is_local_path(str(live_app_path)):
            reasons.append("non_local_path:live_app_path")
        else:
            app = Path(live_app_path)
            if not app.is_dir():
                reasons.append("bundle_missing")
            else:
                bid, exe, _ver, bhash = _read_bundle_metadata(app)
                if bid != EXPECTED_BUNDLE_IDENTIFIER:
                    reasons.append(f"bundle_identifier_mismatch:{bid or 'missing'}")
                if exe != EXPECTED_BUNDLE_EXECUTABLE:
                    reasons.append(f"bundle_executable_mismatch:{exe or 'missing'}")
                if not bhash or bhash != str(ref.get("bundle_hash", "")).strip():
                    reasons.append("bundle_hash_mismatch")
    else:
        if manifest.get("bundle_identifier") != EXPECTED_BUNDLE_IDENTIFIER:
            reasons.append(f"bundle_identifier_mismatch:{manifest.get('bundle_identifier') or 'missing'}")
        if manifest.get("bundle_executable") != EXPECTED_BUNDLE_EXECUTABLE:
            reasons.append(f"bundle_executable_mismatch:{manifest.get('bundle_executable') or 'missing'}")

    if livenet_lib_path is not None:
        if not is_local_path(str(livenet_lib_path)):
            reasons.append("non_local_path:livenet_lib_path")
        else:
            lib = Path(livenet_lib_path)
            if not lib.is_file():
                reasons.append("livenet_missing")
            elif sha256_file(lib) != str(manifest.get("livenet_hash", "")).strip():
                reasons.append("livenet_hash_mismatch")


def verify_reference_manifest(
    manifest: Mapping[str, Any],
    *,
    expected_hub_sha: Optional[str] = None,
    expected_live_sha: Optional[str] = None,
    expected_provider: Optional[str] = None,
    expected_model: Optional[str] = None,
    expected_signature_digest: Optional[str] = None,
    flashcua_root: Optional[Path | str] = None,
    live_app_path: Optional[Path | str] = None,
    livenet_lib_path: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Verify a pinned ReferenceBuild manifest and emit explicit eligibility reasons."""
    reasons: List[str] = []
    if not isinstance(manifest, Mapping):
        return {"eligible": False, "reasons": ["invalid_manifest_type"], "reference_sha": ""}

    ref = manifest.get("reference_build")
    if not isinstance(ref, Mapping):
        ref = {}
        reasons.append("missing_reference_build")

    for key in ("hub_sha", "live_sha", "overlay_hash", "bundle_hash", "profile"):
        val = str(ref.get(key, "")).strip()
        if not val:
            reasons.append(f"missing_field:{key}")
        elif key in ("hub_sha", "live_sha", "overlay_hash", "bundle_hash") and not _SHA_HEX_RE.match(val):
            reasons.append(f"invalid_digest:{key}")

    for path_key in ("flashcua_root", "live_app_path", "livenet_lib_path"):
        pval = manifest.get(path_key)
        if pval is not None and str(pval).strip() and not is_local_path(str(pval)):
            reasons.append(f"non_local_path:{path_key}")

    provider = str(manifest.get("provider", "")).strip()
    model = str(manifest.get("model", "")).strip()
    if not provider:
        reasons.append("missing_field:provider")
    if not model:
        reasons.append("missing_field:model")

    if expected_hub_sha and str(ref.get("hub_sha", "")).strip() != expected_hub_sha.strip():
        reasons.append("hub_sha_mismatch")
    if expected_live_sha and str(ref.get("live_sha", "")).strip() != expected_live_sha.strip():
        reasons.append("live_sha_mismatch")
    if expected_provider and provider != expected_provider.strip():
        reasons.append("unrecorded_provider_switch")
    if expected_model and model != expected_model.strip():
        reasons.append("unrecorded_model_switch")
    if expected_signature_digest and str(manifest.get("signature_digest", "")).strip() != expected_signature_digest.strip():
        reasons.append("stale_bundle_signature")

    grants = manifest.get("os_grants")
    if isinstance(grants, Mapping):
        for grant_name in sorted(grants):
            if not bool(grants[grant_name]):
                reasons.append(f"os_grant_missing:{grant_name}")

    _verify_overlay_section(manifest, ref, flashcua_root, reasons)
    _verify_bundle_section(manifest, ref, live_app_path, livenet_lib_path, reasons)

    deduped = list(dict.fromkeys(reasons))
    return {
        "eligible": len(deduped) == 0,
        "reasons": deduped,
        "reference_sha": digest_manifest(manifest),
    }


def _parse_grants(raw_grants: Sequence[str]) -> Dict[str, bool]:
    out: Dict[str, bool] = {}
    for item in raw_grants:
        if "=" not in item:
            continue
        k, v = item.split("=", 1)
        key = k.strip()
        val = v.strip().lower()
        if key:
            out[key] = val in ("1", "true", "yes", "granted")
    return out


def _cmd_freeze(args: argparse.Namespace) -> int:
    repo_root = Path(__file__).resolve().parents[2]
    flash_root = Path(args.flashcua_root)
    hub_sha = (args.hub_sha or "").strip() or _read_git_head(repo_root)
    live_sha = (args.live_sha or "").strip() or _read_git_head(flash_root)
    manifest = build_reference_manifest(
        hub_sha=hub_sha,
        live_sha=live_sha,
        flashcua_root=flash_root,
        live_app_path=Path(args.live_app),
        livenet_lib_path=Path(args.livenet_lib),
        profile=args.profile,
        provider=args.provider,
        model=args.model,
        effort=args.effort,
        service_tier=args.service_tier,
        signature_digest=args.signature_digest,
        os_grants=_parse_grants(args.grant or ()),
    )
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2) if args.json else json.dumps(manifest))
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        res = {"eligible": False, "reasons": ["manifest_missing"], "reference_sha": ""}
        print(json.dumps(res, indent=2) if args.json else json.dumps(res))
        return 1
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        res = {"eligible": False, "reasons": ["manifest_invalid_json"], "reference_sha": ""}
        print(json.dumps(res, indent=2) if args.json else json.dumps(res))
        return 1

    res = verify_reference_manifest(
        manifest,
        expected_hub_sha=args.expected_hub_sha,
        expected_live_sha=args.expected_live_sha,
        expected_provider=args.expected_provider,
        expected_model=args.expected_model,
        expected_signature_digest=args.expected_signature_digest,
        flashcua_root=args.flashcua_root,
        live_app_path=args.live_app,
        livenet_lib_path=args.livenet_lib,
    )
    print(json.dumps(res, indent=2) if args.json else json.dumps(res))
    return 0 if res["eligible"] else 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Synapse Studio Live Parity Manifest & Verification CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_freeze = sub.add_parser("freeze", help="Freeze ReferenceBuild manifest JSON")
    p_freeze.add_argument("--output", required=True)
    p_freeze.add_argument("--hub-sha", default="")
    p_freeze.add_argument("--live-sha", default="")
    p_freeze.add_argument("--flashcua-root", default=str(DEFAULT_FLASHCUA_ROOT))
    p_freeze.add_argument("--live-app", default=str(DEFAULT_LIVE_APP_PATH))
    p_freeze.add_argument("--livenet-lib", default=str(DEFAULT_LIVENET_LIB))
    p_freeze.add_argument("--signature-digest", default=None)
    p_freeze.add_argument("--profile", default="local-default")
    p_freeze.add_argument("--provider", default="codex")
    p_freeze.add_argument("--model", default="gpt-6.1-terra")
    p_freeze.add_argument("--effort", default="low")
    p_freeze.add_argument("--service-tier", default="fast")
    p_freeze.add_argument("--grant", action="append", default=[])
    p_freeze.add_argument("--json", action="store_true")

    p_verify = sub.add_parser("verify", help="Verify ReferenceBuild or acceptance manifest")
    p_verify.add_argument("--manifest", required=True)
    p_verify.add_argument("--expected-hub-sha", default=None)
    p_verify.add_argument("--expected-live-sha", default=None)
    p_verify.add_argument("--expected-provider", default=None)
    p_verify.add_argument("--expected-model", default=None)
    p_verify.add_argument("--expected-signature-digest", default=None)
    p_verify.add_argument("--flashcua-root", default=None)
    p_verify.add_argument("--live-app", default=None)
    p_verify.add_argument("--livenet-lib", default=None)
    p_verify.add_argument("--require-parity", action="store_true")
    p_verify.add_argument("--json", action="store_true")

    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.command == "freeze":
        return _cmd_freeze(args)
    return _cmd_verify(args)


if __name__ == "__main__":
    raise SystemExit(main())

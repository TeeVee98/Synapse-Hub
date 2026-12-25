# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Native desktop packaging. Build tools are never required on the user's machine."""
import argparse
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOST = HERE / "src-tauri"
_EN_OBJECT_RE = re.compile(r"\bconst\s+EN\s*=\s*(\{.*?\})\s*;", re.DOTALL)


def run(*args, cwd=HERE):
    subprocess.run([str(arg) for arg in args], cwd=cwd, check=True)


def parse_vi_labels(strings_path):
    """Parse Vietnamese UI labels deterministically and reject malformed or duplicate rows."""
    text = Path(strings_path).read_text(encoding="utf-8")
    if text.startswith("\ufeff"):
        raise ValueError(f"BOM forbidden in {strings_path}")
    labels = {}
    for raw_line in text.splitlines():
        if not raw_line.startswith("| "):
            continue
        parts = raw_line.strip().strip("|").split("|")
        if len(parts) != 2:
            raise ValueError(f"Malformed translation row: {raw_line!r}")
        key, label = (part.strip() for part in parts)
        if not key or key.startswith("---"):
            continue
        if not key.isidentifier():
            continue
        if not label:
            raise ValueError(f"Empty translation value for key: {key}")
        if key in labels:
            raise ValueError(f"Duplicate translation key: {key}")
        labels[key] = label
    return labels


def parse_en_keys(en_js_path):
    """Extract ordered keys from `const EN = { ... };` in en.js."""
    text = Path(en_js_path).read_text(encoding="utf-8")
    if text.startswith("\ufeff"):
        raise ValueError(f"BOM forbidden in {en_js_path}")
    match = _EN_OBJECT_RE.search(text)
    if not match:
        raise ValueError(f"Could not find const EN object in {en_js_path}")
    data = json.loads(match.group(1))
    if not isinstance(data, dict) or not all(isinstance(k, str) for k in data):
        raise ValueError(f"Invalid EN dictionary structure in {en_js_path}")
    return list(data.keys())


def validate_locale_parity(en_js_path, strings_path):
    """Require every EN key to have a non-empty, unique VI translation."""
    en_keys = parse_en_keys(en_js_path)
    vi_labels = parse_vi_labels(strings_path)
    missing = [key for key in en_keys if key not in vi_labels]
    if missing:
        raise ValueError(f"Missing Vietnamese translations for EN keys: {', '.join(missing)}")
    return missing


def write_vi_js(dest_path, strings_path, en_js_path=None):
    """Generate UTF-8 No BOM vi.js from strings.vi.md with optional EN parity validation."""
    labels = parse_vi_labels(strings_path)
    if en_js_path is not None:
        validate_locale_parity(en_js_path, strings_path)
    out = Path(dest_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("const VI = " + json.dumps(labels, ensure_ascii=False) + ";\n", encoding="utf-8", newline="\n")
    return labels


def stage_ui_fixture(dest_dir):
    """Copy desktop/ui into dest_dir with a fresh validated vi.js without mutating source."""
    dest = Path(dest_dir)
    ui_src = HERE / "ui"
    en_js = ui_src / "en.js"
    strings_md = HERE / "strings.vi.md"
    en_keys = parse_en_keys(en_js)
    validate_locale_parity(en_js, strings_md)
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ui_src, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns("vi.js"))
    write_vi_js(dest / "vi.js", strings_md, en_js_path=en_js)
    return len(en_keys)


MAC_HELPER_USAGE_KEYS = (
    "NSScreenCaptureUsageDescription",
    "NSMicrophoneUsageDescription",
    "NSAppleEventsUsageDescription",
)
MAC_HELPER_SOURCE_NAMES = (
    "LiveHelper.swift",
    "AXSession.swift",
    "WindowCapture.swift",
    "LivePanel.swift",
)


def resolve_portable_mac_helper(
    *,
    helper_path=None,
    expected_sha256="",
    platform_name=None,
    studio_running=False,
):
    """Resolve an independently trusted macOS helper without relying on a running Studio app."""
    from tools.computer_use.drivers.mac_channel import PortableHelper, verify_helper_trust

    _ = studio_running
    plat = sys.platform if platform_name is None else str(platform_name)
    if plat != "darwin":
        return PortableHelper(
            identity="",
            compatible=False,
            helper_path="",
            transport="non_darwin",
            reason="Native macOS helper applies to darwin only.",
        )
    if helper_path is None:
        return PortableHelper(
            identity="",
            compatible=False,
            helper_path="",
            transport="jxa_legacy",
            reason="No staged native helper binary provided; fallback to legacy transport.",
        )
    try:
        verified_sha = verify_helper_trust(Path(helper_path), str(expected_sha256))
    except ValueError as exc:
        return PortableHelper(
            identity="",
            compatible=False,
            helper_path="",
            transport="rejected_untrusted_helper",
            reason=str(exc),
        )
    return PortableHelper(
        identity=verified_sha,
        compatible=True,
        helper_path=str(Path(helper_path)),
        transport="native_helper",
        reason="ok",
    )


@dataclass(frozen=True)
class HelperBuild:
    """Verified build metadata for the optional native macOS LiveHelper executable."""

    digest: str
    team_id: str
    min_os: str
    supported: bool


def discover_mac_helper_sources(mac_dir=None):
    """Return landed reviewed Swift helper sources in deterministic compile order."""
    base = Path(mac_dir) if mac_dir is not None else (HERE / "mac")
    return [base / name for name in MAC_HELPER_SOURCE_NAMES if (base / name).is_file()]


def is_macos_version_supported(version_str, *, min_os="13.0"):
    """Return True iff version_str parses cleanly as major.minor >= min_os."""
    def _parse(raw):
        parts = str(raw or "").strip().split(".")
        if len(parts) < 2 or not all(p.isdigit() for p in parts[:2]):
            return None
        return (int(parts[0]), int(parts[1]))

    cur = _parse(version_str)
    req = _parse(min_os)
    if cur is None or req is None:
        return False
    return cur >= req


def build_mac_helper(work, *, platform_name=None, min_os="13.0", team_id=""):
    """Compile reviewed Swift helper sources during macOS staging; fall back to JXA otherwise."""
    plat = platform_name or sys.platform
    if plat != "darwin":
        return HelperBuild(digest="", team_id="", min_os=min_os, supported=False)
    swiftc = shutil.which("swiftc")
    sources = discover_mac_helper_sources()
    if not swiftc or not sources:
        return HelperBuild(digest="", team_id="", min_os=min_os, supported=False)
    work_dir = Path(work)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_bin = work_dir / "live-helper"
    cmd = [
        swiftc,
        "-parse-as-library",
        *[str(s) for s in sources],
        "-framework", "AppKit",
        "-framework", "ApplicationServices",
        "-framework", "ScreenCaptureKit",
        "-o", str(out_bin),
    ]
    subprocess.run(cmd, cwd=work_dir, check=True)
    return HelperBuild(digest=sha_file(out_bin), team_id=str(team_id or ""), min_os=min_os, supported=True)


@dataclass(frozen=True)
class BundleReceipt:
    """Verified staged trial bundle metadata (never overwrites installed Applications bundles)."""

    artifact_sha: str
    helper_sha: str
    usage_keys: bool
    smoke_ok: bool


def verify_staged_trial_bundle(stage_dir, *, plist_path, run_smoke=True):
    """Verify staged trial directory usage descriptions, helper digest, and optional smoke check."""
    import plistlib

    target = Path(stage_dir)
    resolved_str = str(target.resolve())
    home_apps = str((Path.home() / "Applications").resolve())
    if resolved_str.startswith("/Applications") or resolved_str.startswith(home_apps):
        raise ValueError("Refusing to overwrite installed Applications bundle")

    usage_ok = False
    p_path = Path(plist_path)
    if p_path.is_file() and not p_path.is_symlink():
        try:
            plist_data = plistlib.loads(p_path.read_bytes())
            if isinstance(plist_data, dict):
                usage_ok = all(
                    isinstance(plist_data.get(k), str) and bool(str(plist_data[k]).strip())
                    for k in MAC_HELPER_USAGE_KEYS
                )
        except (OSError, ValueError, plistlib.InvalidFileException):
            usage_ok = False

    helper_bin = target / "live-helper"
    helper_sha = ""
    if helper_bin.is_file() and not helper_bin.is_symlink():
        helper_sha = sha_file(helper_bin)

    smoke_ok = False
    if run_smoke and helper_sha and usage_ok:
        try:
            proc = subprocess.run(  # nosec B603
                [str(helper_bin), "--smoke-check"],
                capture_output=True,
                text=True,
                timeout=15,
                shell=False,
                check=False,
            )
            if proc.returncode == 0:
                payload = json.loads(proc.stdout)
                smoke_ok = isinstance(payload, dict) and payload.get("ok") is True
        except (OSError, ValueError, subprocess.SubprocessError):
            smoke_ok = False

    h = hashlib.sha256()
    if target.is_dir():
        for fp in sorted(p for p in target.rglob("*") if p.is_file() and not p.is_symlink()):
            rel = fp.relative_to(target).as_posix()
            h.update(f"{rel}:{sha_file(fp)}\n".encode("utf-8"))
    return BundleReceipt(
        artifact_sha=h.hexdigest(),
        helper_sha=helper_sha,
        usage_keys=usage_ok,
        smoke_ok=smoke_ok,
    )


def verify_helper_build(binary_path, expected):
    """Verify helper exists as a non-symlink regular file matching expected SHA-256."""
    path = Path(binary_path)
    if not expected.supported or path.is_symlink() or not path.is_file():
        return False
    return sha_file(path) == expected.digest


def build_windows_bridge(work):
    """Compile the UI Automation client with the Windows inbox .NET Framework."""
    framework = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319"
    bridge = work / "studio-uia.exe"
    run(framework / "csc.exe", "/nologo", "/platform:x64", "/optimize+", "/codepage:65001",
        "/r:System.Web.Extensions.dll", "/r:Microsoft.CSharp.dll", "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll",
        *(f"/r:{framework / 'WPF' / name}.dll" for name in ("WindowsBase", "UIAutomationClient", "UIAutomationTypes")),
        f"/out:{bridge}", HERE / "WindowsAutomation.cs", HERE / "WindowsDrawing.cs", HERE / "WindowsControls.cs", HERE / "WindowsScene.cs")
    return bridge


def sha_file(path):
    """Stream-compute the SHA-256 hex digest of a regular file."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            digest.update(block)
    return digest.hexdigest()


def inventory(root):
    """Return sorted POSIX relative path -> SHA-256 digests under root, excluding bundle-identity.json."""
    base = Path(root)
    manifest_file = base / "bundle-identity.json"
    return {
        p.relative_to(base).as_posix(): sha_file(p)
        for p in sorted(base.rglob("*"))
        if p.is_file() and p != manifest_file
    }


def _pyinstaller_version():
    """Return installed PyInstaller version or 'unavailable' outside build environments."""
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("pyinstaller")
    except PackageNotFoundError:
        return "unavailable"


def write_identity(engine):
    """Record component versions, dependency lock hashes, and file inventory into bundle-identity.json."""
    engine_dir = Path(engine)
    worker_name = "qa-engine.exe" if os.name == "nt" else "qa-engine"
    worker = engine_dir / worker_name
    if worker.is_symlink() or not worker.is_file() or worker.stat().st_size == 0:
        raise ValueError("Missing, symlinked, or empty worker binary")

    def read_version(file_path):
        return json.loads(Path(file_path).read_text(encoding="utf-8"))["version"]

    rust_match = re.search(r'^version = "([^"]+)"', (HOST / "Cargo.toml").read_text(encoding="utf-8"), re.M)
    rust_version = rust_match.group(1) if rust_match else "unknown"
    lock_names = ("package-lock.json", "src-tauri/Cargo.lock", "requirements.txt", "watchdog-requirements.txt")
    deps = {name: sha_file(HERE / name) for name in lock_names}
    deps["pyinstaller.lock"] = sha_file(ROOT / ".github/release-tools/pyinstaller.lock")
    components = inventory(engine_dir)
    identity = {
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "source_delta": hashlib.sha256(
            subprocess.check_output(["git", "diff", "HEAD", "--binary", "--", "desktop", "tools", "scripts"], cwd=ROOT)
        ).hexdigest(),
        "studio": read_version(HOST / "tauri.conf.json"),
        "rust": rust_version,
        "frontend": read_version(HERE / "package.json"),
        "hub": read_version(ROOT / "package.json"),
        "platform": sys.platform,
        "arch": platform.machine(),
        "python": platform.python_version(),
        "pyinstaller": _pyinstaller_version(),
        "dependencies": deps,
        "ui": inventory(HERE / "ui"),
        "worker_sha256": components[worker.name],
        "helpers": {
            k: v for k, v in components.items()
            if k.endswith(("studio-uia.exe", "linux_access.py", "playwright_bridge.mjs", "live-helper"))
        },
        "files": components,
    }
    (engine_dir / "bundle-identity.json").write_text(
        json.dumps(identity, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return identity


def verify_identity(engine):
    """Verify engine files and worker digest match bundle-identity.json with zero drift."""
    engine_dir = Path(engine)
    manifest_path = engine_dir / "bundle-identity.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("Missing bundle-identity.json")
    try:
        identity = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid bundle-identity.json") from exc
    worker_name = "qa-engine.exe" if os.name == "nt" else "qa-engine"
    worker = engine_dir / worker_name
    if not isinstance(identity, dict) or worker.is_symlink() or not worker.is_file() or worker.stat().st_size == 0:
        raise ValueError("Worker or dependency mismatch")
    files = inventory(engine_dir)
    if identity.get("worker_sha256") != files.get(worker.name) or identity.get("files") != files:
        raise ValueError("Worker or dependency mismatch")
    return identity


def trial_launcher(platform_name):
    """Generate a portable relative launcher script with zero hardcoded developer paths or env bindings."""
    if platform_name == "win32":
        return '@echo off\r\nsetlocal\r\nstart "" /D "%~dp0" "%~dp0synapse-qa.exe"\r\nendlocal\r\n'
    target = "Synapse Studio.app/Contents/MacOS/synapse-qa" if platform_name == "darwin" else "synapse-qa"
    return '#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\nexec "./' + target + '"\n'


def write_distribution(bundles):
    """Emit portable launcher and distribution.json manifest with artifact SHA-256 checksums."""
    target = Path(os.environ.get("CARGO_TARGET_DIR", HOST / "target"))
    release = (HOST / target).resolve() / "release"
    folder = release / "bundle"
    folder.mkdir(parents=True, exist_ok=True)
    trial = folder / "macos" if sys.platform == "darwin" else release
    trial.mkdir(parents=True, exist_ok=True)
    launcher = trial / ("Start-Studio-Release.cmd" if os.name == "nt" else "Start-Studio-Release")
    launcher.write_text(trial_launcher(sys.platform), encoding="utf-8", newline="")
    launcher.chmod(0o755)
    if sys.platform == "darwin":
        verify_identity(trial / "Synapse Studio.app/Contents/Resources/engine")
    verified_identity = verify_identity(HOST / "engine")
    artifacts = {k: v for k, v in inventory(folder).items() if k != "distribution.json"}
    manifest = {
        "supported_matrix": {"Windows x64": "nsis", "macOS": "app", "Linux": "deb,rpm"},
        "qualification": "HOLD until native R92 review",
        "bundles": bundles,
        "identity": verified_identity,
        "artifacts": artifacts,
    }
    (folder / "distribution.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def package(cli, work):
    assets = [
        ROOT / "skills_index.json",
        ROOT / "tools/browser_helpers.js",
        ROOT / "tools/computer_use/drivers/playwright_bridge.mjs",
        ROOT / "skills/02-test-design/rbt-manual-testing/references/field_validation_checklist.md",
    ]
    for folder in ("skills", ".agent/skills"):
        assets.extend(sorted((ROOT / folder).rglob("SKILL.md")))
    if sys.platform.startswith("linux"):
        assets = [*assets, ROOT / "tools/computer_use/drivers/linux_access.py"]
    data = [arg for path in assets for arg in ("--add-data", f"{path}:{path.parent.relative_to(ROOT)}")]
    if sys.platform == "win32":
        data.extend(["--add-binary", f"{build_windows_bridge(work)}:."])
    if sys.platform == "darwin":
        hb = build_mac_helper(work)
        if hb.supported:
            data.extend(["--add-binary", f"{work / 'live-helper'}:."])
    hidden = [
        "desktop.jobs", "desktop.watch", "scripts.m23s_intake",
        "desktop.qc_store", "desktop.qc_intake", "desktop.qc_design", "desktop.qc_api",
        "desktop.qc_runs", "desktop.qc_findings", "desktop.qc_assistant", "desktop.qc_browser",
        "desktop.qc_project",
        "tools.manual.checklist_query", "tools.manual.requirement_trace",
        "tools.lint.manual_tc_linter", "tools.mcp.mcp_excel_server",
        "tools.mcp.mcp_docx_server", "tools.orchestration.goldfish_review",
        "tools.contrib.openxml_guard",
        "tools.computer_use.instant_launcher",
        "tools.computer_use.drivers.native_desktop_driver",
        "desktop.qc_reports",
    ]
    hidden_args = [arg for mod in hidden for arg in ("--hidden-import", mod)]
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--noupx",
        *(["--hide-console", "hide-early"] if os.name == "nt" else []),
        *data, "--name", "qa-engine", "--paths", ROOT, "--distpath", work, "--workpath", work / "intermediate",
        "--specpath", work, *hidden_args,
        "--exclude-module", "pytest", "--exclude-module", "tkinter", "--exclude-module", "unittest",
        HERE / "service.py", cwd=ROOT)
    destination = HOST / "engine"
    shutil.copytree(work / "qa-engine", destination, symlinks=True, dirs_exist_ok=True)
    shutil.copyfile(ROOT / "LICENSE", destination / "LICENSE")
    write_identity(destination)
    run(cli, "icon", HOST / "app.svg", "--output", HOST / "icons")
    run("cargo", "test", "--release", "--locked", cwd=HOST)


def check_retest_export(call, pid):
    """Compare both build ledgers to the generated worksheet across worker restarts."""
    import base64
    import io
    import zipfile
    from xml.etree import ElementTree

    case = call({"op": "qc_case_save", "project_id": pid, "case_id": "TC-RT", "title": "Verify tax",
                 "steps": [{"ordinal": 1, "action": "Checkout", "expected": "Tax shown"}]})
    call({"op": "qc_case_approve", "project_id": pid, "case_id": "TC-RT", "revision": case["revision"],
          "expected_revision": case["row_version"], "request_id": "approve-rt"})
    run = call({"op": "qc_run_start", "project_id": pid, "cases": [["TC-RT", case["revision"]]],
                "environment": "qa", "build_id": "B1", "request_id": "start-rt"})
    rid = run["run_id"]
    aid = run["attempts"][0]["attempt_id"]
    call({"op": "qc_run_pause", "run_id": rid})
    if call({"op": "qc_run_get", "run_id": rid})["status"] != "paused":
        raise RuntimeError("Pause did not persist")
    call({"op": "qc_run_resume", "run_id": rid})
    for build, verdict, actual in [("B1", "failed", "Missing tax"), ("B2", "passed", "Tax shown")]:
        if build == "B2":
            aid = call({"op": "qc_run_retest", "run_id": rid, "failed_attempt_id": aid,
                        "build_id": build, "request_id": "new-child"})["attempt_id"]
        call({"op": "qc_run_step", "run_id": rid, "attempt_id": aid, "ordinal": 1, "actual": actual,
              "verdict": verdict, "expected_revision": 1, "request_id": "step-" + build})
        call({"op": "qc_run_finish", "run_id": rid, "attempt_id": aid, "expected_revision": 2,
              "request_id": "finish-" + build, "reason": "Checked on " + build})
    ratios = {}
    for build, expected in [("B1", "0/1"), ("B2", "1/1")]:
        scope = {"project_id": pid, "build_id": build}
        summary = call({"op": "qc_report_summary", **scope})
        report = call({"op": "qc_report_export", **scope, "snapshot_id": summary["snapshot_id"], "format": "xlsx"})
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(report["xlsx_base64"]))) as book:
            sheet = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
        cells = [["".join(c.itertext()) for c in row] for row in sheet.findall(".//{*}row")]
        values = {row[1]: row[2] for row in cells}
        if (values["Project"] != pid or values["Build"] != build or values["Pass Ratio"] != expected
                or summary["manual"]["pass_ratio"] != expected or expected not in report["markdown"]):
            raise RuntimeError("Retest export scope mismatch")
        ratios[build] = expected
    return ratios


def _write_synthetic_xlsx(dest, rows):
    """Write a minimal formula-safe OpenXML workbook using qc_reports stdlib writer."""
    import io
    import zipfile
    from desktop import qc_reports

    with (
        zipfile.ZipFile(io.BytesIO(qc_reports.export_report_xlsx({}))) as base,
        zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as out,
    ):
        for name in base.namelist():
            data = (
                qc_reports._build_sheet_xml(rows).encode("utf-8")
                if name == "xl/worksheets/sheet1.xml"
                else base.read(name)
            )
            out.writestr(name, data)


def rehearse_release(call, pid, staging):
    """Exercise 100-case Unicode intake, B1 fail + evidence + bug draft, B2 retest, and verified exports."""
    import base64
    import io
    import time
    import zipfile
    from xml.etree import ElementTree
    from desktop import qc_reports

    started = time.monotonic()
    staging_dir = Path(staging)
    staging_dir.mkdir(mode=0o700, parents=True, exist_ok=True)

    def grant(file_path, purpose, nonce):
        return {
            "purpose": purpose,
            "project_id": pid,
            "digest": sha_file(file_path),
            "expires_at_ms": int(time.time() * 1000) + 60_000,
            "nonce": nonce,
        }

    header = [["ID", "Title", "Action", "Expected"]]
    ids = [f"TC-{i:03d}" for i in range(1, 101)]
    base_rows = [[cid, "Ki\u1ec3m tra thanh to\u00e1n", "Checkout", "Tax shown"] for cid in ids]
    # Duplicate ID row merges into TC-100 step 2 cleanly without losing cases
    base_rows.append([ids[-1], "Ki\u1ec3m tra thanh to\u00e1n", "Continue", "Saved"])
    review_xlsx = staging_dir / "review.xlsx"
    clean_xlsx = staging_dir / "clean.xlsx"
    _write_synthetic_xlsx(review_xlsx, header + base_rows + [["", "", "", ""], ["BROKEN", "Invalid", "No expected", ""]])
    _write_synthetic_xlsx(clean_xlsx, header + base_rows)

    mapping = {"case_id": "ID", "title": "Title", "action": "Action", "expected": "Expected"}
    bad_prev = call({
        "op": "qc_import_preview", "project_id": pid, "source_handle": review_xlsx.name,
        "sheet_name": "Summary", "column_mapping": mapping,
        "grant": grant(review_xlsx, "import", "r92-bad-prev"),
    })
    if not bad_prev.get("errors") or len(bad_prev.get("cases", [])) != 100:
        raise RuntimeError(f"Expected rejected malformed rows alongside 100 valid cases: {len(bad_prev.get('cases', []))}")

    clean_prev = call({
        "op": "qc_import_preview", "project_id": pid, "source_handle": clean_xlsx.name,
        "sheet_name": "Summary", "column_mapping": mapping,
        "grant": grant(clean_xlsx, "import", "r92-clean-prev"),
    })
    if clean_prev.get("errors") or len(clean_prev.get("cases", [])) != 100:
        raise RuntimeError(f"Clean 100-case preview failed: {clean_prev.get('errors')}")

    committed = call({
        "op": "qc_import_commit", "project_id": pid, "source_handle": clean_xlsx.name,
        "sheet_name": "Summary", "column_mapping": mapping,
        "confirmed": True, "request_id": "r92-commit-100",
        "grant": grant(clean_xlsx, "import", "r92-clean-commit"),
    })
    if committed.get("cases_saved") != 100:
        raise RuntimeError(f"Expected 100 committed cases, got {committed}")

    call({
        "op": "qc_case_approve", "project_id": pid, "case_id": "TC-001",
        "revision": 1, "expected_revision": 1, "request_id": "r92-approve-1",
    })
    run = call({
        "op": "qc_run_start", "project_id": pid, "cases": [["TC-001", 1]],
        "environment": "qa", "build_id": "B1", "request_id": "r92-start-b1",
    })
    rid = run["run_id"]
    aid_b1 = run["attempts"][0]["attempt_id"]
    call({
        "op": "qc_run_step", "run_id": rid, "attempt_id": aid_b1, "ordinal": 1,
        "actual": "Missing tax", "verdict": "failed", "expected_revision": 1,
        "request_id": "r92-step-b1", "reason": "Bug in B1",
    })
    call({
        "op": "qc_run_finish", "run_id": rid, "attempt_id": aid_b1,
        "expected_revision": 2, "request_id": "r92-finish-b1", "reason": "Failed on B1",
    })
    ev_file = staging_dir / "r92-proof.txt"
    ev_file.write_bytes(b"r92-synthetic-evidence")
    ev_digest = sha_file(ev_file)
    attached = call({
        "op": "qc_run_attach", "project_id": pid, "attempt_id": aid_b1,
        "source_handle": ev_file.name, "expected_digest": ev_digest,
        "grant": grant(ev_file, f"attachment:{aid_b1}", "r92-ev-1"),
    })
    draft = call({
        "op": "qc_finding_save", "project_id": pid, "run_id": rid,
        "attempt_id": aid_b1, "request_id": "r92-bug-1",
    })
    aid_b2 = call({
        "op": "qc_run_retest", "run_id": rid, "failed_attempt_id": aid_b1,
        "build_id": "B2", "request_id": "r92-retest-b2",
    })["attempt_id"]
    call({
        "op": "qc_run_step", "run_id": rid, "attempt_id": aid_b2, "ordinal": 1,
        "actual": "Tax shown", "verdict": "passed", "expected_revision": 1,
        "request_id": "r92-step-b2",
    })
    call({
        "op": "qc_run_finish", "run_id": rid, "attempt_id": aid_b2,
        "expected_revision": 2, "request_id": "r92-finish-b2", "reason": "Verified on B2",
    })

    ratios = {}
    digests = {}
    for build, expected in [("B1", "0/1"), ("B2", "1/1")]:
        scope = {"project_id": pid, "build_id": build}
        summary = call({"op": "qc_report_summary", **scope})
        xlsx_rep = call({"op": "qc_report_export", **scope, "snapshot_id": summary["snapshot_id"], "format": "xlsx"})
        md_rep = call({"op": "qc_report_export", **scope, "snapshot_id": summary["snapshot_id"], "format": "markdown"})
        xlsx_bytes = base64.b64decode(xlsx_rep["xlsx_base64"])
        md_bytes = md_rep["markdown"].encode("utf-8")
        digests[f"{build}_xlsx"] = qc_reports.verify_export_receipt(xlsx_bytes, xlsx_rep["receipt"])
        digests[f"{build}_md"] = qc_reports.verify_export_receipt(md_bytes, md_rep["receipt"])
        with zipfile.ZipFile(io.BytesIO(xlsx_bytes)) as book:
            sheet = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
        cells = [["".join(c.itertext()) for c in row] for row in sheet.findall(".//{*}row")]
        values = {row[1]: row[2] for row in cells if len(row) >= 3}
        if (
            values.get("Project") != pid
            or values.get("Build") != build
            or values.get("Pass Ratio") != expected
            or summary["manual"]["pass_ratio"] != expected
            or expected not in md_rep["markdown"]
        ):
            raise RuntimeError(f"Rehearsal export mismatch for {build}")
        ratios[build] = expected

    elapsed_ms = max(0, int((time.monotonic() - started) * 1000))
    return {
        "valid_rows": committed["cases_saved"],
        "rejected_preview_errors": len(bad_prev["errors"]),
        "retest": ratios,
        "draft_id": draft.get("draft_id", ""),
        "evidence_id": str(attached.get("access_ref", "")).removesuffix(".sealed"),
        "evidence_digest": str(attached.get("digest", "")),
        "elapsed_ms": elapsed_ms,
        "digests": digests,
    }


def smoke_test_frozen_worker(engine_bin):
    """Verify frozen qa-engine serves qc_checklist_query and mapped .xlsx preview safely."""
    import hashlib
    import time
    import zipfile

    engine = Path(engine_bin).resolve()
    if not engine.is_file():
        raise ValueError(f"Frozen engine binary not found: {engine}")
    if (engine.parent / "bundle-identity.json").is_file():
        verify_identity(engine.parent)
    with tempfile.TemporaryDirectory(prefix="synapse-qc-smoke-") as tmp:
        fake_home = Path(tmp) / "home"
        fake_home.mkdir(mode=0o700)
        env = dict(os.environ, HOME=str(fake_home), LOCALAPPDATA=str(fake_home))

        def call(payload):
            proc = subprocess.run(
                [str(engine)],
                input=json.dumps(payload).encode("utf-8"),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                check=False,
                timeout=30,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"Frozen worker failed rc={proc.returncode}: {proc.stderr.decode('utf-8', 'replace')}")
            return json.loads(proc.stdout.decode("utf-8"))

        checklist = call({"op": "qc_checklist_query", "fields": ["email"]})
        if not checklist.get("result"):
            raise RuntimeError("Frozen worker returned empty checklist result")
        prj = call({"op": "qc_project_save", "name": "Smoke"})
        pid = prj["project_id"]
        staging = fake_home / ".local/share/m23s-collector-qc/staging"
        if os.name == "nt":
            staging = fake_home / "SynapseQA-qc/staging"
        staging.mkdir(mode=0o700, parents=True, exist_ok=True)
        xlsx = staging / "smoke.xlsx"
        with zipfile.ZipFile(xlsx, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
            zf.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Cases" sheetId="1" r:id="rId1"/></sheets></workbook>')
            zf.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
            zf.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="6"><si><t>Code</t></si><si><t>Do</t></si><si><t>Verify</t></si><si><t>TC-S1</t></si><si><t>Click</t></si><si><t>Works</t></si></sst>')
            zf.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row><row r="2"><c r="A2" t="s"><v>3</v></c><c r="B2" t="s"><v>4</v></c><c r="C2" t="s"><v>5</v></c></row></sheetData></worksheet>')
        digest = hashlib.sha256(xlsx.read_bytes()).hexdigest()
        prev = call({
            "op": "qc_import_preview",
            "project_id": pid,
            "source_handle": "smoke.xlsx",
            "sheet_name": "Cases",
            "column_mapping": {"case_id": "Code", "action": "Do", "expected": "Verify"},
            "grant": {
                "purpose": "import",
                "project_id": pid,
                "digest": digest,
                "expires_at_ms": int(time.time() * 1000) + 60_000,
                "nonce": "smoke-nonce-1",
            },
        })
        if prev.get("errors") or len(prev.get("cases", [])) != 1:
            raise RuntimeError(f"Frozen worker xlsx preview failed: {prev}")
        rehearsal_prj = call({"op": "qc_project_save", "name": "Rehearsal"})
        return {
            "checklist_ok": True,
            "xlsx_cases": len(prev["cases"]),
            "retest": check_retest_export(call, pid),
            "rehearsal": rehearse_release(call, rehearsal_prj["project_id"], staging),
        }


def seal_local_mac():
    target = Path(os.environ.get("CARGO_TARGET_DIR", HOST / "target"))
    product_name = json.loads((HOST / "tauri.conf.json").read_text(encoding="utf-8"))["productName"]
    bundle = (HOST / target).resolve() / f"release/bundle/macos/{product_name}.app"
    dest = bundle / "Contents/Resources/engine"
    if dest.resolve() != dest or not (dest / "qa-engine").is_file():
        raise ValueError("Unexpected worker destination")
    # Tauri expands the framework links and duplicates the interpreter.
    with tempfile.TemporaryDirectory(dir=bundle.parent) as temp:
        dest.rename(Path(temp) / "expanded")
        shutil.copytree(HOST / "engine", dest, symlinks=True)
    run("/usr/bin/codesign", "--force", "--sign", "-", "--timestamp=none", bundle)
    run("/usr/bin/codesign", "--verify", "--strict", "--deep", bundle)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundles", default={"darwin": "app", "win32": "nsis"}.get(sys.platform, "deb,rpm"))
    parser.add_argument("--stage-ui", help="Stage UI assets and generated vi.js into an isolated directory")
    parser.add_argument("--smoke-worker", help="Run frozen qa-engine offline checklist + xlsx preview smoke test")
    parser.add_argument("--verify-engine", help="Verify engine directory files and digests against bundle-identity.json")
    args = parser.parse_args()
    if args.stage_ui:
        dest = Path(args.stage_ui)
        count = stage_ui_fixture(dest)
        print(json.dumps({"staged": str(dest), "vi_js": str(dest / "vi.js"), "en_keys": count}))
        return
    if args.verify_engine:
        print(json.dumps(verify_identity(args.verify_engine)))
        return
    if args.smoke_worker:
        print(json.dumps(smoke_test_frozen_worker(args.smoke_worker)))
        return
    cli = os.environ.get("TAURI_CLI") or str(HERE / "node_modules/.bin" / ("tauri.cmd" if os.name == "nt" else "tauri"))
    en_js = HERE / "ui/en.js"
    write_vi_js(HERE / "ui/vi.js", HERE / "strings.vi.md", en_js_path=en_js if en_js.is_file() else None)
    engine = HOST / "engine"
    if engine.is_symlink() or engine.exists():
        raise ValueError("Worker staging directory is in use")
    with tempfile.TemporaryDirectory(prefix="synapse-qa-") as work:
        engine.mkdir()
        try:
            package(cli, Path(work))
            bundle_app(cli, args)
        finally:
            if engine.is_dir() and not engine.is_symlink():
                shutil.rmtree(engine)


def bundle_app(cli, args):
    run(cli, "build", "--bundles", args.bundles, "--", "--locked", cwd=HERE)
    if sys.platform == "darwin" and args.bundles == "app" and not os.environ.get("APPLE_SIGNING_IDENTITY"):
        seal_local_mac()
    write_distribution(args.bundles)


_REQUIRED_OS_CHECKS = (
    "clean_install", "upgrade", "deny_regrant", "offline_manual_run",
    "export", "cancel", "rollback",
)


@dataclass(frozen=True)
class OsCoverage:
    """Cross-platform native qualification summary excluding WSL and mocked runs."""

    candidate_sha: str
    evidence_digest: str
    status: str
    qualified: int
    hosts: dict[str, dict[str, object]] = field(default_factory=dict)
    blocked_hosts: tuple[str, ...] = ()
    hold_reasons: tuple[str, ...] = ()


def evaluate_os_coverage(
    host_reports: dict[str, object],
    *,
    candidate_sha: str,
    evidence_digest: str,
    required_hosts: tuple[str, ...] = ("windows_x64", "macos_arm64", "ubuntu_desktop"),
) -> OsCoverage:
    """Evaluate native host verification reports without letting WSL or mocks qualify."""
    qualified = 0
    blocked: list[str] = []
    reasons: list[str] = []
    summary: dict[str, dict[str, object]] = {}
    for host in required_hosts:
        raw = host_reports.get(host) if isinstance(host_reports, dict) else None
        if raw is None:
            blocked.append(host)
            reasons.append(f"missing_host:{host}")
            summary[host] = {"qualified": False, "reason": "missing_host"}
            continue
        if not isinstance(raw, dict):
            blocked.append(host)
            reasons.append(f"invalid_host_report:{host}")
            summary[host] = {"qualified": False, "reason": "invalid_host_report"}
            continue
        if raw.get("native") is not True or raw.get("is_wsl") is True or raw.get("is_mock") is True:
            blocked.append(host)
            reasons.append(f"non_native_or_mock:{host}")
            summary[host] = {"qualified": False, "reason": "non_native_or_mock"}
            continue
        missing = [chk for chk in _REQUIRED_OS_CHECKS if raw.get(chk) is not True]
        if missing:
            blocked.append(host)
            reasons.append(f"missing_checks:{host}")
            summary[host] = {"qualified": False, "reason": "missing_checks", "missing": missing}
            continue
        qualified += 1
        summary[host] = {
            "qualified": True,
            "arch": str(raw.get("arch") or ""),
            "display_server": str(raw.get("display_server") or ""),
        }
    return OsCoverage(
        candidate_sha=str(candidate_sha),
        evidence_digest=str(evidence_digest),
        status="qualified" if not blocked else "hold",
        qualified=qualified,
        hosts=summary,
        blocked_hosts=tuple(blocked),
        hold_reasons=tuple(reasons),
    )


@dataclass(frozen=True)
class InstallProof:
    """Distribution rehearsal receipt covering integrity, signing state, upgrade, and downgrade."""

    candidate_sha: str
    evidence_digest: str
    status: str
    verified_hosts: int
    tampered_rejected: bool = False
    upgrade_ok: bool = False
    downgrade_ok: bool = False
    unsigned_labeled: bool = True
    signature_states: dict[str, str] = field(default_factory=dict)
    hold_reasons: tuple[str, ...] = ()


def rehearse_distribution_install(
    engine_dir,
    *,
    candidate_sha: str,
    evidence_digest: str,
    host_signatures=None,
    tampered_engine_dir=None,
    vault_history=(),
    restored_after_upgrade=(),
    restored_after_downgrade=(),
    allow_unapproved_publish: bool = False,
) -> InstallProof:
    """Rehearse clean/tampered verification, vault continuity, and signature labeling."""
    if allow_unapproved_publish is True:
        return InstallProof(
            candidate_sha=str(candidate_sha),
            evidence_digest=str(evidence_digest),
            status="blocked_publish",
            verified_hosts=0,
            hold_reasons=("unapproved_publish_blocked",),
        )
    reasons: list[str] = []
    engine_ok = False
    try:
        verify_identity(engine_dir)
        engine_ok = True
    except ValueError:
        reasons.append("engine_identity_invalid")

    tampered_rejected = False
    if tampered_engine_dir is not None:
        try:
            verify_identity(tampered_engine_dir)
            reasons.append("tampered_package_not_rejected")
        except ValueError:
            tampered_rejected = True

    hist_set = set(vault_history)
    upgrade_ok = bool(hist_set) and hist_set.issubset(set(restored_after_upgrade))
    downgrade_ok = bool(hist_set) and hist_set.issubset(set(restored_after_downgrade))
    if not upgrade_ok:
        reasons.append("upgrade_history_lost")
    if not downgrade_ok:
        reasons.append("downgrade_history_lost")

    raw_sigs = host_signatures if isinstance(host_signatures, dict) else {"windows_x64": "unsigned"}
    sig_states = {str(k): str(v).strip().lower() for k, v in raw_sigs.items()}
    unsigned_labeled = bool(sig_states) and all(bool(v) for v in sig_states.values())
    if not unsigned_labeled or any(v not in ("signed", "notarized") for v in sig_states.values()):
        reasons.append("unsigned_candidate")
    verified_hosts = (
        sum(1 for v in sig_states.values() if v in ("signed", "notarized"))
        if (engine_ok and upgrade_ok and downgrade_ok)
        else 0
    )
    return InstallProof(
        candidate_sha=str(candidate_sha),
        evidence_digest=str(evidence_digest),
        status="verified" if not reasons else "hold",
        verified_hosts=verified_hosts,
        tampered_rejected=tampered_rejected,
        upgrade_ok=upgrade_ok,
        downgrade_ok=downgrade_ok,
        unsigned_labeled=unsigned_labeled,
        signature_states=sig_states,
        hold_reasons=tuple(reasons),
    )


if __name__ == "__main__":
    main()

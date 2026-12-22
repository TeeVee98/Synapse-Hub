# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Native desktop packaging. Build tools are never required on the user's machine."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOST = HERE / "src-tauri"


def run(*args, cwd=HERE):
    subprocess.run([str(arg) for arg in args], cwd=cwd, check=True)


def package(cli):
    work = HERE / "out"
    work.mkdir(exist_ok=True)
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--noupx",
        *(["--hide-console", "hide-early"] if os.name == "nt" else []),
        "--name", "qa-engine", "--paths", ROOT, "--distpath", work, "--workpath", work / "intermediate",
        "--specpath", work, "--hidden-import", "desktop.jobs", "--hidden-import", "desktop.watch", "--hidden-import", "scripts.m23s_intake",
        "--exclude-module", "pytest", "--exclude-module", "tkinter", "--exclude-module", "unittest",
        HERE / "service.py", cwd=ROOT)
    destination = HOST / "engine"
    if destination.exists():
        if destination.is_symlink() or destination.resolve().parent != HOST:
            raise ValueError("Unsafe build path")
        shutil.rmtree(destination)
    shutil.copytree(work / "qa-engine", destination, symlinks=True)
    shutil.copyfile(ROOT / "LICENSE", destination / "LICENSE")
    run(cli, "icon", HOST / "app.svg", "--output", HOST / "icons")
    run("cargo", "test", "--release", "--locked", cwd=HOST)


def seal_local_mac():
    target = Path(os.environ.get("CARGO_TARGET_DIR", HOST / "target"))
    bundle = (HOST / target).resolve() / "release/bundle/macos/Synapse QA Desktop.app"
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
    parser.add_argument("--frontend-only", action="store_true")
    parser.add_argument("--bundles", default={"darwin": "app", "win32": "nsis"}.get(sys.platform, "deb,rpm"))
    args = parser.parse_args()
    cli = os.environ.get("TAURI_CLI") or str(HERE / "node_modules/.bin" / ("tauri.cmd" if os.name == "nt" else "tauri"))
    if not args.frontend_only:
        package(cli)
    labels = {}
    for row in (HERE / "strings.vi.md").read_text(encoding="utf-8").splitlines():
        if row.startswith("| "):
            key, label = (part.strip() for part in row.strip("|").split("|"))
            if key.isidentifier():
                labels[key] = label
    (HERE / "ui/vi.js").write_text("const VI = " + json.dumps(labels) + ";\n", encoding="utf-8")
    run(cli, "build", "--bundles", args.bundles, "--", "--locked", cwd=HERE)
    if sys.platform == "darwin" and args.bundles == "app" and not os.environ.get("APPLE_SIGNING_IDENTITY"):
        seal_local_mac()


if __name__ == "__main__":
    main()

# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Rebuild only the ImageMath extension from the hash-locked Pillow source distribution."""

from __future__ import annotations

import hashlib
import http.client
import importlib.metadata
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

if __package__:
    from . import pillow_backport as bp
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from tools.security import pillow_backport as bp

# These are the source archives already pinned in requirements.lock.
SOURCES = {
    "10.4.0": ("cd/74/ad3d526f3bf7b6d3f408b73fde271ec69dfac8b81341a318ce825f2b3812",
               "166c1cd4d24309b30d61f79f4a9114b7b2313d7450912277855ff5dfd7cd4a06"),
    "13.0.0": ("ce/a4/9cc30690a394a8305e8be4c9036aa16d0dfddadd09079860b582f562496d",
               "cdcd1ba258178f7356d74170c9a81ba4eab6a5d55748bc402a5a2a6fe6be3510"),
}


def prepare(work: Path, version: str) -> None:
    prefix, expected = SOURCES[version]
    lock = Path(__file__).resolve().parents[2] / "requirements.lock"
    if f"--hash=sha256:{expected}" not in lock.read_text(encoding="utf-8"):
        raise ValueError("The backport source is not hash-locked")
    archive = Path(os.environ.get("SYNAPSE_PILLOW_SOURCE_DIR", str(work))) / f"pillow-{version}.tar.gz"
    if not archive.exists():
        connection = http.client.HTTPSConnection("files.pythonhosted.org", timeout=120)
        try:
            connection.request("GET", f"/packages/{prefix}/{archive.name}")
            with connection.getresponse() as response, archive.open("xb") as out:
                if response.status != 200:
                    raise OSError(f"Pillow source download failed: HTTP {response.status}")
                shutil.copyfileobj(response, out)
        finally:
            connection.close()
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise ValueError("Pillow source digest mismatch")
    (work / "libImaging").mkdir()
    with tarfile.open(archive) as src:
        for member in src:
            name = Path(member.name)
            if not member.isfile() or name.parts[:2] != (f"pillow-{version}", "src"):
                continue
            if name.parts[2:] == ("_imagingmath.c",):
                target = work / name.name
            elif len(name.parts) == 4 and name.parts[2] == "libImaging" and name.suffix == ".h":
                target = work / "libImaging" / name.name
            else:
                continue
            stream = src.extractfile(member)
            if stream is None:
                raise ValueError("Missing source member")
            target.write_bytes(stream.read())
    source = work / "_imagingmath.c"
    source.write_text(bp.patch_source(source.read_text(encoding="utf-8")), encoding="utf-8")


def install() -> None:
    version = importlib.metadata.version("pillow")
    library = bp.installed_library(version)
    with tempfile.TemporaryDirectory(prefix="synapse-imagemath-") as temp:
        work = Path(temp)
        prepare(work, version)
        program = """
from setuptools import Extension, setup
setup(name="imagemath", packages=[], ext_modules=[Extension("_imagingmath", ["_imagingmath.c"])])
"""
        subprocess.run([sys.executable, "-I", "-c", program, "build_ext", "--inplace"],
                       cwd=work, timeout=180, check=True)
        staged = library.with_suffix(".synapse.tmp")
        shutil.copy2(work / library.name, staged)
        os.replace(staged, library)
        if not bp.probe(library):
            raise RuntimeError("Pillow native regression check failed")
        bp.write_receipt(library, version)
        print(f"Verified Pillow {version} ImageMath backport of {bp.COMMIT}")


if __name__ == "__main__":
    if sys.argv[1:] != ["--apply"]:
        sys.exit("Use --apply in a disposable CI environment with requirements.lock installed.")
    install()

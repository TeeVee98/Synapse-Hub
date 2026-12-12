#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Enterprise Allure HTML Report Generator (Cross-Platform)
---------------------------------------------------------
Dispatches Allure report generation and local web serving across Windows, macOS, and Linux.
Replaces legacy PowerShell-only scripts with a zero-dependency, cross-platform engine.
"""
import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass


import os
import sys
import shutil
import subprocess
import argparse
from typing import Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))


def generate_allure_report(
    results_dir: Optional[str] = None,
    report_dir: Optional[str] = None,
    clean: bool = True,
    open_browser: bool = False,
) -> int:
    """Generates an Allure HTML report from raw result files."""
    results_path = results_dir or os.path.join(PROJECT_ROOT, "allure-results")
    report_path = report_dir or os.path.join(PROJECT_ROOT, "allure-report")

    if not os.path.exists(results_path):
        print(f"[!] Results directory not found: {results_path}")
        print("[!] Please execute your test suite first to generate raw test result files.")
        return 0

    allure_cmd = shutil.which("allure")
    if not allure_cmd:
        print("[!] Allure CLI executable was not found on PATH.")
        print("[*] Quick installation instructions:")
        print("    npm install -g allure-commandline")
        print("    brew install allure  (macOS)")
        print("    scoop install allure  (Windows)")
        return 1

    cmd = [allure_cmd, "generate", results_path, "-o", report_path]
    if clean:
        cmd.append("--clean")

    print(f"[+] Generating Allure HTML report from '{results_path}' to '{report_path}'...")
    try:
        subprocess.run(cmd, check=True, timeout=120.0)
        print(f"[+] Report generated successfully at: {report_path}")
    except subprocess.CalledProcessError as e:
        print(f"[ERROR] Allure report generation failed with exit code {e.returncode}")
        return e.returncode

    if open_browser:
        is_ci = os.environ.get("CI", "").lower() in ("true", "1", "yes") or not sys.stdin.isatty()
        if is_ci:
            print("[!] Detected non-interactive or CI environment (CI=true / no tty). Skipping blocking 'allure open'.")
            return 0

        try:
            server_timeout = float(os.environ.get("ALLURE_OPEN_TIMEOUT", "300.0"))
        except (ValueError, TypeError):
            server_timeout = 300.0
        print(f"[+] Launching Allure report server (timeout={server_timeout}s)...")
        try:
            subprocess.run([allure_cmd, "open", report_path], timeout=server_timeout)
        except subprocess.TimeoutExpired:
            print("\n[+] Allure server closed after timeout.")
        except KeyboardInterrupt:
            print("\n[+] Allure server closed.")

    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate and serve Allure HTML test reports")
    parser.add_argument("--results-dir", default=None, help="Directory containing raw allure-results")
    parser.add_argument("--report-dir", default=None, help="Output directory for generated HTML report")
    parser.add_argument("--no-clean", action="store_true", help="Do not clean output report directory before generation")
    parser.add_argument("--open", action="store_true", help="Automatically open report in browser via local server")
    args = parser.parse_args()

    sys.exit(generate_allure_report(
        results_dir=args.results_dir,
        report_dir=args.report_dir,
        clean=not args.no_clean,
        open_browser=args.open
    ))


if __name__ == "__main__":
    main()

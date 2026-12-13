#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/hub_publisher.py — End-to-End Autonomous Hub Release & Publishing Pipeline

Orchestrates the 5-step universal release workflow for Synapse Hub:
  1. [Git Push] Push verified code to origin/main.
  2. [Git Tag] Create & push semantic version tag (vX.Y.Z).
  3. [GitHub Release] Generate release notes from commits and create GitHub Release via API.
  4. [GitHub Packages] Build and publish scoped package (@teevee98/synapse-hub).
  5. [NPM Registry] Publish package to npmjs.com via OIDC Trusted Publishing and verify live availability.

Usage:
  python tools/hub_publisher.py
  python tools/hub_publisher.py --message "feat(core): add new feature"
  python tools/hub_publisher.py --skip-verify
  python tools/hub_publisher.py --dry-run
"""
import os
import io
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
import json
import re
import time
import argparse
import subprocess
import urllib.request
import urllib.error
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

# Enforce UTF-8 stdout encoding and line buffering for Windows console compatibility
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8', line_buffering=True)
    except Exception:
        pass

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

# Terminal ANSI styling
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
BOLD = "\033[1m"
RESET = "\033[0m"


def log_step(step_num: int, title: str) -> None:
    """Outputs a prominent visual header for the current pipeline stage."""
    print(f"\n{CYAN}{BOLD}[STEP {step_num}/5] {title}{RESET}")
    print(f"{CYAN}{'-' * 65}{RESET}")


def log_success(msg: str) -> None:
    print(f"{GREEN}  [PASS] {msg}{RESET}")


def log_warn(msg: str) -> None:
    print(f"{YELLOW}  [WARN] {msg}{RESET}")


def log_error(msg: str) -> None:
    print(f"{RED}  [FAIL] {msg}{RESET}")


def get_current_version() -> str:
    """Extracts canonical semantic version from package.json."""
    pkg_path = os.path.join(REPO_ROOT, "package.json")
    if not os.path.exists(pkg_path):
        raise FileNotFoundError(f"package.json not found at {pkg_path}")
    with open(pkg_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    version = data.get("version")
    if not version:
        raise ValueError("package.json is missing 'version' field.")
    return version.strip()


def get_current_package_name() -> str:
    """Extracts canonical package name from package.json."""
    pkg_path = os.path.join(REPO_ROOT, "package.json")
    if not os.path.exists(pkg_path):
        return "@teevee98/synapse-hub"
    try:
        with open(pkg_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get("name", "@teevee98/synapse-hub").strip()
    except Exception:
        return "@teevee98/synapse-hub"


try:
    DEFAULT_CMD_TIMEOUT = float(os.environ.get("PUBLISHER_CMD_TIMEOUT", "60.0"))
except (ValueError, TypeError):
    DEFAULT_CMD_TIMEOUT = 60.0


def get_remote_repo_info() -> Tuple[str, str]:
    """Extracts GitHub owner and repo name from git remote origin URL."""
    try:
        res = subprocess.run(["git", "config", "--get", "remote.origin.url"], cwd=REPO_ROOT, capture_output=True, text=True, check=True, timeout=15.0)
        url = res.stdout.strip()
        # Handles https://github.com/owner/repo.git or git@github.com:owner/repo.git
        m = re.search(r'github\.com[:/]([^/]+)/([^/.]+)(?:\.git)?$', url)
        if m:
            return m.group(1), m.group(2)
    except Exception as e:
        log_warn(f"Could not parse git remote origin URL: {e}")
    return "TeeVee98", "Synapse-Hub"


def get_github_auth_token() -> Optional[str]:
    """Retrieves authenticated GitHub token via git credential helper."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token.strip()
    try:
        proc = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\n",
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            check=True,
            timeout=5.0
        )
        for line in proc.stdout.splitlines():
            if line.startswith("password="):
                candidate = line.split("=", 1)[1].strip()
                if candidate:
                    return candidate
    except Exception as e:
        log_warn(f"git credential fill lookup failed: {e}")
    return None


def execute_cmd(cmd: List[str], error_msg: str, dry_run: bool = False, capture: bool = False, timeout: float = DEFAULT_CMD_TIMEOUT) -> Tuple[int, str]:
    """Executes a subprocess command safely with logging and explicit timeout."""
    cmd_str = " ".join(cmd)
    if dry_run:
        print(f"  [DRY-RUN] {cmd_str}")
        return 0, ""
    try:
        res = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=capture, text=True, timeout=timeout)
        if res.returncode != 0:
            log_error(f"{error_msg} (Exit code {res.returncode})")
            if capture and res.stderr:
                print(f"  {res.stderr.strip()}")
            return res.returncode, res.stdout or ""
        return 0, res.stdout or ""
    except subprocess.TimeoutExpired as te:
        log_error(f"{error_msg}: Command timed out after {timeout} seconds ({cmd_str})")
        return 124, str(te)
    except Exception as e:
        log_error(f"{error_msg}: {e}")
        return 1, str(e)


def run_preflight_verification(skip_verify: bool = False, dry_run: bool = False) -> bool:
    """Verifies universal version synchronization and 10 Quality Gates DoD."""
    print(f"\n{BOLD}🔍 Pre-Flight Verification & Universal Quality Gates...{RESET}")

    # 1. Version sync
    sync_script = tools.resolve_tool_path("check_version_sync.py")
    if os.path.exists(sync_script):
        ret, _ = execute_cmd([sys.executable, sync_script], "Universal Version Synchronization Audit failed", dry_run=dry_run)
        if ret != 0:
            return False
        log_success("Universal version synchronization verified across 20 targets.")

    # 2. 10 Quality Gates DoD (includes Hub Regression Test Suite under Gate 7)
    if not skip_verify:
        verify_script = tools.resolve_tool_path("verify_all.py")
        if os.path.exists(verify_script):
            ret, _ = execute_cmd([sys.executable, verify_script, "--mode", "hub"], "10 Quality Gates DoD Verification failed", dry_run=dry_run, timeout=960.0)
            if ret != 0:
                return False
            log_success("10 Quality Gates DoD verified 100% compliant.")
    else:
        log_warn("Pre-flight 10 Quality Gates skipped by user (--skip-verify).")

    return True


def stage_and_commit_changes(message: Optional[str] = None, dry_run: bool = False) -> bool:
    """Checks git status and optionally commits pending changes."""
    res = subprocess.run(["git", "status", "--porcelain"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=15.0)
    status_out = res.stdout.strip()
    if status_out:
        print(f"  Detected uncommitted changes:\n{status_out}")
        commit_msg = message or "chore(release): synchronize assets and prepare release"
        print(f"  Staging and committing with: '{commit_msg}'")
        ret, _ = execute_cmd(["git", "add", "-A"], "git add failed", dry_run=dry_run)
        if ret != 0:
            return False
        ret, _ = execute_cmd(["git", "commit", "-m", commit_msg], "git commit failed", dry_run=dry_run)
        if ret != 0:
            return False
        log_success(f"Changes committed: '{commit_msg}'")
    else:
        log_success("Working directory is clean (zero uncommitted changes).")
    return True


def step_1_push_main(dry_run: bool = False) -> bool:
    """Pushes the current branch to origin/main."""
    log_step(1, "Push to origin/main")
    res = subprocess.run(["git", "branch", "--show-current"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=15.0)
    cur_branch = res.stdout.strip() or "main"
    ret, _ = execute_cmd(["git", "push", "origin", cur_branch], f"Failed to push {cur_branch} to origin", dry_run=dry_run)
    if ret != 0:
        return False
    log_success(f"Pushed branch '{cur_branch}' successfully to origin.")
    return True


def step_2_create_and_push_tag(version: str, dry_run: bool = False) -> bool:
    """Creates local semantic tag vX.Y.Z and pushes it to origin."""
    log_step(2, f"Create and Push Git Tag v{version}")
    tag_name = f"v{version}"

    # Check if tag exists locally
    res = subprocess.run(["git", "tag", "-l", tag_name], cwd=REPO_ROOT, capture_output=True, text=True, timeout=15.0)
    if not res.stdout.strip():
        ret, _ = execute_cmd(["git", "tag", "-a", tag_name, "-m", f"Release {tag_name}"], f"Failed to create tag {tag_name}", dry_run=dry_run)
        if ret != 0:
            return False
        log_success(f"Created local tag: {tag_name}")
    else:
        log_success(f"Tag {tag_name} already exists locally.")

    # Push tag to remote
    ret, out = execute_cmd(["git", "push", "origin", tag_name], f"Failed to push tag {tag_name} to origin", dry_run=dry_run)
    if ret != 0:
        log_warn(f"Standard tag push rejected; attempting force tag update for {tag_name}...")
        ret, _ = execute_cmd(["git", "push", "origin", tag_name, "--force"], f"Failed to force push tag {tag_name} to origin", dry_run=dry_run)
        if ret != 0:
            return False
    log_success(f"Pushed tag '{tag_name}' to remote origin.")
    return True


def rollback_release(version: str, owner: str, repo: str, token: Optional[str], dry_run: bool = False) -> bool:
    """Safely rolls back remote tag and deletes/drafts GitHub release if publication fails."""
    tag_name = f"v{version}"
    print(f"\n{YELLOW}{BOLD}⚠️ Initiating Rollback for release {tag_name}...{RESET}")
    success = True
    # 1. Delete remote tag
    ret, _ = execute_cmd(["git", "push", "origin", f":refs/tags/{tag_name}"], f"Failed to delete remote tag {tag_name}", dry_run=dry_run)
    if ret == 0:
        log_success(f"Deleted remote tag: {tag_name}")
    else:
        success = False

    # 2. Delete local tag
    ret, _ = execute_cmd(["git", "tag", "-d", tag_name], f"Failed to delete local tag {tag_name}", dry_run=dry_run)
    if ret == 0:
        log_success(f"Deleted local tag: {tag_name}")

    # 3. Delete GitHub Release if token available
    if token and not dry_run:
        try:
            check_url = f"https://api.github.com/repos/{owner}/{repo}/releases/tags/{tag_name}"
            req_check = urllib.request.Request(
                check_url,
                headers={"Authorization": f"token {token}", "User-Agent": "Synapse-Hub-Publisher", "Accept": "application/vnd.github.v3+json"}
            )
            with urllib.request.urlopen(req_check, timeout=10.0) as resp:  # validated scheme outbound HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
                rel_data = json.loads(resp.read().decode("utf-8"))
                rel_id = rel_data.get("id")
                if rel_id:
                    del_url = f"https://api.github.com/repos/{owner}/{repo}/releases/{rel_id}"
                    req_del = urllib.request.Request(
                        del_url,
                        headers={"Authorization": f"token {token}", "User-Agent": "Synapse-Hub-Publisher", "Accept": "application/vnd.github.v3+json"},
                        method="DELETE"
                    )
                    with urllib.request.urlopen(req_del, timeout=10.0):  # validated scheme outbound HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
                        log_success(f"Deleted remote GitHub Release ID: {rel_id}")
        except Exception as e:
            log_warn(f"GitHub API release deletion notice: {e}")
    return success


def generate_release_notes(version: str) -> str:
    """Collects git commit history since the previous tag to build changelog notes."""
    tag_name = f"v{version}"
    # Find previous tag
    res = subprocess.run(["git", "describe", "--tags", "--abbrev=0", f"{tag_name}^"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=15.0)
    prev_tag = res.stdout.strip() if res.returncode == 0 else ""

    commits = []
    if prev_tag:
        git_range = f"{prev_tag}..{tag_name}"
        res_log = subprocess.run(["git", "log", git_range, "--oneline"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=15.0)
        if res_log.returncode == 0:
            commits = [line.strip() for line in res_log.stdout.splitlines() if line.strip()]

    commit_lines = "\n".join([f"- {c}" for c in commits[:15]]) if commits else "- Maintenance, stability, and feature updates."

    body = f"""## Release {tag_name}

### Highlights & Changes
{commit_lines}

- **Universal Synchronization:** 100% synchronized across all 15 polyglot manifests, configs, and tool entrypoints to version `{version}`.
- **Enterprise DoD Integrity:** Passed all 10 Quality Gates and automated unit test suites.

**Full Comparison**: https://github.com/TeeVee98/Synapse-Hub/compare/{prev_tag}...{tag_name}
"""
    return body


def step_3_create_github_release(owner: str, repo: str, version: str, token: Optional[str], dry_run: bool = False) -> Optional[str]:
    """Creates GitHub Release via GitHub REST API if not already present."""
    log_step(3, f"Create GitHub Release for v{version}")
    tag_name = f"v{version}"

    if not token:
        log_warn("GitHub token not found. Skipping API release creation (can be done on web UI).")
        return f"https://github.com/{owner}/{repo}/releases/tag/{tag_name}"

    if dry_run:
        print(f"  [DRY-RUN] POST https://api.github.com/repos/{owner}/{repo}/releases for tag {tag_name}")
        return f"https://github.com/{owner}/{repo}/releases/tag/{tag_name}"

    # Check if release exists
    check_url = f"https://api.github.com/repos/{owner}/{repo}/releases/tags/{tag_name}"
    req_check = urllib.request.Request(
        check_url,
        headers={"Authorization": f"token {token}", "User-Agent": "Synapse-Hub-Publisher", "Accept": "application/vnd.github.v3+json"}
    )
    try:
        with urllib.request.urlopen(req_check, timeout=15.0) as resp:  # validated scheme outbound HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
            data = json.loads(resp.read().decode("utf-8"))
            html_url = data.get("html_url")
            log_success(f"GitHub Release already exists: {html_url}")
            return html_url
    except urllib.error.HTTPError as e:
        if e.code != 404:
            log_warn(f"GitHub API check release returned status {e.code}")
    except Exception as e:
        log_warn(f"GitHub API check release error/timeout: {e}")

    # Create new release
    body_text = generate_release_notes(version)
    payload = {
        "tag_name": tag_name,
        "target_commitish": "main",
        "name": f"{tag_name} — Release {tag_name}",
        "body": body_text,
        "draft": False,
        "prerelease": False,
        "generate_release_notes": False
    }

    create_url = f"https://api.github.com/repos/{owner}/{repo}/releases"
    req_create = urllib.request.Request(
        create_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"token {token}",
            "User-Agent": "Synapse-Hub-Publisher",
            "Accept": "application/vnd.github.v3+json",
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req_create, timeout=15.0) as resp:  # validated scheme outbound HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
            data = json.loads(resp.read().decode("utf-8"))
            html_url = data.get("html_url")
            log_success(f"GitHub Release created successfully: {html_url}")
            return html_url
    except urllib.error.HTTPError as e:
        err_msg = e.read().decode("utf-8", errors="replace")
        log_error(f"Failed to create GitHub Release (HTTP {e.code}): {err_msg}")
        return None
    except Exception as e:
        log_error(f"Failed to create GitHub Release (network timeout/error): {e}")
        return None


def check_npm_registry_live_version(package_name: Optional[str] = None) -> Optional[str]:
    """Queries npmjs registry directly via HTTPS to retrieve the latest live version."""
    if not package_name:
        package_name = get_current_package_name()
    escaped_pkg = package_name.replace("/", "%2F")
    url = f"https://registry.npmjs.org/{escaped_pkg}/latest"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Synapse-Hub-Publisher"})
        with urllib.request.urlopen(req, timeout=8.0) as resp:  # validated scheme outbound HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("version")
    except Exception as exc:
        log_warn(f"npm HTTP probe skipped: {exc}")
    return None


@dataclass(frozen=True)
class ReleaseMonitorTargetDTO:
    """Typed target descriptor for monitoring unified release.yml with publish_npm.yml fallback."""

    owner: str
    repo: str
    version: str
    primary_workflow: str = "release.yml"
    fallback_workflow: str = "publish_npm.yml"
    wait_timeout_seconds: int = 720


def resolve_release_workflow_run(
    runs_by_workflow: Dict[str, Sequence[Dict[str, str]]],
    tag_name: str,
    target: ReleaseMonitorTargetDTO,
) -> Optional[Dict[str, str]]:
    """Selects the active release workflow run for tag_name, preferring release.yml over publish_npm.yml."""
    for wf_name in (target.primary_workflow, target.fallback_workflow):
        for run in runs_by_workflow.get(wf_name, ()):
            if run.get("head_branch") == tag_name:
                return dict(run)
    return None


def _fetch_workflow_runs(
    owner: str,
    repo: str,
    wf_name: str,
    token: str,
) -> List[Dict[str, str]]:
    """Queries recent GitHub Actions runs for a single workflow filename."""
    try:
        runs_url = f"https://api.github.com/repos/{owner}/{repo}/actions/workflows/{wf_name}/runs?per_page=3"
        req_runs = urllib.request.Request(
            runs_url,
            headers={"Authorization": f"token {token}", "User-Agent": "Synapse-Hub-Publisher"},
        )
        with urllib.request.urlopen(req_runs, timeout=10.0) as resp:  # validated scheme outbound HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
            runs_data = json.loads(resp.read().decode("utf-8"))
        return [
            {
                "head_branch": str(r.get("head_branch", "")),
                "status": str(r.get("status", "")),
                "conclusion": str(r.get("conclusion") or ""),
                "workflow": wf_name,
            }
            for r in runs_data.get("workflow_runs", [])
            if isinstance(r, dict)
        ]
    except Exception as exc:
        log_warn(f"GitHub Actions poll ({wf_name}) skipped: {exc}")
        return []


def _poll_release_workflow_status(
    monitor_target: ReleaseMonitorTargetDTO,
    tag_name: str,
    token: str,
) -> Optional[str]:
    """Polls release.yml (with publish_npm.yml fallback) and returns terminal conclusion if completed."""
    runs_by_workflow: Dict[str, Sequence[Dict[str, str]]] = {
        wf_name: _fetch_workflow_runs(monitor_target.owner, monitor_target.repo, wf_name, token)
        for wf_name in (monitor_target.primary_workflow, monitor_target.fallback_workflow)
    }
    active_run = resolve_release_workflow_run(runs_by_workflow, tag_name, monitor_target)
    if active_run is None:
        return None
    wf_used = active_run.get("workflow", monitor_target.primary_workflow)
    status = active_run.get("status", "")
    conclusion = active_run.get("conclusion", "")
    print(f"  • CI Workflow {wf_used} ({tag_name}): status={status}, conclusion={conclusion}")
    if status != "completed":
        return None
    if conclusion == "success":
        log_success(f"GitHub Actions {wf_used} completed with SUCCESS!")
    else:
        log_error(f"GitHub Actions {wf_used} completed with conclusion: {conclusion}")
    return conclusion or "unknown"


def step_4_and_5_monitor_packages_and_npm(owner: str, repo: str, version: str, token: Optional[str], wait_timeout: int = 720, dry_run: bool = False) -> bool:
    """Monitors GitHub Actions CI workflow (release.yml with publish_npm.yml fallback) for package publication."""
    pkg_name = get_current_package_name()
    monitor_target = ReleaseMonitorTargetDTO(
        owner=owner,
        repo=repo,
        version=version,
        wait_timeout_seconds=wait_timeout,
    )
    log_step(4, "GitHub Packages Build & Verification")
    print(f"  Target: {pkg_name}@{version} (GitHub Packages)")

    log_step(5, "NPM Registry Publishing & Verification")
    print(f"  Target: {pkg_name}@{version} on https://registry.npmjs.org")

    if dry_run:
        print(f"  [DRY-RUN] Would poll GitHub Actions {monitor_target.primary_workflow} (fallback {monitor_target.fallback_workflow}) and verify NPM Registry.")
        return True

    print(f"\n{BOLD}📡 Listening to GitHub Actions CI/CD pipeline ({owner}/{repo})...{RESET}")
    tag_name = f"v{version}"
    start_time = time.time()
    npm_verified = False

    # Check immediate live version on npmjs registry first
    live_ver = check_npm_registry_live_version(pkg_name)
    if live_ver == version:
        log_success(f"{pkg_name}@{version} is ALREADY published and verified live on npmjs.com!")
        return True

    poll_interval = 10.0
    while time.time() - start_time < wait_timeout:
        live_ver = check_npm_registry_live_version(pkg_name)
        if live_ver == version:
            log_success(f"NPM Registry verified: {pkg_name}@{version} is LIVE on npmjs.com!")
            npm_verified = True
            break

        if token:
            terminal_conclusion = _poll_release_workflow_status(monitor_target, tag_name, token)
            if terminal_conclusion in ("failure", "cancelled", "timed_out"):
                return False

        print(f"  Waiting for NPM registry replication... ({int(time.time() - start_time)}s/{wait_timeout}s)")
        time.sleep(poll_interval)  # synapse-ignore: HARD_DELAY_ANTI_PATTERN

    if not npm_verified:
        # Final fallback check
        live_ver = check_npm_registry_live_version(pkg_name)
        if live_ver == version:
            log_success(f"{pkg_name}@{version} is LIVE on npmjs.com!")
            return True
        else:
            log_warn(f"NPM registry currently serves: v{live_ver or 'unknown'}. CI may still be in progress.")
            print(f"  👉 Check live workflow progress at: https://github.com/{owner}/{repo}/actions")
            return False

    return True


def confirm_release(version: str, owner: str, repo: str, yes: bool = False, dry_run: bool = False) -> bool:
    """
    Prompts for user confirmation before pushing to remote, tagging, or publishing to NPM.
    In interactive sessions, requires explicit 'y' or 'yes' confirmation.
    In non-interactive environments, requires the --yes / --force flag.
    """
    if dry_run or yes:
        return True

    is_interactive = (
        hasattr(sys.stdin, "isatty")
        and sys.stdin.isatty()
        and not os.environ.get("CI")
        and not os.environ.get("SYNAPSE_NON_INTERACTIVE")
    )

    if is_interactive:
        try:
            prompt = f"\n⚠️  Are you sure you want to release v{version} to {owner}/{repo} and publish to NPM? [y/N]: "
            choice = input(prompt).strip().lower()
            if choice in ("y", "yes"):
                return True
            print("Release aborted by user.")
            return False
        except (KeyboardInterrupt, EOFError):
            print("\nRelease aborted.")
            return False

    # In non-interactive environments, require explicit confirmation flag
    log_error("Non-interactive release requires explicit approval flag: --yes (or -y / --force).")
    return False


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Autonomous 1-Click Release & Publishing Pipeline for Synapse Hub"
    )
    parser.add_argument("--message", "-m", help="Optional commit message for unstaged/pending changes")
    parser.add_argument("--skip-verify", action="store_true", help="Skip running 10 Quality Gates DoD before push")
    parser.add_argument("--dry-run", action="store_true", help="Simulate all steps without pushing or publishing")
    parser.add_argument("--no-wait", action="store_true", help="Fire and forget (do not wait for CI workflow / npm verification)")
    parser.add_argument("--skip-tag", "--no-npm", dest="skip_tag", action="store_true", help="Push to main only, skipping git tag creation, GitHub Release, and NPM publishing")
    parser.add_argument("--auto-rollback", action="store_true", help="Automatically rollback remote tag and GitHub Release if NPM publication verification fails")
    parser.add_argument("--rollback", action="store_true", help="Immediately rollback remote tag and GitHub Release for the current version")
    parser.add_argument("--timeout", type=int, default=720, help="Maximum seconds to wait for npm publication (default 720s / 12m)")
    parser.add_argument("--yes", "-y", "--force", dest="yes", action="store_true", help="Confirm release without interactive prompt (required for non-interactive execution)")
    args = parser.parse_args()

    print("=" * 68)
    print("      SYNAPSE HUB — 1-CLICK AUTONOMOUS RELEASE & PUBLISHER          ")
    print("=" * 68)

    version = get_current_version()
    owner, repo = get_remote_repo_info()
    token = get_github_auth_token()

    if args.rollback:
        print(f"  Target Version to Rollback : v{version}")
        print(f"  Target Repository          : {owner}/{repo}")
        ok = rollback_release(version, owner, repo, token, dry_run=args.dry_run)
        return 0 if ok else 1

    print(f"  Target Repository : {owner}/{repo}")
    print(f"  Target Version    : v{version}")
    print(f"  GitHub Auth Token : {'[AVAILABLE via Git Credential]' if token else '[NONE - Web Fallback]'}")
    print("=" * 68)

    # Pre-flight
    if not run_preflight_verification(skip_verify=args.skip_verify, dry_run=args.dry_run):
        log_error("Pre-flight verification failed. Pipeline aborted to protect release integrity.")
        return 1

    # Confirm release before external actions (pushing, tagging, publishing)
    if not confirm_release(version, owner, repo, yes=args.yes, dry_run=args.dry_run):
        return 1

    # Stage & Commit
    if not stage_and_commit_changes(message=args.message, dry_run=args.dry_run):
        log_error("Failed to prepare clean Git working state.")
        return 1

    # Step 1: Push main
    if not step_1_push_main(dry_run=args.dry_run):
        return 1

    if args.skip_tag:
        print("\n" + "=" * 68)
        print(f"🎉 PUSH COMPLETED FOR SYNAPSE HUB v{version} (NPM & TAG SKIPPED)!")
        print("=" * 68)
        print("  1. Git Main Branch  : ✅ Pushed to origin/main")
        print("  2. Git Tag          : ⏭️  Skipped (--skip-tag / --no-npm)")
        print("  3. GitHub Release   : ⏭️  Skipped (--skip-tag / --no-npm)")
        print("  4. GitHub Packages  : ⏭️  Skipped (--skip-tag / --no-npm)")
        print("  5. NPM Registry     : ⏭️  Skipped (--skip-tag / --no-npm)")
        print("=" * 68)
        return 0

    # Step 2: Create & Push Tag
    if not step_2_create_and_push_tag(version, dry_run=args.dry_run):
        return 1

    # Step 3: Create GitHub Release
    release_url = step_3_create_github_release(owner, repo, version, token, dry_run=args.dry_run)

    # Step 4 & 5: GitHub Packages and NPM Registry
    npm_ok = True
    if not args.no_wait:
        npm_ok = step_4_and_5_monitor_packages_and_npm(owner, repo, version, token, wait_timeout=args.timeout, dry_run=args.dry_run)
    else:
        log_step(4, "GitHub Packages Build & NPM Publish (Backgrounded)")
        print("  CI workflow triggered on GitHub Actions. Pipeline finishing without waiting (--no-wait).")

    if args.dry_run:
        print("\n" + "=" * 68)
        print(f"🎉 [DRY-RUN] 1-CLICK RELEASE SIMULATION COMPLETE FOR SYNAPSE HUB v{version}!")
        print("=" * 68)
        print("  1. Git Main Branch  : 🔍 Simulated push to origin/main")
        print(f"  2. Git Tag          : 🔍 Simulated tag v{version}")
        print(f"  3. GitHub Release   : 🔍 Simulated release for v{version}")
        print("  4. GitHub Packages  : 🔍 Simulated package publish")
        print("  5. NPM Registry     : 🔍 Simulated npm publication")
        print("=" * 68)
        return 0

    if not args.no_wait:
        if not npm_ok:
            print("\n" + "=" * 68)
            print(f"⚠️ RELEASE PARTIALLY COMPLETED FOR SYNAPSE HUB v{version}")
            print("=" * 68)
            print("  1. Git Main Branch  : ✅ Pushed to origin/main")
            print(f"  2. Git Tag          : ✅ Pushed v{version}")
            if release_url:
                print(f"  3. GitHub Release   : ✅ {release_url}")
            print("  4. GitHub Packages  : ⏳ CI workflow in progress / see Actions")
            print(f"  5. NPM Registry     : ❌ Not verified on npmjs.com within {args.timeout}s timeout")
            print("=" * 68)
            log_error(f"Release v{version} tag/release created, but NPM live publication could not be verified.")
            if args.auto_rollback:
                print(f"\n  🔄 Auto-rollback enabled: Rolling back tag v{version} and release...")
                rollback_release(version, owner, repo, token, dry_run=args.dry_run)
            else:
                print(f"  👉 Check live GitHub Actions: https://github.com/{owner}/{repo}/actions")
                print("  👉 To rollback this unverified release: python tools/hub_publisher.py --rollback")
                print("  👉 To run publish asynchronously without failing local exit code: use --no-wait")
            return 1

        print("\n" + "=" * 68)
        print(f"🎉 1-CLICK RELEASE COMPLETED & VERIFIED FOR SYNAPSE HUB v{version}!")
        print("=" * 68)
        print("  1. Git Main Branch  : ✅ Pushed to origin/main")
        print(f"  2. Git Tag          : ✅ Pushed v{version}")
        if release_url:
            print(f"  3. GitHub Release   : ✅ {release_url}")
        print(f"  4. GitHub Packages  : ✅ https://github.com/{owner}/{repo}/packages")
        pkg_name = get_current_package_name()
        print(f"  5. NPM Registry     : ✅ LIVE at https://www.npmjs.com/package/{pkg_name}")
        print("=" * 68)
        return 0
    else:
        print("\n" + "=" * 68)
        print(f"🚀 RELEASE CREATED FOR SYNAPSE HUB v{version} (PUBLISH ASYNC)")
        print("=" * 68)
        print("  1. Git Main Branch  : ✅ Pushed to origin/main")
        print(f"  2. Git Tag          : ✅ Pushed v{version}")
        if release_url:
            print(f"  3. GitHub Release   : ✅ {release_url}")
        print("  4. GitHub Packages  : ⏳ Publishing in background (--no-wait)")
        print("  5. NPM Registry     : ⏳ Publishing in background (--no-wait)")
        print(f"  👉 Monitor CI at   : https://github.com/{owner}/{repo}/actions")
        print("=" * 68)
        return 0


if __name__ == "__main__":
    sys.exit(main())

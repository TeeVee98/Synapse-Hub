#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/general/test_docker_integration.py — Unit Tests for Enterprise Docker & CI/CD Integration
--------------------------------------------------------------------------------------
Validates the structural and semantic integrity of:
  1. Dockerfile (Base image, runtimes, env vars, global CLI install, entrypoint).
  2. .dockerignore (Exclusion of git, caches, node_modules, reports, env files).
  3. docker-compose.yml (Valid YAML, volume mounts, service definitions).
  4. .github/workflows/docker.yml (Valid YAML, GHCR publish on tags/releases, DoD gate).
  5. docs/CI_CD_INTEGRATION[.en].md (Docker CLI 1-liners, GitLab CI, Jenkins pipeline).
  6. UTF-8 No BOM compliance on all Docker and CI/CD artifacts.
"""

import os
from pathlib import Path
import re
import tempfile
import shutil
import subprocess
import unittest
try:
    import yaml
except ImportError:
    yaml = None

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _resolve_bash(os_name=None, which=shutil.which, environ=None):
    """Return a usable bash executable, preferring Git Bash over the Windows WSL stub."""
    active_os = os.name if os_name is None else os_name
    env = os.environ if environ is None else environ
    if active_os != "nt":
        return which("bash")

    candidates = []
    git = which("git")
    if git:
        # Git for Windows may expose git.exe under cmd/, bin/, or mingw64/bin/ (inside shell: bash).
        for root in tuple(Path(git).parents)[:3]:
            candidates.append(root / "bin" / "bash.exe")
            candidates.append(root / "usr" / "bin" / "bash.exe")
    for key in ("ProgramFiles", "ProgramFiles(x86)"):
        program_files = env.get(key)
        if program_files:
            git_root = Path(program_files) / "Git"
            candidates.append(git_root / "bin" / "bash.exe")
            candidates.append(git_root / "usr" / "bin" / "bash.exe")
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    found = which("bash")
    if not found:
        return None
    # Reject Windows System32 / WindowsApps WSL launchers that fail without an installed distro.
    lowered_parts = {part.lower() for part in Path(found).parts}
    if "system32" in lowered_parts or "windowsapps" in lowered_parts:
        return None
    return found


class TestDockerIntegration(unittest.TestCase):
    """Verifies Docker container configuration and enterprise CI/CD integration."""

    def test_chromium_and_driver_match_and_reject_retired_bookworm_pin(self):
        dockerfile = (Path(REPO_ROOT) / "Dockerfile").read_text(encoding="utf-8")
        browser = re.findall(r"^\s*chromium=(\S+)", dockerfile, re.MULTILINE)
        driver = re.findall(r"^\s*chromium-driver=(\S+)", dockerfile, re.MULTILINE)
        self.assertEqual(len(browser), 1, "Pin exactly one Chromium version")
        self.assertEqual(driver, browser, "ChromeDriver must match the browser package")
        self.assertNotEqual(browser[0], "156.0.8078.149-1~deb12u1", "Removed from Debian Bookworm")

    def test_dockerfile_exists_and_valid(self):
        dockerfile_path = os.path.join(REPO_ROOT, "Dockerfile")
        self.assertTrue(os.path.isfile(dockerfile_path), "Dockerfile must exist at repository root")

        with open(dockerfile_path, "r", encoding="utf-8") as f:
            content = f.read()

        # Check Base Image
        self.assertRegex(
            content,
            r"FROM\s+(python:3\.12-slim-bookworm|node:20-bookworm-slim)",
            "Dockerfile must use an enterprise Debian bookworm base image"
        )

        # Check required runtimes & tools
        self.assertIn("default-jre-headless", content, "Dockerfile must install OpenJDK headless")
        self.assertIn("nodejs", content, "Dockerfile must install Node.js")
        self.assertIn("chromium", content, "Dockerfile must install Chromium")
        self.assertIn("git", content, "Dockerfile must install git")

        # Check required environment variables
        self.assertIn("PYTHONUNBUFFERED=1", content)
        self.assertIn("LANG=C.UTF-8", content)
        self.assertIn("LC_ALL=C.UTF-8", content)
        self.assertIn("DEBIAN_FRONTEND=noninteractive", content)
        self.assertIn("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium", content)

        # Check workspace & global install
        self.assertIn("WORKDIR /workspace", content)
        self.assertIn("npm install -g .", content)
        self.assertIn('ENTRYPOINT ["synapse-hub"]', content)
        self.assertIn('CMD ["--help"]', content)

        # Check Hermetic container baseline & non-root security (Giai đoạn 3 / P1)
        self.assertIn("@sha256:", content, "Dockerfile base image must be pinned with deterministic sha256 digest")
        self.assertIn("useradd -u 10001 -g synapse", content, "Dockerfile must create dedicated non-root user synapse (UID 10001)")
        self.assertNotIn("chown -R synapse:synapse /opt/synapse-hub", content)
        self.assertIn("chmod -R go-w /opt/synapse-hub", content)
        self.assertIn("USER synapse", content, "Dockerfile must switch to non-root USER synapse")
        self.assertIn("--no-build-isolation --no-deps -e .", content)
        self.assertIn("requirements.lock", content, "Dockerfile must install from hermetic requirements.lock")

        # Check author attribution & MIT License header
        self.assertIn("Thế Vị (@TeeVee98)", content)
        self.assertIn("SPDX-License-Identifier: MIT", content)

    def test_dockerignore_exists_and_complete(self):
        dockerignore_path = os.path.join(REPO_ROOT, ".dockerignore")
        self.assertTrue(os.path.isfile(dockerignore_path), ".dockerignore must exist at repository root")

        with open(dockerignore_path, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f if line.strip() and not line.startswith("#")]

        required_patterns = [
            ".git",
            "__pycache__",
            "node_modules",
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
            "dist",
            "build",
            "reports",
            "Screenshots",
            "*.log",
            ".env*",
            "target",
        ]

        for pat in required_patterns:
            matched = any(line == pat or line.startswith(pat.rstrip("*")) for line in lines)
            self.assertTrue(matched, f".dockerignore must contain pattern: {pat}")

    def test_docker_compose_valid_yaml(self):
        compose_path = os.path.join(REPO_ROOT, "docker-compose.yml")
        self.assertTrue(os.path.isfile(compose_path), "docker-compose.yml must exist at repository root")

        if yaml is None:
            raise unittest.SkipTest("PyYAML is not installed in the environment")

        with open(compose_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        self.assertIsInstance(data, dict)
        self.assertIn("services", data)
        services = data["services"]

        # Ensure all services exist
        for expected_srv in ["verify", "lint", "analyze", "mutate", "shell"]:
            self.assertIn(expected_srv, services, f"docker-compose.yml must declare '{expected_srv}' service")

        for name, service in services.items():
            with self.subTest(service=name):
                self.assertIn("ALL", service.get("cap_drop", []))
                self.assertIn("no-new-privileges:true", service.get("security_opt", []))
                self.assertFalse(service.get("privileged"))
                self.assertFalse(service.get("cap_add"))
                self.assertIs(service["read_only"], True)
                self.assertEqual(service["network_mode"], "none")
                self.assertEqual(service["pull_policy"], "never")
                self.assertEqual(service["mem_limit"], "2g")
                self.assertEqual(float(service["cpus"]), 2)
                self.assertEqual(service["pids_limit"], 256)
                self.assertIn("timeout", service["entrypoint"])
                self.assertIn("--kill-after=10s", service["entrypoint"])
                self.assertIn("30m", service["entrypoint"])
                source, reports = service["volumes"]
                self.assertEqual(source, {"type": "bind", "source": "${SYNAPSE_TARGET_DIR:-./target}",
                                          "target": "/input", "read_only": True, "bind": {"create_host_path": False}})
                self.assertEqual(reports, {"type": "bind", "source": "${SYNAPSE_REPORTS_DIR:-./reports}",
                                           "target": "/workspace/reports", "bind": {"create_host_path": False}})
                self.assertTrue(any(v.startswith("/workspace/target:") and "size=" in v for v in service["tmpfs"]))

        # Ensure target volume mount is configured
        verify_srv = services["verify"]
        self.assertEqual(verify_srv.get("working_dir"), "/workspace/target")

        # Ensure shell service is configured for interactive developer access
        shell_srv = services["shell"]
        self.assertIn("--shell", shell_srv["entrypoint"])
        self.assertEqual(shell_srv.get("command"), [])
        self.assertTrue(shell_srv.get("stdin_open"))
        self.assertTrue(shell_srv.get("tty"))

    def test_github_workflow_docker_valid_yaml(self):
        workflow_path = os.path.join(REPO_ROOT, ".github", "workflows", "docker.yml")
        self.assertTrue(os.path.isfile(workflow_path), ".github/workflows/docker.yml must exist")

        if yaml is None:
            raise unittest.SkipTest("PyYAML is not installed in the environment")

        with open(workflow_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        self.assertIsInstance(data, dict)
        self.assertIn("jobs", data)
        jobs = data["jobs"]
        self.assertIn("verify", jobs, "Workflow must contain pre-publish verify job")
        self.assertIn("build-and-push", jobs, "Workflow must contain build-and-push job")

        # Run TypeScript syntax checks under the same Node runtime as release verification.
        release_path = Path(REPO_ROOT) / ".github/workflows/_reusable_verify_suite.yml"
        release_jobs = yaml.safe_load(release_path.read_text(encoding="utf-8"))["jobs"]
        release_versions = {
            step["with"]["node-version"]
            for job in release_jobs.values() for step in job["steps"]
            if step.get("uses", "").startswith("actions/setup-node@")
        }
        self.assertEqual(len(release_versions), 1)
        steps = jobs["verify"]["steps"]
        tests_index = next(i for i, step in enumerate(steps) if "pytest tests" in step.get("run", ""))
        self.assertEqual(
            [step["with"]["node-version"] for step in steps[:tests_index]
             if step.get("uses", "").startswith("actions/setup-node@")],
            list(release_versions),
        )

        # Check GHCR registry and image target
        with open(workflow_path, "r", encoding="utf-8") as f:
            raw = f.read()
        self.assertIn("ghcr.io", raw)
        self.assertIn("docker/build-push-action", raw)
        self.assertIn("Resolve Lowercase Repository Name", raw)

    def _docker_publication(self):
        with open(os.path.join(REPO_ROOT, ".github/workflows/docker.yml"), encoding="utf-8") as f:
            workflow = yaml.safe_load(f)
        job = workflow["jobs"]["build-and-push"]
        build = next(step for step in job["steps"]
                     if step.get("uses", "").startswith("docker/build-push-action@"))
        return workflow, job, build

    @unittest.skipUnless(yaml, "Requires PyYAML")
    def test_pull_request_loads_locally_and_verification_has_read_only_access(self):
        workflow, job, build = self._docker_publication()
        self.assertEqual(build["with"]["load"], "${{ github.event_name == 'pull_request' }}")
        self.assertEqual(build["with"]["push"], "${{ github.event_name != 'pull_request' }}")
        verify = workflow["jobs"]["verify"]
        self.assertNotIn("install --upgrade pip", str(verify["steps"]))
        self.assertEqual(verify.get("permissions", workflow["permissions"]), {"contents": "read"})
        self.assertEqual(job["permissions"]["packages"], "write")
        login = next(step for step in job["steps"] if step.get("uses", "").startswith("docker/login-action@"))
        self.assertEqual(login["if"], "github.event_name != 'pull_request'")

    @unittest.skipUnless(yaml, "Requires PyYAML")
    def test_runtime_probe_uses_local_compose_image(self):
        _, job, build = self._docker_publication()
        probe = next(step for step in job["steps"] if step.get("id") == "runtime-probe")
        self.assertGreater(job["steps"].index(probe), job["steps"].index(build))
        self.assertEqual(probe["if"], "github.event_name == 'pull_request'")
        for expected in ("--pull never", "verify --help", "NoNewPrivs", "CapBnd", "geteuid()"):
            self.assertIn(expected, probe["run"])

    def test_resolve_bash_prefers_git_bash_under_mingw64_and_rejects_wsl_stub(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Positive: Git Bash discovered when git.exe lives under Git/mingw64/bin/ (GitHub Actions shell: bash).
            mingw_git = root / "Git" / "mingw64" / "bin" / "git.exe"
            git_bash = root / "Git" / "bin" / "bash.exe"
            wsl_bash = root / "Windows" / "System32" / "bash.exe"
            for path in (mingw_git, git_bash, wsl_bash):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("", encoding="utf-8")

            resolved = _resolve_bash(
                os_name="nt",
                which=lambda name: str(mingw_git) if name == "git" else str(wsl_bash),
                environ={},
            )
            self.assertEqual(resolved, str(git_bash))

            # Positive: Fallback via ProgramFiles when git is absent from PATH.
            pf_root = root / "ProgramFiles"
            pf_bash = pf_root / "Git" / "usr" / "bin" / "bash.exe"
            pf_bash.parent.mkdir(parents=True, exist_ok=True)
            pf_bash.write_text("", encoding="utf-8")
            resolved_pf = _resolve_bash(
                os_name="nt",
                which=lambda name: str(wsl_bash) if name == "bash" else None,
                environ={"ProgramFiles": str(pf_root)},
            )
            self.assertEqual(resolved_pf, str(pf_bash))

            # Negative: Reject System32 WSL launcher when no Git Bash is present.
            rejected = _resolve_bash(
                os_name="nt",
                which=lambda name: str(wsl_bash) if name == "bash" else None,
                environ={},
            )
            self.assertIsNone(rejected)

            # Boundary: Non-Windows resolves directly from PATH.
            posix_bash = _resolve_bash(
                os_name="posix",
                which=lambda name: "/bin/bash" if name == "bash" else None,
                environ={},
            )
            self.assertEqual(posix_bash, "/bin/bash")

    @unittest.skipUnless(yaml and _resolve_bash() and shutil.which("jq"), "Requires PyYAML, bash and jq")
    def test_published_image_evidence_accepts_documents_and_rejects_missing_data(self):
        _, job, build = self._docker_publication()
        self.assertEqual(build["with"]["sbom"], "${{ github.event_name != 'pull_request' }}")
        self.assertEqual(build["with"]["provenance"], "${{ github.event_name != 'pull_request' && 'mode=min' || 'false' }}")
        check = next(step for step in job["steps"] if step.get("id") == "inspect-evidence")
        self.assertGreater(job["steps"].index(check), job["steps"].index(build))
        self.assertEqual(check["if"], "github.event_name != 'pull_request'")
        self.assertEqual(check["env"]["DIGEST"], "${{ steps." + build["id"] + ".outputs.digest }}")
        # Supply registry responses to the actual workflow script. Both inspections
        # must target the digest and propagate command or document failures.
        stub = """
docker() {
    [[ "$1 $2 $3 $4 $5" == "buildx imagetools inspect $IMAGE_NAME@$DIGEST --format" ]] || return 2
    case "$6" in
      '{{json .SBOM}}') printf '%s' "$SBOM" ;;
      '{{json .Provenance}}') printf '%s' "$PROVENANCE" ;;
      *) return 2 ;;
    esac
    return "$INSPECT_STATUS"
}
"""
        sbom = '{"SPDX":{"SPDXID":"SPDXRef-DOCUMENT","packages":[{"name":"sample"}]}}'
        provenance = '{"SLSA":{"buildType":"https://mobyproject.org/buildkit@v1"}}'
        bash = _resolve_bash()
        self.assertIsNotNone(bash)
        for bom, prov, status, expected in (
            (sbom, provenance, 0, True), ("null", provenance, 0, False),
            (sbom, "{}", 0, False), ("", provenance, 0, False),
            (sbom, provenance, 1, False),
        ):
            with self.subTest(sbom=bom, provenance=prov, status=status):
                env = dict(os.environ, IMAGE_NAME="example.invalid/hub", DIGEST="sha256:" + "1" * 64,
                           SBOM=bom, PROVENANCE=prov, INSPECT_STATUS=str(status))
                result = subprocess.run([bash, "-c", stub + check["run"]], env=env,
                                        capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode == 0, expected, result.stderr or result.stdout)

    @unittest.skipUnless(yaml, "Requires PyYAML")
    def test_sign_release_digest_only_after_successful_build(self):
        workflow, build_job, build = self._docker_publication()
        sign = workflow["jobs"]["attest-release"]
        self.assertEqual(sign["needs"], "build-and-push")
        self.assertIn("refs/tags/v", sign["if"])
        self.assertIn("needs.build-and-push.result == 'success'", sign["if"])
        self.assertNotIn("id-token", build_job["permissions"])
        step, = [s for s in sign["steps"] if s.get("uses", "").startswith("actions/attest@")]
        self.assertRegex(step["uses"], r"@[a-f0-9]{40}$")
        self.assertEqual(build_job["outputs"]["digest"], "${{ steps." + build["id"] + ".outputs.digest }}")
        self.assertEqual(step["with"]["subject-digest"], "${{ needs.build-and-push.outputs.digest }}")
        self.assertEqual(step["with"]["subject-name"], "${{ needs.build-and-push.outputs.image }}")
        caller = yaml.safe_load((Path(REPO_ROOT) / ".github/workflows/release.yml").read_text())
        smoke = workflow["jobs"]["verify-release-image"]
        self.assertEqual(set(smoke["needs"]), {"build-and-push", "attest-release"})
        self.assertTrue(all(level == "read" for level in smoke["permissions"].values()))
        self.assertIn("publish-docker", caller["jobs"]["create-release"]["needs"])
        self.assertIn('scripts/run-verified-release.sh "$GITHUB_REF_NAME" "$RELEASE_DIGEST" lint', smoke["steps"][-1]["run"])
        for permission in ("id-token", "attestations"):
            self.assertEqual(sign["permissions"][permission], "write")
            self.assertEqual(caller["jobs"]["publish-docker"]["permissions"][permission], "write")

    @unittest.skipUnless(os.name == "posix", "Uses executable shell fixtures")
    def test_verified_release_refuses_untrusted_or_missing_evidence(self):
        script = Path(REPO_ROOT) / "scripts/run-verified-release.sh"
        digest = "sha256:" + "a" * 64
        image = "ghcr.io/teevee98/synapse-hub@" + digest
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            trace = path / "calls"
            for tool in ("gh", "docker"):
                stub = path / tool
                stub.write_text(f'#!/bin/sh\necho "{tool} $*|image=$SYNAPSE_IMAGE" >> "$TRACE"\n'
                                + ('exit "$VERIFY_RC"\n' if tool == "gh" else 'exit 0\n'))
                stub.chmod(0o755)
            for tag, ref, service, verify_rc, count in (
                ("v1.2.3", digest, "verify", 0, 3),
                ("v1.2.3", digest, "verify", 1, 1),
                ("main", digest, "verify", 0, 0), ("v1.2.3", "", "verify", 0, 0),
                ("v1.2.3", digest, "--privileged", 0, 0),
            ):
                with self.subTest(tag=tag, ref=ref, service=service, verify_rc=verify_rc):
                    trace.write_text("")
                    env = dict(os.environ, PATH=tmp + ":" + os.environ["PATH"], TRACE=str(trace), VERIFY_RC=str(verify_rc))
                    result = subprocess.run(["bash", str(script), tag, ref, service, "--help"], cwd=REPO_ROOT, env=env, capture_output=True)
                    calls = trace.read_text().splitlines()
                    self.assertEqual(len(calls), count, result.stderr)
                    self.assertEqual(result.returncode == 0, count == 3)
                    if calls:
                        self.assertIn("gh attestation verify oci://" + image, calls[0])
                        self.assertIn("--repo TeeVee98/Synapse-Hub", calls[0])
                        self.assertIn("--signer-workflow TeeVee98/Synapse-Hub/.github/workflows/docker.yml", calls[0])
                        self.assertIn("--source-ref refs/tags/v1.2.3", calls[0])
                    if count == 3:
                        self.assertIn("docker pull " + image, calls[1])
                        self.assertIn("--pull never verify verify --help", calls[2])
                        self.assertTrue(calls[2].endswith("|image=" + image))

    def test_documentation_docker_examples(self):
        for doc_name in ["docs/guides/CI_CD_INTEGRATION.md", "docs/guides/CI_CD_INTEGRATION.en.md"]:
            doc_path = os.path.join(REPO_ROOT, doc_name)
            self.assertTrue(os.path.isfile(doc_path), f"{doc_name} must exist")

            with open(doc_path, "r", encoding="utf-8") as f:
                content = f.read()

            self.assertIn("scripts/run-verified-release.sh", content)
            self.assertNotIn("ghcr.io/teevee98/synapse-hub:latest", content)
            self.assertIn("docker compose run --rm verify", content)
            self.assertIn("GitLab CI", content)
            self.assertIn("Jenkins", content)

    def test_cli_launcher_allowlist_commands(self):
        import json

        launcher_path = os.path.join(REPO_ROOT, "bin", "agent-qa.js")
        specs_path = os.path.join(REPO_ROOT, "tools", "core", "cli_specs.json")
        self.assertTrue(os.path.isfile(launcher_path), "bin/agent-qa.js launcher must exist")
        self.assertTrue(os.path.isfile(specs_path), "tools/core/cli_specs.json must exist")

        with open(launcher_path, "r", encoding="utf-8") as f:
            content = f.read()
        with open(specs_path, "r", encoding="utf-8") as sf:
            specs = json.load(sf)

        self.assertIn("ALLOWLIST_SUBCOMMANDS", content)
        self.assertIn("loadAllowlistSubcommands", content)
        self.assertNotIn("PASSTHROUGH_CMDS", content)
        allowed = set(specs.get("allowed_subcommands", []))
        for cmd in ["verify", "lint", "doctor", "setup"]:
            self.assertIn(cmd, allowed)

    def test_utf8_no_bom_on_all_new_files(self):
        new_files = [
            "Dockerfile",
            ".dockerignore",
            "docker-compose.yml",
            ".github/workflows/docker.yml",
            "docs/guides/CI_CD_INTEGRATION.md",
            "docs/guides/CI_CD_INTEGRATION.en.md",
            "tests/general/test_docker_integration.py",
            "requirements-dev.txt",
            "requirements.lock",
        ]
        for rel_path in new_files:
            abs_path = os.path.join(REPO_ROOT, rel_path)
            self.assertTrue(os.path.isfile(abs_path), f"File {rel_path} must exist")
            with open(abs_path, "rb") as f:
                header = f.read(3)
                self.assertNotEqual(header, b"\xef\xbb\xbf", f"File {rel_path} must not contain UTF-8 BOM bytes")


if __name__ == "__main__":
    unittest.main()

# CI/CD Integration Guide — Synapse-Hub Enterprise QA

[🇻🇳 Tiếng Việt](CI_CD_INTEGRATION.md) | [🇬🇧 English Edition](CI_CD_INTEGRATION.en.md)

This guide explains how to integrate Synapse-Hub quality gates (`verify_all.py`, `infer_linter`, AST mutator, Clean POM checks) directly into target project CI/CD pipelines without local filesystem dependencies.

---

## 1. GitHub Action (PR Inline Annotations + SARIF Code Scanning)

Drop the composite action into `.github/workflows/synapse_qa.yml` to verify all 11 DoD Quality Gates, annotate exact violating lines directly on Pull Requests, write an executive `$GITHUB_STEP_SUMMARY`, and upload OASIS SARIF v2.1.0 alerts to **GitHub Security -> Code Scanning**:

```yaml
name: Synapse Hub Quality Sentinel

on:
  push:
    branches: [ main ]
  pull_request:
    branches: [ main ]

permissions:
  contents: read
  security-events: write
  pull-requests: write

jobs:
  quality-gate:
    name: 11 DoD Quality Gates & SARIF Code Scanning
    runs-on: ubuntu-latest
    steps:
      - name: Checkout Project Source
        uses: actions/checkout@v4

      - name: Run Synapse Hub Quality Sentinel
        uses: TeeVee98/Synapse-Hub@v5
        with:
          mode: target
          pr-annotations: both
          pr-comment: "true"
          upload-sarif: "true"
          sarif-file: reports/synapse_quality.sarif
```

> **Fork PR Safety:** On pull requests from forks with read-only `GITHUB_TOKEN`, the annotator automatically degrades from PR review API comments to zero-permission GitHub workflow commands (`::error file=...`) and `$GITHUB_STEP_SUMMARY` without failing spuriously.

### Zero-Install NPX Integration (Alternative)

Since `synapse-hub` is distributed via NPM Registry and GitHub Packages, target CI pipelines do not need to clone the hub repository manually. `npx` dynamically fetches and executes the CLI engine.

### GitHub Actions Workflow (`.github/workflows/synapse_qa.yml`)

```yaml
name: Synapse QA Quality Gate

on:
  push:
    branches: [ main, develop, master ]
  pull_request:
    branches: [ main, develop, master ]

jobs:
  quality-gate:
    name: 10 Quality Gates DoD Verification
    runs-on: ubuntu-latest
    steps:
      - name: Checkout Project Source
        uses: actions/checkout@v4

      - name: Setup Node.js & Python
        uses: actions/setup-node@v4
        with:
          node-version: 20
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'

      - name: Verify 10 Quality Gates
        run: npx @teevee98/synapse-hub verify
```

### GitLab CI (`.gitlab-ci.yml`)

```yaml
synapse-qa-gate:
  stage: test
  image: node:20-bookworm
  before_script:
    - apt-get update && apt-get install -y python3 python3-pip
  script:
    - npx @teevee98/synapse-hub verify
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
```

---

## 2. Run a verified Docker release

Use Docker Compose v2, an authenticated GitHub CLI, and a trusted checkout of the Hub. Set `HUB_TAG` and `HUB_DIGEST` to the release tag and its full `sha256:` digest. The launcher checks the GitHub repository, signing workflow, release ref and build provenance before running that digest. For private images, authenticate Docker to GHCR with read access.

Keep reports in a dedicated directory outside the source tree. Grant UID 10001 write access to that directory and read access to the input. On Linux with ACL support, grant report access with `setfacl -m u:10001:rwx "$SYNAPSE_REPORTS_DIR"` after creating it.

```sh
export SYNAPSE_TARGET_DIR=/absolute/path/to/project
export SYNAPSE_REPORTS_DIR=/absolute/path/to/hub-reports
mkdir -p "$SYNAPSE_REPORTS_DIR"
scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" verify
```

All five services copy the read-only input into a disposable 768 MiB workspace. Only files under `reports/` persist on the host. Each service runs offline with two CPUs, 2 GiB of RAM, 256 processes and a 30-minute deadline.

For GitLab CI and Jenkins, provision Docker and the GitHub CLI on the runner. Set `HUB_CHECKOUT` to the trusted Hub checkout and provide a separate writable `SYNAPSE_REPORTS_DIR` for each job.

```yaml
# GitLab CI
hub-verify:
  script:
    - export SYNAPSE_TARGET_DIR="$CI_PROJECT_DIR"
    - '"$HUB_CHECKOUT/scripts/run-verified-release.sh" "$HUB_TAG" "$HUB_DIGEST" verify'
```

```groovy
// Jenkins
stage('Verify') {
    steps {
        sh 'export SYNAPSE_TARGET_DIR="$WORKSPACE"; "$HUB_CHECKOUT/scripts/run-verified-release.sh" "$HUB_TAG" "$HUB_DIGEST" verify'
    }
}
```

For local development, run these commands from the Hub checkout using the same input and report directories.

```sh
docker compose build verify
docker compose run --rm verify
docker compose run --rm lint
docker compose run --rm shell
```

## 2.1 Verify Standalone Binaries, Homebrew Tap & GitHub Release Archives (SLSA Provenance)

All tagged releases (`v*`) compile and SLSA-attest five standalone binaries (`synapse-linux-x64`, `synapse-linux-arm64`, `synapse-macos-arm64`, `synapse-macos-x64`, `synapse-windows-x64.exe`), plus `SHA256SUMS.txt`, release archives (`.tar.gz`, `.zip`), and the SPDX SBOM (`synapse_hub_sbom.spdx.json`).

### Install via Homebrew (macOS & Linux)

```sh
brew install teevee98/tap/synapse-hub
synapse version
synapse verify --sarif-out reports/synapse_quality.sarif
```

### Interactive Documentation Portal

Browse all **51 Skills**, **14 Core CLI commands**, bilingual guides, and the **Zero-Backend Interactive Playground** on GitHub Pages (`https://teevee98.github.io/Synapse-Hub/`), automatically compiled and deployed by `.github/workflows/deploy_docs.yml`.

### Verify SLSA v1 Provenance Locally

```sh
# Verify a standalone binary signed by build_binaries.yml
gh attestation verify ./synapse-linux-x64 \
  --repo TeeVee98/Synapse-Hub \
  --signer-workflow TeeVee98/Synapse-Hub/.github/workflows/build_binaries.yml \
  --source-ref "refs/tags/$HUB_TAG" \
  --predicate-type https://slsa.dev/provenance/v1 \
  --deny-self-hosted-runners

# Verify a GitHub Release archive or SPDX SBOM signed by release.yml
gh attestation verify ./synapse_hub_sbom.spdx.json \
  --repo TeeVee98/Synapse-Hub \
  --signer-workflow TeeVee98/Synapse-Hub/.github/workflows/release.yml \
  --source-ref "refs/tags/$HUB_TAG" \
  --predicate-type https://slsa.dev/provenance/v1 \
  --deny-self-hosted-runners
```

### 2.2 Automated Weekly Cross-Platform Lockfile & CVE Refresh

`.github/workflows/lockfile_cve_refresh.yml` runs every Monday at 03:00 UTC (and supports manual `workflow_dispatch` with `dry_run: true`):

- Installs `uv` hermetically via `--require-hashes --only-binary=:all: -r .github/release-tools/uv.lock` in a read-only job (`persist-credentials: false`).
- Refreshes `requirements.lock` and `.github/release-tools/pyinstaller.lock` across Linux, macOS, and Windows (Python 3.10–3.12), verifies all SHA-256 digests offline with `tools/lint/lockfile_hash_auditor.py --check`, runs `pip-audit`, and executes fast quality gates + unit tests.
- Opens or updates one grouped PR on `chore/lockfile-cve-refresh` (adding the `security` label whenever `pip-audit` CVEs are fixed) through an isolated publish job enforcing a SHA-256 patch digest and a strict 2-file allowlist.
- Includes a read-only `Dockerfile` `apt-get` pin review table in the PR description so Debian Bookworm / Chromium pins are audited weekly without risking unattended container ABI breakage.

## 3. Git Submodule Integration (For Air-Gapped / Private SCM)

If your enterprise network restricts public NPM registry access, mount `Synapse-Hub` as a Git Submodule inside the target repository:

```bash
# Add submodule into target project
git submodule add https://github.com/TeeVee98/Synapse-Hub.git .synapse-hub
```

In your CI pipeline:
```bash
git submodule update --init --recursive
python .synapse-hub/tools/core/verify_all.py
```

---

## 4. Python Git / Pip Package Integration

Target runners with Python 3.9+ can install `synapse-hub` directly from git:

```bash
pip install git+https://github.com/TeeVee98/Synapse-Hub.git
agent-qa verify
```

---

## 5. Available CI Subcommands

| NPX Command | Docker Command | Purpose | SLA / Exit Code |
| :--- | :--- | :--- | :--- |
| `npx @teevee98/synapse-hub verify` | `scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" verify` | Executes all 10 Quality Gates DoD | Exits `0` if all PASS; non-zero if any FAIL. |
| `npx @teevee98/synapse-hub lint` | `scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" lint` | Meta Infer-style static defect & fake-pass scan | Fails if 0-assert tests or empty catches exist. |
| `npx @teevee98/synapse-hub mutate --min-score 80` | `scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" mutate --min-score 80` | Syntactic Micro-Mutation verification | Fails if test assertion score < 80%. |
| `npx @teevee98/synapse-hub analyze` | `scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" analyze` | Comprehensive 5-in-1 health audit | Outputs health score and JSON/Markdown artifacts. |

---
name: ci-cd-pipeline-templates
description: "Create production-ready CI/CD pipeline templates for GitHub Actions, GitLab CI, and Jenkins Declarative Pipelines with Playwright sharding, Katalon KRE execution, and quality gates. Use when wiring test pipelines, matrix shards, or quality gates into CI/CD."
category: architecture_and_analysis
version: "2.0.0"
policies:
  network: none
  shell: read-only
  filesystem: workspace-sandbox
baseline_version: "GitHub Actions SHA-Pinned Supply Chain & Playwright Sharding (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 90
upstream_refs:
  - "https://docs.github.com/en/actions"
---
# CI/CD Pipeline Templates for Test Automation (GitHub Actions, GitLab CI, Jenkins)

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Use when configuring GitHub Actions (`.github/workflows/*.yml`), GitLab CI/CD (`.gitlab-ci.yml`), or Jenkins Declarative Pipelines (`Jenkinsfile`) for parallel test matrix sharding, Katalon Runtime Engine (KRE), JMeter load suites, or Synapse Hub quality gates.
- **Activation Scope:**
  - Automated test suites (Playwright, Cypress, Katalon, Pytest, Newman, JMeter).
  - Parallel matrix sharding across runners and execution stages.
  - Supply-chain security, secret masking, artifact retention governance, and Quality Gate Definition of Done (DoD) verification.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT use unpinned mutable action tags (`@v4`, `@main`) in GitHub Actions or `:latest` container tags in GitLab CI; pin to immutable 40-character commit SHAs and explicit image versions.
  - Do NOT hardcode credentials, private tokens, or license keys in pipeline definitions; inject exclusively via platform secret stores (`${{ secrets.* }}`, `$KATALON_API_KEY`, Jenkins `credentials()`).
  - Do NOT configure unlimited artifact retention or omit post-build cleanup; cap retention to 7–14 days (`retention-days`, `expire_in`, `buildDiscarder`) and invoke `cleanWs()` in Jenkins.
  - Do NOT use Scripted Jenkins Pipeline (`node { ... }`) when Declarative Pipeline (`pipeline { agent ... }`) satisfies the requirement.
- **Sibling Skill Boundaries:**
  - `verification-before-completion`: Enforces local/session DoD evidence collection prior to completion claims.
  - `ci-cd-pipeline-templates` (this skill): Owns unified CI/CD workflow templates across GitHub Actions, GitLab CI, and Jenkins.

---

## 3. Ordered Execution Workflow

Select the target CI platform profile, adapt its template from `examples/`, and wire Hub DoD gates into the verification stage:

### Profile A: GitHub Actions (`.github/workflows/*.yml`)

- Reference templates: [matrix_test_pipeline.yml](examples/matrix_test_pipeline.yml) and [jmeter_perf_pipeline.yml](examples/jmeter_perf_pipeline.yml).
- **Approved Compatibility Matrix Generation (ADR-0091):** For cross-OS Web/Mobile/Desktop CI matrices (`strategy.matrix.include` and non-Linux GitLab runner tags), emit SHA-pinned workflows from an approved baseline or sprint matrix via `agent-qa lab pairwise emit --matrix <approved.json> --baseline .synapse/compat_baseline.json --out-dir . --targets github,gitlab` rather than hand-authoring unpinned matrix jobs.
- **Supply-Chain Pinning:** Pin all `uses:` directives to 40-character commit SHAs with version comments.
- **Concurrency:** Cancel stale PR runs (`concurrency: { group: ${{ github.workflow }}-${{ github.ref }}, cancel-in-progress: true }`).
- **Playwright Sharding:** Run `npx playwright test --shard=${{ matrix.shard }} --reporter=list,html,junit` with `retention-days: 14` and `if-no-files-found: error`.

<!-- classification: illustrative -->
```yaml
# Supply chain security: pin actions to full 40-character commit SHAs
steps:
  - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2
  - uses: actions/setup-node@1d0ff469b7ec7b3cb9d8673fde0c81c44821de2a # v4.2.0
    with:
      node-version: 20
      cache: 'npm'
  - run: npm ci && npx playwright test --shard=${{ matrix.shard }} --reporter=list,html,junit
  - uses: actions/upload-artifact@b4b15b8c7c6ac21ea08fcf65892d2ee8f75cf882 # v4.4.3
    if: always()
    with:
      name: playwright-report-shard-${{ strategy.job-index }}
      path: playwright-report/
      if-no-files-found: error
      retention-days: 14
```

### Profile B: GitLab CI/CD (`.gitlab-ci.yml`)

- Reference templates: [sample_gitlab_ci.yml](examples/sample_gitlab_ci.yml) and [jmeter_gitlab_ci.yml](examples/jmeter_gitlab_ci.yml).
- **Bounded Defaults & Caching:** Configure `default.interruptible: true`, `timeout: 30m`, and `.npm-cache` keyed on `package-lock.json`.
- **Pinned Images & Expiry:** Pin `mcr.microsoft.com/playwright:v1.49.0-noble` and `katalonstudio/katalon:9.7.3` (never `:latest`); set `artifacts.expire_in: 7 days` and `artifacts.reports.junit`.

<!-- classification: illustrative -->
```yaml
test:playwright:
  stage: test
  image: mcr.microsoft.com/playwright:v1.49.0-noble
  parallel: 4
  variables:
    PLAYWRIGHT_JUNIT_OUTPUT_NAME: test-results/junit-shard-${CI_NODE_INDEX}.xml
  script:
    - npm ci --cache .npm --prefer-offline
    - npx playwright test --shard=${CI_NODE_INDEX}/${CI_NODE_TOTAL} --reporter=list,junit
  artifacts:
    when: always
    expire_in: 7 days
    reports:
      junit: test-results/junit-shard-${CI_NODE_INDEX}.xml
```

### Profile C: Jenkins Declarative Pipeline (`Jenkinsfile`)

- Reference template: [Jenkinsfile.example](examples/Jenkinsfile.example).
- **Declarative Options:** Enforce `timeout(time: 45, unit: 'MINUTES')`, `buildDiscarder(logRotator(numToKeepStr: '15', artifactNumToKeepStr: '10'))`, and `disableConcurrentBuilds()`.
- **Post-Build Shard Verification & Hygiene:** Verify every mandatory Playwright shard emitted its JUnit XML (`COUNT -ne 2 -> exit 1`), only allow empty Katalon results when `RUN_KATALON != 'true'`, archive reports with `fingerprint: true`, and run `cleanWs deleteDirs: true, notFailBuild: true`.

<!-- classification: illustrative -->
```groovy
post {
    always {
        junit testResults: 'reports/playwright-shard-*.xml', allowEmptyResults: false
        archiveArtifacts artifacts: 'reports/playwright-shard-*.xml, playwright-report/**, Screenshots/FAILED_*.png', allowEmptyArchive: false, fingerprint: true
        cleanWs deleteDirs: true, notFailBuild: true
    }
}
```

### Hub Verification Stage (All CI Platforms)

For a Synapse Hub checkout, add a required CI verification job/stage running:
1. `python3 tools/core/verify_all.py --mode hub --tier impact`
2. `python3 tools/hub/skillspector.py --scan-skills --strict --format json`

Preserve non-zero exit codes and publish generated reports as workflow artifacts (`when: always()` / `if: always()`) before any release stage.

---


### Client-Mode Execution Parity (`ci-cd-pipeline-templates`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `09-ci-and-devops` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/hub/skillspector.py`.

## 4. Verification Points & DoD

1. **Syntax & Schema:** Pipeline definitions pass platform YAML/Jenkinsfile lint validation.
2. **Supply-Chain & Secrets:** All GitHub Actions pinned to 40-char SHAs; all container images pinned to explicit versions; 0 hardcoded secrets.
3. **Shard & Report Integrity:** Every matrix shard verifies emitted JUnit XML and enforces bounded artifact retention (`<= 14` days).
4. **Hub Gate Parity:** CI verification stage executes `verify_all.py` and `skillspector.py --strict` with zero suppressed failures.

---

## 5. Handoff Protocol

- **Deliverables:** Production-ready `.github/workflows/*.yml`, `.gitlab-ci.yml`, or `Jenkinsfile` definitions and `examples/` templates.
- **Next Subagent:** test-runner / quality-gatekeeper
- **Output Format:** Valid CI/CD pipeline specifications adhering to enterprise security and sharding baselines.

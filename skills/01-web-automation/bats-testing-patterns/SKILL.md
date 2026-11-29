---
name: bats-testing-patterns
description: "Test bash/sh scripts, CLI tools, and CI/CD pipelines with Bats. Use when writing Bash automation tests with the BATS framework."
category: test_automation_and_execution
version: "2.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# Bats Testing Patterns (Bash Automated Testing System)

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Test bash/sh scripts, CLI tools, and CI/CD pipelines with Bats. Use when writing Bash automation tests with the BATS framework.
- **Activation Scope:** Domain workflows for `01-web-automation` involving `bats-testing-patterns`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT use BATS for deep browser UI testing; BATS is strictly for CLI, shell scripts, and system utilities.
- Do NOT rely on persistent local host environment state; all test fixtures must run in sandbox subshells.
- Do NOT suppress shell exit codes; assert on exact exit codes ($status) and command output ($output).
- **Sibling Skill Boundaries:**
  - katalon-cli-runner and playwright-webapp-testing handle web automation; bats-testing-patterns handles shell and CLI automation.

---

## 3. Ordered Execution Workflow

Comprehensive test engineering standard for validating shell scripts, CI/CD scripts (`.sh`), CLI wrappers, and DevOps automation using Bats-core.

---

### Core Principles

1. **Deterministic Exit Codes:** Every script assertion must explicitly assert `$status` (0 for success, non-zero for explicit failure vectors).
2. **Standard Output & Error Isolation:** Assert exact error strings in `${lines[@]}` or `$output`.
3. **Sandbox Filesystem:** Never mutate user home or production directories. Use `$BATS_TEST_TMPDIR` for all temporary files and fixtures.
4. **Mock External CLI Commands:** Intercept destructive CLI commands (`curl`, `docker`, `kubectl`, `git push`) by prepending a mock binary directory to `$PATH`.

---

### Standard Test Architecture & Setup

<!-- classification: illustrative -->
```bash
#!/usr/bin/env bats

setup() {
  # Load bats helper libraries if available
  load 'test_helper/bats-support/load' || true
  load 'test_helper/bats-assert/load' || true

  # Create an isolated sandbox directory per test
  TEST_DIR="$(mktemp -d "${BATS_TMPDIR}/bats_test.XXXXXX")"
  export TEST_DIR
  cd "$TEST_DIR"
}

teardown() {
  # Ensure clean sandbox teardown
  rm -rf "$TEST_DIR"
}
```

---

### Production Test Patterns

### Pattern A: Exit Code and Output Verification
<!-- classification: illustrative -->
```bash
@test "script fails gracefully when required parameter is missing" {
  run ./scripts/deploy.sh
  [ "$status" -eq 1 ]
  [[ "$output" =~ "ERROR: Missing --target environment" ]]
}

@test "script outputs version correctly on --version flag" {
  run ./scripts/deploy.sh --version
  [ "$status" -eq 0 ]
  [ "${lines[0]}" = "deploy.sh version 2.4.0" ]
}
```

### Pattern B: Mocking Destructive CLI Tools

Use the [implementation playbook](resources/implementation-playbook.md) when setting up isolated CLI fixtures. This example assumes the documented meaning of two retries is one initial call plus up to two retries.

<!-- classification: illustrative -->
```bash
install_curl_mock() {
  export MOCK_CALL_LOG="$TEST_DIR/curl-calls"
  local mock_dir="$TEST_DIR/bin"
  mkdir -p "$mock_dir"

  cat <<'EOF' > "$mock_dir/curl"
#!/bin/bash
echo call >> "$MOCK_CALL_LOG"
calls=$(wc -l < "$MOCK_CALL_LOG")
if [[ -n "${MOCK_SUCCEED_ON:-}" ]] && [[ "$calls" -eq "$MOCK_SUCCEED_ON" ]]; then
  printf '%s\n' '{"items":[]}'
  exit 0
fi
echo "HTTP/1.1 503 Service Unavailable" >&2
exit 22
EOF
  chmod +x "$mock_dir/curl"
  export PATH="$mock_dir:$PATH"
}

@test "sync stops after the configured retry budget" {
  install_curl_mock
  run ./scripts/sync_data.sh --retries 2
  [ "$status" -ne 0 ]
  [[ "$output" == *"Retry attempt 2 failed"* ]]
  [ "$(wc -l < "$MOCK_CALL_LOG")" -eq 3 ]
}

@test "sync recovers on the second call and stops retrying" {
  install_curl_mock
  export MOCK_SUCCEED_ON=2
  run ./scripts/sync_data.sh --retries 2
  [ "$status" -eq 0 ]
  [ "$(wc -l < "$MOCK_CALL_LOG")" -eq 2 ]
}
```

### Pattern C: File Creation & Mutation Verification (Target-Repo Illustrative Paths)
*(Note: `./scripts/*.sh` paths below illustrate example shell scripts in a target repository being tested with Bats, not internal Synapse Hub scripts.)*
<!-- classification: illustrative -->
```bash
@test "script generates valid JSON report on completion" {
  run ./scripts/generate_report.sh --output "${TEST_DIR}/summary.json"
  [ "$status" -eq 0 ]
  [ -f "${TEST_DIR}/summary.json" ]
  run jq '.status' "${TEST_DIR}/summary.json"
  [ "$output" = '"SUCCESS"' ]
}
```

---

### CI/CD Pipeline Execution
<!-- classification: illustrative -->
```bash
# Execute full Bats test suite with JUnit report output for CI
bats test/*.bats --formatter junit > test-results.xml
```

---

## 4. Verification Points & DoD

1. All BATS test files (`.bats`) pass syntax check (`bats -c`).
2. Tests execute hermetically within temporary sandbox directories.
3. Exit status and stdout assertions validate real command behavior.

---

## 5. Handoff Protocol

- **Deliverables:** BATS test suites (`tests/*.bats`), helper libraries, and CI execution scripts.
- **Next Subagent:** test-runner / quality-gatekeeper
- **Output Format:** Executable `.bats` TAP test suites and CI shell assertion output.

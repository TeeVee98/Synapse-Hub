#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario Parity & Fallback Certification Suite:
  bin/native-linter.js (Zero-Python Node.js >= 18 Engine) vs tools/lint/infer_linter.py.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Set, Tuple

import pytest

pytestmark = pytest.mark.usefixtures("isolated_update_home")

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
AGENT_QA_JS = REPO_ROOT / "bin" / "agent-qa.js"
NATIVE_LINTER_JS = REPO_ROOT / "bin" / "native-linter.js"
INFER_LINTER_PY = REPO_ROOT / "tools" / "lint" / "infer_linter.py"
NODE_BIN = shutil.which("node")


def _require_node() -> str:
    if not NODE_BIN:
        pytest.skip("Node.js runtime not available on PATH")
    return NODE_BIN


def _make_pythonless_env(tmp_path: Path) -> Dict[str, str]:
    """Builds an isolated PATH containing ONLY the node executable (no python/python3/py)."""
    node_bin = _require_node()
    node_only_dir = tmp_path / "node_only_bin"
    node_only_dir.mkdir(parents=True, exist_ok=True)
    node_name = "node.exe" if os.name == "nt" else "node"
    link_target = node_only_dir / node_name
    if not link_target.exists():
        try:
            os.symlink(node_bin, link_target)
        except OSError:
            shutil.copy2(node_bin, link_target)
    env = dict(os.environ)
    env["PATH"] = str(node_only_dir)
    env["NO_COLOR"] = "1"
    return env


def _run_native_js(args: List[str], env: Dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    node_bin = _require_node()
    run_env = dict(os.environ) if env is None else dict(env)
    run_env["NO_COLOR"] = "1"
    return subprocess.run(
        [node_bin, str(AGENT_QA_JS), *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=run_env,
        timeout=20,
    )


def _run_python_linter(target: Path, fmt: str = "json") -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["NO_COLOR"] = "1"
    return subprocess.run(
        [sys.executable, str(INFER_LINTER_PY), str(target), "--format", fmt],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=20,
    )


def _extract_defect_pairs(report: Dict[str, object]) -> Set[Tuple[str, str]]:
    all_defects = report.get("all_defects", [])
    assert isinstance(all_defects, list)
    pairs: Set[Tuple[str, str]] = set()
    for item in all_defects:
        assert isinstance(item, dict)
        fname = os.path.basename(str(item.get("file", "")))
        dtype = str(item.get("type", ""))
        pairs.add((fname, dtype))
    return pairs


def _write_clean_pom_project(root: Path) -> Path:
    pages = root / "pages"
    tests = root / "tests"
    pages.mkdir(parents=True, exist_ok=True)
    tests.mkdir(parents=True, exist_ok=True)

    (pages / "CheckoutPage.ts").write_text(
        """
import { Page, expect } from '@playwright/test';

export class CheckoutPage {
  constructor(private readonly page: Page) {}

  async submitOrder(code: string) {
    await this.page.getByRole('textbox', { name: 'Code' }).fill(code);
    await this.page.getByRole('button', { name: 'Submit' }).click();
  }

  async verifyOrderConfirmed() {
    await expect(this.page.getByTestId('order-confirmed')).toBeVisible();
  }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (tests / "checkout.spec.ts").write_text(
        """
import { test } from '@playwright/test';
import { CheckoutPage } from '../pages/CheckoutPage';

test('TC-01: clean POM checkout order confirmation', async ({ page }) => {
  const checkoutPage = new CheckoutPage(page);
  await checkoutPage.submitOrder('ORD-1001');
  await checkoutPage.verifyOrderConfirmed();
});
""".strip()
        + "\n",
        encoding="utf-8",
    )
    return root


def _write_six_defect_fixtures(root: Path) -> Path:
    tests = root / "tests"
    tests.mkdir(parents=True, exist_ok=True)

    (tests / "d1_fake_pass.spec.ts").write_text(
        """
import { test } from '@playwright/test';

test('TC-D1: fake pass without assertion', async ({ page }) => {
  await page.goto('/dashboard');
  await page.click('#submit-btn');
});
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (tests / "d2_unawaited.spec.ts").write_text(
        """
import { test, expect } from '@playwright/test';

test('TC-D2: unawaited async assertion', async ({ page }) => {
  await page.goto('/dashboard');
  expect(page.getByTestId('welcome')).toBeVisible();
});
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (tests / "d3_dangling.spec.ts").write_text(
        """
import { test, expect } from '@playwright/test';

test('TC-D3: dangling expect without matcher', async ({ page }) => {
  await page.goto('/dashboard');
  expect(page.getByTestId('welcome'));
  await expect(page.getByTestId('ok')).toBeVisible();
});
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (tests / "d4_hard_delay.spec.ts").write_text(
        """
import { test, expect } from '@playwright/test';

test('TC-D4: excessive hard delay', async ({ page }) => {
  await page.goto('/dashboard');
  await page.waitForTimeout(5000);
  await expect(page.getByTestId('welcome')).toBeVisible();
});
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (tests / "d5_swallowed.spec.ts").write_text(
        """
import { test, expect } from '@playwright/test';

test('TC-D5: swallowed exception', async ({ page }) => {
  try {
    await page.goto('/dashboard');
  } catch (e) {}
  await expect(page.getByTestId('welcome')).toBeVisible();
});
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (tests / "d6_tautology.spec.ts").write_text(
        """
import { test, expect } from '@playwright/test';

test('TC-D6: tautological assertion', async ({ page }) => {
  await page.goto('/dashboard');
  expect(true).toBe(true);
});
""".strip()
        + "\n",
        encoding="utf-8",
    )
    return root


# ---------------------------------------------------------------------------
# 1. POSITIVE SCENARIOS: 1:1 JS vs Python parity, Clean POM & --fix idempotency
# ---------------------------------------------------------------------------


def test_positive_native_js_python_1to1_parity_on_clean_pom_and_6_defects(tmp_path: Path) -> None:
    assert NATIVE_LINTER_JS.is_file(), "bin/native-linter.js must exist"

    clean_proj = _write_clean_pom_project(tmp_path / "clean_proj")
    js_clean = _run_native_js(["lint", str(clean_proj), "--engine", "native-js", "--json"])
    py_clean = _run_python_linter(clean_proj, fmt="json")

    assert js_clean.returncode == 0, js_clean.stderr
    assert py_clean.returncode == 0, py_clean.stderr

    js_clean_data = json.loads(js_clean.stdout)
    py_clean_data = json.loads(py_clean.stdout)
    assert js_clean_data["engine"] == "native-js"
    assert js_clean_data["critical_defects"] == 0
    assert js_clean_data["warnings"] == 0
    assert js_clean_data["clean_scripts"] == js_clean_data["total_scripts"]
    assert _extract_defect_pairs(js_clean_data) == _extract_defect_pairs(py_clean_data) == set()

    defect_proj = _write_six_defect_fixtures(tmp_path / "defect_proj")
    js_def = _run_native_js(["lint", str(defect_proj), "--engine", "native-js", "--json"])
    py_def = _run_python_linter(defect_proj, fmt="json")

    assert js_def.returncode == 1
    assert py_def.returncode == 1

    js_def_data = json.loads(js_def.stdout)
    py_def_data = json.loads(py_def.stdout)
    js_pairs = _extract_defect_pairs(js_def_data)
    py_pairs = _extract_defect_pairs(py_def_data)

    expected_pairs = {
        ("d1_fake_pass.spec.ts", "FAKE_PASS_NO_ASSERTION"),
        ("d2_unawaited.spec.ts", "UNAWAITED_ASYNC_ASSERTION"),
        ("d3_dangling.spec.ts", "DANGLING_ASSERTION_NO_MATCHER"),
        ("d4_hard_delay.spec.ts", "EXCESSIVE_HARD_DELAY"),
        ("d5_swallowed.spec.ts", "SWALLOWED_EXCEPTION"),
        ("d6_tautology.spec.ts", "TAUTOLOGICAL_ASSERTION"),
    }
    assert expected_pairs.issubset(js_pairs)
    assert js_pairs == py_pairs, f"JS vs Python parity drift: js={js_pairs} py={py_pairs}"


def test_positive_native_js_clean_crm_reference_and_autofix_idempotency(tmp_path: Path) -> None:
    crm_dir = REPO_ROOT / "examples" / "playwright-crm-suite"
    t0 = time.perf_counter()
    crm_res = _run_native_js(["lint", str(crm_dir), "--engine", "native-js", "--json"])
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert crm_res.returncode == 0, crm_res.stderr
    crm_data = json.loads(crm_res.stdout)
    assert crm_data["critical_defects"] == 0
    assert crm_data["warnings"] == 0
    assert crm_data["total_scripts"] >= 4
    assert elapsed_ms < 2000.0

    # Auto-fix idempotency check
    fixable_dir = tmp_path / "fixable" / "tests"
    fixable_dir.mkdir(parents=True)
    target_file = fixable_dir / "broken.spec.ts"
    target_file.write_text(
        """
import { test, expect } from '@playwright/test';

test('fixable defects', async ({ page }) => {
  await page.waitForTimeout(5000);
  expect(page.getByTestId('banner')).toBeVisible();
  expect(page.getByTestId('card'));
  try {
    await page.getByRole('button').click();
  } catch (err) {}
});
""".strip()
        + "\n",
        encoding="utf-8",
    )

    fix1 = _run_native_js(["fix", str(target_file), "--engine", "native-js"])
    assert fix1.returncode == 0, fix1.stderr
    after_first_fix = target_file.read_text(encoding="utf-8")
    assert "waitForTimeout" not in after_first_fix
    assert "await expect(page.getByTestId('banner')).toBeVisible();" in after_first_fix
    assert "expect(page.getByTestId('card')).toBeVisible();" in after_first_fix
    assert "throw err;" in after_first_fix

    # Second pass must be strictly idempotent (zero diffs)
    fix2 = _run_native_js(["fix", str(target_file), "--engine", "native-js"])
    assert fix2.returncode == 0, fix2.stderr
    assert target_file.read_text(encoding="utf-8") == after_first_fix

    # Clean POM raw XPath detection
    raw_xpath_file = fixable_dir / "raw_xpath.spec.ts"
    raw_xpath_file.write_text(
        """
import { test, expect } from '@playwright/test';

test('raw xpath test', async ({ page }) => {
  await expect(page.locator('//div[@id="hero"]')).toBeVisible();
});
""".strip()
        + "\n",
        encoding="utf-8",
    )
    xpath_res = _run_native_js(["lint", str(raw_xpath_file), "--engine", "native-js", "--json"])
    xpath_data = json.loads(xpath_res.stdout)
    defect_types = {d["type"] for d in xpath_data["all_defects"]}
    assert "CLEAN_POM_VIOLATION" in defect_types


# ---------------------------------------------------------------------------
# 2. NEGATIVE SCENARIOS: Python-less PATH fallback & Python-only subcommand
# ---------------------------------------------------------------------------


def test_negative_pythonless_path_runs_native_commands_and_guides_python_only(tmp_path: Path) -> None:
    pyless_env = _make_pythonless_env(tmp_path)
    clean_proj = _write_clean_pom_project(tmp_path / "pyless_clean")

    # Supported zero-Python commands MUST succeed without python on PATH
    ver_res = _run_native_js(["version"], env=pyless_env)
    assert ver_res.returncode == 0, ver_res.stderr
    assert "Thế Vị (@TeeVee98)" in ver_res.stdout

    help_res = _run_native_js(["help"], env=pyless_env)
    assert help_res.returncode == 0, help_res.stderr
    assert "lint" in help_res.stdout and "native-js" in help_res.stdout

    doc_res = _run_native_js(["doctor", "--json"], env=pyless_env)
    assert doc_res.returncode == 0, doc_res.stderr
    doc_data = json.loads(doc_res.stdout)
    assert doc_data["engine"] == "native-js"
    assert doc_data["python_available"] is False
    assert doc_data["node_version"].startswith("v")

    lint_res = _run_native_js(["lint", str(clean_proj), "--json"], env=pyless_env)
    assert lint_res.returncode == 0, lint_res.stderr
    lint_data = json.loads(lint_res.stdout)
    assert lint_data["engine"] == "native-js"
    assert lint_data["critical_defects"] == 0

    fix_file = clean_proj / "tests" / "to_fix.spec.ts"
    fix_file.write_text(
        "import { test, expect } from '@playwright/test';\ntest('t', async ({ page }) => {\n  await page.waitForTimeout(4000);\n  await expect(page.getByTestId('x')).toBeVisible();\n});\n",
        encoding="utf-8",
    )
    fix_res = _run_native_js(["fix", str(fix_file)], env=pyless_env)
    assert fix_res.returncode == 0, fix_res.stderr
    assert "waitForTimeout" not in fix_file.read_text(encoding="utf-8")

    # Python-only subcommand (mutate) must exit non-zero with clear Python 3.10+ guidance
    mut_res = _run_native_js(["mutate"], env=pyless_env)
    assert mut_res.returncode != 0
    combined_err = mut_res.stderr + mut_res.stdout
    assert "Python 3.10+" in combined_err

    # Unauthorized flags (--py) and invalid --engine must still be blocked
    py_bypass = _run_native_js(["--py", "-c", "print(1)"], env=pyless_env)
    assert py_bypass.returncode != 0
    bad_engine = _run_native_js(["lint", str(clean_proj), "--engine", "invalid-engine"], env=pyless_env)
    assert bad_engine.returncode != 0


# ---------------------------------------------------------------------------
# 3. BOUNDARY SCENARIOS: Empty files, UTF-8 backticks, nonexistent path, node_modules pruning
# ---------------------------------------------------------------------------


def test_boundary_empty_utf8_backticks_nonexistent_and_node_modules_pruning(tmp_path: Path) -> None:
    proj = tmp_path / "boundary_proj"
    tests = proj / "tests"
    nm = proj / "node_modules" / "fake_pkg"
    tests.mkdir(parents=True)
    nm.mkdir(parents=True)

    # 0-byte empty test script
    (tests / "empty.spec.ts").write_text("", encoding="utf-8")

    # UTF-8 template literal containing defect-looking text must NOT trigger false positives
    (tests / "backticks.spec.ts").write_text(
        """
import { test, expect } from '@playwright/test';

test('UTF-8 backtick template literals are lexically stripped', async ({ page }) => {
  const sample = `
    // Kiểm thử tiếng Việt UTF-8
    await page.waitForTimeout(5000);
    expect(true).toBe(true);
    try { doSomething(); } catch (e) {}
  `;
  await expect(page.getByText(sample)).toBeVisible();
});
""".strip()
        + "\n",
        encoding="utf-8",
    )

    # Defect inside node_modules MUST be pruned
    (nm / "ignored.spec.ts").write_text("await page.waitForTimeout(9000);\n", encoding="utf-8")

    js_res = _run_native_js(["lint", str(proj), "--engine", "native-js", "--json"])
    py_res = _run_python_linter(proj, fmt="json")

    js_data = json.loads(js_res.stdout)
    py_data = json.loads(py_res.stdout)
    assert js_data["total_scripts"] == 2
    assert _extract_defect_pairs(js_data) == {("empty.spec.ts", "EMPTY_TEST_SCRIPT")}
    assert _extract_defect_pairs(js_data) == _extract_defect_pairs(py_data)

    # A nonexistent path must return a structured input error.
    missing = _run_native_js(["lint", str(tmp_path / "does_not_exist"), "--engine", "native-js", "--json"])
    assert missing.returncode == 2
    missing_data = json.loads(missing.stdout)
    assert missing_data["total_scripts"] == 0
    assert missing_data["error"] == "NO_ELIGIBLE_FILES"


# ---------------------------------------------------------------------------
# 4. CLI FLAGS: --engine native-js, --json, --sarif, --fix --dry-run
# ---------------------------------------------------------------------------


def test_cli_native_js_sarif_json_dry_run_and_strict_flags(tmp_path: Path) -> None:
    defect_proj = _write_six_defect_fixtures(tmp_path / "cli_flags_proj")

    sarif_res = _run_native_js(["lint", str(defect_proj), "--engine", "native-js", "--sarif"])
    assert sarif_res.returncode == 1
    sarif_doc = json.loads(sarif_res.stdout)
    assert sarif_doc["version"] == "2.1.0"
    assert len(sarif_doc["runs"]) == 1
    assert sarif_doc["runs"][0]["tool"]["driver"]["name"] == "synapse-native-js-linter"
    assert len(sarif_doc["runs"][0]["results"]) >= 6

    # --fix --dry-run must NOT mutate file on disk
    d4_file = defect_proj / "tests" / "d4_hard_delay.spec.ts"
    original_text = d4_file.read_text(encoding="utf-8")
    dry_res = _run_native_js(["lint", str(d4_file), "--engine", "native-js", "--fix", "--dry-run"])
    assert dry_res.returncode in (0, 1)
    assert d4_file.read_text(encoding="utf-8") == original_text


# ---------------------------------------------------------------------------
# 5. ZERO-PYTHON NATIVE UPDATE COMMAND (M5)
# ---------------------------------------------------------------------------


def test_m5_native_js_update_positive_and_doctor_listing(tmp_path: Path) -> None:
    """Positive: doctor --json lists 'update' and native update succeeds via mocked npm runner."""
    pyless_env = _make_pythonless_env(tmp_path)
    doc_res = _run_native_js(["doctor", "--json"], env=pyless_env)
    assert doc_res.returncode == 0, doc_res.stderr
    doc_data = json.loads(doc_res.stdout)
    assert "update" in doc_data["native_js_commands"]

    node_bin = _require_node()
    script = (
        f"const nl = require({json.dumps(str(NATIVE_LINTER_JS))});"
        "const calls = [];"
        "const code = nl.dispatchNative('update', ['--json'], {"
        "  execFileSync: (cmd, args) => { calls.push([cmd, args]); return ''; }"
        "});"
        "console.log(JSON.stringify({ code, calls }));"
    )
    res = subprocess.run([node_bin, "-e", script], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=15)
    assert res.returncode == 0, res.stderr
    lines = [ln for ln in res.stdout.strip().splitlines() if ln.strip()]
    parsed = json.loads(lines[-1])
    assert parsed["code"] == 0
    assert parsed["calls"][0][0] == "npm"
    assert "install" in parsed["calls"][0][1]


def test_m5_native_js_update_fails_closed_negative(isolated_update_home: Path) -> None:
    """Negative: Native update returns non-zero when npm upgrade throws or --check detects newer version."""
    node_bin = _require_node()
    fail_script = (
        f"const nl = require({json.dumps(str(NATIVE_LINTER_JS))});"
        "const code = nl.dispatchNative('update', ['--json'], {"
        "  execFileSync: () => { throw new Error('EACCES permission denied'); }"
        "});"
        "process.exit(code);"
    )
    res_fail = subprocess.run([node_bin, "-e", fail_script], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=15)
    assert res_fail.returncode == 1

    newer_script = (
        f"const nl = require({json.dumps(str(NATIVE_LINTER_JS))});"
        "const code = nl.dispatchNative('update', ['--check', '--json'], {"
        "  execFileSync: () => '99.0.0\\n'"
        "});"
        "process.exit(code);"
    )
    res_newer = subprocess.run([node_bin, "-e", newer_script], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=15)
    assert res_newer.returncode == 1
    assert '"update_available": true' in res_newer.stdout
    caches = list((isolated_update_home / ".agent_memory").glob("update_cache.*.json"))
    assert len(caches) == 1
    record = json.loads(caches[0].read_text(encoding="utf-8"))
    assert record["latest_remote_version"] == "99.0.0"
    assert not record.get("known_tag_commits")


def test_m5_native_js_compare_semver_boundary() -> None:
    """Boundary: compareSemver handles empty, leading 'v', and prerelease ordering accurately."""
    node_bin = _require_node()
    script = (
        f"const nl = require({json.dumps(str(NATIVE_LINTER_JS))});"
        "const out = {"
        "  eq: nl.compareSemver('v5.1.1', '5.1.1'),"
        "  gt: nl.compareSemver('5.2.0', '5.2.0-rc1'),"
        "  lt: nl.compareSemver('5.2.0-rc1', '5.2.0'),"
        "  empty: nl.compareSemver('', '0.0.0')"
        "};"
        "console.log(JSON.stringify(out));"
    )
    res = subprocess.run([node_bin, "-e", script], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=15)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip())
    assert out["eq"] == 0
    assert out["gt"] == 1
    assert out["lt"] == -1
    assert out["empty"] == 0


def test_m5_native_js_update_offline_cli_resilience(tmp_path: Path) -> None:
    """Resilience: Offline guard skips network in --check --json and exits cleanly."""
    pyless_env = _make_pythonless_env(tmp_path)
    pyless_env["AGENT_QA_OFFLINE"] = "1"
    res = _run_native_js(["update", "--check", "--json"], env=pyless_env)
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    assert data["engine"] == "native-js"
    assert data["offline"] is True
    assert data["update_available"] is False


# ---------------------------------------------------------------------------
# 6. M9 END-USER RELEASE NOTIFICATION & LEASE PARITY (JS <-> PYTHON)
# ---------------------------------------------------------------------------


def test_channel_update_positive(tmp_path: Path, monkeypatch) -> None:
    """M9 Positive: Exact JS/Python cache path parity, local --status read, --auto JSON, and detached refresh."""
    import hashlib
    from tools.lint import update_sentinel

    node_bin = _require_node()
    home_dir = tmp_path / "home_pos"
    home_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    monkeypatch.setattr(update_sentinel, "CACHE_FILE", str(home_dir / ".agent_memory" / "update_cache.json"))
    monkeypatch.delenv("AGENT_QA_OFFLINE", raising=False)
    monkeypatch.delenv("SYNAPSE_OFFLINE", raising=False)
    monkeypatch.delenv("NO_UPDATE_NOTIFIER", raising=False)

    py_cache = update_sentinel._cache_path()
    owner_real = os.path.normcase(os.path.realpath(REPO_ROOT))
    digest = hashlib.sha256(owner_real.encode("utf-8")).hexdigest()[:24]
    assert py_cache.name == f"update_cache.{digest}.json"

    now = time.time()
    py_cache.parent.mkdir(parents=True, exist_ok=True)
    py_cache.write_text(
        json.dumps(
            {
                "last_attempt": now,
                "last_check_timestamp": now,
                "latest_remote_version": "99.9.9",
                "source": "npm",
                "observation_ok": True,
                "git_relation": None,
                "git_target": None,
            }
        ),
        encoding="utf-8",
    )

    js_script = (
        f"const nl = require({json.dumps(str(NATIVE_LINTER_JS))});"
        "const cachePath = nl.getUpdateCachePath();"
        "const status = nl.readStatus();"
        "const execCalls = [];"
        "const statusCode = nl.dispatchNative('update', ['--status', '--json'], {"
        "  execFileSync: (...a) => { execCalls.push(a); return ''; }"
        "});"
        "const autoCode = nl.dispatchNative('update', ['--auto', '--json'], {"
        "  execFileSync: (...a) => { execCalls.push(a); return ''; }"
        "});"
        "const spawned = [];"
        "const staleStatus = nl.scheduleRefresh(undefined, {"
        "  force: true,"
        "  spawn: (cmd, args, opts) => { spawned.push({ cmd, args, opts }); return { unref() {} }; }"
        "});"
        "console.log('PARITY:' + JSON.stringify({ cachePath, status, statusCode, autoCode, execCalls, spawned, staleStatus }));"
    )
    env = dict(os.environ)
    env["NO_COLOR"] = "1"
    res = subprocess.run([node_bin, "-e", js_script], cwd=str(REPO_ROOT), capture_output=True, encoding="utf-8", text=True, env=env, timeout=15)
    assert res.returncode == 0, res.stderr
    parity_line = next(ln for ln in res.stdout.splitlines() if ln.startswith("PARITY:"))
    data = json.loads(parity_line[len("PARITY:"):])
    assert os.path.realpath(data["cachePath"]) == os.path.realpath(py_cache)
    assert data["status"]["state"] == "available"
    assert data["status"]["observed_version"] == "99.9.9"
    assert data["statusCode"] == 0
    assert data["autoCode"] == 0
    assert data["execCalls"] == [], "--status and --auto notify-only must never invoke network/install synchronously"
    assert data["staleStatus"] is True
    assert data["spawned"] and "--refresh-worker" in data["spawned"][0]["args"]
    assert data["spawned"][0]["opts"]["detached"] is True

    # Ensure --auto emitted structured JSON payload mentioning 9.9.9 without auto-applying
    hook_lines = [
        json.loads(ln)
        for ln in res.stdout.splitlines()
        if ln.strip().startswith("{") and ln.strip().endswith("}")
    ]
    assert any("99.9.9" in json.dumps(item) for item in hook_lines if "injectSteps" in item)


def test_channel_update_negative(tmp_path: Path, monkeypatch) -> None:
    """M9 Negative: npx/pinned-local installs refuse global npm fallback; failed check reports unknown."""
    node_bin = _require_node()
    home_dir = tmp_path / "home_neg"
    home_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    monkeypatch.delenv("AGENT_QA_OFFLINE", raising=False)
    monkeypatch.delenv("SYNAPSE_OFFLINE", raising=False)

    # 1. Local pinned node_modules install must NOT fall back to npm install -g
    proj = tmp_path / "client_proj"
    local_pkg = proj / "node_modules" / "@teevee98" / "synapse-hub"
    local_pkg.mkdir(parents=True, exist_ok=True)
    (proj / "package.json").write_text('{"name":"client","devDependencies":{"@teevee98/synapse-hub":"5.1.1"}}\n', encoding="utf-8")

    local_script = (
        f"const nl = require({json.dumps(str(NATIVE_LINTER_JS))});"
        "const calls = [];"
        f"const code = nl.dispatchNative('update', ['--json'], {{ repoRoot: {json.dumps(str(local_pkg))}, execFileSync: (...a) => calls.push(a) }});"
        "console.log('RES:' + JSON.stringify({ code, calls }));"
    )
    res_local = subprocess.run([node_bin, "-e", local_script], cwd=str(proj), capture_output=True, encoding="utf-8", text=True, timeout=15)
    assert res_local.returncode == 0
    lines_local = [ln for ln in res_local.stdout.splitlines() if ln.startswith("RES:")]
    parsed_local = json.loads(lines_local[0][4:])
    assert parsed_local["code"] == 1
    assert parsed_local["calls"] == []
    raw_json_local = res_local.stdout.split("RES:")[0].strip()
    if raw_json_local:
        local_payload = json.loads(raw_json_local)
        assert "install -g" not in local_payload.get("manual_command", "")

    # 2. Ephemeral npx cache path must NOT fall back to npm install -g
    npx_pkg = tmp_path / "_npx" / "abc123" / "node_modules" / "@teevee98" / "synapse-hub"
    npx_pkg.mkdir(parents=True, exist_ok=True)
    npx_script = (
        f"const nl = require({json.dumps(str(NATIVE_LINTER_JS))});"
        "const calls = [];"
        f"const code = nl.dispatchNative('update', ['--json'], {{ repoRoot: {json.dumps(str(npx_pkg))}, execFileSync: (...a) => calls.push(a) }});"
        "console.log('RES:' + JSON.stringify({ code, calls }));"
    )
    res_npx = subprocess.run([node_bin, "-e", npx_script], cwd=str(REPO_ROOT), capture_output=True, encoding="utf-8", text=True, timeout=15)
    parsed_npx = json.loads(next(ln[4:] for ln in res_npx.stdout.splitlines() if ln.startswith("RES:")))
    assert parsed_npx["code"] == 1
    assert parsed_npx["calls"] == []
    assert "npx @teevee98/synapse-hub@latest" in res_npx.stdout

    # 3. Registry failure reports unknown cleanly
    err_script = (
        f"const nl = require({json.dumps(str(NATIVE_LINTER_JS))});"
        "const code = nl.dispatchNative('update', ['--check', '--json'], {"
        "  execFileSync: () => { throw new Error('ETIMEDOUT'); }"
        "});"
        "console.log('EXIT:' + code);"
    )
    res_err = subprocess.run([node_bin, "-e", err_script], cwd=str(REPO_ROOT), capture_output=True, encoding="utf-8", text=True, timeout=15)
    assert res_err.returncode == 0
    assert "EXIT:2" in res_err.stdout or "EXIT:1" in res_err.stdout
    err_payload = json.loads("\n".join(ln for ln in res_err.stdout.splitlines() if not ln.startswith("EXIT:")))
    assert err_payload["state"] == "unknown"


def test_channel_update_boundary(tmp_path: Path, monkeypatch) -> None:
    """M9 Boundary: Empty/corrupt cache, legacy hint staleness, and expired lease reclamation work cleanly."""
    node_bin = _require_node()
    home_dir = tmp_path / "home_bnd"
    mem_dir = home_dir / ".agent_memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    (mem_dir / "update_cache.json").write_text('{"latest_remote_version": "9.0.1"}', encoding="utf-8")

    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    monkeypatch.delenv("AGENT_QA_OFFLINE", raising=False)
    monkeypatch.delenv("SYNAPSE_OFFLINE", raising=False)

    script = (
        f"const fs = require('fs'); const path = require('path');"
        f"const nl = require({json.dumps(str(NATIVE_LINTER_JS))});"
        "const legacyStatus = nl.readStatus();"
        "const cachePath = nl.getUpdateCachePath();"
        "const leaseDir = cachePath.replace(/\\.json$/, '.refresh');"
        "fs.mkdirSync(leaseDir, { recursive: true });"
        "const oldFile = path.join(leaseDir, 'stale_worker');"
        "fs.writeFileSync(oldFile, '1');"
        "const past = new Date(Date.now() - 300 * 1000);"
        "fs.utimesSync(oldFile, past, past);"
        "const reclaimed = nl.claimLease(leaseDir, 180);"
        "const blocked = nl.claimLease(leaseDir, 180);"
        "nl.releaseLease(leaseDir);"
        "fs.writeFileSync(cachePath, '{corrupt-json');"
        "const corruptStatus = nl.readStatus();"
        "console.log(JSON.stringify({ legacyStatus, reclaimed, blocked, corruptStatus }));"
    )
    res = subprocess.run([node_bin, "-e", script], cwd=str(REPO_ROOT), capture_output=True, encoding="utf-8", text=True, timeout=15)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip())
    assert out["legacyStatus"]["observed_version"] == "9.0.1"
    assert out["legacyStatus"]["stale"] is True
    assert out["legacyStatus"]["observed_at"] == 0
    assert out["reclaimed"] is True
    assert out["blocked"] is False
    assert out["corruptStatus"]["state"] == "unknown"


def test_channel_update_resilience(tmp_path: Path, monkeypatch) -> None:
    """M9 Resilience: Cross-runtime Python<->JS lease lock contention and clean lint --json / doctor --json stdout."""
    from tools.lint import update_sentinel

    node_bin = _require_node()
    home_dir = tmp_path / "home_res"
    home_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    monkeypatch.setattr(update_sentinel, "CACHE_FILE", str(home_dir / ".agent_memory" / "update_cache.json"))
    monkeypatch.delenv("AGENT_QA_OFFLINE", raising=False)
    monkeypatch.delenv("SYNAPSE_OFFLINE", raising=False)
    monkeypatch.delenv("NO_UPDATE_NOTIFIER", raising=False)

    cache_path = update_sentinel._cache_path()
    lease_path = cache_path.with_suffix(".refresh")

    # 1. Python owns .refresh -> JS scheduleRefresh must NOT spawn another worker
    lease = update_sentinel._claim("refresh", 180)
    assert lease is not None
    try:
        js_blocked_script = (
            f"const nl = require({json.dumps(str(NATIVE_LINTER_JS))});"
            "let count = 0;"
            "const started = nl.scheduleRefresh(undefined, { spawn: () => { count++; return { unref() {} }; } });"
            "console.log(JSON.stringify({ started, count }));"
        )
        res_blocked = subprocess.run([node_bin, "-e", js_blocked_script], cwd=str(REPO_ROOT), capture_output=True, encoding="utf-8", text=True, timeout=15)
        assert res_blocked.returncode == 0, res_blocked.stderr
        assert json.loads(res_blocked.stdout.strip()) == {"started": False, "count": 0}
    finally:
        update_sentinel._release(lease)

    # 2. JS owns .refresh -> Python schedule_refresh must NOT spawn another worker
    js_hold_script = (
        f"const nl = require({json.dumps(str(NATIVE_LINTER_JS))});"
        "const cachePath = nl.getUpdateCachePath();"
        "const leaseDir = cachePath.replace(/\\.json$/, '.refresh');"
        "console.log(JSON.stringify({ claimed: nl.claimLease(leaseDir, 180) }));"
    )
    res_hold = subprocess.run([node_bin, "-e", js_hold_script], cwd=str(REPO_ROOT), capture_output=True, encoding="utf-8", text=True, timeout=15)
    assert res_hold.returncode == 0, res_hold.stderr
    assert json.loads(res_hold.stdout.strip())["claimed"] is True
    try:
        assert update_sentinel.schedule_refresh(str(update_sentinel.HUB_ROOT)) is False
    finally:
        shutil.rmtree(lease_path, ignore_errors=True)

    # 3. With available update in cache, Pythonless `lint --json` and `doctor --json` keep stdout pure JSON
    now = time.time()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(
            {
                "last_attempt": now,
                "last_check_timestamp": now,
                "latest_remote_version": "99.9.9",
                "source": "npm",
                "observation_ok": True,
                "git_relation": None,
                "git_target": None,
            }
        ),
        encoding="utf-8",
    )
    sample_spec = tmp_path / "sample.spec.ts"
    sample_spec.write_text("import { test, expect } from '@playwright/test';\ntest('ok', async ({ page }) => { await expect(page).toHaveURL(/ok/); });\n", encoding="utf-8")

    pyless_env = _make_pythonless_env(tmp_path)
    pyless_env["HOME"] = str(home_dir)
    pyless_env["USERPROFILE"] = str(home_dir)
    lint_res = _run_native_js(["lint", str(sample_spec), "--json"], env=pyless_env)
    assert lint_res.returncode == 0, lint_res.stderr
    lint_json = json.loads(lint_res.stdout)
    assert lint_json["engine"] == "native-js"

    doc_res = _run_native_js(["doctor", "--json"], env=pyless_env)
    assert doc_res.returncode == 0, doc_res.stderr
    doc_json = json.loads(doc_res.stdout)
    assert doc_json["release_status"]["state"] == "available"
    assert doc_json["release_status"]["observed_version"] == "99.9.9"


# ---------------------------------------------------------------------------
# 7. M1 ZERO-PYTHON FAST-PATH & PURE JS/TS LINT AUTO-ROUTING
# ---------------------------------------------------------------------------


def _make_poisoned_python_env(tmp_path: Path) -> Tuple[Dict[str, str], Path]:
    """Builds an isolated PATH with real node and failing python/python3 shims that record invocations."""
    node_bin = _require_node()
    shim_dir = tmp_path / "poisoned_py_bin"
    shim_dir.mkdir(parents=True, exist_ok=True)
    marker = tmp_path / "python_invoked.marker"

    node_name = "node.exe" if os.name == "nt" else "node"
    node_link = shim_dir / node_name
    if not node_link.exists():
        try:
            os.symlink(node_bin, node_link)
        except OSError:
            shutil.copy2(node_bin, node_link)

    if os.name == "nt":
        for name in ("python.cmd", "python3.cmd", "py.cmd"):
            p = shim_dir / name
            p.write_text(f"@echo invoked>>\"{marker}\"\r\n@exit /b 99\r\n", encoding="utf-8")
    else:
        for name in ("python3", "python"):
            p = shim_dir / name
            p.write_text(f"#!/bin/sh\necho invoked >> \"{marker}\"\nexit 99\n", encoding="utf-8")
            p.chmod(0o755)

    env = dict(os.environ)
    env["PATH"] = str(shim_dir)
    env["NO_COLOR"] = "1"
    env.pop("SYNAPSE_LANG", None)
    return env, marker


def test_m1_fast_path_positive_zero_python_for_version_help_and_pure_js_ts_lint(tmp_path: Path) -> None:
    """M1 Positive: Default auto engine runs --version, version, --help, help, and pure JS/TS lint with zero Python spawn."""
    poison_env, marker = _make_poisoned_python_env(tmp_path)

    # 1. --version (1-line parity, zero Python)
    vflag = _run_native_js(["--version"], env=poison_env)
    assert vflag.returncode == 0, vflag.stderr
    assert vflag.stdout.strip().startswith("Synapse Hub CLI v")
    assert len(vflag.stdout.strip().splitlines()) == 1
    assert not marker.exists(), "Python must NOT be probed or spawned for --version"

    # 2. version (4-line catalog + Profiles + MIT attribution, zero Python)
    vsub = _run_native_js(["version"], env=poison_env)
    assert vsub.returncode == 0, vsub.stderr
    assert "Synapse Hub CLI v" in vsub.stdout
    assert "Standardized Skills" in vsub.stdout
    assert "Profiles" in vsub.stdout
    assert "Thế Vị (@TeeVee98)" in vsub.stdout
    assert not marker.exists(), "Python must NOT be probed or spawned for version"

    # 3. bare --help and help (zero Python)
    for help_arg in ("--help", "help"):
        hres = _run_native_js([help_arg], env=poison_env)
        assert hres.returncode == 0, hres.stderr
        assert "lint" in hres.stdout and "version" in hres.stdout
        assert not marker.exists(), f"Python must NOT be spawned for bare {help_arg}"

    # 4. pure JS/TS lint (default engine=auto routes straight to native-linter.js with 1:1 parity)
    clean_proj = _write_clean_pom_project(tmp_path / "fast_clean_js")
    lint_clean = _run_native_js(["lint", str(clean_proj), "--json"], env=poison_env)
    assert lint_clean.returncode == 0, lint_clean.stderr
    clean_data = json.loads(lint_clean.stdout)
    assert clean_data["engine"] == "native-js"
    assert clean_data["critical_defects"] == 0
    assert not marker.exists(), "Python must NOT be spawned for pure JS/TS lint"

    defect_proj = _write_six_defect_fixtures(tmp_path / "fast_defect_js")
    lint_def = _run_native_js(["lint", str(defect_proj), "--json"], env=poison_env)
    py_def = _run_python_linter(defect_proj, fmt="json")
    assert lint_def.returncode == 1
    assert py_def.returncode == 1
    def_data = json.loads(lint_def.stdout)
    assert def_data["engine"] == "native-js"
    assert _extract_defect_pairs(def_data) == _extract_defect_pairs(json.loads(py_def.stdout))
    assert not marker.exists(), "Python must NOT be spawned for pure JS/TS defect lint"


def test_m1_fast_path_negative_python_fallback_and_security_guards(tmp_path: Path) -> None:
    """M1 Negative: --engine python, non-JS/TS lint targets, Python-only flags, and security blocks never misuse fast-path."""
    poison_env, marker = _make_poisoned_python_env(tmp_path)

    # 1. --engine python MUST unconditionally bypass native fast-path and probe Python
    py_forced = _run_native_js(["--engine", "python", "--version"], env=poison_env)
    assert py_forced.returncode != 0
    assert "Python 3.10+ is required" in py_forced.stderr
    assert "Synapse Hub CLI v" not in py_forced.stdout
    if os.name != "nt":
        assert marker.exists(), "--engine python must attempt Python resolution"

    # 2. Real Python env: --engine python version succeeds
    py_ok = _run_native_js(["--engine", "python", "--version"])
    assert py_ok.returncode == 0, py_ok.stderr
    assert py_ok.stdout.strip().startswith("Synapse Hub CLI v")

    # 3. Mixed JS + Python directory MUST NOT route to native-js in auto mode
    mixed_dir = tmp_path / "mixed_proj"
    mixed_tests = mixed_dir / "tests"
    mixed_tests.mkdir(parents=True)
    (mixed_tests / "sample.spec.ts").write_text(
        "import { test, expect } from '@playwright/test';\ntest('ok', async ({ page }) => { await expect(page).toHaveURL(/ok/); });\n",
        encoding="utf-8",
    )
    (mixed_tests / "test_api.py").write_text(
        "def test_ok(client):\n    resp = client.get('/health')\n    assert resp.status_code == 200\n",
        encoding="utf-8",
    )
    mixed_res = _run_native_js(["lint", str(mixed_dir), "--format", "json"])
    assert mixed_res.returncode == 0, mixed_res.stderr
    mixed_json = json.loads(mixed_res.stdout)
    assert mixed_json.get("engine") != "native-js", "Mixed JS+Python target must fall back to Python engine"

    # 4. Python-only help --json MUST route to Python and output valid JSON array
    help_json = _run_native_js(["help", "--json"])
    assert help_json.returncode == 0, help_json.stderr
    parsed_help = json.loads(help_json.stdout)
    assert isinstance(parsed_help, list) and len(parsed_help) >= 50

    # 5. Security blocks still trigger before fast-path
    for bad_args in (["--py", "-c", "print(1)"], ["/bin/sh"], ["unknown-subcmd-xyz"], ["--engine", "bogus", "version"]):
        res = _run_native_js(bad_args, env=poison_env)
        assert res.returncode != 0, f"Expected security/validation rejection for {bad_args}"


def test_m1_fast_path_boundary_empty_missing_and_lazy_manifest(tmp_path: Path) -> None:
    """M1 Boundary: Empty/missing lint dirs, lazy cli_specs.json loading, and lazy native-linter requires."""
    node_bin = _require_node()
    empty_dir = tmp_path / "empty_dir"
    empty_dir.mkdir()
    single_ts = tmp_path / "single.spec.ts"
    single_ts.write_text("import { test, expect } from '@playwright/test';\ntest('a', async ({ page }) => { await expect(page).toHaveURL(/a/); });\n", encoding="utf-8")
    single_py = tmp_path / "test_only.py"
    single_py.write_text("def test_x():\n    assert True\n", encoding="utf-8")

    probe_script = f"""
const fs = require('fs');
let specsReads = 0;
const origRead = fs.readFileSync;
fs.readFileSync = function(p, ...rest) {{
  if (String(p).includes('cli_specs.json')) specsReads++;
  return origRead.call(this, p, ...rest);
}};
const launcher = require({json.dumps(str(AGENT_QA_JS))});
const readsAfterRequire = specsReads;
const routeVersion = launcher.classifyNativeFastPath(['--version'], process.cwd(), {{}});
const readsAfterClassifyVersion = specsReads;
const allowSize = launcher.ALLOWLIST_SUBCOMMANDS.size;
const readsAfterAllowlistAccess = specsReads;
console.log(JSON.stringify({{
  readsAfterRequire,
  readsAfterClassifyVersion,
  readsAfterAllowlistAccess,
  allowSize,
  routeVersion,
  pureTsFile: launcher.isPureJsTsLintTarget({json.dumps(str(single_ts))}, process.cwd()),
  purePyFile: launcher.isPureJsTsLintTarget({json.dumps(str(single_py))}, process.cwd()),
  emptyDir: launcher.isPureJsTsLintTarget({json.dumps(str(empty_dir))}, process.cwd()),
  missingPath: launcher.isPureJsTsLintTarget({json.dumps(str(tmp_path / 'nope'))}, process.cwd())
}}));
"""
    res = subprocess.run([node_bin, "-e", probe_script], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=15)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip())
    assert out["readsAfterRequire"] == 0, "Requiring bin/agent-qa.js must NOT eagerly read cli_specs.json"
    assert out["readsAfterClassifyVersion"] == 0, "Classifying --version must NOT read cli_specs.json"
    assert out["readsAfterAllowlistAccess"] == 1, "Accessing ALLOWLIST_SUBCOMMANDS getter must lazily load cli_specs.json"
    assert out["allowSize"] >= 50
    assert out["routeVersion"]["route"] == "native_fast_version"
    assert out["routeVersion"]["skip_python_probe"] is True
    assert out["routeVersion"]["skip_manifest_load"] is True
    assert out["pureTsFile"] is True
    assert out["purePyFile"] is False
    assert out["emptyDir"] is False
    assert out["missingPath"] is False


def test_m1_fast_path_resilience_vi_lang_and_repeated_idempotency(tmp_path: Path) -> None:
    """M1 Resilience: SYNAPSE_LANG=vi help falls back cleanly to Python; repeated --version calls stay deterministic."""
    vi_env = dict(os.environ)
    vi_env["NO_COLOR"] = "1"
    vi_env["SYNAPSE_LANG"] = "vi"
    vi_help = _run_native_js(["--help"], env=vi_env)
    assert vi_help.returncode == 0, vi_help.stderr
    assert "synapse-hub" in vi_help.stdout.lower()

    poison_env, marker = _make_poisoned_python_env(tmp_path)
    outputs = []
    for _ in range(3):
        r = _run_native_js(["version"], env=poison_env)
        assert r.returncode == 0, r.stderr
        outputs.append(r.stdout)
    assert outputs[0] == outputs[1] == outputs[2]
    assert not marker.exists()

def pytest_addoption(parser):
    """Enable testing individual CLI modules supplied by a mutation runner via -p."""
    parser.addoption("--native-module", action="append", default=[])


def test_positive_negative_boundary_cli_policy_units(request, tmp_path):
    root = REPO_ROOT
    modules = request.config.getoption("--native-module", default=[])
    if modules:
        # Load the supplied modules with the same relative requires as a packaged CLI.
        root = tmp_path
        shutil.copytree(REPO_ROOT / "bin", root / "bin")
        shutil.copy2(REPO_ROOT / "package.json", root)
        (root / "tests").mkdir()
        shutil.copy2(REPO_ROOT / "tests/test_native_linter_units.mjs", root / "tests")
        for module in modules:
            source = Path(module)
            dest = root / "bin" / ("lib" if source.parent.name == "lib" else "") / source.name
            assert dest.is_file() and source.suffix == ".js"
            shutil.copy2(source, dest)
    proc = subprocess.run([_require_node(), "--test", "tests/test_native_linter_units.mjs"],
                          cwd=root, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "positive native policy" in proc.stdout and "negative policy" in proc.stdout


@pytest.mark.parametrize("engine", ["native-js", "auto", "python"])
def test_cli_directory_policy_parity(tmp_path, engine):
    suite = tmp_path / "billing"
    suite.mkdir()
    config = tmp_path / "synapse.config.json"
    config.write_text(json.dumps({"infer_linter": {
        "overrides": [{"directory": "billing", "custom_assertion_patterns": ["invoice.receipt*"]}],
        "ignore_rules": {"billing": ["EXCESSIVE_HARD_DELAY"]}}}))
    target = suite / "checks.spec.ts"
    target.write_text("test('one', () => { page.click(); invoice.receiptOk() });\n"
                      "test('two', () => { page.click(); const verifyInvoice = 123 });\n"
                      "await page.waitForTimeout(5000);")
    cmd = [_require_node(), str(AGENT_QA_JS), "lint", str(suite), "--engine", engine]
    p = subprocess.run(cmd + ["--format", "json"], capture_output=True, text=True, timeout=10)
    assert p.returncode == 0, p.stderr
    assert [(d["type"], d["line"]) for d in json.loads(p.stdout)["all_defects"]] == [("FAKE_PASS_NO_ASSERTION", 2)]
    original = target.read_bytes()
    subprocess.run(cmd + ["--fix"], capture_output=True, timeout=10)
    assert original == target.read_bytes()
    config.write_text('{"infer_linter":{"custom_assertion_patterns":["*"]}}')
    assert subprocess.run(cmd, capture_output=True, timeout=10).returncode == 2


def test_native_positive_cli_root_with_multiple_scopes(tmp_path):
    (tmp_path / "synapse.config.json").write_text('{"infer_linter":{"custom_assertion_patterns":["localOk"]}}')
    suite = tmp_path / "helpers"
    suite.mkdir()
    (suite / "mock.ts").write_text("// test('not a test', () => {});\nclient.post('/x');")
    result = _run_native_js(["lint", str(suite), "--engine", "native-js", "--format", "json"])
    assert result.returncode == 0 and json.loads(result.stdout)["all_defects"] == []


@pytest.mark.parametrize("name", ["InvoiceTest.java", "OrderTests.cs"])
def test_native_engine_rejects_incomplete_managed_scan(tmp_path, name):
    (tmp_path / name).write_text("class Order {}")
    result = _run_native_js(["lint", str(tmp_path), "--engine", "native-js", "--format", "json"])
    assert result.returncode == 2 and "Python" in result.stderr

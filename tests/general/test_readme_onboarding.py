# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98).
# SPDX-License-Identifier: MIT
"""Protect the GitHub onboarding paths and their executable examples."""
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EDITIONS = ("README.md", "README.en.md")


def commands(body: str) -> list[str]:
    return re.findall(r"^`{3}(?:bash|ts)\n(.*?)^`{3}", body, re.M | re.S)


def broken_links(body: str, root: Path) -> list[str]:
    """These guides use explicit, ASCII named anchors for navigation."""
    anchors = re.findall(r'<a name="([^"]+)"></a>', body)
    broken = []
    for target in re.findall(r"\]\(([^)]*)\)", body):
        if target.startswith("https://"):
            continue
        if target.startswith("#"):
            valid = anchors.count(target[1:]) == 1
        else:
            valid = (root / target).exists() and bool(target)
        if not valid:
            broken.append(target)
    return broken


@pytest.mark.parametrize("name", EDITIONS, ids=["vietnamese", "english"])
def test_positive_onboarding(name):
    body = (ROOT / name).read_text(encoding="utf-8")
    assert not body.startswith("\ufeff")
    assert not broken_links(body, ROOT)
    assert re.findall(r"^### ([1-3])\. ", body, re.M) == ["1", "2", "3"]
    assert len(re.findall(r"\[!\[", body)) in (5, 6)
    assert not re.search(r"11(?:%2F|/)11|100% DoD|hero-banner|FAKE_PASS_NO_ASSERTION", body, re.I)
    version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    assert f"`v{version}`" in body
    assert f"@v{version}" in body
    for token in ("3 PASS", "8 SKIPPED", "6 PASS", "5 SKIPPED", "NO_ASSERTION_IN_TEST",
                  "EXCESSIVE_HARD_DELAY", "Configuration Only", "reports/perf/"):
        assert token in body
    demo = "synapse-demo.vi.webp" if name == "README.md" else "synapse-demo.webp"
    assert f"](https://raw.githubusercontent.com/TeeVee98/Synapse-Hub/main/docs/diagrams/{demo})" in body
    assert f"/blob/main/docs/diagrams/{demo})" in body
    assert b"ANIM" in (ROOT / "docs" / "diagrams" / demo).read_bytes()
    for term in ("NO_ELIGIBLE_FILES", "PARTIAL_VERIFICATION", "tools/list", "synapse_lint"):
        assert term in body
    examples = "".join(commands(body))
    for command in ("setup --target . --dry-run", "setup --target . --local-only --no-git-hook",
                    "init --profile standard --ci none --yes", "verify . --config .synapse.json",
                    "new my-tests --template playwright --profile starter", "lint ./tests",
                    "doctor", "export-excel -o cases.xlsx", "distill --file path/to/ci.log"):
        assert f"npx @teevee98/synapse-hub {command}\n" in examples
    assert "python tools/" not in body and "python3 tools/" not in body


def test_negative_invalid_link(tmp_path):
    assert broken_links("[Guide](missing.md) ![Demo](lost.svg)", tmp_path) == ["missing.md", "lost.svg"]


def test_boundary_empty_and_duplicate_anchor(tmp_path):
    body = '<a name="a"></a>' * 2 + "[empty](#) [ambiguous](#a) [missing](#b)"
    assert broken_links(body, tmp_path) == ["#", "#a", "#b"]


def test_cli_parity():
    vi, en = [(ROOT / name).read_text(encoding="utf-8") for name in EDITIONS]
    assert commands(vi) == commands(en)
    assert re.findall(r'<a name="([^"]+)"', vi) == re.findall(r'<a name="([^"]+)"', en)

    wiki = "https://github.com/TeeVee98/Synapse-Hub/wiki"

    def destinations(body: str, expected_wiki: str) -> list[str]:
        links = re.findall(r"\]\(([^)]*)\)", body)
        assert [url for url in links if url.startswith(wiki)] == [expected_wiki] * 2
        return [wiki if url == expected_wiki else url.replace(".en.md", ".md").replace(".vi.webp", ".webp")
                .replace("Synapse-Hub/vi/", "Synapse-Hub/") for url in links]

    assert destinations(vi, wiki) == destinations(en, wiki + "/Home-EN")
    for body in (vi, en):
        assert body.count("<details>") == body.count("</details>")
        assert body.count("```") % 2 == 0
        assert all("/" + flow in body for flow in
                   ("manual", "super-plan", "solo", "review", "teamwork", "ship", "debug"))


def test_cli_clean_pom(tmp_path):
    body = (ROOT / EDITIONS[1]).read_text(encoding="utf-8")
    bad, page, test = re.findall(r"^`{3}ts\n(.*?)^`{3}", body, re.M | re.S)
    assert "waitForTimeout(5000)" in bad
    assert "await expect(" in page and ".toBeVisible()" in page
    assert "await dashboard.expectReady()" in test
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages/DashboardPage.ts").write_text(page, encoding="utf-8")
    (tmp_path / "tests").mkdir()

    def invoke(*args, expected=0):
        result = subprocess.run(["node", str(ROOT / "bin/agent-qa.js"), *args], cwd=tmp_path,
                                capture_output=True, encoding="utf-8", errors="replace", timeout=60)
        assert result.returncode == expected, result.stdout + result.stderr
        return result.stdout

    spec = tmp_path / "tests/login.spec.ts"
    spec.write_text(bad, encoding="utf-8")
    report = invoke("lint", "./tests", expected=1)
    assert "EXCESSIVE_HARD_DELAY" in report and "NO_ASSERTION_IN_TEST" in report
    spec.write_text(test, encoding="utf-8")
    invoke("init", "--profile", "standard", "--ci", "none", "--yes")
    invoke("lint", ".")
    output = invoke("verify", ".", "--config", ".synapse.json")
    assert "[GATE 3]" in output and "Clean POM compliance" in output
    assert "6 PASS, 5 SKIPPED" in output
    implicit = invoke("verify", ".")
    assert "6 PASS, 5 SKIPPED" in implicit
    assert "100% DoD" not in implicit

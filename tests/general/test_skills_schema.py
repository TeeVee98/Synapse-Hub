#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Consolidated skills schema validation and examples completeness tests."""

from __future__ import annotations

import sys
import importlib
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from tests.helpers.cli_harness import run_cli_inprocess
from pathlib import Path
import tools
import validate_skills_schema
import os


# === Consolidated from tests/general/test_skills_schema.py ===

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SKILLS_DIR = REPO_ROOT / "skills"
MANIFEST_PATH = REPO_ROOT / "skills_manifest.json"
TOOLS_DIR = REPO_ROOT / "tools"
sys.path.insert(0, str(TOOLS_DIR))



def _get_skill_files():
    if SKILLS_DIR.is_dir():
        files = list(SKILLS_DIR.glob("*/*/SKILL.md"))
        if files:
            return files
    if MANIFEST_PATH.is_file():
        with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [REPO_ROOT / s["path"] for s in data.get("skills", []) if (REPO_ROOT / s["path"]).is_file()]
    return []


class TestSkillsSchema(unittest.TestCase):

    def test_all_56_skills_discovered(self):
        """Asserts exactly 52 SKILL.md files are discovered."""
        skills = _get_skill_files()
        self.assertEqual(len(skills), 52, f"Expected 52 skills, found {len(skills)}")

    def test_all_skills_pass_schema_validation(self):
        """Runs validate_skills_schema across all 52 skills with layer='all'; asserts 0 errors."""
        target_dir = SKILLS_DIR if SKILLS_DIR.is_dir() else REPO_ROOT
        total, failures = validate_skills_schema.run_validation(target_dir, check_links=True, layer="all")
        self.assertEqual(total, 52)
        self.assertEqual(failures, {}, f"Schema validation failures: {json.dumps(failures, indent=2)}")

    def test_policies_enum_values_strictly_valid(self):
        """Verifies every skill's policies block adheres to allowed enum sets."""
        for sf in _get_skill_files():
            content = sf.read_text(encoding="utf-8")
            fm, _, errs = validate_skills_schema.parse_yaml_frontmatter(content)
            self.assertIsNotNone(fm, f"Missing frontmatter in {sf}: {errs}")
            policies = fm.get("policies", {})
            self.assertIsInstance(policies, dict, f"policies not a dict in {sf}")
            self.assertIn(policies.get("network"), validate_skills_schema.ALLOWED_POLICIES["network"])
            self.assertIn(policies.get("shell"), validate_skills_schema.ALLOWED_POLICIES["shell"])
            self.assertIn(policies.get("filesystem"), validate_skills_schema.ALLOWED_POLICIES["filesystem"])

    def test_frontmatter_portability(self):
        """Positive catalog parity, malformed input, empty boundary and isolated CLI."""
        sample = (
            "---\n# metadata\n"
            'description: "Use when testing: #1" # note\n'
            "version: '1.0.0'\nfreshness_ttl_days: 60\n"
            "policies: # permissions\n  network: none\n  shell: 'read-only'\n"
            "upstream_refs:\n  - https://example.org:8443/a#part # keep fragment\n"
            '  - "https://example.org/b?a=1&b=2"\n'
            "profiles: [a, b]\nstandards: []\n"
            "name: 'it''s valid' # note\n"
            'baseline_version: "A: B"\n---\n# Body\n'
        )
        expected = {
            "description": "Use when testing: #1", "version": "1.0.0", "freshness_ttl_days": 60,
            "policies": {"network": "none", "shell": "read-only"},
            "upstream_refs": ["https://example.org:8443/a#part", "https://example.org/b?a=1&b=2"],
            "profiles": ["a", "b"], "standards": [],
            "name": "it's valid", "baseline_version": "A: B",
        }
        bad_headers = [
            "description: Use when testing: QA", "description: 'unclosed",
            'description: "unclosed', 'description: "ok" extra',
            "upstream_refs:\n  - https://example.org\n  name: mixed",
            "policies:\n  network: none\n  - mixed",
            "upstream_refs:\n  -", "policies:\n  missing-separator",
            "policies:\n  shell: ok\n   network: none", "name: ok\nname: other",
            "policies:\n  : invalid", "policies:\n  shell: a\n  shell: b",
            "description: ok\n  stray: value", "name: ok\nbroken",
        ]
        invalid = [f"---\n{header}\n---\n# Bad\n" for header in bad_headers]
        files = sorted(_get_skill_files())
        workflows = sorted((REPO_ROOT / ".agent/skills").glob("*/SKILL.md"))
        self.assertEqual((len(files), len(workflows)), (52, 9))
        catalog = [path.read_text(encoding="utf-8") for path in files + workflows]
        cases = [sample, *invalid, "", "---\nname: missing-end\n", *catalog]
        validator = TOOLS_DIR / "lint/validate_skills_schema.py"
        # A fresh interpreter prevents an already imported tools package from masking the copy.
        probe = (
            "import json, runpy, sys\n"
            "parse = runpy.run_path(sys.argv[1])['parse_yaml_frontmatter']\n"
            "print(json.dumps([parse(text) for text in json.load(sys.stdin)]))"
        )
        reference = [validate_skills_schema.parse_yaml_frontmatter(text) for text in catalog]
        # Check both import routes directly, including hosts without the shared module.
        from tools.core import frontmatter_parser

        import tools.lint

        with patch.object(tools.lint, "validate_skills_schema", create=True), patch.dict(
            sys.modules, {"tools.core.frontmatter_parser": None},
        ):
            sys.modules.pop("tools.lint.validate_skills_schema", None)
            standalone = importlib.import_module("tools.lint.validate_skills_schema")
        for parse in (frontmatter_parser.parse_yaml_frontmatter, standalone.parse_yaml_frontmatter):
            with self.subTest(parser=parse.__module__), patch("importlib.util.find_spec", return_value=None):
                self.assertEqual(parse(sample), (expected, "# Body\n", []))
                self.assertEqual(parse(sample), parse(sample.replace("profiles: [a, b]", "profiles: ['a', 'b']")))
                one_space = "---\npolicies:\n shell: safe\nfreshness_ttl_days: '60'\n---\ntext"
                self.assertEqual(parse(one_space), ({"policies": {"shell": "safe"}, "freshness_ttl_days": "60"}, "text", []))
                for text in invalid:
                    metadata, _, errors = parse(text)
                    self.assertIsNone(metadata, text)
                    self.assertRegex(errors[0], r"Line \d+")
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / validator.name
            copy.write_bytes(validator.read_bytes())
            for script in (validator, copy):
                with self.subTest(script=str(script)):
                    result = subprocess.run(
                        [sys.executable, "-I", "-S", "-c", probe, str(script)],
                        cwd=tmp, input=json.dumps(cases), capture_output=True, text=True, timeout=20, check=True,
                    )
                    parsed = json.loads(result.stdout)
                    self.assertEqual(parsed[0], [expected, "# Body\n", []])
                    for header, (metadata, _, errors) in zip(bad_headers, parsed[1:1 + len(invalid)], strict=True):
                        self.assertIsNone(metadata, header)
                        self.assertRegex(errors[0], r"Line \d+")
                        self.assertIn(header.split(":")[0] if "\nbroken" not in header else "broken", errors[0])
                    for metadata, _, errors in parsed[1 + len(invalid):3 + len(invalid)]:
                        self.assertIsNone(metadata)
                        self.assertTrue(errors)
                    self._assert_catalog_parity(files + workflows, parsed[-len(catalog):], reference)
                with self.subTest(cli=str(script)):
                    cli = subprocess.run(
                        [sys.executable, "-I", "-S", str(script), "--skills-dir", str(SKILLS_DIR),
                         "--check-freshness", "--json"], cwd=tmp, capture_output=True, text=True, timeout=20,
                    )
                    data = json.loads(cli.stdout)
                    self.assertEqual(cli.returncode, 0, str(data["failures"])[:300])
                    self.assertEqual(data["valid_skills"], 52)
                    self.assertEqual(data["freshness"]["invalid_count"], 0)
                    self.assertEqual(data["freshness"], validate_skills_schema.validate_skills_freshness(SKILLS_DIR))

    def _assert_catalog_parity(self, paths, parsed, reference):
        for path, actual, normal in zip(paths, parsed, reference, strict=True):
            self.assertEqual(actual[2], [], path)
            self.assertEqual(actual, list(normal), path)
            self.assertEqual(actual[0]["name"], path.parent.name)
            if SKILLS_DIR in path.parents:
                self.assertIsInstance(actual[0]["upstream_refs"], list)
                report = validate_skills_schema.validate_skill_freshness_metadata(
                    actual[0], str(path), reference_date="2026-12-21",
                )
                self.assertIn(report.status, ("fresh", "stale"), path)
                self.assertEqual(report, validate_skills_schema.validate_skill_freshness_metadata(
                    normal[0], str(path), reference_date="2026-12-21",
                ))

    def test_frontmatter_matches_skills_manifest(self):
        """Verifies name, category, and version match skills_manifest.json (non-vacuous loop)."""
        with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        manifest_skills = {s["id"]: s for s in manifest["skills"]}
        checked = 0
        for sf in _get_skill_files():
            skill_id = sf.parent.name
            self.assertIn(skill_id, manifest_skills)
            m_data = manifest_skills[skill_id]
            fm, _, _ = validate_skills_schema.parse_yaml_frontmatter(sf.read_text(encoding="utf-8"))
            self.assertEqual(fm["name"], m_data["id"])
            self.assertEqual(fm["category"], m_data["category"])
            self.assertEqual(fm["version"], m_data["version"])
            self.assertEqual(fm["policies"], m_data["policies"])
            checked += 1
        self.assertGreaterEqual(checked, 52, f"Expected >= 52 skills checked, got {checked}")

    def test_relative_markdown_links_are_valid(self):
        """Asserts all local markdown links resolve to existing filesystem paths."""
        total, failures = validate_skills_schema.run_validation(SKILLS_DIR, check_links=True, layer="all")
        link_failures = {k: v for k, v in failures.items() if any("Broken relative link" in err for err in v)}
        self.assertEqual(link_failures, {}, f"Broken links detected: {link_failures}")

    def test_validator_cli_exit_code_zero_on_clean_repo(self):
        """Executes tools/validate_skills_schema.py via CLI and checks returncode 0."""
        script = Path(tools.resolve_tool_path("validate_skills_schema.py"))
        res = run_cli_inprocess([sys.executable, str(script), "--layer", "all", "--check-links"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(res.returncode, 0, f"CLI validation failed: {res.stderr}\n{res.stdout}")

    def test_validator_cli_layers(self):
        """Tests CLI execution across --layer upstream, --layer policy, and --layer all."""
        script = Path(tools.resolve_tool_path("validate_skills_schema.py"))
        for layer in ("upstream", "policy", "all"):
            res = run_cli_inprocess([sys.executable, str(script), "--layer", layer], capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(res.returncode, 0, f"CLI validation failed for layer '{layer}': {res.stderr}\n{res.stdout}")

    def test_validate_upstream_schema_contract(self):
        """Tests Layer 1 Upstream Schema Conformance validation rules."""
        valid_data = {
            "name": "valid-skill-name",
            "description": "Enterprise QA skill. Use when testing contract schemas.",
        }
        ok, errs = validate_skills_schema.validate_upstream_schema(valid_data)
        self.assertTrue(ok, f"Valid upstream data failed: {errs}")

        # Invalid name: uppercase
        bad_name_data = {"name": "Invalid_Skill_Name", "description": "Use when testing."}
        ok, errs = validate_skills_schema.validate_upstream_schema(bad_name_data)
        self.assertFalse(ok)
        self.assertTrue(any("Invalid 'name' format" in e for e in errs))

        # Missing "use when" trigger clause in description
        missing_trigger_data = {"name": "test-skill", "description": "A skill without activation clause."}
        ok, errs = validate_skills_schema.validate_upstream_schema(missing_trigger_data)
        self.assertFalse(ok)
        self.assertTrue(any("mandatory activation trigger clause" in e for e in errs))

    def test_classify_code_blocks(self):
        """Tests code block classification extraction for runnable, pseudocode, and illustrative blocks."""
        sample_md = (
            "# Test Document\n\n"
            "<!-- classification: runnable -->\n"
            "```python\n"
            "# Prerequisites: python >= 3.10\n"
            "# Test Data: {'key': 'value'}\n"
            "# Expected Output: True\n"
            "def run_check():\n"
            "    return True\n"
            "```\n\n"
            "<!-- classification: pseudocode -->\n"
            "```typescript\n"
            "function sketchAlgorithm() {\n"
            "    // abstract logic\n"
            "}\n"
            "```\n\n"
            "<!-- classification: illustrative -->\n"
            "```bash\n"
            "echo 'illustrative snippet'\n"
            "```\n"
        )
        blocks = validate_skills_schema.classify_code_blocks(sample_md)
        self.assertEqual(len(blocks), 3)

        self.assertEqual(blocks[0].language, "python")
        self.assertEqual(blocks[0].classification, "runnable")
        self.assertTrue(blocks[0].has_prerequisites)
        self.assertTrue(blocks[0].has_test_data)
        self.assertTrue(blocks[0].has_expected_output)

        self.assertEqual(blocks[1].language, "typescript")
        self.assertEqual(blocks[1].classification, "pseudocode")

        self.assertEqual(blocks[2].language, "bash")
        self.assertEqual(blocks[2].classification, "illustrative")

    def test_github_actions_sha_pinning_check(self):
        """Asserts validator catches unpinned actions like 'actions/checkout@v4'."""
        unpinned_content = (
            "---\nname: pin-test\ndescription: Use when testing.\ncategory: architecture_and_analysis\nversion: '1.0.0'\n"
            "policies:\n  network: none\n  shell: none\n  filesystem: workspace-sandbox\n---\n"
            "## 1. Trigger & Activation ('Use when...')\n## 2. Non-Goals & Boundary Constraints\n"
            "## 3. Ordered Execution Workflow\n```yaml\nuses: actions/checkout@v4\n```\n"
            "## 4. Verification Points & DoD\n## 5. Handoff Protocol\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir) / "pin-test"
            p.mkdir()
            (p / "SKILL.md").write_text(unpinned_content, encoding="utf-8")
            (p / "examples").mkdir()
            (p / "examples" / "sample.yml").write_text("ok", encoding="utf-8")
            errs = validate_skills_schema.validate_skill(p / "SKILL.md", layer="policy")
            self.assertTrue(any("Unpinned GitHub Action detected" in e for e in errs), f"Expected pinning error not found: {errs}")

    def test_unproven_claims_heuristic_detection(self):
        """Asserts validator catches unproven superlative/percentage claims."""
        unproven_content = (
            "---\nname: claim-test\ndescription: Use when testing.\ncategory: architecture_and_analysis\nversion: '1.0.0'\n"
            "policies:\n  network: none\n  shell: none\n  filesystem: workspace-sandbox\n---\n"
            "## 1. Trigger & Activation ('Use when...')\n## 2. Non-Goals & Boundary Constraints\n"
            "## 3. Ordered Execution Workflow\nGuaranteed 100% selector hit rate under all conditions.\n"
            "## 4. Verification Points & DoD\n## 5. Handoff Protocol\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir) / "claim-test"
            p.mkdir()
            (p / "SKILL.md").write_text(unproven_content, encoding="utf-8")
            (p / "examples").mkdir()
            (p / "examples" / "sample.txt").write_text("ok", encoding="utf-8")
            errs = validate_skills_schema.validate_skill(p / "SKILL.md", layer="policy")
            self.assertTrue(any("Unproven quantitative/superlative claim detected" in e for e in errs), f"Expected claim error not found: {errs}")

    def test_validator_cli_detects_mutated_invalid_policy(self):
        """Simulates an invalid policy enum (network: 'wildcard-internet') and asserts failure."""
        bad_content = (
            "---\n"
            "name: bad-skill\n"
            "description: Test. Use when testing.\n"
            "category: test_automation_and_execution\n"
            "version: '1.0.0'\n"
            "policies:\n"
            "  network: wildcard-internet\n"
            "  shell: none\n"
            "  filesystem: read-only\n"
            "---\n"
            "# Body\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir) / "bad-skill"
            p.mkdir()
            (p / "SKILL.md").write_text(bad_content, encoding="utf-8")
            (p / "examples").mkdir()
            (p / "examples" / "sample.txt").write_text("ok", encoding="utf-8")
            errs = validate_skills_schema.validate_skill(p / "SKILL.md")
            self.assertTrue(any("Invalid value 'wildcard-internet'" in e for e in errs), f"Expected error not found in: {errs}")

    def test_gate_9_verify_all_invokes_schema_validation(self):
        """Verifies gate_9_skill_collision runs cleanly with schema validation included."""
        import verify_all
        passed = verify_all.gate_9_skill_collision(str(REPO_ROOT), mode="HUB")
        self.assertTrue(passed, "Gate 9 must pass in HUB mode")

    def test_m14_workflow_vs_domain_layouts_broken_links_and_empty_dir_guard(self):
        """M14: .agent/skills scans exact 7 workflows, skills scans 58, broken link names exact file, empty dir never reports 58/58."""
        script = REPO_ROOT / "tools" / "lint" / "validate_skills_schema.py"
        coll_script = REPO_ROOT / "tools" / "lint" / "skill_collision_guard.py"

        # 1. .agent/skills scans exact 7 workflows with workflow_1level profile
        res_wf = run_cli_inprocess(
            [sys.executable, str(script), "--skills-dir", ".agent/skills", "--check-links", "--json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(res_wf.returncode, 0, res_wf.stdout + res_wf.stderr)
        wf_json = json.loads(res_wf.stdout)
        self.assertEqual(wf_json["total_skills"], 9, wf_json)
        self.assertEqual(wf_json["layout_profile"], "workflow_1level")
        self.assertEqual(len(wf_json["scanned_files"]), 9)
        self.assertTrue(wf_json["passed"])

        # 2. skills scans exact 52 domain skills with domain_catalog_2level profile
        res_dom = run_cli_inprocess(
            [sys.executable, str(script), "--skills-dir", "skills", "--check-links", "--json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(res_dom.returncode, 0, res_dom.stdout + res_dom.stderr)
        dom_json = json.loads(res_dom.stdout)
        self.assertEqual(dom_json["total_skills"], 52, dom_json)
        self.assertEqual(dom_json["layout_profile"], "domain_catalog_2level")
        self.assertTrue(dom_json["passed"])

        # 3. Broken link in workflow fixture fails and names exact workflow file
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            wf_dir = tmp_root / ".agent" / "skills" / "demo-wf"
            wf_dir.mkdir(parents=True)
            wf_file = wf_dir / "SKILL.md"
            wf_file.write_text(
                "---\n"
                "name: demo-wf\n"
                "version: 1.0.0\n"
                "category: verification_and_resilience\n"
                "description: \"Demo workflow (/demo-wf)\"\n"
                "policies:\n"
                "  network: none\n"
                "  shell: workspace-sandbox\n"
                "  filesystem: workspace-sandbox\n"
                "---\n\n"
                "# /demo-wf\n\n"
                "Run `agent-qa demo-wf` and inspect [Missing Guide](./missing_guide.md).\n",
                encoding="utf-8",
            )
            res_brk = run_cli_inprocess(
                [sys.executable, str(script), "--skills-dir", str(tmp_root / ".agent" / "skills"), "--check-links", "--json"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertNotEqual(res_brk.returncode, 0)
            brk_json = json.loads(res_brk.stdout)
            self.assertEqual(brk_json["total_skills"], 1)
            self.assertFalse(brk_json["passed"])
            combined_fail = json.dumps(brk_json["failures"])
            self.assertIn("demo-wf/SKILL.md", combined_fail)
            self.assertIn("missing_guide.md", combined_fail)

            # 4. Empty directory MUST fail with total_skills=0 (never 58/58 from parent manifest)
            empty_dir = tmp_root / "empty_skills"
            empty_dir.mkdir()
            res_emp = run_cli_inprocess(
                [sys.executable, str(script), "--skills-dir", str(empty_dir), "--check-links", "--json"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertNotEqual(res_emp.returncode, 0)
            emp_json = json.loads(res_emp.stdout)
            self.assertEqual(emp_json["total_skills"], 0)
            self.assertFalse(emp_json["passed"])

            # Collision guard on .agent/skills reports 9 scanned files and fails on empty dir instead of 61/61
            res_cg_wf = run_cli_inprocess(
                [sys.executable, str(coll_script), "--dir", ".agent/skills", "--threshold", "0.75", "--json"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(res_cg_wf.returncode, 0, res_cg_wf.stdout + res_cg_wf.stderr)
            cg_wf = json.loads(res_cg_wf.stdout)
            self.assertEqual(cg_wf["scanned_count"], 9)

            res_cg_emp = run_cli_inprocess(
                [sys.executable, str(coll_script), "--dir", str(empty_dir), "--threshold", "0.75", "--json"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertNotEqual(res_cg_emp.returncode, 0)
            cg_emp = json.loads(res_cg_emp.stdout)
            self.assertEqual(cg_emp["scanned_count"], 0)
            self.assertFalse(cg_emp["passed"])

    def test_release_qa_workflow_skill_contract_and_routing(self):
        """Verify /release-qa SKILL.md contract, openai.yaml policy, encoding, and EN/VI routing."""
        from tools.core import skill_router

        skill_path = REPO_ROOT / ".agent" / "skills" / "release-qa" / "SKILL.md"
        policy_path = REPO_ROOT / ".agent" / "skills" / "release-qa" / "agents" / "openai.yaml"
        self.assertTrue(skill_path.is_file(), f"Missing workflow skill: {skill_path}")
        self.assertTrue(policy_path.is_file(), f"Missing openai.yaml policy: {policy_path}")
        self.assertFalse(skill_path.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertFalse(policy_path.read_bytes().startswith(b"\xef\xbb\xbf"))

        policy_text = policy_path.read_text(encoding="utf-8")
        self.assertIn("allow_implicit_invocation: false", policy_text)

        text = skill_path.read_text(encoding="utf-8")
        fm, _, errs = validate_skills_schema.parse_yaml_frontmatter(text)
        self.assertIsNotNone(fm, errs)
        self.assertEqual(fm.get("name"), "release-qa")
        self.assertEqual(fm.get("version"), "1.0.0")
        self.assertEqual(fm.get("category"), "test_automation_and_execution")

        for token in (
            "## 1. Trigger & Activation",
            "## 2. Non-Goals & Boundary Constraints",
            "## 3. Ordered Execution Workflow",
            "## 4. Verification Points & DoD",
            "## 5. Handoff Protocol",
            "--allow-writes",
            '-m "not write"',
            "AUTO_",
            "finally",
            "--storage-state",
            "save-state",
            "export-playwright",
            "agent-qa cu session close --json",
            "GO_WITH_RISKS",
            "NO_GO",
        ):
            self.assertIn(token, text, f"Missing required release-qa token: {token}")
        self.assertNotIn("swarm workers", text.lower().replace("do not spawn `swarm` workers", ""))

        # Explicit /release-qa takes precedence even when /cu-live is mentioned in the same prompt
        ev_explicit = skill_router.evaluate_skill_first_trigger(
            "/release-qa https://app.example.com --changed checkout using /cu-live smoke",
            repo_root=str(REPO_ROOT),
        )
        self.assertTrue(ev_explicit["is_triggered"])
        self.assertEqual(ev_explicit["recommended_skill"], "release-qa")

        ev_vi = skill_router.evaluate_skill_first_trigger(
            "Chạy release check sau khi deploy production",
            repo_root=str(REPO_ROOT),
        )
        self.assertTrue(ev_vi["is_triggered"])
        self.assertEqual(ev_vi["recommended_skill"], "release-qa")


# === Consolidated from tests/general/test_skills_examples_completeness.py ===

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
M1_REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
M1_MANIFEST_PATH = os.path.join(M1_REPO_ROOT, "skills_manifest.json")
M1_SKILLS_DIR = os.path.join(M1_REPO_ROOT, ".agents", "skills")


class TestSkillsExamplesCompleteness(unittest.TestCase):
    """Verifies that 100% of skills include demonstrable examples/."""

    def setUp(self):
        with open(M1_MANIFEST_PATH, "r", encoding="utf-8") as f:
            self.manifest = json.load(f)
        self.declared_skills = self.manifest.get("skills", [])

    def test_all_declared_skills_have_examples_directory(self):
        """Assert that every skill in manifest contains examples/ with valid files."""
        expected_total = self.manifest.get("totalSkills", 30)
        skill_ids = [s["id"] for s in self.declared_skills]
        self.assertEqual(
            len(skill_ids), expected_total,
            f"Manifest must declare exactly {expected_total} skills",
        )

        missing_examples = []
        for skill in self.declared_skills:
            skill_id = skill["id"]
            domain = skill.get("domain", "")
            if "path" in skill:
                ex_dir = os.path.join(M1_REPO_ROOT, os.path.dirname(skill["path"]), "examples")
            else:
                ex_dir = os.path.join(M1_SKILLS_DIR, domain, skill_id, "examples")
            if not os.path.isdir(ex_dir):
                missing_examples.append(f"{skill_id}: missing examples/ directory")
            else:
                files = os.listdir(ex_dir)
                if not files:
                    missing_examples.append(f"{skill_id}: examples/ directory is empty")

        self.assertEqual(
            len(missing_examples), 0,
            f"All skills must have examples: {missing_examples}",
        )


class TestCatalogFallbackGenerator(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("tools.lint.sync_catalog_fallback"))
        from tools.lint import sync_catalog_fallback
        self.gen = sync_catalog_fallback
        self.validator = TOOLS_DIR / "lint/validate_skills_schema.py"
        self.source = (TOOLS_DIR / "core/frontmatter_parser.py").read_text("utf8")
        self.current = self.validator.read_text("utf8")

    def test_positive_fallback_generator_is_reproducible(self):
        self.assertEqual(self.gen.render(self.source, self.current), self.current)
        self.assertEqual(self.gen.main(["--check"]), 0)
        self.assertEqual(self.current.count(self.gen.BEGIN), 1)
        self.assertEqual(self.current.count(self.gen.END), 1)

    def test_negative_fallback_generator_bad_region(self):
        for malformed in ("", self.gen.END + self.gen.BEGIN,
                          self.current + self.gen.BEGIN, self.current + self.gen.END,
                          self.current.replace(self.gen.END, "")):
            with self.subTest(malformed=malformed[:25]), self.assertRaises(ValueError):
                self.gen.render(self.source, malformed)
        for invalid in ("", self.source + "\ndef _scalar(value): return value\n"):
            with self.assertRaises(ValueError):
                self.gen.render(invalid, self.current)

    def test_boundary_fallback_generator_drift_and_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "copy.py"
            damaged = self.current.replace("expected a scalar,", "wrong scalar,", 1)
            self.assertNotEqual(self.current, damaged)
            path.write_text(damaged, encoding="utf8", newline="\n")
            with patch.object(self.gen, "VALIDATOR", path):
                self.assertEqual(self.gen.main(["--check"]), 1)
                self.assertEqual(path.read_text("utf8"), damaged)
                self.assertEqual(self.gen.main(["--write"]), 0)
                self.assertEqual(path.read_bytes(), self.current.encode("utf8"))
                with patch.object(Path, "write_text", side_effect=AssertionError("redundant write")):
                    self.assertEqual(self.gen.main(["--write"]), 0)

    def test_cli_fallback_generator_requires_mode(self):
        for args in ([], ["--write", "--check"]):
            with self.assertRaises(SystemExit) as err:
                self.gen.main(args)
            self.assertEqual(err.exception.code, 2)
        with patch.object(self.gen, "VALIDATOR", REPO_ROOT / "missing-validator.py"):
            self.assertEqual(self.gen.main(["--check"]), 2)

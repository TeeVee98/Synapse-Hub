#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Consolidated Super-Plan and context engineering contract tests."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from tools.orchestration.worktree_manager import create_directory_link, link_shared_dependencies
from tools.context.polyglot_ast_parser import (
    detect_language,
    parse_polyglot_signatures,
    parse_json_structural_anchors,
    parse_yaml_structural_anchors,
    parse_dockerfile_structural_anchors,
    parse_shell_structural_anchors,
)
from tests.helpers.cli_harness import run_cli_inprocess
from tools.context.call_graph_indexer import (
    get_or_build_call_graph
)
from tools.lint.plan_schema_sentinel import (
    validate_rollback_hook_safety,
    scan_undeclared_couplings
)
from tools.design.plan_harvester import (
    calibrate_plan_against_git
)


# === Consolidated from tests/context/test_perfection_10.py ===

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)



class TestPerfection10Battery(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    # 1. POSITIVE SCENARIOS

    def test_tc01_worktree_link_directory_creation(self):
        """TC-01: Directory link creates a usable target link pointing to source directory."""
        src = os.path.join(self.temp_dir, "src_deps")
        dst = os.path.join(self.temp_dir, "dst_deps")
        os.makedirs(src, exist_ok=True)
        with open(os.path.join(src, "pkg.txt"), "w", encoding="utf-8") as f:
            f.write("test-package-content")

        with patch("os.symlink", wraps=os.symlink) as mock_sym:
            success, link_type = create_directory_link(src, dst)
            self.assertTrue(success)
            if sys.platform == "win32":
                self.assertIn(link_type, ("symlink", "junction"))
            else:
                self.assertEqual(link_type, "symlink")
            mock_sym.assert_called_once_with(src, dst, target_is_directory=True)

        self.assertTrue(os.path.exists(dst))
        with open(os.path.join(dst, "pkg.txt"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "test-package-content")

    def test_tc01_windows_ntfs_junction_success(self):
        """TC-01b: On Windows when symlink fails, uses NTFS Junction via _winapi."""
        src = os.path.join(self.temp_dir, "src_win")
        dst = os.path.join(self.temp_dir, "dst_win")

        mock_winapi = MagicMock()
        mock_winapi.CreateJunction = MagicMock()

        with patch("os.symlink", side_effect=OSError(1314, "Privilege not held")), \
             patch("sys.platform", "win32"), \
             patch.dict("sys.modules", {"_winapi": mock_winapi}):
            success, link_type = create_directory_link(src, dst)
            self.assertTrue(success)
            self.assertEqual(link_type, "junction")
            mock_winapi.CreateJunction.assert_called_once_with(os.path.abspath(src), os.path.abspath(dst))

    def test_tc01_windows_mklink_fallback(self):
        """TC-01c: On Windows when _winapi fails, fallbacks to cmd.exe mklink /J."""
        src = os.path.join(self.temp_dir, "src_mklink")
        dst = os.path.join(self.temp_dir, "dst_mklink")

        mock_proc = MagicMock()
        mock_proc.returncode = 0

        with patch("os.symlink", side_effect=OSError), \
             patch("sys.platform", "win32"), \
             patch.dict("sys.modules", {"_winapi": None}), \
             patch("subprocess.run", return_value=mock_proc) as mock_subp:
            success, link_type = create_directory_link(src, dst)
            self.assertTrue(success)
            self.assertEqual(link_type, "junction")
            mock_subp.assert_called_once_with(
                ["cmd", "/c", "mklink", "/J", os.path.abspath(dst), os.path.abspath(src)],
                capture_output=True,
                text=True,
                timeout=5.0
            )

    def test_tc01_link_failure_returns_none(self):
        """TC-01d: When all linking mechanisms fail, returns (False, 'none')."""
        src = os.path.join(self.temp_dir, "src_fail")
        dst = os.path.join(self.temp_dir, "dst_fail")

        with patch("os.symlink", side_effect=OSError), \
             patch("sys.platform", "linux"):
            success, link_type = create_directory_link(src, dst)
            self.assertFalse(success)
            self.assertEqual(link_type, "none")

    def test_tc02_json_hierarchical_keypath_anchors(self):
        """TC-02: JSON parser bóc tách key-path phân cấp, line numbers và gán AST Structural Anchors."""
        json_file = os.path.join(self.temp_dir, "app.config.json")
        sample_json = json.dumps({
            "service": "api",
            "database": {
                "host": "localhost",
                "pool": {
                    "max_connections": 20
                }
            }
        }, indent=2)
        with open(json_file, "w", encoding="utf-8") as f:
            f.write(sample_json)

        # Parse qua entrypoint chính parse_polyglot_signatures
        res = parse_polyglot_signatures(json_file)
        self.assertTrue(res["exists"])
        self.assertEqual(res["language"], "json")

        symbols = res["symbols"]
        names = [s["name"] for s in symbols]
        self.assertEqual(names, ["service", "database", "database.host", "database.pool", "database.pool.max_connections"])

        # Validate line numbers and formatted anchors
        service_sym = symbols[0]
        self.assertEqual(service_sym["line"], 2)
        self.assertEqual(service_sym["end_line"], 2)
        self.assertEqual(service_sym["kind"], "keypath")
        self.assertEqual(service_sym["anchor"], "[AST: service | L2-L2]")

        pool_sym = next(s for s in symbols if s["name"] == "database.pool.max_connections")
        self.assertEqual(pool_sym["line"], 6)
        self.assertEqual(pool_sym["anchor"], "[AST: database.pool.max_connections | L6-L6]")

    def test_tc03_yaml_hierarchical_keypath_anchors(self):
        """TC-03: YAML parser bóc tách key-path theo thụt dòng, bỏ qua comments và empty lines."""
        yaml_file = os.path.join(self.temp_dir, "pipeline.yml")
        sample_yaml = """
# Header comment
name: CI Pipeline

# Blank and comment lines
jobs:
  build:
    # Build stage configuration
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
"""
        with open(yaml_file, "w", encoding="utf-8") as f:
            f.write(sample_yaml)

        res = parse_polyglot_signatures(yaml_file)
        self.assertTrue(res["exists"])
        self.assertEqual(res["language"], "yaml")

        symbols = res["symbols"]
        names = [s["name"] for s in symbols]
        self.assertIn("name", names)
        self.assertIn("jobs", names)
        self.assertIn("jobs.build", names)
        self.assertIn("jobs.build.runs-on", names)

        # Validate exact line numbers reflecting comments & empty lines
        name_sym = next(s for s in symbols if s["name"] == "name")
        self.assertEqual(name_sym["line"], 3)
        self.assertEqual(name_sym["anchor"], "[AST: name | L3-L3]")

        runs_on_sym = next(s for s in symbols if s["name"] == "jobs.build.runs-on")
        self.assertEqual(runs_on_sym["line"], 9)
        self.assertEqual(runs_on_sym["anchor"], "[AST: jobs.build.runs-on | L9-L9]")

        # Test comment-only and empty lines specifically
        empty_comment_yaml = "\n# Only comment 1\n\n# Only comment 2\n   \n"
        syms_empty = parse_yaml_structural_anchors(empty_comment_yaml, "empty.yml")
        self.assertEqual(syms_empty, [])

    def test_tc04_dockerfile_stages_and_directives(self):
        """TC-04: Dockerfile parser trích xuất stage names và directives với line numbers chính xác."""
        dockerfile_path = os.path.join(self.temp_dir, "Dockerfile")
        dockerfile = """
# Base image comment
FROM python:3.10-slim AS builder
WORKDIR /app
RUN pip install poetry

# Production runner stage
FROM python:3.10-slim AS runner
WORKDIR /app
COPY --from=builder /app /app
EXPOSE 8080
"""
        with open(dockerfile_path, "w", encoding="utf-8") as f:
            f.write(dockerfile)

        res = parse_polyglot_signatures(dockerfile_path)
        self.assertTrue(res["exists"])
        self.assertEqual(res["language"], "dockerfile")

        symbols = res["symbols"]
        names = [s["name"] for s in symbols]
        self.assertIn("STAGE:builder", names)
        self.assertIn("builder.WORKDIR:/app", names)
        self.assertIn("builder.RUN:pip_install_poetry", names)
        self.assertIn("STAGE:runner", names)
        self.assertIn("runner.EXPOSE:8080", names)

        stage_builder = next(s for s in symbols if s["name"] == "STAGE:builder")
        self.assertEqual(stage_builder["line"], 3)
        self.assertEqual(stage_builder["kind"], "stage")

        stage_runner = next(s for s in symbols if s["name"] == "STAGE:runner")
        self.assertEqual(stage_runner["line"], 8)

        # Test empty lines and comments only
        empty_docker = "\n# Just comment\n\n   \n"
        self.assertEqual(parse_dockerfile_structural_anchors(empty_docker, "Dockerfile"), [])

    def test_tc05_shell_function_anchors(self):
        """TC-05: Shell script parser bóc tách function signatures với line numbers chính xác."""
        sh_file = os.path.join(self.temp_dir, "deploy.sh")
        sh_script = """
#!/usr/bin/env bash
# Script comment
function setup_environment() {
    echo "setup"
}

# Cleanup utility
cleanup_worktrees() {
    echo "cleanup"
}
"""
        with open(sh_file, "w", encoding="utf-8") as f:
            f.write(sh_script)

        res = parse_polyglot_signatures(sh_file)
        self.assertTrue(res["exists"])
        self.assertEqual(res["language"], "shell")

        symbols = res["symbols"]
        names = [s["name"] for s in symbols]
        self.assertEqual(names, ["function:setup_environment", "function:cleanup_worktrees"])

        fn_setup = symbols[0]
        self.assertEqual(fn_setup["line"], 4)
        self.assertEqual(fn_setup["kind"], "function")
        self.assertEqual(fn_setup["anchor"], "[AST: function:setup_environment | L4-L4]")

        fn_cleanup = symbols[1]
        self.assertEqual(fn_cleanup["line"], 9)
        self.assertEqual(fn_cleanup["anchor"], "[AST: function:cleanup_worktrees | L9-L9]")

        # Test comments and blanks only
        empty_sh = "\n# Only comment\n\n   \n"
        self.assertEqual(parse_shell_structural_anchors(empty_sh, "empty.sh"), [])

    def test_tc06_ai_bridge_cache_anchor_parity(self):
        """TC-06: Tất cả các file AI Bridge đều đồng bộ ROOT-PREFIX anchor và Cursor alwaysApply."""
        claude_path = os.path.join(_REPO_ROOT, "CLAUDE.md")
        cursor_mdc_path = os.path.join(_REPO_ROOT, ".cursor", "rules", "synapse-qa.mdc")
        windsurf_path = os.path.join(_REPO_ROOT, ".windsurfrules")

        with open(claude_path, "r", encoding="utf-8") as f:
            self.assertIn("[CACHE-ANCHOR: ROOT-PREFIX-v4.8]", f.read())

        with open(cursor_mdc_path, "r", encoding="utf-8") as f:
            content = f.read()
            self.assertIn("[CACHE-ANCHOR: ROOT-PREFIX-v4.8]", content)
            self.assertIn("alwaysApply: true", content)

        with open(windsurf_path, "r", encoding="utf-8") as f:
            self.assertIn("[CACHE-ANCHOR: ROOT-PREFIX-v4.8]", f.read())

    # 2. NEGATIVE SCENARIOS

    def test_tc07_negative_nonexistent_file_parsing(self):
        """Negative: Trích xuất signature trên file không tồn tại trả về exists=False an toàn."""
        res = parse_polyglot_signatures(os.path.join(self.temp_dir, "nonexistent.json"))
        self.assertFalse(res["exists"])
        self.assertEqual(res["signatures"], [])

    def test_tc08_negative_link_destination_already_exists(self):
        """Negative: Worktree link bỏ qua an toàn nếu destination directory đã tồn tại."""
        src = os.path.join(self.temp_dir, "src_dup")
        dst = os.path.join(self.temp_dir, "dst_dup")
        os.makedirs(src, exist_ok=True)
        os.makedirs(dst, exist_ok=True)

        res = link_shared_dependencies(self.temp_dir, self.temp_dir)
        self.assertIsInstance(res, dict)
        self.assertTrue(res.get("symlink_success"))

    # 3. BOUNDARY SCENARIOS

    def test_tc09_boundary_empty_json_and_yaml(self):
        """Boundary: Parse file JSON và YAML rỗng không gây crash hay unhandled exception."""
        syms_json = parse_json_structural_anchors("{}", "empty.json")
        self.assertEqual(syms_json, [])

        syms_yaml = parse_yaml_structural_anchors("", "empty.yml")
        self.assertEqual(syms_yaml, [])

    def test_tc10_language_detection_extended(self):
        """Boundary: detect_language nhận diện chính xác các định dạng mới mở rộng."""
        self.assertEqual(detect_language("package.json"), "json")
        self.assertEqual(detect_language("workflow.yml"), "yaml")
        self.assertEqual(detect_language("setup.sh"), "shell")
        self.assertEqual(detect_language("Dockerfile.prod"), "dockerfile")
        self.assertEqual(detect_language("unknown.bin"), "unknown")


# === Consolidated from tests/context/test_super_plan_10_perfection.py ===

class TestSuperPlan10Perfection(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    # =========================================================================
    # 1. POSITIVE SCENARIOS
    # =========================================================================

    def test_positive_polyglot_typescript_extraction(self):
        """Validates TS class, interface, type, decorators, and function parsing with AST anchors."""
        ts_code = """
        // Comment containing fake class FakeClass
        export interface UserDTO {
            id: string;
            email: string;
        }

        @Injectable()
        export class UserService {
            @Get('/user/:id')
            async getUserById(id: string): Promise<UserDTO> {
                const s = "class FakeInString";
                return { id, email: "test@example.com" };
            }
        }

        export const calculateScore = async (points: number, multiplier: number) => {
            return points * multiplier;
        };
        """
        ts_file = os.path.join(self.temp_dir, "service.ts")
        with open(ts_file, "w", encoding="utf-8") as f:
            f.write(ts_code)

        res = parse_polyglot_signatures(ts_file)
        self.assertTrue(res["exists"])
        self.assertEqual(res["language"], "typescript")
        symbols = {s["name"]: s for s in res["symbols"]}

        self.assertIn("UserDTO", symbols)
        self.assertEqual(symbols["UserDTO"]["kind"], "interface")
        self.assertIn("[AST: UserDTO |", symbols["UserDTO"]["anchor"])

        self.assertIn("UserService", symbols)
        self.assertEqual(symbols["UserService"]["kind"], "class")

        self.assertIn("calculateScore", symbols)
        self.assertEqual(symbols["calculateScore"]["kind"], "function")

        # Verify comment/string was sanitized and did not create fake symbols
        self.assertNotIn("FakeClass", symbols)
        self.assertNotIn("FakeInString", symbols)

    def test_positive_polyglot_java_and_groovy_extraction(self):
        """Validates Java and Groovy method/class parsing with annotations."""
        java_code = """
        package com.synapse.hub;

        @RestController
        public class OrderService {
            @Override
            public void init() {}

            @Transactional(readOnly = true)
            public OrderResult processOrder(OrderDTO order, boolean expedite) {
                return new OrderResult();
            }

            @Test public void testSameLine() {}
        }
        """
        j_file = os.path.join(self.temp_dir, "OrderService.java")
        with open(j_file, "w", encoding="utf-8") as f:
            f.write(java_code)

        res_j = parse_polyglot_signatures(j_file)
        self.assertTrue(res_j["exists"])
        self.assertEqual(res_j["language"], "java")
        names_j = [s["name"] for s in res_j["symbols"]]
        self.assertIn("OrderService", names_j)
        self.assertIn("processOrder", names_j)
        self.assertIn("testSameLine", names_j)
        self.assertIn("init", names_j)

    def test_positive_python_typed_ast_extraction(self):
        """Validates Python typed function and method AST parsing."""
        py_code = """
        def compute_tax(income: float, rate: float = 0.2) -> float:
            return income * rate

        class BillingEngine:
            def charge(self, user_id: str, amount: float) -> bool:
                return True
        """
        py_file = os.path.join(self.temp_dir, "billing.py")
        with open(py_file, "w", encoding="utf-8") as f:
            f.write(py_code)

        res = parse_polyglot_signatures(py_file)
        self.assertTrue(res["exists"])
        symbols = {s["name"]: s for s in res["symbols"]}
        self.assertIn("compute_tax", symbols)
        self.assertIn("income: float", symbols["compute_tax"]["signature"])
        self.assertIn("-> float", symbols["compute_tax"]["signature"])
        self.assertIn("BillingEngine.charge", symbols)

        groovy_code = """
        class KatalonHelper {
            def clickElement(String testId, int timeout) {
                println testId
            }
        }
        """
        g_file = os.path.join(self.temp_dir, "KatalonHelper.groovy")
        with open(g_file, "w", encoding="utf-8") as f:
            f.write(groovy_code)

        res_g = parse_polyglot_signatures(g_file)
        self.assertTrue(res_g["exists"])
        self.assertEqual(res_g["language"], "groovy")
        names_g = [s["name"] for s in res_g["symbols"]]
        self.assertIn("KatalonHelper", names_g)
        self.assertIn("clickElement", names_g)

    def test_positive_call_graph_cached_fan_in(self):
        """Validates Call Graph indexing, persistent disk cache, and fast retrieval."""
        cache_dir = os.path.join(self.temp_dir, ".cache")
        # Build index in temp directory with sample files
        f1 = os.path.join(self.temp_dir, "module_a.py")
        f2 = os.path.join(self.temp_dir, "module_b.py")
        with open(f1, "w", encoding="utf-8") as fh:
            fh.write("def helper():\n    return 42\n")
        with open(f2, "w", encoding="utf-8") as fh:
            fh.write("from module_a import helper\ndef run():\n    return helper()\n")

        # First build: populates cache
        graph = get_or_build_call_graph(self.temp_dir, cache_dir=cache_dir)
        self.assertEqual(graph.get_fan_in("module_a.py"), 1)
        self.assertEqual(graph.get_dependents("module_a.py"), ["module_b.py"])

        cache_file = os.path.join(cache_dir, "call_graph_index.json")
        self.assertTrue(os.path.isfile(cache_file))

        # Second load: loads directly from cache
        cached_graph = get_or_build_call_graph(self.temp_dir, cache_dir=cache_dir)
        self.assertEqual(cached_graph.get_fan_in("module_a.py"), 1)

    def test_positive_safe_rollback_hook_accepted(self):
        """Validates that safe rollback hooks (git checkout, python script, npm) are accepted."""
        safe_hooks = [
            "git checkout -- tools/core/agent_runner.py",
            "python3 -c 'print(1)'",
            "pytest tests/test_feature.py",
            "git restore --staged tests/test_feature.py",
            "shutil_cleanup.sh"
        ]
        # Create dummy executable for custom script
        dummy_script = os.path.join(self.temp_dir, "cleanup.sh")
        with open(dummy_script, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\necho done\n")
        os.chmod(dummy_script, 0o755)

        for hook in safe_hooks:
            if "cleanup.sh" in hook:
                hook = dummy_script
            safe, reason = validate_rollback_hook_safety(hook)
            self.assertTrue(safe, f"Safe hook '{hook}' was rejected: {reason}")

    def test_positive_deep_semantic_drift_exact_match(self):
        """Validates 0% semantic drift when implemented arity and types match planned contract."""
        py_file = os.path.join(self.temp_dir, "feature.py")
        with open(py_file, "w", encoding="utf-8") as f:
            f.write("def process_transaction(user_id: str, amount: float) -> bool:\n    return True\n")

        plan = f"""
        ## 1. Affected Files
        | `[MODIFY]` | `{py_file}` (AST: process_transaction | L1-L3) | Feature |

        ## 2. Interface Signatures
        ```python
        def process_transaction(user_id: str, amount: float) -> bool:
            pass
        ```
        """
        calib = calibrate_plan_against_git(plan, repo_root=self.temp_dir)
        self.assertEqual(calib["semantic_drift_ratio"], 0.0)
        self.assertEqual(calib["semantic_accuracy_score"], 1.0)
        self.assertEqual(len(calib["drifted_symbols"]), 0)

    # =========================================================================
    # 2. NEGATIVE SCENARIOS
    # =========================================================================

    def test_negative_dangerous_rollback_hook_rejected(self):
        """Validates that destructive rollback commands are blocked."""
        dangerous_hooks = [
            "rm -rf /",
            "rm -rf /*",
            "rm -rf ~/.ssh",
            "rm -rf $HOME/data",
            ":(){ :|:& };:",
            "mkfs /dev/sda1",
            "chmod -R 777 /",
            "git reset --hard HEAD",
            "rm -rf .git"
        ]
        for hook in dangerous_hooks:
            safe, reason = validate_rollback_hook_safety(hook)
            self.assertFalse(safe, f"Dangerous hook '{hook}' was incorrectly accepted!")
            self.assertIn("Dangerous command pattern detected", reason)

    def test_negative_missing_binary_rollback_hook_rejected(self):
        """Validates that rollback hook with non-existent binary is rejected."""
        hook = "non_existent_binary_xyz123 --clean"
        safe, reason = validate_rollback_hook_safety(hook)
        self.assertFalse(safe)
        self.assertIn("not found on system PATH", reason)

    def test_negative_hidden_state_mutation_in_parallel_detected(self):
        """Validates that mutating global or env state in a [PARALLEL_OK] node fails validation."""
        parallel_block_with_env_mutation = """
        ### Milestone 1: Parallel Worker [PARALLEL_OK]
        - Node ID: `M1` | depends_on: `[]`
        - Compute Tier: [Model: Flash]
        - Write Set: ['worker.py']
        os.environ['GLOBAL_AUTH_TOKEN'] = 'secret'
        Circuit Breaker: Max Fix Attempts: 2 | Rollback: git checkout -- worker.py
        """
        issues = scan_undeclared_couplings(parallel_block_with_env_mutation, node_id="M1")
        self.assertTrue(len(issues) > 0)
        self.assertIn("Hidden State Mutation", issues[0])
        self.assertIn("os.environ", issues[0])

    def test_negative_deep_semantic_arity_drift_detected(self):
        """Validates that arity mismatch (planned 2 params, implemented 4 params) is flagged as drift."""
        py_file = os.path.join(self.temp_dir, "divergent.py")
        with open(py_file, "w", encoding="utf-8") as f:
            f.write("def calculate_tax(amount: float, rate: float, country: str, discount: float):\n    return 0.0\n")

        plan = """
        ## 1. Affected Files
        | `[MODIFY]` | `divergent.py` (AST: calculate_tax | L1-L3) | Tax |

        ## 2. Interface Signatures
        ```python
        def calculate_tax(amount: float, rate: float) -> float:
            pass
        ```
        """
        calib = calibrate_plan_against_git(plan, repo_root=self.temp_dir)
        self.assertGreater(calib["semantic_drift_ratio"], 0.0)
        self.assertTrue(any("arity drift" in s for s in calib["drifted_symbols"]))

    # =========================================================================
    # 3. BOUNDARY SCENARIOS
    # =========================================================================

    def test_boundary_empty_and_comments_only_files(self):
        """Validates polyglot AST parser gracefully handles empty or comments-only files."""
        empty_file = os.path.join(self.temp_dir, "empty.py")
        with open(empty_file, "w", encoding="utf-8") as f:
            f.write("")
        res_empty = parse_polyglot_signatures(empty_file)
        self.assertTrue(res_empty["exists"])
        self.assertEqual(len(res_empty["signatures"]), 0)

        comments_file = os.path.join(self.temp_dir, "comments.ts")
        with open(comments_file, "w", encoding="utf-8") as f:
            f.write("// only comments here\n/* and multi-line */\n")
        res_comments = parse_polyglot_signatures(comments_file)
        self.assertTrue(res_comments["exists"])
        self.assertEqual(len(res_comments["signatures"]), 0)

    def test_boundary_unknown_extension_and_non_existent_file(self):
        """Validates unknown extension returns empty symbols without throwing."""
        txt_file = os.path.join(self.temp_dir, "notes.txt")
        with open(txt_file, "w", encoding="utf-8") as f:
            f.write("Some notes def func(): pass")
        res_txt = parse_polyglot_signatures(txt_file)
        self.assertEqual(res_txt["language"], "unknown")
        self.assertEqual(len(res_txt["signatures"]), 0)

        res_none = parse_polyglot_signatures(os.path.join(self.temp_dir, "does_not_exist.py"))
        self.assertFalse(res_none["exists"])

    def test_boundary_empty_rollback_hook(self):
        """Validates empty string rollback hook is rejected."""
        safe, reason = validate_rollback_hook_safety("")
        self.assertFalse(safe)
        self.assertIn("cannot be empty", reason)

    # =========================================================================
    # 4. CLI SCENARIOS
    # =========================================================================

    def test_cli_polyglot_parser_json_output(self):
        """Runs polyglot_ast_parser.py CLI with --json."""
        cmd = [
            sys.executable,
            "tools/context/polyglot_ast_parser.py",
            "--file", "tools/context/polyglot_ast_parser.py",
            "--json"
        ]
        res = run_cli_inprocess(cmd, capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, f"CLI failed: {res.stderr}")
        data = json.loads(res.stdout)
        self.assertTrue(data["exists"])
        self.assertEqual(data["language"], "python")
        self.assertGreater(len(data["signatures"]), 3)

    def test_cli_call_graph_indexer_json_output(self):
        """Runs call_graph_indexer.py CLI with --file and --json."""
        cmd = [
            sys.executable,
            "tools/context/call_graph_indexer.py",
            "--file", "tools/core/verify_all.py",
            "--json"
        ]
        res = run_cli_inprocess(cmd, capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, f"CLI failed: {res.stderr}")
        data = json.loads(res.stdout)
        self.assertEqual(data["target"], "tools/core/verify_all.py")
        self.assertGreater(data["fan_in"], 0)
        self.assertIn("dependents", data)

    def test_positive_symbol_extraction_ignores_prose_words(self):
        """Prose containing 'interface and' or 'class is' must not pollute planned_symbols or drifted_symbols."""
        py_file = os.path.join(self.temp_dir, "order.py")
        with open(py_file, "w", encoding="utf-8") as f:
            f.write("class OrderService:\n    pass\n\ndef process(x: int) -> bool:\n    return True\n")

        plan = f"""
        ## 1. Affected Files
        | `[MODIFY]` | `{py_file}` | Order service |

        Keep the interface and implementation aligned so the class is verified.
        A function should remain clean and a def note in prose must be ignored.

        ## 2. Interface Signatures
        ```python
        class OrderService:
            pass

        def process(x: int) -> bool:
            pass
        ```
        """
        calib = calibrate_plan_against_git(plan, repo_root=self.temp_dir)
        self.assertEqual(calib["planned_symbols"], ["process", "OrderService"])
        self.assertEqual(calib["drifted_symbols"], [])
        self.assertEqual(calib["semantic_drift_ratio"], 0.0)

    def test_negative_symbol_extraction_ignores_comments_in_code_blocks(self):
        """Comments inside fenced code blocks must not be extracted as planned symbols."""
        plan = """
        ## 2. Interface Signatures
        ```python
        # class FakeComment
        # def fake_fn(a):
        ```
        ```ts
        // interface FakeInterface
        // function fakeTsFn() {}
        ```
        """
        calib = calibrate_plan_against_git(plan, repo_root=self.temp_dir)
        self.assertEqual(calib["planned_symbols"], [])
        self.assertEqual(calib["drifted_symbols"], [])
        self.assertEqual(calib["semantic_drift_ratio"], 0.0)

    def test_boundary_empty_and_prose_only_plan_no_symbols(self):
        """Empty or prose-only plans yield empty planned_symbols, drifted_symbols, and 0.0 drift."""
        for plan in ("", "Refine the interface and verify every class is documented."):
            calib = calibrate_plan_against_git(plan, repo_root=self.temp_dir)
            self.assertEqual(calib["planned_symbols"], [])
            self.assertEqual(calib["drifted_symbols"], [])
            self.assertEqual(calib["semantic_drift_ratio"], 0.0)

    def test_inline_code_span_declarations_extracted(self):
        """Inline backticked declarations like `def helper(a, b)` and `class InlineConfig` are extracted."""
        plan = "Update `def helper(a, b)` and `class InlineConfig` while keeping the interface and contract stable."
        calib = calibrate_plan_against_git(plan, repo_root=self.temp_dir)
        self.assertEqual(calib["planned_symbols"], ["helper", "InlineConfig"])

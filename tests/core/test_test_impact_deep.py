#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Deep unit tests for tools/test_impact.py (AST test impact analyzer)
"""

import os
import json
import shutil
import tempfile
import unittest
from unittest.mock import patch, MagicMock

import tools.core.test_impact as ti


class TestTestImpactDeep(unittest.TestCase):
    def setUp(self):
        self.temp_dir = os.path.realpath(tempfile.mkdtemp(prefix="impact_test_"))

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_resolve_target_repo(self):
        # Explicit path
        res = ti.resolve_target_repo(cli_target=self.temp_dir)
        self.assertEqual(res, os.path.abspath(self.temp_dir))

        # Non-existent path raises FileNotFoundError
        with self.assertRaises(FileNotFoundError):
            ti.resolve_target_repo(cli_target="/non_existent_path_xyz_888")

        # TARGET_PROJECT_DIR env var
        with patch.dict(os.environ, {"TARGET_PROJECT_DIR": self.temp_dir}):
            res_env = ti.resolve_target_repo()
            self.assertEqual(res_env, os.path.abspath(self.temp_dir))

    def test_build_fallback_graph(self):
        kw_dir = os.path.join(self.temp_dir, "Keywords", "pages")
        sc_dir = os.path.join(self.temp_dir, "Scripts", "features")
        os.makedirs(kw_dir)
        os.makedirs(sc_dir)

        base_page = os.path.join(kw_dir, "BasePage.groovy")
        with open(base_page, "w", encoding="utf-8") as f:
            f.write("class BasePage { void click() {} }")

        login_page = os.path.join(kw_dir, "LoginPage.groovy")
        with open(login_page, "w", encoding="utf-8") as f:
            f.write("class LoginPage extends BasePage { void login() {} }")

        test_script = os.path.join(sc_dir, "TC_Login.groovy")
        with open(test_script, "w", encoding="utf-8") as f:
            f.write("LoginPage page = new LoginPage(); page.login();")

        graph = ti.build_fallback_graph(self.temp_dir)
        self.assertIn("nodes", graph)
        self.assertIn("edges", graph)
        nodes = {n["id"] for n in graph["nodes"]}
        self.assertIn("BasePage", nodes)
        self.assertIn("LoginPage", nodes)

        edges = [(e["source"], e["target"]) for e in graph["edges"]]
        self.assertIn(("LoginPage", "BasePage"), edges)

    def test_merge_graphs(self):
        g1 = {
            "nodes": [{"id": "Node1", "file": "f1"}],
            "edges": [{"source": "Node1", "target": "Node2"}]
        }
        g2 = {
            "nodes": [{"id": "Node1", "file": "f1"}, {"id": "Node2", "file": "f2"}],
            "edges": [{"source": "Node1", "target": "Node2"}, {"source": "Node2", "target": "Node3"}]
        }
        merged = ti.merge_graphs(g1, g2)
        self.assertEqual(len(merged["nodes"]), 2)
        self.assertEqual(len(merged["edges"]), 2)

    def test_load_graph_with_file(self):
        graph_out = os.path.join(self.temp_dir, "graphify-out")
        os.makedirs(graph_out)
        graph_file = os.path.join(graph_out, "graph.json")
        sample_data = {"nodes": [{"id": "NodeX", "file": "X"}], "edges": []}
        with open(graph_file, "w", encoding="utf-8") as f:
            json.dump(sample_data, f)

        loaded = ti.load_graph(self.temp_dir)
        self.assertIn("nodes", loaded)
        ids = [n["id"] for n in loaded["nodes"]]
        self.assertIn("NodeX", ids)

    def test_analyze_impact(self):
        graph = {
            "nodes": [
                {"id": "BasePage", "file": "Keywords/BasePage.groovy", "label": "BasePage"},
                {"id": "LoginPage", "file": "Keywords/LoginPage.groovy", "label": "LoginPage"},
                {"id": "Scripts/TC_01_Login.groovy", "file": "Scripts/TC_01_Login.groovy", "label": "TC_01_Login"},
            ],
            "edges": [
                {"source": "LoginPage", "target": "BasePage"},
                {"source": "Scripts/TC_01_Login.groovy", "target": "LoginPage"},
            ],
        }

        # Changing LoginPage directly impacts TC_01_Login
        impacted = ti.analyze_impact(graph, ["Keywords/LoginPage.groovy"])
        self.assertGreater(len(impacted), 0)
        self.assertIn("TC_01_Login", impacted)

    def test_get_total_test_cases(self):
        # Override total
        self.assertEqual(ti.get_total_test_cases(override_total=42), 42)

        # File-based count
        tests_dir = os.path.join(self.temp_dir, "tests")
        os.makedirs(tests_dir)
        with open(os.path.join(tests_dir, "test_sample.py"), "w") as f:
            f.write("# sample test")

        total = ti.get_total_test_cases(workspace_dir=self.temp_dir)
        self.assertGreaterEqual(total, 1)

    @patch("subprocess.run")
    def test_get_git_modified_files(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="Keywords/LoginPage.groovy\nKeywords/CommonHelper.groovy\n",
            stderr=""
        )
        changed = ti.get_git_modified_files(self.temp_dir)
        self.assertEqual(len(changed), 2)
        self.assertIn("Keywords/LoginPage.groovy", changed)

    def test_m21_positive_change_inventory_direct_indirect_and_trace_union(self):
        from dataclasses import FrozenInstanceError
        from pathlib import Path
        import sqlite3
        from contextlib import closing
        from tools.orchestration import qa_history, qa_platform
        from tools.orchestration.qa_case import BusinessTraceEdge, build_business_edge_id, canonical_project_id

        root = Path(self.temp_dir)
        (root / "src").mkdir(parents=True)
        (root / "tests").mkdir(parents=True)
        (root / "src/perm_rule.py").write_text("ALLOW = True\n", encoding="utf-8")
        (root / "src/auth_service.py").write_text("from perm_rule import ALLOW\n", encoding="utf-8")
        (root / "tests/test_perm_direct.py").write_text("import perm_rule\ndef test_d(): assert True\n", encoding="utf-8")
        (root / "tests/test_auth_indirect.py").write_text("import auth_service\ndef test_i(): assert True\n", encoding="utf-8")
        (root / "tests/test_unrelated.py").write_text("def test_u(): assert True\n", encoding="utf-8")
        (root / "tests/test_trace_only.py").write_text("def test_t(): assert True\n", encoding="utf-8")

        entries = ti.normalize_change_inventory(
            [
                "src\\perm_rule.py",
                "src/old_name.py -> src/new_name.py",
                {"path": "src/deleted.py", "change_type": "deleted"},
                {"path": "pyproject.toml", "change_type": "modified"},
                {"path": "docs/rules/billing.md", "change_type": "business"},
            ],
            base_rev="abc111",
            candidate_sha="def222",
        )
        by_path = {e.path: e for e in entries}
        self.assertEqual(by_path["src/perm_rule.py"].change_type, "modified")
        self.assertEqual(by_path["src/new_name.py"].change_type, "renamed")
        self.assertEqual(by_path["src/new_name.py"].old_path, "src/old_name.py")
        self.assertEqual(by_path["src/deleted.py"].change_type, "deleted")
        self.assertEqual(by_path["pyproject.toml"].change_type, "dependency")
        self.assertEqual(by_path["docs/rules/billing.md"].change_type, "business")
        with self.assertRaises(FrozenInstanceError):
            entries[0].path = "mutated.py"  # type: ignore[misc]

        graph = {
            "nodes": [
                {"id": "src/perm_rule.py", "file": "src/perm_rule.py", "label": "perm_rule"},
                {"id": "src/auth_service.py", "file": "src/auth_service.py", "label": "auth_service"},
                {"id": "tests/test_perm_direct.py", "file": "tests/test_perm_direct.py", "label": "test_perm_direct"},
                {"id": "tests/test_auth_indirect.py", "file": "tests/test_auth_indirect.py", "label": "test_auth_indirect"},
                {"id": "tests/test_unrelated.py", "file": "tests/test_unrelated.py", "label": "test_unrelated"},
            ],
            "edges": [
                {"source": "src/auth_service.py", "target": "src/perm_rule.py"},
                {"source": "tests/test_perm_direct.py", "target": "src/perm_rule.py"},
                {"source": "tests/test_auth_indirect.py", "target": "src/auth_service.py"},
            ],
        }
        inv = ti.build_impact_inventory(
            self.temp_dir,
            ["src/perm_rule.py"],
            base_rev="abc111",
            candidate_sha="def222",
            trace_links={"src/perm_rule.py": ["tests/test_trace_only.py"]},
            all_tests=[
                "tests/test_perm_direct.py",
                "tests/test_auth_indirect.py",
                "tests/test_unrelated.py",
                "tests/test_trace_only.py",
            ],
            graph_data=graph,
        )
        self.assertEqual(inv.candidate_sha, "def222")
        self.assertEqual(inv.base_rev, "abc111")
        self.assertFalse(inv.fallback_full_suite)
        self.assertEqual(inv.fallback_reason, "")
        self.assertEqual(inv.status, "scoped")
        self.assertEqual(inv.direct_tests, ("tests/test_perm_direct.py",))
        self.assertEqual(inv.indirect_tests, ("tests/test_auth_indirect.py",))
        self.assertEqual(inv.trace_tests, ("tests/test_trace_only.py",))
        self.assertEqual(inv.unmatched_changes, ())
        self.assertEqual(len(inv.evidence_digest), 64)
        with self.assertRaises(FrozenInstanceError):
            inv.status = "tampered"  # type: ignore[misc]

        # Wire business trace edges stored in qa_history SQLite DB scoped strictly to this project
        proj_id = canonical_project_id(root)
        db_path = qa_history.index_path(root)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(str(db_path))) as db, db:
            qa_history.init_db(db, proj_id)
            qa_history.store_business_trace_edges_db(
                db,
                [
                    BusinessTraceEdge(
                        edge_id=build_business_edge_id(project=proj_id, requirement_id="REQ-PERM", role="admin", case_id="tests/test_trace_only.py", build_id="B1", env="local", revision="abc111", edge_kind="req_case", outcome="passed"),
                        project=proj_id,
                        requirement_id="REQ-PERM",
                        role="admin",
                        case_id="tests/test_trace_only.py",
                        build_id="B1",
                        env="local",
                        revision="abc111",
                        edge_kind="req_case",
                        outcome="passed",
                        provenance="src/perm_rule.py",
                        grant_id="g1",
                    ),
                    BusinessTraceEdge(
                        edge_id=build_business_edge_id(project="other-project-isolation", requirement_id="REQ-PERM", role="admin", case_id="tests/test_unrelated.py", build_id="B1", env="local", revision="abc111", edge_kind="req_case", outcome="passed"),
                        project="other-project-isolation",
                        requirement_id="REQ-PERM",
                        role="admin",
                        case_id="tests/test_unrelated.py",
                        build_id="B1",
                        env="local",
                        revision="abc111",
                        edge_kind="req_case",
                        outcome="passed",
                        provenance="src/perm_rule.py",
                        grant_id="g2",
                    ),
                ],
            )
            db.execute(
                "INSERT INTO business_trace_edges (edge_id, project, requirement_id, role, case_id, build_id, env, revision, edge_kind, outcome, retest_of, provenance, grant_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("bte_empty_prov", proj_id, "REQ-EMPTY", "admin", "tests/test_unrelated.py", "B1", "local", "abc111", "req_case", "passed", "", "", "g3"),
            )
        iset = qa_platform.build_change_impact_set(
            root,
            ["tests"],
            ["src/perm_rule.py"],
            base_rev="abc111",
            candidate_sha="def222",
            trace_links={"src/perm_rule.py": ["tests/test_trace_only.py", "tests/test_unrelated.py", "tests/test_unrelated.py", ""]},
        )
        self.assertEqual(iset["candidate_sha"], "def222")
        self.assertEqual(iset["unmatched"], 0)
        self.assertIn("tests/test_perm_direct.py", iset["direct_tests"])
        self.assertIn("tests/test_auth_indirect.py", iset["indirect_tests"])
        self.assertEqual(iset["trace_tests"], ["tests/test_trace_only.py", "tests/test_unrelated.py"])
        self.assertEqual(len(iset["candidate_inventory"]), 4)
        self.assertEqual(len(iset["evidence_digest"]), 64)
        # Empty-provenance edge must not bleed into trace links when no extra trace_links are passed
        iset_db_only = qa_platform.build_change_impact_set(
            root,
            ["tests"],
            ["src/perm_rule.py"],
            base_rev="abc111",
            candidate_sha="def222",
        )
        self.assertEqual(iset_db_only["trace_tests"], ["tests/test_trace_only.py"])
        # Rename old_path impact must reach plan() as changed
        planned_rename = qa_platform.plan(root, ["tests"], ["src/perm_rule.py -> src/perm_rule_v2.py"])
        by_plan = {r["path"]: r for r in planned_rename}
        self.assertIn("changed", by_plan["tests/test_perm_direct.py"]["reasons"])
        self.assertGreaterEqual(by_plan["tests/test_perm_direct.py"]["priority"], 50)
        # Directly modified test file must be flagged as changed with priority >= 50
        planned_direct = qa_platform.plan(root, ["tests"], ["tests/test_unrelated.py"])
        by_direct = {r["path"]: r for r in planned_direct}
        self.assertIn("changed", by_direct["tests/test_unrelated.py"]["reasons"])
        self.assertGreaterEqual(by_direct["tests/test_unrelated.py"]["priority"], 50)

    def test_m21_negative_invalid_paths_rejected(self):
        from pathlib import Path
        from tools.orchestration import qa_platform

        bad_paths = [
            "",
            "   ",
            "../outside.py",
            "src/../../etc/passwd",
            "/etc/passwd",
            "C:\\Windows\\System32\\cmd.exe",
            "C:/Windows/win.ini",
            "-rf",
            "src/bad\x00file.py",
            "src/bad\nfile.py",
            "src/a.py -> ../escape.py",
        ]
        rejected = []
        for raw in bad_paths:
            with self.assertRaises(ValueError, msg=f"Should reject {raw!r}"):
                if " -> " in raw:
                    ti.normalize_change_inventory([raw])
                else:
                    ti.validate_relative_change_path(raw)
                rejected.append(raw)
        self.assertEqual(rejected, [])

        root = Path(self.temp_dir)
        (root / "tests").mkdir()
        (root / "tests/test_a.py").write_text("def test_a(): assert True\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            qa_platform.build_change_impact_set(root, ["tests"], ["../outside.py"], candidate_sha="s1")

    def test_m21_boundary_missing_graph_deleted_dep_and_unmatched_fallback(self):
        # Empty changes -> no_changes without fallback
        inv_empty = ti.build_impact_inventory(
            self.temp_dir,
            [],
            base_rev="a1",
            candidate_sha="a2",
            all_tests=["tests/test_a.py"],
            graph_data={"nodes": [], "edges": []},
        )
        self.assertEqual(inv_empty.status, "no_changes")
        self.assertFalse(inv_empty.fallback_full_suite)
        self.assertEqual(inv_empty.unmatched_changes, ())

        # Missing/empty graph for code change -> reasoned full-suite fallback
        inv_missing = ti.build_impact_inventory(
            self.temp_dir,
            ["src/checkout.py"],
            candidate_sha="c1",
            all_tests=["tests/test_a.py"],
            graph_data={"nodes": [], "edges": []},
        )
        self.assertTrue(inv_missing.fallback_full_suite)
        self.assertEqual(inv_missing.fallback_reason, "missing_graph")
        self.assertEqual(inv_missing.status, "fallback_full_suite")
        self.assertEqual(inv_missing.unmatched_changes, ("src/checkout.py",))

        # Dependency manifest change -> full-suite fallback
        graph = {
            "nodes": [{"id": "src/a.py", "file": "src/a.py", "label": "a"}, {"id": "tests/test_a.py", "file": "tests/test_a.py", "label": "test_a"}],
            "edges": [{"source": "tests/test_a.py", "target": "src/a.py"}],
        }
        for dep in ("pyproject.toml", "package.json", "Cargo.toml", "requirements.txt"):
            inv_dep = ti.build_impact_inventory(
                self.temp_dir,
                [dep],
                candidate_sha="d1",
                all_tests=["tests/test_a.py"],
                graph_data=graph,
            )
            self.assertTrue(inv_dep.fallback_full_suite, msg=dep)
            self.assertEqual(inv_dep.fallback_reason, "dependency_change")

        # Deleted file with unknown dependents -> full-suite fallback
        inv_del = ti.build_impact_inventory(
            self.temp_dir,
            [{"path": "src/removed_guard.py", "change_type": "deleted"}],
            candidate_sha="del1",
            all_tests=["tests/test_a.py"],
            graph_data=graph,
        )
        self.assertTrue(inv_del.fallback_full_suite)
        self.assertEqual(inv_del.fallback_reason, "deleted_unknown_dependents")
        self.assertEqual(inv_del.unmatched_changes, ("src/removed_guard.py",))

        # Business-only change matched strictly via trace_links succeeds without graph fallback
        inv_biz = ti.build_impact_inventory(
            self.temp_dir,
            [{"path": "docs/policy/refund.md", "change_type": "business"}],
            candidate_sha="b1",
            trace_links={"docs/policy/refund.md": ["tests/test_a.py"]},
            all_tests=["tests/test_a.py"],
            graph_data={"nodes": [], "edges": []},
        )
        self.assertFalse(inv_biz.fallback_full_suite)
        self.assertEqual(inv_biz.trace_tests, ("tests/test_a.py",))
        self.assertEqual(inv_biz.unmatched_changes, ())

    def test_m21_resilience_digest_sensitivity_corrupt_graph_and_plan_compat(self):
        from pathlib import Path
        from tools.orchestration import qa_platform

        graph = {
            "nodes": [{"id": "src/a.py", "file": "src/a.py", "label": "a"}, {"id": "tests/test_a.py", "file": "tests/test_a.py", "label": "test_a"}],
            "edges": [{"source": "tests/test_a.py", "target": "src/a.py"}],
        }
        base_inv = ti.build_impact_inventory(self.temp_dir, ["src/a.py"], base_rev="r0", candidate_sha="r1", all_tests=["tests/test_a.py"], graph_data=graph)
        alt_sha = ti.build_impact_inventory(self.temp_dir, ["src/a.py"], base_rev="r0", candidate_sha="r2", all_tests=["tests/test_a.py"], graph_data=graph)
        alt_base = ti.build_impact_inventory(self.temp_dir, ["src/a.py"], base_rev="r9", candidate_sha="r1", all_tests=["tests/test_a.py"], graph_data=graph)
        alt_trace = ti.build_impact_inventory(self.temp_dir, ["src/a.py"], base_rev="r0", candidate_sha="r1", trace_links={"src/a.py": ["tests/test_t.py"]}, all_tests=["tests/test_a.py", "tests/test_t.py"], graph_data=graph)
        self.assertNotEqual(base_inv.evidence_digest, alt_sha.evidence_digest)
        self.assertNotEqual(base_inv.evidence_digest, alt_base.evidence_digest)
        self.assertNotEqual(base_inv.evidence_digest, alt_trace.evidence_digest)

        # Corrupt graph triggers safe invalid_graph full-suite fallback
        inv_bad = ti.build_impact_inventory(self.temp_dir, ["src/a.py"], candidate_sha="bad1", all_tests=["tests/test_a.py"], graph_data={"nodes": "broken", "edges": []})
        self.assertTrue(inv_bad.fallback_full_suite)
        self.assertEqual(inv_bad.fallback_reason, "invalid_graph")

        # qa_platform.plan works with deleted/renamed descriptors and build_change_impact_set creates no DB files
        root = Path(self.temp_dir)
        (root / "tests").mkdir()
        (root / "tests/test_a.py").write_text("def test_a(): assert True\n", encoding="utf-8")
        iset = qa_platform.build_change_impact_set(root, ["tests"], ["src/old.py -> src/new.py"], candidate_sha="p1")
        self.assertTrue(iset["fallback_full_suite"])
        self.assertFalse((root / ".synapse/runtime/qa/history.sqlite3").exists())
        planned = qa_platform.plan(root, ["tests"], ["src/old.py -> src/new.py"])
        self.assertEqual(planned[0]["path"], "tests/test_a.py")
        with self.assertRaises(ValueError):
            qa_platform.plan(root, ["tests"], ["../escape.py"])


if __name__ == "__main__":
    unittest.main()

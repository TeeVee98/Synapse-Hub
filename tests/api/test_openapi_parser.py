# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

import unittest
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TOOLS_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "..", "tools"))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import _openapi_parser as parser


class TestOpenAPIParser(unittest.TestCase):
    def setUp(self):
        self.sample_spec = {
            "openapi": "3.0.0",
            "info": {"title": "Sample API", "version": "1.0.0"},
            "paths": {
                "/users": {
                    "get": {
                        "summary": "List Users",
                        "operationId": "getUsers",
                        "parameters": [
                            {"name": "limit", "in": "query", "schema": {"type": "integer"}}
                        ],
                        "responses": {"200": {"description": "OK"}}
                    },
                    "post": {
                        "summary": "Create User",
                        "requestBody": {
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/UserInput"}
                                }
                            }
                        },
                        "responses": {"201": {"description": "Created"}}
                    }
                }
            },
            "components": {
                "schemas": {
                    "UserInput": {
                        "type": "object",
                        "required": ["username"],
                        "properties": {
                            "username": {"type": "string", "minLength": 3, "maxLength": 20},
                            "age": {"type": "integer", "minimum": 18, "maximum": 99}
                        }
                    }
                }
            }
        }

    def test_resolve_ref(self):
        resolved = parser.resolve_ref(self.sample_spec, "#/components/schemas/UserInput")
        self.assertEqual(resolved.get("type"), "object")
        self.assertIn("username", resolved.get("properties", {}))

    def test_extract_endpoints(self):
        endpoints = parser.extract_endpoints(self.sample_spec)
        self.assertEqual(len(endpoints), 2)
        get_ep = [ep for ep in endpoints if ep["method"] == "GET"][0]
        self.assertEqual(get_ep["path"], "/users")
        self.assertEqual(get_ep["operation_id"], "getUsers")

        post_ep = [ep for ep in endpoints if ep["method"] == "POST"][0]
        self.assertEqual(post_ep["method"], "POST")
        self.assertIn("username", post_ep["request_schema"].get("properties", {}))

    def test_generate_boundary_scenarios_string(self):
        scenarios = parser.generate_boundary_scenarios("username", {"type": "string", "minLength": 3, "maxLength": 20})
        self.assertTrue(len(scenarios) >= 5)
        scenarios_names = [s["scenario"] for s in scenarios]
        self.assertTrue(any("Empty String" in s for s in scenarios_names))
        self.assertTrue(any("MaxLength" in s for s in scenarios_names))

    def test_generate_boundary_scenarios_number(self):
        scenarios = parser.generate_boundary_scenarios("age", {"type": "integer", "minimum": 18, "maximum": 99})
        self.assertTrue(len(scenarios) >= 5)
        scenarios_names = [s["scenario"] for s in scenarios]
        self.assertTrue(any("Negative Value" in s for s in scenarios_names))
        self.assertTrue(any("Boundary Minimum" in s for s in scenarios_names))

    def test_m9_positive_openapi_tag_sections_mdx_and_task_capsule(self):
        """Positive: renders OpenAPI tag sections with short $ref & array[T], strips MDX outside fences, assembles task capsule."""
        import dataclasses
        import tempfile
        import tools.context.context_slicer as cs

        self.assertTrue(hasattr(parser, "render_openapi_tag_sections"), "render_openapi_tag_sections missing")
        self.assertTrue(hasattr(parser, "strip_mdx_fence_safe"), "strip_mdx_fence_safe missing")
        for sym in ("ContextCapsuleDTO", "classify_task_intent", "assemble_task_context"):
            self.assertTrue(hasattr(cs, sym), f"{sym} missing")

        dto = cs.ContextCapsuleDTO("debug", 0.6, ("fix",), (), 0, 500)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            dto.intent = "review"  # type: ignore[misc]

        spec = {
            "openapi": "3.0.0",
            "info": {"title": "Orders API", "version": "1.0.0"},
            "paths": {
                "/orders": {
                    "get": {
                        "tags": ["Orders"],
                        "summary": "List orders",
                        "parameters": [
                            {"name": "ids", "in": "query", "schema": {"type": "array", "items": {"type": "string"}}}
                        ],
                        "responses": {"200": {"description": "OK"}},
                    },
                    "post": {
                        "tags": ["Orders"],
                        "summary": "Create order",
                        "requestBody": {
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/OrderInput"}
                                }
                            }
                        },
                        "responses": {"201": {"description": "Created"}},
                    },
                },
                "/health": {
                    "get": {
                        "summary": "Health check",
                        "responses": {"200": {"description": "Alive"}},
                    }
                },
            },
            "components": {"schemas": {"OrderInput": {"type": "object"}}},
        }
        md = parser.render_openapi_tag_sections(spec)
        self.assertIn("## General", md)
        self.assertIn("### GET /health", md)
        self.assertIn("Health check", md)
        self.assertIn("## Orders", md)
        self.assertIn("### GET /orders", md)
        self.assertIn("List orders", md)
        self.assertIn("### POST /orders", md)
        self.assertIn("array[string]", md)
        self.assertIn("Body: OrderInput", md)
        self.assertIn("Responses: 200 OK", md)
        self.assertIn("Responses: 201 Created", md)
        self.assertNotIn("#/components/schemas/", md)

        mdx = (
            "---\n"
            "title: Guide\n"
            "---\n"
            "import { Callout } from './callout'\n"
            "export const meta = { draft: false }\n"
            "<Callout type='info'>\n"
            "Real prose here.\n"
            "</Callout>\n"
            "```tsx\n"
            "import { Demo } from 'demo'\n"
            "---\n"
            "<Demo prop='keep' />\n"
            "```\n"
            "~~~\n"
            "export default function Keep() {}\n"
            "<KeepMe />\n"
            "~~~\n"
            "Trailing line.\n"
        )
        cleaned = parser.strip_mdx_fence_safe(mdx)
        self.assertNotIn("title: Guide", cleaned)
        self.assertNotIn("from './callout'", cleaned)
        self.assertNotIn("export const meta", cleaned)
        self.assertNotIn("<Callout", cleaned)
        self.assertNotIn("</Callout>", cleaned)
        self.assertIn("Real prose here.", cleaned)
        self.assertIn("import { Demo } from 'demo'", cleaned)
        self.assertIn("<Demo prop='keep' />", cleaned)
        self.assertIn("export default function Keep() {}", cleaned)
        self.assertIn("<KeepMe />", cleaned)
        self.assertIn("Trailing line.", cleaned)

        # Intent classification & capsule assembly
        intent, conf, kws = cs.classify_task_intent("fix crash traceback in login")
        self.assertEqual(intent, "debug")
        self.assertEqual(conf, 1.0)
        self.assertEqual(kws, ("crash", "fix", "traceback"))
        self.assertEqual(cs.classify_task_intent("review this patch diff")[0], "review")
        self.assertEqual(cs.classify_task_intent("refactor and simplify helper")[0], "refactor")
        self.assertEqual(cs.classify_task_intent("security audit for owasp cve")[0], "audit")
        self.assertEqual(cs.classify_task_intent("add new feature support")[0], "extend")
        self.assertEqual(cs.classify_task_intent("explain how routing works")[0], "explore")

        with tempfile.TemporaryDirectory() as tmpdir:
            py_file = os.path.join(tmpdir, "sample.py")
            with open(py_file, "w", encoding="utf-8") as fh:
                fh.write("def login_user(name: str) -> bool:\n    return bool(name)\n")
            capsule = cs.assemble_task_context("fix login bug", [py_file], token_budget=500)
            self.assertEqual(capsule.intent, "debug")
            self.assertEqual(len(capsule.entries), 1)
            self.assertEqual(capsule.entries[0]["source_tool"], "context_slicer.extract_skeleton")
            self.assertGreater(capsule.total_tokens, 0)
            self.assertLessEqual(capsule.total_tokens, 500)
            self.assertEqual(capsule.budget_tokens, 500)

    def test_m9_negative_and_boundary_empty_inputs_and_tight_budget(self):
        """Negative & Boundary: empty OpenAPI/MDX, unmatched intent fallback, zero/tiny capsule budget."""
        import tempfile
        import tools.context.context_slicer as cs

        self.assertTrue(hasattr(parser, "render_openapi_tag_sections"))
        self.assertTrue(hasattr(parser, "strip_mdx_fence_safe"))
        self.assertTrue(hasattr(cs, "classify_task_intent"))
        self.assertTrue(hasattr(cs, "assemble_task_context"))

        self.assertEqual(parser.render_openapi_tag_sections({}), "")
        self.assertEqual(parser.render_openapi_tag_sections({"paths": {}}), "")
        self.assertEqual(parser.strip_mdx_fence_safe(""), "")
        # Frontmatter delimiter alone without closing delimiter keeps remaining prose
        unclosed = "---\ntitle: Keep\n"
        self.assertIn("title: Keep", parser.strip_mdx_fence_safe(unclosed))
        self.assertEqual(
            parser.strip_mdx_fence_safe("Plain prose\n---\nSecond line"),
            "Plain prose\n---\nSecond line",
        )
        # Empty responses dict omits Responses: line
        no_resp_spec = {
            "paths": {
                "/ping": {
                    "get": {"tags": ["Ping"], "responses": {}}
                }
            }
        }
        self.assertNotIn("Responses:", parser.render_openapi_tag_sections(no_resp_spec))
        # Nested array of $ref
        arr_ref_spec = {
            "paths": {
                "/items": {
                    "post": {
                        "tags": ["Items"],
                        "requestBody": {
                            "content": {
                                "application/json": {
                                    "schema": {"type": "array", "items": {"$ref": "#/components/schemas/Item"}}
                                }
                            }
                        },
                        "responses": {"200": {"description": "OK"}},
                    }
                }
            }
        }
        self.assertIn("Body: array[Item]", parser.render_openapi_tag_sections(arr_ref_spec))

        intent, conf, kws = cs.classify_task_intent("zzz qqq")
        self.assertEqual((intent, conf, kws), ("explore", 0.2, ()))

        with tempfile.TemporaryDirectory() as tmpdir:
            f1 = os.path.join(tmpdir, "big.py")
            with open(f1, "w", encoding="utf-8") as fh:
                fh.write("\n".join(f"def fn_{i}(x: int) -> int:\n    return x\n" for i in range(40)))
            zero_cap = cs.assemble_task_context("fix bug", [f1], token_budget=0)
            self.assertEqual(zero_cap.entries, ())
            self.assertEqual(zero_cap.total_tokens, 0)
            tiny_cap = cs.assemble_task_context("fix bug", [f1], token_budget=5)
            self.assertEqual(tiny_cap.entries, ())
            self.assertLessEqual(tiny_cap.total_tokens, 5)

    def test_m9_resilience_unclosed_fence_and_missing_file_capsule(self):
        """CLI/Resilience: unclosed code fence preserves tail safely; inline prose preserved; missing file safe."""
        import tools.context.context_slicer as cs

        self.assertTrue(hasattr(parser, "strip_mdx_fence_safe"))
        self.assertTrue(hasattr(cs, "assemble_task_context"))

        # Shorter closing fence does not close 4-backtick outer fence
        nested = "````md\n```tsx\n<Inner />\n```\n<StillInside />\n````\n<Outside />\n"
        out = parser.strip_mdx_fence_safe(nested)
        self.assertIn("<StillInside />", out)
        self.assertNotIn("<Outside />", out)

        unclosed_fence = "```js\nimport x from 'y'\n<Tag />\n"
        self.assertIn("import x from 'y'", parser.strip_mdx_fence_safe(unclosed_fence))

        # Capsule handles nonexistent file path gracefully within budget
        cap = cs.assemble_task_context("add feature", ["/nonexistent/path/missing.py"], token_budget=200)
        self.assertEqual(cap.intent, "extend")
        self.assertEqual(len(cap.entries), 1)
        self.assertIn("File not found", cap.entries[0]["snippet"])
        self.assertLessEqual(cap.total_tokens, 200)


if __name__ == "__main__":
    unittest.main()

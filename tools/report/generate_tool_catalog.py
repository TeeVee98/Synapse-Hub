#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/report/generate_tool_catalog.py — Enterprise Tooling Ecosystem Catalog Generator
--------------------------------------------------------------------------------
Inventories, classifies, and documents all CLI tools in Synapse Hub:
  - Command invocation & primary executable file
  - Responsible Agent Role (Single Front-Door Orchestrator, Live-Explorer, POM-Crafter, Test-Runner, Failure-Analyst, Quality-Gatekeeper)
  - Functional Category (Quality Gates, Orchestration, Healing, Code Generation, Security, Testing, Release)
  - Maturity Tier: 'stable' (Production ready & tested) vs 'experimental' (Active R&D)
  - Risk Level: 'read_only', 'modifying', 'network', 'destructive'
  - Input arguments, Outputs & artifacts

Generates:
  - tools/TOOL_CATALOG.json (Machine-readable manifest)
  - docs/TOOL_CATALOG.md    (Human-readable comprehensive runbook)
"""
import ast
import io
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(TOOLS_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.lint.npm_package_budget_sentinel import (
    EXPERIMENTAL_TOOL_MODULES,
    classify_tool_install_profiles,
)

with open(os.path.join(TOOLS_DIR, "TOOL_CORE_PROFILE.json"), encoding="utf-8") as profile_file:
    CORE_PROFILE = json.load(profile_file)["categories"]


@dataclass(frozen=True)
class CatalogRiskAuditDTO:
    total_tools: int
    false_destructive_count: int
    ast_typed_inputs_count: int
    minified_synced: bool


_DESTRUCTIVE_TOKENS = frozenset({"purge", "delete", "destroy", "kill", "wipe", "drop"})
_NETWORK_TOKENS = frozenset({"network", "http", "curl", "fetch", "download"})
_MODIFYING_TOKENS = frozenset({
    "mutate", "heal", "patch", "sandbox", "supervisor", "exec", "publish",
    "deploy", "release", "push", "upload", "write", "sync", "bump",
    "rollback", "revert", "clean", "codemod", "init", "setup", "automator",
})
_SUBDIR_CATEGORY_MAP: Dict[str, str] = {
    "api": "API & Contract Testing",
    "context": "Context & AST Intelligence",
    "contrib": "Enterprise Extensions",
    "core": "Core Orchestration & Platform",
    "design": "Spec-Driven Design & UI",
    "heal": "Failure Autopsy & Healing",
    "lint": "Quality Gates & Linters",
    "mcp": "MCP Servers",
    "orchestration": "Orchestration",
    "perf": "Performance Testing",
    "report": "Reporting & Analytics",
    "runtime": "Meta-Tool & Runtime",
    "security": "Security",
    "transpiler": "Code Generation & AST",
}
_BANNER_LINE_RE = re.compile(r"^[\s=\-_*#~:|/\\+]+$")


_HYPE_PREFIX_RE = re.compile(
    r"^(?:enterprise(?:-grade)?|autonomous|automated|zero-touch|1-click|meta infer(?:-style)?|production-grade|next-gen|tier-s)\s+",
    re.IGNORECASE,
)


def sanitize_catalog_description(raw_text: str) -> str:
    """Normalize a tool docstring into concise, plain reader-facing catalog text."""
    text = (raw_text or "").strip()
    if not text:
        return ""
    text = re.sub(r"^tools/[a-zA-Z0-9_\-/]+\.(?:py|sh|ps1|bat|js)\s*(?:—|--|-|:)\s*", "", text)
    text = text.replace("—", "-").replace("–", "-")
    for _ in range(3):
        updated = _HYPE_PREFIX_RE.sub("", text).strip()
        if updated == text:
            break
        text = updated
    text = re.sub(r"\b1-click\b", "single-command", text, flags=re.IGNORECASE)
    text = re.sub(r"\bSentinel\b", "Check", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text


def _sanitize_docstring(doc: str, rel_file: str, fname: str) -> str:
    """Extracts the first meaningful non-banner line from a module docstring."""
    if not doc:
        return ""
    for raw_line in doc.strip().splitlines():
        line = raw_line.strip().strip("-= ").strip()
        if not line or _BANNER_LINE_RE.match(line):
            continue
        cleaned = re.sub(r"^tools/[a-zA-Z0-9_\-/]+\.(?:py|sh|ps1|bat|js)", rel_file, line)
        cleaned = sanitize_catalog_description(cleaned)
        if cleaned and not _BANNER_LINE_RE.match(cleaned):
            return cleaned
    return ""


def _extract_ast_argparse_flags(tree: ast.AST) -> List[str]:
    """Extracts CLI option flags from argparse add_argument() calls in an AST."""
    flags: List[str] = []
    seen = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
        ):
            call_flags = [
                arg.value
                for arg in node.args
                if isinstance(arg, ast.Constant)
                and isinstance(arg.value, str)
                and arg.value.startswith("-")
            ]
            if not call_flags:
                continue
            # Prefer long --flags if present in the same add_argument call, else keep short flag
            preferred = [fl for fl in call_flags if fl.startswith("--")] or call_flags
            for fl in preferred:
                if fl not in seen:
                    seen.add(fl)
                    flags.append(fl)
    return flags


_SUPERSEDED_TOOL_ALIASES = {
    "tools/contrib/md_to_xlsx.py": "tools/contrib/template_excel_exporter.py",
}


def infer_tool_risk_and_cli_metadata(filepath: str, fname: str) -> Dict[str, object]:
    """Infers word-boundary-safe risk_level, domain category, sanitized docstring, and AST argparse inputs."""
    lower_name = fname.lower()
    lower_stem = lower_name[:-3] if lower_name.endswith(".py") else lower_name
    name_tokens = {tok for tok in re.split(r"[_\-.]+", lower_stem) if tok}

    if name_tokens & _DESTRUCTIVE_TOKENS:
        inferred_risk = "destructive"
    elif name_tokens & _NETWORK_TOKENS:
        inferred_risk = "network"
    elif name_tokens & _MODIFYING_TOKENS:
        inferred_risk = "modifying"
    else:
        inferred_risk = "read_only"

    norm_path = filepath.replace("\\", "/")
    rel_file = norm_path
    inferred_category = ""
    if "/tools/" in norm_path:
        after_tools = norm_path.split("/tools/", 1)[1]
        rel_file = f"tools/{after_tools}"
        parts = after_tools.split("/")
        if len(parts) >= 2:
            inferred_category = _SUBDIR_CATEGORY_MAP.get(parts[0].lower(), "")
    elif norm_path.startswith("tools/"):
        parts = norm_path.split("/")
        if len(parts) >= 3:
            inferred_category = _SUBDIR_CATEGORY_MAP.get(parts[1].lower(), "")

    if not inferred_category:
        is_test_tool = bool(name_tokens & {"test", "tests", "fuzz", "mock"})
        inferred_category = "Testing & Utilities" if is_test_tool else "Auxiliary Utilities"

    doc_summary = ""
    ast_flags: List[str] = []
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            tree = ast.parse(f.read(), fname)
        doc_summary = _sanitize_docstring(ast.get_docstring(tree) or "", rel_file, fname)
        ast_flags = _extract_ast_argparse_flags(tree)
    except (OSError, SyntaxError, ValueError):
        doc_summary = ""
        ast_flags = []

    canonical_group = re.sub(r"[^a-z0-9]+", "_", inferred_category.lower()).strip("_") or "general"
    superseded_by = _SUPERSEDED_TOOL_ALIASES.get(rel_file)
    surface_tier = "core_front_door" if f"python {rel_file}" in CORE_PROFILE["cli"] and not superseded_by else "internal_specialist"

    return {
        "risk_level": inferred_risk,
        "category": inferred_category,
        "inputs": ast_flags if ast_flags else ["CLI options"],
        "description": doc_summary or f"Synapse Hub utility module: {fname}",
        "surface_tier": surface_tier,
        "canonical_group": canonical_group,
        "superseded_by": superseded_by,
    }

# Well-defined tool metadata overrides & classifications
TOOL_REGISTRY_METADATA: Dict[str, Dict[str, Any]] = {
    "tools/report/ci_summary_generator.py": {
        "risk_level": "modifying",
        "outputs": ["CI quality gate summary"],
        "description": "Summarize required test suites and release evidence for CI."
    },
    "tools/report/github_pr_annotator.py": {
        "risk_level": "network",
        "outputs": ["Workflow annotations and PR review comments"],
        "description": "Annotate changed lines and publish a GitHub pull request summary."
    },
    "tools/contrib/tms_export_core.py": {
        "risk_level": "modifying",
        "inputs": ["testrail | xray", "--input", "--output", "--format", "--suite-name", "--project-key"],
        "outputs": ["TestRail CSV/XML or Jira Xray CSV/JSON"],
    },
    "tools/report/sarif_exporter.py": {
        "risk_level": "modifying",
        "outputs": ["SARIF 2.1.0 report"],
        "description": "Export verification findings for GitHub Code Scanning."
    },
    "tools/core/verify_all.py": {
        "category": "Quality Gates",
        "owner_role": "quality-gatekeeper",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--mode auto|hub|target", "--test-cmd", "--format text|json|junit|sarif", "--sarif-out"],
        "outputs": ["Console report", "Exit code 0/1", "reports/PROJECT_HEALTH_REPORT.md"],
        "description": "Run all 11 Definition of Done quality gates before merging a change."
    },
    "tools/hub/hub_publisher.py": {
        "category": "CI/CD & Packaging",
        "owner_role": "orchestrator",
        "status": "stable",
        "risk_level": "modifying",
        "inputs": ["--message", "--skip-verify", "--dry-run", "--no-wait", "--timeout"],
        "outputs": ["Git main push", "Git tag", "GitHub Release", "NPM publication"],
        "description": "Autonomous 1-click 5-step release pipeline for Synapse Hub."
    },
    "tools/hub/package_release.py": {
        "category": "CI/CD & Packaging",
        "owner_role": "orchestrator",
        "status": "stable",
        "risk_level": "modifying",
        "inputs": ["--output-dir", "--format zip|tar.gz|both", "--verify-archive"],
        "outputs": ["dist/synapse-hub-vX.Y.Z.zip", "dist/*-checksums.sha256"],
        "description": "Enterprise release packager preserving .github/workflows and generating SHA-256 provenance."
    },
    "tools/hub/db_sandbox.py": {
        "category": "Sandboxing & Isolation",
        "owner_role": "failure-analyst",
        "status": "stable",
        "risk_level": "modifying",
        "inputs": ["--mode audit|purge|restore", "--db-path", "--consent"],
        "outputs": ["Database snapshots", "Purge audit logs"],
        "description": "Database state isolation sentinel with granular consent-governed snapshot and purge capabilities."
    },
    "tools/heal/reversible_sandbox.py": {
        "category": "Sandboxing & Isolation",
        "owner_role": "failure-analyst",
        "status": "stable",
        "risk_level": "modifying",
        "inputs": ["--execute-stateful", "--rollback", "--recover-wal"],
        "outputs": [".agent_memory/undo_wal.jsonl", "Reversible execution rollbacks"],
        "description": "Two-phase commit write-ahead logging (WAL) execution sandbox providing crash-resilient rollback guarantees."
    },
    "tools/core/fsm_enforcer.py": {
        "category": "Orchestration",
        "owner_role": "orchestrator",
        "status": "stable",
        "risk_level": "modifying",
        "inputs": ["start --session-id", "advance --stage --actor --evidence", "verify-compliance", "status"],
        "outputs": [".agent_memory/fsm_session.json", "Cryptographic HMAC proof tokens"],
        "description": "5-Stage QA Multi-Agent Finite State Machine enforcer with cryptographic proof tokens."
    },
    "tools/lint/micro_mutator.py": {
        "category": "Quality Gates",
        "owner_role": "quality-gatekeeper",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["target", "--min-score", "--test-cmd", "--dry-run", "--json", "--allow-empty"],
        "outputs": ["Mutation score report", "SARIF output", "JUnit XML output"],
        "description": "Syntactic micro-mutation sentinel eliminating tautological tests and measuring assertion sensitivity."
    },
    "tools/context/benchmark_swarm_context.py": {
        "category": "Benchmarking",
        "owner_role": "orchestrator",
        "status": "experimental",
        "risk_level": "read_only",
        "inputs": ["--verify-min-savings", "--json"],
        "outputs": ["benchmarks/CONTEXT_TOKEN_BENCHMARK.md", "reports/context_benchmark.json"],
        "description": "Empirical context token reduction benchmark harness proving >= 40% savings."
    },
    "tools/transpiler/universal_ir.py": {
        "category": "Code Generation & AST",
        "owner_role": "pom-crafter",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["Python dataclasses / JSON schema v1.0.0"],
        "outputs": ["ProjectIR AST", "Hermetic test fixtures"],
        "description": "Language-agnostic and framework-agnostic AST data model for automated test suites."
    },
    "tools/transpiler/omni_emitter.py": {
        "category": "Code Generation & AST",
        "owner_role": "pom-crafter",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["ProjectIR instance", "target_framework"],
        "outputs": ["Generated Playwright TS/Python, Selenium Java, Katalon Groovy code"],
        "description": "Universal polyglot code generator emitting Clean POM Flat Architecture scripts."
    },
    "tools/transpiler/omni_parser.py": {
        "category": "Code Generation & AST",
        "owner_role": "pom-crafter",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["source_file_path"],
        "outputs": ["ProjectIR AST"],
        "description": "Deterministic 0-token polyglot AST parser extracting Page Classes and test workflows."
    },
    "tools/transpiler/omni_transpiler.py": {
        "category": "Code Generation & AST",
        "owner_role": "pom-crafter",
        "status": "stable",
        "risk_level": "modifying",
        "inputs": ["--source", "--target-framework", "--output-dir"],
        "outputs": ["Transpiled target framework files"],
        "description": "Instant 0-token transpiler between Playwright, Selenium, and Katalon."
    },
    "tools/report/pinpoint_failure.py": {
        "category": "Failure Autopsy & Healing",
        "owner_role": "failure-analyst",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["path_to_junit_xml", "--json"],
        "outputs": ["Triage report", "Failing line & locator signature"],
        "description": "Sub-0.1s JUnit XML autopsy parser diagnosing test crashes without LLM token waste."
    },
    "tools/heal/auto_heal.py": {
        "category": "Failure Autopsy & Healing",
        "owner_role": "failure-analyst",
        "status": "stable",
        "risk_level": "modifying",
        "inputs": ["--report", "--interactive", "--apply"],
        "outputs": ["Patched Page Class locator", "Healing ledger record"],
        "description": "Closed-loop locator self-healing engine matching broken selectors against DOM/AOM."
    },
    "tools/core/setup_project.py": {
        "category": "Setup & Onboarding",
        "owner_role": "orchestrator",
        "status": "stable",
        "risk_level": "modifying",
        "inputs": ["target_dir", "--profile", "--apply", "--uninstall"],
        "outputs": ["PROJECT_AI_GUIDE.md", "Universal IDE AI rules", "Pre-push hooks"],
        "description": "Zero-command automated project bootstrap tailoring AI agent rules to the target stack."
    },
    "tools/core/analyze_project.py": {
        "category": "Quality Gates",
        "owner_role": "quality-gatekeeper",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["target_dir", "--json", "--mode"],
        "outputs": ["reports/PROJECT_HEALTH_REPORT.md", "AST repo map"],
        "description": "Full health audit analyzing environment, POM structure, and Quality Gates."
    },
    "tools/security/safety_firewall.py": {
        "category": "Security",
        "owner_role": "quality-gatekeeper",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--check-command <cmd>", "--inspect-path <path>"],
        "outputs": ["Authorization verdict PASS/BLOCKED"],
        "description": "Non-bypassable safety firewall blocking destructive operations (drop database, git push force, rm -rf)."
    },
    "tools/hub/skillspector.py": {
        "category": "Security",
        "owner_role": "quality-gatekeeper",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["target_dir_or_skill", "--strict"],
        "outputs": ["Vulnerability audit report", "Zero-day prompt injection alerts"],
        "description": "Security scanner detecting prompt injection, Unicode obfuscation, and dangerous CLI tools."
    },
    "tools/security/security_scanner.py": {
        "category": "Security",
        "owner_role": "quality-gatekeeper",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--json", "--strict"],
        "outputs": ["Security audit report", "Dependency vulnerability alerts"],
        "description": "Full enterprise security sentinel auditing Python & NPM dependencies and threat-model defense."
    },
    "tools/report/generate_sbom.py": {
        "category": "Security",
        "owner_role": "orchestrator",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--output", "--repo-root"],
        "outputs": ["reports/synapse_hub_sbom.spdx.json"],
        "description": "Standard SPDX 2.3 JSON Software Bill of Materials (SBOM) generator for software supply chain security."
    },
    "tools/contrib/generate_jmx_plan.py": {
        "category": "Performance Testing",
        "owner_role": "perf-engineer",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--spec", "--postman", "--har", "--vus", "--duration", "--sla-p95", "--output", "--emit-locust"],
        "outputs": ["JMeter .jmx test plan XML", "Locust locustfile.py"],
        "description": "Enterprise Apache JMeter 5.x & Locust test plan generator from OpenAPI/Postman/HAR specs."
    },
    "tools/perf/jtl_analyzer.py": {
        "category": "Performance Testing",
        "owner_role": "perf-engineer",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["jtl_file", "--sla-p95", "--sla-p99", "--max-error-rate", "--markdown", "--json"],
        "outputs": ["Performance SLA Quality Gate report", "Structured JSON metrics"],
        "description": "Sub-0.1s Apache JMeter JTL results analyzer enforcing automated CI/CD SLA quality gates."
    },
    "tools/report/telemetry_correlator.py": {
        "category": "Performance Testing",
        "owner_role": "perf-engineer",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--jtl", "--server-metrics", "--markdown", "--json", "--otel"],
        "outputs": ["Markdown RCA report", "JSON diagnostics", "OpenTelemetry metrics payload"],
        "description": "Full-stack APM & server telemetry performance correlator linking client latencies with server hardware."
    },
    "tools/contrib/template_excel_exporter.py": {
        "category": "Manual Testing & Design",
        "owner_role": "test-designer",
        "status": "stable",
        "risk_level": "modifying",
        "inputs": ["input_file", "-o", "-t", "--module-code", "--module-name", "--author", "--tester"],
        "outputs": ["Standardized 12-column Excel test suite (.xlsx)"],
        "description": "Enterprise template-driven Excel test case exporter with dropdown Data Validation."
    },
    "tools/contrib/interview_story.py": {
        "category": "Manual Testing & Design",
        "owner_role": "test-designer",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--story", "--auto-clarify", "--export-md"],
        "outputs": ["Ambiguity audit report", "Clarified Acceptance Criteria"],
        "description": "Interactive requirement interrogation engine surfacing hidden assumptions and ambiguous acceptance criteria."
    },
    "tools/orchestration/tot_exploratory_tester.py": {
        "category": "Manual Testing & Design",
        "owner_role": "test-designer",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--story", "--max-depth", "--beam-width"],
        "outputs": ["Exploratory testing tree (Happy, Boundary, Chaos)", "Risk scores"],
        "description": "Tree-of-Thoughts exploratory scenario generator with risk scoring and boundary decomposition."
    },
    "tools/transpiler/gherkin_suite.py": {
        "category": "Manual Testing & Design",
        "owner_role": "test-designer",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--features", "--audit-coverage"],
        "outputs": ["Compiled test matrix", "Proven-vs-owed coverage gap report"],
        "description": "Compiles Gherkin .feature specs into expanded test matrices and coverage reports."
    },
    "tools/api/generate_api_matrix.py": {
        "category": "API & Contract Testing",
        "owner_role": "api-engineer",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--spec", "--output", "--include-boundary"],
        "outputs": ["E2E API test matrix (.md / .json)"],
        "description": "Converts OpenAPI/Swagger specs into automated positive, boundary, and negative test matrices."
    },
    "tools/api/api_drift_sentinel.py": {
        "category": "API & Contract Testing",
        "owner_role": "api-engineer",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--spec", "--actual-payload", "--fail-on-drift"],
        "outputs": ["Schema drift analysis report"],
        "description": "Detects contract drift and breaking schema mutations against OpenAPI specifications."
    },
    "tools/perf/newman_analyzer.py": {
        "category": "API & Contract Testing",
        "owner_role": "api-engineer",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["newman_report.json", "--sla-p95", "--max-failures"],
        "outputs": ["API execution metrics & CI/CD SLA quality gate status"],
        "description": "Sub-0.1s Postman/Newman JSON test report analyzer enforcing CI/CD quality gates."
    },
    "tools/api/network_mock_shield.py": {
        "category": "API & Contract Testing",
        "owner_role": "api-engineer",
        "status": "stable",
        "risk_level": "modifying",
        "inputs": ["--route", "--status", "--body", "--delay-ms"],
        "outputs": ["Stubbed HTTP/GraphQL response mocks"],
        "description": "Network interception shield stubbing external routes and injecting chaos network faults."
    },
    "tools/contrib/export_postman_collection.py": {
        "category": "API & Contract Testing",
        "owner_role": "api-engineer",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--matrix", "--output"],
        "outputs": ["Postman Collection v2.1.0 (.json)"],
        "description": "Exports API test matrices into runnable Postman Collections with pre-request scripts."
    },
    "tools/transpiler/traffic_session_converter.py": {
        "category": "API & Contract Testing",
        "owner_role": "api-engineer",
        "status": "stable",
        "risk_level": "read_only",
        "inputs": ["--har", "--output"],
        "outputs": ["Executable API test scripts"],
        "description": "Converts recorded HAR traffic sessions into executable API automation test cases."
    }
}


CANONICAL_TOOL_FILES = set(TOOL_REGISTRY_METADATA) | {
    "tools/api/_openapi_parser.py",
    "tools/api/api_fuzzer.py",
    "tools/api/contract_validator.py",
    "tools/api/e2e_flow_prober.py",
    "tools/api/fuzz_payloads.py",
    "tools/api/pairwise_generator.py",
    "tools/api/spec_drift_sentinel.py",
    "tools/api/vcr_cassette_guard.py",
    "tools/context/ast_cache.py",
    "tools/context/content_store.py",
    "tools/context/context_slicer.py",
    "tools/context/lookup_tc.py",
    "tools/context/output_offloader.py",
    "tools/context/token_telemetry.py",
    "tools/context/trace_data_flow.py",
    "tools/contrib/cldr_l10n_verifier.py",
    "tools/contrib/dashboard_generator.py",
    "tools/contrib/diagram_architect.py",
    "tools/contrib/etl_data_reconciler.py",
    "tools/contrib/generate_tc_from_story.py",
    "tools/contrib/jira_sync.py",
    "tools/contrib/md_to_xlsx.py",
    "tools/contrib/openxml_guard.py",
    "tools/contrib/payment_interop_simulator.py",
    "tools/contrib/slide_deck_exporter.py",
    "tools/contrib/tmmi_auditor.py",
    "tools/contrib/tms_sync_bridge.py",
    "tools/contrib/ui_server.py",
    "tools/contrib/vpat_exporter.py",
    "tools/contrib/wcag_audit.py",
    "tools/contrib/welcome_page.py",
    "tools/core/adapters.py",
    "tools/core/author_integrity.py",
    "tools/core/bm25_retriever.py",
    "tools/hub/bump_version.py",
    "tools/core/cache_resolver.py",
    "tools/core/check_env.py",
    "tools/hub/check_version_sync.py",
    "tools/core/circuit_breaker.py",
    "tools/core/cli.py",
    "tools/core/cli_runtime.py",
    "tools/hub/config_decoupler.py",
    "tools/hub/count_tokens.py",
    "tools/core/debt_harvester.py",
    "tools/core/distill_log.py",
    "tools/hub/distill_skill.py",
    "tools/core/file_lock.py",
    "tools/core/i18n.py",
    "tools/core/init_config.py",
    "tools/hub/memory_bus.py",
    "tools/hub/process_supervisor.py",
    "tools/core/project_state.py",
    "tools/core/provider_usage_adapter.py",
    "tools/core/repo_map.py",
    "tools/hub/rule_harvester.py",
    "tools/core/rules_router.py",
    "tools/hub/skill_canonical_digest.py",
    "tools/core/skill_profiles.py",
    "tools/hub/skill_vault.py",
    "tools/core/sync_agent_rules.py",
    "tools/hub/sync_skills_manifest.py",
    "tools/hub/task_memory_manager.py",
    "tools/core/telemetry.py",
    "tools/core/test_impact.py",
    "tools/hub/test_memory_os.py",
    "tools/core/token_estimator.py",
    "tools/hub/validate_host_interop.py",
    "tools/hub/watch_mode.py",
    "tools/design/break_ui_generator.py",
    "tools/design/mechanical_ui_gate.py",
    "tools/design/smart_visual_masker.py",
    "tools/design/visual_diff_canvas.py",
    "tools/heal/agentless_patcher.py",
    "tools/heal/assertion_optimizer.py",
    "tools/heal/ast_assertion_optimizer.py",
    "tools/heal/auto_heal_reflexion.py",
    "tools/heal/ci_healing_hook.py",
    "tools/heal/heal_pr_automator.py",
    "tools/heal/heuristic_locator_matcher.py",
    "tools/heal/lookup_xpath.py",
    "tools/heal/visual_som_helper.py",
    "tools/lint/agent_canary.py",
    "tools/lint/ai_eval_sentinel.py",
    "tools/lint/flaky_detector.py",
    "tools/lint/git_pre_commit_guard.py",
    "tools/lint/humanize_linter.py",
    "tools/lint/infer_linter.py",
    "tools/lint/lint_ai_docs.py",
    "tools/lint/mipro_assertion_tuner.py",
    "tools/lint/pre_bash_guard.py",
    "tools/lint/pre_push_guard.py",
    "tools/lint/skill_collision_guard.py",
    "tools/lint/update_sentinel.py",
    "tools/lint/validate_groovy_scripts.py",
    "tools/lint/validate_skills_schema.py",
    "tools/mcp/mcp_docx_server.py",
    "tools/mcp/mcp_excel_server.py",
    "tools/mcp/mcp_server.py",
    "tools/orchestration/autogen_qa_broker.py",
    "tools/orchestration/browsergym_eval.py",
    "tools/orchestration/goldfish_review.py",
    "tools/orchestration/matrix_sharder.py",
    "tools/orchestration/qa_event_stream.py",
    "tools/orchestration/senior_code_review.py",
    "tools/orchestration/swe_qa_aci.py",
    "tools/orchestration/synapse_observer.py",
    "tools/orchestration/synapse_qa_bench.py",
    "tools/orchestration/typed_prompt_signatures.py",
    "tools/orchestration/worktree_manager.py",
    "tools/perf/benchmark_perf_runner.py",
    "tools/perf/chaos_resilience_probe.py",
    "tools/perf/heap_leak_analyzer.py",
    "tools/perf/mobile_resilience_sentinel.py",
    "tools/perf/observability_tester.py",
    "tools/perf/slow_test_profiler.py",
    "tools/report/bug_reporter.py",
    "tools/report/coverage_reporter.py",
    "tools/report/generate_allure_report.py",
    "tools/report/generate_test_reports.py",
    "tools/report/generate_tool_catalog.py",
    "tools/report/trend_analytics.py",
    "tools/security/asvs_auditor.py",
    "tools/security/cvss_calculator.py",
    "tools/security/pentest_scope_guard.py",
    "tools/security/regulatory_compliance.py",
    "tools/security/security_coverage_ledger.py",
}


def build_catalog() -> Dict[str, Any]:
    """Build the inventory of registered scripts present in this checkout."""
    catalog: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "total_tools": 0,
        "stable_count": 0,
        "experimental_count": 0,
        "profile_counts": {"core": 0, "optional": 0, "experimental": 0},
        "tools": []
    }
    profile_map = classify_tool_install_profiles(Path(REPO_ROOT))

    commands = [(path, f"python {path}", TOOL_REGISTRY_METADATA.get(path, {})) for path in CANONICAL_TOOL_FILES]
    # A shared file may expose several independently callable module commands.
    with open(os.path.join(TOOLS_DIR, "tools_schema.json"), encoding="utf-8") as schema:
        for tool in json.load(schema)["tools"].values():
            if tool.get("entrypoint"):
                commands.append((tool["path"], tool["command"], tool))

    for rel_file, command, meta in sorted(commands, key=lambda row: (os.path.basename(row[0]), row[1])):
        full_path = os.path.join(REPO_ROOT, rel_file)
        if not os.path.isfile(full_path):
            continue
        inferred = infer_tool_risk_and_cli_metadata(full_path, os.path.basename(rel_file))
        category = str(meta.get("category", inferred["category"]))
        install_profile = profile_map.get(
            rel_file,
            "experimental" if rel_file in EXPERIMENTAL_TOOL_MODULES else "optional",
        )
        default_status = "experimental" if install_profile == "experimental" else "stable"
        entry = {
            "file": rel_file,
            "command": command,
            "category": category,
            "owner_role": meta.get("owner_role", "orchestrator"),
            "status": meta.get("status", default_status),
            "install_profile": install_profile,
            "risk_level": meta.get("risk_level", inferred["risk_level"]),
            "inputs": meta.get("inputs", inferred["inputs"]),
            "outputs": meta.get("outputs", ["Artifacts / Telemetry"]),
            "description": sanitize_catalog_description(
                str(meta.get("description", meta.get("summary", inferred["description"])))
            ),
            "surface_tier": inferred["surface_tier"],
            "canonical_group": re.sub(r"[^a-z0-9]+", "_", category.lower()).strip("_") or "general",
            "superseded_by": inferred["superseded_by"],
        }
        catalog["tools"].append(entry)

    catalog["total_tools"] = len(catalog["tools"])
    catalog["stable_count"] = sum(1 for t in catalog["tools"] if t["status"] == "stable")
    catalog["experimental_count"] = sum(1 for t in catalog["tools"] if t["status"] == "experimental")
    catalog["profile_counts"] = {
        tier: sum(1 for t in catalog["tools"] if t["install_profile"] == tier)
        for tier in ("core", "optional", "experimental")
    }

    return catalog


def format_markdown_catalog(catalog: Dict[str, Any]) -> str:
    """Renders catalog into an enterprise markdown runbook."""
    profile_counts = catalog.get("profile_counts", {})
    md = [
        "# Synapse Hub Tooling Catalog",
        "",
        "> **Audience:** QA engineers and AI agent roles (Lead Orchestrator, POM-Crafter, Test-Runner, Failure-Analyst, Quality-Gatekeeper).",
        f"> **Total Tools Cataloged:** `{catalog['total_tools']}` | **Stable:** `{catalog['stable_count']}` | **Experimental:** `{catalog['experimental_count']}`",
        f"> **Profiles:** Core: `{profile_counts.get('core', 0)}` | Optional: `{profile_counts.get('optional', 0)}` | Experimental: `{profile_counts.get('experimental', 0)}`",
        "",
        "## 1. Priority workflows",
        "",
        *(f"- {description}" for description in CORE_PROFILE["cli"].values()),
        *(f"- **{name}**. {description}" for name, description in CORE_PROFILE["integrations"].items()),
        "",
        "## 2. Script inventory",
        "",
        "Use `synapse-hub help --search <term>` to find specialist commands. "
        "Deprecated entry points remain available for existing scripts.",
        "",
        "| Command | Category | Owner Role | Profile | Status | Risk Level | Description |",
        "|---|---|:---:|:---:|:---:|:---:|---|"
    ]

    for t in catalog["tools"]:
        status_badge = "Stable" if t["status"] == "stable" else "Exp"
        if t.get("superseded_by"):
            status_badge = f"Deprecated. Use `{t['superseded_by']}`"
        profile_badge = f"`{t.get('install_profile', 'optional')}`"
        risk_badge = f"`{t['risk_level']}`"
        md.append(f"| `{t['command']}` | **{t['category']}** | `{t['owner_role']}` | {profile_badge} | {status_badge} | {risk_badge} | {t['description']} |")

    md.extend([
        "",
        "## 3. Risk & Operational Classification",
        "",
        "- `read_only`: Diagnostic, linting, AST inspection, reporting (zero side effects on workspace or git).",
        "- `modifying`: Generates files, updates Page Classes, or writes test suites.",
        "- `network`: Queries external APIs, monitors npm registry, or checks live URLs.",
        "- `destructive`: High-impact actions guarded by `safety_firewall.py` (e.g. drop database, hard resets).",
        "",
        f"*Catalog generated: `{catalog['updated_at']}` by `tools/report/generate_tool_catalog.py`*"
    ])

    return "\n".join(md)


def generate_tool_index(catalog: Dict[str, Any]) -> Dict[str, Any]:
    """Generates Tier-1 lightweight tool index grouped by owner_role (< 12 KB)."""
    personas = [
        "core-profile", "orchestrator", "live-explorer", "pom-crafter", "test-runner",
        "failure-analyst", "quality-gatekeeper", "api-engineer",
        "perf-engineer", "test-designer"
    ]
    by_role: Dict[str, Any] = {p: {} for p in personas}
    by_role["core-profile"] = {"catalog": "tools/TOOL_CORE_PROFILE.json", "count": sum(map(len, CORE_PROFILE.values()))}
    for t in catalog["tools"]:
        if t.get("superseded_by"):
            continue
        role = t.get("owner_role", "orchestrator")
        if role not in by_role:
            by_role[role] = {}
        desc = t.get("description", "").strip()
        if "—" in desc:
            desc = desc.split("—", 1)[1].strip()
        desc = re.sub(r"\s+", " ", desc)
        if len(desc) > 26:
            desc = desc[:24] + ".."
        cmd = t.get("command", "")
        by_role[role][cmd] = desc
    return by_role


def shard_catalogs(catalog: Dict[str, Any], catalogs_dir: str) -> int:
    """Shards full schemas into per-category Tier-2 catalogs."""
    os.makedirs(catalogs_dir, exist_ok=True)
    by_category: Dict[str, List[Dict[str, Any]]] = {}
    for t in catalog["tools"]:
        cat = t.get("category", "Auxiliary Utilities")
        by_category.setdefault(cat, []).append(t)

    for cat, cat_tools in by_category.items():
        slug = re.sub(r"[^a-zA-Z0-9]+", "_", cat.strip()).lower().strip("_")
        cat_file = os.path.join(catalogs_dir, f"{slug}.json")
        payload = {
            "category": cat,
            "total_tools": len(cat_tools),
            "tools": cat_tools
        }
        with open(cat_file, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
    return len(by_category)


def sync_minified_schema(repo_root: str = REPO_ROOT) -> Dict[str, Any]:
    """Synchronizes tools/tools_schema.min.json from tools/tools_schema.json via SchemaMinifier."""
    tools_dir = os.path.join(repo_root, "tools")
    schema_path = os.path.join(tools_dir, "tools_schema.json")
    min_path = os.path.join(tools_dir, "tools_schema.min.json")
    if not os.path.isfile(schema_path):
        return {
            "synced": False,
            "reason": "missing_tools_schema",
            "min_path": None,
            "tools_count": 0,
            "original_size": 0,
            "minified_size": 0,
            "savings_pct": 0.0,
        }

    try:
        from tools.hub.schema_minifier import SchemaMinifier

        minified_tools, original_size, _ = SchemaMinifier.minify_schema_file(schema_path)
        payload_text = json.dumps({"tools": minified_tools}, separators=(",", ":"), ensure_ascii=False)
        with open(min_path, "w", encoding="utf-8") as f:
            f.write(payload_text)
        written_size = len(payload_text)
        savings_pct = round((1.0 - (written_size / original_size)) * 100.0, 2) if original_size > 0 else 0.0
        return {
            "synced": True,
            "min_path": min_path,
            "tools_count": len(minified_tools),
            "original_size": original_size,
            "minified_size": written_size,
            "savings_pct": savings_pct,
        }
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return {
            "synced": False,
            "reason": str(exc),
            "min_path": None,
            "tools_count": 0,
            "original_size": 0,
            "minified_size": 0,
            "savings_pct": 0.0,
        }


def serialize_catalog(catalog: Dict[str, Any]) -> str:
    """Keep catalog bytes identical for the source tree, npm and wheel builds."""
    return json.dumps(catalog, separators=(",", ":"), ensure_ascii=False)


def main() -> int:
    catalog = build_catalog()

    # Write Tier-2 Full JSON catalog
    json_path = os.path.join(TOOLS_DIR, "TOOL_CATALOG.json")
    with open(json_path, "w", encoding="utf-8") as f:
        f.write(serialize_catalog(catalog))

    # Write Tier-1 Lightweight JSON index
    index_path = os.path.join(TOOLS_DIR, "TOOL_INDEX.json")
    tool_index = generate_tool_index(catalog)
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(tool_index, f, separators=(',', ':'), ensure_ascii=False)

    # Write Tier-2 Per-Category Sharded catalogs
    catalogs_dir = os.path.join(TOOLS_DIR, "catalogs")
    sharded_count = shard_catalogs(catalog, catalogs_dir)

    # Write Markdown catalog
    docs_dir = os.path.join(REPO_ROOT, "docs")
    os.makedirs(docs_dir, exist_ok=True)
    md_path = os.path.join(docs_dir, "TOOL_CATALOG.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(format_markdown_catalog(catalog))

    # Refresh Tier-2 Minified Schema when tools/tools_schema.json exists
    min_schema_res = sync_minified_schema(REPO_ROOT)

    print("=" * 68)
    print("    SYNAPSE HUB — TOOLING ECOSYSTEM CATALOG GENERATOR")
    print("=" * 68)
    print(f"  Indexed Tools      : {catalog['total_tools']} tools")
    print(f"  Stable Tools       : {catalog['stable_count']} (Production Ready)")
    print(f"  Experimental Tools : {catalog['experimental_count']}")
    print(f"  JSON Catalog (T2)  : {os.path.relpath(json_path, REPO_ROOT)}")
    print(f"  JSON Index (T1)    : {os.path.relpath(index_path, REPO_ROOT)}")
    print(f"  Sharded Catalogs   : {sharded_count} files in {os.path.relpath(catalogs_dir, REPO_ROOT)}")
    print(f"  Markdown Runbook   : {os.path.relpath(md_path, REPO_ROOT)}")
    if min_schema_res.get("synced") and min_schema_res.get("min_path"):
        print(
            f"  Minified Schema    : {os.path.relpath(min_schema_res['min_path'], REPO_ROOT)} "
            f"({min_schema_res['savings_pct']}% saved)"
        )
    print("=" * 68)
    print("✅ Tool catalog synchronized successfully.")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())

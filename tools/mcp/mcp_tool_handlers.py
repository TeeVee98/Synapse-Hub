#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/mcp/mcp_tool_handlers.py — MCP Workspace Path Guards & Tool Execution Handlers

Extracted from tools/mcp/mcp_server.py (facade-preserving decomposition).
"""

from __future__ import annotations

import contextlib
import io
import importlib
import json
import logging
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Set

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

HUB_ROOT = _REPO_ROOT
logger = logging.getLogger("synapse.mcp_server")

from tools.api import api_drift_sentinel
from tools.core import (
    analyze_project,
    cache_resolver,
    distill_log,
    setup_project,
)
from tools.core.session_snapshot import is_home_or_system_root
from tools.lint import micro_mutator, update_sentinel
from tools.orchestration import matrix_sharder


def _get_server_version() -> str:
    srv = sys.modules.get("tools.mcp.mcp_server") or sys.modules.get("mcp_server")
    return str(getattr(srv, "SERVER_VERSION", "5.4.2")) if srv is not None else "5.4.2"


def _get_startup_state_envelope() -> Dict[str, Any]:
    srv = sys.modules.get("tools.mcp.mcp_server") or sys.modules.get("mcp_server")
    fn: Optional[Callable[[], Dict[str, Any]]] = getattr(srv, "get_startup_state_envelope", None) if srv is not None else None
    return fn() if callable(fn) else {"current_state": "UNINITIALIZED"}


def validate_workspace_cwd_arg(
    raw_cwd: Optional[str],
    allow_non_workspace_cwd: bool = False,
) -> Optional[str]:
    """Refuses filesystem root or $HOME as implicit workspace cwd unless explicitly allowed."""
    if not raw_cwd or not isinstance(raw_cwd, str) or not raw_cwd.strip():
        return None
    cleaned = raw_cwd.strip()
    if not allow_non_workspace_cwd and is_home_or_system_root(cleaned):
        raise ValueError(
            f"Refusing non-workspace directory {cleaned!r}; pass an explicit project workspace path."
        )
    return os.path.abspath(cleaned)


def _validate_safe_path(filepath: str, allowed_root: Optional[str] = None, allowed_exts: Optional[Set[str]] = None) -> str:
    """
    Validates that a path is safe and does not access restricted system paths or traverse outside the project root.
    Resolves symlinks via Path.resolve() and enforces cross-platform boundaries (Windows, macOS, Linux).
    """
    if not filepath or not isinstance(filepath, str):
        raise ValueError("File path must be a non-empty string")

    # Reject null bytes and Windows UNC network share paths
    if "\0" in filepath or filepath.startswith("\\\\"):
        raise PermissionError(f"Access denied: invalid or UNC path '{filepath}'")

    from tools.core.cli_runtime import get_repo_root
    effective_root = allowed_root or os.environ.get("SYNAPSE_PROJECT_ROOT") or get_repo_root()
    try:
        root_path = Path(effective_root).resolve()
        target_path = Path(filepath).resolve()
    except Exception as e:
        raise PermissionError(f"Access denied: cannot resolve path '{filepath}': {e}")

    # Case-insensitive path comparison across OS filesystems
    root_norm = os.path.normcase(str(root_path))
    target_norm = os.path.normcase(str(target_path))

    # Path must reside within the allowed root OR within the OS temporary directory
    temp_dir_norm = os.path.normcase(str(Path(tempfile.gettempdir()).resolve()))
    is_temp_path = target_norm == temp_dir_norm or target_norm.startswith(temp_dir_norm + os.sep)
    is_in_root = (target_norm == root_norm or target_norm.startswith(root_norm + os.sep))

    if not is_in_root and not is_temp_path:
        raise PermissionError(f"Access denied: path '{filepath}' resolves outside allowed project root '{root_path}'")

    # Reject explicit sensitive configuration / secret files and private keys
    base_name = target_path.name.lower()
    sensitive_exact = {
        ".env", ".env.local", ".env.production", ".env.staging", ".npmrc", ".netrc", ".git-credentials",
        "id_rsa", "id_ecdsa", "id_ed25519", "id_dsa", "credentials.json", "service-account.json"
    }
    sensitive_exts = {".pem", ".key", ".p12", ".pfx", ".pkcs12"}
    if base_name in sensitive_exact or base_name.startswith(".env.") or target_path.suffix.lower() in sensitive_exts:
        raise PermissionError(f"Access denied: path references sensitive credentials or secret file '{target_path.name}'")

    # Cross-platform sensitive system prefixes
    try:
        user_home = Path.home().resolve()
    except Exception:
        user_home = Path(os.path.expanduser("~")).resolve()

    sensitive_prefixes = [
        Path("/etc"), Path("/var/run"), Path("/proc"), Path("/sys"), Path("/dev"), Path("/root"), Path("/private/etc"),
        user_home / ".ssh",
        user_home / ".aws",
        user_home / ".gnupg",
        user_home / ".kube",
        user_home / ".docker",
        user_home / ".config" / "gh",
        user_home / "Library" / "Keychains",
    ]
    if sys.platform == "win32":
        for env_win in ("SystemRoot", "WINDIR", "APPDATA", "LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
            win_val = os.environ.get(env_win)
            if win_val:
                try:
                    sensitive_prefixes.append(Path(win_val).resolve())
                except OSError:
                    sensitive_prefixes.append(Path(win_val))

    temp_dir_norm = os.path.normcase(str(Path(tempfile.gettempdir()).resolve()))
    is_temp_path = target_norm == temp_dir_norm or target_norm.startswith(temp_dir_norm + os.sep)

    for sp in sensitive_prefixes:
        sp_norm = os.path.normcase(str(sp))
        if is_temp_path and sys.platform == "win32" and sp_norm in (
            os.path.normcase(os.environ.get("LOCALAPPDATA", "")),
            os.path.normcase(os.environ.get("APPDATA", "")),
        ):
            continue
        if target_norm == sp_norm or target_norm.startswith(sp_norm + os.sep):
            raise PermissionError(f"Access denied: path references restricted system directory '{sp}'")

    if allowed_exts:
        ext = target_path.suffix.lower()
        if ext not in allowed_exts and not target_path.is_dir():
            raise PermissionError(f"Access denied: file extension '{ext}' is not permitted")

    return str(target_path)


def _handle_verify_all_gates(arguments: Dict[str, Any]) -> str:
    from tools.core import verify_all

    repo = _validate_safe_path(arguments.get("repo_path") or os.getcwd())
    if not os.path.isdir(repo):
        raise ValueError("Verification requires an existing project directory")
    # Keep protocol stdout clean and return exactly the report persisted by the CLI.
    with contextlib.redirect_stdout(io.StringIO()):
        code, report = verify_all.run_all_gates_detailed(repo, output_format="json")
    if code == 2:
        raise ValueError(f"Invalid verification configuration: {report['error']}")
    return json.dumps(report, ensure_ascii=False)


def _handle_analyze_project(arguments: Dict[str, Any]) -> str:
    repo = _validate_safe_path(arguments.get("repo_path") or os.getcwd())
    code = analyze_project.run_full_analysis(repo)
    return f"Project Analysis finished with exit code {code}. Report saved at {os.path.join(repo, 'PROJECT_HEALTH_REPORT.md')}."


def _handle_setup_project(arguments: Dict[str, Any]) -> str:
    repo = _validate_safe_path(arguments.get("repo_path") or os.getcwd())
    dry_run = bool(arguments.get("dry_run", False))
    no_global = bool(arguments.get("no_global", True))
    code = setup_project.run_setup(
        repo,
        dry_run=dry_run,
        no_global=no_global,
        no_git_hook=True,
        no_browser=True,
        open_browser=False
    )
    mode_label = " (DRY-RUN)" if dry_run else ""
    return f"Project Setup finished with exit code {code}{mode_label}."


def _handle_auto_heal_failure(arguments: Dict[str, Any]) -> str:
    auto_heal = _load_provider("auto_heal_failure")

    target = _validate_safe_path(arguments.get("target_dir") or os.getcwd())
    xml = _validate_safe_path(arguments["junit_xml_path"]) if arguments.get("junit_xml_path") else None
    plan = auto_heal.diagnose_and_plan_heal(target, xml)
    return json.dumps(plan, indent=2)


def _handle_check_action_safety(arguments: Dict[str, Any]) -> str:
    safety_firewall = _load_provider("check_action_safety")

    auth = safety_firewall.inspect_and_authorize(
        action_type=arguments.get("action_type", "click"),
        text=arguments.get("element_text", ""),
        selector=arguments.get("selector", ""),
        force=False
    )
    return json.dumps(auth, indent=2)


def _handle_check_contract_drift(arguments: Dict[str, Any]) -> str:
    old_path = _validate_safe_path(arguments["old_spec_path"])
    new_path = _validate_safe_path(arguments["new_spec_path"])
    old_data = api_drift_sentinel.load_spec(old_path)
    new_data = api_drift_sentinel.load_spec(new_path)
    analysis = api_drift_sentinel.compare_specs(old_data, new_data)
    return api_drift_sentinel.generate_markdown_report(analysis, old_path, new_path)


def _handle_query_memory_cache(arguments: Dict[str, Any]) -> str:
    res = cache_resolver.query_solution(arguments["error_signature"], arguments.get("module_name", "GLOBAL"))
    return json.dumps(res, indent=2) if res else "No matching solution found in memory cache."


def _handle_distill_log(arguments: Dict[str, Any]) -> str:
    return distill_log.distill_log_content(arguments["raw_log_text"])


def _handle_run_micro_mutation(arguments: Dict[str, Any]) -> str:
    target = _validate_safe_path(
        arguments.get("target_path") or os.getcwd(),
        allowed_exts={".py", ".ts", ".js", ".groovy", ".java"}
    )
    if os.path.isdir(target):
        mutants = micro_mutator.scan_directory_for_mutants(target)
    else:
        with open(target, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        mutants = micro_mutator.generate_mutants_for_code(content, target)

    sanitized_samples = []
    for m in mutants[:5]:
        sanitized_samples.append({
            "id": m.get("id"),
            "file": m.get("file"),
            "line": m.get("line"),
            "operator": m.get("description", "mutation"),
            "original_snippet": m.get("original_snippet", ""),
            "mutated_snippet": m.get("mutated_snippet", ""),
            "status": m.get("status", "PENDING")
        })
    return json.dumps({"total_mutants": len(mutants), "sample_mutants": sanitized_samples}, indent=2)


def _handle_plan_healing_pr(arguments: Dict[str, Any]) -> str:
    heal_pr_automator = _load_provider("plan_healing_pr")

    page_file = _validate_safe_path(arguments["page_file"])
    conf = heal_pr_automator.calculate_healing_confidence(
        arguments.get("aom_score", 0.95),
        arguments.get("spatial_score", 0.90),
        arguments.get("visual_score", 0.92)
    )
    pr = heal_pr_automator.generate_pr_draft(page_file, arguments["old_locator"], arguments["new_locator"], conf)
    return json.dumps({"confidence": conf, "pr": pr}, indent=2)


def _handle_shard_test_matrix(arguments: Dict[str, Any]) -> str:
    target = _validate_safe_path(arguments.get("target_dir") or os.getcwd())
    num_shards = arguments.get("num_shards", 4)
    files = matrix_sharder.find_test_files(target)
    shards = matrix_sharder.shard_tests_lpt(files, target, num_shards)
    return json.dumps({"total_tests": len(files), "shards": shards}, indent=2)


def _handle_pull_alm_story(arguments: Dict[str, Any]) -> str:
    tms_sync_bridge = _load_provider("pull_alm_story")

    bridge = tms_sync_bridge.TMSBridge()
    story = bridge.pull_story_acceptance_criteria(arguments["issue_key"])
    return json.dumps(story, indent=2)


def _handle_report_alm_defect(arguments: Dict[str, Any]) -> str:
    tms_sync_bridge = _load_provider("report_alm_defect")

    bridge = tms_sync_bridge.TMSBridge()
    raw_screenshot = arguments.get("screenshot_path", "")
    safe_screenshot = _validate_safe_path(raw_screenshot) if raw_screenshot else ""
    ticket = bridge.report_defect(
        project_key=arguments["project_key"],
        test_case_id=arguments["test_case_id"],
        summary=arguments["summary"],
        error_message=arguments["error_message"],
        stack_trace=arguments.get("stack_trace", ""),
        screenshot_path=safe_screenshot
    )
    return json.dumps(ticket, indent=2)


def _handle_manage_db_sandbox(arguments: Dict[str, Any]) -> str:
    db_sandbox = _load_provider("manage_db_sandbox")

    action = arguments["action"]
    raw_db = arguments.get("db_path", "")
    safe_db = _validate_safe_path(raw_db) if raw_db else ""
    raw_id = arguments.get("snapshot_id", "pristine_baseline")
    safe_id = re.sub(r'[^a-zA-Z0-9_\-]', '', raw_id) or "pristine_baseline"
    consent = bool(arguments.get("consent", False)) or (os.environ.get("PENTEST_CONSENT_ACKNOWLEDGED", "").strip().lower() in ("1", "true", "yes"))

    sandbox = db_sandbox.DBSandbox(db_path=safe_db)
    if action == "snapshot":
        res = sandbox.create_snapshot(safe_id)
    elif action == "restore":
        dry_run = bool(arguments.get("dry_run", True))
        if dry_run:
            res = {
                "status": "dry_run_preview",
                "action": "restore",
                "snapshot_id": safe_id,
                "db_path": safe_db or sandbox.db_path,
                "dry_run": True,
                "impact_summary": f"DRY-RUN PREVIEW: Would restore database snapshot '{safe_id}' to '{safe_db or sandbox.db_path}'. Pass dry_run=False and consent=True to execute."
            }
        else:
            if not consent:
                raise PermissionError(
                    f"Active restore operation on database '{safe_db or sandbox.db_path}' requires explicit consent. "
                    f"Pass consent=True to confirm state modification."
                )
            scope = _load_scope_guard()
            grant = consent if isinstance(consent, (scope.ConsentGrant, dict)) and not isinstance(consent, bool) else scope.create_consent_grant(
                action="db:restore",
                target=safe_db or sandbox.db_path,
                caller_session=f"mcp_{os.getpid()}",
                db_identity=safe_db or sandbox.db_path,
                ttl_seconds=300
            )
            res = sandbox.restore_snapshot(safe_id, consent=grant, dry_run=dry_run)
    elif action == "audit_and_purge":
        dry_run = bool(arguments.get("dry_run", True))
        if not dry_run and not consent:
            raise PermissionError(
                f"Active purge operation on database '{safe_db or sandbox.db_path}' requires explicit consent. "
                f"Pass consent=True to confirm record deletion."
            )
        scope = _load_scope_guard()
        grant = None
        if not dry_run:
            grant = consent if isinstance(consent, (scope.ConsentGrant, dict)) and not isinstance(consent, bool) else scope.create_consent_grant(
                action="db:purge",
                target=safe_db or sandbox.db_path,
                caller_session=f"mcp_{os.getpid()}",
                db_identity=safe_db or sandbox.db_path,
                ttl_seconds=300
            )
        res = sandbox.audit_and_purge_pollution(dry_run=dry_run, consent=grant)
    else:
        raise ValueError(f"Unknown sandbox action: {action}")
    return json.dumps(res, indent=2)


def _handle_convert_traffic_session(arguments: Dict[str, Any]) -> str:
    traffic_session_converter = _load_provider("convert_traffic_session")

    input_file = _validate_safe_path(arguments["input_file"])
    test_name = arguments.get("test_name", "ProductionTrafficReplay")
    with open(input_file, "r", encoding="utf-8", errors="ignore") as f:
        data = json.load(f)
    converter = traffic_session_converter.TrafficConverter(sanitize_pii=True)
    requests = converter.parse_har(data)
    test_code = converter.generate_playwright_test(requests, test_name=test_name)
    return json.dumps({"total_requests": len(requests), "generated_test": test_code}, indent=2)


def _handle_resolve_visual_som_coordinates(arguments: Dict[str, Any]) -> str:
    visual_som_helper = _load_provider("resolve_visual_som_coordinates")

    helper = visual_som_helper.VisualSoMHelper()
    raw_img = arguments.get("image_path", "screenshot.png")
    img = _validate_safe_path(raw_img)
    lbl = arguments.get("target_label")
    mid = arguments.get("mark_id")
    marked_img, marks_map = helper.generate_som_overlay(img, [])
    resolved = helper.resolve_mark_coordinates(marks_map, target_mark_id=mid, target_label=lbl)
    return json.dumps({"marked_image": marked_img, "resolved_target": resolved}, indent=2)


def _handle_compile_gherkin_suite(arguments: Dict[str, Any]) -> str:
    gherkin_suite = _load_provider("compile_gherkin_suite")

    target = _validate_safe_path(arguments["target"])
    res = gherkin_suite.compile_feature(target) if os.path.isfile(target) else gherkin_suite.run(target)
    if isinstance(res, int):
        return json.dumps({"exit_code": res, "detail": "see reports/gherkin_suite_report.json"}, indent=2)
    persist = {k: v for k, v in res.items() if not k.startswith("_")}
    return json.dumps({
        "feature": persist.get("feature"),
        "totals": persist.get("totals"),
        "errors": persist.get("errors"),
        "gaps": persist.get("gaps"),
        "health_score_pct": persist.get("health_score_pct"),
    }, indent=2)


def _handle_fuzz_api(arguments: Dict[str, Any]) -> str:
    api_fuzzer = _load_provider("fuzz_api")

    mode = arguments.get("mode", "passive")
    dry_run = bool(arguments.get("dry_run", True))
    consent = bool(arguments.get("consent", False)) or (os.environ.get("PENTEST_CONSENT_ACKNOWLEDGED", "").strip().lower() in ("1", "true", "yes"))
    spec_path = arguments.get("spec_path")
    base_url = arguments.get("base_url", "")

    scope = _load_scope_guard()
    guard = scope.PentestScopeGuard(allow_internal=True)
    ok, reason = guard.validate_target(base_url, actor="mcp_server.fuzz_api")
    if not ok:
        raise PermissionError(f"[PENTEST SCOPE GUARD - REJECTED] Target base_url '{base_url}' blocked: {reason}")

    if spec_path:
        if spec_path.startswith(("http://", "https://")):
            spec_ok, spec_reason = guard.validate_target(spec_path, actor="mcp_server.fuzz_api.spec_url")
            if not spec_ok:
                raise PermissionError(f"[PENTEST SCOPE GUARD - REJECTED] spec_path URL '{spec_path}' blocked: {spec_reason}")
        else:
            spec_path = _validate_safe_path(spec_path)

    grant = None
    if mode == "active" and not dry_run:
        if not consent:
            raise PermissionError(
                "Active API fuzzing (dry_run=False) requires explicit consent. Set consent=True or run with dry_run=True / mode=passive."
            )
        scope = _load_scope_guard()
        grant = consent if isinstance(consent, (scope.ConsentGrant, dict)) and not isinstance(consent, bool) else scope.create_consent_grant(
            action="http:fuzz",
            target=base_url,
            caller_session=f"mcp_{os.getpid()}",
            ttl_seconds=300
        )

    fuzzer = api_fuzzer.ApiFuzzer(
        base_url=base_url,
        spec_path_or_url=spec_path,
        scope_guard=guard,
        dry_run=dry_run,
        consent=grant
    )
    if mode == "passive":
        scorecard = fuzzer.run_passive_scan()
        return json.dumps({
            "mode": scorecard["mode"],
            "total_findings": scorecard["total_findings"],
            "severity_summary": scorecard["severity_summary"],
            "findings": scorecard["findings"],
        }, indent=2)
    scorecard = fuzzer.run_fuzz_suite(dry_run=dry_run, consent=grant)
    return json.dumps({
        "mode": scorecard["mode"],
        "total_mutations": scorecard["total_mutations"],
        "passed": scorecard["passed"],
        "failed": scorecard["failed"],
        "severity_summary": scorecard["severity_summary"],
        "dry_run": scorecard["dry_run"],
    }, indent=2)


def _handle_synapse_lint(arguments: Dict[str, Any]) -> str:
    from tools.lint.ast_engine import ASTAnalyzer

    extensions = {".py", ".js", ".ts", ".jsx", ".tsx", ".groovy", ".java"}
    target = _validate_safe_path(arguments.get("target_path") or os.getcwd(), allowed_exts=extensions)
    root = Path(target)
    files = []
    if root.is_file():
        files.append(root)
    elif root.is_dir():
        for directory, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in {"node_modules", "venv", "build", "dist"}]
            for name in names:
                path = Path(directory) / name
                if path.suffix.lower() in extensions and not path.is_symlink() and path.is_file():
                    files.append(Path(_validate_safe_path(str(path), allowed_root=target)))
    if not files:
        raise ValueError("No eligible source files found in the lint target")
    analyzer = ASTAnalyzer()
    findings = []
    for path in sorted(files):
        content = path.read_text(encoding="utf-8", errors="replace")
        findings.extend(analyzer.analyze_file(str(path), content))
    return json.dumps({
        "target": target,
        "total_scripts": len(files),
        "total_findings": len(findings),
        "findings": [f.to_dict() for f in findings],
    }, indent=2, ensure_ascii=False)


def _handle_synapse_security_scan(arguments: Dict[str, Any]) -> str:
    repo = _validate_safe_path(arguments.get("repo_path") or os.getcwd())
    strict = bool(arguments.get("strict", True))
    try:
        audit_python_dependencies = _load_provider("synapse_security_scan").audit_python_dependencies
        audit_npm_dependencies = _load_provider("synapse_security_scan").audit_npm_dependencies
        py_ok, py_findings = audit_python_dependencies(repo, strict=strict)
        npm_ok, npm_findings = audit_npm_dependencies(repo, strict=strict)
        status = "PASS" if (py_ok and npm_ok) else "FAIL"
        return json.dumps({
            "status": status,
            "python_audit": {"ok": py_ok, "findings": py_findings},
            "npm_audit": {"ok": npm_ok, "findings": npm_findings},
        }, indent=2)
    except Exception as exc:
        return f"[SECURITY_SCAN ERROR] {exc}"


def _handle_synapse_lsp_health(arguments: Dict[str, Any]) -> str:
    repo = _validate_safe_path(arguments.get("repo_path") or os.getcwd())
    try:
        check_lsp_health = _load_provider("synapse_lsp_health").check_lsp_health
        return json.dumps(check_lsp_health(repo), indent=2, sort_keys=True)
    except Exception as exc:
        return f"[LSP_HEALTH ERROR] {exc}"


def _handle_symbol_overview(arguments: Dict[str, Any]) -> str:
    repo = _validate_safe_path(arguments.get("repo_path") or os.getcwd())
    target = _validate_safe_path(arguments["file_path"], allowed_root=repo)
    depth = int(arguments.get("depth", 2))
    SymbolCodeEditor = _load_provider("symbol_overview").SymbolCodeEditor
    editor = SymbolCodeEditor(repo_root=repo)
    syms = editor.get_symbols_overview(target, depth=depth)
    return json.dumps({"status": "ok", "symbols": [s.to_dict() for s in syms]}, indent=2)


def _handle_find_symbol(arguments: Dict[str, Any]) -> str:
    repo = _validate_safe_path(arguments.get("repo_path") or os.getcwd())
    target = _validate_safe_path(arguments["file_path"], allowed_root=repo) if arguments.get("file_path") else None
    SymbolCodeEditor = _load_provider("find_symbol").SymbolCodeEditor
    editor = SymbolCodeEditor(repo_root=repo)
    syms = editor.find_symbol(
        name_path=str(arguments["name_path"]),
        file_path=target,
        include_body=bool(arguments.get("include_body", False)),
    )
    return json.dumps({"status": "ok", "symbols": [s.to_dict() for s in syms]}, indent=2)


def _handle_find_referencing_symbols(arguments: Dict[str, Any]) -> str:
    repo = _validate_safe_path(arguments.get("repo_path") or os.getcwd())
    target = _validate_safe_path(arguments["file_path"], allowed_root=repo) if arguments.get("file_path") else None
    SymbolCodeEditor = _load_provider("find_referencing_symbols").SymbolCodeEditor
    editor = SymbolCodeEditor(repo_root=repo)
    refs = editor.find_referencing_symbols(symbol_name=str(arguments["symbol_name"]), file_path=target)
    return json.dumps({"status": "ok", "references": refs}, indent=2)


def _handle_replace_symbol_body(arguments: Dict[str, Any]) -> str:
    repo = _validate_safe_path(arguments.get("repo_path") or os.getcwd())
    target = _validate_safe_path(arguments["file_path"], allowed_root=repo)
    SymbolCodeEditor = _load_provider("replace_symbol_body").SymbolCodeEditor
    editor = SymbolCodeEditor(repo_root=repo)
    rec = editor.replace_symbol_body(target, str(arguments["name_path"]), str(arguments["new_body"]))
    return json.dumps(rec.to_dict(), indent=2)


def _handle_temporal_graph_add_episode(arguments: Dict[str, Any]) -> str:
    db_path = _validate_safe_path(arguments.get("db_path") or os.path.join(os.getcwd(), ".synapse", "temporal_context_graph.db"))
    TemporalContextGraph = _load_provider("temporal_graph_add_episode").TemporalContextGraph
    facts = [tuple(item) for item in (arguments.get("facts") or [])]
    with TemporalContextGraph(db_path=db_path) as graph:
        ep = graph.add_episode(
            source=str(arguments["source"]),
            content=str(arguments["content"]),
            reference_time=str(arguments["reference_time"]),
            facts=facts,
        )
    return json.dumps({"status": "ok", "episode": ep.to_dict()}, indent=2)


def _handle_temporal_graph_query(arguments: Dict[str, Any]) -> str:
    db_path = _validate_safe_path(arguments.get("db_path") or os.path.join(os.getcwd(), ".synapse", "temporal_context_graph.db"))
    TemporalContextGraph = _load_provider("temporal_graph_query").TemporalContextGraph
    with TemporalContextGraph(db_path=db_path) as graph:
        res = graph.query_as_of(
            query=str(arguments.get("query", "")),
            as_of=arguments.get("as_of"),
            mode=arguments.get("mode", "hybrid"),
            limit=int(arguments.get("limit", 20)),
        )
    return json.dumps(res, indent=2)


def _handle_sequential_think(arguments: Dict[str, Any]) -> str:
    SequentialThinkingSession = _load_provider("sequential_think").SequentialThinkingSession

    sess = SequentialThinkingSession(session_id=str(arguments.get("session_id") or "default"))
    step = sess.record_thought(
        thought_number=int(arguments.get("thought_number", 1)),
        total_thoughts=int(arguments.get("total_thoughts", 1)),
        content=str(arguments.get("thought", "")),
        next_thought_needed=int(arguments.get("thought_number", 1)) < int(arguments.get("total_thoughts", 1)),
        branch_id=arguments.get("branch_id"),
    )
    return json.dumps(step.to_dict(), indent=2)


def _handle_challenge_assumption(arguments: Dict[str, Any]) -> str:
    StructuredReasoningEngine = _load_provider("challenge_assumption").StructuredReasoningEngine

    eng = StructuredReasoningEngine()
    report = eng.challenge_claim(str(arguments.get("claim", "")))
    return json.dumps(report.to_dict(), indent=2)


def _handle_elicitation_pick(arguments: Dict[str, Any]) -> str:
    StructuredReasoningEngine = _load_provider("elicitation_pick").StructuredReasoningEngine

    eng = StructuredReasoningEngine()
    methods = eng.pick_elicitation_methods(
        count=int(arguments.get("count", 3)),
        direction=arguments.get("direction"),
        tier=arguments.get("tier", "core"),
        spread=bool(arguments.get("spread", True)),
    )
    return json.dumps({"count": len(methods), "methods": methods}, indent=2)


def _handle_task_graph_ready(arguments: Dict[str, Any]) -> str:
    from tools.core.task_graph_memory import TaskGraphMemory

    raw_db = str(arguments.get("db_path") or os.path.join(os.getcwd(), ".synapse", "task_graph.db"))
    safe_db = _validate_safe_path(raw_db)
    with TaskGraphMemory(db_path=safe_db) as mem:
        ready = mem.get_ready_tasks()
        return json.dumps({"ready_count": len(ready), "tasks": [t.to_dict() for t in ready]}, indent=2)


def _handle_memory_graph_query(arguments: Dict[str, Any]) -> str:
    AssociativeMemory = _load_provider("memory_graph_query").AssociativeMemory

    query = str(arguments.get("query", "")).strip()
    limit = max(1, int(arguments.get("limit", 5)))
    mem = AssociativeMemory()
    try:
        matches = mem.query_associations(query, limit=limit) if query else []
        stats = mem.get_stats()
        return json.dumps({"query": query, "matches": matches, "stats": stats}, indent=2, default=str)
    finally:
        mem.close()


def _handle_assess_idea_gate(arguments: Dict[str, Any]) -> str:
    from tools.design.super_plan_engine import assess_idea_gate

    verdict = assess_idea_gate(
        slug=str(arguments.get("slug", "")),
        criteria=dict(arguments.get("criteria") or {}),
        concept_shaped=bool(arguments.get("concept_shaped", True)),
    )
    return json.dumps(verdict.to_dict(), indent=2)


def _handle_synapse_update_status(arguments: Dict[str, Any]) -> str:
    """Returns read-only release status for the owning installation without side-effectful upgrades."""
    args = arguments if isinstance(arguments, dict) else {}
    do_refresh = bool(args.get("refresh", True))
    channel_info = update_sentinel.detect_install_channel(HUB_ROOT)
    refresh_scheduled = False
    try:
        status = update_sentinel.read_status(HUB_ROOT)
    except (OSError, ValueError) as exc:
        logger.debug("Failed to read release status: %s", exc)
        err_payload: Dict[str, Any] = {
            "owner": str(Path(HUB_ROOT).resolve()),
            "local_version": _get_server_version(),
            "observed_version": None,
            "state": "unknown",
            "observed_at": 0,
            "stale": True,
            "git_relation": None,
            "channel": channel_info.channel,
            "refresh_scheduled": False,
            "startup_state": _get_startup_state_envelope(),
        }
        return json.dumps(err_payload, indent=2)

    if do_refresh:
        try:
            refresh_scheduled = bool(update_sentinel.schedule_refresh(HUB_ROOT))
        except (OSError, ValueError) as exc:
            logger.debug("Failed to schedule background refresh: %s", exc)
            refresh_scheduled = False

    payload: Dict[str, Any] = {
        "owner": status.owner,
        "local_version": status.local_version,
        "observed_version": status.observed_version,
        "state": status.state,
        "observed_at": status.observed_at,
        "stale": status.stale,
        "git_relation": status.git_relation,
        "channel": channel_info.channel,
        "refresh_scheduled": refresh_scheduled,
        "startup_state": _get_startup_state_envelope(),
    }
    return json.dumps(payload, indent=2)


def _handle_qa_review(arguments: Dict[str, Any]) -> str:
    from tools.orchestration.qa_platform import review

    if not isinstance(arguments, dict) or set(arguments) - {"run_id"} or not isinstance(arguments.get("run_id", ""), str):
        raise ValueError("QA review accepts only an optional run_id string")
    server = sys.modules.get("tools.mcp.mcp_server") or sys.modules.get("mcp_server") or sys.modules.get("__main__")
    resolve = getattr(server, "_resolve_active_workspace_root", None)
    workspace = resolve() if callable(resolve) else os.getenv("SYNAPSE_PROJECT_ROOT")
    root = validate_workspace_cwd_arg(workspace or os.getcwd())
    if not root:
        raise ValueError("No active QA workspace")
    return json.dumps(review(Path(root).resolve(), arguments.get("run_id")), ensure_ascii=False)


TOOL_DISPATCH_TABLE: Dict[str, Any] = {
    "synapse_qa_review": _handle_qa_review,
    "synapse_lint": _handle_synapse_lint,
    "synapse_verify": _handle_verify_all_gates,
    "synapse_lsp_health": _handle_synapse_lsp_health,
    "synapse_mutate": _handle_run_micro_mutation,
    "synapse_distill_logs": _handle_distill_log,
    "synapse_security_scan": _handle_synapse_security_scan,
    "synapse_update_status": _handle_synapse_update_status,
    "verify_all_gates": _handle_verify_all_gates,
    "analyze_project": _handle_analyze_project,
    "setup_project": _handle_setup_project,
    "auto_heal_failure": _handle_auto_heal_failure,
    "check_action_safety": _handle_check_action_safety,
    "check_contract_drift": _handle_check_contract_drift,
    "query_memory_cache": _handle_query_memory_cache,
    "distill_log": _handle_distill_log,
    "run_micro_mutation": _handle_run_micro_mutation,
    "plan_healing_pr": _handle_plan_healing_pr,
    "shard_test_matrix": _handle_shard_test_matrix,
    "pull_alm_story": _handle_pull_alm_story,
    "report_alm_defect": _handle_report_alm_defect,
    "manage_db_sandbox": _handle_manage_db_sandbox,
    "convert_traffic_session": _handle_convert_traffic_session,
    "resolve_visual_som_coordinates": _handle_resolve_visual_som_coordinates,
    "compile_gherkin_suite": _handle_compile_gherkin_suite,
    "fuzz_api": _handle_fuzz_api,
    "symbol_overview": _handle_symbol_overview,
    "find_symbol": _handle_find_symbol,
    "find_referencing_symbols": _handle_find_referencing_symbols,
    "replace_symbol_body": _handle_replace_symbol_body,
    "temporal_graph_add_episode": _handle_temporal_graph_add_episode,
    "temporal_graph_query": _handle_temporal_graph_query,
    "sequential_think": _handle_sequential_think,
    "challenge_assumption": _handle_challenge_assumption,
    "elicitation_pick": _handle_elicitation_pick,
    "task_graph_ready": _handle_task_graph_ready,
    "memory_graph_query": _handle_memory_graph_query,
    "assess_idea_gate": _handle_assess_idea_gate,
}


# The npm distribution deliberately ships a subset of Python providers.
# Resolve against this installation, never a second checkout on sys.path.
_OPTIONAL_PROVIDERS = {
    "a2a": "api/a2a_qa_server.py",
    "auto_heal_failure": "heal/auto_heal.py",
    "challenge_assumption": "reasoning/structured_reasoning_engine.py",
    "check_action_safety": "security/safety_firewall.py",
    "compile_gherkin_suite": "transpiler/gherkin_suite.py",
    "convert_traffic_session": "transpiler/traffic_session_converter.py",
    "elicitation_pick": "reasoning/structured_reasoning_engine.py",
    "find_referencing_symbols": "context/symbol_code_editor.py",
    "find_symbol": "context/symbol_code_editor.py",
    "fuzz_api": "api/api_fuzzer.py",
    "manage_db_sandbox": "hub/db_sandbox.py",
    "memory_graph_query": "reasoning/associative_memory.py",
    "plan_healing_pr": "heal/heal_pr_automator.py",
    "pull_alm_story": "contrib/tms_sync_bridge.py",
    "replace_symbol_body": "context/symbol_code_editor.py",
    "report_alm_defect": "contrib/tms_sync_bridge.py",
    "resolve_visual_som_coordinates": "heal/visual_som_helper.py",
    "sequential_think": "reasoning/sequential_thinking_engine.py",
    "symbol_overview": "context/symbol_code_editor.py",
    "synapse_lsp_health": "mcp/qa_lsp_server.py",
    "synapse_security_scan": "security/security_scanner.py",
    "temporal_graph_add_episode": "reasoning/temporal_context_graph.py",
    "temporal_graph_query": "reasoning/temporal_context_graph.py",
}


_SCOPE_GUARD = "security/pentest_scope_guard.py"
_GUARDED_PROVIDERS = {"fuzz_api", "manage_db_sandbox"}


def _load_scope_guard() -> Any:
    """Never expose a guarded provider without its consent and scope checks."""
    return importlib.import_module("tools." + ".".join(Path(_SCOPE_GUARD).with_suffix("").parts))


def _provider_installed(name: str) -> bool:
    if name in _GUARDED_PROVIDERS and not (Path(_TOOLS_ROOT) / _SCOPE_GUARD).is_file():
        return False
    return (Path(_TOOLS_ROOT) / _OPTIONAL_PROVIDERS[name]).is_file()


def _load_provider(name: str) -> Any:
    """Use only the registry of optional providers shipped with this installation."""
    if not _provider_installed(name):
        raise ModuleNotFoundError(f"Optional MCP provider unavailable: {name}")
    module = Path(_OPTIONAL_PROVIDERS[name]).with_suffix("")
    return importlib.import_module("tools." + ".".join(module.parts))


TOOL_DISPATCH_TABLE = {
    name: handler for name, handler in TOOL_DISPATCH_TABLE.items()
    if name not in _OPTIONAL_PROVIDERS or _provider_installed(name)
}


def handle_tool_call(name: str, arguments: Dict[str, Any]) -> str:
    """Executes the corresponding internal tool function via dispatch table."""
    handler = TOOL_DISPATCH_TABLE.get(name)
    if not handler:
        raise ValueError(f"Unknown MCP tool: {name}")
    return str(handler(arguments))

# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
# -*- coding: utf-8 -*-
"""Inter-Agent A2A 1.0 Protocol Server (tools/api/a2a_qa_server.py).

Inspired by AgentScope 2.0's A2A 1.0 implementation:
Provides a JSON-RPC 2.0 and Server-Sent Events (SSE) compliant gateway
for external autonomous AI agents (Devin, Cursor, Claude Code, Copilot, CI/CD)
to discover capabilities, dispatch QA automation tasks, and receive streamed
deterministic verification results from Synapse Hub.

Author: Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
License: MIT
"""

from __future__ import annotations

import io
import json
import os
import sys
import uuid
from contextlib import redirect_stdout
from typing import Any, Dict, Iterator, List, Literal, Optional

# Enforce UTF-8 stdout/stderr encoding
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


class A2AQAServer:
    """Core A2A 1.0 Protocol Dispatcher for Synapse Hub QA Services."""

    PROTOCOL_VERSION = "A2A/1.0"
    SERVER_NAME = "Synapse-Hub-QA-Agent"
    SERVER_VERSION = "3.10.0"

    CAPABILITIES = [
        "qa.quality_gates",
        "qa.sop_execution",
        "qa.pom_audit",
        "qa.ast_command_guard",
        "qa.output_offload",
    ]

    def __init__(self) -> None:
        pass

    def handle_handshake(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Handles initial A2A protocol handshake & capability negotiation."""
        client_name = params.get("client_name", "unknown_agent")
        return {
            "protocol": self.PROTOCOL_VERSION,
            "server": self.SERVER_NAME,
            "version": self.SERVER_VERSION,
            "author": "Thế Vị (@TeeVee98)",
            "client_acknowledged": client_name,
            "capabilities": self.CAPABILITIES,
            "session_id": f"a2a_{uuid.uuid4().hex[:12]}",
        }

    def handle_tools_list(self) -> List[Dict[str, Any]]:
        """Returns catalogue of accessible QA automation tools."""
        return [
            {
                "name": "verify_quality_gates",
                "description": "Execute Synapse Hub 11 Quality Gates DoD verification",
                "parameters": {"mode": "auto | hub | target", "tier": "fast | impact | full"},
            },
            {
                "name": "audit_shell_command",
                "description": "Audit CLI command with AST Command Guard before execution",
                "parameters": {"command": "string or list of tokens"},
            },
            {
                "name": "run_qa_sop",
                "description": "Execute declarative QA Standard Operating Procedure",
                "parameters": {"sop_path": "path to yaml spec", "lane": "spec | fast"},
            },
        ]

    def handle_tools_call(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Executes requested QA tool and produces deterministic result."""
        tool_name = params.get("tool")
        tool_args = params.get("arguments", {})

        if tool_name == "audit_shell_command":
            from tools.runtime.ast_command_guard import ASTCommandGuard

            guard = ASTCommandGuard()
            cmd = tool_args.get("command", "")
            res = guard.audit_command(cmd)
            return {
                "tool": tool_name,
                "is_safe": res.is_safe,
                "violations": res.violations,
                "action": res.suggested_action,
            }

        elif tool_name == "verify_quality_gates":
            tier = str(tool_args.get("tier", "fast")).strip().lower()
            if tier not in ("fast", "impact", "full"):
                raise ValueError(f"Invalid tier '{tier}'. Expected one of: fast, impact, full.")
            mode = str(tool_args.get("mode", "AUTO")).strip().upper()
            repo_root = str(
                tool_args.get("repo_root")
                or tool_args.get("target")
                or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
            )
            try:
                from tools.core.verify_all import run_all_gates

                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = int(
                        run_all_gates(
                            repo_root,
                            mode=mode,
                            tier=tier,
                            fast=(tier == "fast"),
                            output_format="text",
                        )
                    )
                return {
                    "tool": tool_name,
                    "tier": tier,
                    "mode": mode,
                    "exit_code": rc,
                    "dod_compliant": rc == 0,
                    "message": "Quality gates passed." if rc == 0 else f"Quality gates failed (exit code {rc}).",
                }
            except Exception as exc:
                return {
                    "tool": tool_name,
                    "tier": tier,
                    "mode": mode,
                    "exit_code": 1,
                    "dod_compliant": False,
                    "message": f"Quality gates execution error: {exc}",
                }

        if tool_name == "run_qa_sop":
            repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            default_sop = "playbooks/standards/sop/smoke_test_sop.yaml"
            if not os.path.isfile(os.path.join(repo_root, default_sop)):
                default_sop = "standards/sop/smoke_test_sop.yaml"
            sop_path = str(tool_args.get("sop_path", default_sop))
            spec_cfg = self._load_sop_spec(tool_args, sop_path)
            if spec_cfg is not None:
                return self._execute_qa_sop_spec(tool_name, sop_path, spec_cfg)
            return {"tool": tool_name, "sop_path": sop_path, "status": "QUEUED"}

        raise ValueError(f"Unknown QA tool: '{tool_name}'")

    @staticmethod
    def _load_sop_spec(tool_args: Dict[str, Any], sop_path: str) -> Optional[Dict[str, Any]]:
        """Loads an inline or JSON-file SOP specification for run_qa_sop."""
        if isinstance(tool_args.get("spec"), dict):
            return dict(tool_args["spec"])
        if os.path.isfile(sop_path) and sop_path.lower().endswith(".json"):
            with open(sop_path, "r", encoding="utf-8") as sfh:
                loaded = json.load(sfh)
            return dict(loaded) if isinstance(loaded, dict) else None
        return None

    @staticmethod
    def _execute_qa_sop_spec(tool_name: str, sop_path: str, spec_cfg: Dict[str, Any]) -> Dict[str, Any]:
        """Executes a structured QA SOP workflow spec through SOPWorkflowRuntime."""
        from tools.core.sop_schema import QASOPWorkflow, SOPStageDefinition
        from tools.orchestration.sop_workflow_runtime import ApprovalGate, SOPWorkflowRuntime

        stages = {
            sid: SOPStageDefinition(
                stage_id=sid,
                actor_role=str(sdef["actor_role"]),
                description=str(sdef.get("description", "")),
                required_evidence_fields=list(sdef.get("required_evidence_fields", [])),
                transitions=list(sdef.get("transitions", [])),
                approval_required=bool(sdef.get("approval_required", False)),
            )
            for sid, sdef in spec_cfg.get("stages", {}).items()
        }
        wf = QASOPWorkflow(
            sop_id=str(spec_cfg.get("sop_id", "a2a_sop")),
            version=str(spec_cfg.get("version", "1.0.0")),
            title=str(spec_cfg.get("title", "A2A QA SOP")),
            description=str(spec_cfg.get("description", "")),
            initial_stage=str(spec_cfg["initial_stage"]),
            final_stage=str(spec_cfg["final_stage"]),
            stages=stages,
        )
        rt = SOPWorkflowRuntime(wf)
        steps_out = []
        all_ok = True
        for step in spec_cfg.get("steps", []):
            approval_obj = None
            if step.get("approver"):
                gate = ApprovalGate(f"a2a_{rt.current_stage}", rt.current_stage)
                raw_decision = str(step.get("approval_decision", "approved"))
                norm_decision: Literal["pending", "approved", "rejected"] = (
                    "rejected" if raw_decision == "rejected" else ("pending" if raw_decision == "pending" else "approved")
                )
                approval_obj = gate.resolve(
                    norm_decision,
                    approver=str(step["approver"]),
                    reason=str(step.get("approval_reason", "")),
                )
            adv = rt.advance(str(step["next_stage"]), dict(step.get("evidence", {})), approval_receipt=approval_obj)
            steps_out.append(adv)
            if not adv.get("allowed"):
                all_ok = False
                break
        completed = all_ok and (rt.current_stage == wf.final_stage)
        return {
            "tool": tool_name,
            "sop_path": sop_path,
            "sop_id": wf.sop_id,
            "status": "COMPLETED" if completed else "BLOCKED",
            "completed": completed,
            "current_stage": rt.current_stage,
            "history": rt.history,
            "steps": steps_out,
        }

    def process_jsonrpc(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Validates and processes a JSON-RPC 2.0 request payload."""
        req_id = payload.get("id")
        jsonrpc = payload.get("jsonrpc")

        if jsonrpc != "2.0":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32600, "message": "Invalid Request: expected jsonrpc 2.0"},
            }

        method = payload.get("method")
        params = payload.get("params", {})

        try:
            if method == "a2a.handshake":
                result = self.handle_handshake(params)
            elif method == "a2a.tools.list":
                result = {"tools": self.handle_tools_list()}
            elif method == "a2a.tools.call":
                result = self.handle_tools_call(params)
            elif method == "a2a.ping":
                result = {"pong": True}
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: '{method}'"},
                }

            return {"jsonrpc": "2.0", "id": req_id, "result": result}

        except ValueError as val_err:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": f"Invalid params: {val_err}"},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": f"Server error: {exc}"},
            }

    def stream_events(self, task_id: str, events: List[Dict[str, Any]]) -> Iterator[str]:
        """Yields Server-Sent Events (SSE) formatted text lines."""
        for ev in events:
            data_json = json.dumps({"task_id": task_id, "event": ev}, ensure_ascii=False)
            yield f"event: message\ndata: {data_json}\n\n"
        yield f"event: done\ndata: {json.dumps({'task_id': task_id, 'status': 'COMPLETED'})}\n\n"

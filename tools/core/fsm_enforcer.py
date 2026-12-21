#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Enterprise 5-Stage QA Multi-Agent Finite State Machine (FSM) Enforcer
---------------------------------------------------------------------
Converts the descriptive 5-stage markdown workflow into an executable,
tamper-evident state machine enforced by code:
  Stage 1: DISCOVERY        (Actor: live-explorer)       -> Requires DOM/AOM discovery contract
  Stage 2: CODE_SYNTHESIS   (Actor: pom-crafter)         -> Requires synthesized PageClass/script
  Stage 3: HEADLESS_EXEC    (Actor: test-runner)         -> Requires test run evidence (JUnit/exitcode)
  Stage 4: AUTOPSY_HEAL     (Actor: failure-analyst)     -> Requires autopsy triage (or PASSED waiver)
  Stage 5: ACCEPTANCE_DOD   (Actor: quality-gatekeeper)  -> Requires 10 Quality Gates verification

Usage:
  python tools/core/fsm_enforcer.py start --session-id "SESS_001"
  python tools/core/fsm_enforcer.py advance --stage DISCOVERY --actor live-explorer --evidence '{"target": "login"}'
  python tools/core/fsm_enforcer.py advance --stage CODE_SYNTHESIS --actor pom-crafter --evidence '{"files": ["LoginPage.ts"]}'
  python tools/core/fsm_enforcer.py advance --stage HEADLESS_EXEC --actor test-runner --evidence '{"exit_code": 0}'
  python tools/core/fsm_enforcer.py advance --stage AUTOPSY_HEAL --actor failure-analyst --evidence '{"status": "PASSED"}'
  python tools/core/fsm_enforcer.py advance --stage ACCEPTANCE_DOD --actor quality-gatekeeper --evidence '{"gates": 10}'
  python tools/core/fsm_enforcer.py verify-compliance
  python -m tools.core.fsm_middleware check-precondition --action write_to_file
"""
import os
import sys

_CORE_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_ROOT = os.path.dirname(_CORE_DIR)
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT, _CORE_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)



import json
import uuid
import hmac
import hashlib
import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from tools.core import cli_runtime  # noqa: F401 - shared UTF-8 console setup
from tools.core.contract_verifier import ContractViolationError
from state_machine import FsmSessionStatus, build_state_envelope


def verify_fsm_stage_postcondition(
    result: Dict[str, Any],
    prev_history_len: int,
    new_history_len: int,
) -> None:
    """Enforces monotonic stage-history progression and non-empty proof token on PASS transitions."""
    if result.get("status") != "PASS":
        return
    token = result.get("proof_token")
    if not isinstance(token, str) or not token.strip():
        raise ContractViolationError(
            "FsmEnforcer.advance_stage",
            "ensures",
            "PASS transition must emit a non-empty proof_token string",
        )
    if new_history_len != prev_history_len + 1:
        raise ContractViolationError(
            "FsmEnforcer.advance_stage",
            "ensures",
            f"stage_history must grow monotonically by 1 ({prev_history_len} -> {new_history_len})",
        )

FSM_SESSION_TRANSITIONS: Dict[str, Tuple[str, ...]] = {
    FsmSessionStatus.INITIALIZED.value: (FsmSessionStatus.IN_PROGRESS.value,),
    FsmSessionStatus.IN_PROGRESS.value: (FsmSessionStatus.COMPLETED.value,),
    FsmSessionStatus.COMPLETED.value: (),
}

STAGES_ORDER = [
    "DISCOVERY",
    "CODE_SYNTHESIS",
    "HEADLESS_EXEC",
    "AUTOPSY_HEAL",
    "ACCEPTANCE_DOD"
]

DEFAULT_STAGE_ACTORS = {
    "DISCOVERY": ["live-explorer", "test-designer"],
    "CODE_SYNTHESIS": ["pom-crafter", "api-engineer"],
    "HEADLESS_EXEC": ["test-runner", "perf-engineer", "api-engineer"],
    "AUTOPSY_HEAL": ["failure-analyst"],
    "ACCEPTANCE_DOD": ["quality-gatekeeper"]
}

def load_stage_actors() -> Dict[str, List[str]]:
    """Loads FSM stage actors dynamically from declarative agents_manifest.json."""
    manifest_path = os.path.join(_REPO_ROOT, "agents_manifest.json")
    if not os.path.exists(manifest_path):
        manifest_path = os.path.join(os.getcwd(), "agents_manifest.json")
    if os.path.exists(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            stages = data.get("fsm_stages", {})
            if stages:
                return {k: v.get("actors", []) for k, v in stages.items()}
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass
    return DEFAULT_STAGE_ACTORS

STAGE_ACTORS = load_stage_actors()

DEFAULT_SPECIALIST_HOOKS: Dict[str, List[str]] = {
    "DISCOVERY": ["spec-miner"],
    "CODE_SYNTHESIS": ["code-simplifier", "database-reviewer"],
    "HEADLESS_EXEC": ["build-error-resolver"],
    "AUTOPSY_HEAL": ["silent-failure-hunter"],
    "ACCEPTANCE_DOD": ["pr-test-analyzer", "silent-failure-hunter"],
}


def load_specialist_hooks(repo_root: Optional[str] = None) -> Dict[str, List[str]]:
    """Loads per-stage specialist hook bindings from agents_manifest.json."""
    base_root = _REPO_ROOT if repo_root is None else repo_root
    manifest_path = os.path.join(base_root, "agents_manifest.json")
    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            stages = data.get("fsm_stages", {})
            if isinstance(stages, dict) and stages:
                return {
                    stage_name: list(stage_cfg.get("specialist_hooks", []))
                    for stage_name, stage_cfg in stages.items()
                    if isinstance(stage_cfg, dict)
                }
        except (OSError, json.JSONDecodeError) as exc:
            sys.stderr.write(f"Notice: load_specialist_hooks fallback for {manifest_path}: {exc}\n")
    return {k: list(v) for k, v in DEFAULT_SPECIALIST_HOOKS.items()}


STAGE_SPECIALIST_HOOKS = load_specialist_hooks()


@dataclass(frozen=True)
class OrthogonalAuditVerdictDTO:
    allowed: bool
    actor_id: str
    stage: str
    builder_family: str
    auditor_family: str
    waived: bool
    error_code: Optional[str] = None


def infer_model_family(model_id: str) -> str:
    """Infers canonical provider model family from a model identifier."""
    normalized = str(model_id or "").strip().lower()
    if not normalized:
        return ""
    if "gemini" in normalized or "google" in normalized:
        return "gemini"
    if "claude" in normalized or "anthropic" in normalized:
        return "anthropic"
    if normalized.startswith(("gpt-", "o1", "o3", "o4")) or "openai" in normalized or "codex" in normalized:
        return "openai"
    if "deepseek" in normalized:
        return "deepseek"
    if normalized.startswith(("ollama-", "vllm-", "qwen", "llama", "local")):
        return "local_openai"
    return normalized.split("-", 1)[0]


def enforce_orthogonal_auditor(
    actor_id: str,
    stage: str,
    builder_model: str,
    auditor_model: str,
    waiver_reason: Optional[str] = None,
    repo_root: Optional[Path | str] = None,
) -> OrthogonalAuditVerdictDTO:
    """Blocks same-model-family self-certification when requires_orthogonal_auditor is true unless waived."""
    root_str = str(repo_root) if repo_root is not None else None
    binding = resolve_actor_model_binding(actor_id, repo_root=root_str)
    requires_ortho = bool(binding.get("requires_orthogonal_auditor", False))
    builder_family = infer_model_family(builder_model)
    auditor_family = infer_model_family(auditor_model)

    if not requires_ortho:
        return OrthogonalAuditVerdictDTO(
            allowed=True,
            actor_id=actor_id,
            stage=stage,
            builder_family=builder_family,
            auditor_family=auditor_family,
            waived=False,
            error_code=None,
        )

    if not builder_family or not auditor_family:
        return OrthogonalAuditVerdictDTO(
            allowed=False,
            actor_id=actor_id,
            stage=stage,
            builder_family=builder_family,
            auditor_family=auditor_family,
            waived=False,
            error_code="ORTHOGONAL_MODEL_UNSPECIFIED",
        )

    if builder_family == auditor_family:
        if waiver_reason and str(waiver_reason).strip():
            return OrthogonalAuditVerdictDTO(
                allowed=True,
                actor_id=actor_id,
                stage=stage,
                builder_family=builder_family,
                auditor_family=auditor_family,
                waived=True,
                error_code=None,
            )
        return OrthogonalAuditVerdictDTO(
            allowed=False,
            actor_id=actor_id,
            stage=stage,
            builder_family=builder_family,
            auditor_family=auditor_family,
            waived=False,
            error_code="ORTHOGONAL_AUDITOR_VIOLATION",
        )

    return OrthogonalAuditVerdictDTO(
        allowed=True,
        actor_id=actor_id,
        stage=stage,
        builder_family=builder_family,
        auditor_family=auditor_family,
        waived=False,
        error_code=None,
    )


def resolve_actor_model_binding(actor_id: str, repo_root: Optional[str] = None) -> Dict[str, Any]:
    """Resolves declarative capability_tier and orthogonal-auditor requirement for an FSM actor."""
    from tools.core.model_registry import LEGACY_TIER_ALIASES, ModelRegistry

    base_root = _REPO_ROOT if repo_root is None else repo_root
    manifest_path = os.path.join(base_root, "agents_manifest.json")
    with open(manifest_path, "r", encoding="utf-8") as mfh:
        manifest = json.load(mfh)
    entries = list(manifest.get("personas", [])) + list(manifest.get("specialists", []))
    matched: Dict[str, Any] = next((item for item in entries if item.get("id") == actor_id), {})
    tier_key = str(matched.get("capability_tier", "code_workhorse")).strip().lower()
    tier_enum = LEGACY_TIER_ALIASES.get(tier_key, LEGACY_TIER_ALIASES["code_workhorse"])
    reg = ModelRegistry(
        manifest_path=os.path.join(base_root, "models_manifest.json"),
        config_path=os.path.join(base_root, "synapse.config.json"),
    )
    first_spec = next(iter(reg.list_models(tier=tier_enum)))
    return {
        "actor_id": actor_id,
        "capability_tier": tier_enum.value,
        "requires_orthogonal_auditor": bool(matched.get("requires_orthogonal_auditor")),
        "recommended_model": first_spec.model_id,
    }


def load_persona_prompt(actor_id: str, repo_root: Optional[str] = None) -> Dict[str, Any]:
    """Loads persona/specialist definition and prompt markdown from agents_manifest.json & ai-agents/."""
    root = repo_root or _REPO_ROOT
    manifest_path = os.path.join(root, "agents_manifest.json")
    entry_meta: Dict[str, Any] = {}
    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
            for group_key in ("personas", "specialists"):
                for item in manifest.get(group_key, []):
                    if item.get("id") == actor_id:
                        entry_meta = dict(item)
                        break
                if entry_meta:
                    break
        except (OSError, json.JSONDecodeError):
            entry_meta = {}

    rel_file = entry_meta.get("file")
    candidates = [os.path.join(root, rel_file)] if rel_file else []
    candidates.extend([
        os.path.join(root, "ai-agents", "personas", f"{actor_id}.md"),
        os.path.join(root, "ai-agents", "specialists", f"{actor_id}.md"),
    ])
    for cand in candidates:
        if cand and os.path.isfile(cand):
            with open(cand, "r", encoding="utf-8", errors="replace") as f:
                return {
                    "found": True,
                    "id": actor_id,
                    "name": entry_meta.get("name", actor_id),
                    "role": entry_meta.get("role", ""),
                    "file": os.path.relpath(cand, root),
                    "prompt": f.read(),
                }
    return {
        "found": False,
        "id": actor_id,
        "name": entry_meta.get("name", actor_id),
        "role": entry_meta.get("role", ""),
        "file": rel_file,
        "prompt": "",
    }

# Formal Stage Evidence Contract Schemas
STAGE_EVIDENCE_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "DISCOVERY": {
        "required_any": ["selectors", "locators", "target_url", "url", "target", "element", "elements", "dom_hash", "aom_nodes", "test_cases", "matrix", "story", "spec", "requirements"],
        "description": "Requires DOM/AOM discovery contract (target URL, selectors, elements list, or requirement/test matrix specification)."
    },
    "CODE_SYNTHESIS": {
        "required_any": ["pages", "files", "scripts", "page_classes", "file", "classes", "matrix", "api_matrix", "endpoints"],
        "description": "Requires synthesized PageClass, API test matrix, or test script file list/signatures."
    },
    "HEADLESS_EXEC": {
        "required_fields": ["exit_code"],
        "field_types": {"exit_code": int},
        "description": "Requires headless execution exit_code (int) and optional test summary/artifact."
    },
    "AUTOPSY_HEAL": {
        "required_any": ["verdict", "status", "waiver", "root_cause", "patch", "triage", "action"],
        "description": "Requires triage analysis, root_cause & patch, or waiver (e.g. PASSED_NO_HEAL_NEEDED)."
    },
    "ACCEPTANCE_DOD": {
        "required_any": ["gates_passed", "gates", "verify_all_passed", "passed_gates", "summary"],
        "description": "Requires 10 Quality Gates DoD verification evidence."
    }
}


def validate_stage_evidence(stage: str, evidence: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """Validates that stage evidence adheres to its formal data contract schema."""
    if not isinstance(evidence, dict) or not evidence:
        return False, f"Stage '{stage}' requires a non-empty evidence dictionary."

    schema = STAGE_EVIDENCE_SCHEMAS.get(stage)
    if not schema:
        return True, None

    if "required_fields" in schema:
        for rf in schema["required_fields"]:
            if rf not in evidence:
                return False, f"Stage '{stage}' evidence missing mandatory field '{rf}'. {schema['description']}"

    if "field_types" in schema:
        for f, expected_type in schema["field_types"].items():
            if f in evidence and not isinstance(evidence[f], expected_type):
                return False, f"Stage '{stage}' evidence field '{f}' must be of type {expected_type.__name__}, got {type(evidence[f]).__name__}."

    if "required_any" in schema:
        has_any = any(k in evidence for k in schema["required_any"])
        if not has_any:
            return False, f"Stage '{stage}' evidence missing required context. Must include at least one of: {schema['required_any']}. {schema['description']}"

    return True, None


def compute_proof_token(session_id: str, stage: str, actor: str, evidence: Dict[str, Any], timestamp: str) -> Tuple[str, str]:
    """
    Computes a tamper-evident cryptographic HMAC-SHA256 proof token for stage signoff.
    Returns (proof_token, evidence_hash).
    """
    canonical_ev = json.dumps(evidence, sort_keys=True, separators=(",", ":"))
    ev_hash = hashlib.sha256(canonical_ev.encode("utf-8")).hexdigest()
    payload = f"{session_id}:{stage}:{actor}:{ev_hash}:{timestamp}"
    token_sig = hmac.new(session_id.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    token = f"proof_v2_{stage.lower()}_{token_sig}"
    return token, ev_hash


def verify_proof_token(session_id: str, stage: str, actor: str, evidence: Dict[str, Any], timestamp: str, token: str) -> bool:
    """Verifies that a proof token matches the evidence payload and has not been forged or tampered with."""
    expected_token, _ = compute_proof_token(session_id, stage, actor, evidence, timestamp)
    return hmac.compare_digest(token, expected_token)


def compute_artifact_hashes(artifacts: List[str], base_dir: Optional[str] = None) -> Dict[str, str]:
    """
    Computes cryptographic SHA-256 digests for physical artifact files on disk.
    Returns mapping of {artifact_path: sha256_hexdigest}.
    """
    hashes = {}
    for item in artifacts:
        target = os.path.join(base_dir, item) if base_dir and not os.path.isabs(item) else item
        if os.path.isfile(target):
            try:
                with open(target, "rb") as f:
                    file_bytes = f.read()
                hashes[item] = hashlib.sha256(file_bytes).hexdigest()
            except OSError:
                continue
    return hashes


def verify_artifact_integrity(session_state: Dict[str, Any], base_dir: Optional[str] = None) -> Tuple[bool, List[str]]:
    """
    Verifies that all physical artifact files referenced in the session match their recorded SHA-256 hashes.
    Returns (all_intact: bool, violations: List[str]).
    """
    violations = []
    completed = session_state.get("completed_stages", {})
    for stage_name, record in completed.items():
        evidence = record.get("evidence", {})
        recorded_hashes = evidence.get("artifact_hashes", {})
        for item, recorded_hash in recorded_hashes.items():
            target = os.path.join(base_dir, item) if base_dir and not os.path.isabs(item) else item
            if not os.path.isfile(target):
                violations.append(f"Stage '{stage_name}' artifact missing on disk: {item}")
                continue
            try:
                with open(target, "rb") as f:
                    current_bytes = f.read()
                current_hash = hashlib.sha256(current_bytes).hexdigest()
                if current_hash != recorded_hash:
                    violations.append(f"Stage '{stage_name}' artifact tampered on disk: {item} (expected {recorded_hash[:12]}..., got {current_hash[:12]}...)")
            except OSError as err:
                violations.append(f"Stage '{stage_name}' failed to read artifact: {item} ({err})")
    return len(violations) == 0, violations


class FsmEnforcer:
    """Executable finite state machine enforcing strict multi-agent workflow compliance."""

    def __init__(self, state_file: Optional[str] = None):
        if state_file:
            self.state_file = state_file
        elif os.environ.get("FSM_STATE_FILE"):
            self.state_file = os.environ["FSM_STATE_FILE"]
        else:
            repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
            self.state_file = os.path.join(repo_root, ".agent_memory", "fsm_session.json")

        os.makedirs(os.path.dirname(os.path.abspath(self.state_file)), exist_ok=True)
        self._load_state()

    def _load_state(self) -> None:
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, "r", encoding="utf-8") as f:
                    self.state = json.load(f)
            except Exception:
                self.state = self._empty_state()
        else:
            self.state = self._empty_state()

    def _save_state(self) -> None:
        tmp_file = f"{self.state_file}.{uuid.uuid4().hex[:8]}.tmp"
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=2, ensure_ascii=False)
        os.replace(tmp_file, self.state_file)

    def _empty_state(self) -> Dict[str, Any]:
        return {
            "session_id": f"sess_{uuid.uuid4().hex[:8]}",
            "lane": "spec",
            "current_stage": None,
            "stage_history": [],
            "completed_stages": {},
            "status": FsmSessionStatus.INITIALIZED.value,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }

    def start_session(
        self,
        session_id: Optional[str] = None,
        lane: str = "spec",
        sop_file: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Initializes a new workflow session with specified SDD execution lane and optional SOP."""
        lane_clean = (lane or "spec").lower().strip()
        if lane_clean not in ("fast", "spec", "experiment"):
            lane_clean = "spec"
        self.state = self._empty_state()
        if session_id:
            self.state["session_id"] = session_id
        self.state["lane"] = lane_clean
        self.state["status"] = FsmSessionStatus.IN_PROGRESS.value

        if sop_file:
            try:
                from tools.core.sop_schema import parse_sop_file, validate_sop_workflow

                wf = parse_sop_file(sop_file)
                valid, errors = validate_sop_workflow(wf)
                if not valid:
                    return {"status": "REJECTED", "error": f"Invalid SOP: {errors}"}
                self.state["sop_id"] = wf.sop_id
                self.state["sop_file"] = sop_file
                self.state["sop_stages"] = {k: v.to_dict() for k, v in wf.stages.items()}
                self.state["initial_stage"] = wf.initial_stage
                self.state["final_stage"] = wf.final_stage
            except Exception as err:
                return {"status": "REJECTED", "error": f"Failed to load SOP spec: {err}"}

        self._save_state()
        next_stage = self.state.get("initial_stage") or STAGES_ORDER[0]
        return {
            "status": "PASS",
            "session_id": self.state["session_id"],
            "lane": self.state["lane"],
            "sop_id": self.state.get("sop_id"),
            "current_stage": None,
            "next_required_stage": next_stage,
        }

    def _record_sop_stage(
        self, stage_upper: str, actor: str, evidence: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Record an authorized SOP transition and verify the proof before saving."""
        now_iso = datetime.now(timezone.utc).isoformat()
        proof_token, ev_hash = compute_proof_token(self.state["session_id"], stage_upper, actor, evidence, now_iso)
        prev_history_len = len(self.state["stage_history"])
        self.state["completed_stages"][stage_upper] = {
            "actor": actor,
            "evidence": evidence,
            "evidence_hash": ev_hash,
            "proof_token": proof_token,
            "signed_at": now_iso,
            "timestamp": now_iso,
        }
        self.state["current_stage"] = stage_upper
        self.state["stage_history"].append(
            {"stage": stage_upper, "actor": actor, "signed_at": now_iso, "timestamp": now_iso}
        )
        if stage_upper == self.state.get("final_stage"):
            self.state["status"] = FsmSessionStatus.COMPLETED.value
        sop_result = {
            "status": "PASS",
            "stage": stage_upper,
            "proof_token": proof_token,
            "sop_id": self.state.get("sop_id"),
            "workflow_status": self.state["status"]
        }
        verify_fsm_stage_postcondition(sop_result, prev_history_len, len(self.state["stage_history"]))
        self._save_state()
        return sop_result

    def advance_stage(
        self,
        stage: str,
        actor: str,
        evidence: Dict[str, Any],
        builder_model: Optional[str] = None,
        auditor_model: Optional[str] = None,
        waiver_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Advances workflow to the specified stage with evidence and orthogonal-auditor validation."""
        self._load_state()
        stage_upper = stage.upper().strip()

        # Handle Declarative SOP stage transition
        if self.state.get("sop_id"):
            sop_stages = self.state.get("sop_stages", {})
            if stage_upper not in sop_stages:
                return {
                    "status": "REJECTED",
                    "error": f"Invalid SOP stage '{stage}'. Must be one of: {list(sop_stages.keys())}"
                }
            s_def = sop_stages[stage_upper]
            expected_actor = s_def.get("actor_role")
            if expected_actor and actor != expected_actor and actor != "QA_ORCHESTRATOR":
                return {
                    "status": "REJECTED",
                    "error": f"Actor '{actor}' is not authorized for SOP stage '{stage_upper}'. Required: '{expected_actor}'."
                }
            current_stage = self.state.get("current_stage")
            if current_stage is None:
                if stage_upper != self.state.get("initial_stage"):
                    return {
                        "status": "REJECTED",
                        "error": f"Initial SOP stage must be '{self.state.get('initial_stage')}', got '{stage_upper}'."
                    }
            else:
                prev_def = sop_stages.get(current_stage, {})
                allowed_next = prev_def.get("transitions", [])
                if stage_upper not in allowed_next:
                    return {
                        "status": "REJECTED",
                        "error": f"Cannot transition from '{current_stage}' to '{stage_upper}'. Allowed: {allowed_next}."
                    }
            req_fields = s_def.get("required_evidence_fields", [])
            for rf in req_fields:
                if rf not in evidence:
                    return {
                        "status": "REJECTED",
                        "error": f"SOP stage '{stage_upper}' evidence missing required field: '{rf}'."
                    }
            return self._record_sop_stage(stage_upper, actor, evidence)

        if stage_upper not in STAGES_ORDER:
            return {
                "status": "REJECTED",
                "error": f"Invalid stage '{stage}'. Must be one of: {STAGES_ORDER}"
            }

        # Block experiment lane from reaching final DoD
        if self.state.get("lane") == "experiment" and stage_upper == "ACCEPTANCE_DOD":
            return {
                "status": "REJECTED",
                "error": "Experiment lane is sandboxed and blocked from ACCEPTANCE_DOD signoff."
            }

        target_idx = STAGES_ORDER.index(stage_upper)
        completed = self.state.get("completed_stages", {})

        # 1. Enforce strict sequential order (cannot jump stages)
        for prev_idx in range(target_idx):
            prev_stage = STAGES_ORDER[prev_idx]
            if prev_stage not in completed:
                return {
                    "status": "REJECTED",
                    "error": f"Cannot transition to stage '{stage_upper}'. Preceding stage '{prev_stage}' has not been completed."
                }

        # 2. Validate actor authorization (primary actors + bound specialist hooks)
        allowed_actors = list(STAGE_ACTORS.get(stage_upper, []))
        stage_hooks = list(load_specialist_hooks().get(stage_upper, []))
        authorized_actors = allowed_actors + [h for h in stage_hooks if h not in allowed_actors]
        if actor not in authorized_actors:
            return {
                "status": "REJECTED",
                "error": f"Actor '{actor}' is not authorized to sign off on stage '{stage_upper}'. Required: {authorized_actors}"
            }

        # 2b. Fail-closed orthogonal auditor check when model context or strict env is active
        eff_builder = builder_model if builder_model is not None else evidence.get("builder_model")
        eff_auditor = auditor_model if auditor_model is not None else evidence.get("auditor_model")
        eff_waiver = waiver_reason if waiver_reason is not None else evidence.get("waiver_reason")
        strict_ortho = os.environ.get("SYNAPSE_ENFORCE_ORTHOGONAL", "").strip().lower() in ("1", "true", "yes")
        ortho_verdict: Optional[OrthogonalAuditVerdictDTO] = None
        if strict_ortho or eff_builder is not None or eff_auditor is not None:
            ortho_verdict = enforce_orthogonal_auditor(
                actor_id=actor,
                stage=stage_upper,
                builder_model=str(eff_builder or ""),
                auditor_model=str(eff_auditor or ""),
                waiver_reason=str(eff_waiver) if eff_waiver is not None else None,
            )
            if not ortho_verdict.allowed:
                return {
                    "status": "REJECTED",
                    "error_code": ortho_verdict.error_code,
                    "error": (
                        f"Orthogonal auditor policy blocked '{actor}' on '{stage_upper}': "
                        f"builder_family='{ortho_verdict.builder_family}', "
                        f"auditor_family='{ortho_verdict.auditor_family}' ({ortho_verdict.error_code})."
                    ),
                    "orthogonal_audit": asdict(ortho_verdict),
                }

        # 3. Evidence contract schema validation
        valid, schema_err = validate_stage_evidence(stage_upper, evidence)
        if not valid:
            return {
                "status": "REJECTED",
                "error": schema_err
            }

        # 4. Automatic Physical Artifact SHA-256 Hashing
        artifact_candidates = []
        for key in ["files", "scripts", "pages", "page_classes", "artifacts"]:
            val = evidence.get(key)
            if isinstance(val, list):
                artifact_candidates.extend([str(v) for v in val if isinstance(v, str)])
            elif isinstance(val, str):
                artifact_candidates.append(val)
        if "file" in evidence and isinstance(evidence["file"], str):
            artifact_candidates.append(evidence["file"])

        if artifact_candidates:
            repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
            artifact_hashes = compute_artifact_hashes(artifact_candidates, base_dir=repo_root)
            if artifact_hashes:
                evidence["artifact_hashes"] = artifact_hashes

        now_iso = datetime.now(timezone.utc).isoformat()
        proof_token, ev_hash = compute_proof_token(
            self.state["session_id"],
            stage_upper,
            actor,
            evidence,
            now_iso
        )

        record = {
            "stage": stage_upper,
            "actor": actor,
            "sequence": len(self.state["stage_history"]) + 1,
            "proof_token": proof_token,
            "evidence_hash": ev_hash,
            "evidence": evidence,
            "timestamp": now_iso,
            "signed_at": now_iso,
        }

        prev_history_len = len(self.state["stage_history"])
        self.state["completed_stages"][stage_upper] = record
        self.state["stage_history"].append(record)
        self.state["current_stage"] = stage_upper
        self.state["updated_at"] = now_iso

        if len(self.state["completed_stages"]) == len(STAGES_ORDER):
            self.state["status"] = FsmSessionStatus.COMPLETED.value

        next_idx = target_idx + 1
        next_stage = STAGES_ORDER[next_idx] if next_idx < len(STAGES_ORDER) else None

        result = {
            "status": "PASS",
            "session_id": self.state["session_id"],
            "stage_advanced": stage_upper,
            "proof_token": proof_token,
            "next_required_stage": next_stage,
            "model_binding": resolve_actor_model_binding(actor),
            "specialist_hooks": stage_hooks,
            "orthogonal_audit": asdict(ortho_verdict) if ortho_verdict is not None else None,
            "workflow_completed": (self.state["status"] == "COMPLETED")
        }
        verify_fsm_stage_postcondition(result, prev_history_len, len(self.state["stage_history"]))
        self._save_state()
        return result

    def verify_compliance(self) -> Dict[str, Any]:
        """Audits workflow session to verify if task definition of done is legally satisfied."""
        self._load_state()

        # Handle Declarative SOP compliance check
        if self.state.get("sop_id"):
            final_stage = self.state.get("final_stage")
            completed = self.state.get("completed_stages", {})
            if final_stage and final_stage not in completed:
                return {
                    "status": "BLOCKED",
                    "compliant": False,
                    "session_id": self.state["session_id"],
                    "error": f"SOP workflow has not reached final stage '{final_stage}'. Current: '{self.state.get('current_stage')}'",
                }
            tampered = []
            for s_name, rec in completed.items():
                if not verify_proof_token(
                    self.state["session_id"],
                    s_name,
                    rec["actor"],
                    rec["evidence"],
                    rec.get("signed_at") or rec.get("timestamp", ""),
                    rec["proof_token"],
                ):
                    tampered.append(s_name)
            if tampered:
                return {
                    "status": "BLOCKED",
                    "compliant": False,
                    "session_id": self.state["session_id"],
                    "error": f"Cryptographic integrity failed for SOP stages: {tampered}",
                }
            return {
                "status": "PASS",
                "compliant": True,
                "session_id": self.state["session_id"],
                "sop_id": self.state.get("sop_id"),
                "completed_stages": list(completed.keys()),
                "summary": f"100% SOP '{self.state.get('sop_id')}' verified with valid cryptographic proof tokens.",
            }

        completed = self.state.get("completed_stages", {})
        missing = [s for s in STAGES_ORDER if s not in completed]

        if missing:
            return {
                "status": "BLOCKED",
                "compliant": False,
                "session_id": self.state["session_id"],
                "missing_stages": missing,
                "completed_count": f"{len(completed)}/{len(STAGES_ORDER)}",
                "error": f"Workflow is incomplete! Missing stages: {missing}"
            }

        # Cryptographic verification of all stage proof tokens
        tampered_stages = []
        for s in STAGES_ORDER:
            rec = completed[s]
            token = rec.get("proof_token", "")
            if token.startswith("proof_v2_"):
                is_valid = verify_proof_token(
                    self.state["session_id"],
                    s,
                    rec.get("actor", ""),
                    rec.get("evidence", {}),
                    rec.get("timestamp", ""),
                    token
                )
                if not is_valid:
                    tampered_stages.append(s)

        if tampered_stages:
            return {
                "status": "BLOCKED",
                "compliant": False,
                "session_id": self.state["session_id"],
                "error": f"Cryptographic integrity verification failed! Proof tokens for stages {tampered_stages} do not match evidence.",
                "tampered_stages": tampered_stages
            }

        # Physical artifact integrity verification
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        artifacts_ok, artifact_violations = verify_artifact_integrity(self.state, base_dir=repo_root)
        if not artifacts_ok:
            return {
                "status": "BLOCKED",
                "compliant": False,
                "session_id": self.state["session_id"],
                "error": f"Artifact integrity verification failed! {len(artifact_violations)} violation(s) detected.",
                "artifact_violations": artifact_violations
            }

        return {
            "status": "PASS",
            "compliant": True,
            "session_id": self.state["session_id"],
            "total_stages": len(STAGES_ORDER),
            "proof_tokens": {s: completed[s]["proof_token"] for s in STAGES_ORDER},
            "summary": "100% 5-Stage FSM workflow verified with valid cryptographic proof tokens."
        }

    def get_status(self) -> Dict[str, Any]:
        """Returns current FSM status with additive typed state_envelope."""
        self._load_state()
        completed = self.state.get("completed_stages", {})
        status_val = str(self.state.get("status", FsmSessionStatus.INITIALIZED.value))
        next_stage = next((s for s in STAGES_ORDER if s not in completed), None)
        recommended = None
        if status_val == FsmSessionStatus.INITIALIZED.value:
            recommended = "Start session via fsm_enforcer.py start"
        elif next_stage is not None:
            recommended = f"Advance stage '{next_stage}'"
        envelope = build_state_envelope(
            machine="fsm_session",
            current_state=status_val,
            transitions=FSM_SESSION_TRANSITIONS,
            terminal_states=(FsmSessionStatus.COMPLETED.value,),
            recommended_action=recommended,
            state_version=len(self.state.get("stage_history", [])) + 1,
        )
        return {
            "session_id": self.state["session_id"],
            "status": status_val,
            "current_stage": self.state.get("current_stage"),
            "completed_stages": list(completed.keys()),
            "progress_pct": round((len(completed) / len(STAGES_ORDER)) * 100.0, 1),
            "history_count": len(self.state.get("stage_history", [])),
            "state_envelope": envelope.to_dict(),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Enterprise 5-Stage QA Multi-Agent FSM Enforcer")
    subparsers = parser.add_subparsers(dest="subcommand", help="FSM subcommand to run")

    # start
    sp_start = subparsers.add_parser("start", help="Start new FSM session")
    sp_start.add_argument("--session-id", help="Optional custom session ID")
    sp_start.add_argument(
        "--lane",
        choices=["fast", "spec", "experiment"],
        default="spec",
        help="SDD Execution Lane (fast, spec, experiment; default: spec)",
    )
    sp_start.add_argument("--sop", help="Optional path to declarative SOP YAML/JSON spec file")

    # advance
    sp_adv = subparsers.add_parser("advance", help="Advance workflow stage")
    sp_adv.add_argument("--stage", required=True, help="Target stage")
    sp_adv.add_argument("--actor", required=True, help="Actor role submitting evidence")
    sp_adv.add_argument("--evidence", required=True, help="JSON string containing stage evidence")

    # verify-compliance
    subparsers.add_parser("verify-compliance", help="Verify full workflow compliance before DoD closure")

    # status
    subparsers.add_parser("status", help="Display current FSM status")

    args = parser.parse_args()
    enforcer = FsmEnforcer()

    if args.subcommand == "start":
        res = enforcer.start_session(
            args.session_id,
            lane=getattr(args, "lane", "spec"),
            sop_file=getattr(args, "sop", None),
        )
        print(json.dumps(res, indent=2))
        sys.exit(0)

    elif args.subcommand == "advance":
        try:
            ev = json.loads(args.evidence)
        except Exception as e:
            print(json.dumps({"status": "REJECTED", "error": f"Invalid JSON in evidence: {e}"}, indent=2))
            sys.exit(1)
        res = enforcer.advance_stage(args.stage, args.actor, ev)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["status"] == "PASS" else 1)

    elif args.subcommand == "verify-compliance":
        res = enforcer.verify_compliance()
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["status"] == "PASS" else 1)

    elif args.subcommand == "status":
        res = enforcer.get_status()
        print(json.dumps(res, indent=2))
        sys.exit(0)

    else:
        parser.print_help()
        sys.exit(1)


@dataclass(frozen=True)
class FailClosedGuardVerdict:
    """Typed fail-closed guard verdict combining FSM precondition and entropy status (M6 P1.4)."""
    allowed: bool
    reason: Optional[str]
    workflow_active: bool
    entropy_status: str
    code_write_permission: bool


_EMERGENCY_BREAKER_TRANSITIONS: Dict[str, Tuple[str, ...]] = {
    "CLOSED": ("OPEN",),
    "OPEN": ("CLOSED",),
}


# Safe, read-only tools that never require stage prerequisites
READ_ONLY_TOOLS = {
    "view_file",
    "list_dir",
    "grep_search",
    "find_by_name",
    "read_url_content",
    "ask_question",
    "manage_task",
    "schedule",
    "search_web"
}

# Code modification tools subject to DISCOVERY gate
CODE_MUTATION_TOOLS = {
    "write_to_file",
    "replace_file_content",
    "create_file",
    "edit_file",
    "synthesize_code"
}

# Test execution tools subject to CODE_SYNTHESIS gate
TEST_EXECUTION_TOOLS = {
    "run_test",
    "execute_test",
    "test_runner",
    "run_pytest",
    "run_playwright",
    "run_katalon"
}

# Final completion actions subject to DoD gate
COMPLETION_ACTIONS = {
    "complete_task",
    "finish_task",
    "close_task",
    "verify_dod",
    "verify_compliance",
    "done",
}


class FsmMiddleware:
    """Runtime Interceptor and Tool Proxy enforcing 5-Stage FSM Preconditions."""

    def __init__(self, enforcer: Optional[FsmEnforcer] = None, state_file: Optional[str] = None):
        self.enforcer = enforcer if enforcer is not None else FsmEnforcer(state_file=state_file)
        self._custom_guards: Dict[str, Tuple[str, Optional[Callable[[Dict[str, Any]], Tuple[bool, Optional[str]]]]]] = {}

    def register_guard(
        self,
        tool_or_action: str,
        required_stage: str,
        custom_validator: Optional[Callable[[Dict[str, Any]], Tuple[bool, Optional[str]]]] = None
    ) -> None:
        """Registers a custom precondition guard for a specific tool or action name."""
        self._custom_guards[tool_or_action.lower()] = (required_stage.upper(), custom_validator)

    def is_read_only(self, tool_or_action: str) -> bool:
        """Determines whether a tool is pure read-only inspection."""
        return tool_or_action.lower() in READ_ONLY_TOOLS

    def is_workflow_active(self, state: Optional[Dict[str, Any]] = None) -> bool:
        """
        Determines whether a controlled FSM workflow session is actively initialized/in progress.
        Uncontrolled/uninitialized sessions (status=='INITIALIZED' with 0 completed stages and no
        current_stage) return False for backward compatibility.
        """
        st = state if state is not None else self.enforcer.get_status()
        status_val = str(st.get("status", "")).upper()
        completed = st.get("completed_stages", [])
        current_stage = st.get("current_stage")
        return (
            status_val in {FsmSessionStatus.IN_PROGRESS.value, FsmSessionStatus.COMPLETED.value}
            or bool(completed)
            or (current_stage is not None)
        )

    def evaluate_guard_verdict(
        self,
        action_or_tool: str,
        context: Optional[Dict[str, Any]] = None,
        entropy_status: str = "VERIFIED",
    ) -> FailClosedGuardVerdict:
        """Evaluates FSM precondition together with semantic entropy status into a fail-closed verdict."""
        workflow_active = self.is_workflow_active()
        allowed, reason = self.check_precondition(action_or_tool, context=context)
        blocked_entropy = str(entropy_status).upper() in {"ERROR_REVIEW_REQUIRED", "HIGH_UNCERTAINTY", "BLOCKED"}
        code_write_permission = bool(allowed and not blocked_entropy)
        return FailClosedGuardVerdict(
            allowed=allowed,
            reason=reason,
            workflow_active=workflow_active,
            entropy_status=str(entropy_status),
            code_write_permission=code_write_permission,
        )

    def is_circuit_breaker_active(self, ctx: Optional[Dict[str, Any]] = None) -> Tuple[bool, Optional[str]]:
        """
        Checks whether an emergency circuit breaker is active to bypass DISCOVERY gate
        when the live explorer or browser CDP process hangs or times out.
        """
        env_token = os.environ.get("SYNAPSE_CIRCUIT_BREAKER_OVERRIDE")
        if env_token:
            return True, f"Environment variable SYNAPSE_CIRCUIT_BREAKER_OVERRIDE is set ({env_token})"

        if ctx:
            ctx_token = ctx.get("circuit_breaker_override") or ctx.get("emergency_override_token")
            if ctx_token:
                return True, f"Context override token provided: {ctx_token}"

        self.enforcer._load_state()
        cb_state = self.enforcer.state.get("circuit_breaker", {})
        if cb_state.get("tripped", False):
            return True, cb_state.get("reason", "Live Explorer CDP timeout")

        return False, None

    def trip_circuit_breaker(self, reason: str = "Live Explorer CDP hung") -> Dict[str, Any]:
        return self._set_circuit_breaker(True, reason)

    def reset_circuit_breaker(self) -> Dict[str, Any]:
        return self._set_circuit_breaker(False, None)

    def _set_circuit_breaker(self, tripped: bool, reason: Optional[str]) -> Dict[str, Any]:
        self.enforcer._load_state()
        state = "OPEN" if tripped else "CLOSED"
        envelope = build_state_envelope(
            machine="fsm_emergency_circuit_breaker",
            current_state=state,
            transitions=_EMERGENCY_BREAKER_TRANSITIONS,
            terminal_states=(),
            blocked_reason=reason,
            recommended_action=(
                "Resolve live explorer outage then call reset_circuit_breaker()."
                if tripped else "Normal FSM precondition enforcement active."
            ),
        ).to_dict()
        self.enforcer.state["circuit_breaker"] = {
            "tripped": tripped,
            "state": state,
            "reason": reason,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "state_envelope": envelope,
        }
        self.enforcer._save_state()
        return self.enforcer.state["circuit_breaker"]

    def check_precondition(
        self,
        action_or_tool: str,
        context: Optional[Dict[str, Any]] = None,
        session_id: Optional[str] = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Evaluates whether an action or tool invocation satisfies FSM prerequisites.
        Returns (is_allowed, rejection_reason).
        """
        tool_clean = action_or_tool.strip().lower()
        ctx = context or {}

        # 1. Read-only inspection tools are always permitted
        if self.is_read_only(tool_clean):
            return True, None

        state = self.enforcer.get_status()
        completed = state.get("completed_stages", [])

        # 2. Check custom registered guards first
        if tool_clean in self._custom_guards:
            req_stage, custom_fn = self._custom_guards[tool_clean]
            if req_stage not in completed:
                return False, (
                    f"FSM Interceptor BLOCKED '{action_or_tool}': Requires Stage '{req_stage}' "
                    f"to be completed first. Current completed stages: {completed}."
                )
            if custom_fn:
                valid, err = custom_fn(ctx)
                if not valid:
                    return False, f"FSM Interceptor custom validation failed for '{action_or_tool}': {err}"
            return True, None

        # 3. Rule: Code Synthesis / Code Mutation requires DISCOVERY stage completed with DOM/AOM proof
        if tool_clean in CODE_MUTATION_TOOLS or tool_clean == "code_synthesis":
            # If target file is scratch or planning, allow pass-through
            target_file = ctx.get("TargetFile") or ctx.get("target_file") or ctx.get("file") or ""
            if any(target_file.endswith(ext) for ext in (".tmp", ".log", "task_plan.md", "findings.md", "progress.md")):
                return True, None

            # Emergency Circuit Breaker check
            cb_active, cb_reason = self.is_circuit_breaker_active(ctx)
            if cb_active:
                sys.stderr.write(
                    f"[CIRCUIT_BREAKER] Emergency override active: Stage 1 DISCOVERY gate bypassed for '{action_or_tool}' ({cb_reason}).\n"
                )
                return True, None

            if "DISCOVERY" not in completed:
                return False, (
                    f"FSM Interceptor BLOCKED '{action_or_tool}': Modifying code or synthesizing PageClasses/tests "
                    f"requires Stage 1 (DISCOVERY) to be signed off by actor 'live-explorer' with valid "
                    f"live DOM/AOM proof before touching code. Current completed stages: {completed}."
                )

            # Check that DISCOVERY evidence contained actual DOM/AOM evidence
            self.enforcer._load_state()
            disc_record = self.enforcer.state.get("completed_stages", {}).get("DISCOVERY", {})
            disc_evidence = disc_record.get("evidence", {})
            dom_keys = {"selectors", "locators", "target_url", "url", "target", "element", "elements", "dom_hash", "aom_nodes"}
            if not any(k in disc_evidence for k in dom_keys):
                return False, (
                    f"FSM Interceptor BLOCKED '{action_or_tool}': Stage 1 (DISCOVERY) evidence does not contain "
                    f"valid DOM/AOM contract data. Evidence recorded: {list(disc_evidence.keys())}."
                )

            return True, None

        # 4. Rule: Headless Execution / Test Running requires CODE_SYNTHESIS stage completed
        cmd_str = str(ctx.get("CommandLine") or ctx.get("command") or ctx.get("cmd") or "").strip().lower()
        is_cmd_test_runner = any(cmd_str.startswith(r) or f" {r} " in f" {cmd_str} " for r in (
            "pytest", "playwright", "npx playwright", "katalon", "npm test", "npm run test", "gradle test"
        ))

        if tool_clean in TEST_EXECUTION_TOOLS or tool_clean == "headless_exec" or is_cmd_test_runner:
            if "CODE_SYNTHESIS" not in completed:
                return False, (
                    f"FSM Interceptor BLOCKED '{action_or_tool}': Headless test execution requires Stage 2 (CODE_SYNTHESIS) "
                    f"to be signed off by actor 'pom-crafter' with synthesized Page Classes/scripts first. "
                    f"Current completed stages: {completed}."
                )
            return True, None

        # 5. Rule: Autopsy & Self-Healing requires HEADLESS_EXEC executed
        if tool_clean in {"autopsy_heal", "heal", "auto_heal", "diagnose_failure"}:
            if "HEADLESS_EXEC" not in completed:
                return False, (
                    f"FSM Interceptor BLOCKED '{action_or_tool}': Failure autopsy & healing requires Stage 3 (HEADLESS_EXEC) "
                    f"to have run first. Current completed stages: {completed}."
                )
            return True, None

        # 6. Rule: Stage 5 (ACCEPTANCE_DOD) execution requires Stages 1-4 completed
        if tool_clean == "acceptance_dod":
            missing_prior = [s for s in STAGES_ORDER[:4] if s not in completed]
            if missing_prior:
                return False, (
                    f"FSM Interceptor BLOCKED '{action_or_tool}': Entering Stage 5 (ACCEPTANCE_DOD) requires "
                    f"preceding stages {missing_prior} to be completed first. Current: {completed}."
                )
            return True, None

        # 7. Rule: Task Completion / DoD Gatekeeper requires stages 1-5 completed and full cryptographic compliance
        if tool_clean in COMPLETION_ACTIONS:
            missing_prior = [s for s in STAGES_ORDER if s not in completed]
            if missing_prior:
                return False, (
                    f"FSM Interceptor BLOCKED task completion '{action_or_tool}': Preceding stages {missing_prior} "
                    f"must be completed before final DoD signoff."
                )

            # Audit full compliance token integrity
            comp = self.enforcer.verify_compliance()
            if not comp.get("compliant", False):
                return False, (
                    f"FSM Interceptor BLOCKED task completion: Full 5-stage FSM DoD verification failed: "
                    f"{comp.get('error', 'Incomplete compliance verification')}."
                )
            return True, None

        # 8. Fail-closed unknown action guard (M6 P1.4): block unrecognized actions during active workflow
        if self.is_workflow_active(state):
            return False, (
                f"UNKNOWN_ACTION_BLOCKED: Unrecognized action '{action_or_tool}' is rejected "
                f"while a controlled FSM workflow is active (status={state.get('status')}, "
                f"completed={completed}). Register a guard via register_guard() or invoke a sanctioned tool."
            )

        # Uncontrolled / uninitialized mode remains backward-compatible
        return True, None

    def intercept(
        self,
        tool_name: str,
        params: Optional[Dict[str, Any]] = None,
        handler: Optional[Callable[[Dict[str, Any]], Any]] = None
    ) -> Dict[str, Any]:
        """
        Intercepts a tool invocation. If preconditions pass, executes handler;
        otherwise intercepts and rejects immediately.
        """
        payload = params or {}
        allowed, reason = self.check_precondition(tool_name, payload)

        response = {"tool": tool_name, "precondition_passed": allowed}
        if not allowed:
            return {"status": "REJECTED_BY_FSM_INTERCEPTOR", **response, "error": reason}
        if handler is None:
            return {"status": "PASS", **response, "message": f"Preconditions satisfied for '{tool_name}'."}
        try:
            return {"status": "PASS", **response, "result": handler(payload)}
        except Exception as error:
            return {"status": "EXECUTION_ERROR", **response, "error": str(error)}


def fsm_middleware_main() -> None:
    parser = argparse.ArgumentParser(description="Runtime FSM Interceptor & Tool Proxy Middleware")
    subparsers = parser.add_subparsers(dest="subcommand", help="Command to run")

    # check-precondition
    sp_chk = subparsers.add_parser("check-precondition", help="Check if an action satisfies FSM preconditions")
    sp_chk.add_argument("--action", required=True, help="Tool or action name to evaluate")
    sp_chk.add_argument("--params", default="{}", help="Optional JSON parameters for the tool call")

    # intercept
    sp_int = subparsers.add_parser("intercept", help="Intercept tool invocation")
    sp_int.add_argument("--tool", required=True, help="Target tool name")
    sp_int.add_argument("--params", default="{}", help="JSON parameters")

    # status
    subparsers.add_parser("status", help="Get current FSM session and middleware status")

    # trip-circuit-breaker
    sp_trip = subparsers.add_parser("trip-circuit-breaker", help="Trip emergency circuit breaker to bypass DISCOVERY gate")
    sp_trip.add_argument("--reason", default="Live Explorer CDP hung", help="Reason for emergency bypass")

    # reset-circuit-breaker
    subparsers.add_parser("reset-circuit-breaker", help="Reset circuit breaker to normal FSM enforcement")

    args = parser.parse_args()
    middleware = FsmMiddleware()

    success = True
    if args.subcommand in ("check-precondition", "intercept"):
        try:
            params = json.loads(args.params)
        except json.JSONDecodeError:
            params = {}
        if args.subcommand == "check-precondition":
            success, reason = middleware.check_precondition(args.action, params)
            res = {"action": args.action, "allowed": success, "reason": reason}
        else:
            res = middleware.intercept(args.tool, params)
            success = res["precondition_passed"]
    elif args.subcommand == "status":
        res = middleware.enforcer.get_status()
    elif args.subcommand == "trip-circuit-breaker":
        res = {"status": "CIRCUIT_BREAKER_TRIPPED", "details": middleware.trip_circuit_breaker(reason=args.reason)}
    elif args.subcommand == "reset-circuit-breaker":
        res = {"status": "CIRCUIT_BREAKER_RESET", "details": middleware.reset_circuit_breaker()}
    else:
        parser.print_help()
        sys.exit(1)
    print(json.dumps(res, indent=2))
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

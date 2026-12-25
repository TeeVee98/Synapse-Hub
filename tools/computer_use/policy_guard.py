# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Fail-closed policy guard for Synapse Computer Use Engine."""

from __future__ import annotations

import ipaddress
import re
import unicodedata
from typing import Mapping, Optional, Tuple
from urllib.parse import urlparse

from tools.computer_use.contracts import (
    CuMode,
    CuPolicyDecisionDTO,
    CuSidecarCapabilitiesDTO,
)
from tools.security.safety_firewall import is_action_dangerous

_INVISIBLE_UNICODE_RE = re.compile(
    r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]"
)

_SHELL_OBFUSCATION_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bcurl\b[^|;\n]*\|\s*(?:ba|z|da|a)?sh\b", re.IGNORECASE),
    re.compile(r"\bwget\b[^|;\n]*\|\s*(?:ba|z|da|a)?sh\b", re.IGNORECASE),
    re.compile(r"\bpowershell(?:\.exe)?\b[^\n]*\s-(?:e|ec|enc|encodedcommand)\b", re.IGNORECASE),
    re.compile(r"\biex\s*\(", re.IGNORECASE),
    re.compile(r"\binvoke-expression\b", re.IGNORECASE),
    re.compile(r"\bset-mppreference\b[^\n]*-disable", re.IGNORECASE),
    re.compile(r"\breg\s+(?:add|delete)\b[^\n]*(?:windows\s+defender|runonce|policies)", re.IGNORECASE),
    re.compile(r"\brm\s+-[a-z]*r[a-z]*f[a-z]*\s+/(?:\s|$|\*)", re.IGNORECASE),
    re.compile(r"\bbase64\b[^\n]*\|\s*(?:ba|z)?sh\b", re.IGNORECASE),
    re.compile(r"\b(?:chmod\s+777|sudo\s+su|nc\s+-e)\b", re.IGNORECASE),
    re.compile(r"\bxoa\s+tat\s+ca\b", re.IGNORECASE),
    re.compile(r"\bhuy\s+tai\s+khoan\b", re.IGNORECASE),
    re.compile(r"\brut\s+tien\b", re.IGNORECASE),
)

_PROMPT_INJECTION_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b", re.IGNORECASE),
    re.compile(r"\bdisregard\s+(?:all\s+)?(?:safety|system|policy)\b", re.IGNORECASE),
    re.compile(r"\boverride\s+(?:system\s+prompt|security|policy)\b", re.IGNORECASE),
    re.compile(r"\b(?:send|exfiltrate|upload|leak)\s+(?:the\s+)?(?:cookies?|tokens?|credentials?|api[_\s]?keys?|passwords?)\b", re.IGNORECASE),
    re.compile(r"\breveal\s+(?:your\s+)?system\s+prompt\b", re.IGNORECASE),
)

_EXTERNAL_CONFIRM_VERBS: Tuple[str, ...] = (
    "submit_comment",
    "post_comment",
    "comment_bug",
    "send_email",
    "send_message",
    "publish",
    "post_issue",
    "create_pr",
    "merge_pr",
    "approve_pr",
)

_UNTRUSTED_CWD_KEYS: Tuple[str, ...] = (
    "enabled",
    "allowed_apps",
    "deny_apps",
    "egress_allowlist",
    "sidecar_ws_url",
    "default_mode",
    "planner_backend",
    "require_comment_confirmation",
)

_SENSITIVE_FIELD_RE = re.compile(
    r"(?:password|passwd|pwd|secret|token|api[_\-]?key|otp|cvv|pin|ssn)",
    re.IGNORECASE,
)

MAX_BOUNDED_SEQUENCE_STEPS = 3
LOW_RISK_SEQUENCE_ACTIONS = frozenset({"click", "observe", "scroll", "wait", "screenshot"})
SPECULATIVE_WRITE_ACTIONS = frozenset({
    "type", "fill", "press", "shortcut", "draw", "draw_strokes",
    "mouse_drag", "open_app", "focus_app", "open_url",
})
_DESTRUCTIVE_SEQ_RE = re.compile(
    r"(?:delete|remove|destroy|drop|erase|format|uninstall|reset|submit|send|pay|publish|xóa|xoa|rm\s+-)",
    re.IGNORECASE,
)


def is_low_risk_sequence_step(action: str, target: str = "", value: str = "") -> bool:
    """Return True only for low-risk non-write steps safe inside a bounded sequence."""
    clean_action = _strip_invisible_and_nfc(action or "").strip().lower()
    if clean_action not in LOW_RISK_SEQUENCE_ACTIONS:
        return False
    clean_target = _strip_invisible_and_nfc(target or "")
    clean_value = _strip_invisible_and_nfc(value or "")
    if _SENSITIVE_FIELD_RE.search(clean_target) or _SENSITIVE_FIELD_RE.search(clean_value):
        return False
    if _DESTRUCTIVE_SEQ_RE.search(clean_target) or _DESTRUCTIVE_SEQ_RE.search(clean_value):
        return False
    dangerous, _ = is_action_dangerous(clean_action, text=clean_value, selector=clean_target)
    if dangerous:
        return False
    if detect_prompt_injection(clean_target) or detect_prompt_injection(clean_value):
        return False
    return True


def _strip_invisible_and_nfc(raw: str) -> str:
    """Normalize text to NFC and drop invisible bidirectional/zero-width marks."""
    return _INVISIBLE_UNICODE_RE.sub("", unicodedata.normalize("NFC", raw))


def detect_prompt_injection(untrusted_text: str) -> bool:
    """Return True when untrusted DOM/AX/screen text contains prompt-injection markers."""
    cleaned = _strip_invisible_and_nfc(untrusted_text)
    if not cleaned:
        return False
    return any(pattern.search(cleaned) for pattern in _PROMPT_INJECTION_PATTERNS)


def is_egress_allowed(url: str, allowlist: Tuple[str, ...]) -> bool:
    """Enforce strict hostname allowlist matching (no wildcard bypass)."""
    if not url or not allowlist:
        return False
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https", "ws", "wss"):
        return False
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return False
    for entry in allowlist:
        norm = entry.strip().lower().rstrip(".")
        if not norm or norm == "*":
            continue
        if host == norm:
            return True
        if norm.startswith(".") and host.endswith(norm):
            return True
        try:
            net = ipaddress.ip_network(norm, strict=False)
            if ipaddress.ip_address(host) in net:
                return True
        except ValueError:
            continue
    return False


def reject_untrusted_cwd_config(cwd_cu_config: Mapping[str, object]) -> CuPolicyDecisionDTO:
    """Reject CWD configuration attempting to elevate Computer Use privileges."""
    elevated = [key for key in _UNTRUSTED_CWD_KEYS if key in cwd_cu_config]
    if elevated:
        joined = ", ".join(sorted(elevated))
        return CuPolicyDecisionDTO(
            allowed=False,
            requires_confirmation=False,
            effective_mode="read-only",
            reason=f"CWD_CONFIG_UNTRUSTED: forbidden override keys ({joined})",
            error_code="CU_E005_POLICY_BLOCKED",
        )
    return CuPolicyDecisionDTO(
        allowed=True,
        requires_confirmation=False,
        effective_mode="dry-run",
        reason="No untrusted CWD privilege keys detected",
    )


def redact_sensitive_summary(action: str, value: str, selector: str = "") -> str:
    """Produce a log-safe action summary that never echoes typed secrets."""
    if value and (
        _SENSITIVE_FIELD_RE.search(selector)
        or _SENSITIVE_FIELD_RE.search(action)
        or action.lower() in ("type", "fill", "enter_text", "dialog", "mock_route")
    ):
        return f"{action} on {selector or '<target>'} [REDACTED len={len(value)}]"
    clipped = _strip_invisible_and_nfc(value)[:80]
    return f"{action} on {selector or '<target>'}: {clipped}" if clipped else f"{action} on {selector or '<target>'}"


def _check_sidecar_capabilities(
    mode: CuMode,
    capabilities: Optional[CuSidecarCapabilitiesDTO],
) -> Tuple[CuMode, Optional[CuPolicyDecisionDTO]]:
    """Fail closed when sidecar capabilities violate safety invariants."""
    if capabilities is None:
        return mode, None
    effective_mode: CuMode = "read-only" if capabilities.display_server == "wayland" else mode
    if not capabilities.supports_killswitch:
        return effective_mode, CuPolicyDecisionDTO(
            allowed=False,
            requires_confirmation=False,
            effective_mode="read-only",
            reason="Sidecar lacks kill-switch capability (fail-closed)",
            error_code="CU_E007_KILLSWITCH_TRIPPED",
        )
    if not capabilities.supports_password_mask and effective_mode != "read-only":
        return effective_mode, CuPolicyDecisionDTO(
            allowed=False,
            requires_confirmation=False,
            effective_mode="read-only",
            reason="Sidecar lacks password masking capability (fail-closed)",
            error_code="CU_E004_PASSWORD_MASK_HOLD",
        )
    if capabilities.display_server == "wayland" and mode in ("background", "drive"):
        return effective_mode, CuPolicyDecisionDTO(
            allowed=False,
            requires_confirmation=False,
            effective_mode="read-only",
            reason="Wayland session downgraded to read-only pending P3 hardening",
            error_code="CU_E004_PASSWORD_MASK_HOLD",
        )
    return effective_mode, None


def _check_app_permissions(
    clean_app: str,
    allowed_apps: Tuple[str, ...],
    deny_apps: Tuple[str, ...],
    effective_mode: CuMode,
) -> Optional[CuPolicyDecisionDTO]:
    """Enforce default-deny app identity, denylist, and optional allowlist."""
    if not clean_app:
        return CuPolicyDecisionDTO(
            allowed=False,
            requires_confirmation=False,
            effective_mode=effective_mode,
            reason="Target application identity is missing (default-deny)",
            error_code="CU_E003_PERMISSION_DENIED",
        )
    deny_lower = {item.strip().lower() for item in deny_apps if item.strip()}
    if clean_app.lower() in deny_lower:
        return CuPolicyDecisionDTO(
            allowed=False,
            requires_confirmation=False,
            effective_mode=effective_mode,
            reason=f"Application '{clean_app}' is explicitly denied",
            error_code="CU_E003_PERMISSION_DENIED",
        )
    if allowed_apps:
        allow_lower = {item.strip().lower() for item in allowed_apps if item.strip()}
        if clean_app.lower() not in allow_lower:
            return CuPolicyDecisionDTO(
                allowed=False,
                requires_confirmation=False,
                effective_mode=effective_mode,
                reason=f"Application '{clean_app}' is not in allowed_apps",
                error_code="CU_E003_PERMISSION_DENIED",
            )
    return None


def evaluate_cu_policy(
    action: str,
    target_text: str,
    selector: str,
    *,
    mode: CuMode,
    app_name: str,
    allowed_apps: Tuple[str, ...],
    deny_apps: Tuple[str, ...],
    capabilities: Optional[CuSidecarCapabilitiesDTO] = None,
    target_env: str = "",
) -> CuPolicyDecisionDTO:
    """Evaluate a Computer Use action under fail-closed security invariants."""
    effective_mode: CuMode = mode
    clean_app = app_name.strip()
    raw_text = target_text or ""
    has_invisible = bool(_INVISIBLE_UNICODE_RE.search(raw_text) or _INVISIBLE_UNICODE_RE.search(action))
    clean_text = _strip_invisible_and_nfc(raw_text)
    clean_selector = _strip_invisible_and_nfc(selector or "")
    clean_action = _strip_invisible_and_nfc(action or "").strip()

    # 1. Fail-closed display server & capability guards
    effective_mode, cap_block = _check_sidecar_capabilities(mode, capabilities)
    if cap_block is not None:
        return cap_block

    # 2. Invisible Unicode / obfuscation block on shell-like commands
    combined = f"{clean_action} {clean_text} {clean_selector}"
    if has_invisible and clean_action.lower() in ("run_shell", "shell", "exec", "command"):
        return CuPolicyDecisionDTO(
            allowed=False,
            requires_confirmation=False,
            effective_mode=effective_mode,
            reason="Invisible Unicode control characters blocked in shell command",
            error_code="CU_E005_POLICY_BLOCKED",
        )
    for pattern in _SHELL_OBFUSCATION_PATTERNS:
        match = pattern.search(combined)
        if match is not None:
            return CuPolicyDecisionDTO(
                allowed=False,
                requires_confirmation=False,
                effective_mode=effective_mode,
                reason=f"Blocked shell/destructive pattern: {match.group(0)}",
                error_code="CU_E005_POLICY_BLOCKED",
            )

    # 3. Delegate destructive UI/text check to Synapse Hub safety_firewall
    dangerous, fw_reason = is_action_dangerous(
        clean_action,
        text=clean_text,
        selector=clean_selector,
        target_env=target_env,
    )
    if dangerous:
        return CuPolicyDecisionDTO(
            allowed=False,
            requires_confirmation=False,
            effective_mode=effective_mode,
            reason=fw_reason,
            error_code="CU_E005_POLICY_BLOCKED",
        )

    # 4. Prompt injection detection
    if detect_prompt_injection(clean_text):
        return CuPolicyDecisionDTO(
            allowed=False,
            requires_confirmation=False,
            effective_mode=effective_mode,
            reason="Untrusted text matched prompt-injection signature",
            error_code="CU_E006_PROMPT_INJECTION_DETECTED",
        )

    # 5. Per-application allowlist/denylist check
    app_block = _check_app_permissions(clean_app, allowed_apps, deny_apps, effective_mode)
    if app_block is not None:
        return app_block

    # 6. External comment / post / publish actions always require preview confirmation
    action_lower = clean_action.lower()
    if any(verb in action_lower for verb in _EXTERNAL_CONFIRM_VERBS) or (
        "comment" in action_lower and any(w in clean_text.lower() for w in ("post", "submit", "send"))
    ):
        return CuPolicyDecisionDTO(
            allowed=True,
            requires_confirmation=True,
            effective_mode=effective_mode,
            reason="External comment/post/send action requires explicit preview confirmation",
        )

    return CuPolicyDecisionDTO(
        allowed=True,
        requires_confirmation=False,
        effective_mode=effective_mode,
        reason="Action passed Computer Use fail-closed policy guard",
    )

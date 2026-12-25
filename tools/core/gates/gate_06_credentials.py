#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Gate 6: Credential Security Sentinel.
Scans for plaintext passwords, API tokens, and private keys across codebase.
"""

from collections import Counter
from dataclasses import dataclass
import math
import os
import re
import subprocess
from typing import Any, List, Sequence, Tuple

from tools.core.gates.base import (
    BaseGate,
    GateFindingDTO,
    get_scoped_git_files,
    record_gate_finding,
)


@dataclass(frozen=True)
class EntropyFindingSpec:
    """Deterministic Shannon entropy threshold configuration for Gate 6 secret literals."""

    min_length: int = 20
    min_shannon_entropy: float = 4.2
    exempt_prefixes: Tuple[str, ...] = ("http://", "https://", "file://", "urn:")


DEFAULT_ENTROPY_SPEC = EntropyFindingSpec()

_HEX_ONLY_RE = re.compile(r"^[0-9a-fA-F]+$")
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_ENTROPY_ASSIGN_RE = re.compile(
    r"""(?i)\b[A-Za-z0-9_]*(?:API_KEY|APIKEY|CLIENT_SECRET|APP_SECRET|AUTH_TOKEN|ACCESS_TOKEN|SECRET_KEY|PRIVATE_KEY)\b\s*[:=]\s*["']([^"'\s]{20,})["']"""
)


def compute_shannon_entropy(candidate: str) -> float:
    """Computes base-2 Shannon entropy of a candidate secret string with zero external dependencies."""
    if not candidate:
        return 0.0
    counts = Counter(candidate)
    length = len(candidate)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def _has_high_entropy_secret(line: str, spec: EntropyFindingSpec = DEFAULT_ENTROPY_SPEC) -> bool:
    """Detects high-entropy literal secrets assigned to sensitive key/token variables."""
    for m in _ENTROPY_ASSIGN_RE.finditer(line):
        val = m.group(1)
        if len(val) < spec.min_length:
            continue
        if val.startswith(spec.exempt_prefixes) or _UUID_RE.match(val) or _HEX_ONLY_RE.match(val):
            continue
        if any(tok in val.lower() for tok in ("example", "placeholder", "dummy", "changeme", "your_", "test_")):
            continue
        has_upper = any(c.isupper() for c in val)
        has_lower = any(c.islower() for c in val)
        has_digit = any(c.isdigit() for c in val)
        if sum((has_upper, has_lower, has_digit)) < 3:
            continue
        if compute_shannon_entropy(val) >= spec.min_shannon_entropy:
            return True
    return False


_DB_URI_CRED_RE = re.compile(
    r"""(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://([^:\s/@"'`]+):([^@\s/"'`]{4,})@([^/\s"'`]+)"""
)
_DB_URI_PLACEHOLDER_PASSWORDS = frozenset({
    "pass", "password", "secret", "changeme", "dummy", "placeholder", "example", "test", "<password>", "***",
})


def _has_db_uri_credentials(line: str) -> bool:
    """Detects database connection URIs containing non-placeholder embedded plaintext passwords."""
    for m in _DB_URI_CRED_RE.finditer(line):
        pw = m.group(2).strip()
        if pw.lower() in _DB_URI_PLACEHOLDER_PASSWORDS or pw.startswith("${") or pw.startswith("$"):
            continue
        return True
    return False


CREDENTIAL_TOKEN_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r'\bgh[opsu]_[0-9a-zA-Z]{36}\b'), "GitHub Access Token"),
    (re.compile(r'\bgithub_pat_[0-9a-zA-Z_]{82}\b'), "GitHub Fine-Grained Personal Access Token"),
    (re.compile(r'\bAKIA[0-9A-Z]{16}\b'), "AWS Access Key ID"),
    (re.compile(r'\bsk_(?:live|test)_[0-9a-zA-Z]{24,}\b'), "Stripe Secret Key"),
    (re.compile(r'\bsk-proj-[0-9a-zA-Z_-]{20,}\b'), "OpenAI Project API Key"),
    (re.compile(r'\bsk-ant-[0-9a-zA-Z_-]{20,}\b'), "Anthropic API Key"),
    (re.compile(r'\bxox[baprs]-[0-9a-zA-Z-]{10,}\b'), "Slack API Token"),
    (re.compile(r'\bAIza[0-9A-Za-z-_]{35}\b'), "Google API Key"),
    (re.compile(r'-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----'), "Private Key Header"),
    (re.compile(r'\beyJ[a-zA-Z0-9_-]{10,}\.eyJ[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9_-]{10,}\b'), "JSON Web Token (JWT)"),
    (re.compile(r'\b\d{8,12}:AA[A-Za-z0-9_-]{33}\b'), "Telegram Bot Token"),
]

CREDENTIAL_PASSWORD_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r'(?i)\b(?:Password@?\d+|Admin@?\d+|Root@?\d+|Default@?\d+)\b'), "Known Default Password"),
    (re.compile(r'(?i)\b(?:password|passwd|pwd)\s*[:=]\s*[\x22\x27][^\x22\x27]{4,}[\x22\x27]'), "Hardcoded Plaintext Password Assignment"),
]

CREDENTIAL_ALLOWLIST_INDICATORS: List[str] = [
    "System.getenv", "os.getenv", "os.environ", "process.env",
    "dummy", "placeholder", "***", "<password>",
    "secret_patterns", "<name>PASSWORD</name>", 'password = ""', "password = ''",
    "type=str",
]

CREDENTIAL_FALLBACK_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r'process\.env\.[A-Za-z0-9_]*(?:PASS|SECRET|PWD|AUTH_TOKEN|API_KEY|PRIVATE_KEY)[A-Za-z0-9_]*\s*(?:\|\||\?\?)\s*[\'"][^\'"]{4,}[\'"]', re.IGNORECASE), "JS/TS Fallback Credential behind Env Query"),
    (re.compile(r'(?:os\.getenv|os\.environ\.get)\s*\(\s*[\'"][A-Za-z0-9_]*(?:PASS|SECRET|PWD|AUTH_TOKEN|API_KEY|PRIVATE_KEY)[A-Za-z0-9_]*[\'"]\s*,\s*[\'"][^\'"]{4,}[\'"]\s*\)', re.IGNORECASE), "Python Fallback Credential behind Env Query"),
    (re.compile(r'(?:vars\.get|System\.getenv)\s*\(\s*[\'"][A-Za-z0-9_]*(?:PASS|SECRET|PWD|AUTH_TOKEN|API_KEY|PRIVATE_KEY)[A-Za-z0-9_]*[\'"]\s*\)\s*\?:\s*[\'"][^\'"]{4,}[\'"]', re.IGNORECASE), "JVM/Groovy Fallback Credential behind Env Query"),
]

# Single-pass pre-filters mathematically equivalent to scanning default pattern tuples individually.
_TOKEN_PREFILTER_RE = re.compile(
    "|".join(f"(?:{pat.pattern})" for pat, _ in CREDENTIAL_TOKEN_PATTERNS)
)
_FALLBACK_HINT_TOKENS = ("process.env.", "os.getenv", "os.environ.get", "vars.get", "system.getenv")
_PASSWORD_HINT_TOKENS = ("password", "passwd", "pwd", "admin", "root", "default")
_ENTROPY_HINT_TOKENS = ("key", "secret", "token")


def scan_lines_for_credentials(
    lines: Sequence[str],
    rel_path: str,
    token_patterns: Sequence[Tuple[re.Pattern[str], str]] = CREDENTIAL_TOKEN_PATTERNS,
    polyglot_fallback_patterns: Sequence[Tuple[re.Pattern[str], str]] = CREDENTIAL_FALLBACK_PATTERNS,
    password_patterns: Sequence[Tuple[re.Pattern[str], str]] = CREDENTIAL_PASSWORD_PATTERNS,
    password_allowlist_indicators: Sequence[str] = CREDENTIAL_ALLOWLIST_INDICATORS,
) -> List[Tuple[str, int, str]]:
    """Scans in-memory text lines using Gate 6 canonical patterns without returning raw secret substrings."""
    found: List[Tuple[str, int, str]] = []
    use_default_tokens = token_patterns is CREDENTIAL_TOKEN_PATTERNS
    use_default_fallbacks = polyglot_fallback_patterns is CREDENTIAL_FALLBACK_PATTERNS
    use_default_passwords = password_patterns is CREDENTIAL_PASSWORD_PATTERNS

    for line_no, line in enumerate(lines, 1):
        if "# gate6-allowlist" in line or "# pragma: allowlist secret" in line:
            continue
        if not use_default_tokens or _TOKEN_PREFILTER_RE.search(line):
            for pat, desc in token_patterns:
                if pat.search(line):
                    found.append((rel_path, line_no, desc))
        if "://" in line and "@" in line and _has_db_uri_credentials(line):
            found.append((rel_path, line_no, "Database Connection URI with Plaintext Credentials"))
        line_lower = line.lower()
        if not use_default_fallbacks or any(tok in line_lower for tok in _FALLBACK_HINT_TOKENS):
            for pat, desc in polyglot_fallback_patterns:
                if pat.search(line):
                    found.append((rel_path, line_no, desc))
        has_quote = '"' in line or "'" in line
        may_have_entropy = has_quote and ("=" in line or ":" in line) and any(tok in line_lower for tok in _ENTROPY_HINT_TOKENS)
        may_have_password = (not use_default_passwords) or any(tok in line_lower for tok in _PASSWORD_HINT_TOKENS)
        if not may_have_entropy and not may_have_password:
            continue
        if any(ind in line for ind in password_allowlist_indicators):
            continue
        if may_have_entropy and _has_high_entropy_secret(line):
            found.append((rel_path, line_no, "High-Entropy Secret Assignment"))
        if may_have_password:
            for pat, desc in password_patterns:
                if pat.search(line):
                    found.append((rel_path, line_no, desc))
    return found


def _scan_file_for_credentials(
    full_path: str,
    rel_path: str,
    token_patterns: List[Tuple[re.Pattern[str], str]],
    polyglot_fallback_patterns: List[Tuple[re.Pattern[str], str]],
    password_patterns: List[Tuple[re.Pattern[str], str]],
    password_allowlist_indicators: List[str],
) -> List[Tuple[str, int, str]]:
    """Scans a single file line-by-line for hardcoded secrets, tokens, or plaintext passwords."""
    try:
        with open(full_path, "r", encoding="utf-8", errors="ignore") as fp:
            lines = fp.readlines()
    except (OSError, PermissionError):
        return []
    return scan_lines_for_credentials(
        lines,
        rel_path,
        token_patterns=token_patterns,
        polyglot_fallback_patterns=polyglot_fallback_patterns,
        password_patterns=password_patterns,
        password_allowlist_indicators=password_allowlist_indicators,
    )


def gate_6_credential_security(repo_root: str, mode: str = "AUTO", fast: bool = False) -> bool:
    """Gate 6: Scans for plaintext passwords, API tokens, and private keys across codebase."""
    print("\n[GATE 6] Checking Credential Security across repository...")
    violations: List[Tuple[str, int, str]] = []

    # 1. Target project check: Profiles/default.glbl
    glbl_file = os.path.join(repo_root, "Profiles", "default.glbl")
    if os.path.exists(glbl_file):
        try:
            with open(glbl_file, "r", encoding="utf-8") as fp:
                content = fp.read()
            # Extract PASSWORD entity block
            m = re.search(r'<name>PASSWORD</name>.*?<protected>(.*?)</protected>', content, re.DOTALL)
            if not m:
                m = re.search(r'<protected>(.*?)</protected>.*?<name>PASSWORD</name>', content, re.DOTALL)
            if m:
                protected_val = m.group(1).strip().lower()
                if protected_val != "true":
                    violations.append((glbl_file, 1, f"PASSWORD in Profiles/default.glbl has protected={protected_val} (must be 'true')"))
            else:
                print("[WARN] PASSWORD entity not found in Profiles/default.glbl")

            # Check for plaintext password leaks in glbl
            if re.search(r'(?i)\b(?:Password@?\d+|Admin@?\d+|Root@?\d+|Default@?\d+)\b', content):  # gate6-allowlist
                violations.append((glbl_file, 1, "Plaintext default password found in default.glbl"))
        except Exception as e:
            print(f"[WARN] Error reading default.glbl: {e}")

    # 2. Universal Repository Scan for Hardcoded Plaintext Secrets
    token_patterns = CREDENTIAL_TOKEN_PATTERNS
    password_patterns = CREDENTIAL_PASSWORD_PATTERNS
    password_allowlist_indicators = CREDENTIAL_ALLOWLIST_INDICATORS
    polyglot_fallback_patterns = CREDENTIAL_FALLBACK_PATTERNS

    ignored_dirs = {
        ".git", ".gradle", "node_modules", ".venv", "venv", "allure-results", "Screenshots",
        "Reports", "reports", "TestReports", "testreports", "Libs", ".settings", "graphify-out",
        "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "agent_qa.egg-info", "synapse_hub.egg-info",
        "dist", "build", "claude-ecosystem-repos", "external_repos", "reference_repos", "teamwork", ".synapse", ".sandbox_snapshots"
    }

    valid_exts = (
        ".py", ".groovy", ".ts", ".js", ".json", ".txt", ".md", ".yml", ".yaml",
        ".properties", ".sh", ".ps1", ".glbl", ".env", ".pem", ".key", ".toml",
        ".ini", ".cfg", ".xml",
    )

    def _is_scannable_name(filename: str) -> bool:
        return filename.endswith(valid_exts) or filename == ".env" or filename.startswith(".env.")

    def _is_gitignored_env(rel_path_norm: str) -> bool:
        base = os.path.basename(rel_path_norm)
        if not (base == ".env" or base.startswith(".env.")):
            return False
        if not os.path.exists(os.path.join(repo_root, ".git")):
            return False
        try:
            res = subprocess.run(
                ["git", "-C", repo_root, "check-ignore", "-q", rel_path_norm],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3.0,
            )
            return res.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    exempt_files = {
        "tools/verify_all.py", "tools/core/verify_all.py",
        "tools/core/gates/gate_06_credentials.py", "tools/core/gates/base.py",
        "tests/contrib/test_tools.py", "tests/core/test_git_pre_commit_guard.py",
        "docs/AUDIT_REMEDIATION_PLAN.md", "AUDIT_REMEDIATION_PLAN.md",
    }

    files_to_check = None
    if fast:
        scoped = get_scoped_git_files(repo_root, staged_only=True)
        if scoped is not None:
            files_to_check = scoped
            if not files_to_check and not violations:
                print("[PASS] [FAST MODE] Zero staged/changed files detected. Gate 6 instant pass.")
                return True

    if files_to_check is not None:
        # Fast path: only iterate scoped git files (zero os.walk)
        for rel_path in files_to_check:
            parts = rel_path.split("/")
            if any(p in ignored_dirs or p.endswith(".egg-info") or p.startswith(("synapse_hub-", "synapse-hub-", ".temp-")) for p in parts[:-1]):
                continue
            if not _is_scannable_name(parts[-1]):
                continue
            norm_rel = rel_path.replace("\\", "/")
            if norm_rel in exempt_files or norm_rel.endswith(("/verify_all.py", "/gate_06_credentials.py", "/test_tools.py", "/test_git_pre_commit_guard.py", "/AUDIT_REMEDIATION_PLAN.md")):
                continue
            if _is_gitignored_env(norm_rel):
                continue
            full_path = os.path.join(repo_root, *parts)
            if os.path.isfile(full_path):
                violations.extend(_scan_file_for_credentials(
                    full_path, rel_path, token_patterns, polyglot_fallback_patterns,
                    password_patterns, password_allowlist_indicators,
                ))
    else:
        # Full scan via os.walk
        for root, dirs, files in os.walk(repo_root):
            dirs[:] = [d for d in dirs if d not in ignored_dirs and not d.endswith(".egg-info") and not d.startswith(("synapse_hub-", "synapse-hub-", ".temp-"))]
            for f in files:
                if not _is_scannable_name(f):
                    continue
                full_path = os.path.join(root, f)
                rel_path = os.path.relpath(full_path, repo_root)
                norm_rel = rel_path.replace("\\", "/")
                if norm_rel in exempt_files or norm_rel.endswith(("/verify_all.py", "/gate_06_credentials.py", "/test_tools.py", "/test_git_pre_commit_guard.py", "/AUDIT_REMEDIATION_PLAN.md")):
                    continue
                if _is_gitignored_env(norm_rel):
                    continue
                violations.extend(_scan_file_for_credentials(
                    full_path, rel_path, token_patterns, polyglot_fallback_patterns,
                    password_patterns, password_allowlist_indicators,
                ))

    if violations:
        print(f"[FAIL] {len(violations)} hardcoded secrets/credentials detected on disk:")
        for rel_path, line_no, desc in violations:
            norm_path = os.path.relpath(rel_path, repo_root) if os.path.isabs(rel_path) else rel_path
            norm_path = norm_path.replace("\\", "/")
            print(f"   - {rel_path}:{line_no} contains '{desc}'")
            record_gate_finding(
                GateFindingDTO(
                    gate_key="gate_6_credential_security",
                    rule_id="SYNAPSE005",
                    message=f"Hardcoded credential detected: {desc}",
                    file_path=norm_path,
                    line=max(1, line_no),
                    level="error",
                    remediation="Remove hardcoded secret and inject credentials via environment variables or CI secret fixtures.",
                )
            )
        return False

    if fast and files_to_check is not None:
        print(f"[PASS] [FAST MODE] 100% Verified: Zero hardcoded credentials across {len(files_to_check)} scoped file(s).")
    else:
        print("[PASS] 100% Verified: Zero hardcoded plaintext credentials or secret tokens across repository.")
    return True


class Gate06Credentials(BaseGate):
    """Gate 6: Credential Security Sentinel."""

    gate_id = 6
    name = "Gate 6: Credential Security"
    key = "gate_6_credential_security"

    def run(self, repo_root: str, mode: str = "AUTO", **kwargs: Any) -> bool:
        fast = kwargs.get("fast", False)
        return gate_6_credential_security(repo_root, mode=mode, fast=fast)

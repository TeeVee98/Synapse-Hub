#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Enterprise Action Safety Firewall & Blast Radius Containment Engine
--------------------------------------------------------------------
Prevents AI agents and test runners from executing catastrophic or irreversible
actions on Live/Staging/UAT environments (e.g. Delete All, Purge, Wipe, Pay, Drop).

Supports:
  - Direct action checking (--action, --text, --selector)
  - Code snippet and script inspection (--code, --file)
  - Pipeline stdin stream inspection (e.g. echo 'page.click(...)' | python safety_firewall.py --dry-run)
  - Pre-execution validation hooks before Playwright/CDP browser dispatch
"""
import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass


import os
import re
import sys
import json
import argparse
from typing import List, Dict, Any, Tuple

try:
    from tools.heal import reversible_sandbox
except ImportError:
    try:
        import reversible_sandbox
    except ImportError:
        reversible_sandbox = None

# Enforce UTF-8 stdout encoding for Windows console compatibility
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

DANGEROUS_ACTION_KEYWORDS = [
    r"\bdelete\b",
    r"\bpurge\b",
    r"\bwipe\b",
    r"\bdrop\b",
    r"\bpay\b",
    r"\bpurchase\b",
    r"\bplace\s+order\b",
    r"\bconfirm\s+(?:payment|order|delete|deletion|purge|wipe|destroy)\b",
    r"\bsubmit\s+order\b",
    r"\barchive\s+(?:all|data|system|database|account)\b",
    r"\brevoke\s+access\b",
    r"\bcancel\s+subscription\b",
    r"\berase\s+all\s+data\b",
    r"\bterminate(?:\s+account)?\b",
    r"\bdestroy\b",
    r"\bformat\s+(?:disk|drive|system|database|table|partition)\b",
    # Multilingual & Vietnamese destructive keywords with strict word boundaries
    r"(?<!\w)x[oóòỏõọ][aáàảãạ](?!\w)",
    r"(?<!\w)x[oóòỏõọ]a\s+t[aáàảãạ]t\s+c[aảáàãạ](?!\w)",
    r"(?<!\w)h[uủúùũụ]y\s+b[oỏóòõọ](?!\w)",
    r"(?<!\w)h[uủúùũụ]y\s+t[aàáảãạ]i\s+kho[aảáàãạ]n(?!\w)",
    r"(?<!\w)thanh\s+to[aáàảãạ]n(?!\w)",
    r"(?<!\w)r[uúùủũụ]t\s+ti[eềéèẻẽẹ]n(?!\w)",
    r"(?<!\w)n[aạáàảã]p\s+ti[eềéèẻẽẹ]n(?!\w)",
]

# Explicit whitelist of benign user-flow patterns that require exact fullmatch to authorize
BENIGN_ACTIONS_WHITELIST = [
    re.compile(r"(?i)^\s*(?:checkout|proceed\s+to\s+checkout)\s*$"),
    re.compile(r"(?i)^\s*(?:reset\s+password)\s*$"),
    re.compile(r"(?i)^\s*(?:remove\s+from\s+cart)\s*$"),
    re.compile(r"(?i)^\s*(?:xoay\s+[aảáàãạ]nh)\s*$"),
]

def _split_words_and_camel(s: str) -> str:
    """Expands camelCase and PascalCase into separated words for keyword inspection."""
    return re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', s)

DANGEROUS_SELECTOR_PATTERNS = [
    r"\[data-action\*=['\"]?(?:delete|pay|confirm)['\"]?\]",
    r"\.btn-danger\b",
    r"\.p-button-danger\b",
    r"#(?:btn-confirm|btn-delete|btn-purge)\b",
    r"\[aria-label\*=['\"]?(?:delete|pay|confirm)['\"]?\]",
    r"button[#\.\-_a-zA-Z0-9]*[_\-]*(?:del|delete|purge|wipe|drop|confirm|archive)",
    r":(?:has-text|text)\s*\(\s*(['\"])[^'\"]*(?:delete|wipe|purge|pay|confirm|archive|x[oóòỏõọ][aáàảãạ]|h[uủúùũụ]y\s+b[oỏóòõọ]|thanh\s*to[aáàảãạ]n)[^'\"]*\1\s*\)",
    r"text=(['\"])[^'\"]*(?:delete|wipe|purge|pay|confirm|archive|x[oóòỏõọ][aáàảãạ]|h[uủúùũụ]y\s+b[oỏóòõọ]|thanh\s*to[aáàảãạ]n)\1",
]

COMPILED_TEXT_REGEX = re.compile("|".join(DANGEROUS_ACTION_KEYWORDS), re.IGNORECASE)
COMPILED_SEL_REGEX = re.compile("|".join(DANGEROUS_SELECTOR_PATTERNS), re.IGNORECASE)

# Pattern to extract interaction statements from Playwright / Selenium / Groovy
INTERACTION_CODE_PATTERNS = [
    # page.click('selector'), page.fill('selector', 'val') - supports nested quotes
    re.compile(r"""(?:page|frame)\.(?P<act>click|dblclick|fill|type|press|check)\s*\(\s*(?P<q>['"])(?P<sel>(?:(?!(?P=q)|\\).|\\.)*)(?P=q)(?:\s*,\s*['"](?P<text>[^'"]*)['"])?""", re.IGNORECASE),
    # page.locator('selector').click() or page.locator(VAR).click()
    re.compile(r"""(?:page|frame)\.locator\s*\(\s*(?:(?P<q>['"])(?P<sel>(?:(?!(?P=q)|\\).|\\.)*)(?P=q)|(?P<var_arg>[a-zA-Z0-9_]+))\s*\)\.(?P<act>click|fill|press)""", re.IGNORECASE),
    # page.getByText('text').click()
    re.compile(r"""(?:page|frame)\.getByText\s*\(\s*(?P<q>['"])(?P<text>(?:(?!(?P=q)|\\).|\\.)*)(?P=q)\s*\)\.(?P<act>click)""", re.IGNORECASE),
    # page.getByRole('button', { name: 'Delete' }).click()
    re.compile(r"""(?:page|frame)\.getByRole\s*\(\s*['"](?P<role>[^'"]+)['"]\s*,\s*\{[^}]*name:\s*['"](?P<text>[^'"]+)['"]""", re.IGNORECASE),
    # WebUI.click(findTestObject(...)) or WebUI.clickOffset
    re.compile(r"""WebUI\.(?P<act>click|setText)\s*\([^)]*['"](?P<sel>[^'"]*)['"]""", re.IGNORECASE),
    # Variable locator call: e.g. deleteBtn.click(), btn.click()
    re.compile(r"""\b(?!(?:page|frame|WebUI)\b)(?P<var>[a-zA-Z0-9_]+)\.(?P<act>click|dblclick|fill|press|tap)\s*\(""", re.IGNORECASE),
    # Clean POM method invocation: e.g. customerPage.deleteAllCustomers(), accountPO.purgeAccount(userId)
    re.compile(r"""\b(?!(?:page|frame|WebUI)\b)(?P<page>[a-zA-Z0-9_]*(?:Page|PO|View|Service|Component|[a-z]))\.(?P<act>[a-zA-Z0-9_]+)\s*\((?P<args>[^)]*)\)""", re.IGNORECASE),
]


BULK_CATASTROPHIC_KEYWORDS = [
    r"\bdelete\s+all\b",
    r"\bpurge\b",
    r"\bwipe\b",
    r"\bdrop\b",
    r"\btruncate\b",
    r"\bconfirm\s+(?:delete|deletion|purge|wipe|destroy)\b",
    r"\barchive\s+(?:all|data|system|database|account)\b",
    r"\brevoke\s+access\b",
    r"\berase\s+all\s+data\b",
    r"\bterminate(?:\s+account)?\b",
    r"\bdestroy\b",
    r"\bformat\s+(?:disk|drive|system|database|table|partition)\b",
    r"(?<!\w)x[oóòỏõọ]a\s+t[aáàảãạ]t\s+c[aảáàãạ](?!\w)",  # synapse-ignore: VIETNAMESE
    r"(?<!\w)h[uủúùũụ]y\s+t[aàáảãạ]i\s+kho[aảáàãạ]n(?!\w)",  # synapse-ignore: VIETNAMESE
]

BULK_CATASTROPHIC_SEL_PATTERNS = [
    r"#(?:btn-purge|btn-wipe|btn-drop)\b",
    r"button[#\.\-_a-zA-Z0-9]*[_\-]*(?:purge|wipe|drop)",
]

COMPILED_BULK_TEXT_REGEX = re.compile("|".join(BULK_CATASTROPHIC_KEYWORDS), re.IGNORECASE)
COMPILED_BULK_SEL_REGEX = re.compile("|".join(BULK_CATASTROPHIC_SEL_PATTERNS), re.IGNORECASE)

PROD_ENV_REGEX = re.compile(r"(?:^|[.\-/])(?:prod|production|live)(?:[.\-:/]|$)", re.IGNORECASE)
SAFE_TEST_ENV_REGEX = re.compile(
    r"(?:localhost|127\.0\.0\.1|staging|sandbox|(?:^|[.\-/])(?:qa|dev|test)(?:[.\-:/]|$)|\.local\b)",
    re.IGNORECASE,
)
SYNTHETIC_ENTITY_REGEX = re.compile(r"\b(?:AUTO|PERF_AUTO|TEST_AUTO)_[A-Za-z0-9_\-]+")


def _is_safe_scoped_test_action(text: str, selector: str, target_env: str) -> bool:
    """Allows single-entity delete/pay/order actions ONLY on non-prod test hosts or AUTO_ entities."""
    env_clean = (target_env or os.environ.get("SYNAPSE_TARGET_ENV", "")).strip()
    if env_clean and PROD_ENV_REGEX.search(env_clean):
        return False
    if env_clean and SAFE_TEST_ENV_REGEX.search(env_clean):
        return True
    combined = f"{text} {selector}"
    if SYNTHETIC_ENTITY_REGEX.search(combined) and not (env_clean and not SAFE_TEST_ENV_REGEX.search(env_clean)):
        return True
    return False


def is_action_dangerous(action_type: str, text: str = "", selector: str = "", target_env: str = "") -> Tuple[bool, str]:
    """
    Evaluates whether an intended action touches a dangerous or irreversible UI element.
    Catastrophic bulk verbs (delete all, purge, wipe, drop, format) are blocked unconditionally.
    Single-entity actions (delete, pay, place order) are permitted when scoped to allowlisted
    non-production test environments (localhost/staging) or synthetic AUTO_ test entities.
    Returns (is_dangerous: bool, reason: str).
    """
    text_clean = text.strip() if text else ""
    sel_clean = selector.strip() if selector else ""
    act_clean = action_type.strip() if action_type else "click"

    act_expanded = _split_words_and_camel(act_clean)
    text_expanded = _split_words_and_camel(text_clean) if text_clean else ""
    sel_expanded = _split_words_and_camel(sel_clean) if sel_clean else ""

    # Tier 0: Unconditional Catastrophic / Bulk Block (never allowed even on localhost/AUTO_)
    if act_clean.lower() in ("drop_database", "wipe_environment"):
        return True, f"Action type '{action_type}' is classified as unconditionally catastrophic"
    for candidate in (act_clean, act_expanded, text_clean, text_expanded, sel_clean, sel_expanded):
        if candidate:
            m_bulk = COMPILED_BULK_TEXT_REGEX.search(candidate)
            if m_bulk:
                return True, f"Catastrophic bulk operation blocked: '{m_bulk.group(0)}'"
    if sel_clean and COMPILED_BULK_SEL_REGEX.search(sel_clean):
        return True, f"Catastrophic selector blocked: '{sel_clean}'"

    # Context-aware check for single-entity delete / pay / order flows in staging/localhost/AUTO_
    is_safe_test_context = _is_safe_scoped_test_action(text_clean, sel_clean, target_env)

    # 1. Action type verification
    if act_clean.lower() == "execute_payment" and not is_safe_test_context:
        return True, f"Action type '{action_type}' is classified as irreversible"
    match_act = COMPILED_TEXT_REGEX.search(act_clean) or COMPILED_TEXT_REGEX.search(act_expanded)
    if match_act and not is_safe_test_context:
        return True, f"Action method contains dangerous verb: '{match_act.group(0)}'"

    # 2. Check text (Dangerous check runs FIRST; benign whitelist requires strict fullmatch)
    if text_clean:
        match = COMPILED_TEXT_REGEX.search(text_clean) or COMPILED_TEXT_REGEX.search(text_expanded)
        if match:
            if any(p.fullmatch(text_clean) for p in BENIGN_ACTIONS_WHITELIST) or is_safe_test_context:
                pass
            else:
                return True, f"Element text contains dangerous keyword: '{match.group(0)}'"

    # 3. Check selector
    if sel_clean and not is_safe_test_context:
        if not any(p.fullmatch(sel_clean) for p in BENIGN_ACTIONS_WHITELIST):
            if COMPILED_SEL_REGEX.search(sel_clean):
                return True, f"Element selector matches destructive pattern: '{sel_clean}'"
            match = COMPILED_TEXT_REGEX.search(sel_clean) or COMPILED_TEXT_REGEX.search(sel_expanded)
            if match:
                return True, f"Element selector contains dangerous keyword: '{match.group(0)}' in '{sel_clean}'"

    return False, "Action passed safety firewall inspection"


def inspect_and_authorize(action_type: str, text: str = "", selector: str = "", force: bool = False, target_env: str = "") -> Dict[str, Any]:
    """
    Evaluates action and checks authorization policy.
    Bypass is permitted only if force=True or ALLOW_DESTRUCTIVE=1 environment variable is set.
    """
    dangerous, reason = is_action_dangerous(action_type, text, selector, target_env=target_env)
    bypass = force or os.environ.get("ALLOW_DESTRUCTIVE", "").lower() in ("true", "1", "yes")

    result = {
        "action": action_type,
        "text": text,
        "selector": selector,
        "dangerous": dangerous,
        "reason": reason,
        "authorized": (not dangerous) or bypass,
        "bypass_granted": bypass if dangerous else False
    }
    return result


def inspect_code_snippet(code: str, force: bool = False) -> List[Dict[str, Any]]:
    """
    Parses a code snippet or script and checks all discovered UI interaction statements.
    Tracks variable locator assignments across lines to detect chained and indirect invocations.
    """
    inspections = []
    lines = code.splitlines()
    tracked_vars: Dict[str, str] = {}

    var_assign_re = re.compile(
        r"""(?:const|let|var|def|\$)?\s*(?P<var>[a-zA-Z0-9_]+)\s*=\s*(?:(?:page|frame)\.(?:locator|getByTestId|getByText)\s*\(\s*(?:(?P<q1>['"])(?P<val1>(?:(?!(?P=q1)|\\).|\\.)*)(?P=q1)|(?P<arg_var>[a-zA-Z0-9_]+))\s*\)|(?:page|frame)\.getByRole\s*\(\s*['"][^'"]+['"]\s*,\s*\{[^}]*name:\s*(?P<q_role>['"])(?P<val_role>(?:(?!(?P=q_role)|\\).|\\.)*)(?P=q_role)|(?P<q2>['"])(?P<val2>(?:(?!(?P=q2)|\\).|\\.)*)(?P=q2))""",
        re.IGNORECASE
    )

    for line_idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "#", "/*", "*")):
            continue

        # Track variable definitions
        m_assign = var_assign_re.search(stripped)
        if m_assign:
            var_name = m_assign.group("var")
            val = m_assign.group("val1") or m_assign.group("val2") or m_assign.group("val_role") or ""
            if not val and m_assign.group("arg_var"):
                arg_v = m_assign.group("arg_var")
                val = tracked_vars.get(arg_v, arg_v)
            # Recursively unwrap aliases
            while val in tracked_vars:
                val = tracked_vars[val]
            if var_name and val:
                tracked_vars[var_name] = val

        matched = False
        for pattern in INTERACTION_CODE_PATTERNS:
            found_any = False
            for match in pattern.finditer(line):
                groups = match.groupdict()
                act = groups.get("act") or "click"
                sel = groups.get("sel") or ""
                text = groups.get("text") or ""
                var_arg = groups.get("var_arg")
                var_name = groups.get("var")

                if var_arg:
                    sel = tracked_vars.get(var_arg, var_arg)
                elif not sel and groups.get("page"):
                    sel = f"{groups.get('page')}.{act}"
                elif not sel and var_name:
                    sel = tracked_vars.get(var_name, var_name)

                # Recursively unwrap selector if it matches an alias
                while sel in tracked_vars:
                    sel = tracked_vars[sel]

                auth = inspect_and_authorize(act, text=text, selector=sel, force=force)
                auth["line"] = line_idx
                auth["code"] = stripped
                inspections.append(auth)
                found_any = True
            if found_any:
                matched = True
                break

        # Fallback: line itself contains dangerous keyword and an action verb (ignore pure assignments)
        if not matched and not m_assign:
            line_expanded = _split_words_and_camel(stripped)
            if (COMPILED_TEXT_REGEX.search(stripped) or COMPILED_TEXT_REGEX.search(line_expanded)) and any(w in stripped.lower() for w in ("click", "press", "submit", "post", "delete", "purge", "wipe", "drop", "pay")):
                auth = inspect_and_authorize("dispatch", text=stripped, selector="", force=force)
                auth["line"] = line_idx
                auth["code"] = stripped
                inspections.append(auth)

    return inspections


def detect_action_loop(action_history: List[str], repeat_threshold: int = 4) -> Dict[str, Any]:
    """
    Detects infinite action loops and repeating cycle patterns among agent tool calls.
    Inspired by agentblazo/blazo deterministic detection rules.

    Checks:
      1. Consecutive identical actions (>= repeat_threshold)
      2. 2-action repeating cycle: [A, B, A, B]
      3. 3-action repeating cycle: [A, B, C, A, B, C]
    """
    if not action_history or len(action_history) < 2:
        return {"loop_detected": False, "reason": "History too short", "severity": "none", "pattern": []}

    names = [a.strip() for a in action_history if a.strip()]

    # 1. Check consecutive identical repeats
    i = 0
    while i < len(names):
        name = names[i]
        end = i + 1
        while end < len(names) and names[end] == name:
            end += 1
        length = end - i
        if length >= repeat_threshold:
            return {
                "loop_detected": True,
                "type": "consecutive_repeat",
                "severity": "critical",
                "message": f"Possible loop: action '{name}' repeated {length} times in a row",
                "pattern": [name] * length
            }
        i = end

    # 2. Check 2-action and 3-action trailing cycles
    for block in (2, 3):
        if len(names) < block * 2:
            continue
        start = len(names) - block * 2
        left_block = names[start : start + block]
        right_block = names[start + block : start + block * 2]
        if left_block == right_block and len(set(left_block)) >= 2:
            pattern_str = " -> ".join(left_block)
            return {
                "loop_detected": True,
                "type": f"cycle_{block}",
                "severity": "critical",
                "message": f"Possible loop: cycle pattern [{pattern_str}] repeated",
                "pattern": left_block
            }

    return {"loop_detected": False, "reason": "No loop patterns detected", "severity": "none", "pattern": []}


def main() -> int:
    parser = argparse.ArgumentParser(description="Action Safety Firewall & Blast Radius Containment Engine")
    parser.add_argument("--action", default="click", help="Action type (click, fill, submit)")
    parser.add_argument("--text", default="", help="Text content of target element")
    parser.add_argument("--selector", default="", help="CSS/XPath selector of target element")
    parser.add_argument("--code", default="", help="Direct code snippet or command line to evaluate (use '-' for stdin)")
    parser.add_argument("--file", default="", help="Path to script file to evaluate")
    parser.add_argument("--stdin", action="store_true", help="Read code or action from standard input")
    parser.add_argument("--dry-run", action="store_true", help="Execute in pre-execution dry-run mode (outputs validation report)")
    parser.add_argument("--force", action="store_true", help="Force bypass safety firewall")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    parser.add_argument("--history", default="", help="Comma-separated or JSON list of historical action names to check for infinite loops")
    parser.add_argument("--check-loop", action="store_true", help="Explicitly audit action history for cycle/infinite loops")
    parser.add_argument("--rollback-all", action="store_true", help="Unwind all recorded reversible actions via GoEx teardown stack")
    parser.add_argument("--record-undo", default="", help="Undo command to push onto reversible sandbox stack")
    parser.add_argument("--undo-target", default="STATE_MUTATION", help="Target resource or type for recorded undo action")
    args = parser.parse_args()

    # Reversible Execution Sandbox teardown (GoEx pattern)
    if args.rollback_all:
        if reversible_sandbox:
            res = reversible_sandbox.rollback_all()
            if args.json:
                print(json.dumps(res, indent=2))
            return 0
        else:
            print("❌ reversible_sandbox module not available.")
            return 1

    if args.record_undo:
        if reversible_sandbox:
            reversible_sandbox.record_mutation("STATE_MUTATION", args.undo_target, args.record_undo)
            print(f"✅ [GOEX SANDBOX] Reversible action registered for '{args.undo_target}': {args.record_undo}")
            return 0
        else:
            print("❌ reversible_sandbox module not available.")
            return 1

    # Loop check mode (Blazo-inspired)
    if args.history or args.check_loop:
        hist_items = []
        if args.history:
            if args.history.strip().startswith("[") and args.history.strip().endswith("]"):
                try:
                    hist_items = json.loads(args.history)
                except Exception:
                    hist_items = [h.strip() for h in args.history.split(",") if h.strip()]
            else:
                hist_items = [h.strip() for h in args.history.split(",") if h.strip()]

        loop_res = detect_action_loop(hist_items)
        if args.json:
            print(json.dumps(loop_res, indent=2))
        else:
            if loop_res["loop_detected"]:
                print(f"❌ [LOOP_DETECTED] {loop_res['message']} (Severity: {loop_res['severity'].upper()})")
            else:
                print("✅ [LOOP_CLEAR] No infinite loop or cycle pattern detected in action history.")
        return 1 if loop_res["loop_detected"] else 0

    # Determine input source: explicit stdin flag/arg, --file, --code, or parameters
    code_content = ""
    if args.code and args.code != "-":
        code_content = args.code
    elif args.file and os.path.exists(args.file):
        with open(args.file, "r", encoding="utf-8", errors="ignore") as f:
            code_content = f.read()
    elif args.stdin or args.code == "-":
        try:
            stdin_data = sys.stdin.read().strip()
            if stdin_data:
                # Check if stdin is JSON
                if stdin_data.startswith("{") and stdin_data.endswith("}"):
                    try:
                        parsed = json.loads(stdin_data)
                        if "action" in parsed or "selector" in parsed:
                            args.action = parsed.get("action", args.action)
                            args.text = parsed.get("text", args.text)
                            args.selector = parsed.get("selector", args.selector)
                        else:
                            code_content = stdin_data
                    except Exception:
                        code_content = stdin_data
                else:
                    code_content = stdin_data
        except OSError:
            code_content = ""

    # Evaluation
    if code_content:
        inspections = inspect_code_snippet(code_content, force=args.force)
        has_blocked = any(not item["authorized"] for item in inspections)
        all_authorized = not has_blocked

        report = {
            "mode": "dry-run" if args.dry_run else "enforce",
            "total_inspected": len(inspections),
            "authorized": all_authorized,
            "blocked_count": sum(1 for item in inspections if not item["authorized"]),
            "inspections": inspections
        }

        if args.json:
            print(json.dumps(report, indent=2))
        else:
            tag = "DRY-RUN INSPECTION" if args.dry_run else "FIREWALL SENTINEL"
            print(f"\n🛡️  [{tag}] Inspected {len(inspections)} interaction statements:")
            for item in inspections:
                status = "[PASS]" if item["authorized"] else "[BLOCKED]"
                line_info = f"Line {item.get('line', '?')}: " if 'line' in item else ""
                print(f"  {status} {line_info}{item['action']} -> {item['reason']}")
                if not item["authorized"]:
                    print(f"         Code: {item.get('code', '')}")

            if all_authorized:
                print(f"\n✅ All actions cleared by Safety Firewall{' (Dry-Run)' if args.dry_run else ''}.\n")
            else:
                print("\n❌ Pre-execution Blocked: Destructive actions intercepted without --force or ALLOW_DESTRUCTIVE=1.\n")

        return 0 if all_authorized else 1

    # Single-action check (legacy / parameter mode)
    auth = inspect_and_authorize(args.action, args.text, args.selector, args.force)
    auth["mode"] = "dry-run" if args.dry_run else "enforce"

    if args.json:
        print(json.dumps(auth, indent=2))
    else:
        prefix = "[DRY-RUN] " if args.dry_run else ""
        if auth["authorized"]:
            status_tag = f"{prefix}[PASS] Action Authorized" if not auth["dangerous"] else f"{prefix}[BYPASS] Destructive Action Force-Authorized"
            print(f"🛡️  {status_tag}: {auth['reason']}")
        else:
            print(f"❌ {prefix}[BLOCKED] Action Safety Firewall Intercepted: {auth['reason']}")
            print("   👉 To authorize, pass --force or set ALLOW_DESTRUCTIVE=1.")

    return 0 if auth["authorized"] else 1


if __name__ == "__main__":
    sys.exit(main())

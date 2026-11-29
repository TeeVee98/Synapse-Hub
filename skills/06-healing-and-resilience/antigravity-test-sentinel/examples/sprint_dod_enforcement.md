# Sprint Definition of Done (DoD) Sentinel Enforcement

> **Policy:** No feature branch, bug fix, or refactoring PR may merge without passing all selected DoD gates with zero failures and fresh terminal evidence (see [`verification-before-completion`](../../verification-before-completion/SKILL.md)).

---

## 1. Receipt-Driven Local Verification

Before handing off code to reviewers or pushing to remote, execute the tier-appropriate verification runner:

```bash
python3 tools/core/verify_all.py --mode hub --tier impact
```

Render the Sentinel header strictly from the live runner receipt — never hardcode a static numerator or denominator:

```text
> SENTINEL STATUS: VERIFIED (Exit Code: 0 | Tier: impact | Executed: 8/8 selected | Passed: 7 | Failed: 0 | Skipped/N-A: 1 [katalon-not-applicable])
```

When a gate is skipped because a stack is not present in the target repo, keep `Skipped/N-A` explicit so reviewers see exact execution coverage instead of a fabricated full-count badge.

---

## 2. Gate Failure Escalation Protocol

| Failed Gate | Immediate Remediation | Non-Negotiable Boundary |
| :--- | :--- | :--- |
| **UTF-8 No BOM** | Re-encode file to UTF-8 without BOM; re-run `tools/core/verify_all.py`. | Reject PR automatically; zero BOM tolerated. |
| **Clean POM** | Move raw XPath/CSS selectors from test script into Page Class. | Zero raw selectors inside `tests/` or `Scripts/`. |
| **Credentials** | Remove hardcoded passwords or keys; move to `.env` or CI secret. | Never bypass; zero plain secrets on disk. |
| **Static Linter** | Remove empty catch blocks (`except: pass`); add valid asserts. | Zero fake-passes allowed. |
| **Mutator >= 80%** | Add downstream assertions validating mutated return state. | Mutation score `< 80%` (with positive mutant count) blocks completion. |

---

## 3. CI/CD Pre-Push Hook Integration

Inside `.git/hooks/pre-push`:
```sh
#!/bin/sh
python3 tools/core/verify_all.py --mode hub --tier impact
if [ $? -ne 0 ]; then
    echo "[DoD BLOCKED] One or more selected quality gates failed. Inspect the receipt before pushing."
    exit 1
fi
```

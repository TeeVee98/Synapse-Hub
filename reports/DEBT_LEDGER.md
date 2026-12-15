# Technical Debt & Shortcut Ledger

> **Ledger Policy:** Deliberate shortcuts prevent over-engineering. Track limits and upgrade triggers so they never rot silently into permanent defects.

- **Repository:** `.`
- **Total Shortcuts:** `1`
- **Missing Upgrade Triggers:** `1` ⚠️ *(Action Required)*

---

| Location | Description | Ceiling (Limit) | Upgrade Trigger | Owner | SLA | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `website/i18n/skills-vi/lean-code-ladder.md:35` | fixed retry count of 2; upgrade to exponential backoff if 429 rate limits occur | Not specified | None | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ⚠️ `no-trigger` |

### Recommended Action
1. Review the `1` shortcut(s) tagged `no-trigger` above and define concrete upgrade conditions.
2. Run `agent-qa debt` in CI to monitor debt accumulation.
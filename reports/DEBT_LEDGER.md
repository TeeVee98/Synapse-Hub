# Technical Debt & Shortcut Ledger

> **Ledger Policy:** Deliberate shortcuts prevent over-engineering. Track limits and upgrade triggers so they never rot silently into permanent defects.

- **Repository:** `.`
- **Total Shortcuts:** `20`
- **Missing Upgrade Triggers:** `2` ⚠️ *(Action Required)*

---

| Location | Description | Ceiling (Limit) | Upgrade Trigger | Owner | SLA | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `skills/08-code-quality/lean-code-ladder/SKILL.md:123` | fixed retry count of 2; upgrade to exponential backoff if 429 rate limits occur | Not specified | None | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ⚠️ `no-trigger` |
| `skills/08-code-quality/technical-debt-harvester/SKILL.md:48` | <the limit> | <when to upgrade> | <when to upgrade> | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `skills/08-code-quality/technical-debt-harvester/SKILL.md:51` | max 100 items in memory | migrate to Redis if active sessions exceed 1 | 000 | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `skills/08-code-quality/technical-debt-harvester/SKILL.md:52` | SQLite database | switch to PostgreSQL when concurrent writers > 5 | switch to PostgreSQL when concurrent writers > 5 | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `skills/08-code-quality/technical-debt-harvester/SKILL.md:62` | ` (Python | Bash | Ruby | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `skills/08-code-quality/technical-debt-harvester/SKILL.md:63` | ` (TypeScript | JavaScript | Java | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `skills/08-code-quality/technical-debt-harvester/SKILL.md:64` | ... */` (CSS | Multi-line blocks) | Multi-line blocks) | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `skills/08-code-quality/technical-debt-harvester/SKILL.md:65` | ` (SQL | Lua) | Lua) | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `skills/08-code-quality/technical-debt-harvester/SKILL.md:66` | ... -->` (HTML | XML | Markdown) | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `tests/test_debt_harvester.py:43` | simple dict cache | 100 items | migrate to Redis when OOM\n") | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `tests/test_debt_harvester.py:48` | skip token refresh |  | auth fails 401\n") | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `tests/test_debt_harvester.py:53` | unindexed scan | 500 rows | add index on created_at\n") | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `tests/test_debt_pr_pipeline.py:33` | linear scan <= 50 items | upgrade to index\nx = 1\n") | upgrade to index\nx = 1\n") | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `tests/test_debt_pr_pipeline.py:75` | item {idx} <= 10 | upgrade later\n") | upgrade later\n") | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `tests/test_debt_pr_pipeline.py:84` | cache <= 100 | upgrade to LRU\n") | upgrade to LRU\n") | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `tests/test_super_plan_and_harvester.py:966` | linear scan <= 50 items | upgrade when > 500\n    return 1\n") | upgrade when > 500\n    return 1\n") | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `tests/test_super_plan_and_harvester.py:982` | temporary hack without trigger\n    return 2\n") | Not specified | None | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ⚠️ `no-trigger` |
| `tests/test_synapse_observer.py:121` | Skip regex validation for speed | upgrade when scaling" | upgrade when scaling" | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `tests/test_synapse_observer.py:128` | temporary sleep in tests | test suite | when migrating to dynamic wait" | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |
| `tests/test_synapse_observer.py:129` | hardcoded api token | test mock | when testing auth integration" | @TeeVee98 (Core Hub) | v4.1.0-Sprint | ✅ Tracked |

### Recommended Action
1. Review the `2` shortcut(s) tagged `no-trigger` above and define concrete upgrade conditions.
2. Run `agent-qa debt` in CI to monitor debt accumulation.
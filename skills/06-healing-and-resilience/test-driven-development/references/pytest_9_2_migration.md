<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Pytest 9.2.0 Breaking Changes & TDD Migration Checklist

> **Source:** [Pytest 9.2.0 Release (2026-10-27)](https://github.com/pytest-dev/pytest/releases/tag/9.2.0)

## 1. Backward-Incompatible Changes to Audit in Existing Suites
| Change & Issue | Old Behavior (Pre-9.2) | New Pytest 9.2.0 Behavior | Fix Pattern |
| :--- | :--- | :--- | :--- |
| **`parametrize` Keyword-Only (`#8593`)** | Positional `indirect`, `ids`, `scope` in `@pytest.mark.parametrize` / `Metafunc.parametrize` | Raises `TypeError` immediately if passed positionally | Always pass `indirect=...`, `ids=...`, `scope=...` as keyword arguments |
| **Strict `-c <config>` Validation (`#14716`)** | Missing/directory/unrecognized `-c` path silently ignored or raised raw `FileNotFoundError` | Immediately exits with `USAGE_ERROR (4)` | Verify config path exists and uses `.ini`/`.toml`/`.cfg` before invoking pytest |
| **Plugin Startup Exit Classification** | Raw `ImportError` could escape `pytest.main()` | Missing plugin -> exit code `4` (`USAGE_ERROR`); plugin import crash -> exit code `3` (`INTERNAL_ERROR`) with preserved traceback | Assert exact exit codes `3` vs `4` in runner-harness tests instead of catching `ImportError` |

## 2. Correct vs. Broken `@pytest.mark.parametrize` Migration
```python
import pytest

# BROKEN in Pytest 9.2.0 (positional scope/ids raises TypeError):
# @pytest.mark.parametrize("role", ["admin", "viewer"], False, ["role_admin", "role_viewer"], "module")

# CORRECT in Pytest 9.2.0 (strict keyword-only options):
@pytest.mark.parametrize(
    "role",
    ["admin", "viewer"],
    indirect=False,
    ids=["role_admin", "role_viewer"],
    scope="module",
)
def test_rbac_access(role: str) -> None:
    assert role in {"admin", "viewer"}
```

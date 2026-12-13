<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT -->
# ADR-0066: Live QA inside the editor

- **Status:** Accepted
- **Date:** 2026-12-13

Use one stdio session per trusted workspace folder. Prefer versioned findings for unsaved buffers and downgrade to a local scanner if Python or the server is unavailable. The extension owns validation of every edit and only renders aggregate project metrics. A clear editor is independent of the suite score.

The VSIX includes a manifest of SHA-256 hashes for the reviewed Python subset. Staging a separate runtime increases archive size and requires isolated smoke tests on each release. It avoids executing workspace packages or fetching tools on startup. Preserve the Core CLI as the source of command metadata. Disable LSP mode to fall back to local checks without touching project data.

<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# OWASP MASTG v2.0.0 Mobile QA Verification Matrix

> **Source:** [OWASP MASTG v2.0.0 Release (2026)](https://github.com/OWASP/mastg/releases/tag/v2.0.0)

MASTG v2.0.0 completes the modular migration from monolithic prose into cross-linked, machine-readable `MASVS -> MASWE -> MASTG-TEST` units. Pair Appium/Maestro E2E suites with these high-signal security checks:

| MASVS Domain | Concrete Mobile QA Check | Automated / Hybrid Verification Signal |
| :--- | :--- | :--- |
| **MASVS-STORAGE-1** | Tokens/PII never stored in plain `SharedPreferences` (Android) or `UserDefaults` (iOS) | Inspect app sandbox files after login; assert zero plaintext JWT/refresh tokens |
| **MASVS-STORAGE-2** | Sensitive screens block background app-switcher screenshots & backups | Assert `FLAG_SECURE` on Android payment/auth activities; verify `allowBackup="false"` |
| **MASVS-NETWORK-1/2** | Strict TLS + certificate pinning on auth/payment endpoints | Proxy traffic via mitmproxy in test harness; assert pinned endpoints fail-closed |
| **MASVS-PLATFORM-1** | Exported Activities, Deep Links & Universal Links validate input & auth state | Launch deep link with tampered IDs (`app://order/99999`) unauthenticated; assert redirect to login |
| **MASVS-AUTH-1/2** | Biometric / session lockout enforced server-side, not purely client-side boolean | Tamper local auth flag or replay expired refresh token; assert backend returns `401` |

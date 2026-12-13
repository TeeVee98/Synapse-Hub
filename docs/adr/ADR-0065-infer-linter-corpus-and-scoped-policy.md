<!--
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
-->
# ADR-0065 — Separate measured false positives from smoke checks

Status — proposed pending independent review of the first corpus.

ADR-0023 established an internal smoke test with synthetic defects and a latency budget.
Treat unlabelled external scans as diagnostics. Only reviewed clean files contribute
to FP / (FP + TN). Accept strictly below 2% overall and per framework, with
event recall of at least 95% and no regression on the same labeled events.
Hold the configuration constant and record the paired revisions. Confidence intervals
describe sampling uncertainty and cannot account for repository clustering.

Keep the zero-Python JS route. Share behavior through cross-engine tests and
additive config. Restrict matching to calls and path components. Roll back the
optional keys and their generated types together if engines diverge.

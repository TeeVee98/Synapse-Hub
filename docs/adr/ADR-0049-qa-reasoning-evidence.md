<!-- closure-id: d31b4dc3849066be2febd9c86c74bf93cf39771963679c02c940694d75260797 -->
<!--
SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT
-->

# ADR-0049: Evidence for QA reasoning outcomes

- Status: Accepted
- Date: 2026-12-03

## Decision

A deterministic replay counts a locator check as successful when a selector
derived from observed DOM attributes matches the fixture oracle. Unknown or
unsupported tasks remain in the denominator. Rejecting a tautology leaves the
would-be repair unresolved. Context compression and modeled extra stages retain
the previous verdict unless they make an additional observed check.

Use one payload for the replay table, chart and Pareto comparison. Mark token,
cost and provider latency as modeled estimates and record local elapsed replay
time separately. The replay publication currently checks 100 fixtures per
tier. C0 matches 1/100 and C1 through C5 each match 14/100. Each tier has 78/100
unsupported cases. These counts describe the deterministic fixture replay.

The uncertainty API returns `INSUFFICIENT_EVIDENCE` when empty, null or blank
samples leave no hypotheses to evaluate. It denies write permission and supplies
a source evidence search plan. Keep the existing numeric entropy fields for
consumers. Entropy measures dispersion across the supplied claims. A single
nonblank sample and repeated claims can yield zero entropy without an
independent fact check.

## Live evidence

Use the counterbalanced independent review protocol in
[ADR-0046](ADR-0046-verification-scope.md) and the documented
[paired Hub evaluation protocol](../../benchmarks/qa_eval/README.md#7-paired-hub-evaluation-protocol).
The proposed design has 24 independent tasks and 144 attempted output slots.
Register the frozen tasks, rubric, budget and stopping rule before collection.
The two pilots on 2026-12-03 used the same 24 synthetic tasks, with three
repeats per arm. The treatment included the QA guide and a call to the Hub
skill router. Each model completed 72 of 72 slots per arm.

- Codex GPT-6.2 Sol scored 65/72 in each arm under the frozen exact-evidence
  rubric. The paired difference was 0.00 percentage points with a 95%
  interval from -5.56 to +5.56. Seven of 72 responses in each arm failed the
  rubric at confidence of 80% or higher.
- Gemini 4 Hydrogen Medium scored 66/72 with Hub off and 63/72 with Hub on.
  The paired difference was -4.17 percentage points with a 95% interval
  from -11.11 to +4.17. Six off and nine on responses failed at confidence
  of 80% or higher. Both arms chose correctly and supplied all required
  citations in 72/72 responses. Extra citations account for the score gap.

The primary endpoint measures answers and exact citation sets for the
tested guide and router configuration. These pilots leave the effect of
full repository repair and verification workflows open.

## Verification

The replay tests cover incorrect selectors, unsupported tasks, gate rejection,
report consistency and the live-mode receipt requirement. The uncertainty
tests cover empty and blank inputs, one sample, disagreement and the CLI gate.
The blind comparison tests check the UTF-8 packet on default Windows Python.

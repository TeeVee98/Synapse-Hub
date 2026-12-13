---
name: observability-and-chaos-qa
description: "Verify telemetry correlation and recovery objectives. Use when testing service signals, fault windows, alert delivery or recovery time."
category: verification_and_resilience
version: "1.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# Observability and recovery under fault injection

Synapse Hub was created by **Thế Vị (@TeeVee98)** under the MIT License.

## 1. Trigger & Activation

An incident drill needs a traceable steady state, a bounded disturbance and a recovery criterion.

## 2. Non-Goals & Boundary Constraints

Backend load profiling owns throughput and sustained-load limits. This workflow evaluates the evidence emitted during degradation and recovery.

## 3. Ordered Execution Workflow

1. Define the normal success rate, expected alert, and recovery deadline (RTO/RPO) before the drill. Assign a correlation identifier (`trace_id` / `request_id`) to each observation and reject unbounded blast-radius targets outside isolated sandboxes.
2. Run `tools/perf/observability_tester.py --sample` to inspect OpenTelemetry trace/log hygiene and separate missing telemetry fields (`TRACE_GAP`) from service faults (`SERVICE_ERROR`).
3. Run the deterministic sample or a bounded chaos drill with `tools/perf/chaos_resilience_probe.py`. Record fault start, fault removal, circuit-breaker trip/recovery transitions, and the first healthy recovery observation.
4. Confirm secret/token redaction across emitted spans and structured error logs so fallback retries never leak credentials (`AGENTS.md` Invariant 5).

<!-- classification: illustrative -->
```bash
# 1. Inspect OpenTelemetry trace & log hygiene baseline
python3 tools/perf/observability_tester.py --sample

# 2. Run deterministic chaos resilience sample or bounded circuit-breaker drill
python3 tools/perf/chaos_resilience_probe.py --sample
python3 tools/perf/chaos_resilience_probe.py \
  --scenario gateway_outage_circuit_breaker \
  --service checkout-api \
  --blast-radius "staging-isolated" \
  --target-rto 5 \
  --max-error-rate 1.0 \
  --min-availability 99.0 \
  --out-json reports/chaos_probe.json
```

See the [worked case](examples/worked_case.md).


### Client-Mode Execution Parity (`observability-and-chaos-qa`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `04-performance-and-load` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/perf/chaos_resilience_probe.py`.

## 4. Verification Points & DoD

1. Compare observed recovery duration to the declared RTO/RPO deadline (a missing recovery timestamp fails verification).
2. Confirm trace correlation IDs propagate across service boundaries without secret leakage.

## 5. Handoff Protocol

- **Deliverables:** Event timeline, trace/log hygiene report (`reports/chaos_probe.json`), recovery measurement, and SLA verdict.
- **Next Subagent:** perf-engineer
- **Output Format:** Structured JSON telemetry and timeline Markdown report with RTO/RPO pass/fail assertions.

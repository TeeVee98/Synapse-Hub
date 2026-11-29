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

1. Define the normal success rate, expected alert and recovery deadline before the drill. Assign a correlation identifier to each observation.
2. Run `tools/perf/observability_tester.py --sample` to inspect the sample signal checks. Record missing trace or log fields separately from a service fault.
3. Run the deterministic sample in `tools/perf/chaos_resilience_probe.py --sample`. For a real drill, use an isolated fixture with an agreed stop condition and record the fault start, removal and first healthy observation.

See the [worked case](examples/worked_case.md).

## 4. Verification Points & DoD

Compare recovery duration to the declared deadline. A missing end timestamp leaves recovery unverified.

## 5. Handoff Protocol

Deliver the event timeline, signal gaps, recovery measurement and verdict to the performance engineer.

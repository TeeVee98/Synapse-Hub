<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Chaos Drill & OpenTelemetry Correlation Runbook

On-demand reference for [observability-and-chaos-qa](../SKILL.md).

---

## 1. Pre-Drill Safety & Abort Contract

Every chaos experiment must define these 6 fields before fault injection starts:

| Field | Example Value | Fail-Closed Rule |
|---|---|---|
| `blast_radius` | `staging-isolated/checkout-api` | Reject `*`, `prod`, or empty target |
| `steady_state_probe` | `GET /healthz == 200` & `error_rate < 0.2%` | Abort if baseline is already degraded |
| `fault_window_sec` | `30` | Hard automatic rollback timer at `30s` |
| `abort_error_rate_pct` | `5.0` (outside faulted dependency) | Auto-abort if unrelated endpoints degrade |
| `target_rto_sec` | `5.0` | Fail drill if recovery exceeds `5.0s` |
| `target_rpo_events` | `0` | Fail drill if any committed event is lost |

---

## 2. OpenTelemetry Span & Log Assertion Checklist

Verify each captured span in the trace tree against this JSON contract:

<!-- classification: illustrative -->
```json
{
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
  "required_spans": ["ingress.http", "checkout.service", "payment.gateway.client"],
  "required_attributes": [
    "service.name",
    "http.response.status_code",
    "error.type",
    "resilience.circuit_breaker.state"
  ],
  "forbidden_attribute_substrings": [
    "Authorization",
    "Bearer ",
    "password",
    "api_key",
    "card_number"
  ],
  "max_clock_skew_ms": 250
}
```

### Diagnosis Separation Rule (`TRACE_GAP` vs `SERVICE_ERROR`)
1. **`TRACE_GAP`:** Request succeeded or failed, but downstream span lacks parent `trace_id` (broken header propagation across HTTP/gRPC/async message headers). Fix instrumentation before trusting SLO dashboards.
2. **`SERVICE_ERROR`:** Trace tree is intact, span records exact failure status (`503`, `DEADLINE_EXCEEDED`), and recovery timeline is measurable.

---

## 3. Alerting & Auto-Resolution Verification Template

| Check | Expected Condition | Evidence Required |
|---|---|---|
| **Alert Firing Latency** | Fires within `<= 60s` of fault onset | Alertmanager / PagerDuty sandbox webhook timestamp |
| **Payload Actionability** | Contains `service`, `env`, `trace_id` sample, and runbook link | Captured alert JSON body |
| **No Alert Storm** | Grouped by `service + fault_class` (`<= 1` page per incident) | Alert count during fault window |
| **Auto-Resolution** | Transitions `FIRING -> RESOLVED` within `<= 120s` after recovery | Resolution timestamp matching healthy probe |

---

## 4. Post-Drill Recovery Verification

- Confirm zero leaked goroutines/threads or stuck `CLOSE_WAIT` sockets.
- Confirm circuit breaker transitioned `OPEN -> HALF_OPEN -> CLOSED` on real probe traffic (not stuck permanently `OPEN`).
- Confirm DLQ/outbox drained completely with zero duplicate side effects (verify idempotency keys).

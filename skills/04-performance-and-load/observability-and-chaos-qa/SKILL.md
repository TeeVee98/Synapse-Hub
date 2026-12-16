---
name: observability-and-chaos-qa
description: "Verify telemetry correlation and recovery objectives. Use when testing service signals, fault windows, alert delivery or recovery time."
category: verification_and_resilience
version: "1.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "Grafana k6 / Core Web Vitals INP-LCP-CLS (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 90
upstream_refs:
  - "https://grafana.com/docs/k6/latest/"
---
# Observability & Chaos Engineering QA (Telemetry Correlation, Fault Windows & RTO/RPO)

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Activate whenever validating service resilience under controlled fault injection, verifying OpenTelemetry trace/log/metric correlation (`traceparent`), testing alert firing/resolution, or certifying Recovery Time Objective (RTO) and Recovery Point Objective (RPO).
- **Activation Scope:** Domain workflows for `04-performance-and-load` covering steady-state verification, bounded blast-radius chaos drills, circuit-breaker recovery, and telemetry redaction hygiene.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT execute fault injection against production or shared multi-tenant environments without explicit isolated sandbox blast-radius controls (`staging-isolated` / local container).
  - Do NOT confuse sustained load/throughput benchmarking (`backend-load-and-stress-patterns`) with fault-window recovery verification (`observability-and-chaos-qa`).
  - Do NOT pass a chaos drill if the service recovers silently without emitting correlated alert/error signals or if recovery timestamps are missing.
- **Sibling Skill Boundaries:** `backend-load-and-stress-patterns` owns k6/Locust/JMeter throughput & soak SLAs; `api-network-mocking-interception` owns browser-level route stubbing; `observability-and-chaos-qa` owns backend fault injection, distributed telemetry correlation, and recovery certification.

---

## 3. Ordered Execution Workflow

### 6 Chaos Fault Archetypes & Recovery Verification Matrix

| Fault Archetype | Injection Mechanism (Client / Hub) | Expected Resilience Behavior | Mandatory Telemetry & SLA Assertions |
|---|---|---|---|
| **1. Downstream HTTP 503 / Outage** | Toxiproxy / Chaos Mesh / `chaos_resilience_probe.py` | Circuit breaker opens within `N` failures; fallback response returned; zero cascading thread exhaustion | `circuit_breaker.state=OPEN -> HALF_OPEN -> CLOSED`; recovery `<= target_rto` |
| **2. Tail Latency & Packet Loss** | `tc netem` / Toxiproxy latency toxic (`+1500ms`, jitter `300ms`) | Upstream request timeouts fire cleanly before caller pool saturates; bounded exponential backoff with jitter | Span duration matches injected delay; retry count `<= max_retries`; no retry storm |
| **3. DB Connection Pool Exhaustion** | Hold pool leases or inject slow query lock | Fail-fast `503 Service Unavailable` with `Retry-After` header instead of unbounded memory queue | Pool saturation metric alerts; healthy traffic resumes within RTO once lock clears |
| **4. DNS / TLS Certificate Fault** | Mock DNS NXDOMAIN or expired test cert in sandbox | Deterministic error classification (`TLS_HANDSHAKE_FAILED` / `DNS_RESOLUTION_ERROR`); alert paged within SLO | Structured error log carries `trace_id`, zero plaintext credentials or stack-trace leak |
| **5. Async Queue Backpressure / Broker Restart** | Pause consumer / restart broker container | Producer applies backpressure or durable outbox buffering; zero silent message drop (`RPO = 0`) | Dead-letter queue (DLQ) depth alert fires; message count before == processed + DLQ after |
| **6. Clock Skew / Token Expiry Window** | Shift sandbox clock `+120s` or expire signing key | Auth refresh handles skew tolerance cleanly; audit timestamps stay monotonic in logs | Zero false-positive replay rejections within configured leeway; clear `401` outside window |

### Step-by-Step Execution

1. **Declare Steady-State Hypothesis & Abort Guard:** Record baseline availability (`>= 99.9%`), p95 latency, error rate, expected alert rule, `target_rto`, `target_rpo`, and automatic abort threshold (`max_error_rate`) before injecting any fault. See [references/chaos-drill-runbook.md](references/chaos-drill-runbook.md).
2. **Audit Telemetry Hygiene Baseline:** Propagate a unique W3C `traceparent` (`00-<32hex>-<16hex>-01`) across ingress -> service -> DB/queue and verify trace/log/metric correlation. Separate missing instrumentation (`TRACE_GAP`) from genuine application errors (`SERVICE_ERROR`).
3. **Execute Bounded Fault Window:** Inject the fault inside an isolated blast radius, capture exact timestamps `(t_fault_start, t_alert_fired, t_fault_end, t_first_healthy)`, and verify `RTO = t_first_healthy - t_fault_end <= target_rto`.
4. **Verify Secret Redaction & Clean State:** Inspect every error span, metric label, and structured JSON log emitted during the fault window to confirm zero secret/JWT/API-key leakage (`AGENTS.md` Invariant 5) and zero lingering degraded connections.

### Practical CLI & Telemetry Verification Recipes

<!-- classification: illustrative -->
```bash
# Client-Project Mode (SYNAPSE_MODE=client) — Native Toxiproxy / OTel + Global CLI:
curl -sS -H "traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01" \
  https://staging-sandbox.internal/api/v1/health
agent-qa verify --json

# Hub-Internal Mode (SYNAPSE_MODE=hub) — Observability & Chaos Probe:
python3 tools/perf/observability_tester.py --sample
python3 tools/perf/chaos_resilience_probe.py \
  --scenario gateway_outage_circuit_breaker \
  --service checkout-api \
  --blast-radius "staging-isolated" \
  --target-rto 5 \
  --max-error-rate 1.0 \
  --min-availability 99.0 \
  --out-json reports/chaos_probe.json
```

<!-- classification: illustrative -->
```python
import re
import time
import urllib.request

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
TRACEPARENT = f"00-{TRACE_ID}-00f067aa0ba902b7-01"
SECRET_PATTERNS = (re.compile(r"Bearer\s+[A-Za-z0-9._-]{16,}"), re.compile(r"AKIA[0-9A-Z]{16}"))


def assert_recovery_and_log_hygiene(health_url: str, emitted_logs: list[str], target_rto_sec: float) -> float:
    t0 = time.monotonic()
    while time.monotonic() - t0 <= target_rto_sec:
        req = urllib.request.Request(health_url, headers={"traceparent": TRACEPARENT})
        try:
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                if resp.status == 200:
                    rto = round(time.monotonic() - t0, 3)
                    assert any(TRACE_ID in line for line in emitted_logs), "TRACE_GAP: trace_id missing from logs"
                    for line in emitted_logs:
                        for pat in SECRET_PATTERNS:
                            assert not pat.search(line), "SECRET_LEAK_IN_FAULT_LOG"
                    return rto
        except OSError:
            time.sleep(0.25)  # bounded probe poll outside UI test scripts
    raise AssertionError(f"RTO_EXCEEDED: service did not recover within {target_rto_sec}s")
```

### Anti-Patterns to Reject Immediately
- **Unbounded Blast Radius:** Running chaos scripts without `--blast-radius` or namespace/service allowlists.
- **Retry Amplification Storms:** Retrying `503` without exponential backoff + jitter + circuit breaker, turning a minor hiccup into self-inflicted DDoS.
- **Silent Recovery Without Observability:** Treating a `200 OK` fallback as green when `trace_id` propagation broke or expected alerts never fired.

See the [worked case](examples/worked_case.md) and the complete [chaos drill & OTel runbook](references/chaos-drill-runbook.md).

---

### 2026 Telemetry Correlation Additions (Grafana k6 v2.4.0)
- **End-to-End Load-to-Trace Correlation:** Export k6 v2.4.0 run/scenario/VU/iteration OpenTelemetry spans alongside application traces to pinpoint exact fault-injection windows and recovery latency.

## 4. Verification Points & DoD

1. Observed recovery time `RTO = t_first_healthy - t_fault_end` is strictly `<= target_rto`, with explicit non-null timestamps for fault start, fault end, and recovery.
2. Distributed `trace_id` / `traceparent` propagates end-to-end across all service hops with zero `TRACE_GAP` breaks.
3. Structured error logs and spans pass secret-redaction scans (`0` leaked tokens, passwords, or Authorization headers).
4. Alert delivery and auto-resolution fire within declared SLO thresholds and post-drill steady state matches baseline error/latency bounds.

---

## 5. Handoff Protocol

- **Deliverables:** Fault-window event timeline, trace/log hygiene audit (`reports/chaos_probe.json`), measured RTO/RPO verdict, and alert correlation proof.
- **Next Subagent:** `perf-engineer`
- **Output Format:** Structured JSON telemetry and timeline Markdown report with pass/fail SLO assertions.

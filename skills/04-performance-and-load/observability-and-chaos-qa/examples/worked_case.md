# Worked Case: Observability Correlation & Chaos Recovery Drill

> **Tools:** [`tools/perf/observability_tester.py`](../../../../tools/perf/observability_tester.py) & [`tools/perf/chaos_resilience_probe.py`](../../../../tools/perf/chaos_resilience_probe.py)

---

## 1. Steady-State Telemetry Hygiene Verification

<!-- classification: illustrative -->
```bash
python3 tools/perf/observability_tester.py --sample
```

**Expected Checks:**
- Confirms OpenTelemetry `trace_id`, `span_id`, and service identifiers propagate across upstream -> downstream logs.
- Flags missing correlation keys separately from service runtime exceptions (`TRACE_GAP` vs `SERVICE_ERROR`) without secret leakage (`Authorization`, raw tokens redacted).

---

## 2. Bounded Fault Injection & RTO Verification (`reports/chaos_probe.json`)

<!-- classification: illustrative -->
```bash
python3 tools/perf/chaos_resilience_probe.py \
  --scenario gateway_outage_circuit_breaker \
  --service checkout-api \
  --blast-radius "staging-isolated" \
  --target-rto 5 \
  --max-error-rate 1.0 \
  --min-availability 99.0 \
  --out-json reports/chaos_probe.json
```

| Timeline Phase | Required Evidence Field | Pass / Fail Gate |
|---|---|---|
| Steady baseline | `pre_drill_availability >= 99.0%` | Fail closed if pre-drill baseline is already degraded |
| Fault window | Explicit `fault_start_ts` & `fault_removed_ts` | Unbounded blast radius rejected |
| Recovery window | Observed `recovery_seconds <= 5.0` & circuit closes cleanly | Missing recovery timestamp or `recovery_seconds > target-rto` exits non-zero |

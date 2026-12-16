<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Grafana k6 v2.4.0 Upgrade & Cryptographic / Tracing Reference

> **Source:** [Grafana k6 v2.4.0 Release](https://github.com/grafana/k6/releases/tag/v2.4.0)

## 1. Breaking & Deprecation Checklist (Before k6 v3)
| Area | Change in k6 v2.4.0 | Required QA Action |
| :--- | :--- | :--- |
| **Outputs Deprecation** | Built-in InfluxDB and Prometheus remote-write outputs deprecated ahead of k6 v3 | Migrate CI telemetry pipelines to OpenTelemetry (`--out opentelemetry`) |
| **Browser Thresholds (`#6496`)** | `browser_data_received` now measures encoded wire bytes | Re-baseline browser transfer-size SLA thresholds |
| **Debug Log Hygiene** | Automatic credential-header redaction in HTTP & gRPC debug logs | Keep `--http-debug` safe in CI artifacts; still assert zero secret leaks |
| **gRPC Diagnostics** | Structured gRPC error details exposed on responses | Assert typed gRPC status details instead of regex-matching raw strings |

## 2. Experimental Distributed Tracing
Enable tracing across test runs, scenarios, VUs, and iterations so p95/p99 spikes map directly to backend service spans:
```bash
K6_OTEL_GRPC_EXPORTER_ENDPOINT=localhost:4317 \
  k6 run --out experimental-opentelemetry scenarios/checkout_load.js
```

## 3. Native WebCrypto Ed25519 Signatures & X25519 Key Agreement
Use `k6/experimental/webcrypto` for zero-trust signed webhook or API gateway load tests.
- **Gotcha:** `Ed25519` does **not** take a separate `hash` field (`{ name: 'Ed25519' }` only), and all `crypto.subtle.*` calls are `async` (`export default async function`).

See runnable example: [k6_v24_ed25519_signed_load.js](../examples/k6_v24_ed25519_signed_load.js).

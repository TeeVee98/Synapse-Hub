---
name: graphql-and-grpc-testing
description: "Verify GraphQL null propagation and protobuf compatibility. Use when checking typed query results, RPC deadlines, streaming termination or status codes."
category: verification_and_resilience
version: "2.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "GraphQL Spec & Protobuf/gRPC Compatibility (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 120
upstream_refs:
  - "https://spec.graphql.org/"
---
# GraphQL & gRPC Contract Verification (Null Bubbling, Protobuf Wire Diff & Deadlines)

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Activate whenever a GraphQL schema/resolver, gRPC `.proto` definition, RPC deadline policy, error status mapping, or WebSocket/SSE/gRPC streaming lifecycle changes.
- **Activation Scope:** Domain workflows for `03-api-and-contracts` covering GraphQL partial-data semantics, query depth/complexity DoS defenses, protobuf wire backward/forward compatibility, and streaming termination.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT treat HTTP `200 OK` on a GraphQL endpoint as a passing test when `response["errors"]` is non-empty.
  - Do NOT accept stubbed GraphQL errors missing `errors[].path` or `extensions.code` coordinates.
  - Do NOT delegate OpenAPI/REST test matrices or Pact HTTP CDC here (`api-spec-to-e2e-matrix` and `consumer-driven-contract-testing` own REST contracts).
- **Sibling Skill Boundaries:** `api-network-mocking-interception` stubs browser GraphQL routes; `concurrency-and-payment-interop-qa` verifies race/idempotency; `graphql-and-grpc-testing` owns typed GraphQL & gRPC/Protobuf schema and runtime contract verification.

---

## 3. Ordered Execution Workflow

### Dual-Protocol GraphQL & gRPC Verification Matrix

| Protocol | Verification Axis | High-Risk Defect Caught | Deterministic Assertion |
|---|---|---|---|
| **GraphQL** | **Nullable vs Non-Null Bubbling** | Fault in nullable child nulls entire parent object (or vice versa) | Nullable `order.note` faults -> `data.order.id` survives, `data.order.note == null`, `errors[0].path == ["order","note"]` |
| **GraphQL** | **Query Depth & Alias DoS Guard** | Nested cyclic query (`user { friends { friends ... } }`) or 500x alias batching exhausts CPU | Query exceeding `--max-depth` rejected pre-execution with `QUERY_DEPTH_EXCEEDED` |
| **GraphQL** | **N+1 Resolver & Introspection Policy** | Resolver triggers `1 + N` SQL queries; production leaks `__schema` introspection | Assert bounded DB query count (`<= 2`) and disabled introspection in prod config |
| **gRPC / Protobuf** | **Wire Backward Compatibility** | Reusing deleted tag number or changing `int64 -> string` breaks live clients | `--wire-diff` blocks tag reuse, wire-type mutation, or removal without `reserved` |
| **gRPC** | **Deadline Propagation & Status Codes** | Slow handler finishes after client deadline and masquerades as `OK` | Late call returns `DEADLINE_EXCEEDED` (`code=4`); invalid payload returns `INVALID_ARGUMENT` (`code=3`), never `UNKNOWN` (`code=2`) |
| **Streams (gRPC/WS/SSE)** | **Ordering & Clean Termination** | Out-of-order frames, missing terminal `END_STREAM`, or `1006` abnormal drop | Assert monotonic `seq` IDs and clean close (`OK` / WebSocket `1000`) |

### Step-by-Step Execution

1. **Test GraphQL Null Propagation & Depth Bounds:** Query a non-nullable field (`order.id`) alongside a fault-injected nullable field (`order.note`), assert partial `data` preservation + exact `errors[].path`, and send a depth-bomb query exceeding `--max-depth` to verify pre-resolver rejection.
2. **Diff Serialized Protobuf Descriptors:** Run `--wire-diff` comparing baseline `v1` and candidate `v2` `.proto` schemas against the breaking-change rules in [references/graphql-grpc-fault-catalog.md](references/graphql-grpc-fault-catalog.md).
3. **Verify gRPC Deadlines & Canonical Status Mapping:** Invoke unary and streaming RPCs with explicit `deadline_ms` budgets (tight `10ms` deadline for negative `DEADLINE_EXCEEDED`, valid budget for `OK`), confirming downstream services honor context cancellation.
4. **Verify Stream Ordering & Close Codes:** Consume full server/bidirectional stream or WebSocket/SSE sequence, asserting monotonic `seq`, bounded completion time, and clean normal closure (`1000` / gRPC `OK`).

### Practical CLI & Pytest Verification Recipes

<!-- classification: illustrative -->
```bash
# Client-Project Mode (SYNAPSE_MODE=client) — Native grpcurl / Pytest + Global CLI:
grpcurl -plaintext -max-time 2 -d '{"order_id":"ORD-1"}' localhost:50051 orders.v1.OrderService/GetOrder
pytest tests/ -k "graphql or grpc" -q
agent-qa verify --json

# Hub-Internal Mode (SYNAPSE_MODE=hub) — Built-in GraphQL/gRPC/Protobuf Probe:
python3 tools/api/graphql_grpc_probe.py --sample --json
python3 tools/api/graphql_grpc_probe.py --graphql fixtures/gql_partial_error.json --max-depth 6 --json
python3 tools/api/graphql_grpc_probe.py --wire-diff proto/orders_v1.json proto/orders_v2.json --json
python3 tools/api/graphql_grpc_probe.py --grpc fixtures/grpc_deadlines.json --json
```

<!-- classification: illustrative -->
```python
def assert_graphql_partial_data(payload: dict, expected_order_id: str, fault_path: list[str]) -> None:
    """Verifies GraphQL nullable-field fault preserves non-null sibling data with exact error path."""
    assert "data" in payload and payload["data"] is not None, "Non-null bubbling wiped entire root"
    assert payload["data"]["order"]["id"] == expected_order_id
    assert payload["data"]["order"]["note"] is None
    errors = payload.get("errors", [])
    assert len(errors) == 1, f"Expected single field error, got: {errors}"
    assert errors[0].get("path") == fault_path
    assert errors[0].get("extensions", {}).get("code") is not None
```

### Anti-Patterns to Reject Immediately
- **HTTP-Only GraphQL Assertions (`assert resp.status_code == 200`):** Silently misses GraphQL resolver crashes returned inside `errors[]`.
- **Deleting Protobuf Fields Without `reserved`:** Invites future tag-number collision and silent binary corruption.
- **Returning gRPC `UNKNOWN (2)` for Validation Failures:** Always map domain errors to canonical gRPC status codes (`INVALID_ARGUMENT`, `NOT_FOUND`, `PERMISSION_DENIED`, `FAILED_PRECONDITION`).

See the [worked case](examples/worked_case.md) and the full [Protobuf wire-compatibility & gRPC status catalog](references/graphql-grpc-fault-catalog.md).

---

### 2026 Specification Alignment (GraphQL September 2026)
- Verify schema validation, deprecation directives, null propagation, and incremental delivery behavior against the annual **GraphQL Specification (September 2026)** release cadence (`https://spec.graphql.org/September2026/`).

## 4. Verification Points & DoD

1. GraphQL tests assert both `data` and `errors[].path` / `extensions.code` plus query-depth rejection (`--max-depth`).
2. Protobuf wire-compatibility diff passes with zero reused field tags, zero incompatible wire-type changes, and `reserved` tags for removed fields.
3. gRPC tests verify explicit deadlines (`DEADLINE_EXCEEDED` on overrun), canonical status codes, and clean stream termination (`1000` / `OK`).

---

## 5. Handoff Protocol

- **Deliverables:** Schema/descriptor revision, GraphQL/gRPC request-response fixtures, wire-compatibility diff, and deadline compliance verdict.
- **Next Subagent:** `api-engineer`
- **Output Format:** Typed contract assertions, wire-compatibility diffs, and `graphql_grpc_probe.py` JSON verdicts.

---
name: graphql-and-grpc-testing
description: "Verify GraphQL null propagation and protobuf compatibility. Use when checking typed query results, RPC deadlines, streaming termination or status codes."
category: verification_and_resilience
version: "2.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# GraphQL and gRPC Contract Verification

> **Author Attribution & MIT License Guard:** Synapse Hub was created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** A typed GraphQL schema, resolver, gRPC `.proto` contract, RPC deadline policy, or bidirectional WebSocket/SSE stream changes behavior.
- **Activation Scope:** Domain workflows for `03-api-and-contracts` covering GraphQL null propagation, query depth guards, gRPC deadline compliance, protobuf wire compatibility, and stream termination.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT delegate REST/OpenAPI endpoint matrix generation or consumer-driven Pact HTTP verification here (handled by `api-spec-to-e2e-matrix` and `consumer-driven-contract-testing`).
  - Do NOT mock GraphQL partial errors with empty `errors: []`; partial failures MUST expose exact `errors[].path` coordinates mapping to nullable fields.
  - Do NOT treat `200 OK` HTTP transport wrappers in GraphQL as green passes when top-level `errors[]` are non-empty.
- **Boundary:** Keep GraphQL schema snapshots and `.proto` field registries versioned alongside deterministic fixtures.

---

## 3. Ordered Execution Workflow

1. **GraphQL Null-Propagation & Query-Depth Guard (`tools/api/graphql_grpc_probe.py`):**
   - Select both a non-nullable required field (`order.id`) and a nullable sibling field (`order.note`) while injecting a resolver fault on the nullable field; assert partial `data` survives (`order.id` intact, `order.note is None`) and `errors[0].path == ["order", "note"]`.
   - Enforce a maximum brace nesting cap (`--max-depth`) to catch malicious N+1 / nested recursion bombs before resolver execution.
2. **gRPC Deadlines & Protobuf Wire Compatibility:**
   - Execute deterministic fixture or sandbox RPC probes with explicit `deadline_ms`, asserting canonical gRPC status codes (`OK`, `NOT_FOUND`, `DEADLINE_EXCEEDED`, `INVALID_ARGUMENT`) and verifying late responses exceeding their budget cannot masquerade as `OK`.
   - Run backward wire-compatibility diff (`--wire-diff`) across serialized `.proto` field tags to reject reused tag numbers, wire-type mutations (`int64 -> string`), or deletions lacking `reserved_tags`.
3. **WebSocket / SSE Stream Ordering & Close Codes:**
   - Assert monotonic `seq` ordering and terminal frame close codes (`1000` normal closure vs `1006` abnormal drop).

<!-- classification: illustrative -->
```bash
# 1. Run built-in GraphQL / gRPC / Protobuf / Stream self-verification suite
python3 tools/api/graphql_grpc_probe.py --sample --json

# 2. Validate GraphQL partial data & query depth guard against captured response
python3 tools/api/graphql_grpc_probe.py --graphql fixtures/gql_partial_error.json --max-depth 6 --json

# 3. Check Protobuf field tag backward wire compatibility & gRPC deadline budget
python3 tools/api/graphql_grpc_probe.py --wire-diff proto/orders_v1.json proto/orders_v2.json --json
python3 tools/api/graphql_grpc_probe.py --grpc fixtures/grpc_deadlines.json --json
```

See the [worked case](examples/worked_case.md) for GraphQL partial-data payloads, gRPC deadline budgets, and breaking `.proto` wire diffs.

---


### Client-Mode Execution Parity (`graphql-and-grpc-testing`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `03-api-and-contracts` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/api/graphql_grpc_probe.py`.

## 4. Verification Points & DoD

1. Verify application payloads alongside transport status (`data` + `errors[].path` for GraphQL; canonical status codes for gRPC).
2. Validate backward wire compatibility using serialized protobuf field-tag baselines (`reserved_tags` enforced).
3. Run `tools/api/graphql_grpc_probe.py --sample --json` (or live fixture checks) with exit code `0`.

---

## 5. Handoff Protocol

- **Deliverables:** Schema/descriptor revision, GraphQL/gRPC request-response fixtures, and compatibility verdict.
- **Next Subagent:** api-engineer
- **Output Format:** Typed contract assertions, wire-compatibility diffs, and `graphql_grpc_probe.py` JSON verdicts.

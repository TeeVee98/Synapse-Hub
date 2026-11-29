# Worked Case: GraphQL Null Propagation, gRPC Deadlines & Protobuf Wire Diff

> **Tool:** [`tools/api/graphql_grpc_probe.py`](../../../../tools/api/graphql_grpc_probe.py)

---

## 1. GraphQL Partial-Data Null Propagation Fixture

```json
{
  "query": "query { order { id note } }",
  "data": { "order": { "id": "ORD-101", "note": null } },
  "errors": [{ "message": "note resolver timeout", "path": ["order", "note"] }]
}
```

- **Positive expectation:** `id` stays `"ORD-101"`, `note` resolves to `null`, `errors[0].path` is `["order", "note"]`, and `depth == 2 <= max_depth`.
- **Negative failure mode:** If `errors` is empty while `note` failed or `depth > max_depth`, `graphql_grpc_probe.py` exits `2` (`MISSING_GRAPHQL_ERRORS_PATH` / `QUERY_DEPTH_EXCEEDED`).

---

## 2. gRPC Deadline & Wire-Compatibility Command Verification

<!-- classification: illustrative -->
```bash
# Self-verifying offline sample covering all 4 protocol checks:
python3 tools/api/graphql_grpc_probe.py --sample --json
```

- **Sample Result (`exit 0`):** `graphql.nullable_preserved == true`, `grpc.passed == true` (`OK` at `42ms <= 200ms`, `DEADLINE_EXCEEDED` at `115ms >= 50ms`), `wire_compat.passed == true` (new tag `3` added cleanly without mutating tags `1` or `2`), `stream.passed == true` (monotonic `seq` `1..3`, close code `1000`).

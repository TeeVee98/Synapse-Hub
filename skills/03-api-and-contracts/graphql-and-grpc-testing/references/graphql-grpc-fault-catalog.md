<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# GraphQL Null-Bubbling, Protobuf Wire Compatibility & gRPC Status Catalog

On-demand reference for [graphql-and-grpc-testing](../SKILL.md).

---

## 1. Protobuf Wire Backward-Compatibility Matrix (proto3)

| Schema Edit | Wire Safe? | Risk / Explanation | Required Rule |
|---|---|---|---|
| Add new optional field with unused tag number | **SAFE** | Old readers skip unknown tags cleanly | Never mark required in proto3 |
| Rename field keeping identical tag & wire type | **SAFE (wire)** / **BREAKING (JSON)** | Binary uses tag numbers; JSON mapping uses field names | Update `json_name` or version API if JSON-transcoded |
| Change `int32` <-> `int64` / `uint32` <-> `uint64` / `bool` | **COMPATIBLE (varint)** | Truncation risk if `int64` exceeds 32-bit range | Validate range bounds explicitly |
| Change `int64` -> `string` or `sint32` -> `int32` | **BREAKING** | Wire type or zigzag encoding mismatch corrupts payload | Allocate a new field tag instead |
| Delete field without `reserved <tag>;` | **BREAKING RISK** | Future developer reuses tag causing silent corruption | Always add `reserved <tag>;` and `reserved "<name>";` |
| Change enum numeric value for existing symbol | **BREAKING** | Readers decode wrong semantic state | Append new enum values only; never renumber |

---

## 2. Canonical gRPC Status Code Test Matrix

| Code | Name | Trigger Test Case | Client Retryable? |
|---:|---|---|---|
| `0` | `OK` | Valid request within deadline | N/A |
| `3` | `INVALID_ARGUMENT` | Missing required ID, negative quantity, invalid UUID | **No** (fix caller payload) |
| `4` | `DEADLINE_EXCEEDED` | Server delay > client `deadline_ms` | Conditionally (if idempotent) |
| `5` | `NOT_FOUND` | Unknown `order_id` | **No** |
| `7` | `PERMISSION_DENIED` | Authenticated user accesses another tenant's resource (BOLA) | **No** |
| `9` | `FAILED_PRECONDITION` | Refunding an already-cancelled order | **No** |
| `14` | `UNAVAILABLE` | Transient upstream outage / rolling restart | **Yes** (bounded backoff + jitter) |
| `16` | `UNAUTHENTICATED` | Missing, expired, or tampered bearer metadata token | **No** (refresh token first) |

---

## 3. GraphQL Null-Propagation Reference Cases

1. **Nullable Field Fault (`note: String`):** Resolver throws -> `data.order.id` remains intact, `data.order.note` becomes `null`, `errors` contains `path: ["order", "note"]`.
2. **Non-Null Field Fault (`totalCents: Int!`):** Resolver throws -> null bubbles upward to the nearest nullable ancestor (`data.order` becomes `null`), `errors` contains `path: ["order", "totalCents"]`.
3. **Depth Bomb Guard:** Query nesting `> max_depth` (e.g. depth 8 when cap is 6) must fail validation BEFORE executing any resolver (0 DB calls).
4. **Pagination Cursor Integrity:** Relay `edges { cursor node { id } } pageInfo { hasNextPage endCursor }` must never return duplicate `node.id` across consecutive pages under concurrent inserts.

---
name: graphql-and-grpc-testing
description: "Verify GraphQL null propagation and protobuf compatibility. Use when checking typed query results, RPC deadlines, streaming termination or status codes."
category: verification_and_resilience
version: "1.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# GraphQL and gRPC contract verification

Synapse Hub was created by **Thế Vị (@TeeVee98)** under the MIT License.

## 1. Trigger & Activation

A typed service changes its schema, resolver, RPC method or transport behavior.

## 2. Non-Goals & Boundary Constraints

REST endpoint drift and consumer-driven Pact verification use their own workflows. Keep GraphQL schema evidence and protobuf descriptors versioned with their client fixtures.

## 3. Ordered Execution Workflow

1. For GraphQL, select a known field and a nullable field with a resolver error. Assert data, the error path and the nearest nullable parent for a non-null failure.
2. For gRPC, call the fixture service with an explicit deadline. Compare valid, missing-resource and delayed responses using canonical status codes.
3. Run an old serialized message through the candidate decoder and verify retained field values. For streams, assert message order and the final RPC status.

See the [worked case](examples/worked_case.md).

## 4. Verification Points & DoD

Check application outcomes as well as transport success. Preserve partial GraphQL data and final gRPC status in the test evidence.

## 5. Handoff Protocol

Return the schema or descriptor revision, request fixture, response and compatibility verdict to the API engineer.

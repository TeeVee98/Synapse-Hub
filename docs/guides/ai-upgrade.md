# Compare AI-assisted QA across Hub versions

> Synapse Hub by Thế Vị (@TeeVee98), MIT License.

Use the same held-out tasks, model, tool schema, decoding settings and independently reviewed defect labels for both runs. Keep the labels hidden from the agent. Score its findings against stable defect IDs after the run. An empty findings list means a completed review with no findings. Exclude interrupted runs and rerun them before comparison. This command evaluates supplied evidence offline and makes no provider calls.

## Try the offline example

Save the following synthetic control as `baseline.json`.

```json
{
  "suite": "access",
  "version": "5.11.1",
  "cases": [
    {
      "id": "edit",
      "steps": ["Revoke edit permission", "Retry save in the original tab"],
      "expected": {"D1": "Reject save", "D2": "Preserve the original data"},
      "found": ["D1"],
      "estimated_tokens": 150
    },
    {
      "id": "view",
      "steps": ["Read an authorized record"],
      "expected": {},
      "found": [],
      "estimated_tokens": 90
    }
  ]
}
```

Copy to `candidate.json`, set `version` to `5.12.0`, change the first `found` to `["D1", "D2"]` and its estimate to `120`. Run from the repository root.

```sh
python -m tools.report.ai_upgrade baseline.json candidate.json --memory-db .synapse/runtime/qa.db
```

The example recovers D2. Recall rises from 0.5 to 1.0. The estimated saving is 30 tokens and observed savings stay null. Never use this fixture as release evidence.

- Supply unique IDs using letters, digits, underscores, dots and hyphens, starting with a letter or digit. Case order can change. Case IDs, steps, expected defects and suite must match. Use a new suite ID when replacing the frozen dataset.
- Recall and miss rate use the number of expected defects. Precision uses all reported findings. False positive rate uses clean cases with any alarm divided by all clean cases. Extra findings on defective cases also count towards false alarms. Undefined rates are null.
- Each missed defect becomes a regression scenario with steps and an expected result. With `--memory-db`, the local QA memory keeps one entry per suite, case and defect. Reuse that database. A later report marks each scenario as detected, missed or uncovered. Dropping a case or changing its oracle across both snapshots leaves the previous scenario uncovered. These are review scenarios, not automatically executed browser tests. Use sanitized task descriptions and synthetic identifiers. Keep private evidence out of Git.
- A normal report exits 0 even with blockers. Invalid input exits 2. Add `--gate` for exit 1 on incomplete evidence or regression.

## Compare recorded provider measurements

```sh
python -m tools.report.ai_upgrade baseline.json candidate.json --baseline-receipts runs/old --candidate-receipts runs/new --memory-db .synapse/runtime/qa.db --gate
```

Use separate directories of original SHA-256 receipts from `tools.context.paired_provider_benchmark` for each version. The comparison reads the optimized arm from **each** version. By default each receipt is named `<case-id>.json`. For a benchmark file such as `live_code_navigation_context_slice_r1.json`, use the filename stem as the case's optional `receipt` field and the actual workload ID as `id`. Record one paired observation per workload. Each optimized record must carry the matching Hub version, workload ID, provider, model, decoding and tool schema hashes, raw counters and provider-observed measurement kind. Receipt checks detect altered content. They do not authenticate the source or independently verify how the findings were labeled.

Token savings are baseline minus candidate using the adapter's reported totals. Optional estimates must cover every case in both snapshots for a comparison. Estimate error is estimated minus observed savings. Positive cost or mean latency deltas mean the candidate used more USD or time. Gateway USD values are rate-based estimates, not invoices. Null denotes missing measurements.

The gate checks for labeled defects and clean controls, at least one detection, no newly missed defect or new false alarm, no uncovered saved case, matching provider evidence, acceptable provider quality, complete cost and latency, and no increase in total tokens, total cost or mean latency. It is a conservative comparison on the supplied sample. Repeat noisy runs before drawing conclusions. The existing offline token gate stays separate.

## Use verified skill outcomes

The router reads `reports/session_telemetry_ledger.json` under the repository root. Log an event only after observing a skill read and checking its output. For example, for a successful web automation task run the following command.

```sh
python -m tools.core.telemetry record-skill-usage --task-type 01-web-automation --skill-id e2e-testing-patterns --read observed_true --output-checked observed_true --outcome PASS
```

Record failures as `FAIL`. Task type must equal the routing domain ID. Each skill needs at least three distinct checked sessions for that domain. Conflicting duplicates are excluded. Measured skills compete by pass rate within their existing slots in context recommendations. File-based routing uses the rate only for exact relevance ties. Explicit skill requests remain authoritative. Missing or unreadable ledgers leave the normal order intact. Keep held-out evaluation data separate from the operational ledger.

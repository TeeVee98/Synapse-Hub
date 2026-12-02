<!--
SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT
-->

# ADR-0046: Witnessed verification, property freshness and paired blind reviews

**Decision date** 2026-11-30. These Python tools use the existing Hub verifier and local storage. The reference design is [100x Engineer Skill at 9147d79](https://github.com/DeadInternetStudios/100x-engineer-skill/tree/9147d7959c78612e1d5e4f0ea8c83c83f2c2b63b). Its example order model reached 13 states. The Hub checks described here have distinct input domains.

## Interpreting results

A Python function with `Requires: x == 12345` has zero witnesses in the default ten single-parameter samples. The module records one inconclusive function. The solo CLI returns exit 1. For identity with `Ensures: result == x`, the same run exercises ten samples. It reports a sampled pass. An unannotated acyclic module can pass the topology check while its contract status is `not_applicable`. Purple receipts, batch output and JSON keep the contract verdict beside topology.

For two actors with two FIFO steps each, the scheduler executes 5, 6 and 6 schedules at budgets 5, 6 and 7 respectively. Its scope is bounded at five and exhaustive at six or seven. The invariant observes the final state of the supplied action model. If the first schedule violates it, the result includes that sequence even when further schedules remain. A workload with no steps is unexamined.

## Checking a property after edits

For a repository containing `sample.py` with a function `identity(x)` whose docstring declares `Ensures: result == x`, run these commands from the Hub checkout. Replace PROJECT with the target repository path.

```sh
python3 tools/reasoning/property_evidence.py --root PROJECT record identity sample.py identity --predicate 'result == x'
python3 tools/reasoning/property_evidence.py --root PROJECT status identity
python3 tools/reasoning/property_evidence.py --root PROJECT status
python3 tools/reasoning/property_evidence.py --root PROJECT history identity
```

Add `--covers helpers.py fixture.json` to the initial record for other files on which the claim depends. Each ID binds to its module, function, optional predicate and declared paths. Use a new ID for a different binding. Measurement uses the safe AST interpreter. A failing check records its counterexample. The project-local SQLite history keeps prior outcomes. Status compares the current bytes of every declared input and both checker files. A change or deletion produces `stale` and lists the paths. Run record again to refresh the evidence. This is file-level invalidation for each property. Unlisted external dependencies and authenticity against a local writer are outside this ledger's guarantees. Signed milestone receipts remain the authority for release verification.

## Comparing skill-on and skill-off outputs

Use the same model, brief, inputs and resource limit to produce both artifacts. Keep the rubric fixed before the comparison and remove identifying metadata from artifact text. Retain missing outputs as null. This tool prepares and scores artifacts supplied by the operator.

```json
{"rubric":"Prefer the conclusion supported by the observed test.","cases":[{"id":"sample","brief":"Summarize the check.","on":"One input exercised.","off":"The check passed."}]}
```

```sh
python3 benchmarks/qa_eval/blind_comparison.py prepare cases.json comparison --seed 83
python3 benchmarks/qa_eval/blind_comparison.py score comparison votes-1.json votes-2.json
```

Give each independent reviewer one reviewer-N.json file. Keep private.json, the input and the other presentation with the coordinator. Collect arrays of votes such as `[{"token":"<presentation token>","choice":"A"}]`. Each reviewer may choose A, B or tie. Reversing the order while preserving the preferred artifact counts as a win for that arm. A preference following the position counts towards ties and `order_flips`. Report failed builds and incomplete ballots alongside the total. The two-sided exact sign test uses decisive pairs only. Packet digests detect accidental edits using the coordinator's trusted manifest. The bundled fixtures exercise the scoring procedure. Measuring skill quality requires independently produced artifacts and actual judgments.

## Regression evidence

The domain suites cover observed and empty contract samples, an injected checker error, a persisted Purple receipt, batch failure propagation, capped FIFO enumeration, two independent ledger properties, replayable counterbalanced forms and partially completed ballots. Re-run the tests and the Hub impact gate on the candidate revision.


## Certificate evidence identity

Version 3 phase envelopes bind the full claim, ordered outcomes, normalized target
set, candidate snapshot, test manifest and parent digests to a local HMAC key.
The target manifest uses repository-relative slash-separated paths. Keys are
identified by their SHA-256 digest. Independent readers recompute the payload
digest and signature using an existing key. A verifier cannot assign provenance
to another organization merely from possession of the same symmetric key.
Historical phase formats retain their original verification rules. A historical
result requires fresh, scoped evidence before it can authorize a strict release.


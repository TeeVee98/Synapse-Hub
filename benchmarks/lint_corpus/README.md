<!--
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
-->
# Offline lint corpus

The checked-in candidate list is an acquisition queue. No external result is available until
the source snapshots and labels have been independently reviewed. Keep third-party code
outside version control. Retain licenses and notices.

1. In a trusted acquisition job pin five distinct repositories per framework, one development and four evaluation. Verify the license, commit, archive SHA-256 and size before extraction. Reject links, escaping paths, submodules, generated code and dependencies. TC-ADV-01 covers HTTP 503 during acquisition. Retry only in the fetch job with capped backoff and fail the job on exhaustion.
2. For each upstream, freeze the candidate inventory and reasons for exclusions. Rank paths per role by SHA-256 of the versioned seed, project ID and path. Take 60 tests and 20 helpers per project. Log replacements before observing any predictions. Require at least 50 clean files per evaluation project and 60 real defects in total, with all frameworks represented.
3. Have two reviewers judge every file blind, independently of linter output. Count verified actions only when backed by a real assertion. Mark intentional server latency separately from delays in test flows. Adjudicate disagreements before signing off. Record inclusive line ranges. Keep the evaluation set sealed while tuning, and retire it if it informs a fix.
4. Score a trusted clean checkout of the prior CLI using the new harness and repeat with the candidate. An unpaired receipt is diagnostic only. Compare the same manifest and labels. Each clean file counts once even if noisy. Extra findings on defective files lower precision. Wilson limits are descriptive because files cluster by project. This balanced sample does not estimate the population rate.


## Input contract and reproduction

Set manifest version 1 and a trusted Hub baseline_revision. Each projects entry contains
id (owner/repo), revision (40 hex digits), archive_sha256, license, framework
(playwright, pytest or cypress), split (development or evaluation) and inventory
mapping each relative path to role (test or helper) and sha256. Use
`benchmarks.lint_corpus.sample_paths(project["id"], project["inventory"])` to choose paths.
A label line contains repo, revision, path, sha256, reviewers (two distinct IDs),
reviewed (true), reason and expected (list of [rule, first_line, last_line], empty for clean).
Freeze the manifest, labels and reviews together. Materialize files below
`$CORPUS_ROOT/owner/repo/` preserving relative paths. Never include executable project setup.

```bash
args=(--manifest benchmarks/lint_corpus/manifest.json --labels benchmarks/lint_corpus/labels.jsonl --corpus-root "$CORPUS_ROOT" --json)
python3 benchmarks/real_world_fpr_runner.py "${args[@]}" --cli-root "$PRIOR_HUB" --out reports/prior.json
python3 benchmarks/real_world_fpr_runner.py "${args[@]}" --baseline-report reports/prior.json --out reports/candidate.json
```

A valid unpaired baseline returns 1. Exit 2 means invalid evidence. Set the repository variable `LINT_CORPUS_READY=true` only after review to enable scheduled runs.
Manual runs always validate the inputs. Never interpret an absent or failed scan as clean.

## Configure a project

```json
{
  "infer_linter": {
    "enabled": true,
    "custom_assertion_patterns": ["assertCheckoutOk", "verifyInvoice"],
    "ignore_rules": {"tests/mock-server": ["HARD_DELAY_ANTI_PATTERN", "EXCESSIVE_HARD_DELAY"]},
    "overrides": [{"directory": "tests/billing", "custom_assertion_patterns": ["invoice.receipt*"]}]
  }
}
```

Names are exact calls or dotted names with a single trailing wildcard. Ancestor scopes
accumulate. The match is case sensitive. Keep overrides narrow. Java and C# need the Python
engine for managed method analysis. Scanning is lexical and does not resolve arbitrary
dynamic dispatch, custom attributes or all overloads. Re-run with the local CLI after changes.

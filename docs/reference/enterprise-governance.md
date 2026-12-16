<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT -->
# Enterprise QA governance

Use [the two example files](../examples/governance) to stage a single company policy in 20 repositories.
No feature activates for legacy repositories. Local history and source tagging remain separate.

## Release a pack

Publish company.json once from the reviewed standards repo. Copy its exact bytes to each
checkout alongside the child configuration. From the reviewed release directory compute
the single-parent pin and store it in a protected CI variable, SYNAPSE_REQUIRED_POLICY_SHA256.

```sh
python3 -c 'import hashlib,pathlib; h=hashlib.sha256; print(h(h(pathlib.Path("company.json").read_bytes()).hexdigest().encode()).hexdigest())'
```

For multiple parents hash the LF-joined lowercase SHA-256 hex digests of the exact bytes,
oldest first, with no trailing LF. Verify with the pinned Hub executable in a clean workspace.
Each parent is relative to its declaring file. Maximum four parents, 256 KiB per file.
Only pack_version, extends, quality_gates and infer_linter belong in the pack.
Provide all ten legacy gates and the mutation minimum. Gate 11 is optional.
Child floors can increase to 100. The inherited lint section is locked. Without a protected pin,
the local receipt is unverified. Preserve previous bytes and pin together for rollback.

## Provision the collector

[ci.yml](../examples/governance/ci.yml) is an inactive reference for a trusted Linux writer per project.
Preinstall Hub on that host. Keep reviewed files under /srv/qa/policy and a read-only inbox
under /srv/qa/inbox. Use a durable encrypted local volume and restrict access to the writer.
Run one writer job at a time. Do not run test code there. A separate trusted CI integration
must authenticate the workflow and immutable run, check expected jobs and the full test
inventory, and stage reports with signed metadata. Do not let a fork sign its own evidence.

Keep SYNAPSE_CI_KEY in the secret store as at least 32 random bytes encoded in hex.
Set SYNAPSE_CI_CONTEXT to a protected JSON object for each workflow and environment.

```json
{"repo_id":"gh:42","workflow":"suite","env_key":"linux","owner":"payments-qa","mode":"observe","provider":"github","destination":"acme/web","runs_url":"https://github.com/acme/web/actions/runs","writes":false}
```

The lower of protected and child modes wins. Both must request enforce to queue live incidents.
Require exact owner and provider agreement. Set writes to true only for a protected delivery job
and enable QA_ENABLE_DELIVERY explicitly. Use a scoped GITHUB_TOKEN or set provider to jira,
destination to the project key and supply SYNAPSE_JIRA_HOST, JIRA_EMAIL and JIRA_API_TOKEN.
The Jira adapter targets Jira Cloud with a Bug type. This template uses one tracker at a time.

## Trusted input contract

Build run.json with the following code inside the trusted producer after provenance and
completeness checks. Source values from verified CI metadata. Use UTC seconds ending in Z,
an immutable repository identifier, run attempt starting at 1 and the revision of the tested
definition as a SHA digest. Use distinct logical run IDs for separate headless checks.
Use the same environment and case identity in both lanes. Do not send raw credentials.

```python
import hashlib, json, os
from pathlib import Path
from tools.lint.quarantine_manifest import sign

def seal(folder: Path, metadata: dict) -> None:
    reports = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.glob("*.xml")}
    if len(reports) != metadata["shards"]:
        raise ValueError("Missing shard")
    envelope = sign({**metadata, "reports": reports}, bytes.fromhex(os.environ["SYNAPSE_CI_KEY"]))
    (folder / "run.json").write_text(json.dumps(envelope), encoding="utf-8")
```

Metadata fields are repo_id, workflow, env_key, framework, run_id, attempt, pr (integer or null),
sha, definition, started_utc, completed_utc, shards, completed, trusted, headless, lane (main or lab),
critical and freeze. Set critical for protected suites and freeze on infrastructure incidents.
Use one bounded XML file per shard. Keep file names opaque. A testcase needs a name and
classname, file or suite name. Retain raw reports in restricted CI storage only.
The writer accepts at most 256 shards, 10 MiB each, 64 MiB total and 100000 cases.

## Operate and recover

Run the commands in the template from the policy directory. Use
`agent-qa flaky --ci report --db /srv/qa/history.db --json` for the dashboard.
Exit 0 indicates a completed operation, 1 a blocking result, 2 invalid policy or input,
3 a state or delivery failure. Preserve the required test job status independently.
Dry-run dispatch performs no HTTP calls. Each apply invocation handles at most one intent.
Drain using a protected scheduled job until pending work clears. Inspect overdue, UNKNOWN
or DEAD intents before replay. Reconcile the marker against the destination with an operator
before retrying any ambiguous write. Never delete a remote ticket during rollback.

Under five eligible logical runs, observe only. Of the last five, one failure is mild.
One transition needs investigation. Five failures block. Oscillation with two or more
transitions requires two PRs, repeated matching failure evidence and a pass on the same
revision. Only an acknowledged episode grants a waiver for future runs.

The protected wrapper verifies the manifest using tools.lint.quarantine_manifest.verify
with the expected repo, environment, policy digest and UTC clock. Translate exact collected
pytest node IDs via test_identity using the JUnit classname and parameterized name.
Call run_lanes with that mapping, the verified entries and a callback launching each lane
on an unprivileged worker. Use PytestSelection on collected IDs. Return a map of all results
keyed by test hash, with None for pass and the exact failure hash for test failures.
Require completed jobs, both result sets, exact disjoint coverage and the collector verdict.
Reject infrastructure errors, missing or ambiguous results, skips and new failures.
Never expose the signing key or tracker credentials to test processes. Other frameworks
must stay in observe mode until an exact selection adapter exists.

On missing storage, invalid signatures or expiration, run the full blocking suite.
Manifests last at most one hour. Regenerate after each batch. Isolated tests still run
on every PR and in a scheduled headless lab. Three consecutive clean passes enter probation.
Ten restore blocking. At seven days escalate expired episodes to the owner and do not renew
automatically. Quiesce the writer before backup. Restore a validated SQLite backup, check
integrity, reconcile remote markers and replay the signed batches from the last 30 days.

## Rollout

Rehearse with tests/core/test_governance_fleet.py and tests/contrib/test_governance_pipeline.py.
Observe two pilot repositories for 14 days and at least 20 eligible runs each. Confirm
delivery against an approved sandbox, then expand to five and twenty with seven clean
days per cohort. Require 95% precision across 20 reviewed episodes, complete test
coverage and zero duplicate issues, pin drift, leaked evidence or masked regressions.
Track ownership, pending delivery age, overdue episodes, rerun rate and recovery time daily.
Halt on a miss, disable dispatch and isolation, revoke stale manifests and rerun the full suite.

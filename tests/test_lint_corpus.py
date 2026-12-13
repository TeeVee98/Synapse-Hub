# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
import pytest


def test_positive_gate():
    from benchmarks.lint_corpus import within_limits
    assert within_limits(1, 50, 19, 1)
    assert within_limits(11, 589, 60, 0)


def test_negative_gate():
    from benchmarks.lint_corpus import within_limits
    assert not within_limits(1, 48, 19, 1)
    assert not within_limits(0, 600, 18, 2)


def test_boundary_exactly_two_and_empty():
    from benchmarks.lint_corpus import within_limits
    for counts in [(1, 49, 60, 0), (12, 588, 60, 0), (0, 0, 2, 0), (0, 90, 0, 0)]:
        assert not within_limits(*counts)


def test_cli_report_match_once():
    from benchmarks.lint_corpus import count_file
    assert count_file([], [("A", 3), ("B", 7)]) == (1, 0, 0, 0, 2)
    assert count_file([], []) == (0, 1, 0, 0, 0)
    assert count_file([("A", 3, 4), ("B", 8, 9)], [("A", 4), ("A", 3), ("B", 1)]) == (0, 0, 1, 1, 2)
    with pytest.raises(ValueError):
        count_file([("A", 2, 3), ("A", 3, 4)], [])


def test_review_protocol_documents_release_boundaries():
    from pathlib import Path
    guide = Path("benchmarks/lint_corpus/README.md").read_text()
    for term in ["SHA-256", "60 tests", "20 helpers", "two reviewers", "unpaired", "TC-ADV-01"]:
        assert term in guide
    adr = Path("docs/adr/ADR-0065-infer-linter-corpus-and-scoped-policy.md").read_text()
    assert "ADR-0023" in adr and "FP / (FP + TN)" in adr


def test_negative_unreviewed_queue_cannot_certify(tmp_path):
    import json
    from pathlib import Path
    from benchmarks import lint_corpus
    manifest = json.loads(Path("benchmarks/lint_corpus/manifest.json").read_bytes())
    assert len(set(manifest["candidates"])) == 15
    with pytest.raises(ValueError, match="15"):
        list(lint_corpus.reviewed_projects(manifest, [], tmp_path))


def test_positive_sample_reproducible_and_negative_hash(tmp_path):
    from benchmarks import lint_corpus as corpus
    import hashlib
    rows = {}
    for i in range(100):
        path = f"test_{i}.py"
        content = f"assert total == {i}".encode()
        (tmp_path / path).write_bytes(content)
        rows[path] = {"role": "test" if i < 70 else "helper", "sha256": hashlib.sha256(content).hexdigest()}
    sample = corpus.sample_paths("a/b", rows)
    assert sample == corpus.sample_paths("a/b", dict(reversed(list(rows.items()))))
    assert len(sample) == 80 and len(set(sample)) == 80
    assert len([p for p in sample if rows[p]["role"] == "test"]) == 60
    assert len(corpus.read_sources(tmp_path, rows)) == 100
    (tmp_path / sample[0]).write_text("changed")
    with pytest.raises(ValueError, match="hash"):
        corpus.read_sources(tmp_path, rows)
    for path in ("../bad.py", "/tmp/file.py", "bad.js/../a.py", "node_modules/test.js"):
        with pytest.raises(ValueError):
            corpus.read_sources(tmp_path, {path: rows[sample[0]]})


def test_cli_synthetic_matrix_requires_paired_provenance(tmp_path, monkeypatch):
    """Exercise the certification path with synthetic labels and predictions only."""
    import json
    import hashlib
    from benchmarks import lint_corpus as corpus

    root = tmp_path / "sources"
    manifest = tmp_path / "manifest.json"
    labels = tmp_path / "labels.jsonl"
    baseline = tmp_path / "prior.json"
    candidate = tmp_path / "candidate.json"
    projects = []
    judgments = []
    for i in range(15):
        repo = f"synthetic/p{i}"
        tree = root / repo
        tree.mkdir(parents=True)
        revision = f"{i:040x}"
        inventory = {}
        for j in range(80):
            path = f"test_{j}.py"
            content = f"total = {80*i+j}\n".encode()
            (tree/path).write_bytes(content)
            digest = hashlib.sha256(content).hexdigest()
            inventory[path] = dict(role="test" if j < 60 else "helper", sha256=digest)
            judgments.append(dict(repo=repo, path=path, revision=revision, sha256=digest, reviewed=True,
                                  reviewers=["fixture_a", "fixture_b"], reason="Synthetic matrix",
                                  expected=[["NO_ASSERTION_IN_TEST", 1, 1]] if j < 5 else []))
        projects.append(dict(id=repo, revision=revision, inventory=inventory, license="MIT",
                             archive_sha256=f"{i:064x}", split="evaluation" if i%5 else "development",
                             framework=["pytest","cypress","playwright"][i//5]))
    manifest.write_text(json.dumps(dict(projects=projects, version=1, baseline_revision="a"*40)))
    labels.write_text("\n".join(map(json.dumps, judgments)))
    args = ["--manifest", str(manifest), "--labels", str(labels), "--corpus-root", str(root)]
    def prediction(cli, tree, path, engine):
        return [("NO_ASSERTION_IN_TEST", 1)] if path in {f"test_{i}.py" for i in range(5)} else []
    monkeypatch.setattr(corpus, "replay", prediction)
    monkeypatch.setattr(corpus, "cli_revision", lambda cli: "a"*40)
    assert corpus.run_labeled(args + ["--out", str(baseline)]) == 1
    assert json.loads(baseline.read_bytes())["metrics"]["overall"]["tn"] == 900
    paired = args + ["--baseline-report", str(baseline), "--out", str(candidate)]
    assert corpus.run_labeled(paired) == 2
    monkeypatch.setattr(corpus, "cli_revision", lambda cli: "b"*40)
    assert corpus.run_labeled(paired) == 0
    assert json.loads(candidate.read_bytes())["metrics"]["overall"]["tp"] == 60
    judgments[0]["reviewers"] = ["same", "same"]
    labels.write_text("\n".join(map(json.dumps, judgments)))
    assert corpus.run_labeled(paired) == 2

def test_score_corpus_missing_and_wrong_rule():
    from benchmarks import lint_corpus as corpus
    label = corpus.ReviewedFile("owner/project", "a"*40, "a.py", "b"*64, (("A", 1, 2),), "evaluation")
    clean = corpus.ReviewedFile("owner/project", "a"*40, "b.py", "c"*64, (), "evaluation")
    pair = (label, clean)
    assert corpus.score_corpus(pair, {}).verdict == "invalid"
    wrong = corpus.score_corpus(pair, {"owner/project/a.py": [("B", 1)], "owner/project/b.py": []})
    assert (wrong.verdict, wrong.spurious, wrong.missed) == ("fail", 1, 1)
    score = corpus.score_corpus(pair, {"owner/project/a.py": [("A", 2)], "owner/project/b.py": []})
    assert (score.verdict, score.matched, score.clean_tn) == ("pass", 1, 1)

def test_invalid_observations_and_immutable_verdict():
    from dataclasses import FrozenInstanceError
    from benchmarks import lint_corpus as corpus

    label = corpus.ReviewedFile("owner/project", "a"*40, "a.py", "b"*64, (), "evaluation")
    path = "owner/project/a.py"
    with pytest.raises(FrozenInstanceError):
        label.expected = (("A", 1, 2),)
    score = corpus.score_corpus((label,), {path: []})
    with pytest.raises(FrozenInstanceError):
        score.verdict = "pass"
    for bad in [None, {}, ["12"], [("A", 1, 2)], [("A", True)], [(0, 1)], [("A", 0)], [("", 2)]]:
        assert corpus.score_corpus((label,), {path: bad}).verdict == "invalid"

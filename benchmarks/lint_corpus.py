# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""Offline, independently reviewed file and finding metrics."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Any, Iterator, Literal, Mapping, NamedTuple


@dataclass(frozen=True)
class ReviewedFile:
    repo: str
    revision: str
    path: str
    sha256: str
    expected: tuple[tuple[str, int, int], ...]
    split: Literal["development", "evaluation"]


@dataclass(frozen=True)
class CorpusScore:
    clean_fp: int
    clean_tn: int
    matched: int
    missed: int
    spurious: int
    verdict: Literal["pass", "fail", "invalid"]


def score_corpus(labels: tuple[ReviewedFile, ...], reports: Mapping[str, object]) -> CorpusScore:
    """Reconcile evaluation files by canonical project and relative path."""
    rows = {f"{row.repo}/{row.path}": row for row in labels if row.split == "evaluation"}
    invalid = CorpusScore(0, 0, 0, 0, 0, "invalid")
    if not rows or rows.keys() != reports.keys() or len(rows) != sum(row.split == "evaluation" for row in labels):
        return invalid
    counts = []
    for name, row in rows.items():
        findings = reports[name]
        if not isinstance(findings, list) or any(
                not isinstance(f, (tuple, list)) or len(f) != 2 or not isinstance(f[0], str)
                or type(f[1]) is not int or f[1] < 1 or not f[0].strip() for f in findings):
            return invalid
        counts.append(count_file(list(row.expected), findings))
    fp, tn, tp, fn, extra = (sum(col) for col in zip(*counts))
    return CorpusScore(fp, tn, tp, fn, extra, "pass" if within_limits(fp, tn, tp, fn) else "fail")


class Counts(NamedTuple):
    fp: int
    tn: int
    tp: int
    fn: int
    spurious: int


def within_limits(fp: int, tn: int, tp: int, fn: int) -> bool:
    return fp * 100 < 2 * (fp + tn) and tp + fn > 0 and 100 * tp >= 95 * (tp + fn)


def count_file(expected: list[tuple[str, int, int]], findings: list[tuple[str, int]]) -> Counts:
    """A noisy clean file is one FP. Each labeled event matches at most once."""
    if not expected:
        return Counts(int(bool(findings)), int(not findings), 0, 0, len(findings))
    ends: dict[str, int] = {}
    pending = set(expected)
    for rule, lo, hi in sorted(expected):
        if lo <= ends.get(rule, 0) or hi < lo:
            raise ValueError("Overlapping or inverted label")
        ends[rule] = hi
    for name, line in findings:
        match = next((item for item in pending if item[0] == name and item[1] <= line <= item[2]), None)
        if match:
            pending.remove(match)
    tp = len(expected) - len(pending)
    return Counts(0, 0, tp, len(pending), len(findings) - tp)


def replay(cli_root: Path, root: Path, path: str, engine: str = "auto") -> list[tuple[str, int]]:
    """One process per reviewed path makes skipped clean files detectable."""
    entry = cli_root.resolve() / "bin" / "agent-qa.js"
    target = (root / path).resolve()
    if not target.is_relative_to(root.resolve()) or not target.is_file():
        raise ValueError("Invalid source path")
    command = ["node", str(entry), "lint", str(target), "--engine", engine, "--format", "json"]
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "TMPDIR") if k in os.environ}
    # Path.home() reads USERPROFILE on Windows and HOME on POSIX.
    home = str(root.resolve())
    env.update({"HOME": home, "USERPROFILE": home, "PYTHONNOUSERSITE": "1", "NO_UPDATE_NOTIFIER": "1"})
    with tempfile.TemporaryFile() as out:
        try:
            proc = subprocess.run(command, cwd=root, env=env, stdout=out, stderr=subprocess.DEVNULL, timeout=120)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("CLI timeout") from exc
        if proc.returncode not in (0, 1) or out.tell() > 32 * 1024 * 1024:
            raise ValueError("CLI failed or exceeded output limit")
        if out.tell() == 0:
            raise ValueError(f"CLI returned an empty report (exit {proc.returncode})")
        out.seek(0)
        report = json.load(out)
    if not isinstance(report, dict) or report.get("total_scripts") != 1:
        raise ValueError("Incomplete scan")
    rows = report["all_defects"]
    if (not isinstance(rows, list) or report["clean_scripts"] != int(not rows)
            or report["warnings"] + report["critical_defects"] != len(rows)
            or proc.returncode != int(report["critical_defects"] > 0)):
        raise ValueError("Inconsistent report")
    result = []
    for row in rows:
        if not any((base / row["file"]).resolve() == target for base in (root, cli_root, target.parent)):
            raise ValueError("Mismatched source")
        if not isinstance(row["type"], str) or type(row["line"]) is not int or row["line"] < 1:
            raise ValueError("Invalid finding")
        result.append((row["type"], row["line"]))
    return result


def summarize(rows: list[Counts]) -> dict[str, Any]:
    fp, tn, tp, fn, extra = Counts(*(sum(col) for col in zip(*rows))) if rows else Counts(0, 0, 0, 0, 0)
    n = fp + tn
    interval = None
    if n:
        p = fp / n
        z = 1.96
        center = p + z*z/(2*n)
        width = z * ((p*(1-p) + z*z/(4*n))/n)**0.5
        interval = [100*(center + sign*width)/(1+z*z/n) for sign in (-1, 1)]
    return dict(fp=fp, tn=tn, tp=tp, fn=fn, spurious=extra, fpr_pct=100*fp/n if n else None,
                wilson95_pct=interval, recall_pct=100*tp/(tp+fn) if tp+fn else None,
                precision_pct=100*tp/(tp+extra) if tp+extra else None,
                false_discovery_pct=100*extra/(tp+extra) if tp+extra else None)


def run_labeled(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("manifest", "labels", "corpus-root", "cli-root", "baseline-report", "out"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--engine", choices=("auto", "python", "native-js"), default="auto")
    parser.add_argument("--json", action="store_true")
    args, extra = parser.parse_known_args(argv)
    try:
        if extra:
            raise ValueError("Fixed threshold. Unsupported arguments in labeled mode")
        if not all((args.manifest, args.labels, args.corpus_root)):
            raise ValueError("Require manifest, labels and corpus root")
        manifest = json.loads(args.manifest.read_bytes())
        if not isinstance(manifest, dict) or not manifest.get("projects"):
            raise ValueError("No reviewed projects")
        result = evaluate(args, manifest)
        code = 0 if result["passed"] else 1
    except (ValueError, OSError, TypeError, KeyError, AttributeError, subprocess.TimeoutExpired) as exc:
        result = {"passed": False, "verdict": "invalid", "error": str(exc)}
        code = 2
    payload = json.dumps(result, sort_keys=True, indent=2, allow_nan=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=args.out.parent, delete=False) as tmp:
            if args.out.suffix == ".md":
                tmp.write("# Labeled corpus (FPR < 2%, recall >= 95%)\n\n```json\n" + payload + "\n```\n")
            else:
                tmp.write(payload + "\n")
        os.replace(tmp.name, args.out)
    print(payload)
    return code


def cli_revision(cli: Path) -> str:
    proc = subprocess.run(["git", "-C", str(cli), "rev-parse", "HEAD"], capture_output=True,
                          text=True, timeout=10)
    if proc.returncode or not (cli / "bin/agent-qa.js").is_file():
        raise ValueError("Expected a versioned CLI checkout")
    dirty = subprocess.run(["git", "-C", str(cli), "status", "--porcelain", "--", "bin", "tools"],
                           capture_output=True, text=True, timeout=10)
    if dirty.returncode or dirty.stdout.strip():
        raise ValueError("Uncommitted CLI source changes")
    return proc.stdout.strip()


def evaluate(args: argparse.Namespace, manifest: dict[str, Any]) -> dict[str, Any]:
    from collections import defaultdict
    import time

    data = args.labels.read_bytes()
    digest = hashlib.sha256(args.manifest.read_bytes() + b"\x00" + data).hexdigest()
    labels = [json.loads(line) for line in data.splitlines()]
    projects = reviewed_projects(manifest, labels, args.corpus_root)
    groups: dict[str, list[Counts]] = defaultdict(list)
    details = []
    cli = (args.cli_root or Path(__file__).resolve().parents[1]).resolve()
    revision = cli_revision(cli)
    old = None
    if args.baseline_report:
        old = json.loads(args.baseline_report.read_bytes())
        if (old["digest"] != digest or old["engine"] != args.engine or old["paired"]
                or old["revision"] != manifest["baseline_revision"] or old["revision"] == revision):
            raise ValueError("Unpaired baseline")
    elif revision != manifest["baseline_revision"]:
        raise ValueError("Expected the pinned baseline CLI revision")
    with tempfile.TemporaryDirectory() as tmp:
        for project, sample in projects:
            if project["split"] != "evaluation":
                continue
            tree = Path(tmp) / project["id"]
            for path, content in sample.items():
                target = tree / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
                target.chmod(0o444)
            for label in labels:
                if label["repo"] != project["id"]:
                    continue
                start = time.monotonic()
                findings = replay(cli, tree, label["path"], args.engine)
                expected = [tuple(event) for event in label["expected"]]
                counts = count_file(expected, findings)
                for group in ("overall", project["framework"], project["id"]):
                    groups[group].append(counts)
                for rule in {x[0] for x in findings + expected}:
                    groups["rule/" + rule].append(count_file(
                        [x for x in expected if x[0] == rule], [x for x in findings if x[0] == rule]))
                details.append(dict(repo=project["id"], path=label["path"], findings=findings,
                                    counts=counts._asdict(), cli_ms=round((time.monotonic()-start)*1000, 2)))
    metrics = {key: summarize(rows) for key, rows in groups.items()}
    overall = metrics["overall"]
    rates = [metrics[p["id"]]["fpr_pct"] for p in manifest["projects"] if p["split"] == "evaluation"]
    reviewed = tuple(ReviewedFile(row["repo"], row["revision"], row["path"], row["sha256"],
                                  tuple(tuple(event) for event in row["expected"]), "evaluation")
                     for row in labels if row["repo"] in groups)
    score = score_corpus(reviewed, {f"{r['repo']}/{r['path']}": r["findings"] for r in details})
    if score.verdict == "invalid":
        raise ValueError("Unequal inventories")
    passed = score.verdict == "pass"
    for name in ("playwright", "pytest", "cypress"):
        g = metrics[name]
        passed = passed and 100*g["fp"] < 2*(g["fp"]+g["tn"])
    if old is not None:
        passed = passed and overall["tp"] >= old["metrics"]["overall"]["tp"]
    qualified = bool(args.baseline_report and args.engine == "auto" and passed)
    return dict(passed=qualified, verdict="pass" if qualified else "fail" if not passed else "diagnostic",
                digest=digest, revision=revision, engine=args.engine, paired=bool(args.baseline_report), metrics=metrics,
                macro_fpr_pct=sum(rates)/len(rates), files=details, skipped=0)


def sample_paths(repo: str, inventory: dict[str, dict[str, str]]) -> list[str]:
    selected = []
    for role, size in (("test", 60), ("helper", 20)):
        paths = [path for path, item in inventory.items() if item["role"] == role]
        if len(paths) < size:
            raise ValueError("Insufficient eligible files")
        selected.extend(sorted(paths, key=lambda p: hashlib.sha256(f"v1:{repo}:{p}".encode()).digest())[:size])
    return selected


def read_sources(root: Path, inventory: dict[str, dict[str, str]]) -> dict[str, bytes]:
    sources = {}
    total = 0
    for name, meta in inventory.items():
        path = Path(name)
        if (path.as_posix() != name or path.is_absolute() or "\\" in name or ":" in name
                or any(part.startswith(".") or part in {"node_modules", "vendor"} for part in path.parts)
                or path.suffix not in {".ts", ".js", ".tsx", ".jsx", ".py"}):
            raise ValueError("Invalid source path")
        file = root / path
        if file.resolve() != file.absolute() or not file.is_file():
            raise ValueError("Missing file or link")
        total += file.stat().st_size
        if total > 1024**3:
            raise ValueError("Snapshot too large")
        content = file.read_bytes()
        if hashlib.sha256(content).hexdigest() != meta["sha256"]:
            raise ValueError("Source hash mismatch")
        content.decode("utf-8")
        sources[name] = content
    return sources


def reviewed_projects(manifest: dict[str, Any], labels: list[dict[str, Any]], root: Path) -> Iterator[tuple[dict[str, Any], dict[str, bytes]]]:
    """Validate all split and reviewer constraints before launching any scanner."""
    import re
    from collections import Counter

    projects = manifest["projects"]
    if manifest["version"] != 1 or len(projects) != 15:
        raise ValueError("Require 15 pinned projects")
    split = Counter((p["framework"], p["split"]) for p in projects)
    frameworks = ("playwright", "pytest", "cypress")
    if any(split[f, "evaluation"] != 4 or split[f, "development"] != 1 for f in frameworks):
        raise ValueError("Invalid split")
    if len({p["id"].lower() for p in projects}) != 15 or len({p["archive_sha256"] for p in projects}) != 15:
        raise ValueError("Duplicate project")
    index = {(row["repo"], row["path"]): row for row in labels}
    if len(index) != len(labels) or len(index) != 1200:
        raise ValueError("Incomplete or duplicate labels")
    defects: Counter[str] = Counter()
    hashes: set[str] = set()
    for p in projects:
        repo = p["id"]
        if (not re.fullmatch(r"[\w-]+/[\w.-]+", repo) or repo.split("/")[1].startswith(".")
                or not re.fullmatch("[0-9a-f]{40}", p["revision"]) or not p["license"].strip()
                or not re.fullmatch("[0-9a-f]{64}", p["archive_sha256"])):
            raise ValueError("Invalid project provenance")
        clean = 0
        for path in sample_paths(repo, p["inventory"]):
            row = index[repo, path]
            if (row["revision"] != p["revision"] or row["sha256"] != p["inventory"][path]["sha256"]
                    or row["sha256"] in hashes or row["reviewed"] is not True
                    or not isinstance(row["reviewers"], list)
                    or len({name.strip().casefold() for name in row["reviewers"] if name.strip()}) < 2
                    or not row["reason"].strip() or not isinstance(row["expected"], list)):
                raise ValueError("Unreviewed, duplicate or stale label")
            hashes.add(row["sha256"])
            for rule, start, end in row["expected"]:
                if not rule or type(start) is not int or type(end) is not int:
                    raise ValueError("Invalid event")
            count_file([tuple(e) for e in row["expected"]], [])
            clean += int(not row["expected"])
            if p["split"] == "evaluation":
                defects[p["framework"]] += len(row["expected"])
        if p["split"] == "evaluation" and clean < 50:
            raise ValueError("Insufficient reviewed clean files")
    if sum(defects.values()) < 60 or not all(defects.values()):
        raise ValueError("Insufficient reviewed defects")
    for p in projects:
        sources = read_sources(root.resolve() / p["id"], p["inventory"])
        for path in sample_paths(p["id"], p["inventory"]):
            if any(hi > len(sources[path].splitlines()) for _, _, hi in index[p["id"], path]["expected"]):
                raise ValueError("Label outside source")
        yield p, sources

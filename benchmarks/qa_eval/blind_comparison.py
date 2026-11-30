# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Prepare counterbalanced blind reviews of two artifacts per brief, then score ballots."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import sys
import tempfile

PROTOCOL = "synapse-blind-paired-v1"
PACKETS = ("reviewer-1.json", "reviewer-2.json")


def _encoded(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def prepare(source: Path, destination: Path, seed: int) -> dict:
    spec = _read(source)
    if not isinstance(spec, dict) or not isinstance(spec.get("rubric"), str) or not spec["rubric"].strip():
        raise ValueError("A common rubric is required")
    cases = spec.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Supply at least one brief")
    rng = random.Random(seed)
    identity = _hash(_encoded([PROTOCOL, seed, spec]))
    forms = [dict(protocol=PROTOCOL, rubric=spec["rubric"], items=[]) for _ in PACKETS]
    assignments = {}
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Expected a case object")
        key, brief = case["id"], case["brief"]
        if not isinstance(key, str) or not key.strip() or key in assignments:
            raise ValueError("Expected a unique nonempty case ID")
        if not isinstance(brief, str) or not brief.strip():
            raise ValueError("Expected a nonempty brief")
        missing = []
        for arm in ("on", "off"):
            artifact = case[arm]
            if artifact is not None and not isinstance(artifact, str):
                raise ValueError("An artifact must be text or null")
            if not artifact or not artifact.strip():
                missing.append(arm)
        trials = {}
        assignments[key] = {"trials": trials, "missing": missing}
        if missing:
            continue
        on_first = rng.choice([True, False])
        for index, form in enumerate(forms):
            token = _hash(_encoded([identity, key, index]))[:24]
            first, second = ("on", "off") if on_first else ("off", "on")
            form["items"].append(dict(token=token, brief=brief, A=case[first], B=case[second]))
            trials[token] = first
            on_first = not on_first
    if destination.exists():
        raise ValueError("Run directory already exists")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staging = Path(temp) / "comparison"
        staging.mkdir()
        fingerprints = {}
        for name, form in zip(PACKETS, forms):
            rng.shuffle(form["items"])
            data = _encoded(form)
            (staging / name).write_bytes(data)
            fingerprints[name] = _hash(data)
        manifest = dict(protocol=PROTOCOL, seed=seed, input_digest=identity,
                        packets=fingerprints, assignments=assignments)
        (staging / "private.json").write_bytes(_encoded(manifest))
        staging.rename(destination)
    return {"total": len(assignments), "packets": list(PACKETS), "protocol": PROTOCOL}


def _pair_outcome(case: dict, ballots: dict) -> tuple[str, bool]:
    if case["missing"]:
        return "failed", False
    trials = case["trials"]
    if sorted(trials.values()) != ["off", "on"]:
        raise ValueError("Expected two counterbalanced presentations per pair")
    if not all(token in ballots for token in trials):
        return "incomplete", False
    winners = set()
    for token, first in trials.items():
        other = "off" if first == "on" else "on"
        winners.add({"A": first, "B": other, "tie": "tie"}[ballots[token]])
    if len(winners) == 1 and "tie" not in winners:
        return winners.pop() + "_wins", False
    return "ties", winners == {"on", "off"}


def score(directory: Path, ballot_files: list[Path]) -> dict:
    manifest = _read(directory / "private.json")
    if manifest["protocol"] != PROTOCOL:
        raise ValueError("Unrecognized comparison protocol")
    for name in PACKETS:
        if _hash((directory / name).read_bytes()) != manifest["packets"][name]:
            raise ValueError(f"Reviewer packet changed: {name}")
    cases = manifest["assignments"]
    allowed = {token for case in cases.values() for token in case["trials"]}
    if len(allowed) != sum(len(case["trials"]) for case in cases.values()):
        raise ValueError("Presentation token reused across briefs")
    ballots = {}
    for path in ballot_files:
        votes = _read(path)
        if not isinstance(votes, list):
            raise ValueError("Ballots must be a list of votes")
        for vote in votes:
            if not isinstance(vote, dict):
                raise ValueError("Expected a vote object")
            token, choice = vote["token"], vote["choice"]
            if token not in allowed or token in ballots or choice not in ("A", "B", "tie"):
                raise ValueError("Unknown presentation, duplicate vote or invalid choice")
            ballots[token] = choice
    counts = dict(on_wins=0, off_wins=0, ties=0, failed=0, incomplete=0, order_flips=0)
    details = {}
    for key, case in cases.items():
        outcome, flipped = _pair_outcome(case, ballots)
        counts["order_flips"] += int(flipped)
        counts[outcome] += 1
        details[key] = {"outcome": outcome, "missing": case["missing"]}
    wins, losses = counts["on_wins"], counts["off_wins"]
    decisive = wins + losses
    p = None
    if decisive:
        tail = sum(math.comb(decisive, k) for k in range(min(wins, losses) + 1))
        p = min(1.0, (2 * tail) / (1 << decisive))
    return dict(total=len(cases), paired=decisive + counts["ties"], **counts,
                p_two_sided=p, cases=details, protocol=PROTOCOL)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("prepare")
    build.add_argument("source", type=Path)
    build.add_argument("directory", type=Path)
    build.add_argument("--seed", type=int, required=True)
    judge = commands.add_parser("score")
    judge.add_argument("directory", type=Path)
    judge.add_argument("ballots", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            report = prepare(args.source, args.directory, args.seed)
        else:
            report = score(args.directory, args.ballots)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Deterministic Concurrency & Race Condition Interleaving Scheduler
-----------------------------------------------------------------
Replaces non-deterministic sleep-based concurrency tests with exhaustive
or bounded permutation interleaving. Explores critical preemption points
to detect lost updates, dirty reads, double-actions, and broken invariants.
"""

import os
import sys
import time
from dataclasses import dataclass, field
from typing import Dict, List, Any, Callable, Tuple, Iterator, Literal, TypedDict

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass


@dataclass
class ConcurrentAction:
    """Represents a sequence of operations performed by an actor/thread."""
    actor_id: str
    steps: List[Tuple[str, Callable[[Any], Any]]]


@dataclass
class FailingSchedule:
    """Details of a schedule interleaving that triggered a race condition."""
    schedule: List[str]
    final_state: Dict[str, Any]
    violation_reason: str


ExplorationLevel = Literal["exhaustive", "bounded", "unexamined"]


class RaceScope(TypedDict):
    level: ExplorationLevel
    schedules_explored: int
    max_schedules: int
    truncated: bool


@dataclass
class RaceAuditResult:
    """Summary of deterministic race condition audit."""
    has_race_condition: bool
    invariant_name: str
    schedules_explored: int
    failing_schedules: List[FailingSchedule] = field(default_factory=list)
    duration_ms: float = 0.0
    max_schedules: int = 200
    truncated: bool = False

    @property
    def scope(self) -> RaceScope:
        level: ExplorationLevel = "unexamined" if not self.schedules_explored else "bounded" if self.truncated else "exhaustive"
        return RaceScope(level=level, schedules_explored=self.schedules_explored,
                         max_schedules=self.max_schedules, truncated=self.truncated)


class DeterministicRaceScheduler:
    """
    Exhaustive and Bounded Deterministic Interleaving Scheduler.
    Permutes thread/actor preemption points without static sleeps.
    """

    @classmethod
    def _generate_interleavings(
        cls, actions_remaining: List[List[Tuple[str, Callable[[Any], Any]]]]
    ) -> Iterator[List[Tuple[str, Callable[[Any], Any]]]]:
        """Yield FIFO interleavings in actor order, retaining only the active path."""
        positions = [0] * len(actions_remaining)
        total = sum(map(len, actions_remaining))
        path: List[Any] = []
        # Explicit DFS frames also allow long single-actor schedules.
        stack = [iter(range(len(positions)))]
        while stack:
            if len(path) == total:
                yield [actions_remaining[actor][step] for actor, step in path]
            actor = next(stack[-1], None) if len(path) < total else None
            if actor is None:
                stack.pop()
                if path:
                    previous, _ = path.pop()
                    positions[previous] -= 1
            elif positions[actor] < len(actions_remaining[actor]):
                path.append((actor, positions[actor]))
                positions[actor] += 1
                stack.append(iter(range(len(positions))))

    @classmethod
    def audit_concurrency(
        cls,
        action_factory: Callable[[List[str]], Tuple[Any, List[ConcurrentAction]]],
        invariant_check: Callable[[Any], bool],
        invariant_name: str = "Invariant Holds",
        max_schedules: int = 200,
    ) -> RaceAuditResult:
        """
        Audits concurrent actions across all deterministic step interleavings.
        Returns RaceAuditResult with detailed failing schedules if a race condition is found.
        """
        t0 = time.perf_counter()

        # Probe actions structure using dummy run
        if max_schedules < 1:
            raise ValueError("max_schedules must be positive")
        _, probe_actions = action_factory([])
        step_queues = [list(act.steps) for act in probe_actions]

        schedules = cls._generate_interleavings(step_queues) if any(step_queues) else iter(())
        failing: List[FailingSchedule] = []
        explored = 0
        truncated = False
        for sched_steps in schedules:
            if explored == max_schedules:
                truncated = True
                break
            explored += 1
            sched_labels = [s[0] for s in sched_steps]
            # Create fresh instance for this schedule
            service, actions = action_factory(sched_labels)

            # Map step labels to concrete lambdas for this fresh instance
            step_map = {label: fn for action in actions for label, fn in action.steps}
            if len(step_map) != len(sched_labels) or set(step_map) != set(sched_labels):
                raise ValueError("Step labels must be unique and consistent across factory calls")
            for label in sched_labels:
                step_map[label](service)

            # Assert invariant
            is_valid = False
            try:
                is_valid = bool(invariant_check(service))
            except Exception:
                is_valid = False

            if not is_valid:
                # Capture final state
                state_dict = ({k: v for k, v in vars(service).items() if not k.startswith("_")}
                              if hasattr(service, "__dict__") else {"value": str(service)})

                failing.append(FailingSchedule(
                    schedule=sched_labels,
                    final_state=state_dict,
                    violation_reason=f"Invariant violated: {invariant_name}",
                ))

        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        has_race = len(failing) > 0

        return RaceAuditResult(
            has_race_condition=has_race,
            invariant_name=invariant_name,
            schedules_explored=explored,
            truncated=truncated,
            max_schedules=max_schedules,
            failing_schedules=failing,
            duration_ms=duration_ms,
        )

# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from standard_agents.models.orchestrations.agents.agent_status import AgentStatus


@dataclass(frozen=True)
class CaseObservation:
    """What one run of one case did, before it is scored: the answer, how it ended, and what it
    cost. Retries and failed calls are counted here, never discarded (SPEC.md 4.16)."""

    answer: str
    status: AgentStatus
    elapsed: timedelta
    tokens: int
    tool_calls: Sequence[str]
    failed_calls: int


@dataclass(frozen=True)
class CaseRun:
    """One run of one case, scored."""

    case_name: str
    passed: bool
    observation: CaseObservation


@dataclass(frozen=True)
class EvaluationRun:
    """One pass over every development case."""

    cases: Sequence[CaseRun]

    @property
    def passed_count(self) -> int:
        return sum(1 for case_run in self.cases if case_run.passed)

    @property
    def elapsed(self) -> timedelta:
        return sum((case_run.observation.elapsed for case_run in self.cases), timedelta())

    @property
    def tokens(self) -> int:
        return sum(case_run.observation.tokens for case_run in self.cases)

    @property
    def tool_calls(self) -> int:
        return sum(len(case_run.observation.tool_calls) for case_run in self.cases)

    @property
    def failed_calls(self) -> int:
        return sum(case_run.observation.failed_calls for case_run in self.cases)


@dataclass(frozen=True)
class Evaluation:
    """A version evaluated on a set of cases, repeatedly, under identical conditions."""

    version: str
    identity: str
    runs: Sequence[EvaluationRun]

    @property
    def held_cases(self) -> list[str]:
        """The cases passed in every run."""
        return [name for name in self._case_names() if all(_passed(run, name) for run in self.runs)]

    @property
    def failed_cases(self) -> list[str]:
        """The cases failed in every run."""
        return [name for name in self._case_names() if not any(_passed(run, name) for run in self.runs)]

    def _case_names(self) -> list[str]:
        return list(dict.fromkeys(case_run.case_name for run in self.runs for case_run in run.cases))


def _passed(run: EvaluationRun, case_name: str) -> bool:
    return any(case_run.case_name == case_name and case_run.passed for case_run in run.cases)

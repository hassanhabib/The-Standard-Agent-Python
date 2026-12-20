# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from enum import Enum

from standard_agents.improvements.models.attempts import AttemptDecision, AttemptRecord
from standard_agents.improvements.models.cases import ImprovementCase
from standard_agents.improvements.models.evaluations import Evaluation
from standard_agents.improvements.models.versions import ImprovementVersion


@dataclass(frozen=True)
class ImprovementLimits:
    """The run's own limits (SPEC.md 4.16). Outside every version: no candidate can reach them.
    The defaults are the reference values."""

    repetitions: int = 2
    attempt_timeout: timedelta = timedelta(minutes=15)
    max_version: int = 4
    max_attempts: int = 6
    max_consecutive_without_acceptance: int = 3
    efficiency_threshold: float = 0.10


class ImprovementStopReason(Enum):
    MAX_VERSION_REACHED = "MaxVersionReached"
    MAX_ATTEMPTS_REACHED = "MaxAttemptsReached"
    CONSECUTIVE_WITHOUT_ACCEPTANCE = "ConsecutiveWithoutAcceptance"
    CANCELLED = "Cancelled"
    BLOCKED = "Blocked"


@dataclass(frozen=True)
class FinalComparison:
    """V1 and the last accepted version on the reserved cases, under identical conditions.
    Unconfirmed when the last version holds no more reserved cases than V1 or loses one V1 held;
    V1 is then the fallback."""

    first: Evaluation
    last: Evaluation
    regressions: Sequence[str]
    confirmed: bool
    fallback: str


@dataclass(frozen=True)
class ImprovementRun:
    """Everything one improvement run starts from."""

    first: ImprovementVersion
    development_cases: Sequence[ImprovementCase]
    reserved_cases: Sequence[ImprovementCase]
    limits: ImprovementLimits
    mutable_entries: Sequence[str]


@dataclass(frozen=True)
class ImprovementReport:
    """What an improvement run returns: every accepted version, the log, the final comparison, the
    time between accepted versions, and why it stopped. It deploys nothing."""

    versions: Sequence[ImprovementVersion]
    log: Sequence[AttemptRecord]
    baseline: Evaluation | None
    final_comparison: FinalComparison | None
    time_between_versions: Sequence[timedelta]
    stop_reason: ImprovementStopReason
    blocker: str | None = None

    @property
    def recommended(self) -> ImprovementVersion:
        """The version a host should run: the last accepted one, or V1 when unconfirmed."""
        if self.final_comparison is not None and self.final_comparison.confirmed:
            return self.versions[-1]

        return self.versions[0]


@dataclass(frozen=True)
class TrialRequest:
    """The recursive test: two improvers, the same parent, the same fresh failure, the same
    limits, in separate copies."""

    parent: ImprovementVersion
    first_improver: ImprovementVersion
    second_improver: ImprovementVersion
    cases: Sequence[ImprovementCase]
    limits: ImprovementLimits
    mutable_entries: Sequence[str]


@dataclass(frozen=True)
class TrialResult:
    """One improver's attempt in a trial: whether it found a verified fix, and its cost."""

    improver: str
    decision: AttemptDecision
    evidence: str
    elapsed: timedelta
    tokens: int

    @property
    def found_verified_fix(self) -> bool:
        return self.decision is AttemptDecision.ACCEPTED


@dataclass(frozen=True)
class TrialReport:
    """Whether the second improver is better at finding improvements than the first. Never part
    of the history."""

    first: TrialResult
    second: TrialResult

    @property
    def second_is_better(self) -> bool:
        first, second = self.first, self.second

        if second.found_verified_fix and not first.found_verified_fix:
            return True

        return (second.found_verified_fix and first.found_verified_fix
                and second.elapsed <= first.elapsed and second.tokens <= first.tokens
                and (second.elapsed < first.elapsed or second.tokens < first.tokens))

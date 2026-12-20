# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from standard_agents.improvements.models.evaluations import Evaluation
from standard_agents.improvements.models.proposals import Proposal
from standard_agents.improvements.models.versions import ImprovementVersion


class AttemptDecision(Enum):
    # The acceptance rule accepted the candidate: it is the next version.
    ACCEPTED = "Accepted"

    # The candidate was evaluated and the rule rejected it.
    REJECTED = "Rejected"

    # The proposal or its change was refused before evaluation.
    REFUSED = "Refused"

    # The attempt reached its time bound, or the improver could not be reached.
    INCONCLUSIVE = "Inconclusive"


class AcceptanceClause(Enum):
    QUALITY = "Quality"
    EFFICIENCY = "Efficiency"
    REQUIRED_TESTS_FAILED = "RequiredTestsFailed"
    REGRESSION = "Regression"
    INCONSISTENT = "Inconsistent"
    NO_GAIN = "NoGain"


@dataclass(frozen=True)
class AcceptanceVerdict:
    """What the acceptance rule decided, and the clause that decided it."""

    accepted: bool
    clause: AcceptanceClause
    evidence: str


@dataclass(frozen=True)
class Candidate:
    """A proposal and the version derived from it; or the proposal and why derivation refused it,
    so a refused attempt is still logged with what it proposed."""

    proposal: Proposal
    version: ImprovementVersion | None
    refusal: str | None = None


@dataclass(frozen=True)
class Assessment:
    """A candidate tested, evaluated and decided. No evaluation when a required test failed."""

    evaluation: Evaluation | None
    verdict: AcceptanceVerdict


@dataclass(frozen=True)
class AttemptRecord:
    """One row of the experiment log (SPEC.md 4.16): every attempt appends one."""

    number: int
    parent: str
    change: str
    prediction: str
    decision: AttemptDecision
    evidence: str
    evaluation: Evaluation | None
    accepted: str | None
    started_at: datetime
    elapsed: timedelta
    proposal_tokens: int

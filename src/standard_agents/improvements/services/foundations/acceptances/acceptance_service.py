# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from restfulsense import HttpRequestException
from xeption import Xeption

from standard_agents.brokers.loggings.logging_broker import LoggingBroker
from standard_agents.improvements.models.exceptions import (
    FailedAcceptanceDependencyException,
    FailedAcceptanceServiceException,
    InvalidAcceptanceException,
    AcceptanceDependencyException,
    AcceptanceServiceException,
    AcceptanceValidationException)
from standard_agents.improvements.models.attempts import AcceptanceClause, AcceptanceVerdict
from standard_agents.improvements.models.evaluations import Evaluation, EvaluationRun


class AcceptanceService:
    """The acceptance rule (SPEC.md 4.16), and nothing else decides. Deterministic: a third party
    given the same two evaluations reaches the same verdict. Like ReturnService, it wraps no
    broker: it reaches no resource, it only rules."""

    def __init__(self, *, logging_broker: LoggingBroker) -> None:
        self.logging_broker = logging_broker

    async def decide(
            self,
            parent: Evaluation,
            candidate: Evaluation,
            required_tests_passed: bool,
            efficiency_threshold: float) -> AcceptanceVerdict:

        async with _handling_exceptions(self.logging_broker):
            _validate_decision(parent, candidate, efficiency_threshold)

            return _decide(parent, candidate, required_tests_passed, efficiency_threshold)


def _decide(
        parent: Evaluation,
        candidate: Evaluation,
        required_tests_passed: bool,
        threshold: float) -> AcceptanceVerdict:

    if not required_tests_passed:
        return _rejected(AcceptanceClause.REQUIRED_TESTS_FAILED, "a required test failed")

    for index, run in enumerate(candidate.runs):
        lost = next((name for name in parent.held_cases if not _passed(run, name)), None)

        if lost is not None:
            return _rejected(
                AcceptanceClause.REGRESSION,
                f"'{lost}', which the parent passed in every run, failed in run {index + 1}")

    gained = [name for name in parent.failed_cases if all(_passed(run, name) for run in candidate.runs)]

    if gained:
        return AcceptanceVerdict(
            True, AcceptanceClause.QUALITY,
            f"{_quoted(gained)} failed in every parent run and passed in every candidate run")

    efficiencies = [saving for saving in (
        _efficiency(parent.runs[index], candidate.runs[index], threshold)
        for index in range(len(candidate.runs))) if saving is not None]

    if len(efficiencies) == len(candidate.runs):
        return AcceptanceVerdict(
            True, AcceptanceClause.EFFICIENCY,
            "; ".join(f"run {index + 1}: {saving}" for index, saving in enumerate(efficiencies)))

    partial = [name for name in parent.failed_cases if any(_passed(run, name) for run in candidate.runs)]

    if partial:
        return _rejected(
            AcceptanceClause.INCONSISTENT,
            f"{_quoted(partial)} passed in some candidate runs and not in others")

    if efficiencies:
        return _rejected(
            AcceptanceClause.INCONSISTENT,
            f"cheaper in {len(efficiencies)} of {len(candidate.runs)} runs, not in every run")

    return _rejected(AcceptanceClause.NO_GAIN, "no case gained and no run was cheaper by the threshold")


def _efficiency(parent: EvaluationRun, candidate: EvaluationRun, threshold: float) -> str | None:
    """Cheaper by the threshold in time or tokens, without passing fewer cases or costing more in
    the other measure. None when this run does not qualify."""
    if candidate.passed_count < parent.passed_count:
        return None

    parent_seconds = parent.elapsed.total_seconds()
    candidate_seconds = candidate.elapsed.total_seconds()

    faster = (parent_seconds > 0
              and candidate_seconds <= (1 - threshold) * parent_seconds
              and candidate.tokens <= parent.tokens)

    leaner = (parent.tokens > 0
              and candidate.tokens <= (1 - threshold) * parent.tokens
              and candidate_seconds <= parent_seconds)

    if faster:
        return f"time {_saving(parent_seconds, candidate_seconds)} lower"

    if leaner:
        return f"tokens {_saving(parent.tokens, candidate.tokens)} lower"

    return None


def _saving(parent: float, candidate: float) -> str:
    return f"{(parent - candidate) / parent:.0%}"


def _passed(run: EvaluationRun, case_name: str) -> bool:
    return any(case_run.case_name == case_name and case_run.passed for case_run in run.cases)


def _quoted(names: list[str]) -> str:
    return ", ".join(f"'{name}'" for name in names)


def _rejected(clause: AcceptanceClause, evidence: str) -> AcceptanceVerdict:
    return AcceptanceVerdict(False, clause, evidence)


def _validate_decision(parent: Evaluation | None, candidate: Evaluation | None, threshold: float) -> None:
    if parent is None or candidate is None:
        raise InvalidAcceptanceException(
            message="A decision needs the parent's evaluation and the candidate's.")

    if len(parent.runs) < 2 or len(parent.runs) != len(candidate.runs):
        raise InvalidAcceptanceException(
            message=f"The parent ran {len(parent.runs)} times and the candidate {len(candidate.runs)}: "
                    "both run at least twice, the same number of times.")

    case_sets = {tuple(sorted(case_run.case_name for case_run in run.cases))
                 for run in [*parent.runs, *candidate.runs]}

    if len(case_sets) != 1:
        raise InvalidAcceptanceException(
            message="The parent and the candidate were not run on the same cases.")

    if threshold <= 0 or threshold >= 1:
        raise InvalidAcceptanceException(
            message=f"The efficiency threshold is a fraction between 0 and 1; {threshold} was given.")


@asynccontextmanager
async def _handling_exceptions(logging_broker: LoggingBroker) -> AsyncIterator[None]:
    try:
        yield
    except InvalidAcceptanceException as invalid_exception:
        raise await _logged(logging_broker, AcceptanceValidationException(
            message="Acceptance validation error occurred, fix the error and try again.",
            inner_exception=invalid_exception))
    except (OSError, HttpRequestException) as exception:
        raise await _logged(logging_broker, AcceptanceDependencyException(
            message="Acceptance dependency error occurred, contact support.",
            inner_exception=FailedAcceptanceDependencyException(
                message="Failed acceptance dependency error occurred, contact support.",
                inner_exception=exception)))
    except (Xeption, asyncio.CancelledError, TimeoutError):
        raise
    except Exception as exception:
        raise await _logged(logging_broker, AcceptanceServiceException(
            message="Acceptance service error occurred, contact support.",
            inner_exception=FailedAcceptanceServiceException(
                message="Failed acceptance service error occurred, contact support.",
                inner_exception=exception)))


async def _logged(logging_broker: LoggingBroker, exception: Xeption) -> Xeption:
    await logging_broker.log_error(exception)

    return exception

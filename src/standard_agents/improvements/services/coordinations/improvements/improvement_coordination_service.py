# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from xeption import Xeption

from standard_agents.brokers.loggings.logging_broker import LoggingBroker
from standard_agents.improvements.models.exceptions import (
    AssessmentOrchestrationDependencyException,
    AssessmentOrchestrationDependencyValidationException,
    AssessmentOrchestrationServiceException,
    AssessmentOrchestrationValidationException,
    CandidateOrchestrationDependencyException,
    CandidateOrchestrationDependencyValidationException,
    CandidateOrchestrationServiceException,
    CandidateOrchestrationValidationException,
    HistoryOrchestrationDependencyException,
    HistoryOrchestrationDependencyValidationException,
    HistoryOrchestrationServiceException,
    HistoryOrchestrationValidationException,
    FailedImprovementCoordinationServiceException,
    InvalidImprovementCoordinationException,
    ImprovementCoordinationDependencyException,
    ImprovementCoordinationDependencyValidationException,
    ImprovementCoordinationServiceException,
    ImprovementCoordinationValidationException)
from dataclasses import dataclass, replace

from standard_agents.brokers.times.time_broker import TimeBroker
from standard_agents.improvements.models.attempts import AttemptDecision, AttemptRecord, Candidate
from standard_agents.improvements.models.cases import ImprovementCase
from standard_agents.improvements.models.evaluations import Evaluation
from standard_agents.improvements.models.improvements import (
    FinalComparison,
    ImprovementLimits,
    ImprovementReport,
    ImprovementRun,
    ImprovementStopReason,
    TrialReport,
    TrialRequest,
    TrialResult)
from standard_agents.improvements.models.proposals import CaseEvidence, ProposalRequest
from standard_agents.improvements.models.versions import MUTABLE_ENTRIES, ImprovementVersion
from standard_agents.improvements.services.orchestrations.assessments.assessment_orchestration_service import (
    AssessmentOrchestrationService)
from standard_agents.improvements.services.orchestrations.candidates.candidate_orchestration_service import (
    CandidateOrchestrationService)
from standard_agents.improvements.services.orchestrations.histories.history_orchestration_service import (
    HistoryOrchestrationService)


@dataclass(frozen=True)
class _AttemptOutcome:
    record: AttemptRecord
    candidate: ImprovementVersion | None
    evaluation: Evaluation | None


class ImprovementCoordinationService:
    """The improvement run (SPEC.md 4.16): a baseline, then attempts from the active version until
    a bound stops it, then V1 and the last accepted version on the reserved cases. Each accepted
    version is the next attempt's improver, so the way it improves is improved too. It deploys
    nothing: it returns versions and a report, and adopting one is the host's act."""

    def __init__(
            self,
            *,
            candidate_orchestration_service: CandidateOrchestrationService,
            assessment_orchestration_service: AssessmentOrchestrationService,
            history_orchestration_service: HistoryOrchestrationService,
            time_broker: TimeBroker,
            logging_broker: LoggingBroker) -> None:

        self.candidate_orchestration_service = candidate_orchestration_service
        self.assessment_orchestration_service = assessment_orchestration_service
        self.history_orchestration_service = history_orchestration_service
        self.time_broker = time_broker
        self.logging_broker = logging_broker

    async def improve(
            self,
            run: ImprovementRun,
            cancellation: asyncio.Event | None = None) -> ImprovementReport:

        async with _handling_exceptions(self.logging_broker):
            _validate_run(run)
            started_at = self.time_broker.get_current_date_time()

            first = await self.history_orchestration_service.activate_version(
                replace(run.first, name="V1", parent=None))

            try:
                baseline = await self.assessment_orchestration_service.evaluate_version(
                    first, list(run.development_cases), run.limits.repetitions, cancellation)
            except (AssessmentOrchestrationDependencyValidationException,
                    AssessmentOrchestrationDependencyException,
                    AssessmentOrchestrationServiceException) as exception:
                # No baseline, nothing to be better than: stop and say why.
                return ImprovementReport(
                    [first], [], None, None, [], ImprovementStopReason.BLOCKED,
                    blocker=f"The baseline could not be evaluated: {_innermost(exception)}")

            versions = [first]
            evaluations = [baseline]
            log: list[AttemptRecord] = []
            accepted_at = [started_at]
            consecutive_without_acceptance = 0

            while True:
                if len(versions) >= run.limits.max_version:
                    stop_reason = ImprovementStopReason.MAX_VERSION_REACHED
                    break

                if len(log) >= run.limits.max_attempts:
                    stop_reason = ImprovementStopReason.MAX_ATTEMPTS_REACHED
                    break

                if consecutive_without_acceptance >= run.limits.max_consecutive_without_acceptance:
                    stop_reason = ImprovementStopReason.CONSECUTIVE_WITHOUT_ACCEPTANCE
                    break

                if cancellation is not None and cancellation.is_set():
                    stop_reason = ImprovementStopReason.CANCELLED
                    break

                active = versions[-1]

                outcome = await self._attempt(
                    number=len(log) + 1,
                    parent=active,
                    parent_evaluation=evaluations[-1],
                    improver=active,
                    log=list(log),
                    candidate_name=f"V{len(versions) + 1}",
                    cases=list(run.development_cases),
                    limits=run.limits,
                    mutable_entries=list(run.mutable_entries),
                    cancellation=cancellation)

                log.append(await self.history_orchestration_service.record_attempt(outcome.record))

                if outcome.record.decision is AttemptDecision.ACCEPTED:
                    versions.append(
                        await self.history_orchestration_service.activate_version(outcome.candidate))

                    evaluations.append(outcome.evaluation)
                    accepted_at.append(self.time_broker.get_current_date_time())
                    consecutive_without_acceptance = 0
                else:
                    consecutive_without_acceptance += 1

            comparison = None

            if (stop_reason is not ImprovementStopReason.CANCELLED
                    and len(versions) >= 2 and run.reserved_cases):
                comparison = await self._compare(versions[0], versions[-1], run, cancellation)

            between = [later - earlier for earlier, later in zip(accepted_at, accepted_at[1:])]

            return ImprovementReport(versions, log, baseline, comparison, between, stop_reason)

    async def trial(
            self,
            request: TrialRequest,
            cancellation: asyncio.Event | None = None) -> TrialReport:

        async with _handling_exceptions(self.logging_broker):
            _validate_trial(request)

            parent_evaluation = await self.assessment_orchestration_service.evaluate_version(
                request.parent, list(request.cases), request.limits.repetitions, cancellation)

            # Each improver works on its own copy of the same parent, with the same evidence, the
            # same bound and the same tools. Nothing here is recorded or activated: a trial is
            # evidence about the improvers, never a step in the history.
            async def trial_one(improver: ImprovementVersion) -> TrialResult:
                outcome = await self._attempt(
                    number=1,
                    parent=request.parent,
                    parent_evaluation=parent_evaluation,
                    improver=improver,
                    log=[],
                    candidate_name=f"{request.parent.name}-trial-{improver.name}",
                    cases=list(request.cases),
                    limits=request.limits,
                    mutable_entries=list(request.mutable_entries),
                    cancellation=cancellation)

                evaluation_tokens = (0 if outcome.evaluation is None
                                     else sum(run.tokens for run in outcome.evaluation.runs))

                return TrialResult(
                    improver.name,
                    outcome.record.decision,
                    outcome.record.evidence,
                    outcome.record.elapsed,
                    outcome.record.proposal_tokens + evaluation_tokens)

            first = await trial_one(request.first_improver)
            second = await trial_one(request.second_improver)

            return TrialReport(first, second)

    async def _attempt(
            self,
            *,
            number: int,
            parent: ImprovementVersion,
            parent_evaluation: Evaluation,
            improver: ImprovementVersion,
            log: list[AttemptRecord],
            candidate_name: str,
            cases: list[ImprovementCase],
            limits: ImprovementLimits,
            mutable_entries: list[str],
            cancellation: asyncio.Event | None) -> _AttemptOutcome:
        """One attempt: propose, derive, test, evaluate, decide, under its time bound. Never raises
        for what an attempt can end in: a refusal, a rejection, an unreachable improver and a
        bound reached are all records."""

        started_at = self.time_broker.get_current_date_time()
        request = ProposalRequest(
            parent, improver, log, _evidence(parent_evaluation, cases), mutable_entries)

        held: list[Candidate] = []

        def ended(decision: AttemptDecision, evidence: str,
                  evaluation: Evaluation | None = None) -> _AttemptOutcome:
            candidate = held[0] if held else None
            accepted = decision is AttemptDecision.ACCEPTED

            return _AttemptOutcome(
                AttemptRecord(
                    number,
                    parent.name,
                    candidate.proposal.description if candidate else "(no proposal)",
                    candidate.proposal.prediction if candidate else "-",
                    decision,
                    evidence,
                    evaluation,
                    candidate_name if accepted else None,
                    started_at,
                    self.time_broker.get_current_date_time() - started_at,
                    candidate.proposal.tokens if candidate else 0),
                candidate.version if accepted and candidate else None,
                evaluation)

        async def attempt() -> _AttemptOutcome:
            candidate = await self.candidate_orchestration_service.propose_candidate(
                request, candidate_name, cancellation)

            held.append(candidate)

            if candidate.version is None:
                return ended(AttemptDecision.REFUSED, candidate.refusal or "derivation refused the change")

            assessment = await self.assessment_orchestration_service.assess_candidate(
                parent_evaluation, candidate.version, cases, limits.repetitions,
                limits.efficiency_threshold, cancellation)

            return ended(
                AttemptDecision.ACCEPTED if assessment.verdict.accepted else AttemptDecision.REJECTED,
                f"{assessment.verdict.clause.value}: {assessment.verdict.evidence}",
                assessment.evaluation)

        try:
            return await asyncio.wait_for(attempt(), timeout=limits.attempt_timeout.total_seconds())
        except (asyncio.TimeoutError, TimeoutError):
            minutes = limits.attempt_timeout.total_seconds() / 60

            return ended(
                AttemptDecision.INCONCLUSIVE,
                f"the attempt reached its bound of {minutes:g} minutes; the parent stays")
        except (CandidateOrchestrationDependencyValidationException,
                AssessmentOrchestrationDependencyValidationException) as exception:
            return ended(AttemptDecision.REFUSED, _innermost(exception))
        except (CandidateOrchestrationDependencyException,
                CandidateOrchestrationServiceException,
                AssessmentOrchestrationDependencyException,
                AssessmentOrchestrationServiceException) as exception:
            return ended(AttemptDecision.INCONCLUSIVE, f"the attempt could not finish: {_innermost(exception)}")

    async def _compare(
            self,
            first: ImprovementVersion,
            last: ImprovementVersion,
            run: ImprovementRun,
            cancellation: asyncio.Event | None) -> FinalComparison:

        first_on_reserved = await self.assessment_orchestration_service.evaluate_version(
            first, list(run.reserved_cases), run.limits.repetitions, cancellation)

        last_on_reserved = await self.assessment_orchestration_service.evaluate_version(
            last, list(run.reserved_cases), run.limits.repetitions, cancellation)

        regressions = [name for name in first_on_reserved.held_cases
                       if name not in last_on_reserved.held_cases]

        confirmed = not regressions and len(last_on_reserved.held_cases) > len(first_on_reserved.held_cases)

        return FinalComparison(
            first_on_reserved, last_on_reserved, regressions, confirmed,
            last.name if confirmed else first.name)


def _evidence(parent_evaluation: Evaluation, cases: list[ImprovementCase]) -> list[CaseEvidence]:
    """What the improver sees: every development case the parent did not hold, from the first run
    it failed in. Built only from the development cases, so a reserved case cannot reach it."""
    evidence = []

    for improvement_case in cases:
        failure = next(
            (case_run for run in parent_evaluation.runs for case_run in run.cases
             if case_run.case_name == improvement_case.name and not case_run.passed),
            None)

        if failure is None:
            continue

        evidence.append(CaseEvidence(
            improvement_case.name,
            improvement_case.prompt,
            failure.observation.answer,
            failure.observation.status,
            list(failure.observation.tool_calls),
            failure.observation.failed_calls,
            list(improvement_case.answer_must_contain or []),
            list(improvement_case.answer_must_not_contain or []),
            None if improvement_case.expected_tools is None else list(improvement_case.expected_tools)))

    return evidence


def _innermost(exception: BaseException) -> str:
    innermost = exception

    while getattr(innermost, "inner_exception", None) is not None:
        innermost = innermost.inner_exception

    return str(innermost)


def _validate_run(run: ImprovementRun | None) -> None:
    if run is None or run.first is None:
        raise InvalidImprovementCoordinationException(message="An improvement run starts from a version.")

    if not run.development_cases:
        raise InvalidImprovementCoordinationException(
            message="An improvement run needs development cases: without them nothing can be decided.")

    reserved = {improvement_case.name for improvement_case in run.reserved_cases or []}
    overlap = next((improvement_case.name for improvement_case in run.development_cases
                    if improvement_case.name in reserved), None)

    if overlap is not None:
        raise InvalidImprovementCoordinationException(
            message=f"The case '{overlap}' is both a development case and a reserved one; "
                    "a reserved case is never shown to the improver.")

    _validate_limits(run.limits)
    _validate_mutable_entries(run.mutable_entries)


def _validate_trial(request: TrialRequest | None) -> None:
    if (request is None or request.parent is None
            or request.first_improver is None or request.second_improver is None):
        raise InvalidImprovementCoordinationException(message="A trial needs a parent and two improvers.")

    if not request.cases:
        raise InvalidImprovementCoordinationException(message="A trial needs the cases its failure comes from.")

    _validate_limits(request.limits)
    _validate_mutable_entries(request.mutable_entries)


def _validate_limits(limits: ImprovementLimits | None) -> None:
    if limits is None:
        raise InvalidImprovementCoordinationException(message="The run's limits are required.")

    rules = [
        (limits.repetitions >= 2, f"every version runs at least twice; {limits.repetitions} was given"),
        (limits.attempt_timeout.total_seconds() > 0, "an attempt needs a time bound"),
        (limits.max_version >= 2, f"the maximum version is at least V2; V{limits.max_version} was given"),
        (limits.max_attempts >= 1, "a run makes at least one attempt"),
        (limits.max_consecutive_without_acceptance >= 1, "the consecutive bound is at least one attempt"),
        (0 < limits.efficiency_threshold < 1,
         f"the efficiency threshold is a fraction between 0 and 1; {limits.efficiency_threshold} was given")
    ]

    for holds, problem in rules:
        if not holds:
            raise InvalidImprovementCoordinationException(message=f"Invalid limits: {problem}.")


def _validate_mutable_entries(mutable_entries: list[str] | tuple[str, ...]) -> None:
    widened = next((entry for entry in mutable_entries or [] if entry not in MUTABLE_ENTRIES), None)

    if widened is not None:
        raise InvalidImprovementCoordinationException(
            message=f"The '{widened}' entry cannot be opened to change: only "
                    f"{', '.join(MUTABLE_ENTRIES)} can be.")


@asynccontextmanager
async def _handling_exceptions(logging_broker: LoggingBroker) -> AsyncIterator[None]:
    try:
        yield
    except InvalidImprovementCoordinationException as invalid_exception:
        raise await _logged(logging_broker, ImprovementCoordinationValidationException(
            message="Improvement coordination validation error occurred, fix the error and try again.",
            inner_exception=invalid_exception))
    except (CandidateOrchestrationValidationException, CandidateOrchestrationDependencyValidationException, AssessmentOrchestrationValidationException, AssessmentOrchestrationDependencyValidationException, HistoryOrchestrationValidationException, HistoryOrchestrationDependencyValidationException) as exception:
        raise await _logged(logging_broker, ImprovementCoordinationDependencyValidationException(
            message="Improvement coordination dependency validation error occurred, fix the error and try again.",
            inner_exception=exception.inner_exception or exception))
    except (CandidateOrchestrationDependencyException, CandidateOrchestrationServiceException, AssessmentOrchestrationDependencyException, AssessmentOrchestrationServiceException, HistoryOrchestrationDependencyException, HistoryOrchestrationServiceException) as exception:
        raise await _logged(logging_broker, ImprovementCoordinationDependencyException(
            message="Improvement coordination dependency error occurred, contact support.",
            inner_exception=exception.inner_exception or exception))
    except (Xeption, asyncio.CancelledError, TimeoutError):
        raise
    except Exception as exception:
        raise await _logged(logging_broker, ImprovementCoordinationServiceException(
            message="Improvement coordination service error occurred, contact support.",
            inner_exception=FailedImprovementCoordinationServiceException(
                message="Failed improvement coordination service error occurred, contact support.",
                inner_exception=exception)))


async def _logged(logging_broker: LoggingBroker, exception: Xeption) -> Xeption:
    await logging_broker.log_error(exception)

    return exception

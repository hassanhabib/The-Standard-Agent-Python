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
    AcceptanceDependencyException,
    AcceptanceServiceException,
    AcceptanceValidationException,
    EvaluationDependencyException,
    EvaluationServiceException,
    EvaluationValidationException,
    RequiredTestDependencyException,
    RequiredTestServiceException,
    RequiredTestValidationException,
    FailedAssessmentOrchestrationServiceException,
    InvalidAssessmentOrchestrationException,
    AssessmentOrchestrationDependencyException,
    AssessmentOrchestrationDependencyValidationException,
    AssessmentOrchestrationServiceException,
    AssessmentOrchestrationValidationException)
from standard_agents.improvements.models.attempts import AcceptanceClause, AcceptanceVerdict, Assessment
from standard_agents.improvements.models.cases import ImprovementCase
from standard_agents.improvements.models.evaluations import Evaluation
from standard_agents.improvements.models.versions import ImprovementVersion
from standard_agents.improvements.services.foundations.acceptances.acceptance_service import AcceptanceService
from standard_agents.improvements.services.foundations.evaluations.evaluation_service import EvaluationService
from standard_agents.improvements.services.foundations.required_tests.required_test_service import RequiredTestService


class AssessmentOrchestrationService:
    """Test, evaluate, decide (SPEC.md 4.16 steps 3 to 5). The parent's evaluation is the one it
    was accepted on, never a new one, so a parent is not re-measured to make a candidate look
    better."""

    def __init__(
            self,
            *,
            required_test_service: RequiredTestService,
            evaluation_service: EvaluationService,
            acceptance_service: AcceptanceService,
            logging_broker: LoggingBroker) -> None:

        self.required_test_service = required_test_service
        self.evaluation_service = evaluation_service
        self.acceptance_service = acceptance_service
        self.logging_broker = logging_broker

    async def evaluate_version(
            self,
            version: ImprovementVersion,
            cases: list[ImprovementCase],
            repetitions: int,
            cancellation: asyncio.Event | None = None) -> Evaluation:

        async with _handling_exceptions(self.logging_broker):
            return await self.evaluation_service.evaluate_version(version, cases, repetitions, cancellation)

    async def assess_candidate(
            self,
            parent: Evaluation,
            candidate: ImprovementVersion,
            cases: list[ImprovementCase],
            repetitions: int,
            efficiency_threshold: float,
            cancellation: asyncio.Event | None = None) -> Assessment:

        async with _handling_exceptions(self.logging_broker):
            if parent is None:
                raise InvalidAssessmentOrchestrationException(
                    message="A candidate is assessed against its parent's evaluation.")

            if not await self.required_test_service.run_required_tests(candidate, cancellation):
                return Assessment(None, AcceptanceVerdict(
                    False, AcceptanceClause.REQUIRED_TESTS_FAILED, "a required test failed"))

            evaluation = await self.evaluation_service.evaluate_version(
                candidate, cases, repetitions, cancellation)

            verdict = await self.acceptance_service.decide(parent, evaluation, True, efficiency_threshold)

            return Assessment(evaluation, verdict)


@asynccontextmanager
async def _handling_exceptions(logging_broker: LoggingBroker) -> AsyncIterator[None]:
    try:
        yield
    except InvalidAssessmentOrchestrationException as invalid_exception:
        raise await _logged(logging_broker, AssessmentOrchestrationValidationException(
            message="Assessment orchestration validation error occurred, fix the error and try again.",
            inner_exception=invalid_exception))
    except (RequiredTestValidationException, EvaluationValidationException, AcceptanceValidationException) as exception:
        raise await _logged(logging_broker, AssessmentOrchestrationDependencyValidationException(
            message="Assessment orchestration dependency validation error occurred, fix the error and try again.",
            inner_exception=exception.inner_exception or exception))
    except (RequiredTestDependencyException, RequiredTestServiceException, EvaluationDependencyException, EvaluationServiceException, AcceptanceDependencyException, AcceptanceServiceException) as exception:
        raise await _logged(logging_broker, AssessmentOrchestrationDependencyException(
            message="Assessment orchestration dependency error occurred, contact support.",
            inner_exception=exception.inner_exception or exception))
    except (Xeption, asyncio.CancelledError, TimeoutError):
        raise
    except Exception as exception:
        raise await _logged(logging_broker, AssessmentOrchestrationServiceException(
            message="Assessment orchestration service error occurred, contact support.",
            inner_exception=FailedAssessmentOrchestrationServiceException(
                message="Failed assessment orchestration service error occurred, contact support.",
                inner_exception=exception)))


async def _logged(logging_broker: LoggingBroker, exception: Xeption) -> Xeption:
    await logging_broker.log_error(exception)

    return exception

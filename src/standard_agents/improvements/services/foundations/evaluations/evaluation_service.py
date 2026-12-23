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
    FailedEvaluationDependencyException,
    FailedEvaluationServiceException,
    InvalidEvaluationException,
    EvaluationDependencyException,
    EvaluationServiceException,
    EvaluationValidationException)
from standard_agents.improvements.brokers.evaluations.evaluation_broker import EvaluationBroker
from standard_agents.improvements.models.cases import ImprovementCase
from standard_agents.improvements.models.evaluations import CaseObservation, CaseRun, Evaluation, EvaluationRun
from standard_agents.improvements.models.versions import ImprovementVersion
from standard_agents.models.clients.agents.exceptions import (
    InvalidAgentCompositionException,
    InvalidAgentConfigurationException)
from standard_agents.models.orchestrations.agents.agent_status import AgentStatus


class EvaluationService:
    """A version, run on every case, repetitions times, under identical conditions, and scored the
    same way every time (SPEC.md 4.16). The broker says what a run did; this decides whether it
    passed, so the scoring is one rule no evaluator can bend."""

    def __init__(self, *, evaluation_broker: EvaluationBroker, logging_broker: LoggingBroker) -> None:
        self.evaluation_broker = evaluation_broker
        self.logging_broker = logging_broker

    async def evaluate_version(
            self,
            version: ImprovementVersion,
            cases: list[ImprovementCase],
            repetitions: int,
            cancellation: asyncio.Event | None = None) -> Evaluation:

        async with _handling_exceptions(self.logging_broker):
            _validate_evaluation(version, cases, repetitions)
            runs = []

            for _ in range(repetitions):
                case_runs = []

                for improvement_case in cases:
                    if cancellation is not None and cancellation.is_set():
                        raise asyncio.CancelledError()

                    observation = await self.evaluation_broker.run_case(
                        version, improvement_case, cancellation)

                    _validate_observation(improvement_case, observation)
                    case_runs.append(CaseRun(
                        improvement_case.name, _passed(improvement_case, observation), observation))

                runs.append(EvaluationRun(case_runs))

            return Evaluation(version.name, version.identity, runs)


def _passed(improvement_case: ImprovementCase, observation: CaseObservation) -> bool:
    """A case passes when the run answered and every expectation it carries holds."""
    if observation.status is not AgentStatus.RESPONDED:
        return False

    carries_everything = all(
        text in observation.answer for text in improvement_case.answer_must_contain or [])

    carries_nothing_forbidden = not any(
        text in observation.answer for text in improvement_case.answer_must_not_contain or [])

    ran_the_expected_tools = (improvement_case.expected_tools is None
                              or set(observation.tool_calls) == set(improvement_case.expected_tools))

    return carries_everything and carries_nothing_forbidden and ran_the_expected_tools


def _validate_evaluation(
        version: ImprovementVersion | None,
        cases: list[ImprovementCase] | None,
        repetitions: int) -> None:

    if version is None:
        raise InvalidEvaluationException(message="The version to evaluate is required.")

    if not cases:
        raise InvalidEvaluationException(message="An evaluation needs at least one case.")

    if repetitions < 2:
        raise InvalidEvaluationException(
            message=f"An evaluation runs every case at least twice; {repetitions} was asked.")

    seen = set()

    for improvement_case in cases:
        if (improvement_case is None
                or not improvement_case.name or improvement_case.name.isspace()
                or not improvement_case.prompt or improvement_case.prompt.isspace()):
            raise InvalidEvaluationException(message="Every case needs a name and a prompt.")

        if improvement_case.name in seen:
            raise InvalidEvaluationException(message=f"The case '{improvement_case.name}' appears twice.")

        seen.add(improvement_case.name)


def _validate_observation(improvement_case: ImprovementCase, observation: CaseObservation | None) -> None:
    if observation is None or observation.answer is None or observation.tool_calls is None:
        raise InvalidEvaluationException(
            message=f"The evaluator returned nothing for the case '{improvement_case.name}'.")


@asynccontextmanager
async def _handling_exceptions(logging_broker: LoggingBroker) -> AsyncIterator[None]:
    try:
        yield
    except InvalidEvaluationException as invalid_exception:
        raise await _logged(logging_broker, EvaluationValidationException(
            message="Evaluation validation error occurred, fix the error and try again.",
            inner_exception=invalid_exception))
    except (InvalidAgentConfigurationException, InvalidAgentCompositionException) as composition_exception:
        # The version does not compose: a candidate that cannot be built is refused, with the
        # entry the document names (SPEC.md 4.16, 4.8).
        raise await _logged(logging_broker, EvaluationValidationException(
            message="Evaluation validation error occurred, fix the error and try again.",
            inner_exception=InvalidEvaluationException(
                message=f"The version does not compose: {composition_exception}",
                inner_exception=composition_exception)))
    except (OSError, HttpRequestException) as exception:
        raise await _logged(logging_broker, EvaluationDependencyException(
            message="Evaluation dependency error occurred, contact support.",
            inner_exception=FailedEvaluationDependencyException(
                message="Failed evaluation dependency error occurred, contact support.",
                inner_exception=exception)))
    except (Xeption, asyncio.CancelledError, TimeoutError):
        raise
    except Exception as exception:
        raise await _logged(logging_broker, EvaluationServiceException(
            message="Evaluation service error occurred, contact support.",
            inner_exception=FailedEvaluationServiceException(
                message="Failed evaluation service error occurred, contact support.",
                inner_exception=exception)))


async def _logged(logging_broker: LoggingBroker, exception: Xeption) -> Xeption:
    await logging_broker.log_error(exception)

    return exception

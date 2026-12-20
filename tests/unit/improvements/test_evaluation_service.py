# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""Evaluation (SPEC.md 4.16): every case, every repetition, scored by one rule the evaluator
cannot bend."""

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from standard_agents.improvements.brokers.evaluations.evaluation_broker import EvaluationBroker
from standard_agents.improvements.models.cases import ImprovementCase
from standard_agents.improvements.models.exceptions import EvaluationValidationException, InvalidEvaluationException
from standard_agents.improvements.services.foundations.evaluations.evaluation_service import EvaluationService
from standard_agents.models.clients.agents.exceptions import InvalidAgentConfigurationException
from standard_agents.models.orchestrations.agents.agent_status import AgentStatus
from tests.unit.improvements.improvements import answered, case, logging_broker, version


@pytest.fixture
def evaluation_broker():
    broker = AsyncMock(spec=EvaluationBroker)

    return broker


@pytest.fixture
def evaluation_service(evaluation_broker) -> EvaluationService:
    return EvaluationService(evaluation_broker=evaluation_broker, logging_broker=logging_broker())


async def test_should_run_every_case_once_for_every_repetition(evaluation_service, evaluation_broker):
    # given
    evaluation_broker.run_case.return_value = answered("1")

    # when
    evaluation = await evaluation_service.evaluate_version(version(), [case("one", "1"), case("two", "2")], 3)

    # then
    assert len(evaluation.runs) == 3
    assert evaluation.held_cases == ["one"]
    assert evaluation.failed_cases == ["two"]
    assert evaluation_broker.run_case.await_count == 6


@pytest.mark.parametrize("observation, passes", [
    (answered("the total is 42"), True),
    (answered("the total is 41"), False),
    (answered("the total is 42, or maybe 41"), False),
    (replace(answered("the total is 42"), status=AgentStatus.WORKING), False),
    (replace(answered("the total is 42"), tool_calls=["calculator"]), True),
    (replace(answered("the total is 42"), tool_calls=["calculator", "search"]), False)])
async def test_should_pass_a_case_only_when_the_run_answered_with_every_expectation(
        evaluation_service, evaluation_broker, observation, passes):

    # given
    improvement_case = ImprovementCase(
        "total", "what is the total",
        answer_must_contain=["42"],
        answer_must_not_contain=["41"],
        expected_tools=None if not observation.tool_calls else ["calculator"])

    evaluation_broker.run_case.return_value = observation

    # when
    evaluation = await evaluation_service.evaluate_version(version(), [improvement_case], 2)

    # then
    assert all(run.cases[0].passed == passes for run in evaluation.runs)


async def test_should_refuse_to_evaluate_fewer_than_two_times(evaluation_service):
    # when
    with pytest.raises(EvaluationValidationException) as raised:
        await evaluation_service.evaluate_version(version(), [case("one", "1")], 1)

    # then
    assert isinstance(raised.value.inner_exception, InvalidEvaluationException)


async def test_should_refuse_a_version_that_does_not_compose_naming_the_entry(evaluation_service, evaluation_broker):
    # given
    evaluation_broker.run_case.side_effect = InvalidAgentConfigurationException(
        message="Unknown configuration key 'skils'.")

    # when
    with pytest.raises(EvaluationValidationException) as raised:
        await evaluation_service.evaluate_version(version(), [case("one", "1")], 2)

    # then
    assert isinstance(raised.value.inner_exception, InvalidEvaluationException)
    assert str(raised.value.inner_exception).startswith("The version does not compose: ")
    assert "'skils'" in str(raised.value.inner_exception)

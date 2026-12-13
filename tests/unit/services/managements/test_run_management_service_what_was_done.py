# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""A fault after a change ends as a stop that says what was done (SPEC.md 4.10, v1.22)."""

import dataclasses
from unittest.mock import call

import pytest

from standard_agents.models.clients.agents.agent_failure import AgentFailure
from standard_agents.models.clients.agents.agent_failure_category import AgentFailureCategory
from standard_agents.models.clients.agents.agent_failure_codes import AgentFailureCodes
from standard_agents.models.clients.agents.prompt_request import PromptRequest
from standard_agents.models.coordinations.agents.exceptions import (
    AgentCoordinationDependencyException)
from standard_agents.models.loggings.agent_run import AgentRun
from standard_agents.models.loggings.performed_effect import PerformedEffect
from standard_agents.models.orchestrations.agents.agent_context import AgentContext
from standard_agents.models.orchestrations.agents.agent_status import AgentStatus
from standard_agents.models.orchestrations.agents.exceptions import (
    AgentOrchestrationDependencyException)
from standard_agents.models.orchestrations.effects.risk_level import RiskLevel
from xeption import Xeption


def _brain_went_away() -> AgentOrchestrationDependencyException:
    return AgentOrchestrationDependencyException(
        message="Agent orchestration dependency error occurred, contact support.",
        inner_exception=Xeption(message="The brain answered 503 Service Unavailable."))


async def _wrote(context: AgentContext) -> AgentContext:
    """Direction performed a write, and the record says so."""
    run = AgentRun.current()

    assert run is not None

    run.record_performed(PerformedEffect(
        "write_file", "index.html <html/>", "written",
        scope="index.html", risk_level=RiskLevel.SENSITIVE))

    return dataclasses.replace(context, status=AgentStatus.WORKING, result="written")


async def test_should_end_as_a_stop_saying_what_was_done_on_run_if_a_dependency_error_occurs_after_a_change(
        run_management_service,
        data_coordination_service,
        decision_coordination_service,
        direction_coordination_service,
        logging_broker,
        create_random_string,
        same_exception_as):

    # given
    random_prompt = create_random_string()
    thoughts = 0

    expected_result = (
        "The brain answered 503 Service Unavailable. What was done: write_file index.html.")

    expected_failure = AgentFailure(
        AgentFailureCategory.DEPENDENCY, AgentFailureCodes.DEPENDENCY_FAILED, expected_result)

    expected_logged_exception = AgentCoordinationDependencyException(
        message="Agent coordination dependency error occurred, contact support.",
        inner_exception=_brain_went_away().inner_exception)

    async def recall(context):
        return context

    async def think(context):
        nonlocal thoughts
        thoughts += 1

        if thoughts == 1:
            return dataclasses.replace(context, status=AgentStatus.WORKING)

        raise _brain_went_away()

    data_coordination_service.retrieve_remote_tools.return_value = []
    data_coordination_service.recall.side_effect = recall
    decision_coordination_service.think.side_effect = think
    direction_coordination_service.act.side_effect = _wrote

    # when
    actual_outcome = await run_management_service.run(PromptRequest(prompt=random_prompt))

    # then
    assert actual_outcome.status is AgentStatus.FAILED
    assert actual_outcome.result == expected_result
    assert actual_outcome.failure == expected_failure
    assert call.log_error(same_exception_as(expected_logged_exception)) in logging_broker.mock_calls


async def test_should_still_throw_on_run_if_a_dependency_error_occurs_before_any_change(
        run_management_service,
        data_coordination_service,
        decision_coordination_service,
        direction_coordination_service,
        create_random_string):

    # given
    async def recall(context):
        return context

    data_coordination_service.retrieve_remote_tools.return_value = []
    data_coordination_service.recall.side_effect = recall
    decision_coordination_service.think.side_effect = _brain_went_away()

    # when / then
    with pytest.raises(AgentCoordinationDependencyException):
        await run_management_service.run(PromptRequest(prompt=create_random_string()))

    direction_coordination_service.act.assert_not_called()

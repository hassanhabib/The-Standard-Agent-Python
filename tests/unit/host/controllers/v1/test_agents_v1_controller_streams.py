# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

import asyncio
from http import HTTPStatus
from unittest.mock import ANY, call

from restfulsense.exceptions import HttpRequestException
from standard_agents.host.models.v1.agent_run_request_v1 import AgentRunRequestV1
from standard_agents.models.clients.agents.agent_signal import AgentSignal
from standard_agents.models.clients.agents.agent_signal_kind import AgentSignalKind
from standard_agents.models.clients.agents.agent_stream_event import AgentStreamEvent
from standard_agents.models.clients.agents.agent_stream_event_type import AgentStreamEventType
from standard_agents.models.coordinations.agents.exceptions import (
    AgentCoordinationDependencyException)
from standard_agents.models.foundations.brains.exceptions import (
    BrainDependencyException,
    FailedBrainDependencyException)
from standard_agents.models.orchestrations.agents.exceptions import (
    AgentOrchestrationServiceException,
    FailedAgentOrchestrationServiceException)


async def _two_line_response():
    yield AgentStreamEvent(AgentStreamEventType.THINKING, "considering")
    yield AgentStreamEvent(AgentStreamEventType.RESPONSE, "line one\nline two")


async def _signalled_start():
    yield AgentStreamEvent(
        AgentStreamEventType.STATUS,
        "tool started: calculator",
        signal=AgentSignal(AgentSignalKind.TOOL_STARTED, ("calculator",), call_id="call_7"))


async def _read(body) -> str:
    return "".join([frame async for frame in body])


async def test_should_post_stream_as_server_sent_events(
        agent,
        agents_v1_controller,
        full_request,
        expected_prompt_request):

    # given: the full request, streamed
    agent.process_prompt_stream.return_value = _two_line_response()

    # when
    actual_result = await agents_v1_controller.post_stream(full_request)
    streamed = await _read(actual_result.body)

    # then: the whole wire reached the contract; each event is one SSE frame, every content line
    # its own data line (F-11 holds on this door too)
    assert actual_result.status_code == HTTPStatus.OK
    assert actual_result.content_type == "text/event-stream"

    assert agent.mock_calls == [
        call.process_prompt_stream(expected_prompt_request, cancellation=ANY)]

    assert streamed == (
        "event: Thinking\ndata: considering\n\n"
        "event: Response\ndata: line one\ndata: line two\n\n")


# Signals cross HTTP too (SPEC.md 4.14.2): every door that yields events carries them. The signal
# rides its Status frame as a field of its own, which a client that reads only the event name and
# data ignores, as the SSE specification requires of an unknown field.
async def test_should_carry_a_signal_on_its_status_frame_on_post_stream(
        agent,
        agents_v1_controller,
        full_request):

    # given
    agent.process_prompt_stream.return_value = _signalled_start()

    # when
    actual_result = await agents_v1_controller.post_stream(full_request)
    streamed = await _read(actual_result.body)

    # then
    assert streamed == (
        "event: Status\ndata: tool started: calculator\n"
        'signal: {"kind":"ToolStarted","subjects":["calculator"],'
        '"callId":"call_7","reason":null}\n\n')


async def test_should_return_bad_request_on_post_stream_if_prompt_is_empty(
        agent,
        agents_v1_controller):

    # given
    request = AgentRunRequestV1(prompt="", session_id="trip-3")

    # when
    actual_result = await agents_v1_controller.post_stream(request)
    streamed = await _read(actual_result.body)

    # then
    assert actual_result.status_code == HTTPStatus.BAD_REQUEST
    assert streamed == ""
    assert agent.mock_calls == []

async def _fault_after(stream_event: AgentStreamEvent, fault: Exception):
    yield stream_event

    raise fault


def _brain_answered_with_error_fault() -> Exception:
    """The brain answered 502 after the stream had begun, under the categorized wrappers."""
    return AgentCoordinationDependencyException(
        message="Agent coordination dependency error occurred, contact support.",
        inner_exception=BrainDependencyException(
            message="Brain dependency error occurred, contact support.",
            inner_exception=FailedBrainDependencyException(
                message="The brain answered 502 Bad Gateway. It is running but failed this request: try again, or check the provider.",
                inner_exception=HttpRequestException(message="Bad Gateway", status_code=502))))


# A stream that has begun has sent its success line, so a fault can only change how it ends
# (SPEC.md 4.14.3): with one Error frame carrying the failure, never with the connection cut.
async def test_should_end_the_stream_with_an_error_event_if_the_run_faults_on_post_stream(
        agent,
        agents_v1_controller,
        full_request):

    # given
    agent.process_prompt_stream.return_value = _fault_after(
        AgentStreamEvent(AgentStreamEventType.THINKING, "considering"),
        _brain_answered_with_error_fault())

    # when
    actual_result = await agents_v1_controller.post_stream(full_request)
    streamed = await _read(actual_result.body)

    # then
    assert streamed == (
        "event: Thinking\ndata: considering\n\n"
        "event: Error\ndata: The brain answered 502 Bad Gateway. It is running but failed this request: try again, or check the provider.\n"
        'failure: {"category":"Dependency","code":"dependency_failed",'
        '"message":"The brain answered 502 Bad Gateway. It is running but failed this request: try again, or check the provider."}\n\n')


async def test_should_end_the_stream_with_a_run_failed_event_if_the_run_faults_in_its_own_service_on_post_stream(
        agent,
        agents_v1_controller,
        full_request):

    # given
    service_fault = AgentOrchestrationServiceException(
        message="Agent orchestration service error occurred, contact support.",
        inner_exception=FailedAgentOrchestrationServiceException(
            message="Failed agent orchestration service error occurred, contact support.",
            inner_exception=RuntimeError("a native detail")))

    agent.process_prompt_stream.return_value = _fault_after(
        AgentStreamEvent(AgentStreamEventType.THINKING, "considering"),
        service_fault)

    # when
    actual_result = await agents_v1_controller.post_stream(full_request)
    streamed = await _read(actual_result.body)

    # then: the deepest sentence of the agent's own, never the native text
    assert streamed.endswith(
        "event: Error\ndata: Failed agent orchestration service error occurred, contact support.\n"
        'failure: {"category":"Service","code":"run_failed",'
        '"message":"Failed agent orchestration service error occurred, contact support."}\n\n')

    assert "a native detail" not in streamed


# A caller who left is not written to: there is no one to read the error (SPEC.md 4.14.3).
async def test_should_not_write_an_error_event_if_the_caller_left_on_post_stream(
        agent,
        agents_v1_controller,
        full_request):

    # given
    caller_left = asyncio.Event()

    async def leaves_after_first_event():
        yield AgentStreamEvent(AgentStreamEventType.THINKING, "considering")
        caller_left.set()

        raise _brain_answered_with_error_fault()

    agent.process_prompt_stream.return_value = leaves_after_first_event()

    # when
    actual_result = await agents_v1_controller.post_stream(full_request, cancellation=caller_left)
    streamed = await _read(actual_result.body)

    # then
    assert streamed == "event: Thinking\ndata: considering\n\n"

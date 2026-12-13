# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from unittest.mock import ANY, call

from standard_agents.models.clients.agents.agent_failure import AgentFailure
from standard_agents.models.clients.agents.agent_failure_category import AgentFailureCategory
from standard_agents.models.clients.agents.agent_failure_codes import AgentFailureCodes
from standard_agents.models.clients.agents.agent_stream_event import AgentStreamEvent
from standard_agents.models.clients.agents.agent_stream_event_type import AgentStreamEventType


async def _two_line_response():
    yield AgentStreamEvent(AgentStreamEventType.THINKING, "considering")
    yield AgentStreamEvent(AgentStreamEventType.RESPONSE, "line one\nline two")


async def test_should_stream_server_sent_events_through_http(
        agent,
        serve_host,
        full_request_document,
        expected_prompt_request):

    # given: the V1 request on the streamed door
    agent.process_prompt_stream.return_value = _two_line_response()

    async with serve_host() as client:
        # when
        response = await client.post_json("api/V1/agents/streams", full_request_document)

    # then: the SSE content type on the wire, one frame per event, one data line per content
    # line (F-11), and the whole request reached the contract
    assert response.status == 200
    assert response.media_type == "text/event-stream"

    assert response.text == (
        "event: Thinking\ndata: considering\n\n"
        "event: Response\ndata: line one\ndata: line two\n\n")

    assert agent.process_prompt_stream.call_args_list == [
        call(expected_prompt_request, cancellation=ANY)]


async def test_should_refuse_an_empty_prompt_on_the_streamed_door_through_http(
        agent,
        serve_host,
        v1_document):

    async with serve_host() as client:
        # when
        response = await client.post_json("api/V1/agents/streams", v1_document(prompt=""))

    # then
    assert response.status == 400
    agent.process_prompt_stream.assert_not_called()


async def _stopped_on_a_fault():
    yield AgentStreamEvent(AgentStreamEventType.TOOL, "write_file: write_file done")
    yield AgentStreamEvent(
        AgentStreamEventType.STATUS,
        "the brain went away. What was done: write_file index.html.",
        failure=AgentFailure(
            AgentFailureCategory.DEPENDENCY,
            AgentFailureCodes.DEPENDENCY_FAILED,
            "the brain went away. What was done: write_file index.html."))


async def _stopped_at_the_budget():
    yield AgentStreamEvent(
        AgentStreamEventType.STATUS,
        "The token budget for this request was exhausted before it completed.",
        failure=AgentFailure(
            AgentFailureCategory.SERVICE,
            AgentFailureCodes.BUDGET_EXHAUSTED,
            "The token budget for this request was exhausted before it completed."))


async def test_should_end_the_stream_with_an_error_event_if_the_run_stopped_on_a_fault_through_http(
        agent,
        serve_host,
        full_request_document):

    # given: a run that performed a change and then faulted reaches the host as a stop that
    # carries its failure (SPEC.md 4.10, v1.22), not as an exception
    agent.process_prompt_stream.return_value = _stopped_on_a_fault()

    async with serve_host() as client:
        # when
        response = await client.post_json("api/V1/agents/streams", full_request_document)

    # then: the Status frame carries the record as a field, and the stream still ends with the
    # Error frame a consumer switches on, built from that record (SPEC.md 4.14.3)
    failure = (
        '{"category":"Dependency","code":"dependency_failed",'
        '"message":"the brain went away. What was done: write_file index.html."}')

    assert response.text == (
        "event: Tool\ndata: write_file: write_file done\n\n"
        "event: Status\ndata: the brain went away. What was done: write_file index.html.\n"
        f"failure: {failure}\n\n"
        "event: Error\ndata: the brain went away. What was done: write_file index.html.\n"
        f"failure: {failure}\n\n")


async def test_should_carry_a_stops_failure_on_its_status_frame_without_an_error_event_through_http(
        agent,
        serve_host,
        full_request_document):

    # given: a stop that was not a fault carries its failure too, and ends the stream as before
    agent.process_prompt_stream.return_value = _stopped_at_the_budget()

    async with serve_host() as client:
        # when
        response = await client.post_json("api/V1/agents/streams", full_request_document)

    # then
    assert response.text == (
        "event: Status\ndata: The token budget for this request was exhausted before it completed.\n"
        'failure: {"category":"Service","code":"budget_exhausted",'
        '"message":"The token budget for this request was exhausted before it completed."}\n\n')

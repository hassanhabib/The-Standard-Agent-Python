# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""A non-decision is never the answer (SPEC.md 6.2, 4.3, v1.21).

A decision is a tool call, or an answer the person can read. A final draft with no words and no
call, or one the provider cut off at its output limit before it made a call or finished an
answer, is neither: it is sent back as a revision with the fact said, never judged and never
returned. A generation the provider filtered is a refusal.
"""

from standard_agents.models.brokers.generators.v1.conversation import GenerationResult
from standard_agents.models.clients.agents.agent_signal_kind import AgentSignalKind
from standard_agents.models.clients.agents.agent_stream_event_type import AgentStreamEventType
from standard_agents.models.orchestrations.agents.agent_status import AgentStatus


async def test_should_carry_the_native_finish_reason_on_the_context_on_think(
        decision_coordination_service,
        brain_service,
        create_random_agent_context,
        setup_gate_allows,
        setup_judge_approves):

    # given
    input_context = create_random_agent_context()
    setup_gate_allows()
    setup_judge_approves()
    brain_service.speaks_natively = True
    brain_service.generate_natively.return_value = GenerationResult(content="Paris", finish_reason="stop")

    # when
    actual_context = await decision_coordination_service.think(input_context)

    # then
    assert actual_context.finish_reason == "stop"
    assert actual_context.payload == "Paris"


async def test_should_revise_an_empty_final_draft_instead_of_answering_on_think(
        decision_coordination_service,
        brain_service,
        judge_service,
        create_random_agent_context,
        setup_gate_allows):

    # given
    input_context = create_random_agent_context()
    setup_gate_allows()
    brain_service.generate.return_value = "FINAL:"

    # when
    actual_context = await decision_coordination_service.think(input_context)

    # then: sent back with the fact said, never judged
    assert actual_context.status is AgentStatus.REVISING
    assert actual_context.observations[-1].startswith("A previous reply was empty")
    assert judge_service.evaluate.mock_calls == []


async def test_should_revise_a_draft_the_provider_cut_off_on_think(
        decision_coordination_service,
        brain_service,
        judge_service,
        create_random_agent_context,
        setup_gate_allows):

    # given
    input_context = create_random_agent_context()
    setup_gate_allows()
    brain_service.speaks_natively = True

    brain_service.generate_natively.return_value = GenerationResult(
        content="Here is the start of a very long plan: first I would consider",
        finish_reason="length",
        completion_tokens=8192)

    # when
    actual_context = await decision_coordination_service.think(input_context)

    # then: the draft's cost is billed to the turn, and the next attempt is told to take a smaller step
    assert actual_context.status is AgentStatus.REVISING
    assert "cut off at the output limit after 8192 tokens" in actual_context.observations[-1]
    assert actual_context.completion_tokens == 8192
    assert judge_service.evaluate.mock_calls == []


async def test_should_refuse_when_the_provider_filtered_the_generation_on_think(
        decision_coordination_service,
        brain_service,
        judge_service,
        create_random_agent_context,
        setup_gate_allows):

    # given
    input_context = create_random_agent_context()
    setup_gate_allows()
    brain_service.speaks_natively = True
    brain_service.generate_natively.return_value = GenerationResult(content="", finish_reason="content_filter")

    # when
    actual_context = await decision_coordination_service.think(input_context)

    # then
    assert actual_context.direction_type == "Refuse"
    assert actual_context.payload == "I'm not able to help with that."
    assert judge_service.evaluate.mock_calls == []


async def test_should_signal_non_decision_when_the_draft_was_cut_off_on_think_stream(
        decision_coordination_service,
        brain_service,
        create_random_agent_context,
        setup_gate_allows,
        drain):

    # given
    input_context = create_random_agent_context()
    setup_gate_allows()
    brain_service.speaks_natively = True

    brain_service.generate_natively.return_value = GenerationResult(
        content="Here is the start of a very long plan", finish_reason="length", completion_tokens=4096)

    # when
    decision_stream = decision_coordination_service.think_stream(input_context)
    actual_events = await drain(decision_stream)

    # then
    assert decision_stream.result.status is AgentStatus.REVISING

    signalled = [
        stream_event.signal.kind for stream_event in actual_events
        if stream_event.signal is not None and stream_event.signal.kind is not AgentSignalKind.GATE_ACCEPTED]

    assert signalled == [AgentSignalKind.NON_DECISION]

    assert not any(
        stream_event.type is AgentStreamEventType.RESPONSE for stream_event in actual_events)

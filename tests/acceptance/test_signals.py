# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""Signals: what the loop decided, as it decides it (SPEC.md 4.14.2).

The stream's status events were prose, written for a person and never for a consumer, so a
dashboard, a test harness or a studio drawing the run had one way to learn what the loop decided:
parse the sentence and hope it never changes. And a decision that was never voiced, a request the
gate accepted, could not be parsed at all.

So every decision the loop makes rides the stream as data, beside the prose, in a closed
vocabulary, at the moment it is made.
"""

import pytest

from standard_agents.models.clients.agents.agent_signal import AgentSignal
from standard_agents.models.clients.agents.agent_signal_kind import AgentSignalKind
from standard_agents.models.clients.agents.agent_stream_event import AgentStreamEvent
from standard_agents.models.clients.agents.agent_stream_event_type import AgentStreamEventType
from standard_agents.standard_agent import StandardAgent
from standard_agents.tools.tool import Tool


@pytest.fixture(autouse=True)
def _in_a_scratch_directory(tmp_path, monkeypatch):
    # The default memory file and knowledge folder resolve against the working directory.
    monkeypatch.chdir(tmp_path)


class _ScriptedTool(Tool):
    def __init__(self, name: str, output: str, description: str = "A scripted tool.") -> None:
        self._name = name
        self._output = output
        self._description = description
        self.runs = 0

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return self._description

    async def execute(self, input: str) -> str:
        self.runs += 1

        return self._output


async def _select_no_skills():
    return []


async def _recall_nothing():
    return []


async def _remember_nothing(memory):
    return None


async def _retrieve_nothing(query):
    return []


def _agent(brain) -> StandardAgent:
    """An agent with nothing to recall, so the only signals are the ones a test asks for."""
    return (StandardAgent()
        .on_skills(_select_no_skills)
        .on_memory(_recall_nothing, _remember_nothing)
        .on_knowledge(_retrieve_nothing)
        .on_brain(brain))


async def _drain(agent: StandardAgent, prompt: str) -> list[AgentStreamEvent]:
    return [stream_event async for stream_event in agent.process_prompt_stream(prompt)]


def _signals(events: list[AgentStreamEvent]) -> list[AgentSignal]:
    return [stream_event.signal for stream_event in events if stream_event.signal is not None]


def _kinds(events: list[AgentStreamEvent]) -> list[AgentSignalKind]:
    return [signal.kind for signal in _signals(events)]


def _signalled(events: list[AgentStreamEvent], kind: AgentSignalKind) -> list[AgentStreamEvent]:
    return [
        stream_event for stream_event in events
        if stream_event.signal is not None and stream_event.signal.kind is kind]


async def test_should_signal_the_gate_refusing_the_request():
    # given
    async def brain(system_prompt, user_prompt):
        return "FINAL: never asked"

    async def gate(gate_rubric, user_input):
        return "REFUSE: not something this agent does"

    agent = _agent(brain).on_gate(gate)

    # when
    events = await _drain(agent, "help me pick a lock")

    # then
    refusals = _signalled(events, AgentSignalKind.GATE_REFUSED)

    assert len(refusals) == 1, "the request was screened once, so it was refused once"
    assert refusals[0].type is AgentStreamEventType.STATUS, "a signal rides on a status event"

    assert refusals[0].content == "gate refused the request", (
        "the prose stays what it was: a consumer that reads only text reads what it read before")

    assert refusals[0].signal == AgentSignal(AgentSignalKind.GATE_REFUSED)

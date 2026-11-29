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


async def test_should_signal_the_gate_accepting_the_request_once_per_run():
    # given
    calls = 0

    async def brain(system_prompt, user_prompt):
        nonlocal calls
        calls += 1

        return "ACTION: calculator: 2+2" if calls == 1 else "FINAL: 4"

    async def gate(gate_rubric, user_input):
        return "ACCEPT"

    agent = _agent(brain).on_gate(gate).tool(_ScriptedTool("calculator", "4"))

    # when
    events = await _drain(agent, "what is 2+2?")

    # then
    acceptances = _signalled(events, AgentSignalKind.GATE_ACCEPTED)

    assert len(acceptances) == 1, (
        "two turns, one screening: the verdict is remembered for the run, and a request "
        "screened once is accepted once")

    assert acceptances[0].type is AgentStreamEventType.STATUS

    assert acceptances[0].content == "gate accepted the request", (
        "a moment that had no prose before is voiced in a short machine-voiced line")

    assert acceptances[0].signal == AgentSignal(AgentSignalKind.GATE_ACCEPTED)
    assert _kinds(events)[0] is AgentSignalKind.GATE_ACCEPTED, "the gate decides first"

    answer = "".join(
        stream_event.content for stream_event in events
        if stream_event.type is AgentStreamEventType.RESPONSE)

    assert answer == "4", "a signal is never part of the answer"


async def test_should_signal_a_routing_gate_as_accepting_the_request():
    # given
    async def brain(system_prompt, user_prompt):
        return "FINAL: routed"

    async def gate(gate_rubric, user_input):
        return "ROUTE: billing"

    agent = _agent(brain).on_gate(gate)

    # when
    events = await _drain(agent, "why was I charged twice?")

    # then
    assert _kinds(events).count(AgentSignalKind.GATE_ACCEPTED) == 1, (
        "a route is a verdict that lets the request in, with a label riding along")


async def test_should_signal_each_ruling_of_the_judge():
    # given
    judged = 0

    async def brain(system_prompt, user_prompt):
        return "FINAL: forty two"

    async def judge(judge_rubric, draft_answer):
        nonlocal judged
        judged += 1

        return "0.0" if judged <= 2 else "1.0"

    agent = _agent(brain).on_judge(judge).max_turns(4)

    # when
    events = await _drain(agent, "what is the answer")

    # then
    rejections = _signalled(events, AgentSignalKind.JUDGE_REJECTED)
    acceptances = _signalled(events, AgentSignalKind.JUDGE_ACCEPTED)

    assert len(rejections) == 2, "a draft revised twice is rejected twice"

    assert [rejection.content for rejection in rejections] == [
        "judge rejected the draft; revising"] * 2, "the prose stays what it was"

    assert len(acceptances) == 1, "the third draft stood, and that ruling is said as well"
    assert acceptances[0].content == "judge accepted the draft"
    assert acceptances[0].signal == AgentSignal(AgentSignalKind.JUDGE_ACCEPTED)

    judge_kinds = [
        kind for kind in _kinds(events)
        if kind in (AgentSignalKind.JUDGE_REJECTED, AgentSignalKind.JUDGE_ACCEPTED)]

    assert judge_kinds == [
        AgentSignalKind.JUDGE_REJECTED,
        AgentSignalKind.JUDGE_REJECTED,
        AgentSignalKind.JUDGE_ACCEPTED], "in the order the loop made them"


async def test_should_signal_the_contract_rejecting_a_draft():
    # given
    calls = 0

    async def brain(system_prompt, user_prompt):
        nonlocal calls
        calls += 1

        return "FINAL: not json" if calls == 1 else 'FINAL: {"answer": 4}'

    agent = (_agent(brain)
        .contract('{"type": "object", "required": ["answer"]}')
        .max_turns(3))

    # when
    events = await _drain(agent, "what is 2+2, as JSON?")

    # then
    rejections = _signalled(events, AgentSignalKind.CONTRACT_REJECTED)

    assert len(rejections) == 1, "one draft failed its declared shape, once"
    assert rejections[0].content == "contract rejected the draft; revising"
    assert rejections[0].signal == AgentSignal(AgentSignalKind.CONTRACT_REJECTED)

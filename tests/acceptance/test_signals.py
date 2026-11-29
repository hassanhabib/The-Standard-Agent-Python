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

import asyncio

import pytest

from standard_agents.brokers.approvals.approval_broker import ApprovalDecision
from standard_agents.models.brokers.generators.v1.conversation import (
    GenerationResult,
    ModelToolCall)
from standard_agents.models.brokers.sessions.agent_session import AgentTurn
from standard_agents.models.clients.agents.agent_signal import AgentSignal
from standard_agents.models.clients.agents.agent_signal_kind import AgentSignalKind
from standard_agents.models.clients.agents.agent_stream_event import AgentStreamEvent
from standard_agents.models.clients.agents.agent_stream_event_type import AgentStreamEventType
from standard_agents.models.clients.agents.prompt_request import PromptRequest
from standard_agents.models.foundations.skills.skill import Skill
from standard_agents.models.orchestrations.effects.authorization_decision import (
    AuthorizationDecision)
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
    decisions = [
        kind for kind in _kinds(events)
        if kind not in (AgentSignalKind.RECALLED, AgentSignalKind.TOOLS_OFFERED)]

    assert decisions[0] is AgentSignalKind.GATE_ACCEPTED, "the gate rules before anything else"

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


async def test_should_signal_each_kind_of_source_recalled_and_never_its_content():
    # given
    async def brain(system_prompt, user_prompt):
        return "FINAL: tea, as before"

    async def select_skills():
        return [Skill(name="barista", description="Serves drinks.", content="Offer tea first.")]

    async def recall_memories():
        return ["the user prefers tea"]

    async def retrieve_knowledge(query):
        return ["Tea is brewed at 80 degrees."]

    agent = (StandardAgent()
        .on_skills(select_skills)
        .on_memory(recall_memories, _remember_nothing)
        .on_knowledge(retrieve_knowledge)
        .on_brain(brain))

    request = PromptRequest(
        prompt="the usual, please",
        history=(AgentTurn("what do you have?", "tea and coffee"),))

    # when
    events = [stream_event async for stream_event in agent.run_stream(request)]

    # then
    recalled = _signalled(events, AgentSignalKind.RECALLED)

    assert [stream_event.signal for stream_event in recalled] == [
        AgentSignal(AgentSignalKind.RECALLED, ("skills",)),
        AgentSignal(AgentSignalKind.RECALLED, ("knowledge",)),
        AgentSignal(AgentSignalKind.RECALLED, ("memory",)),
        AgentSignal(AgentSignalKind.RECALLED, ("session",))], (
        "once per kind of source that contributed to the turn, in one fixed order")

    assert [stream_event.content for stream_event in recalled] == [
        "recalled skills", "recalled knowledge", "recalled memory", "recalled session"]

    carried = " ".join(
        f"{stream_event.content} {' '.join(stream_event.signal.subjects)}"
        for stream_event in recalled)

    for content in ("Offer tea first", "prefers tea", "80 degrees", "tea and coffee"):
        assert content not in carried, "a signal names the kind of source, never what it said"


async def test_should_signal_no_recall_when_nothing_contributed():
    # given
    async def brain(system_prompt, user_prompt):
        return "FINAL: hello"

    # when
    events = await _drain(_agent(brain), "hi")

    # then
    assert AgentSignalKind.RECALLED not in _kinds(events), (
        "a source that contributed nothing was not recalled into the turn")


async def test_should_signal_the_tools_each_turn_offers():
    # given
    calls = 0

    async def brain(system_prompt, user_prompt):
        nonlocal calls
        calls += 1

        return "ACTION: calculator: 2+2" if calls == 1 else "FINAL: 4"

    async def select(task, described_tool_names):
        return ["calculator"]

    agent = (_agent(brain)
        .tool(_ScriptedTool("calculator", "4"))
        .tool(_ScriptedTool("weather", "sunny"))
        .on_select_tools(select))

    # when
    events = await _drain(agent, "what is 2+2?")

    # then
    offerings = _signalled(events, AgentSignalKind.TOOLS_OFFERED)

    assert [stream_event.signal for stream_event in offerings] == [
        AgentSignal(AgentSignalKind.TOOLS_OFFERED, ("calculator",))] * 2, (
        "once per turn, naming exactly what the turn advertised: what selection withheld is "
        "not offered")

    assert [stream_event.content for stream_event in offerings] == [
        "tools offered: calculator"] * 2


async def test_should_signal_an_empty_offering_as_none():
    # given
    async def brain(system_prompt, user_prompt):
        return "FINAL: I have no tools for that"

    async def select(task, described_tool_names):
        return []

    agent = _agent(brain).tool(_ScriptedTool("calculator", "4")).on_select_tools(select)

    # when
    events = await _drain(agent, "what is 2+2?")

    # then
    offerings = _signalled(events, AgentSignalKind.TOOLS_OFFERED)

    assert [stream_event.signal for stream_event in offerings] == [
        AgentSignal(AgentSignalKind.TOOLS_OFFERED)], "selection ran, and it offered nothing"

    assert offerings[0].content == "tools offered: none"



async def test_should_signal_an_act_starting_and_completing():
    # given
    calls = 0

    async def brain(system_prompt, user_prompt):
        nonlocal calls
        calls += 1

        return "ACTION: calculator: 2+2" if calls == 1 else "FINAL: 4"

    agent = _agent(brain).tool(_ScriptedTool("calculator", "4"))

    # when
    events = await _drain(agent, "what is 2+2?")

    # then
    acts = [
        stream_event for stream_event in events
        if stream_event.signal is not None
        and stream_event.signal.kind in (
            AgentSignalKind.TOOL_STARTED, AgentSignalKind.TOOL_COMPLETED)]

    assert [stream_event.signal for stream_event in acts] == [
        AgentSignal(AgentSignalKind.TOOL_STARTED, ("calculator",)),
        AgentSignal(AgentSignalKind.TOOL_COMPLETED, ("calculator",))], (
        "the act began, then it returned; the text protocol mints no call id")

    assert [stream_event.content for stream_event in acts] == [
        "tool started: calculator", "tool completed: calculator"]

    started_at = events.index(acts[0])
    completed_at = events.index(acts[1])

    tool_events = [
        index for index, stream_event in enumerate(events)
        if stream_event.type is AgentStreamEventType.TOOL]

    assert started_at < completed_at < tool_events[0], (
        "said as the act happens, before the result is delivered")


async def test_should_signal_an_act_with_the_call_id_the_model_minted():
    # given
    calls = 0

    async def native_brain(messages, tools) -> GenerationResult:
        nonlocal calls
        calls += 1

        if calls == 1:
            return GenerationResult(tool_calls=(
                ModelToolCall("call_7", "calculator", '{"expression":"2+2"}'),))

        return GenerationResult(content="4")

    agent = (StandardAgent()
        .on_skills(_select_no_skills)
        .on_memory(_recall_nothing, _remember_nothing)
        .on_knowledge(_retrieve_nothing)
        .tool(_ScriptedTool("calculator", "4"))
        .on_native_brain(native_brain))

    # when
    events = await _drain(agent, "what is 2+2?")

    # then
    acts = [
        signal for signal in _signals(events)
        if signal.kind in (AgentSignalKind.TOOL_STARTED, AgentSignalKind.TOOL_COMPLETED)]

    assert acts == [
        AgentSignal(AgentSignalKind.TOOL_STARTED, ("calculator",), call_id="call_7"),
        AgentSignal(AgentSignalKind.TOOL_COMPLETED, ("calculator",), call_id="call_7")]


async def test_should_not_signal_an_act_the_ledger_replayed():
    # given
    calls = 0

    async def brain(system_prompt, user_prompt):
        nonlocal calls
        calls += 1

        return "ACTION: calculator: 2+2" if calls <= 2 else "FINAL: 4"

    tool = _ScriptedTool("calculator", "4")
    agent = _agent(brain).tool(tool)

    # when
    events = await _drain(agent, "what is 2+2?")

    # then
    assert tool.runs == 1, "the second identical ask was answered by the run-once ledger"

    assert _kinds(events).count(AgentSignalKind.TOOL_STARTED) == 1, (
        "a replay that does not perform the act again did not start one")

    assert _kinds(events).count(AgentSignalKind.TOOL_COMPLETED) == 1


def _asks_for_the_tool_once(tool_name: str):
    calls = 0

    async def brain(system_prompt, user_prompt):
        nonlocal calls
        calls += 1

        return f"ACTION: {tool_name}: now" if calls == 1 else "FINAL: done another way"

    return brain


def _denials(events: list[AgentStreamEvent]) -> list[AgentStreamEvent]:
    return _signalled(events, AgentSignalKind.TOOL_DENIED)


async def test_should_signal_a_tool_selection_withheld_as_denied_by_selection():
    # given
    async def select(task, described_tool_names):
        return ["calculator"]

    weather = _ScriptedTool("weather", "sunny")

    agent = (_agent(_asks_for_the_tool_once("weather"))
        .tool(_ScriptedTool("calculator", "4"))
        .tool(weather)
        .on_select_tools(select)
        .enforce_selection())

    # when
    events = await _drain(agent, "what is the weather?")

    # then
    denials = _denials(events)

    assert weather.runs == 0
    assert [denial.signal for denial in denials] == [
        AgentSignal(AgentSignalKind.TOOL_DENIED, ("weather",), reason="selection")]

    assert denials[0].content == "tool denied: weather (selection)"
    assert AgentSignalKind.TOOL_STARTED not in _kinds(events), "a denied act never starts"


async def test_should_signal_a_tool_the_policy_refused_as_denied_by_policy():
    # given
    async def authorize(effect):
        return AuthorizationDecision.deny("not on weekends")

    weather = _ScriptedTool("weather", "sunny")
    agent = _agent(_asks_for_the_tool_once("weather")).tool(weather).on_policy(authorize)

    # when
    events = await _drain(agent, "what is the weather?")

    # then
    denials = _denials(events)

    assert weather.runs == 0
    assert [denial.signal for denial in denials] == [
        AgentSignal(AgentSignalKind.TOOL_DENIED, ("weather",), reason="policy")]

    assert denials[0].content == "tool denied: weather (policy)"

    carried = " ".join(denial.content for denial in denials)
    assert "weekends" not in carried, "the reason is a word from a closed set, not the policy's text"


async def test_should_signal_an_act_the_authority_refused_as_denied_by_the_perimeter():
    # given
    async def request(effect):
        return ApprovalDecision.DENIED

    transfer = _ScriptedTool("transfer", "sent")

    agent = (_agent(_asks_for_the_tool_once("transfer"))
        .tool(transfer)
        .require_approval("transfer")
        .on_approval(request))

    # when
    events = await _drain(agent, "send the money")

    # then
    denials = _denials(events)

    assert transfer.runs == 0
    assert [denial.signal for denial in denials] == [
        AgentSignal(AgentSignalKind.TOOL_DENIED, ("transfer",), reason="perimeter")]

    assert denials[0].content == "tool denied: transfer (perimeter)"


async def test_should_signal_an_act_held_for_a_person():
    # given
    async def request(effect):
        return ApprovalDecision.PENDING

    transfer = _ScriptedTool("transfer", "sent")

    agent = (_agent(_asks_for_the_tool_once("transfer"))
        .tool(transfer)
        .require_approval("transfer")
        .on_approval(request))

    # when
    events = await _drain(agent, "send the money")

    # then
    held = _signalled(events, AgentSignalKind.APPROVAL_REQUIRED)

    assert transfer.runs == 0, "waiting is not consent"
    assert [stream_event.signal for stream_event in held] == [
        AgentSignal(AgentSignalKind.APPROVAL_REQUIRED, ("transfer",))]

    assert held[0].content == "an act is waiting for approval; the run is held", (
        "the prose stays what it was")

    assert AgentSignalKind.TOOL_STARTED not in _kinds(events), "a held act never started"


async def test_should_signal_the_budget_the_run_stopped_at():
    # given
    async def brain(system_prompt, user_prompt):
        return "ACTION: calculator: 2+2"

    agent = (_agent(brain)
        .tool(_ScriptedTool("calculator", "4"))
        .budget(max_tokens=1)
        .max_turns(5))

    # when
    events = await _drain(agent, "what is 2+2?")

    # then
    exceeded = _signalled(events, AgentSignalKind.BUDGET_EXCEEDED)

    assert [stream_event.signal for stream_event in exceeded] == [
        AgentSignal(AgentSignalKind.BUDGET_EXCEEDED, ("tokens",))], (
        "the run stopped once, at the budget that ran out, and says which")

    assert exceeded[0].content == (
        "The token budget for this request was exhausted before it completed."), (
        "the prose stays what it was")


async def test_should_not_signal_a_cancellation_as_an_exceeded_budget():
    # given
    cancellation = asyncio.Event()
    cancellation.set()

    async def brain(system_prompt, user_prompt):
        return "FINAL: never asked"

    agent = _agent(brain)

    # when
    events = [
        stream_event async for stream_event in agent.process_prompt_stream(
            "hi", cancellation=cancellation)]

    # then
    assert AgentSignalKind.BUDGET_EXCEEDED not in _kinds(events), (
        "a caller asking the run to stop is not a budget running out")


async def test_should_signal_the_labels_redacted_and_never_a_value():
    # given
    secret_email = "jane@acme.com"
    seen_by_brain = []

    async def brain(system_prompt, user_prompt):
        seen_by_brain.append(user_prompt)

        return "FINAL: I will email them"

    agent = _agent(brain).redact()

    # when
    events = await _drain(agent, f"please email {secret_email} the report")

    # then
    redactions = _signalled(events, AgentSignalKind.REDACTED)

    assert all(secret_email not in prompt for prompt in seen_by_brain)

    assert [stream_event.signal for stream_event in redactions] == [
        AgentSignal(AgentSignalKind.REDACTED, ("EMAIL",))], (
        "one model call tokenized one kind of value, and the signal names its label")

    assert redactions[0].content == "redacted: EMAIL"

    for stream_event in events:
        if stream_event.type is AgentStreamEventType.STATUS:
            assert secret_email not in stream_event.content, (
                "a value the redaction withheld from the Brain must not reach the stream")

        if stream_event.signal is not None:
            assert secret_email not in " ".join(stream_event.signal.subjects)


async def test_should_signal_a_custom_token_without_reading_it():
    # given
    async def brain(system_prompt, user_prompt):
        return "FINAL: paged"

    def redact(text, vault):
        if "Jane Doe" not in text:
            return text

        vault["<<ONCALL:Jane Doe>>"] = "Jane Doe"

        return text.replace("Jane Doe", "<<ONCALL:Jane Doe>>")

    def rehydrate(text, vault):
        return text

    agent = _agent(brain).on_redaction(redact=redact, rehydrate=rehydrate)

    # when
    events = await _drain(agent, "page Jane Doe")

    # then
    redactions = [signal for signal in _signals(events) if signal.kind is AgentSignalKind.REDACTED]

    assert redactions == [AgentSignal(AgentSignalKind.REDACTED, ("REDACTED",))], (
        "a token not shaped {{LABEL_n}} is reported by kind alone, so a custom token that "
        "happens to carry its value can never leak it")


async def test_should_not_signal_a_redaction_that_tokenized_nothing():
    # given
    async def brain(system_prompt, user_prompt):
        return "FINAL: hello"

    agent = _agent(brain).redact()

    # when
    events = await _drain(agent, "hi there")

    # then
    assert AgentSignalKind.REDACTED not in _kinds(events)


async def test_should_keep_signals_out_of_the_answer_the_observations_and_the_session():
    # given
    sessions = {}
    seen_by_brain = []
    calls = 0

    async def brain(system_prompt, user_prompt):
        nonlocal calls
        calls += 1
        seen_by_brain.append(f"{system_prompt}\n{user_prompt}")

        return "ACTION: calculator: 2+2" if calls == 1 else "FINAL: 4"

    async def select_session(session_id):
        return sessions.get(session_id)

    async def upsert_session(session):
        sessions[session.id] = session

    def new_agent():
        return (_agent(brain)
            .tool(_ScriptedTool("calculator", "4"))
            .on_sessions(select_session, upsert_session))

    # when
    events = [
        stream_event async for stream_event in new_agent().process_prompt_stream(
            "what is 2+2?", session_id="s-1")]

    batched_answer = await new_agent().process_prompt("and again?", session_id="s-2")

    # then
    signal_lines = {stream_event.content for stream_event in events if stream_event.signal}

    assert signal_lines, "the run said what it decided"

    streamed_answer = "".join(
        stream_event.content for stream_event in events
        if stream_event.type is AgentStreamEventType.RESPONSE)

    assert streamed_answer == "4"
    assert batched_answer == "4", "the batched door answers exactly as the streamed one does"

    for line in signal_lines:
        assert all(line not in prompt for prompt in seen_by_brain), (
            "a signal never enters the observations the Brain reads")

        recorded = " ".join(
            f"{turn.prompt} {turn.answer}"
            for session in sessions.values() for turn in session.history)

        assert line not in recorded, "a signal never enters the session history"

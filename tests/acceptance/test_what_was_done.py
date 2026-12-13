# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""A stopped run says what it did (SPEC.md 3.6, 4.10, 4.14, v1.22).

Watched live: a run wrote a 25,943-character page to disk, the provider then answered "model not
available" three times, and the run ended failed and empty with the page sitting there
unannounced. The write happened whatever the fault says. Every stop after a change says what was
done, from the record and never from the Brain; a fault after a change ends as such a stop.
"""

from http import HTTPStatus

import pytest

from restfulsense import HttpRequestException
from standard_agents.models.clients.agents.agent_failure_category import AgentFailureCategory
from standard_agents.models.clients.agents.agent_failure_codes import AgentFailureCodes
from standard_agents.models.clients.agents.agent_stream_event_type import AgentStreamEventType
from standard_agents.models.coordinations.agents.exceptions import (
    AgentCoordinationDependencyException)
from standard_agents.models.orchestrations.agents.agent_status import AgentStatus
from standard_agents.models.orchestrations.effects.risk_level import RiskLevel
from standard_agents.standard_agent import StandardAgent
from standard_agents.tools.tool import Tool

_FAULT_SENTENCE = (
    "The brain answered 503 Service Unavailable. It is running but failed this request: "
    "try again, or check the provider.")


class _WritingTool(Tool):
    """A tool that changes something and says where: the scope is the first word of its input."""

    def __init__(self, name: str, risk: RiskLevel, reversible: bool = False) -> None:
        self._name = name
        self._risk = risk
        self._reversible = reversible
        self.calls = 0

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return f"Performs {self._name}."

    @property
    def risk(self) -> RiskLevel:
        return self._risk

    def scope_of(self, input: str) -> str:
        words = input.split(" ", 1)

        return words[0] if words and words[0] else ""

    async def execute(self, input: str) -> str:
        self.calls += 1

        return f"{self._name} done"

    async def compensate(self, input: str, outcome: str) -> str | None:
        return f"reversed {outcome}" if self._reversible else None


class _UnscopedTool(Tool):
    """A tool that names no scope: reported by its name alone, never its arguments."""

    @property
    def name(self) -> str:
        return "send_sms"

    @property
    def description(self) -> str:
        return "Sends a text."

    @property
    def risk(self) -> RiskLevel:
        return RiskLevel.SENSITIVE

    async def execute(self, input: str) -> str:
        return "sent +15550100"


def _agent_that_runs(tools, reply_for_turn) -> StandardAgent:
    turn = 0

    async def select_skills():
        return []

    async def recall():
        return []

    async def remember(memory):
        return None

    async def retrieve(query):
        return []

    async def brain(system_prompt, user_prompt):
        nonlocal turn
        reply = reply_for_turn(turn)
        turn += 1

        return reply

    return (StandardAgent()
        .on_skills(select_skills)
        .on_memory(recall, remember)
        .on_knowledge(retrieve)
        .tools(tools)
        .on_brain(brain))


def _write_then_fault(turn: int) -> str:
    """The Brain answers once, then the provider fails every call after it."""
    if turn == 0:
        return "ACTION: write_file: index.html <html>hello</html>"

    raise HttpRequestException(
        "scripted provider failure", status_code=HTTPStatus.SERVICE_UNAVAILABLE)


async def test_should_end_as_a_stop_that_says_what_was_done_when_the_brain_faults_after_a_change():
    # given
    tool = _WritingTool("write_file", RiskLevel.SENSITIVE)
    agent = _agent_that_runs([tool], _write_then_fault).max_turns(5)

    # when
    outcome = await agent.run("make the page")

    # then
    assert tool.calls == 1
    assert outcome.status is AgentStatus.FAILED
    assert outcome.failure is not None
    assert outcome.failure.code == AgentFailureCodes.DEPENDENCY_FAILED
    assert outcome.failure.category is AgentFailureCategory.DEPENDENCY
    assert outcome.failure.message == outcome.result
    assert outcome.result.startswith(_FAULT_SENTENCE)
    assert outcome.result.endswith("What was done: write_file index.html.")


async def test_should_still_surface_a_fault_that_found_nothing_performed():
    # given
    tool = _WritingTool("write_file", RiskLevel.SENSITIVE)

    def fault_at_once(turn: int) -> str:
        raise HttpRequestException(
            "scripted provider failure", status_code=HTTPStatus.SERVICE_UNAVAILABLE)

    agent = _agent_that_runs([tool], fault_at_once).max_turns(5)

    # when / then
    with pytest.raises(AgentCoordinationDependencyException):
        await agent.run("make the page")

    assert tool.calls == 0


async def test_should_say_what_was_done_when_turns_run_out_after_a_change():
    # given: the run writes, then keeps asking for the same write until its turns run out
    tool = _WritingTool("write_file", RiskLevel.SENSITIVE)

    agent = (_agent_that_runs([tool], lambda turn: "ACTION: write_file: index.html <html>hello</html>")
        .max_turns(2))

    # when
    outcome = await agent.run("make the page")

    # then: once, from the record; the second ask was a replay and performed nothing
    assert tool.calls == 1
    assert outcome.failure is not None
    assert outcome.failure.code == AgentFailureCodes.TURNS_EXHAUSTED
    assert outcome.failure.message == outcome.result
    assert outcome.result.endswith("What was done: write_file index.html.")
    assert "nothing was delivered" not in outcome.result


async def test_should_say_what_was_done_when_the_budget_runs_out_after_a_change():
    # given: one token is spent by the first turn, so the second boundary stops the run
    tool = _WritingTool("write_file", RiskLevel.SENSITIVE)

    agent = (_agent_that_runs([tool], lambda turn: f"ACTION: write_file: page{turn}.html <html/>")
        .max_turns(5)
        .budget(max_tokens=1))

    # when
    outcome = await agent.run("make the pages")

    # then
    assert tool.calls == 1
    assert outcome.status is AgentStatus.FAILED
    assert outcome.failure is not None
    assert outcome.failure.code == AgentFailureCodes.BUDGET_EXHAUSTED
    assert outcome.failure.message == outcome.result
    assert outcome.result.endswith("What was done: write_file page0.html.")


async def test_should_say_nothing_more_when_the_run_changed_nothing():
    # given: a Safe look is not a change
    tool = _WritingTool("read_file", RiskLevel.SAFE)

    agent = (_agent_that_runs([tool], lambda turn: f"ACTION: read_file: page{turn}.html")
        .max_turns(2))

    # when
    outcome = await agent.run("look around")

    # then
    assert outcome.failure is not None
    assert outcome.failure.code == AgentFailureCodes.TURNS_EXHAUSTED
    assert "What was done" not in outcome.result


async def test_should_list_only_the_changes_that_stand_after_compensation():
    # given: a reversible booking and an irreversible email, then the turns run out
    flight = _WritingTool("book_flight", RiskLevel.SENSITIVE, reversible=True)
    email = _WritingTool("send_email", RiskLevel.SENSITIVE)
    replies = ["ACTION: book_flight: LHR-JFK", "ACTION: send_email: alice@example.com hello"]

    agent = (_agent_that_runs([flight, email], lambda turn: replies[min(turn, 1)])
        .max_turns(2)
        .compensate_on_failure())

    # when
    outcome = await agent.run("book and tell alice")

    # then: the booking was undone, so only the email is a change that stands
    assert "Unwound 1 of 2 effects." in outcome.result
    assert "'send_email' could not be undone; the effect stands." in outcome.result
    assert outcome.result.endswith("What was done: send_email alice@example.com.")
    assert "book_flight LHR-JFK" not in outcome.result


async def test_should_never_report_an_argument_or_an_output_in_what_was_done():
    # given
    agent = (_agent_that_runs(
            [_UnscopedTool()], lambda turn: f"ACTION: send_sms: +15550100 card 4111 {turn}")
        .max_turns(2))

    # when
    outcome = await agent.run("text the card")

    # then
    assert outcome.result.endswith("What was done: send_sms; send_sms.")
    assert "4111" not in outcome.result
    assert "+1555" not in outcome.result


async def test_should_carry_the_failure_on_the_status_event_that_reports_the_stop():
    # given: the same stop, read off the stream (SPEC.md 3.6, 4.14)
    tool = _WritingTool("write_file", RiskLevel.SENSITIVE)
    agent = _agent_that_runs([tool], _write_then_fault).max_turns(5)

    # when
    run_stream = agent.run_stream("make the page")
    events = [stream_event async for stream_event in run_stream]

    # then: one Status event carries the failure, the one that says the run stopped
    stops = [stream_event for stream_event in events if stream_event.failure is not None]

    assert len(stops) == 1
    assert stops[0].type is AgentStreamEventType.STATUS
    assert stops[0].failure == run_stream.outcome.failure
    assert stops[0].content == run_stream.outcome.result
    assert all(stream_event.type is not AgentStreamEventType.RESPONSE for stream_event in events)

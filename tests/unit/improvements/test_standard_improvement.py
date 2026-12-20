# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""The improvement run end to end (SPEC.md 4.16), through the builder a host uses.

The agent here is a stand-in that answers a case exactly when its skill says it knows it
("knows: total"), and the improver teaches it one case per attempt. That is enough to drive every
rule the run owes: the baseline, acceptance only by the rule, the next improver composed from the
accepted version, the bounds, the reserved cases kept out of the improver's sight, and a log row
for every attempt.
"""

import asyncio
import os
import shutil
import tempfile
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from restfulsense import HttpRequestException
from standard_agents.brokers.times.time_broker import TimeBroker
from standard_agents.improvements import StandardImprovement, load_version
from standard_agents.improvements.brokers.experiment_logs.experiment_log_broker import InMemoryExperimentLogBroker
from standard_agents.improvements.models.attempts import AttemptDecision
from standard_agents.improvements.models.exceptions import (
    ImprovementCoordinationValidationException,
    InvalidImprovementCoordinationException)
from standard_agents.improvements.models.improvements import ImprovementLimits, ImprovementStopReason
from standard_agents.improvements.models.proposals import Proposal, ProposalChange
from tests.unit.improvements.improvements import answered, case, version

SKILL = "skills/answer.md"


class _SteppingTimeBroker(TimeBroker):
    def __init__(self) -> None:
        self._now = datetime(2026, 12, 19, tzinfo=timezone.utc)

    def get_current_date_time(self) -> datetime:
        self._now += timedelta(minutes=1)

        return self._now


async def _agent(agent_version, improvement_case, cancellation):
    knows = f"knows: {improvement_case.name}" in agent_version.files.get(SKILL, "")

    return answered(f"answer: {improvement_case.name}" if knows else "I do not know.")


def _known(name: str):
    return case(name, f"answer: {name}")


def _reword(request, text: str = "Please."):
    return Proposal(
        "reword the skill", "'one' passes", ["one"], "'one' still fails",
        ProposalChange(write_files={SKILL: request.parent.files[SKILL] + f"\n{text}"}))


class _Teacher:
    """Teaches the first case the evidence shows failing, by appending to the skill."""

    def __init__(self) -> None:
        self.requests = []

    async def __call__(self, request, cancellation):
        self.requests.append(request)
        target = request.evidence[0].case_name

        return Proposal(
            f"teach '{target}'", f"'{target}' passes", [target], f"'{target}' still fails",
            ProposalChange(write_files={SKILL: request.parent.files[SKILL] + f"\nknows: {target}"}))


@pytest.fixture
def log() -> InMemoryExperimentLogBroker:
    return InMemoryExperimentLogBroker()


@pytest.fixture
def teacher() -> _Teacher:
    return _Teacher()


def _improvement(log, *development) -> StandardImprovement:
    return (StandardImprovement()
            .agent(version())
            .development_cases(development)
            .on_evaluate(_agent)
            .use_experiment_log(log)
            .use_time(_SteppingTimeBroker()))


async def test_should_advance_one_version_for_every_accepted_improvement(log, teacher):
    # given
    improvement = _improvement(log, _known("one"), _known("two"), _known("three")).on_propose(teacher)

    # when
    report = await improvement.run()

    # then
    assert [agent.name for agent in report.versions] == ["V1", "V2", "V3", "V4"]
    assert [agent.parent for agent in report.versions[1:]] == ["V1", "V2", "V3"]
    assert report.stop_reason is ImprovementStopReason.MAX_VERSION_REACHED
    assert [record.decision for record in report.log] == [AttemptDecision.ACCEPTED] * 3
    assert report.baseline.failed_cases == ["one", "two", "three"]
    assert len(report.time_between_versions) == 3


async def test_should_compose_the_next_improver_from_the_version_just_accepted(log):
    # given
    requests = []

    async def propose(request, cancellation):
        requests.append(request)
        target = request.evidence[0].case_name

        # The first attempt also rewrites the improver's own skill: the way the next version
        # improves is part of what this one changes.
        files = {SKILL: request.parent.files[SKILL] + f"\nknows: {target}"}

        if request.parent.name == "V1":
            files["improver/improve.md"] = "Group failures by their first wrong tool call."

        return Proposal(f"teach '{target}'", f"'{target}' passes", [target], f"'{target}' still fails",
                        ProposalChange(write_files=files))

    improvement = (_improvement(log, _known("one"), _known("two"))
                   .limits(ImprovementLimits(max_version=3))
                   .on_propose(propose))

    # when
    report = await improvement.run()

    # then
    assert len(requests) == 2
    assert requests[0].improver.name == "V1"
    assert "improver/improve.md" in requests[0].improver.files
    assert requests[1].improver.name == "V2"
    assert requests[1].improver.identity == report.versions[1].identity
    assert requests[1].improver.files["improver/improve.md"] == "Group failures by their first wrong tool call."


async def test_should_stop_after_three_attempts_in_a_row_without_acceptance(log):
    # given: a change the agent ignores is never better, so it is never accepted.
    async def propose(request, cancellation):
        return _reword(request)

    improvement = _improvement(log, _known("one")).on_propose(propose)

    # when
    report = await improvement.run()

    # then
    assert report.stop_reason is ImprovementStopReason.CONSECUTIVE_WITHOUT_ACCEPTANCE
    assert [agent.name for agent in report.versions] == ["V1"]
    assert [record.decision for record in report.log] == [AttemptDecision.REJECTED] * 3
    assert report.log[0].evidence.startswith("NoGain")
    assert report.recommended.name == "V1"


async def test_should_stop_at_the_maximum_number_of_attempts(log, teacher):
    # given
    attempts = []

    async def propose(request, cancellation):
        attempts.append(request)

        return await teacher(request, cancellation) if len(attempts) % 2 == 0 else _reword(request, f"Please {len(attempts)}.")

    improvement = (_improvement(log, _known("one"), _known("two"), _known("three"), _known("four"))
                   .limits(ImprovementLimits(max_attempts=4, max_version=10))
                   .on_propose(propose))

    # when
    report = await improvement.run()

    # then
    assert report.stop_reason is ImprovementStopReason.MAX_ATTEMPTS_REACHED
    assert [record.decision for record in report.log] == [
        AttemptDecision.REJECTED, AttemptDecision.ACCEPTED, AttemptDecision.REJECTED, AttemptDecision.ACCEPTED]
    assert [agent.name for agent in report.versions] == ["V1", "V2", "V3"]


async def test_should_never_show_the_improver_a_reserved_case(log, teacher):
    # given
    improvement = (_improvement(log, _known("one"), _known("two"))
                   .reserved_cases([_known("hidden")])
                   .limits(ImprovementLimits(max_version=3))
                   .on_propose(teacher))

    # when
    await improvement.run()

    # then
    assert teacher.requests
    assert all(evidence.case_name != "hidden" and "hidden" not in evidence.prompt
               for request in teacher.requests for evidence in request.evidence)


async def test_should_refuse_to_start_when_a_case_is_both_development_and_reserved(log, teacher):
    # given
    improvement = _improvement(log, _known("one")).reserved_cases([_known("one")]).on_propose(teacher)

    # when
    with pytest.raises(ImprovementCoordinationValidationException) as raised:
        await improvement.run()

    # then
    assert isinstance(raised.value.inner_exception, InvalidImprovementCoordinationException)
    assert str(raised.value.inner_exception).startswith(
        "The case 'one' is both a development case and a reserved one")


async def test_should_stop_blocked_when_the_baseline_cannot_be_evaluated(log, teacher):
    # given
    async def unreachable(agent_version, improvement_case, cancellation):
        raise HttpRequestException("connection refused")

    improvement = _improvement(log, _known("one")).on_evaluate(unreachable).on_propose(teacher)

    # when
    report = await improvement.run()

    # then
    assert report.stop_reason is ImprovementStopReason.BLOCKED
    assert "connection refused" in report.blocker
    assert not report.log
    assert not teacher.requests


async def test_should_record_a_refused_attempt_that_touches_a_frozen_entry(log):
    # given
    async def propose(request, cancellation):
        return Proposal("raise the budget", "'one' passes", ["one"], "'one' still fails",
                        ProposalChange(set_entries={"budget": {"maxTokens": 999999}}))

    improvement = (_improvement(log, _known("one"))
                   .limits(ImprovementLimits(max_consecutive_without_acceptance=1))
                   .on_propose(propose))

    # when
    report = await improvement.run()

    # then
    [attempt] = report.log
    assert attempt.decision is AttemptDecision.REFUSED
    assert attempt.evidence.startswith("The 'budget' entry is frozen")
    assert attempt.evaluation is None


async def test_should_record_an_attempt_past_its_bound_as_inconclusive(log):
    # given
    async def propose(request, cancellation):
        await asyncio.sleep(3600)

    improvement = (_improvement(log, _known("one"))
                   .limits(ImprovementLimits(attempt_timeout=timedelta(milliseconds=50),
                                             max_consecutive_without_acceptance=1))
                   .on_propose(propose))

    # when
    report = await improvement.run()

    # then
    [attempt] = report.log
    assert attempt.decision is AttemptDecision.INCONCLUSIVE
    assert "reached its bound" in attempt.evidence
    assert len(report.versions) == 1


async def test_should_confirm_a_gain_that_holds_on_the_reserved_cases(log, teacher):
    # given: teaching 'one' also teaches the reserved 'one-again', which matches on its prefix.
    async def agent(agent_version, improvement_case, cancellation):
        return answered("answer: one" if "knows: one" in agent_version.files[SKILL] else "I do not know.")

    improvement = (_improvement(log, _known("one"))
                   .reserved_cases([case("one-again", "answer: one")])
                   .limits(ImprovementLimits(max_version=2))
                   .on_evaluate(agent)
                   .on_propose(teacher))

    # when
    report = await improvement.run()

    # then
    assert report.final_comparison.confirmed
    assert not report.final_comparison.regressions
    assert report.recommended.name == "V2"


async def test_should_label_a_gain_that_does_not_hold_on_the_reserved_cases_unconfirmed(log, teacher):
    # given
    improvement = (_improvement(log, _known("one"))
                   .reserved_cases([_known("unseen")])
                   .limits(ImprovementLimits(max_version=2))
                   .on_propose(teacher))

    # when
    report = await improvement.run()

    # then
    assert len(report.versions) == 2
    assert not report.final_comparison.confirmed
    assert report.final_comparison.fallback == "V1"
    assert report.recommended.name == "V1"


async def test_should_write_every_version_and_every_attempt_to_the_work_folder(teacher):
    # given
    folder = os.path.join(tempfile.gettempdir(), f"improvement-{uuid.uuid4().hex}")
    attempts = []

    async def propose(request, cancellation):
        attempts.append(request)

        if len(attempts) == 1:
            return Proposal("touch the law", "'one' passes", ["one"], "'one' still fails",
                            ProposalChange(write_files={"law/constitution.md": "x"}))

        return await teacher(request, cancellation)

    improvement = (StandardImprovement()
                   .agent(version())
                   .development_cases([_known("one")])
                   .on_evaluate(_agent)
                   .limits(ImprovementLimits(max_version=2))
                   .work_in(folder)
                   .on_propose(propose))

    try:
        # when
        report = await improvement.run()

        # then
        with open(os.path.join(folder, "RSI-LOG.md"), encoding="utf-8") as file:
            lines = file.read().splitlines()

        assert lines[0].startswith("| Attempt | Parent | Change and prediction |")
        assert len(lines[2:]) == len(report.log) == 2
        assert "| Refused: The file 'law/constitution.md' is frozen" in lines[2]
        assert "Accepted as V2" in lines[3]

        adopted = load_version(os.path.join(folder, "versions", "V2"))
        assert adopted.files[SKILL].endswith("knows: one")

        with open(os.path.join(folder, "RSI-REPORT.md"), encoding="utf-8") as file:
            assert "Accepted versions: V1 -> V2" in file.read()
    finally:
        shutil.rmtree(folder, ignore_errors=True)


async def test_should_tell_whether_the_second_improver_finds_a_verified_fix_the_first_does_not(log, teacher):
    # given: the first improver rewords, the second teaches; the second's own skill says so.
    parent = version()
    wordsmith = version("V1", files=[(SKILL, "Answer briefly."), ("improver/improve.md", "Reword the skill.")])
    tutor = version("V2", files=[(SKILL, "Answer briefly."), ("improver/improve.md", "Teach the failing case.")])

    async def propose(request, cancellation):
        if request.improver.files["improver/improve.md"] == "Teach the failing case.":
            return await teacher(request, cancellation)

        return Proposal("reword", "'one' passes", ["one"], "'one' still fails",
                        ProposalChange(write_files={SKILL: "Please answer."}))

    improvement = _improvement(log, _known("one")).on_propose(propose)

    # when
    trial = await improvement.trial(parent, wordsmith, tutor, [_known("one")])

    # then
    assert not trial.first.found_verified_fix
    assert trial.second.found_verified_fix
    assert trial.second_is_better
    assert not log.lines

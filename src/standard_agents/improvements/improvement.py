# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""Self-improvement as part of the agent (SPEC.md 4.16): give it practice and an exam, and ask it
to improve.

    agent = (StandardAgent()
             .brain(url, key, "LLooMA2.0")
             .skills("skills")
             .practice("cases/practice")    # what it learns from
             .exam("cases/exam"))           # what it never sees while learning

    improvement = await agent.recursive_improve(rounds=3)
    await improvement.save()
"""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from standard_agents.improvements.brokers.evaluations.evaluation_broker import SelfEvaluationBroker
from standard_agents.improvements.brokers.proposals.proposal_broker import AgentProposalBroker
from standard_agents.improvements.brokers.versions import self_version
from standard_agents.improvements.models.attempts import AttemptDecision
from standard_agents.improvements.models.evaluations import Evaluation
from standard_agents.improvements.models.exceptions import InvalidImprovementCoordinationException
from standard_agents.improvements.models.improvements import ImprovementLimits, ImprovementReport
from standard_agents.improvements.standard_improvement import StandardImprovement, describe, load_cases

if TYPE_CHECKING:
    from standard_agents.standard_agent import StandardAgent


@dataclass(frozen=True)
class ImprovementAnswer:
    """One case's answer before the improvement and after it. after and passed_after are None when
    the agent kept nothing. exam is True for a case the agent never saw while it learned."""

    case: str
    exam: bool
    before: str
    passed_before: bool
    after: str | None
    passed_after: bool | None


class Improvement:
    """What an agent's self-improvement did: whether it kept what it learned, what changed each
    round, and how it answered before and after."""

    def __init__(self, report: ImprovementReport, improved: bool, own_folders: Sequence[str]) -> None:
        self.report = report
        self.improved = improved
        self._own_folders = list(own_folders)
        self.answers = _answers(report, improved)
        self.summary = _summary(report, improved, self.answers)

    @property
    def version(self) -> str:
        """The version the agent runs now: V1 when it kept nothing."""
        return self.report.versions[-1].name if self.improved else self.report.versions[0].name

    @property
    def log(self) -> str:
        """The experiment log, one row per round (RSI-LOG.md's table)."""
        return describe(self.report)

    async def save(self, folder: str | None = None) -> bool:
        """Writes the improved skills over the skill folders the agent was given, or to folder,
        such as the project's own copy. Nothing is written when it did not improve."""
        if not self.improved:
            return False

        if folder is None:
            targets = self._own_folders
        elif len(self._own_folders) == 1:
            targets = [os.path.abspath(folder)]
        else:
            targets = [os.path.join(os.path.abspath(folder), str(number))
                       for number in range(1, len(self._own_folders) + 1)]

        await asyncio.to_thread(self._write, targets)

        return True

    def _write(self, targets: Sequence[str]) -> None:
        staging = os.path.join(tempfile.gettempdir(), "standard-agents-improvement", uuid.uuid4().hex)

        try:
            sources = self_version.write(self.report.versions[-1], staging)

            for source, target in zip(sources, targets):
                os.makedirs(target, exist_ok=True)
                kept = set(_markdown(source)) if os.path.isdir(source) else set()

                for stale in _markdown(target):
                    if stale not in kept:
                        os.remove(os.path.join(target, stale))

                for relative in kept:
                    destination = os.path.join(target, relative)
                    os.makedirs(os.path.dirname(destination), exist_ok=True)
                    shutil.copyfile(os.path.join(source, relative), destination)
        finally:
            shutil.rmtree(staging, ignore_errors=True)


async def improve(agent: StandardAgent, rounds: int, cancellation: asyncio.Event | None) -> Improvement:
    practice, exam = _validate(agent, rounds)
    own_folders = agent._skill_folders()

    report = await (StandardImprovement()
                    .agent(self_version.from_agent(agent))
                    .development_cases(load_cases(practice))
                    .reserved_cases(load_cases(exam))
                    .mutable(self_version.SKILLS_ENTRY)
                    .use_evaluator(SelfEvaluationBroker(agent))
                    .use_improver(AgentProposalBroker(brain_source=agent._brain_only))
                    .limits(ImprovementLimits(
                        max_attempts=rounds,
                        max_version=rounds + 1,
                        max_consecutive_without_acceptance=rounds))
                    .run(cancellation))

    improved = report.final_comparison is not None and report.final_comparison.confirmed

    if improved:
        last = report.versions[-1]
        adopted = os.path.join(tempfile.gettempdir(), "standard-agents-improvement", "adopted", last.identity)
        agent._replace_skill_folders(self_version.write(last, adopted), agent._memory_disabled)

    return Improvement(report, improved, own_folders)


def _validate(agent: StandardAgent, rounds: int) -> tuple[str, str]:
    if rounds < 1:
        raise InvalidImprovementCoordinationException(message="An agent improves in at least one round.")

    if not agent._skill_folders():
        raise InvalidImprovementCoordinationException(
            message='This agent has no skills folder to rewrite. Give it one with .skills("skills").')

    if agent._practice_path is None:
        raise InvalidImprovementCoordinationException(
            message='An agent learns from practice. Give it some with .practice("cases/practice").')

    if agent._exam_path is None:
        raise InvalidImprovementCoordinationException(
            message="An agent keeps what it learned only after an exam it never saw. "
                    'Give it one with .exam("cases/exam").')

    for folder in (agent._practice_path, agent._exam_path):
        if not os.path.isdir(folder):
            raise InvalidImprovementCoordinationException(message=f"There is no folder at {folder}.")

    return agent._practice_path, agent._exam_path


def _markdown(folder: str) -> Iterator[str]:
    for directory, _, names in os.walk(folder):
        for name in names:
            if name.endswith(".md"):
                yield os.path.relpath(os.path.join(directory, name), folder)


def _answers(report: ImprovementReport, improved: bool) -> list[ImprovementAnswer]:
    practice_after = None

    if improved:
        accepted = [record for record in report.log if record.accepted == report.versions[-1].name]
        practice_after = accepted[-1].evaluation if accepted else None

    comparison = report.final_comparison

    return [
        *_pair(report.baseline, practice_after, exam=False),
        *_pair(comparison.first if comparison else None,
               comparison.last if comparison and improved else None, exam=True)]


def _pair(before: Evaluation | None, after: Evaluation | None, exam: bool) -> Iterator[ImprovementAnswer]:
    if before is None or not before.runs:
        return

    later_cases = {case_run.case_name: case_run for case_run in after.runs[0].cases} if after and after.runs else {}

    for case_run in before.runs[0].cases:
        later = later_cases.get(case_run.case_name)

        yield ImprovementAnswer(
            case_run.case_name,
            exam,
            case_run.observation.answer,
            case_run.passed,
            later.observation.answer if later else None,
            later.passed if later else None)


def _summary(report: ImprovementReport, improved: bool, answers: Sequence[ImprovementAnswer]) -> str:
    first, last = report.versions[0].name, report.versions[-1].name

    if improved:
        lines = [f"Improved: {first} -> {last}. It passed the exam, so the agent now runs {last}."]
    elif len(report.versions) > 1:
        lines = [f"Not kept: it reached {last} on practice, but did not do better on the exam, "
                 f"so the agent stays {first}."]
    else:
        lines = [f"Not improved: no change it tried did better on practice, so the agent stays {first}."]

    if report.blocker is not None:
        lines.append(f"Stopped: {report.blocker}")

    if report.final_comparison is not None:
        total = sum(1 for answer in answers if answer.exam)
        lines.append(f"Exam: {len(report.final_comparison.first.held_cases)} of {total} before, "
                     f"{len(report.final_comparison.last.held_cases)} of {total} after.")

    lines += ["", "Rounds:"]

    for record in report.log:
        outcome = (f"kept as {record.accepted}" if record.decision is AttemptDecision.ACCEPTED
                   else f"{record.decision.value.lower()}: {record.evidence}")
        lines.append(f"{record.number}. {record.parent}: {record.change.strip() or '(no change proposed)'}")

        if record.evaluation is not None and record.evaluation.runs:
            lines.append("   Practice: " + ", ".join(
                f"{run.passed_count}/{len(run.cases)}" for run in record.evaluation.runs))

        lines.append(f"   {outcome}")

    lines += ["", "Before and after:"]

    for answer in answers:
        lines.append(f"- {answer.case}{' (exam)' if answer.exam else ''}")
        lines.append(f"  before {'pass' if answer.passed_before else 'fail'}: {_one_line(answer.before)}")

        if answer.after is not None:
            lines.append(f"  after  {'pass' if answer.passed_after else 'fail'}: {_one_line(answer.after)}")

    return "\n".join(lines) + "\n"


def _one_line(answer: str) -> str:
    flat = " ".join(answer.split())

    return flat if len(flat) <= 160 else flat[:157] + "..."

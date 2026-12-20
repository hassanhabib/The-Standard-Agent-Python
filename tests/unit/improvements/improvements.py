# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""What the self-improvement tests build from: a small agent as data, cases, and evaluations
written out run by run so a test reads as the table it is about."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import create_autospec

from standard_agents.brokers.loggings.logging_broker import LoggingBroker
from standard_agents.improvements.models.cases import ImprovementCase
from standard_agents.improvements.models.evaluations import CaseObservation, CaseRun, Evaluation, EvaluationRun
from standard_agents.improvements.models.versions import ImprovementVersion
from standard_agents.models.orchestrations.agents.agent_status import AgentStatus

DOCUMENT = (
    '{ "name": "desk", "brain": { "apiUrl": "http://localhost:11434/v1/", "model": "LLooMA2.0" }, '
    '"skills": "skills", "constitution": "law/constitution.md", "maxTurns": 4, '
    '"budget": { "maxTokens": 1000 }, "allowTools": ["calculator"], "requireApproval": ["refund"] }')


def logging_broker() -> LoggingBroker:
    return create_autospec(LoggingBroker, instance=True)


def version(name: str = "V1", document: str = DOCUMENT, files: list[tuple[str, str]] | None = None) -> ImprovementVersion:
    files = files or [("skills/answer.md", "Answer briefly."), ("law/constitution.md", "Never lie.")]

    return ImprovementVersion(name, None, document, dict(files))


def case(name: str, *must_contain: str) -> ImprovementCase:
    return ImprovementCase(name, f"prompt for {name}", answer_must_contain=list(must_contain))


def answered(answer: str, seconds: float = 1, tokens: int = 100) -> CaseObservation:
    return CaseObservation(answer, AgentStatus.RESPONDED, timedelta(seconds=seconds), tokens, [], 0)


def evaluation(name: str, *runs: list[tuple[str, bool, float, int]]) -> Evaluation:
    return Evaluation(name, name, [
        EvaluationRun([CaseRun(case_name, passed, answered("answer", seconds, tokens))
                       for case_name, passed, seconds, tokens in run])
        for run in runs])

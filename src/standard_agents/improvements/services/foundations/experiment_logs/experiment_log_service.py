# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from restfulsense import HttpRequestException
from xeption import Xeption

from standard_agents.brokers.loggings.logging_broker import LoggingBroker
from standard_agents.improvements.models.exceptions import (
    FailedExperimentLogDependencyException,
    FailedExperimentLogServiceException,
    InvalidExperimentLogException,
    ExperimentLogDependencyException,
    ExperimentLogServiceException,
    ExperimentLogValidationException)
from collections.abc import Callable

from standard_agents.improvements.brokers.experiment_logs.experiment_log_broker import ExperimentLogBroker
from standard_agents.improvements.models.attempts import AttemptRecord
from standard_agents.improvements.models.evaluations import Evaluation, EvaluationRun

HEADER = ("| Attempt | Parent | Change and prediction | Cases passed | Time | Tokens | Tool calls | Decision and evidence |\n"
          "| --- | --- | --- | --- | --- | --- | --- | --- |")


class ExperimentLogService:
    """The experiment log (SPEC.md 4.16): one row per attempt, appended, refused, rejected and
    inconclusive attempts included."""

    def __init__(self, *, experiment_log_broker: ExperimentLogBroker, logging_broker: LoggingBroker) -> None:
        self.experiment_log_broker = experiment_log_broker
        self.logging_broker = logging_broker

    async def add_attempt(self, record: AttemptRecord) -> AttemptRecord:
        async with _handling_exceptions(self.logging_broker):
            _validate_record(record)
            await self.experiment_log_broker.append_line(HEADER, row(record))

            return record


def row(record: AttemptRecord) -> str:
    evaluation = record.evaluation
    decision = (f"{record.decision.value}: {record.evidence}" if record.accepted is None
                else f"{record.decision.value} as {record.accepted}: {record.evidence}")

    cells = [
        str(record.number),
        record.parent,
        f"{record.change} Prediction: {record.prediction}",
        _per_run(evaluation, lambda run: f"{run.passed_count}/{len(run.cases)}"),
        _per_run(evaluation, lambda run: f"{run.elapsed.total_seconds():.1f}s"),
        _per_run(evaluation, lambda run: f"{run.tokens:,}"),
        _per_run(evaluation, lambda run: str(run.tool_calls)),
        decision
    ]

    return "| " + " | ".join(_cell(cell) for cell in cells) + " |"


def _per_run(evaluation: Evaluation | None, render: Callable[[EvaluationRun], str]) -> str:
    if evaluation is None or not evaluation.runs:
        return "-"

    return ", ".join(render(run) for run in evaluation.runs)


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _validate_record(record: AttemptRecord | None) -> None:
    if record is None:
        raise InvalidExperimentLogException(message="The attempt to record is required.")

    if record.number < 1:
        raise InvalidExperimentLogException(message="Attempts are numbered from 1.")

    if not record.parent or record.parent.isspace():
        raise InvalidExperimentLogException(message="An attempt names the version it started from.")

    if not record.evidence or record.evidence.isspace():
        raise InvalidExperimentLogException(message="An attempt records the evidence for its decision.")


@asynccontextmanager
async def _handling_exceptions(logging_broker: LoggingBroker) -> AsyncIterator[None]:
    try:
        yield
    except InvalidExperimentLogException as invalid_exception:
        raise await _logged(logging_broker, ExperimentLogValidationException(
            message="Experiment log validation error occurred, fix the error and try again.",
            inner_exception=invalid_exception))
    except (OSError, HttpRequestException) as exception:
        raise await _logged(logging_broker, ExperimentLogDependencyException(
            message="Experiment log dependency error occurred, contact support.",
            inner_exception=FailedExperimentLogDependencyException(
                message="Failed experiment log dependency error occurred, contact support.",
                inner_exception=exception)))
    except (Xeption, asyncio.CancelledError, TimeoutError):
        raise
    except Exception as exception:
        raise await _logged(logging_broker, ExperimentLogServiceException(
            message="Experiment log service error occurred, contact support.",
            inner_exception=FailedExperimentLogServiceException(
                message="Failed experiment log service error occurred, contact support.",
                inner_exception=exception)))


async def _logged(logging_broker: LoggingBroker, exception: Xeption) -> Xeption:
    await logging_broker.log_error(exception)

    return exception

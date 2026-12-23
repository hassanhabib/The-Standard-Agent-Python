# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from xeption import Xeption

from standard_agents.brokers.loggings.logging_broker import LoggingBroker
from standard_agents.improvements.models.exceptions import (
    ExperimentLogDependencyException,
    ExperimentLogServiceException,
    ExperimentLogValidationException,
    SnapshotDependencyException,
    SnapshotServiceException,
    SnapshotValidationException,
    FailedHistoryOrchestrationServiceException,
    InvalidHistoryOrchestrationException,
    HistoryOrchestrationDependencyException,
    HistoryOrchestrationDependencyValidationException,
    HistoryOrchestrationServiceException,
    HistoryOrchestrationValidationException)
from standard_agents.improvements.models.attempts import AttemptRecord
from standard_agents.improvements.models.versions import ImprovementVersion
from standard_agents.improvements.services.foundations.experiment_logs.experiment_log_service import ExperimentLogService
from standard_agents.improvements.services.foundations.snapshots.snapshot_service import SnapshotService


class HistoryOrchestrationService:
    """What the run keeps: the versions it accepted and the record of every attempt (SPEC.md
    4.16). A version is activated by saving it and loading it back, and the next improver is
    composed only from a version whose loaded identity is the identity that was accepted."""

    def __init__(
            self,
            *,
            experiment_log_service: ExperimentLogService,
            snapshot_service: SnapshotService,
            logging_broker: LoggingBroker) -> None:

        self.experiment_log_service = experiment_log_service
        self.snapshot_service = snapshot_service
        self.logging_broker = logging_broker

    async def activate_version(self, version: ImprovementVersion) -> ImprovementVersion:
        async with _handling_exceptions(self.logging_broker):
            saved = await self.snapshot_service.save_version(version)
            loaded = await self.snapshot_service.retrieve_version(saved.name)

            if loaded.identity != saved.identity:
                raise InvalidHistoryOrchestrationException(
                    message=f"The version loaded as '{saved.name}' is not the version that was accepted.")

            return loaded

    async def record_attempt(self, record: AttemptRecord) -> AttemptRecord:
        async with _handling_exceptions(self.logging_broker):
            return await self.experiment_log_service.add_attempt(record)


@asynccontextmanager
async def _handling_exceptions(logging_broker: LoggingBroker) -> AsyncIterator[None]:
    try:
        yield
    except InvalidHistoryOrchestrationException as invalid_exception:
        raise await _logged(logging_broker, HistoryOrchestrationValidationException(
            message="History orchestration validation error occurred, fix the error and try again.",
            inner_exception=invalid_exception))
    except (ExperimentLogValidationException, SnapshotValidationException) as exception:
        raise await _logged(logging_broker, HistoryOrchestrationDependencyValidationException(
            message="History orchestration dependency validation error occurred, fix the error and try again.",
            inner_exception=exception.inner_exception or exception))
    except (ExperimentLogDependencyException, ExperimentLogServiceException, SnapshotDependencyException, SnapshotServiceException) as exception:
        raise await _logged(logging_broker, HistoryOrchestrationDependencyException(
            message="History orchestration dependency error occurred, contact support.",
            inner_exception=exception.inner_exception or exception))
    except (Xeption, asyncio.CancelledError, TimeoutError):
        raise
    except Exception as exception:
        raise await _logged(logging_broker, HistoryOrchestrationServiceException(
            message="History orchestration service error occurred, contact support.",
            inner_exception=FailedHistoryOrchestrationServiceException(
                message="Failed history orchestration service error occurred, contact support.",
                inner_exception=exception)))


async def _logged(logging_broker: LoggingBroker, exception: Xeption) -> Xeption:
    await logging_broker.log_error(exception)

    return exception

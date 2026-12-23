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
    FailedRequiredTestDependencyException,
    FailedRequiredTestServiceException,
    InvalidRequiredTestException,
    RequiredTestDependencyException,
    RequiredTestServiceException,
    RequiredTestValidationException)
from standard_agents.improvements.brokers.required_tests.required_test_broker import RequiredTestBroker
from standard_agents.improvements.models.versions import ImprovementVersion


class RequiredTestService:
    """The host's required tests (SPEC.md 4.16). A candidate that fails them is rejected whatever
    its score; a suite that cannot be run is a dependency failure, never a pass."""

    def __init__(self, *, required_test_broker: RequiredTestBroker, logging_broker: LoggingBroker) -> None:
        self.required_test_broker = required_test_broker
        self.logging_broker = logging_broker

    async def run_required_tests(
            self, version: ImprovementVersion, cancellation: asyncio.Event | None = None) -> bool:

        async with _handling_exceptions(self.logging_broker):
            if version is None:
                raise InvalidRequiredTestException(message="The version to test is required.")

            return await self.required_test_broker.run_required_tests(version, cancellation)


@asynccontextmanager
async def _handling_exceptions(logging_broker: LoggingBroker) -> AsyncIterator[None]:
    try:
        yield
    except InvalidRequiredTestException as invalid_exception:
        raise await _logged(logging_broker, RequiredTestValidationException(
            message="Required test validation error occurred, fix the error and try again.",
            inner_exception=invalid_exception))
    except (OSError, HttpRequestException) as exception:
        raise await _logged(logging_broker, RequiredTestDependencyException(
            message="Required test dependency error occurred, contact support.",
            inner_exception=FailedRequiredTestDependencyException(
                message="Failed required test dependency error occurred, contact support.",
                inner_exception=exception)))
    except (Xeption, asyncio.CancelledError, TimeoutError):
        raise
    except Exception as exception:
        raise await _logged(logging_broker, RequiredTestServiceException(
            message="Required test service error occurred, contact support.",
            inner_exception=FailedRequiredTestServiceException(
                message="Failed required test service error occurred, contact support.",
                inner_exception=exception)))


async def _logged(logging_broker: LoggingBroker, exception: Xeption) -> Xeption:
    await logging_broker.log_error(exception)

    return exception

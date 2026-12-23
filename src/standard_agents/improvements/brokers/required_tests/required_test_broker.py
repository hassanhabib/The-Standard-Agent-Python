# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable

from standard_agents.improvements.models.versions import ImprovementVersion


class RequiredTestBroker(ABC):
    @abstractmethod
    async def run_required_tests(
            self, version: ImprovementVersion, cancellation: asyncio.Event | None) -> bool:
        ...


class NoRequiredTestBroker(RequiredTestBroker):
    """No required tests were configured: there is nothing to fail."""

    async def run_required_tests(
            self, version: ImprovementVersion, cancellation: asyncio.Event | None) -> bool:
        return True


class DelegateRequiredTestBroker(RequiredTestBroker):
    def __init__(
            self,
            run: Callable[[ImprovementVersion, asyncio.Event | None], Awaitable[bool]]) -> None:
        self._run = run

    async def run_required_tests(
            self, version: ImprovementVersion, cancellation: asyncio.Event | None) -> bool:
        return await self._run(version, cancellation)

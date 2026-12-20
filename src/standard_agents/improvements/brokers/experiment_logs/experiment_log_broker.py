# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import asyncio
import os
from abc import ABC, abstractmethod


class ExperimentLogBroker(ABC):
    @abstractmethod
    async def append_line(self, header: str, line: str) -> None:
        """Appends one line; a log that does not exist yet is started with the header first."""


class InMemoryExperimentLogBroker(ExperimentLogBroker):
    def __init__(self) -> None:
        self.lines: list[str] = []

    async def append_line(self, header: str, line: str) -> None:
        if not self.lines:
            self.lines.append(header)

        self.lines.append(line)


class MarkdownExperimentLogBroker(ExperimentLogBroker):
    """RSI-LOG.md: one Markdown table row per attempt, appended, never rewritten (SPEC.md 4.16)."""

    def __init__(self, path: str) -> None:
        self._path = os.path.abspath(path)
        self._lock = asyncio.Lock()

    async def append_line(self, header: str, line: str) -> None:
        async with self._lock:
            os.makedirs(os.path.dirname(self._path), exist_ok=True)
            is_new = not os.path.exists(self._path)

            with open(self._path, "a", encoding="utf-8") as file:
                if is_new:
                    file.write(header + "\n")

                file.write(line + "\n")

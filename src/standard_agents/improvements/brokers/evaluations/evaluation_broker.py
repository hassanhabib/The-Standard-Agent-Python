# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from datetime import timedelta

from standard_agents.improvements.brokers.versions.materialized_version import MaterializedVersion
from standard_agents.improvements.models.cases import ImprovementCase
from standard_agents.improvements.models.evaluations import CaseObservation
from standard_agents.improvements.models.versions import ImprovementVersion
from standard_agents.models.clients.agents.agent_signal_kind import AgentSignalKind
from standard_agents.standard_agent import StandardAgent


class EvaluationBroker(ABC):
    @abstractmethod
    async def run_case(
            self,
            version: ImprovementVersion,
            improvement_case: ImprovementCase,
            cancellation: asyncio.Event | None) -> CaseObservation:
        ...


class DelegateEvaluationBroker(EvaluationBroker):
    def __init__(
            self,
            run: Callable[[ImprovementVersion, ImprovementCase, asyncio.Event | None], Awaitable[CaseObservation]]) -> None:
        self._run = run

    async def run_case(
            self,
            version: ImprovementVersion,
            improvement_case: ImprovementCase,
            cancellation: asyncio.Event | None) -> CaseObservation:
        return await self._run(version, improvement_case, cancellation)


class AgentEvaluationBroker(EvaluationBroker):
    """The built-in evaluator: every case runs on a FRESH agent composed from the version's
    snapshot, in its own folder, so no case sees what another case or another version left behind
    (SPEC.md 4.16). It reads what the loop already says: tokens from the usage event (4.14.1),
    acts from the signals (4.14.2). Host code (tools) is composed on top, as beside a document."""

    def __init__(self, compose: Callable[[StandardAgent], StandardAgent] | None = None) -> None:
        self._compose = compose or (lambda agent: agent)

    async def run_case(
            self,
            version: ImprovementVersion,
            improvement_case: ImprovementCase,
            cancellation: asyncio.Event | None) -> CaseObservation:

        with MaterializedVersion.create(version) as materialized:
            agent = self._compose(StandardAgent.from_json(materialized.document))
            observation = await observe(agent, improvement_case.prompt, cancellation)
            await agent.aclose()

            return observation


async def observe(
        agent: StandardAgent,
        prompt: str,
        cancellation: asyncio.Event | None) -> CaseObservation:
    """One case run on the streamed door, read from what the loop already says: tokens from the
    usage event (4.14.1), acts from the signals (4.14.2)."""
    started = time.perf_counter()
    stream = agent.run_stream(prompt, cancellation=cancellation)
    tokens = 0
    failed_calls = 0
    tool_calls: list[str] = []

    async for stream_event in stream:
        if stream_event.usage is not None:
            tokens = stream_event.usage.total_tokens

        signal = stream_event.signal

        if signal is None:
            continue

        if signal.kind is AgentSignalKind.TOOL_STARTED:
            tool_calls.extend(signal.subjects)
        elif signal.kind in (AgentSignalKind.TOOL_DENIED, AgentSignalKind.APPROVAL_REQUIRED):
            failed_calls += max(1, len(signal.subjects))

    return CaseObservation(
        stream.outcome.result,
        stream.outcome.status,
        timedelta(seconds=time.perf_counter() - started),
        tokens,
        tool_calls,
        failed_calls)


class SelfEvaluationBroker(EvaluationBroker):
    """The evaluator for an agent that improves itself (SPEC.md 4.16): the agent itself runs the
    case, on the version's skill folders and without its memory, so no case leaves anything behind
    for the next. Its brain, tools, guardians and limits are its own and stay as they are. Its own
    folders and memory are put back after every case, whatever the case did."""

    def __init__(self, agent: StandardAgent) -> None:
        self._agent = agent
        self._gate = asyncio.Lock()

    async def run_case(
            self,
            version: ImprovementVersion,
            improvement_case: ImprovementCase,
            cancellation: asyncio.Event | None) -> CaseObservation:
        from standard_agents.improvements.brokers.versions.self_version import folders

        async with self._gate:
            own_folders = self._agent._skill_folders()
            own_memory_disabled = self._agent._memory_disabled

            try:
                with MaterializedVersion.create(version) as materialized:
                    self._agent._replace_skill_folders(folders(version, materialized.root), True)

                    return await observe(self._agent, improvement_case.prompt, cancellation)
            finally:
                self._agent._replace_skill_folders(own_folders, own_memory_disabled)

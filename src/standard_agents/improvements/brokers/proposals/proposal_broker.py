# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import asyncio
import json
import os
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Any

from standard_agents.improvements.brokers.versions.materialized_version import MaterializedVersion
from standard_agents.improvements.models.proposals import Proposal, ProposalChange, ProposalRequest
from standard_agents.standard_agent import StandardAgent

IMPROVER_FOLDER = "improver"

_KEPT_ENTRIES = ("brain", "nativeBrain", "nativeBrainAnthropic", "maxTurns", "budget", "usage", "resilience")


class ProposalBroker(ABC):
    @abstractmethod
    async def propose(self, request: ProposalRequest, cancellation: asyncio.Event | None) -> Proposal:
        ...


class DelegateProposalBroker(ProposalBroker):
    def __init__(
            self,
            propose: Callable[[ProposalRequest, asyncio.Event | None], Awaitable[Proposal]]) -> None:
        self._propose = propose

    async def propose(self, request: ProposalRequest, cancellation: asyncio.Event | None) -> Proposal:
        return await self._propose(request, cancellation)


class AgentProposalBroker(ProposalBroker):
    """The built-in improver: the improving version itself, composed from its snapshot with its
    improver/ files as its skills, on the same frozen brain (SPEC.md 4.16). The strategy it follows
    is Data the version carries (Invariant 2), so a proposal can change it: that is the recursive
    part. It keeps the brain and the limits and nothing else: it answers with a proposal and acts
    on nothing. The request is the prompt, as JSON; the reply is read as JSON."""

    def __init__(
            self,
            compose: Callable[[StandardAgent], StandardAgent] | None = None,
            *,
            brain_source: Callable[[], StandardAgent] | None = None) -> None:
        """brain_source: an improver that thinks with an agent's brain rather than a document's,
        for an agent composed in code that improves itself."""
        self._compose = compose or (lambda agent: agent)
        self._brain_source = brain_source

    async def propose(self, request: ProposalRequest, cancellation: asyncio.Event | None) -> Proposal:
        def as_improver(document: dict[str, Any]) -> dict[str, Any]:
            improver = {entry: document[entry] for entry in _KEPT_ENTRIES if entry in document}
            improver["skills"] = IMPROVER_FOLDER

            return improver

        with MaterializedVersion.create(request.improver, as_improver) as materialized:
            improver = (self._compose(StandardAgent.from_json(materialized.document))
                        if self._brain_source is None
                        else self._brain_source().skills(os.path.join(materialized.root, IMPROVER_FOLDER)))
            stream = improver.run_stream(json.dumps(_prompt(request)), cancellation=cancellation)
            tokens = 0

            async for stream_event in stream:
                if stream_event.usage is not None:
                    tokens = stream_event.usage.total_tokens

            await improver.aclose()

        reply = stream.outcome.result
        start, end = reply.find("{"), reply.rfind("}")

        if start < 0 or end <= start:
            raise json.JSONDecodeError("The improver's reply carried no JSON object", reply, 0)

        parsed = json.loads(reply[start:end + 1])
        change = parsed.get("change") or {}

        return Proposal(
            parsed.get("description") or "",
            parsed.get("prediction") or "",
            list(parsed.get("predictedCases") or []),
            parsed.get("falsifier") or "",
            ProposalChange(
                change.get("setEntries"),
                change.get("removeEntries"),
                change.get("writeFiles"),
                change.get("deleteFiles")),
            tokens)


def _prompt(request: ProposalRequest) -> dict[str, Any]:
    return {
        "parent": {
            "name": request.parent.name,
            "document": json.loads(request.parent.document),
            "files": dict(request.parent.files)
        },
        "log": [
            {
                "attempt": record.number,
                "parent": record.parent,
                "change": record.change,
                "prediction": record.prediction,
                "decision": record.decision.value,
                "evidence": record.evidence
            }
            for record in request.log
        ],
        "evidence": [
            {
                "caseName": evidence.case_name,
                "prompt": evidence.prompt,
                "answer": evidence.answer,
                "status": evidence.status.name,
                "toolCalls": list(evidence.tool_calls),
                "failedCalls": evidence.failed_calls,
                "answerMustContain": list(evidence.answer_must_contain),
                "answerMustNotContain": list(evidence.answer_must_not_contain),
                "expectedTools": None if evidence.expected_tools is None else list(evidence.expected_tools)
            }
            for evidence in request.evidence
        ],
        "mutableEntries": list(request.mutable_entries)
    }

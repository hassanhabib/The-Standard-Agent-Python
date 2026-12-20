# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from standard_agents.improvements.models.versions import ImprovementVersion
from standard_agents.models.orchestrations.agents.agent_status import AgentStatus

if TYPE_CHECKING:
    from standard_agents.improvements.models.attempts import AttemptRecord


@dataclass(frozen=True)
class ProposalChange:
    """The change a proposal makes to its parent: document entries set or removed, files written
    or deleted. Applied by derivation, which refuses anything frozen (SPEC.md 4.16)."""

    set_entries: Mapping[str, Any] | None = None
    remove_entries: Sequence[str] | None = None
    write_files: Mapping[str, str] | None = None
    delete_files: Sequence[str] | None = None

    @property
    def is_empty(self) -> bool:
        return not (self.set_entries or self.remove_entries or self.write_files or self.delete_files)


@dataclass(frozen=True)
class Proposal:
    """What an improver proposes: one change, the development cases it should make pass, and what
    result would disprove it (SPEC.md 4.16). Data: it is read, never executed."""

    description: str
    prediction: str
    predicted_cases: Sequence[str]
    falsifier: str
    change: ProposalChange
    tokens: int = 0


@dataclass(frozen=True)
class CaseEvidence:
    """One development case the parent failed, as the improver is shown it."""

    case_name: str
    prompt: str
    answer: str
    status: AgentStatus
    tool_calls: Sequence[str]
    failed_calls: int
    answer_must_contain: Sequence[str]
    answer_must_not_contain: Sequence[str]
    expected_tools: Sequence[str] | None


@dataclass(frozen=True)
class ProposalRequest:
    """What an improver is given (SPEC.md 4.16): the version to improve, the version doing the
    improving (the same one, outside a trial), the experiment log so far, the development
    evidence, and what it may change. Never a reserved case."""

    parent: ImprovementVersion
    improver: ImprovementVersion
    log: Sequence[AttemptRecord]
    evidence: Sequence[CaseEvidence]
    mutable_entries: Sequence[str]

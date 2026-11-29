# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from dataclasses import dataclass

from standard_agents.models.clients.agents.agent_signal_kind import AgentSignalKind


@dataclass(frozen=True)
class AgentSignal:
    """What the loop decided, at the moment it decided it (SPEC.md 4.14.2).

    Carried on a Status event beside its prose, for a consumer that is not a person: a sentence
    can be reworded in any release, and a decision that was never voiced cannot be parsed at
    all. Observability only: a signal never carries a value redaction withheld, never enters
    the answer, the observations or the session, and never changes what the loop does.
    """

    kind: AgentSignalKind

    # What it concerns: the sources recalled, the tools offered, the tool acted on, the labels
    # redacted. Empty when the kind names its subject.
    subjects: tuple[str, ...] = ()

    # The model-minted call id, on the tool kinds and APPROVAL_REQUIRED, when the call had one.
    call_id: str | None = None

    # On TOOL_DENIED: perimeter, policy, selection or unknown.
    reason: str | None = None

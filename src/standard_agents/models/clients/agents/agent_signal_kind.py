# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from enum import Enum


class AgentSignalKind(Enum):
    """The loop's decisions, in a closed vocabulary (SPEC.md 4.14.2).

    The value is the name the specification gives each kind, so a consumer reading a signal off
    the wire reads the same word in every implementation.
    """

    # Data: a source contributed to this turn's context.
    RECALLED = "Recalled"

    # The gate let the request in.
    GATE_ACCEPTED = "GateAccepted"

    # The gate refused it (SPEC.md 4.2).
    GATE_REFUSED = "GateRefused"

    # Values were tokenized before the Brain saw them (SPEC.md 4.6).
    REDACTED = "Redacted"

    # The judge approved the draft.
    JUDGE_ACCEPTED = "JudgeAccepted"

    # The judge sent the draft back, or refused after its retries.
    JUDGE_REJECTED = "JudgeRejected"

    # The draft failed its declared contract and is being revised (SPEC.md 4.2).
    CONTRACT_REJECTED = "ContractRejected"

    # The final draft was not a decision: no words and no call, or cut off at the output
    # limit; it is being revised (SPEC.md 6.2).
    NON_DECISION = "NonDecision"

    # The tools this turn offers the Brain, after selection and the perimeter.
    TOOLS_OFFERED = "ToolsOffered"

    # A tool the Brain asked for was not allowed to run.
    TOOL_DENIED = "ToolDenied"

    # An act is held for a person (SPEC.md 4.9).
    APPROVAL_REQUIRED = "ApprovalRequired"

    # An act began.
    TOOL_STARTED = "ToolStarted"

    # An act returned.
    TOOL_COMPLETED = "ToolCompleted"

    # The run stopped at its budget (SPEC.md 4.10).
    BUDGET_EXCEEDED = "BudgetExceeded"

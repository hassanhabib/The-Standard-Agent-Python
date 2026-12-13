# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""Why a run stopped at a turn boundary, in the words and the codes the caller is given.

Exhaustion and cancellation are reported distinguishably from a refusal (SPEC.md 4.10): a caller
that cannot tell "I will not" from "I ran out" cannot decide whether to retry, and a cancelled
run's result is not an answer.
"""

from collections.abc import Sequence

from standard_agents.models.clients.agents.agent_failure import AgentFailure
from standard_agents.models.clients.agents.agent_failure_category import AgentFailureCategory
from standard_agents.models.clients.agents.agent_failure_codes import AgentFailureCodes
from standard_agents.models.clients.agents.agent_signal import AgentSignal
from standard_agents.models.clients.agents.agent_signal_kind import AgentSignalKind

CANCELLED_MESSAGE = "The request was cancelled before it completed."

TOKEN_BUDGET_MESSAGE = (
    "The token budget for this request was exhausted before it completed.")

COST_BUDGET_MESSAGE = (
    "The cost budget for this request was exhausted before it completed.")

TIME_BUDGET_MESSAGE = (
    "The time budget for this request was exhausted before it completed.")

_BUDGET_MESSAGES = (TOKEN_BUDGET_MESSAGE, COST_BUDGET_MESSAGE, TIME_BUDGET_MESSAGE)


# Which budget ran out, as a BudgetExceeded signal names it (SPEC.md 4.14.2).
_EXCEEDED_BUDGETS = {
    TOKEN_BUDGET_MESSAGE: "tokens",
    COST_BUDGET_MESSAGE: "cost",
    TIME_BUDGET_MESSAGE: "time"}


def budget_exceeded(stopped_because: str) -> AgentSignal | None:
    """The signal a stop carries when a budget ran out, naming which, and None otherwise.

    A cancellation, a run going in circles and an exhausted turn cap are stops too, and none of
    them is a budget.
    """
    budget = _EXCEEDED_BUDGETS.get(stopped_because)

    return AgentSignal(AgentSignalKind.BUDGET_EXCEEDED, (budget,)) if budget else None


def circles_message(identical_call_limit: int) -> str:
    """What a run that kept asking for an act the ledger already answered says (SPEC.md 4.10)."""
    return f"{_circles_sentence(identical_call_limit)}; nothing was delivered."


def circles_message_after_changes(identical_call_limit: int) -> str:
    """The same stop after a change, where "nothing was delivered" would be false (v1.22)."""
    return f"{_circles_sentence(identical_call_limit)}."


def _circles_sentence(identical_call_limit: int) -> str:
    return (
        f"I asked for the same thing {identical_call_limit} times and stopped: the run was going "
        "in circles, so it ended rather than spend the rest of its turns the same way")


def stopped_failure(
        stopped_because: str,
        result: str,
        going_in_circles_messages: Sequence[str]) -> AgentFailure | None:
    """Which kind of stop it was, as a code for the caller that switches on codes.

    The message is the whole result the run carries, so a caller reading either one is told the
    same thing (SPEC.md 3.6, v1.14).
    """
    if stopped_because in going_in_circles_messages:
        return AgentFailure(
            AgentFailureCategory.SERVICE, AgentFailureCodes.GOING_IN_CIRCLES, result)

    if stopped_because == CANCELLED_MESSAGE:
        return AgentFailure(AgentFailureCategory.SERVICE, AgentFailureCodes.CANCELLED, result)

    if stopped_because in _BUDGET_MESSAGES:
        return AgentFailure(
            AgentFailureCategory.SERVICE, AgentFailureCodes.BUDGET_EXHAUSTED, result)

    return None

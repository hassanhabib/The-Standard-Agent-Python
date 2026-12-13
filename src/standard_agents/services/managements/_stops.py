# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""A stop said in one piece (SPEC.md 3.6, 4.10, v1.22): why, what compensation left, what was done.

What was done is read from the record of performed effects, never from the Brain: a run that
wrote a file and lost its model afterwards still wrote the file, and the run is what remembers
that. Each standing change once, as the tool and the scope it named, the name alone when it
named none, never the arguments and never the output, which may hold what the run was protected
from saying (SPEC.md 4.9).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from standard_agents.models.clients.agents.agent_failure import AgentFailure
from standard_agents.models.clients.agents.agent_failure_category import AgentFailureCategory
from standard_agents.models.clients.agents.agent_failure_codes import AgentFailureCodes
from standard_agents.models.loggings.agent_run import AgentRun
from standard_agents.models.orchestrations.effects.compensation_outcome import CompensationOutcome
from standard_agents.models.orchestrations.effects.risk_level import RiskLevel
from xeption import Xeption

_WHAT_WAS_DONE_PREFIX = "What was done: "


@dataclass(frozen=True)
class Unwinding:
    """What compensation left behind, as the caller is told it and as the record keeps it.

    The outcomes are positional against the performed effects, newest first, because Direction
    unwinds in reverse order (SPEC.md 4.9).
    """

    report: str
    outcomes: tuple[CompensationOutcome, ...]


NOTHING_UNWOUND = Unwinding("", ())


def stop_result(stopped_because: str, unwound: str, what_was_done: str) -> str:
    return " ".join(part for part in (stopped_because, unwound, what_was_done) if part)


def run_performed_a_change() -> bool:
    """Whether this run changed anything: a performed effect that is not SAFE."""
    run = AgentRun.current()

    if run is None:
        return False

    return any(effect.risk_level is not RiskLevel.SAFE for effect in run.performed_effects)


def what_was_done(unwinding: Unwinding) -> str:
    """The standing changes, or "" when the run changed nothing (or everything was undone)."""
    run = AgentRun.current()
    performed = run.performed_effects if run is not None else ()
    changes: list[str] = []

    for index, effect in enumerate(performed):
        if effect.risk_level is RiskLevel.SAFE:
            continue

        if _was_undone(unwinding.outcomes, len(performed), index):
            continue

        changes.append(
            effect.tool_name if not effect.scope.strip() else f"{effect.tool_name} {effect.scope}")

    return f"{_WHAT_WAS_DONE_PREFIX}{'; '.join(changes)}." if changes else ""


def _was_undone(outcomes: Sequence[CompensationOutcome], performed_count: int, index: int) -> bool:
    reversed_index = performed_count - 1 - index

    return 0 <= reversed_index < len(outcomes) and outcomes[reversed_index].undone


def faulted_failure(mapped: Exception, result: str) -> AgentFailure:
    """The failure a fault becomes when it ends a run that changed something (SPEC.md 4.10).

    The category every layer already chose, the code a caller switches on, and the message the
    stop carries.
    """
    category = category_of(mapped)

    code = (
        AgentFailureCodes.DEPENDENCY_FAILED
        if category in (AgentFailureCategory.DEPENDENCY, AgentFailureCategory.DEPENDENCY_VALIDATION)
        else AgentFailureCodes.RUN_FAILED)

    return AgentFailure(category, code, result)


def category_of(mapped: Exception) -> AgentFailureCategory:
    name = type(mapped).__name__

    if name.endswith("DependencyValidationException"):
        return AgentFailureCategory.DEPENDENCY_VALIDATION

    if name.endswith("ValidationException"):
        return AgentFailureCategory.VALIDATION

    if name.endswith("DependencyException"):
        return AgentFailureCategory.DEPENDENCY

    return AgentFailureCategory.SERVICE


def deepest_own_message_of(mapped: Exception) -> str:
    """The most specific sentence of the agent's own ("the brain answered 503"), never native text."""
    message = mapped.message if isinstance(mapped, Xeption) else "The run failed."
    inner = mapped.inner_exception if isinstance(mapped, Xeption) else None

    while isinstance(inner, Xeption):
        message = inner.message
        inner = inner.inner_exception

    return message

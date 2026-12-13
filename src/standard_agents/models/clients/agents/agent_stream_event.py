# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from dataclasses import dataclass, field

from standard_agents.models.clients.agents.agent_failure import AgentFailure
from standard_agents.models.clients.agents.agent_signal import AgentSignal
from standard_agents.models.clients.agents.agent_stream_event_type import AgentStreamEventType
from standard_agents.models.foundations.usages.agent_usage import AgentUsage


@dataclass(frozen=True)
class AgentStreamEvent:
    type: AgentStreamEventType
    content: str

    # The run's usage so far, on a USAGE event, and nothing on every other kind. Carried whole
    # rather than only as the number in content, because a count is either reported or
    # estimated (SPEC.md 3.4) and the text cannot say which.
    usage: AgentUsage | None = field(default=None, kw_only=True)

    # What the loop decided, on a STATUS event that marks a decision, and nothing otherwise
    # (SPEC.md 4.14.2). The content stays the prose it always was; the signal is the same moment
    # as data, for a consumer that is not a person.
    signal: AgentSignal | None = field(default=None, kw_only=True)

    # Why the run stopped, on the one STATUS event that reports a stop, and None on every other
    # event (SPEC.md 3.6, 4.14, v1.22): the same record the outcome carries, so an exposer that
    # reads the stream can end it with the error the stop is, and a consumer can switch on the code.
    failure: AgentFailure | None = field(default=None, kw_only=True)

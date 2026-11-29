# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""What a model call's redaction tokenized, said by label and never by value (SPEC.md 4.14.2).

Shared by the two redacting Brain decorators, the text one and the native one, so both say the
same thing for the same vault.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from standard_agents.models.clients.agents.agent_signal import AgentSignal
from standard_agents.models.clients.agents.agent_signal_kind import AgentSignalKind
from standard_agents.models.loggings.agent_run import AgentRun

# The shape the rule redaction mints: {{LABEL_n}}.
_LABELED_TOKEN = re.compile(r"\{\{(.+)_\d+\}\}")

# What a token of any other shape is reported as. A custom redaction may mint a token that
# carries its value, so a token it cannot read as a label is never repeated.
_UNLABELED = "REDACTED"


async def signal_redacted(vault: Mapping[str, str]) -> None:
    """Say which kinds of value this call tokenized, when it tokenized anything.

    Each label once, in the order first seen. Only the tokens are read, never the values they
    stand for: a value the redaction withheld from the Brain must not reach the stream.
    """
    run = AgentRun.current()

    if run is None or not vault:
        return

    labels = tuple(dict.fromkeys(_label_of(token) for token in vault))

    await run.signal(
        f"redacted: {', '.join(labels)}",
        AgentSignal(AgentSignalKind.REDACTED, labels))


def _label_of(token: str) -> str:
    labeled = _LABELED_TOKEN.fullmatch(token)

    return labeled.group(1) if labeled is not None else _UNLABELED

# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True)
class SignalExpectation:
    """One signal a vector's streamed run must carry (SPEC.md 4.14.2).

    The kind is the specification's name for it. Every other field is optional and checked only
    when written: subjects must then equal exactly, reason must match, and has_call_id says
    whether the signal carries the model-minted call id.
    """

    REJECTS_UNKNOWN_PROPERTIES: ClassVar[bool] = True

    kind: str
    subjects: list[str] | None = None
    reason: str | None = None
    has_call_id: bool | None = None

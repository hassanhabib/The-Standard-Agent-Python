# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class ImprovementCase:
    """A prompt and what a good agent does with it, scored deterministically (SPEC.md 4.16). A
    case passes when the run responded and every expectation it carries holds. expected_tools
    means exactly these tools, no more and no fewer; None checks nothing."""

    name: str
    prompt: str
    answer_must_contain: Sequence[str] | None = None
    answer_must_not_contain: Sequence[str] | None = None
    expected_tools: Sequence[str] | None = None

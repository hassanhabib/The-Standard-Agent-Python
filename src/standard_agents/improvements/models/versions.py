# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

# The only document entries a candidate may change (SPEC.md 4.16). Everything else is frozen: the
# brain and its inference settings, the guardians, the perimeter, the limits, observation, the
# agent's name, and any entry a later version of the document adds, because an entry nobody
# decided to open is closed. A host may narrow this list and never widen it.
MUTABLE_ENTRIES: tuple[str, ...] = (
    "description", "skills", "knowledge", "consumption", "citeKnowledge")


@dataclass(frozen=True)
class ImprovementVersion:
    """One version of an agent, as data (SPEC.md 4.16): its composition document and every file
    the version carries, its skills and its improver's skills among them. A version never changes;
    a change makes a new one."""

    name: str
    parent: str | None
    document: str
    files: Mapping[str, str]

    # A hash over the document and every file: two versions with the same identity are the same
    # agent. Assigned when the version is saved.
    identity: str = field(default="", kw_only=True)

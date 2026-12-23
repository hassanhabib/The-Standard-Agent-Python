# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""An agent composed in code, as a version (SPEC.md 4.16): its skill folders are the version's
files and its document names them, so the one entry a candidate can rewrite is its skills. One
folder is skills/; several are skills/1/, skills/2/ and so on, in registration order."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

from standard_agents.improvements.models.versions import ImprovementVersion

if TYPE_CHECKING:
    from standard_agents.standard_agent import StandardAgent

SKILLS_ENTRY = "skills"


def from_agent(agent: StandardAgent) -> ImprovementVersion:
    agent_folders = agent._skill_folders()
    prefixes = _prefixes(len(agent_folders))
    files: dict[str, str] = {}

    for prefix, folder in zip(prefixes, agent_folders):
        if not os.path.isdir(folder):
            continue

        for directory, _, names in os.walk(folder):
            for name in names:
                if not name.endswith(".md"):
                    continue

                full = os.path.join(directory, name)
                path = os.path.relpath(full, folder).replace(os.sep, "/")

                with open(full, encoding="utf-8", newline="") as file:
                    files[f"{prefix}/{path}"] = file.read()

    document = {"name": "self", SKILLS_ENTRY: prefixes[0] if len(prefixes) == 1 else prefixes}

    return ImprovementVersion("V1", None, json.dumps(document), dict(sorted(files.items())))


def folders(version: ImprovementVersion, root: str) -> list[str]:
    """The folders a version's skills sit in under root, one per folder the agent had."""
    skills = json.loads(version.document).get(SKILLS_ENTRY)
    prefixes = skills if isinstance(skills, list) else [skills] if isinstance(skills, str) else []

    return [os.path.join(root, *prefix.split("/")) for prefix in prefixes]


def write(version: ImprovementVersion, root: str) -> list[str]:
    """Writes a version's skill files under root, so its folders can be read after the version's
    own materialized copy is gone."""
    for path, content in version.files.items():
        target = os.path.join(root, *path.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)

        with open(target, "w", encoding="utf-8", newline="") as file:
            file.write(content)

    return folders(version, root)


def _prefixes(count: int) -> list[str]:
    return [SKILLS_ENTRY] if count == 1 else [f"{SKILLS_ENTRY}/{number}" for number in range(1, count + 1)]

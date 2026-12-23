# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import json
import os
import shutil
import tempfile
import uuid
from collections.abc import Callable
from typing import Any

from standard_agents.improvements.models.versions import ImprovementVersion


class MaterializedVersion:
    """A version written to a folder of its own, with every path in its document that names a
    file or a folder of the version made absolute, so from_json reads the version's files and
    nothing else. Deleted when closed."""

    def __init__(self, root: str, document: str) -> None:
        self.root = root
        self.document = document

    @classmethod
    def create(
            cls,
            version: ImprovementVersion,
            reshape: Callable[[dict[str, Any]], dict[str, Any]] | None = None) -> MaterializedVersion:

        root = os.path.join(tempfile.gettempdir(), "standard-agents-improvement", uuid.uuid4().hex)
        os.makedirs(root)

        for path, content in version.files.items():
            target = os.path.join(root, *path.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)

            with open(target, "w", encoding="utf-8", newline="") as file:
                file.write(content)

        document = json.loads(version.document)

        if reshape is not None:
            document = reshape(document)

        resolved = _resolve(document, root, list(version.files))

        return cls(root, json.dumps(resolved))

    @staticmethod
    def resolve_in(version: ImprovementVersion, root: str) -> str:
        """The version's document with every path that names one of its files made absolute
        under root, for a version whose files already sit in root (a version folder on disk)."""
        return json.dumps(_resolve(json.loads(version.document), root, list(version.files)))

    def __enter__(self) -> MaterializedVersion:
        return self

    def __exit__(self, *exception_info: object) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


def _resolve(node: Any, root: str, files: list[str]) -> Any:
    if isinstance(node, dict):
        return {key: _absolute(value, root, files) or _resolve(value, root, files)
                for key, value in node.items()}

    if isinstance(node, list):
        return [_absolute(item, root, files) or _resolve(item, root, files) for item in node]

    return node


def _absolute(node: Any, root: str, files: list[str]) -> str | None:
    if not isinstance(node, str):
        return None

    path = node.replace("\\", "/").rstrip("/")
    named = any(file == path or file.startswith(path + "/") for file in files)

    return os.path.join(root, *path.split("/")) if named and path else None

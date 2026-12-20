# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import json
import os
import shutil
from abc import ABC, abstractmethod

from standard_agents.improvements.models.versions import ImprovementVersion


class SnapshotBroker(ABC):
    @abstractmethod
    async def write_version(self, version: ImprovementVersion) -> None:
        ...

    @abstractmethod
    async def read_version(self, name: str) -> ImprovementVersion | None:
        ...


class InMemorySnapshotBroker(SnapshotBroker):
    def __init__(self) -> None:
        self._versions: dict[str, ImprovementVersion] = {}

    async def write_version(self, version: ImprovementVersion) -> None:
        self._versions[version.name] = version

    async def read_version(self, name: str) -> ImprovementVersion | None:
        return self._versions.get(name)


class FileSnapshotBroker(SnapshotBroker):
    """Each version is a folder: versions/V2/agent.json, its files beside it, and version.json
    saying which version it is and which one it came from. A version folder is exactly what a host
    points StandardAgent.from_json_file at to adopt it."""

    _DOCUMENT_FILE = "agent.json"
    _MANIFEST_FILE = "version.json"

    def __init__(self, root: str) -> None:
        self._root = os.path.abspath(root)

    async def write_version(self, version: ImprovementVersion) -> None:
        folder = os.path.join(self._root, "versions", version.name)

        if os.path.isdir(folder):
            shutil.rmtree(folder)

        os.makedirs(folder)
        _write(os.path.join(folder, self._DOCUMENT_FILE), version.document)

        for path, content in version.files.items():
            _write(os.path.join(folder, *path.split("/")), content)

        manifest = {"name": version.name, "parent": version.parent, "identity": version.identity}
        _write(os.path.join(folder, self._MANIFEST_FILE), json.dumps(manifest, indent=2))

    async def read_version(self, name: str) -> ImprovementVersion | None:
        folder = os.path.join(self._root, "versions", name)

        if not os.path.isdir(folder):
            return None

        manifest = json.loads(_read(os.path.join(folder, self._MANIFEST_FILE)))
        files: dict[str, str] = {}

        for directory, _, names in os.walk(folder):
            for file_name in names:
                full = os.path.join(directory, file_name)
                path = os.path.relpath(full, folder).replace(os.sep, "/")

                if path in (self._DOCUMENT_FILE, self._MANIFEST_FILE):
                    continue

                files[path] = _read(full)

        return ImprovementVersion(
            manifest["name"],
            manifest["parent"],
            _read(os.path.join(folder, self._DOCUMENT_FILE)),
            dict(sorted(files.items())),
            identity=manifest["identity"])


def _write(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)

    with open(path, "w", encoding="utf-8", newline="") as file:
        file.write(content)


def _read(path: str) -> str:
    with open(path, encoding="utf-8", newline="") as file:
        return file.read()

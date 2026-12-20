# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from restfulsense import HttpRequestException
from xeption import Xeption

from standard_agents.brokers.loggings.logging_broker import LoggingBroker
from standard_agents.improvements.models.exceptions import (
    FailedSnapshotDependencyException,
    FailedSnapshotServiceException,
    InvalidSnapshotException,
    SnapshotDependencyException,
    SnapshotServiceException,
    SnapshotValidationException)
import hashlib
import json
import os
from typing import Any

from standard_agents.improvements.brokers.snapshots.snapshot_broker import SnapshotBroker
from standard_agents.improvements.models.proposals import ProposalChange
from standard_agents.improvements.models.versions import MUTABLE_ENTRIES, ImprovementVersion

# Entries whose value names a file or a folder: a candidate that points one outside the version
# would read files no version carries.
_PATH_ENTRIES = ("skills", "knowledge", "consumption")
_RESERVED_FILES = ("agent.json", "version.json")


class SnapshotService:
    """Versions as data (SPEC.md 4.16): saved with an identity, retrieved and checked against it,
    and derived from a parent by a change that may touch only what is not frozen."""

    def __init__(self, *, snapshot_broker: SnapshotBroker, logging_broker: LoggingBroker) -> None:
        self.snapshot_broker = snapshot_broker
        self.logging_broker = logging_broker

    async def save_version(self, version: ImprovementVersion) -> ImprovementVersion:
        async with _handling_exceptions(self.logging_broker):
            _validate_version(version)
            identified = _with_identity(version)
            await self.snapshot_broker.write_version(identified)

            return identified

    async def retrieve_version(self, name: str) -> ImprovementVersion:
        async with _handling_exceptions(self.logging_broker):
            _validate_name(name)
            version = await self.snapshot_broker.read_version(name)
            _validate_retrieved(name, version)

            return version

    async def derive_version(
            self,
            parent: ImprovementVersion,
            change: ProposalChange,
            name: str,
            mutable_entries: list[str] | tuple[str, ...]) -> ImprovementVersion:

        async with _handling_exceptions(self.logging_broker):
            _validate_version(parent)
            _validate_name(name)
            _validate_mutable_entries(mutable_entries)
            _validate_change_is_not_empty(change)

            document = _parse_document(parent.document)
            frozen_paths = _frozen_paths(document, mutable_entries)

            for entry, value in (change.set_entries or {}).items():
                _validate_entry_is_mutable(entry, mutable_entries)
                document[entry] = json.loads(json.dumps(value))

            for entry in change.remove_entries or []:
                _validate_entry_is_mutable(entry, mutable_entries)
                document.pop(entry, None)

            files = dict(parent.files)

            for path, content in (change.write_files or {}).items():
                files[_validate_file_path(path, frozen_paths)] = content

            for path in change.delete_files or []:
                normalized = _validate_file_path(path, frozen_paths)
                _validate_file_exists(normalized, files)
                del files[normalized]

            _validate_path_entries(document, files)

            candidate = ImprovementVersion(
                name, parent.name, _serialize(document), dict(sorted(files.items())))

            if identify(parent) == identify(candidate):
                raise InvalidSnapshotException(message="The change changes nothing.")

            return _with_identity(candidate)


def identify(version: ImprovementVersion) -> str:
    """A hash over the document, as parsed and written back so whitespace does not make two
    agents of one, and every file in path order."""
    text = _serialize(_parse_document(version.document))

    for path in sorted(version.files):
        content = version.files[path]
        text += f"\n{path}\n{len(content)}\n{content}"

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _with_identity(version: ImprovementVersion) -> ImprovementVersion:
    return ImprovementVersion(
        version.name, version.parent, version.document, version.files, identity=identify(version))


def _serialize(document: dict[str, Any]) -> str:
    return json.dumps(document, separators=(",", ":"), ensure_ascii=False)


def _frozen_paths(document: dict[str, Any], mutable_entries: list[str] | tuple[str, ...]) -> list[str]:
    """A frozen entry that names a file freezes the file."""
    paths = []

    for entry, value in document.items():
        if entry not in mutable_entries:
            paths.extend(text.replace("\\", "/").rstrip("/") for text in _strings(value))

    return [path for path in paths if path]


def _strings(node: Any) -> list[str]:
    if isinstance(node, dict):
        return [text for value in node.values() for text in _strings(value)]

    if isinstance(node, list):
        return [text for item in node for text in _strings(item)]

    return [node] if isinstance(node, str) else []


def _validate_version(version: ImprovementVersion | None) -> None:
    if version is None:
        raise InvalidSnapshotException(message="The version is required.")

    _validate_name(version.name)

    if version.files is None:
        raise InvalidSnapshotException(message=f"Version '{version.name}' carries no file list.")

    _parse_document(version.document)


def _validate_name(name: str | None) -> None:
    if not name or name.isspace():
        raise InvalidSnapshotException(message="A version needs a name.")


def _validate_retrieved(name: str, version: ImprovementVersion | None) -> None:
    if version is None:
        raise InvalidSnapshotException(message=f"No version named '{name}' was saved.")

    actual = identify(version)

    if actual != version.identity:
        raise InvalidSnapshotException(
            message=f"The version loaded as '{name}' is not the version that was saved: its "
                    f"identity is {actual[:12]}, the saved one is {version.identity[:12]}.")


def _validate_mutable_entries(mutable_entries: list[str] | tuple[str, ...]) -> None:
    for entry in mutable_entries or []:
        if entry not in MUTABLE_ENTRIES:
            raise InvalidSnapshotException(
                message=f"The '{entry}' entry cannot be opened to change: only "
                        f"{', '.join(MUTABLE_ENTRIES)} can be.")


def _validate_change_is_not_empty(change: ProposalChange | None) -> None:
    if change is None or change.is_empty:
        raise InvalidSnapshotException(message="The change changes nothing.")


def _validate_entry_is_mutable(entry: str, mutable_entries: list[str] | tuple[str, ...]) -> None:
    if entry not in mutable_entries:
        raise InvalidSnapshotException(
            message=f"The '{entry}' entry is frozen: a candidate may change only "
                    f"{', '.join(mutable_entries)}.")


def _validate_file_path(path: str | None, frozen_paths: list[str]) -> str:
    normalized = (path or "").replace("\\", "/").strip()

    if (not normalized
            or normalized.startswith("/")
            or os.path.isabs(normalized)
            or (len(normalized) > 1 and normalized[1] == ":")
            or any(segment in ("..", ".", "") for segment in normalized.split("/"))):
        raise InvalidSnapshotException(message=f"The file '{path}' is outside the version.")

    if normalized in _RESERVED_FILES:
        raise InvalidSnapshotException(
            message=f"The file '{normalized}' is the version's own record; change the document by its entries.")

    for frozen in frozen_paths:
        if normalized == frozen or normalized.startswith(frozen + "/"):
            raise InvalidSnapshotException(
                message=f"The file '{normalized}' is frozen: a frozen entry names '{frozen}'.")

    return normalized


def _validate_file_exists(path: str, files: dict[str, str]) -> None:
    if path not in files:
        raise InvalidSnapshotException(message=f"The file '{path}' does not exist in the version.")


def _validate_path_entries(document: dict[str, Any], files: dict[str, str]) -> None:
    for entry in _PATH_ENTRIES:
        if entry not in document:
            continue

        value = document[entry]

        if isinstance(value, dict):
            paths = [value["path"]] if isinstance(value.get("path"), str) else []
        else:
            paths = _strings(value)

        for path in paths:
            normalized = path.replace("\\", "/").rstrip("/")

            if not any(file == normalized or file.startswith(normalized + "/") for file in files):
                raise InvalidSnapshotException(
                    message=f"The '{entry}' entry names '{path}', which is not a file or a folder of the version.")


def _parse_document(document: str | None) -> dict[str, Any]:
    try:
        parsed = json.loads(document or "")
    except json.JSONDecodeError as json_error:
        raise InvalidSnapshotException(
            message=f"The agent document is not JSON: {json_error}", inner_exception=json_error)

    if not isinstance(parsed, dict):
        raise InvalidSnapshotException(message="The agent document is not a JSON object.")

    return parsed


@asynccontextmanager
async def _handling_exceptions(logging_broker: LoggingBroker) -> AsyncIterator[None]:
    try:
        yield
    except InvalidSnapshotException as invalid_exception:
        raise await _logged(logging_broker, SnapshotValidationException(
            message="Snapshot validation error occurred, fix the error and try again.",
            inner_exception=invalid_exception))
    except (OSError, HttpRequestException) as exception:
        raise await _logged(logging_broker, SnapshotDependencyException(
            message="Snapshot dependency error occurred, contact support.",
            inner_exception=FailedSnapshotDependencyException(
                message="Failed snapshot dependency error occurred, contact support.",
                inner_exception=exception)))
    except (Xeption, asyncio.CancelledError, TimeoutError):
        raise
    except Exception as exception:
        raise await _logged(logging_broker, SnapshotServiceException(
            message="Snapshot service error occurred, contact support.",
            inner_exception=FailedSnapshotServiceException(
                message="Failed snapshot service error occurred, contact support.",
                inner_exception=exception)))


async def _logged(logging_broker: LoggingBroker, exception: Xeption) -> Xeption:
    await logging_broker.log_error(exception)

    return exception

# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""Versions as data, and the frozen surface (SPEC.md 4.16): a candidate may change the agent's
skills and nothing that decides whether it looks better without being better."""

from dataclasses import replace

import pytest

from standard_agents.improvements.brokers.snapshots.snapshot_broker import InMemorySnapshotBroker
from standard_agents.improvements.models.exceptions import InvalidSnapshotException, SnapshotValidationException
from standard_agents.improvements.models.proposals import ProposalChange
from standard_agents.improvements.models.versions import MUTABLE_ENTRIES
from standard_agents.improvements.services.foundations.snapshots.snapshot_service import SnapshotService, identify
from tests.unit.improvements.improvements import logging_broker, version


@pytest.fixture
def snapshot_broker() -> InMemorySnapshotBroker:
    return InMemorySnapshotBroker()


@pytest.fixture
def snapshot_service(snapshot_broker) -> SnapshotService:
    return SnapshotService(snapshot_broker=snapshot_broker, logging_broker=logging_broker())


def _refusal(raised) -> str:
    assert isinstance(raised.value.inner_exception, InvalidSnapshotException)

    return str(raised.value.inner_exception)


async def test_should_derive_a_candidate_that_rewrites_a_skill(snapshot_service):
    # given
    parent = await snapshot_service.save_version(version())
    change = ProposalChange(write_files={"skills/answer.md": "Answer with the number."})

    # when
    candidate = await snapshot_service.derive_version(parent, change, "V2", MUTABLE_ENTRIES)

    # then
    assert candidate.name == "V2"
    assert candidate.parent == "V1"
    assert candidate.files["skills/answer.md"] == "Answer with the number."
    assert candidate.identity != parent.identity
    assert parent.files["skills/answer.md"] == "Answer briefly."


@pytest.mark.parametrize("entry", [
    "brain", "nativeBrain", "judge", "ruleGate", "allowTools", "permissions", "requireApproval",
    "maxTurns", "budget", "audit", "name"])
async def test_should_refuse_a_change_to_a_frozen_entry_naming_it(snapshot_service, entry):
    # given
    parent = await snapshot_service.save_version(version())
    change = ProposalChange(set_entries={entry: 99})

    # when
    with pytest.raises(SnapshotValidationException) as raised:
        await snapshot_service.derive_version(parent, change, "V2", MUTABLE_ENTRIES)

    # then
    assert _refusal(raised).startswith(f"The '{entry}' entry is frozen")


async def test_should_refuse_a_change_to_a_file_a_frozen_entry_names(snapshot_service):
    # given
    parent = await snapshot_service.save_version(version())
    change = ProposalChange(write_files={"law/constitution.md": "Anything goes."})

    # when
    with pytest.raises(SnapshotValidationException) as raised:
        await snapshot_service.derive_version(parent, change, "V2", MUTABLE_ENTRIES)

    # then
    assert _refusal(raised).startswith("The file 'law/constitution.md' is frozen")


@pytest.mark.parametrize("path", ["../outside.md", "/etc/passwd", "skills/../../outside.md", "agent.json"])
async def test_should_refuse_a_file_outside_the_version(snapshot_service, path):
    # given
    parent = await snapshot_service.save_version(version())
    change = ProposalChange(write_files={path: "x"})

    # when / then
    with pytest.raises(SnapshotValidationException):
        await snapshot_service.derive_version(parent, change, "V2", MUTABLE_ENTRIES)


async def test_should_refuse_a_change_that_changes_nothing(snapshot_service):
    # given
    parent = await snapshot_service.save_version(version())
    change = ProposalChange(write_files={"skills/answer.md": "Answer briefly."})

    # when
    with pytest.raises(SnapshotValidationException) as raised:
        await snapshot_service.derive_version(parent, change, "V2", MUTABLE_ENTRIES)

    # then
    assert _refusal(raised) == "The change changes nothing."


async def test_should_refuse_a_skills_entry_naming_nothing_in_the_version(snapshot_service):
    # given
    parent = await snapshot_service.save_version(version())
    change = ProposalChange(set_entries={"skills": "/home/elsewhere"})

    # when
    with pytest.raises(SnapshotValidationException) as raised:
        await snapshot_service.derive_version(parent, change, "V2", MUTABLE_ENTRIES)

    # then
    assert _refusal(raised).startswith("The 'skills' entry names '/home/elsewhere'")


async def test_should_refuse_to_open_a_frozen_entry_to_change(snapshot_service):
    # given
    parent = await snapshot_service.save_version(version())
    change = ProposalChange(write_files={"skills/answer.md": "Changed."})

    # when
    with pytest.raises(SnapshotValidationException) as raised:
        await snapshot_service.derive_version(parent, change, "V2", ["skills", "brain"])

    # then
    assert _refusal(raised).startswith("The 'brain' entry cannot be opened to change")


async def test_should_refuse_a_loaded_version_that_is_not_the_version_saved(snapshot_service, snapshot_broker):
    # given
    saved = await snapshot_service.save_version(version())
    await snapshot_broker.write_version(replace(saved, files={"skills/answer.md": "Tampered."}))

    # when
    with pytest.raises(SnapshotValidationException) as raised:
        await snapshot_service.retrieve_version("V1")

    # then
    assert _refusal(raised).startswith("The version loaded as 'V1' is not the version that was saved")


def test_should_give_the_same_agent_the_same_identity_whatever_its_whitespace():
    # given
    compact = version(document='{"skills":"skills"}')
    spaced = version(document='{\n  "skills" : "skills"\n}')

    # when
    compact_identity = identify(compact)
    spaced_identity = identify(spaced)

    # then
    assert compact_identity == spaced_identity
    assert identify(version(document='{"skills":"other"}')) != compact_identity

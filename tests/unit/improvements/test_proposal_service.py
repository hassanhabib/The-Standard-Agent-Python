# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""A proposal is an experiment or it is nothing (SPEC.md 4.16): it says what it changes, what it
predicts and what would disprove it, and it changes something."""

import json
from unittest.mock import AsyncMock

import pytest

from standard_agents.improvements.brokers.proposals.proposal_broker import ProposalBroker
from standard_agents.improvements.models.exceptions import InvalidProposalException, ProposalValidationException
from standard_agents.improvements.models.proposals import Proposal, ProposalChange, ProposalRequest
from standard_agents.improvements.models.versions import MUTABLE_ENTRIES
from standard_agents.improvements.services.foundations.proposals.proposal_service import ProposalService
from tests.unit.improvements.improvements import logging_broker, version

_A_CHANGE = ProposalChange(write_files={"skills/answer.md": "Changed."})


@pytest.fixture
def proposal_broker():
    return AsyncMock(spec=ProposalBroker)


@pytest.fixture
def proposal_service(proposal_broker) -> ProposalService:
    return ProposalService(proposal_broker=proposal_broker, logging_broker=logging_broker())


def _request() -> ProposalRequest:
    agent = version()

    return ProposalRequest(agent, agent, [], [], MUTABLE_ENTRIES)


@pytest.mark.parametrize("proposal", [
    Proposal("", "it passes 'total'", ["total"], "'total' still fails", _A_CHANGE),
    Proposal("rewrite the skill", "", ["total"], "'total' still fails", _A_CHANGE),
    Proposal("rewrite the skill", "it passes 'total'", ["total"], " ", _A_CHANGE),
    Proposal("rewrite the skill", "it passes 'total'", ["total"], "'total' still fails", ProposalChange())])
async def test_should_refuse_a_proposal_that_is_not_an_experiment(proposal_service, proposal_broker, proposal):
    # given
    proposal_broker.propose.return_value = proposal

    # when
    with pytest.raises(ProposalValidationException) as raised:
        await proposal_service.retrieve_proposal(_request())

    # then
    assert isinstance(raised.value.inner_exception, InvalidProposalException)


async def test_should_refuse_an_improver_reply_that_is_not_a_proposal(proposal_service, proposal_broker):
    # given
    proposal_broker.propose.side_effect = json.JSONDecodeError("no JSON object", "", 0)

    # when
    with pytest.raises(ProposalValidationException) as raised:
        await proposal_service.retrieve_proposal(_request())

    # then
    assert isinstance(raised.value.inner_exception, InvalidProposalException)
    assert str(raised.value.inner_exception).startswith("The improver did not answer with a proposal")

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
    FailedProposalDependencyException,
    FailedProposalServiceException,
    InvalidProposalException,
    ProposalDependencyException,
    ProposalServiceException,
    ProposalValidationException)
import json

from standard_agents.improvements.brokers.proposals.proposal_broker import ProposalBroker
from standard_agents.improvements.models.proposals import Proposal, ProposalRequest


class ProposalService:
    """The improver, as a foundation (SPEC.md 4.16). What it returns is Data: a proposal with no
    prediction, no falsifier or no change is not an experiment, and is refused here."""

    def __init__(self, *, proposal_broker: ProposalBroker, logging_broker: LoggingBroker) -> None:
        self.proposal_broker = proposal_broker
        self.logging_broker = logging_broker

    async def retrieve_proposal(
            self, request: ProposalRequest, cancellation: asyncio.Event | None = None) -> Proposal:

        async with _handling_exceptions(self.logging_broker):
            if request is None or request.parent is None or request.improver is None:
                raise InvalidProposalException(
                    message="A proposal needs the version to improve and the version improving it.")

            proposal = await self.proposal_broker.propose(request, cancellation)
            _validate_proposal(proposal)

            return proposal


def _validate_proposal(proposal: Proposal | None) -> None:
    if proposal is None:
        raise InvalidProposalException(message="The improver proposed nothing.")

    if not proposal.description or proposal.description.isspace():
        raise InvalidProposalException(message="The proposal does not say what it changes.")

    if not proposal.prediction or proposal.prediction.isspace():
        raise InvalidProposalException(message="The proposal makes no prediction.")

    if not proposal.falsifier or proposal.falsifier.isspace():
        raise InvalidProposalException(message="The proposal does not say what would disprove it.")

    if proposal.change is None or proposal.change.is_empty:
        raise InvalidProposalException(message="The proposal changes nothing.")


@asynccontextmanager
async def _handling_exceptions(logging_broker: LoggingBroker) -> AsyncIterator[None]:
    try:
        yield
    except InvalidProposalException as invalid_exception:
        raise await _logged(logging_broker, ProposalValidationException(
            message="Proposal validation error occurred, fix the error and try again.",
            inner_exception=invalid_exception))
    except (json.JSONDecodeError, AttributeError, TypeError) as reply_error:
        # An improver that answered with something other than a proposal proposed nothing.
        raise await _logged(logging_broker, ProposalValidationException(
            message="Proposal validation error occurred, fix the error and try again.",
            inner_exception=InvalidProposalException(
                message=f"The improver did not answer with a proposal: {reply_error}",
                inner_exception=reply_error)))
    except (OSError, HttpRequestException) as exception:
        raise await _logged(logging_broker, ProposalDependencyException(
            message="Proposal dependency error occurred, contact support.",
            inner_exception=FailedProposalDependencyException(
                message="Failed proposal dependency error occurred, contact support.",
                inner_exception=exception)))
    except (Xeption, asyncio.CancelledError, TimeoutError):
        raise
    except Exception as exception:
        raise await _logged(logging_broker, ProposalServiceException(
            message="Proposal service error occurred, contact support.",
            inner_exception=FailedProposalServiceException(
                message="Failed proposal service error occurred, contact support.",
                inner_exception=exception)))


async def _logged(logging_broker: LoggingBroker, exception: Xeption) -> Xeption:
    await logging_broker.log_error(exception)

    return exception

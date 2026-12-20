# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from xeption import Xeption

from standard_agents.brokers.loggings.logging_broker import LoggingBroker
from standard_agents.improvements.models.exceptions import (
    ProposalDependencyException,
    ProposalServiceException,
    ProposalValidationException,
    SnapshotDependencyException,
    SnapshotServiceException,
    SnapshotValidationException,
    FailedCandidateOrchestrationServiceException,
    InvalidCandidateOrchestrationException,
    CandidateOrchestrationDependencyException,
    CandidateOrchestrationDependencyValidationException,
    CandidateOrchestrationServiceException,
    CandidateOrchestrationValidationException)
from standard_agents.improvements.models.attempts import Candidate
from standard_agents.improvements.models.proposals import ProposalRequest
from standard_agents.improvements.services.foundations.proposals.proposal_service import ProposalService
from standard_agents.improvements.services.foundations.snapshots.snapshot_service import SnapshotService


class CandidateOrchestrationService:
    """Propose, then derive (SPEC.md 4.16 steps 1 and 2): the improver's change becomes a
    candidate only through derivation, which refuses anything frozen."""

    def __init__(
            self,
            *,
            proposal_service: ProposalService,
            snapshot_service: SnapshotService,
            logging_broker: LoggingBroker) -> None:

        self.proposal_service = proposal_service
        self.snapshot_service = snapshot_service
        self.logging_broker = logging_broker

    async def propose_candidate(
            self,
            request: ProposalRequest,
            candidate_name: str,
            cancellation: asyncio.Event | None = None) -> Candidate:

        async with _handling_exceptions(self.logging_broker):
            if request is None or not candidate_name or candidate_name.isspace():
                raise InvalidCandidateOrchestrationException(
                    message="A candidate needs a request and a name.")

            proposal = await self.proposal_service.retrieve_proposal(request, cancellation)

            try:
                version = await self.snapshot_service.derive_version(
                    request.parent, proposal.change, candidate_name, request.mutable_entries)
            except SnapshotValidationException as snapshot_validation_exception:
                # A change derivation refuses is an attempt that ended, not a fault: it keeps the
                # proposal so the log says what was proposed and why it was refused.
                inner = snapshot_validation_exception.inner_exception

                return Candidate(proposal, None, str(inner or snapshot_validation_exception))

            return Candidate(proposal, version)


@asynccontextmanager
async def _handling_exceptions(logging_broker: LoggingBroker) -> AsyncIterator[None]:
    try:
        yield
    except InvalidCandidateOrchestrationException as invalid_exception:
        raise await _logged(logging_broker, CandidateOrchestrationValidationException(
            message="Candidate orchestration validation error occurred, fix the error and try again.",
            inner_exception=invalid_exception))
    except (ProposalValidationException, SnapshotValidationException) as exception:
        raise await _logged(logging_broker, CandidateOrchestrationDependencyValidationException(
            message="Candidate orchestration dependency validation error occurred, fix the error and try again.",
            inner_exception=exception.inner_exception or exception))
    except (ProposalDependencyException, ProposalServiceException, SnapshotDependencyException, SnapshotServiceException) as exception:
        raise await _logged(logging_broker, CandidateOrchestrationDependencyException(
            message="Candidate orchestration dependency error occurred, contact support.",
            inner_exception=exception.inner_exception or exception))
    except (Xeption, asyncio.CancelledError, TimeoutError):
        raise
    except Exception as exception:
        raise await _logged(logging_broker, CandidateOrchestrationServiceException(
            message="Candidate orchestration service error occurred, contact support.",
            inner_exception=FailedCandidateOrchestrationServiceException(
                message="Failed candidate orchestration service error occurred, contact support.",
                inner_exception=exception)))


async def _logged(logging_broker: LoggingBroker, exception: Xeption) -> Xeption:
    await logging_broker.log_error(exception)

    return exception

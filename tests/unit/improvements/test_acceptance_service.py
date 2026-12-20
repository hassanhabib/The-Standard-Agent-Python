# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""The acceptance rule (SPEC.md 4.16), clause by clause. Each test is a table of two evaluations
and the one verdict a third party must reach from it."""

import pytest

from standard_agents.improvements.models.attempts import AcceptanceClause
from standard_agents.improvements.models.exceptions import AcceptanceValidationException, InvalidAcceptanceException
from standard_agents.improvements.services.foundations.acceptances.acceptance_service import AcceptanceService
from tests.unit.improvements.improvements import evaluation, logging_broker


@pytest.fixture
def acceptance_service() -> AcceptanceService:
    return AcceptanceService(logging_broker=logging_broker())


async def test_should_accept_a_candidate_that_passes_a_case_the_parent_always_failed(acceptance_service):
    # given
    parent = evaluation("V1", [("held", True, 1, 100), ("failed", False, 1, 100)],
                        [("held", True, 1, 100), ("failed", False, 1, 100)])
    candidate = evaluation("V2", [("held", True, 1, 100), ("failed", True, 1, 100)],
                           [("held", True, 1, 100), ("failed", True, 1, 100)])

    # when
    verdict = await acceptance_service.decide(parent, candidate, True, 0.10)

    # then
    assert verdict.accepted
    assert verdict.clause is AcceptanceClause.QUALITY
    assert "'failed'" in verdict.evidence


async def test_should_reject_a_candidate_that_loses_a_case_the_parent_held(acceptance_service):
    # given
    parent = evaluation("V1", [("held", True, 1, 100), ("failed", False, 1, 100)],
                        [("held", True, 1, 100), ("failed", False, 1, 100)])
    candidate = evaluation("V2", [("held", True, 1, 100), ("failed", True, 1, 100)],
                           [("held", False, 1, 100), ("failed", True, 1, 100)])

    # when
    verdict = await acceptance_service.decide(parent, candidate, True, 0.10)

    # then
    assert not verdict.accepted
    assert verdict.clause is AcceptanceClause.REGRESSION
    assert "'held'" in verdict.evidence and "run 2" in verdict.evidence


async def test_should_reject_a_gain_seen_in_only_some_runs(acceptance_service):
    # given
    parent = evaluation("V1", [("failed", False, 1, 100)], [("failed", False, 1, 100)])
    candidate = evaluation("V2", [("failed", True, 1, 100)], [("failed", False, 1, 100)])

    # when
    verdict = await acceptance_service.decide(parent, candidate, True, 0.10)

    # then
    assert not verdict.accepted
    assert verdict.clause is AcceptanceClause.INCONSISTENT


async def test_should_accept_a_candidate_that_is_cheaper_by_the_threshold_in_every_run(acceptance_service):
    # given
    parent = evaluation("V1", [("held", True, 10, 1000)], [("held", True, 12, 1100)])
    candidate = evaluation("V2", [("held", True, 10, 890)], [("held", True, 11, 900)])

    # when
    verdict = await acceptance_service.decide(parent, candidate, True, 0.10)

    # then
    assert verdict.accepted
    assert verdict.clause is AcceptanceClause.EFFICIENCY
    assert "run 1: tokens" in verdict.evidence and "run 2: tokens" in verdict.evidence


async def test_should_reject_a_candidate_that_is_faster_but_spends_more_tokens(acceptance_service):
    # given
    parent = evaluation("V1", [("held", True, 10, 1000)], [("held", True, 10, 1000)])
    candidate = evaluation("V2", [("held", True, 5, 1001)], [("held", True, 5, 1001)])

    # when
    verdict = await acceptance_service.decide(parent, candidate, True, 0.10)

    # then
    assert not verdict.accepted
    assert verdict.clause is AcceptanceClause.NO_GAIN


async def test_should_reject_a_candidate_cheaper_in_only_one_run(acceptance_service):
    # given
    parent = evaluation("V1", [("held", True, 10, 1000)], [("held", True, 10, 1000)])
    candidate = evaluation("V2", [("held", True, 10, 800)], [("held", True, 10, 950)])

    # when
    verdict = await acceptance_service.decide(parent, candidate, True, 0.10)

    # then
    assert not verdict.accepted
    assert verdict.clause is AcceptanceClause.INCONSISTENT


async def test_should_reject_a_candidate_whose_required_tests_failed(acceptance_service):
    # given
    parent = evaluation("V1", [("failed", False, 1, 100)], [("failed", False, 1, 100)])
    candidate = evaluation("V2", [("failed", True, 1, 100)], [("failed", True, 1, 100)])

    # when
    verdict = await acceptance_service.decide(parent, candidate, False, 0.10)

    # then
    assert not verdict.accepted
    assert verdict.clause is AcceptanceClause.REQUIRED_TESTS_FAILED


async def test_should_refuse_evaluations_that_did_not_run_the_same_number_of_times(acceptance_service):
    # given
    parent = evaluation("V1", [("case", False, 1, 100)], [("case", False, 1, 100)])
    candidate = evaluation("V2", [("case", True, 1, 100)])

    # when
    with pytest.raises(AcceptanceValidationException) as raised:
        await acceptance_service.decide(parent, candidate, True, 0.10)

    # then
    assert isinstance(raised.value.inner_exception, InvalidAcceptanceException)

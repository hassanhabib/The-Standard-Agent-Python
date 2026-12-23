# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from xeption import Xeption


class InvalidSnapshotException(Xeption):
    pass


class SnapshotValidationException(Xeption):
    pass


class SnapshotDependencyException(Xeption):
    pass


class FailedSnapshotDependencyException(Xeption):
    pass


class SnapshotServiceException(Xeption):
    pass


class FailedSnapshotServiceException(Xeption):
    pass


class InvalidEvaluationException(Xeption):
    pass


class EvaluationValidationException(Xeption):
    pass


class EvaluationDependencyException(Xeption):
    pass


class FailedEvaluationDependencyException(Xeption):
    pass


class EvaluationServiceException(Xeption):
    pass


class FailedEvaluationServiceException(Xeption):
    pass


class InvalidProposalException(Xeption):
    pass


class ProposalValidationException(Xeption):
    pass


class ProposalDependencyException(Xeption):
    pass


class FailedProposalDependencyException(Xeption):
    pass


class ProposalServiceException(Xeption):
    pass


class FailedProposalServiceException(Xeption):
    pass


class InvalidExperimentLogException(Xeption):
    pass


class ExperimentLogValidationException(Xeption):
    pass


class ExperimentLogDependencyException(Xeption):
    pass


class FailedExperimentLogDependencyException(Xeption):
    pass


class ExperimentLogServiceException(Xeption):
    pass


class FailedExperimentLogServiceException(Xeption):
    pass


class InvalidRequiredTestException(Xeption):
    pass


class RequiredTestValidationException(Xeption):
    pass


class RequiredTestDependencyException(Xeption):
    pass


class FailedRequiredTestDependencyException(Xeption):
    pass


class RequiredTestServiceException(Xeption):
    pass


class FailedRequiredTestServiceException(Xeption):
    pass


class InvalidAcceptanceException(Xeption):
    pass


class AcceptanceValidationException(Xeption):
    pass


class AcceptanceDependencyException(Xeption):
    pass


class FailedAcceptanceDependencyException(Xeption):
    pass


class AcceptanceServiceException(Xeption):
    pass


class FailedAcceptanceServiceException(Xeption):
    pass


class InvalidCandidateOrchestrationException(Xeption):
    pass


class CandidateOrchestrationValidationException(Xeption):
    pass


class CandidateOrchestrationDependencyValidationException(Xeption):
    pass


class CandidateOrchestrationDependencyException(Xeption):
    pass


class CandidateOrchestrationServiceException(Xeption):
    pass


class FailedCandidateOrchestrationServiceException(Xeption):
    pass


class InvalidAssessmentOrchestrationException(Xeption):
    pass


class AssessmentOrchestrationValidationException(Xeption):
    pass


class AssessmentOrchestrationDependencyValidationException(Xeption):
    pass


class AssessmentOrchestrationDependencyException(Xeption):
    pass


class AssessmentOrchestrationServiceException(Xeption):
    pass


class FailedAssessmentOrchestrationServiceException(Xeption):
    pass


class InvalidHistoryOrchestrationException(Xeption):
    pass


class HistoryOrchestrationValidationException(Xeption):
    pass


class HistoryOrchestrationDependencyValidationException(Xeption):
    pass


class HistoryOrchestrationDependencyException(Xeption):
    pass


class HistoryOrchestrationServiceException(Xeption):
    pass


class FailedHistoryOrchestrationServiceException(Xeption):
    pass


class InvalidImprovementCoordinationException(Xeption):
    pass


class ImprovementCoordinationValidationException(Xeption):
    pass


class ImprovementCoordinationDependencyValidationException(Xeption):
    pass


class ImprovementCoordinationDependencyException(Xeption):
    pass


class ImprovementCoordinationServiceException(Xeption):
    pass


class FailedImprovementCoordinationServiceException(Xeption):
    pass

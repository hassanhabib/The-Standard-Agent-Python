# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import replace
from importlib import resources

from standard_agents.brokers.loggings.logging_broker import LoggingBroker
from standard_agents.brokers.loggings.stdlib_logging_broker import StdlibLoggingBroker
from standard_agents.brokers.times.system_time_broker import SystemTimeBroker
from standard_agents.brokers.times.time_broker import TimeBroker
from standard_agents.improvements.brokers.evaluations.evaluation_broker import (
    AgentEvaluationBroker,
    DelegateEvaluationBroker,
    EvaluationBroker)
from standard_agents.improvements.brokers.experiment_logs.experiment_log_broker import (
    ExperimentLogBroker,
    InMemoryExperimentLogBroker,
    MarkdownExperimentLogBroker)
from standard_agents.improvements.brokers.proposals.proposal_broker import (
    IMPROVER_FOLDER,
    AgentProposalBroker,
    DelegateProposalBroker,
    ProposalBroker)
from standard_agents.improvements.brokers.required_tests.required_test_broker import (
    DelegateRequiredTestBroker,
    NoRequiredTestBroker,
    RequiredTestBroker)
from standard_agents.improvements.brokers.snapshots.snapshot_broker import (
    FileSnapshotBroker,
    InMemorySnapshotBroker,
    SnapshotBroker)
from standard_agents.improvements.brokers.versions.materialized_version import MaterializedVersion
from standard_agents.improvements.models.cases import ImprovementCase
from standard_agents.improvements.models.evaluations import CaseObservation
from standard_agents.improvements.models.exceptions import InvalidImprovementCoordinationException
from standard_agents.improvements.models.improvements import (
    ImprovementLimits,
    ImprovementReport,
    ImprovementRun,
    TrialReport,
    TrialRequest)
from standard_agents.improvements.models.proposals import Proposal, ProposalRequest
from standard_agents.improvements.models.versions import MUTABLE_ENTRIES, ImprovementVersion
from standard_agents.improvements.services.coordinations.improvements.improvement_coordination_service import (
    ImprovementCoordinationService)
from standard_agents.improvements.services.foundations.acceptances.acceptance_service import AcceptanceService
from standard_agents.improvements.services.foundations.evaluations.evaluation_service import EvaluationService
from standard_agents.improvements.services.foundations.experiment_logs.experiment_log_service import (
    HEADER,
    ExperimentLogService,
    row)
from standard_agents.improvements.services.foundations.proposals.proposal_service import ProposalService
from standard_agents.improvements.services.foundations.required_tests.required_test_service import (
    RequiredTestService)
from standard_agents.improvements.services.foundations.snapshots.snapshot_service import SnapshotService
from standard_agents.improvements.services.orchestrations.assessments.assessment_orchestration_service import (
    AssessmentOrchestrationService)
from standard_agents.improvements.services.orchestrations.candidates.candidate_orchestration_service import (
    CandidateOrchestrationService)
from standard_agents.improvements.services.orchestrations.histories.history_orchestration_service import (
    HistoryOrchestrationService)
from standard_agents.standard_agent import StandardAgent

_IMPROVER_SKILL = f"{IMPROVER_FOLDER}/improve.md"
_CASE_FIELDS = {
    "name": "name",
    "prompt": "prompt",
    "answerMustContain": "answer_must_contain",
    "answerMustNotContain": "answer_must_not_contain",
    "expectedTools": "expected_tools"
}


class StandardImprovement:
    """Recursive self-improvement for an agent (SPEC.md 4.16).

    Give it the agent as data (a folder holding agent.json and the files it names), development
    cases and reserved cases; it evaluates the agent, has the agent propose one change to itself,
    keeps the change only when the acceptance rule says the agent got better, and repeats from the
    accepted version, whose improver skills are part of what it may change. It deploys nothing: it
    returns versions and a report.
    """

    def __init__(self) -> None:
        self._first: ImprovementVersion | None = None
        self._development_cases: list[ImprovementCase] = []
        self._reserved_cases: list[ImprovementCase] = []
        self._limits = ImprovementLimits()
        self._mutable_entries: tuple[str, ...] = MUTABLE_ENTRIES
        self._compose: Callable[[StandardAgent], StandardAgent] | None = None
        self._compose_improver: Callable[[StandardAgent], StandardAgent] | None = None
        self._evaluation_broker: EvaluationBroker | None = None
        self._proposal_broker: ProposalBroker | None = None
        self._required_test_broker: RequiredTestBroker = NoRequiredTestBroker()
        self._snapshot_broker: SnapshotBroker | None = None
        self._experiment_log_broker: ExperimentLogBroker | None = None
        self._logging_broker: LoggingBroker = StdlibLoggingBroker(
            logging.getLogger("standard_agents.improvements"))
        self._time_broker: TimeBroker = SystemTimeBroker()
        self._work_folder: str | None = None

    def agent(self, source: str | ImprovementVersion) -> StandardImprovement:
        """The agent to improve, as V1: a folder holding agent.json and its files, or a version."""
        self._first = source if isinstance(source, ImprovementVersion) else load_version(source)

        return self

    def development_cases(self, cases: str | Iterable[ImprovementCase]) -> StandardImprovement:
        """The cases acceptance is decided on: a folder of case documents, or the cases."""
        self._development_cases = load_cases(cases) if isinstance(cases, str) else list(cases)

        return self

    def reserved_cases(self, cases: str | Iterable[ImprovementCase]) -> StandardImprovement:
        """The cases the improver never sees, used once for the final comparison."""
        self._reserved_cases = load_cases(cases) if isinstance(cases, str) else list(cases)

        return self

    def compose(self, compose: Callable[[StandardAgent], StandardAgent]) -> StandardImprovement:
        """Host code composed onto every agent the built-in evaluator runs. Outside every
        version, so frozen."""
        self._compose = compose

        return self

    def compose_improver(self, compose: Callable[[StandardAgent], StandardAgent]) -> StandardImprovement:
        """Host code composed onto the built-in improver, which otherwise has no tools."""
        self._compose_improver = compose

        return self

    def limits(self, limits: ImprovementLimits) -> StandardImprovement:
        """The run's limits. Outside every version, so no candidate can change them."""
        self._limits = limits

        return self

    def mutable(self, *entries: str) -> StandardImprovement:
        """Narrow what a candidate may change. The list can only shrink."""
        self._mutable_entries = tuple(entries)

        return self

    def work_in(self, folder: str) -> StandardImprovement:
        """Keep every version in folder/versions/Vn and the experiment log in folder/RSI-LOG.md.
        Without it both are kept in memory and returned in the report."""
        self._work_folder = os.path.abspath(folder)

        return self

    def use_evaluator(self, evaluation_broker: EvaluationBroker) -> StandardImprovement:
        self._evaluation_broker = evaluation_broker

        return self

    def on_evaluate(
            self,
            evaluate: Callable[[ImprovementVersion, ImprovementCase, asyncio.Event | None], Awaitable[CaseObservation]]
    ) -> StandardImprovement:
        """Evaluate a case with your own function: what the run did, before it is scored."""
        return self.use_evaluator(DelegateEvaluationBroker(evaluate))

    def use_improver(self, proposal_broker: ProposalBroker) -> StandardImprovement:
        self._proposal_broker = proposal_broker

        return self

    def on_propose(
            self,
            propose: Callable[[ProposalRequest, asyncio.Event | None], Awaitable[Proposal]]) -> StandardImprovement:
        """Propose with your own function. The rules for what it is given and returns hold."""
        return self.use_improver(DelegateProposalBroker(propose))

    def use_required_tests(self, required_test_broker: RequiredTestBroker) -> StandardImprovement:
        self._required_test_broker = required_test_broker

        return self

    def on_required_tests(
            self,
            run: Callable[[ImprovementVersion, asyncio.Event | None], Awaitable[bool]]) -> StandardImprovement:
        """Required tests, as your own function: True when the candidate passes them."""
        return self.use_required_tests(DelegateRequiredTestBroker(run))

    def use_snapshots(self, snapshot_broker: SnapshotBroker) -> StandardImprovement:
        self._snapshot_broker = snapshot_broker

        return self

    def use_experiment_log(self, experiment_log_broker: ExperimentLogBroker) -> StandardImprovement:
        self._experiment_log_broker = experiment_log_broker

        return self

    def use_logging(self, logging_broker: LoggingBroker) -> StandardImprovement:
        self._logging_broker = logging_broker

        return self

    def use_time(self, time_broker: TimeBroker) -> StandardImprovement:
        self._time_broker = time_broker

        return self

    async def run(self, cancellation: asyncio.Event | None = None) -> ImprovementReport:
        """Run the improvement: the baseline, then attempts until a bound stops it, then the final
        comparison on the reserved cases. When working in a folder, the report is also written to
        RSI-REPORT.md beside the log."""
        if self._first is None:
            raise InvalidImprovementCoordinationException(
                message="Name the agent to improve with agent(folder) before running.")

        report = await self._coordinate().improve(
            ImprovementRun(
                _with_improver(self._first),
                self._development_cases,
                self._reserved_cases,
                self._limits,
                self._mutable_entries),
            cancellation)

        if self._work_folder is not None:
            with open(os.path.join(self._work_folder, "RSI-REPORT.md"), "w", encoding="utf-8") as file:
                file.write(describe(report))

        return report

    async def trial(
            self,
            parent: ImprovementVersion,
            first_improver: ImprovementVersion,
            second_improver: ImprovementVersion,
            cases: Iterable[ImprovementCase],
            cancellation: asyncio.Event | None = None) -> TrialReport:
        """The recursive test (SPEC.md 4.16): two improvers given the same parent, the same fresh
        failure and the same limits, in separate copies. Nothing is added to any history."""
        return await self._coordinate().trial(
            TrialRequest(
                _with_improver(parent),
                _with_improver(first_improver),
                _with_improver(second_improver),
                list(cases),
                self._limits,
                self._mutable_entries),
            cancellation)

    def _coordinate(self) -> ImprovementCoordinationService:
        snapshots = self._snapshot_broker or (
            InMemorySnapshotBroker() if self._work_folder is None else FileSnapshotBroker(self._work_folder))

        log = self._experiment_log_broker or (
            InMemoryExperimentLogBroker() if self._work_folder is None
            else MarkdownExperimentLogBroker(os.path.join(self._work_folder, "RSI-LOG.md")))

        logging_broker = self._logging_broker
        snapshot_service = SnapshotService(snapshot_broker=snapshots, logging_broker=logging_broker)

        return ImprovementCoordinationService(
            candidate_orchestration_service=CandidateOrchestrationService(
                proposal_service=ProposalService(
                    proposal_broker=self._proposal_broker or AgentProposalBroker(self._compose_improver),
                    logging_broker=logging_broker),
                snapshot_service=snapshot_service,
                logging_broker=logging_broker),
            assessment_orchestration_service=AssessmentOrchestrationService(
                required_test_service=RequiredTestService(
                    required_test_broker=self._required_test_broker, logging_broker=logging_broker),
                evaluation_service=EvaluationService(
                    evaluation_broker=self._evaluation_broker or AgentEvaluationBroker(self._compose),
                    logging_broker=logging_broker),
                acceptance_service=AcceptanceService(logging_broker=logging_broker),
                logging_broker=logging_broker),
            history_orchestration_service=HistoryOrchestrationService(
                experiment_log_service=ExperimentLogService(
                    experiment_log_broker=log, logging_broker=logging_broker),
                snapshot_service=snapshot_service,
                logging_broker=logging_broker),
            time_broker=self._time_broker,
            logging_broker=logging_broker)


def load_version(folder: str) -> ImprovementVersion:
    """Reads a version folder: agent.json and every other file in it."""
    root = os.path.abspath(folder)

    with open(os.path.join(root, "agent.json"), encoding="utf-8-sig") as file:
        document = file.read()

    files: dict[str, str] = {}

    for directory, _, names in os.walk(root):
        for file_name in names:
            full = os.path.join(directory, file_name)
            path = os.path.relpath(full, root).replace(os.sep, "/")

            if path in ("agent.json", "version.json"):
                continue

            with open(full, encoding="utf-8", newline="") as file:
                files[path] = file.read()

    return ImprovementVersion("V1", None, document, dict(sorted(files.items())))


def adopt(folder: str) -> StandardAgent:
    """Composes the agent a version folder holds, such as rsi-run/versions/V2: every path its
    document names among the version's files is read from that folder, whatever the current
    directory. Adopting a version is the host's act; nothing is deployed for it. Keep chaining
    host code (the brain's key, tools) after it."""
    root = os.path.abspath(folder)

    return StandardAgent.from_json(MaterializedVersion.resolve_in(load_version(root), root))


def load_cases(folder: str) -> list[ImprovementCase]:
    """Reads every case document in a folder: one case, or an array of them, per file. A field
    the case does not know is refused by name rather than silently dropping the expectation."""
    cases = []

    for file_name in sorted(name for name in os.listdir(folder) if name.endswith(".json")):
        with open(os.path.join(folder, file_name), encoding="utf-8-sig") as file:
            parsed = json.load(file)

        for entry in parsed if isinstance(parsed, list) else [parsed]:
            unknown = [key for key in entry if key not in _CASE_FIELDS]

            if unknown:
                raise ValueError(f"The case file '{file_name}' has a field no case knows: '{unknown[0]}'.")

            cases.append(ImprovementCase(**{_CASE_FIELDS[key]: value for key, value in entry.items()}))

    return cases


def describe(report: ImprovementReport) -> str:
    """The report as Markdown: versions, final comparison, time between versions, why it stopped."""
    lines = ["# Self-improvement report", ""]
    blocker = "" if report.blocker is None else f" ({report.blocker})"
    lines.append(f"Stopped: {report.stop_reason.value}{blocker}.")
    lines.append(f"Attempts: {len(report.log)}. Accepted versions: "
                 f"{' -> '.join(version.name for version in report.versions)}.")
    lines.append(f"Recommended: {report.recommended.name} ({report.recommended.identity[:12]}).")
    lines.append("")

    if report.time_between_versions:
        lines += ["## Time between accepted versions", ""]

        for index, between in enumerate(report.time_between_versions):
            lines.append(f"- {report.versions[index].name} -> {report.versions[index + 1].name}: "
                         f"{between.total_seconds() / 60:.1f} minutes")

        lines.append("")

    lines += ["## Final comparison on the reserved cases", ""]
    comparison = report.final_comparison

    if comparison is None:
        lines.append("No version was accepted, so there is nothing to compare; V1 stands."
                     if len(report.versions) < 2
                     else "Not run: no reserved cases, or the run was cancelled. The gain is unconfirmed.")
    else:
        regressions = ", ".join(comparison.regressions) or "none"
        lines.append(f"- {comparison.first.version} held {len(comparison.first.held_cases)} reserved cases.")
        lines.append(f"- {comparison.last.version} held {len(comparison.last.held_cases)} reserved cases.")
        lines.append(f"- Regressions: {regressions}.")
        lines.append(f"- Confirmed. {comparison.last.version} is the recommended version."
                     if comparison.confirmed
                     else f"- Unconfirmed. {comparison.fallback} remains the fallback.")

    lines += ["", "## Experiment log", "", HEADER]
    lines += [row(record) for record in report.log]

    return "\n".join(lines) + "\n"


def _with_improver(version: ImprovementVersion) -> ImprovementVersion:
    """A version with no improver files is given the default improver skill, so V1 carries the
    strategy it improves by and every later version can change it."""
    if any(path.startswith(IMPROVER_FOLDER + "/") for path in version.files):
        return version

    skill = resources.files("standard_agents.improvements").joinpath("prompts/improve.md").read_text(
        encoding="utf-8")

    return replace(version, files=dict(sorted({**version.files, _IMPROVER_SKILL: skill}.items())))

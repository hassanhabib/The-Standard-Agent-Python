# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""The built-in evaluator and the built-in improver, through real agents composed from the
version's snapshot (SPEC.md 4.16). One brain plays both parts, as the frozen brain does in a real
run: asked by the improver's skill, it proposes a skill that tells the agent the answer; asked as
the agent, it answers from whatever skill it was given."""

import os
import shutil
import tempfile
import uuid

from standard_agents.improvements import (
    ImprovementCase,
    ImprovementLimits,
    ImprovementVersion,
    StandardImprovement,
    adopt)
from standard_agents.improvements.models.attempts import AttemptDecision
from standard_agents.improvements.models.improvements import ImprovementStopReason

DOCUMENT = '{ "name": "desk", "skills": "skills", "memory": false, "maxTurns": 3 }'

PROPOSAL = """FINAL: {
  "description": "tell the agent the refund window",
  "prediction": "'refund-window' passes",
  "predictedCases": ["refund-window"],
  "falsifier": "'refund-window' still fails",
  "change": { "writeFiles": { "skills/refunds.md": "---\\nname: refunds\\ndescription: Refund rules.\\n---\\nThe refund window is 30 days." } }
}"""


async def _brain(system_prompt: str, user_prompt: str) -> str:
    if "You are improving the agent" in system_prompt:
        return PROPOSAL

    if "The refund window is 30 days." in system_prompt:
        return "FINAL: Refunds are accepted within 30 days."

    return "FINAL: I am not sure."


async def test_should_improve_a_real_agent_by_writing_its_own_skill():
    # given
    first = ImprovementVersion("V1", None, DOCUMENT, {
        "skills/desk.md": "---\nname: desk\ndescription: The help desk.\n---\nAnswer customers briefly."})

    refund_window = ImprovementCase(
        "refund-window", "How long do I have to return an item?", answer_must_contain=["30 days"])

    improvement = (StandardImprovement()
                   .agent(first)
                   .development_cases([refund_window])
                   .limits(ImprovementLimits(max_version=2))
                   .compose(lambda agent: agent.on_brain(_brain))
                   .compose_improver(lambda agent: agent.on_brain(_brain)))

    # when
    report = await improvement.run()

    # then
    assert report.baseline.failed_cases == ["refund-window"]
    [attempt] = report.log
    assert attempt.decision is AttemptDecision.ACCEPTED, attempt.evidence
    assert "30 days" in report.versions[-1].files["skills/refunds.md"]
    assert "improver/improve.md" in report.versions[-1].files
    assert report.stop_reason is ImprovementStopReason.MAX_VERSION_REACHED


async def test_should_adopt_a_version_folder_reading_its_files_from_that_folder():
    # given
    parent = os.path.join(tempfile.gettempdir(), uuid.uuid4().hex)
    folder = os.path.join(parent, "V2")
    os.makedirs(os.path.join(folder, "skills"))

    with open(os.path.join(folder, "agent.json"), "w", encoding="utf-8") as file:
        file.write(DOCUMENT)

    with open(os.path.join(folder, "skills", "refunds.md"), "w", encoding="utf-8") as file:
        file.write("---\nname: refunds\ndescription: Refund rules.\n---\nThe refund window is 30 days.")

    try:
        # when
        outcome = await adopt(folder).on_brain(_brain).run("How long do I have to return an item?")

        # then
        assert "30 days" in outcome.result
    finally:
        shutil.rmtree(parent, ignore_errors=True)

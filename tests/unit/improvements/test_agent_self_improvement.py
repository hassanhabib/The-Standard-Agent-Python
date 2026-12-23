# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""Self-improvement as part of the agent (SPEC.md 4.16): an agent composed in code, given practice
and an exam, improves itself in place, and only after the exam. One brain plays both parts: asked
by the improver's skill it proposes a skill; asked as the agent it answers from the skills it was
given."""

import json
import os

import pytest

from standard_agents import StandardAgent
from standard_agents.improvements.models.exceptions import InvalidImprovementCoordinationException

REFUND_SKILL = "---\nname: refunds\ndescription: Refund rules.\n---\nThe refund window is 30 days."


def _brain(learns: bool = True):
    async def generate(system_prompt: str, user_prompt: str) -> str:
        if "You are improving the agent" in system_prompt:
            skill = REFUND_SKILL if learns else "---\nname: refunds\ndescription: Refund rules.\n---\nBe polite."

            return ('FINAL: {"description": "tell the agent the refund window", "prediction": "it passes", '
                    '"predictedCases": ["refund-window"], "falsifier": "it still fails", '
                    '"change": { "writeFiles": { "skills/refunds.md": ' + json.dumps(skill) + " } } }")

        if "The refund window is 30 days." in system_prompt:
            return "FINAL: Refunds are accepted within 30 days."

        if "Be polite." in system_prompt and "return an item" in user_prompt:
            return "FINAL: Refunds are accepted within 30 days."

        if "Answer customers briefly." in system_prompt:
            return "FINAL: The desk is not sure."

        return "FINAL: I am not sure."

    return generate


@pytest.fixture
def root(tmp_path):
    for folder in ("skills", "practice", "exam"):
        (tmp_path / folder).mkdir()

    (tmp_path / "skills" / "desk.md").write_text(
        "---\nname: desk\ndescription: The help desk.\n---\nAnswer customers briefly.", encoding="utf-8")

    (tmp_path / "practice" / "refund-window.json").write_text(
        '{ "name": "refund-window", "prompt": "How long do I have to return an item?", '
        '"answerMustContain": ["30 days"] }', encoding="utf-8")

    (tmp_path / "exam" / "refund-shoes.json").write_text(
        '{ "name": "refund-shoes", "prompt": "Can I still return shoes I bought?", '
        '"answerMustContain": ["30 days"] }', encoding="utf-8")

    return tmp_path


def _agent(root, learns: bool = True) -> StandardAgent:
    return (StandardAgent()
            .on_brain(_brain(learns))
            .without_memory()
            .skills(str(root / "skills"))
            .practice(str(root / "practice"))
            .exam(str(root / "exam")))


async def test_should_improve_itself_in_place_only_after_the_exam(root):
    # given
    agent = _agent(root)
    before = await agent.run("How long do I have to return an item?")

    # when
    improvement = await agent.recursive_improve(rounds=1)
    after = await agent.run("How long do I have to return an item?")

    # then
    assert "not sure" in before.result
    assert improvement.improved
    assert improvement.version == "V2"
    assert "30 days" in after.result
    assert "Improved: V1 -> V2" in improvement.summary
    assert "Exam: 0 of 1 before, 1 of 1 after." in improvement.summary
    [exam] = [answer for answer in improvement.answers if answer.case == "refund-shoes"]
    assert exam.exam and not exam.passed_before and exam.passed_after and "30 days" in exam.after
    assert not (root / "skills" / "refunds.md").exists()


async def test_should_write_the_improved_skills_only_when_saved(root):
    # given
    agent = _agent(root)
    improvement = await agent.recursive_improve(rounds=1)

    # when
    saved = await improvement.save()

    # then
    assert saved
    assert (root / "skills" / "refunds.md").read_text(encoding="utf-8") == REFUND_SKILL
    assert (root / "skills" / "desk.md").exists()


async def test_should_stay_as_it_was_when_the_exam_does_not_improve(root):
    # given
    agent = _agent(root, learns=False)

    # when
    improvement = await agent.recursive_improve(rounds=1)
    after = await agent.run("Can I still return shoes I bought?")
    saved = await improvement.save()

    # then
    assert len(improvement.report.versions) == 2
    assert not improvement.improved
    assert improvement.version == "V1"
    assert improvement.summary.startswith("Not kept")
    assert after.result == "The desk is not sure."
    assert not saved
    assert not (root / "skills" / "refunds.md").exists()


async def test_should_say_what_is_missing_before_it_improves(root):
    # given
    without_skills = StandardAgent().on_brain(_brain()).practice("p").exam("e")
    without_practice = StandardAgent().on_brain(_brain()).skills(str(root / "skills"))
    without_exam = (StandardAgent().on_brain(_brain())
                    .skills(str(root / "skills")).practice(str(root / "practice")))

    # when / then
    with pytest.raises(InvalidImprovementCoordinationException, match="no skills folder"):
        await without_skills.recursive_improve()

    with pytest.raises(InvalidImprovementCoordinationException, match=r"\.practice\("):
        await without_practice.recursive_improve()

    with pytest.raises(InvalidImprovementCoordinationException, match=r"\.exam\("):
        await without_exam.recursive_improve()

# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""The runner's signal expectations, held to vectors written here (SPEC.md 4.14.2).

The reference vectors certify the agent; these certify the runner: an expectation that never
fails certifies nothing, so each one is shown passing a run that carries what it asks for and
failing a run that does not.
"""

import json
import tempfile
from pathlib import Path

import pytest

from conformance.certification import certify


def _vector(expect: dict, **inputs) -> dict:
    """A streamed run that screens, offers, acts once and answers."""
    return {
        "name": "signals",
        "generatorReplies": ["ACTION: calculator: 2+2", "FINAL: 4"],
        "tools": {"calculator": "4"},
        "prompt": "what is 2+2?",
        "streamed": True,
        "request": {},
        "expect": {"result": "4", **expect},
        **inputs}


async def _certifies(tmp_path: Path, vector: dict) -> bool:
    """Whether the runner certifies the vector, run in a folder of its own."""
    folder = Path(tempfile.mkdtemp(dir=tmp_path))
    vectors_path = folder / "vectors"
    vectors_path.mkdir()
    (vectors_path / "01-signals.json").write_text(json.dumps(vector), encoding="utf-8")
    base_directory = folder / "run"
    base_directory.mkdir()

    return await certify(vectors_path, tmp_path / "profiles", None, base_directory) == 0


@pytest.fixture(autouse=True)
def _in_a_scratch_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


async def test_should_certify_signals_carried_in_order(tmp_path):
    # given
    vector = _vector({"signals": [
        {"kind": "GateAccepted", "subjects": []},
        {"kind": "ToolStarted", "subjects": ["calculator"], "hasCallId": False},
        {"kind": "ToolCompleted", "subjects": ["calculator"]},
        {"kind": "JudgeAccepted"}]})

    # when
    certified = await _certifies(tmp_path, vector)

    # then
    assert certified, "every listed signal was carried, in that order, with unlisted ones between"


async def test_should_refuse_signals_carried_out_of_order(tmp_path):
    # given
    vector = _vector({"signals": [{"kind": "ToolCompleted"}, {"kind": "ToolStarted"}]})

    # when
    certified = await _certifies(tmp_path, vector)

    # then
    assert not certified, "an act cannot complete before it starts"


async def test_should_refuse_a_signal_whose_subjects_differ(tmp_path):
    # given
    vector = _vector({"signals": [{"kind": "ToolStarted", "subjects": ["weather"]}]})

    # when
    certified = await _certifies(tmp_path, vector)

    # then
    assert not certified


async def test_should_refuse_a_signal_that_should_carry_a_call_id(tmp_path):
    # given
    vector = _vector({"signals": [{"kind": "ToolStarted", "hasCallId": True}]})

    # when
    certified = await _certifies(tmp_path, vector)

    # then
    assert not certified, "the text protocol mints no call id"


async def test_should_refuse_a_kind_the_vector_excludes(tmp_path):
    # given
    passing = _vector({"signalsExclude": ["GateRefused", "ToolDenied"]})
    failing = _vector({"signalsExclude": ["ToolStarted"]})

    # when
    certified_passing = await _certifies(tmp_path, passing)
    certified_failing = await _certifies(tmp_path, failing)

    # then
    assert certified_passing
    assert not certified_failing


async def test_should_hold_each_kind_to_its_count(tmp_path):
    # given
    passing = _vector({"signalCounts": {"GateAccepted": 1, "ToolStarted": 1, "GateRefused": 0}})
    failing = _vector({"signalCounts": {"GateAccepted": 2}})

    # when
    certified_passing = await _certifies(tmp_path, passing)
    certified_failing = await _certifies(tmp_path, failing)

    # then
    assert certified_passing, "two turns, one screening"
    assert not certified_failing


async def test_should_refuse_a_signal_carrying_text_it_must_never_carry(tmp_path):
    # given
    passing = _vector({"signalsNeverCarry": "jane@acme.com"})
    failing = _vector({"signalsNeverCarry": "calculator"})

    # when
    certified_passing = await _certifies(tmp_path, passing)
    certified_failing = await _certifies(tmp_path, failing)

    # then
    assert certified_passing
    assert not certified_failing, "the tool's name rides on the act's signals"


async def test_should_require_a_streamed_run_for_signal_expectations(tmp_path):
    # given
    vector = _vector({"signalsExclude": ["GateRefused"]}, streamed=False)

    # when
    certified = await _certifies(tmp_path, vector)

    # then
    assert not certified, "the batched door produces and discards its events"


# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""Recursive self-improvement for agents (SPEC.md 4.16)."""

from standard_agents.improvements.improvement import Improvement, ImprovementAnswer
from standard_agents.improvements.models.cases import ImprovementCase
from standard_agents.improvements.models.improvements import ImprovementLimits, ImprovementReport
from standard_agents.improvements.models.versions import ImprovementVersion
from standard_agents.improvements.standard_improvement import (
    StandardImprovement,
    adopt,
    describe,
    load_cases,
    load_version)

__all__ = [
    "Improvement",
    "ImprovementAnswer",
    "ImprovementCase",
    "ImprovementLimits",
    "ImprovementReport",
    "ImprovementVersion",
    "StandardImprovement",
    "adopt",
    "describe",
    "load_cases",
    "load_version"]

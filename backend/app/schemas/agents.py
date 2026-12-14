"""Structured outputs produced by each agent.

These models double as the JSON schemas sent to the LLM, so they avoid
constructs structured outputs cannot express (free-form dicts, length limits).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# --------------------------------------------------------------------------
# Planner
# --------------------------------------------------------------------------


class Requirement(BaseModel):
    id: str = Field(description="Stable identifier such as FR-1 or NFR-2.")
    type: Literal["functional", "non_functional"]
    description: str
    priority: Literal["high", "medium", "low"]


class PlannedTask(BaseModel):
    id: str = Field(description="Identifier such as T1.")
    title: str
    description: str
    depends_on: list[str] = Field(description="Ids of tasks that must be completed first.")
    files: list[str] = Field(description="Files this task creates or changes.")


class Technology(BaseModel):
    name: str
    purpose: str


class PlannedFile(BaseModel):
    path: str = Field(description="Relative POSIX path, e.g. inventory/models.py.")
    purpose: str


class DevelopmentPlan(BaseModel):
    project_name: str = Field(description="Short snake_case name for the project.")
    summary: str
    requirements: list[Requirement]
    tasks: list[PlannedTask]
    technologies: list[Technology]
    files: list[PlannedFile]
    entry_point: str = Field(description="Main module or function a user would call.")
    testing_strategy: str
    assumptions: list[str]
    risks: list[str]


# --------------------------------------------------------------------------
# Developer
# --------------------------------------------------------------------------


class FileChange(BaseModel):
    path: str = Field(description="Relative POSIX path. Never under tests/.")
    action: Literal["create", "update", "delete"]
    content: str = Field(description="Complete new file content. Empty string for delete.")
    rationale: str


class TestDispute(BaseModel):
    __test__ = False  # not a pytest test class

    test_name: str
    reason: str = Field(description="Why the test itself is wrong, with evidence from the requirements.")


class DeveloperOutput(BaseModel):
    summary: str
    files: list[FileChange]
    addressed_feedback: list[str] = Field(
        description="One line per feedback item explaining how it was handled. Empty on the first pass."
    )
    test_disputes: list[TestDispute] = Field(
        description="Tests believed to be incorrect. Leave empty unless certain."
    )


# --------------------------------------------------------------------------
# Tester
# --------------------------------------------------------------------------


class GeneratedFile(BaseModel):
    path: str
    content: str


class TestCaseSpec(BaseModel):
    __test__ = False  # not a pytest test class

    name: str = Field(description="Test function name, e.g. test_median_even_length.")
    kind: Literal["unit", "integration"]
    description: str
    requirement_ids: list[str]


class DisputeResolution(BaseModel):
    test_name: str
    accepted: bool
    explanation: str


class TesterOutput(BaseModel):
    __test__ = False  # not a pytest test class

    summary: str
    test_files: list[GeneratedFile] = Field(description="Files under tests/, named test_*.py.")
    test_cases: list[TestCaseSpec]
    dispute_resolutions: list[DisputeResolution]


# --------------------------------------------------------------------------
# Reviewer
# --------------------------------------------------------------------------

Severity = Literal["critical", "high", "medium", "low", "info"]
FindingCategory = Literal[
    "correctness",
    "security",
    "readability",
    "maintainability",
    "performance",
    "standards",
    "requirements",
]


class ReviewFinding(BaseModel):
    severity: Severity
    category: FindingCategory
    file: str
    line: int | None = Field(description="1-based line number, or null when not line specific.")
    message: str
    suggestion: str


class ReviewScores(BaseModel):
    correctness: int = Field(description="1-10")
    readability: int = Field(description="1-10")
    maintainability: int = Field(description="1-10")
    security: int = Field(description="1-10")
    standards: int = Field(description="1-10")
    requirement_compliance: int = Field(description="1-10")


class RequirementCheck(BaseModel):
    requirement_id: str
    status: Literal["met", "partial", "missing"]
    note: str


class ReviewerOutput(BaseModel):
    summary: str
    decision: Literal["approved", "rejected"]
    scores: ReviewScores
    findings: list[ReviewFinding]
    strengths: list[str]
    requirement_coverage: list[RequirementCheck]

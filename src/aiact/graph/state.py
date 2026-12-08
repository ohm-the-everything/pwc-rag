"""Graph state and the structured-output schemas the LLM fills in."""

from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field

from aiact.tools.deadlines import Obligation
from aiact.tools.fines import CompanySize, ViolationType

# --------------------------------------------------------------------------- LLM schemas


class GuardDecision(BaseModel):
    in_scope: bool = Field(description="True if the question is about EU AI regulation")
    reason: str = Field(description="One short sentence")


class Subtask(BaseModel):
    kind: Literal["search", "fine", "deadline"]
    query: str = Field(description="Self-contained search query or short description of the step")
    violation_type: ViolationType | None = None
    annual_turnover_eur: float | None = None
    company_size: CompanySize | None = None
    obligation: Obligation | None = None


class Plan(BaseModel):
    rationale: str = Field(description="One sentence: how the question splits up")
    subtasks: list[Subtask] = Field(min_length=1, max_length=4)


class Grades(BaseModel):
    relevant: list[int] = Field(description="Numbers of the passages that help answer the query")


class Rewrite(BaseModel):
    query: str


class Verdict(BaseModel):
    grounded: bool = Field(description="True if every claim is supported by the evidence")
    unsupported_claims: list[str] = Field(
        default_factory=list, description="Claims in the answer that the evidence does not support")
    missing_evidence: str = Field(
        "", description="A part of the question the evidence does not cover at all; empty if none")


# --------------------------------------------------------------------------- graph state


class TraceEvent(TypedDict, total=False):
    node: str
    graph: str  # main | rag
    ms: float
    llm: list[dict]
    detail: dict


class SubtaskResult(TypedDict, total=False):
    id: int
    round: int
    kind: str
    query: str
    tool: str
    output: dict  # tool output, or {"passages": [...], "amendments": [...]} for search
    error: str


class AgentState(TypedDict, total=False):
    question: str
    today: str  # ISO date, fixed for reproducible evaluation
    in_scope: bool
    guard_reason: str
    plan: list[dict]
    plan_rationale: str
    round: int  # increments on every corrective loop (replan or repair)
    results: Annotated[list[SubtaskResult], operator.add]
    answer: str
    citations: list[str]
    verdict: dict
    trace: Annotated[list[TraceEvent], operator.add]


class SubtaskState(TypedDict):
    """Payload sent to run_subtask by the planner's Send fan-out."""
    question: str
    today: str
    round: int
    id: int
    subtask: dict


class RagState(TypedDict, total=False):
    query: str
    original_query: str
    passages: list[dict]
    relevant: list[dict]
    retries: int
    grading: str  # llm | reranker | off
    trace: Annotated[list[TraceEvent], operator.add]

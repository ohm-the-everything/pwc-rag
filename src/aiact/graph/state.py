"""Graph state and the structured-output schemas the LLM fills in."""

from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict, Union

from pydantic import BaseModel, Field

from aiact.tools.deadlines import Obligation
from aiact.tools.fines import CompanySize, ViolationType

# --------------------------------------------------------------------------- LLM schemas


class GuardDecision(BaseModel):
    # Decision only: a free-text "reason" cost ~85 output tokens (~2.3 s) per request.
    in_scope: bool = Field(description="True if the question is about EU AI regulation")


class Subtask(BaseModel):
    """Internal, flat representation of one unit of work (what run_subtask receives)."""
    kind: Literal["search", "fine", "deadline"]
    query: str = ""
    violation_type: ViolationType | None = None
    annual_turnover_eur: float | None = None
    company_size: CompanySize | None = None
    obligation: Obligation | None = None


# What the planner LLM emits: one typed step per kind (a discriminated union), so the
# model never has to write out the other kinds' fields as nulls. Fewer output tokens =
# lower latency, since decode dominates (see the load-test analysis).
class SearchStep(BaseModel):
    kind: Literal["search"]
    query: str


class FineStep(BaseModel):
    kind: Literal["fine"]
    violation_type: ViolationType
    # Optional on purpose: a missing figure must not invalidate the whole plan (and its
    # valid sibling steps). validate_plan turns a fine step without a turnover into a search.
    annual_turnover_eur: float | None = None
    company_size: CompanySize | None = None


class DeadlineStep(BaseModel):
    kind: Literal["deadline"]
    obligation: Obligation


Step = Annotated[Union[SearchStep, FineStep, DeadlineStep], Field(discriminator="kind")]  # noqa: UP007


class Plan(BaseModel):
    # No free-text rationale: it cost 80-250 output tokens per plan, and the typed
    # subtasks already show the decomposition in the UI.
    subtasks: list[Step] = Field(min_length=1, max_length=4)

    def to_subtasks(self) -> list[Subtask]:
        out = []
        for st in self.subtasks:
            d = st.model_dump()
            if st.kind == "fine":
                d["query"] = f"maximum fine ({st.violation_type}, {st.company_size})"
            elif st.kind == "deadline":
                d["query"] = f"application date: {st.obligation}"
            out.append(Subtask(**d))
        return out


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
    plan: list[dict]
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

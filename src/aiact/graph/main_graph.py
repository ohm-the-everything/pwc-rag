"""Main agent graph: guard, plan, execute in parallel, complete evidence, synthesize, verify.

  START -> guard -(out of scope)-> refuse -> END
              \\-(in scope)-> planner =Send=> run_subtask (x N, parallel) -> complete_evidence -> synthesizer -> verifier
                               ^                                                                    ^          |
                               |                                                                    |          |
                               +---- replan: evidence missing --------------------------------------+----------+
                                                                            repair: wording unsupported --------+
                                                                                                    accept -> END

complete_evidence is deterministic (no LLM): named provisions, tool legal bases and whole
enumerated lists the searches missed (aiact.graph.completion).

This module holds only the wiring: edges, routing and build_graph. The nodes are in
aiact.graph.nodes, plan repair in aiact.graph.planning, answer checks in
aiact.graph.verification.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from aiact.graph.nodes import (
    complete_evidence,
    guard,
    planner,
    refuse,
    run_subtask,
    synthesizer,
    verifier,
)
from aiact.graph.state import AgentState, SubtaskState


def after_guard(state: AgentState) -> str:
    return "planner" if state["in_scope"] else "refuse"


def fan_out(state: AgentState) -> list[Send]:
    """Map step: one independent run_subtask per planned subtask, run in parallel.
    Results are merged by the `results` reducer and re-sorted by id before synthesis,
    so completion order never leaks into prompts."""
    base = max((r["id"] for r in state.get("results", [])), default=-1) + 1
    return [Send("run_subtask", SubtaskState(question=state["question"], today=state["today"],
                                             round=state.get("round", 0), id=base + i,
                                             subtask=st))
            for i, st in enumerate(state["plan"])]


def after_verify(state: AgentState) -> str:
    return {"replan": "planner", "repair": "synthesizer"}.get(
        state.get("verdict", {}).get("action"), END)


def build_graph(checkpointer=None):
    g = StateGraph(AgentState)
    g.add_node("guard", guard)
    g.add_node("refuse", refuse)
    g.add_node("planner", planner)
    g.add_node("run_subtask", run_subtask)
    g.add_node("complete_evidence", complete_evidence)
    g.add_node("synthesizer", synthesizer)
    g.add_node("verifier", verifier)

    g.add_edge(START, "guard")
    g.add_conditional_edges("guard", after_guard, ["planner", "refuse"])
    g.add_edge("refuse", END)
    g.add_conditional_edges("planner", fan_out, ["run_subtask"])
    g.add_edge("run_subtask", "complete_evidence")
    g.add_edge("complete_evidence", "synthesizer")
    g.add_edge("synthesizer", "verifier")
    g.add_conditional_edges("verifier", after_verify, ["planner", "synthesizer", END])
    return g.compile(checkpointer=checkpointer, name="aiact_agent")


graph = build_graph()

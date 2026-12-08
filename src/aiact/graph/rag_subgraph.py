"""Corrective-RAG subgraph.

  START -> retrieve -> rerank -> link_amendments -> grade -(too few relevant, retry left)-> rewrite -> retrieve
                                                          \\-(enough / no retries left)-> END

* retrieve:        hybrid dense+BM25 search (RRF) plus exact lookup of any article or
                   annex the query names explicitly.
* rerank:          cross-encoder, keep top-k.
* link_amendments: deterministic join to the Omnibus amendments of every AI Act
                   provision in the top-k, *before* grading, so the grader and the
                   synthesizer judge the law as amended, not the 2024 text.
* grade:           LLM relevance grading (one call for all passages). In "adaptive" mode
                   it is skipped when the reranker is already confident.
* rewrite:         LLM query rewrite into the Act's vocabulary, then one more round.

Compiled on its own with explicit input/output schemas, so it is testable and
evaluable in isolation and reusable from any parent graph."""

from __future__ import annotations

import asyncio
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from aiact.config import get_settings
from aiact.graph import prompts
from aiact.graph.state import Grades, RagState, Rewrite
from aiact.graph.tracing import traced
from aiact.llm import get_llm
from aiact.retrieval.store import Passage, get_store

PASSAGE_CHARS = 700  # what the grader sees per passage
_EXPLICIT_REF = re.compile(r"\b(Article\s+\d+[a-z]?|Annex\s+[IVXL]+)\b", re.I)


class RagInput(TypedDict):
    query: str


class RagOutput(TypedDict):
    query: str
    relevant: list[dict]
    retries: int
    grading: str
    trace: list


def _canonical(ref: str) -> str:
    kind, num = ref.split()
    return f"Annex {num.upper()}" if kind.lower() == "annex" else f"Article {num.lower()}"


@traced("retrieve", "rag")
async def retrieve(state: RagState) -> dict:
    store = get_store()
    query = state["query"]
    hits = await asyncio.to_thread(store.search, query)
    explicit = sorted({_canonical(r) for r in _EXPLICIT_REF.findall(query)})
    if explicit:
        have = {p.id for p in hits}
        exact = await asyncio.to_thread(store.by_refs, explicit)
        hits = [p for p in exact if p.id not in have] + hits
    update = {"passages": [p.to_dict() for p in hits],
              "_detail": {"query": query, "hits": len(hits), "explicit_refs": explicit}}
    if "original_query" not in state:
        update.update(original_query=query, retries=0, relevant=[])
    return update


@traced("rerank", "rag")
async def rerank(state: RagState) -> dict:
    s, store = get_settings(), get_store()
    passages = [Passage(**p) for p in state["passages"]]
    if s.use_reranker:
        top = await asyncio.to_thread(store.rerank, state["query"], passages, s.rerank_k)
    else:
        top = passages[: s.rerank_k]
    return {"passages": [p.to_dict() for p in top],
            "_detail": {"top": [(p.citation, round(p.rerank_score if p.rerank_score is not None
                                                     else p.score, 3)) for p in top]}}


@traced("link_amendments", "rag")
async def link_amendments(state: RagState) -> dict:
    passages = state["passages"]
    refs = sorted({p["ref"] for p in passages
                   if p["source"] == "ai_act" and p["doc_type"] in ("article", "annex")})
    have = {p["id"] for p in passages}
    found = await asyncio.to_thread(get_store().amendments_for, refs)
    # one chunk per amendment point is enough context; keep the first part of each
    amendments, seen_points = [], set()
    for a in found:
        if a.id not in have and a.ref not in seen_points:
            seen_points.add(a.ref)
            amendments.append(dict(a.to_dict(), linked=True))
    return {"passages": passages + amendments,
            "_detail": {"articles": refs, "amendments": [a["citation"] for a in amendments]}}


def _adaptive_accept(passages: list[dict]) -> list[int] | None:
    """Skip the LLM when the reranker is confident: enough passages above a high score."""
    s = get_settings()
    scored = [(i, p.get("rerank_score")) for i, p in enumerate(passages) if not p.get("linked")]
    confident = [i for i, sc in scored if sc is not None and sc >= s.rerank_accept]
    if len(confident) < s.min_relevant:
        return None
    keep = {i for i, sc in scored if sc is not None and sc >= s.rerank_floor}
    base_refs = {passages[i]["ref"] for i in keep}
    keep |= {i for i, p in enumerate(passages)
             if p.get("linked") and set(p.get("amends", [])) & base_refs}
    return sorted(keep)


@traced("grade", "rag")
async def grade(state: RagState) -> dict:
    s = get_settings()
    passages = state["passages"]
    mode = s.grade_mode
    keep: list[int] | None = None
    if mode == "off" or not passages:
        keep, how = list(range(len(passages))), "off"
    elif mode == "adaptive" and (keep := _adaptive_accept(passages)) is not None:
        how = "reranker"
    else:
        listing = "\n\n".join(f"[{i + 1}] {p['citation']}: {p['text'][:PASSAGE_CHARS]}"
                              for i, p in enumerate(passages))
        grades = await get_llm().structured(
            prompts.GRADER, f"Query: {state['query']}\n\nPassages:\n{listing}", Grades,
            ctx={"query": state["query"], "passages": passages})
        keep, how = [i - 1 for i in grades.relevant if 1 <= i <= len(passages)], "llm"
    keep_set = set(keep)
    # an amendment of a kept provision is always relevant: it changes what that text says
    kept_refs = {passages[i]["ref"] for i in keep_set if not passages[i].get("linked")}
    keep_set |= {i for i, p in enumerate(passages)
                 if p.get("linked") and set(p.get("amends", [])) & kept_refs}
    for i, p in enumerate(passages):
        p["relevant"] = i in keep_set
    seen = {p["id"] for p in state.get("relevant", [])}
    relevant = state.get("relevant", []) + [p for p in passages
                                            if p["relevant"] and p["id"] not in seen]
    update = {"passages": passages, "relevant": relevant, "grading": how,
              "_detail": {"grading": how,
                          "relevant": [p["citation"] for p in passages if p["relevant"]]}}
    if len(relevant) < s.min_relevant and state.get("retries", 0) >= s.max_rag_retries:
        # retries spent: hand over the best candidates, flagged as weak evidence
        fallback = [dict(p, weak=True) for p in passages[:2] if p["id"] not in seen
                    and not p["relevant"]]
        update["relevant"] = relevant + fallback
    return update


def after_grade(state: RagState) -> str:
    s = get_settings()
    if len(state.get("relevant", [])) < s.min_relevant and state.get("retries", 0) < s.max_rag_retries:
        return "rewrite"
    return END


@traced("rewrite", "rag")
async def rewrite(state: RagState) -> dict:
    new = await get_llm().structured(
        prompts.REWRITER, f"Original query: {state['original_query']}", Rewrite,
        ctx={"query": state["original_query"]})
    return {"query": new.query, "retries": state.get("retries", 0) + 1,
            "_detail": {"new_query": new.query}}


def build_rag_graph():
    g = StateGraph(RagState, input_schema=RagInput, output_schema=RagOutput)
    g.add_node("retrieve", retrieve)
    g.add_node("rerank", rerank)
    g.add_node("link_amendments", link_amendments)
    g.add_node("grade", grade)
    g.add_node("rewrite", rewrite)
    g.add_edge(START, "retrieve")
    g.add_edge("retrieve", "rerank")
    g.add_edge("rerank", "link_amendments")
    g.add_edge("link_amendments", "grade")
    g.add_conditional_edges("grade", after_grade, ["rewrite", END])
    g.add_edge("rewrite", "retrieve")
    return g.compile(name="rag")


rag_graph = build_rag_graph()

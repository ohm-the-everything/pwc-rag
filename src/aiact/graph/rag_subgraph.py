"""Corrective-RAG subgraph.

  START -> retrieve -> rerank -> link_amendments -> grade -(too few relevant, retry left)-> rewrite -> retrieve
                                                          \\-(enough / no retries left)-> END

* retrieve:        fuse hybrid searches for the question and subtask with exact
                   references and heading matches.
* rerank:          cross-encoder, keep top-k.
* link_amendments: deterministic join to the Omnibus amendments of every AI Act
                   provision in the top-k, *before* grading, so the grader and the
                   synthesizer judge the law as amended, not the 2024 text.
* grade:           decides which passages are relevant: by the cross-encoder score
                   (GRADE_MODE=reranker, default, no LLM call) or by one LLM call for all
                   passages (GRADE_MODE=llm). Too few relevant -> rewrite.
* rewrite:         LLM query rewrite into the Act's vocabulary, then one more round.

Compiled on its own with explicit input/output schemas, so it is testable and
evaluable in isolation and reusable from any parent graph."""

from __future__ import annotations

import asyncio
import re
from typing import NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph

from aiact.config import get_settings
from aiact.evidence import passage_groups
from aiact.graph import prompts
from aiact.graph.state import Grades, RagState, Rewrite
from aiact.graph.tracing import traced
from aiact.llm import get_llm
from aiact.retrieval.query import extract_references, retrieve_candidates
from aiact.retrieval.store import Passage, get_store

PASSAGE_CHARS = 700  # what the grader sees per passage
_OMNIBUS = re.compile(r"\b(?:Omnibus|2026/1744)\b", re.I)


class RagInput(TypedDict):
    query: str
    question: NotRequired[str]


class RagOutput(TypedDict):
    query: str
    relevant: list[dict]
    retries: int
    grading: str
    trace: list


@traced("retrieve", "rag")
async def retrieve(state: RagState) -> dict:
    store = get_store()
    query = state["query"]
    question = state.get("question") or state.get("original_query") or query
    hits = await asyncio.to_thread(retrieve_candidates, store, question, query,
                                   get_settings().retrieve_k)
    explicit = list(dict.fromkeys(ref.provision or ref.source
                                  for text in (question, query)
                                  for ref in extract_references(text)))
    update = {"passages": [p.to_dict() for p in hits],
              "_detail": {"query": query, "hits": len(hits), "explicit_refs": explicit}}
    if "original_query" not in state:
        update.update(original_query=query, retries=0, relevant=[])
    return update


def _with_list_continuations(ranked: list[Passage], k: int, floor: float) -> list[Passage]:
    """Keep an open list and its next chunk together within the passage budget."""
    by_id = {p.id: p for p in ranked}
    selected = []
    for group in passage_groups([p.to_dict() for p in ranked], floor):
        if len(selected) + len(group) <= k:
            selected.extend(by_id[p["id"]] for p in group)
    return selected


@traced("rerank", "rag")
async def rerank(state: RagState) -> dict:
    s, store = get_settings(), get_store()
    passages = [Passage(**p) for p in state["passages"]]
    if s.use_reranker:
        # The floor is calibrated on a single legal search. A whole case description
        # dilutes its scores, even when the requested paragraph is among the candidates.
        query = state["query"]
        question = state.get("question") or state.get("original_query") or query
        if _OMNIBUS.search(question) and not _OMNIBUS.search(query):
            query += " Digital Omnibus amendment"
        ranked = await asyncio.to_thread(store.rerank, query, passages, len(passages))
        floor = s.rerank_floor if s.grade_mode == "reranker" else float("-inf")
        top = _with_list_continuations(ranked, s.rerank_k, floor)
    else:
        top = passages[: s.rerank_k]
    return {"passages": [p.to_dict() for p in top],
            "_detail": {"top": [(p.citation, round(p.rerank_score if p.rerank_score is not None
                                                     else p.score, 3)) for p in top]}}


@traced("link_amendments", "rag")
async def link_amendments(state: RagState) -> dict:
    """Both directions: an AI Act provision pulls in the Omnibus points that amend it, and
    a retrieved Omnibus point pulls in the start of the provision it amends."""
    store = get_store()
    passages = state["passages"]
    have = {p["id"] for p in passages}
    refs = list(dict.fromkeys(p["ref"] for p in passages
                   if p["source"] == "ai_act" and p["doc_type"] in ("article", "annex")))
    found = await asyncio.to_thread(store.amendments_for, refs)
    # every chunk of each amendment point: the operative change can sit in any part
    # (Omnibus point 38 inserts Art. 99(6a) in its last part)
    linked = [dict(a.to_dict(), linked=True)
              for a in sorted(found, key=lambda a: (a.ref, a.id)) if a.id not in have]
    targets = sorted({t for p in passages if p["doc_type"] == "amendment"
                      for t in p.get("amends", []) if t not in refs})
    if targets:
        # A long article must not exhaust the lookup budget for the other targets.
        for target in targets:
            base = await asyncio.to_thread(store.by_refs, [target], 1)
            linked.extend(dict(b.to_dict(), linked=True, amends=[]) for b in base if b.id not in have)
    parent_rank = {}
    for rank, passage in enumerate(passages):
        for ref in [passage["ref"], *passage.get("amends", [])]:
            parent_rank.setdefault(ref, rank)
    linked.sort(key=lambda p: (min(parent_rank.get(ref, len(passages))
                                   for ref in [p["ref"], *p.get("amends", [])]), p["id"]))
    return {"passages": passages + linked,
            "_detail": {"articles": refs, "amendments": [a["citation"] for a in linked
                                                         if a["doc_type"] == "amendment"],
                        "base_provisions": [b["citation"] for b in linked
                                            if b["doc_type"] != "amendment"]}}


@traced("grade", "rag")
async def grade(state: RagState) -> dict:
    s = get_settings()
    passages = state["passages"]
    mode = s.grade_mode
    if mode == "off" or not passages:
        keep, how = list(range(len(passages))), "off"
    elif mode == "reranker":  # cross-encoder score as the relevance judge: no LLM call
        # no score (reranker disabled for an ablation): nothing to judge by, keep the hit
        keep = [i for i, p in enumerate(passages) if not p.get("linked")
                and (p.get("rerank_score") is None or p["rerank_score"] >= s.rerank_floor)]
        how = "reranker"
    else:
        listing = "\n\n".join(f"[{i + 1}] {p['citation']}: {p['text'][:PASSAGE_CHARS]}"
                              for i, p in enumerate(passages))
        grades = await get_llm().structured(
            prompts.GRADER, f"Query: {state['query']}\n\nPassages:\n{listing}", Grades,
            ctx={"query": state["query"], "passages": passages},
            fallback=Grades(relevant=list(range(1, len(passages) + 1))))
        keep, how = [i - 1 for i in grades.relevant if 1 <= i <= len(passages)], "llm"
    keep_set = set(keep)
    # Linked passages follow what they are linked to: an amendment of a kept provision
    # changes what that text says, and the provision a kept amendment changes is the
    # context needed to read it.
    kept = [passages[i] for i in keep_set if not passages[i].get("linked")]
    kept_refs = {p["ref"] for p in kept}
    amended_by_kept = {t for p in kept for t in p.get("amends", [])}
    keep_set |= {i for i, p in enumerate(passages) if p.get("linked") and (
        set(p.get("amends", [])) & kept_refs
        or (p["doc_type"] != "amendment" and p["ref"] in amended_by_kept))}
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
        ctx={"query": state["original_query"]},
        fallback=Rewrite(query=state["original_query"] + " AI Act"))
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

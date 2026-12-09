"""Deterministic candidate sources for questions about the indexed regulations."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from aiact.ingest.parse import AI_ACT, REGULATION

if TYPE_CHECKING:
    from aiact.retrieval.store import Passage, Store

_REG = r"(?:Regulation|Reg\.)\s*(?:\(EU\)\s*)?"
_REG_NUMBER = r"\d{4}/\d+\b"
_PATH = r"(?:\s*\([\da-z]+\))*"
_REF = re.compile(
    rf"\b(?:{_REG}(?P<prefix>{_REG_NUMBER})\s*[:,]?\s+)?"
    r"(?:(?:Article|Art\.)\s*(?P<number>\d+[a-z]?)\b"
    r"|Annex\s+(?P<annex>[IVXLCDM]+)\b|Recital\s+(?P<recital>\d+)\b)"
    rf"(?P<path>{_PATH})"
    rf"(?:\s*,?\s*point\s+(?P<point>\d+[a-z]?)\b(?P<subpath>{_PATH}))?"
    rf"(?:\s+(?:of|in|under)\s+(?:the\s+)?{_REG}(?P<suffix>{_REG_NUMBER}))?",
    re.I,
)
_DOCUMENT = re.compile(rf"\b{_REG}({_REG_NUMBER})", re.I)
_SOURCE = {number: source for source, number in REGULATION.items()}


@dataclass(frozen=True)
class Reference:
    source: str
    provision: str = ""


def extract_references(question: str) -> list[Reference]:
    """Resolve named provisions and keep paragraph and point qualifiers for exact lookup."""
    documents = _DOCUMENT.findall(question)
    refs = []
    for m in _REF.finditer(question):
        if m["annex"]:
            provision = f"Annex {m['annex'].upper()}"
        elif m["recital"]:
            provision = f"Recital {m['recital']}"
        else:
            provision = f"Article {m['number'].lower()}"
        path = m["path"]
        if m["point"]:
            path += f"({m['point']}){m['subpath']}"
        path = re.sub(r"\s+", "", path).lower()
        regulation = m["suffix"] or m["prefix"]
        source = _SOURCE.get(regulation) if regulation else AI_ACT
        if source:
            refs.append(Reference(source, provision + path))
    refs.extend(Reference(_SOURCE[doc]) for doc in documents if doc in _SOURCE)
    return list(dict.fromkeys(refs))


def reciprocal_rank_fusion(rankings: Iterable[list[Passage]], *, k: int = 60) -> list[Passage]:
    """Merge signals on their ranks, preserving first-seen order for equal scores."""
    passages = {}
    scores: dict[str, float] = defaultdict(float)
    for ranking in rankings:
        seen = set()
        for rank, passage in enumerate(ranking, start=1):
            if passage.id in seen:
                continue
            seen.add(passage.id)
            passages.setdefault(passage.id, passage)
            scores[passage.id] += 1 / (k + rank)
    return [replace(passages[id_], score=scores[id_])
            for id_ in sorted(scores, key=scores.__getitem__, reverse=True)]


_STOP_WORDS = {
    "about", "also", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "how", "in", "is", "it", "of", "on", "or", "that", "the", "their",
    "this", "to", "under", "was", "what", "when", "where", "which", "who", "will",
    "with", "would", "ai", "system", "systems", "article", "section", "annex", "chapter",
    "regulation",
}


def heading_words(text: str) -> set[str]:
    """Use content words and normalize simple plurals for lexical heading matches."""
    return {word.removesuffix("s") for word in re.findall(r"[a-z]{3,}", text.lower())
            if word not in _STOP_WORDS}


def retrieve_candidates(store: Store, question: str, query: str, k: int) -> list[Passage]:
    """Keep the original question in play even when the planner or retry drifts."""
    queries = list(dict.fromkeys(text.strip() for text in (question, query) if text.strip()))
    rankings = [store.search(text, k=k) for text in queries]
    for ref in dict.fromkeys(ref for text in queries for ref in extract_references(text)):
        rankings.append(store.lookup_reference(ref, question, limit=k))
    rankings.append(store.match_headings(question))
    return reciprocal_rank_fusion(rankings)[:k]

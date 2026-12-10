"""Deterministic evidence completion before the writer (no LLM).

Two gaps the planner's searches leave and code can close:

* Sufficient context: a provision the question names ("Article 4", "Annex III point 5")
  or a tool's legal basis ("Art. 99(6) AI Act", "Art. 113(c)(i) as amended by Omnibus
  Art. 1(40)") must be in what the writer is shown. A missing one is fetched by exact
  reference; when it spans several chunks, the reranker picks the one that fits the
  question.
* Enumerations: a question asking to list or name items gets the whole list paragraph
  its best-ranked passage belongs to (every chunk of Art. 5(1), every point of Annex III),
  in document order, instead of the parts the searches happened to rank.

Added passages go into one extra search result per kind, ranked with offset 1: under
the shared context budget they come after each planner search's best and second passage
(ties go to the planner) and before every third or later passage.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from aiact.evidence import TOOL_LABELS, select_evidence
from aiact.ingest.parse import AI_ACT, OMNIBUS
from aiact.retrieval.query import extract_references
from aiact.retrieval.store import Passage, Store

MAX_REQUIRED = 4  # passages fetched for named provisions and tool bases
MAX_LIST = 6  # chunks of one enumerated list

_ENUMERATION = re.compile(
    r"\b(?:list|enumerate|name (?:at least |all |the |any )?(?:\w+ )?(?:of )?(?:the )?"
    r"(?:\w+ )?(?:practices|elements|obligations|areas|categories|items|systems|cases|uses)"
    r"|which (?:\w+ ){0,3}(?:practices|areas|categories|uses|systems|obligations) (?:are|does|do)"
    r"|what (?:\w+ ){0,2}(?:practices|areas|categories|types|kinds|elements) (?:are|does|do|must)"
    r"|(?:all|every) (?:\w+ ){0,2}(?:prohibited|listed|high-risk) (?:\w+ ){0,2}"
    r"(?:practices|areas|categories|uses|systems))\b", re.I)

_BASIS = re.compile(r"(?P<omnibus>Omnibus\s+)?Art\.\s*(?P<num>\d+[a-z]?)(?P<path>(?:\([0-9a-z]+\))*)")


@dataclass(frozen=True)
class Required:
    source: str
    provision: str
    why: str


def is_enumeration(question: str) -> bool:
    return bool(_ENUMERATION.search(question))


def tool_bases(results: list[dict]) -> list[Required]:
    """Provisions the fine and deadline tools cite for their answers."""
    out = []
    for r in results:
        if r.get("error") or r.get("kind") not in TOOL_LABELS:
            continue
        basis = (r.get("output") or {}).get("legal_basis") or []
        for text in [basis] if isinstance(basis, str) else basis:
            for m in _BASIS.finditer(text):
                source = OMNIBUS if m["omnibus"] else AI_ACT
                out.append(Required(source, f"Article {m['num']}{m['path']}", r["kind"]))
    return out


def annex_section(question: str, annex: str) -> str:
    """'Annex I ... Section A' or 'Section A of Annex I' -> 'A' (sections restart point
    numbering, so the section decides which point is meant)."""
    name = re.escape(annex.split("(")[0])
    m = re.search(rf"\b{name}\b(?:(?!Annex)[^.?;]){{0,80}}?\bSection ([A-Z])\b(?! of Annex)"
                  rf"|\bSection ([A-Z]) of {name}\b", question)
    return (m[1] or m[2]) if m else ""


def required_provisions(question: str, results: list[dict]) -> list[Required]:
    named = [Required(ref.source, ref.provision, "question")
             for ref in extract_references(question) if ref.provision]
    return list(dict.fromkeys(named + tool_bases(results)))


def _shown(results: list[dict]) -> tuple[set[str], list[dict]]:
    """Shown passage IDs, and shown search passages in evidence order."""
    ids, passages = set(), []
    by_id = {r["id"]: r for r in results}
    for rid, _, group in select_evidence(results):
        for pid, *_ in group:
            if pid:
                ids.add(pid)
                if by_id[rid]["kind"] == "search":
                    passages += [p for p in by_id[rid]["output"]["passages"] if p["id"] == pid]
    return ids, passages


def missing_required(store: Store, question: str, results: list[dict],
                     shown: set[str]) -> tuple[list[Passage], list[str]]:
    added, notes, have = [], [], set(shown)
    for req in required_provisions(question, results):
        chunks = store.provision_chunks(req.source, req.provision)
        if req.provision.startswith("Annex") and (section := annex_section(question, req.provision)):
            chunks = [c for c in chunks if c.section == section] or chunks
        if not chunks:
            notes.append(f"{req.why}: {req.provision} not in the corpus")
            continue
        if have & {c.id for c in chunks}:
            continue
        if len(added) >= MAX_REQUIRED:
            notes.append(f"{req.why}: {req.provision} over the limit")
            continue
        best = store.rerank(question, chunks, 1)[0] if len(chunks) > 1 else chunks[0]
        added.append(best)
        have.add(best.id)
        notes.append(f"{req.why}: added {best.citation} for {req.provision}")
    return added, notes


def list_unit(store: Store, passages: list[dict]) -> tuple[str, list[Passage]]:
    """The list paragraph of the best-ranked shown AI Act passage that is part of a
    multi-chunk list: its first paragraph ("Article 5(1)") or, for an annex point, the
    whole annex."""
    for p in passages:
        if p["source"] != AI_ACT or p["doc_type"] not in ("article", "annex"):
            continue
        if p["doc_type"] == "annex":
            unit = p["ref"]
        else:
            paragraphs = [r for r in p.get("references", []) if re.fullmatch(
                re.escape(p["ref"]) + r"\(\d+[a-z]?\)", r)]
            if not paragraphs:
                continue
            unit = paragraphs[0]
        chunks = store.provision_chunks(AI_ACT, unit)
        if len(chunks) > 1:
            return unit, chunks
    return "", []


def complete(store: Store, question: str, results: list[dict], next_id: int,
             round_: int) -> tuple[list[dict], dict]:
    """Extra search results for what the writer would otherwise miss, and a trace detail."""
    shown, passages = _shown(results)
    extra, detail = [], {}
    added, notes = missing_required(store, question, results, shown)
    if notes:
        detail["required"] = notes
    shown |= {p.id for p in added}
    if is_enumeration(question):
        unit, chunks = list_unit(store, passages)
        listed = [c for c in chunks if c.id not in shown][:MAX_LIST] if unit else []
        detail["enumeration"] = {"unit": unit, "added": [c.id for c in listed]}
        if listed:
            extra.append(_result(next_id, round_, f"complete list: {unit}", listed))
    if added:
        extra.append(_result(next_id + len(extra), round_, "required provisions", added))
    return extra, detail


def _result(id_: int, round_: int, query: str, passages: list[Passage]) -> dict:
    return {"id": id_, "round": round_, "kind": "search", "query": query,
            "tool": "complete_evidence", "key": f"complete:{query}", "rank_offset": 1,
            "args": {}, "output": {"passages": [dict(p.to_dict(), relevant=True)
                                                for p in passages],
                                   "query": query}}

"""Deterministic evidence completion before the writer (no LLM).

Two gaps the planner's searches leave and code can close:

* Sufficient context: a provision the question names ("Article 4", "Annex III point 5")
  or a tool's legal basis ("Art. 99(6) AI Act", "Art. 113(c)(i) as amended by Omnibus
  Art. 1(40)") must be in what the writer is shown. A missing one is fetched by exact
  reference; when it spans several chunks, the reranker picks the one that fits the
  question.
* Enumerations: a question asking to list or name items gets the whole list paragraph
  its best-ranked passage belongs to (every chunk of Art. 5(1), every point of Annex III
  or of one annex section), in document order, instead of the parts the searches
  happened to rank.

Like retrieved passages, completed AI Act provisions bring the Omnibus points that
amend them (Art. 4 without Omnibus Art. 1(5) would state the replaced obligation).

Added passages go into one extra search result per kind, ranked with offset 1: under
the shared context budget they come after each planner search's best and second passage
(ties go to the planner) and before every third or later passage.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from aiact.config import get_settings
from aiact.evidence import TOOL_LABELS, select_evidence
from aiact.ingest.parse import AI_ACT, OMNIBUS
from aiact.retrieval.query import extract_references
from aiact.retrieval.store import Passage, Store

MAX_REQUIRED = 4  # passages fetched for named provisions and tool bases
MAX_LIST = 6  # chunks of one enumerated list (its own allowance in the evidence caps)

_MOD = r"(?:[\w-]+ )"  # one modifier word, hyphenated ones included ("high-risk")
_ITEMS = r"(?:practices|elements|obligations|areas|categories|items|systems|cases|uses|requirements)"
_ENUMERATION = re.compile(
    rf"(?:^|[.?!;:,]\s*|\b(?:please|kindly|can you|could you|would you|will you|to|and)\s+)"
    rf"(?:list|enumerate)\b(?! (?:in|of|on|under)\b)"
    rf"|\b(?:list|enumerate) (?:all|every|each|the|which)\b"
    rf"|\bname (?:at least |all |the |any )?{_MOD}?(?:of )?(?:the )?{_MOD}?{_ITEMS}"
    rf"|\bwhich {_MOD}{{0,3}}{_ITEMS} (?:are|does|do)\b"
    rf"|\bwhat {_MOD}{{0,2}}(?:practices|areas|categories|types|kinds|elements|requirements) (?:are|does|do|must)\b"
    rf"|\b(?:all|every) {_MOD}{{0,2}}(?:prohibited|listed|high-risk) {_MOD}{{0,2}}{_ITEMS}\b",
    re.I)

_BASIS = re.compile(r"(?P<omnibus>Omnibus\s+)?Art\.\s*(?P<num>\d+[a-z]?)(?P<path>(?:\([0-9a-z]+\))*)")


@dataclass(frozen=True)
class Required:
    source: str
    provision: str
    why: str


def is_enumeration(question: str) -> bool:
    return bool(_ENUMERATION.search(question.strip()))


def _bases(output: dict) -> list[str]:
    """legal_basis as a string, a list, or per tier (the fine-tier overview)."""
    out = []
    for item in [output, *(output.get("tiers") or [])]:
        basis = item.get("legal_basis") or []
        out += [basis] if isinstance(basis, str) else list(basis)
    return out


def tool_bases(results: list[dict]) -> list[Required]:
    """Provisions the fine and deadline tools cite for their answers."""
    out = []
    for r in results:
        if r.get("error") or r.get("kind") not in TOOL_LABELS:
            continue
        for text in _bases(r.get("output") or {}):
            for m in _BASIS.finditer(text):
                source = OMNIBUS if m["omnibus"] else AI_ACT
                out.append(Required(source, f"Article {m['num']}{m['path']}", r["kind"]))
    return out


def annex_section(question: str, annex: str) -> str:
    """'Annex I ... Section A' or 'Section A of Annex I' -> 'A' (sections restart point
    numbering, so the section decides which point is meant)."""
    name = re.escape(annex.split("(")[0])
    m = re.search(rf"\b{name}\b(?:(?!annex)[^.?;]){{0,80}}?\bsection ([a-z])\b(?! of annex)"
                  rf"|\bsection ([a-z]) of {name}\b", question, re.I)
    return (m[1] or m[2]).upper() if m else ""


def required_provisions(question: str, results: list[dict]) -> list[Required]:
    named = [Required(ref.source, ref.provision, "question")
             for ref in extract_references(question) if ref.provision]
    return list(dict.fromkeys(named + tool_bases(results)))


def _shown(results: list[dict]) -> tuple[set[str], list[dict]]:
    """Shown passage IDs, and shown search passages by evidence priority (latest round,
    then rank, then result), not display order."""
    ids, ranked = set(), []
    by_id = {r["id"]: r for r in results}
    for rid, rank, group in select_evidence(results):
        r = by_id[rid]
        for pid, *_ in group:
            if pid:
                ids.add(pid)
                if r["kind"] == "search":
                    ranked += [((-r.get("round", 0), rank + r.get("rank_offset", 0), rid), p)
                               for p in r["output"]["passages"] if p["id"] == pid]
    return ids, [p for _, p in sorted(ranked, key=lambda x: x[0])]


def _pick(store: Store, question: str, chunks: list[Passage]) -> Passage:
    """The chunk that fits the question; document order when the reranker is off."""
    if len(chunks) == 1 or not get_settings().use_reranker:
        return chunks[0]
    return store.rerank(question, [Passage(**c.to_dict()) for c in chunks], 1)[0]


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
        best = _pick(store, question, chunks)
        added.append(best)
        have.add(best.id)
        notes.append(f"{req.why}: added {best.citation} for {req.provision}")
    return added, notes


def _paragraph_order(ref: str) -> tuple[int, str]:
    """'Article 2(5)' before 'Article 2(10)': the stored references sort as text."""
    m = re.search(r"\((\d+)([a-z]?)\)$", ref)
    return (int(m[1]), m[2]) if m else (0, "")


def list_unit(store: Store, passages: list[dict]) -> tuple[str, list[Passage]]:
    """The list unit of the first AI Act passage (by priority) that is part of a
    multi-chunk list: the first of its paragraphs, in numeric order, that spans several
    chunks ("Article 5(1)"), or, for an annex point, the annex section it is in (the whole
    annex when it has no sections)."""
    for p in passages:
        if p["source"] != AI_ACT or p["doc_type"] not in ("article", "annex"):
            continue
        if p["doc_type"] == "annex":
            unit = p["ref"] + (f" Section {p['section']}" if p.get("section") else "")
            chunks = [c for c in store.provision_chunks(AI_ACT, p["ref"])
                      if c.section == p.get("section", "")]
            if len(chunks) > 1:
                return unit, chunks
            continue
        paragraphs = sorted((r for r in p.get("references", []) if re.fullmatch(
            re.escape(p["ref"]) + r"\(\d+[a-z]?\)", r)), key=_paragraph_order)
        for unit in paragraphs:
            chunks = store.provision_chunks(AI_ACT, unit)
            if len(chunks) > 1:
                return unit, chunks
    return "", []


def linked_amendments(store: Store, passages: list[Passage], have: set[str]) -> list[Passage]:
    """Omnibus points amending the completed AI Act provisions, marked linked so the
    evidence caps treat them like retrieval's amendment links."""
    refs = list(dict.fromkeys(p.ref for p in passages if p.source == AI_ACT))
    found = [a for a in store.amendments_for(refs) if a.id not in have]
    order = {ref: i for i, ref in enumerate(refs)}
    found.sort(key=lambda a: (min((order[t] for t in a.amends if t in order), default=len(order)), a.id))
    # all of them: the evidence selector applies MAX_LINKED_PER_SEARCH by whole groups,
    # so a lead-in ending in ':' keeps its continuation
    return found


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
        # the searches' passages first; fetched provisions only as a fallback seed
        seeds = passages + [p.to_dict() for p in added]
        unit, chunks = list_unit(store, seeds)
        listed = [c for c in chunks if c.id not in shown][:MAX_LIST] if unit else []
        detail["enumeration"] = {"unit": unit, "added": [c.id for c in listed]}
        if listed:
            shown |= {c.id for c in listed}
            links = linked_amendments(store, listed, shown)
            shown |= {a.id for a in links}
            extra.append(_result(next_id, round_, f"complete list: {unit}", listed, links,
                                 cap=MAX_LIST))
    if added:
        links = linked_amendments(store, added, shown)
        if links:
            detail["linked"] = [a.citation for a in links]
        extra.append(_result(next_id + len(extra), round_, "required provisions", added, links,
                             cap=MAX_REQUIRED))
    return extra, detail


def _result(id_: int, round_: int, query: str, passages: list[Passage], links: list[Passage],
            cap: int) -> dict:
    shown = [dict(p.to_dict(), relevant=True) for p in passages]
    shown += [dict(a.to_dict(), relevant=True, linked=True) for a in links]
    return {"id": id_, "round": round_, "kind": "search", "query": query,
            "tool": "complete_evidence", "key": f"complete:{query}", "rank_offset": 1,
            "passage_cap": cap, "args": {}, "output": {"passages": shown, "query": query}}

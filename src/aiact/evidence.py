"""Evidence blocks and citation checks shared by the graph, evaluator and Test bench."""

import json
import re

from aiact.config import Settings, get_settings

MAX_LINKED_PER_SEARCH = 4  # linked amendments / base articles
# The longest bundled chunk is 1,501 characters. A shorter cut once dropped Art. 99(6a).
EVIDENCE_CHARS = 1600
TOOL_LABELS = {"fine": "fine_calculator", "deadline": "deadline_calculator"}
CITATION_RE = re.compile(r"\[([^\[\]\n]{3,})\]")


CAVEAT = re.compile(r"\n\s*>\s*(?:⚠️|ℹ️).*", re.S)


def answer_body(answer: str) -> str:
    """The answer without the verifier's appended caveat."""
    return CAVEAT.sub("", answer)


def extract_citations(answer: str) -> list[str]:
    """'[A; B]' and '[A, B]' are two citations. A comma can also sit inside a label
    ('Art. 1(40) → Article 113'), so only split where the next part starts a new label."""
    out: list[str] = []
    for group in CITATION_RE.findall(answer):
        parts = re.split(r"\s*[;,]\s*(?=AI Act|Omnibus|fine_calculator|deadline_calculator)",
                         group)
        out += [p.strip() for p in parts if p.strip()]
    return list(dict.fromkeys(out))


# Numbered points, one- or two-letter points, and Roman numerals through xx.
_POINT = r"(?:\d+[a-z]?|[a-z]{1,2}|x?(?:i{1,3}|iv|vi{0,3}|ix))"
_REFINEMENT = re.compile(rf"^\(({_POINT})\)(?:\({_POINT}\))*"
                         r"(?:,? (?:first|second|third) subparagraph)?$")


def citation_valid(cited: str, labels: set[str] | dict[str, str]) -> bool:
    """Exact label or a refinement. With evidence texts, the first added paragraph
    or point must start a line in the cited label's text."""
    if cited in labels:
        return True
    for lab in labels:
        if cited.startswith(lab + "(") and (m := _REFINEMENT.match(cited[len(lab):])):
            if not isinstance(labels, dict):
                return True
            point = m[1]
            marker = rf"\({point}\)"
            if point[0].isdigit():
                marker = rf"(?:{point}\.|{marker})"
            if re.search(rf"^[ \t]*[‘']?{marker}\s", labels[lab], re.MULTILINE):
                return True
    return False


def passage_groups(passages: list[dict], floor: float = float("-inf")) -> list[list[dict]]:
    """Treat a list lead-in and its available continuation as one selection unit."""
    by_id = {p["id"]: p for p in passages}
    pairs = {}
    for p in passages:
        prefix, _, part = p["id"].rpartition(":")
        following = by_id.get(f"{prefix}:{int(part) + 1}") if part.isdecimal() else None
        if p["text"].rstrip().endswith(":") and following is not None:
            score = following.get("rerank_score")
            if score is None or score >= floor:
                pairs[p["id"]] = pairs[following["id"]] = [p, following]
    seen, groups = set(), []
    for p in passages:
        group = pairs.get(p["id"], [p])
        if any(item["id"] in seen for item in group):
            continue
        groups.append(group)
        seen.update(item["id"] for item in group)
    return groups


def _search_passages(passages: list[dict], ranked_cap: int | None = None):
    """ranked_cap: ranked passages per search (rerank_k; a completion result brings its own)."""
    for linked, cap in [(False, ranked_cap or get_settings().rerank_k),
                        (True, MAX_LINKED_PER_SEARCH)]:
        selected = 0
        for group in passage_groups([p for p in passages if bool(p.get("linked")) == linked]):
            if selected + len(group) > cap:
                continue
            selected += len(group)
            blocks = []
            for p in group:
                title = f" ({p['title']})" if p.get("title") and p["doc_type"] != "amendment" else ""
                weak = " (low relevance)" if p.get("weak") else ""
                text = p["text"][:EVIDENCE_CHARS]
                blocks.append((p["id"], p["citation"], text, f"[{p['citation']}]{title}{weak}\n{text}"))
            yield blocks


def evidence_budget_chars(grounded: bool | None = None, *, settings: Settings | None = None) -> int:
    """Maximum evidence characters fitting in context after reserving prompt overhead and 2x output."""
    s = settings or get_settings()
    if s.evidence_budget_by_mode:
        claims = s.quote_claims if grounded is None else grounded
        output = max(s.max_tokens_claims if claims else s.max_tokens_text,
                     s.max_tokens_structured)
    else:
        output = max(s.max_tokens_claims, s.max_tokens_text, s.max_tokens_structured)
    # Reserve both generation and a previous draft/quotes for verifier/repair, plus
    # 1,536 tokens for instructions, question and schema. Conservative legal-text
    # estimate: 3 chars/token. Ollama's measured prompt count is monitored separately.
    return max(0, s.llm_num_ctx - 2 * output - 1536) * 3


def _amendment_dependencies(results: list[dict]) -> dict[str, set[str]]:
    """Map base chunk ids to all retrieved amendments, even across searches and rounds.
    Index before the per-search caps so a clipped link cannot expose stale text."""
    passages = [p for r in results if not r.get("error")
                for p in (r.get("output") or {}).get("passages", [])]
    amendments = {}
    for p in passages:
        if p["doc_type"] == "amendment":
            for ref in p.get("amends", []):
                amendments.setdefault(ref, set()).add(p["id"])
    return {p["id"]: amendments[p["ref"]] for p in passages
            if p.get("source") == "ai_act" and p.get("ref") in amendments}


def select_evidence(results: list[dict], grounded: bool | None = None, *,
                    pair_amendments: bool = True,
                    settings: Settings | None = None) -> list[tuple[int, int, list]]:
    """Bound evidence across all rounds; prefer recent rounds, tools, then top ranks.
    Whole groups only, each passage once, within the context budget. Returns the chosen
    (result id, rank, blocks) in stable subtask order; a block is
    (passage id or None, label or None, text, rendered block)."""
    rerank_k = (settings or get_settings()).rerank_k
    candidates = []
    for r in results:
        out = r.get("output") or {}
        if r.get("error"):
            groups = [[(None, None, "", f"(subtask '{r['query']}' failed: {r['error']})")]]
        elif r["kind"] in TOOL_LABELS:
            label = TOOL_LABELS[r["kind"]]
            text = out.get("explanation", json.dumps(out))
            groups = [[(None, label, text, f"[{label}] {text}")]]
        else:
            groups = _search_passages(out.get("passages", []), r.get("passage_cap") or rerank_k)
        for rank, group in enumerate(groups):
            # completion results (rank_offset 1) tie with each search's second passage;
            # the lower result id (the planner's search) wins the tie
            priority = (-r.get("round", 0), r["kind"] not in TOOL_LABELS,
                        rank + r.get("rank_offset", 0), r["id"])
            candidates.append((priority, r["id"], rank, group))
    budget = (evidence_budget_chars() if grounded is None and settings is None
              else evidence_budget_chars(grounded, settings=settings))
    remaining, seen, chosen = budget, set(), []
    dependencies = _amendment_dependencies(results) if pair_amendments else {}
    amendment_ids = {pid for ids in dependencies.values() for pid in ids}
    candidates.sort()
    by_id = {}
    for candidate in candidates:
        for pid, *_ in candidate[3]:
            # Keep the lead-in and continuation at the same display rank even
            # when a higher-ranked search returned one of them on its own.
            if pid in amendment_ids and (pid not in by_id or len(candidate[3]) > len(by_id[pid][3])):
                by_id[pid] = candidate

    def take(candidate):
        nonlocal remaining
        _, rid, rank, group = candidate
        # A standalone hit must also fit the whole pair, even before its base.
        if len(group) == 1:
            _, rid, rank, group = by_id.get(group[0][0], candidate)
        if any(pid in seen for pid, *_ in group if pid is not None):
            return
        cost = sum(len(block) + 2 for _, _, _, block in group)
        if cost > remaining:
            return
        remaining -= cost
        seen.update(pid for pid, *_ in group if pid is not None)
        chosen.append((rid, rank, group))

    for candidate in candidates:
        required = {dep for pid, *_ in candidate[3] for dep in dependencies.get(pid, ())}
        # Spend the base's priority on the operative text first. Keep original
        # result ids and ranks for display, deduplication and evidence completion.
        for dep in sorted(required - seen):
            if dep in by_id:
                take(by_id[dep])
        if required <= seen:
            take(candidate)
    return sorted(chosen)


def shown_passage_ids(results: list[dict], grounded: bool | None = None) -> set[str]:
    """IDs of the passages the writer is shown for these results."""
    return {pid for _, _, group in select_evidence(results, grounded=grounded)
            for pid, *_ in group if pid}


def build_evidence(results: list[dict], grounded: bool | None = None, *,
                   pair_amendments: bool = True,
                   settings: Settings | None = None) -> tuple[str, dict[str, str]]:
    """The evidence text and its labels. Labels contain exactly the text shown, never
    discarded passages (see select_evidence)."""
    blocks, labels = [], {}
    for _, _, group in select_evidence(results, grounded=grounded, pair_amendments=pair_amendments,
                                      settings=settings):
        for _, label, text, block in group:
            blocks.append(block)
            if label is not None:
                labels[label] = labels.get(label, "") + "\n" + text
    return "\n\n".join(blocks), labels

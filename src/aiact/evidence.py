"""Evidence blocks and citation checks shared by the graph, evaluator and Test bench."""

import json
import re

MAX_PASSAGES_PER_SEARCH = 4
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


_REFINEMENT = re.compile(r"^\((\d+[a-z]?)\)(?:\([a-z0-9]+\))*(?:,? (?:first|second|third) "
                         r"subparagraph)?$")


def citation_valid(cited: str, labels: set[str] | dict[str, str]) -> bool:
    """Exact label, or a paragraph refinement of one ('AI Act Article 26(2)'). When the
    evidence texts are given (label -> text), the paragraph must exist in that text."""
    if cited in labels:
        return True
    for lab in labels:
        if cited.startswith(lab + "(") and (m := _REFINEMENT.match(cited[len(lab):])):
            if not isinstance(labels, dict):
                return True
            if re.search(rf"(?:^|\n)[ \t]*[‘']?{re.escape(m[1])}\.\s", labels[lab]):
                return True
    return False


def _search_passages(passages: list[dict], seen: set):
    base = [p for p in passages if not p.get("linked")][:MAX_PASSAGES_PER_SEARCH]
    linked = [p for p in passages if p.get("linked")][:MAX_LINKED_PER_SEARCH]
    for p in base + linked:
        if p["id"] in seen:
            continue
        seen.add(p["id"])
        title = f" ({p['title']})" if p.get("title") and p["doc_type"] != "amendment" else ""
        weak = " (low relevance)" if p.get("weak") else ""
        text = p["text"][:EVIDENCE_CHARS]
        yield p["citation"], text, f"[{p['citation']}]{title}{weak}\n{text}"


def build_evidence(results: list[dict]) -> tuple[str, dict[str, str]]:
    """Render subtask results as labelled evidence blocks. Returns the text and the valid
    labels, each mapped to the evidence text shown under it."""
    blocks, labels, seen = [], {}, set()
    for r in sorted(results, key=lambda r: r["id"]):
        if r.get("error"):
            blocks.append(f"(subtask '{r['query']}' failed: {r['error']})")
            continue
        out = r.get("output", {})
        if r["kind"] in TOOL_LABELS:
            label = TOOL_LABELS[r["kind"]]
            text = out.get("explanation", json.dumps(out))
            labels[label] = labels.get(label, "") + "\n" + text
            blocks.append(f"[{label}] {text}")
            continue
        for label, text, block in _search_passages(out.get("passages", []), seen):
            labels[label] = labels.get(label, "") + "\n" + text
            blocks.append(block)
    return "\n\n".join(blocks), labels

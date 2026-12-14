"""Evidence blocks and citation checks shared by the graph, evaluator and Test bench."""

import json
import re

from aiact.config import Settings, get_settings
from aiact.ingest.parse import FragmentMarkers, marked_fragments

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


# Numbered points (including decimals like 4.2), one- or two-letter points, and Roman numerals through xx.
_POINT = r"(?:\d+(?:\.\d+)*[a-z]?|[a-z]{1,2}|x?(?:i{1,3}|iv|vi{0,3}|ix))"
_LEAD_PARA = re.compile(r"^,?\s+(?=(?:paragraphs?|para\.)\s+\d)", re.I)
_PART_PARA = re.compile(r"^(?:paragraphs?|para\.)\s+(?=\d)", re.I)
_BARE_NUM_RANGE = re.compile(r"^(\d+(?:\.\d+)*[a-z]?)\s*[-–]\s*(\d+(?:\.\d+)*[a-z]?)$")
_BARE_NUM = re.compile(r"^(\d+(?:\.\d+)*[a-z]?)(?=\(|$)")
_BARE_RANGE_NUM = re.compile(r"(?<=[-–])\s*(\d+(?:\.\d+)*[a-z]?)(?=\()")
_SUBPARA_ORD = {"first": 1, "second": 2, "third": 3}
_QUALIFIER = re.compile(r",?\s+(?:(first|second|third) subparagraph|(last sentence))$")
_LIST = re.compile(r"\s*,\s*(?:and\s+)?|\s+(?:and|&)\s+")
_MEMBER = re.compile(rf"((?:\({_POINT}\))+)(?:\s*[-–]\s*((?:\({_POINT}\))+))?")
_LABEL_PARENT = re.compile(rf"((?:\({_POINT}\))+)$")
_ROMAN = (
    "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x",
    "xi", "xii", "xiii", "xiv", "xv", "xvi", "xvii", "xviii", "xix", "xx",
)
_ROMAN_INDEX = {num: idx for idx, num in enumerate(_ROMAN)}


def _token_kinds(token: str) -> set[str]:
    if token[0].isdigit():
        return {"num"}
    if token in _ROMAN_INDEX:
        return {"roman", "letter"} if len(token) == 1 else {"roman"}
    return {"letter"}


def _path_kinds(path: tuple[str, ...]) -> list[set[str]]:
    kinds: list[set[str]] = []
    for token in path:
        if token[0].isdigit():
            kinds.append({"num"})
        elif kinds and "letter" in kinds[-1] and token in _ROMAN_INDEX:
            kinds.append({"roman"})
        elif token in _ROMAN_INDEX:
            kinds.append({"roman", "letter"} if len(token) == 1 else {"roman"})
        else:
            kinds.append({"letter"})
    return kinds


def _extract_qualifier(suffix: str) -> tuple[str, tuple[str, int] | None]:
    match = _QUALIFIER.search(suffix)
    if not match:
        return suffix, None
    qualifier = ("subparagraph", _SUBPARA_ORD[match[1]]) if match[1] else ("sentence", 1)
    return suffix[:match.start()], qualifier


def _valid_child(parent: tuple[str, ...], path: tuple[str, ...]) -> bool:
    """Require paths appended to a label-embedded parent to be relative children."""
    if not parent:
        return True
    first = path[0]
    if first[0].isdigit():
        return False
    parent_kind = _path_kinds(parent)[-1]
    first_kind = _token_kinds(first)
    if "num" in parent_kind:
        return "letter" in first_kind
    if "letter" in parent_kind:
        return "roman" in first_kind
    return False


def _members(suffix: str, parent: tuple[str, ...] = ()) -> list[tuple[str, ...]]:
    """Expand sibling shorthand, e.g. 'paragraph 1(a)-(c), (e)' under the same 1."""
    suffix, lead_para = _LEAD_PARA.subn("", suffix, count=1)
    paths: list[tuple[str, ...]] = []
    for part in _LIST.split(suffix):
        part, had_para = _PART_PARA.subn("", part, count=1) if (lead_para or paths) else (part, 0)
        if had_para or paths:
            if m := _BARE_NUM_RANGE.fullmatch(part):
                part = f"({m[1]})-({m[2]})"
            else:
                part = _BARE_NUM.sub(r"(\1)", part, count=1)
                part = _BARE_RANGE_NUM.sub(r"(\1)", part, count=1)
        match = _MEMBER.fullmatch(part)
        if not match:
            return []
        path = tuple(match[1][1:-1].split(")("))
        if paths:
            target = _token_kinds(path[0])
            if len(path) > 1:
                target = target - {"roman"}
            ancestors = _path_kinds(parent + paths[-1])[len(parent):]
            idx = next((i for i in range(len(ancestors) - 1, -1, -1)
                        if target & ancestors[i]), None)
            if idx is None:
                return []
            path = paths[-1][:idx] + path
        if not _valid_child(parent, path):
            return []
        paths.append(path)
        if match[2] is None:
            continue
        end_raw = tuple(match[2][1:-1].split(")("))
        end_prefix, end = end_raw[:-1], end_raw[-1]
        full_prefix = parent + path[:-1]
        if end_prefix and (
            len(end_prefix) > len(full_prefix) or full_prefix[-len(end_prefix):] != end_prefix
        ):
            return []
        start = path[-1]
        full_kinds = _path_kinds(parent + path)
        under_letter = len(full_kinds) >= 2 and "letter" in full_kinds[-2]
        if start.isdecimal() and end.isdecimal() and max(len(start), len(end)) <= 4:
            if int(start) >= int(end):
                return []
            paths.extend((*path[:-1], str(i)) for i in range(int(start) + 1, int(end) + 1))
        elif "." in start and "." in end:
            sp, sn = start.rsplit(".", 1)
            ep, en = end.rsplit(".", 1)
            if not (sp == ep and sn.isdecimal() and en.isdecimal()
                    and max(len(sn), len(en)) <= 4 and int(sn) < int(en)):
                return []
            paths.extend((*path[:-1], f"{sp}.{i}") for i in range(int(sn) + 1, int(en) + 1))
        elif (start in _ROMAN_INDEX and end in _ROMAN_INDEX
              and (len(start) > 1 or len(end) > 1 or under_letter)):
            if _ROMAN_INDEX[start] >= _ROMAN_INDEX[end]:
                return []
            paths.extend(
                (*path[:-1], _ROMAN[i])
                for i in range(_ROMAN_INDEX[start] + 1, _ROMAN_INDEX[end] + 1)
            )
        elif (not under_letter and start[:-1] == end[:-1] and "a" <= start[-1] < end[-1] <= "z"
              and ((start[:-1].isdecimal() and len(start[:-1]) <= 4)
                   or (not (start in _ROMAN_INDEX and len(start) > 1)
                       and not (end in _ROMAN_INDEX and len(end) > 1)))):
            prefix = start[:-1]
            paths.extend(
                (*path[:-1], f"{prefix}{chr(i)}")
                for i in range(ord(start[-1]) + 1, ord(end[-1]) + 1)
            )
        else:
            return []
    return paths


def _compatible_root(parent: tuple[str, ...], root: str) -> bool:
    if _valid_child(parent, (root,)):
        return True
    return parent[-1][0].isdigit() and root.startswith(f"{parent[-1]}.")


def _fragment_prefix(
    parent: tuple[str, ...], markers: set[tuple[str, ...]]
) -> tuple[str, ...] | None:
    """Longest embedded-parent suffix present in this scope, () if omitted, or None if conflicting."""
    if not parent:
        return ()
    for i in range(len(parent)):
        if parent[i:] in markers:
            return parent[i:]
    if any(not _compatible_root(parent, p[0]) for p in markers):
        return None
    return ()


def _qualifier_valid(qualifier: tuple[str, int], target: tuple[str, ...],
                     fragment: FragmentMarkers) -> bool:
    kind, required = qualifier
    if kind == "sentence":
        return target in fragment.closed_paths
    return fragment.subparagraphs.get(target, 0) >= required


def citation_label(cited: str, labels: set[str] | dict[str, str]) -> str | None:
    """Resolve the longest matching label. Old label-only runs allow syntax checks only."""
    if cited in labels:
        return cited
    for lab in sorted(labels, key=len, reverse=True):
        if not cited.startswith(lab) or lab in TOOL_LABELS.values():
            continue
        body, qualifier = _extract_qualifier(cited[len(lab):])
        parent_match = _LABEL_PARENT.search(lab)
        parent = tuple(parent_match[1][1:-1].split(")(")) if parent_match else ()
        if not body:
            if qualifier is None:
                continue
            if not isinstance(labels, dict):
                return lab
            for fragment in marked_fragments(labels[lab]):
                target = _fragment_prefix(parent, fragment.paths)
                if target is not None and _qualifier_valid(qualifier, target, fragment):
                    return lab
            continue
        paths = _members(body, parent)
        if not paths or (qualifier is not None and len(paths) != 1):
            continue
        if not isinstance(labels, dict):
            return lab
        for fragment in marked_fragments(labels[lab]):
            prefix = _fragment_prefix(parent, fragment.paths)
            if prefix is None:
                continue
            resolved = [prefix + path for path in paths]
            if all(p in fragment.paths for p in resolved) and (
                qualifier is None or _qualifier_valid(qualifier, resolved[0], fragment)
            ):
                return lab
    return None


def citation_valid(cited: str, labels: set[str] | dict[str, str]) -> bool:
    return citation_label(cited, labels) is not None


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
                    tools_first: bool = True,
                    settings: Settings | None = None) -> list[tuple[int, int, list]]:
    """Bound evidence across all rounds; prefer tools, recent rounds, then top ranks.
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
            # Keep successful calculations visible when a replan adds more searches.
            # Older runs prioritised the latest round even over tool results.
            tool = r["kind"] in TOOL_LABELS
            priority = (not (tools_first and tool and not r.get("error")),
                        -r.get("round", 0), not tool,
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
                   tools_first: bool = True,
                   settings: Settings | None = None) -> tuple[str, dict[str, str]]:
    """The evidence text and its labels. Labels contain exactly the text shown, never
    discarded passages (see select_evidence)."""
    blocks, parts = [], {}
    for _, _, group in select_evidence(results, grounded=grounded, pair_amendments=pair_amendments,
                                      tools_first=tools_first, settings=settings):
        for pid, label, text, block in group:
            blocks.append(block)
            if label is not None:
                part = (pid or "").rpartition(":")[2]
                parts.setdefault(label, []).append((int(part) if part.isdecimal() else 0, text))
    # Retrieval order can put a list continuation after the next paragraph. Rejoin
    # only consecutive source chunks for checking, leaving the writer's order intact.
    labels = {}
    for label, chunks in parts.items():
        labels[label] = ""
        previous = None
        for part, text in sorted(chunks, key=lambda pair: pair[0]):
            if previous is None:
                sep = "\f" if part > 0 else "\n"
            elif part > previous + 1:
                sep = "\f"
            elif part == previous + 1:
                sep = "\v"
            else:
                sep = "\n"
            labels[label] += sep + text.strip("\r\n")
            previous = part
    return "\n\n".join(blocks), labels

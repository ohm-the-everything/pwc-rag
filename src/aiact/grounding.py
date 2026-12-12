"""Deterministic checks for legal figures, sourced quotes and conditions on claims."""

from __future__ import annotations

import json
import re
from datetime import date

from aiact.evidence import citation_valid

_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
_SCALE = {"billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6,
          "thousand": 1e3, "k": 1e3}

# one number: '35 000 000', '35,000,000', '1.500.000', '2.8', '2,8', '40'
_NUM = r"\d{1,3}(?:[ ,.]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
_AMOUNT = re.compile(
    rf"(?<![\w.,])(?:(?P<prefix>€|euros?|eur)\s*)?(?P<number>{_NUM})"
    r"(?:\s*(?P<scale>billion|bn|million|mn|thousand|m|b|k)\b)?"
    r"(?:\s*(?P<suffix>euros?\b|eur\b|€))?(?!\w|[.,]\d)", re.I)
_PCT = re.compile(rf"(?<![\w.,])({_NUM})\s?(?:%|per ?cent\b)")
_MONTHS.update({name[:3]: number for name, number in _MONTHS.items()})
_DATE_DOTTED = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b")
_DATE_DMY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)? (" + "|".join(_MONTHS) + r"),? (\d{4})\b")
_DATE_MDY = re.compile(r"\b(" + "|".join(_MONTHS) + r") (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})\b")
_DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")

# Keep intra-word underscores (e.g. [fine_calculator]) and standalone list markers.
_MARKUP = re.compile(r"`+|(?<!\w)_+|_+(?!\w)|\*+(?=\S)|(?<=\S)\*+")


def match_text(text: str) -> str:
    """Ignore Markdown emphasis, code delimiters and whitespace when matching claims."""
    return " ".join(_MARKUP.sub("", text or "").split())


def _norm(text: str) -> str:
    return match_text(text).lower()


def _number(s: str) -> float:
    s = s.replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:[,.]\d{3})+", s):  # thousands separators only
        return float(re.sub(r"[,.]", "", s))
    m = re.fullmatch(r"(\d{1,3}(?:[,.]\d{3})+)([.,])(\d+)", s)
    if m:  # '1,500,000.50' / '1.500.000,50'
        return float(re.sub(r"[,.]", "", m[1]) + "." + m[3])
    return float(s.replace(",", "."))


def numeric_amounts(text: str):
    """Yield whole numeric tokens (including unmarked numbers) and their scaled values."""
    # Keep offsets into the original text for planner checks against surrounding words.
    for match in _AMOUNT.finditer(text.replace("\xa0", " ").replace("\u202f", " ")):
        yield match, round(_number(match["number"]) * _SCALE.get((match["scale"] or "").lower(), 1), 2)


def money_in(text: str) -> set[float]:
    """Only currency-marked amounts or explicit monetary scales count in figure checks."""
    return {value for m, value in numeric_amounts(_norm(text))
            if m["prefix"] or m["suffix"] or m["scale"] in {"million", "billion", "mn", "bn"}}


def mentions_amount(text: str, eur: float) -> bool:
    """'60,000,000', '60 000 000', '60 million', '€60m', '60.0 million' all count;
    '160 million' does not."""
    text = match_text(text)
    return any(value == round(eur, 2) and not text[m.end():].lstrip().startswith("%")
               for m, value in numeric_amounts(text))


def mentions_date(text: str, iso: str) -> bool:
    return iso in dates_in(text)


def percents_in(text: str) -> set[float]:
    return {round(_number(m[1]), 4) for m in _PCT.finditer(_norm(text))}


def dates_in(text: str) -> set[str]:
    t, out = _norm(text), set()
    for d, mon, y in _DATE_DMY.findall(t):
        out.add(_iso(int(y), _MONTHS[mon], int(d)))
    for mon, d, y in _DATE_MDY.findall(t):
        out.add(_iso(int(y), _MONTHS[mon], int(d)))
    for y, mon, d in _DATE_ISO.findall(t):
        out.add(_iso(int(y), int(mon), int(d)))
    for d, mon, y in _DATE_DOTTED.findall(t):
        out.add(_iso(int(y), int(mon), int(d)))
    out.discard("")
    return out


def _iso(y: int, m: int, d: int) -> str:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return ""


def _numbers_in_json(obj) -> set[float]:
    """Money-like numbers in tool outputs (max_fine_eur, fixed_cap_eur, ...)."""
    out: set[float] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool) and k.endswith("_eur"):
                out.add(round(float(v), 2))
            else:
                out |= _numbers_in_json(v)
    elif isinstance(obj, list):
        for v in obj:
            out |= _numbers_in_json(v)
    return out


def _close(x: float, allowed: set[float]) -> bool:
    """Equal within 0.5%: '€2.33m' for EUR 2,333,333 is the same figure, rounded."""
    return any(abs(x - a) <= 0.005 * max(abs(a), 1e-9) for a in allowed)


def _label(kind: str, x) -> str:
    if kind == "money":
        return f"EUR {x:,.0f}" if float(x).is_integer() else f"EUR {x:,.2f}"
    return f"{x:g}%" if kind == "pct" else x


def figures_in(text: str) -> set[tuple[str, object]]:
    """Every amount, percentage and date in the text, as (kind, value)."""
    return ({("money", x) for x in money_in(text)} | {("pct", x) for x in percents_in(text)}
            | {("date", x) for x in dates_in(text)})


def find_ungrounded(answer: str, sources: list[str], tool_outputs: list[dict] = (),
                    today: str = "") -> set[tuple[str, object]]:
    """Figures in `answer` (as (kind, value)) that none of `sources` (evidence text,
    question) or `tool_outputs` contain."""
    src = "\n".join(sources) + "\n" + json.dumps(list(tool_outputs), default=str)
    money = money_in(src) | _numbers_in_json(list(tool_outputs))
    pcts, dates = percents_in(src), dates_in(src) | ({today} if today else set())
    ok = {"money": lambda x: _close(x, money), "pct": lambda x: x in pcts,
          "date": lambda x: x in dates}
    return {(k, x) for k, x in figures_in(answer) if not ok[k](x)}


def ungrounded_figures(answer: str, sources: list[str], tool_outputs: list[dict] = (),
                       today: str = "") -> list[str]:
    """`find_ungrounded` as readable labels, e.g. ['EUR 150,000,000']."""
    return figure_labels(find_ungrounded(answer, sources, tool_outputs, today))


def figure_labels(figures) -> list[str]:
    return [_label(k, x) for k, x in sorted(figures, key=str)]


# A sentence ends at . ! or ? before a capital, except after a legal abbreviation:
# "Reg. (EU) 2024/1689" and "Annex VIII Sec. B" are one sentence.
_ABBREVIATIONS = ("Art", "Arts", "Reg", "Sec", "para", "Para", "paras", "pt",
                  "cf", "e.g", "i.e", "vs", "approx")
_SENTENCE_END = re.compile("".join(rf"(?<!\b{re.escape(a)}\.)" for a in _ABBREVIATIONS)
                           + r"(?<=[.!?])\s+(?=[A-Z*(\[])")
_LIST_MARKER = re.compile(r"[ \t]*(?:[-*+•]|\d+[.)])[ \t]+")


def _blocks(text: str):
    """Group soft wraps within paragraphs and list items, preserving blank lines."""
    lines = []
    for line in (text or "").split("\n"):
        if lines and (not line.strip() or _LIST_MARKER.match(line)):
            yield "\n".join(lines)
            lines = []
        if line.strip():
            lines.append(line)
        else:
            yield line
    if lines:
        yield "\n".join(lines)


def drop_ungrounded(answer: str, bad: set[tuple[str, object]],
                    keep: set[tuple[str, object]] = frozenset()) -> tuple[str, list[str]]:
    """Remove the sentences that state a figure in `bad`, except sentences that also state
    a figure in `keep` (the tool results, which must stay). Returns the new answer and
    the labels of the figures removed."""
    removed: set[tuple[str, object]] = set()
    lines = []
    for block in _blocks(answer):
        marker = _LIST_MARKER.match(block)
        prefix = marker.group() if marker else ""
        body = re.sub(r"[ \t]*\n[ \t]*", " ", block[len(prefix):])
        parts = _SENTENCE_END.split(body)
        kept = []
        for part in parts:
            figs = figures_in(part)
            if figs & bad and not figs & keep:
                removed |= figs & bad
                continue
            kept.append(part)
        if len(kept) == len(parts):
            lines.append(block)
            continue
        new = " ".join(kept)
        # nothing left but a bullet marker or a bold lead-in: drop the line
        if not re.fullmatch(r"\s*(?:[-*•]|\d+\.)?\s*(?:\*\*[^*]*\*\*:?)?\s*", new):
            lines.append(prefix + new)
    return "\n".join(lines), figure_labels(removed)


# ----------------------------------------------------------------- fine tiers

# (fixed cap, percent) -> the penalty tiers that use that pair
TIER_PAIRS: dict[tuple[float, float], set[str]] = {
    (35_000_000.0, 7.0): {"prohibited_practice"},
    (15_000_000.0, 3.0): {"operator_obligation", "gpai_provider"},
    (7_500_000.0, 1.0): {"incorrect_information"},
}
_OPERATOR_ARTICLES = {16, 22, 23, 24, 26, 31, 32, 33, 34, 50}
_ARTICLE = re.compile(r"\bart(?:icle)?s?\.?\s*(\d+)(?:\s*\((\d+[a-z]?)\))?")
_CAP_AMOUNT = rf"((?:eur|€)\s?(?:{_NUM})(?:\s?(?:billion|bn|million|mn|m|b)\b)?)"
_CAP_PCT = rf"({_NUM})\s?(?:%|per ?cent\b)"
# "EUR X or n%": the amount first, as Article 99 words it.
_CAP_PAIR = re.compile(_CAP_AMOUNT
                       # Pair within the same expression. In "(€15M/€7.5M) ... (3%/1%)"
                       # proximity alone associates the last amount with the first rate.
                       + r"([^.\n%)]{0,90}?(?:\)\s*(?:or\b|/)\s*[( *]*)?)" + _CAP_PCT)
# "n% of turnover or EUR X": the rate first, as Article 101 words it.
_CAP_PAIR_REVERSED = re.compile(_CAP_PCT + r"([^.\n%€]{0,90}?\bor\b[\s*,(]*(?:up to\s*)?)"
                                + _CAP_AMOUNT)
_CAP_JOIN = re.compile(r"\bor\b|/")

# a sentence that contrasts provisions ("unlike Article 26 ...") is not an attribution
_CONTRAST = re.compile(r"\b(?:not|unlike|rather than|instead|whereas|while|except|exclud\w*|"
                       r"other than|apart from|compared|versus|vs)\b|n't")


def tier_of_article(article: int, paragraph: str | None) -> str | None:
    if article == 99:
        return {"3": "prohibited_practice", "4": "operator_obligation",
                "5": "incorrect_information"}.get(paragraph)
    if article == 101:
        return "gpai_provider"
    if article == 5:
        return "prohibited_practice"
    # Omnibus Art. 1(38) adds these two Art. 25 paragraphs to Art. 99(4).
    if article in _OPERATOR_ARTICLES or (article == 25 and paragraph in {"2", "4"}):
        return "operator_obligation"
    return None


def _sentences(text: str) -> list[str]:
    return [s for block in _blocks(text)
            for s in re.split(r"(?<=[.!?])\s+(?=[A-Z*\-•])", match_text(block)) if s]


def cap_pairs(text: str) -> set[tuple[float, float]]:
    """The (fixed amount, percentage) fine caps a text states, in either order: "EUR 15m or
    3%" and "3% of turnover or EUR 15m". Each sentence is read in one direction only: rate
    first when that gives more pairs joined by "or" than amount first. In "7% or EUR 35m,
    and 3% or EUR 15m", reading amount first would pair EUR 35m with 3%."""
    pairs = set()
    sentences = (s for block in _blocks(text) for s in re.split(r"(?<=[.!?;])\s+", _norm(block)))
    for sentence in sentences:
        forward = [(m[1], m[3], bool(_CAP_JOIN.search(m[2])))
                   for m in _CAP_PAIR.finditer(sentence)]
        reversed_ = [(m[3], m[1], True) for m in _CAP_PAIR_REVERSED.finditer(sentence)]
        joined = sum(j for *_, j in forward)
        for amount_text, pct_text, _ in (reversed_ if len(reversed_) > joined else forward):
            amounts = money_in(amount_text)
            if amounts:
                pairs.add((max(amounts), round(_number(pct_text), 4)))
    return pairs


def _cited_tiers(text: str) -> dict[str, str]:
    tiers = {}
    for article, paragraph in _ARTICLE.findall(text):
        tier = tier_of_article(int(article), paragraph)
        if tier:
            label = f"Article {article}" + (f"({paragraph})" if paragraph else "")
            tiers[label] = tier
    return tiers


def tier_misattributions(answer: str) -> list[str]:
    """Sentences that state exactly one known fine-cap pair and tie it only to provisions
    of other tiers, e.g. 'EUR 35,000,000 or 7% for breaching Article 26 [AI Act Article
    26]'. Returns a short description per sentence."""
    out = []
    for s in _sentences(answer):
        t = s.lower()
        if _CONTRAST.search(t):
            continue
        pairs = cap_pairs(s)
        if len(pairs) != 1:
            continue
        pair = pairs.pop()
        if pair not in TIER_PAIRS:
            continue
        tiers = _cited_tiers(t)
        if tiers and TIER_PAIRS[pair].isdisjoint(tiers.values()):
            amount, percent = pair
            arts = ", ".join(sorted(tiers))
            out.append(f"fine cap 'EUR {amount:,.0f} or {percent:g}%' is not the tier "
                       f"for {arts}")
    return out


# ----------------------------------------------------------------- quote-backed claims

_QUOTE_CHARS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                              "–": "-", "—": "-", " ": " ", " ": " "})


def _words(text: str) -> list[str]:
    """Lower-case words without punctuation or markdown: what a quote must match."""
    t = (text or "").translate(_QUOTE_CHARS).lower()
    t = re.sub(r"[*_`#>|]", " ", t)
    return re.findall(r"[a-z0-9€%]+(?:[.,'][a-z0-9]+)*", t)


def _stem(word: str) -> str:
    """'percentages' = 'percentage', 'obligations' = 'obligation': a copied quote may
    change a plural. Nothing that changes meaning ('not', 'lower') is normalised away."""
    if word.endswith(("ches", "shes", "sses", "xes", "zes")):
        return word[:-2]
    return re.sub(r"(?<=[a-z]{3})s$", "", word)


def quote_found(quote: str, source_text: str, min_words: int = 3) -> bool:
    """True if the quote is in the source word for word, ignoring case, punctuation,
    whitespace, markdown and plural endings. Elided parts ('...') are checked
    separately, each must have at least 2 words, and the quote at least `min_words`.
    There is no fuzzy match on purpose: one changed word can reverse a rule."""
    src = " " + " ".join(_stem(w) for w in _words(source_text)) + " "
    parts = [[_stem(w) for w in _words(p)]
             for p in re.split(r"\.\.\.|…|\[\.\.\.\]", quote or "")]
    parts = [p for p in parts if p]
    if not parts or sum(map(len, parts)) < min_words or any(len(p) < 2 for p in parts):
        return False
    start = 0
    for part in parts:
        phrase = " " + " ".join(part) + " "
        pos = src.find(phrase, start)
        if pos < 0:
            return False
        start = pos + len(phrase) - 1  # adjacent fragments share a word boundary
    return True


def resolve_source(source: str, labels: dict[str, str]) -> str | None:
    """The evidence label a claim's source refers to: exact, or a paragraph of it
    ('AI Act Article 99(4)' -> 'AI Act Article 99'). None if no such label."""
    s = re.sub(r"^\[|\]$", "", (source or "").strip())
    if s in labels:
        return s
    best = [k for k in labels if s.startswith(k + "(") and citation_valid(s, {k: labels[k]})]
    return max(best, key=len) if best else None


_INLINE_CITATION = re.compile(r"\s*\[[^\]\n]{2,120}\]")


def render_claims(claims: list[dict], not_covered: str = "") -> str:
    """The answer the user reads: the first claim as a lead paragraph, the rest as
    bullets, each ending with its source label."""
    lines = []
    for c in claims:
        text = _INLINE_CITATION.sub("", c["text"]).strip()
        lines.append(f"{text} [{c['source']}]")
    if not lines:
        out = "The sources retrieved do not support an answer to this question."
    else:
        out = lines[0] + ("\n\n" + "\n".join(f"- {x}" for x in lines[1:]) if lines[1:] else "")
    if (not_covered or "").strip():
        out += f"\n\nNot covered by the sources: {not_covered.strip()}"
    return out


# ------------------------------------------------- conditions a claim must keep (q02, q13)
# A quote can be real and still be misused: the claim drops the quote's condition
# ("deployers *that are bodies governed by public law*" -> "deployers"; q13), or the quote
# is an item of a list that is itself an exception ("unless ... strictly necessary for one
# of the following objectives: ... (iii) the localisation of a suspect"; q02).

_CONDITION = re.compile(
    r"\b(with the exception of|except(?:\s+(?:where|for|in|when|if))?|unless|provided that"
    r"|only (?:where|if|when|for)|in so far as|insofar as|(?:that|who|which) are)\b", re.I)
# Generic legal terms cannot establish that the writer retained a specific condition.
_STOP = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have", "in", "into",
    "is", "it", "its", "of", "on", "or", "such", "than", "that", "the", "their", "them",
    "these", "this", "those", "to", "was", "were", "which", "who", "whom", "with", "within",
    "without", "any", "all", "other", "same", "own", "each", "per", "not", "shall", "may",
    "must", "can", "ai", "system", "systems", "high", "risk", "high-risk", "deployer",
    "deployers", "provider", "providers", "point", "points", "article", "articles", "annex",
    "paragraph", "paragraphs", "referred", "regulation", "use", "used", "intended", "market",
    "placing",
}


def _terms(text: str) -> set[str]:
    """Content words, cut to 5 letters so word forms match ('verified' = 'verify',
    'authorities' = 'authority', 'appropriately' = 'appropriate')."""
    return {w[:5] for w in _words(text)
            if len(w) >= 3 and w not in _STOP and not w.isdigit()}


def dropped_conditions(quote: str, claim: str, max_words: int = 10) -> list[str]:
    """Conditions in the quote ('that are bodies governed by public law', 'unless ...')
    whose key words are missing from the claim: at least a third of them must be there."""
    q = (quote or "").translate(_QUOTE_CHARS)
    have = _terms(claim)
    out = []
    for m in _CONDITION.finditer(q):
        clause = re.split(r"\bshall\b|[;:]|\.(?:\s|$)", q[m.end():], maxsplit=1)[0]
        clause = " ".join(clause.split()[:max_words]).strip(" ,")
        need = _terms(clause)
        if len(need) < 2:
            continue
        if 3 * len(need & have) < len(need):
            out.append(f"{m.group(0)} {clause}")
    return out


_EXCEPTION_LEAD = re.compile(r"\bunless\b|\bexcept\b|\bexceptions?\b|shall not apply|"
                             r"does not apply|derogat|shall not prevent", re.I)
# "Chapter III, with the exception of Article 6(5), shall apply from:" is a rule with a
# carve-out, not a list of exceptions
_APPLIES = re.compile(r"shall apply|appl(?:y|ies) from", re.I)
_SAYS_EXCEPTION = re.compile(r"except|exception|unless|permitted|allowed|exempt|derogat|"
                             r"does not apply|not prohibited|carve-out|carve out", re.I)
_PROHIBITION = re.compile(
    r"\b(?P<negated>(?:not|never)\s+)?(?:prohibited|banned|forbidden)\b|"
    r"\b(?:not|never)\s+(?:allowed|permitted)\b", re.I)


def _locate(quote: str, source_text: str) -> int | None:
    """Character offset of the quote's opening words in the source, or None."""
    first = re.split(r"\.\.\.|…|\[\.\.\.\]", quote or "")[0]
    words = _words(first)[:8]
    if len(words) < 3:
        return None
    gap = r"[\W_]+"
    m = re.search(gap.join(re.escape(w) for w in words),
                  (source_text or "").translate(_QUOTE_CHARS), re.I)
    return m.start() if m else None


def exception_context(quote: str, source_text: str, reach: int = 1500) -> str | None:
    """If the quote is an item of a list whose lead-in ('...unless ... the following
    objectives:') makes the list an exception, that lead-in; else None."""
    pos = _locate(quote, source_text)
    if pos is None:
        return None
    before = (source_text or "").translate(_QUOTE_CHARS)[max(0, pos - reach):pos]
    colon = before.rfind(":")
    if colon < 0:
        return None
    # the lead-in: from the previous item or sentence boundary up to the colon
    lead = re.split(r"[;.]\s|\n", before[:colon])[-1].strip()
    marks = list(_EXCEPTION_LEAD.finditer(lead))
    if not marks or _APPLIES.search(lead[marks[-1].end():]):
        return None
    return (lead if len(lead) <= 220 else "…" + lead[-220:]) + ":"


def claim_context_problems(quote: str, claim: str, source_text: str) -> dict:
    """Both checks for one claim: conditions it drops, and an exception it states as a rule."""
    lead = exception_context(quote, source_text)
    claim = claim or ""
    states_prohibition = lead and any(not m["negated"] for m in _PROHIBITION.finditer(claim))
    return {"dropped_conditions": dropped_conditions(quote, claim),
            "exception_lead": lead if lead and (states_prohibition or not _SAYS_EXCEPTION.search(claim)) else None}

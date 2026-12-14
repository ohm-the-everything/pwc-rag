"""Structure-aware parsing of the EUR-Lex texts into citable chunks.

The EUR-Lex HTML (stored as Markdown in data/raw/) encodes list items as small tables
and uses non-breaking spaces in headings. We normalise that first, then walk the
document as a state machine: recitals -> chapters/sections/articles -> annexes for the
AI Act; recitals -> numbered amendment points -> other articles for the Omnibus.
Chunks follow the legal structure (article / paragraph / annex point / amendment), so
every retrieved passage maps to a precise citation.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

MAX_CHARS = 1500

AI_ACT = "ai_act"
OMNIBUS = "omnibus"
SOURCE_LABEL = {AI_ACT: "AI Act (Reg. 2024/1689)", OMNIBUS: "Digital Omnibus (Reg. 2026/1744)"}
REGULATION = {AI_ACT: "2024/1689", OMNIBUS: "2026/1744"}

_FOOTNOTE = re.compile(r"\[\(\*?\d+\)\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_RECITAL = re.compile(r"^\((\d+)\)\s+(.*)")
_ARTICLE = re.compile(r"^Article (\d+[a-z]?)$")
_CHAPTER = re.compile(r"^CHAPTER ([IVXL]+)$")
_SECTION = re.compile(r"^SECTION (\d+)$")
_ANNEX = re.compile(r"^ANNEX ([IVXL]+)$")
_PARA = re.compile(r"^\d+[a-z]?\.\s")
_REF = re.compile(r"\b(Article \d+[a-z]?|Annex [IVXL]+)\b", re.IGNORECASE)


@dataclass
class Chunk:
    id: str
    source: str  # ai_act | omnibus
    doc_type: str  # article | annex | recital | amendment
    ref: str  # "Article 6", "Annex III", "Recital 53", "Amendment 40"
    title: str
    text: str
    chapter: str = ""
    amends: list[str] = field(default_factory=list)  # for omnibus amendments
    part: int = 0
    point: str = ""  # top-level annex point, e.g. "4" for Annex III point 4
    section: str = ""  # annex section ("A" in Annex VIII Section A); numbering restarts per section
    locations: list[tuple[str, ...]] = field(default_factory=list)
    lead_ins: list[str] = field(default_factory=list)

    @property
    def citation(self) -> str:
        short = "AI Act" if self.source == AI_ACT else "Omnibus"
        if self.doc_type == "amendment":
            target = f" → {', '.join(self.amends)}" if self.amends else ""
            return f"{short} Art. 1({self.ref.split()[-1]}){target}"
        if self.point:
            sec = f" Sec. {self.section}" if self.section else ""
            return f"{short} {self.ref}{sec}({self.point})"
        return f"{short} {self.ref}"

    def to_payload(self) -> dict:
        d = asdict(self)
        d["citation"] = self.citation
        d["source_label"] = SOURCE_LABEL[self.source]
        base = "Article 1" if self.doc_type == "amendment" else self.ref
        d["references"] = sorted({base} | {
            base + "".join(f"({item})" for item in path[:depth])
            for path in self.locations for depth in range(1, len(path) + 1)
        })
        return d

    def embed_text(self) -> str:
        """Use the source, provision and title as context for dense embeddings."""
        head = f"{SOURCE_LABEL[self.source]} — {self.ref}"
        if self.point:
            head += f" section {self.section} point {self.point}" if self.section else f" point {self.point}"
        if self.title:
            head += f": {self.title}"
        if self.amends:
            head += f" (amends {', '.join(self.amends)})"
        return f"{head}\n{self.text}"

    def bm25_text(self) -> str:
        """Index the provision breadcrumb and lead-ins for lexical retrieval."""
        base = "Article 1" if self.doc_type == "amendment" else self.ref
        crumbs = [f"Regulation (EU) {REGULATION[self.source]}", *filter(None, self.chapter.split(" / ")), base]
        if self.section:
            crumbs.append(f"Section {self.section}")
        if self.locations:
            first, *rest = self.locations
            kind = "paragraph" if self.doc_type == "article" else "point"
            for depth, item in enumerate(first):
                crumbs.append(f"{kind if depth == 0 else 'point'} {item}")
            # Packed passages can span several numbered paragraphs.
            others = list(dict.fromkeys(path[0] for path in rest if path[0] != first[0]))
            if others:
                crumbs.append(f"also {kind}s {', '.join(others)}")
        head = " > ".join(crumbs) + f" — {SOURCE_LABEL[self.source]}"
        if self.title:
            head += f": {self.title}"
        if self.amends:
            head += f" (amends {', '.join(self.amends)})"
        return "\n".join([head, *self.lead_ins, self.text])


# --------------------------------------------------------------------------- normalise


def normalise_lines(markdown: str) -> list[str]:
    """Flatten EUR-Lex table rows to plain lines and strip links/footnotes."""
    out: list[str] = []
    for raw in markdown.replace("\xa0", " ").splitlines():
        line = raw.strip()
        if not line or set(line) <= set("|- *"):
            continue
        line = _FOOTNOTE.sub("", line)
        line = _LINK.sub(r"\1", line)
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            line = " ".join(c for c in cells if c)
        for part in line.replace("<br>", "\n").split("\n"):
            part = re.sub(r"\s+", " ", part).strip()
            if part and part not in {";", "; |", "\\`"}:
                out.append(part.rstrip("`").strip())
    return [line for line in out if line]


# --------------------------------------------------------------------------- splitting


def _split_long_line(line: str, max_chars: int) -> list[str]:
    """Break a single over-long line (e.g. a long recital) at sentence boundaries."""
    if len(line) <= max_chars:
        return [line]
    pieces, buf = [], ""
    for sentence in re.split(r"(?<=[.;])\s+", line):
        if buf and len(buf) + len(sentence) > max_chars:
            pieces.append(buf)
            buf = ""
        buf = f"{buf} {sentence}".strip()
    if buf:
        pieces.append(buf)
    return pieces


def _canonical_ref(ref: str) -> str:
    kind, num = ref.split(maxsplit=1)
    if kind.lower() == "annex":
        return f"Annex {num.upper()}"
    return f"Article {num.lower()}"


def _split(lines: list[str], max_chars: int = MAX_CHARS) -> list[str]:
    """Pack lines into chunks <= max_chars, preferring breaks at numbered paragraphs."""
    units: list[list[str]] = []
    for line in lines:
        if not units or _PARA.match(line):
            units.append([line])
        else:
            units[-1].append(line)

    chunks: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            chunks.append("\n".join(buf))
            buf.clear()

    for unit in units:
        unit_text = "\n".join(unit)
        if len(unit_text) > max_chars:  # oversized paragraph: split on its lines
            flush()
            for line in unit:
                if buf and len("\n".join(buf)) + len(line) > max_chars:
                    flush()
                buf.append(line)
            flush()
        elif buf and len("\n".join(buf)) + len(unit_text) > max_chars:
            flush()
            buf.extend(unit)
        else:
            buf.extend(unit)
    flush()
    return chunks


_NUMBERED = re.compile(r"^[‘']?(\d+[a-z]?)\.\s+")
_DECIMAL = re.compile(r"^[‘']?(\d+(?:\.\d+)+[a-z]?)\.\s+")
_ITEM = re.compile(r"^[‘']?\(([a-z]+|\d+[a-z]?)\)\s+")
_SCOPE_HEADING = re.compile(
    r"^[‘']?(?:Article\s+\d+[a-z]?|Annex\s+[IVXL]+|Chapter\s+[IVXL]+|Section\s+(?:[A-Z]|\d+))"
    r"(?:\.?$|\s*[.—–-]\s)",
    re.I,
)
_ROMAN_ITEMS = {
    "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x",
    "xi", "xii", "xiii", "xiv", "xv", "xvi", "xvii", "xviii", "xix", "xx",
}
_TRAILING_PUNCT = re.compile(r"^[.;\"”]*$")
_CURLY_CLOSE = re.compile(r"’[.;\"”]*$")
_STRAIGHT_CLOSE = re.compile(r"'[.;\"”]*$")
_APOSTROPHE = re.compile(r"(?<=\w)[’'](?=\w)")
_FOOTNOTE_LINE = re.compile(r"^\(\\\*?\d*\)\s+")
_WORD_CHAR = re.compile(r"\w")


@dataclass(frozen=True)
class FragmentMarkers:
    paths: set[tuple[str, ...]]
    subparagraphs: dict[tuple[str, ...], int]
    closed_paths: set[tuple[str, ...]]
    has_text: bool


def _advance_parents(
    parents: list[tuple[str, str]],
    root_lead: str,
    line: str,
    root: tuple[str, ...] = (),
) -> tuple[list[tuple[str, str]], str]:
    if m := _NUMBERED.match(line):
        if root and m[1] == root[-1]:
            return [], (line if line.endswith(":") else "")
        return [(m[1], line)], root_lead
    if m := _ITEM.match(line):
        item = m[1]
        depth = int(bool(parents and parents[0][0][0].isdigit()))
        if item in _ROMAN_ITEMS and len(parents) > depth:
            in_roman = len(parents) > depth + 1
            is_roman = (
                (len(item) > 1 and (in_roman or parents[depth][0] not in _ROMAN_ITEMS))
                or (item == "i" and not in_roman and parents[depth][1].endswith(":"))
                or (in_roman and item == "v"
                    and (parents[depth][0] != "u" or parents[depth + 1][0] == "iv"))
                or (in_roman and item == "x"
                    and (parents[depth][0] != "w" or parents[depth + 1][0] == "ix"))
            )
            if is_roman:
                depth += 1
        return [*parents[:depth], (item, line)], root_lead
    if line.endswith(":"):
        # A standalone lead-in can introduce a list in an unnumbered provision.
        if parents and parents[0][0][0].isdigit():
            return [(parents[0][0], line)], root_lead
        return [], line
    return parents, root_lead


def _structured_lines(body: list[str], root: tuple[str, ...]):
    """Track list parents before packing, so their lead-ins survive a chunk break."""
    parents: list[tuple[str, str]] = []
    root_lead = ""
    for line in body:
        parents, root_lead = _advance_parents(parents, root_lead, line, root)
        path = root + tuple(item for item, _ in parents)
        lead_ins = tuple(lead for lead in [root_lead, *(lead for _, lead in parents)]
                         if lead != line and lead.endswith(":"))
        for piece in _split_long_line(line, MAX_CHARS):
            yield piece, path, lead_ins


@dataclass
class _Scope:
    paths: set[tuple[str, ...]] = field(default_factory=set)
    subparagraphs: dict[tuple[str, ...], int] = field(default_factory=dict)
    closed_paths: set[tuple[str, ...]] = field(default_factory=set)
    has_text: bool = False
    parents: list[tuple[str, str]] = field(default_factory=list)
    root_lead: str = ""
    active_paths: list[tuple[str, ...]] = field(default_factory=list)
    current_para: tuple[str, ...] | None = None
    current_subparas: int = 0
    subpara_frozen: bool = False

    def close_all(self) -> None:
        self.closed_paths.update(self.active_paths)
        if self.has_text:
            self.closed_paths.add(())
        self.active_paths.clear()
        self.parents.clear()
        self.root_lead = ""
        self.current_para = None
        self.current_subparas = 0
        self.subpara_frozen = False

    def close_non_ancestors(self, path: tuple[str, ...]) -> None:
        kept: list[tuple[str, ...]] = []
        for active in self.active_paths:
            is_ancestor = (
                (len(active) < len(path) and path[:len(active)] == active)
                or (len(active) == 1 and path[0].startswith(f"{active[0]}."))
            )
            if is_ancestor:
                kept.append(active)
            else:
                self.closed_paths.add(active)
        kept.append(path)
        self.active_paths = kept

    def freeze(self) -> FragmentMarkers:
        return FragmentMarkers(
            paths=self.paths,
            subparagraphs=self.subparagraphs,
            closed_paths=self.closed_paths,
            has_text=self.has_text,
        )


def _quote_deltas(clean: str, quote_char: str) -> list[tuple[int, int]]:
    """Positions and +1 (open) / -1 (close) deltas for curly or straight single quotes."""
    if quote_char == "‘":
        return [(i, 1 if ch == "‘" else -1) for i, ch in enumerate(clean) if ch in "‘’"]
    events: list[tuple[int, int]] = []
    for i, ch in enumerate(clean):
        if ch != "'":
            continue
        is_open = i == 0 or clean[i - 1].isspace() or clean[i - 1] in '(["“'
        events.append((i, 1 if is_open else -1))
    return events


def _quote_events(stripped: str, active_quote: str | None) -> tuple[bool, bool, str | None]:
    """Detect whether a line opens or closes a quoted amendment block (not an inline quoted term)."""
    clean = _APOSTROPHE.sub("", stripped)
    if active_quote is not None:
        close_re = _CURLY_CLOSE if active_quote == "‘" else _STRAIGHT_CLOSE
        deltas = _quote_deltas(clean, active_quote)
        closes_count = sum(1 for _, d in deltas if d < 0)
        opens_count = sum(1 for _, d in deltas if d > 0)
        if close_re.search(stripped) and closes_count > opens_count:
            return False, True, None
        return False, False, active_quote

    if stripped.startswith(("‘", "'")):
        q = stripped[0]
        close_re = _CURLY_CLOSE if q == "‘" else _STRAIGHT_CLOSE
        deltas = _quote_deltas(clean, q)
        depth = 0
        first_zero: int | None = None
        opens_count = closes_count = 0
        for pos, delta in deltas:
            depth += delta
            if delta > 0:
                opens_count += 1
            else:
                closes_count += 1
            if depth == 0 and first_zero is None:
                first_zero = pos
        ends_close = bool(close_re.search(stripped))
        if (
            first_zero is not None
            and not _TRAILING_PUNCT.match(clean[first_zero + 1:])
            and not (ends_close and closes_count > opens_count)
        ):
            return False, False, None
        if ends_close and depth <= 0:
            return True, True, None
        if depth > 0:
            return True, False, q
        return False, False, None

    for q, close_re in (("‘", _CURLY_CLOSE), ("'", _STRAIGHT_CLOSE)):
        if close_re.search(stripped):
            deltas = _quote_deltas(clean, q)
            closes_count = sum(1 for _, d in deltas if d < 0)
            opens_count = sum(1 for _, d in deltas if d > 0)
            if closes_count > opens_count:
                return False, True, None
    return False, False, None


def _advance_citation_parents(
    parents: list[tuple[str, str]],
    root_lead: str,
    line: str,
) -> tuple[list[tuple[str, str]], str, str]:
    """Advance parent stack for citation checking without altering chunker metadata."""
    if m := _DECIMAL.match(line):
        return [(m[1], line)], root_lead, "decimal"
    if m := _NUMBERED.match(line):
        return [(m[1], line)], root_lead, "numbered"
    if _ITEM.match(line):
        new_parents, new_lead = _advance_parents(parents, root_lead, line)
        return new_parents, new_lead, "item"
    new_parents, new_lead = _advance_parents(parents, root_lead, line)
    return new_parents, new_lead, "prose"


def _parse_fragment(fragment: str) -> list[FragmentMarkers]:
    """Extract structural scopes, marker paths, closing boundaries and subparagraph counts."""
    finished: list[FragmentMarkers] = []
    scope = _Scope()
    saved_scope: _Scope | None = None
    active_quote: str | None = None

    for chunk_idx, chunk_text in enumerate(fragment.split("\v")):
        first_in_joined_chunk = chunk_idx > 0
        for raw in chunk_text.splitlines():
            stripped = raw.strip()
            if not stripped:
                continue
            at_chunk_boundary = first_in_joined_chunk
            first_in_joined_chunk = False

            opens_quote, closes_quote, next_quote = _quote_events(stripped, active_quote)
            if opens_quote:
                if active_quote is None:
                    saved_scope = scope
                else:
                    finished.append(scope.freeze())
                scope = _Scope()

            if not _FOOTNOTE_LINE.match(stripped) and _WORD_CHAR.search(stripped):
                if _SCOPE_HEADING.match(stripped):
                    if scope.has_text or scope.paths:
                        scope.close_all()
                        finished.append(scope.freeze())
                        scope = _Scope()
                else:
                    scope.has_text = True
                    # A parenthesised number starts a new entry just like a dotted one.
                    line = re.sub(r"^[‘']?\((\d+(?:\.\d+)*[a-z]?)\)\s+", r"\1. ", stripped)
                    scope.parents, scope.root_lead, kind = _advance_citation_parents(
                        scope.parents, scope.root_lead, line
                    )
                    path = tuple(item for item, _ in scope.parents)
                    if kind in {"numbered", "decimal"}:
                        scope.paths.add(path)
                        scope.close_non_ancestors(path)
                        scope.current_para = path
                        scope.current_subparas = 1
                        scope.subpara_frozen = False
                        scope.subparagraphs[path] = max(scope.subparagraphs.get(path, 0), 1)
                    elif kind == "item":
                        scope.paths.add(path)
                        scope.close_non_ancestors(path)
                    elif scope.parents and scope.parents[0][0][0].isdigit():
                        para = (scope.parents[0][0],)
                        if at_chunk_boundary:
                            scope.subpara_frozen = True
                        elif not scope.subpara_frozen:
                            scope.current_subparas = (
                                scope.current_subparas + 1 if scope.current_para == para else 1
                            )
                            scope.current_para = para
                            scope.subparagraphs[para] = max(
                                scope.subparagraphs.get(para, 0), scope.current_subparas
                            )

            if closes_quote:
                scope.close_all()
                if scope.has_text or scope.paths:
                    finished.append(scope.freeze())
                if saved_scope is not None:
                    scope = saved_scope
                    saved_scope = None
                else:
                    scope = _Scope()
            active_quote = next_quote

    if scope.has_text or scope.paths:
        finished.append(scope.freeze())
    if saved_scope is not None and (saved_scope.has_text or saved_scope.paths):
        finished.append(saved_scope.freeze())
    return finished


def marked_fragments(text: str) -> list[FragmentMarkers]:
    """Line-start markers, closing boundaries and subparagraph counts per structural scope."""
    return [
        scope
        for fragment in text.split("\f")
        for scope in _parse_fragment(fragment)
    ]


def marked_paths(text: str) -> list[set[tuple[str, ...]]]:
    """Line-start marker paths per visible, contiguous structural scope."""
    return [fragment.paths for fragment in marked_fragments(text)]


def _emit(chunks: list[Chunk], *, source: str, doc_type: str, ref: str, title: str,
          body: list[str], chapter: str = "", amends: list[str] | None = None,
          point: str = "", section: str = "") -> None:
    slug = re.sub(r"\W+", "-", f"{ref} {section} {point}".lower()).strip("-")
    root = (ref.split()[-1],) if doc_type == "amendment" else (point,) if point else ()
    lines = list(_structured_lines(body, root))
    offset = 0
    for i, text in enumerate(_split([line for line, _, _ in lines])):
        size = text.count("\n") + 1
        context = lines[offset:offset + size]
        offset += size
        locations = list(dict.fromkeys(path for _, path, _ in context if path))
        lead_ins = list(dict.fromkeys(lead for _, _, leads in context for lead in leads
                                      if lead not in text))
        chunks.append(Chunk(
            id=f"{source}:{slug}:{i}", source=source, doc_type=doc_type, ref=ref,
            title=title, text=text, chapter=chapter, amends=list(amends or []), part=i,
            point=point, section=section, locations=locations, lead_ins=lead_ins,
        ))


_TOP_POINT = re.compile(r"^(\d+)\.\s")
_ANNEX_SECTION = re.compile(r"^Section ([A-Z]|\d+)\b")


def _emit_annex(chunks: list[Chunk], ref: str, title: str, body: list[str]) -> None:
    """One chunk group per top-level annex point, so 'Annex III point 4' is citable.
    Some annexes restart point numbering per section (Annex VIII Sections A-C), so the
    section is part of the identity: 'Annex VIII Sec. B(1)'."""
    groups: list[list] = [["", "", []]]  # [section, point, lines]
    section, pending = "", []
    for line in body:
        if m := _ANNEX_SECTION.match(line):
            section = m[1]
            pending.append(line)  # the heading travels with the section's first point
        elif m := _TOP_POINT.match(line):
            groups.append([section, m[1], pending + [line]])
            pending = []
        elif pending:
            pending.append(line)
        else:
            groups[-1][2].append(line)
    if pending:
        groups[-1][2].extend(pending)
    if len(groups) > 1 and groups[0][2]:  # intro text: keep it with the first point
        groups[1][2] = groups[0][2] + groups[1][2]
        groups.pop(0)
    for sec, point, lines in groups:
        if lines:
            _emit(chunks, source=AI_ACT, doc_type="annex", ref=ref, title=title, body=lines,
                  point=point, section=sec)


# --------------------------------------------------------------------------- AI Act


def parse_ai_act(markdown: str) -> list[Chunk]:
    lines = normalise_lines(markdown)
    chunks: list[Chunk] = []

    start = next(i for i, ln in enumerate(lines) if ln.startswith("HAVE ADOPTED"))
    end = next(i for i, ln in enumerate(lines) if ln.startswith("Done at Brussels"))
    _parse_recitals(lines[:start], AI_ACT, chunks)

    # Body: chapters, sections, articles
    chapter = section = ctx = ""
    ref = title = ""
    body: list[str] = []
    i = start + 1
    while i < end:
        line = lines[i]
        if m := _CHAPTER.match(line):
            chapter, section = f"Chapter {m[1]} — {lines[i + 1]}", ""
            i += 2
            continue
        if m := _SECTION.match(line):
            section = f"Section {m[1]} — {lines[i + 1]}"
            i += 2
            continue
        if m := _ARTICLE.match(line):
            if ref:
                _emit(chunks, source=AI_ACT, doc_type="article", ref=ref, title=title,
                      body=body, chapter=ctx)
            ref, title, body = f"Article {m[1]}", lines[i + 1], []
            ctx = " / ".join(x for x in (chapter, section) if x)
            i += 2
            continue
        body.append(line)
        i += 1
    if ref:
        _emit(chunks, source=AI_ACT, doc_type="article", ref=ref, title=title, body=body,
              chapter=ctx)

    # Annexes
    ann_start = next(i for i in range(end, len(lines)) if _ANNEX.match(lines[i]))
    ref = ""
    for i in range(ann_start, len(lines)):
        line = lines[i]
        if line.startswith("ELI:"):
            break
        if m := _ANNEX.match(line):
            if ref:
                _emit_annex(chunks, ref, title, body)
            ref, title, body = f"Annex {m[1]}", lines[i + 1], []
            continue
        if body or line != title:
            body.append(line)
    if ref:
        _emit_annex(chunks, ref, title, body)
    return chunks


def _parse_recitals(lines: list[str], source: str, chunks: list[Chunk]) -> None:
    try:
        start = next(i for i, ln in enumerate(lines) if ln.startswith("Whereas"))
    except StopIteration:
        return
    expected = 1
    current: tuple[int, list[str]] | None = None
    for line in lines[start + 1:]:
        m = _RECITAL.match(line)
        if m and int(m[1]) == expected:
            if current:
                _emit(chunks, source=source, doc_type="recital", ref=f"Recital {current[0]}",
                      title="", body=current[1])
            current = (expected, [m[2]])
            expected += 1
        elif current:
            current[1].append(line)
    if current:
        _emit(chunks, source=source, doc_type="recital", ref=f"Recital {current[0]}",
              title="", body=current[1])


# --------------------------------------------------------------------------- Omnibus


def _amended_refs(first_line: str, body: list[str]) -> list[str]:
    """Which AI Act provisions an amendment point changes or inserts."""
    refs = _REF.findall(first_line)
    if not refs or "inserted" in first_line or "added" in first_line:
        # "the following Article is inserted": the new article's number is in the body
        refs += [m[1] for line in body
                 if (m := re.match(r"^[‘']?(Article \d+[a-z]?|Annex [IVXL]+)$", line, re.I))]
    return list(dict.fromkeys(map(_canonical_ref, refs)))


def parse_omnibus(markdown: str) -> list[Chunk]:
    lines = normalise_lines(markdown)
    chunks: list[Chunk] = []
    start = next(i for i, ln in enumerate(lines) if ln.startswith("HAVE ADOPTED"))
    end = next((i for i, ln in enumerate(lines) if ln.startswith("Done at")), len(lines))
    _parse_recitals(lines[:start], OMNIBUS, chunks)

    # Article 1: numbered amendment points (1)..(n), matched strictly in sequence so
    # nested "(1)" inside inserted text does not start a new point.
    art_idx = [i for i in range(start, end) if _ARTICLE.match(lines[i])]
    art1, art2 = art_idx[0], next(i for i in art_idx if lines[i] == "Article 2")
    expected, point_no, body = 1, 0, []
    first_line = ""

    def flush_point() -> None:
        if point_no:
            _emit(chunks, source=OMNIBUS, doc_type="amendment", ref=f"Amendment {point_no}",
                  title=first_line[:200], body=body,
                  amends=_amended_refs(first_line, body[1:]))

    for line in lines[art1 + 2: art2]:
        m = _RECITAL.match(line)
        if m and int(m[1]) == expected:
            flush_point()
            point_no, first_line, body = expected, m[2], [m[2]]
            expected += 1
        elif point_no:
            body.append(line)
    flush_point()

    # Articles 2.. (amendments to other acts, entry into force)
    for i in (a for a in art_idx if a >= art2):
        nxt = next((a for a in art_idx if a > i), end)
        _emit(chunks, source=OMNIBUS, doc_type="article", ref=lines[i], title=lines[i + 1],
              body=lines[i + 2: nxt])
    return chunks


def load_corpus(raw_dir: Path) -> list[Chunk]:
    act = parse_ai_act((raw_dir / "ai_act_2024_1689.md").read_text())
    omni = parse_omnibus((raw_dir / "omnibus_2026_1744.md").read_text())
    return act + omni

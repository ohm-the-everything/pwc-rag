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
_ITEM = re.compile(r"^[‘']?\(([a-z]+|\d+[a-z]?)\)\s+")
_ROMAN_ITEMS = {"i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii"}


def _structured_lines(body: list[str], root: tuple[str, ...]):
    """Track list parents before packing, so their lead-ins survive a chunk break."""
    parents: list[tuple[str, str]] = []
    root_lead = ""
    for line in body:
        if m := _NUMBERED.match(line):
            if root and m[1] == root[-1]:
                root_lead = line if line.endswith(":") else ""
                parents = []
            else:
                parents = [(m[1], line)]
        elif m := _ITEM.match(line):
            item = m[1]
            depth = int(bool(parents and parents[0][0][0].isdigit()))
            if (item in _ROMAN_ITEMS and len(parents) > depth
                    and (len(item) > 1 or (item == "i" and len(parents) == depth + 1
                                          and parents[depth][1].endswith(":")))):
                depth += 1
            parents[depth:] = [(item, line)]
        elif line.endswith(":"):
            # A standalone lead-in can introduce a list in an unnumbered provision.
            if parents and parents[0][0][0].isdigit():
                parents = [(parents[0][0], line)]
            else:
                root_lead = line
                parents = []
        path = root + tuple(item for item, _ in parents)
        lead_ins = tuple(lead for lead in [root_lead, *(lead for _, lead in parents)]
                         if lead != line and lead.endswith(":"))
        for piece in _split_long_line(line, MAX_CHARS):
            yield piece, path, lead_ins


def marked_paths(text: str) -> set[tuple[str, ...]]:
    """Line-start markers and their parents in visible, contiguous source fragments."""
    paths = set()
    for fragment in text.split("\n\n"):
        # A parenthesised number starts a new entry just like a dotted one.
        lines = [re.sub(r"^[‘']?\((\d+[a-z]?)\)\s+", r"\1. ", line.strip())
                 for line in fragment.splitlines()]
        for line, path, _ in _structured_lines(lines, ()):
            if path and (_NUMBERED.match(line) or _ITEM.match(line)):
                # A label can already include the parent, e.g. Annex III(3).
                paths.update(path[i:] for i in range(len(path)))
    return paths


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

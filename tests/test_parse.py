from aiact.config import get_settings
from aiact.ingest.parse import MAX_CHARS, load_corpus, normalise_lines

CORPUS = load_corpus(get_settings().raw_dir)


def by_citation(c):
    return [x for x in CORPUS if x.citation == c]


def test_all_articles_and_annexes_present():
    arts = {x.ref for x in CORPUS if x.source == "ai_act" and x.doc_type == "article"}
    annexes = {x.ref for x in CORPUS if x.doc_type == "annex"}
    assert len(arts) == 113
    assert len(annexes) == 13


def test_all_omnibus_amendment_points_parsed_in_sequence():
    points = sorted({int(x.ref.split()[-1]) for x in CORPUS if x.doc_type == "amendment"})
    assert points == list(range(1, 44))


def test_amendment_targets():
    def amends(n):
        return next(x for x in CORPUS if x.ref == f"Amendment {n}").amends
    assert amends(38) == ["Article 99"]
    assert amends(39) == ["Article 111"]
    assert amends(40) == ["Article 113"]
    assert amends(6) == ["Article 4a"]  # inserted article
    assert amends(32) == ["Article 75a", "Article 75b", "Article 75c", "Article 75d"]


def test_annex_iii_point_4_is_its_own_citable_chunk():
    chunks = by_citation("AI Act Annex III(4)")
    assert chunks and chunks[0].text.startswith("4. Employment")
    assert "recruitment" in chunks[0].text


def test_chunks_bounded_and_footnotes_stripped():
    assert max(len(x.text) for x in CORPUS) <= MAX_CHARS + 1
    assert not any("eur-lex.europa.eu" in x.text for x in CORPUS)


def test_normalise_flattens_table_rows():
    md = "|     |     |\n| --- | --- |\n| (a) | prohibitions of certain AI practices; |"
    assert normalise_lines(md) == ["(a) prohibitions of certain AI practices;"]


def test_chunk_ids_are_unique_and_annex_sections_disambiguated():
    ids = [x.id for x in CORPUS]
    assert len(ids) == len(set(ids))
    assert by_citation("AI Act Annex VIII Sec. B(1)")[0].text.startswith("Section B")
    assert by_citation("AI Act Annex III(4)")  # unsectioned annexes keep plain citations


def test_roman_nesting_locations_and_preserved_text_for_affected_chunks():
    import hashlib

    by_id = {x.id: x for x in CORPUS}
    expected = {
        "ai_act:article-13:1": (
            [("3",), ("3", "a"), ("3", "b"), ("3", "b", "i"), ("3", "b", "ii"),
             ("3", "b", "iii"), ("3", "b", "iv"), ("3", "b", "v"), ("3", "b", "vi")],
            [],
            1461,
            "6416922b34265f67",
        ),
        "ai_act:article-13:2": (
            [("3", "b", "vii"), ("3", "c"), ("3", "d"), ("3", "e"), ("3", "f")],
            [
                "3. The instructions for use shall contain at least the following information:",
                "(b) the characteristics, capabilities and limitations of performance of the "
                "high-risk AI system, including:",
            ],
            966,
            "17bd690613481149",
        ),
        "ai_act:article-59:0": (
            [("1",), ("1", "a"), ("1", "a", "i"), ("1", "a", "ii"), ("1", "a", "iii"),
             ("1", "a", "iv"), ("1", "a", "v"), ("1", "b")],
            [],
            1237,
            "5c0c4b13463db6e9",
        ),
        "ai_act:article-66:1": (
            [("e", "ii"), ("e", "iii"), ("e", "iv"), ("e", "v"), ("e", "vi"), ("e", "vii"),
             ("f",)],
            [
                "The Board shall advise and assist the Commission and the Member States in order "
                "to facilitate the consistent and effective application of this Regulation. To "
                "that end, the Board may in particular:",
                "(e) at the request of the Commission or on its own initiative, issue "
                "recommendations and written opinions on any relevant matters related to the "
                "implementation of this Regulation and to its consistent and effective "
                "application, including:",
            ],
            1312,
            "beb9feee4e269022",
        ),
        "ai_act:article-68:1": (
            [("3",), ("3", "a"), ("3", "a", "i"), ("3", "a", "ii"), ("3", "a", "iii"),
             ("3", "a", "iv"), ("3", "a", "v"), ("3", "b"), ("3", "c"), ("3", "d")],
            [],
            1159,
            "407ee4143b25f5bb",
        ),
    }
    for cid, (locations, lead_ins, text_len, digest) in expected.items():
        chunk = by_id[cid]
        assert chunk.locations == locations, cid
        assert chunk.lead_ins == lead_ins, cid
        assert len(chunk.text) == text_len, cid
        assert hashlib.sha256(chunk.text.encode()).hexdigest()[:16] == digest, cid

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

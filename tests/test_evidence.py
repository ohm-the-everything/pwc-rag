from aiact.evidence import build_evidence, citation_label, citation_valid, extract_citations


def test_sibling_lists_and_ranges_require_every_marker_in_the_right_paragraph():
    label = "AI Act Article 27"
    labels = {label: "1. Include:\n(a) first\n(b) second\n(c) third\n"
                     "2. See paragraph 3 and point (d).\n(d) fourth\n4. Last."}
    for suffix in ("(1)(a), (b)", "(1)(a) and (b)", "(1)(a) & (b)", "(1)(a)-(c)",
                   ", para. 1(a)–(c)", "(1), (2)", "(2) and (4)", "(1)-(2)",
                   ", paragraphs 1, 2, and 4", ", paragraph 2, last sentence"):
        assert citation_valid(label + suffix, labels), suffix
    for suffix in ("(1)(d)", "(1)(a), (d)", "(1)(a)-(d)", "(1)(c)-(a)", "(1)(a)-(2)",
                   "(3), (4)", "(1), (3), (4)", "(2) and (3)", "(1)-(4)",
                   ", para. 3", ", paragraph 2, other words", "(1),", "(1) and"):
        assert not citation_valid(label + suffix, labels), suffix
    missing = {label: "1. Include:\n(a) first\n(c) third\n2. Elsewhere:\n(b) second"}
    assert not citation_valid(label + ", paragraph 1(a)-(c)", missing)
    numbered = {label: "(1) One\n(a) first\n(2) Two\n(b) second"}
    assert citation_valid(label + "(2)(b)", numbered)
    assert not citation_valid(label + "(1)(a), (b)", numbered)


def test_amendment_label_commas_and_inserted_paragraphs():
    label = "Omnibus Art. 1(32) → Article 75a, Article 75b"
    cited = label + ", para. 6a"
    assert extract_citations(f"[{cited}, AI Act Article 6]") == [cited, "AI Act Article 6"]
    labels = {label: "‘6a. Inserted text refers to paragraph 6."}
    assert citation_valid(cited, labels)
    assert citation_valid(label + ", paragraph 6a", labels)
    assert not citation_valid(label + ", paragraph 6", labels)
    assert not citation_valid("Omnibus Art. 1(32) → Article 75a, para. 6a", labels)


def test_range_checks_use_source_order_and_cannot_bridge_missing_chunks():
    label = "AI Act Article 100"
    passages = [dict(_passage(i, text), citation=label) for i, text in [
        (0, "1. Factors:\n(a) first"), (2, "2. Other paragraph."), (1, "(b) second\n(c) third")]]
    results = [{"id": 0, "kind": "search", "output": {"passages": passages}}]
    evidence, labels = build_evidence(results)
    assert evidence.index("2. Other") < evidence.index("(b) second")
    assert citation_valid(label + ", paragraph 1(a)-(c)", labels)
    assert not citation_valid(label + "(2)(b)", labels)
    passages[2]["id"] = "chunk:3"
    passages.pop(1)
    assert not citation_valid(label + "(1)(a)-(c)", build_evidence(results)[1])


def test_only_shown_provision_markers_and_calculators_are_citable():
    labels = {"AI Act Article 99": "6. Reductions.",
              "AI Act Article 113": "However:\n(b) Chapter V applies.",
              "fine_calculator": "The actual fine depends on the Art. 99(7) factors."}
    assert citation_valid("AI Act Article 113(b)", labels)
    assert not citation_valid("AI Act Article 113(1)(b)", labels)
    assert not citation_valid("AI Act Article 99(7)", labels)
    assert not citation_valid("deadline_calculator", labels)
    assert not citation_valid("fine_calculator(7)", labels)


def test_citation_points_must_start_a_line_in_the_cited_evidence():
    labels = {
        "AI Act Article 16": "Providers shall:\n(c) keep records under point (d).",
        "AI Act Annex III(3)": "3. Education:\n  (a) admissions",
        "AI Act Article 5(1)(h)": "(i) first\n(ii) second",
        "AI Act Article 99": "5. Penalties",
    }
    for cited in ("AI Act Article 16(c)", "AI Act Annex III(3)(a)", "AI Act Article 5(1)(h)(ii)"):
        assert citation_valid(cited, set(labels))
        assert citation_valid(cited, labels)
    assert not citation_valid("AI Act Article 16(d)", labels)  # inline reference
    assert not citation_valid("AI Act Annex III(3)(c)", labels)  # different label
    assert not citation_valid("AI Act Article 5(1)(h)(iii)", labels)
    for evidence in (set(labels), labels):
        assert not citation_valid("AI Act Article 99 (Penalties) 5", evidence)
        assert not citation_valid("AI Act Article 99(penalties)", evidence)


def test_citation_points_in_parsed_articles_and_amendments():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    labels = {}
    for chunk in load_corpus(get_settings().raw_dir):
        labels[chunk.citation] = labels.get(chunk.citation, "") + "\n" + chunk.text
    for cited in (
        "Omnibus Art. 1(7) → Article 5(ba)",
        "Omnibus Art. 1(38) → Article 99(da)",
        "Omnibus Art. 1(38) → Article 99(6a)",
        "AI Act Article 3(41)",
        "Omnibus Art. 1(4) → Article 3(14a)",
    ):
        assert citation_valid(cited, set(labels))
        assert citation_valid(cited, labels)


def test_citation_refinements_reject_words_and_malformed_roman_numerals():
    labels = {"AI Act Article 5"}
    assert citation_valid("AI Act Article 5(1)(h)(xviii)", labels)
    for suffix in ("(civil)", "(mild)", "(iiii)", "(1)(civil)"):
        assert not citation_valid("AI Act Article 5" + suffix, labels)


def test_omitted_parent_cannot_cross_paragraphs_or_chunk_gaps():
    labels = {
        "AI Act Article 27": "1. Include:\n(a) first\n(b) second\n(c) third\n2. Other:\n(d) fourth",
        "AI Act Annex III(3)": "3. Education:\n(a) admissions\n(b) outcomes",
    }
    assert not citation_valid("AI Act Article 27(a)-(d)", labels)
    assert not citation_valid("AI Act Article 27(a)", labels)
    assert citation_valid("AI Act Article 27(1)(a)-(c)", labels)
    assert citation_valid("AI Act Article 27(2)(d)", labels)
    assert citation_valid("AI Act Annex III(3)(a)-(b)", labels)
    assert not citation_valid(
        "AI Act Annex III(3)(a)-(b)",
        {"AI Act Annex III(3)": "3. Education:\n(a) admissions\n4. Other:\n(b) work"},
    )
    assert not citation_valid(
        "AI Act Annex III(3)(a)",
        {"AI Act Annex III(3)": "4. Other:\n(a) work"},
    )
    gap_passages = [
        dict(_passage(0, "1. Factors:\n(a) first"), citation="AI Act Article 100"),
        dict(_passage(3, "(b) second\n(c) third"), citation="AI Act Article 100"),
    ]
    _, gap_labels = build_evidence([{"id": 0, "kind": "search", "output": {"passages": gap_passages}}])
    assert not citation_valid("AI Act Article 100(a)-(c)", gap_labels)
    assert not citation_valid("AI Act Article 100(1)(a)-(c)", gap_labels)
    assert citation_valid("AI Act Article 100(1)(a)", gap_labels)
    assert citation_valid("AI Act Article 100(b)-(c)", gap_labels)


def test_blank_lines_and_outer_newlines_preserve_parent_context():
    labels = {"AI Act Article 27": "1. First subparagraph.\n\nSecond subparagraph:\n(a) first"}
    assert citation_valid("AI Act Article 27(1)(a)", labels)

    passages = [
        dict(_passage(0, "1. Factors:\n(a) first\n"), citation="AI Act Article 100"),
        dict(_passage(1, "\n(b) second"), citation="AI Act Article 100"),
    ]
    _, joined = build_evidence([{"id": 0, "kind": "search", "output": {"passages": passages}}])
    assert citation_valid("AI Act Article 100(1)(b)", joined)
    assert citation_valid("AI Act Article 100(1)(a)-(b)", joined)

    passages[1]["id"] = "chunk:2"
    _, gapped = build_evidence([{"id": 0, "kind": "search", "output": {"passages": passages}}])
    assert not citation_valid("AI Act Article 100(1)(b)", gapped)


def test_mixed_depth_followups_resolve_against_deepest_matching_ancestor():
    labels = {
        "AI Act Article 27": "1. Include:\n(a) first:\n(i) sub1\n(ii) sub2\n(b) second\n2. Other.",
    }
    for cited in (
        "AI Act Article 27(1)(a) and (2)",
        "AI Act Article 27(1)(a)(i) and (b)",
        "AI Act Article 27(1)(a)(i) and (ii)",
        "AI Act Article 27(1)(a)(i), (b), and (2)",
    ):
        assert citation_valid(cited, labels), cited
    for cited in (
        "AI Act Article 27(1) and (a)",
        "AI Act Article 27(1)(a) and (iii)",
        "AI Act Article 27(1)(a) and (3)",
    ):
        assert not citation_valid(cited, labels), cited


def test_roman_numeral_ranges_expand_roman_not_alphabetically():
    roman_20 = (
        "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x",
        "xi", "xii", "xiii", "xiv", "xv", "xvi", "xvii", "xviii", "xix", "xx",
    )
    five = {"AI Act Article 5": "1. Prohibited:\n(a) first:\n" + "\n".join(
        f"({r}) item" for r in roman_20[:5])}
    for cited in (
        "AI Act Article 5(1)(a)(i)-(iii)",
        "AI Act Article 5(1)(a)(i)-(v)",
        "AI Act Article 5(1)(a)(ii)-(v)",
    ):
        assert citation_valid(cited, five), cited
    for cited in (
        "AI Act Article 5(1)(a)(i)-(vi)",
        "AI Act Article 5(1)(a)(v)-(i)",
        "AI Act Article 5(1)(a)(iii)-(i)",
    ):
        assert not citation_valid(cited, five), cited

    twenty = {"AI Act Article 5": "1. Prohibited:\n(a) first:\n" + "\n".join(
        f"({r}) item" for r in roman_20)}
    assert citation_valid("AI Act Article 5(1)(a)(i)-(xx)", twenty)
    missing_x = {"AI Act Article 5": "1. Prohibited:\n(a) first:\n" + "\n".join(
        f"({r}) item" for r in roman_20 if r != "x")}
    assert not citation_valid("AI Act Article 5(1)(a)(i)-(xx)", missing_x)

    # Single-char (i)-(v) directly under a numbered paragraph stays alphabetical, not Roman.
    alpha = {"AI Act Article 5": "1. List:\n" + "\n".join(
        f"({chr(c)}) item" for c in range(ord("a"), ord("w")))}
    assert citation_valid("AI Act Article 5(1)(i)-(v)", alpha)
    alpha_gap = {"AI Act Article 5": "1. List:\n(i) a\n(ii) b\n(iii) c\n(iv) d\n(v) e"}
    assert not citation_valid("AI Act Article 5(1)(i)-(v)", alpha_gap)


def test_spelled_out_paragraph_ranges_and_repeated_para_prefixes():
    labels = {"AI Act Article 27": "\n".join(f"{i}. Paragraph {i}." for i in range(1, 6))}
    for cited in (
        "AI Act Article 27, paragraphs 1-3",
        "AI Act Article 27, paragraphs 1–3",
        "AI Act Article 27, paragraphs 1, 3-5",
        "AI Act Article 27, para. 1 and para. 2",
        "AI Act Article 27, paragraph 1, para. 3-5",
    ):
        assert citation_valid(cited, labels), cited
    for cited in (
        "AI Act Article 27, paragraphs 1-6",
        "AI Act Article 27, paragraphs 3-1",
        "AI Act Article 27 1-3",
        "AI Act Article 27, 1-3",
    ):
        assert not citation_valid(cited, labels), cited


def test_bare_qualifier_suffix_validates_against_evidence_text():
    labels = {
        "AI Act Article 4": "Providers and deployers of AI systems shall take measures.",
        "AI Act Article 113": (
            "First subparagraph.\nSecond subparagraph.\nHowever:\n(a) one\n(b) two"
        ),
        "AI Act Article 27": "1. First paragraph.\n2. Second paragraph.",
        "AI Act Article 5": "‘Quoted provision.’",
        "AI Act Article 1": "   ",
        "fine_calculator": "Fine tiers.",
    }
    # Unclosed or unanchored bare text cannot reliably prove end-of-provision or subparagraph ordinals.
    for qualifier in (", last sentence", ", first subparagraph", ", second subparagraph",
                      ", third subparagraph"):
        assert not citation_valid("AI Act Article 4" + qualifier, labels), qualifier
        assert not citation_valid("AI Act Article 113" + qualifier, labels), qualifier
        assert citation_label("AI Act Article 4" + qualifier, set(labels)) == "AI Act Article 4"
    assert citation_label("AI Act Article 5, last sentence", labels) == "AI Act Article 5"
    assert not citation_valid("AI Act Article 27, first subparagraph", labels)
    assert not citation_valid("AI Act Article 27, second subparagraph", labels)
    assert not citation_valid("AI Act Article 1, last sentence", labels)
    assert not citation_valid("AI Act Article 1, first subparagraph", labels)
    assert not citation_valid("fine_calculator, last sentence", labels)
    assert not citation_valid("fine_calculator, last sentence", set(labels))
    assert not citation_valid("AI Act Article 4, other words", labels)
    assert not citation_valid("AI Act Article 4, paragraph 9, last sentence", labels)


def test_trailing_qualifier_validates_within_resolved_paragraph():
    single = {"AI Act Article 27": "1. Only sentence."}
    assert citation_valid("AI Act Article 27(1), first subparagraph", single)
    assert not citation_valid("AI Act Article 27(1), last sentence", single)
    assert not citation_valid("AI Act Article 27(1), second subparagraph", single)
    assert not citation_valid("AI Act Article 27(1), third subparagraph", single)

    multi = {
        "AI Act Article 27": (
            "1. Only sentence.\n"
            "2. First subparagraph:\n(a) item one\n(b) item two\n"
            "Second subparagraph.\nThird subparagraph."
        )
    }
    assert citation_valid("AI Act Article 27(1), last sentence", multi)
    assert not citation_valid("AI Act Article 27(1), second subparagraph", multi)
    assert citation_valid("AI Act Article 27(2), first subparagraph", multi)
    assert citation_valid("AI Act Article 27(2), second subparagraph", multi)
    assert citation_valid("AI Act Article 27(2), third subparagraph", multi)
    assert citation_valid("AI Act Article 27(2)(a), last sentence", multi)
    assert not citation_valid("AI Act Article 27(2), last sentence", multi)
    assert not citation_valid("AI Act Article 27(2)(a), first subparagraph", multi)
    assert not citation_valid("AI Act Article 27(1)-(2), first subparagraph", multi)


def test_disconnected_fragments_cannot_pool_markers():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    by_id = {c.id: c.to_payload() for c in load_corpus(get_settings().raw_dir)}
    gapped = [by_id["ai_act:article-99:2"], by_id["ai_act:article-99:4"]]
    _, gap_labels = build_evidence([{"id": 0, "kind": "search", "output": {"passages": gapped}}])
    assert not citation_valid("AI Act Article 99(7)-(8)", gap_labels)
    assert not citation_valid("AI Act Article 99(7), (8)", gap_labels)
    assert citation_valid("AI Act Article 99(7)", gap_labels)
    assert citation_valid("AI Act Article 99(8)", gap_labels)

    contiguous = [by_id["ai_act:article-99:2"], by_id["ai_act:article-99:3"],
                  by_id["ai_act:article-99:4"]]
    _, full_labels = build_evidence(
        [{"id": 0, "kind": "search", "output": {"passages": contiguous}}]
    )
    assert citation_valid("AI Act Article 99(7)-(8)", full_labels)


def test_duplicated_embedded_parent_is_rejected():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    chunk = next(c for c in load_corpus(get_settings().raw_dir) if c.id == "ai_act:annex-iii-3:0")
    labels = {chunk.citation: chunk.text}
    assert citation_valid("AI Act Annex III(3)(a)", labels)
    assert not citation_valid("AI Act Annex III(3)(3)(a)", labels)
    assert not citation_valid("AI Act Annex III(3)(3)(a)", set(labels))
    assert not citation_valid("AI Act Annex III(3)(3)", labels)
    assert not citation_valid("AI Act Annex III(3), paragraph 3(a)", labels)

    continuation = {"AI Act Annex III(3)": "(a) admissions\n(b) outcomes"}
    assert citation_valid("AI Act Annex III(3)(a)", continuation)
    assert not citation_valid("AI Act Annex III(3)(3)(a)", continuation)

    nested = {"AI Act Article 5(1)(h)": "(h) heading:\n(i) first\n(ii) second"}
    assert citation_valid("AI Act Article 5(1)(h)(ii)", nested)
    assert not citation_valid("AI Act Article 5(1)(h)(h)(ii)", nested)
    assert not citation_valid("AI Act Article 5(1)(h)(1)(h)(ii)", nested)


def test_closing_quoted_amendment_restores_enclosing_parent():
    labels = {
        "AI Act Article 99": "1. Amend:\n(a) Replace:\n‘2. New text.’\n(b) Delete.",
    }
    assert citation_valid("AI Act Article 99(1)(a)", labels)
    assert citation_valid("AI Act Article 99(1)(b)", labels)
    assert citation_valid("AI Act Article 99(2)", labels)
    assert not citation_valid("AI Act Article 99(b)", labels)
    assert not citation_valid("AI Act Article 99(2)(b)", labels)

    multiline = {
        "AI Act Article 99": (
            "1. Amend:\n(a) Replace:\n‘2. Systems called ‘AI’:\n(i) sub item.’\n(b) Delete."
        ),
    }
    assert citation_valid("AI Act Article 99(1)(b)", multiline)
    assert citation_valid("AI Act Article 99(2)(i)", multiline)
    assert not citation_valid("AI Act Article 99(b)", multiline)


def test_compound_followup_shorthand_inherits_matching_ancestor():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    by_id = {c.id: c.to_payload() for c in load_corpus(get_settings().raw_dir)}
    chunks = [by_id[f"ai_act:article-5:{i}"] for i in range(3)]
    _, labels = build_evidence([{"id": 0, "kind": "search", "output": {"passages": chunks}}])
    assert citation_valid("AI Act Article 5(1)(c)(i) and (h)(ii)", labels)
    assert citation_valid("AI Act Article 5(1)(c)(i)-(ii) and (h)(i)-(ii)", labels)
    assert not citation_valid("AI Act Article 5(1)(c)(i) and (h)(iii)", labels)

    ambiguous = {
        "AI Act Article 5": (
            "1. List:\n(c) first:\n(i) sub1\n(i) letter i:\n(i) sub1\n(ii) sub2\n2. Two:\n(b) b"
        )
    }
    assert citation_valid("AI Act Article 5(1)(c)(i) and (i)(ii)", ambiguous)
    assert citation_valid("AI Act Article 5(1)(c)(i) and (2)(b)", ambiguous)
    assert not citation_valid("AI Act Article 5(1) and (c)(i)", ambiguous)


def test_suffixed_ranges_expand_common_prefix_alphabetic_suffixes():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    by_id = {c.id: c for c in load_corpus(get_settings().raw_dir)}
    amend8 = by_id["omnibus:amendment-8:0"]
    labels8 = {amend8.citation: amend8.text}
    assert citation_valid("Omnibus Art. 1(8) → Article 6, paragraphs 1a–1c", labels8)
    assert citation_valid("Omnibus Art. 1(8) → Article 6(1a)-(1c)", labels8)
    assert not citation_valid("Omnibus Art. 1(8) → Article 6, paragraphs 1c–1a", labels8)
    assert not citation_valid("Omnibus Art. 1(8) → Article 6, paragraphs 1a–1d", labels8)
    assert not citation_valid("Omnibus Art. 1(8) → Article 6, paragraphs 1a–2c", labels8)
    assert not citation_valid("Omnibus Art. 1(8) → Article 6, paragraphs 1–1c", labels8)

    amend7 = by_id["omnibus:amendment-7:0"]
    assert citation_valid("Omnibus Art. 1(7) → Article 5(ba)-(bb)", {amend7.citation: amend7.text})


def test_paragraph_keyword_requires_leading_separator():
    labels = {"AI Act Article 27": "1. Text.\n2. More."}
    assert citation_valid("AI Act Article 27, paragraph 1", labels)
    assert citation_valid("AI Act Article 27 paragraph 1", labels)
    for bad in ("AI Act Article 27paragraph 1", "AI Act Article 27para. 1",
                "AI Act Article 27paragraphs 1-2", "AI Act Article 27,paragraph 1"):
        assert not citation_valid(bad, labels), bad
        assert not citation_valid(bad, set(labels)), bad


def test_last_sentence_requires_visible_closing_boundary():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    by_id = {c.id: c.to_payload() for c in load_corpus(get_settings().raw_dir)}

    def ev(*cids):
        return build_evidence([{"id": 0, "kind": "search", "output": {
            "passages": [by_id[cid] for cid in cids]}}])[1]

    chunk6 = by_id["ai_act:article-5:6"]
    assert not citation_valid("AI Act Article 5(3), last sentence", {chunk6["citation"]: chunk6["text"]})
    assert not citation_valid("AI Act Article 5(3), last sentence", ev("ai_act:article-5:6"))
    assert not citation_valid(
        "AI Act Article 5(3), last sentence", ev("ai_act:article-5:6", "ai_act:article-5:7")
    )
    assert not citation_valid(
        "AI Act Article 5(3), last sentence", ev("ai_act:article-5:6", "ai_act:article-5:8")
    )
    assert citation_valid(
        "AI Act Article 5(3), last sentence",
        ev("ai_act:article-5:6", "ai_act:article-5:7", "ai_act:article-5:8"),
    )
    assert citation_valid("AI Act Article 6, paragraph 3, last sentence", ev("ai_act:article-6:1"))
    assert citation_valid("AI Act Article 27(1), last sentence", {"AI Act Article 27": "‘1. Complete.’"})


def test_orphaned_continuations_do_not_become_article_subparagraphs():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    by_id = {c.id: c.to_payload() for c in load_corpus(get_settings().raw_dir)}
    chunk5 = by_id["ai_act:article-26:5"]
    _, labels5 = build_evidence([{"id": 0, "kind": "search", "output": {"passages": [chunk5]}}])
    for evidence in (labels5, {chunk5["citation"]: chunk5["text"]}):
        assert not citation_valid("AI Act Article 26, first subparagraph", evidence)
        assert not citation_valid("AI Act Article 26, third subparagraph", evidence)

    chunk4 = by_id["ai_act:article-26:4"]
    _, labels4 = build_evidence([{"id": 0, "kind": "search", "output": {"passages": [chunk4]}}])
    assert citation_valid("AI Act Article 26(10), second subparagraph", labels4)


def test_article_headings_reset_and_isolate_scopes():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    by_id = {c.id: c for c in load_corpus(get_settings().raw_dir)}
    chunk8 = by_id["omnibus:amendment-32:8"]
    labels = {chunk8.citation: chunk8.text}
    assert not citation_valid(f"{chunk8.citation}(8)(a)", labels)
    assert not citation_valid(f"{chunk8.citation}(8) and (1)", labels)
    assert citation_valid(f"{chunk8.citation}(8)", labels)
    assert citation_valid(f"{chunk8.citation}(8), last sentence", labels)
    assert citation_valid(f"{chunk8.citation}(a)-(c)", labels)
    assert citation_valid(f"{chunk8.citation}(1)", labels)


def test_amendment_instructions_and_quoted_replacements_isolate_scopes():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    by_id = {c.id: c for c in load_corpus(get_settings().raw_dir)}
    amend40 = by_id["omnibus:amendment-40:0"]
    labels = {amend40.citation: amend40.text}
    assert not citation_valid(f"{amend40.citation}(a)-(d)", labels)
    assert not citation_valid(f"{amend40.citation}(b), (d)", labels)
    assert citation_valid(f"{amend40.citation}(a)-(c)", labels)
    assert citation_valid(f"{amend40.citation}(c)(i)-(ii)", labels)
    assert citation_valid(f"{amend40.citation}(d)", labels)


def test_embedded_parent_fallback_rejects_conflicting_explicit_parent():
    for text in ("4. Other.", "4. Other.\n5. Next.", "‘4. Other.’"):
        assert not citation_valid("AI Act Annex III(3), last sentence", {"AI Act Annex III(3)": text})
    assert citation_valid(
        "AI Act Annex III(3), last sentence",
        {"AI Act Annex III(3)": "3. Education.\n4. Other."},
    )
    assert not citation_valid(
        "AI Act Article 5(1)(h), last sentence",
        {"AI Act Article 5(1)(h)": "(g) other.\n(j) next."},
    )
    assert citation_valid(
        "AI Act Article 5(1)(h)(i), last sentence",
        {"AI Act Article 5(1)(h)": "(i) first\n(ii) second"},
    )


def test_decimal_subpoints_act_as_parents():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    by_id = {c.id: c for c in load_corpus(get_settings().raw_dir)}
    chunk0 = by_id["ai_act:annex-vii-4:0"]
    assert not citation_valid("AI Act Annex VII(4)(a)", {chunk0.citation: chunk0.text})
    assert not citation_valid("AI Act Annex VII(4), last sentence", {chunk0.citation: chunk0.text})

    annex_labels = {"AI Act Annex VII": chunk0.text}
    assert citation_valid("AI Act Annex VII(4.2)(a)", annex_labels)
    assert citation_valid("AI Act Annex VII(4.2)(a)-(c)", annex_labels)
    assert citation_valid("AI Act Annex VII(4.1)-(4.4)", annex_labels)
    assert citation_valid("AI Act Annex VII(4.2), last sentence", annex_labels)


def test_artificial_chunk_breaks_do_not_inflate_subparagraphs():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    by_id = {c.id: c.to_payload() for c in load_corpus(get_settings().raw_dir)}
    recital53 = [by_id[f"ai_act:recital-53:{i}"] for i in range(4)]
    _, labels = build_evidence([{"id": 0, "kind": "search", "output": {"passages": recital53}}])
    assert not citation_valid("AI Act Recital 53, third subparagraph", labels)
    assert not citation_valid(
        "AI Act Recital 53, third subparagraph",
        {"AI Act Recital 53": "\n".join(c["text"] for c in recital53)},
    )

    split_para = [
        dict(_passage(0, "1. First part of a long sentence."), citation="AI Act Article 99"),
        dict(_passage(1, "Second part of the same paragraph."), citation="AI Act Article 99"),
    ]
    _, split_labels = build_evidence([{"id": 0, "kind": "search", "output": {"passages": split_para}}])
    assert citation_valid("AI Act Article 99(1), first subparagraph", split_labels)
    assert not citation_valid("AI Act Article 99(1), second subparagraph", split_labels)


def test_inline_quoted_terms_preserve_enclosing_parent():
    for quote_open, quote_close in (("‘", "’"), ("'", "'")):
        labels = {
            "AI Act Article 3": (
                f"1. Scope.\n{quote_open}AI system{quote_close} means any of the following:\n"
                "(a) software."
            ),
        }
        assert citation_valid("AI Act Article 3(1)(a)", labels)
        assert not citation_valid("AI Act Article 3(a)", labels)

    two_terms = {
        "AI Act Article 3": "1. Scope.\n‘AI system’ means ‘software’:\n(a) tool.",
    }
    assert citation_valid("AI Act Article 3(1)(a)", two_terms)
    assert not citation_valid("AI Act Article 3(a)", two_terms)


def test_straight_quoted_amendments_restore_enclosing_parent():
    labels = {
        "AI Act Article 99": "1. Amend:\n(a) Replace:\n'2. New text.'\n(b) Delete.",
    }
    assert citation_valid("AI Act Article 99(1)(a)", labels)
    assert citation_valid("AI Act Article 99(1)(b)", labels)
    assert citation_valid("AI Act Article 99(1)(a)-(b)", labels)
    assert citation_valid("AI Act Article 99(2)", labels)
    assert not citation_valid("AI Act Article 99(2)(b)", labels)
    assert not citation_valid("AI Act Article 99(b)", labels)
    assert not citation_valid("AI Act Article 99(1)-(2)", labels)

    multiline = {
        "AI Act Article 99": (
            "1. Amend:\n(a) Replace:\n'2. Systems called 'AI':\n(i) sub item.'\n(b) Delete."
        ),
    }
    assert citation_valid("AI Act Article 99(1)(b)", multiline)
    assert citation_valid("AI Act Article 99(2)(i)", multiline)
    assert not citation_valid("AI Act Article 99(2)(b)", multiline)


def test_repeated_range_parents_accepted_when_prefixes_match():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    by_id = {c.id: c.to_payload() for c in load_corpus(get_settings().raw_dir)}
    chunk0 = by_id["ai_act:article-27:0"]
    labels27 = {chunk0["citation"]: chunk0["text"]}
    assert citation_valid("AI Act Article 27(1)(a)–(1)(c)", labels27)
    assert citation_valid("AI Act Article 27(1)(a)-(1)(c)", labels27)
    assert citation_valid("AI Act Article 27(1)(a)–(1)(c)", set(labels27))
    assert not citation_valid("AI Act Article 27(1)(a)–(2)(c)", labels27)
    assert not citation_valid("AI Act Article 27(1)(a)–(1)(g)", labels27)

    chunks5 = [by_id[f"ai_act:article-5:{i}"] for i in range(3)]
    _, labels5 = build_evidence([{"id": 0, "kind": "search", "output": {"passages": chunks5}}])
    assert citation_valid("AI Act Article 5(1)(c)(i)–(1)(c)(ii)", labels5)
    assert citation_valid("AI Act Article 5(1)(c)(i)–(c)(ii)", labels5)
    assert not citation_valid("AI Act Article 5(1)(c)(i)–(1)(h)(ii)", labels5)

    annex3 = {"AI Act Annex III(3)": "3. Education:\n(a) admissions\n(b) outcomes"}
    assert citation_valid("AI Act Annex III(3)(a)–(3)(b)", annex3)
    assert not citation_valid("AI Act Annex III(3)(a)–(4)(b)", annex3)


def test_evidence_keeps_display_and_citable_text_in_subtask_order():
    base = {"id": "a", "citation": "Article A", "title": "Scope", "text": "first",
            "doc_type": "article", "weak": True}
    amendment = {**base, "id": "b", "title": "Amending title", "text": "second",
                 "doc_type": "amendment", "linked": True, "weak": False}
    results = [
        {"id": 3, "kind": "fine", "output": {"explanation": "new cap"}},
        {"id": 1, "kind": "search", "output": {"passages": [amendment, base, base]}},
        {"id": 0, "kind": "search", "query": "prior rules", "error": "unavailable"},
        {"id": 2, "kind": "fine", "output": {"cap_eur": 25}},
    ]
    text, labels = build_evidence(results)
    assert text.split("\n\n") == [
        "(subtask 'prior rules' failed: unavailable)",
        "[Article A] (Scope) (low relevance)\nfirst", "[Article A]\nsecond",
        '[fine_calculator] {"cap_eur": 25}', "[fine_calculator] new cap",
    ]
    assert labels == {"Article A": "\nfirst\nsecond",
                      "fine_calculator": '\n{"cap_eur": 25}\nnew cap'}


def _passage(i, text='evidence'):
    return {'id': f'chunk:{i}', 'citation': f'Article {i}', 'doc_type': 'article', 'text': text}


def test_writer_receives_configured_passage_count(monkeypatch):
    from aiact.config import get_settings
    monkeypatch.setattr(get_settings(), 'rerank_k', 6)
    passages = [_passage(i) for i in range(6)]
    text, labels = build_evidence([{'id': 0, 'kind': 'search', 'output': {'passages': passages}}])
    assert len(labels) == 6 and 'Article 5' in text


def test_evidence_has_context_budget_and_prefers_latest_round(monkeypatch):
    from aiact.config import get_settings
    monkeypatch.setattr(get_settings(), 'llm_num_ctx', 8192)
    results = [{'id': i, 'round': i // 4, 'kind': 'search', 'output': {'passages': [
        {**_passage(i * 5 + j, 'word ' * 300)} for j in range(5)]}} for i in range(12)]
    text, labels = build_evidence(results)
    assert len(text) <= (8192 - 2 * 2048 - 1536) * 3
    assert 'Article 55' in labels  # highest-ranked evidence from the latest round
    assert 'Article 0' not in labels
    assert all(value.strip() in text for value in labels.values())


def test_near_context_limit_is_logged(caplog):
    from aiact.llm import CallStats, _record
    _record(CallStats('text', 'text', 0, prompt_tokens=8000))
    assert 'context' in caplog.text.lower() and '8000' in caplog.text


def test_evidence_keeps_pair_at_fifth_position(monkeypatch):
    from aiact.config import get_settings
    monkeypatch.setattr(get_settings(), 'rerank_k', 5)
    passages = [_passage(i) for i in range(3)] + [
        _passage(10, 'Conditions:'), _passage(11, '(a) an exception')]
    _, labels = build_evidence([{'id': 0, 'kind': 'search', 'output': {'passages': passages}}])
    assert 'Article 10' in labels and 'Article 11' in labels
    monkeypatch.setattr(get_settings(), 'llm_num_ctx', 5660)  # only 84 evidence characters
    _, labels = build_evidence([{'id': 0, 'kind': 'search', 'output': {'passages': passages}}])
    assert ('Article 10' in labels) == ('Article 11' in labels)


def test_evidence_budget_by_mode_defaults_and_flag(monkeypatch):
    from aiact.config import Settings, get_settings
    from aiact.evidence import evidence_budget_chars

    s = get_settings()
    assert Settings(_env_file=None).evidence_budget_by_mode is False
    assert evidence_budget_chars() == 7680
    assert evidence_budget_chars(grounded=False) == 7680
    assert evidence_budget_chars(grounded=True) == 7680

    monkeypatch.setenv("EVIDENCE_BUDGET_BY_MODE", "true")
    assert Settings(_env_file=None).evidence_budget_by_mode is True

    monkeypatch.setattr(s, "evidence_budget_by_mode", True)
    free_text_budget = evidence_budget_chars(grounded=False)
    claims_budget = evidence_budget_chars(grounded=True)
    assert free_text_budget == 13824
    assert claims_budget == 7680
    assert free_text_budget > claims_budget
    assert evidence_budget_chars() == 13824  # quote_claims defaults to False

    monkeypatch.setattr(s, "quote_claims", True)
    assert evidence_budget_chars() == 7680
    assert evidence_budget_chars(grounded=False) == 13824


async def test_synthesizer_and_verifier_share_mode_evidence(monkeypatch):
    from aiact.config import get_settings
    from aiact.graph import main_graph
    from aiact.graph.state import Verdict

    s = get_settings()
    monkeypatch.setattr(s, "evidence_budget_by_mode", True)
    monkeypatch.setattr(s, "quote_claims", True)  # state["grounded"]=False overrides this

    results = [{'id': i, 'round': 0, 'kind': 'search', 'output': {
        'passages': [{**_passage(i * 5 + j, 'word ' * 300)} for j in range(5)]}} for i in range(2)]
    claims_text, _ = build_evidence(results, grounded=True)
    free_text, _ = build_evidence(results, grounded=False)
    assert len(free_text) > len(claims_text)

    seen_prompts = []

    class FakeLLM:
        async def text(self, system, user, **kwargs):
            seen_prompts.append(user)
            return "Answer [Article 9]."

        async def structured(self, system, user, schema, **kwargs):
            seen_prompts.append(user)
            return Verdict(grounded=True)

    monkeypatch.setattr(main_graph, "get_llm", lambda: FakeLLM())
    state = {"question": "What applies?", "today": "2026-08-02", "results": results, "grounded": False}
    synth = await main_graph.synthesizer(state)
    await main_graph.verifier({**state, **synth})

    assert f"EVIDENCE:\n{free_text}" in seen_prompts[0]
    assert f"EVIDENCE:\n{free_text}\n\nANSWER:" in seen_prompts[1]


def test_amendment_has_parent_priority_across_searches_and_rounds(monkeypatch):
    from aiact import evidence

    base = dict(_passage(1), source="ai_act", ref="Article 31")
    change = dict(_passage(2), source="omnibus", doc_type="amendment",
                  amends=["Article 31"], linked=True)
    results = [
        {"id": 0, "kind": "search", "output": {"passages": [change]}},
        {"id": 1, "round": 1, "kind": "search", "output": {"passages": [base, _passage(3)]}},
    ]
    cost = len(evidence.build_evidence([results[0]])[0]) + 2
    for slots, expected in [(2, {"chunk:1", "chunk:2"}), (1, {"chunk:2"}), (0, set())]:
        monkeypatch.setattr(evidence, "evidence_budget_chars", lambda n=slots: n * cost)
        assert evidence.shown_passage_ids(results) == expected
        assert evidence.shown_passage_ids(results[::-1]) == expected
    monkeypatch.setattr(evidence, "evidence_budget_chars", lambda: cost)
    # Legacy replay checks the original evidence, including stale provisions.
    assert set(build_evidence(results, pair_amendments=False)[1]) == {"Article 1"}


def test_amendments_are_charged_once_and_partial_links_cannot_expose_base(monkeypatch):
    from aiact import evidence

    bases = [dict(_passage(i), source="ai_act", ref="Annex VIII") for i in (0, 1)]
    changes = [dict(_passage(i), source="omnibus", doc_type="amendment",
                    amends=["Annex VIII"], linked=True) for i in (2, 3)]
    result = {"id": 0, "kind": "search", "output": {"passages": bases + changes}}
    text, labels = build_evidence([result, dict(result, id=1)])
    assert len(labels) == 4 and text.count("evidence") == 4
    monkeypatch.setattr(evidence, "MAX_LINKED_PER_SEARCH", 1)
    assert evidence.shown_passage_ids([result]) == {"chunk:2"}


def test_standalone_lead_in_does_not_block_linked_amendment_continuation(monkeypatch):
    from aiact import evidence
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    chunks = {c.id: c.to_payload() for c in load_corpus(get_settings().raw_dir)}
    for article, point, part in [(57, 22, 1), (75, 31, 0), (75, 31, 3)]:
        base = chunks[f"ai_act:article-{article}:0"]
        pair = [chunks[f"omnibus:amendment-{point}:{i}"] for i in (part, part + 1)]
        assert pair[0]["text"].rstrip().endswith(":")
        linked = [base, *(dict(p, linked=True) for p in pair)]
        for linked_id in (0, 1):
            full = {"id": linked_id, "kind": "search", "output": {"passages": linked}}
            alone = {"id": 1 - linked_id, "kind": "search", "output": {"passages": [pair[0]]}}
            expected = build_evidence([full])
            size = len(expected[0]) + 2
            lead_size = len(build_evidence([alone])[0]) + 2
            with monkeypatch.context() as patch:
                # Just enough space for each block exactly once, in source order.
                patch.setattr(evidence, "evidence_budget_chars", lambda budget=size: budget)
                assert build_evidence([full, alone]) == build_evidence([alone, full]) == expected
                patch.setattr(evidence, "evidence_budget_chars", lambda budget=size: budget - 1)
                assert evidence.shown_passage_ids([full, alone]) == {p["id"] for p in pair}
                patch.setattr(evidence, "evidence_budget_chars", lambda budget=lead_size: budget)
                assert not evidence.shown_passage_ids([full, alone])

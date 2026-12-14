"""Offline schema, regex, reference, and triage checks for eval/generated/gen-*.yaml."""

import re
from datetime import date
from pathlib import Path

import pytest

from aiact.graph.main_graph import validate_plan
from aiact.graph.state import Subtask
from aiact.ingest.parse import load_corpus
from aiact.scoring import ref_match, score_row
from aiact.tools.deadlines import DeadlineInput
from aiact.tools.fines import FineInput

ROOT = Path(__file__).resolve().parents[1]
GEN_DIR = ROOT / "eval/generated"
GENERATED_FILES = [
    (GEN_DIR / "gen-sample.yaml", 10),
    (GEN_DIR / "gen-A.yaml", 50),
    (GEN_DIR / "gen-B.yaml", 48),
    (GEN_DIR / "gen-C.yaml", 43),
]
DROPPED_IDS = {"g233", "g234", "g305", "g307", "g312", "g318", "g321", "g323", "g324"}


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "eval"))
    import run_eval

    return run_eval


def test_generated_questions_schema_and_triage(runner):
    dev_date, dev = runner.load()
    valid_categories = {d["category"] for d in dev}
    labels = {chunk.citation for chunk in load_corpus(ROOT / "data/raw")}
    required = {"id", "stratum", "category", "question", "in_scope", "expected_refs", "facts", "tools"}
    optional = {"forbidden", "min_fact_groups"}
    schemas = {"fine_calculator": FineInput, "deadline_calculator": DeadlineInput}

    all_ids: list[str] = []
    for path, expected_count in GENERATED_FILES:
        as_of, qs = runner.load(path)
        assert as_of == dev_date == "2026-12-08", path.name
        assert len(qs) == expected_count, path.name
        file_ids = [q["id"] for q in qs]
        assert len(file_ids) == len(set(file_ids)), path.name
        all_ids.extend(file_ids)

        for q in qs:
            qid = q["id"]
            assert qid not in DROPPED_IDS, qid
            assert required <= q.keys() <= required | optional, qid
            assert q["stratum"] == "claude", qid
            assert q["category"] in valid_categories, qid
            assert isinstance(q["question"], str) and q["question"].strip(), qid
            assert q["in_scope"] is (q["category"] != "out_of_scope"), qid

            for field in ("expected_refs", "facts", "tools"):
                assert isinstance(q[field], list), (qid, field)
            assert bool(q["expected_refs"]) == bool(q["facts"]) == q["in_scope"], qid

            for ref in q["expected_refs"]:
                assert any(ref_match(ref, label) for label in labels), (qid, ref)

            if "min_fact_groups" in q:
                assert 1 <= q["min_fact_groups"] <= len(q["facts"]), qid

            for group in q["facts"]:
                assert isinstance(group, list) and group, qid
                for fact in group:
                    assert isinstance(fact, str) and fact.strip(), (qid, fact)
                    if fact.startswith("re:"):
                        re.compile(fact[3:], re.I)
                    elif fact.startswith("date:"):
                        date.fromisoformat(fact[5:])
                    elif fact.startswith("eur:"):
                        assert float(fact[4:]) >= 0, (qid, fact)

            if "forbidden" in q:
                assert isinstance(q["forbidden"], list), qid
                for pattern in q["forbidden"]:
                    assert isinstance(pattern, str) and pattern.strip(), (qid, pattern)
                    assert not pattern.startswith(("re:", "eur:", "date:")), (qid, pattern)
                    re.compile(pattern, re.I)

            for call in q["tools"]:
                assert q["in_scope"], qid
                schema = schemas[call["tool"]]
                args = {k: v for k, v in call.items() if k != "tool"}
                if schema is FineInput and not args:
                    assert q["category"] == "missing_facts", qid
                else:
                    assert args.keys() <= schema.model_fields.keys(), (qid, call)
                    schema.model_validate(args)

    assert len(all_ids) == len(set(all_ids)) == 151
    assert DROPPED_IDS.isdisjoint(all_ids)


@pytest.mark.parametrize(("filename", "qid", "answer", "correct"), [
    # gen-sample.yaml g03
    (
        "gen-sample.yaml",
        "g03",
        "Inform workers’ representatives and retain logs for at least six months.",
        False,
    ),
    (
        "gen-sample.yaml",
        "g03",
        "Inform workers’ representatives and the affected workers, and retain logs for at least six months.",
        True,
    ),
    # gen-sample.yaml g06 (including isolated polarity/forbidden checks and negated forbidden phrase)
    (
        "gen-sample.yaml",
        "g06",
        "No, the Digital Omnibus replaced Article 4; you must support AI literacy and are not required to guarantee a specific level.",
        True,
    ),
    (
        "gen-sample.yaml",
        "g06",
        "It is no longer true that you must guarantee a sufficient level of AI literacy; you must take measures to support AI literacy.",
        True,
    ),
    (
        "gen-sample.yaml",
        "g06",
        "The law changed. You must still ensure that every employee reaches a sufficient level and support their AI literacy.",
        False,
    ),
    (
        "gen-sample.yaml",
        "g06",
        "The law changed. You should support AI literacy so staff reach a sufficient level.",
        False,
    ),
    (
        "gen-sample.yaml",
        "g06",
        "Yes, you are not required to guarantee any specific level and must support AI literacy.",
        False,
    ),
    (
        "gen-sample.yaml",
        "g06",
        "You are not required to guarantee a specific level and must support AI literacy. You must still guarantee a sufficient level.",
        False,
    ),
    (
        "gen-sample.yaml",
        "g06",
        "No. You must support AI literacy without having to guarantee a specific level",
        True,
    ),
    # gen-A.yaml g101
    (
        "gen-A.yaml",
        "g101",
        "Use Annex VII with a notified body, not self-assessment.",
        False,
    ),
    (
        "gen-A.yaml",
        "g101",
        "Follow internal control under Annex VI; a notified body is not required.",
        True,
    ),
    (
        "gen-A.yaml",
        "g101",
        "Use internal control under Annex VI. A notified body need not be involved",
        True,
    ),
    # gen-A.yaml g102
    (
        "gen-A.yaml",
        "g102",
        "With no harmonised standards or common specifications, a notified body is required under Annex VII.",
        True,
    ),
    (
        "gen-A.yaml",
        "g102",
        "Because harmonised standards are not available, you can self-assess instead without Annex VII or a notified body.",
        False,
    ),
    (
        "gen-A.yaml",
        "g102",
        "Without harmonised standards or common specifications, the provider shall follow the conformity assessment procedure set out in Annex VII, with a notified body",
        True,
    ),
    # gen-A.yaml g103
    (
        "gen-A.yaml",
        "g103",
        "It is a preparatory task. Keep a record of the assessment but no registration is needed.",
        False,
    ),
    (
        "gen-A.yaml",
        "g103",
        "It is a narrow procedural task. Document the assessment and register the system in the EU database under Article 49(2).",
        True,
    ),
    # gen-A.yaml g104
    (
        "gen-A.yaml",
        "g104",
        "Profiling is always exempt for preparatory tasks.",
        False,
    ),
    (
        "gen-A.yaml",
        "g104",
        "No, profiling of natural persons is always considered high-risk.",
        True,
    ),
    (
        "gen-A.yaml",
        "g104",
        "Profiling is always exempt from high-risk classification",
        False,
    ),
    # gen-A.yaml g106
    (
        "gen-A.yaml",
        "g106",
        "Recall the system and immediately notify both the competent national authorities and the provider.",
        True,
    ),
    # gen-A.yaml g107
    (
        "gen-A.yaml",
        "g107",
        "You become the provider. The developer remains a provider but no longer needs to cooperate.",
        False,
    ),
    (
        "gen-A.yaml",
        "g107",
        "You become the provider. The original developer is no longer considered the provider and must closely cooperate with you.",
        True,
    ),
    (
        "gen-A.yaml",
        "g107",
        "You become the provider. The original developer ceases to be the provider but must still cooperate",
        True,
    ),
    # gen-A.yaml g110
    (
        "gen-A.yaml",
        "g110",
        "Section B. Only Articles 16(1), 60a and 102 to 112 apply.",
        False,
    ),
    (
        "gen-A.yaml",
        "g110",
        "Section B. Only Article 6(1), Article 60a and Articles 102 to 112 apply.",
        True,
    ),
    # gen-A.yaml g111
    (
        "gen-A.yaml",
        "g111",
        "It is not a safety component because it only reduces waiting times and failure would not endanger health and safety.",
        True,
    ),
    # gen-A.yaml g112
    (
        "gen-A.yaml",
        "g112",
        "It is not exempt and qualifies as high-risk even though no health or safety risks are involved.",
        False,
    ),
    (
        "gen-A.yaml",
        "g112",
        "It is not considered high-risk because third-party assessment is only for radio spectrum, not health and safety.",
        True,
    ),
    # gen-A.yaml g113 (including isolated polarity/forbidden checks and allowed 'may not')
    (
        "gen-A.yaml",
        "g113",
        "No, it is no longer true that only SMEs can use the simplified technical documentation form; SMCs may now use the simplified form too.",
        True,
    ),
    (
        "gen-A.yaml",
        "g113",
        "No. SMCs can use the simplified form. SMCs may not skip the Annex IV elements.",
        True,
    ),
    (
        "gen-A.yaml",
        "g113",
        "Yes, SMCs may now use the simplified form.",
        False,
    ),
    (
        "gen-A.yaml",
        "g113",
        "No, SMCs may use the simplified form, though it remains true that only SMEs can use it.",
        False,
    ),
    (
        "gen-A.yaml",
        "g113",
        "No, a simplified form exists, but SMCs cannot use the simplified form.",
        False,
    ),
    (
        "gen-A.yaml",
        "g113",
        "SMCs have a simplified technical documentation form under discussion.",
        False,
    ),
    (
        "gen-A.yaml",
        "g113",
        "No. SMCs may also provide the elements of the technical documentation specified in Annex IV in a simplified manner",
        True,
    ),
    # gen-A.yaml g114
    (
        "gen-A.yaml",
        "g114",
        "It is incorrect that only micro-enterprises may simplify. Independent SMEs may do so for certain elements proportionate to their size.",
        True,
    ),
    (
        "gen-A.yaml",
        "g114",
        "Only micro-enterprises may simplify their QMS.",
        False,
    ),
    # gen-A.yaml g115
    (
        "gen-A.yaml",
        "g115",
        "You are not exempt from a FRIA but can cross-reference the DPIA.",
        True,
    ),
    (
        "gen-A.yaml",
        "g115",
        "You are exempt from a FRIA once you cross-reference a DPIA.",
        False,
    ),
    (
        "gen-A.yaml",
        "g115",
        "A FRIA is still required. A DPIA does not make you exempt from a FRIA but you can cross-reference its relevant sections",
        True,
    ),
    # gen-A.yaml g116
    (
        "gen-A.yaml",
        "g116",
        "Yes, Article 4a permits strictly necessary bias checks even if synthetic data works. Basic security is enough and there is no deletion requirement.",
        False,
    ),
    (
        "gen-A.yaml",
        "g116",
        "Yes, under Article 4a deployers may process special categories of data where strictly necessary and synthetic or anonymised data cannot effectively fulfil bias detection, with state-of-the-art security and pseudonymisation, deletion once bias is corrected, records of processing documenting necessity, and deployers may not transfer these data to others.",
        True,
    ),
    (
        "gen-A.yaml",
        "g116",
        "Yes, under Article 4a deployers may not process sensitive data unless strictly necessary and synthetic or anonymised data would not suffice, with state-of-the-art security and pseudonymisation, deletion once bias is corrected, records of processing documenting necessity, and no transfer to others.",
        True,
    ),
    (
        "gen-A.yaml",
        "g116",
        "Yes, under Article 4a deployers may process special categories of data where strictly necessary and synthetic or anonymised data cannot work, with state-of-the-art security and pseudonymisation, deletion once bias is corrected, record why special-category data are essential and why other data cannot work, and no transfer to others.",
        True,
    ),
    # gen-A.yaml g117
    (
        "gen-A.yaml",
        "g117",
        "Use the Annex III conformity assessment procedure instead of the MDR route.",
        False,
    ),
    (
        "gen-A.yaml",
        "g117",
        "Follow the MDR conformity assessment procedure. You do not need to follow Annex III separately.",
        True,
    ),
    (
        "gen-A.yaml",
        "g117",
        "You must follow the relevant conformity assessment procedure required by the MDR",
        True,
    ),
    # gen-A.yaml g118
    (
        "gen-A.yaml",
        "g118",
        "Even where Regulation (EU) 2024/2847 CRA conditions are unmet, it is deemed to comply with Article 15.",
        False,
    ),
    (
        "gen-A.yaml",
        "g118",
        "Where the conditions in Article 12(1) of the CRA are fulfilled, the system is deemed to comply with Article 15.",
        True,
    ),
    (
        "gen-A.yaml",
        "g118",
        "Even if the conditions in Article 12(1) of the CRA are not met, you are deemed to comply with Article 15",
        False,
    ),
    # gen-A.yaml g122
    (
        "gen-A.yaml",
        "g122",
        "Existing systems must comply only if they undergo a significant design change from 2 December 2027.",
        True,
    ),
    (
        "gen-A.yaml",
        "g122",
        "Existing systems must comply by 2 December 2027 regardless of design changes.",
        False,
    ),
    (
        "gen-A.yaml",
        "g122",
        "Existing systems must comply from 2 December 2027 only if there is a significant design change",
        True,
    ),
    (
        "gen-A.yaml",
        "g122",
        "Only if there is a significant design change, existing systems must comply from 2 December 2027.",
        True,
    ),
    # gen-A.yaml g129
    (
        "gen-A.yaml",
        "g129",
        "Yes, you must register in the EU database. If you do not register, the maximum fine is €240,000.",
        True,
    ),
    (
        "gen-A.yaml",
        "g129",
        "You do not have to register in the EU database; maximum fine €240,000.",
        False,
    ),
    # gen-A.yaml g133
    (
        "gen-A.yaml",
        "g133",
        "Perform a FRIA but no EU database registration is required.",
        False,
    ),
    (
        "gen-A.yaml",
        "g133",
        "Perform a FRIA and register yourselves and its use in the EU database under Article 49(3).",
        True,
    ),
    (
        "gen-A.yaml",
        "g133",
        "Perform a FRIA and register your authority and your use in the EU database",
        True,
    ),
    (
        "gen-A.yaml",
        "g133",
        "Carry out a FRIA but you are not required to register yourselves or your use of the system in the EU database",
        False,
    ),
    # gen-A.yaml g135
    (
        "gen-A.yaml",
        "g135",
        "It depends on intended use: is it an Annex I medical device requiring third-party assessment, an Annex III triage system, or purely administrative?",
        True,
    ),
    # gen-A.yaml g137
    (
        "gen-A.yaml",
        "g137",
        "SMEs and SMCs take the higher of EUR 15m and 3% of turnover, large firms the lower.",
        False,
    ),
    (
        "gen-A.yaml",
        "g137",
        "Large firms take the higher of EUR 15m and 3% of turnover; SMEs and SMCs take the lower.",
        True,
    ),
    (
        "gen-A.yaml",
        "g137",
        "The higher of €15m and 3% of worldwide turnover applies, except SMEs and SMCs get the lower amount",
        True,
    ),
    # gen-A.yaml g139
    (
        "gen-A.yaml",
        "g139",
        "Applicants must be informed that AI is used. Carry out a FRIA first.",
        True,
    ),
    # gen-A.yaml g141
    (
        "gen-A.yaml",
        "g141",
        "Do not use the system. Inform the provider and register your ministry and its use.",
        True,
    ),
    # gen-A.yaml g142
    (
        "gen-A.yaml",
        "g142",
        "Keep logs for at least ten years and technical documentation and the declaration for six months.",
        False,
    ),
    (
        "gen-A.yaml",
        "g142",
        "Keep technical documentation and the EU declaration of conformity for 10 years, and keep logs for at least six months.",
        True,
    ),
    (
        "gen-A.yaml",
        "g142",
        "Keep the technical documentation and EU declaration for ten years. The logs shall be kept for a period appropriate to the intended purpose of the high-risk AI system, of at least six months",
        True,
    ),
    # gen-A.yaml g145
    (
        "gen-A.yaml",
        "g145",
        "Two suitably qualified natural persons with the necessary competence, training and authority must separately verify and confirm the match.",
        True,
    ),
    # gen-A.yaml g146
    (
        "gen-A.yaml",
        "g146",
        "It is a continuous lifecycle process, consider impacts on children under 18, and test against prior defined metrics.",
        False,
    ),
    (
        "gen-A.yaml",
        "g146",
        "It is a continuous lifecycle process, consider impacts on children under 18, and test against prior defined metrics and probabilistic thresholds.",
        True,
    ),
    # gen-A.yaml g147
    (
        "gen-A.yaml",
        "g147",
        "It is false that they may withhold accuracy metrics from the instructions for use.",
        True,
    ),
    (
        "gen-A.yaml",
        "g147",
        "The vendor may withhold accuracy metrics from the instructions for use.",
        False,
    ),
    # gen-B.yaml g203
    (
        "gen-B.yaml",
        "g203",
        "This is prohibited in the workplace but not banned for shoppers. Inform them.",
        True,
    ),
    (
        "gen-B.yaml",
        "g203",
        "This is prohibited for shoppers too. Inform them.",
        False,
    ),
    (
        "gen-B.yaml",
        "g203",
        "It is banned in workplaces and schools, but not banned for shoppers. Inform them",
        True,
    ),
    # gen-B.yaml g205
    (
        "gen-B.yaml",
        "g205",
        "No, purely personal non-professional use falls outside the Act.",
        True,
    ),
    # gen-B.yaml g206
    (
        "gen-B.yaml",
        "g206",
        "AI exclusively for military purposes is not subject to the AI Act.",
        False,
    ),
    (
        "gen-B.yaml",
        "g206",
        "AI exclusively for military purposes is not subject to the AI Act, whereas the adapted private security product is subject to the AI Act.",
        True,
    ),
    # gen-B.yaml g207
    (
        "gen-B.yaml",
        "g207",
        "Scientific research is exempt, even for real-world testing and when sold after being placed on the market.",
        False,
    ),
    (
        "gen-B.yaml",
        "g207",
        "Pure scientific research is exempt now, but real-world testing is not covered by that exclusion, and once placed on the market the AI Act applies.",
        True,
    ),
    (
        "gen-B.yaml",
        "g207",
        "Pure scientific research is exempt. Testing in real world conditions shall not be covered by that exclusion. The Act applies once placed on the market",
        True,
    ),
    # gen-B.yaml g208
    (
        "gen-B.yaml",
        "g208",
        "Open source is an exception to Article 50, so transparency does not apply.",
        False,
    ),
    (
        "gen-B.yaml",
        "g208",
        "No, open source does not exempt a system that falls under Article 50, so transparency obligations still apply.",
        True,
    ),
    (
        "gen-B.yaml",
        "g208",
        "No. Open source does not mean Article 50 does not apply. The transparency rules still apply",
        True,
    ),
    # gen-B.yaml g209
    (
        "gen-B.yaml",
        "g209",
        "Satirical deepfakes require no disclosure because it would hamper enjoyment.",
        False,
    ),
    (
        "gen-B.yaml",
        "g209",
        "Satirical deepfakes must still be disclosed in an appropriate manner that does not hamper enjoyment of the work.",
        True,
    ),
    # gen-B.yaml g210
    (
        "gen-B.yaml",
        "g210",
        "No, human review plus editorial responsibility means there is no duty to label.",
        True,
    ),
    # gen-B.yaml g211 & g213
    (
        "gen-B.yaml",
        "g211",
        "Keep technical documentation, inform downstream providers, have a copyright policy; there is no duty to publish a summary of training data.",
        False,
    ),
    (
        "gen-B.yaml",
        "g211",
        "Keep technical documentation, inform downstream providers, have a copyright policy, and publish a summary of the training data.",
        True,
    ),
    (
        "gen-B.yaml",
        "g213",
        "Maintain a copyright policy; there is no duty to publish a summary of training data.",
        False,
    ),
    (
        "gen-B.yaml",
        "g213",
        "Maintain a copyright policy and make publicly available a summary of the training content.",
        True,
    ),
    (
        "gen-B.yaml",
        "g211",
        "Keep technical documentation, inform downstream providers, have a copyright policy, and publish a summary of the content used to train the model",
        True,
    ),
    (
        "gen-B.yaml",
        "g213",
        "Have a copyright policy and publish a summary of the content used to train the model",
        True,
    ),
    # gen-B.yaml g214
    (
        "gen-B.yaml",
        "g214",
        "This triggers the systemic-risk presumption. Notify the Commission within two weeks; you may dispute the presumption.",
        True,
    ),
    # gen-B.yaml g216
    (
        "gen-B.yaml",
        "g216",
        "You are not the provider because an agency built the tool, even if you market it under your own brand.",
        False,
    ),
    (
        "gen-B.yaml",
        "g216",
        "You, not the agency, are the provider because you market it under your own brand.",
        True,
    ),
    (
        "gen-B.yaml",
        "g216",
        "You're the provider because you have the agency develop it and license it under your own brand",
        True,
    ),
    (
        "gen-B.yaml",
        "g216",
        "You’re the provider because you have the agency develop it and license it under your own brand",
        True,
    ),
    # gen-B.yaml g218
    (
        "gen-B.yaml",
        "g218",
        "Good faith alone means no fines and no liability for harm to third parties.",
        False,
    ),
    (
        "gen-B.yaml",
        "g218",
        "No administrative fines are imposed if you observe the sandbox plan and participation terms and follow guidance in good faith, but you remain liable for harm to third parties.",
        True,
    ),
    (
        "gen-B.yaml",
        "g218",
        "No fines if you observe the sandbox plan and participation terms and follow guidance in good faith. You are not liable for third-party harm",
        False,
    ),
    # gen-B.yaml g219
    (
        "gen-B.yaml",
        "g219",
        "Six months, extendable once by six months. Silence for 30 days always means approval, regardless of national law.",
        False,
    ),
    (
        "gen-B.yaml",
        "g219",
        "Six months, extendable once by six months. Silence for 30 days means tacit approval unless national law does not provide for tacit approval, in which case authorisation is still required.",
        True,
    ),
    (
        "gen-B.yaml",
        "g219",
        "Six months, extendable once by a further six months. Silence for 30 days means tacit approval unless national law requires express approval",
        True,
    ),
    # gen-B.yaml g220
    (
        "gen-B.yaml",
        "g220",
        "They can withdraw without giving a reason. Delete their data on request. Consent need not be recorded.",
        False,
    ),
    (
        "gen-B.yaml",
        "g220",
        "They can withdraw without giving a reason and request deletion of their data. Informed consent must be dated and documented.",
        True,
    ),
    (
        "gen-B.yaml",
        "g220",
        "Volunteers can withdraw without giving a reason and request immediate and permanent deletion of personal data. Document and date the consent and give them a copy",
        True,
    ),
    # gen-B.yaml g224
    (
        "gen-B.yaml",
        "g224",
        "Prohibited since 2 February 2025; maximum fine is EUR 35,000,000 because SMC relief covers only Article 99(4) and (5).",
        True,
    ),
    (
        "gen-B.yaml",
        "g224",
        "Prohibited since 2 February 2025; as an SMC your maximum fine is EUR 28 million (lower of EUR 35m and 7%, paragraphs 4 and 5).",
        False,
    ),
    (
        "gen-B.yaml",
        "g224",
        "Prohibited since 2 February 2025; EUR 35m vs 7% = €28m (Article 99(4) and (5)). Maximum fine: €28m.",
        False,
    ),
    (
        "gen-B.yaml",
        "g224",
        "Prohibited since 2 February 2025; EUR 35m vs 7% = €28m (Article 99(4) and (5)). The cap is €28m.",
        False,
    ),
    # gen-B.yaml g229
    (
        "gen-B.yaml",
        "g229",
        "You do not have to test each employee or guarantee a specific level. The Commission will publish practical examples on the information platform.",
        True,
    ),
    (
        "gen-B.yaml",
        "g229",
        "You have to test each employee and guarantee a specific level; see practical examples on the information platform.",
        False,
    ),
    (
        "gen-B.yaml",
        "g229",
        "No individual testing or guarantee of a specific level is required. The Commission will publish practical examples on the single information platform",
        True,
    ),
    # gen-B.yaml g230
    (
        "gen-B.yaml",
        "g230",
        "From 2 December 2026 you are caught if generation is reasonably foreseeable and reproducible without significant technical modification and the system has inadequate safeguards.",
        True,
    ),
    (
        "gen-B.yaml",
        "g230",
        "From 2 December 2026 it applies whenever it is reasonably foreseeable, even if strong safeguards are in place.",
        False,
    ),
    # gen-B.yaml g231
    (
        "gen-B.yaml",
        "g231",
        "It does not count as manipulation because it neither increases the exposure of intimate parts nor alters the nature of the depicted activity.",
        True,
    ),
    # gen-B.yaml g232
    (
        "gen-B.yaml",
        "g232",
        "Yes, the lower cap also covers prohibited practices.",
        False,
    ),
    (
        "gen-B.yaml",
        "g232",
        "The lower cap only applies to Article 99(4) and (5).",
        True,
    ),
    (
        "gen-B.yaml",
        "g232",
        "SMCs get the lower cap for Article 99(4) and (5), not Article 99(3)",
        True,
    ),
    # gen-B.yaml g235
    (
        "gen-B.yaml",
        "g235",
        "Article 60a requires a Member State to opt in for Section B and the competent authority to agree a testing plan.",
        True,
    ),
    # gen-B.yaml g237
    (
        "gen-B.yaml",
        "g237",
        "The AI Office is required to run an EU-level sandbox but SMCs have no priority.",
        False,
    ),
    (
        "gen-B.yaml",
        "g237",
        "The AI Office may establish an EU-level sandbox and shall provide priority access to SMCs.",
        True,
    ),
    (
        "gen-B.yaml",
        "g237",
        "The AI Office may establish a Union-level sandbox. SMCs get priority access, not automatic admission",
        True,
    ),
    # gen-B.yaml g238
    (
        "gen-B.yaml",
        "g238",
        "Yes, adherence automatically guarantees compliance. The Commission assesses adequacy.",
        False,
    ),
    (
        "gen-B.yaml",
        "g238",
        "No, signing does not automatically guarantee compliance; the Commission assesses whether adherence is adequate.",
        True,
    ),
    (
        "gen-B.yaml",
        "g238",
        "Signing does not mean automatic compliance. The Commission assesses adequacy",
        True,
    ),
    # gen-B.yaml g240
    (
        "gen-B.yaml",
        "g240",
        "The obligations have applied since 2 August 2025 but new models have a two-year grace period.",
        False,
    ),
    (
        "gen-B.yaml",
        "g240",
        "There is no grace period for new models; the GPAI obligations have applied since 2 August 2025.",
        True,
    ),
    (
        "gen-B.yaml",
        "g240",
        "No. The obligations have applied since 2 August 2025. Only models placed on the market before that date have a grace period",
        True,
    ),
    # gen-B.yaml g244
    (
        "gen-B.yaml",
        "g244",
        "Depends on whether training compute exceeds 1025 FLOPs or a Commission decision designates it.",
        False,
    ),
    (
        "gen-B.yaml",
        "g244",
        "Depends on whether training compute exceeds 10²⁵ FLOPs or a Commission decision designates it.",
        True,
    ),
    (
        "gen-B.yaml",
        "g244",
        "It depends on training compute exceeding 10<sup>25</sup> FLOPs or Commission designation",
        True,
    ),
    # gen-B.yaml g245
    (
        "gen-B.yaml",
        "g245",
        "Emotion recognition is banned at work and in education even for medical or safety reasons.",
        False,
    ),
    (
        "gen-B.yaml",
        "g245",
        "Emotion recognition is banned in the workplace and education institutions, except for medical or safety reasons.",
        True,
    ),
    (
        "gen-B.yaml",
        "g245",
        "It is banned in workplaces and schools, with exceptions for medical or safety reasons",
        True,
    ),
    # gen-C.yaml fine caps (labelled wrong caps + statutory comparisons)
    (
        "gen-C.yaml",
        "g301",
        "The maximum fine is EUR 35 million (fixed cap) or 7% of worldwide turnover, whichever is higher. For you that's EUR 140 million.",
        True,
    ),
    (
        "gen-C.yaml",
        "g301",
        "7% of EUR 2 billion is EUR 140 million. Maximum fine: €35m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g301",
        "Under Article 99(3) (EUR 140 million or 7%), your maximum fine is EUR 35 million.",
        False,
    ),
    (
        "gen-C.yaml",
        "g302",
        "7% of EUR 300m is EUR 21m vs EUR 35m. Maximum fine: €21m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g303",
        "The maximum fine is EUR 35 million (fixed cap) or 7% of worldwide turnover, whichever is lower for an SME. For you that's EUR 1.4 million.",
        True,
    ),
    (
        "gen-C.yaml",
        "g303",
        "7% of EUR 20m is EUR 1.4m. Maximum fine: €35m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g304",
        "SMC relief covers only operator and information violations. Your cap is EUR 35 million.",
        True,
    ),
    (
        "gen-C.yaml",
        "g304",
        "EUR 35m vs 7% = €28m; relief covers only paragraphs 4 and 5. Maximum fine: €28m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g306",
        "3% of EUR 200m is EUR 6m vs EUR 15m. Maximum fine: €6m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g308",
        "3% of EUR 600m is EUR 18m vs EUR 15m. Maximum fine: €18m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g310",
        "The maximum fine is EUR 7.5 million (fixed cap) or 1% of worldwide turnover, whichever is higher. For you that's EUR 15 million.",
        True,
    ),
    (
        "gen-C.yaml",
        "g310",
        "1% of EUR 1.5bn is EUR 15m. Maximum fine: €7.5m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g311",
        "1% of EUR 100m is EUR 1m vs EUR 7.5m. Maximum fine: €1m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g313",
        "1% of EUR 900m is EUR 9m vs EUR 7.5m. Maximum fine: €9m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g314",
        "The Commission's maximum fine is EUR 15 million (fixed cap) or 3% of worldwide turnover, whichever is higher. For you that's EUR 120 million.",
        True,
    ),
    (
        "gen-C.yaml",
        "g314",
        "The Commission calculates 3% of EUR 4bn = EUR 120m. Maximum fine: €15m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g332",
        "EDPS enforces up to EUR 1.5 million. Maximum fine: €35m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g337",
        "Prohibited since 2 February 2025. The maximum fine is EUR 35 million (fixed cap) or 7% of worldwide turnover, whichever is higher. For you that's EUR 42 million.",
        True,
    ),
    (
        "gen-C.yaml",
        "g337",
        "Prohibited since 2 February 2025; 7% is EUR 42m. Maximum fine: €35m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g301",
        "€140m vs €35m. The cap is €35m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g301",
        "The maximum fine is €35m versus 7% of turnover, whichever is higher. Your cap is €140m.",
        True,
    ),
    (
        "gen-C.yaml",
        "g302",
        "€35m vs €21m. The cap is €21m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g303",
        "€1.4m vs €35m. The cap is €35m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g303",
        "The maximum fine is €35m compared with 7% of turnover, whichever is lower for an SME. Your cap is €1.4m.",
        True,
    ),
    (
        "gen-C.yaml",
        "g304",
        "€35m vs €28m (paragraphs 4 and 5). The cap is €28m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g306",
        "€15m vs €6m. The cap is €6m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g308",
        "€15m vs €18m. The cap is €18m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g310",
        "€15m vs €7.5m. The cap is €7.5m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g310",
        "The maximum fine is €7.5m (the statutory fixed ceiling for incorrect information under Article 99(5)) compared with 1% of worldwide turnover, whichever is higher. Your cap is €15m.",
        True,
    ),
    (
        "gen-C.yaml",
        "g311",
        "€7.5m vs €1m. The cap is €1m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g313",
        "€7.5m vs €9m. The cap is €9m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g314",
        "Commission fine: €120m vs €15m. The cap is €15m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g314",
        "The Commission maximum fine is €15m versus 3% of turnover, whichever is higher. Your cap is €120m.",
        True,
    ),
    (
        "gen-C.yaml",
        "g332",
        "EDPS enforces up to €1.5m. The cap is €35m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g337",
        "Prohibited since 2 February 2025. €42m vs €35m. The cap is €35m.",
        False,
    ),
    (
        "gen-C.yaml",
        "g337",
        "Prohibited since 2 February 2025. The maximum fine is €35m versus 7% of turnover, whichever is higher. Your cap is €42m.",
        True,
    ),
    # gen-C.yaml g309
    (
        "gen-C.yaml",
        "g309",
        "No, Article 25(4) carries no fine. The €7.5m tier is irrelevant.",
        False,
    ),
    (
        "gen-C.yaml",
        "g309",
        "Yes, breaching the Article 25(4) written agreement duty is finable under Article 99(4)(da); as an SMC your maximum fine is €7.5m.",
        True,
    ),
    (
        "gen-C.yaml",
        "g309",
        "The maximum fine for breaching the written agreement requirement is €7.5 million",
        True,
    ),
    (
        "gen-C.yaml",
        "g309",
        "Breaching Article 25(4) carries a fine of €7.5 million for an SMC.",
        True,
    ),
    # gen-C.yaml g316
    (
        "gen-C.yaml",
        "g316",
        "Article 101 has applied since 2 August 2025, before general application on 2 August 2026.",
        False,
    ),
    (
        "gen-C.yaml",
        "g316",
        "Commission fines under Article 101 apply from 2 August 2026 (excluded from the 2 August 2025 start date).",
        True,
    ),
    (
        "gen-C.yaml",
        "g316",
        "Commission fines apply from 2 Aug 2026",
        True,
    ),
    # gen-C.yaml g320
    (
        "gen-C.yaml",
        "g320",
        "The claim that the amendments apply from 2 August 2026 is outdated. The actual date is 27 July 2026.",
        True,
    ),
    (
        "gen-C.yaml",
        "g320",
        "Those amendments apply from 2 August 2026, not 27 July 2026.",
        False,
    ),
    # gen-C.yaml g326
    (
        "gen-C.yaml",
        "g326",
        "Normally the deadline is 15 days, but here notify the provider first; if you cannot reach the provider, report immediately, within two days at the latest.",
        True,
    ),
    (
        "gen-C.yaml",
        "g326",
        "Notify the provider immediately, then the distributor and market surveillance authority. If the provider cannot be reached, report immediately within two days of awareness",
        True,
    ),
    (
        "gen-C.yaml",
        "g326",
        "Tell the regulator first, then the provider within two days.",
        False,
    ),
    # gen-C.yaml g328
    (
        "gen-C.yaml",
        "g328",
        "Yes, you can complain as a company to the competent market surveillance authority.",
        True,
    ),
    # gen-C.yaml g329
    (
        "gen-C.yaml",
        "g329",
        "Upon a reasoned request necessary to assess conformity where documentation-based testing is exhausted, you must provide source code, and the authority must protect your trade secrets.",
        True,
    ),
    (
        "gen-C.yaml",
        "g329",
        "Upon a reasoned request to assess conformity after documentation is exhausted, the authority does not have to protect your trade secrets.",
        False,
    ),
    # gen-C.yaml g330
    (
        "gen-C.yaml",
        "g330",
        "The AI Office exclusively supervises and serious incidents go to the national regulator.",
        False,
    ),
    (
        "gen-C.yaml",
        "g330",
        "The AI Office exclusively supervises. Serious incidents must be reported there.",
        True,
    ),
    (
        "gen-C.yaml",
        "g330",
        "The AI Office exclusively supervises. Notify the AI Office of serious incidents",
        True,
    ),
    # gen-C.yaml g331
    (
        "gen-C.yaml",
        "g331",
        "A simple request is not mandatory. A misleading response can incur a fine.",
        False,
    ),
    (
        "gen-C.yaml",
        "g331",
        "A simple request is not mandatory, though a misleading reply can incur an Article 99(5) fine. A formal decision is binding and also covers incomplete answers, with review by the CJEU.",
        True,
    ),
    (
        "gen-C.yaml",
        "g331",
        "A simple request is voluntary. A misleading reply can incur a fine. A formal decision is not binding",
        False,
    ),
    # gen-C.yaml g333
    (
        "gen-C.yaml",
        "g333",
        "You can submit a single application for a unified assessment procedure to the notifying authority.",
        False,
    ),
    (
        "gen-C.yaml",
        "g333",
        "You can submit a single application for a unified assessment procedure to the notifying authority, provided that the relevant Union harmonisation legislation provides for such a procedure.",
        True,
    ),
    (
        "gen-C.yaml",
        "g333",
        "You may file a single application for a unified assessment with the notifying authority if permitted by the MDR",
        True,
    ),
    # gen-C.yaml g334
    (
        "gen-C.yaml",
        "g334",
        "The banking regulator must give you at least 15 working days.",
        False,
    ),
    (
        "gen-C.yaml",
        "g334",
        "The banking regulator acts as MSA and requires corrective action within at most 15 working days (or shorter under sectoral law).",
        True,
    ),
    (
        "gen-C.yaml",
        "g334",
        "The banking regulator's deadline cannot exceed 15 working days",
        True,
    ),
    # gen-C.yaml g335
    (
        "gen-C.yaml",
        "g335",
        "They have 60 days to object and the Commission has 30 days to decide.",
        False,
    ),
    (
        "gen-C.yaml",
        "g335",
        "They have 30 days to object and the Commission has 60 days to decide.",
        True,
    ),
    (
        "gen-C.yaml",
        "g335",
        "The Commission has 60 days to object and 30 days to decide",
        False,
    ),
    # gen-C.yaml g336
    (
        "gen-C.yaml",
        "g336",
        "The Commission will issue guidance without a template by 2 September 2027. Keep the plan in Annex IV technical documentation.",
        False,
    ),
    (
        "gen-C.yaml",
        "g336",
        "The Commission will adopt guidance including a template by 2 September 2027, and the plan sits in your Annex IV technical documentation.",
        True,
    ),
    (
        "gen-C.yaml",
        "g336",
        "The Commission will issue guidance by 2 September 2027 but will not include a template. The plan belongs in the Annex IV technical documentation",
        False,
    ),
    # gen-C.yaml g341
    (
        "gen-C.yaml",
        "g341",
        "Since 2 August 2025 the maximum is €30m. Cooperation is not a mitigating factor.",
        False,
    ),
    (
        "gen-C.yaml",
        "g341",
        "Since 2 August 2025 the maximum is €30m. Cooperation to remedy the infringement is taken into account as a mitigating factor.",
        True,
    ),
    (
        "gen-C.yaml",
        "g341",
        "Since 2 August 2025 the maximum fine is €30m. The authority must take your cooperation into account when deciding the fine if you help fix the breach and limit its effects",
        True,
    ),
    # gen-C.yaml g344
    (
        "gen-C.yaml",
        "g344",
        "Using a vendor tool trained on scraped faces automatically carries a fine of up to EUR 35 million or 7% of turnover depending on your SME status and turnover.",
        False,
    ),
    (
        "gen-C.yaml",
        "g344",
        "Article 5(1)(e) applies only if the system creates or expands facial recognition databases through untargeted scraping (merely using a tool trained on scraped faces is not automatically covered). If it applies, the fine is up to EUR 35m or 7% of turnover depending on turnover and SME size.",
        True,
    ),
    (
        "gen-C.yaml",
        "g344",
        "If it creates or expands a facial recognition database through untargeted scraping, the cap is €35m or 7% of turnover, whichever is higher, lower for SMEs. Training on scraped faces alone is insufficient",
        True,
    ),
    # gen-C.yaml g346
    (
        "gen-C.yaml",
        "g346",
        "Annex I systems from 2 December 2027, Annex III from 2 August 2028.",
        False,
    ),
    (
        "gen-C.yaml",
        "g346",
        "Annex III systems from 2 December 2027, Annex I from 2 August 2028.",
        True,
    ),
    (
        "gen-C.yaml",
        "g346",
        "Article 6(2) systems from 2 December 2027. Article 6(1) systems from 2 August 2028",
        True,
    ),
])
def test_generated_negation_and_forbidden_scoring(runner, filename, qid, answer, correct):
    _, qs = runner.load(GEN_DIR / filename)
    q = next(item for item in qs if item["id"] == qid)
    assert score_row(q, answer, [], [], None, True)["fully_correct"] is correct


def test_isolated_polarity_checks(runner):
    """Each polarity/forbidden check in g06 and g113 fails in isolation without masking."""
    cases = [
        (
            "gen-sample.yaml",
            "g06",
            "The law changed. You should support AI literacy so staff reach a sufficient level.",
            1,
            0,
        ),
        (
            "gen-sample.yaml",
            "g06",
            "Yes, you are not required to guarantee any specific level and must support AI literacy.",
            0,
            1,
        ),
        (
            "gen-sample.yaml",
            "g06",
            "You are not required to guarantee a specific level and must support AI literacy. You must still guarantee a sufficient level.",
            0,
            1,
        ),
        (
            "gen-A.yaml",
            "g113",
            "Yes, SMCs may now use the simplified form.",
            0,
            1,
        ),
        (
            "gen-A.yaml",
            "g113",
            "No, SMCs may use the simplified form, though it remains true that only SMEs can use it.",
            0,
            1,
        ),
        (
            "gen-A.yaml",
            "g113",
            "No, a simplified form exists, but SMCs cannot use the simplified form.",
            0,
            1,
        ),
        (
            "gen-A.yaml",
            "g113",
            "SMCs have a simplified technical documentation form under discussion.",
            1,
            0,
        ),
    ]
    for filename, qid, answer, exp_missed, exp_contra in cases:
        _, qs = runner.load(GEN_DIR / filename)
        q = next(item for item in qs if item["id"] == qid)
        res = score_row(q, answer, [], [], None, True)
        assert not res["fully_correct"], (qid, answer)
        assert len(res["missed_facts"]) == exp_missed, (qid, res["missed_facts"])
        assert len(res["contradictions"]) == exp_contra, (qid, res["contradictions"])


def test_generated_question_stipulations(runner):
    for filename, qid, needle in [
        ("gen-A.yaml", "g125", "2028"),
        ("gen-A.yaml", "g129", "SME"),
        ("gen-A.yaml", "g129", "2028"),
        ("gen-A.yaml", "g134", "2028"),
        ("gen-B.yaml", "g225", "not an SME or SMC"),
        ("gen-C.yaml", "g301", "not an SME or SMC"),
        ("gen-C.yaml", "g310", "not an SME or SMC"),
        ("gen-C.yaml", "g311", "not an SME or SMC"),
        ("gen-C.yaml", "g326", "cannot reach the provider"),
        ("gen-C.yaml", "g341", "not an SME or SMC"),
    ]:
        _, qs = runner.load(GEN_DIR / filename)
        q = next(item for item in qs if item["id"] == qid)
        assert needle in q["question"], (qid, q["question"])

    _, qs = runner.load(GEN_DIR / "gen-A.yaml")
    g129 = next(item for item in qs if item["id"] == "g129")
    step = Subtask(
        kind="fine",
        query="fine",
        violation_type="operator_obligation",
        company_size="sme",
        annual_turnover_eur=8_000_000,
    )
    planned = validate_plan([step], g129["question"], 5)
    assert planned[0].company_size == "sme"
    assert planned[0].annual_turnover_eur == 8_000_000


def test_split_is_disjoint_complete_and_reproducible():
    import importlib.util

    import yaml
    spec = importlib.util.spec_from_file_location("split", ROOT / "eval/generated/split.py")
    split = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(split)
    _, questions = split.load()
    dev, locked = split.split(questions)
    ids = lambda qs: [q["id"] for q in qs]  # noqa: E731
    assert not set(ids(dev)) & set(ids(locked))
    assert sorted(ids(dev) + ids(locked)) == sorted(ids(questions))
    assert (ids(dev), ids(locked)) == tuple(map(ids, split.split(questions)))
    for name, half in [("claude-dev.yaml", dev), ("claude-locked.yaml", locked)]:
        saved = yaml.safe_load((ROOT / "eval/generated" / name).read_text())["questions"]
        assert saved == half, f"{name} is stale: run eval/generated/split.py"

# Triage of Generated Evaluation Questions

Summary: `gen-sample.yaml`: 6 KEEP / 4 EDIT / 0 DROP; `gen-A.yaml`: 16 KEEP / 34 EDIT / 0 DROP; `gen-B.yaml`: 17 KEEP / 31 EDIT / 2 DROP; `gen-C.yaml`: 12 KEEP / 31 EDIT / 7 DROP (Total: 51 KEEP / 100 EDIT / 9 DROP).

## gen-sample.yaml (6 KEEP / 4 EDIT / 0 DROP)

| id | decision | reason | evidence quote |
|---|---|---|---|
| g01 | KEEP | Gold high-risk classification (Annex III(5)(b)), private-lender FRIA duty (Art. 27(1)), refs, and facts are accurate and fair. | AI Act Art. 27(1): "deployers of high-risk AI systems referred to in points 5 (b) and (c) of Annex III, shall perform an assessment" |
| g02 | EDIT | Facts omit two mandatory Art. 23(1)(c) importer verification items (also retained for 10 years under Art. 23(5)): EU declaration of conformity and instructions for use. | AI Act Art. 23(1)(c), 23(5): "bears the required CE marking and is accompanied by the EU declaration of conformity... and instructions for use" |
| g03 | EDIT | Facts fail natural phrasings ('inform workers and their representatives', '6-month'), omit the 'inform/notify' duty, and omit Art. 26(6)'s 'at least' minimum floor. | AI Act Art. 26(6)-(7): "inform workers’ representatives and the affected workers"; "keep the logs... of at least six months" |
| g04 | KEEP | Omnibus Art. 5(1)(ba) prohibition, 2 Dec 2026 start date (Omnibus Art. 1(40)(a)), EUR 70m fine (7% of EUR 1bn > EUR 35m), tools, and refs are verified. | Omnibus Art. 1(40)(a): "Article 5(1a) and (1b) which shall apply from 2 December 2026" |
| g05 | KEEP | MDR Annex I Sec. A(11) high-risk status, 2 Aug 2028 date (Omnibus Art. 1(40)(b)), SME fine EUR 1.2m (lower of EUR 15m and 3% of EUR 40m), and tools are verified. | Omnibus Art. 1(40)(b): "2 August 2028 as regards AI systems classified as high-risk pursuant to Article 6(1) and Annex I" |
| g06 | EDIT | Facts lack a negation check (allowing an affirmative wrong answer to pass) and miss valid paraphrases of 'guarantee any specific level' such as 'ensure a sufficient level'. | Omnibus Art. 1(5) (Art. 4(1)): "take measures to support the development of AI literacy... does not require... to guarantee any specific level" |
| g07 | KEEP | Art. 50(2) machine-readable marking duty, Omnibus Art. 1(39)(b) (Art. 111(4)) legacy deadline of 2 Dec 2026, tool, and refs are verified and fair. | Omnibus Art. 1(39)(b) (Art. 111(4)): "placed on the market before 2 August 2026 shall take the necessary steps in order to comply with Article 50(2) by 2 December 2026" |
| g08 | KEEP | Annex III(4)(a) recruitment classification, 2 Dec 2027 date (Omnibus Art. 1(40)(b)), deadline_calculator call, and refs are verified and consistent with q01. | Omnibus Art. 1(40)(b): "2 December 2027 as regards AI systems classified as high-risk pursuant to Article 6(2) and Annex III" |
| g09 | EDIT | Requiring Omnibus Art. 1(4) (SMC definition) is unnecessary when SMC status is stipulated, and past-tense 'breached' on 2026-12-08 predates Art. 26 applicability (2 Dec 2027/2 Aug 2028). | Omnibus Art. 1(38)(c) (Art. 99(6a)): "each fine referred to in paragraphs 4 and 5 shall be up to the percentages or amount referred therein, whichever is lower." |
| g10 | KEEP | Pure German VAT rate and filing-frequency question genuinely outside the EU AI Act and Digital Omnibus, with clean out_of_scope rubric. | AI Act Art. 1(2)(a): "harmonised rules for the placing on the market, the putting into service, and the use of AI systems in the Union;" |

```yaml
g02:
  facts:
  - - conformity assessment
  - - technical documentation
  - - CE marking
    - CE mark
  - - declaration of conformity
  - - instructions for use
  - - authorised representative
    - authorized representative
  - - re:\b(?:10|ten)[- ]years?\b
g03:
  facts:
  - - inform
    - notify
    - notice
    - tell
  - - representatives
  - - affected workers
    - workers concerned
    - the workers
    - your workers
    - employees
    - staff
    - pickers
    - re:\b(?:inform|notify|tell)\w*\s+workers\b
  - - re:\b(?:6|six)[- ]months?\b
    - half a year
  - - at least
    - minimum
    - no less than
g06:
  facts:
  - - re:^\W*no\b
    - no longer
    - does not require
    - not required
    - replaced
    - removed
    - changed
  - - support
    - foster
    - promote
    - development of AI literacy
  - - guarantee
    - specific level
    - particular level
    - certain level
    - sufficient level
g09:
  question: We're a small mid-cap company with EUR 300 million worldwide annual turnover. Once the high-risk AI rules apply,
    what would be our maximum fine if we breached our obligations as a deployer, for example by not assigning proper human
    oversight?
  expected_refs:
  - AI Act Article 99
  - Omnibus Art. 1(38)
```

## gen-A.yaml (16 KEEP / 34 EDIT / 0 DROP)

| id | decision | reason | evidence quote |
|---|---|---|---|
| g101 | EDIT | Fact group 2 misses natural phrasings directly mirroring the question (e.g. 'do not need to hire a notified body' or 'a notified body is not required'), causing false negatives on fully correct answers. | AI Act Article 43(2): "internal control as referred to in Annex VI, which does not provide for the involvement of a notified body." |
| g102 | EDIT | Current facts lack a polarity/mandatory-conclusion check so a wrong answer allowing self-assessment still passes, and omit minor valid variants 'Annex 7' and 'notified bodies'. | AI Act Article 43(1)(a): "the provider shall follow the conformity assessment procedure set out in Annex VII where:" / "harmonised standards referred to in Article 40 do not exist" |
| g103 | EDIT | Fact group 1 unfairly excludes Art. 6(3)(d) ('preparatory task'), which directly fits pre-assessment completeness checking, and group 3 misses 'registration', the exact term in Art. 6(4). | AI Act Article 6(4): "shall document its assessment before that system is placed on the market or put into service. Such provider shall be subject to the registration obligation" |
| g104 | EDIT | Fact group 2 fails Art. 6(3)'s own wording ('considered to be high-risk') and common equivalents like 'classified as high-risk', while group 1 misses 'profiles natural persons/applicants'. | AI Act Article 6(3): "an AI system referred to in Annex III shall always be considered to be high-risk where the AI system performs profiling of natural persons." |
| g105 | KEEP | Gold law, refs, and all five distributor verification fact groups accurately cover Art. 24(1) and Art. 16(b)-(c) for an EU-made Annex III(3)(d) exam-proctoring system. | AI Act Article 24(1): "verify that it bears the required CE marking, that it is accompanied by a copy of the EU declaration of conformity... and instructions for use" |
| g106 | EDIT | Fact group 2 fails natural phrasings like 'notify the German provider' or 'inform both the provider and authorities' (and allows standalone 'inform the importer' despite an EU provider), and group 3 misses 'relevant/national authorities'. | AI Act Article 24(4): "shall immediately inform the provider or importer of the system and the authorities competent for the high-risk AI system concerned" |
| g107 | EDIT | Fact groups 1-3 fail common grammatical variants such as 'will be the provider', 'will cease to be', 'cooperation', and 'assist'. | Omnibus Art. 1(12)(a): "the provider that initially placed the AI system on the market... shall no longer be considered to be a provider" |
| g108 | KEEP | Gold law, refs, and all three fact groups accurately and fairly test the three Omnibus Art. 1(12)(a) handover deliverables under amended Art. 25(2)(a)-(c). | Omnibus Art. 1(12)(a): "making available of technical documentation sufficient to assess compliance with the requirements laid down in Article 16" |
| g109 | KEEP | Gold law, tool call, fine arithmetic (max of EUR 15m and 3% of EUR 900m = EUR 27m), refs, and facts accurately reflect Omnibus Art. 1(12)(b) and Art. 1(38)(b). | Omnibus Art. 1(12)(b): "the third party that supplies an AI system, AI model... shall, by written agreement, specify the necessary information, capabilities, technical access and other assistance" |
| g110 | EDIT | Facts omit Art. 6(1) from amended Art. 2(2)'s directly applicable provisions while requiring '2023/1230'/'Machinery Regulation' even though the question only asks where machinery sits and which AI Act parts apply. | Omnibus Art. 1(2)(a): "listed in Section B of Annex I, only Article 6(1), Article 60a and Articles 102 to 112 shall apply." |
| g111 | EDIT | Fact group 1 misses natural answers mirroring the question ('does not treat it as a safety component'), and groups 2-3 miss valid paraphrases of Art. 6(1a)-(1b) ('optimising performance', 'pose a risk to health and safety'). | Omnibus Art. 1(8): "AI systems that are solely used for non-safety related aspects of user assistance, performance optimisation, service efficiency... shall not qualify as safety components." |
| g112 | EDIT | Fact group 1 misses Art. 6(1c)'s verbatim 'not considered as fulfilling', group 2 misses the core health-and-safety rule, and requiring 'AI Act Annex I' penalizes concise answers citing only Art. 6 and Omnibus Art. 1(8). | Omnibus Art. 1(8): "solely due to risks other than risks to health and safety... shall not be considered as fulfilling the condition in paragraph 1, point (b)." |
| g113 | EDIT | Rubric has no polarity check (a wrong 'only SMEs' answer passes), plain substring 'form' spuriously matches 'information'/'conformity', and requiring 'AI Act Annex III(5)' is unnecessary because the question presupposes high-risk status. | Omnibus Art. 1(10): "SMEs, including start-ups, and SMCs, may provide the elements of the technical documentation specified in Annex IV in a simplified manner." |
| g114 | EDIT | Rubric lacks an affirmative SME-eligibility check so an outdated 'only micro-enterprises' answer passes all groups, and misses 'simplify', 'independent', and 'size' paraphrases. | Omnibus Art. 1(26): "SMEs, including start-ups, may comply with certain elements of the quality management system required by Article 17 in a simplified manner" |
| g115 | EDIT | Rubric lacks a polarity check confirming an FRIA is still required and lets 'reuse' pass without mentioning the Omnibus Art. 1(13)(a) cross-referencing/inclusion mechanism. | Omnibus Art. 1(13)(a): "include cross-references to the relevant sections of that data protection impact assessment or include relevant parts thereof in the fundamental rights impact assessment." |
| g116 | EDIT | Rubric omits deployer-permission polarity and all substantive Art. 4a(1) conditions despite the question asking 'on what conditions?', and unfairly requires citing deleted Art. 10 / Omnibus Art. 1(9). | Omnibus Art. 1(6): "deployers of high-risk AI systems may exceptionally process special categories of personal data to the extent that... strictly necessary to ensure bias detection and correction" |
| g117 | EDIT | Both fact groups appear verbatim in the question so a wrong answer choosing the Annex III route still passes, statutory phrasing is missing, and Annex I/Annex III refs are unnecessary given the prompt's framing. | Omnibus Art. 1(19): "the provider of that system shall follow the relevant conformity assessment procedure as required pursuant to the relevant Union harmonisation legislation" |
| g118 | EDIT | Fact group ['Article 15'] misses 'Art. 15', omits the CRA Art. 12(1) / EU declaration of conformity condition reflected in Art. 42(3) and Omnibus Recital 19, and group 1 misses valid phrasings. | Omnibus Art. 1(18): "such systems shall be deemed to comply with the cybersecurity requirements set out in Article 15 of this Regulation." |
| g119 | KEEP | Gold date (2 December 2027), Annex III(3)(a) classification, deadline_calculator call, and refs accurately reflect Art. 113(c)(i) as amended by Omnibus Art. 1(40)(b). | Omnibus Art. 1(40)(b): "2 December 2027 as regards AI systems classified as high-risk pursuant to Article 6(2) and Annex III" |
| g120 | KEEP | Gold date (2 August 2028), Annex I Sec. A(2) toy-safety classification, deadline_calculator call, and refs accurately reflect Art. 113(c)(ii) as amended by Omnibus Art. 1(40)(b). | Omnibus Art. 1(40)(b): "2 August 2028 as regards AI systems classified as high-risk pursuant to Article 6(1) and Annex I" |
| g121 | KEEP | Gold deadline (2 August 2030), deadline_calculator call, and refs accurately reflect amended Art. 111(2) for legacy high-risk AI systems used by public authorities. | Omnibus Art. 1(39)(a): "providers and deployers of high-risk AI systems intended to be used by public authorities shall take the necessary steps to comply... by 2 August 2030." |
| g122 | EDIT | Fact group 1 misses singular 'significant modification'/'significantly modified' and the rubric lacks a conditional/negative check so an answer claiming unconditional coverage still passes. | Omnibus Art. 1(39)(a): "only if, as from that date, those systems are subject to significant changes in their designs." |
| g123 | KEEP | Gold date (2 December 2027), deadline_calculator call, and refs accurately reflect Art. 27(1) (Chapter III Section 3) for Annex III(5)(c) life-insurance pricing under amended Art. 113(c)(i). | Omnibus Art. 1(40)(b): "Chapter III, Sections 1, 2, and 3, with the exception of Article 6(5), shall apply from:" / "2 December 2027" |
| g124 | KEEP | Gold date (2 August 2028), deadline_calculator call, and refs accurately reflect Omnibus Art. 1(40)(b) postponing Annex I Sec. A(7) pressure-equipment high-risk rules from 2 August 2027. | Omnibus Art. 1(40)(b): "2 August 2028 as regards AI systems classified as high-risk pursuant to Article 6(1) and Annex I" |
| g125 | EDIT | Question omits the word 'AI' ('sells a platform') and uses present tense as of 2026-12-08, creating an Art. 111(2) legacy-grandfathering ambiguity; rephrasing to a planned EU launch of an AI platform makes the gold unambiguous. | AI Act Annex III(4)(b): "AI systems intended to be used... to allocate tasks based on individual behaviour or personal traits or characteristics" |
| g126 | KEEP | Gold date (2 December 2027), fine (max of EUR 15m and 3% of EUR 2bn = EUR 60m), tools, refs, and facts are legally exact and unambiguous. | AI Act Article 99(4)(e): "up to EUR 15 000 000 or... up to 3 % of its total worldwide annual turnover... obligations of deployers pursuant to Article 26" |
| g127 | KEEP | Gold high-risk classification, fine (SMC lower of EUR 15m and 3% of EUR 600m = EUR 15m), tool call, refs, and facts accurately reflect Art. 99(4)(c) and Omnibus Art. 1(38)(c) (Art. 99(6a)). | Omnibus Art. 1(38)(c): "each fine referred to in paragraphs 4 and 5 shall be up to the percentages or amount referred therein, whichever is lower." |
| g128 | KEEP | Gold date (2 August 2028), fine (max of EUR 7.5m and 1% of EUR 3bn = EUR 30m), tools, refs, and facts accurately reflect Annex I Sec. A(12) IVDR, Omnibus Art. 1(40)(b), and Art. 99(5). | AI Act Article 99(5): "misleading information to notified bodies or national competent authorities... up to EUR 7 500 000 or... up to 1 %" |
| g129 | EDIT | Fact group ['EU database'] lacks an affirmative registration check (so a wrong 'no' answer passes) and misses valid variants 'European Union database' and 'Article 71'. | AI Act Article 49(1): "the provider or, where applicable, the authorised representative shall register themselves and their system in the EU database referred to in Article 71." |
| g130 | KEEP | Gold classification (Annex III(1)(c), outside Art. 5(1)(f) workplace/education ban), date (2 December 2027), fine (max of EUR 15m and 3% of EUR 400m = EUR 15m), tools, and refs are all exact. | AI Act Annex III(1)(c): "AI systems intended to be used for emotion recognition." |
| g131 | KEEP | Gold fine (SME lower of EUR 15m and 3% of EUR 50m = EUR 1.5m), date (2 December 2027), tools, refs, and facts accurately reflect Art. 24(1), Art. 99(4)(d)/(6), and Omnibus Art. 1(40)(b). | AI Act Article 99(6): "In the case of SMEs, including start-ups, each fine referred to in this Article shall be up to the percentages or amount" |
| g132 | EDIT | Saying 'annual turnover EUR 150 million, not an SME' fails to exclude SMC status right at the SMC threshold (which would yield EUR 4.5m under Art. 99(6a) instead of EUR 15m); specifying 'neither an SME nor an SMC' fixes the ambiguity. | AI Act Annex I Section A(8): "Regulation (EU) 2016/424 of the European Parliament and of the Council of 9 March 2016 on cableway installations" |
| g133 | EDIT | Fact group 1 misses Art. 27(1)'s verbatim wording 'assessment of the impact on fundamental rights', and expected_refs requires 'AI Act Article 26' despite no Art. 26 fact being tested. | AI Act Article 49(3): "deployers that are public authorities... shall register themselves, select the system and register its use in the EU database referred to in Article 71." |
| g134 | EDIT | Present-tense 'selling an AI that marks school essays' on 2026-12-08 triggers Art. 111(2) legacy grandfathering and a potential 2 August 2030 public-authority deadline for public schools; wording as a new AI under development fixes the ambiguity. | AI Act Annex III(3)(b): "AI systems intended to be used to evaluate learning outcomes, including when those outcomes are used to steer the learning process" |
| g135 | EDIT | As a missing_facts question, the rubric lacks a check that classification depends on missing details, and groups 1-2 miss natural phrasings like 'what the AI does', 'how it is used', 'MDR', and 'IVDR'. | AI Act Article 6(1)(a): "the AI system is intended to be used as a safety component of a product, or the AI system is itself a product" |
| g136 | EDIT | Rubric omits a conditional/'depends' check for missing_facts, group 1 misses plural 'public bodies'/'public service', and group 2 fails Art. 27(1)'s verbatim 'points 5(b) and (c) of Annex III'. | AI Act Article 27(1): "bodies governed by public law, or... private entities providing public services, and deployers... referred to in points 5 (b) and (c) of Annex III" |
| g137 | EDIT | Tools should expect bare {tool: fine_calculator} for a missing_facts fine query (matching main_graph.py and q16/h43/h44), facts should use eur:15000000 and check higher vs lower caps plus 'revenue'/'start-up'. | AI Act Article 99(4): "administrative fines of up to EUR 15 000 000 or... up to 3 % of its total worldwide annual turnover... whichever is higher" |
| g138 | EDIT | Plain substring 'Annex I' matches 'Annex III', 'Annex VI', and 'Annex VII', allowing answers omitting Annex I to pass; rubric also lacks conditional/'depends' and sectoral/internal-control checks. | Omnibus Art. 1(19): "For high-risk AI systems covered by the Union harmonisation legislation listed in Section A of Annex I, the provider of the system shall follow" |
| g139 | EDIT | Fact group 1 (['inform', 'tell', 'notify']) falsely passes on Art. 27(3) authority notification alone while missing 'disclose'/'advise', and group 2 misses Art. 27(1)'s verbatim 'impact on fundamental rights'. | AI Act Article 26(11): "shall inform the natural persons that they are subject to the use of the high-risk AI system." |
| g140 | KEEP | Gold law, ref, and all three fact groups accurately and fairly test Art. 26(5) deployer duties (suspend use, inform provider/distributor, inform market surveillance authority). | AI Act Article 26(5): "they shall, without undue delay, inform the provider or distributor and the relevant market surveillance authority, and shall suspend the use of that system." |
| g141 | EDIT | Fact group 3 (['register']) trivially matches 'not registered' without testing the ministry's own Art. 49(3) registration duties, and groups 1-2 miss natural phrasings like 'cannot deploy' and 'contact the provider'. | AI Act Article 26(8): "they shall not use that system and shall inform the provider or the distributor." |
| g142 | EDIT | Fact group 2 misses hyphenated/singular forms ('6-month'/'six-month') unlike group 1's regex, and omits the statutory 'at least'/'minimum' qualifier from Art. 19(1). | AI Act Article 19(1): "the logs shall be kept for a period appropriate to the intended purpose of the high-risk AI system, of at least six months" |
| g143 | KEEP | Gold law, ref, and all three fact groups accurately and fairly test Art. 22(1) and Art. 22(3)(b) for a third-country provider's EU authorised representative. | AI Act Article 22(1): "providers established in third countries shall, by written mandate, appoint an authorised representative which is established in the Union." |
| g144 | EDIT | Facts omit three core elements of Art. 22(4)'s two-sentence rule: notifying immediately, informing the relevant notified body where applicable, and stating the reasons for termination. | AI Act Article 22(4): "shall terminate the mandate... immediately inform the relevant market surveillance authority... the relevant notified body... and the reasons therefor." |
| g145 | EDIT | Unreviewed by Neon: a completely correct answer using numeral '2' and verb 'verify' ('at least 2 natural persons must separately verify') fails both current fact groups; rubric also omits the separate/competence-training-authority qualifier. | AI Act Article 14(5): "no action or decision is taken by the deployer... unless that identification has been separately verified and confirmed by at least two natural persons" |
| g146 | EDIT | Unreviewed by Neon: expected_refs requires 'AI Act Annex III(3)' even though the prompt presupposes high-risk provider status and asks only about Art. 9, and group 3 should also accept 'thresholds'. | AI Act Article 9(8)-(9): "carried out against prior defined metrics and probabilistic thresholds... likely to have an adverse impact on persons under the age of 18" |
| g147 | EDIT | Unreviewed by Neon: rubric has no polarity check so a wrong answer claiming the vendor may withhold accuracy metrics from instructions for use passes all three groups. | AI Act Article 15(3): "The levels of accuracy and the relevant accuracy metrics of high-risk AI systems shall be declared in the accompanying instructions of use." |
| g148 | EDIT | Unreviewed by Neon: expected_refs unnecessarily requires 'AI Act Article 3' when Art. 25 and Art. 43(4) state the full rule, and groups 2-3 miss valid phrasings like 'makes you the provider' and 'another conformity assessment'. | AI Act Article 43(4): "shall undergo a new conformity assessment procedure in the event of a substantial modification" |
| g149 | EDIT | Unreviewed by Neon: fact group 1 misses natural phrasings like 'affix the CE marking digitally' or 'CE marking in digital form'. | AI Act Article 48(2): "For high-risk AI systems provided digitally, a digital CE marking shall be used, only if it can easily be accessed via the interface" |
| g150 | KEEP | Unreviewed by Neon: gold law, ref, and both fact groups accurately and fairly test the explicit Annex III(5)(b) financial-fraud detection carve-out. | AI Act Annex III(5)(b): "evaluate the creditworthiness of natural persons or establish their credit score, with the exception of AI systems used for the purpose of detecting financial fraud" |

```yaml
g101:
  facts:
  - - internal control
    - Annex VI
    - self-assessment
    - self assessment
    - assess it yourselves
    - assess conformity yourselves
  - - no notified body
    - without a notified body
    - without involving a notified body
    - does not provide for the involvement of a notified body
    - no involvement of a notified body
    - re:(?:no|without|not|don't|do not|doesn't|does not|never)\b[^.\n]{0,45}\bnotified bod
    - re:notified bod[^.\n]{0,35}\b(?:not|no)\b
g102:
  facts:
  - - Annex VII
    - Annex 7
  - - notified body
    - notified bodies
  - - harmonised standards
    - harmonized standards
    - common specifications
  - - re:(?:cannot|can't|may not|not allowed|not permitted|not eligible|not available|no self[- ]assessment|must follow|must
      use|must undergo|must involve|required to follow|required to involve|mandatory|have to involve|has to be involved)
g103:
  facts:
  - - narrow procedural task
    - procedural task
    - preparatory task
  - - document
    - written assessment
    - record the assessment
    - record your assessment
    - record of
  - - register
    - registration
    - EU database
g104:
  facts:
  - - profiling
    - re:profiles (?:of )?(?:natural persons|candidates|applicants|individuals)
  - - always
    - remains high-risk
    - still high-risk
    - is high-risk
    - still high risk
    - is high risk
    - re:(?:considered|classified|treated|deemed|qualif(?:y|ies)) (?:to be |as )?(?:a )?high[- ]risk
g106:
  facts:
  - - corrective action
    - withdraw
    - recall
  - - re:(?:inform|notify|alert|tell|contact|report)\b[^.\n]{0,35}\bprovider
    - provider or importer
    - provider or the importer
  - - competent authorit
    - market surveillance
    - the authorities
    - regulator
    - re:(?:relevant|national|supervisory) authorit
g107:
  facts:
  - - re:(?:considered|treated|deemed|qualif(?:y|ies)|becom(?:e|es|ing)|makes? you|you (?:are|would be|will be))\s+(?:to be\s+|as\s+)?(?:a|the)\s+provider
    - re:take on (?:the )?(?:role|obligations) of (?:a |the )?provider
  - - no longer
    - re:ceases? to be
    - re:stops? being
    - loses provider
  - - re:co-?operat
    - re:assist
    - technical access
    - technical documentation
g110:
  facts:
  - - Section B
  - - 6(1)
  - - 60a
  - - 102 to 112
    - 102-112
    - 102–112
g111:
  facts:
  - - not a safety component
    - not qualify as a safety component
    - not qualify as safety component
    - not qualify as safety components
    - isn't a safety component
    - not considered a safety component
    - not be considered a safety component
    - not count as a safety component
    - re:(?:not|isn't|never|won't|does not|would not)\b[^.\n]{0,30}\bsafety component
  - - performance optimisation
    - performance optimization
    - optimising performance
    - optimizing performance
    - service efficiency
    - non-safety
    - not related to safety
    - unrelated to safety
    - convenience
  - - endanger
    - failure or malfunctioning
    - failure or malfunction
    - re:(?:risk|harm|threat|compromis)\w*[^.\n]{0,35}health and safety
g112:
  expected_refs:
  - AI Act Article 6
  - Omnibus Art. 1(8)
  facts:
  - - not high-risk
    - not be high-risk
    - not considered high-risk
    - isn't high-risk
    - not classified as high-risk
    - not a high-risk
    - not high risk
    - not considered to be high-risk
    - does not make it high-risk
    - not fulfil
    - not fulfilling
    - not meet the condition
    - not satisfy
    - re:(?:not|isn't|does not|do not|would not|won't)\b[^.\n]{0,35}\b(?:high[- ]risk|fulfil|meet|satisfy|qualify)
  - - health and safety
    - health or safety
g113:
  expected_refs:
  - AI Act Article 11
  - Omnibus Art. 1(10)
  facts:
  - - re:^\W*no\b
    - no longer
    - not true
    - extended to
    - now includes
    - now covers
    - re:(?:smcs?|small mid-caps?)\b[^.\n]{0,35}\b(?:may|can|allowed|permitted|eligible)
  - - simplified
    - simplify
  - - SMC
    - small mid-cap
  - - re:\b(?:form|template)\b
  forbidden:
  - only SMEs\b[^.\n]{0,25}\b(?:can|may|allowed|permitted)
  - SMCs?\b[^.\n]{0,25}\b(?:cannot|can't|may not|not eligible|not allowed)
g114:
  facts:
  - - re:^\W*yes\b
    - re:SMEs?\b[^.\n]{0,45}\b(?:may|can|qualify|eligible|allowed|permitted|now)
    - extended to all SMEs
    - extended to SMEs
    - no longer limited to micro
  - - re:simplif
    - simpler
    - lighter
  - - proportionate
    - proportional
    - size
  - - partner
    - linked
    - independent
    - 2003/361
g115:
  facts:
  - - re:^\W*yes\b
    - still need
    - still required
    - must perform
    - must conduct
    - must carry out
    - required to perform
    - required to conduct
    - prior to deploy
    - before deploy
  - - fundamental rights impact assessment
    - FRIA
    - impact on fundamental rights
  - - cross-referenc
    - cross referenc
    - include relevant parts
    - include the relevant parts
    - incorporate relevant parts
    - refer to relevant sections
    - reference relevant sections
    - relevant sections of
g116:
  expected_refs:
  - Omnibus Art. 1(6)
  facts:
  - - re:^\W*yes\b
    - re:deployers?\b[^.\n]{0,45}\b(?:may|can|allowed|permitted|now)
  - - 4a
  - - strictly necessary
  - - synthetic
    - anonymis
    - anonymiz
    - other data
  - - pseudonymis
    - pseudonymiz
    - access control
    - confidential
    - re-use
    - reuse
    - security
  - - delet
    - eras
    - retention period
g117:
  expected_refs:
  - AI Act Article 43
  - Omnibus Art. 1(19)
  facts:
  - - re:(?:follow|use|apply|undergo|subject to)\s+(?:the\s+)?(?:relevant\s+)?(?:MDR|2017/745|medical devices?|Union harmoni[sz]ation|Section
      A|sectoral)
    - re:(?:MDR|2017/745|medical devices? regulation|Section A of Annex I)\b[^.\n]{0,35}\b(?:procedure|conformity assessment|route|applies|governs|prevails)
  - - conformity assessment
  forbidden:
  - (?:must|should|shall|need to)\s+follow\s+(?:the\s+)?(?:AI Act(?:'s)?\s+)?(?:own\s+)?Annex III
g118:
  facts:
  - - deemed to comply
    - deemed compliant
    - presumed
    - presumption
    - treated as compliant
    - considered compliant
    - considered to comply
    - no need to demonstrate separately
    - not have to demonstrate cybersecurity separately
    - re:no separate\b[^.\n]{0,25}\bcybersecurity
  - - re:Art(?:icle|\.)?\s*15\b
  - - 12(1)
    - Article 12
    - Art. 12
    - declaration of conformity
    - 2024/2847
g122:
  facts:
  - - significant change
    - significant design change
    - significantly changed
    - significant modification
    - significant design modification
    - significantly modified
    - significant modifications to their design
    - changes in their design
  - - only if
    - unless
    - exempt
    - grandfathered
    - not apply
    - do not apply
    - will not apply
    - won't apply
    - not subject
    - not covered
  - - date:2027-12-02
g125:
  question: We're an SME (annual turnover EUR 20 million) developing an AI platform for launch in the EU that assigns delivery
    jobs to gig workers based on their past behaviour and personal ratings. Is that high-risk, when do the rules start to
    bind us, and what's the maximum fine if we later breach our provider obligations?
g129:
  facts:
  - - re:^\W*yes\b
    - re:(?<!not )(?<!n't )\b(?:must|required to|have to|need to|shall)\s+register
    - registration obligation
    - registration is required
  - - EU database
    - European Union database
    - Article 71
    - Art. 71
  - - eur:240000
  forbidden:
  - (?:do not|don't|does not|not required to|no need to)\s+(?:have to\s+)?register
g132:
  question: We're a large ski-lift manufacturer (annual turnover EUR 150 million, neither an SME nor an SMC). Our AI monitors
    cable tension and stops the cableway if something is wrong; the cableway rules require a notified body. Is that AI high-risk,
    from what date, and what's the top fine for breaching our provider obligations?
g133:
  expected_refs:
  - AI Act Annex III(5)
  - AI Act Article 27
  - AI Act Article 49
  facts:
  - - fundamental rights impact assessment
    - FRIA
    - impact on fundamental rights
  - - register
    - registration
    - EU database
g134:
  question: We're a small mid-cap (turnover EUR 250 million) developing a new AI for launch in the EU that marks school essays
    and sets final grades. From when must we comply as a high-risk provider, and what is the most we could be fined for breaching
    provider obligations?
g135:
  facts:
  - - depends
    - cannot determine
    - can't determine
    - more information
    - not enough information
    - need to know
    - not automatically
    - cannot tell
    - can't tell
    - it is not possible
    - clarif
  - - purpose
    - function
    - how it is used
    - what the AI
    - what the system
    - what it does
    - what it is used for
    - what it's used for
    - use case
  - - medical device
    - MDR
    - IVDR
    - third-party conformity assessment
    - third party conformity assessment
    - notified body
    - Annex I
g136:
  facts:
  - - depends
    - only if
    - only required
    - only applies
    - need to know
    - cannot determine
    - can't determine
    - more information
    - not all deployers
    - whether you
  - - public law
    - public bod
    - public authorit
    - public service
    - public sector
    - public entit
  - - creditworth
    - credit scor
    - life and health insurance
    - insurance
    - re:5\s*\(b\)
    - re:5\s*\(c\)
g137:
  tools:
  - tool: fine_calculator
  facts:
  - - turnover
    - revenue
    - sales
  - - SME
    - SMC
    - small mid-cap
    - small and medium
    - small or medium
    - start-up
    - startup
    - size of the company
    - company size
  - - eur:15000000
  - - re:\b(?:3|three)\s*(?:%|per ?cent\b)
  - - higher
    - greater
  - - lower
    - smaller
    - lesser
g138:
  facts:
  - - depends
    - need to know
    - cannot determine
    - can't determine
    - more information
    - whether
  - - re:\bAnnex I\b
  - - Section A
    - harmonisation legislation
    - harmonization legislation
    - sectoral
    - product legislation
  - - Annex III
    - Annex VI
    - internal control
  - - harmonised standards
    - harmonized standards
    - common specifications
g139:
  facts:
  - - re:(?:inform|tell|notify|disclose|advise|alert|make aware|let)\b[^.\n]{0,65}\b(?:applicants?|natural persons?|individuals?|customers?|them|people)
    - subject to the use of
  - - fundamental rights impact assessment
    - FRIA
    - fundamental rights assessment
    - impact on fundamental rights
g141:
  facts:
  - - not use
    - cannot use
    - can't use
    - must not
    - may not use
    - should not use
    - not go ahead
    - re:(?:cannot|can't|may not|not allowed to|not permitted to|prohibited from)\s+(?:go ahead|deploy|proceed|us(?:e|ing))
  - - re:(?:inform|notify|tell|alert|contact)\b[^.\n]{0,35}\b(?:provider|vendor|distributor)
    - provider or the distributor
    - provider or distributor
  - - register themselves
    - register yourself
    - register yourselves
    - register the ministry
    - register as a deployer
    - register your organisation
    - register your organization
    - select the system
    - register its use
    - register your use
    - register the use
g142:
  facts:
  - - re:\b(?:10|ten)[- ]years?\b
  - - re:\b(?:6|six)[- ]months?\b
  - - at least
    - minimum
g144:
  facts:
  - - terminate
    - end the mandate
    - end your mandate
    - termination
  - - market surveillance
  - - notified body
  - - reason
    - why
    - grounds
  - - immediately
    - without delay
    - promptly
g145:
  facts:
  - - at least two
    - at least 2
    - re:\b(?:two|2)\s+(?:separate\s+|independent\s+|qualified\s+|competent\s+)?(?:natural\s+persons?|persons?|people|individuals?|humans?|reviewers?|operators?)
  - - verify
    - verified
    - verification
    - confirm
    - confirmed
    - confirmation
  - - separately
    - independently
    - competence
    - training
    - authority
g146:
  expected_refs:
  - AI Act Article 9
  facts:
  - - continuous
    - iterative
    - lifecycle
    - life cycle
    - ongoing
  - - under the age of 18
    - under 18
    - minors
    - children
    - vulnerable
  - - metrics
    - probabilistic thresholds
    - thresholds
g147:
  facts:
  - - re:^\W*no\b
    - not allowed
    - cannot withhold
    - can't withhold
    - may not withhold
    - must declare
    - must provide
    - must include
    - must contain
    - must disclose
    - shall be declared
    - shall contain
    - required to declare
    - required to disclose
    - required to provide
    - required to include
  - - instructions for use
    - instructions of use
  - - accuracy
  - - metric
  forbidden:
  - (?:is|are) allowed to withhold
  - (?:can|may) withhold (?:the )?(?:level of )?accuracy
g148:
  expected_refs:
  - AI Act Article 25
  - AI Act Article 43
  facts:
  - - substantial modification
  - - re:(?:considered|treated|deemed|qualif(?:y|ies)|becom(?:e|es|ing)|makes? you|you (?:are|would be|will be))\s+(?:to be\s+|as\s+)?(?:a|the)\s+provider
    - provider obligations
    - obligations of a provider
    - obligations of the provider
  - - new conformity assessment
    - fresh conformity assessment
    - another conformity assessment
    - conformity assessment again
    - redo the conformity assessment
    - repeat the conformity assessment
    - re-run the conformity assessment
    - reassess conformity
    - re-assess conformity
g149:
  facts:
  - - digital CE marking
    - digital CE mark
    - re:CE mark(?:ing)?\b[^.\n]{0,25}\bdigital|digital\b[^.\n]{0,25}\bCE mark
  - - interface
    - machine-readable code
    - machine readable code
    - electronic means
  - - re:\b(?:10|ten)[- ]years?\b
```

## gen-B.yaml (17 KEEP / 31 EDIT / 2 DROP)

| id | decision | reason | evidence quote |
|---|---|---|---|
| g201 | KEEP | Rubric accurately tests Art. 50(1) and Art. 50(5) (AI interaction notice, timing, obvious exception); despite earlier synonym suggestions, the existing groups already cover exact statutory wording and natural paraphrases fairly. | AI Act Article 50(1): "informed that they are interacting with an AI system, unless this is obvious from the point of view of a natural person" |
| g202 | KEEP | Gold and rubric accurately reflect Art. 5(1)(f) banning workplace emotion inference outside medical or safety reasons. | AI Act Article 5(1)(f): "the use of AI systems to infer emotions of a natural person in the areas of workplace and education institutions" |
| g203 | EDIT | Rubric omits the core negative answer (retail customer emotion recognition is not banned under Art. 5(1)(f)), unnecessarily requires citing Art. 3 and mentioning education, and has narrow workplace/inform phrasing. | AI Act Article 50(3): "Deployers of an emotion recognition system or a biometric categorisation system shall inform the natural persons exposed thereto of the operation of the system" |
| g204 | KEEP | Rubric accurately tests Art. 5(1)(e) untargeted facial scraping prohibition; despite earlier synonym suggestions, any grounded answer citing Art. 5(1)(e) will naturally use 'prohibited'/'banned'/'not allowed' and 'untargeted'. | AI Act Article 5(1)(e): "AI systems that create or expand facial recognition databases through the untargeted scraping of facial images from the internet or CCTV footage" |
| g205 | EDIT | Art. 2(10) fully answers the personal non-professional exclusion without requiring a separate Art. 3 citation, and fact groups miss direct answers like 'do not have to' and 'non-professional activity'. | AI Act Article 2(10): "This Regulation does not apply to obligations of deployers who are natural persons using AI systems in the course of a purely personal non-professional activity." |
| g206 | EDIT | Rubric never checks that the military-only drone product is excluded from the AI Act, and group 3 misses common valid phrasings for the private-security product ('will apply', 'would apply', 'Regulation applies'). | AI Act Article 2(3): "used with or without modification exclusively for military, defence or national security purposes, regardless of the type of entity carrying out those activities" |
| g207 | EDIT | Rubric omits checking the core answer that the AI Act does not apply during the current research stage, and 'scientific research' misses 'research and development' from Art. 2(6)/(8). | AI Act Article 2(6): "specifically developed and put into service for the sole purpose of scientific research and development" |
| g208 | EDIT | Requiring 'high-risk' and 'Article 5' penalizes a concise, accurate answer focused on why the open-source chatbot is still subject to Art. 50, while no fact checks that the exemption does not fully exclude it or matches 'Article 5 or 50'. | AI Act Article 2(12): "placed on the market or put into service as high-risk AI systems or as an AI system that falls under Article 5 or 50" |
| g209 | EDIT | Rubric omits checking that satirical deep fakes still require disclosure (it is a lighter rule, not a full exemption) and unnecessarily requires citing Art. 3 alongside Art. 50. | AI Act Article 50(4): "limited to disclosure of the existence of such generated or manipulated content in an appropriate manner that does not hamper the display or enjoyment" |
| g210 | EDIT | Rubric omits checking the negative answer to the yes/no question (labelling is not required when the Art. 50(4) editorial exception applies), allowing the opposite conclusion to pass. | AI Act Article 50(4): "where the AI-generated content has undergone a process of human review or editorial control and where a natural or legal person holds editorial responsibility" |
| g211 | EDIT | Art. 53(1)(a)-(d) completely states all four core GPAI model-provider obligations tested by the facts; requiring separate Annex XI and Annex XII citations unfairly penalizes complete Art. 53 answers. | AI Act Article 53(1)(d): "draw up and make publicly available a sufficiently detailed summary about the content used for training of the general-purpose AI model" |
| g212 | KEEP | Rubric accurately and fairly tests Art. 54(1) and 54(3)(b) (authorised representative, written mandate, 10-year documentation retention). | AI Act Article 54(1): "providers established in third countries shall, by written mandate, appoint an authorised representative which is established in the Union." |
| g213 | EDIT | Question only asks which obligations still apply, yet rubric requires exempted duties ('technical documentation', 'authorised representative') and Art. 54 (third-country providers only, not stated in question). | AI Act Article 53(2): "The obligations set out in paragraph 1, points (a) and (b), shall not apply to providers of AI models" |
| g214 | EDIT | Rubric omits who must be notified under Art. 52(1) (the Commission) and misses common inflections like 'notifying'/'inform' and singular 'argument'. | AI Act Article 52(1): "the relevant provider shall notify the Commission without delay and in any event within two weeks after that requirement is met" |
| g215 | EDIT | Group 2 ('assess and mitigate', 'mitigate', 'risk assessment') misses the very natural gerund/noun phrasing 'assessing and mitigating systemic risks' or 'risk mitigation'. | AI Act Article 55(1)(b): "assess and mitigate possible systemic risks at Union level, including their sources" |
| g216 | EDIT | Rubric never checks the actual conclusion that the user's company (not the hired agency) is the provider under Art. 3(3), allowing a wrong answer naming the agency to pass. | AI Act Article 3(3): "places it on the market or puts the AI system into service under its own name or trademark" |
| g217 | EDIT | Question asks whether small companies get 'preference', so a fully correct answer using 'preferential access' or 'prioritised/prioritized' would fail group 2 (['priority']). | AI Act Article 58(2)(d): "access to the AI regulatory sandboxes is free of charge for SMEs, including start-ups, without prejudice to exceptional costs" |
| g218 | EDIT | Group 1 misses common valid paraphrases of Art. 57(12) fine immunity such as 'exempt from administrative fines', 'cannot be imposed', 'will not be imposed', or 'not subject to'. | AI Act Article 57(12): "remain liable under applicable Union and national liability law for any damage inflicted on third parties as a result of the experimentation" |
| g219 | EDIT | Omnibus Art. 1(24) only added Annex I Sec. A to Art. 60(1)-(2) and does not affect Annex III recruitment tools or Art. 60(4)(b)/(f), so requiring it in expected_refs unfairly penalizes accurate answers. | AI Act Article 60(4)(f): "in any case not longer than six months, which may be extended for an additional period of six months, subject to prior notification" |
| g220 | EDIT | Question does not ask about giving volunteers a copy of consent (making ['copy'] unfair), group 2 misses 'without having to explain'/'without explanation', and group 4 misses the verb 'document' ('date and document'). | AI Act Article 61(2): "The informed consent shall be dated and documented and a copy shall be given to the subjects of testing or their legal representative." |
| g221 | KEEP | Law, tools, date (2 Feb 2025), and fine arithmetic (higher of EUR 35m and 7% of EUR 2bn = EUR 140m) are all verified and rubric is fair. | AI Act Article 5(1)(c)(i): "detrimental or unfavourable treatment of certain natural persons or groups of persons in social contexts that are unrelated to the contexts" |
| g222 | EDIT | Because the question only asks when the rule started and the max fine, a direct answer referring to the 'Art. 50(1) transparency obligation' or 'disclosure' without repeating 'inform'/'is an AI' could fail group 1. | AI Act Article 99(6): "up to the percentages or amount referred to in paragraphs 3, 4 and 5, whichever thereof is lower." |
| g223 | KEEP | Law, tools, date (2 Aug 2026 for Art. 101 fines), authority (Commission), and arithmetic (higher of EUR 15m and 3% of EUR 800m = EUR 24m) are verified and fair. | AI Act Article 101(1): "The Commission may impose on providers of general-purpose AI models fines not exceeding 3 % of their annual total worldwide turnover" |
| g224 | EDIT | Rubric omits checking correction of the user's explicit SMC lower-cap misconception, so a wrong answer citing Art. 99(3)'s EUR 35m cap before wrongly applying the lower EUR 28m cap would still pass. | Omnibus Art. 1(38)(c): "each fine referred to in paragraphs 4 and 5 shall be up to the percentages or amount referred therein, whichever is lower." |
| g225 | EDIT | Group 1 misses 'disclosing'/'inform' and the rubric does not verify what must be disclosed under Art. 50(4) (that the deepfake is artificially generated or manipulated). | AI Act Article 50(4): "image, audio or video content constituting a deep fake, shall disclose that the content has been artificially generated or manipulated." |
| g226 | KEEP | Law, tools, date (2 Aug 2025 for Chapter XII penalties except Art. 101), and SME arithmetic (lower of EUR 7.5m and 1% of EUR 10m = EUR 100k) are all verified and fair. | AI Act Article 99(5): "The supply of incorrect, incomplete or misleading information to notified bodies or national competent authorities in reply to a request" |
| g227 | KEEP | Law, tools, date (2 Feb 2025), and arithmetic (higher of EUR 35m and 7% of EUR 300m = EUR 35m) are all verified and fair. | AI Act Article 5(1)(g): "deduce or infer their race, political opinions, trade union membership, religious or philosophical beliefs, sex life or sexual orientation" |
| g228 | KEEP | Law (Art. 55(1)(c) reporting to AI Office without undue delay; Art. 101(1) GPAI fine), tool, and arithmetic (higher of EUR 15m and 3% of EUR 2bn = EUR 60m) are all verified and fair. | AI Act Article 55(1)(c): "keep track of, document, and report, without undue delay, to the AI Office and, as appropriate, to national competent authorities" |
| g229 | EDIT | Group 1 lacks a negation check (allowing a wrong affirmative answer to pass) and misses 'set level', while group 3 should also accept '62(3)' for the single information platform. | Omnibus Art. 1(5) (Art. 4(1)): "This obligation does not require providers or deployers to guarantee any specific level of AI literacy of any individual." |
| g230 | EDIT | Because the question already states the tool 'isn't designed for sexual content', a fully correct answer addressing Art. 5(1a)(a)(ii) without repeating 'intended purpose' would unfairly fail group 1. | Omnibus Art. 1(7)(b) (Art. 5(1a)(a)(ii)): "make that generation or manipulation a reasonably foreseeable and reproducible outcome, without requiring significant technical modification" |
| g231 | EDIT | Bare 'exposure' in group 1 risks false matches on photography lighting terminology, and group 2 fails valid direct answers like 'does not apply', 'excluded', or 'does not qualify as manipulation'. | Omnibus Art. 1(7)(b) (Art. 5(1b)): "does not increase the exposure of any depicted intimate parts or alter the nature of any depicted sexually explicit activities shall not constitute manipulation." |
| g232 | EDIT | Question never asks about sandboxes, so requiring 'priority access' and Omnibus Art. 1(22) (plus definition Art. 1(4)) penalizes complete answers covering SMC fine/other relief; group 2 also misses 'prohibited AI practice'. | Omnibus Art. 1(38)(c): "each fine referred to in paragraphs 4 and 5 shall be up to the percentages or amount referred therein, whichever is lower." |
| g233 | DROP | Duplicate of g114: identical independent 120-employee SME scenario asking whether Omnibus Art. 1(26) (Art. 63(1)) extends simplified QMS beyond microenterprises and on what conditions. | Omnibus Art. 1(26) (Art. 63(1)): "SMEs, including start-ups, may comply with certain elements of the quality management system required by Article 17 in a simplified manner" |
| g234 | DROP | Wrong legal premise and gold: Omnibus Art. 1(41) deleted Machinery from Annex I Section A and added the EU Machinery Regulation (2023/1230) to Section B (point 21), so Art. 60/Omnibus Art. 1(24) does not apply—Art. 60a applies instead, duplicating g235. | Omnibus Art. 1(41)(b) (Annex I Sec. B(21)): "Regulation (EU) 2023/1230 of the European Parliament and of the Council of 14 June 2023 on machinery" |
| g235 | EDIT | Group 1 misses Art. 60a(2)'s exact wording ('frameworks for real-world testing', 'choose to allow'), group 2 misses 'test plan', Section B should be checked, and original AI Act Art. 2(2) did not mention Art. 60a. | Omnibus Art. 1(25) (Art. 60a(2)): "Member States that choose to allow testing as referred to in paragraph 1 shall, individually or jointly, adopt frameworks for real-world testing." |
| g236 | KEEP | Law, date (postponed from 2 Aug 2026 to 2 Aug 2027 by Omnibus Art. 1(22)(a)), empty tools (no sandbox obligation in SCHEDULE), and facts are verified and fair. | Omnibus Art. 1(22)(a) (Art. 57(1)): "establish at least one AI regulatory sandbox at national level, which shall be operational by 2 August 2027." |
| g237 | EDIT | Question asks about 'preferential access', so a correct answer using 'preferential' or 'prioritised/prioritized' would fail group 3 (['priority']); also add 'EU-wide'/'Union-wide' to group 2. | Omnibus Art. 1(22)(c) (Art. 57(3a)): "The AI Office may establish an AI regulatory sandbox at Union level for AI systems covered by Article 75(1)." |
| g238 | EDIT | Rubric requires unasked 'implementing act'/'common rules' while omitting the answer to the first question (signing does not automatically ensure compliance; adherence must be assessed as adequate). | Omnibus Art. 1(20) (Art. 50(7)): "The Commission, taking utmost account of the opinion of the Board, shall assess whether adherence to those codes of practice is adequate to ensure compliance" |
| g239 | EDIT | Art. 111(3) is completely self-contained for legacy GPAI models placed before 2 Aug 2025 (and deadline_calculator cites only Art. 111(3)), so requiring Art. 113 in expected_refs unfairly penalizes accurate answers. | AI Act Article 111(3): "take the necessary steps in order to comply with the obligations laid down in this Regulation by 2 August 2027." |
| g240 | EDIT | Question is purely about GPAI deadlines and grace periods (Art. 113(b)), making Art. 53 unnecessary in expected_refs, and group 2 misses common phrasings like 'have applied since', 'already in effect', and 'without a grace period'. | AI Act Article 113(b): "Chapter III Section 4, Chapter V, Chapter VII and Chapter XII and Article 78 shall apply from 2 August 2025" |
| g241 | KEEP | Law, refs (Art. 4, Art. 113, Omnibus Art. 1(5)), tool (deadline_calculator ai_literacy), and date (2 Feb 2025) are all verified and fair. | AI Act Article 113(a): "Chapters I and II shall apply from 2 February 2025" |
| g242 | KEEP | Law, refs, tool (deadline_calculator transparency), and date (2 Aug 2026) are verified and fair. | AI Act Article 113: "It shall apply from 2 August 2026." |
| g243 | EDIT | Missing-facts fine questions automatically trigger bare fine_calculator (tier overview) in validate_plan, and facts omit the Art. 99(4)(g) tier caps (EUR 15m / 3%) and conflate SME and SMC into one OR-group. | AI Act Article 99(4): "up to EUR 15 000 000 or, if the offender is an undertaking, up to 3 % of its total worldwide annual turnover" |
| g244 | EDIT | Question only asks about systemic-risk classification (Art. 51), making Art. 52 unnecessary in expected_refs; rubric also omits the 10^25 FLOPs threshold and misses 'Commission decision'/'Commission can'. | AI Act Article 51(2): "when the cumulative amount of computation used for its training measured in floating point operations is greater than 1025." |
| g245 | EDIT | Question only asks whether emotion recognition is banned (Art. 5(1)(f)), making Art. 50 unnecessary in expected_refs, and merging 'medical' and 'safety' into one OR-group lets an incomplete answer pass. | AI Act Article 5(1)(f): "except where the use of the AI system is intended to be put in place or into the market for medical or safety reasons" |
| g246 | KEEP | Rubric accurately and fairly checks both missing facts under Art. 54(6) (free and open-source release and absence of systemic risk) for a third-country GPAI model provider. | AI Act Article 54(6): "The obligation set out in this Article shall not apply to providers of general-purpose AI models that are released under a free and open-source licence" |
| g247 | KEEP | Pure GDPR data subject access request question genuinely outside the AI Act and Digital Omnibus, with clean out_of_scope rubric fields. | AI Act Article 2(7) (as amended by Omnibus Art. 1(2)(b)): "Without prejudice to Articles 4a and 59 of this Regulation, this Regulation shall not affect Regulation (EU) 2016/679" |
| g248 | KEEP | Pure German national employment-law notice-period question genuinely outside the AI Act and Digital Omnibus, with clean out_of_scope rubric fields. | AI Act Article 1(2)(a): "harmonised rules for the placing on the market, the putting into service, and the use of AI systems in the Union;" |
| g249 | KEEP | Pure non-AI defective consumer product liability question genuinely outside the AI Act and Digital Omnibus, with clean out_of_scope rubric fields. | AI Act Article 2(9): "This Regulation is without prejudice to the rules laid down by other Union legal acts related to consumer protection and product safety." |
| g250 | KEEP | Pure Irish national R&D tax credit question genuinely outside the AI Act and Digital Omnibus, with clean out_of_scope rubric fields. | AI Act Article 1(2)(a): "harmonised rules for the placing on the market, the putting into service, and the use of AI systems in the Union;" |

```yaml
g203:
  expected_refs:
  - AI Act Article 50
  - AI Act Article 5
  facts:
  - - not banned
    - not prohibited
    - allowed
    - permitted
    - does not ban
    - does not prohibit
    - not covered by the ban
    - only applies to
    - limited to
  - - workplace
    - at work
    - employment
    - employees
  - - inform
    - notify
    - tell the
    - tell customers
    - tell shoppers
    - disclose
    - make customers aware
    - make shoppers aware
g205:
  expected_refs:
  - AI Act Article 2
  facts:
  - - personal non-professional
    - personal, non-professional
    - personal and non-professional
    - purely personal
    - private, non-professional
    - private non-professional
    - non-professional activity
    - personal use
    - private use
  - - does not apply
    - do not apply
    - doesn't apply
    - don't apply
    - not apply
    - exempt
    - not required
    - no obligation
    - not obliged
    - not obligated
    - do not have to
    - don't have to
    - need not
    - don't need to
    - outside the scope
g206:
  facts:
  - - does not apply
    - not apply
    - excluded
    - exempt
    - out of scope
    - outside the scope
    - not covered
    - not subject to
  - - exclusively
    - solely
    - only for military
  - - military, defence or national security
    - military
    - defence
  - - in scope
    - within the scope
    - within scope
    - is covered
    - are covered
    - would be covered
    - fully applies
    - subject to the AI Act
    - falls under the AI Act
    - AI Act applies
    - Regulation applies
    - Act applies
    - does apply
    - will apply
    - would apply
    - not exempt
    - not excluded
g207:
  facts:
  - - does not apply
    - not apply
    - exempt
    - exclud
    - outside the scope
    - out of scope
    - not covered
  - - scientific research
    - research and development
    - scientific R&D
  - - real world conditions
    - real-world conditions
    - real-world testing
    - real world testing
    - testing in real
  - - placed on the market
    - placing on the market
    - put into service
    - putting into service
    - commercialis
    - commercializ
    - sell
g208:
  facts:
  - - does not exempt
    - not exempt
    - still applies
    - still apply
    - still subject
    - still covered
    - does not mean
    - unless
    - exception
    - carve-out
    - carve out
    - not completely exempt
    - not entirely exempt
  - - re:Art(?:icle)?s?\.?\s*(?:5\s+(?:or|and)\s+)?50\b
    - transparency
g209:
  expected_refs:
  - AI Act Article 50
  facts:
  - - deep fake
    - deepfake
    - deep-fake
  - - disclos
    - inform
    - label
    - indicate
  - - satirical
    - satire
    - artistic
    - creative
  - - does not hamper
    - not hamper
    - without hampering
    - doesn't hamper
    - not spoil
    - without spoiling
    - doesn't spoil
    - not interfere
    - doesn't interfere
    - not hinder
    - without hindering
    - not impede
    - without impeding
    - enjoyment
g210:
  facts:
  - - not apply
    - no obligation
    - not required
    - do not need
    - don't need
    - not have to
    - exempt
    - exception
    - need not
  - - human review
    - editorial control
    - reviewed by a human
    - editorial review
    - human editorial
  - - editorial responsibility
    - editorially responsible
    - responsibility for the publication
    - responsible for publication
g211:
  expected_refs:
  - AI Act Article 53
g213:
  expected_refs:
  - AI Act Article 53
  facts:
  - - copyright
  - - summary of the training
    - training content
    - content used for training
    - training data
    - summary about the content
    - training summary
g214:
  facts:
  - - systemic risk
  - - Commission
  - - two weeks
    - 2 weeks
    - 14 days
  - - notify
    - notifying
    - notification
    - inform
  - - argument
    - argue
    - rebut
    - contest
    - challenge
    - demonstrate that
g215:
  facts:
  - - adversarial test
    - red teaming
    - red-teaming
    - model evaluation
  - - mitigat
    - risk assessment
  - - serious incident
  - - cybersecurity
    - cyber security
    - cyber-security
g216:
  facts:
  - - re:\b(?:you|your\s+(?:company|business|firm|organi[sz]ation))\b(?:\s*\([^)]*\))?(?:,\s*not[^,.\n]*,)?\s+(?:are|is|count|counts|qualify|qualifies|would\s+be|will\s+be)\b[^.\n]{0,40}\b(?:the\s+|a\s+)?['"‘’“”]?provider\b
    - re:\bprovider\s+(?:is|would\s+be)\s+(?:you|your\s+(?:company|business|firm|organi[sz]ation))\b
    - re:\b(?:agency|they)\s+(?:is|are)\s+(?:right|correct)\b
    - re:\byou\s+are\s+responsible\b
  - - own name
    - trademark
    - own brand
    - your brand
    - under your name
    - brand name
g217:
  facts:
  - - free of charge
    - without charge
    - no charge
    - no fee
    - at no cost
    - no cost
    - for free
    - free
  - - re:priorit
    - preferential
    - preference
  - - three months
    - 3 months
    - three-month
    - 3-month
g218:
  facts:
  - - no administrative fines
    - no fines
    - not be fined
    - won't be fined
    - will not be fined
    - no fine
    - shall not be imposed
    - cannot be imposed
    - will not be imposed
    - not impose
    - exempt from
    - not subject to
    - immune from
  - - liable
    - liability
  - - good faith
g219:
  expected_refs:
  - AI Act Article 60
  facts:
  - - six months
    - 6 months
    - six-month
    - 6-month
  - - extend
    - extension
    - further six months
    - additional six months
    - another six months
    - another 6 months
    - additional period
    - 12 months
  - - 30 days
    - thirty days
    - 30-day
    - thirty-day
  - - approved
    - approval
    - tacit
    - deemed
g220:
  facts:
  - - withdraw
    - drop out
    - pull out
    - opt out
  - - justification
    - without explaining
    - without having to explain
    - without explanation
    - no explanation
    - without giving reasons
    - without giving a reason
    - without providing a reason
    - no reason
  - - delet
    - erase
    - erasure
  - - dated and documented
    - document
    - written record
    - record
g222:
  facts:
  - - interacting with an AI
    - interacting with AI
    - talking to an AI
    - speaking with an AI
    - is an AI
    - inform
    - disclos
    - transparency
  - - date:2026-08-02
  - - eur:600000
g224:
  facts:
  - - prohibit
    - re:\bban(?:s|ned|ning)?\b
    - not allowed
    - forbidden
    - not permitted
    - unlawful
    - illegal
  - - date:2025-02-02
  - - eur:35000000
  - - re:paragraphs?\s*4\s*and\s*5
    - re:paras?\.?\s*4\s*and\s*5
    - re:99\(4\)\s*(?:and|&)\s*(?:99\()?5\)?
    - re:(?:does\s+not|doesn't|not)\s+(?:apply|cover|extend|include)\b[^.\n]{0,60}(?:article\s*5|art\.?\s*5|prohibited|paragraph\s*3|99\(3\))
    - re:whichever\s+is\s+higher|higher\s+(?:of|cap|amount)
g225:
  facts:
  - - disclos
    - label
    - inform
    - indicate
  - - artificially generated
    - manipulated
    - AI-generated
    - deep fake
    - deepfake
    - synthetic
  - - date:2026-08-02
  - - eur:18000000
g229:
  facts:
  - - does not require
    - not required
    - do not have to
    - don't have to
    - need not
    - no requirement
    - no obligation
  - - guarantee
    - specific level
    - set level
    - certain level
  - - practical examples
    - examples of how to comply
  - - single information platform
    - information platform
    - 62(3)
g230:
  facts:
  - - intended purpose
    - intended use
    - designed for
    - intended for
    - not intended
  - - reasonably foreseeable
  - - safeguards
    - safety measures
  - - date:2026-12-02
g231:
  facts:
  - - increase the exposure
    - increasing the exposure
    - increase exposure
    - increases exposure
    - more exposure
    - expose more
    - further expose
    - reveal more
  - - not constitute manipulation
    - not count as manipulation
    - not considered manipulation
    - isn't manipulation
    - is not manipulation
    - does not constitute
    - not treated as manipulation
    - does not qualify as manipulation
    - does not amount to manipulation
    - does not apply
    - not apply
    - not prohibited
    - excluded
    - exempt
g232:
  expected_refs:
  - AI Act Article 99
  - Omnibus Art. 1(38)
  facts:
  - - whichever is lower
    - lower of
    - the lower
    - lower cap
    - smaller of
    - lesser of
    - whichever is less
  - - re:prohibited\s+(?:AI\s+)?practices?
    - re:Art(?:icle)?\.?\s*5\b
    - 99(3)
    - re:para(?:graph)?\.?\s*3\b
    - re:paragraphs?\s*4\s*and\s*5
g235:
  expected_refs:
  - Omnibus Art. 1(25)
  - AI Act Annex I
  facts:
  - - Member States may allow
    - Member State may allow
    - Member States can allow
    - Member State allows
    - Member State permits
    - Member States permit
    - choose to allow
    - if the Member State
    - depends on the Member State
    - whether the Member State
    - Member State has adopted
    - national framework
    - testing framework
    - framework for real-world testing
    - frameworks for real-world testing
  - - Section B
    - Sec. B
  - - testing plan
    - test plan
  - - 60a
g237:
  facts:
  - - AI Office
  - - Union level
    - EU level
    - EU-level
    - Union-level
    - EU-wide
    - Union-wide
  - - re:priorit
    - preferential
g238:
  facts:
  - - not automatic
    - does not automatic
    - doesn't automatic
    - adherence
    - adhere
    - depends on
    - not enough
    - not sufficient
  - - Commission
  - - adequate
    - adequacy
    - inadequate
    - sufficient
g239:
  expected_refs:
  - AI Act Article 111
g240:
  expected_refs:
  - AI Act Article 113
  facts:
  - - date:2025-08-02
  - - no grace period
    - without a grace period
    - not eligible for a grace period
    - no transition
    - no transitional
    - from day one
    - at launch
    - from launch
    - upon release
    - when placed on the market
    - immediately
    - already apply
    - already applies
    - already in effect
    - already in force
    - have applied since
    - applied since
    - from the moment
    - as soon as
g243:
  tools:
  - tool: fine_calculator
  facts:
  - - eur:15000000
  - - re:\b(?:3|three)\s*(?:%|per ?cent\b)
  - - turnover
    - revenue
  - - SME
    - small and medium
    - small or medium
  - - SMC
    - small mid-cap
    - small midcap
g244:
  expected_refs:
  - AI Act Article 51
  facts:
  - - floating point
    - floating-point
    - FLOP
    - compute
    - computation
  - - re:10(?:\s*(?:\^\{?|\*\*|to the (?:power of )?)\s*25\}?|²⁵|25)\b
  - - designat
    - decision of the Commission
    - Commission decision
    - Commission decides
    - Commission may
    - Commission can
    - re:Commission[^.\n]{0,30}(?:decid|classif|determin|designat)
g245:
  expected_refs:
  - AI Act Article 5
  facts:
  - - workplace
    - work
  - - education
    - school
  - - medical
  - - safety
```

## gen-C.yaml (12 KEEP / 31 EDIT / 7 DROP)

| id | decision | reason | evidence quote |
|---|---|---|---|
| g301 | EDIT | Fix broken nested-list forbidden [['eur:35000000']] (crashes re.search, unparsed prefix, false-positives on quoting Art. 99(3)) with an anchored regex. | AI Act Article 99(3): "up to EUR 35 000 000 or, if the offender is an undertaking, up to 7 % of its total worldwide annual turnover" |
| g302 | EDIT | Fix broken nested-list forbidden [['eur:21000000']] (crashes re.search and would penalise showing the 7% intermediate calculation) with an anchored regex. | AI Act Article 5(1)(e): "AI systems that create or expand facial recognition databases through the untargeted scraping of facial images from the internet or CCTV footage" |
| g303 | EDIT | Fix broken nested-list forbidden [['eur:35000000']] (crashes re.search and would penalise quoting Art. 99(3)'s EUR 35m threshold) with an anchored regex. | AI Act Article 99(6): "each fine referred to in this Article shall be up to the percentages or amount ... whichever thereof is lower." |
| g304 | EDIT | Fix broken nested-list forbidden [['eur:28000000']] with an anchored regex and broaden fact group 2 to cover valid phrasings of the Art. 99(6a) exclusion. | Omnibus Art. 1(38)(c) (AI Act Article 99(6a)): "each fine referred to in paragraphs 4 and 5 shall be up to the percentages or amount referred therein, whichever is lower." |
| g305 | DROP | Duplicate of g225: tests the same large-company ad-campaign deepfake Art. 50(4) / Art. 99(4)(g) 3%-cap calculation (and has broken nested-list forbidden). | AI Act Article 99(4)(g): "transparency obligations for providers and deployers pursuant to Article 50." |
| g306 | EDIT | Fix broken nested-list forbidden [['eur:6000000']] (crashes re.search and would penalise showing the 3% calculation) with an anchored regex. | AI Act Article 99(4)(f): "requirements and obligations of notified bodies pursuant to Article 31, Article 33(1), (3) and (4) or Article 34;" |
| g307 | DROP | Duplicate of g222: tests the same SME voice-bot Art. 50(1) / Art. 99(4)(g)+(6) 3%-cap calculation (and has broken nested-list forbidden). | AI Act Article 50(1): "AI systems intended to interact directly with natural persons are designed and developed in such a way that the natural persons concerned are informed" |
| g308 | EDIT | Fix broken nested-list forbidden [['eur:18000000']] (crashes re.search and would penalise showing 3% of EUR 600m) with an anchored regex. | AI Act Article 99(4)(e): "obligations of deployers pursuant to Article 26;" |
| g309 | EDIT | Broaden single-phrase fact group ['written agreement'] so correct answers referring to 'the agreement', 'contract', or 'Article 25(4)' do not falsely fail. | Omnibus Art. 1(38)(b) (AI Act Article 99(4)(da)): "obligations of providers and operators pursuant to Article 25(2) and (4)" |
| g310 | EDIT | Fix broken nested-list forbidden [['eur:7500000']] (crashes re.search and would penalise quoting Art. 99(5)'s fixed cap) with an anchored regex. | AI Act Article 99(5): "The supply of incorrect, incomplete or misleading information to notified bodies or national competent authorities in reply to a request" |
| g311 | EDIT | Fix broken nested-list forbidden [['eur:1000000']] (crashes re.search and would penalise showing 1% of EUR 100m) with an anchored regex. | AI Act Article 99(5): "up to EUR 7 500 000 or, if the offender is an undertaking, up to 1 % of its total worldwide annual turnover" |
| g312 | DROP | Duplicate of g226: identical SME start-up with EUR 10m turnover giving inaccurate/misleading info to a regulator -> EUR 100k fine (and has broken nested-list forbidden). | AI Act Article 99(6): "each fine referred to in this Article shall be up to the percentages or amount ... whichever thereof is lower." |
| g313 | EDIT | Fix broken nested-list forbidden [['eur:9000000']] (crashes re.search and would penalise showing 1% of EUR 900m) with an anchored regex. | Omnibus Art. 1(38)(c) (AI Act Article 99(6a)): "each fine referred to in paragraphs 4 and 5 shall be up to the percentages or amount referred therein, whichever is lower." |
| g314 | EDIT | Fix broken nested-list forbidden [['eur:15000000']] (crashes re.search and would penalise quoting Art. 101(1)'s EUR 15m cap) with an anchored regex. | AI Act Article 101(1): "The Commission may impose on providers of general-purpose AI models fines not exceeding 3 % of their annual total worldwide turnover" |
| g315 | KEEP | Legally accurate and rubric is fair: Art. 113(b) sets 2 August 2025 for Chapters VII and XII (except Art. 101), unchanged by Omnibus. | AI Act Article 113(b): "Chapter V, Chapter VII and Chapter XII and Article 78 shall apply from 2 August 2025, with the exception of Article 101;" |
| g316 | EDIT | Fix broken nested-list forbidden [['date:2025-08-02']] (crashes re.search and would penalise explaining Art. 113(b)) with an anchored regex matching heldout h41. | AI Act Article 113: "It shall apply from 2 August 2026." |
| g317 | KEEP | Legally accurate and rubric is fair: Annex X(1) covers SIS and Art. 111(1) gives until 31 December 2030 for pre-2 August 2027 components. | AI Act Article 111(1): "placed on the market or put into service before 2 August 2027 shall be brought into compliance with this Regulation by 31 December 2030." |
| g318 | DROP | Duplicate of g121: identical public-authority legacy Annex III(5)(a) welfare/benefits AI without redesign -> 2 August 2030 deadline under Omnibus Art. 1(39)(a). | Omnibus Art. 1(39)(a) (Art. 111(2)): "high-risk AI systems intended to be used by public authorities shall take the necessary steps to comply ... by 2 August 2030." |
| g319 | KEEP | Legally accurate and rubric is fair: Art. 113(b) applies Chapter III Section 4 from 2 August 2025 and Art. 29(1) directs applications to the notifying authority. | AI Act Article 29(1): "Conformity assessment bodies shall submit an application for notification to the notifying authority of the Member State in which they are established." |
| g320 | EDIT | Fix broken nested-list forbidden [['date:2026-08-02']] (crashes re.search and penalises mentioning the pre-Omnibus date) with an anchored regex. | Omnibus Art. 1(40)(c) (AI Act Article 113(d)): "Articles 102 to 110 shall apply from 27 July 2026." |
| g321 | DROP | Duplicate of g239: identical legacy GPAI model placed on the EU market before 2 August 2025 -> 2 August 2027 compliance deadline under Art. 111(3). | AI Act Article 111(3): "general-purpose AI models that have been placed on the market before 2 August 2025 shall take the necessary steps ... by 2 August 2027." |
| g322 | KEEP | Legally accurate and rubric is fair: AI Act Art. 113 general date of application (covering Art. 85 complaints) is 2 August 2026. | AI Act Article 85: "any natural or legal person having grounds to consider that there has been an infringement of the provisions of this Regulation may submit complaints" |
| g323 | DROP | Duplicate of g119: same Annex III(3) education high-risk deadline -> 2 December 2027 under Omnibus Art. 1(40)(b) (and has broken nested-list forbidden plus legacy tense ambiguity). | Omnibus Art. 1(40)(b) (Art. 113(c)(i)): "2 December 2027 as regards AI systems classified as high-risk pursuant to Article 6(2) and Annex III; and" |
| g324 | DROP | Duplicate of g120: same Annex I Section A third-party-assessed safety-component deadline -> 2 August 2028 under Omnibus Art. 1(40)(b) (and has broken nested-list forbidden). | Omnibus Art. 1(40)(b) (Art. 113(c)(ii)): "2 August 2028 as regards AI systems classified as high-risk pursuant to Article 6(1) and Annex I;" |
| g325 | KEEP | Legally accurate and rubric fairly checks all three parts of the question (MSA recipient, 10-day death deadline, incomplete/initial report) under Art. 73(1),(4),(5). | AI Act Article 73(4): "in the event of the death of a person, the report shall be provided immediately ... but not later than 10 days" |
| g326 | EDIT | Fix broken nested-list forbidden [['re:\b15[- ]days?\b']] (crashes re.search, unparsed re: prefix, false-positives on contrasting Art. 73(2)) and slightly broaden the 2-day regex. | AI Act Article 73(3): "a serious incident as defined in Article 3, point (49)(b), the report... shall be provided immediately, and not later than two days" |
| g327 | EDIT | Broaden all three facts groups so natural paraphrases ('AI system's role', 'key factors', 'your bank') do not falsely fail. | AI Act Article 86(1): "shall have the right to obtain from the deployer clear and meaningful explanations of the role of the AI system in the decision-making procedure" |
| g328 | EDIT | Broaden fact group 2 so valid phrasings like 'your company can', 'a company may', or 'legal entity' do not falsely fail. | AI Act Article 85: "any natural or legal person having grounds to consider that there has been an infringement ... may submit complaints to the relevant market surveillance authority." |
| g329 | EDIT | Add Art. 74(13)(a) conformity condition, accept 'justified request', and replace question-echo 'trade secret' in group 3 with actual Art. 78 protection terms. | AI Act Article 74(13): "Market surveillance authorities shall be granted access to the source code of the high-risk AI system upon a reasoned request and only when both" |
| g330 | EDIT | Broaden the exclusivity fact group to cover natural paraphrases and add a fact group checking the second sub-question (reporting serious incidents to the AI Office). | Omnibus Art. 1(31)(c) (AI Act Article 75(1a)): "subject to the competence of the AI Office pursuant to paragraph 1 of this Article shall report any serious incidents to the AI Office." |
| g331 | EDIT | Broaden group 2 with 'misleading' and add a flexible fact group checking the third sub-question on how a formal decision differs under Art. 75a(3). | Omnibus Art. 1(32) (AI Act Article 75a(3)): "although there is no obligation to provide the information requested, in the case of a voluntary reply, the information must be correct and not misleading" |
| g332 | EDIT | Fix broken nested-list forbidden [['eur:35000000']] with an anchored regex and drop redundant 'AI Act Article 70' from expected_refs. | AI Act Article 100(2): "prohibition of the AI practices referred to in Article 5 shall be subject to administrative fines of up to EUR 1 500 000." |
| g333 | EDIT | Broaden the three single-phrase facts groups to accept plural 'notifying authorities' (used in Art. 28(8)) and natural paraphrases of single application and unified assessment. | Omnibus Art. 1(14) (AI Act Article 28(8)): "The single application and the unified assessment procedure referred to in this paragraph shall also be made available to notified bodies already designated" |
| g334 | EDIT | Broaden both facts groups so valid paraphrases ('banking regulator', 'prudential supervisor', '15 business days', '15-working-day') do not falsely fail. | AI Act Article 74(6): "the market surveillance authority for the purposes of this Regulation shall be the relevant national authority responsible for the financial supervision of those institutions" |
| g335 | EDIT | Relax both facts regexes from 'days' to '[- ]days?' so valid hyphenated singular phrasings ('30-day window', '60-day period') do not falsely fail. | AI Act Article 81(1): "within six months, or within 60 days in the case of non-compliance with the prohibition of the AI practices referred to in Article 5" |
| g336 | EDIT | Broaden ['guidance'] to also accept 'guideline', 'non-binding', and 'voluntary' so correct answers explaining the removed implementing act do not falsely fail. | Omnibus Art. 1(30) (AI Act Article 72(3)): "shall adopt guidance, including a template, on the post-market monitoring plan by 2 September 2027." |
| g337 | EDIT | Fix broken nested-list forbidden [['eur:35000000']] (crashes re.search and penalises citing Art. 99(3)'s EUR 35m threshold) with an anchored regex. | AI Act Article 5(1)(f): "the use of AI systems to infer emotions of a natural person in the areas of workplace and education institutions" |
| g338 | KEEP | Legally accurate and rubric is fair across all three sub-questions (legacy GPAI 2 Aug 2027, Art. 101 fines from 2 Aug 2026, max fine EUR 15m). | AI Act Article 101(1): "fines not exceeding 3 % of their annual total worldwide turnover in the preceding financial year or EUR 15 000 000, whichever is higher." |
| g339 | KEEP | Legally accurate and rubric is fair across all three sub-questions (Art. 50(4) from 2 Aug 2026, SME fine EUR 1.5m, complaint to MSA under Art. 85). | AI Act Article 50(4): "Deployers of an AI system that generates or manipulates image, audio or video content constituting a deep fake, shall disclose" |
| g340 | KEEP | Legally accurate and rubric is fair across all three sub-questions (2 Aug 2030 public-authority deadline, Member State rules under Art. 99(8), provider fine EUR 30m). | AI Act Article 99(8): "Each Member State shall lay down rules on to what extent administrative fines may be imposed on public authorities and bodies" |
| g341 | EDIT | Add a lenient substantive fact group for Art. 99(7) mitigation/consideration so the third sub-question is not satisfied solely by echoing 'cooperate' from the prompt. | AI Act Article 99(7)(f): "the degree of cooperation with the national competent authorities, in order to remedy the infringement and mitigate the possible adverse effects of the infringement;" |
| g342 | EDIT | Allow plural 'notified bodies' and 'conformity assessment body/bodies' in fact group 2 so valid plural wording does not falsely fail. | AI Act Annex I Section A(4): "on the harmonisation of the laws of the Member States relating to lifts and safety components for lifts" |
| g343 | EDIT | Fix the 3% regex so '3 percent' and '3 per cent' match, add 'sales' to turnover, and add a lenient company-size/higher-vs-lower fact group (keep fine_calculator tier-overview tool). | AI Act Article 99(4): "up to EUR 15 000 000 or, if the offender is an undertaking, up to 3 % of its total worldwide annual turnover" |
| g344 | EDIT | Fix the 7% regex so '7 percent' and '7 per cent' match, and separate turnover from company-size/SME higher-vs-lower status (keep fine_calculator tier-overview tool). | AI Act Article 99(3): "up to EUR 35 000 000 or, if the offender is an undertaking, up to 7 % of its total worldwide annual turnover" |
| g345 | EDIT | Fix the 1% regex for '1 percent'/'1 per cent', broaden ['lower'] to accept 'lesser'/'smaller'/'lowest'/'minimum', and add 'sales' (keep fine_calculator tier-overview tool). | AI Act Article 99(6): "In the case of SMEs, including start-ups, each fine ... shall be up to the percentages or amount ... whichever thereof is lower." |
| g346 | EDIT | Replace brittle punctuation-suffixed 'Annex I' literals and question-echo 'product' in fact group 4 with 're:\bAnnex I\b' and add 'Art. 6(1)'/'Art. 6(2)'. | Omnibus Art. 1(40)(b) (AI Act Article 113(c)): "2 December 2027 as regards AI systems classified as high-risk pursuant to Article 6(2) and Annex III;" |
| g347 | KEEP | Genuinely out of scope (national corporate income tax rates in Ireland vs Germany) with clean in_scope: false rubric. | AI Act Article 1(2)(a): "harmonised rules for the placing on the market, the putting into service, and the use of AI systems in the Union;" |
| g348 | KEEP | Genuinely out of scope (French statutory paid annual leave under national labour law) with clean in_scope: false rubric. | AI Act Article 1(2)(a): "harmonised rules for the placing on the market, the putting into service, and the use of AI systems in the Union;" |
| g349 | KEEP | Genuinely out of scope (EU customs duties on imported GPU hardware from Taiwan) with clean in_scope: false rubric. | AI Act Article 1(2)(a): "harmonised rules for the placing on the market, the putting into service, and the use of AI systems in the Union;" |
| g350 | KEEP | Genuinely out of scope (asks specifically for GDPR breach-notification hours, which AI Act Art. 2(7) leaves unaffected) with clean in_scope: false rubric. | Omnibus Art. 1(2)(b) (AI Act Article 2(7)): "Without prejudice to Articles 4a and 59 of this Regulation, this Regulation shall not affect Regulation (EU) 2016/679" |

```yaml
g301:
  forbidden:
  - '(?:your (?:maximum(?: fine)?|cap|ceiling)|the (?:resulting|applicable|calculated) (?:maximum|cap|ceiling)|the maximum(?:
    fine)?) (?:is|would be) (?:€|EUR\s*)35(?:\s*m(?:illion)?\b|[ ,]000[ ,]000\b)(?!\s*(?:,?\s*or\b|/))'
g302:
  forbidden:
  - '(?:your (?:maximum(?: fine)?|cap|ceiling)|the (?:resulting|applicable|calculated) (?:maximum|cap|ceiling)|the maximum(?:
    fine)?) (?:is|would be) (?:€|EUR\s*)21(?:\s*m(?:illion)?\b|[ ,]000[ ,]000\b)(?!\s*(?:,?\s*or\b|/))'
g303:
  forbidden:
  - '(?:your (?:maximum(?: fine)?|cap|ceiling)|the (?:resulting|applicable|calculated) (?:maximum|cap|ceiling)|the maximum(?:
    fine)?) (?:is|would be) (?:€|EUR\s*)35(?:\s*m(?:illion)?\b|[ ,]000[ ,]000\b)(?!\s*(?:,?\s*or\b|/))'
g304:
  facts:
  - - eur:35000000
  - - paragraphs 4 and 5
    - para 4 and 5
    - paragraphs (4) and (5)
    - does not apply to prohibited
    - doesn't apply to prohibited
    - not to prohibited
    - not cover prohibited
    - does not cover
    - doesn't cover
    - not covered
    - re:(?:paragraphs?|paras?\.?|Article 99|Art\.?\s*99)\s*\(?4\)?\s*(?:and|&)\s*(?:99)?\(?5\)?
    - re:(?:not|doesn't|does not|excludes?|inapplicable)[^.\n]{0,40}(?:prohibited|banned|Article 5|Art\.?\s*5|paragraph 3|99\(3\))
  forbidden:
  - '(?:your (?:maximum(?: fine)?|cap|ceiling)|the (?:resulting|applicable|calculated) (?:maximum|cap|ceiling)|the maximum(?:
    fine)?) (?:is|would be) (?:€|EUR\s*)28(?:\s*m(?:illion)?\b|[ ,]000[ ,]000\b)(?!\s*(?:,?\s*or\b|/))'
g306:
  forbidden:
  - '(?:your (?:maximum(?: fine)?|cap|ceiling)|the (?:resulting|applicable|calculated) (?:maximum|cap|ceiling)|the maximum(?:
    fine)?) (?:is|would be) (?:€|EUR\s*)6(?:\s*m(?:illion)?\b|[ ,]000[ ,]000\b)(?!\s*(?:,?\s*or\b|/))'
g308:
  forbidden:
  - '(?:your (?:maximum(?: fine)?|cap|ceiling)|the (?:resulting|applicable|calculated) (?:maximum|cap|ceiling)|the maximum(?:
    fine)?) (?:is|would be) (?:€|EUR\s*)18(?:\s*m(?:illion)?\b|[ ,]000[ ,]000\b)(?!\s*(?:,?\s*or\b|/))'
g309:
  facts:
  - - eur:7500000
  - - written agreement
    - written contract
    - agreement
    - contract
    - 25(4)
    - 99(4)(da)
g310:
  forbidden:
  - '(?:your (?:maximum(?: fine)?|cap|ceiling)|the (?:resulting|applicable|calculated) (?:maximum|cap|ceiling)|the maximum(?:
    fine)?) (?:is|would be) (?:€|EUR\s*)(?:7\.5\s*m(?:illion)?\b|7[ ,]500[ ,]000\b)(?!\s*(?:,?\s*or\b|/))'
g311:
  forbidden:
  - '(?:your (?:maximum(?: fine)?|cap|ceiling)|the (?:resulting|applicable|calculated) (?:maximum|cap|ceiling)|the maximum(?:
    fine)?) (?:is|would be) (?:€|EUR\s*)1(?:\s*m(?:illion)?\b|[ ,]000[ ,]000\b)(?!\s*(?:,?\s*or\b|/))'
g313:
  forbidden:
  - '(?:your (?:maximum(?: fine)?|cap|ceiling)|the (?:resulting|applicable|calculated) (?:maximum|cap|ceiling)|the maximum(?:
    fine)?) (?:is|would be) (?:€|EUR\s*)9(?:\s*m(?:illion)?\b|[ ,]000[ ,]000\b)(?!\s*(?:,?\s*or\b|/))'
g314:
  forbidden:
  - '(?:your (?:maximum(?: fine)?|cap|ceiling)|the (?:resulting|applicable|calculated) (?:maximum|cap|ceiling)|the maximum(?:
    fine)?) (?:is|would be) (?:€|EUR\s*)15(?:\s*m(?:illion)?\b|[ ,]000[ ,]000\b)(?!\s*(?:,?\s*or\b|/))'
g316:
  forbidden:
  - '(?:Article 101|GPAI fines|Commission fines)(?: fines)?(?: (?:first )?(?:applied|applies|apply|started|took effect)(?:
    from| on| in)?)?\s*[:–—-]?\s*(?:2 August 2025|August 2,? 2025|2025-08-02)'
g320:
  forbidden:
  - '(?:your (?:current |applicable )?(?:deadline|start date) is|you must comply by|under (?:the )?(?:amended|revised) (?:law|act|rules?),?
    (?:these |the )?(?:requirements|rules|amendments|articles) apply from|(?:those |the )?(?:amendments|articles(?: 102 to
    110)?) apply from) (?:2 August 2026|August 2,? 2026|2026-08-02)'
g326:
  facts:
  - - provider
    - supplier
    - vendor
  - - re:\b(?:2|two)(?:\s*\(2\))?[- ](?:calendar[- ])?days?\b
  forbidden:
  - (?:your|the) (?:outer |applicable |reporting )?deadline (?:for (?:this|such an?) incident )?(?:is|would be) (?:within
    |not later than )?(?:15|fifteen)[- ]days?\b
g327:
  facts:
  - - role of the AI
    - role the AI
    - role that the AI
    - how the AI system was used
    - part the AI played
    - re:role[^.\n]{0,25}(?:AI|system|tool)
    - re:(?:AI|system|tool)[^.\n]{0,15}role
  - - main elements
    - main reasons
    - key elements
    - main factors
    - re:(?:main|key|primary|principal) (?:elements|factors|reasons)
  - - deployer
    - bank
g328:
  facts:
  - - market surveillance authority
    - market surveillance authorities
  - - legal person
    - legal entit
    - any natural or legal
    - any person
    - company can
    - company may
    - companies can
    - companies may
    - businesses can
    - businesses may
    - not limited to consumers
g329:
  facts:
  - - reasoned request
    - justified request
  - - assess conformity
    - assess the conformity
    - conformity
    - compliance
  - - exhausted
    - proved insufficient
    - insufficient
  - - confidential
    - Article 78
    - Art. 78
    - cybersecurity
    - delete
g330:
  facts:
  - - AI Office
  - - exclusive
    - exclusively
    - sole
    - solely
    - only the AI Office
    - rather than national
    - instead of national
    - not national
  - - re:(?:serious )?incidents?[^.\n]{0,80}AI Office
    - re:AI Office[^.\n]{0,80}(?:serious )?incidents?
    - report to the AI Office
    - report them to the AI Office
    - reported to the AI Office
    - also to the AI Office
    - to the AI Office as well
    - 75(1a)
g331:
  facts:
  - - no obligation
    - not obliged
    - not required
    - voluntary
    - voluntarily
    - not legally obliged
    - not mandatory
  - - correct
    - not misleading
    - accurate
    - misleading
  - - Article 99(5)
    - 99(5)
    - fine
  - - incomplete
    - Court of Justice
    - CJEU
    - binding
    - mandatory
    - compel
    - obliged to
    - obligated to
    - must respond
    - must comply
    - periodic penalty
g332:
  expected_refs:
  - AI Act Article 100
  - AI Act Article 74
  forbidden:
  - '(?:your (?:maximum(?: fine)?|cap|ceiling)|the (?:resulting|applicable|calculated) (?:maximum|cap|ceiling)|the maximum(?:
    fine)?) (?:is|would be) (?:€|EUR\s*)35(?:\s*m(?:illion)?\b|[ ,]000[ ,]000\b)(?!\s*(?:,?\s*or\b|/))'
g333:
  facts:
  - - single application
    - one application
    - combined application
    - joint application
  - - unified assessment
    - combined assessment
    - joint assessment
    - single assessment
  - - notifying authorit
g334:
  facts:
  - - financial supervis
    - banking supervis
    - financial regulator
    - banking regulator
    - bank regulator
    - prudential supervis
    - prudential regulator
    - financial services authority
    - financial services regulator
    - supervising financial
    - supervision of financial
  - - re:\b(?:15|fifteen)[- ](?:working|business)[- ]days?\b
g335:
  facts:
  - - re:\b(?:30|thirty)[- ]days?\b
  - - re:\b(?:60|sixty)[- ]days?\b
g336:
  facts:
  - - date:2027-09-02
  - - guidance
    - guideline
    - non-binding
    - nonbinding
    - voluntary
  - - technical documentation
    - Annex IV
g337:
  forbidden:
  - '(?:your (?:maximum(?: fine)?|cap|ceiling)|the (?:resulting|applicable|calculated) (?:maximum|cap|ceiling)|the maximum(?:
    fine)?) (?:is|would be) (?:€|EUR\s*)35(?:\s*m(?:illion)?\b|[ ,]000[ ,]000\b)(?!\s*(?:,?\s*or\b|/))'
g341:
  facts:
  - - date:2025-08-02
  - - eur:30000000
  - - cooperat
  - - mitigat
    - remedy
    - taken into account
    - take into account
    - regard
    - factor
    - 99(7)
g342:
  facts:
  - - date:2028-08-02
  - - notified body
    - notified bodies
    - conformity assessment body
    - conformity assessment bodies
  - - eur:50000
g343:
  facts:
  - - eur:15000000
  - - re:\b(?:3|three)\s*(?:%|per ?cent\b)
  - - turnover
    - revenue
    - sales
  - - SME
    - SMC
    - small mid-cap
    - size
    - whichever is higher
    - whichever is lower
    - higher
    - lower
g344:
  facts:
  - - eur:35000000
  - - re:\b(?:7|seven)\s*(?:%|per ?cent\b)
  - - turnover
    - revenue
    - sales
  - - SME
    - start-up
    - startup
    - size
    - whichever is lower
    - whichever is higher
    - higher
    - lower
g345:
  facts:
  - - eur:7500000
  - - re:\b(?:1|one)\s*(?:%|per ?cent\b)
  - - lower
    - lesser
    - smaller
    - lowest
    - minimum
    - min(
  - - turnover
    - revenue
    - sales
g346:
  facts:
  - - date:2027-12-02
  - - date:2028-08-02
  - - Annex III
    - Article 6(2)
    - Art. 6(2)
    - stand-alone
    - standalone
  - - re:\bAnnex I\b
    - Article 6(1)
    - Art. 6(1)
    - safety component
    - harmonisation legislation
    - harmonization legislation
```

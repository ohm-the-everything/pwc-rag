# Verified review fix log

All work is on build. No LLM evaluations, pods, pushes or main changes. The supplied ub-mode rules govern the edits; crapper/dryer/mutator tools are not available in this environment, so targeted regression tests and Ruff provide the available checks.

- K1–K6: Read the verified findings and local law passages; preserved source quotations, corrected polarity/concluded-cap scoring, harmless-feature scoring, the Annex I example and external required facts, and recorded held-out strata in rubric/scored rows. Added offline regressions first (9 failures), then passed the rubric/report checks. Updated both review documents. Held-out/external answers were not used to tune the answering system.
- S1–S2: Reproduced duplicate run counting and absent paired reports (2 failing tests). Broad globs skip rescored files; an explicit `*.rescored.json` pattern chooses that rubric. Added per-question paired pass-rate differences, question bootstrap CI, exact sign test and majority flips per set/stratum. Comparisons reject missing/mismatched hashes or scored IDs; invoke separately for each question set. Synthetic CLI and statistical checks pass without model calls.

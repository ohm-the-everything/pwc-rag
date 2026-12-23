# Independent review: findings and dispositions

The full repository was reviewed twice by OpenAI Codex (codex-cli 0.174, read-only
sandbox):
* **Design review** (09:55, default model): its findings and dispositions are in
  [DESIGN.md §8](DESIGN.md#8-design-review-codex-2026-12-08-0955-and-dispositions).
* **Final review** (11:06–11:10, model `gpt-6.2-astra`): code, docs and raw eval files,
  checked against the brief. Its findings and dispositions are below. The eval changes
  they triggered are in [EVAL_JOURNAL.md](EVAL_JOURNAL.md) (Runs 8–9).
* **Second pass** (after the fixes): see §4 at the end.

Status: **Fixed** = code or doc changed and verified (test, re-run or re-score).
**Documented** = not changed, but stated as a limitation where a reader will see it.

## 1. Must-fix

| # | Finding | Status | What changed |
|---|---|---|---|
| M1 | Run 5 q16 states the prohibited-practice cap as "€35m or 3%" (law: 7%), and the rubric gave it full credit | **Fixed** | Rubric v2: contradiction check against the statutory cap pairs, plus per-question `forbidden` patterns. All runs re-scored; Run 5 drops from 15/16 to 13/16 (q05 had the same error). The verifier also checks cap pairs in code now (`cap_pairs`). Run 9: 0 contradictions. |
| M2 | "0% invalid citations" was a bug: the verifier never stored `invalid_citations` | **Fixed** | Stored in the verdict; the evaluator recomputes from the labels the synthesizer saw. Run 5 actually had 1/16; Run 9 has 0/16. |
| M3 | The verifier accepted when `grounded=true` even with missing evidence or flagged claims; a malformed verdict defaulted to grounded; empty evidence skipped the citation check | **Fixed** | Acceptance needs grounded, no flagged claims and no missing evidence. A malformed verdict is accepted only on code checks and says so in the answer ("claim check unavailable"). "No evidence was retrieved" is a problem. The first version over-rejected (Run 8); the corrected version normalises "None"-like fields (Run 9). |
| M4 | The deadline tool overstated the high-risk deferral (it covers Chapter III §§1–3, except Art. 6(5)) and omitted the Art. 101 exception in Chapter XII | **Fixed** | Descriptions and notes name the scope and exceptions; unit test. |
| M5 | Amendment-aware retrieval could discard the operative law: reverse-linked base provisions were dropped by the grader, only one chunk per amendment point was linked, and evidence was cut at 1,100 characters | **Fixed** | All chunks of a linked amendment point; base provisions of kept amendments are kept; whole chunks in the evidence (cap 1,600 > chunk max 1,500). This was the cause of the false caveat on the correct q04 answer. |
| M6 | Duplicate chunk IDs and citations: Annex VIII and Annex XI restart their numbering per section | **Fixed** | Section-aware IDs and citations (`AI Act Annex VIII Sec. B(1)`); uniqueness test. Index rebuilt. |
| M7 | The load analyser summed overlapping LLM calls from parallel branches and subtracted them from wall time | **Fixed** | LLM calls record their start time; the analyser uses the union of call intervals per request ("LLM wall share") and reports summed call-seconds separately as work. |
| M8 | The docs weren't committed; README linked a missing `docs/REVIEW.md` | **Fixed** | All committed; this file. |

## 2. Should-fix

| # | Finding | Status | What changed |
|---|---|---|---|
| S1 | Journal verifier figures mixed first-pass and eventual acceptance | **Fixed** | Both are reported separately for every run (e.g. Runs 2→3: 7/16 → 13/16 first pass). |
| S2 | "Arguments exact" compared tool outputs, not arguments; precision was a per-question macro average | **Fixed** | Arguments are compared with the planner's trace; counts are per call (Run 5: 9/10 calls correct, 9/9 arguments). |
| S3 | Retrieval ablation not like-for-like; hybrid MRR misrounded (0.6146 → 0.61) | **Fixed** | Re-run at 11:20; links as a separate row; MRR 0.61. The prefetch depth of hybrid (2×20) is stated. |
| S4 | Agent and baseline evidence recall measured different things | **Fixed** | Both now use the labels rendered to the synthesizer; "retrieved recall" is reported separately. |
| S5 | Journal misdescribed individual answers (baseline q15, final q02) and claimed "dates and fines exact in every run" | **Fixed** | Rewritten from the raw files; claims qualified. |
| S6 | The rubric rewarded abstention (baseline q08) and negation (q10); caveats could supply required words | **Fixed** | `forbidden` patterns (q08), regex fact for an affirmative high-risk statement (q10), caveat stripped before scoring; questions labelled a development set. Plus a human check of the final answers (14/16, see journal). |
| S7 | The deadline tool said "applies from" for compliance deadlines; legacy wording incomplete | **Fixed** | `kind` = application date or compliance deadline; "must comply by …"; "placed on the market or put into service"; "intended to be used by public authorities"; AI-literacy note. Art. 113(d) (Arts. 102–110 from 27 July 2026) is not added: it amends other Union acts, which isn't an operator obligation the tool answers. |
| S8 | Zero turnover was dropped, the planner could invent a turnover, and amounts with cents were rounded | **Fixed** | `is None` checks; a turnover must be stated in the question (`parse_turnover`); cents shown when present; the GPAI explanation states the intent/negligence condition of Art. 101(1). Tests. |
| S9 | Substring matching: "€160 million" matched €60 million, "12 December" matched "2 December"; any "(…)" suffix passed as a citation | **Fixed** | Whole-token amount/date matching; paragraph refinements must exist in the cited passage's text. Tests. |
| S10 | Replan identity used display queries; failed subtasks counted as done; the whole old plan came back if nothing was new | **Fixed** | Identity = kind + arguments (`subtask_key`); errors aren't "done"; if nothing new is planned, one search is made for the missing part. The load test counts executed subtasks, not the last plan. |
| S11 | `/health` blocked the event loop, returned 200 on store failure and ignored LLM warm-up; `today` unvalidated; the UI crashed on a 422 | **Fixed** | Thread-offloaded, locked count; 503 when the index is unreadable; `llm_status` reported; `today: date`; the UI handles non-200 responses. |
| S12 | The load generator could raise `KeyError` on an interrupted stream; throughput counted failures | **Fixed** | `latency_s` always set; analyser survives all-error runs; attempted and successful throughput reported separately. |
| S13 | `run_all.sh` waited forever, could measure a foreign API, killed any Ollama, and always restarted the brew service | **Fixed** | Timeouts, liveness checks, port-free check, `grade_mode` check of the answering API; only its own processes are killed; the brew service is restored only if it was running. |
| S14 | Eval files lacked provenance (time, commit, model digest, settings) | **Fixed (from Run 8)** | `meta` block in every result file. Earlier runs: times reconstructed from the session log and file times, stated as such in the journal. |
| S15 | User guide: `~/.docker/config.json` overwritten, `git clone <repo>` placeholder, `.env.example` broke Compose, container-Ollama steps incomplete | **Fixed** | Merge-safe config step; real steps; `.env.example` leaves `OLLAMA_BASE_URL` unset; step-by-step container-Ollama mode. |
| S16 | `--if-missing` couldn't detect a stale index; a rebuild deleted the live index first | **Fixed** | Index fingerprint (corpus + payloads + models) in the collection name (`aiact_<fp>`); build into the new collection, verify the count, then switch the alias atomically; old versions removed. Verified by hand. |
| S17 | Ablation switches broken: no reranker scores forced rewrites; a score of 0 became −∞; the calibration command used a run without LLM grades; calibration matched grades by citation, so chunks of one article shared a label | **Fixed / documented** | No score = keep; explicit `None` check; the guide uses an LLM-graded run. The citation-level matching is kept (the grade trace records citations, not chunk ids) and is stated in the script and in the journal as a limitation of that calibration. |
| S18 | Failed model calls were double-counted (a fake zero-duration call); a crash lost the whole trace | **Fixed** | An invalid output marks the real call `valid=false`; the eval streams the graph so the completed nodes' trace survives a crash. |

## 3. Nice-to-have

| # | Finding | Status | What changed |
|---|---|---|---|
| N1 | README said a 400-token structured cap (code: 1,024); prompt sizes understated; estimates not labelled | **Fixed** | Numbers corrected from traces (largest prompt 2,889 tokens in Run 5, 4,119 with grading off); estimates labelled as such in TECHNOLOGIES.md. |
| N2 | "Not cache-friendly" workload claim unsupported; the 50-query run wasn't a prefix of the 100-query run | **Fixed** | Query *i* depends only on (seed, *i*); distinct-prompt counts reported (30/50, 51/100); claim removed. |
| N3 | Streamed RAG steps lacked their branch; blank planner text for tool steps; few loop tests | **Fixed / partly** | `branch` field in step events, `[search n]` labels in the UI, tool steps rendered. Added tests for missing-evidence replan, none-like fields and cap pairs; no end-to-end replan test with a scripted LLM. |
| N4 | A missing `FineStep` field invalidated the whole plan; dummy mode matched "small mid-cap" as SME and gave a 2024 GPAI model the new-model date | **Fixed** | `FineStep` fields optional (`validate_plan` repairs); dummy rules fixed. |
| N5 | Images not pinned; Compose published unauthenticated services on all interfaces; model licence not recorded | **Fixed** | `python:3.12.16-slim`, `ollama/ollama:0.40.21`, `qdrant:v1.16.3` (v1.20.4 since 23 December, to match the client); ports bound to 127.0.0.1; model digest `d63f830f28d5` and Apache-2.0 licence in TECHNOLOGIES.md. |

## 4. Second pass

**When:** 15:13–15:18, 8 Dec 2026; fixes 15:18–15:24; re-measured in Run 11
(15:24–15:29). **Reviewer:** Codex `gpt-6.2-astra`, read-only, on the uncommitted working
tree. It was asked to check the first-pass fixes against the code and raw results, the
new work (runtime configuration, multipage UI, Test bench scenarios, HTML docs), and
every number in the docs.

**Verified as fixed by the reviewer:**
* the contradiction, invalid-citation and verifier metrics; Run 5 re-scored 13/16
* the Run 10 "None." fix (q01 and q14 went from 8 to 4 calls)
* deadline scope and the SMC fine rule
* section-aware chunk ids (798 chunks reproduced)
* whole-chunk evidence; hybrid MRR 0.61 and rerank recall 0.78
* the load-test interval union; all four load tables recomputed from the request logs
* UI and service wiring

**Overall assessment (summary):** the submission demonstrates the assignment, and the
tools add measurable value. Hold it until the evaluation set is restored and everything
is committed. The legal-correctness, reproducibility and two-slot claims needed
narrower wording.

| # | Finding | Status | What was done |
|---|---|---|---|
| M1 | `eval/questions.yaml` had lost q17–q18 (out-of-scope traps); rescore failed | **Fixed** | Our own regex edit (15:11) had deleted them. Restored from git. `rescore` now checks saved ids against the gold set, skips `.rescored.json` inputs; a test validates `ui/scenarios.yaml`; the Test bench counts scenarios from the file. |
| M2 | Reviewed state not committed; placeholder in REVIEW.md | **Fixed** | This section; everything committed after the fixes. |
| M3 | Runtime config mutated shared state: one answer could mix configurations; feedback recorded the config *after* the answer | **Fixed** | Immutable revisions (`aiact.runtime_config.Revision`); `/chat` binds the live revision with context variables, which all nodes and parallel branches inherit; `final` carries `config_revision` and `config_changes`, and the Test bench records those. LLM clients cached per setting combination. Test: a change made mid-request does not reach that request. |
| M4 | `ALLOW_RUNTIME_CONFIG` not forwarded by Compose; malformed braces raised a 500; loose bool/int coercion | **Fixed** | Forwarded in `docker-compose.yml`. Strict validation: plain `{name}` fields only, a test render of each formatted prompt, true/false booleans, whole integers; prompts that are not formatted may contain braces. Tests through HTTP: 422, 403, and a successful `/chat` after a change. |
| M5 | A same-content index rebuild deleted the live collection first; cleanup deleted other builders' collections | **Fixed** | Builds go to `<name>_<fingerprint>_<id>`; a failed build removes only its own collection; after the alias switch only the superseded collection is deleted; `--if-missing` checks the live fingerprint and count. Test with a temporary store. |
| M6 | Turnover parsing took the first amount ("€15m fine at €2bn turnover" → €15m); the old turnover check matched the "2" in "Article 2"; size silently defaulted to large | **Fixed** | The turnover is the amount tied to turnover wording (none when ambiguous); whole-amount matching; without a stated size the tool states its assumption and gives the SME cap. Tests. |
| M7 | Three Test bench scenarios lacked a legal premise (Art. 99(5) "in reply to a request"; third-party conformity assessment for Annex I; company size for s08) | **Fixed** | Premises added to the questions and the "what to look for" notes. |
| S1 | Test bench pass ignored expected citations, extra calls, empty answers; one call could satisfy two expectations | **Fixed** | Pass now needs a substantive answer, at least one expected provision cited, and one-to-one matching of expected tool calls (also in the eval scorer; saved scores unchanged); extra calls shown as information. |
| S2 | Failed batch reruns kept stale passes; edited questions graded as if unchanged | **Fixed** | Each batch is a fresh set and counts failures; edited questions are marked. |
| S3 | "None." normaliser too broad; truncated answers returned silently | **Fixed** | Hedges and negations after "None" keep the text; stop reason recorded; a cut-off answer is trimmed to its last sentence with a note. Tests. |
| S4 | Citation validation: nested letters unchecked; re-scores label-level only; long citation groups ignored | **Partly** | Runs now save the evidence text and re-scores check paragraphs (`citation_check` records the level; Runs 1–10 label-level). Grouped citations are now checked at any length. Nested letters still use only the paragraph check. |
| S5 | Amendment groups can be cut by the 4-linked-passages budget | **Documented** | Claims in README, TECHNOLOGIES, DESIGN and the journal now state the budget; retrieving by target is a next step. |
| S6 | "0 contradicting the law" overstated; the q16 verifier description; no per-answer human read of the final run | **Fixed** | Wording is now "contradictions found by the rubric"; the q16 verifier behaviour is described exactly; per-answer human read saved for Run 11 (`agent-review2-fixes.human.json`); "exact in every run" removed from the start page. |
| S7 | Little's law presented as bottleneck proof; residual and non-LLM figures mislabelled | **Fixed** | Reworded as a consistency check; "53.3 call-seconds of queue + HTTP residual"; "0.37 s median outside LLM calls". |
| S8 | Two-slot mechanism stated as fact; 8% token gain mis-derived; rewrite count; unmeasured single-user advice | **Fixed** | Measured: +26% delivered tokens (26.4 → 33.2 tok/s), +21% throughput, worse tail; mechanism marked as hypothesis; rewrites 6 → 34; single-user advice marked unmeasured. |
| S9 | Guide promised 503 with a missing index (startup crashed); Docker texts need a rebuild; rescore suffixes | **Fixed** | Store warm-up failures no longer stop startup; guide says `docker compose up --build`; code fence fixed; rescore skips re-scored files. |
| N1 | Start page numbers hard-coded; trace text inserted unescaped | **Fixed** | Numbers and the worked answer come from the run file, its human read and the load summary; trace text escaped in the site and the UI. |
| N2 | Test counts, recall range, max chunk length, Annex XIV example | **Fixed** | Updated. |
| N3 | Load-test provenance not recorded at run time | **Fixed for future runs** | `run_load.py` records commit, model digest and `--ollama-slots`; the existing results keep their historical labels. |

**Re-measured (Run 11):**
* rubric 16/16; human read 14 correct, 1 partly, 1 wrong
* 0 rubric contradictions; invalid citations 1/16 at the new paragraph level
* p50 13.6 s, max 31.7 s

See the [eval journal](EVAL_JOURNAL.md).


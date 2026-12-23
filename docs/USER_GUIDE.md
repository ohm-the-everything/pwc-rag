# User guide

This guide covers installing, running and using the EU AI Act assistant, and
reproducing the evaluation and the load test. Four ways to run it:

| Mode | You need | Best for |
|---|---|---|
| **A. Native + Ollama** | macOS/Linux, Ollama, uv | development, best speed on Apple Silicon |
| **B. Docker Compose + host Ollama** | Docker (Colima or Docker Desktop), Ollama on the host | reviewers on macOS |
| **C. Docker Compose, dummy LLM** | Docker only | trying the UI and graph with no model |
| **D. Docker Compose, Ollama in a container** | Docker, about 8 GB free RAM | Linux hosts (CPU, or GPU with extra config) |

---

## 0. The system in two minutes

Think of the assistant as a **small legal research team** that answers one question at a
time:

| Team member | Node | What it does | Uses the LLM? |
|---|---|---|---|
| Receptionist | **guard** | turns away questions that are not about EU AI regulation | yes, one short call |
| Team lead | **planner** | splits the question into 1–4 subtasks: searches, a fine calculation, a deadline lookup | yes |
| Researchers | **RAG subgraph** (one per search, in parallel) | find the legal text: hybrid search → rerank → attach Omnibus amendments → keep the relevant passages → rewrite the query once if too little was found | only to rewrite |
| Librarian | **complete_evidence** | before the writer starts, adds what the searches missed: provisions the question names, the legal bases the calculators cite, and the whole list when the question asks for one | no |
| Calculators | **fine / deadline tools** | exact legal arithmetic and dates, written as code and unit-tested | no |
| Writer | **synthesizer** | writes the answer from the evidence with citations. Grounded facts mode also checks the verbatim quote for each statement | yes, plus code checks |
| Fact-checker | **verifier** | checks citations, figures and claims: every amount, percentage and date must come from a source (code); can send the work back **once** (to the lead for more evidence, or to the writer for a fix); a figure that still has no source is removed | yes, plus code checks |

Three ideas explain most of its behaviour:

1. **The model decides, code calculates.** The LLM chooses *what* to look up and *which*
   tool to call; fines and dates come from code, so they are exact.
2. **Nothing without a source.** The answer may only use the retrieved passages and tool
   outputs, and the verifier rejects citations that were not in that evidence.
3. **Bounded effort.** One query rewrite per search and one revision per answer. An
   answer that still is not verified goes out with a ⚠️ note, instead of the system
   looping.

The amended law is handled by **linking**: when a search finds an AI Act provision, the
Digital Omnibus points that amend it come with it (and vice versa), so the writer always
sees the change next to the original text.

## 1. Prerequisites

* About 13 GB of free disk: 7.6 GB for the model, 2.5 GB for the Docker image, plus caches.
* 16 GB of RAM recommended for the 9B model. Use `OLLAMA_MODEL=qwen3.5:4b` on 8 GB
  machines.
* macOS (Apple Silicon) or Linux. On macOS, Homebrew:

```bash
brew install uv ollama            # A and B
brew install colima docker docker-compose docker-buildx   # B, C, D (or use Docker Desktop)
```

Docker CLI plugins from Homebrew must be registered once. If `~/.docker/config.json`
does not exist yet:

```bash
mkdir -p ~/.docker && [ -f ~/.docker/config.json ] || \
  echo '{"cliPluginsExtraDirs":["/opt/homebrew/lib/docker/cli-plugins"]}' > ~/.docker/config.json
colima start --cpu 4 --memory 4 --disk 30
```

If the file already exists, add the `"cliPluginsExtraDirs"` key to it by hand instead
of overwriting it. `docker compose version` should then work.

## 2. Get the model (modes A and B)

```bash
brew services start ollama        # or: ollama serve
ollama pull qwen3.5:9b            # 7.6 GB, one-off
curl -s localhost:11434/api/version
```

## 3. Mode A: run natively

```bash
cd pwc-rag                                    # the unpacked / cloned repository
uv sync --all-extras                          # Python 3.12 env from uv.lock
uv run python -m aiact.ingest.build_index     # ~35 s; downloads ~200 MB of ONNX models once into data/models
uv run uvicorn aiact.api.server:app --port 8000      # terminal 1
uv run streamlit run ui/app.py                       # terminal 2 → http://localhost:8501
```

Natively, the Configuration page is read-only unless the API is started with
`ALLOW_RUNTIME_CONFIG=true` (for example
`ALLOW_RUNTIME_CONFIG=true uv run uvicorn aiact.api.server:app --port 8000`). Docker
Compose turns it on by default.

* The API warms up the retrieval models and the LLM at startup (a few seconds, plus the
  model load on the first start).
* `/health` reports the model and whether its warm-up succeeded, the number of indexed
  chunks and the grading mode. It returns **503** while the index is missing or
  unreadable.
* Natively, the vector store is **embedded Qdrant** in `data/qdrant`. Only one process
  can open it at a time: stop the API before running the eval (§7), or set `QDRANT_URL`
  to a Qdrant server.

## 4. Modes B, C, D: Docker Compose

```bash
# B: host Ollama (default). Ollama must be running on the host with the model pulled (§2).
docker compose up --build

# C: no model at all
LLM_BACKEND=dummy docker compose up --build

# D: Ollama in a container (CPU only, slow; ~8 GB RAM for the 9B model)
docker compose --profile ollama up -d ollama                 # 1. start only Ollama
docker compose exec ollama ollama pull qwen3.5:9b            # 2. pull the model (7.6 GB, once)
OLLAMA_BASE_URL=http://ollama:11434 docker compose --profile ollama up --build   # 3. the rest
```

Do not put `OLLAMA_BASE_URL=http://localhost:11434` in a `.env` file used by Compose:
inside a container, "localhost" is the container itself.

The agent settings in §8 (for example `TODAY` or `QUESTION_SEARCH`) reach the containers
from the shell or from `.env`. Unset ones keep the code defaults.

Start-up order is enforced by health checks: `qdrant` → `indexer` (builds the index;
skipped when the live index was built from the same texts and models) → `api` (healthy
when `/health` returns 200) → `ui`. All ports are published on 127.0.0.1 only.

| URL | What |
|---|---|
| http://localhost:8501 | Streamlit UI |
| http://localhost:8000/health | API health |
| http://localhost:8000/docs | OpenAPI docs |
| http://localhost:6333/dashboard | Qdrant dashboard |

Stop with `docker compose down`. Add `-v` to also delete the index volume.

## 5. Using the UI

Open http://localhost:8501. The sidebar shows the API status (model, index, grading mode)
and four pages.

### 5.1 Ask 💬

1. **Ask:** type a question, or click one of the examples in the sidebar, then press **Ask**.
   * **Grounded facts** (sidebar toggle, off by default): every statement in the answer
     comes with a quote from the law, and code checks that the quote is really there;
     a statement whose quote is not found is repaired once, then removed. Switch it off
     for a faster free-text answer (about 5 s less); figures and citations are still
     checked either way. The Test bench has the same toggle, to compare the two modes.
2. **Watch the agent:** the status panel streams each step as it finishes:
   * 🛡️ **guard:** in scope or not
   * 🧭 **planner:** the subtasks it chose, e.g. one search, one deadline, one fine
   * ⚙️ **run_subtask:** which tool each subtask used
   * ↳ 🔎📊🔗✅✏️ **RAG steps:** the search query, the reranked provisions with scores,
     the Omnibus amendments linked in, the relevance decision, and any rewrite. Searches
     run in parallel, so their steps interleave; each line is tagged `[search n]` with
     the search it belongs to.
   * 📝 **synthesizer:** how many of its quotes were found in their sources. Under
     **Details**, the table "Claims and the quotes they rest on" shows each statement
     next to the exact source text behind it; check a claim by reading its quote.
   * 📝 **synthesizer** and 🔍 **verifier:** the verdict (accept / repair / replan / give_up)

   Each line shows its duration, the number of LLM calls and the output tokens.
3. **Answer:** every legal statement carries a citation such as `[AI Act Annex III(4)]` or
   `[Omnibus Art. 1(40) → Article 113]`. Amounts and dates are cited as
   `[fine_calculator]` / `[deadline_calculator]`. If the verifier could not confirm
   something, the answer ends with a ⚠️ note listing what.
4. **Plan:** a table of the subtasks and their arguments.
5. **Subtask results:** expand a subtask to see the passages the answer was built from
   (with rerank scores; 🔗 marks linked amendments, ⚠️ weak evidence) or the tool's
   full output, including its legal basis.
6. **Where the time went:** time, LLM calls and tokens per node.

### 5.2 Test bench 🧪

For structured user testing.

1. **Choose a scenario set:**
   * *Exploratory scenarios* (`ui/scenarios.yaml`, 12): typical user questions, each with
     a note on **what to look for**.
   * *Development set* (`eval/questions.yaml`, 18): the gold-labelled evaluation
     questions.
2. **Filter by category** (lookup, fine, deadline, multi-part, missing facts, out of
   scope). The table shows each scenario's last result and your verdict.
3. **Run one scenario.** The answer is checked automatically. A scenario **passes** only
   if every check in this table passes:

   | check | passes when |
   |---|---|
   | scope decision | the guard accepted or refused as expected |
   | substantive answer | an in-scope answer has at least 15 words |
   | required facts | every expected fact appears (dates and amounts in any common format) |
   | contradictions (rubric) | no wrong fine-cap pair (e.g. "EUR 35m or 3%") and no forbidden statement |
   | tools | each expected tool call was planned, with exactly the expected arguments (one call per expectation) |
   | expected provisions cited | at least one of the expected provisions is cited |
   | invalid citations | every citation is in the evidence the writer was shown |
   | figures without a source | every amount, percentage and date in the answer appears in the evidence, a tool result or the question |
   | fine tier tied to the wrong provision | no sentence ties a fine cap (e.g. EUR 35m / 7%) to a provision of another tier |

   Extra tool calls, the verifier's path, latency and LLM calls are shown for
   information only. The checks are keyword-based: they cannot judge reasoning, which is
   what your verdict is for. You can **edit the question** to try a variation; the result
   is then marked "edited", because the expected values belong to the original question.
4. **Give your verdict** (correct / partly correct / wrong, plus a comment) and **Save
   feedback**. Each record is appended to `data/feedback/feedback.jsonl` (set
   `FEEDBACK_PATH` to change it). It holds the question, answer, citations, the automatic
   checks, and the configuration revision the answer was produced with (and which
   settings and prompts it changed).
5. **Run a batch:** runs every scenario shown as a fresh set (earlier results are not
   counted), then reports how many passed, failed runs included, and offers the results
   as a JSON download.

Scenario dates are evaluated as of the set's `as_of` date, so results are reproducible.
To add scenarios, append to `ui/scenarios.yaml` (the format is described in its header).

### 5.3 Configuration 🛠️

* **System map:** the graph as a diagram; each LLM node shows the prompt it uses.
* **Settings:** change agent behaviour while the API runs: grading mode, rerank floor,
  number of candidates and passages, rewrite and revision budgets, maximum subtasks, question search, guard terms,
  temperature, and output caps. Each has a description and its default; ✱ marks a
  changed value.
* **Prompts:** view and edit all eight prompts (guard, planner, replan, grader, rewriter,
  synthesizer, verifier, refusal). For each you see the node that uses it and the
  placeholders it must keep (e.g. `{today}`), its size in tokens, and a diff against the
  default. Invalid edits (a missing placeholder, an empty prompt) are rejected.
  **Restore this prompt's default** and **Reset everything to defaults** undo changes.

Changes apply to **every new request on that API** (all users) until reset or restart,
and are kept in memory only. Each change creates a numbered configuration revision. A
request uses the revision that was live when it started, from the first node to the
last, even if someone changes the configuration meanwhile. The answer reports its
revision, the Test bench shows it, and saved feedback records it. **A typical loop:** change a prompt → re-run
the same scenarios on the Test bench → compare → keep or reset.

Editing needs `ALLOW_RUNTIME_CONFIG=true` on the API. The code default is `false`
(read-only); Docker Compose sets it to `true` for the local demo. To make a Compose
deployment read-only (e.g. a shared demo), start it with `ALLOW_RUNTIME_CONFIG=false`, or
set `RUNTIME_CONFIG_TOKEN` so that changes need that token as a bearer token. The UI
sends the token when the same variable is set for it (Compose passes it to both
services), so its Configuration page keeps working.

### 5.4 Docs 📘

Links to this documentation as a website, served by the API at
http://localhost:8000/guide/.

**Good questions:** name the system and what you need to know. For example: "We deploy
an AI system to score creditworthiness. Is it high-risk, from when must we comply, and
what is our maximum fine at €300m turnover as an SME?"

**What it won't do:** answer questions outside EU AI regulation, give legal advice, or
compute a fine without a turnover. In that last case it explains the rule instead.

## 6. Using the API directly

```bash
curl -sN localhost:8000/chat -H 'content-type: application/json' \
  -d '{"question":"When do the Annex III high-risk obligations apply?","today":"2026-12-08","grounded":true}'
```

The response is NDJSON: one `step` event per node, then a `final` event (see
`docs/TECHNICAL_SPEC.md` §7). In Python:

```python
import httpx, json
with httpx.stream("POST", "http://localhost:8000/chat", json={"question": "..."}, timeout=600) as r:
    for line in r.iter_lines():
        ev = json.loads(line)
        if ev["type"] == "final":
            print(ev["answer"])
```

Configuration endpoints (see §5.3):

```bash
curl -s localhost:8000/config | jq '.settings.grade_mode, .prompts.GUARD.text'
curl -s -X PUT localhost:8000/config -H 'content-type: application/json' \
  -d '{"settings": {"max_revisions": 0}, "prompts": {}}'
curl -s -X POST localhost:8000/config/reset > /dev/null
```

`PUT` returns 422 with the reason when a change is invalid, and 403 when
`ALLOW_RUNTIME_CONFIG` is not `true` (the native default). With `RUNTIME_CONFIG_TOKEN`
set, add `-H "authorization: Bearer $RUNTIME_CONFIG_TOKEN"`. Interactive API docs: http://localhost:8000/docs.

## 7. Tests, evaluation, load test

For rented GPU runs, the runpod-eval skill uses `scripts/runpod.sh watchdog` to enforce the spend and time limits.

```bash
uv run pytest                                   # offline, no model or index needed
uv run ruff check .

# evaluation (stop the native API first: embedded Qdrant is single-process)
uv run python eval/run_eval.py retrieval        # retrieval ablation, no LLM, ~1 min
uv run python eval/run_eval.py agent --tag mine # full agent, 18 questions, ~6 min
uv run python eval/run_eval.py baseline --tag mine   # single-shot RAG control, ~2 min
uv run python eval/compare.py agent-mine baseline-mine agent-review-fixes-2   # side by side
uv run python eval/aggregate_runs.py "a=results/agent-x-r*.json" "b=results/agent-y-r*.json"  # repeated runs, paired bootstrap (patterns relative to eval/)
uv run python eval/run_eval.py rescore eval/results/agent-*.json   # re-score saved answers
uv run python eval/calibrate_grading.py eval/results/agent-final-llmgrade.json  # needs an LLM-graded run

# load test (API must be running; see docs/LOADTEST.md)
uv run python loadtest/run_load.py --n 100 --concurrency 4 --tag mytest
uv run python loadtest/analyze.py mytest
./loadtest/run_all.sh                           # the full 4-run suite (~2 h, macOS + Homebrew Ollama)
```

Evaluation answers depend on the as-of date. The question set freezes it at
`2026-12-08` (`as_of` in `eval/questions.yaml`).

## 8. Configuration

Set environment variables, or copy `.env.example` to `.env`. The ones you are most
likely to change:

| Variable | Default | When to change |
|---|---|---|
| `LLM_BACKEND` | `ollama` | `dummy` to run without a model |
| `OLLAMA_MODEL` | `qwen3.5:9b` | smaller machine: `qwen3.5:4b` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | remote or containerised Ollama |
| `QDRANT_URL` | unset (embedded) | use a Qdrant server, e.g. `http://localhost:6333` |
| `GRADE_MODE` | `reranker` | `llm` to grade passages with the LLM (slower, scored lower in our eval) |
| `TODAY` | system date | freeze "today" for reproducible deadline answers |
| `ALLOW_RUNTIME_CONFIG` | `false` (Compose: `true`) | `true` to allow editing prompts and settings in the UI/API |
| `RUNTIME_CONFIG_TOKEN` | unset | when set, configuration changes need this bearer token |
| `COMPLETE_EVIDENCE` | `true` | `false` to switch off deterministic evidence completion (ablation) |
| `QUESTION_SEARCH` | `true` | also search with the user's own question alongside the planner's queries; `false` for the ablation |
| `GUARD_ACT_TERMS` | `true` | never refuse a question that names an AI Act role or procedure (importer, deployer, notified body…); `false` for the ablation |
| `QUOTE_CLAIMS` | `false` | server default for **Grounded facts**: each claim comes with a verbatim quote checked by code; `false` for the free-text writer (about 40% fewer output tokens, faster). Each question can override it: the Grounded facts toggle in the UI, or `"grounded": true/false` in the API |
| `FEEDBACK_PATH` | `data/feedback/feedback.jsonl` | where the Test bench saves tester verdicts |

The full list is in `docs/TECHNICAL_SPEC.md` §8.

When several people use it at once, let Ollama serve requests in parallel. On the 16 GB
Mac mini, 4 slots measured best at 4 users (`docs/LOADTEST.md` section 3: +30%
throughput, −28% median latency). For a single user no gain from extra slots was shown:
a request's LLM calls run one after another. Each slot reserves its own KV cache, and
memory use at 4 slots was not measured, so use fewer on a machine with less memory or
with Docker running:

```bash
brew services stop ollama
OLLAMA_NUM_PARALLEL=4 OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 ollama serve
```

## 9. Updating the legal texts

`data/raw/*.md` are Markdown conversions of the EUR-Lex HTML pages (CELEX
32024R1689, 32026R1744). EUR-Lex blocks plain `curl` with a bot challenge, so fetch
the pages in a browser or a scraping service, save them as Markdown under the same
names, and rebuild:

```bash
uv run python -m aiact.ingest.build_index       # builds aiact_<fingerprint>_<id>, then switches the alias
uv run pytest tests/test_parse.py               # checks articles, annexes, amendment points, unique ids
```

The index is versioned by a fingerprint of the texts, chunk payloads and embedding
models. A rebuild goes into a new collection and switches the `aiact` alias only when it
is complete, so a running API never sees a half-built index; afterwards only the
superseded collection is deleted. `--if-missing` skips the build when the live index
already has this fingerprint.

In Docker, the texts are copied into the image, so rebuild the image after changing
them: `docker compose up --build`. The `indexer` service then sees a new fingerprint
and rebuilds the index.

If the law changes, also review `src/aiact/tools/fines.py` and `tools/deadlines.py`:
they encode Art. 99/101/111/113 by hand.

## 10. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `RuntimeError: Storage folder data/qdrant is already accessed by another instance` | embedded Qdrant is single-process. Stop the API (or the other script), or use `QDRANT_URL`. |
| `/health` returns 503, `store: error … not found` | the index was not built. Run `python -m aiact.ingest.build_index`. |
| `/health` shows `llm_status: warm-up failed` | the API started but could not reach the model; requests will fail until Ollama is up. |
| API logs `LLM warm-up failed` / chat returns `ConnectError` | Ollama is not running, or the wrong `OLLAMA_BASE_URL` is set. In Docker on macOS use `http://host.docker.internal:11434` (default in Compose). |
| `model "qwen3.5:9b" not found` | `ollama pull qwen3.5:9b` |
| First answer is slow (~10 s extra) | model load. The API warms it up at start; `keep_alive` is 30 min. |
| Answers take 30–60 s | a corrective loop ran (repair/replan/rewrite). Check the verifier line in the UI. Long multi-part questions cost more decode tokens. |
| Very slow / swapping on 16 GB | Docker VM (4 GB) + 9B model + browser. Stop Colima when running natively, or use `qwen3.5:4b`. |
| `docker compose` says `unknown command` | Homebrew plugins are not registered; see §1. |
| UI says "API not reachable" | the API is still starting (indexer first), or `API_URL` is wrong. |

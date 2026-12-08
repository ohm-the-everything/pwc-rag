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

## 1. Prerequisites

* About 12 GB of free disk: 6.6 GB for the model, 2.5 GB for the Docker image, plus caches.
* 16 GB of RAM recommended for the 9B model. Use `OLLAMA_MODEL=qwen3.5:4b` on 8 GB
  machines.
* macOS (Apple Silicon) or Linux. On macOS, Homebrew:

```bash
brew install uv ollama            # A and B
brew install colima docker docker-compose docker-buildx   # B, C, D (or use Docker Desktop)
```

Docker CLI plugins from Homebrew must be registered once:

```bash
mkdir -p ~/.docker && echo '{"cliPluginsExtraDirs":["/opt/homebrew/lib/docker/cli-plugins"]}' > ~/.docker/config.json
colima start --cpu 4 --memory 4 --disk 30
```

## 2. Get the model (modes A and B)

```bash
brew services start ollama        # or: ollama serve
ollama pull qwen3.5:9b            # 6.6 GB, one-off
curl -s localhost:11434/api/version
```

## 3. Mode A: run natively

```bash
git clone <repo> pwc-rag && cd pwc-rag
uv sync --all-extras                          # Python 3.12 env from uv.lock
uv run python -m aiact.ingest.build_index     # ~35 s; downloads ~200 MB of ONNX models once into data/models
uv run uvicorn aiact.api.server:app --port 8000      # terminal 1
uv run streamlit run ui/app.py                       # terminal 2 → http://localhost:8501
```

* The API warms up the retrieval models and the LLM at startup (about 10 s the first time).
* `/health` reports the model, the number of indexed chunks and the grading mode.
* Natively, the vector store is **embedded Qdrant** in `data/qdrant`. Only one process
  can open it at a time: stop the API before running the eval (§7), or set `QDRANT_URL`
  to a Qdrant server.

## 4. Modes B, C, D: Docker Compose

```bash
docker compose up --build                       # B: host Ollama (default)
LLM_BACKEND=dummy docker compose up --build     # C: no model at all
docker compose --profile ollama up --build      # D: Ollama container; then pull the model once:
docker compose exec ollama ollama pull qwen3.5:9b
OLLAMA_BASE_URL=http://ollama:11434 docker compose --profile ollama up   # point the API at it
```

Start-up order is enforced by health checks: `qdrant` → `indexer` (builds the index
once; skipped when it already exists) → `api` (healthy when `/health` answers) → `ui`.

| URL | What |
|---|---|
| http://localhost:8501 | Streamlit UI |
| http://localhost:8000/health | API health |
| http://localhost:8000/docs | OpenAPI docs |
| http://localhost:6333/dashboard | Qdrant dashboard |

Stop with `docker compose down`. Add `-v` to also delete the index volume.

## 5. Using the UI

1. **Ask:** type a question, or click one of the examples in the sidebar, then press **Ask**.
2. **Watch the agent:** the status panel streams each step as it finishes:
   * 🛡️ **guard:** in scope or not
   * 🧭 **planner:** the subtasks it chose, e.g. one search, one deadline, one fine
   * ⚙️ **run_subtask:** which tool each subtask used
   * ↳ 🔎📊🔗✅✏️ **RAG steps:** the search query, the reranked provisions with scores,
     the Omnibus amendments linked in, the relevance decision, and any rewrite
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

**Good questions:** name the system and what you need to know. For example: "We deploy
an AI system to score creditworthiness. Is it high-risk, from when must we comply, and
what is our maximum fine at €300m turnover as an SME?"

**What it won't do:** answer questions outside EU AI regulation, give legal advice, or
compute a fine without a turnover. In that last case it explains the rule instead.

## 6. Using the API directly

```bash
curl -sN localhost:8000/chat -H 'content-type: application/json' \
  -d '{"question":"When do the Annex III high-risk obligations apply?","today":"2026-12-08"}'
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

## 7. Tests, evaluation, load test

```bash
uv run pytest                                   # 24 tests, <1 s, no model needed
uv run ruff check src eval tests ui loadtest

# evaluation (stop the native API first: embedded Qdrant is single-process)
uv run python eval/run_eval.py retrieval        # retrieval ablation, no LLM, ~1 min
uv run python eval/run_eval.py agent --tag mine # full agent, 18 questions, ~6 min
uv run python eval/run_eval.py baseline         # single-shot RAG control, ~2 min
uv run python eval/compare.py agent-final agent-mine baseline
uv run python eval/calibrate_grading.py eval/results/agent-mine.json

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

The full list is in `docs/TECHNICAL_SPEC.md` §8.

For better throughput under concurrent load, let Ollama serve requests in parallel
(see `docs/LOADTEST.md`):

```bash
brew services stop ollama
OLLAMA_NUM_PARALLEL=2 OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 ollama serve
```

## 9. Updating the legal texts

`data/raw/*.md` are Markdown conversions of the EUR-Lex HTML pages (CELEX
32024R1689, 32026R1744). EUR-Lex blocks plain `curl` with a bot challenge, so fetch
the pages in a browser or a scraping service, save them as Markdown under the same
names, and rebuild:

```bash
uv run python -m aiact.ingest.build_index       # recreates the collection
uv run pytest tests/test_parse.py               # checks articles, annexes, amendment points
```

If the law changes, also review `src/aiact/tools/fines.py` and `tools/deadlines.py`:
they encode Art. 99/101/111/113 by hand.

## 10. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `RuntimeError: Storage folder data/qdrant is already accessed by another instance` | embedded Qdrant is single-process. Stop the API (or the other script), or use `QDRANT_URL`. |
| `/health` → `store: error … collection not found` | the index was not built. Run `python -m aiact.ingest.build_index`. |
| API logs `LLM warm-up failed` / chat returns `ConnectError` | Ollama is not running, or the wrong `OLLAMA_BASE_URL` is set. In Docker on macOS use `http://host.docker.internal:11434` (default in Compose). |
| `model "qwen3.5:9b" not found` | `ollama pull qwen3.5:9b` |
| First answer is slow (~10 s extra) | model load. The API warms it up at start; `keep_alive` is 30 min. |
| Answers take 30–60 s | a corrective loop ran (repair/replan/rewrite). Check the verifier line in the UI. Long multi-part questions cost more decode tokens. |
| Very slow / swapping on 16 GB | Docker VM (4 GB) + 9B model + browser. Stop Colima when running natively, or use `qwen3.5:4b`. |
| `docker compose` says `unknown command` | Homebrew plugins are not registered; see §1. |
| UI says "API not reachable" | the API is still starting (indexer first), or `API_URL` is wrong. |

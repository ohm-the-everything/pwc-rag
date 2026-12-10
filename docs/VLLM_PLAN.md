# NVIDIA Serving Stack Plan for Evaluations (vLLM / OpenAI-Compatible)

## Context & Engine Choice (Late 2026)

Step 7 measured Ollama (`llama.cpp`) on an H200 stalling around 8 parallel streams (~95 tok/s aggregate, slower than ~120 tok/s on an L40S at 8 slots) because Qwen3.5's hybrid linear-attention architecture batches poorly in `llama.cpp`. The product default stays local **Ollama** (Mac), while rented GPU evaluations add a second **OpenAI-compatible HTTP backend** targeting **vLLM** (with **SGLang** as a zero-code-change pod fallback).

- **Engine**: **vLLM** (`vllm/vllm-openai`, pinned tag `v0.35.0` (first H200 attempt with `v0.19.0` and quoted JSON flags never came up; see the note in section 3)). Native V1 Hybrid KV Cache Manager handles Qwen3.5's interleaved Gated DeltaNet + full-attention layers with automatic prefix caching, `--language-model-only` (skips the unused vision encoder), built-in `/health` and `/version` endpoints, and clean RunPod `dockerArgs` startup. **SGLang** (`>= 0.5.10`, `lmsysorg/sglang:latest`, port 30000) is an alternative if RadixAttention prefix reuse wins on our shared prompts; the Python client talks plain `/v1/chat/completions` and works with either.
- **Model ID & precision**: Default **`Qwen/Qwen3.5-9B` in BF16** (~19 GB VRAM, Apache-2.0, ungated). On L40S (48 GB), H100 (80 GB), RTX PRO 6000 (96 GB), or H200 (141 GB), 19 GB weights leave 29–122 GB for KV + DeltaNet recurrent states—ample for 32–64+ concurrent 8k-context streams with zero quantization drift. Optional FP8 for 24 GB GPUs or >64 concurrency: **`RedHatAI/Qwen3.5-9B-FP8-dynamic`** (~13.5 GB; W8A8 FP8 with `lm_head`, vision, and sensitive `linear_attn` DeltaNet layers kept in BF16—no first-party `Qwen/Qwen3.5-9B-FP8` exists).

---

## 1. Backend Design

### Config Switch (`src/aiact/config.py`)

Keep `llm_backend: str = "ollama"` as the default and validate allowed values `("ollama", "openai", "dummy")` at startup. Keep backend/URL/model out of `src/aiact/setting_domains.py` (startup-fixed, not runtime-editable in the UI). Add:

- `openai_base_url: str = "http://localhost:8000/v1"` (normalized with `.rstrip("/")`; server root for `/version` and `/health` derived via `.removesuffix("/v1")`).
- `openai_model: str = "Qwen/Qwen3.5-9B"`
- `openai_api_key: SecretStr | None = None` (optional `Authorization: Bearer ...` header; never logged or written to eval `meta`).
- `openai_enable_thinking: bool = False` (mirrors `OllamaLLM`'s `reasoning=False`).

### Client Implementation (`src/aiact/llm.py`)

Add `OpenAILLM(LLM)` using **`httpx.AsyncClient`** (already in `pyproject.toml`—**zero new dependencies**). Direct `httpx` avoids `langchain-openai` overhead, lets us pass `User-Agent: eval-client/1.0` (required by RunPod's Cloudflare proxy), sets `httpx.Limits(max_connections=128, max_keepalive_connections=64)` for high eval concurrency, and makes offline tests trivial via `httpx.MockTransport`.

| Concern | `OllamaLLM` (existing) | `OpenAILLM` (new) |
|---|---|---|
| Client name | `ollama:<ollama_model>` | `openai:<openai_model>` |
| Endpoint | `ChatOllama` (`/api/chat`) | `POST {openai_base_url}/chat/completions` |
| Thinking off | `reasoning=False` | `"chat_template_kwargs": {"enable_thinking": False}` in request body + server `--default-chat-template-kwargs` |
| Structured output | `format=schema.model_json_schema()` | `"response_format": {"type": "json_schema", "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()}}` (omit `strict: true` so Pydantic optional defaults & discriminated unions pass vLLM/SGLang grammar compilers) |
| Validation & retry | `LLM.structured()` (1 retry, sets `valid=False`, else `fallback`) | Unchanged—inherits `LLM.structured()`, validates via `schema.model_validate_json(content)` |
| Temperature | `temperature=s.llm_temperature` | `"temperature": s.llm_temperature` (plus `"seed": 0` when `temperature == 0.0`) |
| Max tokens | `num_predict`: `max_tokens_text` (700), `max_tokens_claims` (2048 for `Draft`), `max_tokens_structured` (1024) | `"max_tokens"`: identical cap selection via shared helper `_structured_cap(schema, s)` |
| Context (`num_ctx`) | Per-request `num_ctx=s.llm_num_ctx` (8192) | Enforced server-side via `--max-model-len 8192`; client keeps `_record()`'s `>= 0.9 * llm_num_ctx` warning |
| Timeouts | `client_kwargs={"timeout": s.llm_timeout_s}` | `httpx.Timeout(s.llm_timeout_s, connect=30.0)` |
| Truncation | `done_reason == "length"` -> `had_truncated_call` / `cut_to_last_sentence + TRUNCATED_NOTE` | `choices[0]["finish_reason"] == "length"` mapped into `CallStats.stop_reason` (identical downstream behavior) |
| Token & timing stats | `prompt_eval_count`, `eval_count`, `prompt_eval_s`, `eval_s`, `load_s`, `overhead_s` | `usage.prompt_tokens`, `usage.completion_tokens`; `latency_s` & `started_at` measured client-side; `prompt_eval_s = eval_s = load_s = overhead_s = 0.0` (OpenAI API has no server phase breakdown—do not dump `latency_s` into `overhead_s`) |

Extend `get_llm()`'s cache key with `(s.openai_base_url, s.openai_model, s.openai_api_key, s.openai_enable_thinking)` and dispatch `"dummy" -> DummyLLM`, `"openai" -> OpenAILLM(s)`, `"ollama" -> OllamaLLM(s)`.

### Eval Provenance (`eval/run_eval.py` & `eval/aggregate_runs.py`)

In `provenance(started)`:
- Always record top-level `"backend": s.llm_backend` and `"model_id": s.openai_model if s.llm_backend == "openai" else s.ollama_model`.
- Strip `openai_api_key` and `runtime_config_token` from `meta["settings"]`.
- When `s.llm_backend == "openai"`, probe `{server_root}/version` and `{openai_base_url}/models` (with `User-Agent: eval-client/1.0`, timeout 5 s) and record:
  - `engine` (`EVAL_ENGINE`, default `"vllm"`), `engine_version` (from `/version`),
  - `served_model_id` and `max_model_len` (from `/v1/models`),
  - `precision` (`EVAL_PRECISION`, e.g. `"bf16"` or `"fp8-dynamic"`), `model_revision` (`EVAL_MODEL_REV`, optional HF SHA).
- In `eval/aggregate_runs.py`, add a backend/model/precision consistency check alongside `questions_sha256` so Ollama and vLLM runs can never be silently mixed in one group or paired comparison (overridable only via `--allow-mixed-backend` for explicit cross-backend validation).

---

## 2. File-by-File Change List & Unit Tests

| File | Exact Changes (Classes / Functions) |
|---|---|
| `src/aiact/config.py` | `Settings`: add `openai_base_url`, `openai_model`, `openai_api_key`, `openai_enable_thinking`; validate `llm_backend in ("ollama", "openai", "dummy")` in `validate_runtime_domains()`. |
| `src/aiact/llm.py` | Add `_structured_cap(schema, s)` helper; add `OpenAILLM` (`__init__`, `_headers`, `_payload`, `_post`, `_stats`, `_structured`, `text`); update `get_llm()` cache key and dispatch. |
| `src/aiact/runtime_config.py` | `snapshot()`: include `"llm_backend"` and `"openai_base_url"` (when `llm_backend == "openai"`) in `"fixed"`. |
| `eval/run_eval.py` | `provenance()`: add `backend`, `model_id`, OpenAI `/version` + `/v1/models` probes (`engine`, `engine_version`, `served_model_id`, `max_model_len`, `precision`, `model_revision`), `User-Agent` header, exclude secrets from `meta["settings"]`. |
| `eval/aggregate_runs.py` | Add `_backend_sig(run)` and enforce matching backend/model/precision in `main()` and `paired_reports()`, with `--allow-mixed-backend` opt-in. |
| `scripts/runpod.sh` | Add `BACKEND` (`ollama` \| `vllm`), `VLLM_*` vars; update `url()`, `cmd_up()`, `cmd_ready()`, `cmd_eval()`. Leave `cmd_watchdog()`, `cmd_down()`, `cmd_down_one()`, `cmd_status()`, `cmd_gpus()`, `pod_reply()` untouched. |
| `scripts/ab_run.sh` | Replace hardcoded concurrency `8` in `runpod.sh eval ...` call with `${CONCURRENCY:-8}`. |
| `pyproject.toml` | No changes (`httpx>=0.27` is already a runtime dependency). |

### Unit Tests to Add (Zero Network)

- **`tests/test_llm.py`** (new):
  1. `test_openai_structured_payload_and_stats`: inject `httpx.MockTransport` into `OpenAILLM`; exercise all 6 graph schemas (`GuardDecision`, `Plan`, `Grades`, `Rewrite`, `Draft`, `Verdict`); assert URL, `User-Agent`, optional `Authorization`, `temperature`, `max_tokens` (2048 for `Draft`, 1024 for others), `response_format.type == "json_schema"`, `chat_template_kwargs == {"enable_thinking": False}`, and `CallStats` (`prompt_tokens`, `completion_tokens`, `stop_reason`, `overhead_s == 0.0`).
  2. `test_openai_structured_retry_and_fallback`: first mock response invalid JSON -> `calls[0].valid is False`, second succeeds; two invalid responses return `fallback` or raise `ValidationError`.
  3. `test_openai_text_truncation_and_had_truncated_call`: `finish_reason == "length"` triggers `cut_to_last_sentence` + `TRUNCATED_NOTE` on `text()`, and `had_truncated_call(Draft)` returns `True` on truncated `Draft`.
  4. `test_get_llm_dispatch_cache_and_invalid_backend`: verifies `"dummy"`/`"ollama"`/`"openai"` dispatch, cache invalidation when `openai_model`/`llm_temperature` changes, and `ValidationError` on invalid `LLM_BACKEND`.
- **`tests/test_eval_reports.py`** (extend):
  5. `test_provenance_openai_records_engine_and_omits_secrets`: monkeypatch `httpx.get` for `/version` and `/v1/models`; assert `backend`, `model_id`, `engine_version`, `precision`, `max_model_len`, and absence of `openai_api_key` / `runtime_config_token`.
  6. `test_aggregate_rejects_mixed_backends`: verify `aggregate_runs.py` exits non-zero when mixing Ollama and OpenAI runs unless `--allow-mixed-backend` is passed.
- **`tests/test_runpod.py`** (extend):
  7. `test_up_vllm_graphql_payload`: with `BACKEND=vllm`, assert `imageName`, `ports: "8000/http"`, `containerDiskInGb: 50`, and `dockerArgs` flags (`--model`, `--max-model-len 8192`, `--language-model-only`, `--default-chat-template-kwargs`).
  8. `test_ready_vllm_health_and_warmup`: mock `curl` for `/health`, `/version`, `/v1/models`, and `/v1/chat/completions`; assert failure if `<think>` appears or JSON is invalid.

---

## 3. Pod Side (`scripts/runpod.sh` & Concurrency)

Default `BACKEND="${BACKEND:-ollama}"` preserves existing commands verbatim. With `BACKEND=vllm`:

- **Image & GPU list**: `VLLM_IMAGE="${VLLM_IMAGE:-vllm/vllm-openai:v0.19.0}"` (verify exact latest stable tag `>= v0.17.0` at rollout; never float `:latest` across an A/B). Default `VLLM_GPUS`: `SECURE:NVIDIA H100 PCIe,SECURE:NVIDIA H100 NVL,SECURE:NVIDIA RTX PRO 6000 Blackwell Server Edition,SECURE:NVIDIA L40S,SECURE:NVIDIA H200` (confirm exact IDs with `scripts/runpod.sh gpus`).
- **Disk & model download**: `containerDiskInGb: 50`, `volumeInGb: 0` (19 GB BF16 weights + HF/Triton/FlashInfer JIT cache fit with headroom). Pass `env: [{key:"HF_HUB_ENABLE_HF_TRANSFER", value:"1"}]` for fast weight pulls (~20–40 s on datacenter links).
- **Start command (`dockerArgs`)**: built via `python3 -c 'import json...'` so JSON flags escape cleanly into GraphQL:
  ```text
  --model Qwen/Qwen3.5-9B --host 0.0.0.0 --port 8000 --dtype bfloat16 \
  --max-model-len 8192 --language-model-only --enable-prefix-caching \
  --gpu-memory-utilization 0.90 --max-num-seqs 64 \
  --structured-outputs-config {"backend":"auto"}
  ```
  *(Omit `--reasoning-parser qwen3` while thinking is off—avoids reasoning-parser/XGrammar handoff bugs; `VLLM_STRUCTURED_BACKEND` overrides `"auto"` to `"guidance"` if needed.)*
- **No shell quoting**: RunPod passes `dockerArgs` without a shell, so JSON values go unquoted and without spaces. Thinking is turned off per request (`chat_template_kwargs`), not by `--default-chat-template-kwargs`, which v0.35.0 no longer has. The first H200 attempt (10 Dec 2026, v0.19.0 with quoted JSON flags) never answered on /health in 12 minutes; container logs are not reachable from the script.
- **URL & port**: `ports: "8000/http"`; `url()` returns `https://$1-8000.proxy.runpod.net`.
- **Health check (`cmd_ready`)**:
  1. Poll `GET $u/health` (HTTP 200, up to 12 min to cover image pull, weight download, and CUDA graph capture).
  2. Print `GET $u/version` and verify `$MODEL` appears in `GET $u/v1/models`.
  3. Run one warm-up `POST $u/v1/chat/completions` using `GuardDecision`'s `json_schema` + `enable_thinking: false`; fail fast if `<think>` appears or JSON fails to parse.
- **Eval invocation (`cmd_eval`)**: export `LLM_BACKEND=openai`, `OPENAI_BASE_URL="$(url "$id")/v1"`, `OPENAI_MODEL="$MODEL"`, `EVAL_ENGINE=vllm`, `EVAL_PRECISION="${VLLM_DTYPE:-bf16}"`, `EVAL_HARDWARE="RunPod $gpu, vLLM, $MODEL ${VLLM_DTYPE:-bf16}"`.
- **Cost guard & watchdog**: `cmd_watchdog`, `cmd_down`, `cmd_down_one`, `pod_reply` stay **completely unchanged**.
- **Raising eval concurrency**: default `conc` to `32` for `BACKEND=vllm` (vs `8` for `ollama`); parameterize `CONCURRENCY` in `scripts/ab_run.sh`. Target 32–52 concurrent questions (one full held-out wave of 52 questions in flight) once Gate 3 confirms local Mac ONNX reranking + embedded Qdrant do not saturate.

---

## 4. Validation Protocol (Before Trusting Results)

Run once on a single pod (~15–25 min total) before any A/B:

1. **Schema & thinking smoke test (~2 min)**: send 1 call per schema (`GuardDecision`, `Plan` discriminated union with `minItems`/`maxItems`, `Grades`, `Rewrite`, `Draft`, `Verdict`) + 1 free-text call + 1 forced-truncation call (`max_tokens=5`). **Gate**: 100% first-try valid JSON, 0 `<think>` tokens in `content`, `finish_reason == "length"` detected. If `Plan` fails under `auto`/`xgrammar`, switch to `--structured-outputs-config '{"backend":"guidance"}'` and re-verify.
2. **Dev-set compliance & quality comparison (~4 min)**: 3 runs on `eval/questions.yaml` (18 questions) in `free-text` and 2 runs in `grounded` at `--concurrency 18`. **Gates**: `errors == 0`, `invalid_llm_outputs` <= 1% (target 0%), `out_of_scope_refused == 2/2`, `contradiction_rate` and `invalid_citation_rate` no worse than Ollama GGUF runs (`aggregate_runs.py --allow-mixed-backend`), and document the `fully_correct` delta.
3. **Throughput sweep (~8 min)**: run `eval/heldout.yaml` (52 questions, free-text) at `--concurrency 8, 16, 32, 52`. Record wall time, aggregate output tok/s (`sum(completion_tokens) / wall_s`), and Mac CPU utilization. **Gate**: pick the highest concurrency with 0 HTTP/proxy timeouts and rising aggregate tok/s (target: >= 800 tok/s on H100/H200 vs ~95–120 on Ollama, i.e., ~45–90 s per 52-question run).
4. **Determinism check (~2 min)**: 2 identical dev runs at `concurrency=1` and 2 at `concurrency=18` (`temperature=0`); measure run-to-run variance to calibrate repeat counts.

**Expected validation cost**: L40S (~$1.09/h) -> **~$0.45**; H100 PCIe (~$2.89/h) -> **~$1.20**; H200 SXM (~$5.29/h) -> **~$2.20** (RunPod bills per second; watchdog cap stays active).

---

## 5. Risks & Open Questions

- **Hybrid Gated DeltaNet compatibility**: Qwen3.5-9B (`Qwen3_5ForConditionalGeneration`) interleaves linear-attention (GDN) and full-attention layers. Verify the pinned vLLM tag supports `--language-model-only` + `--enable-prefix-caching` together on Hopper/Blackwell without CUDA-graph or FLA kernel bugs (fallback: drop `--language-model-only`, disable prefix caching, or swap to SGLang).
- **Discriminated union & array bounds in `Plan`**: `Plan` emits `$defs`, `discriminator`, `oneOf`, `minItems=1`, `maxItems=4`. XGrammar has historically rejected or degraded some of those keywords; Gate 1 must confirm whether `auto` falls back cleanly or whether `--structured-outputs-config '{"backend":"guidance"}'` should be the default.
- **Thinking-mode leakage**: Confirm `enable_thinking: false` (server default + per-request `chat_template_kwargs`) suppresses `<think>` cleanly on both structured and free-text calls without enabling `--reasoning-parser qwen3`.
- **Non-determinism at `temperature=0`**: Continuous batching varies reduction order across batch sizes, causing occasional token flips at `temperature=0`. Open question: accept small variance and keep interleaved repeated runs (as in Step 7), or test `VLLM_BATCH_INVARIANT=1` on H100/H200 (costs ~20–35% throughput for bit-exact outputs)?
- **Precision & runtime divergence vs GGUF Q4_K_M**: BF16 on vLLM differs from Ollama's GGUF Q4_K_M (and Mac MLX NVFP4) in weights, chat-template rendering, and grammar masking, which can shift borderline answers. Rule: **never mix vLLM and Ollama results in one A/B**; re-baseline on vLLM and spot-check winning changes on local Ollama before shipping.
- **Proxy & client-side bottlenecks**: RunPod's Cloudflare proxy enforces ~100 s per-request timeouts (fine when requests finish in seconds, risky if queuing at very high concurrency), and 52 concurrent questions share one Mac process for ONNX reranking and embedded Qdrant—Gate 3 will expose whether concurrency caps out at 32 or 52.

"""Functional evaluation.

  uv run python eval/run_eval.py retrieval            # node level: retrieval ablation, no LLM
  uv run python eval/run_eval.py agent  --tag final   # full workflow
  uv run python eval/run_eval.py baseline             # single-shot RAG, same LLM, for comparison
  uv run python eval/run_eval.py rescore eval/results/agent-*.json   # re-score saved answers

Results go to eval/results/<mode>[-<tag>].json, with a `meta` block (start/end time,
git commit, model and digest, settings, question-set hash); a summary is printed.

Scoring (per in-scope question):
  facts          share of required fact groups found in the answer body (the verifier's
                 caveat is stripped first, so a warning cannot supply the required words)
  contradictions statements that contradict the law or the gold answer: a fine cap pair
                 that does not exist in Art. 99/101 ('EUR 35m or 3%'), or a question-specific
                 `forbidden` pattern (e.g. denying that a listed system is high-risk)
  fully_correct  facts == 1 and no contradictions
"""

from __future__ import annotations

import argparse
import os
import asyncio
import hashlib
import json
import statistics
import subprocess
import time
from datetime import datetime
from pathlib import Path

import httpx
import yaml

from aiact.config import get_settings
from aiact.graph import prompts
from aiact.graph.main_graph import build_evidence, extract_citations, graph
from aiact.llm import get_llm, start_recording, stats_to_dicts
from aiact.retrieval.query import retrieve_candidates
from aiact.retrieval.store import get_store
from aiact.scoring import (  # noqa: F401  (re-exported for rescore and the tests)
    CAVEAT,
    STATUTORY_CAPS,
    answer_body,
    contradictions,
    fact_ok,
    facts_score,
    planned_tool_calls,
    ref_match,
    ref_recall,
    score_row,
    tool_scores,
    verifier_path,
)

HERE = Path(__file__).parent
OUT = HERE / "results"
QUESTIONS = HERE / "questions.yaml"

def load() -> tuple[str, list[dict]]:
    data = yaml.safe_load(QUESTIONS.read_text())
    return data["as_of"], data["questions"]


# --------------------------------------------------------------------------- modes


GROUNDED: bool | None = None  # --grounded / --free-text; None = the QUOTE_CLAIMS setting


async def run_graph(question: str, today: str) -> tuple[dict, list[dict], str | None]:
    """Stream the graph so the trace of completed nodes survives a crash."""
    state: dict = {}
    trace: list[dict] = []
    try:
        async for ns, mode, chunk in graph.astream(
                {"question": question, "today": today,
                 **({"grounded": GROUNDED} if GROUNDED is not None else {})},
                stream_mode=["updates", "values"], subgraphs=True):
            if mode == "values" and not ns:
                state = chunk
            elif mode == "updates" and not ns:
                for upd in chunk.values():
                    trace += (upd or {}).get("trace", [])
        return state, state.get("trace", trace), None
    except Exception as e:  # keep evaluating the rest
        return state, trace, f"{type(e).__name__}: {e}"


def _result_summary(r: dict) -> dict:
    out = r.get("output") or {}
    return {k: v for k, v in r.items() if k != "output"} | {
        "passages": [{"citation": p["citation"], "rerank_score": p.get("rerank_score"),
                      "linked": p.get("linked", False), "weak": p.get("weak", False)}
                     for p in out.get("passages", [])],
        "tool_output": None if r["kind"] == "search" else out,
        "output": out}  # full evidence text: lets rescore check citations paragraph by paragraph


CONCURRENCY = 1  # --concurrency: questions in flight at once (needs a server with parallel slots)


async def run_agent(as_of: str, qs: list[dict]) -> list[dict]:
    sem = asyncio.Semaphore(CONCURRENCY)
    # load the model before timing starts, so the first questions do not carry a cold start
    # (about 100 s on a fresh GPU pod)
    await get_llm().text("Reply with OK.", "OK?")

    async def one(q: dict) -> dict:
        async with sem:
            return await _agent_row(as_of, q)

    # gather keeps the question order whatever order they finish in
    return list(await asyncio.gather(*(one(q) for q in qs)))


async def _agent_row(as_of: str, q: dict) -> dict:
    if True:
        t0 = time.perf_counter()
        st, trace, err = await run_graph(q["question"], as_of)
        latency = time.perf_counter() - t0
        results = st.get("results", []) if not err else []
        _, labels = build_evidence(results)  # what the synthesizer was shown
        retrieved = sorted({p["citation"] for r in results
                            for p in (r.get("output") or {}).get("passages", [])})
        answer = st.get("answer", "")
        llm_calls = [c for e in trace for c in e.get("llm", [])]
        row = {
            "id": q["id"], "category": q["category"], "error": err,
            "in_scope": st.get("in_scope"),
            **score_row(q, answer, st.get("citations", []), trace, labels, st.get("in_scope"),
                        results, as_of),
            "evidence_recall": ref_recall(q["expected_refs"], sorted(labels)),
            "retrieved_recall": ref_recall(q["expected_refs"], retrieved),
            "verifier_action": (st.get("verdict") or {}).get("action"),
            # quote-backed claims as returned (after any removal), and each draft's checks
            "claims": st.get("claims", []),
            "draft_claims": [(e.get("detail") or {}) for e in trace if e.get("node") == "synthesizer"],
            "removed_claims": (st.get("verdict") or {}).get("removed_claims", []),
            "rounds": st.get("round", 0), "plan": st.get("plan", []),
            "latency_s": latency, "llm_calls": len(llm_calls),
            "invalid_llm_outputs": sum(not c.get("valid", True) for c in llm_calls),
            "completion_tokens": sum(c["completion_tokens"] for c in llm_calls),
            "prompt_tokens": sum(c["prompt_tokens"] for c in llm_calls),
            "answer": answer, "citations": st.get("citations", []),
            "evidence_labels": sorted(labels),
            "results": [_result_summary(r) for r in results],
            "trace": trace,
        }
        print(f"{q['id']} {q['category']:13} facts={row['facts']:.2f} "
              f"ok={row['fully_correct']} path={row['verifier_path']} {latency:5.1f}s "
              f"calls={len(llm_calls)}"
              + (f" MISSED {row['missed_facts']}" if row["missed_facts"] else "")
              + (f" CONTRA {row['contradictions']}" if row["contradictions"] else "")
              + (f" ERROR {err}" if err else ""))
        return row


async def run_baseline(as_of: str, qs: list[dict]) -> list[dict]:
    """Single-shot RAG with the same retriever, reranker and synthesis prompt: no guard,
    no planning, no tools, no verification."""
    store, llm = get_store(), get_llm()
    rows = []
    for q in qs:
        t0 = time.perf_counter()
        calls = start_recording()
        hits = await asyncio.to_thread(store.search, q["question"])
        top = await asyncio.to_thread(store.rerank, q["question"], hits)
        res = [{"id": 0, "kind": "search", "query": q["question"],
                "output": {"passages": [p.to_dict() for p in top]}}]
        evidence, labels = build_evidence(res)
        answer = await llm.text(prompts.SYNTHESIZER.format(today=as_of),
                                f"Question: {q['question']}\n\nEVIDENCE:\n{evidence}",
                                ctx={"question": q["question"], "evidence": evidence, "results": res})
        cits = extract_citations(answer)
        row = {"id": q["id"], "category": q["category"], "error": None, "in_scope": True,
               **score_row(q, answer, cits, [], labels, True, res, as_of),
               "evidence_recall": ref_recall(q["expected_refs"], sorted(labels)),
               "retrieved_recall": ref_recall(q["expected_refs"], sorted(labels)),
               "latency_s": time.perf_counter() - t0, "llm_calls": len(calls),
               "completion_tokens": sum(c.completion_tokens for c in calls),
               "prompt_tokens": sum(c.prompt_tokens for c in calls),
               "llm": stats_to_dicts(calls), "answer": answer, "citations": cits,
               "evidence_labels": sorted(labels)}
        rows.append(row)
        print(f"{q['id']} facts={row['facts']:.2f} ok={row['fully_correct']} "
              f"ev_recall={row['evidence_recall']}")
    return rows


def run_retrieval(qs: list[dict], k: int = 5) -> dict:
    """Node-level ablation on the raw question. Every variant draws 20 candidates and is
    scored on its top k=5 *without* amendment links, so the arms are comparable. The last
    rows add amendment links to the reranked top 5, to show what linking contributes.
    Note: the hybrid arm prefetches 2x20 candidates per modality before RRF fusion."""
    store = get_store()
    modes: dict[str, list[tuple[float, float]]] = {}
    for q in qs:
        if not q["expected_refs"]:
            continue
        variants = {m: store.search(q["question"], k=20, mode=m) for m in ("dense", "sparse", "hybrid")}
        question = q["question"]
        fused = retrieve_candidates(store, question, question, k=20)
        variants = {f"{m}@{k}": hits[:k] for m, hits in variants.items()} | {
            f"deterministic@{k}": fused[:k],
            f"hybrid+rerank@{k}": store.rerank(question, variants["hybrid"], k),
            f"deterministic+rerank@{k}": store.rerank(question, fused, k),
        }
        for name, hits in variants.items():
            cits = [p.citation for p in hits]
            first = next((i + 1 for i, c in enumerate(cits)
                          if any(ref_match(e, c) for e in q["expected_refs"])), None)
            rr = 1 / first if first else 0.0
            modes.setdefault(name, []).append((ref_recall(q["expected_refs"], cits), rr))
            if "+rerank" in name:
                linked = cits + [a.citation for a in store.amendments_for(
                    sorted({p.ref for p in hits if p.source == "ai_act"}))]
                modes.setdefault(f"{name}+links", []).append(
                    (ref_recall(q["expected_refs"], linked), rr))
    summary = {name: {"recall": statistics.mean(r for r, _ in v),
                      "mrr": statistics.mean(m for _, m in v), "n": len(v)}
               for name, v in modes.items()}
    for name, s in summary.items():
        print(f"{name:26} recall={s['recall']:.3f} MRR={s['mrr']:.3f} (n={s['n']})")
    return summary


# --------------------------------------------------------------------------- summary


def _quotes_found(rows: list[dict]) -> str | None:
    """Quotes found / claims written, in the first draft of each answer."""
    firsts = [next((d for d in r.get("draft_claims") or [] if d.get("mode") == "claims"), None)
              for r in rows]
    firsts = [d for d in firsts if d]
    if not firsts:
        return None
    return f"{sum(d['quotes_found'] for d in firsts)}/{sum(d['claims'] for d in firsts)}"


def summarise(rows: list[dict]) -> dict:
    ins = [r for r in rows if r["category"] != "out_of_scope"]
    oos = [r for r in rows if r["category"] == "out_of_scope"]

    def mean(xs):
        xs = list(xs)
        return statistics.mean(xs) if xs else None

    def vals(key):
        return [r[key] for r in ins if r.get(key) is not None]

    tools = [r["tools"] for r in ins if r.get("tools")]
    called = sum(t["n_called"] for t in tools)
    expected = sum(t["n_expected"] for t in tools)
    tp = sum(t["tp"] for t in tools)
    lat = sorted(r["latency_s"] for r in rows)
    paths = [r.get("verifier_path") or [] for r in ins]
    paths = [p for p in paths if p]
    return {
        "n": len(rows), "n_in_scope": len(ins),
        "fully_correct": mean(float(r["fully_correct"]) for r in ins),
        "fully_correct_n": sum(bool(r["fully_correct"]) for r in ins),
        "facts_coverage": mean(vals("facts")),
        "contradiction_rate": mean(float(bool(r.get("contradictions"))) for r in ins),
        "out_of_scope_refused": f"{sum(bool(r['guard_ok']) for r in oos)}/{len(oos)}",
        "guard_accuracy": mean(float(r["guard_ok"]) for r in rows),
        "evidence_recall": mean(vals("evidence_recall")),
        "retrieved_recall": mean(vals("retrieved_recall")),
        "citation_recall": mean(vals("citation_recall")),
        "invalid_citation_rate": mean(float(bool(r["invalid_citations"])) for r in ins
                                      if r.get("invalid_citations") is not None),
        # "paragraph": checked against the saved evidence text; "label": against the
        # labels only (runs saved without evidence text), which cannot see a wrong paragraph
        "citation_check": sorted({r.get("citation_check", "paragraph") for r in ins}),
        # answers stating a figure found in no source; None when no evidence text was saved
        "ungrounded_rate": (mean(float(bool(r["ungrounded_figures"])) for r in ins
                                 if r.get("ungrounded_figures") is not None)
                            if any(r.get("ungrounded_figures") is not None for r in ins) else None),
        # quote-backed claims: drafts written as claims, quotes found in first drafts, and
        # answers that lost a claim at give-up
        "claims_mode_rate": (mean(float(any(d.get("mode") == "claims" for d in r["draft_claims"]))
                                  for r in ins) if any("draft_claims" in r for r in ins) else None),
        "quotes_found_first_draft": _quotes_found(ins),
        "answers_with_removed_claims": (sum(bool(r.get("removed_claims")) for r in ins)
                                        if any("removed_claims" in r for r in ins) else None),
        "tier_misattribution_rate": mean(float(bool(r.get("tier_misattributions"))) for r in ins),
        # micro-averaged over calls: tp / calls made, tp / calls expected
        "tool_precision": f"{tp}/{called}" if tools else None,
        "tool_recall": f"{tp}/{expected}" if tools else None,
        "tool_args_exact": (f"{sum(t['args_ok'] for t in tools)}/{sum(t['args_n'] for t in tools)}"
                            if tools else None),
        "verifier_first_pass_accept": mean(float(p[0] == "accept") for p in paths),
        "verifier_eventual_accept": mean(float(p[-1] == "accept") for p in paths),
        "verifier_give_up": mean(float(p[-1] == "give_up") for p in paths),
        "errors": sum(bool(r.get("error")) for r in rows),
        "latency_p50_s": statistics.median(lat),
        "latency_max_s": lat[-1],
        "llm_calls_mean": mean(r["llm_calls"] for r in rows),
        "completion_tokens_mean": mean(r.get("completion_tokens", 0) for r in rows),
    }


# --------------------------------------------------------------------------- provenance


def provenance(started: datetime) -> dict:
    s = get_settings()
    meta = {"started_at": started.isoformat(timespec="seconds"),
            "finished_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "questions_sha256": hashlib.sha256(QUESTIONS.read_bytes()).hexdigest()[:12],
            "concurrency": CONCURRENCY, "grounded": GROUNDED,
            # where the LLM ran, e.g. "Mac mini M6" or "RunPod RTX 4090" (EVAL_HARDWARE)
            "hardware": os.environ.get("EVAL_HARDWARE"),
            "settings": {k: v for k, v in s.model_dump().items()
                         if k not in ("raw_dir", "qdrant_path", "fastembed_cache")}}
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                                text=True, cwd=HERE, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "../src", "."],
                               capture_output=True, text=True, cwd=HERE).stdout.strip()
        meta["git_commit"] = commit + ("+dirty" if dirty else "")
    except Exception:
        meta["git_commit"] = None
    if s.llm_backend == "ollama":
        try:
            tags = httpx.get(f"{s.ollama_base_url}/api/tags", timeout=5).json()["models"]
            meta["model_digest"] = next((m["digest"][:12] for m in tags
                                         if m["name"] == s.ollama_model), None)
            meta["ollama_version"] = httpx.get(f"{s.ollama_base_url}/api/version",
                                               timeout=5).json()["version"]
        except Exception:
            meta["model_digest"] = None
    return meta


# --------------------------------------------------------------------------- rescore


def rescore(paths: list[str]) -> None:
    """Re-score saved answers with the current rubric: facts, contradictions, tool
    arguments from the planner trace, first-pass verifier acceptance, and invalid
    citations against the labels the synthesizer was shown. Evidence recall is kept as
    recorded. Writes <file>.rescored.json next to each input."""
    as_of, qs = load()
    by_id = {q["id"]: q for q in qs}
    for path in paths:
        if path.endswith(".rescored.json"):
            print(f"skip {path} (already a re-score)")
            continue
        data = json.loads(Path(path).read_text())
        rows = data.get("rows", [])
        if not rows:
            continue
        missing = sorted({r["id"] for r in rows} - set(by_id))
        if missing:
            raise SystemExit(f"{path}: question ids not in {QUESTIONS.name}: {missing}")
        for r in rows:
            q = by_id[r["id"]]
            trace = r.get("trace") or []
            synth = [e for e in trace if e.get("node") == "synthesizer"]
            r["citation_check"] = "label"
            if any((x.get("output") or {}).get("passages") for x in r.get("results") or []):
                _, labels = build_evidence(r["results"])  # evidence text saved (Run 11 onwards)
                r["citation_check"] = "paragraph"
            elif synth:
                labels = set((synth[-1].get("detail") or {}).get("labels", []))
            elif r.get("evidence_labels"):
                labels = set(r["evidence_labels"])
            else:
                labels = None
            in_scope = r.get("in_scope", q["in_scope"] if r.get("guard_ok") else not q["in_scope"])
            r.update(score_row(q, r["answer"], r.get("citations", []), trace, labels, in_scope,
                               r.get("results"), as_of))
            if not trace:
                r["tools"] = None  # baseline, or a run saved without traces
                if r.get("verifier_action"):  # early runs: rounds tell whether pass 1 was accepted
                    first = r.get("rounds", 0) == 0 and r["verifier_action"] == "accept"
                    r["first_pass_accept"] = first
                    r["verifier_path"] = (["accept"] if first else ["revise", r["verifier_action"]])
        out = {"summary": summarise(rows), "rows": rows,
               "meta": data.get("meta", {}) | {"rescored_at": datetime.now().astimezone()
                                               .isoformat(timespec="seconds")}}
        dest = Path(path).with_suffix(".rescored.json")
        dest.write_text(json.dumps(out, indent=2, default=str))
        s = out["summary"]
        print(f"{Path(path).stem:24} fully_correct={s['fully_correct_n']}/{s['n_in_scope']} "
              f"contradiction_rate={s['contradiction_rate']:.2f} facts={s['facts_coverage']:.2f} "
              f"first_pass={s['verifier_first_pass_accept']} invalid_cit={s['invalid_citation_rate']}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["agent", "baseline", "retrieval", "rescore"])
    ap.add_argument("files", nargs="*", help="rescore: result files")
    ap.add_argument("--tag", default="")
    ap.add_argument("--only", nargs="*", help="question ids")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--grounded", dest="grounded", action="store_true", default=None,
                   help="quote-backed claims on for every question")
    g.add_argument("--free-text", dest="grounded", action="store_false",
                   help="quote-backed claims off for every question")
    ap.add_argument("--concurrency", type=int, default=1,
                    help="agent mode: questions in flight at once (latency then includes queueing)")
    a = ap.parse_args()
    global GROUNDED, CONCURRENCY
    GROUNDED, CONCURRENCY = a.grounded, max(1, a.concurrency)
    if a.mode == "rescore":
        rescore(a.files)
        return
    started = datetime.now().astimezone()
    as_of, qs = load()
    if a.only:
        qs = [q for q in qs if q["id"] in a.only]
    OUT.mkdir(exist_ok=True)
    name = a.mode + (f"-{a.tag}" if a.tag else "")
    if a.mode == "retrieval":
        out = {"retrieval": run_retrieval(qs)}
    else:
        rows = asyncio.run(run_agent(as_of, qs) if a.mode == "agent" else run_baseline(as_of, qs))
        out = {"summary": summarise(rows), "rows": rows}
        print(json.dumps(out["summary"], indent=2))
    out["meta"] = provenance(started)
    (OUT / f"{name}.json").write_text(json.dumps(out, indent=2, default=str))
    print(f"saved {OUT / (name + '.json')}")


if __name__ == "__main__":
    main()

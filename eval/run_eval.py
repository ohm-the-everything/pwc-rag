"""Functional evaluation.

  uv run python eval/run_eval.py retrieval            # node level: retrieval ablation, no LLM
  uv run python eval/run_eval.py agent  --tag llm     # full workflow
  uv run python eval/run_eval.py baseline             # single-shot RAG, same LLM, for comparison

Results go to eval/results/<mode>[-<tag>].json; a Markdown summary is printed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path

import yaml

from aiact.graph import prompts
from aiact.graph.main_graph import (
    build_evidence,
    citation_valid,
    extract_citations,
    graph,
    mentions_amount,
    mentions_date,
)
from aiact.llm import get_llm, start_recording, stats_to_dicts
from aiact.retrieval.store import get_store

HERE = Path(__file__).parent
OUT = HERE / "results"


def load() -> tuple[str, list[dict]]:
    data = yaml.safe_load((HERE / "questions.yaml").read_text())
    return data["as_of"], data["questions"]


# --------------------------------------------------------------------------- matching


def ref_match(expected: str, citation: str) -> bool:
    """'AI Act Article 6' matches 'AI Act Article 6' but not 'AI Act Article 60';
    'Omnibus Art. 1(38)' matches 'Omnibus Art. 1(38) → Article 99'."""
    return citation == expected or citation.startswith((expected + "(", expected + " "))


def fact_ok(fact: str, answer: str) -> bool:
    if fact.startswith("date:"):
        return mentions_date(answer, fact[5:])
    if fact.startswith("eur:"):
        return mentions_amount(answer, float(fact[4:]))
    return fact.lower() in answer.lower()


def facts_score(groups: list[list[str]], answer: str) -> tuple[float, list[str]]:
    if not groups:
        return 1.0, []
    missed = [" | ".join(g) for g in groups if not any(fact_ok(f, answer) for f in g)]
    return 1 - len(missed) / len(groups), missed


def ref_recall(expected: list[str], citations: list[str]) -> float | None:
    if not expected:
        return None
    return sum(any(ref_match(e, c) for c in citations) for e in expected) / len(expected)


def tool_scores(expected: list[dict], results: list[dict]) -> dict:
    """Tool selection precision/recall, and whether the arguments were right."""
    called = [r for r in results if r.get("tool") in ("fine_calculator", "deadline_calculator")]
    exp_names = [t["tool"] for t in expected]
    got_names = [r["tool"] for r in called]
    tp = sum(min(exp_names.count(n), got_names.count(n)) for n in set(exp_names))
    args_ok = []
    for t in expected:
        cands = [r for r in called if r["tool"] == t["tool"]]
        ok = False
        for r in cands:
            out = r.get("output") or {}
            if t["tool"] == "deadline_calculator":
                ok |= out.get("obligation") == t["obligation"]
            else:
                rule_ok = abs(out.get("max_fine_eur", -1) - _expected_fine(t)) < 1
                ok |= rule_ok
        args_ok.append(ok)
    return {
        "precision": tp / len(got_names) if got_names else (1.0 if not exp_names else 0.0),
        "recall": tp / len(exp_names) if exp_names else 1.0,
        "args_exact": (sum(args_ok) / len(args_ok)) if args_ok else None,
    }


def _expected_fine(t: dict) -> float:
    from aiact.tools.fines import compute_fine
    return compute_fine(t["violation_type"], t["annual_turnover_eur"], t["company_size"]).max_fine_eur


# --------------------------------------------------------------------------- modes


async def run_agent(as_of: str, qs: list[dict]) -> list[dict]:
    rows = []
    for q in qs:
        t0 = time.perf_counter()
        try:
            st = await graph.ainvoke({"question": q["question"], "today": as_of})
            err = None
        except Exception as e:  # keep evaluating the rest
            st, err = {}, f"{type(e).__name__}: {e}"
        latency = time.perf_counter() - t0
        results = st.get("results", [])
        _, labels = build_evidence(results)
        evidence_cits = sorted(labels | {p["citation"] for r in results
                                         for p in (r.get("output") or {}).get("passages", [])})
        answer = st.get("answer", "")
        fscore, missed = facts_score(q["facts"], answer)
        llm_calls = [c for e in st.get("trace", []) for c in e.get("llm", [])]
        v = st.get("verdict", {})
        row = {
            "id": q["id"], "category": q["category"], "error": err,
            "guard_ok": st.get("in_scope") == q["in_scope"],
            "evidence_recall": ref_recall(q["expected_refs"], evidence_cits),
            "citation_recall": ref_recall(q["expected_refs"], st.get("citations", [])),
            "facts": fscore, "missed_facts": missed,
            "invalid_citations": v.get("invalid_citations", []),
            "verifier_action": v.get("action"), "rounds": st.get("round", 0),
            "tools": tool_scores(q["tools"], results) if q["in_scope"] else None,
            "plan": st.get("plan", []),
            "latency_s": latency, "llm_calls": len(llm_calls),
            "completion_tokens": sum(c["completion_tokens"] for c in llm_calls),
            "answer": answer, "citations": st.get("citations", []),
            "trace": st.get("trace", []),
        }
        rows.append(row)
        print(f"{q['id']} {q['category']:13} facts={fscore:.2f} ev_recall={row['evidence_recall']} "
              f"action={row['verifier_action']} {latency:5.1f}s calls={len(llm_calls)}"
              + (f" MISSED {missed}" if missed else "") + (f" ERROR {err}" if err else ""))
    return rows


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
        fscore, missed = facts_score(q["facts"], answer)
        rows.append({
            "id": q["id"], "category": q["category"],
            "guard_ok": q["in_scope"],  # no guard: answers everything
            "evidence_recall": ref_recall(q["expected_refs"], sorted(labels)),
            "citation_recall": ref_recall(q["expected_refs"], cits),
            "facts": fscore if q["in_scope"] else 0.0, "missed_facts": missed,
            "invalid_citations": [c for c in cits if not citation_valid(c, labels)],
            "latency_s": time.perf_counter() - t0, "llm_calls": len(calls),
            "completion_tokens": sum(c.completion_tokens for c in calls),
            "llm": stats_to_dicts(calls), "answer": answer, "citations": cits,
        })
        print(f"{q['id']} facts={rows[-1]['facts']:.2f} ev_recall={rows[-1]['evidence_recall']}")
    return rows


def run_retrieval(qs: list[dict], k: int = 5) -> dict:
    """Node-level ablation on the raw question: dense vs BM25 vs hybrid vs hybrid+rerank,
    same candidate budget (20) and same cut-off (k=5)."""
    store = get_store()
    modes: dict[str, list[tuple[float, float]]] = {}
    for q in qs:
        if not q["expected_refs"]:
            continue
        variants = {m: store.search(q["question"], k=20, mode=m) for m in ("dense", "sparse", "hybrid")}
        variants = {f"{m}@{k}": hits[:k] for m, hits in variants.items()} | {
            f"hybrid+rerank@{k}": store.rerank(q["question"], store.search(q["question"], k=20), k)}
        for name, hits in variants.items():
            cits = [p.citation for p in hits]
            linked = cits + [a.citation for a in store.amendments_for(
                sorted({p.ref for p in hits if p.source == "ai_act"}))]
            rec = ref_recall(q["expected_refs"], linked if "rerank" in name else cits)
            first = next((i + 1 for i, c in enumerate(cits)
                          if any(ref_match(e, c) for e in q["expected_refs"])), None)
            modes.setdefault(name, []).append((rec, 1 / first if first else 0.0))
    summary = {name: {"recall": statistics.mean(r for r, _ in v), "mrr": statistics.mean(m for _, m in v),
                      "n": len(v)} for name, v in modes.items()}
    for name, s in summary.items():
        print(f"{name:22} recall={s['recall']:.3f} MRR={s['mrr']:.3f} (n={s['n']})")
    return summary


# --------------------------------------------------------------------------- summary


def summarise(rows: list[dict]) -> dict:
    ins = [r for r in rows if r.get("tools") is not None or r["category"] != "out_of_scope"]
    mean = lambda xs: statistics.mean(xs) if xs else None  # noqa: E731
    vals = lambda key: [r[key] for r in ins if r.get(key) is not None]  # noqa: E731
    tools = [r["tools"] for r in ins if r.get("tools")]
    lat = sorted(r["latency_s"] for r in rows)
    return {
        "n": len(rows),
        "guard_accuracy": mean([float(r["guard_ok"]) for r in rows]),
        "facts_coverage": mean(vals("facts")),
        "fully_correct": mean([float(r["facts"] == 1.0) for r in ins]),
        "evidence_recall": mean(vals("evidence_recall")),
        "citation_recall": mean(vals("citation_recall")),
        "invalid_citation_rate": mean([float(bool(r["invalid_citations"])) for r in ins]),
        "tool_precision": mean([t["precision"] for t in tools]),
        "tool_recall": mean([t["recall"] for t in tools]),
        "tool_args_exact": mean([t["args_exact"] for t in tools if t["args_exact"] is not None]),
        "verifier_accept": mean([float(r.get("verifier_action") == "accept") for r in ins
                                 if r.get("verifier_action")]),
        "latency_p50_s": statistics.median(lat),
        "latency_max_s": lat[-1],
        "llm_calls_mean": mean([r["llm_calls"] for r in rows]),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["agent", "baseline", "retrieval"])
    ap.add_argument("--tag", default="")
    ap.add_argument("--only", nargs="*", help="question ids")
    a = ap.parse_args()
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
    (OUT / f"{name}.json").write_text(json.dumps(out, indent=2, default=str))
    print(f"saved {OUT / (name + '.json')}")


if __name__ == "__main__":
    main()

"""Streamlit UI: ask a question, watch the agent's steps live, inspect the plan, each
subtask (retrieved passages, tool outputs), the verifier's verdict and node timings."""

from __future__ import annotations

import json
import os

import httpx
import pandas as pd
import streamlit as st

API_URL = os.environ.get("API_URL", "http://localhost:8000")

EXAMPLES = [
    "We sell a CV-screening tool. Is it high-risk, from when must we comply, and what is "
    "our maximum fine at €2bn turnover?",
    "Which AI practices are prohibited, and what is the maximum fine for an SME with "
    "€40m turnover that breaches the ban?",
    "What did the Digital Omnibus change about AI literacy obligations?",
    "When must a GPAI model placed on the market in 2024 comply with the AI Act?",
    "What is the best pizza in Budapest?",
]

NODE_LABEL = {
    "guard": "🛡️ guard — is the question in scope?",
    "refuse": "🚫 refuse",
    "planner": "🧭 planner — split into subtasks",
    "run_subtask": "⚙️ run_subtask",
    "retrieve": "🔎 RAG · retrieve (hybrid dense + BM25)",
    "rerank": "📊 RAG · rerank (cross-encoder)",
    "link_amendments": "🔗 RAG · link Omnibus amendments",
    "grade": "✅ RAG · grade relevance",
    "rewrite": "✏️ RAG · rewrite query",
    "synthesizer": "📝 synthesizer — write cited answer",
    "verifier": "🔍 verifier — check grounding",
}

st.set_page_config(page_title="EU AI Act assistant", page_icon="⚖️", layout="wide")
st.title("⚖️ EU AI Act compliance assistant")
st.caption("Agentic RAG over Regulation (EU) 2024/1689 as amended by the Digital Omnibus "
           "on AI (Regulation (EU) 2026/1744). LangGraph · local LLM · not legal advice.")

with st.sidebar:
    st.subheader("Backend")
    try:
        resp = httpx.get(f"{API_URL}/health", timeout=5)
        h = resp.json()
        (st.success if resp.status_code == 200 and h.get("llm_status", "ok") == "ok" else st.warning)(
            f"API {h.get('status')} · {h.get('llm')} ({h.get('llm_status', '?')})\n\n"
            f"store: {h.get('store')}\n\ngrading: {h.get('grade_mode')}")
    except Exception as e:
        st.error(f"API not reachable at {API_URL}: {e}")
    st.subheader("Examples")
    for ex in EXAMPLES:
        if st.button(ex[:70] + ("…" if len(ex) > 70 else ""), key=ex):
            st.session_state.question = ex

question = st.text_area("Question", key="question", height=90,
                        placeholder="e.g. Is an AI system for credit scoring high-risk?")
go = st.button("Ask", type="primary", disabled=not question)


def _step_label(s: dict) -> str:
    if s.get("kind") == "fine":
        return (f"fine({s.get('violation_type')}, {s.get('company_size')}, "
                f"€{(s.get('annual_turnover_eur') or 0):,.0f})")
    if s.get("kind") == "deadline":
        return f"deadline({s.get('obligation')})"
    return f"search `{s.get('query', '')}`"


def describe(ev: dict) -> str:
    d = ev.get("detail") or {}
    node = ev["node"]
    if node == "guard":
        return f"in scope: **{d.get('in_scope')}**"
    if node == "planner":
        tag = " (replan)" if d.get("replan") else ""
        return f"{len(d.get('subtasks', []))} subtasks{tag}: " + "; ".join(
            _step_label(s) for s in d.get("subtasks", []))
    if node == "run_subtask":
        return f"#{d.get('id')} {d.get('kind')} → `{d.get('tool')}`" + (
            f" ❌ {d['error']}" if d.get("error") else "")
    if node == "retrieve":
        refs = f" · exact: {', '.join(d['explicit_refs'])}" if d.get("explicit_refs") else ""
        return f"`{d.get('query')}` → {d.get('hits')} hits{refs}"
    if node == "rerank":
        return ", ".join(f"{c} ({s})" for c, s in d.get("top", []))
    if node == "link_amendments":
        return ", ".join(d.get("amendments", [])) or "no amendments for these provisions"
    if node == "grade":
        return f"[{d.get('grading')}] relevant: " + (", ".join(d.get("relevant", [])) or "none")
    if node == "rewrite":
        return f"new query: `{d.get('new_query')}`"
    if node == "synthesizer":
        return ("repair pass · " if d.get("repair") else "") + f"{d.get('evidence_chars', 0)} chars of evidence"
    if node == "verifier":
        return f"**{d.get('action')}** · grounded={d.get('grounded')}" + (
            f" · issues: {'; '.join(d.get('unsupported_claims', []))}" if d.get("unsupported_claims") else "")
    return ""


if go and question:
    steps_box = st.status("Agent running…", expanded=True)
    final: dict | None = None
    branches: dict[str, int] = {}  # parallel RAG branches, numbered in order of appearance
    with httpx.stream("POST", f"{API_URL}/chat", json={"question": question},
                      timeout=httpx.Timeout(600.0)) as r:
        if r.status_code != 200:
            r.read()
            try:
                msg = r.json().get("detail", r.text)
            except ValueError:
                msg = r.text
            st.error(f"API error {r.status_code}: {msg}")
        for line in (r.iter_lines() if r.status_code == 200 else []):
            if not line:
                continue
            ev = json.loads(line)
            if ev.get("type") == "step":
                llm = ev.get("llm", [])
                tok = sum(c.get("completion_tokens", 0) for c in llm)
                meta = f"{ev['ms'] / 1000:.1f}s" + (f" · {len(llm)} LLM call, {tok} tok" if llm else "")
                indent = ""
                if ev["graph"] == "rag":
                    b = branches.setdefault(ev.get("branch") or "?", len(branches) + 1)
                    indent = f"  ↳ [search {b}] "
                steps_box.markdown(f"{indent}{NODE_LABEL.get(ev['node'], ev['node'])} "
                                   f"<small>({meta})</small><br>{indent}{describe(ev)}",
                                   unsafe_allow_html=True)
            elif ev.get("type") == "final":
                final = ev
            elif ev.get("type") == "error":
                st.error(ev["error"])
    if final:
        steps_box.update(label=f"Done in {final['latency_s']:.1f}s", state="complete",
                         expanded=False)

        st.subheader("Answer")
        st.markdown(final["answer"])
        v = final.get("verdict") or {}
        if v:
            (st.success if v.get("grounded") else st.warning)(
                f"Verifier: {v.get('action')} · cited: {', '.join(final.get('citations', []))}")

        if final.get("plan"):
            st.subheader("Plan")
            st.dataframe(pd.DataFrame([{k: v for k, v in p.items() if v is not None}
                                       for p in final["plan"]]), use_container_width=True)

        st.subheader("Subtask results (RAG + tools)")
        for res in sorted(final.get("results", []), key=lambda r: r["id"]):
            out = res.get("output") or {}
            with st.expander(f"#{res['id']} · {res['kind']} · {res.get('tool')} · {res['query'][:80]}"):
                if res.get("error"):
                    st.error(res["error"])
                elif res["kind"] == "search":
                    st.caption(f"final query: {out.get('query')} · retries: {out.get('retries')} · "
                               f"grading: {out.get('grading')}")
                    for p in out.get("passages", []):
                        score = p.get("rerank_score")
                        tags = " · 🔗 linked amendment" if p.get("linked") else ""
                        tags += " · ⚠️ weak" if p.get("weak") else ""
                        st.markdown(f"**{p['citation']}** {p.get('title', '')}  "
                                    f"<small>rerank={score if score is None else round(score, 2)}{tags}</small>",
                                    unsafe_allow_html=True)
                        st.text(p["text"][:1200])
                else:
                    st.json(out)

        trace = final.get("trace", [])
        if trace:
            st.subheader("Where the time went")
            df = pd.DataFrame([{"node": f"{e['graph']}:{e['node']}", "seconds": e["ms"] / 1000,
                                "llm_calls": len(e.get("llm", [])),
                                "prompt_tok": sum(c.get("prompt_tokens", 0) for c in e.get("llm", [])),
                                "completion_tok": sum(c.get("completion_tokens", 0) for c in e.get("llm", []))}
                               for e in trace])
            agg = df.groupby("node", sort=False).sum(numeric_only=True)
            st.bar_chart(agg["seconds"], horizontal=True)
            st.dataframe(agg, use_container_width=True)

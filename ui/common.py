"""Shared UI pieces: API access, the live step log, answer rendering and the system map."""

from __future__ import annotations

import html
import json
import os
from collections.abc import Callable

import httpx
import pandas as pd
import streamlit as st

API_URL = os.environ.get("API_URL", "http://localhost:8000")
# what the *browser* uses for links (inside Compose, API_URL is http://api:8000)
PUBLIC_API_URL = os.environ.get("PUBLIC_API_URL", "http://localhost:8000")

NODE_LABEL = {
    "guard": "🛡️ guard: is the question in scope?",
    "refuse": "🚫 refuse",
    "planner": "🧭 planner: split into subtasks",
    "run_subtask": "⚙️ run_subtask",
    "retrieve": "🔎 retrieve (hybrid dense + BM25)",
    "rerank": "📊 rerank (cross-encoder)",
    "link_amendments": "🔗 link Omnibus amendments",
    "grade": "✅ grade relevance",
    "rewrite": "✏️ rewrite query",
    "complete_evidence": "🧩 complete evidence (named provisions, lists, amendments)",
    "synthesizer": "📝 synthesizer: write cited answer",
    "verifier": "🔍 verifier: check grounding",
}

# The system as a picture: main graph, RAG subgraph, tools, and which prompt each node uses.
SYSTEM_DOT = """
digraph G {
  rankdir=LR; bgcolor="transparent"; fontname="Helvetica";
  node [shape=box style="rounded,filled" fontname="Helvetica" fontsize=11 color="#94a3b8" fillcolor="#f8fafc"];
  edge [color="#64748b" fontname="Helvetica" fontsize=9];
  q [label="Question" shape=oval fillcolor="#e0f2fe"];
  guard [label="guard\\n(GUARD prompt)" fillcolor="#fef3c7"];
  refuse [label="refuse\\n(REFUSAL text)"];
  planner [label="planner\\n(PLANNER / REPLAN)" fillcolor="#fef3c7"];
  subgraph cluster_exec { label="run_subtask × N (in parallel)"; style="rounded,dashed"; color="#94a3b8"; fontsize=10;
    search [label="search → RAG subgraph"];
    fine [label="fine_calculator\\n(Art. 99 / 101)" fillcolor="#dcfce7"];
    deadline [label="deadline_calculator\\n(Art. 113 / 111)" fillcolor="#dcfce7"];
  }
  subgraph cluster_rag { label="RAG subgraph"; style="rounded"; color="#94a3b8"; fontsize=10;
    retrieve [label="retrieve\\nhybrid + exact"]; rerank [label="rerank\\ncross-encoder"];
    link [label="link\\namendments"]; grade [label="grade\\n(GRADER if llm)"];
    rewrite [label="rewrite\\n(REWRITER)" fillcolor="#fef3c7"];
    retrieve -> rerank -> link -> grade; grade -> rewrite [label="too few"]; rewrite -> retrieve;
  }
  complete [label="complete_evidence\\n(code, no LLM)"];
  synth [label="synthesizer\\n(SYNTHESIZER)" fillcolor="#fef3c7"];
  verifier [label="verifier\\n(VERIFIER + code checks)" fillcolor="#fef3c7"];
  answer [label="Cited answer" shape=oval fillcolor="#e0f2fe"];
  q -> guard; guard -> refuse [label="out of scope"]; guard -> planner [label="in scope"];
  planner -> search; planner -> fine; planner -> deadline; search -> retrieve [style=dotted];
  search -> complete; fine -> complete; deadline -> complete; complete -> synth;
  synth -> verifier;
  verifier -> answer [label="accept / give up"]; verifier -> planner [label="replan"];
  verifier -> synth [label="repair"];
}
"""


def health() -> tuple[bool, dict | str]:
    try:
        r = httpx.get(f"{API_URL}/health", timeout=5)
        return r.status_code == 200, r.json()
    except Exception as e:
        return False, str(e)


def sidebar_health() -> None:
    ok, h = health()
    with st.sidebar:
        if isinstance(h, str):
            st.error(f"API not reachable at {API_URL}: {h}")
            return
        (st.success if ok and h.get("llm_status", "ok") == "ok" else st.warning)(
            f"API {h.get('status')} · {h.get('llm')} ({h.get('llm_status', '?')})  \n"
            f"store: {h.get('store')}  \ngrading: {h.get('grade_mode')}")


def step_label(s: dict) -> str:
    if s.get("kind") == "fine":
        if s.get("violation_type") is None or s.get("annual_turnover_eur") is None:
            return "fine (tier overview)"
        return (f"fine({s.get('violation_type')}, {s.get('company_size')}, "
                f"€{s['annual_turnover_eur']:,.0f})")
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
            step_label(s) for s in d.get("subtasks", []))
    if node == "run_subtask":
        return f"#{d.get('id')} {d.get('kind')} → `{d.get('tool')}`" + (
            f" ❌ {d['error']}" if d.get("error") else "")
    if node == "retrieve":
        refs = f" · exact: {', '.join(d['explicit_refs'])}" if d.get("explicit_refs") else ""
        return f"`{d.get('query')}` → {d.get('hits')} hits{refs}"
    if node == "rerank":
        return ", ".join(f"{c} ({s})" for c, s in d.get("top", []))
    if node == "link_amendments":
        linked = d.get("amendments", []) + d.get("base_provisions", [])
        return ", ".join(linked) or "no amendments for these provisions"
    if node == "grade":
        return f"[{d.get('grading')}] relevant: " + (", ".join(d.get("relevant", [])) or "none")
    if node == "rewrite":
        return f"new query: `{d.get('new_query')}`"
    if node == "complete_evidence":
        if d.get("error"):
            return f"❌ {d['error']}"
        added = list(d.get("required") or [])
        if enum := d.get("enumeration"):
            added.append(f"{enum.get('unit')}: {', '.join(enum.get('added', []))}")
        linked = d.get("linked") or []
        return (f"{d.get('added_results', 0)} result(s) added"
                + (f" · {'; '.join(added)}" if added else "")
                + (f" · linked: {', '.join(linked)}" if linked else ""))
    if node == "synthesizer":
        claims = (f" · {d['quotes_found']}/{d['claims']} quotes found" if d.get("mode") == "claims"
                  else " · free text" + (" (claims output failed)" if d.get("claims_fallback") else ""))
        return (("repair pass · " if d.get("repair") else "")
                + f"{d.get('evidence_chars', 0)} chars of evidence" + claims)
    if node == "verifier":
        issues = d.get("unsupported_claims") or []
        missing = d.get("missing_evidence")
        removed = d.get("removed_figures") or []
        return (f"**{d.get('action')}** · grounded={d.get('grounded')}"
                + (f" · issues: {'; '.join(issues)}" if issues else "")
                + (f" · removed unsourced figures: {', '.join(removed)}" if removed else "")
                + (f" · missing: {missing}" if missing else ""))
    return ""


def answer_mode(key: str) -> bool | None:
    modes = {"Server default": None, "Grounded facts": True, "Free text": False}
    selected = st.selectbox("Answer mode", list(modes), key=key,
                            help="Server default follows the current configuration. Grounded facts "
                                 "requires source quotes; free text checks figures and citations.")
    return modes[selected]


def stream_chat(question: str, today: str | None = None,
                on_step: Callable[[dict, str], None] | None = None,
                grounded: bool | None = None) -> tuple[dict | None, str | None]:
    """POST /chat and follow the NDJSON stream. Calls on_step(event, prefix) per step.
    Returns (final event, error message)."""
    branches: dict[str, int] = {}
    body = {"question": question, **({"today": today} if today else {}),
            **({"grounded": grounded} if grounded is not None else {})}
    try:
        with httpx.stream("POST", f"{API_URL}/chat", json=body,
                          timeout=httpx.Timeout(600.0)) as r:
            if r.status_code != 200:
                r.read()
                try:
                    detail = r.json().get("detail", r.text)
                except ValueError:
                    detail = r.text
                return None, f"API error {r.status_code}: {detail}"
            for line in r.iter_lines():
                if not line:
                    continue
                ev = json.loads(line)
                if ev.get("type") == "step":
                    prefix = ""
                    if ev["graph"] == "rag":
                        b = branches.setdefault(ev.get("branch") or "?", len(branches) + 1)
                        prefix = f"  ↳ [search {b}] "
                    if on_step:
                        on_step(ev, prefix)
                elif ev.get("type") == "final":
                    return ev, None
                elif ev.get("type") == "error":
                    return None, ev["error"]
    except httpx.HTTPError as e:
        return None, f"{type(e).__name__}: {e}"
    return None, "the stream ended without an answer"


def live_steps(container) -> Callable[[dict, str], None]:
    def show(ev: dict, prefix: str) -> None:
        llm = ev.get("llm", [])
        tok = sum(c.get("completion_tokens", 0) for c in llm)
        meta = f"{ev['ms'] / 1000:.1f}s" + (f" · {len(llm)} LLM call, {tok} tok" if llm else "")
        container.markdown(f"{prefix}{NODE_LABEL.get(ev['node'], ev['node'])} "
                           f"<small>({meta})</small><br>{prefix}{html.escape(describe(ev), quote=False)}",
                           unsafe_allow_html=True)
    return show


def render_answer(final: dict) -> None:
    st.markdown(final["answer"])
    v = final.get("verdict") or {}
    if v:
        (st.success if v.get("action") == "accept" else st.warning)(
            f"Verifier: **{v.get('action')}** · cited: {', '.join(final.get('citations', [])) or 'nothing'}")


def render_details(final: dict) -> None:
    if final.get("claims"):
        st.subheader("Claims and the quotes they rest on")
        st.caption("Each statement names its source and copies a quote from it; code checks "
                   "that the quote is in that source word for word.")
        st.dataframe(pd.DataFrame([{"claim": c["text"], "source": c["source"],
                                    "quote": c["quote"],
                                    "quote found": "✅" if c.get("quote_found") else "❌"}
                                   for c in final["claims"]]), width="stretch", hide_index=True)
    removed = (final.get("verdict") or {}).get("removed_claims") or []
    if removed:
        st.warning("Statements removed by the grounding checks:\n\n"
                   + "\n".join(f"- {html.escape(t)}" for t in removed))
    if final.get("plan"):
        st.subheader("Plan")
        st.dataframe(pd.DataFrame([{k: v for k, v in p.items() if v is not None}
                                   for p in final["plan"]]), width="stretch")
    if final.get("results"):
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
                    tags = " · 🔗 linked" if p.get("linked") else ""
                    tags += " · ⚠️ weak" if p.get("weak") else ""
                    st.markdown(f"**{html.escape(p['citation'])}** {html.escape(p.get('title', ''))}  "
                                f"<small>rerank={score if score is None else round(score, 2)}{tags}</small>",
                                unsafe_allow_html=True)
                    st.text(p["text"][:1600])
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
        st.dataframe(agg, width="stretch")

"""Test bench: run example scenarios against the live API, check the answers
automatically, record a tester's verdict, and run a whole set as a batch."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
import yaml
from common import live_steps, render_answer, render_details, stream_chat

from aiact.evidence import answer_body, build_evidence
from aiact.scoring import score_row

ROOT = Path(__file__).resolve().parents[2]
SOURCES = {
    "Exploratory scenarios": (ROOT / "ui" / "scenarios.yaml", "scenarios"),
    "Development set (the eval questions)": (ROOT / "eval" / "questions.yaml", "questions"),
}
FEEDBACK = Path(os.environ.get("FEEDBACK_PATH", ROOT / "data" / "feedback" / "feedback.jsonl"))


@st.cache_data
def load(path: str, key: str) -> tuple[str, list[dict]]:
    data = yaml.safe_load(Path(path).read_text())
    return data["as_of"], data[key]


def check(sc: dict, final: dict) -> dict:
    """Automatic checks. `pass` needs every gating check; the rest is information."""
    _, labels = build_evidence(final.get("results", []))
    trace = final.get("trace", [])
    m = score_row(sc, final["answer"], final.get("citations", []), trace,
                  labels, final.get("in_scope"), final.get("results", []), final.get("today", ""))
    ungrounded = m["ungrounded_figures"] or []
    llm = [c for e in trace for c in e.get("llm", [])]
    t = m["tools"]
    in_scope = sc["in_scope"]
    substantive = len(answer_body(final["answer"]).split()) >= 15
    refs_ok = m["citation_recall"] is None or m["citation_recall"] > 0
    tools_ok = not sc["tools"] or (t is not None and t["tp"] == t["n_expected"]
                                   and t["args_ok"] == t["args_n"])
    gates = [m["guard_ok"]] + ([substantive, m["fully_correct"], not m["invalid_citations"],
                                not ungrounded, not m["tier_misattributions"],
                                refs_ok, tools_ok] if in_scope else [])
    extra = t["n_called"] - t["tp"] if t else 0
    return {
        "pass": all(gates),
        "scope decision": "✅" if m["guard_ok"] else f"❌ got in_scope={final.get('in_scope')}",
        "substantive answer": "–" if not in_scope else ("✅" if substantive else "❌ empty or too short"),
        "required facts": "–" if not sc["facts"] else (
            "✅ all" if m["facts"] == 1 else "❌ missing: " + "; ".join(m["missed_facts"])),
        "contradictions (rubric)": "✅ none found" if not m["contradictions"] else "❌ " + "; ".join(m["contradictions"]),
        "tools": "–" if not sc["tools"] and not (t and t["n_called"]) else (
            f"{'✅' if tools_ok else '❌'} {t['tp'] if t else 0}/{len(sc['tools'])} expected calls, "
            f"{t['args_ok'] if t else 0}/{len(sc['tools'])} with exact arguments"
            + (f" · ℹ️ {extra} extra call(s)" if extra > 0 else "")),
        "expected provisions cited": "–" if m["citation_recall"] is None else (
            f"{'✅' if refs_ok else '❌'} {m['citation_recall']:.0%} of {', '.join(sc['expected_refs'])}"),
        "invalid citations": "✅ none" if not m["invalid_citations"] else "❌ " + ", ".join(m["invalid_citations"]),
        "figures without a source": "–" if not in_scope else (
            "✅ none" if not ungrounded else "❌ " + ", ".join(ungrounded)),
        "fine tier tied to the wrong provision": "–" if not in_scope else (
            "✅ none" if not m["tier_misattributions"] else "❌ " + "; ".join(m["tier_misattributions"])),
        "verifier (info)": " → ".join(m["verifier_path"]) or "–",
        "latency (info)": f"{final['latency_s']:.1f} s",
        "LLM calls / output tokens (info)": f"{len(llm)} / {sum(c.get('completion_tokens', 0) for c in llm)}",
    }


def run_record(sc: dict, question: str, final: dict | None, error: str | None) -> dict:
    edited = question != sc["question"]
    return {"final": final, "error": error, "question": question, "edited": edited,
            "checks": check(sc, final) if final else {"pass": False, "error": f"❌ {error}"},
            "config_revision": (final or {}).get("config_revision"),
            "config_changes": (final or {}).get("config_changes", [])}


def save_feedback(record: dict) -> None:
    FEEDBACK.parent.mkdir(parents=True, exist_ok=True)
    with FEEDBACK.open("a") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


st.title("🧪 Test bench")
st.markdown(
    "Pick a scenario, run it, and compare the answer with **what to look for**. "
    "Automatic checks cover facts, tool calls and citations; your verdict covers what "
    "they cannot (reasoning, tone, completeness). Changes made on the **Configuration** "
    "page apply here too, so you can test a prompt change against the same scenarios.")

src = st.radio("Scenario set", list(SOURCES), horizontal=True)
grounded = st.toggle("Grounded facts (quote-backed claims)", value=False,
                     help="Off runs the free-text writer, to compare the two modes.")
as_of, scenarios = load(*map(str, SOURCES[src]))
st.caption(f"{len(scenarios)} scenarios in this set.")
results: dict = st.session_state.setdefault("bench", {})

cats = sorted({s["category"] for s in scenarios})
pick_cats = st.multiselect("Categories", cats, default=cats)
shown = [s for s in scenarios if s["category"] in pick_cats]

overview = pd.DataFrame([{
    "id": s["id"], "category": s["category"],
    "scenario": s.get("title") or s["question"][:70],
    "last result": (("✅ pass" if results[s["id"]]["checks"]["pass"] else "❌ fail")
                    + (" (edited question)" if results[s["id"]]["edited"] else ""))
    if s["id"] in results else "",
    "tester": (results.get(s["id"]) or {}).get("verdict", ""),
} for s in shown])
st.dataframe(overview, hide_index=True, width="stretch")
st.caption(f"Dates are evaluated as of {as_of} (the `today` of the set), so results are "
           "reproducible.")

tab_one, tab_batch = st.tabs(["Run one scenario", "Run a batch"])

with tab_one:
    if not shown:
        st.info("No scenario in the selected categories.")
        st.stop()
    sid = st.selectbox("Scenario", [s["id"] for s in shown],
                       format_func=lambda i: next(f"{s['id']} · {s.get('title') or s['question'][:80]}"
                                                  for s in shown if s["id"] == i))
    sc = next(s for s in shown if s["id"] == sid)
    question = st.text_area("Question (you can edit it to try a variation)", sc["question"],
                            key=f"q_{sid}")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**What to look for**")
        st.info(sc.get("look_for") or "Compare with the expected facts and provisions.")
    with c2:
        st.markdown("**Expected (automatic checks)**")
        fact_rule = (f"at least {sc['min_fact_groups']} distinct groups" if "min_fact_groups" in sc
                     else "any of each group")
        st.markdown(
            f"* in scope: `{sc['in_scope']}`\n"
            + (f"* facts ({fact_rule}): {' · '.join('/'.join(g) for g in sc['facts'])}\n" if sc["facts"] else "")
            + (f"* provisions: {', '.join(sc['expected_refs'])}\n" if sc["expected_refs"] else "")
            + "".join(f"* tool: `{t['tool']}` "
                      + ", ".join(f"{k}={v}" for k, v in t.items() if k != "tool") + "\n"
                      for t in sc["tools"])
            + (f"* must not say: {' | '.join(sc['forbidden'])}\n" if sc.get("forbidden") else ""))
    if st.button("▶ Run scenario", type="primary"):
        box = st.status("Agent running…", expanded=True)
        final, error = stream_chat(question, today=as_of, on_step=live_steps(box),
                                   grounded=grounded)
        if error:
            box.update(label="Failed", state="error")
        else:
            box.update(label=f"Done in {final['latency_s']:.1f}s", state="complete", expanded=False)
        results[sid] = run_record(sc, question, final, error)

    r = results.get(sid)
    if r and r["final"] is None:
        st.error(f"The run failed: {r['error']}")
    elif r:
        ok = r["checks"]["pass"]
        (st.success if ok else st.error)(
            "Automatic checks passed" if ok else "Automatic checks found a problem")
        if r["edited"]:
            st.warning("The question was edited: the expected facts, tools and provisions "
                       "belong to the original scenario and may not apply.")
        st.table(pd.DataFrame({"check": list(r["checks"])[1:],
                               "result": list(r["checks"].values())[1:]}).set_index("check"))
        if r["config_changes"]:
            st.warning(f"Run with configuration revision {r['config_revision']}, which changes: "
                       + ", ".join(r["config_changes"]))
        st.subheader("Answer")
        render_answer(r["final"])
        with st.form(f"fb_{sid}"):
            st.markdown("**Your verdict**")
            verdict = st.radio("The answer is…", ["correct", "partly correct", "wrong"],
                               horizontal=True, index=None)
            comment = st.text_area("What was good or wrong? (optional)")
            if st.form_submit_button("Save feedback") and verdict:
                r["verdict"] = verdict
                save_feedback({
                    "at": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "scenario": sid, "set": src, "question": r["question"],
                    "edited_question": r["edited"], "verdict": verdict, "comment": comment,
                    "auto_pass": ok, "checks": r["checks"],
                    "config_revision": r["config_revision"], "config_changes": r["config_changes"],
                    "answer": r["final"]["answer"], "citations": r["final"].get("citations"),
                })
                st.success(f"Saved to {FEEDBACK}")
        with st.expander("How the agent got there (plan, evidence, timings)"):
            render_details(r["final"])

with tab_batch:
    st.markdown(f"Runs the **{len(shown)} scenarios** shown above one after another "
                "(about 15–40 s each on the reference Mac mini).")
    if st.button(f"▶ Run {len(shown)} scenarios"):
        batch: dict = {}  # a fresh result set: nothing from earlier runs is counted
        bar = st.progress(0.0)
        t0 = time.perf_counter()
        for i, sc in enumerate(shown):
            bar.progress(i / len(shown), text=f"{sc['id']}: {sc['question'][:60]}")
            final, error = stream_chat(sc["question"], today=as_of, grounded=grounded)
            batch[sc["id"]] = results[sc["id"]] = run_record(sc, sc["question"], final, error)
        bar.progress(1.0, text=f"Done in {time.perf_counter() - t0:.0f} s")
        st.session_state.last_batch = {"set": src, "at": datetime.now().isoformat(timespec="seconds"),
                                       "rows": batch}
    lb = st.session_state.get("last_batch")
    if lb and lb["set"] == src:
        rows = [{"id": i, "pass": r["checks"]["pass"],
                 **{k: v for k, v in r["checks"].items() if k != "pass"},
                 "config_revision": r["config_revision"],
                 "answer": (r["final"] or {}).get("answer", ""), "error": r["error"]}
                for i, r in lb["rows"].items()]
        df = pd.DataFrame(rows)
        failed = int(df["error"].notna().sum())
        st.metric(f"Passed automatic checks (batch of {lb['at']})",
                  f"{int(df['pass'].sum())} / {len(df)}",
                  help="Failed runs count as not passed." + (f" {failed} run(s) failed." if failed else ""))
        st.dataframe(df.drop(columns="answer"), hide_index=True, width="stretch")
        st.download_button("Download results (JSON)",
                           json.dumps(rows, ensure_ascii=False, indent=1, default=str),
                           file_name=f"bench-{datetime.now():%Y%m%d-%H%M}.json")

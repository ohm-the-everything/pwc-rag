"""Ask a question; the agent's steps stream in live."""

import streamlit as st
from common import live_steps, render_answer, render_details, stream_chat

EXAMPLES = [
    "We sell a CV-screening tool. Is it high-risk, from when must we comply, and what is "
    "our maximum fine at €2bn turnover?",
    "Which AI practices are prohibited, and what is the maximum fine for an SME with "
    "€40m turnover that breaches the ban?",
    "What did the Digital Omnibus change about AI literacy obligations?",
    "When must a GPAI model placed on the market in 2024 comply with the AI Act?",
    "What is the best pizza in Budapest?",
]

st.title("⚖️ EU AI Act compliance assistant")
st.caption("Agentic RAG over Regulation (EU) 2024/1689 as amended by the Digital Omnibus "
           "on AI (Regulation (EU) 2026/1744). LangGraph · local LLM · not legal advice.")

with st.sidebar:
    st.subheader("Examples")
    for ex in EXAMPLES:
        if st.button(ex[:70] + ("…" if len(ex) > 70 else ""), key=ex):
            st.session_state.question = ex
    st.caption("More examples with expected answers: **Test bench**.")
    st.subheader("Answer mode")
    grounded = st.toggle(
        "Grounded facts", value=False,
        help="On: every statement comes with a verbatim quote from the law, and code checks "
             "the quote is really there; statements that fail are removed. Safer, about 5 s "
             "slower, and in our repeated runs less complete (it can drop a rule's conditions). "
             "Off (default): free-text answer; figures and citations are still checked.")

question = st.text_area("Question", key="question", height=90,
                        placeholder="e.g. Is an AI system for credit scoring high-risk?")
if st.button("Ask", type="primary", disabled=not question):
    box = st.status("Agent running…", expanded=True)
    final, error = stream_chat(question, on_step=live_steps(box), grounded=grounded)
    if error:
        box.update(label="Failed", state="error")
        st.error(error)
    if final:
        box.update(label=f"Done in {final['latency_s']:.1f}s", state="complete", expanded=False)
        st.subheader("Answer")
        render_answer(final)
        render_details(final)

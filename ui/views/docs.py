"""Links to the HTML documentation, which the API serves at /guide."""

import streamlit as st
from common import PUBLIC_API_URL

GUIDE = f"{PUBLIC_API_URL}/guide/"
st.title("📘 Documentation")
st.markdown("The full documentation is a small website served by the API. "
            "It opens in a new tab.")
cols = st.columns(3)
links = [
    ("🧭 Start here", "index.html", "What the system does and how to think about it: the mental model in one page."),
    ("📗 User guide", "user-guide.html", "Install, run, ask, test, configure, troubleshoot."),
    ("📐 Technical specification", "technical-spec.html", "Graph, state, nodes, RAG, tools, API, data."),
    ("🧰 Technologies & trade-offs", "technologies.html", "What was used, why, and what it cost."),
    ("📈 Eval journal", "eval-journal.html", "How the evaluation improved the system, run by run, with times."),
    ("⏱️ Load test", "loadtest.html", "Throughput, latency, bottleneck, optimisations."),
]
for i, (title, page, desc) in enumerate(links):
    with cols[i % 3].container(border=True):
        st.markdown(f"#### [{title}]({GUIDE}{page})")
        st.caption(desc)
st.caption(f"Docs URL: {GUIDE} · the same files are in `docs/site/` in the repository.")

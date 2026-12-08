"""Streamlit UI entry point: a multipage app.

  Ask            ask a question and watch the agent work, step by step
  Test bench     run example scenarios with automatic checks, give feedback, batch runs
  Configuration  the system map, tunable settings and the prompts (view, edit, reset)
  Docs           the HTML documentation (served by the API at /guide)
"""

import streamlit as st
from common import sidebar_health

st.set_page_config(page_title="EU AI Act assistant", page_icon="⚖️", layout="wide")

pages = [
    st.Page("views/ask.py", title="Ask", icon="💬", default=True),
    st.Page("views/test_bench.py", title="Test bench", icon="🧪"),
    st.Page("views/configuration.py", title="Configuration", icon="🛠️"),
    st.Page("views/docs.py", title="Docs", icon="📘"),
]
nav = st.navigation(pages)
sidebar_health()
nav.run()

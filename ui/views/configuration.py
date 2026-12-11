"""Configuration: the system map, the tunable settings and every prompt, live from the
API (GET/PUT /config). Changes apply to all following requests until reset or restart."""

from __future__ import annotations

import difflib
import os

import httpx
import streamlit as st
from common import API_URL, SYSTEM_DOT


def get_config() -> dict | None:
    try:
        r = httpx.get(f"{API_URL}/config", timeout=5)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        st.error(f"Cannot read the configuration from {API_URL}/config: {e}")
        return None


def _auth_headers() -> dict[str, str]:
    """The API's write token (RUNTIME_CONFIG_TOKEN), when one is set for both services."""
    token = os.environ.get("RUNTIME_CONFIG_TOKEN", "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def _json(r: httpx.Response) -> dict:
    try:
        body = r.json()
    except ValueError:  # a proxy or crash page, not the API's JSON
        return {}
    return body if isinstance(body, dict) else {}


def put_config(body: dict, path: str = "/config", method: str = "PUT") -> bool:
    try:
        r = httpx.request(method, f"{API_URL}{path}", json=body, timeout=10,
                          headers=_auth_headers())
    except Exception as e:
        st.error(str(e))
        return False
    if r.status_code != 200:
        st.error(f"HTTP {r.status_code}: {_json(r).get('detail') or r.text[:300]}")
        return False
    changed = _json(r).get("changed")
    st.toast("Saved: " + ", ".join(changed) if changed else "Reset to defaults"
             if path.endswith("reset") else "Nothing changed")
    return True


st.title("🛠️ Configuration")
cfg = get_config()
if cfg is None:
    st.stop()

changed_settings = [k for k, v in cfg["settings"].items() if v["value"] != v["default"]]
changed_prompts = [k for k, v in cfg["prompts"].items() if v["text"] != v["default"]]
if changed_settings or changed_prompts:
    st.warning("Running with changes: " + ", ".join(changed_settings + changed_prompts)
               + ". They apply to every user of this API until reset or restart.")
else:
    st.success("Running with the default configuration (the one evaluated in the docs).")
if not cfg["editable"]:
    st.info("Read-only: the API was started with ALLOW_RUNTIME_CONFIG=false.")

tab_map, tab_settings, tab_prompts = st.tabs(["🗺️ System map", "⚙️ Settings", "📝 Prompts"])

with tab_map:
    st.markdown(
        "**How a question flows.** Yellow nodes call the LLM, with the prompt shown in "
        "brackets. Green tools are plain code (exact legal arithmetic). Dashed: subtasks "
        "run in parallel. The verifier can send the work back **once** (replan or repair).")
    st.graphviz_chart(SYSTEM_DOT, width="stretch")
    f = cfg["fixed"]
    st.markdown(
        f"**Fixed at start-up** (environment variables, need a restart): model `{f['llm']}` · "
        f"index `{f['collection']}` · dense `{f['dense_model']}` · sparse `{f['sparse_model']}` · "
        f"reranker `{f['rerank_model']}` · today `{f['today'] or 'system date'}`")

with tab_settings:
    st.markdown("Agent behaviour that can be changed while the API runs. "
                "Defaults are the evaluated configuration.")
    new: dict = {}
    with st.form("settings"):
        for key, meta in cfg["settings"].items():
            label = f"{key}" + (" ✱" if meta["value"] != meta["default"] else "")
            help_ = f"{meta['help']} Default: {meta['default']}."
            if meta["type"] == "bool":
                new[key] = st.checkbox(label, meta["value"], help=help_)
            elif meta["type"] == "str":
                opts = list(meta["allowed"])
                new[key] = st.selectbox(label, opts, opts.index(meta["value"]), help=help_)
            elif meta["type"] == "int":
                lo, hi = meta["allowed"]
                new[key] = st.slider(label, int(lo), int(hi), int(meta["value"]), help=help_)
            else:
                lo, hi = meta["allowed"]
                new[key] = st.slider(label, float(lo), float(hi), float(meta["value"]), 0.1,
                                     help=help_)
        st.caption("✱ differs from the default")
        if st.form_submit_button("Apply settings", type="primary", disabled=not cfg["editable"]):
            diff = {k: v for k, v in new.items() if v != cfg["settings"][k]["value"]}
            if put_config({"settings": diff}):
                st.rerun()

with tab_prompts:
    st.markdown(
        "Every instruction the LLM receives. Placeholders in `{braces}` are filled in at "
        "run time and must be kept. Write a literal brace as `{{` or `}}`. Tip: after a "
        "change, re-run scenarios on the **Test bench** and compare with the defaults.")
    name = st.selectbox("Prompt", list(cfg["prompts"]),
                        format_func=lambda n: f"{n}{' ✱' if n in changed_prompts else ''} · "
                                              f"{cfg['prompts'][n]['node']}")
    p = cfg["prompts"][name]
    st.caption(f"**Used by:** {p['node']} · **Purpose:** {p['purpose']}"
               + (f" · **Placeholders:** {', '.join('{' + x + '}' for x in p['placeholders'])}"
                  if p["placeholders"] else ""))
    text = st.text_area("Prompt text", p["text"], height=360, key=f"prompt_{name}",
                        disabled=not cfg["editable"])
    words = len(text.split())
    st.caption(f"{len(text):,} characters · about {int(words * 1.35):,} tokens. "
               "Every prompt token is prefill time on each call (about 1 ms per token here).")
    if text != p["default"]:
        with st.expander("Difference from the default", expanded=text != p["text"]):
            st.code("".join(difflib.unified_diff(p["default"].splitlines(True), text.splitlines(True),
                                                 "default", "edited")) or "(no change)", language="diff")
    c1, c2, c3 = st.columns(3)
    if (c1.button("Save prompt", type="primary", disabled=not cfg["editable"] or text == p["text"])
            and put_config({"prompts": {name: text}})):
        st.rerun()
    if c2.button("Restore this prompt's default", disabled=not cfg["editable"] or p["text"] == p["default"]):
        st.session_state.pop(f"prompt_{name}", None)
        if put_config({"prompts": {name: p["default"]}}):
            st.rerun()
    if c3.button("Reset everything to defaults", disabled=not cfg["editable"]):
        for k in list(st.session_state):
            if k.startswith("prompt_"):
                del st.session_state[k]
        if put_config({}, "/config/reset", "POST"):
            st.rerun()

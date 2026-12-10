"""Runtime configuration for user testing: view and change prompts and agent settings
without restarting the API.

Every accepted change creates a new, immutable **revision** (a settings object and a
prompt table). New requests use the live revision; a request binds the revision it
started with (`bind_live`), so its guard, planner, parallel searches, synthesizer and
verifier all see the same configuration even if someone changes it meanwhile. The
answer reports the revision it used.

Changes are process-wide and in memory: a restart restores the defaults. Enabled by
opt-in for local testing via ALLOW_RUNTIME_CONFIG=true; the default is read-only.
RUNTIME_CONFIG_TOKEN optionally requires a bearer token on write endpoints.
"""

from __future__ import annotations

import string
import threading
from dataclasses import dataclass
from typing import Any

from aiact import config
from aiact.config import Settings, base_settings, get_settings
from aiact.graph import prompts
from aiact.llm import get_llm

# name -> (what it does, which node uses it, placeholders it must keep)
PROMPTS: dict[str, tuple[str, str, set[str]]] = {
    "GUARD": ("Decides whether a question is about EU AI regulation at all.", "guard", set()),
    "PLANNER": ("Splits the question into 1-4 subtasks: searches, fine or deadline calculations.",
                "planner", {"obligations", "today"}),
    "REPLAN": ("Added to the planner's input when the verifier says evidence is missing.",
               "planner (replan)", {"feedback", "done"}),
    "GRADER": ("Judges which retrieved passages are relevant (only with grade_mode=llm).",
               "RAG grade", set()),
    "REWRITER": ("Rewrites a search query when retrieval found too little.", "RAG rewrite", set()),
    "SYNTHESIZER": ("Writes the cited answer from the evidence and tool outputs.",
                    "synthesizer", {"today"}),
    "SYNTHESIZER_CLAIMS": ("Writes the answer as claims, each with its source and a verbatim "
                           "quote (quote_claims on).", "synthesizer", {"today"}),
    "VERIFIER": ("Checks every claim of the answer against the evidence.", "verifier", set()),
    "REFUSAL": ("Fixed reply to out-of-scope questions (not sent to the model).", "refuse", set()),
}
# setting -> (type, allowed values or (min, max), help)
SETTINGS: dict[str, tuple[type, Any, str]] = {
    "grade_mode": (str, ("reranker", "llm", "off"),
                   "How the RAG subgraph decides relevance: cross-encoder threshold, an LLM call, or keep all."),
    "rerank_floor": (float, (-10.0, 10.0), "Minimum cross-encoder score to keep a passage (reranker mode)."),
    "use_reranker": (bool, None, "Rerank the 20 candidates with the cross-encoder."),
    "retrieve_k": (int, (5, 50), "Candidates fetched by hybrid search."),
    "rerank_k": (int, (1, 10), "Passages kept after reranking."),
    "min_relevant": (int, (0, 5), "Fewer relevant passages than this triggers a query rewrite."),
    "max_rag_retries": (int, (0, 3), "Query rewrites per search."),
    "quote_claims": (bool, None, "Writer returns each claim with a verbatim quote from its "
                     "source; code checks the quote is there (off: free-text answer)."),
    "max_revisions": (int, (0, 3), "Corrective loops after the verifier (replan or repair)."),
    "max_subtasks": (int, (1, 4), "Upper bound on planned subtasks."),
    "llm_temperature": (float, (0.0, 1.5), "Sampling temperature (0 = reproducible)."),
    "max_tokens_text": (int, (100, 2000), "Output cap for the answer."),
    "max_tokens_structured": (int, (128, 4096), "Output cap for JSON decisions."),
}

_DEFAULT_SETTINGS = {k: getattr(base_settings(), k) for k in SETTINGS}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Revision:
    id: int
    settings: Settings
    prompts: dict[str, str]
    changes: tuple[str, ...] = ()  # names that differ from the defaults


_lock = threading.Lock()
_rev = Revision(0, base_settings(), dict(prompts.DEFAULTS))


def bind_live() -> Revision:
    """Bind the live revision to the current context (a request); returns it."""
    rev = _rev
    config._request.set(rev.settings)
    prompts._request.set(rev.prompts)
    return rev


def placeholders(text: str) -> set[str]:
    """Field names in a format string; raises ConfigError on anything but plain {name}
    fields (malformed braces, positional fields, conversions, format specs)."""
    try:
        parsed = list(string.Formatter().parse(text))
    except ValueError as e:
        raise ConfigError(f"malformed braces: {e}; write literal braces as {{{{ }}}}") from e
    names = set()
    for _, name, spec, conv in parsed:
        if name is None:
            continue
        if not name.isidentifier() or spec or conv:
            raise ConfigError(f"unsupported placeholder {{{name}{'!' + conv if conv else ''}"
                              f"{':' + spec if spec else ''}}}: use plain {{name}}")
        names.add(name)
    return names


def snapshot() -> dict:
    rev, s = _rev, get_settings()
    return {
        "revision": rev.id,
        "changes": list(rev.changes),
        "settings": {k: {"value": getattr(rev.settings, k), "default": _DEFAULT_SETTINGS[k],
                         "type": t.__name__, "allowed": allowed, "help": help_}
                     for k, (t, allowed, help_) in SETTINGS.items()},
        "prompts": {name: {"text": rev.prompts[name], "default": prompts.DEFAULTS[name],
                           "purpose": purpose, "node": node, "placeholders": sorted(ph)}
                    for name, (purpose, node, ph) in PROMPTS.items()},
        "fixed": {"llm": get_llm().name, "ollama_base_url": s.ollama_base_url,
                  "collection": s.collection, "dense_model": s.dense_model,
                  "sparse_model": s.sparse_model, "rerank_model": s.rerank_model,
                  "today": s.today},
    }


def _coerce(key: str, value: Any) -> Any:
    t, allowed, _ = SETTINGS[key]
    if t is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in ("true", "false"):
            return value.lower() == "true"
        raise ConfigError(f"{key}: expected true or false")
    if t is str:
        if not isinstance(value, str) or value not in allowed:
            raise ConfigError(f"{key}: must be one of {', '.join(allowed)}")
        return value
    if isinstance(value, bool):
        raise ConfigError(f"{key}: expected a number")
    if t is int:
        if isinstance(value, str) and value.strip().removeprefix("-").isdecimal():
            try:
                value = int(value)
            except ValueError as e:
                raise ConfigError(f"{key}: expected a whole number") from e
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if not isinstance(value, int):
            raise ConfigError(f"{key}: expected a whole number")
        v = value
    else:
        try:
            v = float(value)
        except (TypeError, ValueError, OverflowError) as e:
            raise ConfigError(f"{key}: expected a number") from e
        if v != v:  # NaN
            raise ConfigError(f"{key}: expected a number")
    if not allowed[0] <= v <= allowed[1]:
        raise ConfigError(f"{key}: must be between {allowed[0]} and {allowed[1]}")
    return v


def _check_prompt(name: str, text: Any) -> str:
    if not isinstance(text, str) or not text.strip():
        raise ConfigError(f"{name}: prompt must not be empty")
    if need := PROMPTS[name][2]:
        have = placeholders(text)
        if need - have:
            raise ConfigError(f"{name}: missing placeholder(s) {{{', '.join(sorted(need - have))}}}")
        if have - need:
            raise ConfigError(f"{name}: unknown placeholder(s) {{{', '.join(sorted(have - need))}}}; "
                              "write literal braces as {{ }}")
        try:  # the real rendering contract
            text.format(**dict.fromkeys(need, "x"))
        except (ValueError, KeyError, IndexError) as e:
            raise ConfigError(f"{name}: cannot be rendered: {e}") from e
    return text


def apply(settings: dict | None = None, prompt_texts: dict | None = None) -> list[str]:
    """Validate everything, then publish one new revision. Returns the names that changed."""
    global _rev
    settings, prompt_texts = settings or {}, prompt_texts or {}
    unknown = (set(settings) - set(SETTINGS)) | (set(prompt_texts) - set(PROMPTS))
    if unknown:
        raise ConfigError(f"unknown keys: {', '.join(sorted(unknown))}")
    new_settings = {k: _coerce(k, v) for k, v in settings.items()}
    new_prompts = {k: _check_prompt(k, v) for k, v in prompt_texts.items()}
    with _lock:
        cur = _rev
        changed = [k for k, v in new_settings.items() if getattr(cur.settings, k) != v]
        changed += [k for k, v in new_prompts.items() if cur.prompts[k] != v]
        if not changed:
            return []
        s = cur.settings.model_copy(update=new_settings)
        p = {**cur.prompts, **new_prompts}
        diff = tuple([k for k in SETTINGS if getattr(s, k) != _DEFAULT_SETTINGS[k]]
                     + [k for k in PROMPTS if p[k] != prompts.DEFAULTS[k]])
        _rev = Revision(cur.id + 1, s, p, diff)
        config._live, prompts._live = s, p
    return changed


def reset() -> None:
    global _rev
    with _lock:
        _rev = Revision(_rev.id + 1, base_settings(), dict(prompts.DEFAULTS))
        config._live, prompts._live = None, _rev.prompts

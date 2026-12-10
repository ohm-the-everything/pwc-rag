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
from aiact.setting_domains import SETTINGS, ConfigError, coerce_setting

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
_DEFAULT_SETTINGS = {k: getattr(base_settings(), k) for k in SETTINGS}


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
        "fixed": {"llm": get_llm().name, "llm_backend": s.llm_backend,
                  "ollama_base_url": s.ollama_base_url,
                  **({"openai_base_url": s.openai_base_url} if s.llm_backend == "openai" else {}),
                  "collection": s.collection, "dense_model": s.dense_model,
                  "sparse_model": s.sparse_model, "rerank_model": s.rerank_model,
                  "today": s.today},
    }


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
    new_settings = {k: coerce_setting(k, v) for k, v in settings.items()}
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

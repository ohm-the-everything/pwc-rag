"""One domain for environment settings, runtime edits and UI controls."""

from typing import Any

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
    "evidence_budget_by_mode": (bool, None, "Size evidence budget output reserve for the active mode (free-text vs claims) instead of worst-case."),
    "complete_evidence": (bool, None, "Before the writer, add by code (no LLM) the provisions the "
                          "question names, the rest of a list it asks for, and linked amendments."),
    "question_search": (bool, None, "Also search with the user's own question when the plan has room."),
    "guard_act_terms": (bool, None, "Never refuse a question that names an AI Act role or procedure."),
    "max_revisions": (int, (0, 3), "Corrective loops after the verifier (replan or repair)."),
    "max_subtasks": (int, (1, 4), "Upper bound on planned subtasks."),
    "llm_temperature": (float, (0.0, 1.5), "Sampling temperature (0 = reproducible)."),
    "max_tokens_text": (int, (100, 2000), "Output cap for the answer."),
    "max_tokens_structured": (int, (128, 4096), "Output cap for JSON decisions."),
    "max_tokens_claims": (int, (256, 4096), "Output cap for the quote-backed claims answer."),
}

class ConfigError(ValueError):
    pass


def coerce_setting(key: str, value: Any) -> Any:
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



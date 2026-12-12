"""Smoke test for the vLLM / OpenAI-compatible backend (docs/VLLM_PLAN.md §4 Gate 1).

Exercises `aiact.llm.get_llm()` (with LLM_BACKEND=openai, OPENAI_BASE_URL=<pod>/v1):
- One structured call for each of the 6 graph schemas in `aiact.graph.state`:
  GuardDecision, Plan, Grades, Rewrite, Draft, Verdict
- One free-text call (`llm.text`)
- One forced-truncation call (`max_tokens_text=5` via `get_llm()`)

Reports per call: first-try validity, `<think>` presence in raw content,
`finish_reason` / truncation handling, tokens, and latency.
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any, get_args

from aiact import config
from aiact.graph import prompts
from aiact.graph.state import Draft, Grades, GuardDecision, Plan, Rewrite, Verdict
from aiact.llm import TRUNCATED_NOTE, OpenAILLM, get_llm, start_recording
from aiact.tools.deadlines import Obligation


def _attach_raw_capture(llm: OpenAILLM, bucket: list[dict[str, Any]]) -> None:
    """Wrap `_post` on this client instance to record raw response payloads without changing src/."""
    if getattr(llm, "_smoke_wrapped", False):
        llm._smoke_bucket = bucket  # type: ignore[attr-defined]
        return
    orig_post = llm._post
    llm._smoke_bucket = bucket  # type: ignore[attr-defined]

    async def wrapped_post(payload: dict) -> dict:
        data = await orig_post(payload)
        llm._smoke_bucket.append(data)  # type: ignore[attr-defined]
        return data

    llm._post = wrapped_post  # type: ignore[method-assign]
    llm._smoke_wrapped = True  # type: ignore[attr-defined]


def _extract_raw(raw_list: list[dict[str, Any]]) -> tuple[str, str]:
    if not raw_list:
        return "", ""
    choice = (raw_list[-1].get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    content = msg.get("content") or ""
    finish_reason = choice.get("finish_reason") or ""
    return content, finish_reason


async def run_smoke() -> int:
    llm = get_llm()
    if not isinstance(llm, OpenAILLM):
        print(
            f"ERROR: expected OpenAILLM, got {type(llm).__name__} "
            f"(LLM_BACKEND={config.get_settings().llm_backend!r})",
            file=sys.stderr,
        )
        return 2

    print(f"Client: {llm.name}  Base URL: {config.get_settings().openai_base_url}")
    print("-" * 100)

    obligations_str = ", ".join(get_args(Obligation))
    today = "2026-10-01"

    structured_cases: list[tuple[str, type, str, str]] = [
        (
            "GuardDecision",
            GuardDecision,
            prompts.GUARD,
            "What is the maximum fine for a prohibited AI practice under Article 5?",
        ),
        (
            "Plan",
            Plan,
            prompts.PLANNER.format(obligations=obligations_str, today=today),
            (
                "A large company with EUR 2 billion annual turnover deploys a prohibited social "
                "scoring system. What is the maximum fine, when do prohibited practices apply, "
                "and what is the legal basis?"
            ),
        ),
        (
            "Grades",
            Grades,
            prompts.GRADER,
            (
                "Query: Article 5 prohibited social scoring practices\n\n"
                "[1] AI Act Article 5(1)(c): The placing on the market, the putting into service "
                "or the use of AI systems for the evaluation or classification of natural persons "
                "based on their social behaviour leading to detrimental or unfavourable treatment "
                "is prohibited.\n"
                "[2] AI Act Article 50(1): Providers shall ensure that AI systems intended to "
                "interact directly with natural persons are designed so that natural persons are "
                "informed that they are interacting with an AI system."
            ),
        ),
        (
            "Rewrite",
            Rewrite,
            prompts.REWRITER,
            "Original query: can we get fined for bad AI social credit score in Europe?",
        ),
        (
            "Draft",
            Draft,
            prompts.SYNTHESIZER_CLAIMS.format(today=today),
            (
                "Question: What is the maximum fine for a large company with EUR 2 billion "
                "turnover breaching Article 5?\n\n"
                "Evidence:\n"
                "[AI Act Article 5] The placing on the market, putting into service or use of "
                "prohibited AI practices listed in Article 5 is prohibited.\n"
                "[fine_calculator] Under Article 99(3) of the AI Act, non-compliance with a "
                "prohibited practice under Article 5 is subject to an administrative fine of up "
                "to EUR 35,000,000 or 7% of total worldwide annual turnover, whichever is higher "
                "(for a large company with EUR 2,000,000,000 turnover: EUR 140,000,000)."
            ),
        ),
        (
            "Verdict",
            Verdict,
            prompts.VERIFIER,
            (
                "Question: What is the maximum fine for a large company with EUR 2 billion "
                "turnover breaching Article 5?\n\n"
                "Evidence:\n"
                "[fine_calculator] Under Article 99(3) of the AI Act, non-compliance with a "
                "prohibited practice under Article 5 is subject to an administrative fine of up "
                "to EUR 35,000,000 or 7% of total worldwide annual turnover, whichever is higher "
                "(for a large company with EUR 2,000,000,000 turnover: EUR 140,000,000).\n\n"
                "Answer:\n"
                "For a large company with EUR 2 billion turnover breaching Article 5, the maximum "
                "fine is EUR 140,000,000 (7% of turnover, which exceeds EUR 35,000,000) "
                "[fine_calculator]."
            ),
        ),
    ]

    results: list[dict[str, Any]] = []
    all_passed = True

    for name, schema, system, user in structured_cases:
        raw_bucket: list[dict[str, Any]] = []
        _attach_raw_capture(llm, raw_bucket)
        calls = start_recording()
        err: str | None = None
        parsed_preview = ""
        try:
            out = await llm.structured(system, user, schema)
            parsed_preview = json.dumps(out.model_dump(), ensure_ascii=False)[:140]
        except Exception as e:
            err = f"{type(e).__name__}: {e}"

        raw_content, raw_finish = _extract_raw(raw_bucket)
        has_think = any(
            "<think>" in (((r.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
            for r in raw_bucket
        )
        valid_first_try = err is None and len(calls) == 1 and calls[0].valid
        stop_reason = calls[-1].stop_reason if calls else raw_finish
        passed = valid_first_try and not has_think and stop_reason == "stop"
        if not passed:
            all_passed = False

        row = {
            "call": name,
            "kind": "structured",
            "valid_first_try": valid_first_try,
            "attempts": len(calls),
            "has_think": has_think,
            "finish_reason": stop_reason,
            "prompt_tokens": calls[-1].prompt_tokens if calls else 0,
            "completion_tokens": calls[-1].completion_tokens if calls else 0,
            "latency_s": round(calls[-1].latency_s, 3) if calls else 0.0,
            "passed": passed,
            "error": err,
            "preview": parsed_preview,
        }
        results.append(row)
        print(
            f"{name:18} valid_1st={str(valid_first_try):5} attempts={len(calls)} "
            f"think={str(has_think):5} finish={stop_reason:6} "
            f"tok={row['prompt_tokens']}/{row['completion_tokens']:4} "
            f"lat={row['latency_s']:.2f}s  {'PASS' if passed else 'FAIL'}"
        )
        if err:
            print(f"  ERROR: {err}")
        elif parsed_preview:
            print(f"  OUT: {parsed_preview}")

    # 7. Free-text call
    raw_bucket = []
    _attach_raw_capture(llm, raw_bucket)
    calls = start_recording()
    err = None
    text_out = ""
    try:
        text_out = await llm.text(
            prompts.SYNTHESIZER.format(today=today),
            (
                "Question: Does Article 5 prohibit social scoring?\n\n"
                "Evidence:\n"
                "[AI Act Article 5] Article 5(1)(c) prohibits AI systems for social scoring "
                "of natural persons leading to detrimental or unfavourable treatment."
            ),
        )
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
    raw_content, raw_finish = _extract_raw(raw_bucket)
    has_think = "<think>" in raw_content or "<think>" in text_out
    stop_reason = calls[-1].stop_reason if calls else raw_finish
    valid_first_try = err is None and len(calls) == 1 and bool(text_out.strip())
    passed = valid_first_try and not has_think and stop_reason == "stop"
    if not passed:
        all_passed = False
    row = {
        "call": "free_text",
        "kind": "text",
        "valid_first_try": valid_first_try,
        "attempts": len(calls),
        "has_think": has_think,
        "finish_reason": stop_reason,
        "prompt_tokens": calls[-1].prompt_tokens if calls else 0,
        "completion_tokens": calls[-1].completion_tokens if calls else 0,
        "latency_s": round(calls[-1].latency_s, 3) if calls else 0.0,
        "passed": passed,
        "error": err,
        "preview": text_out.replace("\n", " ")[:140],
    }
    results.append(row)
    print(
        f"{'free_text':18} valid_1st={str(valid_first_try):5} attempts={len(calls)} "
        f"think={str(has_think):5} finish={stop_reason:6} "
        f"tok={row['prompt_tokens']}/{row['completion_tokens']:4} "
        f"lat={row['latency_s']:.2f}s  {'PASS' if passed else 'FAIL'}"
    )
    if err:
        print(f"  ERROR: {err}")
    else:
        print(f"  OUT: {row['preview']}")

    # 8. Forced truncation call (max_tokens=5 via get_llm() + Settings.model_copy)
    tiny_settings = config.get_settings().model_copy(update={"max_tokens_text": 5})
    token = config._request.set(tiny_settings)
    try:
        tiny_llm = get_llm()
        assert isinstance(tiny_llm, OpenAILLM)
        raw_bucket = []
        _attach_raw_capture(tiny_llm, raw_bucket)
        calls = start_recording()
        err = None
        trunc_out = ""
        try:
            trunc_out = await tiny_llm.text(
                "Write a detailed multi-paragraph explanation.",
                "Explain all obligations for providers of high-risk AI systems under the EU AI Act.",
            )
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
    finally:
        config._request.reset(token)

    raw_content, raw_finish = _extract_raw(raw_bucket)
    has_think = "<think>" in raw_content or "<think>" in trunc_out
    stop_reason = calls[-1].stop_reason if calls else raw_finish
    trunc_note_added = TRUNCATED_NOTE in trunc_out
    valid_first_try = err is None and len(calls) == 1
    passed = valid_first_try and not has_think and stop_reason == "length" and trunc_note_added
    if not passed:
        all_passed = False
    row = {
        "call": "forced_truncation",
        "kind": "text(max_tokens=5)",
        "valid_first_try": valid_first_try,
        "attempts": len(calls),
        "has_think": has_think,
        "finish_reason": stop_reason,
        "truncated_note_added": trunc_note_added,
        "prompt_tokens": calls[-1].prompt_tokens if calls else 0,
        "completion_tokens": calls[-1].completion_tokens if calls else 0,
        "latency_s": round(calls[-1].latency_s, 3) if calls else 0.0,
        "passed": passed,
        "error": err,
        "preview": trunc_out.replace("\n", " ")[:140],
    }
    results.append(row)
    print(
        f"{'forced_truncation':18} valid_1st={str(valid_first_try):5} attempts={len(calls)} "
        f"think={str(has_think):5} finish={stop_reason:6} note={str(trunc_note_added):5} "
        f"tok={row['prompt_tokens']}/{row['completion_tokens']:4} "
        f"lat={row['latency_s']:.2f}s  {'PASS' if passed else 'FAIL'}"
    )
    if err:
        print(f"  ERROR: {err}")
    else:
        print(f"  OUT: {row['preview']}")

    print("-" * 100)
    print(f"OVERALL GATE 1: {'PASS' if all_passed else 'FAIL'}")
    if len(sys.argv) > 2 and sys.argv[1] == "--json":
        with open(sys.argv[2], "w", encoding="utf-8") as f:
            json.dump({"overall_pass": all_passed, "results": results}, f, indent=2)
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_smoke()))

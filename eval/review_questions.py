"""Independent review of generated eval questions by a second model family (Google).

For every question the reviewer gets the question, the gold rubric and, for each
'# source:' quote, the surrounding text of the law (the quote must exist verbatim).
It returns a JSON verdict per question. Nothing here is part of the RAG system.

    uv run python eval/review_questions.py <questions.yaml> --model gemma-4-31b-it
    uv run python eval/review_questions.py <questions.yaml> --model gemini-3.1-pro-preview
    uv run python eval/review_questions.py <questions.yaml> --model agy:gemini-4-neon-high

API models: the key is read from ~/.config/gemini/api_key and sent only in a request
header. "agy:<model>" runs Google's Antigravity CLI on the user's own sign-in instead.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
LAW = {"AI Act": ROOT / "data/raw/ai_act_2024_1689.md",
       "Omnibus": ROOT / "data/raw/omnibus_2026_1744.md"}
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
SOURCE = re.compile(r'\s*# source: (AI Act|Omnibus)([^:]*): "(.*)"\s*$')
ID = re.compile(r"\s*- id: (\S+)")
WINDOW = 3500  # characters of law text on each side of a quote

PROMPT = """You are checking an evaluation question for a legal question-answering assistant
on the EU AI Act (Regulation 2024/1689) as amended by the Digital Omnibus (Regulation 2026/1744).
Today is {as_of}. Judge ONLY from the law excerpts below, not from memory of other versions.

QUESTION ({id}, category {category}, in_scope={in_scope}):
{question}

GOLD RUBRIC written by the question author:
- expected provisions: {refs}
- expected tool calls: {tools}
- facts: every group must appear in a correct answer (any one string of a group is enough;
  "date:" and "eur:" accept any common format; "re:" is a regular expression):
{facts}
- forbidden (a match counts as a wrong statement): {forbidden}
{notes}
LAW EXCERPTS (around each source quote the author relied on):
{excerpts}

Check:
1. answerable: can the question be answered correctly from the law (excerpts plus the
   assistant's fine/deadline calculators where tools are listed)? Is it unambiguous?
2. gold_correct: is every fact the correct answer under the law as amended?
   Recompute any amount or date yourself.
3. rubric_fair: would every fully correct answer, worded differently, still match every
   fact group, and would no correct answer match a forbidden pattern? Is a fact missing
   that a correct answer must contain?
4. realistic: is it phrased like a real user, not copied from the law's wording?

Reply with JSON only:
{{"id": "{id}", "answerable": true|false, "gold_correct": true|false, "rubric_fair": true|false,
 "realistic": true|false, "verdict": "accept"|"fix"|"reject",
 "problems": ["short, specific problem with the fix"], "confidence": "high"|"medium"|"low"}}"""


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace(" ", " ").replace("’", "'").replace("‘", "'"))


def load(path: Path) -> tuple[dict, dict[str, list[tuple[str, str, str]]], dict[str, str]]:
    """Questions file, its '# source:' lines and other comment lines per question id."""
    sources, notes, pend_s, pend_n = {}, {}, [], []
    for line in path.read_text().splitlines():
        if m := SOURCE.match(line):
            pend_s.append((m[1], m[2].strip(), m[3]))
        elif m := ID.match(line):
            sources[m[1]], notes[m[1]] = pend_s, "\n".join(pend_n)
            pend_s, pend_n = [], []
        elif line.strip().startswith("#") and pend_s:
            pend_n.append(line.strip())
    return yaml.safe_load(path.read_text()), sources, notes


def excerpt(law: dict[str, str], doc: str, prov: str, quote: str) -> str:
    text = law[doc]
    i = text.find(norm(quote))
    if i < 0:
        return f"[{doc}{prov}] QUOTE NOT FOUND IN THE LAW: {quote!r}"
    return f"[{doc}{prov}]\n…{text[max(0, i - WINDOW):i + len(quote) + WINDOW]}…"


def call_agy(model: str, prompt: str, tries: int = 3) -> dict:
    """Google's Antigravity CLI on the user's own subscription: the official binary, run
    headless from an empty folder; the prompt carries all the text."""
    for attempt in range(tries):
        with tempfile.TemporaryDirectory() as empty:
            r = subprocess.run(["agy", "-p", prompt + "\n\nDo not use any tools. Reply with the JSON only.",
                                "--model", model, "--output-format", "json"],
                               cwd=empty, capture_output=True, text=True, timeout=900)
        try:
            out = json.loads(r.stdout[r.stdout.find("{"):])
            text = out["response"]
            v = json.loads(text[text.find("{"):text.rfind("}") + 1])
            u = out.get("usage", {})
            v["tokens"] = {"in": u.get("input_tokens", 0),
                           "out": u.get("output_tokens", 0) + u.get("thinking_tokens", 0)}
            return v
        except (KeyError, ValueError):
            if attempt < tries - 1:
                time.sleep(20 * (attempt + 1))
                continue
            return {"verdict": "error", "problems": [f"agy: {r.stderr[-300:] or r.stdout[-300:]}"]}
    return {"verdict": "error", "problems": ["no reply"]}


def call(model: str, key: str, prompt: str, tries: int = 6) -> dict:
    if model.startswith("agy:"):
        return call_agy(model[4:], prompt)
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                       "generationConfig": {"temperature": 0,
                                            "responseMimeType": "application/json"}}).encode()
    for attempt in range(tries):
        req = urllib.request.Request(API.format(model=model), data=body, headers={
            "x-goog-api-key": key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                out = json.load(r)
            parts = out["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            text = text[text.find("{"):text.rfind("}") + 1]
            v = json.loads(text)
            u = out.get("usageMetadata", {})
            v["tokens"] = {"in": u.get("promptTokenCount", 0),
                           "out": u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)}
            return v
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and attempt < tries - 1:
                time.sleep(30 * (attempt + 1))
                continue
            raise SystemExit(f"{model}: HTTP {e.code} {e.read()[:300]!r}") from None
        except (KeyError, IndexError, json.JSONDecodeError) as e:
            if attempt < tries - 1:
                continue
            return {"verdict": "error", "problems": [f"unparseable reply: {e}"]}
    return {"verdict": "error", "problems": ["no reply"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("questions", type=Path)
    ap.add_argument("--model", default="gemma-4-31b-it")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--only", nargs="*", help="question ids")
    a = ap.parse_args()
    key = "" if a.model.startswith("agy:") else (
        Path.home() / ".config/gemini/api_key").read_text().strip()
    law = {k: norm(p.read_text()) for k, p in LAW.items()}
    data, sources, notes = load(a.questions)
    out = a.out or a.questions.with_suffix(f".review-{a.model.replace(':', '-')}.jsonl")
    done = {json.loads(x)["id"] for x in out.read_text().splitlines()} if out.exists() else set()
    with out.open("a") as f:
        for q in data["questions"]:
            if q["id"] in done or (a.only and q["id"] not in a.only):
                continue
            exc = "\n\n".join(excerpt(law, *s) for s in sources.get(q["id"], [])) or "(none)"
            prompt = PROMPT.format(
                as_of=data.get("as_of", ""), id=q["id"], category=q.get("category"),
                in_scope=q["in_scope"], question=q["question"],
                refs=q.get("expected_refs", []), tools=q.get("tools", []),
                facts="\n".join(f"  {g}" for g in q.get("facts", [])) or "  (none)",
                forbidden=q.get("forbidden", []),
                notes=f"- author's notes: {notes[q['id']]}\n" if notes.get(q["id"]) else "",
                excerpts=exc)
            v = call(a.model, key, prompt)
            v["id"] = q["id"]
            f.write(json.dumps(v, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{q['id']}: {v.get('verdict')}  {'; '.join(v.get('problems', []))[:300]}",
                  flush=True)
    print(f"-> {out}", file=sys.stderr)


if __name__ == "__main__":
    main()

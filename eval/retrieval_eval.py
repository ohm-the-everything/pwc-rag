"""Passage-level retrieval eval and local model bake-off.

  uv run python eval/retrieval_eval.py                        # baseline only
  uv run python eval/retrieval_eval.py --arms rerankers embeddings --tag bakeoff

Runs the agent's retrieval path without the LLM: retrieve (deterministic query layer,
20 candidates) -> rerank -> keep top 5 with list continuations and the score floor ->
link amendments -> grade by reranker score. The link and grade steps are the graph's own
nodes. The writer receives what grade keeps.

Queries: every dev question is run with the search queries its planner wrote in the saved
agent runs (eval/results/agent-*.json, weighted by how often each was written) and with
the raw question. Held-out and external questions have no saved runs: raw question only.

Gold: chunk IDs, from eval/gold_passages.yaml (dev) or the "# source:" comments of
heldout.yaml / external.yaml. Metrics per gold item, averaged per question (queries
weighted), then over questions:
  cand@20   gold among the 20 candidates (first-stage recall)
  top@5     gold in the reranked top 5, before the floor (reranker quality)
  mrr       reciprocal rank of the first gold passage in the reranked list
  evidence  gold among the passages grade keeps
  writer    gold in what the writer is shown: evidence after the per-search caps and the
            context budget of src/aiact/evidence.py (passages / kchars: its size)
  complete  every gold item in the evidence

Selection rule (fixed before the run): choose arms on the dev planner queries only;
held-out and external are reported, never used to choose. An arm replaces the baseline
only if its dev/planner evidence gain has a bootstrap 95% CI above zero and its held-out
top@5 is not lower by more than that CI's half-width. Held-out and external are judged on
top@5, not evidence: the floor is calibrated on short planner queries, and a whole case
description scores below it even when the right passage ranks first (in the graph the
reranker only ever sees planner queries).

Floor arms (--arms floors) trade evidence for context: they report the passages and
characters the writer receives. Retrieval cannot price that trade-off (a 9B writer can
get worse with more context), so a floor change is only shortlisted here and decided in
the end-to-end A/B on answers.

Rerankers score on different scales, so each arm's floor is calibrated on the dev queries
to keep the same share of top-5 passages as the baseline floor (1.0) keeps.
Every arm (baseline included) indexes into data/bakeoff/<embedding>/ with the production
build code; data/qdrant is never opened.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
import statistics
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import yaml
from fastembed import TextEmbedding

from aiact import evidence as writer_evidence
from aiact.config import ROOT, Settings, get_settings
from aiact.graph import rag_subgraph
from aiact.ingest.parse import Chunk, load_corpus
from aiact.retrieval.query import retrieve_candidates
from aiact.retrieval.store import Passage, Store

HERE = Path(__file__).parent
OUT = HERE / "results"
SETS = {"dev": HERE / "questions.yaml", "heldout": HERE / "heldout.yaml",
        "external": HERE / "external.yaml"}
GOLD_FILE = HERE / "gold_passages.yaml"
BAKEOFF = ROOT / "data" / "bakeoff"
TOP = 5

INSTRUCT = "Represent this sentence for searching relevant passages: "


@dataclass(frozen=True)
class Arm:
    name: str
    dense: str = "BAAI/bge-small-en-v1.5"
    query_prefix: str = ""
    doc_prefix: str = ""
    rerank: str | None = "Xenova/ms-marco-MiniLM-L-6-v2"
    floor: float | None = None  # fixed floor (sweep); None: production 1.0 or calibrated

    @property
    def default_index(self) -> bool:
        base = Arm("baseline")
        return (self.dense, self.query_prefix, self.doc_prefix) == (
            base.dense, base.query_prefix, base.doc_prefix)


BASELINE = Arm("baseline")
RERANKERS = [
    Arm("rr:none", rerank=None),
    Arm("rr:minilm-l12", rerank="Xenova/ms-marco-MiniLM-L-12-v2"),
    Arm("rr:bge-base", rerank="BAAI/bge-reranker-base"),
    Arm("rr:bge-v2-m3", rerank="BAAI/bge-reranker-v2-m3"),
    Arm("rr:jina-tiny", rerank="jinaai/jina-reranker-v1-tiny-en"),
    Arm("rr:jina-turbo", rerank="jinaai/jina-reranker-v1-turbo-en"),
]
EMBEDDINGS = [
    Arm("emb:bge-small+instr", query_prefix=INSTRUCT),
    Arm("emb:bge-base+instr", dense="BAAI/bge-base-en-v1.5", query_prefix=INSTRUCT),
    Arm("emb:bge-large+instr", dense="BAAI/bge-large-en-v1.5", query_prefix=INSTRUCT),
    Arm("emb:arctic-m", dense="snowflake/snowflake-arctic-embed-m", query_prefix=INSTRUCT),
    Arm("emb:nomic-v1.5", dense="nomic-ai/nomic-embed-text-v1.5",
        query_prefix="search_query: ", doc_prefix="search_document: "),
    Arm("emb:granite-small-r2", dense="ibm-granite/granite-embedding-small-english-r2"),
    Arm("emb:gte-base", dense="thenlper/gte-base"),
    Arm("emb:mxbai-large", dense="mixedbread-ai/mxbai-embed-large-v1", query_prefix=INSTRUCT),
    Arm("emb:qwen3-0.6b", dense="Qwen/Qwen3-Embedding-0.6B",
        query_prefix="Instruct: Given a question about EU AI law, retrieve the provisions "
                     "of the regulation that answer it\nQuery: "),
]
# Floor sweep with the production reranker, and MiniLM-L12 without a floor: what the
# floor costs in evidence against what it saves in context.
FLOORS = [Arm(f"floor:{f:g}", floor=f) for f in (0.5, 0.0, -2.0)] + [
    Arm("floor:off", floor=float("-inf")),
    Arm("rr:minilm-l12+floor:off", rerank="Xenova/ms-marco-MiniLM-L-12-v2", floor=float("-inf")),
    # -10 is the lowest floor the settings accept (RERANK_FLOOR): the A/B's "off" arm
    Arm("floor:-10", floor=-10.0),
    Arm("rr:minilm-l12+floor:-10", rerank="Xenova/ms-marco-MiniLM-L-12-v2", floor=-10.0),
]
GROUPS = {"rerankers": RERANKERS, "embeddings": EMBEDDINGS, "floors": FLOORS}


# --------------------------------------------------------------------------- stores


class _Prefixed:
    """Model-specific query/document prefixes (fastembed does not add them)."""

    def __init__(self, model: TextEmbedding, query_prefix: str, doc_prefix: str):
        self.model, self.qp, self.dp = model, query_prefix, doc_prefix

    def embed(self, texts, **kw):
        return self.model.embed([self.dp + t for t in texts], **kw)

    def query_embed(self, query: str, **kw):
        return self.model.query_embed(self.qp + query, **kw)


class ArmStore(Store):
    def __init__(self, settings: Settings, arm: Arm):
        super().__init__(settings)
        self.arm = arm

    @cached_property
    def dense(self):
        return _Prefixed(TextEmbedding(self.s.dense_model, cache_dir=self.s.fastembed_cache),
                         self.arm.query_prefix, self.arm.doc_prefix)


def arm_settings(arm: Arm) -> Settings:
    base = get_settings()
    # grade by reranker score: no LLM in this eval, and the same floor rule as production
    update = {"dense_model": arm.dense, "use_reranker": arm.rerank is not None,
              "grade_mode": "reranker"}
    if arm.rerank:
        update["rerank_model"] = arm.rerank
    # Every index lives under data/bakeoff/: the served index (data/qdrant) may be locked
    # by a running API and must not change. One directory per embedding setup.
    slug = re.sub(r"[^a-z0-9]+", "-", f"{arm.dense} {arm.query_prefix} {arm.doc_prefix}".lower())
    update |= {"qdrant_path": str(BAKEOFF / slug.strip("-")[:80]), "qdrant_url": None}
    return base.model_copy(update=update)


_INDEXES: dict[tuple, ArmStore] = {}


def open_store(arm: Arm, chunks: list[Chunk]) -> ArmStore:
    """One client per on-disk index (embedded Qdrant locks its directory)."""
    s = arm_settings(arm)
    key = (arm.dense, arm.query_prefix, arm.doc_prefix)
    if key not in _INDEXES:
        store = ArmStore(s, arm)
        Path(s.qdrant_path).mkdir(parents=True, exist_ok=True)
        # the directory name carries the prefixes, so the fingerprint need not
        if not store.is_current(store.fingerprint(chunks), len(chunks)):
            print(f"  indexing {len(chunks)} chunks with {arm.dense} ...", flush=True)
            store.build(chunks)
        _INDEXES[key] = store
    shared = _INDEXES[key]
    store = ArmStore(s, arm)
    store.client = shared.client  # share the open client and the dense model
    store.dense = shared.dense
    if "sparse" in shared.__dict__:
        store.sparse = shared.sparse
    return store


# --------------------------------------------------------------------------- gold


_SOURCE = re.compile(r'^\s*#\s*source:\s*(?P<prov>(?:AI Act|Omnibus) [^:"]+?):\s*"(?P<quote>.*)"\s*$')
_ID = re.compile(r"^\s*-\s*id:\s*(\S+)")
_PROV = re.compile(r"^(?P<src>AI Act|Omnibus) (?P<rest>.+)$")


def source_comments(path: Path) -> dict[str, list[tuple[str, str]]]:
    """'# source:' lines above each '- id:' belong to that question."""
    out, pending = {}, []
    for line in path.read_text().splitlines():
        if m := _SOURCE.match(line):
            pending.append((m["prov"].strip(), m["quote"]))
        elif m := _ID.match(line):
            out[m[1]], pending = pending, []
    return out


def _norm(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip().lower()


def parse_provision(prov: str) -> tuple[str, str, str]:
    """'AI Act Annex I Section A(11)' -> ('ai_act', 'Annex I(11)', 'A');
    'Omnibus Art. 1(38)(b)' -> ('omnibus', 'Article 1(38)(b)', '')."""
    m = _PROV.match(prov.strip())
    if not m:
        raise ValueError(f"unrecognised provision: {prov!r}")
    source = "ai_act" if m["src"] == "AI Act" else "omnibus"
    rest = m["rest"].split(",")[0].strip()  # "Art. 1(38)(c), inserting ..." -> "Art. 1(38)(c)"
    if source == "omnibus":
        rest = re.sub(r"^Art\.\s*", "Article ", rest)
    section = ""
    if sm := re.match(r"^(Annex \w+) Section (\w+)(.*)$", rest):
        rest, section = sm[1] + sm[3], sm[2]
    return source, rest, section


def resolve(prov: str, quote: str, chunks: list[Chunk], warn: list[str]) -> frozenset[str]:
    """Chunk IDs holding the provision; narrowed to those containing the quote."""
    source, key, section = parse_provision(prov)
    payloads = [(c, set(c.to_payload()["references"])) for c in chunks if c.source == source
                and (not section or c.section == section)]
    probe = key
    while True:
        found = [c for c, refs in payloads if probe in refs]
        if found or "(" not in probe:
            break
        probe = probe[:probe.rindex("(")].strip()
    if not found:
        warn.append(f"no chunk for {prov}")
        return frozenset()
    if probe != key:
        warn.append(f"{prov}: matched at {probe}")
    if quote:
        q = _norm(quote)
        with_quote = [c for c in found if q in _norm(c.text)]
        if with_quote:
            found = with_quote
        else:
            warn.append(f"{prov}: quote not in its chunks: {quote[:60]!r}")
    return frozenset(c.id for c in found)


@dataclass(frozen=True)
class GoldItem:
    """Satisfied when chunks from `need` of the alternative groups are retrieved: one
    provision is one group with need 1; "name at least three practices" is need 3 of
    the Article 5(1) points."""
    groups: tuple[frozenset, ...]
    need: int = 1

    def score(self, have: set[str]) -> float:
        return min(sum(bool(g & have) for g in self.groups), self.need) / self.need


def _gold_item(entry, chunks: list[Chunk], warn: list[str]) -> tuple[GoldItem | None, str]:
    if isinstance(entry, dict):
        groups = [resolve(e[0], e[1] if len(e) > 1 else "", chunks, warn) for e in entry["of"]]
        groups = tuple(g for g in groups if g)  # one per provision, even if chunks repeat
        need = int(entry["min"])
        if len(groups) < need:
            warn.append(f"min {need} of {len(groups)} resolved groups")
            return None, ""
        return GoldItem(groups, need), f"{need} of {len(entry['of'])} [{entry['of'][0][0]} ...]"
    ids = resolve(entry[0], entry[1] if len(entry) > 1 else "", chunks, warn)
    return (GoldItem((ids,)) if ids else None), entry[0]


def load_gold(chunks: list[Chunk]) -> tuple[dict[str, dict], list[str]]:
    """{set: {qid: {"question": str, "gold": [GoldItem], "labels": [...]}}}"""
    overrides = yaml.safe_load(GOLD_FILE.read_text())["questions"]
    warn, out, known = [], {}, set()
    for name, path in SETS.items():
        data = yaml.safe_load(path.read_text())
        known |= {q["id"] for q in data["questions"]}
        comments = source_comments(path)
        out[name] = {}
        for q in data["questions"]:
            if not q.get("in_scope", True) or not q.get("expected_refs"):
                continue
            items = overrides.get(q["id"]) or [list(x) for x in comments.get(q["id"], [])]
            labels, gold = [], []
            for entry in items:
                item, label = _gold_item(entry, chunks, warn)
                if item and item not in gold:
                    gold.append(item)
                    labels.append(label)
            if gold:
                out[name][q["id"]] = {"question": q["question"], "gold": gold, "labels": labels}
            else:
                warn.append(f"{name}/{q['id']}: no gold, skipped")
    if unknown := sorted(set(overrides) - known):
        raise ValueError(f"{GOLD_FILE.name}: unknown question ids {unknown}")
    return out, warn


# --------------------------------------------------------------------------- queries


def run_files(results: Path = OUT, run_list: Path | None = None) -> list[Path]:
    """Saved agent runs, each counted once: a `*.rescored.json` is the same run scored
    again, so it is skipped. `run_list` names the files to use, one per line, so a report
    can be rebuilt from the runs that existed when it was written."""
    if run_list:
        names = [n.strip() for n in run_list.read_text().splitlines()
                 if n.strip() and not n.startswith("#")]
        paths = [results / n for n in names]
    else:
        paths = sorted(results.glob("agent-*.json"))
    return [p for p in paths if not p.name.endswith(".rescored.json")]


def planner_queries(results: Path = OUT, run_list: Path | None = None) -> dict[str, Counter]:
    """Search queries the planner wrote per question id, over saved agent runs."""
    out: dict[str, Counter] = defaultdict(Counter)
    for path in run_files(results, run_list):
        try:
            rows = json.loads(path.read_text()).get("rows", [])
        except (json.JSONDecodeError, AttributeError):
            continue
        for row in rows:
            for ev in row.get("trace") or []:
                detail = ev.get("detail")
                if ev.get("node") != "planner" or not isinstance(detail, dict):
                    continue
                for sub in detail.get("subtasks") or []:
                    if sub.get("kind") == "search" and (text := (sub.get("query") or "").strip()):
                        out[row["id"]][text] += 1
    return out


# --------------------------------------------------------------------------- pipeline


@dataclass
class Outcome:
    cand: float
    top: float
    mrr: float
    evidence: float
    complete: float
    writer: float = 0.0  # gold in what the writer receives (after caps and budget)
    passages: float = 0.0  # passages the writer receives
    kchars: float = 0.0  # characters the writer receives, thousands (blocks as shown)
    scores: list[float] = field(default_factory=list)  # top-5 rerank scores (calibration)


def writer_selection(relevant: list[dict]) -> list[tuple[str, int]]:
    """(passage id, block chars) the writer sees for one search: the production
    per-search caps (rerank_k ranked + MAX_LINKED_PER_SEARCH linked, whole list groups,
    EVIDENCE_CHARS per passage) and the context budget, as build_evidence applies them
    to a plan with this single search. Multi-search plans share the budget, so this is
    an upper bound on what each search gets."""
    remaining, seen, out = writer_evidence.evidence_budget_chars(), set(), []
    for group in writer_evidence._search_passages(relevant):
        if any(pid in seen for pid, *_ in group):
            continue
        cost = sum(len(block) + 2 for *_, block in group)
        if cost > remaining:
            continue
        remaining -= cost
        seen.update(pid for pid, *_ in group)
        out += [(pid, len(block)) for pid, *_, block in group]
    return out


def _hit(gold: list[GoldItem], ids: list[str]) -> float:
    have = set(ids)
    return sum(item.score(have) for item in gold) / len(gold)


def run_query(store: ArmStore, arm: Arm, question: str, query: str,
              gold: list[GoldItem], floor: float) -> Outcome:
    s = store.s
    cands = retrieve_candidates(store, question, query, s.retrieve_k)
    if arm.rerank:
        rq = query
        if rag_subgraph._OMNIBUS.search(question) and not rag_subgraph._OMNIBUS.search(query):
            rq += " Digital Omnibus amendment"
        ranked = store.rerank(rq, [Passage(**p.to_dict()) for p in cands], len(cands))
        top = rag_subgraph._with_list_continuations(ranked, s.rerank_k, floor)
    else:
        ranked = list(cands)
        top = ranked[: s.rerank_k]
    state = {"query": query, "question": question, "passages": [p.to_dict() for p in top],
             "retries": 0, "relevant": []}  # no weak fallback: evidence = what grade keeps
    state |= asyncio.run(rag_subgraph.link_amendments(state))
    graded = asyncio.run(rag_subgraph.grade(state))
    evidence = [p["id"] for p in graded["relevant"]]
    gold_ids = set().union(*(g for item in gold for g in item.groups))
    rr = next((1 / i for i, p in enumerate(ranked, 1) if p.id in gold_ids), 0.0)
    ev = _hit(gold, evidence)
    shown = writer_selection(graded["relevant"])
    return Outcome(cand=_hit(gold, [p.id for p in cands]), top=_hit(gold, [p.id for p in ranked[:TOP]]),
                   mrr=rr, evidence=ev, complete=float(ev == 1.0),
                   writer=_hit(gold, [pid for pid, _ in shown]),
                   passages=len(shown), kchars=sum(n for _, n in shown) / 1000,
                   scores=[p.rerank_score for p in ranked[:TOP] if p.rerank_score is not None])


METRICS = ("cand", "top", "mrr", "evidence", "complete", "writer", "passages", "kchars")


def evaluate(arm: Arm, chunks, gold, queries, floor: float) -> dict:
    """{(set, source): {qid: {metric: weighted mean}}} plus raw top-5 scores on dev."""
    store = open_store(arm, chunks)
    s = store.s
    patched = (rag_subgraph.get_store, rag_subgraph.get_settings)
    rag_subgraph.get_store = lambda: store
    rag_subgraph.get_settings = lambda: s.model_copy(update={"rerank_floor": floor})
    try:
        per: dict[str, dict] = defaultdict(dict)
        dev_scores: list[tuple[float, float]] = []  # (score, weight); each question weighs 1
        for set_name, qs in gold.items():
            for qid, g in qs.items():
                sources = {"question": Counter({g["question"]: 1})}
                if set_name == "dev" and queries.get(qid):
                    sources["planner"] = queries[qid]
                for src, counter in sources.items():
                    total = sum(counter.values())
                    acc = dict.fromkeys(METRICS, 0.0)
                    for text, n in counter.items():
                        o = run_query(store, arm, g["question"], text, g["gold"], floor)
                        for m in METRICS:
                            acc[m] += getattr(o, m) * n / total
                        if set_name == "dev" and src == "planner":
                            dev_scores += [(x, n / total) for x in o.scores]
                    per[f"{set_name}/{src}"][qid] = acc
        return {"per_question": per, "dev_scores": dev_scores}
    finally:
        rag_subgraph.get_store, rag_subgraph.get_settings = patched


def calibrated_floor(baseline: list[tuple[float, float]], arm: list[tuple[float, float]],
                     baseline_floor: float) -> tuple[float, float, float]:
    """The floor whose weighted share of kept top-5 passages is closest to the baseline
    floor's. Scores are (score, weight) with each question weighing 1 in total, so a
    question with more saved runs does not move the floor. Thresholds are distinct
    scores, so a tie at the boundary is kept or dropped as a block.
    Returns (floor, target share, achieved share)."""
    if not baseline or not arm:
        return float("-inf"), float("nan"), float("nan")
    target = sum(w for x, w in baseline if x >= baseline_floor) / sum(w for _, w in baseline)
    total = sum(w for _, w in arm)
    best = None
    for t in [max(x for x, _ in arm) + 1.0, *sorted({x for x, _ in arm}, reverse=True)]:
        share = sum(w for x, w in arm if x >= t) / total
        if best is None or abs(share - target) < abs(best[2] - target) - 1e-12:
            best = (t, target, share)
    return best


# --------------------------------------------------------------------------- summary


def summarise(per: dict[str, dict[str, dict]]) -> dict:
    return {key: {m: statistics.mean(v[m] for v in qs.values()) for m in METRICS} | {"n": len(qs)}
            for key, qs in per.items() if qs}


def paired(base: dict[str, dict], other: dict[str, dict], metric: str,
           n_boot: int = 4000, seed: int = 7) -> dict | None:
    ids = sorted(set(base) & set(other))
    if not ids:
        return None
    deltas = [other[i][metric] - base[i][metric] for i in ids]
    rng = random.Random(seed)
    boots = sorted(statistics.mean(rng.choices(deltas, k=len(deltas))) for _ in range(n_boot))
    return {"delta": statistics.mean(deltas), "lo": boots[int(0.025 * n_boot)],
            "hi": boots[int(0.975 * n_boot) - 1], "wins": sum(d > 1e-9 for d in deltas),
            "losses": sum(d < -1e-9 for d in deltas), "n": len(ids)}


def report(results: dict[str, dict], gold: dict) -> str:
    keys = ["dev/planner", "dev/question", "heldout/question", "external/question"]
    lines = ["| arm | floor | dev/planner writer / passages / kchars | "
             + " | ".join(f"{k} top@5 / evid / cand" for k in keys) + " |",
             "|---|---|---|" + "---|" * len(keys)]
    for name, r in results.items():
        summ = r["summary"]
        cells = [f"{summ[k]['top']:.3f} / {summ[k]['evidence']:.3f} / {summ[k]['cand']:.3f}"
                 if k in summ else "-" for k in keys]
        dp = summ.get("dev/planner", {})
        size = f"{dp['writer']:.3f} / {dp['passages']:.1f} / {dp['kchars']:.1f}" if dp else "-"
        lines.append(f"| {name} | {r['floor']:.2f} | {size} | " + " | ".join(cells) + " |")
    lines += ["", "Paired vs baseline (mean delta [95% bootstrap CI], wins/losses over questions;",
              "evidence on dev/planner, top@5 elsewhere):", ""]
    base = results["baseline"]["per_question"]
    for name, r in results.items():
        if name == "baseline":
            continue
        cells = []
        for k in keys:
            metric = "evidence" if k == "dev/planner" else "top"
            p = paired(base.get(k, {}), r["per_question"].get(k, {}), metric)
            cells.append(f"{k} {p['delta']:+.3f} [{p['lo']:+.3f}, {p['hi']:+.3f}] {p['wins']}/{p['losses']}"
                         if p else f"{k} -")
        lines.append(f"- {name}: " + "; ".join(cells))
    lines += ["", "Baseline misses (dev/planner evidence < 1; held-out and external top@5 < 1):", ""]
    for k in ("dev/planner", "heldout/question", "external/question"):
        metric = "evidence" if k == "dev/planner" else "top"
        for qid, v in sorted(base.get(k, {}).items()):
            if v[metric] < 1:
                set_name = k.split("/")[0]
                lines.append(f"- {k} {qid}: evidence {v['evidence']:.2f}, top@5 {v['top']:.2f}, "
                             f"cand {v['cand']:.2f}, "
                             f"gold {', '.join(gold[set_name][qid]['labels'])}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arms", nargs="*", default=[], choices=sorted(GROUPS) + ["all"],
                    help="arm groups to run next to the baseline")
    ap.add_argument("--only", nargs="*", help="arm names (e.g. rr:bge-base emb:gte-base)")
    ap.add_argument("--tag", default="")
    ap.add_argument("--run-list", type=Path,
                    help="file naming the saved agent runs to read planner queries from")
    args = ap.parse_args()

    s = get_settings()
    chunks = load_corpus(s.raw_dir)
    gold, warn = load_gold(chunks)
    for w in warn:
        print("gold:", w, file=sys.stderr)
    queries = planner_queries(run_list=args.run_list)
    print("gold questions:", {k: len(v) for k, v in gold.items()},
          "| planner queries:", sum(len(c) for c in queries.values()), "distinct")

    groups = sorted(GROUPS) if "all" in args.arms else args.arms
    arms = [BASELINE] + [a for g in groups for a in GROUPS[g]]
    if args.only:
        arms = [BASELINE] + [a for g in GROUPS.values() for a in g if a.name in args.only]

    results: dict[str, dict] = {}
    base_scores: list[float] = []
    for arm in arms:
        t0 = time.perf_counter()
        floor = s.rerank_floor
        if arm.floor is not None:
            floor = arm.floor
        elif arm.rerank is None:
            floor = float("-inf")
        elif arm.rerank != BASELINE.rerank:
            # pass 1 without a floor to learn the score scale, then calibrate
            probe = evaluate(arm, chunks, {"dev": gold["dev"]}, queries, float("-inf"))
            floor, target, achieved = calibrated_floor(base_scores, probe["dev_scores"],
                                                       s.rerank_floor)
            print(f"  floor {floor:.3f}: keeps {achieved:.3f} of top-5 weight "
                  f"(baseline {target:.3f})", flush=True)
        r = evaluate(arm, chunks, gold, queries, floor)
        if arm is BASELINE:
            base_scores = r["dev_scores"]
        results[arm.name] = {"arm": arm.__dict__, "floor": floor,
                             "per_question": r["per_question"],
                             "summary": summarise(r["per_question"])}
        dp = results[arm.name]["summary"].get("dev/planner", {})
        print(f"{arm.name:24} floor={floor:7.2f} dev/planner top@5={dp.get('top', 0):.3f} "
              f"evidence={dp.get('evidence', 0):.3f} ({time.perf_counter() - t0:.0f}s)", flush=True)

    text = report(results, gold)
    print("\n" + text)
    OUT.mkdir(exist_ok=True)
    stem = f"retrieval-passages{'-' + args.tag if args.tag else ''}"
    (OUT / f"{stem}.json").write_text(json.dumps(
        {"warnings": warn, "results": results,
         "gold": {k: {q: v["labels"] for q, v in qs.items()} for k, qs in gold.items()}},
        indent=1, default=str).replace("-Infinity", "null"))
    (OUT / f"{stem}.md").write_text(text + "\n")
    print(f"\nwrote {OUT / stem}.json and .md")


if __name__ == "__main__":
    main()

"""Build the HTML documentation site (docs/site/) from the Markdown docs.

    uv run python docs/build_site.py

* docs/site_src/start.html is the hand-written "Start here" page (the mental model);
  its worked example is generated from a saved evaluation trace (EXAMPLE below).
* Every Markdown doc is rendered into the same template: navigation, an on-page table of
  contents, previous/next links. Links between docs and images are rewritten; links to
  source files become plain code text (the site has no source browser).
* Self-contained: no JavaScript libraries, fonts or CDNs. The API serves the result at
  /guide/, and the files can be opened directly from disk.
* Deterministic: the same sources give the same bytes, so CI can check that the committed
  site is up to date.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path

from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin

DOCS = Path(__file__).resolve().parent
ROOT = DOCS.parent
SRC, OUT = DOCS / "site_src", DOCS / "site"

# The current evaluation run: the start page's numbers and its worked example (q01) come
# from this file, its human read (<run>.human.json). The throughput card is the load test (static text).
EXAMPLE = ROOT / "eval" / "results" / "agent-quotes-2.json"
EXAMPLE_ID = "q01"

# (group, file, page, title)
PAGES = [
    ("Start", None, "index.html", "Start here"),
    ("Use", ROOT / "README.md", "overview.html", "Overview & results"),
    ("Use", DOCS / "USER_GUIDE.md", "user-guide.html", "User guide"),
    ("Understand", DOCS / "TECHNICAL_SPEC.md", "technical-spec.html", "Technical specification"),
    ("Understand", DOCS / "DESIGN.md", "design.html", "Design"),
    ("Understand", DOCS / "DECISIONS.md", "decisions.html", "Design decisions"),
    ("Understand", DOCS / "TECHNOLOGIES.md", "technologies.html", "Technologies & trade-offs"),
    ("Evidence", DOCS / "RESULTS.md", "results.html", "Detailed results"),
    ("Evidence", DOCS / "EVAL_JOURNAL.md", "eval-journal.html", "Eval journal"),
    ("Evidence", DOCS / "LOADTEST.md", "loadtest.html", "Load test"),
    ("Evidence", DOCS / "REVIEW.md", "review.html", "External review"),
]
MD_TO_PAGE = {f.name: page for _, f, page, _ in PAGES if f}

md = (MarkdownIt("commonmark", {"html": True, "typographer": False})
      .enable("table").enable("strikethrough")
      .use(anchors_plugin, min_level=2, max_level=3, permalink=True, permalinkSymbol="#",
           permalinkBefore=False))


def rewrite_links(body: str) -> str:
    def href(m: re.Match) -> str:
        target, inner = m.group(1), m.group(2)
        if target.startswith(("http://", "https://", "mailto:", "#")):
            return m.group(0)
        path, _, frag = target.partition("#")
        page = MD_TO_PAGE.get(Path(path).name) if path.endswith(".md") else None
        if page:
            return f'<a href="{page}{"#" + frag if frag else ""}">{inner}</a>'
        if path.rstrip("/").startswith(("localhost", "127.0.0.1")):
            return m.group(0)
        return inner if "<code>" in inner else f"<code>{inner}</code>"  # a source file

    body = re.sub(r'<a href="([^"]+)">(.*?)</a>', href, body, flags=re.S)

    def img(m: re.Match) -> str:
        src = next((p for p in ((DOCS / m.group(1)).resolve(), (ROOT / m.group(1)).resolve())
                    if p.exists()), None)
        if src:
            (OUT / "img").mkdir(exist_ok=True)
            shutil.copy(src, OUT / "img" / src.name)
            return f'<img src="img/{src.name}"'
        return m.group(0)

    body = re.sub(r'<img src="((?:\.\./|\./)?[^"]+\.png)"', img, body)
    return re.sub(r"<table>(.*?)</table>", r'<div class="table-wrap"><table>\1</table></div>',
                  body, flags=re.S)


def toc(body: str) -> str:
    items = re.findall(r'<h([23]) id="([^"]+)"[^>]*>(.*?)</h[23]>', body, flags=re.S)
    links = [f'<a class="h{lvl}" href="#{i}">{re.sub(r"<[^>]+>|#$", "", t).strip()}</a>'
             for lvl, i, t in items]
    return '<div class="title">On this page</div>' + "".join(links) if links else ""


GROUP_ICONS = {
    "Use": ("img/icon-use.svg", "Use section"),
    "Understand": ("img/icon-understand.svg", "Understand section"),
    "Evidence": ("img/icon-eval.svg", "Evidence section"),
}


def nav(active: str) -> str:
    out, group = [], None
    for g, _, page, title in PAGES:
        if g != group:
            ico = GROUP_ICONS.get(g)
            prefix = (f'<img class="nav-ico" src="{ico[0]}" alt="{ico[1]}" width="16" height="16">'
                      if ico else "")
            out.append(f'<div class="group">{prefix}{g}</div>')
            group = g
        cls = ' class="active"' if page == active else ""
        out.append(f'<a href="{page}"{cls}>{title}</a>')
    return "".join(out)


def pager(i: int) -> str:
    prev_ = PAGES[i - 1] if i > 0 else None
    next_ = PAGES[i + 1] if i + 1 < len(PAGES) else None
    a = (f'<a class="prev" href="{prev_[2]}"><small>← Previous</small>{prev_[3]}</a>'
         if prev_ else "<span></span>")
    b = (f'<a class="next" href="{next_[2]}"><small>Next →</small>{next_[3]}</a>'
         if next_ else "<span></span>")
    return f'<div class="pager">{a}{b}</div>'


TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · EU AI Act assistant</title>
<link rel="stylesheet" href="style.css">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>⚖️</text></svg>">
</head><body>
<header class="top"><button id="menu" aria-label="Menu">☰</button>
<a class="brand" href="index.html">⚖️ EU AI Act <span>assistant</span></a>
<span class="tag">LangGraph · local LLM · docs</span><span class="spacer"></span></header>
<div class="layout">
<nav class="side" id="side">{nav}</nav>
<main><article>{body}{pager}</article></main>
<aside class="toc">{toc}</aside>
</div>
<script>document.getElementById('menu').onclick=()=>document.getElementById('side').classList.toggle('open');</script>
</body></html>
"""

KIND = {"guard": "llm", "planner": "llm", "synthesizer": "llm", "verifier": "llm"}
WHAT = {
    "guard": "In scope: about the AI Act. Work can start.",
    "synthesizer": "Writes the answer from {n} labelled evidence blocks, citing each statement.",
}


def timeline(run: Path, qid: str) -> tuple[str, str]:
    data = json.loads(run.read_text())
    row = next(r for r in data["rows"] if r["id"] == qid)
    started = data.get("meta", {}).get("started_at", "")[:16].replace("T", " ")
    steps, t, i = [], 0.0, 0
    trace = row["trace"]
    while i < len(trace):
        e = trace[i]
        d = e.get("detail") or {}
        node = e["node"]
        if e["graph"] == "rag" or node == "run_subtask":
            # one step for the parallel research phase
            j = i
            while j < len(trace) and (trace[j]["graph"] == "rag" or trace[j]["node"] == "run_subtask"):
                j += 1
            seg = trace[i:j]
            subs = [x for x in seg if x["node"] == "run_subtask"]
            secs = max((x["ms"] for x in subs), default=0) / 1000
            tops = [x for x in seg if x["node"] == "rerank"]
            linked = sorted({a for x in seg if x["node"] == "link_amendments"
                             for a in (x.get("detail") or {}).get("amendments", [])})
            tools = [x for x in subs if (x.get("detail") or {}).get("kind") in ("fine", "deadline")]
            parts = []
            if tops:
                top = (tops[0].get("detail") or {}).get("top", [])[:2]
                parts.append("search: best passages " + ", ".join(f"{c} (score {s:.1f})" for c, s in top))
            if linked:
                parts.append("amendments attached: " + ", ".join(linked))
            if tools:
                parts.append(f"{len(tools)} calculator call(s), exact, a few milliseconds")
            steps.append(("", f"⚙️ Research and calculations (in parallel, {len(subs)} subtasks)",
                          html.escape("; ".join(parts)) + ".", secs, t))
            t += secs
            i = j
            continue
        secs = e["ms"] / 1000
        if node == "planner":
            subs = d.get("subtasks", [])
            label = html.escape("; ".join(
                f"search “{s.get('query')}”" if s["kind"] == "search" else
                f"{s['kind']} ({s.get('obligation') or s.get('violation_type')}"
                + (f", {s.get('company_size')}, €{s['annual_turnover_eur']:,.0f}" if s.get("annual_turnover_eur") else "")
                + ")" for s in subs))
            text = ("Replans with: " if d.get("replan") else f"Plans {len(subs)} subtasks: ") + label + "."
            title = "🧭 planner" + (" (second round)" if d.get("replan") else "")
        elif node == "verifier":
            act = d.get("action") or ("accept" if d.get("grounded") else "revise")
            text = (f"Decision: <b>{act}</b>. Citations valid, tool figures present"
                    + (", all claims supported." if d.get("grounded") else
                       f"; problem: {html.escape(d.get('missing_evidence') or '; '.join(d.get('unsupported_claims') or []))[:160]}"))
            title = "🔍 verifier"
        elif node == "synthesizer":
            title, text = "📝 synthesizer", WHAT["synthesizer"].format(n=len(row.get("evidence_labels") or []) or "the")
            if d.get("mode") == "claims":
                text += (f" It wrote {d['claims']} claims, each with a quote; code found "
                         f"{d['quotes_found']} of the {d['claims']} quotes in their sources.")
        elif node == "guard":
            title, text = "🛡️ guard", WHAT["guard"]
            if secs > 2:  # first question of a run: the model is still being loaded
                text += f" ({secs:.1f} s because this was the first question of the run and the model was still loading; usually about 0.5 s.)"
        else:
            title, text = node, ""
        steps.append((KIND.get(node, ""), title, text, secs, t))
        t += secs
        i += 1
    out = "\n".join(
        f'<div class="step {k}"><div class="t">t = {t0:4.1f} s · {s:.1f} s</div><h4>{title}</h4><p>{text}</p></div>'
        for k, title, text, s, t0 in steps)
    human = {}
    hpath = run.with_suffix(".human.json")
    if hpath.exists():
        human = json.loads(hpath.read_text())["verdicts"].get(qid, {})
    verdict = (f'<p class="meta">Human read: <b>{human["verdict"]}</b>. {html.escape(human["note"])}</p>'
               if human else "")
    out += (f'\n<div class="step"><div class="t">t = {t:.1f} s</div><h4>✅ Answer</h4>'
            f'<p>{row["llm_calls"]} LLM calls and {row["completion_tokens"]} output tokens in '
            f'total. The answer, as returned:</p>'
            f'<blockquote>{md.render(row["answer"])}</blockquote>{verdict}</div>')
    return out, started or run.stem


def facts() -> dict[str, str]:
    summary = json.loads(EXAMPLE.with_suffix(".rescored.json").read_text())["summary"]
    human = json.loads(EXAMPLE.with_suffix(".human.json").read_text())["summary"]
    n = summary["n_in_scope"]
    return {"FULLY_CORRECT": f"{summary['fully_correct_n']} / {n}",
            "HUMAN": f"{human['correct']} / {n}",
            "P50": f"{summary['latency_p50_s']:.0f} s",
            "UNGROUNDED": f"{round(summary['ungrounded_rate'] * n)} / {n}",
            "INVALID": f"{round(summary['invalid_citation_rate'] * n)} / {n}"}


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copy(SRC / "style.css", OUT / "style.css")
    src_img = SRC / "img"
    if src_img.is_dir():
        (OUT / "img").mkdir(exist_ok=True)
        for asset in sorted(src_img.iterdir()):
            if asset.is_file():
                shutil.copy(asset, OUT / "img" / asset.name)
    for i, (_, src, page, title) in enumerate(PAGES):
        if src is None:
            body = (SRC / "start.html").read_text()
            tl, when = timeline(EXAMPLE, EXAMPLE_ID)
            for k, v in {**facts(), "TIMELINE": tl, "EXAMPLE_RUN": when}.items():
                body = body.replace("{{" + k + "}}", v)
        else:
            text = src.read_text()
            if src.name == "README.md":  # paths in the README are relative to the root
                text = re.sub(r"\]\(docs/", "](", text)
            body = rewrite_links(md.render(text))
        (OUT / page).write_text(TEMPLATE.format(
            title=html.escape(title), nav=nav(page), body=body,
            pager=pager(i), toc=toc(body)))
    print(f"wrote {len(PAGES)} pages to {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()

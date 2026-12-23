"""Saved-run compatibility, including partial runs and the original label-only format."""

import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import httpx
import yaml
from pydantic import SecretStr

from aiact.scoring import score_row


def _score(id_, answer):
    rubric = Path(__file__).parents[1] / "eval/questions.yaml"
    q = next(q for q in yaml.safe_load(rubric.read_text())["questions"] if q["id"] == id_)
    return score_row(q, answer, [], [], None, True)


def test_three_distinct_prohibited_practices():
    social = "Social scoring based on predicted characteristics."
    assert _score("q02", social)["facts"] == 1 / 3
    three = social + " Subliminal techniques causing harm. Exploiting vulnerabilities due to age."
    assert _score("q02", three)["fully_correct"]
    wrong = three + " Social scoring leading to the localisation or identification of a person suspected of a crime."
    assert _score("q02", wrong)["contradictions"]


def test_fine_overview_identifies_the_missing_facts_in_plain_words():
    tiers = "EUR 35m or 7% and EUR 15m or 3% of worldwide turnover."
    assert not _score("q16", tiers)["fully_correct"]
    assert _score("q16", tiers + " We need the specific breach committed and company size.")["fully_correct"]
    assert not _score("q16", "We need your specific breach, size and turnover.")["fully_correct"]

def test_aggregate_scores_available_rows_and_checks_refusals(tmp_path):
    old = {"summary": {}, "rows": [{"id": "q1", "category": "lookup", "facts": 1.0}]}
    new = {"summary": {}, "rows": [
        {"id": "q1", "category": "lookup", "fully_correct": True},
        {"id": "q2", "category": "out_of_scope", "fully_correct": True, "guard_ok": False},
    ]}
    for name, run in (("old", old), ("new", new), ("retrieval", {"retrieval": {}})):
        (tmp_path / f"{name}.json").write_text(json.dumps(run))
    script = Path(__file__).parents[1] / "eval" / "aggregate_runs.py"
    report = subprocess.check_output([sys.executable, script, f"sample={tmp_path}/*.json"], text=True)
    assert "sample (n=2)" in report
    assert "| q1 | 1/1 |" in report
    assert "| q2 | 0/1 ⚠ |" in report


def test_aggregate_skips_rescored_runs(tmp_path):
    run = {'summary': {}, 'rows': [{'id': 'q1', 'category': 'lookup', 'fully_correct': True}]}
    for name in ['run.json', 'run.rescored.json']:
        (tmp_path / name).write_text(json.dumps(run))
    script = Path(__file__).parents[1] / 'eval/aggregate_runs.py'
    report = subprocess.check_output([sys.executable, script, f'A={tmp_path}/*.json'], text=True)
    assert 'A (n=1)' in report


def test_paired_report_and_provenance(tmp_path):
    script = Path(__file__).parents[1] / 'eval/aggregate_runs.py'
    def save(name, passed, sha='same'):
        run = {'meta': {'questions_file': 'heldout.yaml', 'questions_sha256': sha},
               'summary': {}, 'rows': [
                   {'id': f'h{i:02}', 'category': 'lookup', 'fully_correct': passed,
                    'stratum': 'paraphrase' if i < 4 else 'novel'} for i in range(1, 7)]}
        (tmp_path / f'{name}.json').write_text(json.dumps(run))
    save('a', False)
    save('b', True)
    cmd = [sys.executable, script, f'A={tmp_path}/a.json', f'B={tmp_path}/b.json']
    report = subprocess.check_output(cmd, text=True)
    assert 'paired B - A' in report
    assert '95% CI [1.000, 1.000]' in report
    assert 'sign-test p=0.03125' in report
    assert 'paraphrase' in report and 'novel' in report
    assert 'flipped: h01, h02, h03, h04, h05, h06' in report
    save('b', True, 'different')
    failed = subprocess.run(cmd, text=True, capture_output=True)
    assert failed.returncode != 0 and 'rescore' in failed.stderr.lower()
    save('b', True, None)
    failed = subprocess.run(cmd, text=True, capture_output=True)
    assert failed.returncode != 0 and 'rescore' in failed.stderr.lower()


def test_paired_report_separates_refusals_from_in_scope_questions(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / 'eval'))
    import aggregate_runs as agg

    def run(refused):
        return {'meta': {'questions_sha256': 'same'}, 'rows': [
            {'id': 'q1', 'category': 'lookup', 'fully_correct': True},
            {'id': 'q2', 'category': 'out_of_scope', 'guard_ok': refused},
        ]}

    report = agg.paired_reports({'G': [run(True)], 'H': [run(False)]})
    assert any('all: paired H - G: n=2, delta=-0.500' in line for line in report)
    assert any('in_scope: paired H - G: n=1, delta=0.000, 95% CI [0.000, 0.000]' in line
               for line in report)


def test_paired_statistics_use_questions_not_individual_runs(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / 'eval'))
    import aggregate_runs as agg
    runs = [{'rows': [{'id': 'q1', 'category': 'lookup', 'fully_correct': value}]} for value in [True, False]]
    rates, _ = agg.pass_rates(runs)
    assert rates == {'q1': .5}
    summary = agg.paired_summary({'q1': 0, 'q2': 1}, {'q1': 1, 'q2': 0}, ['q1', 'q2'])
    assert 'delta=0.000' in summary and '95% CI [-1.000, 1.000]' in summary
    assert 'sign-test p=1;' in summary
    assert 'flipped: none' in agg.paired_summary(rates, rates, ['q1'])


def test_provenance_openai_records_engine_and_omits_secrets(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "eval"))
    import run_eval

    from aiact.config import Settings

    s = Settings(
        _env_file=None,
        llm_backend="openai",
        openai_base_url="http://vllm.local:8000/v1/",
        openai_model="Qwen/Qwen3.5-9B",
        openai_api_key=SecretStr("super-secret-openai-key"),
        runtime_config_token=SecretStr("super-secret-rc-token"),
    )
    monkeypatch.setattr(run_eval, "get_settings", lambda: s)
    monkeypatch.setenv("EVAL_ENGINE", "vllm")
    monkeypatch.setenv("EVAL_PRECISION", "bf16")
    monkeypatch.setenv("EVAL_MODEL_REV", "deadbeef1234")

    seen_calls = []

    class FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def json(self):
            return self._payload

    def fake_get(url, headers=None, timeout=None):
        seen_calls.append((url, headers, timeout))
        if url.endswith("/version"):
            return FakeResp({"version": "0.19.0"})
        if url.endswith("/v1/models"):
            return FakeResp({"data": [{"id": "Qwen/Qwen3.5-9B", "max_model_len": 8192}]})
        raise AssertionError(f"unexpected url: {url}")

    monkeypatch.setattr(httpx, "get", fake_get)
    meta = run_eval.provenance(datetime(2026, 12, 10, 12, 0, 0).astimezone())

    assert meta["backend"] == "openai"
    assert meta["model_id"] == "Qwen/Qwen3.5-9B"
    assert meta["engine"] == "vllm"
    assert meta["engine_version"] == "0.19.0"
    assert meta["served_model_id"] == "Qwen/Qwen3.5-9B"
    assert meta["max_model_len"] == 8192
    assert meta["precision"] == "bf16"
    assert meta["model_revision"] == "deadbeef1234"
    assert "openai_api_key" not in meta["settings"]
    assert "runtime_config_token" not in meta["settings"]
    serialized = json.dumps(meta)
    assert "super-secret-openai-key" not in serialized
    assert "super-secret-rc-token" not in serialized
    assert [u for u, _, _ in seen_calls] == [
        "http://vllm.local:8000/version",
        "http://vllm.local:8000/v1/models",
    ]
    assert all(h["User-Agent"] == "eval-client/1.0" and t == 5 for _, h, t in seen_calls)


def test_aggregate_rejects_mixed_backends(tmp_path):
    script = Path(__file__).parents[1] / "eval" / "aggregate_runs.py"

    def save(name: str, backend: str, model_id: str, precision: str | None = None):
        run = {
            "meta": {
                "questions_file": "questions.yaml",
                "questions_sha256": "same-sha",
                "backend": backend,
                "model_id": model_id,
                **({"precision": precision} if precision else {}),
            },
            "summary": {"fully_correct_n": 1},
            "rows": [{"id": "q01", "category": "lookup", "fully_correct": True}],
        }
        (tmp_path / f"{name}.json").write_text(json.dumps(run))

    save("ollama", "ollama", "qwen3.5:9b")
    save("vllm", "openai", "Qwen/Qwen3.5-9B", "bf16")

    # Mixing within one group fails.
    mixed_group = subprocess.run(
        [sys.executable, script, f"A={tmp_path}/*.json"], text=True, capture_output=True
    )
    assert mixed_group.returncode != 0
    assert "mixed" in mixed_group.stderr.lower()

    # Comparing Ollama vs OpenAI across two groups fails without opt-in.
    paired_cmd = [
        sys.executable, script, f"O={tmp_path}/ollama.json", f"V={tmp_path}/vllm.json"
    ]
    mixed_pair = subprocess.run(paired_cmd, text=True, capture_output=True)
    assert mixed_pair.returncode != 0
    assert "mixed" in mixed_pair.stderr.lower()

    # Opting in succeeds.
    allowed = subprocess.run(
        [sys.executable, script, "--allow-mixed-backend",
         f"O={tmp_path}/ollama.json", f"V={tmp_path}/vllm.json"],
        text=True, capture_output=True,
    )
    assert allowed.returncode == 0, allowed.stderr
    assert "paired V - O" in allowed.stdout


def test_saved_scores_belong_to_their_raw_runs(monkeypatch):
    """A committed *.rescored.json holds scores only and names the raw run by hash."""
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "eval"))
    from run_eval import SCORE_FIELDS

    results = Path(__file__).parents[1] / "eval" / "results"
    files = sorted(p for p in results.rglob("*.rescored.json")
                   if "ab-step7" not in p.parts)  # local only, not committed
    assert files
    for path in files:
        run = json.loads(path.read_text())
        raw = path.with_name(path.name.replace(".rescored.json", ".json"))
        assert run["meta"]["raw_sha256"] == hashlib.sha256(raw.read_bytes()).hexdigest(), path.name
        assert {k for row in run["rows"] for k in row} <= set(SCORE_FIELDS), path.name

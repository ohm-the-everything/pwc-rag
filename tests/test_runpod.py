"""Exercise the real shell functions with a fake gql queue; never contact RunPod."""

import json
import os
import shlex
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / 'scripts/runpod.sh'
AB_SCRIPT = Path(__file__).parents[1] / 'scripts/ab_run.sh'


def run_fake(tmp_path, replies, command, extra='', env=None):
    queue = tmp_path / 'queue.json'
    queue.write_text(json.dumps(replies))
    fake = tmp_path / 'fake.py'
    fake.write_text('''import json, sys
from pathlib import Path
p = Path(sys.argv[1])
queue = json.loads(p.read_text())
if not queue:
    sys.exit(99)
reply = queue.pop(0)
p.write_text(json.dumps(queue))
assert reply['query'] in sys.argv[2], (reply, sys.argv[2])
if reply.get('exit'):
    sys.exit(reply['exit'])
print(json.dumps(reply['body']))
''')
    # Load definitions only: exclude CLI dispatch so fake gql is installed first.
    definitions = SCRIPT.read_text().split('\ncase "${1:-}" in\n')[0]
    harness = tmp_path / 'harness.sh'
    harness.write_text(definitions + '''
gql() { python3 "$FAKE" "$QUEUE" "$1"; }
sleep() { :; }
''' + extra + '\n' + command)
    key = tmp_path / 'key'
    key.write_text('test-only-key')
    marker = tmp_path / 'current_pod'
    marker.write_text('pod1')
    result = subprocess.run(['bash', str(harness)], env={**os.environ, **(env or {}),
        'RUNPOD_KEY_FILE': str(key), 'STATE_DIR': str(tmp_path),
        'FAKE': str(fake), 'QUEUE': str(queue)}, capture_output=True, text=True, timeout=10)
    return result, json.loads(queue.read_text()), marker


def listing(pods):
    return {'query': 'pods', 'body': {'data': {'myself': {'pods': [{'id': p} for p in pods]}}}}


def test_down_retries_failures_and_requires_confirmed_empty_list(tmp_path):
    replies = [
        {'query': 'pods', 'exit': 7},
        {'query': 'pods', 'body': {'errors': [{'message': 'try later'}]}},
        {'query': 'pods', 'body': {'data': {'myself': {'pods': None}}}},
        listing(['pod1']),
        {'query': 'podTerminate', 'body': {'errors': [{'message': 'not terminated'}]}},
        listing(['pod1']),
        {'query': 'podTerminate', 'exit': 7},
        listing(['pod1']),
        {'query': 'podTerminate', 'body': {'data': {'podTerminate': None}}},
        listing([]),
    ]
    result, remaining, marker = run_fake(tmp_path, replies, 'cmd_down; echo STOPPED')
    assert result.returncode == 0, result.stderr
    assert not remaining and not marker.exists()
    assert result.stdout.count('terminated pod1') == 1
    assert 'STOPPED' in result.stdout


def test_watchdog_does_not_read_error_as_no_pods(tmp_path):
    replies = [
        {'query': 'clientBalance', 'body': {'data': {'myself': {'clientBalance': 20}}}},
        {'query': 'pods', 'body': {'errors': [{'message': 'unavailable'}]}},
        {'query': 'pods', 'body': {'data': {'myself': {'clientBalance': 0, 'pods': [{'id': 'pod1'}]}}}},
        listing(['pod1']),
        {'query': 'podTerminate', 'body': {'data': {'podTerminate': None}}}, listing([]),
    ]
    # First date is the start, every later date is >10 minutes, below the time limit.
    extra = '''date() {
  if [ ! -e "$STATE_DIR/clock" ]; then touch "$STATE_DIR/clock"; echo 0; else echo 700; fi
}'''
    result, remaining, _ = run_fake(tmp_path, replies, 'cmd_watchdog 5 1000', extra)
    assert result.returncode == 0, result.stderr
    assert not remaining and 'STOPPED' in result.stdout
    assert 'no pods; watchdog exits' not in result.stdout


def test_watchdog_time_limit_survives_transport_failure(tmp_path):
    replies = [
        {'query': 'clientBalance', 'exit': 7},
        listing(['pod1']),
        {'query': 'podTerminate', 'body': {'data': {'podTerminate': None}}}, listing([]),
    ]
    result, remaining, _ = run_fake(tmp_path, replies, 'cmd_watchdog 5 0')
    assert result.returncode == 0, result.stderr
    assert not remaining and 'STOPPED' in result.stdout


def test_gql_key_is_not_in_curl_arguments(tmp_path):
    recorder = tmp_path / 'record.py'
    recorder.write_text('''import json, os, sys
from pathlib import Path
Path(os.environ['CAPTURE']).write_text(json.dumps({'argv': sys.argv[1:], 'stdin': sys.stdin.read()}))
print('{"data":{"myself":{"pods":[]}}}')
''')
    key = tmp_path / 'key'
    key.write_text('fake-secret-for-argv-test')
    harness = tmp_path / 'header.sh'
    harness.write_text(SCRIPT.read_text().split('\ncase "${1:-}" in\n')[0] + '''
curl() { python3 "$RECORDER" "$@"; }
gql '{ myself { pods { id } } }'
''')
    capture = tmp_path / 'capture.json'
    subprocess.run(['bash', str(harness)], env={**os.environ, 'RUNPOD_KEY_FILE': str(key),
        'RECORDER': str(recorder), 'CAPTURE': str(capture)}, check=True, capture_output=True, timeout=5)
    observed = json.loads(capture.read_text())
    assert key.read_text() not in ' '.join(observed['argv'])
    assert 'Authorization: Bearer ' + key.read_text() in observed['stdin']


def test_watchdog_time_limit_is_checked_after_failed_poll(tmp_path):
    replies = [
        {'query': 'clientBalance', 'body': {'data': {'myself': {'clientBalance': 20}}}},
        {'query': 'pods', 'exit': 7}, listing([]),
    ]
    extra = '''date() {
  local n=0
  if [ -e "$STATE_DIR/clock" ]; then n=$(cat "$STATE_DIR/clock"); fi
  echo "$((n + 1))" > "$STATE_DIR/clock"
  echo "$n"
}'''
    result, remaining, _ = run_fake(tmp_path, replies, 'cmd_watchdog 5 2', extra)
    assert result.returncode == 0, result.stderr
    assert not remaining and 'STOPPED: time limit' in result.stdout


def test_ab_run_arm_env_step8(tmp_path):
    text = AB_SCRIPT.read_text()
    start = text.index('arm_env() {')
    arm_env_fn = text[start:text.index('\n}\n', start) + 3]
    harness = tmp_path / 'arm_env.sh'
    harness.write_text(arm_env_fn + '''
ROOT=/repo IDX=/idx
for arm in F G H I; do
  echo "$arm=$(arm_env "$arm")"
done
F_IDX=/fidx
echo "F_WITH_IDX=$(arm_env F)"
''')
    result = subprocess.run(['bash', str(harness)], capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    lines = dict(line.split('=', 1) for line in result.stdout.strip().splitlines())
    assert lines['F'] == 'EVAL_ROOT=/repo/../pwc-rag-final QDRANT_PATH=/idx'
    assert lines['F_WITH_IDX'] == 'EVAL_ROOT=/repo/../pwc-rag-final QDRANT_PATH=/fidx'
    assert lines['G'] == 'QDRANT_PATH=/idx'
    assert lines['H'] == 'QDRANT_PATH=/idx EVAL_MODE=baseline'
    assert lines['I'] == 'QDRANT_PATH=/idx EVIDENCE_BUDGET_BY_MODE=true'


def test_cmd_eval_passes_eval_mode(tmp_path):
    (tmp_path / 'eval' / 'results').mkdir(parents=True)
    (tmp_path / 'eval' / 'questions.yaml').write_text('as_of: "2026-01-01"\nquestions: []\n')
    pods_reply = {'query': 'pods', 'body': {'data': {'myself': {'pods': [
        {'id': 'pod1', 'machine': {'gpuDisplayName': 'RTX 4090'}}]}}}}
    extra = '''
export EVAL_ROOT="$STATE_DIR"
export EVAL_MODE=baseline
uv() {
  echo "$*" > "$STATE_DIR/uv_args"
  cat > "$STATE_DIR/eval/results/baseline-ab-h-free-text-r1.json" <<'JSON'
{"meta": {}, "summary": {"fully_correct_n": 1, "n_in_scope": 2, "errors": 0}}
JSON
}
'''
    result, remaining, _ = run_fake(tmp_path, [pods_reply], 'cmd_eval pod1 ab-h free-text 1 1 8', extra)
    assert result.returncode == 0, result.stderr
    assert not remaining
    uv_args = (tmp_path / 'uv_args').read_text().strip()
    assert uv_args == 'run python eval/run_eval.py baseline --free-text --concurrency 8 --tag ab-h-free-text-r1 --questions eval/questions.yaml'
    assert 'mode_ok=True' in result.stdout

    bad = run_fake(tmp_path, [], 'EVAL_MODE=invalid cmd_eval pod1 ab-h free-text 1 1 8')
    assert bad[0].returncode != 0
    assert 'EVAL_MODE must be agent or baseline' in bad[0].stderr


@pytest.mark.parametrize("overrides, backend, versions", [
    ({}, "auto", ["13.2", "13.3", "13.4", "13.5"]),
    ({"VLLM_STRUCTURED_BACKEND": "guidance", "VLLM_CUDA_VERSIONS": " 13.3, , 13.5, "},
     "guidance", ["13.3", "13.5"]),
    ({"VLLM_CUDA_VERSIONS": ""}, "auto", []),
    ({"VLLM_CUDA_VERSIONS": " , , "}, "auto", []),
    ({"VLLM_CUDA_VERSIONS": "12.2,12.8", "VLLM_ENABLE_CUDA_COMPATIBILITY": "1"},
     "auto", ["12.2", "12.8"]),
])
def test_up_vllm_graphql_payload(tmp_path, monkeypatch, overrides, backend, versions):
    for name in ("VLLM_CUDA_VERSIONS", "VLLM_ENABLE_CUDA_COMPATIBILITY", "VLLM_STRUCTURED_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    captured = tmp_path / 'query.txt'
    extra = f'''
gql() {{
  printf '%s' "$1" > "{captured}"
  echo '{{"data":{{"podFindAndDeployOnDemand":{{"id":"vllm1","costPerHr":5.29,"machine":{{"gpuDisplayName":"NVIDIA H200"}}}}}}}}'
}}
'''
    result, _, marker = run_fake(
        tmp_path, [], 'cmd_up; echo "URL=$(url vllm1)"', extra,
        env={'BACKEND': 'vllm', 'GPUS': 'SECURE:NVIDIA H200', **overrides},
    )
    assert result.returncode == 0, result.stderr
    assert marker.read_text().strip() == 'vllm1'
    assert 'URL=https://vllm1-8000.proxy.runpod.net' in result.stdout
    q = captured.read_text()
    assert 'cloudType: SECURE' in q and 'gpuTypeId: "NVIDIA H200"' in q
    assert 'imageName: "vllm/vllm-openai:v0.35.0"' in q
    assert 'ports: "8000/http"' in q
    assert 'containerDiskInGb: 50' in q
    assert 'HF_HUB_ENABLE_HF_TRANSFER' in q
    if versions:
        assert f'allowedCudaVersions: {json.dumps(versions)}' in q
    else:
        assert 'allowedCudaVersions' not in q
    compat = '{key:"VLLM_ENABLE_CUDA_COMPATIBILITY",value:"1"}'
    assert (compat in q) == ('VLLM_ENABLE_CUDA_COMPATIBILITY' in overrides)
    # Decode the GraphQL string, then simulate RunPod splitting dockerArgs into cmd.
    args, _ = json.JSONDecoder().raw_decode(q.split('dockerArgs: ', 1)[1])
    assert '"' not in args and "'" not in args
    argv = shlex.split(args)
    assert argv[:2] == ['--model', 'Qwen/Qwen3.5-9B']
    assert argv[argv.index('--max-model-len') + 1] == '8192'
    assert '--language-model-only' in argv
    assert '--structured-outputs-config' not in argv
    assert argv[argv.index('--structured-outputs-config.backend') + 1] == backend


@pytest.mark.parametrize('versions', ['13.3,13.4', ''])
def test_up_vllm_no_capacity_reports_active_filter(tmp_path, versions):
    replies = [{'query': 'podFindAndDeployOnDemand', 'body': {'errors': [{'message': 'no capacity'}]}}]
    result, remaining, marker = run_fake(tmp_path, replies, 'cmd_up', env={
        'BACKEND': 'vllm', 'GPUS': 'SECURE:NVIDIA H200', 'VLLM_CUDA_VERSIONS': versions,
    })
    assert result.returncode == 1 and not remaining
    assert marker.read_text() == 'pod1'
    assert 'no capacity' in result.stderr and 'no GPU available' in result.stderr
    if versions:
        assert f'VLLM_CUDA_VERSIONS={versions}' in result.stderr
        assert "VLLM_CUDA_VERSIONS=''" in result.stderr
    else:
        assert 'VLLM_CUDA_VERSIONS' not in result.stderr


LOG_EVENT = 'data: {"ts":"t2","source":"container","line":"invalid argument"}\n'


def run_logs(tmp_path, stream, status, diagnostic='', lines=''):
    extra = r'''curl() {
  local header
  header=$(cat)
  [[ "$header" == "Authorization: Bearer test-only-key" ]] || return 90
  [[ "$*" != *"test-only-key"* && " $* " == *" -H @- "* ]] || return 91
  [[ "$*" == *"https://api.runpod.io/v2/pods/pod1/logs?tail=$TAIL" ]] || return 92
  [[ "$*" == *"-m 5"* && "$*" == *S* ]] || return 93
  printf '%s' "$STREAM"
  printf '%s' "$DIAGNOSTIC" >&2
  return "$STATUS"
}'''
    result, _, _ = run_fake(tmp_path, [], f'cmd_logs pod1 {lines}', extra, env={
        'STREAM': stream, 'STATUS': str(status), 'DIAGNOSTIC': diagnostic, 'TAIL': lines or '100',
    })
    assert 'test-only-key' not in result.stdout + result.stderr
    return result


@pytest.mark.parametrize('status', [0, 28])
def test_logs_reads_bounded_event_stream(tmp_path, status):
    stream = (
        'data: {"ts":"t1","source":"system","line":"starting"}\n\n'
        + LOG_EVENT
        + 'data: heartbeat\ndata: null\ndata: {"line":"incomplete"}\n'
        'data: {"ts":"t3","source":"system","line":"missing newline"}'
    )
    result = run_logs(tmp_path, stream, status, 'timed out' if status else '', lines='1')
    assert result.returncode == 0, result.stderr
    assert result.stdout == 't2 container invalid argument\n'
    assert result.stderr == ''


@pytest.mark.parametrize('stream', ['', 'data: {"ts":"cut off'])
def test_logs_empty_timeout(tmp_path, stream):
    result = run_logs(tmp_path, stream, 28, 'timed out')
    assert result.returncode == 1
    assert 'no pod logs received' in result.stderr
    assert 'timed out' not in result.stderr


@pytest.mark.parametrize('stream, status, diagnostic', [
    ('', 22, 'curl: (22) HTTP 401'),
    (LOG_EVENT, 56, 'curl: (56) connection reset'),
])
def test_logs_reports_curl_failure_even_after_output(tmp_path, stream, status, diagnostic):
    result = run_logs(tmp_path, stream, status, diagnostic)
    assert result.returncode == status
    assert diagnostic in result.stderr
    assert 'no pod logs received' not in result.stderr
    assert result.stdout == ('t2 container invalid argument\n' if stream else '')


@pytest.mark.parametrize('args', ['', '../pod', 'pod?x', 'pod1 0', 'pod1 -1', 'pod1 abc'])
def test_logs_rejects_invalid_args_before_curl(tmp_path, args):
    extra = 'curl() { touch "$STATE_DIR/called"; cat >/dev/null; }'
    result, _, _ = run_fake(tmp_path, [], f'cmd_logs {args}', extra)
    assert result.returncode == 1
    assert 'invalid pod id or line count' in result.stderr
    assert not (tmp_path / 'called').exists()


def test_ready_vllm_health_and_warmup(tmp_path):
    mock_curl = tmp_path / 'mock_curl.py'
    mock_curl.write_text('''import json, os, sys
args = sys.argv[1:]
url = next(a for a in args if a.startswith("http"))
if url.endswith("/health"):
    sys.exit(0)
if url.endswith("/version"):
    print(json.dumps({"version": "0.19.0"}))
elif url.endswith("/v1/models"):
    print(json.dumps({"data": [{"id": "Qwen/Qwen3.5-9B"}]}))
elif url.endswith("/v1/chat/completions"):
    content = os.environ["MOCK_WARMUP_CONTENT"]
    print(json.dumps({"choices": [{"message": {"content": content}}]}))
else:
    sys.exit(22)
''')
    extra = f'curl() {{ python3 "{mock_curl}" "$@"; }}'

    ok_res, _, _ = run_fake(
        tmp_path, [], 'cmd_ready pod1', extra,
        env={'BACKEND': 'vllm', 'MOCK_WARMUP_CONTENT': '{"in_scope": true}'},
    )
    assert ok_res.returncode == 0, ok_res.stderr
    assert 'https://pod1-8000.proxy.runpod.net' in ok_res.stdout

    think_res, _, _ = run_fake(
        tmp_path, [], 'cmd_ready pod1', extra,
        env={'BACKEND': 'vllm', 'MOCK_WARMUP_CONTENT': '<think>oops</think>{"in_scope": true}'},
    )
    assert think_res.returncode != 0

    bad_json_res, _, _ = run_fake(
        tmp_path, [], 'cmd_ready pod1', extra,
        env={'BACKEND': 'vllm', 'MOCK_WARMUP_CONTENT': 'not-json'},
    )
    assert bad_json_res.returncode != 0

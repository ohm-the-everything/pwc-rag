"""Exercise the real shell functions with a fake gql queue; never contact RunPod."""

import json
import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / 'scripts/runpod.sh'


def run_fake(tmp_path, replies, command, extra=''):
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
    result = subprocess.run(['bash', str(harness)], env={**os.environ,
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

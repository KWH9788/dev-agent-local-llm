"""Check the single simulated interview document, separately from model-written tests."""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

process = subprocess.Popen([sys.executable, '-u', '/work/app.py'], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

def call(method, key=None, body=None):
    headers = {'Content-Type': 'application/json'}
    if key is not None:
        headers['X-API-Key'] = key
    request = urllib.request.Request('http://127.0.0.1:8080/notes',
        data=json.dumps(body).encode() if body is not None else None, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=2) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)

def expect(actual, expected):
    assert actual == expected, f'Expected {expected!r}; got {actual!r}'

try:
    for _ in range(60):
        try:
            actual = call('GET', 'demo-key')
            break
        except (OSError, urllib.error.URLError):
            if process.poll() is not None:
                raise RuntimeError('app.py exited during startup')
            time.sleep(0.25)
    else:
        raise RuntimeError('app.py did not listen on 127.0.0.1:8080')
    expect(actual, (200, {'notes': []}))
    expect(call('POST', 'demo-key', {'title': '  메모  '}), (201, {'title': '메모'}))
    expect(call('POST', 'demo-key', {'title': 'a' * 100}), (201, {'title': 'a' * 100}))
    expect(call('POST', 'demo-key', {'title': ''}), (400, {}))
    expect(call('POST', 'demo-key', {'title': '   '}), (400, {}))
    expect(call('POST', 'demo-key', {'title': 'a' * 101}), (400, {}))
    expect(call('POST', None, {'title': '거부'}), (401, {}))
    expect(call('POST', 'wrong', {'title': '거부'}), (401, {}))
    expect(call('GET', None), (401, {}))
    expect(call('GET', 'wrong'), (401, {}))
    status, body = call('GET', 'demo-key')
    assert status == 200 and set(body) == {'notes'} and len(body['notes']) == 2
    assert set(body['notes']) == {'메모', 'a' * 100}
    print('PASS: one interview document; startup, normal, exception and direct API permission checks')
finally:
    process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
    errors = process.stderr.read(10000).decode(errors='replace')
    if errors:
        print('APP STDERR:', errors, file=sys.stderr)

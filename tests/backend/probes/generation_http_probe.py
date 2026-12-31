"""Exercise code generation through nginx with a local mock model."""
import io
import json
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

from dev_agent.engines.development.generation import code_model
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.wiring import wire

wire()

base = sys.argv[1].rstrip('/') + '/api/projects'


def request(path='', body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert body['model'] == code_model.MODEL
        document = json.loads(body['messages'][1]['content'])
        assert document['content']['requirements'][0]['id'] == 'REQ-001'
        files = {'app.py': 'VALUE = 1\n', 'test_app.py': 'import unittest\n', 'README.md': 'test'}
        payload = {'model': code_model.MODEL, 'choices': [{'message': {'content': json.dumps({'files': files})}, 'finish_reason': 'stop'}]}
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode())

    def log_message(self, *args):
        pass


if sys.argv[2] == 'serve':
    ThreadingHTTPServer(('127.0.0.1', 19092), Handler).serve_forever()
    raise SystemExit

project = next(item for item in request()['projects'] if item['title'] == 'HTTP 초안 보존 검증')
path = f"/{project['id']}"
if sys.argv[2] == 'write':
    server = ThreadingHTTPServer(('127.0.0.1', 19092), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        drafts = request(path + '/requirements')['drafts']
        latest, old = drafts[0], drafts[1]
        payload = {'request_id': str(uuid4()), 'document_id': old['id'], 'version': old['version']}
        try:
            request(path + '/generations', payload)
        except urllib.error.HTTPError as error:
            assert error.code == 409
        else:
            raise AssertionError('Older approval must not start generation')
        payload.update(request_id=str(uuid4()), document_id=latest['id'], version=latest['version'])
        row = request(path + '/generations', payload)
        assert row['status'] == 'pending'
        for _ in range(50):
            row = request(path + '/generations/' + payload['request_id'])
            if row['status'] != 'pending':
                break
            time.sleep(0.1)
        assert row['status'] == 'completed', row
        assert row['document_id'] == latest['id'] and row['document_version'] == latest['version']
        assert set(row['files']) == code_model.FILES
        metadata = {'check_id': str(uuid4()), 'generation_id': row['id'], 'project_id': project['id'],
                    'document_id': latest['id'], 'document_version': latest['version'],
                    'model': row['model'], 'sha256': row['files_sha256'], 'requirement_ids': ['REQ-001']}

        def record(evidence, exit_code):
            bundle = io.BytesIO()
            with tarfile.open(fileobj=bundle, mode='w') as archive:
                for name, content in {'metadata.json': json.dumps(evidence), 'test-exit-code.txt': str(exit_code),
                                      'test.log': 'Synthetic runner failure for persistence testing\n'}.items():
                    data = content.encode()
                    entry = tarfile.TarInfo(name)
                    entry.size = len(data)
                    archive.addfile(entry, io.BytesIO(data))
            return subprocess.run([sys.executable, '-m', 'dev_agent.engines.qa.verification.check_evidence'],
                                  input=bundle.getvalue(), capture_output=True, timeout=15)

        assert record({**metadata, 'document_version': latest['version'] - 1}, 1).returncode == 1
        assert record({**metadata, 'sha256': {}}, 1).returncode == 1
        for _ in range(2):
            saved = record(metadata, 1)
            assert saved.returncode == 0, saved.stderr
        assert record(metadata, 0).returncode == 1
        print('PASS runner evidence: exact generation, version and hashes, idempotent replay and conflicting result rejection')
        print('PASS HTTP code generation: approved version, background model response and stored files')
    finally:
        server.shutdown()
else:
    row = request(path + '/generations')['generations'][0]
    result = request(path + '/generations/' + row['id'])
    assert result['status'] == 'completed' and result['files']['app.py'] == 'VALUE = 1\n'
    with interview.connection() as db:
        checks = db.execute('SELECT exit_code, log FROM generated_check WHERE generation_id=%s', (row['id'],)).fetchall()
    assert checks == [{'exit_code': 1, 'log': 'Synthetic runner failure for persistence testing\n'}], checks
    print('PASS runner evidence: recorded failure survives container recreation')
    print('PASS HTTP code generation: result survives container recreation')

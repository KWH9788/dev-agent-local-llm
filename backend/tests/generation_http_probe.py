"""Exercise code generation through nginx with a local mock model."""
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

from dev_agent import code_model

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
        print('PASS HTTP code generation: approved version, background model response and stored files')
    finally:
        server.shutdown()
else:
    row = request(path + '/generations')['generations'][0]
    result = request(path + '/generations/' + row['id'])
    assert result['status'] == 'completed' and result['files']['app.py'] == 'VALUE = 1\n'
    print('PASS HTTP code generation: result survives container recreation')

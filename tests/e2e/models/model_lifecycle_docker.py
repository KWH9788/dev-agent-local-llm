"""Actual CPU Docker lifecycle; two simulated nodes per role, no GPU or customer data."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

if len(sys.argv) > 1 and sys.argv[1] == 'serve':
    role = sys.argv[2]
    model_id = 'Qwen/Qwen3.6-35B-A3B' if role == 'document' else 'Qwen/Qwen3-Coder-30B-A3B-Instruct'
    class Handler(BaseHTTPRequestHandler):
        def reply(self, value):
            raw = json.dumps(value).encode()
            self.send_response(200)
            self.send_header('Content-Type','application/json')
            self.end_headers()
            self.wfile.write(raw)
        def do_GET(self):
            self.reply({'data':[{'id':model_id}]} if self.path == '/v1/models' else {})
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if body['model'] != model_id:
                self.send_error(404)
                return
            self.reply({'model':model_id,'choices':[{'finish_reason':'stop','message':{
                'content':'READY' if role == 'document' else '{"ready":true}'}}]})
        def log_message(self, *args):
            pass
    ThreadingHTTPServer(('0.0.0.0',8000),Handler).serve_forever()
    raise SystemExit()

from dev_agent.engines.development.generation import code_model
from dev_agent.platform.models import model
from dev_agent.platform.models import model_manager

IMAGE = 'python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258'
probe = str(Path(__file__).resolve())
subprocess.run(['docker','image','inspect',IMAGE],check=True,stdout=subprocess.DEVNULL)
with tempfile.TemporaryDirectory(prefix='model-lifecycle-test-') as scratch:
    root = Path(scratch)
    fixture = root / 'probe.py'
    fixture.write_text(Path(probe).read_text())
    fixture.chmod(0o444)
    probe = str(fixture)
    roles = {}
    configs = []
    for role,port in (('document',19093),('code',19094)):
        nodes = []
        for node in ('head','worker'):
            directory = root / (role+'-'+node)
            directory.mkdir()
            service = {'init':True,'image':IMAGE,'user':'10001:10001','read_only':True,'cap_drop':['ALL'],
                'mem_limit':'128m','cpus':0.5,
                'volumes':[probe+':/probe.py:ro'], 'command':['python','/probe.py','serve',role]}
            if node == 'head':
                service['ports']=[f'127.0.0.1:{port}:8000']
            compose = directory / 'compose.yaml'
            raw = json.dumps({'services':{'model':service}}).encode()
            compose.write_bytes(raw)
            environment = directory / 'model.env'
            environment.write_text(f'COMPOSE_PROJECT_NAME=model-lifecycle-test-{role}-{node}-{os.getpid()}\n')
            spec = {'compose':str(compose),'environment':str(environment),'sha256':hashlib.sha256(raw).hexdigest()}
            nodes.append(spec)
            configs.append(spec)
        roles[role]={'url':f'http://127.0.0.1:{port}/v1','nodes':nodes}
    operations = model_manager.FixedModels({'roles':roles})
    manager = model_manager.Manager(operations,ready_timeout=30,poll_seconds=.2)
    token = 'synthetic-controller-token-'+'x'*32
    server = ThreadingHTTPServer(('127.0.0.1',0),model_manager.handler(manager,token))
    thread = threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    os.environ.update(MODEL_MANAGER_URL=f'http://127.0.0.1:{server.server_port}/v1',
        MODEL_MANAGER_ALLOWED_IP='127.0.0.1',MODEL_MANAGER_TOKEN=token,
        DOCUMENT_MODEL_URL=roles['document']['url'],DOCUMENT_MODEL_ALLOWED_IP='127.0.0.1',
        CODE_MODEL_URL=roles['code']['url'],CODE_MODEL_ALLOWED_IP='127.0.0.1')
    def state(role):
        records = []
        for node in roles[role]['nodes']:
            container = operations.run(node,operations.command(node)+['ps','-a','-q','model']).decode().strip()
            records.append(json.loads(subprocess.check_output(['docker','inspect',container]))[0]['State'])
        return records
    try:
        assert model.generate([{'role':'user','content':'synthetic READY probe'}]) == 'READY'
        assert all(item['Running'] for item in state('document'))
        assert code_model.request_json('synthetic JSON probe',{}) == {'ready':True}
        assert all(not item['Running'] for item in state('document'))
        first = state('code')
        assert all(item['Running'] for item in first)
        assert code_model.request_json('second synthetic JSON probe',{}) == {'ready':True}
        assert [item['StartedAt'] for item in state('code')] == [item['StartedAt'] for item in first]
        assert model.generate([{'role':'user','content':'synthetic READY probe'}]) == 'READY'
        assert all(item['Running'] for item in state('document'))
        assert all(not item['Running'] for item in state('code'))
        print('PASS: actual two-node CPU Docker lifecycle document -> code -> code reuse -> document, with exact-role HTTP inference')
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
        for node in configs:
            subprocess.run(operations.command(node)+['down','--volumes'],check=True)

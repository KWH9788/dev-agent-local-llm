"""Synthetic approved HTTP contract and deliberately incorrect application."""

from tests.unit.requirements.test_approval import ready_content

PLAN = {"schema_version": 2, "cases": [
    {"id": "REQ-001:1", "steps": [{"method": "GET", "path": "/notes", "headers": {"X-API-Key": "demo-key"},
        "body": None, "expected": {"status": 200, "content_type": "application/json", "format": "json", "body": {"notes": []}}}]},
    {"id": "REQ-001:2", "steps": [{"method": "POST", "path": "/notes", "headers": {"X-API-Key": "demo-key", "Content-Type": "application/json"},
        "body": {"title": ""}, "expected": {"status": 400, "content_type": "application/json", "format": "json", "body": {}}},
        {"method": "POST", "path": "/notes", "headers": {"X-API-Key": "demo-key", "Content-Type": "application/json"},
         "body": {"title": {"$sample_text": 101}}, "expected": {"status": 400, "content_type": "application/json", "format": "json", "body": {}}}]},
    {"id": "REQ-001:3", "steps": [{"method": "GET", "path": "/notes", "headers": {},
        "body": None, "expected": {"status": 401, "content_type": "application/json", "format": "json", "body": {}}}]},
]}


def content():
    value = ready_content()
    value.update(purpose="HTTP 메모 검사", roles=[{"name": "사용자", "permissions": ["demo-key로 메모 조회·등록"]}], in_scope=["메모 API"])
    value["requirements"] = [{"title": "메모 API", "description": "GET /notes는 빈 메모 목록, POST /notes는 빈 제목을 거부한다. X-API-Key demo-key가 필요하다. 응답 Content-Type은 application/json이다.",
        "scenarios": [
            {"kind": "normal", "steps": ["X-API-Key: demo-key로 GET /notes 요청"], "expected": 'HTTP 200, application/json, {"notes":[]}'},
            {"kind": "exception", "steps": ['X-API-Key: demo-key로 POST /notes, JSON {"title":""} 요청', '101자 제목 등록'], "expected": 'HTTP 400, application/json, {}'},
            {"kind": "permission", "steps": ["키 없이 직접 GET /notes 요청"], "expected": 'HTTP 401, application/json, {}'},
        ]}]
    return value


APP = '''import json
from http.server import BaseHTTPRequestHandler, HTTPServer
class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())
    def do_GET(self):
        if self.headers.get("X-API-Key") != "demo-key":
            self.send_error(401)
            return
        self.send_json(200, {"notes": []})
    def do_POST(self):
        if self.headers.get("X-API-Key") != "demo-key":
            self.send_error(401)
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        title = body.get("title") if isinstance(body, dict) else None
        if not isinstance(title, str) or len(title) not in (0, 101):
            self.send_json(500, {"invalid_fixture_request": True})
            return
        self.send_error(400)
if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8080), Handler).serve_forever()
'''
PYTHON_TEST = """import http.client, json, socket, subprocess, sys, time, unittest
class Contract(unittest.TestCase):
    def test_approved_responses(self):
        process = subprocess.Popen([sys.executable, 'app.py'])
        try:
            for attempt in range(80):
                try:
                    with socket.create_connection(('127.0.0.1',8080), timeout=.2): break
                except OSError: time.sleep(.1)
            else: self.fail('app did not start')
            for method, headers, body, status, expected in (
                ('GET', {'X-API-Key':'demo-key'}, None, 200, {'notes':[]}),
                ('GET', {}, None, 401, {}),
                ('POST', {'X-API-Key':'demo-key','Content-Type':'application/json'}, {'title':''}, 400, {}),
                ('POST', {'X-API-Key':'demo-key','Content-Type':'application/json'}, {'title':'x'*101}, 400, {})):
                client=http.client.HTTPConnection('127.0.0.1',8080,timeout=3)
                client.request(method,'/notes',body=json.dumps(body) if body is not None else None,headers=headers)
                response=client.getresponse()
                self.assertEqual(response.status,status)
                self.assertTrue(response.getheader('Content-Type','').startswith('application/json'))
                self.assertEqual(json.loads(response.read()),expected)
                client.close()
        finally:
            process.terminate()
            process.wait(timeout=3)
"""
FILES = {"app.py": APP, "test_app.py": PYTHON_TEST, "README.md": "합성 HTTP 검사 앱"}
IMPLEMENTATION = {"runtime": "python-3.12-stdlib", "reason": "승인된 메모 HTTP API를 표준 라이브러리로 구현"}
FIXED_FILES = {**FILES, "app.py": APP.replace("self.send_error(401)", "self.send_json(401, {})").replace("self.send_error(400)", "self.send_json(400, {})")}
NODE_APP = '''import http from 'node:http';
import {fileURLToPath} from 'node:url';
const server = http.createServer((request, response) => {
  if (request.method === 'POST' && request.headers['x-api-key'] === 'demo-key') {
    let data = '';
    request.on('data', chunk => data += chunk);
    request.on('end', () => {
      const title = JSON.parse(data).title;
      const status = typeof title === 'string' && [0, 101].includes(title.length) ? 400 : 500;
      response.writeHead(status, {'Content-Type': 'text/html'});
      response.end('<html>error</html>');
    });
    return;
  }
  const status = request.headers['x-api-key'] !== 'demo-key' ? 401 : request.method === 'POST' ? 400 : 200;
  response.writeHead(status, {'Content-Type': status === 200 ? 'application/json' : 'text/html'});
  response.end(status === 200 ? JSON.stringify({notes: []}) : '<html>error</html>');
});
if (process.argv[1] === fileURLToPath(import.meta.url)) server.listen(8080, '127.0.0.1');
'''
NODE_TEST = """import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
test('approved HTTP responses', {timeout:12000}, async () => {
  const child=spawn(process.execPath,['app.mjs']);
  try {
    let ready=false;
    for(let i=0;i<60;i++) {
      try { await fetch('http://127.0.0.1:8080/notes',{signal:AbortSignal.timeout(500)}); ready=true; break; }
      catch { await new Promise(resolve=>setTimeout(resolve,100)); }
    }
    assert.ok(ready);
    for(const [method,headers,body,status,expected] of [
      ['GET',{'X-API-Key':'demo-key'},undefined,200,{notes:[]}],
      ['GET',{},undefined,401,{}],
      ['POST',{'X-API-Key':'demo-key','Content-Type':'application/json'},{title:''},400,{}],
      ['POST',{'X-API-Key':'demo-key','Content-Type':'application/json'},{title:'x'.repeat(101)},400,{}]
    ]) {
      const response=await fetch('http://127.0.0.1:8080/notes',{method,headers,body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(2000)});
      assert.equal(response.status,status);
      assert.ok(response.headers.get('content-type').startsWith('application/json'));
      assert.deepEqual(await response.json(),expected);
    }
  } finally { const exited=once(child,'exit'); child.kill('SIGKILL'); await exited; }
});
"""
NODE_FILES = {"app.mjs": NODE_APP, "test_app.mjs": NODE_TEST, "README.md": "합성 Node HTTP 검사 앱"}
NODE_FIXED = {**NODE_FILES, "app.mjs": NODE_APP.replace("status === 200 ? 'application/json' : 'text/html'", "'application/json'").replace("'text/html'", "'application/json'").replace("'<html>error</html>'", "'{}'")}
NODE_IMPLEMENTATION = {"runtime": "node-22-stdlib", "reason": "승인된 메모 HTTP API를 Node 표준 라이브러리로 구현"}


def observations(plan=PLAN, failing=False):
    import json
    rows = []
    for case in plan["cases"]:
        responses = []
        for step in case["steps"]:
            expected = step["expected"]
            bad = failing and case["id"] == "REQ-001:2"
            responses.append({"status": expected["status"], "content_type": "text/html" if bad else expected["content_type"],
                              "body": "<html>error</html>" if bad else json.dumps(expected["body"]), "error": ""})
        rows.append({"id": case["id"], "responses": responses})
    return {"cases": rows}


def contract_content():
    import copy
    value = content()
    cases = copy.deepcopy(PLAN["cases"])
    cases[1]["steps"].append(copy.deepcopy(cases[0]["steps"][0]))
    denial = cases[2]["steps"][0]
    for method, headers in (("GET", {"X-API-Key": "wrong-key"}), ("POST", {}), ("POST", {"X-API-Key": "wrong-key"})):
        step = copy.deepcopy(denial)
        step.update(method=method, headers=headers, body={"title": ""} if method == "POST" else None)
        cases[2]["steps"].append(step)
    cases[2]["steps"].append(copy.deepcopy(cases[0]["steps"][0]))
    for scenario, case in zip(value["requirements"][0]["scenarios"], cases):
        scenario["http_checks"] = [{"id": f"check-{index}", "source": scenario["expected"], "request": step}
                                   for index, step in enumerate(case["steps"], 1)]
    return value

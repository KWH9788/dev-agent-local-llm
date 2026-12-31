"""Exercise API reservations and the real host execution worker with synthetic artifacts."""

import json
import sys
import urllib.request
from unittest.mock import patch
from uuid import uuid4

base, action, runtime = sys.argv[1:4]


def request(path, data=None):
    req = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)


if action == "seed":
    from fastapi import BackgroundTasks
    from dev_agent.engines.development.generation import code_model
    from dev_agent.engines.development.generation import service as generation
    from dev_agent.wiring import wire
    wire()
    from dev_agent.engines.requirements.conversation import service as interview
    from dev_agent.platform.models import model
    from dev_agent.engines.requirements.specification import service as requirements
    from tests.unit.requirements.test_approval import ready_content
    if runtime == "python-3.12-stdlib":
        files = {
            "app.py": "import http.server\nVALUE=42\nif __name__ == '__main__':\n http.server.HTTPServer(('127.0.0.1',8080),http.server.BaseHTTPRequestHandler).serve_forever()\n",
            "test_app.py": "import unittest, app\nclass Tests(unittest.TestCase):\n def test_value(self): self.assertEqual(app.VALUE,42)\n",
            "README.md": "Synthetic Python smoke fixture",
        }
    else:
        files = {
            "app.mjs": "import http from 'node:http';\nimport {fileURLToPath} from 'node:url';\nexport const VALUE=42;\nif(process.argv[1]===fileURLToPath(import.meta.url)) http.createServer((req,res)=>res.end('ready')).listen(8080,'127.0.0.1');\n",
            "test_app.mjs": """import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, writeFileSync} from 'node:fs';
import {VALUE} from './app.mjs';
test('value',()=>assert.equal(VALUE,42));
test('workspace is read only',()=>assert.throws(()=>writeFileSync('/work/app.mjs','changed')));
test('no database credentials',()=>assert.equal(process.env.PGPASSWORD,undefined));
test('network disabled',async()=>await assert.rejects(fetch('http://1.1.1.1:443',{signal:AbortSignal.timeout(1000)})));
test('memory bounded',()=>assert.ok(Number(readFileSync('/sys/fs/cgroup/memory.max','utf8'))<=256*1024*1024));
""",
            "README.md": "Synthetic Node smoke fixture",
        }
    project_id = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="Execution fixture " + runtime))["id"]
    with patch.object(model, "generate", return_value="fixture response"):
        interview.send_turn(project_id, interview.TurnInput(request_id=uuid4(), content="합성 실행기 검사용 입력"))
    with patch.object(model, "generate", return_value=json.dumps(ready_content())):
        document = requirements.generate_draft(project_id, requirements.GenerateInput(request_id=uuid4()))
    requirements.approve_draft(project_id, document["id"], requirements.ApprovalInput(version=1, confirmed=True))
    generation_id = uuid4()
    generation.start(project_id, generation.GenerateInput(request_id=generation_id, document_id=document["id"], version=1), BackgroundTasks())
    plan = {"runtime": runtime, "reason": "합성 실행기 검사 입력에 맞는 표준 라이브러리 런타임"}
    with patch.object(code_model, "generate_artifact", return_value=(files, plan)):
        generation.generate_in_background(generation_id)
    path = f"/api/projects/{project_id}/generations/{generation_id}/runs"
    payload = {"request_id": str(uuid4())}
    row = request(path, payload)
    assert row["status"] == "queued" and "token" not in row
    replay = request(path, payload)
    assert replay["id"] == row["id"] and replay["generation_id"] == row["generation_id"]
    print(json.dumps({"path": path, "run_id": row["id"]}))
else:
    fixture = json.load(sys.stdin)
    row = request(fixture["path"] + "/" + fixture["run_id"])
    assert row["status"] == "completed" and row["exit_code"] == 0, row
    assert "PASS:" in row["log"] and "token" not in row, row
    print(f"PASS execution API, worker, {runtime} sandbox and persisted log")

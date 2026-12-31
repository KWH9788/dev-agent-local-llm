"""Nginx API checks around actual host HTTP observer and repair workers."""

import json
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4
from unittest.mock import patch

base = sys.argv[1].rstrip("/") + "/api/projects"
phase = sys.argv[2]

if phase in ('serve','seed'):
    from fastapi import BackgroundTasks
    from dev_agent.engines.development.generation import code_model
    from dev_agent.engines.development.generation import service as generation
    from dev_agent.wiring import wire
    wire()
    from dev_agent.engines.requirements.conversation import service as interview
    from dev_agent.platform.models import model
    from dev_agent.engines.requirements.specification import service as requirements
    from tests.fixtures.verification_fixture import FILES, FIXED_FILES, IMPLEMENTATION, NODE_FILES, NODE_FIXED, NODE_IMPLEMENTATION, PLAN, contract_content
    from tests.fixtures.ui_fixture import attach


def request(path="", body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


if phase == "serve":
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert body["model"] == code_model.MODEL and len(body["messages"]) == 2
            payload = json.loads(body["messages"][1]["content"])
            if "승인된 HTTP 검사 목록" in body["messages"][0]["content"]:
                assert "files" not in payload["document"]
                result = {"check_ids": [check["id"] for check in payload["scenario"]["http_checks"]]}
            elif '독립 UI 검증 에이전트' in body['messages'][0]['content']:
                from tests.fixtures.browser_fixture import PLAN as UI_PLAN,model_proposal
                fields = {'document','scenario_id','scenario','approved_procedures','approved_expected_conditions',
                          'previous_proposal','ui_interface'}
                expected_clicks = {'REQ-001:1':{'3':'Reset'}, 'REQ-001:2':{'2':'Reset'}}
                if payload['scenario_id'] in expected_clicks:
                    fields.update(('approved_button_clicks','approved_screen_actions'))
                    clicks = expected_clicks[payload['scenario_id']]
                    assert payload['approved_button_clicks'] == clicks
                    assert payload['approved_screen_actions'] == {
                        source:[{'op':'click','name':label}] for source,label in clicks.items()}
                assert set(payload) == fields
                assert payload['approved_procedures']==[{'source_step':i,'approved_text':text}
                    for i,text in enumerate(payload['scenario']['steps'],1)]
                assert payload['ui_interface']['controls'] and 'files' not in payload
                assert 'errors' not in payload['ui_interface']
                result=model_proposal(next(case for case in UI_PLAN['cases'] if case['id']==payload['scenario_id']))
                for block in result['procedures']:
                    for step in [*block['steps'],block['observation']]:
                        target=step.get('target',{})
                        if target.get('by')=='role' and target.get('value')=='button':target['bind']=None
            elif '독립 UI 검사 계획의 내용 검토자' in body['messages'][0]['content']:
                assert set(payload)=={'document','scenario_id','scenario','approved_procedures','approved_expected_conditions','case','ui_interface'}
                assert ' '.join(row['approved_text'] for row in payload['approved_expected_conditions'])==payload['scenario']['expected']
                for block in payload['case']['procedures']:
                    assert [s['step_index'] for s in block['steps']]==list(range(1,len(block['steps'])+1))
                assert payload['ui_interface']['controls']
                from tests.fixtures.browser_fixture import PLAN as UI_PLAN,review
                result=review(next(case for case in UI_PLAN['cases'] if case['id']==payload['scenario_id']))
            elif "독립 검증 에이전트" in body["messages"][0]["content"]:
                assert set(payload) == {"document", "scenario_id", "scenario", "boundary_samples"}
                assert "files" not in payload["document"]
                result = next(case for case in PLAN["cases"] if case["id"] == payload["scenario_id"])
            elif "미리보기 제보를 승인 문서" in body["messages"][0]["content"]:
                assert set(payload) == {"document", "report", "plan"}
                assert payload["report"] == "Amount 2에서 Add를 누르면 Value가 0 그대로입니다."
                assert payload["plan"]["schema_version"] == 6
                result = {"decision": "reproduce", "scenario_id": "REQ-001:1", "step": 5}
            else:
                assert "수정 담당" in body["messages"][0]["content"]
                assert payload["defects"] and payload["defects"][0]["actual"]
                if any('preview_request_id' in report for report in payload['defects']):
                    assert len(payload['defects']) == 1
                    assert payload['defects'][0]['preview_observation_step'] == 5
                    assert 'report' not in payload
                if payload['implementation'].get('interface')=='browser-static':
                    from tests.fixtures.browser_fixture import PLAN as UI_PLAN, files as ui_files
                    files={name:text for name,text in ui_files().items() if name!='app.py'}
                    script = 'static/js/main.js'
                    if script not in payload['files']:
                        defect, = payload['defects']
                        assert defect['kind']=='execution' and defect['stage']=='build'
                        assert f"missing local script '/{script}'" in defect['actual']
                        result = {'changes': {script: files[script].splitlines()}}
                    else:
                        assert body["messages"][0]["content"] == code_model.BROWSER_REPAIR_PROMPT
                        for defect in payload['defects']:
                            case = next(case for case in UI_PLAN['cases'] if case['id'] == defect['scenario_id'])
                            for observation in defect['actual']:
                                assert observation['check'] == case['steps'][observation['step'] - 1]
                                assert observation['actual'] != observation['check']['value']
                            first_failure = min(observation['step'] for observation in defect['actual'])
                            checkpoints = defect.get('verified_checkpoints', [])
                            if defect['scenario_id']=='REQ-001:1':
                                assert checkpoints
                            for checkpoint in checkpoints:
                                assert checkpoint['step'] < first_failure
                                assert checkpoint['check'] == case['steps'][checkpoint['step'] - 1]
                                assert checkpoint['actual'] == checkpoint['check']['value']
                            for action in defect['reproduction']:
                                step = case['steps'][action['step'] - 1]
                                assert step['op'] != 'expect'
                                assert {key:value for key,value in action.items() if key != 'step'} == step
                        broken = ui_files(broken=True)[script].splitlines()
                        fixed = files[script].splitlines()
                        assert payload['files'][script] == '\n'.join(f'{i}\t{line}' for i,line in enumerate(broken,1))
                        edits = [{'path':script,'start_line':i,'end_line':i,'lines':[current]}
                                 for i,(previous,current) in enumerate(zip(broken,fixed,strict=True),1) if previous!=current]
                        assert len(edits) == 1
                        result = {'diagnosis':'The Add handler does not update the amount.','edits':edits}
                    data=json.dumps({'model':code_model.MODEL,'choices':[{'finish_reason':'stop','message':{'content':json.dumps(result)}}]}).encode()
                    self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(data)
                    return
                node = payload["implementation"]["runtime"] == "node-22-stdlib"
                files=NODE_FIXED if node else FIXED_FILES
                if any(name.startswith('static/') for name in payload['files']):
                    files=attach(files,'node-22-stdlib' if node else 'python-3.12-stdlib')
                result = {"changes":{name:text.splitlines() for name,text in files.items()}}
            data = json.dumps({"model": code_model.MODEL, "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(result)}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass
    ThreadingHTTPServer(("127.0.0.1", 19092), Handler).serve_forever()
elif phase == "seed":
    node = len(sys.argv) > 3 and sys.argv[3] == "node-22-stdlib"
    project = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="HTTP 독립 검증 보존"))["id"]
    with patch.object(model, "generate", return_value="확인"):
        interview.send_turn(project, interview.TurnInput(request_id=uuid4(), content="메모 HTTP 계약"))
    with patch.object(model, "generate", return_value=json.dumps(contract_content())):
        document = requirements.generate_draft(project, requirements.GenerateInput(request_id=uuid4()))
    requirements.approve_draft(project, document["id"], requirements.ApprovalInput(version=1, confirmed=True))
    generation_id = uuid4()
    generation.start(project, generation.GenerateInput(request_id=generation_id, document_id=document["id"], version=1), BackgroundTasks())
    files=attach(NODE_FILES if node else FILES,'node-22-stdlib' if node else 'python-3.12-stdlib')
    with patch.object(code_model, "generate_artifact", return_value=(files,NODE_IMPLEMENTATION if node else IMPLEMENTATION)):
        generation.generate_in_background(generation_id)
    path = f"/{project}/generations/{generation_id}/verifications"
    session = uuid4()
    row = request(path, {"request_id": str(session)})
    assert row["status"] == "queued" and "token" not in row
    for suffix, payload in (("/" + str(session) + "/finish", {"passed": True}), ("", {"request_id": str(uuid4()), "passed": True})):
        try:
            request(path + suffix, payload)
        except urllib.error.HTTPError as error:
            assert error.code in (404, 405, 422)
        else:
            raise AssertionError("HTTP callers must not submit passing evidence")
    print(json.dumps({"project_id": project, "generation_id": str(generation_id), "session_id": str(session)}))
else:
    fixture = json.load(sys.stdin)
    path = f"/{fixture['project_id']}/generations/{fixture['generation_id']}/verifications/{fixture['session_id']}"
    row = request(path)
    expected = "repair_queued" if phase == "failed" else "queued" if phase == "repaired" else "passed"
    assert row["status"] == expected, row
    assert row["current"] and row["requirements_fulfilled"] == (phase == "delivered")
    assert row["plan"]["schema_version"] == 3 and row["plan"]["contract_sha256"]
    assert "token" not in row and "lease_until" not in row
    if phase in ("failed", "passed", "read", "delivered"):
        failures = [item for item in row["attempts"][0]["results"] if not item["passed"]]
        assert {item["id"] for item in failures} == {"REQ-001:2", "REQ-001:3", "execution"}, failures
        assert failures[0]["defect"]["actual"][0]["content_type"].startswith("text/html")
    if phase in ("passed", "read", "delivered"):
        assert len(row["attempts"]) == 2 and len(row["repairs"]) == 1
        assert row["attempts"][0]["plan_sha256"] == row["attempts"][1]["plan_sha256"]
        assert row["attempts"][0]["generation_id"] != row["attempts"][1]["generation_id"]
        assert all(item["passed"] for item in row["attempts"][1]["results"])
        for item in row["attempts"][1]["results"]:
            assert len(item["check_ids"]) == len(item["responses"])
        assert row["repairs"][0]["issue_counts"] == {"REQ-001:2": 1, "REQ-001:3": 1, "execution": 1}
    print(f"PASS independent verification HTTP: {phase}, exact code/test versions and saved evidence")

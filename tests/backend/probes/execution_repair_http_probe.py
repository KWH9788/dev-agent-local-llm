"""API reservation -> real build/test failure -> automatic repair -> same HTTP plan."""
import hashlib
import json
import sys
import urllib.request
from unittest.mock import patch
from uuid import uuid4


base,action,runtime=sys.argv[1:4]
def request(path,body=None):
    req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body else None,headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=15) as response:return json.load(response)

if action=='seed':
    from fastapi import BackgroundTasks
    from dev_agent.engines.development.generation import code_model
    from dev_agent.engines.development.generation import service as generation
    from dev_agent.wiring import wire
    wire()
    from dev_agent.engines.requirements.conversation import service as interview
    from dev_agent.platform.models import model
    from dev_agent.engines.requirements.specification import service as requirements
    from tests.fixtures.verification_fixture import FIXED_FILES,IMPLEMENTATION,NODE_FIXED,NODE_IMPLEMENTATION
    project=interview.create_project(interview.ProjectInput(request_id=uuid4(),title='Execution repair integration '+runtime))['id']
    with patch.object(model,'generate',return_value='확인'):interview.send_turn(project,interview.TurnInput(request_id=uuid4(),content='합성 실행 실패 수정 검사'))
    from tests.fixtures.verification_fixture import contract_content
    with patch.object(model,'generate',return_value=json.dumps(contract_content())):document=requirements.generate_draft(project,requirements.GenerateInput(request_id=uuid4()))
    requirements.approve_draft(project,document['id'],requirements.ApprovalInput(version=1,confirmed=True))
    files,impl=(dict(FIXED_FILES),IMPLEMENTATION) if runtime=='python-3.12-stdlib' else (dict(NODE_FIXED),NODE_IMPLEMENTATION)
    if runtime=='python-3.12-stdlib':files['app.py']='not valid python syntax !'
    elif sys.argv[4:]==['broken-test']:
        files['test_app.mjs']="import 'unsupported-package-not-installed';"
    else:
        files['app.mjs']=files['app.mjs'].replace('JSON.stringify({notes: []})', 'JSON.stringify({notes: null})')
    identifier=uuid4();generation.start(project,generation.GenerateInput(request_id=identifier,document_id=document['id'],version=1),BackgroundTasks())
    with patch.object(code_model,'generate_artifact',return_value=(files,impl)):generation.generate_in_background(identifier)
    root=f'/api/projects/{project}/generations/{identifier}'
    direct_verification=len(sys.argv)>4 and sys.argv[4]=='verify'
    row=request(root+('/verifications' if direct_verification else '/runs'),{'request_id':str(uuid4())})
    print(json.dumps({'root':root,'direct_verification':direct_verification,
        'run_id':None if direct_verification else row['id'],
        'original_sha256':{name:hashlib.sha256(text.encode()).hexdigest() for name,text in files.items()}}))
else:
    fixture=json.load(sys.stdin);root=fixture['root']
    run=(request(root+'/runs')['runs'][0] if fixture['direct_verification']
         else request(root+'/runs/'+fixture['run_id']))
    assert run['status']=='failed' and run['stage'] in ('build','tests') and run['exit_code']==1,run
    history=request(root+'/verifications')['verifications'];assert history
    record=request(root+'/verifications/'+history[0]['id'])
    test_file = 'test_app.py' if runtime=='python-3.12-stdlib' else 'test_app.mjs'
    if sys.argv[4:]==['broken-test']:
        assert record['status']=='held',record
        assert record['repairs'] and record['attempts']
        assert all(a['files_sha256'][test_file]==fixture['original_sha256'][test_file] for a in record['attempts'])
        print('PASS: broken test remains unchanged and cannot be promoted')
        sys.exit(0)
    assert record['status']=='passed',record
    assert record['attempts'][-1]['files_sha256'][test_file]==fixture['original_sha256'][test_file]
    assert record['current'] and not record['requirements_fulfilled']
    assert len(record['repairs'])==1 and record['repairs'][0]['issue_counts']=={'execution':1}
    assert record['repairs'][0]['source_generation_id']!=record['current_generation_id']
    assert record['attempts'][-1]['status']=='passed'
    assert all(item['passed'] for item in record['attempts'][-1]['results'])
    assert record['attempts'][-1]['files_sha256']!=fixture['original_sha256']
    if fixture['direct_verification']:
        assert record['attempts'][0]['status']=='failed'
        assert record['attempts'][0]['plan_sha256']==record['attempts'][-1]['plan_sha256']
    print('PASS: automatic execution failure -> actual-log repair -> new files -> build/tests and HTTP verification',runtime)

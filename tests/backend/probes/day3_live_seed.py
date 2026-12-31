"""Developer live-model experiment. Only document seeding is synthetic; app/check inference is real."""
import copy
import json
import sys
import time
import urllib.request
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi import BackgroundTasks
from dev_agent.engines.development.generation import code_model
from dev_agent.engines.development.generation import service as generation
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.platform.models import model
from dev_agent.engines.requirements.specification import service as requirements
from dev_agent.wiring import wire

wire()

data=json.load(sys.stdin)
label=sys.argv[1]
root=Path('/tmp/day3-live')/(label+'-'+uuid4().hex[:8]);root.mkdir(parents=True)
content=copy.deepcopy(data['settings']['accepted_generation']['document']['content'] if label=='settings' else data[label])
for item in content['requirements']:item.pop('id',None)
project=interview.create_project(interview.ProjectInput(request_id=uuid4(),title='Day3 live '+label+' developer evidence'))['id']
with patch.object(model,'generate',return_value='개발용 실기. 고정한 자연어 브리프를 문서로 등록한다.'):
    interview.send_turn(project,interview.TurnInput(request_id=uuid4(),content='Frozen developer UI brief; not a customer interview'))
with patch.object(model,'generate',return_value=json.dumps(content,ensure_ascii=False)):
    doc=requirements.generate_draft(project,requirements.GenerateInput(request_id=uuid4()))
requirements.approve_draft(project,doc['id'],requirements.ApprovalInput(version=1,confirmed=True))
identifier=uuid4()
generation.start(project,generation.GenerateInput(request_id=identifier,document_id=doc['id'],version=1),BackgroundTasks())
original=code_model.request_json
def measured(prompt,payload,**kwargs):
    begin=time.monotonic()
    try:
        answer=original(prompt,payload,**kwargs)
        (root/(label+'-generation-response.json')).write_text(json.dumps(answer,ensure_ascii=False))
        return answer
    finally:(root/(label+'-generation-seconds.txt')).write_text(str(time.monotonic()-begin))
if label=='settings':
    source=data['settings']['accepted_generation']
    with patch.object(code_model,'generate_artifact',return_value=(source['files'],source['implementation'])):
        generation.generate_in_background(identifier)
else:
    with patch.object(code_model,'request_json',side_effect=measured):generation.generate_in_background(identifier)
created=generation.get_generation(project,identifier)
(root/(label+'-generation.json')).write_text(json.dumps(created,default=str,ensure_ascii=False))
fixture={'project_id':project,'generation_id':str(identifier),'document_id':str(doc['id']),
         'status':created['status'],'error':created['error'],'evidence_directory':str(root),
         'classification':'developer experiment; known settings source reused' if label=='settings' else 'developer experiment; fresh app uses real inference'}
if created['status']=='completed':
    req=urllib.request.Request(f'http://frontend/api/projects/{project}/generations/{identifier}/verifications',
        data=json.dumps({'request_id':str(uuid4())}).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=15) as response:row=json.load(response)
    fixture['session_id']=row['id']
(root/(label+'-fixture.json')).write_text(json.dumps(fixture))
print(json.dumps(fixture),flush=True)

"""Nginx to actual browser worker, bounded repair and retained UI evidence."""
import json
import sys
import urllib.request
from uuid import uuid4
from test_browser_state import seed

base=sys.argv[1].rstrip('/')+'/api/projects'
phase=sys.argv[2]


def request(path,body=None):
    req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=15) as response:return json.load(response)


if phase=='seed':
    project,generation,_=seed()
    session=str(uuid4())
    row=request(f'/{project}/generations/{generation}/verifications',{'request_id':session})
    assert row['status']=='queued'
    print(json.dumps({'project_id':project,'generation_id':str(generation),'session_id':session}))
else:
    fixture=json.load(sys.stdin)
    root=f"/{fixture['project_id']}/generations/{fixture['generation_id']}/verifications/{fixture['session_id']}"
    row=request(root)
    assert row['status']=='passed',{'status':row['status'],'error':row['error']}
    assert row['plan']['schema_version']==6 and row['current']
    assert len(row['attempts'])==2 and len(row['repairs'])==1
    assert row['attempts'][0]['plan_sha256']==row['attempts'][1]['plan_sha256']==row['plan_sha256']
    assert {r['id'] for r in row['attempts'][0]['results'] if not r['passed']}=={'REQ-001:1','REQ-001:3'}
    assert all(r['passed'] and r['screenshot']['sha256'] for r in row['attempts'][1]['results'])
    assert row['repairs'][0]['issue_counts']=={'REQ-001:1':1,'REQ-001:3':1}
    assert row['requirements_fulfilled']==(phase=='delivered')
    assert 'token' not in row and 'lease_until' not in row
    print('PASS: actual UI defect -> mock repair -> same browser plan, evidence and delivery state preserved')

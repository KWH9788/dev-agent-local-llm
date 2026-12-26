"""Nginx to actual browser worker, bounded repair and retained UI evidence."""
import json
import sys
import urllib.request
from uuid import uuid4

base=sys.argv[1].rstrip('/')+'/api/projects'
phase=sys.argv[2]


def request(path,body=None):
    req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=15) as response:return json.load(response)


if phase in ('seed','seed-feedback','seed-missing-script'):
    from tests.unit.qa.test_browser_state import seed
    if phase=='seed-feedback':
        project,generation,_=seed(title='Synthetic preview feedback')
    elif phase=='seed-missing-script':
        project,generation,_=seed(broken=False, title='Synthetic script repair', missing_script=True)
    else:
        project,generation,_=seed()
    session=str(uuid4())
    if phase!='seed-feedback':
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
    assert all(r['passed'] and r['screenshot']['sha256'] for r in row['attempts'][1]['results'])
    assert len(row['attempts'][1]['results']) == 3
    if phase=='missing-script':
        assert row['attempts'][0]['status']=='failed'
        assert row['attempts'][0]['exit_code']==1
        assert 'static/index.html:' in row['attempts'][0]['log']
        assert "missing local script '/static/js/main.js'" in row['attempts'][0]['log']
        assert row['repairs'][0]['issue_counts']=={'execution':1}
        first, fixed = (attempt['files_sha256'] for attempt in row['attempts'])
        assert set(fixed)-set(first)=={'static/js/main.js'}
        assert all(fixed[name]==digest for name,digest in first.items())
        assert not row['requirements_fulfilled']
        print('PASS: missing script -> build evidence -> mock repair -> unchanged Chromium plan (3/3)')
        raise SystemExit(0)
    assert {r['id'] for r in row['attempts'][0]['results'] if not r['passed']}=={'REQ-001:1','REQ-001:3'}
    if phase in ('feedback','feedback-delivered'):
        assert row['repairs'][0]['issue_counts']=={'REQ-001:1':1}
        delivery=f"/{fixture['project_id']}/generations/{fixture['generation_id']}/delivery"
        reports=request(delivery)['feedback']
        feedback=next(report for report in reports if report['kind']=='defect')
        assert next(report for report in reports if report['kind']=='requirements_change')['verification_id'] is None
        assert feedback['id']==row['id'] and feedback['plan_sha256']==row['plan_sha256']
        assert feedback['fixed_generation_id']==row['current_generation_id']
        assert feedback['generation_id']==fixture['generation_id']
        assert feedback['files_sha256']==row['attempts'][0]['files_sha256']
        assert request(delivery)['previews'][0]['status']=='stopped'
    else:
        assert row['repairs'][0]['issue_counts']=={'REQ-001:1':1,'REQ-001:3':1}
    assert row['requirements_fulfilled']==(phase in ('delivered','feedback-delivered'))
    assert 'token' not in row and 'lease_until' not in row
    print('PASS: actual UI defect -> mock repair -> same browser plan, evidence and delivery state preserved')

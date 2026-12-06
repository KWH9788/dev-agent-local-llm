"""Browser preview and independent server checks for deferred delivery actions."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4
import urllib.error
import urllib.request
import zipfile

from preview_wait import wait_closed

base='http://127.0.0.1:'+os.environ.get('HTTP_PORT','18082')
fixture=json.loads(Path(sys.argv[1]).read_text())
submit_feedback = len(sys.argv) > 2 and sys.argv[2] == 'submit-feedback'
root=f"/api/projects/{fixture['project_id']}/generations/{fixture['generation_id']}/verifications/{fixture['session_id']}"


def request(path,body=None,raw=False):
    req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=15) as response:
            data=response.read();return data if raw else json.loads(data)
    except urllib.error.HTTPError as error:
        error.add_note(error.read(2000).decode(errors='replace'))
        raise


record = None if submit_feedback else request(root)
assert submit_feedback or record['status']=='passed'
generation = fixture['generation_id'] if submit_feedback else record['current_generation_id']
path=f"/api/projects/{fixture['project_id']}/generations/{generation}/delivery"
try:request(path+'/bundle',raw=True)
except urllib.error.HTTPError as error:assert error.code==409
else:raise AssertionError('Independent UI pass cannot bypass human confirmation')
identifier=str(uuid4());request(path+'/previews',{'request_id':identifier})
submitted = False
try:
    for _ in range(90):
        state=request(path)
        if any(p['id']==identifier and p['status']=='ready' for p in state['previews']):break
        time.sleep(1)
    else:raise AssertionError('UI preview did not become ready')
    url='http://127.0.0.1:'+os.environ.get('PREVIEW_PORT','18089')
    browser=subprocess.run(['docker','run','--rm','--init','--user',f'{os.getuid()}:{os.getgid()}','--network','host','--cap-drop','ALL','--security-opt','no-new-privileges',
        '--shm-size','256m','--pids-limit','256','--memory','1g','--cpus','1','-e','HOME=/tmp','-e','PREVIEW_URL='+url,'-e',f'PREVIEW_BROKEN={int(submit_feedback)}',
        '-e','PRODUCT_URL='+base,
        '-e','FIXED_GENERATION='+(generation if fixture.get('feedback_submitted') else ''),
        '-v',str(Path('tests/e2e/delivery/browser_preview.py').resolve())+':/probe.py:ro',
        'dev-agent-browser:1.56.0','/probe.py'],check=True,timeout=90,text=True)
    for _ in range(30):
        state=request(path)
        if not submit_feedback:
            assert not state['blockers'],state['blockers']
        if any(p['id']==identifier and p['status']=='ready' and p['requests']>0 for p in state['previews']):break
        time.sleep(1)
    else:raise AssertionError({'error':'Actual preview requests were not recorded',
        'previews':[{key:p.get(key) for key in ('status','requests','error')} for p in state['previews']]})
    if submit_feedback:
        # The reviewed UI defers feedback. Exercise the existing server endpoints independently.
        change = request(path+'/feedback', {'preview_id':identifier, 'kind':'requirements_change',
            'note':'기본 Amount를 3으로 바꿔 주세요.', 'request_id':str(uuid4())})
        assert change['kind']=='requirements_change' and change['verification_id'] is None
        report = request(path+'/feedback', {'preview_id':identifier, 'kind':'defect',
            'note':'Amount 2에서 Add를 누르면 Value가 0 그대로입니다.', 'request_id':str(uuid4())})
        fixture['session_id']=report['verification_id']
        fixture['feedback_submitted']=True
        assert report['generation_id']==generation and report['preview_id']==identifier
        payload={key:report[key] for key in ('preview_id','kind','note')}
        assert request(path+'/feedback', {**payload,'request_id':report['id']})['id']==report['id']
        Path(sys.argv[1]).write_text(json.dumps(fixture))
        submitted = True
        print('PASS: Chromium preview and feedback API -> version-bound defect and requirements change')
        sys.exit(0)
    assert not state['approved']
    request(path+'/approval',{'request_id':str(uuid4()),'preview_id':identifier,'verification_id':record['id'],'confirmed':True,
        'observations':[{'scenario_id':key,'passed':True,'note':'합성 통합 검사: 실제 미리보기 조작 후 서버에 최종 확인 제출'} for key in state['scenarios']]})
    approved = request(path)
    assert approved['approved'] and approved['current_approval']['preview_id']==identifier
    assert approved['current_approval']['verification_id']==record['id']
    with zipfile.ZipFile(io.BytesIO(request(path+'/bundle',raw=True))) as archive:
        manifest=json.loads(archive.read('manifest.json'));evidence=json.loads(archive.read('verification.json'))
        assert manifest['generation_id']==record['current_generation_id']
        assert evidence['plan']['schema_version']==6
        for attempt in evidence['attempts']:
            for result in attempt['results']:
                shot=result['screenshot'];assert hashlib.sha256(base64.b64decode(shot['png_base64'])).hexdigest()==shot['sha256']
        assert all(hashlib.sha256(archive.read('app/'+name)).hexdigest()==sha for name,sha in manifest['files_sha256'].items())
    print('PASS: independent UI evidence + explicit synthetic final confirmation -> exact-code ZIP, screenshots and hashes')
except subprocess.CalledProcessError as failure:
    if failure.stderr:
        print(failure.stderr,file=sys.stderr)
    raise
finally:
    if not submitted:
        request(path+f'/previews/{identifier}/stop',{})
        wait_closed('http://127.0.0.1:'+os.environ.get('PREVIEW_PORT','18089'))

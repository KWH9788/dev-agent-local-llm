"""Actual browser-facing preview proxy and ZIP gates over immutable synthetic generations."""
import io
import json
import os
import subprocess
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request
from uuid import uuid4
import zipfile

base='http://127.0.0.1:'+os.environ.get('HTTP_PORT','18082')
preview='http://127.0.0.1:'+os.environ.get('PREVIEW_PORT','8089')
fixture=json.loads(Path(sys.argv[1]).read_text())


def request(path,body=None,*,raw=False):
    req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,
                               headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=15) as response:
        data=response.read()
        return data if raw else json.loads(data)


def wait_until(check):
    limit=time.monotonic()+90
    while True:
        result=check()
        if result:
            return result
        assert time.monotonic()<limit,'Preview did not reach expected state'
        time.sleep(1)


root=f"/api/projects/{fixture['project_id']}/generations/{fixture['generation_id']}"
verification=request(root+'/verifications/'+fixture['session_id'])
generation=verification['current_generation_id']
current=f"/api/projects/{fixture['project_id']}/generations/{generation}"
run=request(current+'/runs',{'request_id':str(uuid4())})
def execution_complete():
    state=request(current+'/runs/'+run['id'])
    assert state['status']!='failed', state
    return state['status']=='completed'
wait_until(execution_complete)
path=current+'/delivery'
try:
    request(path+'/bundle',raw=True)
except urllib.error.HTTPError as error:
    assert error.code==409
else:
    raise AssertionError('Unconfirmed bundle must be blocked')
identifier=str(uuid4())
request(path+'/previews',{'request_id':identifier})
state=wait_until(lambda: (value if any(p['id']==identifier and p['status']=='ready' for p in value['previews']) else None)
                 if (value:=request(path)) else None)
try:
    subprocess.run(['docker','run','--rm','--init','--user',f'{os.getuid()}:{os.getgid()}','--network','host','--cap-drop','ALL',
        '--security-opt','no-new-privileges','--shm-size','256m','--pids-limit','256','--memory','1g','--cpus','1','-e','HOME=/tmp',
        '-e','PREVIEW_URL='+preview,'-e','DEVELOPMENT_ORIGIN='+base,
        '-v',str(Path('tests/e2e/delivery/ui_preview_browser.py').resolve())+':/probe.py:ro',
        'dev-agent-browser:1.56.0','/probe.py'],check=True,timeout=90)
    # Both fixtures have /notes and enforce JSON API key rejection.
    req=urllib.request.Request(preview+'/notes',headers={'X-API-Key':'demo-key'})
    try:
        with urllib.request.urlopen(req,timeout=15) as response:
            assert response.status==200
            assert 'sandbox' in response.headers['Content-Security-Policy']
            json.loads(response.read())
    except urllib.error.HTTPError as error:
        raise AssertionError(f'Preview request failed: {error.code}') from error
    state=wait_until(lambda: value if (value:=request(path))['previews'][0]['requests'] else None)
    payload={'request_id':str(uuid4()),'preview_id':identifier,'verification_id':state['verification_id'],
             'confirmed':True,'observations':[{'scenario_id':key,'passed':True,'note':'합성 시스템 검사: 실제 preview HTTP 연결 확인'}
                                            for key in state['scenarios']]}
    request(path+'/approval',payload)
    bundle=request(path+'/bundle',raw=True)
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        manifest=json.loads(archive.read('manifest.json'))
        assert manifest['generation_id']==generation
        assert json.loads(archive.read('verification.json'))['status']=='passed'
        assert all(archive.read('app/'+name) for name in manifest['files_sha256'])
        assert {'static/index.html','static/styles/main.css','static/js/main.js','static/js/parts/amount.js'}.issubset(manifest['files_sha256'])
    print('PASS: actual isolated preview, explicit synthetic confirmation, exact-code ZIP and unconfirmed denial')
finally:
    request(path+f'/previews/{identifier}/stop',{})
    time.sleep(4)
def endpoint_closed():
    try:
        urllib.request.urlopen(preview,timeout=3)
    except urllib.error.HTTPError:
        return False
    except (OSError,urllib.error.URLError):
        return True
    return False
wait_until(endpoint_closed)
# A new session starts a fresh application and browser state.
second=str(uuid4())
request(path+'/previews',{'request_id':second})
wait_until(lambda: any(row['id']==second and row['status']=='ready' for row in request(path)['previews']))
try:
    subprocess.run(['docker','run','--rm','--init','--user',f'{os.getuid()}:{os.getgid()}','--network','host','--cap-drop','ALL',
        '--security-opt','no-new-privileges','--shm-size','256m','--pids-limit','256','--memory','1g','--cpus','1','-e','HOME=/tmp',
        '-e','PREVIEW_URL='+preview,'-e','DEVELOPMENT_ORIGIN='+base,
        '-v',str(Path('tests/e2e/delivery/ui_preview_browser.py').resolve())+':/probe.py:ro',
        'dev-agent-browser:1.56.0','/probe.py'],check=True,timeout=90)
finally:
    request(path+f'/previews/{second}/stop',{})
    time.sleep(4)

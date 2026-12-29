"""Exercise validated batch preparation and fail-closed manifest boundaries in Docker."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

compose=['docker','compose','-f','config/compose/compose.yaml']
backend=compose+['exec','-T','backend','python']
image=subprocess.check_output(compose+['images','-q','backend'],text=True).strip()
assert image
fixture=json.loads(subprocess.check_output(backend+['tests/probes/browser_runtime_probe.py','python-3.12-stdlib','fixed']))
script=Path('scripts/runtime/verification/verification-bundle.py').resolve()
modules=Path('src/backend/dev_agent').resolve()
with tempfile.TemporaryDirectory(prefix='bundle-contract-') as scratch:
    root=Path(scratch)
    def prepare(manifest,name):
        output=root/name;output.mkdir()
        command=['docker','run','--rm','-i','--network','none','--read-only','--cap-drop','ALL',
                 '--security-opt','no-new-privileges','--pids-limit','64','--memory','256m','--cpus','1',
                 '--user',f'{os.getuid()}:{os.getgid()}',
                 '-v',str(script)+':/bundle.py:ro','-v',str(modules/'platform/shared/artifacts.py')+':/artifacts.py:ro',
                 '-v',str(modules/'engines/qa/verification/verification_plan.py')+':/verification_plan.py:ro',
                 '-v',str(output)+':/output','--entrypoint','python',image,'/bundle.py','prepare']
        return subprocess.run(command,input=json.dumps(manifest),capture_output=True,text=True),output
    result,output=prepare(fixture,'valid')
    assert result.returncode==0,result.stderr
    prepared=json.loads(result.stdout)
    assert prepared['runtime']=='python-3.12-stdlib' and prepared['interface']=='browser'
    assert [c['id'] for c in prepared['cases']]==[c['id'] for c in fixture['plan']['cases']]
    actual={str(p.relative_to(output/'application')) for p in (output/'application').rglob('*') if p.is_file()}
    assert actual=={n for n in fixture['generation']['files'] if n=='app.py' or n.startswith('static/')}
    for name in ('file-hash','plan-hash','identifier','scenario-reference'):
        bad=copy.deepcopy(fixture)
        if name=='file-hash':bad['generation']['files']['app.py']+='\n# changed'
        elif name=='plan-hash':bad['plan_sha256']='0'*64
        elif name=='identifier':bad['attempt_id']='not-a-uuid'
        else:
            bad['plan']['cases'][0]['id']='unknown:1'
            bad['plan_sha256']=hashlib.sha256(json.dumps(bad['plan'],sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
        result,output=prepare(bad,name)
        assert result.returncode!=0,(name,result.stdout)
        assert not (output/'application').exists(),name
print('PASS: batched preparation preserves inputs/private files and rejects tampered hashes, IDs and references',flush=True)

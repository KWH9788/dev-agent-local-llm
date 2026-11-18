"""Real isolated browser interpreter: positives, independent defects and boundary regressions."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

compose=['docker','compose','-f','infra/compose/compose.yaml']
backend=compose+['exec','-T','-e','PYTHONPATH=/app/src:/app/tests','backend']
cases=[('python-3.12-stdlib','fixed',set()),('python-3.12-stdlib','bad-event',{'REQ-001:1','REQ-001:3'}),
       ('node-22-stdlib','fixed',set()),('node-22-stdlib','bad-validation',{'REQ-001:2'}),
       ('python-3.12-stdlib','console',{'REQ-001:1','REQ-001:2','REQ-001:3'}),
       ('python-3.12-stdlib','external',{'REQ-001:1','REQ-001:2','REQ-001:3'}),
       ('python-3.12-stdlib','missing-control',{'REQ-001:1','REQ-001:2'})]
cases += [('python-3.12-stdlib','dynamic-control',set()),
          ('python-3.12-stdlib','hidden-output',{'REQ-001:1','REQ-001:2','REQ-001:3'}),
          ('python-3.12-stdlib','selection-fixed',set()),('python-3.12-stdlib','selection-broken',{'REQ-001:1'})]
if os.environ.get('BROWSER_TEST_VARIANT'):
    cases=[c for c in cases if c[1]==os.environ['BROWSER_TEST_VARIANT']]
    assert cases,'Unknown internal browser test variant'
evaluation='''import json,sys
from dev_agent import verification_plan
p=json.load(sys.stdin); print(json.dumps(verification_plan.evaluate(p['plan'],p['evidence']['observations'])))'''
root=Path(os.environ.get('BROWSER_TEST_EVIDENCE') or tempfile.mkdtemp(prefix='browser-interpreter-'))
root.mkdir(parents=True,exist_ok=True)
for index,(runtime,variant,expected_failures) in enumerate(cases):
    manifest=json.loads(subprocess.check_output(backend+['python','tests/browser_runtime_probe.py',runtime,variant]))
    source=root/f'{index}-manifest.json';source.write_text(json.dumps(manifest))
    output=root/f'{index}-observed'
    completed=subprocess.run(['bash','scripts/run-verification.sh',str(source),str(output)],capture_output=True,timeout=420)
    (root/f'{index}-stderr.log').write_bytes(completed.stderr)
    assert completed.returncode==0,completed.stderr.decode()[-4000:]
    evidence=json.loads(completed.stdout)
    results=json.loads(subprocess.check_output(backend+['python','-c',evaluation],
        input=json.dumps({'plan':manifest['plan'],'evidence':evidence}).encode()))
    actual_failures={r['id'] for r in results if not r['passed']}
    assert actual_failures==expected_failures,(runtime,variant,actual_failures,expected_failures)
    assert all(r['screenshot']['sha256'] for r in results)
    assert any(s['box'] for r in results for s in r['responses'])
    if variant=='external':assert any('Blocked destination:' in message for r in results for message in r['console_errors'])
    if variant=='missing-control':assert any(s['error'] for r in results for s in r['responses'])
    print(json.dumps({'runtime':runtime,'variant':variant,'detected':sorted(actual_failures),'passed':True}),flush=True)
print('PASS: real Python/Node browser observations, API denial, private mounts, positive and defect controls',flush=True)

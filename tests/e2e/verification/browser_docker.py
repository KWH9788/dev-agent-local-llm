"""Real isolated browser interpreter: positives, independent defects and boundary regressions."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
from time import monotonic
from qa_baseline import CONTROLS, report
from qa_repeat import resources

compose=['docker','compose','-f','config/compose/compose.yaml']
backend=compose+['exec','-T','-e','PYTHONPATH=/app/src:/app','backend']
cases=[('python-3.12-stdlib','fixed',set()),('python-3.12-stdlib','bad-event',{'REQ-001:1','REQ-001:3'}),
       ('node-22-stdlib','fixed',set()),('node-22-stdlib','bad-validation',{'REQ-001:2'}),
       ('python-3.12-stdlib','console',{'REQ-001:1','REQ-001:2','REQ-001:3'}),
       ('python-3.12-stdlib','external',{'REQ-001:1','REQ-001:2','REQ-001:3'}),
       ('python-3.12-stdlib','missing-control',{'REQ-001:1','REQ-001:2'})]
cases += [('python-3.12-stdlib','dynamic-control',set()),
          ('python-3.12-stdlib','compiled-literal',set()),
          ('python-3.12-stdlib','bound-control',set()),
          ('python-3.12-stdlib','bound-replaced',{'REQ-001:1'}),
          ('python-3.12-stdlib','bound-ambiguous',{'REQ-001:1','REQ-001:2','REQ-001:3'}),
          ('python-3.12-stdlib','hidden-output',{'REQ-001:1','REQ-001:2','REQ-001:3'}),
          ('python-3.12-stdlib','selection-fixed',set()),('python-3.12-stdlib','selection-broken',{'REQ-001:1'})]
cases += [('python-3.12-stdlib','unreadable-property',{'REQ-001:1'}),
          ('python-3.12-stdlib','uneditable-control',{'REQ-001:1','REQ-001:2'})]
cases.append(('python-3.12-stdlib','bad-event-missing-control',{'REQ-001:1','REQ-001:2','REQ-001:3'}))
cases += [('python-3.12-stdlib','storage-fixed',set()),
          ('python-3.12-stdlib','storage-volatile',{'REQ-001:1','REQ-001:3','REQ-001:4'}),
          ('python-3.12-stdlib','storage-empty-editor',{'REQ-001:1'}),
          ('python-3.12-stdlib','storage-uncommitted',{'REQ-001:4'}),
          ('python-3.12-stdlib','storage-stale-view',{'REQ-001:4'}),
          ('python-3.12-stdlib','editor-button-missing',{'REQ-001:1','REQ-001:4'})]
cases.append(('python-3.12-stdlib','plain-row-text',set()))
cases += [('python-3.12-stdlib','scoped-removed',set()),
          ('python-3.12-stdlib','scoped-hidden',{'REQ-001:1'}),
          ('python-3.12-stdlib','scoped-missing',{'REQ-001:1'})]
cases += [('python-3.12-stdlib','empty-collection',set()),
          ('python-3.12-stdlib','retained-collection',{'REQ-001:1'}),
          ('python-3.12-stdlib','missing-collection',{'REQ-001:1'})]
cases += [('python-3.12-stdlib','inventory-table-empty',set()),
          ('python-3.12-stdlib','inventory-table-retained',{'REQ-001:1'}),
          ('python-3.12-stdlib','inventory-table-missing',{'REQ-001:1'}),
          ('python-3.12-stdlib','inventory-table-ambiguous',{'REQ-001:1'})]
cases += [('python-3.12-stdlib', 'exact-message-shown', set()),
          ('python-3.12-stdlib', 'exact-message-missing', {'REQ-001:2'})]
cases += [('python-3.12-stdlib', 'accessible-name-normal', set()),
          ('python-3.12-stdlib', 'accessible-name-mismatch', {'REQ-001:1'}),
          ('python-3.12-stdlib', 'accessible-name-missing', {'REQ-001:1'}),
          ('python-3.12-stdlib', 'accessible-name-ambiguous', {'REQ-001:1'})]
cases += [('python-3.12-stdlib', 'editable-name-normal', set()),
          ('python-3.12-stdlib', 'editable-name-mismatch', {'REQ-001:1'}),
          ('python-3.12-stdlib', 'editable-name-missing', {'REQ-001:1'}),
          ('python-3.12-stdlib', 'editable-name-ambiguous', {'REQ-001:1'})]
cases += [('python-3.12-stdlib', 'scoped-entry-normal', set()),
          ('python-3.12-stdlib', 'scoped-entry-misnamed', {'REQ-001:1'}),
          ('python-3.12-stdlib', 'scoped-entry-wrong-field', {'REQ-001:1'})]
cases += [('python-3.12-stdlib', 'retained-display', set()),
          ('python-3.12-stdlib', 'changed-display', {'REQ-001:1'}),
          ('python-3.12-stdlib', 'closed-editor-on-rejection', {'REQ-001:1'})]
cases += [('python-3.12-stdlib', 'replacement-committed', set()),
          ('python-3.12-stdlib', 'replacement-appended', {'REQ-001:1'})]
cases += [('python-3.12-stdlib', 'replacement-checkpoints', set()),
          ('python-3.12-stdlib', 'replacement-stale-prefill', {'REQ-001:1'})]
cases += [('python-3.12-stdlib', 'visit-blank-rejected', set()),
          ('python-3.12-stdlib', 'visit-blank-stored', {'REQ-001:1'}),
          ('python-3.12-stdlib', 'visit-blank-silent', {'REQ-001:1'}),
          ('python-3.12-stdlib', 'visit-public-created', set()),
          ('python-3.12-stdlib', 'visit-public-hidden', {'REQ-001:1'})]
cases += [('python-3.12-stdlib', 'editor-readback-current', set()),
          ('python-3.12-stdlib', 'editor-readback-stale', {'REQ-001:1'})]
cases += [('python-3.12-stdlib', 'setup-checkpoints', set()),
          ('python-3.12-stdlib', 'setup-export-stuck', {'REQ-001:1'}),
          ('python-3.12-stdlib', 'setup-help-hidden', {'REQ-001:1'})]
if os.environ.get('BROWSER_TEST_VARIANT'):
    cases=[c for c in cases if c[1]==os.environ['BROWSER_TEST_VARIANT']]
    assert cases,'Unknown internal browser test variant'
evaluation='''import json,sys
from dev_agent.engines.qa.verification import verification_plan
p=json.load(sys.stdin); print(json.dumps(verification_plan.evaluate(p['plan'],p['evidence']['observations'])))'''
root=Path(os.environ.get('BROWSER_TEST_EVIDENCE') or tempfile.mkdtemp(prefix='browser-interpreter-'))
root.mkdir(parents=True,exist_ok=True)
tracked = {name for _, _, normal, _, defects in CONTROLS for name in [normal, *defects]}
baseline = {}


def save_baseline():
    data = report(baseline)
    data.update(revision=os.getenv('GITHUB_SHA'), browser='dev-agent-browser:1.56.0',
                viewport=[960, 640], timeout_seconds=420, retries=0)
    (root/'qa-baseline.json').write_text(json.dumps(data, indent=2))
    return data


full_run = not os.environ.get('BROWSER_TEST_VARIANT')
if os.environ.get('QA_REPEAT_ONLY') == '1':
    cases = [case for case in cases if case[1] in tracked]
if full_run:
    save_baseline()
fixtures='''import json,sys
from tests.probes.browser_runtime_probe import manifest
print(json.dumps([manifest(runtime,variant) for runtime,variant in json.load(sys.stdin)],ensure_ascii=False))'''
manifests=json.loads(subprocess.check_output(backend+['python','-c',fixtures],
    input=json.dumps([(runtime,variant) for runtime,variant,_ in cases]).encode()))
assert len(manifests)==len(cases)
if full_run and os.environ.get('QA_REPEAT_ONLY') != '1':
    import button_observer
    button_observer.check(next(m['generation'] for m in manifests
                               if m['generation']['implementation']['interface']=='browser-static'),root,backend)
for index,(runtime,variant,expected_failures) in enumerate(cases):
    manifest=manifests[index]
    source=root/f'{index}-manifest.json';source.write_text(json.dumps(manifest))
    if variant in ('fixed','empty-collection','scoped-removed'):
        generation=root/f'{index}-generation.json';generation.write_text(json.dumps(manifest['generation']))
        inventory=subprocess.run(['bash','scripts/runtime/verification/run-ui-interface.sh',str(generation),str(root/f'{index}-interface')],
            capture_output=True,timeout=180)
        assert inventory.returncode==0,inventory.stderr.decode()[-4000:]
        snapshot=json.loads(inventory.stdout)
        assert snapshot['generation_id']==manifest['generation']['id']
        assert snapshot['files_sha256']==manifest['generation']['files_sha256']
        assert all(set(c)=={'role','tag','input_type','aria_label','label','visible_text'} for c in snapshot['controls'])
        counts=snapshot['region_counts']
        if variant=='fixed':
            assert any(c['role']=='button' and c['visible_text']=='Add' for c in snapshot['controls'])
            assert any(r['aria_label']=='Value' for r in snapshot['named_regions'])
        elif variant=='empty-collection':
            assert counts['list']==1 and counts['listbox']==0 and counts['table']==1
            assert any(r['aria_label']=='Receipt history' for r in snapshot['named_regions'])
            assert 'Private record' not in inventory.stdout.decode()
        else:
            assert counts['list']==2
        (root/f'{index}-interface.json').write_text(json.dumps(snapshot))
    output=root/f'{index}-observed'
    measured = full_run and variant in tracked and runtime == 'python-3.12-stdlib'
    if measured:
        baseline[variant] = dict(plan=manifest['plan_sha256'], index=index,
                                 files=manifest['generation']['files_sha256'], reason='interrupted')
        save_baseline()
    with resources(baseline.get(variant)):
        started = monotonic()
        completed=subprocess.run(['bash','scripts/runtime/verification/run-verification.sh',str(source),str(output)],capture_output=True,timeout=420)
        (root/f'{index}-stderr.log').write_bytes(completed.stderr)
        assert completed.returncode==0,completed.stderr.decode()[-4000:]
        evidence=json.loads(completed.stdout)
        results=json.loads(subprocess.check_output(backend+['python','-c',evaluation],
            input=json.dumps({'plan':manifest['plan'],'evidence':evidence}).encode()))
        elapsed = monotonic() - started
    if measured:
        del baseline[variant]['reason']
        baseline[variant].update(seconds=elapsed, results=[
            {k: r[k] for k in ('id','passed','mismatch_steps','incomplete_steps')} for r in results])
        save_baseline()
    actual_failures={r['id'] for r in results if not r['passed']}
    assert actual_failures==expected_failures,(runtime,variant,actual_failures,expected_failures)
    if variant == 'setup-export-stuck':
        assert results[0]['mismatch_steps'] == [6], results[0]['mismatch_steps']
    if variant == 'setup-help-hidden':
        assert results[0]['mismatch_steps'] == [7, 11], results[0]['mismatch_steps']
    incomplete={r['id'] for r in results if r['incomplete_steps']}
    expected_incomplete=expected_failures if variant in ('missing-control','bound-replaced','bound-ambiguous',
        'unreadable-property','uneditable-control') else set()
    if variant=='storage-volatile':expected_incomplete={'REQ-001:3'}
    if variant=='storage-stale-view':
        failure=results[3]
        assert failure['mismatch_steps'][:2]==[10,12],failure['mismatch_steps']
        assert failure['responses'][7]['actual']=='Quartz'
        assert failure['responses'][9]['actual']=='Ochre'
        assert failure['responses'][-1]['actual']=='Quartz'
    if variant=='editor-button-missing':
        expected_incomplete={'REQ-001:1','REQ-001:4'}
        assert results[0]['mismatch_steps']==[11]
        assert results[0]['incomplete_steps'][0]==12
    if variant in ('scoped-missing','missing-collection'):expected_incomplete={'REQ-001:1'}
    if variant in ('inventory-table-missing','inventory-table-ambiguous'):expected_incomplete={'REQ-001:1'}
    if variant in ('inventory-table-empty','inventory-table-retained'):
        assert results[0]['responses'][0]['actual'] == 1
        assert results[0]['responses'][2]['actual'] == (0 if variant=='inventory-table-empty' else 1)
    if variant=='bad-event-missing-control':
        expected_incomplete={'REQ-001:1','REQ-001:2'}
        assert [r['mismatch_steps'] for r in results]==[[5,7],[],[2]]
    if variant=='exact-message-missing':
        assert results[1]['mismatch_steps'] == [4]
    if variant.startswith('visit-blank-'):
        message, count = results[0]['responses'][-2:]
        assert message['actual'] is (variant != 'visit-blank-silent')
        assert count['actual'] == (1 if variant == 'visit-blank-stored' else 0)
    if variant.startswith('visit-public-'):
        assert results[0]['responses'][-1]['actual'] is (variant == 'visit-public-created')
    if variant == 'accessible-name-mismatch':
        assert results[0]['mismatch_steps'] == [1]
        assert results[0]['responses'][0]['actual'] == 'Share: "alerts"'
    if variant in ('accessible-name-missing', 'accessible-name-ambiguous'):
        expected_incomplete = expected_failures
        response = results[0]['responses'][0]
        assert response['actual'] is None
        assert response['count'] == (0 if variant == 'accessible-name-missing' else 2)
    if variant == 'editable-name-mismatch':
        assert results[0]['mismatch_steps'] == [2]
        assert results[0]['responses'][1]['actual'] == 'Lookup'
    if variant in ('editable-name-missing', 'editable-name-ambiguous'):
        expected_incomplete = expected_failures
        response = results[0]['responses'][1]
        assert response['actual'] is None
        assert response['count'] == (0 if variant == 'editable-name-missing' else 2)
    if variant.startswith('scoped-entry-'):
        mismatches = {'scoped-entry-normal':[], 'scoped-entry-misnamed':[1],
                      'scoped-entry-wrong-field':[4,5]}
        assert results[0]['mismatch_steps'] == mismatches[variant]
        responses = results[0]['responses']
        assert responses[2]['count'] == 1 and responses[2]['error'] == ''
        assert [row['actual'] for row in responses[3:]] == (
            ['West','East'] if variant == 'scoped-entry-wrong-field' else ['East','Central'])
    if variant in ('retained-display', 'changed-display', 'closed-editor-on-rejection'):
        responses = results[0]['responses']
        assert responses[0]['actual'] is True and responses[-3]['actual'] is True
        assert responses[-2]['box'] is None and responses[-2]['actual'] == (0 if variant == 'changed-display' else 1)
        assert responses[-1]['actual'] is (variant != 'closed-editor-on-rejection')
        assert results[0]['mismatch_steps'] == ([len(responses)-1] if variant == 'changed-display' else [])
        if variant == 'closed-editor-on-rejection':
            expected_incomplete = {'REQ-001:1'}
            assert responses[-1]['count'] == 0 and results[0]['incomplete_steps'] == [len(responses)]
    if variant in ('replacement-committed', 'replacement-appended'):
        responses = results[0]['responses']
        assert responses[-3]['op'] == 'reload' and responses[-2]['actual'] is True
        assert responses[-1]['actual'] == (0 if variant == 'replacement-committed' else 1)
        assert results[0]['mismatch_steps'] == ([] if variant == 'replacement-committed' else [len(responses)])
    if variant in ('replacement-checkpoints','replacement-stale-prefill'):
        responses = results[0]['responses']
        assert [row['actual'] for row in responses[2:4]] == [True,True]
        assert responses[7]['actual'] == ('Quartz' if variant=='replacement-checkpoints' else '')
        assert results[0]['mismatch_steps'] == ([] if variant=='replacement-checkpoints' else [8])
        assert responses[-1]['actual'] == 0
    if variant in ('editor-readback-current', 'editor-readback-stale'):
        responses = results[0]['responses']
        assert responses[-3]['actual'] is True and responses[-2]['op'] == 'click'
        assert responses[-1]['actual'] == ('Wide' if variant == 'editor-readback-current' else 'Narrow')
        assert results[0]['mismatch_steps'] == ([] if variant == 'editor-readback-current' else [len(responses)])
    assert incomplete==expected_incomplete,(variant,incomplete,expected_incomplete)
    assert all(r['screenshot']['sha256'] for r in results)
    assert any(s['box'] for r in results for s in r['responses'])
    if variant=='external':assert any('Blocked destination:' in message for r in results for message in r['console_errors'])
    if variant=='missing-control':assert any(s['error'] for r in results for s in r['responses'])
    print(json.dumps({'runtime':runtime,'variant':variant,'detected':sorted(actual_failures),
                      'observation_incomplete':sorted(incomplete),'passed':True}),flush=True)
if full_run:
    assert set(baseline) == tracked
    print('QA_BASELINE_V1', json.dumps(save_baseline()), flush=True)
print('PASS: real Python/Node browser observations, API denial, private mounts, positive and defect controls',flush=True)

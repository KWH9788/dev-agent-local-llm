"""Internal developer audit only. Never supplied to the product or model."""
import hashlib,json,sys
from pathlib import Path
from dev_agent.engines.qa.verification import verification_plan
root=Path(sys.argv[1]);summary={'classification':'Observed development regressions; not blind evaluation or general success rate','runs':[]}
def blocks(case):return [[case['steps'][i-1] for i in c['step_indices']] for c in case['coverage']]
def text(steps,value):return any(s['op']=='expect' and s['property']=='text' and s['value']==value for s in steps)
def empty_input(steps):return any(s['op']=='expect' and s['property']=='value' and s['value']=='' for s in steps)
def clicks(steps):return [(i,s['target'].get('name',s['target']['value'])) for i,s in enumerate(steps) if s['op']=='click']
def segments(steps):
 c=clicks(steps)
 return [(name,steps[i+1:c[n+1][0] if n+1<len(c) else len(steps)]) for n,(i,name) in enumerate(c)]
def clear_error(steps):return any(s['op']=='expect' and ((s['property']=='text' and s['value']=='') or (s['property']=='visible' and s['value'] is False)) for s in steps)
def reset(steps):return any(name=='Reset' for _,name in clicks(steps)) and text(steps,'Untitled') and text(steps,'OFF') and empty_input(steps)
def settings_checks(case):
 b=blocks(case);checks={}
 if case['id'].endswith(':1'):
  checks['initial']=text(b[0],'Untitled') and text(b[0],'OFF') and empty_input(b[0])
  seg=segments(b[1]);checks['toggle_both_states']=len(seg)==2 and text(seg[0][1],'ON') and text(seg[1][1],'OFF')
  checks['apply_name']=any(s['op']=='fill' and s['value']=='Hello' for s in b[2]) and any(n=='Apply' for _,n in clicks(b[2])) and text(b[2],'Hello')
  checks['reset_all']=reset(b[3])
 elif case['id'].endswith(':2'):
  checks['prepare_prior_state']=text(b[0],'Hello') and text(b[0],'ON') and len(clicks(b[0]))>=2
  for index,label in ((1,'empty'),(2,'whitespace')):
   steps=b[index];fills=[s['value'] for s in steps if s['op']=='fill']
   checks[label+'_input']=any((v=='' if index==1 else isinstance(v,str) and bool(v) and not v.strip()) for v in fills)
   checks[label+'_preserves_state_and_error']=any(n=='Apply' for _,n in clicks(steps)) and all(text(steps,v) for v in ('Hello','ON','Enter a name'))
  checks['reset_all_and_error']=reset(b[3]) and clear_error(b[3])
 else:
  names=[name for _,name in clicks(case['steps'])]
  checks['public_operations']=case.get('access')=='public' and 'Apply' in names and 'Reset' in names and any(n in ('OFF','ON') for n in names)
 return checks

def lamp_checks(case):
 steps=case['steps'];seg=segments(steps);names=[name for name,_ in seg]
 def enabled(part):return all(any(s['op']=='expect' and s['property']=='enabled' and s['value'] is True and s['target'].get('name',s['target']['value'])==n for s in part) for n in ('On','Off'))
 checks={}
 if case['id'].endswith(':3'):
  checks['public_action_and_state']=case.get('access')=='public' and 'On' in names and any(n=='On' and text(part,'ON') for n,part in seg)
 else:
  checks['all_approved_actions']=names==(['On','Off'] if case['id'].endswith(':1') else ['Off','Off','On','On'])
  checks['state_after_every_action']=all(text(part,'ON' if name=='On' else 'OFF') for name,part in seg)
  before=steps[:clicks(steps)[0][0]] if seg else steps
  checks['enabled_initially_and_after_every_action']=enabled(before) and all(enabled(part) for _,part in seg)
 return checks
for folder in sorted([*root.glob('alignment-v[1-6]'),*root.glob('conditions-live-v[12]')]):
 p=folder/'planning-summary.json'
 if not p.exists():continue
 for event in json.loads(p.read_text())['cases']:
  row={key:event[key] for key in ('app','generation_id','outcome','plan_sha256','elapsed_seconds','model_calls') if key in event}
  row['protocol_run']=folder.name
  if 'error' in event:row['error_category']=event['error'].split(':')[0]
  trace=json.loads((folder/(event['app']+'-trace.json')).read_text())
  row['protocol_sha256']=sorted({e['protocol_sha256'] for e in trace})
  row['reviews']=[{'scenario_id':e['scenario_id'],'conditions':[{'condition_index':r.get('condition_index'),'scope':r.get('scope'),'status':r['status'],'reference_count':len(r['observations'])} for r in e['payload'].get('expected_conditions',[])]} for e in trace if e['stage']=='review']
  if event['outcome']=='accepted_plan':
   m=json.loads((folder/(event['app']+'-manifest.json')).read_text())
   latest={e['scenario_id']:e['payload'] for e in trace if e['stage']=='proposal'}
   row['single_literal_assertions']=sum(s.get('op')=='expect' and s.get('property')=='text' and s.get('target',{}).get('by')=='text' and 'value' not in s for p in latest.values() for block in p.get('procedures',[]) for s in block['steps'])
   row['files_sha256']=m['generation']['files_sha256'];row['session_id']=m['session_id'];row['attempt_id']=m['attempt_id'];row['document_id']=m['generation']['document_id'];row['document_version']=m['generation']['document_version'];row['cases']=[]
   for case in m['plan']['cases']:
    flags=(lamp_checks if event['app']=='lamp' else settings_checks)(case)
    row['cases'].append({'id':case['id'],'operations':len(case['steps']),'audit':flags,'audit_passed':all(flags.values())})
   e=folder/(event['app']+'-evidence.json')
   if event['app']=='settings' and folder.name=='alignment-v1':e=folder/'settings-evidence-new-image.json'
   if e.exists() and e.stat().st_size:
    results=verification_plan.evaluate(m['plan'],json.loads(e.read_text())['observations'])
    for case,result in zip(row['cases'],results):
     case.update(browser_passed=result['passed'],failed_operation_indices=[i for i,r in enumerate(result['responses'],1) if r['error']],screenshot_sha256=result['screenshot']['sha256'])
   row['whole_app_verified']=all(c['audit_passed'] and c.get('browser_passed',False) for c in row['cases'])
  summary['runs'].append(row)
print(json.dumps(summary,ensure_ascii=False,indent=2))

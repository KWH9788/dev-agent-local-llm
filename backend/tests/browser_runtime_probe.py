"""Frozen internal app/plan pairs for the real interpreter, separate from model inference."""
import copy
import hashlib
import json
import sys
from uuid import uuid4

from dev_agent import verification_plan
from browser_fixture import PLAN,IMPLEMENTATION,document,files,value
from ui_fixture import attach
from verification_fixture import NODE_FIXED,NODE_IMPLEMENTATION


def manifest(runtime,variant):
    doc=document();plan=copy.deepcopy(PLAN)
    source=files()
    implementation=IMPLEMENTATION
    if runtime=='node-22-stdlib':
        source=attach(NODE_FIXED,runtime)
        implementation={**NODE_IMPLEMENTATION,'interface':'browser-ui'}
        scenario=doc['content']['requirements'][0]['scenarios'][2]
        scenario['steps']=['Open the public screen','Request GET /notes without API key','Inspect private file boundary']
        scenario['expected']='Public screen shows Value 0. GET /notes returns HTTP 401 application/json {}. Private file presence checks are all false.'
        private=['test_app.py','test_app.mjs','README.md','generation.json','input.json','/var/run/docker.sock']
        plan['cases'][2]={'id':'REQ-001:3','access':'restricted','steps':[value(0),
            {'op':'http','request':{'method':'GET','path':'/notes','headers':{},'body':None,
                'expected':{'status':401,'content_type':'application/json','format':'json','body':{}}}},
            {'op':'http','request':{'method':'GET','path':'/sandbox-check','headers':{},'body':None,
                'expected':{'status':200,'content_type':'application/json','format':'json','body':{p:False for p in private}}}}],
            'coverage':[{'source_step':i,'step_indices':[i],'rationale':reason} for i,reason in enumerate(
                ['Observe initial screen','Direct unauthenticated API denial','Observe no private mounts in customer process'],1)]}
    js=source['static/js/main.js']
    if variant=='bad-event':js=js.replace('value.textContent=Number(value.textContent)+Number(amount.value);','value.textContent=Number(value.textContent);')
    elif variant=='bad-validation':js=js.replace('if(!valid(amount.value))','if(false)')
    elif variant=='console':js+='\nsetTimeout(()=>{throw new Error("Synthetic app error")},0);'
    elif variant=='external':js+='\nfetch("http://198.51.100.9/should-not-leave").catch(()=>{});'
    elif variant=='missing-control':source['static/index.html']=source['static/index.html'].replace('>Reset</button>','>Gone</button>')
    elif variant!='fixed':raise ValueError('Unknown internal defect variant')
    source['static/js/main.js']=js
    plan=verification_plan.validate(plan,doc,implementation)
    return {'generation':{'id':str(uuid4()),'status':'completed','files':source,'implementation':implementation,
            'document':doc,'files_sha256':{n:hashlib.sha256(t.encode()).hexdigest() for n,t in source.items()}},
        'plan':plan,'plan_sha256':verification_plan.digest(plan),'attempt_id':str(uuid4()),'session_id':str(uuid4())}


if __name__=='__main__':print(json.dumps(manifest(sys.argv[1],sys.argv[2]),ensure_ascii=False))

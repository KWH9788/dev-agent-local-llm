"""Synthetic static transport fixture, never a model input or product template."""
import json

STATIC={
    'static/index.html':'''<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="/static/styles/main.css"></head><body>
<h1>Asset transport fixture</h1><label>Amount<input id="amount" value="1"></label>
<output aria-label="Value" id="value">0</output><button id="add">Add</button>
<button id="reset">Reset</button><p id="error" role="alert"></p>
<script type="module" src="/static/js/main.js"></script></body></html>''',
    'static/styles/main.css':'output { color: rgb(17, 99, 53); }',
    'static/js/parts/amount.js':"export const valid = value => /^[1-9]$/.test(value);",
    'static/js/main.js':'''import {valid} from './parts/amount.js';
const amount=document.querySelector('#amount'), value=document.querySelector('#value'), error=document.querySelector('#error');
document.querySelector('#add').onclick=()=>{if(!valid(amount.value)){error.textContent='Invalid amount';return;}
value.textContent=Number(value.textContent)+Number(amount.value);error.textContent='';};
document.querySelector('#reset').onclick=()=>{value.textContent='0';amount.value='1';error.textContent='';};'''}


def attach(files,runtime):
    result={**files,**STATIC}
    mapping={'/':'static/index.html',**{'/'+name:name for name in STATIC}}
    private=['test_app.py','test_app.mjs','README.md','generation.json','input.json','/var/run/docker.sock']
    if runtime=='python-3.12-stdlib':
        adapter=f'''
from pathlib import Path
_original_get=Handler.do_GET
def _static_get(self):
    paths={mapping!r}
    if self.path=='/sandbox-check':
        return self.send_json(200,{{name:Path(name).exists() for name in {private!r}}})
    if self.path in paths:
        path=Path(paths[self.path]); data=path.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type',{{'.html':'text/html','.css':'text/css','.js':'text/javascript'}}[path.suffix])
        self.end_headers();self.wfile.write(data);return
    if self.path.startswith('/static/'):
        self.send_response(404);self.end_headers();return
    return _original_get(self)
Handler.do_GET=_static_get
'''
        result['app.py']=files['app.py'].replace('if __name__ == "__main__":',adapter+'\nif __name__ == "__main__":')
    else:
        adapter=f'''
  const paths={json.dumps(mapping)};
  if(request.url==='/sandbox-check'){{response.writeHead(200,{{'Content-Type':'application/json'}});
    response.end(JSON.stringify(Object.fromEntries({json.dumps(private)}.map(name=>[name,existsSync(name)]))));return;}}
  if(request.method==='GET' && Object.hasOwn(paths,request.url)){{
    const name=paths[request.url];response.writeHead(200,{{'Content-Type':{{html:'text/html',css:'text/css',js:'text/javascript'}}[name.split('.').at(-1)]}});
    response.end(readFileSync(name));return;
  }}
  if(request.url.startsWith('/static/')){{response.writeHead(404);response.end();return;}}
'''
        result['app.mjs']="import {readFileSync,existsSync} from 'node:fs';\n"+files['app.mjs'].replace(
            'const server = http.createServer((request, response) => {',
            'const server = http.createServer((request, response) => {'+adapter)
    return result

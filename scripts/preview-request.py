"""One bounded loopback request, executed only in the trusted observer sidecar."""
import base64
import http.client
import json
import sys

value = json.load(sys.stdin)
connection = http.client.HTTPConnection('127.0.0.1',8080,timeout=5)
try:
    headers={k:v for k,v in value.get('headers',{}).items()
             if k.lower() in ('content-type','accept','x-api-key','authorization')}
    connection.request(value['method'],value['path'],body=base64.b64decode(value.get('body','')),headers=headers)
    response=connection.getresponse()
    raw=response.read(1048577)
    if len(raw)>1048576:
        raise ValueError('Preview response exceeds 1 MiB')
    print(json.dumps({'status':response.status,'content_type':response.getheader('Content-Type','text/plain'),
                      'body':base64.b64encode(raw).decode()}))
finally:
    connection.close()

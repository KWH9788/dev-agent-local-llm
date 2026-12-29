"""Observe fixed loopback HTTP requests in a separate container from customer code."""

import http.client
import json
import socket
import sys
import time

def observe(step):
    connection = http.client.HTTPConnection("127.0.0.1", 8080, timeout=2)
    actual = {"status": 0, "content_type": "", "body": "", "error": ""}
    try:
        body = None if step["body"] is None else json.dumps(step["body"], ensure_ascii=False).encode()
        connection.request(step["method"], step["path"], body=body, headers=step["headers"])
        response = connection.getresponse()
        raw = response.read(65537)
        actual.update(status=response.status, content_type=response.getheader("Content-Type", "")[:200],
                      body=raw[:65536].decode("utf-8", errors="replace").replace("\x00", "\\0"))
        if len(raw) > 65536:
            actual["error"] = "Response exceeds 65536 bytes"
    except (OSError, ValueError, http.client.HTTPException) as error:
        actual["error"] = str(error)[:1000]
    finally:
        connection.close()
    return actual


if __name__=='__main__':
    case=json.load(sys.stdin)
    deadline=time.monotonic()+20
    while time.monotonic()<deadline:
        try:
            with socket.create_connection(('127.0.0.1',8080),timeout=.5):break
        except OSError:time.sleep(.2)
    print(json.dumps({'id':case['id'],'responses':[observe(step) for step in case['steps']]},ensure_ascii=False))

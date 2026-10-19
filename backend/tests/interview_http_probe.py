"""Run through nginx against a dedicated test database, never production."""

import json
import sys
import urllib.error
import urllib.request
from uuid import uuid4

base = sys.argv[1].rstrip("/") + "/api/interview"


def request(path="", body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=115) as response:
        return json.load(response)


if sys.argv[2] == "write":
    body = {"request_id": str(uuid4()), "content": "검증용 앱입니다. 사용자 역할을 질문해 주세요."}
    result = request("/turns", body)
    expected = "completed" if len(sys.argv) > 3 and sys.argv[3] == "live" else "failed"
    assert result["status"] == expected, result
    assert request("/turns", body)["sequence"] == result["sequence"]
    assert any(t["request_id"] == body["request_id"] for t in request()["turns"])
    try:
        request("/turns", {"request_id": str(uuid4()), "content": " "})
    except urllib.error.HTTPError as error:
        assert error.code == 422, error.code
    else:
        raise AssertionError("Blank input accepted")
    print("PASS HTTP: persisted turn, duplicate protection, input validation; status=" + expected)
else:
    assert any(t["content"] == "검증용 앱입니다. 사용자 역할을 질문해 주세요." for t in request()["turns"])
    print("PASS HTTP: interview preserved after container recreation")

"""Run through nginx against a dedicated test database, never production."""

import json
import sys
import urllib.error
import urllib.request
from uuid import uuid4

base = sys.argv[1].rstrip("/") + "/api/projects"


def request(path="", body=None, method=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req, timeout=115) as response:
        return json.load(response)


def expect_error(status, path, body=None, method=None):
    try:
        request(path, body, method)
    except urllib.error.HTTPError as error:
        assert error.code == status, error.code
    else:
        raise AssertionError(f"Expected HTTP {status}")


if sys.argv[2] == "write":
    creation = {"request_id": str(uuid4()), "title": "HTTP 보존 검증 프로젝트"}
    project = request(body=creation)
    assert request(body=creation)["id"] == project["id"]
    path = f"/{project['id']}/interview"
    assert request(path)["turns"] == []
    body = {"request_id": str(uuid4()), "content": "검증용 앱입니다. 사용자 역할을 질문해 주세요."}
    result = request(path + "/turns", body)
    expected = "completed" if len(sys.argv) > 3 and sys.argv[3] == "live" else "failed"
    assert result["status"] == expected, result
    assert request(path + "/turns", body)["sequence"] == result["sequence"]
    assert request(path)["turns"][0]["request_id"] == body["request_id"]
    expect_error(422, path + "/turns", {"request_id": str(uuid4()), "content": " "})
    other = request(body={"request_id": str(uuid4()), "title": "HTTP 삭제 검증 프로젝트"})
    other_path = f"/{other['id']}"
    assert request(other_path + "/interview")["turns"] == []
    expect_error(409, other_path + "/interview/turns", body)
    expect_error(409, other_path, {"title": "틀린 이름"}, "DELETE")
    assert request(other_path, {"title": other["title"]}, "DELETE")["deleted_id"] == other["id"]
    expect_error(404, other_path + "/interview")
    expect_error(404, other_path + "/interview/turns", {"request_id": str(uuid4()), "content": "삭제 후 요청"})
    assert request(path)["turns"][0]["request_id"] == body["request_id"]
    print("PASS HTTP: project creation/resume, isolation, confirmation/deletion, idempotency; status=" + expected)
else:
    project = next(p for p in request()["projects"] if p["title"] == "HTTP 보존 검증 프로젝트")
    assert any(t["content"] == "검증용 앱입니다. 사용자 역할을 질문해 주세요." for t in request(f"/{project['id']}/interview")["turns"])
    print("PASS HTTP: project and interview preserved after container recreation")

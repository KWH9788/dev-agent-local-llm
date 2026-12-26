"""Exercise draft API through nginx and verify persistence after recreation."""
import json
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

from tests.unit.requirements.test_requirements import CONTENT
from tests.unit.requirements.test_approval import ready_content
from dev_agent.platform.models import model

base = sys.argv[1].rstrip("/") + "/api/projects"


def request(path="", body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=115) as response:
        return json.load(response)


def expect_error(status, path, body=None):
    try:
        request(path, body)
    except urllib.error.HTTPError as error:
        assert error.code == status, error.code
    else:
        raise AssertionError(f"Expected HTTP {status}")


def duration(row):
    return (datetime.fromisoformat(row["finished_at"]) - datetime.fromisoformat(row["created_at"])).total_seconds()


class Handler(BaseHTTPRequestHandler):
    draft_content = CONTENT

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        is_document = body["max_tokens"] == 4096
        answer = json.dumps(self.draft_content, ensure_ascii=False) if is_document else "타인 업무 요청은 어떻게 처리하나요?"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"model": model.MODEL, "choices": [{"message": {"content": answer}, "finish_reason": "stop"}]}).encode())

    def log_message(self, *args):
        pass


if sys.argv[2] == "serve":
    Handler.draft_content = ready_content()
    ThreadingHTTPServer(("127.0.0.1", 19091), Handler).serve_forever()
elif sys.argv[2] == "write":
    live = len(sys.argv) > 3 and sys.argv[3] == "live"
    server = None
    if not live:
        server = ThreadingHTTPServer(("127.0.0.1", 19091), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        project = request(body={"request_id": str(uuid4()), "title": "HTTP 초안 보존 검증"})
        path = f"/{project['id']}"
        assert request(path + "/requirements")["workflow_stage"] == "interview"
        expect_error(409, path + "/requirements", {"request_id": str(uuid4())})
        turn = request(path + "/interview/turns", {"request_id": str(uuid4()), "content": "팀원이 본인 업무를 조회하는 앱입니다. 결제는 제외합니다. 본인 업무 목록을 열면 본인 업무가 표시돼야 합니다. 타인 업무 권한과 오류 처리는 미정입니다. 미정 사항은 추가 질문으로 남겨주세요."})
        assert turn["status"] == "completed", turn
        payload = {"request_id": str(uuid4())}
        first = request(path + "/requirements", payload)
        assert first["status"] == "completed", first
        assert first["content"]["requirements"], first
        assert first["content"]["open_questions"], first
        assert request(path + "/requirements")["workflow_stage"] == "interview"
        print(f"MODEL TIMES: interview={duration(turn):.3f}s first_draft={duration(first):.3f}s")
        if live:
            questions = " ".join(first["content"]["open_questions"])
            excluded = " ".join(first["content"]["out_of_scope"])
            assert "타인" in questions and "오류" in questions, first
            assert "타인" not in excluded and "오류" not in excluded, first
        assert first["source_turns"][0]["sequence"] == turn["sequence"]
        assert request(path + "/requirements", payload) == first
        assert request(path + "/requirements/" + first["id"]) == first
        if live:
            followup = request(path + "/interview/turns", {"request_id": str(uuid4()), "content": "업무 목록에는 업무 제목과 상태를 표시합니다. 정렬 기준은 생성일 내림차순입니다. 타인 업무 권한과 오류 처리는 아직 미정입니다."})
            assert followup["status"] == "completed", followup
        second = request(path + "/requirements", {"request_id": str(uuid4())})
        assert second["version"] == 2 and second["status"] == "completed", second
        if live:
            questions = " ".join(second["content"]["open_questions"])
            assert "필드" not in questions and "항목" not in questions and "정렬" not in questions, second
            assert "타인" in questions and "오류" in questions, second
            assert len(second["source_turns"]) == 2
            print("LIVE UPDATED DRAFT: " + json.dumps(second["content"], ensure_ascii=False))
        assert request(path + "/requirements/" + first["id"]) == first
        other = request(body={"request_id": str(uuid4()), "title": "HTTP 초안 분리 검증"})
        expect_error(404, f"/{other['id']}/requirements/{first['id']}")
        expect_error(409, f"/{other['id']}/requirements", payload)
        expect_error(422, path + "/requirements", {"request_id": "invalid"})
        assert len(request(path + "/requirements")["drafts"]) == 2
        expect_error(409, path + "/requirements/" + second["id"] + "/approval", {"version": 2, "confirmed": True})
        editable = ready_content()
        editable["requirements"][0]["id"] = second["content"]["requirements"][0]["id"]
        edit = {"request_id": str(uuid4()), "base_version": 2, "expected_latest_version": 2,
                "change_note": "테스트 운영자가 권한·예외 시나리오와 미정 사항을 확정", "content": editable}
        third = request(path + "/requirements/" + second["id"] + "/revisions", edit)
        assert third["version"] == 3 and third["parent_id"] == second["id"]
        assert request(path + "/requirements/" + second["id"] + "/revisions", edit) == third
        third_path = path + "/requirements/" + third["id"]
        assert request(third_path + "/review")["can_approve"]
        assert request(path + "/requirements")["workflow_stage"] == "awaiting_approval"
        expect_error(409, third_path + "/approved?version=3")
        expect_error(409, path + "/generations", {"request_id": str(uuid4()), "document_id": third["id"], "version": 3})
        expect_error(422, third_path + "/approval", {"version": 3, "confirmed": False})
        approval = request(third_path + "/approval", {"version": 3, "confirmed": True})
        assert request(third_path + "/approval", {"version": 3, "confirmed": True}) == approval
        assert request(third_path + "/approved?version=3")["approval"] == approval
        assert request(path + "/requirements")["workflow_stage"] == "implementation_ready"
        edit2 = {**edit, "request_id": str(uuid4()), "base_version": 3, "expected_latest_version": 3,
                 "change_note": "승인 후 변경에도 재승인이 필요한지 확인", "content": third["content"]}
        fourth = request(third_path + "/revisions", edit2)
        fourth_path = path + "/requirements/" + fourth["id"]
        assert fourth["version"] == 4
        assert request(fourth_path + "/review")["approval"] is None
        assert request(path + "/requirements")["workflow_stage"] == "awaiting_approval"
        assert request(third_path + "/review")["approval"] == approval
        expect_error(409, third_path + "/approved?version=3")
        expect_error(409, fourth_path + "/approved?version=4")
        expect_error(409, path + "/generations", {"request_id": str(uuid4()), "document_id": fourth["id"], "version": 4})
        expect_error(409, fourth_path + "/approval", {"version": 3, "confirmed": True})
        expect_error(422, fourth_path + "/approval", {"version": 4, "confirmed": "true"})
        approval4 = request(fourth_path + "/approval", {"version": 4, "confirmed": True})
        assert request(fourth_path + "/approved?version=4")["approval"] == approval4
        expect_error(409, third_path + "/revisions", {**edit2, "request_id": str(uuid4())})
        expect_error(404, f"/{other['id']}/requirements/{fourth['id']}/review")
        expect_error(404, f"/{other['id']}/requirements/{fourth['id']}/approval", {"version": 4, "confirmed": True})
        assert len(request(path + "/requirements")["drafts"]) == 4
        print("PASS HTTP approval: edit, parent/ID links, explicit version approval, replay, stale rejection and reapproval")
        print("PASS HTTP drafts: schema, versions, idempotency, source links, isolation; mode=" + ("live" if live else "mock"))
        if live:
            print("LIVE DRAFT CONTENT: " + json.dumps(first["content"], ensure_ascii=False))
    finally:
        if server:
            server.shutdown()
            server.server_close()
else:
    project = next(p for p in request()["projects"] if p["title"] == "HTTP 초안 보존 검증")
    path = f"/{project['id']}/requirements"
    saved = request(path)
    assert saved["workflow_stage"] == "implementation_ready"
    rows = saved["drafts"]
    assert [row["version"] for row in rows] == [4, 3, 2, 1], rows
    for row in rows:
        detail = request(path + "/" + row["id"])
        assert detail["status"] == "completed" and detail["content"]["requirements"]
        assert detail["source_turns"][0]["content"].startswith("팀원이")
    assert request(path + "/" + rows[0]["id"] + "/approved?version=4")["approval"]["version"] == 4
    assert request(path + "/" + rows[1]["id"] + "/review")["approval"]["version"] == 3
    expect_error(409, path + "/" + rows[1]["id"] + "/approved?version=3")
    assert request(path + "/" + rows[0]["id"])["content"]["requirements"][0]["id"] == request(path + "/" + rows[1]["id"])["content"]["requirements"][0]["id"]
    print("PASS HTTP drafts: content, versions, approvals, parent links and source snapshots preserved after recreation")

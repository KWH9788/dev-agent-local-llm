"""Reserve isolated runs and accept evidence only from the operator's local worker."""

import json
import sys
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from dev_agent.platform.shared import artifacts
from dev_agent.engines.development.generation import service as generation
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.engines.requirements.specification import service as requirements

router = APIRouter(prefix="/api/projects/{project_id}/generations/{generation_id}/runs")
STAGES = ("preparing", "build", "startup", "tests")


class RunInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID


def recover(db):
    db.execute("""UPDATE execution_run SET status='failed', error='worker_timeout',
        finished_at=clock_timestamp() WHERE status='running' AND lease_until<clock_timestamp()""")


def require_current(db, project_id, generation_id):
    row = db.execute("SELECT * FROM code_generation WHERE id=%s AND project_id=%s",
                     (generation_id, project_id)).fetchone()
    if not row:
        raise HTTPException(404, "코드 생성 결과가 없습니다.")
    if row["status"] != "completed" or not row["files_sha256"]:
        raise HTTPException(409, "완료된 생성 파일과 해시가 필요합니다.")
    document, _ = requirements.require_approved_document(db, project_id, row["document_id"], row["document_version"])
    if document["content"] != row["document"]["content"]:
        raise HTTPException(409, "생성 파일의 승인 문서가 현재 승인본과 다릅니다.")
    try:
        artifacts.validate(row["files"], row["implementation"])
    except ValueError:
        raise HTTPException(409, "지원하지 않는 생성 파일 또는 기술 선택 기록입니다.") from None
    return row


@router.post("")
def reserve(project_id: int, generation_id: UUID, data: RunInput):
    with interview.connection() as db:
        interview.acquire(db, allow_execution=True)
        try:
            generation.get_generation(project_id, generation_id)
            existing = db.execute("SELECT * FROM execution_run WHERE id=%s", (data.request_id,)).fetchone()
            if existing:
                if existing["generation_id"] != generation_id:
                    raise HTTPException(409, "동일 요청 ID에 다른 생성본을 사용할 수 없습니다.")
                return public(existing)
            require_current(db, project_id, generation_id)
            if db.execute("SELECT 1 FROM execution_run WHERE status IN ('queued', 'running')").fetchone():
                raise HTTPException(409, "다른 격리 실행이 예약됐거나 진행 중입니다.")
            row = db.execute("""INSERT INTO execution_run(id, generation_id, status) VALUES (%s,%s,'queued')
                RETURNING *""", (data.request_id, generation_id)).fetchone()
            return public(row)
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (interview.LOCK,))


def public(row):
    return {key: value for key, value in row.items() if key not in ("token", "lease_until")}


@router.get("")
def list_runs(project_id: int, generation_id: UUID):
    generation.get_generation(project_id, generation_id)
    with interview.connection() as db:
        recover(db)
        rows = db.execute("""SELECT id, generation_id, status, stage, exit_code, error, created_at, finished_at
            FROM execution_run WHERE generation_id=%s ORDER BY created_at DESC LIMIT 20""", (generation_id,)).fetchall()
    return {"runs": rows}


@router.get("/{run_id}")
def get_run(project_id: int, generation_id: UUID, run_id: UUID):
    generation.get_generation(project_id, generation_id)
    with interview.connection() as db:
        recover(db)
        row = db.execute("SELECT * FROM execution_run WHERE id=%s AND generation_id=%s", (run_id, generation_id)).fetchone()
        if not row:
            raise HTTPException(404, "실행 기록이 없습니다.")
        return public(row)


@router.post("/{run_id}/cancel")
def cancel(project_id: int, generation_id: UUID, run_id: UUID):
    generation.get_generation(project_id, generation_id)
    with interview.connection() as db:
        interview.acquire(db, allow_execution=True)
        try:
            row = db.execute("""UPDATE execution_run SET status='failed', error='cancelled', finished_at=now()
                WHERE id=%s AND generation_id=%s AND status='queued' RETURNING *""", (run_id, generation_id)).fetchone()
            if not row:
                raise HTTPException(409, "실행기 연결 대기 중인 예약만 취소할 수 있습니다.")
            return public(row)
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (interview.LOCK,))


def claim(run_id):
    with interview.connection() as db:
        interview.acquire(db, allow_execution=True)
        try:
            row = db.execute("SELECT * FROM execution_run WHERE id=%s", (run_id,)).fetchone()
            if not row or row["status"] != "queued":
                raise ValueError("Run is absent, claimed or finished")
            project_id = db.execute("SELECT project_id FROM code_generation WHERE id=%s",
                                    (row["generation_id"],)).fetchone()["project_id"]
            try:
                artifact = require_current(db, project_id, row["generation_id"])
            except (HTTPException, ValueError):
                db.execute("""UPDATE execution_run SET status='failed', error='stale_generation', finished_at=now()
                    WHERE id=%s""", (run_id,))
                raise ValueError("Run does not refer to the current approved generation") from None
            token = uuid4()
            db.execute("""UPDATE execution_run SET status='running', stage='preparing', token=%s,
                lease_until=clock_timestamp()+interval '5 minutes' WHERE id=%s""", (token, run_id))
            return dict(artifact, execution={"id": str(run_id), "token": str(token)})
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (interview.LOCK,))


def update(run_id, token, stage, log, exit_code=None):
    log = log.replace("\x00", "\\0")
    if len(log.encode("utf-8")) > 1048576:
        raise ValueError("Execution log exceeds the evidence limit")
    with interview.connection() as db, db.transaction():
        recover(db)
        row = db.execute("SELECT * FROM execution_run WHERE id=%s FOR UPDATE", (run_id,)).fetchone()
        if not row or row["token"] != token:
            raise ValueError("Unknown execution claim")
        if row["status"] != "running":
            if exit_code is not None and row["exit_code"] == exit_code and row["log"] == log:
                return public(row)
            raise ValueError("Execution claim is expired or already finished")
        if stage not in STAGES or STAGES.index(stage) < STAGES.index(row["stage"]):
            raise ValueError("Invalid execution stage")
        if exit_code is not None and (not 0 <= exit_code <= 255 or (exit_code == 0 and stage != "tests")):
            raise ValueError("A successful run must complete all execution stages")
        status = "running" if exit_code is None else ("completed" if exit_code == 0 else "failed")
        saved = db.execute("""UPDATE execution_run SET stage=%s, log=%s, exit_code=%s, status=%s,
            lease_until=clock_timestamp()+interval '5 minutes',
            finished_at=CASE WHEN %s='running' THEN NULL ELSE clock_timestamp() END
            WHERE id=%s RETURNING *""", (stage, log, exit_code, status, status, run_id)).fetchone()
        if exit_code == 1:
            from dev_agent.engines.development.execution.execution_feedback import queue_failure
            queue_failure(db,saved)
        elif exit_code == 0:
            from dev_agent.engines.qa.next.config import active
            if active():
                from dev_agent.engines.qa.next.execution_repair import after_success
                after_success(db, saved)
        return public(saved)


def main():
    action = sys.argv[1]
    if action == "next":
        from dev_agent.platform.shared.worker_poll import poll
        def find():
            with interview.connection() as db:
                recover(db)
                row = db.execute("SELECT id FROM execution_run WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
                return row["id"] if row else ""
        print(poll(find, idle_seconds=9, wait=sys.argv[2:]==['--wait']))
    elif action == "claim":
        print(json.dumps(claim(UUID(sys.argv[2])), default=str, ensure_ascii=False))
    elif action in ("progress", "finish"):
        log = sys.stdin.buffer.read(1048577).decode("utf-8", errors="replace").replace("\x00", "\\0")
        log = log.encode("utf-8")[:1048576].decode("utf-8", errors="ignore")
        result = update(UUID(sys.argv[2]), UUID(sys.argv[3]), sys.argv[4], log,
                        int(sys.argv[5]) if action == "finish" else None)
        print(json.dumps(result, default=str, ensure_ascii=False))
    else:
        raise ValueError("Unknown execution worker command")


if __name__ == "__main__":
    try:
        main()
    except (HTTPException, ValueError) as error:
        raise SystemExit(str(error)) from None

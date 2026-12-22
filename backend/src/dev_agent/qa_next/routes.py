"""Operator controls never accept observations, code or verdicts."""

import asyncio
import hashlib
import json
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict

from dev_agent.features.conversation.service import connection
from dev_agent.features.requirements.service import require_approved_document
from .reports import evidence_zip, pdf_report

router = APIRouter(prefix="/api/qa-next/runs")
FINAL = {"held", "failed", "passed", "stopped"}


def initialize():
    with connection() as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS qa_next_budget (
            generation_id uuid PRIMARY KEY REFERENCES code_generation(id),
            attempts int NOT NULL CHECK (attempts BETWEEN 1 AND 3))"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS qa_next_run (
            id uuid PRIMARY KEY, generation_id uuid NOT NULL REFERENCES code_generation(id),
            created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now(),
            status text NOT NULL, reason text NOT NULL DEFAULT '', token uuid,
            plan jsonb, steps jsonb NOT NULL DEFAULT '[]', builds jsonb NOT NULL DEFAULT '[]')"""
        )
        db.execute(
            """ALTER TABLE qa_next_run
            ADD COLUMN IF NOT EXISTS origin_hash text,
            ADD COLUMN IF NOT EXISTS plan_hash text,
            ADD COLUMN IF NOT EXISTS build_hash text"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS qa_next_image (
            run_id uuid REFERENCES qa_next_run(id), name text, png bytea,
            PRIMARY KEY(run_id,name))"""
        )
        db.execute(
            """CREATE UNIQUE INDEX IF NOT EXISTS qa_next_single_active
            ON qa_next_run ((1)) WHERE status IN ('queued','running','paused')"""
        )


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def origin_hash(row):
    return digest([str(row["document_id"]), row["document_version"],
                   row["document"], row.get("files_sha256"), row.get("implementation")])


def approved(db, gid):
    row = db.execute(
        "SELECT * FROM code_generation WHERE id=%s AND status='completed'", (gid,)
    ).fetchone()
    if not row:
        raise HTTPException(409, "완료된 생성본이 필요합니다.")
    doc, _ = require_approved_document(
        db, row["project_id"], row["document_id"], row["document_version"]
    )
    if any(doc[key] != row["document"][key] for key in ("content", "schema_version")):
        raise HTTPException(409, "승인본이 변경됐습니다.")
    return row


SELECT = """SELECT q.id::text, q.generation_id::text, g.project_id AS project,
    g.document_id::text, g.document_version AS version, q.created_at::text,
    q.status, q.reason, q.steps, q.plan_hash, q.build_hash, jsonb_array_length(q.builds) AS repairs
    FROM qa_next_run q JOIN code_generation g ON g.id=q.generation_id """


def expire(db):
    db.execute(
        """UPDATE qa_next_run SET status='held',reason='작업자 연결 만료',token=NULL
        WHERE status IN ('running','paused','queued') AND updated_at < now()-interval '15 minutes'"""
    )


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid")
    generation_id: UUID


@router.post("")
def enqueue(body: Start):
    with connection() as db:
        expire(db)
        generation = approved(db, body.generation_id)
        rid = uuid4()
        if not db.execute(
            """INSERT INTO qa_next_run(id,generation_id,status,origin_hash)
                VALUES (%s,%s,'queued',%s) ON CONFLICT DO NOTHING""",
            (rid, body.generation_id, origin_hash(generation)),
        ).rowcount:
            raise HTTPException(409, "이미 실행 중입니다.")
    return detail(rid)


@router.get("")
def runs():
    with connection() as db:
        expire(db)
        return db.execute(SELECT + " ORDER BY q.created_at DESC LIMIT 100").fetchall()


@router.get("/{rid}")
def detail(rid: UUID):
    with connection() as db:
        expire(db)
        row = db.execute(SELECT + " WHERE q.id=%s", (rid,)).fetchone()
        if not row:
            raise HTTPException(404)
        return row


@router.get("/{rid}/events")
def events(rid: UUID):
    async def stream():
        previous = None
        while True:
            row = await asyncio.to_thread(detail, rid)
            if previous != row:
                yield "data: " + json.dumps(row) + "\n\n"
                previous = row
            if row["status"] in FINAL:
                return
            await asyncio.sleep(1)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )


@router.post("/{rid}/{command}")
def control(rid: UUID, command: str):
    transitions = {
        "stop": (["running", "paused", "queued"], "stopped"),
        "pause": (["running"], "paused"),
        "resume": (["paused"], "running"),
    }
    if command not in transitions:
        raise HTTPException(404)
    allowed, target = transitions[command]
    with connection() as db:
        changed = db.execute(
            """UPDATE qa_next_run SET status=%s,updated_at=now()
            WHERE id=%s AND status=ANY(%s)""",
            (target, rid, allowed),
        )
        if not changed.rowcount:
            raise HTTPException(409)
    return detail(rid)


@router.get("/{rid}/images/{name}")
def image(rid: UUID, name: str):
    with connection() as db:
        row = db.execute(
            "SELECT png FROM qa_next_image WHERE run_id=%s AND name=%s", (rid, name)
        ).fetchone()
        if not row:
            raise HTTPException(404)
        return Response(
            bytes(row["png"]),
            media_type="image/png",
            headers={"Cache-Control": "no-store"},
        )


@router.get("/{rid}/{artifact}")
def download(rid: UUID, artifact: str):
    run = detail(rid)
    if run["status"] not in FINAL:
        raise HTTPException(409)
    if artifact == "report.pdf":
        return Response(pdf_report(run), media_type="application/pdf")
    if artifact != "evidence.zip":
        raise HTTPException(404)
    with connection() as db:
        rows = db.execute(
            "SELECT name,png FROM qa_next_image WHERE run_id=%s", (rid,)
        ).fetchall()
        return Response(
            evidence_zip(run, {r["name"]: bytes(r["png"]) for r in rows}),
            media_type="application/zip",
        )

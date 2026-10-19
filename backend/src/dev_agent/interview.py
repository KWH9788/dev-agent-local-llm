"""One initial project, durable turns and database-wide serialization."""

from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, field_validator

from dev_agent import model

router = APIRouter(prefix="/api/interview")
LOCK = 71649201


class TurnInput(BaseModel):
    request_id: UUID
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError("내용을 입력하세요")
        return value.strip()


def initialize(connect):
    with connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS interview_project (
            id integer PRIMARY KEY CHECK (id = 1), title text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now())""")
        db.execute("""INSERT INTO interview_project(id, title) VALUES (1, '첫 프로젝트')
            ON CONFLICT DO NOTHING""")
        db.execute("""CREATE TABLE IF NOT EXISTS interview_turn (
            sequence bigserial PRIMARY KEY, request_id uuid NOT NULL UNIQUE,
            project_id integer NOT NULL REFERENCES interview_project(id),
            content text NOT NULL, answer text,
            status text NOT NULL CHECK (status IN ('pending', 'completed', 'failed')),
            error text, model text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz)""")


def recover(db):
    # The session lock proves no live writer owns these pending turns.
    db.execute("""UPDATE interview_turn SET status='failed', error='interrupted',
        finished_at=now() WHERE status='pending'""")


def connection():
    from dev_agent.main import connect
    db = connect()
    db.autocommit = True
    db.row_factory = dict_row
    return db


@router.get("")
def history():
    with connection() as db:
        if db.execute("SELECT pg_try_advisory_lock(%s) AS acquired", (LOCK,)).fetchone()["acquired"]:
            try:
                recover(db)
            finally:
                db.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))
        project = db.execute("SELECT * FROM interview_project WHERE id=1").fetchone()
        turns = db.execute("SELECT * FROM interview_turn ORDER BY sequence").fetchall()
    try:
        model.base_url()
        configuration = "configured"
    except model.ModelError:
        configuration = "not_configured"
    return {"project": project, "turns": turns, "model": configuration}


@router.post("/turns")
def send_turn(data: TurnInput):
    with connection() as db:
        acquired = db.execute("SELECT pg_try_advisory_lock(%s) AS acquired", (LOCK,)).fetchone()["acquired"]
        if not acquired:
            raise HTTPException(409, "응답을 작성 중입니다. 잠시 후 대화를 다시 확인하세요.")
        try:
            recover(db)
            existing = db.execute("SELECT * FROM interview_turn WHERE request_id=%s", (data.request_id,)).fetchone()
            if existing:
                if existing["content"] != data.content:
                    raise HTTPException(409, "동일한 요청 ID에 다른 내용을 사용할 수 없습니다.")
                return existing
            completed = db.execute("SELECT content, answer FROM interview_turn WHERE status='completed' ORDER BY sequence").fetchall()
            if sum(len(t["content"]) + len(t["answer"]) for t in completed) + len(data.content) > 60000:
                raise HTTPException(409, "대화 길이 한도에 도달했습니다. 기록은 보존됩니다.")
            db.execute("""INSERT INTO interview_turn(request_id, project_id, content, status, model)
                VALUES (%s, 1, %s, 'pending', %s)""", (data.request_id, data.content, model.MODEL))
            messages = []
            for turn in completed:
                messages.extend([{"role": "user", "content": turn["content"]},
                                 {"role": "assistant", "content": turn["answer"]}])
            messages.append({"role": "user", "content": data.content})
            try:
                answer = model.generate(messages)
                db.execute("""UPDATE interview_turn SET answer=%s, status='completed', finished_at=now()
                    WHERE request_id=%s""", (answer, data.request_id))
            except model.ModelError as error:
                db.execute("""UPDATE interview_turn SET status='failed', error=%s, finished_at=now()
                    WHERE request_id=%s""", (str(error), data.request_id))
            return db.execute("SELECT * FROM interview_turn WHERE request_id=%s", (data.request_id,)).fetchone()
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))

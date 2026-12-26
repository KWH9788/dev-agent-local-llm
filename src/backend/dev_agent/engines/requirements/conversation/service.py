"""Project-scoped interviews with one model request at a time."""

from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, field_validator

from dev_agent.platform.models import model

router = APIRouter(prefix="/api/projects")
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


class ProjectInput(BaseModel):
    request_id: UUID
    title: str = Field(min_length=1, max_length=100)

    @field_validator("title")
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError("프로젝트 이름을 입력하세요")
        return value.strip()


class DeleteInput(BaseModel):
    title: str


def initialize(connect):
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK,))
        db.execute("""CREATE TABLE IF NOT EXISTS interview_project (
            id integer PRIMARY KEY, title text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now())""")
        # Upgrade the original singleton schema without changing project 1 or its turns.
        db.execute("ALTER TABLE interview_project DROP CONSTRAINT IF EXISTS interview_project_id_check")
        db.execute("ALTER TABLE interview_project ADD COLUMN IF NOT EXISTS creation_id uuid UNIQUE")
        db.execute("CREATE SEQUENCE IF NOT EXISTS interview_project_id_seq OWNED BY interview_project.id")
        db.execute("ALTER TABLE interview_project ALTER COLUMN id SET DEFAULT nextval('interview_project_id_seq')")
        db.execute("""SELECT setval('interview_project_id_seq', GREATEST(
            (SELECT COALESCE(MAX(id), 0) + 1 FROM interview_project),
            (SELECT last_value + CASE WHEN is_called THEN 1 ELSE 0 END FROM interview_project_id_seq)), false)""")
        db.execute("""CREATE TABLE IF NOT EXISTS interview_turn (
            sequence bigserial PRIMARY KEY, request_id uuid NOT NULL UNIQUE,
            project_id integer NOT NULL REFERENCES interview_project(id),
            content text NOT NULL, answer text,
            status text NOT NULL CHECK (status IN ('pending', 'completed', 'failed')),
            error text, model text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz)""")
        db.execute("""CREATE TABLE IF NOT EXISTS requirement_draft (
            id uuid PRIMARY KEY, project_id integer NOT NULL REFERENCES interview_project(id),
            version integer NOT NULL, schema_version integer NOT NULL DEFAULT 1,
            source_turns jsonb NOT NULL, content jsonb,
            status text NOT NULL CHECK (status IN ('pending', 'completed', 'failed')),
            error text, model text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
            UNIQUE(project_id, version))""")
        db.execute("ALTER TABLE requirement_draft ADD COLUMN IF NOT EXISTS parent_id uuid REFERENCES requirement_draft(id)")
        db.execute("ALTER TABLE requirement_draft ADD COLUMN IF NOT EXISTS origin text NOT NULL DEFAULT 'model'")
        db.execute("ALTER TABLE requirement_draft ADD COLUMN IF NOT EXISTS change_note text")
        db.execute("ALTER TABLE requirement_draft ADD COLUMN IF NOT EXISTS revision_request jsonb")
        db.execute("""CREATE TABLE IF NOT EXISTS requirement_approval (
            document_id uuid PRIMARY KEY REFERENCES requirement_draft(id) ON DELETE CASCADE,
            version integer NOT NULL, approved_by text NOT NULL,
            approved_at timestamptz NOT NULL DEFAULT now())""")
        db.execute("""CREATE TABLE IF NOT EXISTS code_generation (
            id uuid PRIMARY KEY, project_id integer NOT NULL, document_id uuid NOT NULL,
            document_version integer NOT NULL, document jsonb NOT NULL,
            model text NOT NULL, status text NOT NULL CHECK (status IN ('pending', 'completed', 'failed')),
            files jsonb, files_sha256 jsonb, error text, created_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz)""")
        db.execute("ALTER TABLE code_generation ADD COLUMN IF NOT EXISTS files_sha256 jsonb")
        db.execute("ALTER TABLE code_generation ADD COLUMN IF NOT EXISTS implementation jsonb")
        db.execute("ALTER TABLE code_generation ADD COLUMN IF NOT EXISTS official_api_context jsonb")
        db.execute("""CREATE TABLE IF NOT EXISTS generated_check (
            id uuid PRIMARY KEY, generation_id uuid NOT NULL REFERENCES code_generation(id) ON DELETE CASCADE,
            exit_code integer NOT NULL CHECK (exit_code BETWEEN 0 AND 255),
            log text NOT NULL, recorded_at timestamptz NOT NULL DEFAULT now())""")
        db.execute("CREATE INDEX IF NOT EXISTS generated_check_generation_idx ON generated_check (generation_id)")
        db.execute("""CREATE TABLE IF NOT EXISTS execution_run (
            id uuid PRIMARY KEY, generation_id uuid NOT NULL REFERENCES code_generation(id) ON DELETE CASCADE,
            status text NOT NULL CHECK (status IN ('queued', 'running', 'completed', 'failed')),
            stage text NOT NULL DEFAULT 'queued', token uuid, lease_until timestamptz,
            exit_code integer, log text NOT NULL DEFAULT '', error text,
            created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz)""")
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS execution_run_active
            ON execution_run ((1)) WHERE status IN ('queued', 'running')""")
        db.execute("CREATE INDEX IF NOT EXISTS execution_run_generation ON execution_run (generation_id, created_at)")
        from dev_agent.engines.qa.verification.service import initialize as initialize_verification
        initialize_verification(db)
        from dev_agent.engines.qa.delivery.service import initialize as initialize_delivery
        initialize_delivery(db)
        db.execute("""UPDATE code_generation SET status='failed', error='interrupted', finished_at=now()
            WHERE status='pending'""")


def recover(db):
    # The session lock proves no live writer owns these pending turns.
    db.execute("""UPDATE interview_turn SET status='failed', error='interrupted',
        finished_at=now() WHERE status='pending'""")
    db.execute("""UPDATE requirement_draft SET status='failed', error='interrupted',
        finished_at=now() WHERE status='pending'""")


def connection():
    from dev_agent.platform.shared.database import connect
    db = connect()
    db.autocommit = True
    db.row_factory = dict_row
    return db


def require_project(db, project_id):
    project = db.execute("SELECT * FROM interview_project WHERE id=%s", (project_id,)).fetchone()
    if not project:
        raise HTTPException(404, "프로젝트가 없거나 삭제되었습니다. 목록에서 다시 선택하세요.")
    return project


def acquire(db, *, allow_generation=False, allow_execution=False, allow_verification=False):
    if not db.execute("SELECT pg_try_advisory_lock(%s) AS acquired", (LOCK,)).fetchone()["acquired"]:
        raise HTTPException(409, "응답을 작성 중입니다. 완료 후 다시 시도하세요.")
    from dev_agent.engines.qa.verification.service import recover as recover_verification
    recover_verification(db)
    if not allow_verification and db.execute("""SELECT 1 FROM verification_session
            WHERE status IN ('queued','running','repair_queued','repairing')""").fetchone():
        db.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))
        raise HTTPException(409, "독립 검증·수정이 진행 중입니다. 완료 후 다시 시도하세요.")
    # A committed reservation owns the slot before the background task starts.
    if not allow_generation and db.execute("SELECT 1 FROM code_generation WHERE status='pending'").fetchone():
        db.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))
        raise HTTPException(409, "코드 생성이 진행 중입니다. 완료 후 다시 시도하세요.")
    from dev_agent.engines.development.execution.service import recover
    recover(db)
    if not allow_execution and db.execute("SELECT 1 FROM execution_run WHERE status IN ('queued', 'running')").fetchone():
        db.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))
        raise HTTPException(409, "격리 실행이 예약됐거나 진행 중입니다. 완료 후 다시 시도하세요.")


@router.get("")
def projects():
    with connection() as db:
        rows = db.execute("""SELECT p.id, p.title, p.created_at, COUNT(t.sequence) AS turn_count,
            COALESCE(MAX(t.created_at), p.created_at) AS updated_at,
            (SELECT left(COALESCE(NULLIF(latest.answer, ''), latest.content), 160)
             FROM interview_turn latest WHERE latest.project_id=p.id
             ORDER BY latest.sequence DESC LIMIT 1) AS recent_message
            FROM interview_project p LEFT JOIN interview_turn t ON t.project_id=p.id
            GROUP BY p.id ORDER BY updated_at DESC, p.id DESC""").fetchall()
    return {"projects": rows}


@router.post("")
def create_project(data: ProjectInput):
    with connection() as db:
        acquire(db)
        try:
            existing = db.execute("SELECT * FROM interview_project WHERE creation_id=%s", (data.request_id,)).fetchone()
            if existing:
                if existing["title"] != data.title:
                    raise HTTPException(409, "동일한 요청 ID에 다른 프로젝트 이름을 사용할 수 없습니다.")
                return existing
            return db.execute("""INSERT INTO interview_project(title, creation_id) VALUES (%s, %s)
                RETURNING *""", (data.title, data.request_id)).fetchone()
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))


@router.delete("/{project_id}")
def delete_project(project_id: int, data: DeleteInput):
    with connection() as db:
        acquire(db)
        try:
            project = require_project(db, project_id)
            if data.title != project["title"]:
                raise HTTPException(409, "삭제할 프로젝트 이름을 정확하게 입력하세요.")
            with db.transaction():
                if db.execute("SELECT to_regclass('public.qa_next_run') AS table_id").fetchone()["table_id"]:
                    if db.execute("""SELECT 1 FROM qa_next_run q JOIN code_generation g
                                  ON g.id=q.generation_id WHERE g.project_id=%s LIMIT 1""",
                                  (project_id,)).fetchone():
                        raise HTTPException(409, "보존 중인 독립 QA 증거가 있어 프로젝트를 삭제할 수 없습니다.")
                db.execute("DELETE FROM code_generation WHERE project_id=%s", (project_id,))
                db.execute("DELETE FROM requirement_draft WHERE project_id=%s", (project_id,))
                db.execute("DELETE FROM interview_turn WHERE project_id=%s", (project_id,))
                db.execute("DELETE FROM interview_project WHERE id=%s", (project_id,))
            return {"deleted_id": project_id}
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))


@router.get("/{project_id}/interview")
def history(project_id: int):
    with connection() as db:
        project = require_project(db, project_id)
        turns = db.execute("SELECT * FROM interview_turn WHERE project_id=%s ORDER BY sequence", (project_id,)).fetchall()
        # Ordinary polling must not compete with a new send for the writer lock.
        if any(turn["status"] == "pending" for turn in turns):
            if db.execute("SELECT pg_try_advisory_lock(%s) AS acquired", (LOCK,)).fetchone()["acquired"]:
                try:
                    recover(db)
                    turns = db.execute("SELECT * FROM interview_turn WHERE project_id=%s ORDER BY sequence", (project_id,)).fetchall()
                finally:
                    db.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))
    try:
        model.base_url()
        configuration = "configured"
    except model.ModelError:
        configuration = "not_configured"
    return {"project": project, "turns": turns, "model": configuration}


@router.post("/{project_id}/interview/turns")
def send_turn(project_id: int, data: TurnInput):
    with connection() as db:
        acquire(db)
        try:
            require_project(db, project_id)
            recover(db)
            existing = db.execute("SELECT * FROM interview_turn WHERE request_id=%s", (data.request_id,)).fetchone()
            if existing:
                if existing["project_id"] != project_id or existing["content"] != data.content:
                    raise HTTPException(409, "동일한 요청 ID에 다른 내용을 사용할 수 없습니다.")
                return existing
            completed = db.execute("SELECT content, answer FROM interview_turn WHERE project_id=%s AND status='completed' ORDER BY sequence", (project_id,)).fetchall()
            if sum(len(t["content"]) + len(t["answer"]) for t in completed) + len(data.content) > 60000:
                raise HTTPException(409, "대화 길이 한도에 도달했습니다. 기록은 보존됩니다.")
            db.execute("""INSERT INTO interview_turn(request_id, project_id, content, status, model)
                VALUES (%s, %s, %s, 'pending', %s)""", (data.request_id, project_id, data.content, model.MODEL))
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

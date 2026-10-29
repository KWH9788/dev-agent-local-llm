"""Reserve the current approval and record the code model's output."""

import hashlib
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from dev_agent import code_model, interview, model, requirements

router = APIRouter(prefix="/api/projects/{project_id}/generations")


class GenerateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    document_id: UUID
    version: int = Field(ge=1, strict=True)


def generate_in_background(generation_id):
    with interview.connection() as db:
        row = db.execute("SELECT * FROM code_generation WHERE id=%s AND status='pending'", (generation_id,)).fetchone()
        if row is None:
            return
        acquired = False
        try:
            # Hold the same lock as document edits until the model request finishes.
            interview.acquire(db)
            acquired = True
            document = requirements.require_document(db, row["project_id"], row["document_id"])
            review = requirements.review_document(db, document)
            if (document["version"] != row["document_version"] or not review["available_for_implementation"]
                    or document["content"] != row["document"]["content"]):
                raise model.ModelError("stale_approval")
            files = code_model.generate(row["document"])
            digests = {name: hashlib.sha256(content.encode('utf-8')).hexdigest() for name, content in files.items()}
            db.execute("""UPDATE code_generation SET files=%s, files_sha256=%s, status='completed', finished_at=now()
                WHERE id=%s AND status='pending'""", (Jsonb(files), Jsonb(digests), generation_id))
        except HTTPException:
            db.execute("""UPDATE code_generation SET status='failed', error='document_unavailable_or_busy', finished_at=now()
                WHERE id=%s AND status='pending'""", (generation_id,))
        except model.ModelError as error:
            db.execute("""UPDATE code_generation SET status='failed', error=%s, finished_at=now()
                WHERE id=%s AND status='pending'""", (str(error), generation_id))
        except Exception:
            db.execute("""UPDATE code_generation SET status='failed', error='internal_error', finished_at=now()
                WHERE id=%s AND status='pending'""", (generation_id,))
        finally:
            if acquired:
                db.execute("SELECT pg_advisory_unlock(%s)", (interview.LOCK,))


@router.post("")
def start(project_id: int, data: GenerateInput, background_tasks: BackgroundTasks):
    with interview.connection() as db:
        interview.acquire(db)
        try:
            interview.require_project(db, project_id)
            existing = db.execute("SELECT * FROM code_generation WHERE id=%s", (data.request_id,)).fetchone()
            if existing:
                if (existing["project_id"] != project_id or existing["document_id"] != data.document_id
                        or existing["document_version"] != data.version):
                    raise HTTPException(409, "같은 요청 ID에 다른 문서를 사용할 수 없습니다.")
                return existing
            if db.execute("SELECT 1 FROM code_generation WHERE status='pending'").fetchone():
                raise HTTPException(409, "코드 생성이 진행 중입니다.")
            document = requirements.require_document(db, project_id, data.document_id)
            review = requirements.review_document(db, document)
            if data.version != document["version"] or not review["available_for_implementation"]:
                raise HTTPException(409, "현재 승인된 문서 버전이 아닙니다.")
            snapshot = {"schema_version": document["schema_version"], "document_id": str(data.document_id),
                        "version": data.version, "content": document["content"]}
            row = db.execute("""INSERT INTO code_generation
                (id, project_id, document_id, document_version, document, model, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'pending') RETURNING *""",
                (data.request_id, project_id, data.document_id, data.version, Jsonb(snapshot), code_model.MODEL)).fetchone()
            background_tasks.add_task(generate_in_background, data.request_id)
            return row
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (interview.LOCK,))


@router.get("")
def list_generations(project_id: int):
    with interview.connection() as db:
        interview.require_project(db, project_id)
        rows = db.execute("""SELECT id, project_id, document_id, document_version, model, status,
            error, created_at, finished_at FROM code_generation WHERE project_id=%s ORDER BY created_at DESC""",
            (project_id,)).fetchall()
        return {"generations": rows}


@router.get("/{generation_id}")
def get_generation(project_id: int, generation_id: UUID):
    with interview.connection() as db:
        interview.require_project(db, project_id)
        row = db.execute("SELECT * FROM code_generation WHERE id=%s AND project_id=%s", (generation_id, project_id)).fetchone()
        if not row:
            raise HTTPException(404, "코드 생성 결과가 없습니다.")
        return row

"""Reserve the current approval and record the code model's output."""

import hashlib
import os
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from dev_agent.engines.development.generation import code_model
from dev_agent.engines.development.generation import official_docs
from dev_agent.engines.requirements import projects
from dev_agent.engines.development import storage
from dev_agent.platform.shared import artifacts, database
from dev_agent.platform.models import model
from dev_agent.engines.requirements.specification import service as requirements

router = APIRouter(prefix="/api/projects/{project_id}/generations")


class GenerateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    document_id: UUID
    version: int = Field(ge=1, strict=True)


def generate_in_background(generation_id):
    with database.connection() as db:
        # Other writers may briefly hold the lock to reject a conflicting request.
        db.execute("SELECT pg_advisory_lock(%s)", (database.LOCK,))
        row = db.execute("SELECT * FROM code_generation WHERE id=%s AND status='pending'", (generation_id,)).fetchone()
        if row is None:
            return
        try:
            document, _ = requirements.require_approved_document(
                db, row["project_id"], row["document_id"], row["document_version"])
            if (document["schema_version"] != row["document"]["schema_version"]
                    or document["content"] != row["document"]["content"]):
                raise model.ModelError("stale_approval")
            cache_path = os.environ.get("WORLD_BANK_DOCS_CACHE")
            if cache_path:
                try:
                    context = official_docs.generation_context(Path(cache_path), row["document"])
                except (OSError, ValueError, KeyError, TypeError, RecursionError):
                    raise model.ModelError("official_documents_unavailable") from None
                db.execute("UPDATE code_generation SET official_api_context=%s WHERE id=%s",
                           (Jsonb(context), generation_id))
                files, implementation = code_model.generate_artifact(row["document"], official_api_context=context)
            else:
                files, implementation = code_model.generate_artifact(row["document"])
            digests = file_digests(files)
            db.execute("""UPDATE code_generation SET files=%s, files_sha256=%s, implementation=%s,
                status='completed', finished_at=now() WHERE id=%s AND status='pending'""",
                (Jsonb(files), Jsonb(digests), Jsonb(implementation), generation_id))
        except HTTPException:
            db.execute("""UPDATE code_generation SET status='failed', error='stale_approval', finished_at=now()
                WHERE id=%s AND status='pending'""", (generation_id,))
        except model.ModelError as error:
            db.execute("""UPDATE code_generation SET status='failed', error=%s, finished_at=now()
                WHERE id=%s AND status='pending'""", (str(error), generation_id))
        except Exception:
            db.execute("""UPDATE code_generation SET status='failed', error='internal_error', finished_at=now()
                WHERE id=%s AND status='pending'""", (generation_id,))


@router.post("")
def start(project_id: int, data: GenerateInput, background_tasks: BackgroundTasks):
    with database.connection() as db:
        database.acquire(db, allow_generation=True)
        try:
            projects.require_project(db, project_id)
            existing = db.execute("SELECT * FROM code_generation WHERE id=%s", (data.request_id,)).fetchone()
            if existing:
                if (existing["project_id"] != project_id or existing["document_id"] != data.document_id
                        or existing["document_version"] != data.version):
                    raise HTTPException(409, "같은 요청 ID에 다른 문서를 사용할 수 없습니다.")
                return existing
            if db.execute("SELECT 1 FROM code_generation WHERE status='pending'").fetchone():
                raise HTTPException(409, "코드 생성이 진행 중입니다.")
            document, _ = requirements.require_approved_document(db, project_id, data.document_id, data.version)
            snapshot = {"schema_version": document["schema_version"], "document_id": str(data.document_id),
                        "version": data.version, "content": document["content"]}
            row = db.execute("""INSERT INTO code_generation
                (id, project_id, document_id, document_version, document, model, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'pending') RETURNING *""",
                (data.request_id, project_id, data.document_id, data.version, Jsonb(snapshot), code_model.MODEL)).fetchone()
            background_tasks.add_task(generate_in_background, data.request_id)
            return row
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (database.LOCK,))


@router.get("")
def list_generations(project_id: int):
    with database.connection() as db:
        projects.require_project(db, project_id)
        rows = db.execute("""SELECT id, project_id, document_id, document_version, model, status,
            error, implementation, created_at, finished_at FROM code_generation WHERE project_id=%s ORDER BY created_at DESC, id DESC""",
            (project_id,)).fetchall()
        return {"generations": rows}


@router.get("/{generation_id}")
def get_generation(project_id: int, generation_id: UUID):
    with database.connection() as db:
        projects.require_project(db, project_id)
        row = db.execute("SELECT * FROM code_generation WHERE id=%s AND project_id=%s", (generation_id, project_id)).fetchone()
        if not row:
            raise HTTPException(404, "코드 생성 결과가 없습니다.")
        return row


def file_digests(files):
    return {name: hashlib.sha256(text.encode("utf-8")).hexdigest() for name, text in files.items()}


def create_revision(db, parent_id, files, implementation):
    artifacts.validate(files, implementation)
    gid = uuid4()
    storage.add_revision(db, gid, parent_id, code_model.MODEL, files, file_digests(files), implementation)
    return gid

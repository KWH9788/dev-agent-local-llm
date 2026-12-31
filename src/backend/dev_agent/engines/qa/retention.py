from fastapi import HTTPException


def check_project_delete(db, project_id):
    if db.execute("SELECT to_regclass('public.qa_next_run') AS table_id").fetchone()["table_id"]:
        if db.execute("""SELECT 1 FROM qa_next_run q JOIN code_generation g
                      ON g.id=q.generation_id WHERE g.project_id=%s LIMIT 1""",
                      (project_id,)).fetchone():
            raise HTTPException(409, "보존 중인 독립 QA 증거가 있어 프로젝트를 삭제할 수 없습니다.")


def verifying(db):
    return db.execute("""SELECT 1 FROM verification_session
        WHERE status IN ('queued','running','repair_queued','repairing')""").fetchone()

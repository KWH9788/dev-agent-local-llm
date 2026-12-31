from fastapi import HTTPException


def require_project(db, project_id):
    project = db.execute("SELECT * FROM interview_project WHERE id=%s", (project_id,)).fetchone()
    if not project:
        raise HTTPException(404, "프로젝트가 없거나 삭제되었습니다. 목록에서 다시 선택하세요.")
    return project

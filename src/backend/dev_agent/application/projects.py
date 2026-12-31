"""Cross-engine decisions made under the existing project writer lock."""
from fastapi import HTTPException

from dev_agent.engines.development import storage
from dev_agent.engines.qa import retention


def before_project_delete(db, project_id):
    retention.check_project_delete(db, project_id)
    storage.delete_project_generations(db, project_id)


def check_slot(db, *, allow_generation, allow_execution, allow_verification):
    if not allow_verification and retention.verifying(db):
        raise HTTPException(409, "독립 검증·수정이 진행 중입니다. 완료 후 다시 시도하세요.")
    if not allow_generation and storage.generating(db):
        raise HTTPException(409, "코드 생성이 진행 중입니다. 완료 후 다시 시도하세요.")
    if not allow_execution and storage.executing(db):
        raise HTTPException(409, "격리 실행이 예약됐거나 진행 중입니다. 완료 후 다시 시도하세요.")

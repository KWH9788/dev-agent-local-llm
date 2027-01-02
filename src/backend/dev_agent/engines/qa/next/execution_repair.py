"""Reproduce a trusted runtime failure before requesting a new generation."""

import re
from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from dev_agent.engines.development import storage
from dev_agent.platform.shared import database
from dev_agent.platform.models.model import ModelError
from dev_agent.engines.development.generation import code_model
from .planner import validate_plan
from .routes import approved, digest, origin_hash


def initialize(db):
    db.execute("""ALTER TABLE qa_next_run ADD COLUMN IF NOT EXISTS execution_failure_id uuid""")


def evidence(run):
    if (not run or run["status"] != "failed" or run["exit_code"] != 1
            or run["stage"] not in ("build", "startup", "tests")):
        return ""
    # The host creates a different evidence directory for each run.
    text = re.sub(r"(?m)^Test exit code: 1; evidence: .+\n?\Z", "", run["log"])
    # Strip only the loopback HTTP server clock, retaining method, target and status.
    text = re.sub(
        r'(?m)(^| \.\.\. )(127\.0\.0\.1 - - )\[\d{2}/[A-Za-z]{3}/\d{4} \d\d:\d\d:\d\d\]'
        r'(?= "[A-Z]+ [^"\r\n]+ HTTP/1\.[01]" \d{3} (?:-|\d+)$)',
        r'\1\2[time]', text,
    )
    return re.sub(r"(?m)^Ran (\d+) tests? in [0-9.]+s$", r"Ran \1 tests", text).strip()


def reproduced(first, second):
    return bool(evidence(first) and evidence(first) == evidence(second)
                and first["generation_id"] == second["generation_id"]
                and first["stage"] == second["stage"]
                and first["id"] == second["retry_of"] and first["id"] != second["id"]
                and not first["retry_of"])


def latest(db, gid):
    source = approved(db, gid)
    newest = db.execute("""SELECT id FROM code_generation WHERE project_id=%s AND document_id=%s
        AND status='completed' ORDER BY created_at DESC,id DESC LIMIT 1""",
        (source["project_id"], source["document_id"])).fetchone()
    if not newest or newest["id"] != gid:
        raise HTTPException(409, "이전 생성본은 수정할 수 없습니다.")
    return source


def queue(db, run):
    if not evidence(run):
        return
    gid = run["generation_id"]
    try:
        source = latest(db, gid)
    except HTTPException:
        return
    owner = db.execute("""SELECT status FROM qa_next_run WHERE preflight_id=%s FOR UPDATE""",
                       (run["retry_of"] or run["id"],)).fetchone()
    if owner and owner["status"] != "queued":
        return
    if not run["retry_of"]:
        storage.queue_retry(db, uuid4(), gid, run["id"])
        return
    first = db.execute("SELECT * FROM execution_run WHERE id=%s", (run["retry_of"],)).fetchone()
    confirmed = reproduced(first, run)
    db.execute("""UPDATE qa_next_run SET status='held',reason='실행 검사 실패'
                  WHERE generation_id=%s AND status='queued' AND cutover
                  AND execution_failure_id IS NULL""", (gid,))
    db.execute("""INSERT INTO qa_next_run
        (id,generation_id,status,origin_hash,cutover,execution_failure_id,reason)
        VALUES (%s,%s,%s,%s,true,%s,%s) ON CONFLICT DO NOTHING""",
        (uuid4(), gid, "queued" if confirmed else "held", origin_hash(source), run["id"],
         "실행 실패 재현, 수정 대기" if confirmed else "실행 실패 증거 불일치"))


def after_success(db, run):
    gid = run["generation_id"]
    if not db.execute("""SELECT 1 FROM qa_next_run WHERE cutover AND result_generation_id=%s
        AND execution_failure_id IS NOT NULL AND NOT EXISTS
        (SELECT 1 FROM qa_next_run WHERE generation_id=%s AND cutover)""", (gid, gid)).fetchone():
        return
    try:
        source = latest(db, gid)
    except HTTPException:
        return
    db.execute("""INSERT INTO qa_next_run(id,generation_id,status,origin_hash,cutover)
        VALUES (%s,%s,'queued',%s,true) ON CONFLICT DO NOTHING""",
        (uuid4(), gid, origin_hash(source)))


def fixed_plan(db, generation):
    # A build failure may precede the first plan. Keep any existing QA plan across revisions.
    row = db.execute("""WITH RECURSIVE generations(id) AS (
        SELECT %s::uuid UNION SELECT q.generation_id FROM qa_next_run q
        JOIN generations g ON q.result_generation_id=g.id WHERE q.cutover)
        SELECT plan,plan_hash FROM qa_next_run WHERE cutover AND plan IS NOT NULL
        AND generation_id IN (SELECT id FROM generations) ORDER BY created_at,id LIMIT 1""",
        (generation["id"],)).fetchone()
    if row:
        if digest(row["plan"]) != row["plan_hash"]:
            raise ValueError("stale execution plan")
        return validate_plan(generation["document"]["content"], row["plan"])


def repair_candidate(db, args, attempt, generation, files, implementation, defects,
                     *, previous, replace_static_host):
    if attempt > 1:
        defects = [dict(item, repair_feedback=(
            "Return a different valid implementation. Preserve the original tests, runtime, "
            "required entry point and all referenced files. Resolve the reproduced failure."
        )) for item in defects]
    try:
        candidate, _ = code_model.repair_artifact(
            generation["document"], files, implementation, defects, replace_static_host=replace_static_host
        )
    except ModelError as exc:
        if str(exc) != "invalid_generated_files":
            raise
        reason = "수정 파일 검증 실패"
    else:
        if candidate not in previous:
            return candidate, None
        reason = "기존 코드와 동일한 수정안"
    # Return normally so a rejected candidate consumes the reserved attempt.
    if attempt < 3:
        return None, {"retry_revision": True}
    db.execute("""UPDATE qa_next_run SET status='held',token=NULL,reason=%s
        WHERE id=%s AND token=%s AND status='running'""",
        ("자동 수정 3회 소진: " + reason, *args))
    return None, {"held": True}


def repair(db, row, generation):
    gid = generation["id"]
    failed = db.execute("""SELECT * FROM execution_run WHERE generation_id=%s
        ORDER BY created_at DESC,id DESC LIMIT 1""", (gid,)).fetchone()
    if not failed or failed["id"] != row["execution_failure_id"] or row["status"] != "running":
        raise ValueError("stale execution failure")
    first = db.execute("SELECT * FROM execution_run WHERE id=%s", (failed["retry_of"],)).fetchone()
    if not reproduced(first, failed):
        raise ValueError("unconfirmed execution failure")
    database.acquire(db)
    if origin_hash(latest(db, gid)) != row["origin_hash"]:
        raise ValueError("stale generation")
    args = (row["id"], row["token"])
    reserved = db.execute("""INSERT INTO qa_next_budget(generation_id,attempts)
        VALUES (%s,1) ON CONFLICT(generation_id) DO UPDATE
        SET attempts=qa_next_budget.attempts+1 WHERE qa_next_budget.attempts<3
        RETURNING attempts""", (gid,)).fetchone()
    if not reserved:
        db.execute("""UPDATE qa_next_run SET status='held',token=NULL,reason='자동 수정 3회 소진'
            WHERE id=%s AND token=%s""", args)
        return {"execution_repair": True}
    report = dict(kind="execution", stage=failed["stage"], exit_code=1,
                  reproduction=[str(first["id"]), str(failed["id"])],
                  expected="승인 기준과 테스트 의미를 유지하고 빌드·기동·생성 테스트를 통과해야 합니다.",
                  actual=evidence(failed)[-12000:])
    from .handoff import repair_implementation
    implementation = repair_implementation(generation)
    files, rejected = repair_candidate(
        db, args, reserved["attempts"], generation, generation["files"], implementation, [report],
        previous=[generation["files"]], replace_static_host=implementation != generation["implementation"])
    if rejected:
        return rejected
    from .handoff import create_revision
    with db.transaction():
        current = latest(db, gid)
        if origin_hash(current) != row["origin_hash"]:
            raise ValueError("stale generation")
        revision = create_revision(db, current, files)
        if not db.execute("""UPDATE qa_next_run SET status='failed',token=NULL,
            reason='실행 실패 재현 후 수정본 재실행 예약',result_generation_id=%s,builds=%s,build_hash=%s
            WHERE id=%s AND token=%s AND status='running'""",
            (revision, Jsonb([files]), digest(files), *args)).rowcount:
            raise ValueError("stopped execution repair")
    return {"execution_repair": True}

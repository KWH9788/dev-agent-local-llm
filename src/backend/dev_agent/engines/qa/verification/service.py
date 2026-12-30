"""Approval-bound verification and at most three repairs per approved scenario."""

import hashlib
import json
import sys
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from dev_agent.platform.shared import artifacts, lifecycle
from dev_agent.engines.development.generation import code_model
from dev_agent.engines.development.execution import service as execution
from dev_agent.engines.development.generation import service as generation
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.engines.qa.delivery import preview_feedback
from dev_agent.engines.qa.verification import browser_plan
from dev_agent.engines.qa.verification import verification_model
from dev_agent.engines.qa.verification import verification_plan
from dev_agent.engines.qa.next.config import active

router = APIRouter(prefix="/api/projects/{project_id}/generations/{generation_id}/verifications")
ACTIVE = ("queued", "running", "repair_queued", "repairing")


def initialize(db):
    db.execute("ALTER TABLE code_generation ADD COLUMN IF NOT EXISTS parent_generation_id uuid")
    db.execute("""CREATE TABLE IF NOT EXISTS verification_session (
        id uuid PRIMARY KEY, root_generation_id uuid NOT NULL REFERENCES code_generation(id) ON DELETE CASCADE,
        current_generation_id uuid NOT NULL REFERENCES code_generation(id) ON DELETE CASCADE,
        status text NOT NULL CHECK(status IN ('queued','running','repair_queued','repairing','passed','held')),
        plan jsonb, plan_sha256 text, token uuid, lease_until timestamptz,
        error text, help text, created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz)""")
    db.execute("ALTER TABLE verification_session DROP CONSTRAINT IF EXISTS verification_session_root_generation_id_key")
    db.execute("ALTER TABLE verification_session ADD COLUMN IF NOT EXISTS work_id uuid")
    db.execute("ALTER TABLE verification_session ADD COLUMN IF NOT EXISTS operator_revision jsonb")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS verification_active ON verification_session ((1))
        WHERE status IN ('queued','running','repair_queued','repairing')""")
    db.execute("""CREATE TABLE IF NOT EXISTS verification_attempt (
        id uuid PRIMARY KEY, session_id uuid NOT NULL REFERENCES verification_session(id) ON DELETE CASCADE,
        generation_id uuid NOT NULL REFERENCES code_generation(id) ON DELETE CASCADE,
        plan_sha256 text, files_sha256 jsonb NOT NULL, status text NOT NULL DEFAULT 'pending',
        results jsonb, log text, exit_code integer, created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz)""")
    db.execute("""CREATE TABLE IF NOT EXISTS verification_issue (
        document_id uuid NOT NULL REFERENCES requirement_draft(id) ON DELETE CASCADE,
        scenario_id text NOT NULL, attempts integer NOT NULL DEFAULT 0 CHECK(attempts BETWEEN 0 AND 3),
        report jsonb NOT NULL, resolved boolean NOT NULL DEFAULT false,
        PRIMARY KEY(document_id, scenario_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS verification_repair (
        id uuid PRIMARY KEY, session_id uuid NOT NULL REFERENCES verification_session(id) ON DELETE CASCADE,
        source_generation_id uuid NOT NULL REFERENCES code_generation(id) ON DELETE CASCADE,
        generation_id uuid NOT NULL REFERENCES code_generation(id) ON DELETE CASCADE,
        issue_counts jsonb NOT NULL, status text NOT NULL DEFAULT 'pending', error text,
        created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz)""")
    db.execute("ALTER TABLE verification_attempt ADD COLUMN IF NOT EXISTS planning_trace jsonb NOT NULL DEFAULT '[]'")


def require_legacy_writes():
    if active():
        raise HTTPException(409, "이전 검증 이력은 읽기 전용입니다.")


def recover(db):
    if active():
        return
    db.execute("""UPDATE verification_session SET status='held', error='worker_timeout',
        help='실행기가 중단됐습니다. 마지막 실행과 수정 기록을 확인하고 운영자 도움이 필요합니다.', finished_at=clock_timestamp()
        WHERE status IN ('running','repairing') AND lease_until<clock_timestamp()""")
    db.execute("""UPDATE code_generation g SET status='failed', error='verification_interrupted', finished_at=now()
        FROM verification_repair r JOIN verification_session s ON s.id=r.session_id
        WHERE r.generation_id=g.id AND r.status='pending' AND s.status='held' AND g.status='pending'""")
    db.execute("""UPDATE verification_attempt a SET status='held', log=COALESCE(a.log,''), finished_at=now()
        FROM verification_session s WHERE s.id=a.session_id AND s.status='held' AND a.status='pending'""")
    db.execute("""UPDATE execution_run e SET status='failed',error='verification_interrupted',finished_at=clock_timestamp()
        FROM verification_session s WHERE s.status='held' AND e.status='running'
        AND e.token=s.token AND e.generation_id=s.current_generation_id""")
    db.execute("""UPDATE verification_repair r SET status='failed', error='interrupted', finished_at=now()
        FROM verification_session s WHERE s.id=r.session_id AND s.status='held' AND r.status='pending'""")


class ReserveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID


class OperatorRevisionInput(ReserveInput):
    note: str = Field(min_length=1, max_length=4000)
    changes: dict[str, str] = Field(min_length=1, max_length=23)


def current(db, project_id, generation_id):
    row = execution.require_current(db, project_id, generation_id)
    latest = db.execute("""SELECT id FROM code_generation WHERE project_id=%s AND document_id=%s
        AND status='completed' ORDER BY created_at DESC, id DESC LIMIT 1""", (project_id, row["document_id"])).fetchone()
    if not latest or latest["id"] != generation_id:
        raise HTTPException(409, "이전 코드 버전의 검증 결과를 현재 버전에 사용할 수 없습니다.")
    if {name: hashlib.sha256(text.encode()).hexdigest() for name, text in row["files"].items()} != row["files_sha256"]:
        raise HTTPException(409, "생성 파일 해시가 일치하지 않습니다.")
    return row


def public(row):
    return execution.public(row)


def previous_plan(db, source):
    candidates = db.execute("""SELECT s.plan,s.plan_sha256 FROM verification_session s
        JOIN code_generation g ON g.id=s.root_generation_id WHERE g.document_id=%s AND s.plan IS NOT NULL
        ORDER BY s.created_at""", (source['document_id'],)).fetchall()
    for candidate in candidates:
        try:
            verification_plan.validate(candidate['plan'], source['document'], source['implementation'],
                                       public_data=public_data_transport(source))
        except ValueError:
            continue
        return candidate
    return None


@router.post("")
def reserve(project_id: int, generation_id: UUID, data: ReserveInput):
    require_legacy_writes()
    with interview.connection() as db:
        interview.acquire(db, allow_verification=True)
        try:
            generation.get_generation(project_id, generation_id)
            old = db.execute("SELECT * FROM verification_session WHERE id=%s", (data.request_id,)).fetchone()
            if old:
                if old["root_generation_id"] != generation_id:
                    raise HTTPException(409, "다른 생성본의 요청 ID를 사용할 수 없습니다.")
                return public(old)
            source = current(db, project_id, generation_id)
            if db.execute("SELECT 1 FROM verification_session WHERE status=ANY(%s)", (list(ACTIVE),)).fetchone():
                raise HTTPException(409, "다른 독립 검증·수정이 진행 중입니다.")
            previous = previous_plan(db, source)
            return public(db.execute("""INSERT INTO verification_session
                (id,root_generation_id,current_generation_id,status,plan,plan_sha256)
                VALUES (%s,%s,%s,'queued',%s,%s) RETURNING *""",
                (data.request_id, generation_id, generation_id, Jsonb(previous["plan"]) if previous else None,
                 previous["plan_sha256"] if previous else None)).fetchone())
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (interview.LOCK,))


def register_operator_revision(session_id, generation_id, data):
    """Register a reviewed file delta through the trusted host command."""
    require_legacy_writes()
    note = data.note.strip()
    if not note or '\x00' in note or any('\x00' in text for text in data.changes.values()):
        raise ValueError("운영자 수정 사유와 유효한 텍스트 파일이 필요합니다.")
    request_hash = hashlib.sha256(json.dumps({
        'session_id': str(session_id), 'generation_id': str(generation_id),
        'note': note, 'changes': data.changes,
    }, sort_keys=True).encode()).hexdigest()
    revision = {'source_session_id': str(session_id), 'note': note, 'request_sha256': request_hash}
    with interview.connection() as db:
        interview.acquire(db, allow_verification=True)
        try:
            with db.transaction():
                old = db.execute("SELECT * FROM verification_session WHERE id=%s", (data.request_id,)).fetchone()
                if old:
                    if old["operator_revision"] != revision:
                        raise ValueError("같은 요청 ID에 다른 수정 내용을 사용할 수 없습니다.")
                    return public(old)
                if db.execute("SELECT 1 FROM verification_session WHERE status=ANY(%s)", (list(ACTIVE),)).fetchone():
                    raise ValueError("다른 독립 검증·수정이 진행 중입니다.")
                held = db.execute("""SELECT s.*, g.project_id FROM verification_session s
                    JOIN code_generation g ON g.id=s.current_generation_id
                    WHERE s.id=%s AND s.current_generation_id=%s AND s.status='held'
                    AND EXISTS (SELECT 1 FROM verification_attempt a WHERE a.session_id=s.id
                        AND a.generation_id=g.id AND a.status='failed' AND a.exit_code IS NOT NULL)""",
                    (session_id, generation_id)).fetchone()
                if not held or held["plan"] is None or preview_feedback.for_session(db, session_id):
                    raise ValueError("실행 실패와 고정 계획이 있는 일반 보류 검증이 필요합니다.")
                source = current(db, held["project_id"], generation_id)
                implementation = source["implementation"]
                plan = verification_plan.validate(held["plan"], source["document"], implementation,
                                                  public_data=public_data_transport(source))
                if verification_plan.digest(plan) != held["plan_sha256"]:
                    raise ValueError("기존 검증 계획의 해시가 일치하지 않습니다.")
                files = {**source["files"], **data.changes}
                if files == source["files"]:
                    raise ValueError("원본과 다른 수정 파일이 필요합니다.")
                if (implementation or {}).get("interface") == "browser-static":
                    if "app.py" in data.changes:
                        raise ValueError("공통 정적 호스트는 시스템에서 제공합니다.")
                    files["app.py"] = code_model.static_host_source()
                artifacts.validate(files, implementation)
                digests = {name: hashlib.sha256(text.encode()).hexdigest() for name, text in files.items()}
                if db.execute("SELECT 1 FROM code_generation WHERE id=%s", (data.request_id,)).fetchone():
                    raise ValueError("이미 사용된 생성 요청 ID입니다.")
                db.execute("""INSERT INTO code_generation
                    (id,project_id,document_id,document_version,document,model,status,parent_generation_id,
                     files,files_sha256,implementation,official_api_context,finished_at)
                    VALUES (%s,%s,%s,%s,%s,'operator','completed',%s,%s,%s,%s,%s,now())""",
                    (data.request_id, source["project_id"], source["document_id"], source["document_version"],
                     Jsonb(source["document"]), generation_id, Jsonb(files), Jsonb(digests), Jsonb(implementation),
                     Jsonb(source["official_api_context"])))
                row = db.execute("""INSERT INTO verification_session
                    (id,root_generation_id,current_generation_id,status,plan,plan_sha256,operator_revision)
                    VALUES (%s,%s,%s,'queued',%s,%s,%s) RETURNING *""",
                    (data.request_id, data.request_id, data.request_id, Jsonb(plan),
                     held["plan_sha256"], Jsonb(revision))).fetchone()
                return public(row)
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (interview.LOCK,))


@router.get("")
def history(project_id: int, generation_id: UUID):
    generation.get_generation(project_id, generation_id)
    with interview.connection() as db:
        recover(db)
        rows = db.execute("""SELECT * FROM verification_session WHERE root_generation_id=%s
            OR current_generation_id=%s ORDER BY created_at DESC""", (generation_id, generation_id)).fetchall()
        return {"verifications": [public(row) for row in rows]}


@router.get("/{session_id}")
def detail(project_id: int, generation_id: UUID, session_id: UUID):
    generation.get_generation(project_id, generation_id)
    with interview.connection() as db:
        recover(db)
        row = db.execute("""SELECT * FROM verification_session WHERE id=%s
            AND (root_generation_id=%s OR current_generation_id=%s)""", (session_id, generation_id, generation_id)).fetchone()
        if not row:
            raise HTTPException(404, "검증 기록이 없습니다.")
        result = public(row)
        result["attempts"] = db.execute("SELECT * FROM verification_attempt WHERE session_id=%s ORDER BY created_at", (session_id,)).fetchall()
        result["repairs"] = db.execute("SELECT * FROM verification_repair WHERE session_id=%s ORDER BY created_at", (session_id,)).fetchall()
        try:
            source = current(db, project_id, row["current_generation_id"])
            if row["plan"] is not None:
                verification_plan.validate(row["plan"], source["document"], source['implementation'],
                                           public_data=public_data_transport(source))
            result["current"] = True
        except (HTTPException, ValueError):
            result["current"] = False
        if active():
            result["current"] = False
            result["requirements_fulfilled"] = False
            result["legacy_approvals"] = db.execute(
                """SELECT id,generation_id,confirmed_at,confirmed_by,observations FROM delivery_approval
                WHERE verification_id=%s AND generation_id=%s ORDER BY confirmed_at DESC""",
                (session_id, row["current_generation_id"]),
            ).fetchall()
            return result
        from dev_agent.engines.qa.delivery.service import review as delivery_review
        result["requirements_fulfilled"] = delivery_review(project_id, row["current_generation_id"])["approved"]
        return result


@router.post("/{session_id}/cancel")
def cancel(project_id: int, generation_id: UUID, session_id: UUID):
    require_legacy_writes()
    detail(project_id, generation_id, session_id)
    with interview.connection() as db:
        interview.acquire(db, allow_verification=True)
        try:
            row = db.execute("""UPDATE verification_session SET status='held',error='cancelled',
                help='운영자가 예약을 취소했습니다. 이전 결함과 수정 횟수는 보존됩니다.',finished_at=now()
                WHERE id=%s AND status IN ('queued','repair_queued') RETURNING *""", (session_id,)).fetchone()
            if not row:
                raise HTTPException(409, "실행기 연결 대기 중인 예약만 취소할 수 있습니다.")
            return public(row)
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (interview.LOCK,))


def claimed(db, session_id, token, status):
    recover(db)
    row = db.execute("SELECT * FROM verification_session WHERE id=%s FOR UPDATE", (session_id,)).fetchone()
    if not row or row["token"] != token or row["status"] != status or not row["work_id"]:
        raise ValueError("Expired, finished or unknown verification claim")
    source = db.execute("SELECT * FROM code_generation WHERE id=%s", (row["current_generation_id"],)).fetchone()
    current(db, source["project_id"], source["id"])
    return row, source


def hold(session_id, token, error):
    with interview.connection() as db:
        db.execute("""UPDATE verification_session SET status='held',error=%s,
            help='승인 기준은 유지됩니다. 마지막 결함·수정·실행 기록을 검토하고 운영자 도움이 필요합니다.',finished_at=now()
            WHERE id=%s AND token=%s AND status IN ('running','repairing')""", (error.replace("\x00", "\\0")[:4000], session_id, token))
        recover(db)


def repair_budget(db, source, issue_ids):
    """Carry unresolved repair targets through regressions in their descendant code."""
    return db.execute("""WITH RECURSIVE lineage AS (
        SELECT id,parent_generation_id FROM code_generation WHERE id=%s
        UNION
        SELECT g.id,g.parent_generation_id FROM code_generation g JOIN lineage l ON g.id=l.parent_generation_id
    ), previous_targets AS (
        SELECT jsonb_object_keys(r.issue_counts) AS scenario_id FROM verification_repair r
        JOIN lineage l ON r.generation_id=l.id
    )
    SELECT scenario_id,attempts,(scenario_id=ANY(%s) AND report->>'generation_id'=%s) AS current_failure
    FROM verification_issue WHERE document_id=%s AND NOT resolved AND (
        (scenario_id=ANY(%s) AND report->>'generation_id'=%s)
        OR scenario_id IN (SELECT scenario_id FROM previous_targets))""",
        (source["id"], issue_ids, str(source["id"]), source["document_id"], issue_ids, str(source["id"]))).fetchall()


def can_attempt_repair(issues):
    eligible = any(issue["current_failure"] and issue["attempts"] < 3 for issue in issues)
    masked_exhaustion = any(not issue["current_failure"] and issue["attempts"] >= 3 for issue in issues)
    return eligible and not masked_exhaustion


def claim(session_id):
    require_legacy_writes()
    with interview.connection() as db:
        interview.acquire(db, allow_verification=True)
        try:
            with db.transaction():
                row = db.execute("SELECT * FROM verification_session WHERE id=%s FOR UPDATE", (session_id,)).fetchone()
                if not row or row["status"] not in ("queued", "repair_queued"):
                    raise ValueError("Verification is absent, claimed or finished")
                source = db.execute("SELECT * FROM code_generation WHERE id=%s", (row["current_generation_id"],)).fetchone()
                try:
                    current(db, source["project_id"], source["id"])
                except HTTPException:
                    db.execute("""UPDATE verification_session SET status='held',error='stale_generation',
                        help='최신 승인 문서와 코드 버전을 검토하세요.',finished_at=now() WHERE id=%s""", (session_id,))
                    return {"action": "held"}
                action = "verify" if row["status"] == "queued" else "repair"
                token = uuid4()
                work_id = uuid4()
                if action == "repair":
                    attempt = db.execute("SELECT results FROM verification_attempt WHERE id=%s AND session_id=%s",
                                         (row["work_id"], session_id)).fetchone()
                    results = attempt["results"] if attempt else None
                    # Standalone execution failures can queue a repair without browser or HTTP results.
                    issue_ids = repair_issue_ids(results) if results is not None else ["execution"]
                    issues = repair_budget(db, source, issue_ids)
                    if not can_attempt_repair(issues):
                        db.execute("""UPDATE verification_session SET status='held',error='repair_limit',
                            help='동일 문제의 자동 수정 3회를 소진했습니다. 결함·시도한 수정 검토와 운영자 도움이 필요합니다.',
                            finished_at=now() WHERE id=%s""", (session_id,))
                        return {"action": "held"}
                    child_id = uuid4()
                    counts = {issue["scenario_id"]: issue["attempts"] + 1 for issue in issues if issue["attempts"] < 3}
                    db.execute("""UPDATE verification_issue SET attempts=attempts+1
                        WHERE document_id=%s AND scenario_id=ANY(%s)""", (source["document_id"], list(counts)))
                    db.execute("""INSERT INTO code_generation
                        (id,project_id,document_id,document_version,document,model,status,parent_generation_id,official_api_context)
                        VALUES (%s,%s,%s,%s,%s,%s,'pending',%s,%s)""", (child_id, source["project_id"], source["document_id"],
                        source["document_version"], Jsonb(source["document"]), code_model.MODEL, source["id"],
                        Jsonb(source["official_api_context"])))
                    db.execute("""INSERT INTO verification_repair
                        (id,session_id,source_generation_id,generation_id,issue_counts) VALUES (%s,%s,%s,%s,%s)""",
                        (work_id, session_id, source["id"], child_id, Jsonb(counts)))
                else:
                    db.execute("""INSERT INTO verification_attempt(id,session_id,generation_id,files_sha256)
                        VALUES (%s,%s,%s,%s)""", (work_id, session_id, source["id"], Jsonb(source["files_sha256"])))
                db.execute("""UPDATE verification_session SET status=%s,token=%s,work_id=%s,
                    lease_until=clock_timestamp()+interval '20 minutes' WHERE id=%s""",
                    ("running" if action == "verify" else "repairing", token, work_id, session_id))
                return {"action": action, "token": str(token)}
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (interview.LOCK,))


def interface_source(session_id,token):
    with interview.connection() as db,db.transaction():
        _,source=claimed(db,session_id,token,'running')
        return source


def public_data_transport(source):
    context = source.get("official_api_context") or {}
    transport = context.get("public_data_transport")
    references = context.get("official_documents",{}).get("references",[])
    if not transport or not references:
        return transport
    codes = {ref["requirement_id"]: [doc["indicator"] for doc in ref["documents"]]
             for ref in references if ref["documents"] and ref["requirement_id"] in transport["requirement_ids"]}
    return {**transport,"indicator_codes_by_requirement":codes}


def prepare(session_id, token, ui_snapshot=None):
    with interview.connection() as db, db.transaction():
        row, source = claimed(db, session_id, token, "running")
        plan = row["plan"]
        feedback = preview_feedback.for_session(db, session_id)
    public_data = public_data_transport(source)
    snapshot=None
    if ui_snapshot is not None:
        from dev_agent.engines.qa.verification import browser_interface
        if (source['implementation'] or {}).get('interface') not in ('browser-ui','browser-static'):
            raise ValueError('Interface discovery is only supported for UI generations')
        snapshot=browser_interface.validate(ui_snapshot,source)
    if plan is None:
        interface=(source['implementation'] or {}).get('interface')
        def audit(event):
            payload=json.dumps(event['payload'],ensure_ascii=False)
            if len(payload.encode())>32768:
                event={**event,'payload':{'sha256':hashlib.sha256(payload.encode()).hexdigest(),
                    'truncated':True,'preview':payload[:8000]}}
            event=json.loads(json.dumps(event,ensure_ascii=False).replace('\\u0000','\\\\0'))
            with interview.connection() as db,db.transaction():
                active,_=claimed(db,session_id,token,'running')
                trace=db.execute('SELECT planning_trace FROM verification_attempt WHERE id=%s FOR UPDATE',(active['work_id'],)).fetchone()['planning_trace']
                db.execute('UPDATE verification_attempt SET planning_trace=%s WHERE id=%s',
                           (Jsonb((trace+[event])[-20:]),active['work_id']))
        if snapshot is not None:
            audit({'stage':'interface','payload':snapshot})
        options={'ui_interface':browser_interface.model_context(snapshot)} if snapshot is not None else {}
        if (source['implementation'] or {}).get('storage')=='localStorage':
            options['allow_storage']=True
        if public_data:
            options['public_data']=public_data
        plan = verification_model.generate(source["document"],interface=interface,audit=audit,**options) if interface in ('browser-ui','browser-static') else verification_model.generate(source['document'])
    plan = verification_plan.validate(plan, source["document"],source['implementation'],public_data=public_data,
                                      require_public_data=row["plan"] is None)
    assessment = (preview_feedback.assess(feedback, source["document"], plan)
                  if feedback and feedback["assessment"] is None else None)
    with interview.connection() as db, db.transaction():
        row, source = claimed(db, session_id, token, "running")
        if row["plan"] is not None and row["plan"] != plan:
            raise ValueError("Verification criteria are immutable")
        fingerprint = verification_plan.digest(plan)
        db.execute("UPDATE verification_session SET plan=%s,plan_sha256=%s,lease_until=clock_timestamp()+interval '20 minutes' WHERE id=%s", (Jsonb(plan), fingerprint, session_id))
        db.execute("UPDATE verification_attempt SET plan_sha256=%s WHERE id=%s", (fingerprint, row["work_id"]))
        if assessment:
            preview_feedback.record_assessment(db, feedback["id"], assessment)
            if assessment["decision"] != "reproduce":
                error = ("preview_requirements_change" if assessment["decision"] == "requirements_change"
                         else "preview_unmapped")
                db.execute("""UPDATE verification_session SET status='held',error=%s,
                    help='미리보기 요청 내역을 확인하세요.',finished_at=now() WHERE id=%s""", (error, session_id))
                db.execute("UPDATE verification_attempt SET status='held',finished_at=now() WHERE id=%s",
                           (row["work_id"],))
                return {"status": "held"}
        return {"generation": source, "plan": plan, "plan_sha256": fingerprint,
                "attempt_id": str(row["work_id"]), "session_id": str(session_id)}


def finish(session_id, token, evidence):
    with interview.connection() as db, db.transaction():
        return finish_in_database(db, session_id, token, evidence)


def repair_issue_ids(results):
    incomplete = any(result.get("incomplete_steps") for result in results)
    return [result["id"] for result in results if result.get("defect")
            and (not incomplete or result.get("mismatch_steps"))]


def finish_in_database(db, session_id, token, evidence, *, execution_defect=None):
    row, source = claimed(db, session_id, token, "running")
    if (set(evidence) != {"attempt_id", "generation_id", "files_sha256", "plan_sha256", "exit_code", "log", "observations"}
            or evidence["attempt_id"] != str(row["work_id"]) or evidence["generation_id"] != str(source["id"])
            or evidence["files_sha256"] != source["files_sha256"] or evidence["plan_sha256"] != row["plan_sha256"]
            or not row["plan"] or type(evidence["exit_code"]) is not int or not 0 <= evidence["exit_code"] <= 255
            or not isinstance(evidence["log"], str) or len(evidence["log"].encode()) > 1048576):
        raise ValueError("Execution evidence does not match the claimed code and test versions")
    public_data = public_data_transport(source)
    verification_plan.validate(row["plan"], source["document"],source['implementation'],public_data=public_data)
    results = verification_plan.evaluate(row["plan"], evidence["observations"])
    incomplete = any(result.get('incomplete_steps') for result in results)
    passed = evidence["exit_code"] == 0 and all(item["passed"] for item in results)
    feedback = preview_feedback.for_session(db, session_id)
    preview_hold = None
    if feedback:
        if not feedback["assessment"] or feedback["assessment"]["decision"] != "reproduce":
            raise ValueError("Preview report has no approved reproduction observation")
        repaired = feedback["generation_id"] != source["id"]
        reproduced = (not incomplete and evidence["exit_code"] == 0
                      and preview_feedback.reproduced(feedback["assessment"], row["plan"], evidence["observations"]))
        if not reproduced and not (repaired and passed):
            preview_hold = ("preview_observation_incomplete" if incomplete else
                            "preview_regression" if repaired else "preview_not_reproduced")
        passed = passed and repaired
    source_scenarios = verification_plan.scenarios(source["document"])
    for case, result in zip(row["plan"]["cases"], results):
        if row["plan"]["schema_version"] == 3:
            result["check_ids"] = [check["id"] for check in source_scenarios[case["id"]]["http_checks"]]
        if feedback and (preview_hold or case["id"] != feedback["assessment"]["scenario_id"]):
            continue
        if result["passed"]:
            db.execute("UPDATE verification_issue SET resolved=true WHERE document_id=%s AND scenario_id=%s",
                       (source["document_id"], case["id"]))
            continue
        if incomplete and not result.get('mismatch_steps'):
            continue
        report = {"schema_version": 1, "scenario_id": case["id"], **source_scenarios[case["id"]],
                  "document_id": str(source["document_id"]), "document_version": source["document_version"],
                  "generation_id": str(source["id"]), "files_sha256": source["files_sha256"],
                  "test_version": row["plan_sha256"], "attempt_id": str(row["work_id"]),
                  "reproduction": case['steps'] if row['plan']['schema_version'] in (5,6) else verification_plan.materialize_case(case, sampled=row["plan"]["schema_version"] >= 2)["steps"],
                  "actual": result["responses"], "exit_code": evidence["exit_code"], "execution_log_attempt_id": str(row["work_id"])}
        if row['plan']['schema_version'] in (5,6):
            report['console_errors']=result['console_errors']
            report['screenshot_sha256']=result['screenshot']['sha256']
            confirmed = result['mismatch_steps']
            blocked = set(result['incomplete_steps'])
            steps = browser_plan.concrete(case)['steps']
            if confirmed:
                report['confirmed_observations'] = browser_plan.confirmed_mismatches(case, steps, result)
                checkpoints = browser_plan.verified_checkpoints(steps, result)
                if checkpoints:
                    report['verified_checkpoints'] = checkpoints
                report['reproduction_actions'] = [
                    {'step': index, **step} for index, step in enumerate(steps[:confirmed[-1]], 1)
                    if index not in blocked and step['op'] != 'expect'
                ]
            if incomplete:
                # Keep the full evidence on the attempt. Send only the confirmed reproduction to repair.
                report['reproduction'] = [step for index, step in enumerate(steps[:confirmed[-1]], 1)
                                          if index not in blocked]
                report['actual'] = report['confirmed_observations']
                report.pop('console_errors')
                report.pop('screenshot_sha256')
            if public_data and report['requirement_id'] in public_data['requirement_ids']:
                report['public_data_transport']=public_data
        if feedback:
            report["preview_request_id"] = str(feedback["id"])
            report["preview_observation_step"] = feedback["assessment"]["step"]
        result["defect"] = report
        db.execute("""INSERT INTO verification_issue(document_id,scenario_id,report) VALUES (%s,%s,%s)
            ON CONFLICT(document_id,scenario_id) DO UPDATE SET report=excluded.report,resolved=false""",
            (source["document_id"], case["id"], Jsonb(report)))
    if execution_defect:
        results.append({'id':'execution','passed':False,'responses':[], 'defect':execution_defect})
        passed = False
    failed_ids = repair_issue_ids(results)
    issues = repair_budget(db, source, failed_ids)
    can_repair = can_attempt_repair(issues)
    status = "passed" if passed else "held" if preview_hold or not can_repair else "repair_queued"
    error = None
    if status == "held":
        error = preview_hold or ("repair_limit" if any(issue["attempts"] >= 3 for issue in issues)
                                 else "observation_incomplete" if incomplete else "runner_failed")
    help_text = None if status != "held" else "결함과 수정 기록을 검토하세요. 동일 문제의 추가 자동 수정은 차단되며 운영자 도움이 필요합니다."
    if error == "observation_incomplete":
        help_text = '일부 화면 관측 또는 조작을 완료하지 못했습니다. 수정에 사용할 수 있는 실제 불일치가 확인되지 않아 검증을 보류했습니다.'
    db.execute("""UPDATE verification_attempt SET status=%s,results=%s,log=%s,exit_code=%s,finished_at=now() WHERE id=%s""",
               ("passed" if passed else "held" if preview_hold else "failed", Jsonb(results), evidence["log"].replace("\x00", "\\0"),
                execution_defect["exit_code"] if execution_defect else evidence["exit_code"], row["work_id"]))
    db.execute("""UPDATE verification_session SET status=%s,error=%s,help=%s,
        finished_at=CASE WHEN %s IN ('passed','held') THEN now() ELSE NULL END WHERE id=%s""",
        (status, error, help_text, status, session_id))
    return {"status": status, "results": results}

def repair(session_id, token):
    with interview.connection() as db, db.transaction():
        row, source = claimed(db, session_id, token, "repairing")
        attempt = db.execute("SELECT * FROM verification_repair WHERE id=%s", (row["work_id"],)).fetchone()
        defects = db.execute("""SELECT report FROM verification_issue WHERE document_id=%s AND scenario_id=ANY(%s)
            AND NOT resolved AND report->>'generation_id'=%s""",
            (source["document_id"], list(attempt["issue_counts"]), str(source["id"]))).fetchall()
    files, implementation = code_model.repair_artifact(source["document"], source["files"], source["implementation"],
                                                      [item["report"] for item in defects])
    if artifacts.validate(files, implementation) != artifacts.validate(source["files"], source["implementation"]):
        raise ValueError("A repair cannot change the execution runtime")
    if (implementation or {}).get('interface')!=(source['implementation'] or {}).get('interface'):
        raise ValueError('A repair cannot replace the application interface')
    if files == source["files"]:
        raise ValueError("Repair returned unchanged files; inspect the failure before retrying")
    digests = {name: hashlib.sha256(text.encode()).hexdigest() for name, text in files.items()}
    with interview.connection() as db, db.transaction():
        claimed(db, session_id, token, "repairing")
        repeated = db.execute("""SELECT 1 FROM verification_attempt a JOIN code_generation g ON g.id=a.generation_id
            WHERE g.document_id=%s AND a.plan_sha256 IS NOT DISTINCT FROM %s AND a.status='failed'
            AND a.files_sha256=%s LIMIT 1""", (source["document_id"], row["plan_sha256"], Jsonb(digests))).fetchone()
        if repeated:
            raise ValueError("repair_repeated_failed_files")
        child = db.execute("""UPDATE code_generation SET files=%s,files_sha256=%s,implementation=%s,status='completed',
            finished_at=now() WHERE id=%s AND status='pending' RETURNING id""",
            (Jsonb(files), Jsonb(digests), Jsonb(implementation), attempt["generation_id"])).fetchone()
        if not child:
            raise ValueError("Repair was interrupted")
        db.execute("UPDATE verification_repair SET status='completed',finished_at=now() WHERE id=%s", (row["work_id"],))
        if preview_feedback.for_session(db, session_id):
            db.execute("UPDATE app_preview SET status='stopped' WHERE generation_id=%s AND status IN ('queued','starting','ready')",
                       (source["id"],))
        db.execute("UPDATE verification_session SET status='queued',current_generation_id=%s WHERE id=%s", (child["id"], session_id))
    return {"status": "queued", "generation_id": str(child["id"])}


def hold_queued(session_id):
    with interview.connection() as db:
        db.execute("""UPDATE verification_session SET status='held',error='model_preparation_failed',
            help='모델 준비에 실패했습니다. 준비 상태와 운영 로그를 확인하세요.',finished_at=now()
            WHERE id=%s AND status IN ('queued','repair_queued')""", (session_id,))


def main():
    action = sys.argv[1]
    if action == "next":
        from dev_agent.platform.shared.worker_poll import poll
        def find():
            if active():
                return ""
            with interview.connection() as db:
                recover(db)
                row = db.execute("""SELECT id FROM verification_session WHERE status IN ('queued','repair_queued')
                    ORDER BY created_at LIMIT 1""").fetchone()
                return row["id"] if row else ""
        print(poll(find, idle_seconds=9, wait=sys.argv[2:]==['--wait']))
        return
    require_legacy_writes()
    session_id = UUID(sys.argv[2])
    if action == "operator-revision":
        raw = sys.stdin.buffer.read(3_100_001)
        if len(raw) > 3_100_000:
            raise ValueError("Operator revision is too large")
        result = register_operator_revision(session_id, UUID(sys.argv[3]), OperatorRevisionInput.model_validate_json(raw))
        print(json.dumps(result, default=str, ensure_ascii=False))
        return
    if action in ("prepare-model", "hold-queued"):
        if action == "prepare-model":
            with interview.connection() as db:
                row = db.execute("""SELECT status,operator_revision FROM verification_session
                    WHERE id=%s AND status IN ('queued','repair_queued')""", (session_id,)).fetchone()
                if not row:
                    raise ValueError("Verification is no longer queued")
                if row["status"] == "queued" and row["operator_revision"] is not None:
                    print(json.dumps({"status": "fixed_plan"}))
                    return
            try:
                from dev_agent.platform.models import model_runtime
                model_runtime.prepare("code")
            except Exception:
                hold_queued(session_id)
                raise
        else:
            hold_queued(session_id)
        print(json.dumps({"status": "model_prepared" if action == "prepare-model" else "held"}))
        return
    if action == "claim":
        result = claim(session_id)
    else:
        token = UUID(sys.argv[3])
        try:
            if action == "prepare":
                result = prepare(session_id, token)
            elif action == 'interface-source':
                result = interface_source(session_id,token)
            elif action == 'prepare-ui':
                raw=sys.stdin.buffer.read(150_001)
                if len(raw)>150_000:raise ValueError('Interface snapshot is too large')
                result=prepare(session_id,token,json.loads(raw))
            elif action == 'execution-input':
                from dev_agent.engines.qa.verification import execution_feedback
                result = execution_feedback.begin(session_id, token)
            elif action == 'execution-result':
                from dev_agent.engines.qa.verification import execution_feedback
                raw = sys.stdin.buffer.read(3_000_001)
                if len(raw)>3_000_000:
                    raise ValueError('Execution evidence is too large')
                result = execution_feedback.finish(session_id,token,json.loads(raw))
            elif action == "repair":
                result = repair(session_id, token)
            elif action == "finish":
                raw = sys.stdin.buffer.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise ValueError("Evidence is too large")
                result = finish(session_id, token, json.loads(raw))
            elif action == "hold":
                hold(session_id, token, "operator_worker_failed")
                result = {"status": "held"}
            else:
                raise ValueError("Unknown verification command")
        except Exception as error:
            hold(session_id, token, str(error))
            raise
    print(json.dumps(result, default=str, ensure_ascii=False))


lifecycle.register_initializer(initialize)
lifecycle.register_lock_recovery(recover)


if __name__ == "__main__":
    main()

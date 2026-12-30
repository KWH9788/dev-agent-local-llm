"""Approval-bound previews, human observations and reproducible delivery bundles."""
import io
import json
import os
import re
import sys
import zipfile
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from dev_agent.engines.development.execution import service as execution
from dev_agent.engines.development.generation import service as generation
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.engines.qa.delivery import preview_feedback
from dev_agent.engines.qa.verification import service as verification
from dev_agent.engines.qa.verification import verification_plan
from dev_agent.engines.qa.next.config import active
from dev_agent.platform.shared import lifecycle

router = APIRouter(prefix='/api/projects/{project_id}/generations/{generation_id}/delivery')


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS app_preview (
        id uuid PRIMARY KEY, generation_id uuid NOT NULL REFERENCES code_generation(id) ON DELETE CASCADE,
        status text NOT NULL CHECK(status IN ('queued','starting','ready','stopped','failed')),
        token uuid, port integer, requests integer NOT NULL DEFAULT 0, error text,
        expires_at timestamptz NOT NULL DEFAULT now()+interval '30 minutes', heartbeat timestamptz,
        created_at timestamptz NOT NULL DEFAULT now())""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_app_preview ON app_preview ((1))
        WHERE status IN ('queued','starting','ready')""")
    db.execute('ALTER TABLE app_preview ADD COLUMN IF NOT EXISTS hostname text')
    db.execute("""CREATE TABLE IF NOT EXISTS delivery_approval (
        id uuid PRIMARY KEY, generation_id uuid NOT NULL REFERENCES code_generation(id) ON DELETE CASCADE,
        preview_id uuid NOT NULL REFERENCES app_preview(id) ON DELETE CASCADE,
        verification_id uuid NOT NULL REFERENCES verification_session(id) ON DELETE CASCADE,
        plan_sha256 text NOT NULL, files_sha256 jsonb NOT NULL, observations jsonb NOT NULL,
        confirmed_by text NOT NULL DEFAULT 'initial-user', confirmed_at timestamptz NOT NULL DEFAULT now())""")
    db.execute("""CREATE TABLE IF NOT EXISTS preview_observation (
        generation_id uuid NOT NULL REFERENCES code_generation(id) ON DELETE CASCADE,
        scenario_id text NOT NULL, preview_id uuid NOT NULL REFERENCES app_preview(id) ON DELETE CASCADE,
        result text NOT NULL CHECK(result IN ('passed','failed','unchecked')),
        note text NOT NULL, updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (generation_id,scenario_id))""")
    preview_feedback.initialize(db)


class Request(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID


class Feedback(Request):
    preview_id: UUID
    kind: Literal['defect', 'requirements_change']
    note: str = Field(min_length=1, max_length=2000)


class Observation(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    scenario_id: str
    passed: bool
    note: str = Field(min_length=1, max_length=2000)


class PreviewObservation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    preview_id: UUID
    result: Literal['passed', 'failed', 'unchecked']
    note: str = Field(max_length=2000)


class Approval(Request):
    preview_id: UUID
    verification_id: UUID
    confirmed: bool = Field(strict=True)
    observations: list[Observation] = Field(min_length=1, max_length=200)


def recover(db):
    db.execute("""UPDATE app_preview SET status='failed',error='preview_expired_or_interrupted'
        WHERE status IN ('queued','starting','ready') AND (expires_at<now()
        OR (status IN ('starting','ready') AND heartbeat<now()-interval '20 seconds'))""")


def approval_table():
    return "qa_next_approval" if active() else "delivery_approval"


def passed_verification(db, source):
    run = db.execute("SELECT * FROM execution_run WHERE generation_id=%s ORDER BY created_at DESC,id DESC LIMIT 1",
                     (source['id'],)).fetchone()
    if not run or run['status'] != 'completed' or run['exit_code'] != 0 or run['stage'] != 'tests':
        raise HTTPException(409, '현재 코드의 빌드·기동·생성 테스트 실행이 통과해야 합니다.')
    if active():
        from dev_agent.engines.qa.next.handoff import passed
        return passed(db, source)
    session = db.execute("""SELECT * FROM verification_session WHERE current_generation_id=%s
        ORDER BY created_at DESC,id DESC LIMIT 1""", (source['id'],)).fetchone()
    if not session or session['status'] != 'passed' or session['error']:
        raise HTTPException(409, '현재 코드의 독립 검사가 통과해야 합니다.')
    try:
        plan = verification_plan.validate(session['plan'], source['document'],source['implementation'],
                                          public_data=verification.public_data_transport(source))
        if verification_plan.digest(plan) != session['plan_sha256']:
            raise ValueError('Plan hash mismatch')
    except (ValueError, TypeError):
        raise HTTPException(409, '현재 기준에 유효한 검사 계획이 필요합니다.') from None
    attempt = db.execute("""SELECT * FROM verification_attempt WHERE session_id=%s
        ORDER BY created_at DESC,id DESC LIMIT 1""", (session['id'],)).fetchone()
    if (not attempt or attempt['status'] != 'passed' or attempt['exit_code'] != 0
            or attempt['generation_id'] != source['id'] or attempt['files_sha256'] != source['files_sha256']
            or attempt['plan_sha256'] != session['plan_sha256']):
        raise HTTPException(409, '현재 파일·검사 버전의 실행 증거가 필요합니다.')
    ids = set(verification_plan.scenarios(source['document']))
    results = attempt['results'] or []
    if len(results) != len(ids) or {r['id'] for r in results} != ids or not all(r['passed'] for r in results):
        raise HTTPException(409, '누락되거나 실패한 자동 검사가 있습니다.')
    return session, attempt


@router.get('')
def review(project_id: int, generation_id: UUID):
    generation.get_generation(project_id, generation_id)
    with interview.connection() as db:
        recover(db)
        previews = db.execute('SELECT * FROM app_preview WHERE generation_id=%s ORDER BY created_at DESC', (generation_id,)).fetchall()
        approvals = db.execute(f'SELECT * FROM {approval_table()} WHERE generation_id=%s ORDER BY confirmed_at DESC', (generation_id,)).fetchall()
        blockers = []
        source = None
        session = None
        try:
            source = verification.current(db, project_id, generation_id)
            session, _ = passed_verification(db, source)
        except HTTPException as error:
            blockers.append(error.detail)
        current = next((a for a in approvals if source and session
                        and a['files_sha256'] == source['files_sha256'] and a['verification_id'] == session['id']
                        and a['plan_sha256'] == session['plan_sha256']), None)
        observations = db.execute(
            'SELECT * FROM preview_observation WHERE generation_id=%s ORDER BY scenario_id', (generation_id,)
        ).fetchall()
        return {'observations': observations, 'previews': [execution.public(p) for p in previews], 'approvals': approvals,
                'feedback': preview_feedback.history(db, generation_id),
                'blockers': blockers, 'verification_id': session['id'] if session else None,
                'scenarios': verification_plan.scenarios(source['document']) if source else {},
                'approved': current is not None, 'can_download': current is not None, 'current_approval': current}


@router.post('/feedback')
def submit_feedback(project_id: int, generation_id: UUID, data: Feedback):
    note = data.note.strip()
    if not note or '\x00' in note:
        raise HTTPException(422, '발견한 내용이나 변경할 요구사항을 입력하세요.')

    def existing(db):
        old = db.execute("""SELECT f.* FROM preview_feedback f JOIN code_generation g ON g.id=f.generation_id
            WHERE f.id=%s AND g.project_id=%s AND f.generation_id=%s""",
            (data.request_id, project_id, generation_id)).fetchone()
        if old and (old['preview_id'], old['kind'], old['note']) != (data.preview_id, data.kind, note):
            raise HTTPException(409, '같은 요청 ID의 내용이 다릅니다.')
        return old

    with interview.connection() as db:
        old = existing(db)
        if old:
            return old
        interview.acquire(db, allow_verification=True)
        try:
            recover(db)
            with db.transaction():
                old = existing(db)
                if old:
                    return old
                source = verification.current(db, project_id, generation_id)
                preview = db.execute('SELECT * FROM app_preview WHERE id=%s AND generation_id=%s FOR UPDATE',
                                     (data.preview_id, generation_id)).fetchone()
                if not preview or preview['status'] != 'ready' or preview['requests'] < 1:
                    raise HTTPException(409, '현재 생성본의 미리보기를 열고 동작 기록이 반영된 뒤 제출하세요.')
                if db.execute("SELECT 1 FROM preview_feedback WHERE id=%s", (data.request_id,)).fetchone():
                    raise HTTPException(409, '다른 미리보기의 요청 ID입니다.')
                session_id = None
                if data.kind == 'defect' and not active():
                    if db.execute("SELECT 1 FROM verification_session WHERE id=%s", (data.request_id,)).fetchone():
                        raise HTTPException(409, '이미 사용한 독립 검증 요청 ID입니다.')
                    if db.execute("SELECT 1 FROM verification_session WHERE status=ANY(%s)",
                                  (list(verification.ACTIVE),)).fetchone():
                        raise HTTPException(409, '독립 검증·수정이 진행 중입니다. 완료 후 다시 제출하세요.')
                    session_id = data.request_id
                    previous = verification.previous_plan(db, source)
                    db.execute("""INSERT INTO verification_session
                        (id,root_generation_id,current_generation_id,status,plan,plan_sha256)
                        VALUES (%s,%s,%s,'queued',%s,%s)""", (session_id, generation_id, generation_id,
                        Jsonb(previous['plan']) if previous else None, previous['plan_sha256'] if previous else None))
                feedback = db.execute("""INSERT INTO preview_feedback
                    (id,preview_id,generation_id,verification_id,document_id,document_version,files_sha256,note,kind)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                    (data.request_id, data.preview_id, generation_id, session_id, source['document_id'],
                     source['document_version'], Jsonb(source['files_sha256']), note, data.kind)).fetchone()
                if data.kind == 'defect' and active():
                    from dev_agent.engines.qa.next.routes import reserve
                    reserve(db, source, feedback["id"])
                return feedback
        finally:
            db.execute('SELECT pg_advisory_unlock(%s)', (interview.LOCK,))


@router.post('/previews')
def reserve_preview(project_id: int, generation_id: UUID, data: Request):
    with interview.connection() as db:
        interview.acquire(db)
        try:
            source = verification.current(db, project_id, generation_id)
            recover(db)
            old = db.execute('SELECT * FROM app_preview WHERE id=%s', (data.request_id,)).fetchone()
            if old:
                if old['generation_id'] != generation_id:
                    raise HTTPException(409, '다른 생성본의 요청 ID입니다.')
                return execution.public(old)
            if db.execute("SELECT 1 FROM app_preview WHERE status IN ('queued','starting','ready')").fetchone():
                raise HTTPException(409, '기존 미리보기를 종료한 뒤 시작하세요.')
            return execution.public(db.execute("INSERT INTO app_preview(id,generation_id,status) VALUES (%s,%s,'queued') RETURNING *",
                                               (data.request_id, source['id'])).fetchone())
        finally:
            db.execute('SELECT pg_advisory_unlock(%s)', (interview.LOCK,))


@router.post('/previews/{preview_id}/stop')
def stop_preview(project_id: int, generation_id: UUID, preview_id: UUID):
    generation.get_generation(project_id, generation_id)
    with interview.connection() as db:
        row = db.execute("UPDATE app_preview SET status='stopped' WHERE id=%s AND generation_id=%s RETURNING *",
                         (preview_id, generation_id)).fetchone()
        if not row:
            raise HTTPException(404, '미리보기가 없습니다.')
        return execution.public(row)


@router.put('/observations/{scenario_id}')
def save_observation(project_id: int, generation_id: UUID, scenario_id: str, data: PreviewObservation):
    if '\x00' in data.note:
        raise HTTPException(422, '확인 메모에 사용할 수 없는 문자가 있습니다.')
    with interview.connection() as db:
        interview.acquire(db)
        try:
            source = verification.current(db, project_id, generation_id)
            if scenario_id not in verification_plan.scenarios(source['document']):
                raise HTTPException(404, '승인된 확인 항목이 없습니다.')
            recover(db)
            preview = db.execute("""SELECT 1 FROM app_preview WHERE id=%s AND generation_id=%s
                AND status='ready' AND requests>0""", (data.preview_id, generation_id)).fetchone()
            if not preview:
                raise HTTPException(409, '이 생성본의 미리보기에서 앱을 열고 확인하세요.')
            return db.execute("""INSERT INTO preview_observation (generation_id,scenario_id,preview_id,result,note)
                VALUES (%s,%s,%s,%s,%s) ON CONFLICT (generation_id,scenario_id) DO UPDATE
                SET preview_id=EXCLUDED.preview_id,result=EXCLUDED.result,note=EXCLUDED.note,updated_at=now()
                RETURNING *""", (generation_id, scenario_id, data.preview_id, data.result,
                                 data.note.strip() if data.result != 'unchecked' else '')).fetchone()
        finally:
            db.execute('SELECT pg_advisory_unlock(%s)', (interview.LOCK,))


@router.post('/approval')
def approve(project_id: int, generation_id: UUID, data: Approval):
    with interview.connection() as db:
        interview.acquire(db)
        try:
            source = verification.current(db, project_id, generation_id)
            session, _ = passed_verification(db, source)
            if not data.confirmed or data.verification_id != session['id']:
                raise HTTPException(409, '현재 독립 검사 결과와 명시적 직접 확인이 필요합니다.')
            observations = [o.model_dump() for o in data.observations]
            ids = set(verification_plan.scenarios(source['document']))
            if (len(observations) != len(ids) or {o['scenario_id'] for o in observations} != ids
                    or not all(o['passed'] and o['note'].strip() for o in observations)):
                raise HTTPException(409, '모든 승인 시나리오를 직접 확인하고 결과를 기록하세요.')
            recover(db)
            preview = db.execute('SELECT * FROM app_preview WHERE id=%s AND generation_id=%s',
                                 (data.preview_id, generation_id)).fetchone()
            if not preview or preview['status'] != 'ready' or preview['requests'] < 1:
                raise HTTPException(409, '현재 코드 미리보기를 열어 실제 동작을 확인하세요.')
            old = db.execute(f'SELECT * FROM {approval_table()} WHERE id=%s', (data.request_id,)).fetchone()
            if old:
                if (old['generation_id'] != generation_id or old['preview_id'] != data.preview_id
                        or old['verification_id'] != data.verification_id or old['observations'] != observations):
                    raise HTTPException(409, '같은 확인 ID의 내용이 다릅니다.')
                return old
            return db.execute(f"""INSERT INTO {approval_table()}
                (id,generation_id,preview_id,verification_id,plan_sha256,files_sha256,observations)
                VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (data.request_id,generation_id,data.preview_id,session['id'],session['plan_sha256'],
                 Jsonb(source['files_sha256']),Jsonb(observations))).fetchone()
        finally:
            db.execute('SELECT pg_advisory_unlock(%s)', (interview.LOCK,))


@router.get('/bundle')
def bundle(project_id: int, generation_id: UUID):
    with interview.connection() as db:
        interview.acquire(db)
        try:
            source = verification.current(db, project_id, generation_id)
            state = review(project_id, generation_id)
            if not state['can_download']:
                raise HTTPException(409, '자동 검사와 직접 확인·최종 승인이 필요합니다.')
            if active():
                from dev_agent.engines.qa.next.routes import detail
                evidence = detail(state['verification_id'])
            else:
                evidence = verification.detail(project_id,generation_id,state['verification_id'])
            # Public evidence only, never worker tokens or private environment settings.
            evidence.pop('token',None)
            run = db.execute('SELECT * FROM execution_run WHERE generation_id=%s ORDER BY created_at DESC,id DESC LIMIT 1', (generation_id,)).fetchone()
            evidence['execution'] = execution.public(run)
            output = io.BytesIO()
            with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as archive:
                for name,text in source['files'].items():
                    archive.writestr('app/'+name,text)
                for name,value in [('requirements',source['document']),('verification',evidence),
                                   ('approval',state['current_approval']),('manifest',{
                                       'generation_id':str(generation_id),'files_sha256':source['files_sha256'],
                                       'implementation':source['implementation'],'document_version':source['document_version']})]:
                    archive.writestr(name+'.json',json.dumps(value,default=str,ensure_ascii=False,indent=2))
                runtime = source.get('implementation') or {'runtime':'python-3.12-stdlib'}
                command = 'python app.py' if runtime['runtime']=='python-3.12-stdlib' else 'node app.mjs'
                storage = ('브라우저 localStorage에 저장합니다. 같은 브라우저와 주소에서 새로고침해도 유지됩니다.\n'
                           if runtime.get('storage')=='localStorage' else '메모리 저장은 앱 종료 시 사라집니다.\n')
                archive.writestr('START-HERE.txt',f'앱 폴더: app\n실행: cd app && {command}\n주소: http://127.0.0.1:8080\n'
                                 'Python 3.12 또는 Node 22가 필요합니다. 외부 패키지는 필요하지 않습니다.\n'
                                 f'{storage}실제 테스트·확인 기록은 JSON을 참고하세요.\n')
            return Response(output.getvalue(),media_type='application/zip',headers={
                'Content-Disposition':f'attachment; filename="app-{generation_id}.zip"'})
        finally:
            db.execute('SELECT pg_advisory_unlock(%s)', (interview.LOCK,))


def worker(action, preview_id=None, token=None, data=None):
    with interview.connection() as db:
        recover(db)
        if action == 'next':
            row=db.execute("SELECT id FROM app_preview WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            return str(row['id']) if row else None
        row=db.execute('SELECT * FROM app_preview WHERE id=%s',(preview_id,)).fetchone()
        if not row:
            return None
        source=db.execute('SELECT * FROM code_generation WHERE id=%s',(row['generation_id'],)).fetchone()
        try:
            verification.current(db,source['project_id'],source['id'])
        except HTTPException:
            db.execute("""UPDATE app_preview SET status='failed',error='stale_generation'
                WHERE id=%s AND status IN ('queued','starting','ready')""", (preview_id,))
            return None
        if action == 'claim':
            newtoken=uuid4()
            row=db.execute("""UPDATE app_preview SET status='starting',token=%s,heartbeat=now()
                WHERE id=%s AND status='queued' RETURNING *""",(newtoken,preview_id)).fetchone()
            return dict(source,preview={'id':str(preview_id),'token':str(newtoken)}) if row else None
        if row['token']!=token or row['status'] not in ('starting','ready'):
            return None
        if action == 'heartbeat':
            observed = (data or {}).get('observed_requests', 0)
            if type(observed) is not int or not 0 <= observed <= 2147483647:
                raise ValueError('Invalid preview observation count')
            db.execute('UPDATE app_preview SET heartbeat=now(),requests=requests+%s WHERE id=%s',
                       (observed,preview_id))
        elif action == 'ready':
            port=data['port']
            if type(port) is not int or not 1024<=port<=65535:
                raise ValueError('Invalid preview port')
            hostname=data.get('hostname')
            storage = (source['implementation'] or {}).get('storage') == 'localStorage'
            tailnet = bool(os.environ.get('PREVIEW_TAILNET_CLIENTS'))
            suffix = 'test' if tailnet else 'localhost'
            if storage or tailnet:
                if not isinstance(hostname, str) or not re.fullmatch(rf'preview-[0-9a-f]{{32}}\.{suffix}', hostname):
                    raise ValueError('Expected an isolated preview hostname')
            elif hostname is not None:
                raise ValueError('Unexpected preview hostname')
            db.execute("UPDATE app_preview SET status='ready',port=%s,hostname=%s,heartbeat=now() WHERE id=%s",
                       (port,hostname,preview_id))
        elif action == 'observed':
            db.execute('UPDATE app_preview SET requests=requests+1 WHERE id=%s',(preview_id,))
        elif action == 'failed':
            db.execute("UPDATE app_preview SET status='failed',error=%s WHERE id=%s",(str(data.get('error','preview_failed'))[:2000],preview_id))
        return execution.public(row)


def main():
    if sys.argv[1:] == ['next','--wait']:
        from dev_agent.platform.shared.worker_poll import poll
        result=poll(lambda:worker('next'),idle_seconds=6,wait=True)
    else:
        result=worker(sys.argv[1],UUID(sys.argv[2]) if len(sys.argv)>2 else None,
                      UUID(sys.argv[3]) if len(sys.argv)>3 else None,json.load(sys.stdin))
    print(json.dumps(result,default=str,ensure_ascii=False))


lifecycle.register_initializer(initialize)


if __name__=='__main__':main()

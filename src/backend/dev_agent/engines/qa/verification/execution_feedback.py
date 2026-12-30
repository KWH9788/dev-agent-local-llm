"""Bridge trusted execution evidence into the existing bounded repair state machine."""
from uuid import UUID, uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from dev_agent.engines.development.execution import service as execution
from dev_agent.engines.qa.delivery import preview_feedback
from dev_agent.engines.qa.next.config import active
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.platform.shared import lifecycle

ISSUE = 'execution'


def report(db, source, run):
    value = {'schema_version':1, 'scenario_id':ISSUE, 'kind':'execution',
             'document_id':str(source['document_id']), 'document_version':source['document_version'],
             'generation_id':str(source['id']), 'files_sha256':source['files_sha256'],
             'run_id':str(run['id']), 'stage':run['stage'], 'exit_code':run['exit_code'],
             'expected':'지원 런타임에서 빌드·기동·생성 테스트가 실제 통과해야 한다. 승인 기준과 테스트 의미를 유지한다.',
             'reproduction':['동일 생성 파일을 제한 컨테이너에서 빌드·기동·생성 테스트 실행'],
             'actual':run['log']}
    db.execute('''INSERT INTO verification_issue(document_id,scenario_id,report)
        VALUES (%s,%s,%s) ON CONFLICT(document_id,scenario_id)
        DO UPDATE SET report=excluded.report,resolved=false''',
        (source['document_id'],ISSUE,Jsonb(value)))
    return value


def queue_failure(db, run):
    """Called atomically with a finished execution, never with untrusted HTTP evidence."""
    if active():
        from dev_agent.engines.qa.next.execution_repair import queue
        return queue(db, run)
    from dev_agent.engines.qa.verification import service as verification
    if (run['status'] != 'failed' or run['exit_code'] != 1 or run['stage'] not in ('build','startup','tests')
            or not run['log'].strip()):
        return
    source = db.execute('SELECT * FROM code_generation WHERE id=%s',(run['generation_id'],)).fetchone()
    try:
        verification.current(db,source['project_id'],source['id'])
    except HTTPException:
        return
    if db.execute('SELECT 1 FROM verification_session WHERE status=ANY(%s)',(list(verification.ACTIVE),)).fetchone():
        return
    report(db,source,run)
    exhausted = not verification.can_attempt_repair(verification.repair_budget(db,source,[ISSUE]))
    # Reuse valid immutable criteria; a technical failure never changes them.
    previous = verification.previous_plan(db,source)
    db.execute('''INSERT INTO verification_session(id,root_generation_id,current_generation_id,status,plan,plan_sha256,error,help)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)''',
        (uuid4(),source['id'],source['id'],'held' if exhausted else 'repair_queued',
         Jsonb(previous['plan']) if previous else None,previous['plan_sha256'] if previous else None,
         'repair_limit' if exhausted else None,'실행 실패 자동 수정 3회를 소진했습니다.' if exhausted else None))


def on_execution_finished(db, run):
    if run['exit_code'] == 1:
        queue_failure(db, run)
    elif run['exit_code'] == 0 and active():
        from dev_agent.engines.qa.next.execution_repair import after_success
        after_success(db, run)


def begin(session_id, token):
    from dev_agent.engines.qa.verification import service as verification
    with interview.connection() as db, db.transaction():
        row,source=verification.claimed(db,session_id,token,'running')
        # Every verification run checks the actual current files, including repaired generated tests.
        run_id=uuid4()
        db.execute('''INSERT INTO execution_run(id,generation_id,status,stage,token,lease_until)
            VALUES (%s,%s,'running','preparing',%s,clock_timestamp()+interval '12 minutes')''',
            (run_id,source['id'],token))
        return dict(source,execution={'id':str(run_id),'token':str(token)})


def finish(session_id, token, data):
    from dev_agent.engines.qa.verification import service as verification
    with interview.connection() as db, db.transaction():
        row,source=verification.claimed(db,session_id,token,'running')
        run=db.execute('SELECT * FROM execution_run WHERE id=%s FOR UPDATE',(UUID(data['run_id']),)).fetchone()
        code=data['exit_code']; stage=data['stage']; log=data['log']
        if (not run or run['generation_id']!=source['id'] or run['token']!=token or run['status']!='running'
                or type(code) is not int or not 0<=code<=255 or stage not in execution.STAGES
                or not isinstance(log,str) or len(log.encode())>1048576 or (code==0 and stage!='tests')):
            raise ValueError('Execution evidence does not match the verification claim')
        run=db.execute('''UPDATE execution_run SET status=%s,stage=%s,exit_code=%s,log=%s,finished_at=now()
            WHERE id=%s RETURNING *''',('completed' if code==0 else 'failed',stage,code,log.replace('\x00','\\0'),run['id'])).fetchone()
        if code==0:
            db.execute('UPDATE verification_issue SET resolved=true WHERE document_id=%s AND scenario_id=%s',
                       (source['document_id'],ISSUE))
            return {'status':'ready_for_http_result'}
        if preview_feedback.for_session(db, session_id):
            db.execute("""UPDATE verification_session SET status='held',error='preview_execution_failed',
                help='요청한 증상을 확인하기 전에 앱 실행이 실패했습니다.',finished_at=now() WHERE id=%s""", (session_id,))
            db.execute("UPDATE verification_attempt SET status='held',log=%s,exit_code=%s,finished_at=now() WHERE id=%s",
                       (run['log'], code, row['work_id']))
            return {'status':'held'}
        if code!=1 or stage not in ('build','startup','tests') or not log.strip():
            db.execute("UPDATE verification_session SET status='held',error='execution_worker_failed',finished_at=now() WHERE id=%s",(session_id,))
            db.execute("UPDATE verification_attempt SET status='held',log=%s,exit_code=%s,finished_at=now() WHERE id=%s",
                       (log,code,row['work_id']))
            return {'status':'held'}
        defect=report(db,source,run)
        # Preserve independently observed app defects before scheduling repair.
        observed=data.get('observations')
        if observed is not None:
            result = verification.finish_in_database(db,session_id,token,observed,execution_defect=defect)
            return {'status':result['status']}
        else:
            exhausted = not verification.can_attempt_repair(verification.repair_budget(db,source,[ISSUE]))
            db.execute("UPDATE verification_attempt SET status='failed',log=%s,exit_code=%s,finished_at=now() WHERE id=%s",
                       (log,code,row['work_id']))
            db.execute("""UPDATE verification_session SET status=%s,error=%s,
                help=CASE WHEN %s THEN '자동 수정 3회를 소진했습니다. 결함과 수정 기록을 검토하세요.' ELSE NULL END,
                finished_at=CASE WHEN %s THEN now() ELSE NULL END WHERE id=%s""",
                ('held' if exhausted else 'repair_queued','repair_limit' if exhausted else None,exhausted,exhausted,session_id))
        return {'status':'held' if exhausted else 'repair_queued'}


lifecycle.register_execution_listener(on_execution_finished)

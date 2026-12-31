"""Development owns generation and execution records. The caller owns the transaction."""
from psycopg.types.json import Jsonb


def initialize(db):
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
    db.execute("ALTER TABLE code_generation ADD COLUMN IF NOT EXISTS parent_generation_id uuid")
    db.execute("""ALTER TABLE IF EXISTS execution_run ADD COLUMN IF NOT EXISTS
        retry_of uuid REFERENCES execution_run(id)""")


def recover_pending(db):
    db.execute("""UPDATE code_generation SET status='failed', error='interrupted', finished_at=now()
        WHERE status='pending'""")


def delete_project_generations(db, project_id):
    db.execute("DELETE FROM code_generation WHERE project_id=%s", (project_id,))


def generating(db):
    return db.execute("SELECT 1 FROM code_generation WHERE status='pending'").fetchone()


def executing(db):
    return db.execute("SELECT 1 FROM execution_run WHERE status IN ('queued', 'running')").fetchone()


def queue_execution(db, check_id, generation_id):
    db.execute("""INSERT INTO execution_run(id,generation_id,status)
        VALUES (%s,%s,'queued')""", (check_id, generation_id))


def queue_retry(db, run_id, gid, original_id):
    db.execute("""INSERT INTO execution_run(id,generation_id,status,retry_of)
        VALUES (%s,%s,'queued',%s) ON CONFLICT DO NOTHING""", (run_id, gid, original_id))


def add_revision(db, gid, parent_id, model, files, hashes, implementation):
    db.execute(
        """INSERT INTO code_generation
        (id,project_id,document_id,document_version,document,model,status,parent_generation_id,
         files,files_sha256,implementation,official_api_context,finished_at)
        SELECT %s,project_id,document_id,document_version,document,%s,'completed',id,
               %s,%s,%s,official_api_context,clock_timestamp()
        FROM code_generation WHERE id=%s""",
        (gid, model, Jsonb(files), Jsonb(hashes), Jsonb(implementation) if implementation else None, parent_id),
    )


def record_check(db, check_id, generation_id, exit_code, log):
    db.execute("""INSERT INTO generated_check (id, generation_id, exit_code, log)
        VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING""", (check_id, generation_id, exit_code, log))


def start_execution(db, run_id, generation_id, token):
    db.execute('''INSERT INTO execution_run(id,generation_id,status,stage,token,lease_until)
        VALUES (%s,%s,'running','preparing',%s,clock_timestamp()+interval '12 minutes')''',
        (run_id,generation_id,token))


def finish_execution(db, run_id, code, stage, log):
    return db.execute('''UPDATE execution_run SET status=%s,stage=%s,exit_code=%s,log=%s,finished_at=now()
        WHERE id=%s RETURNING *''',('completed' if code==0 else 'failed',stage,code,log.replace('\x00','\\0'),run_id)).fetchone()


def add_operator_revision(db, request_id, source, generation_id, files, digests, implementation):
    db.execute("""INSERT INTO code_generation
        (id,project_id,document_id,document_version,document,model,status,parent_generation_id,
         files,files_sha256,implementation,official_api_context,finished_at)
        VALUES (%s,%s,%s,%s,%s,'operator','completed',%s,%s,%s,%s,%s,now())""",
        (request_id, source["project_id"], source["document_id"], source["document_version"],
         Jsonb(source["document"]), generation_id, Jsonb(files), Jsonb(digests), Jsonb(implementation),
         Jsonb(source["official_api_context"])))


def reserve_revision(db, child_id, source, model):
    db.execute("""INSERT INTO code_generation
        (id,project_id,document_id,document_version,document,model,status,parent_generation_id,official_api_context)
        VALUES (%s,%s,%s,%s,%s,%s,'pending',%s,%s)""", (child_id, source["project_id"], source["document_id"],
        source["document_version"], Jsonb(source["document"]), model, source["id"],
        Jsonb(source["official_api_context"])))


def complete_revision(db, generation_id, files, digests, implementation):
    return db.execute("""UPDATE code_generation SET files=%s,files_sha256=%s,implementation=%s,status='completed',
        finished_at=now() WHERE id=%s AND status='pending' RETURNING id""",
        (Jsonb(files), Jsonb(digests), Jsonb(implementation), generation_id)).fetchone()


def interrupt_revisions(db, ids):
    if ids:
        db.execute("""UPDATE code_generation SET status='failed', error='verification_interrupted', finished_at=now()
            WHERE status='pending' AND id=ANY(%s)""", (ids,))


def interrupt_executions(db, ids):
    if ids:
        db.execute("""UPDATE execution_run SET status='failed',error='verification_interrupted',finished_at=clock_timestamp()
            WHERE status='running' AND id=ANY(%s)""", (ids,))

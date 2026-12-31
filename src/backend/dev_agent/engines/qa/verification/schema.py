def initialize(db):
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

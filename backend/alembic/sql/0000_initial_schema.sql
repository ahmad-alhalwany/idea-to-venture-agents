-- ============================================================
-- Idea-to-Venture — initial schema (single source of truth)
-- Applied by Alembic revision 0000_initial_schema
-- Idempotent: safe if partially applied
-- ============================================================

-- Expected connection: migrator (table owner). app_user is runtime-only.
-- 1. Users
CREATE TABLE IF NOT EXISTS users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           VARCHAR(255) UNIQUE NOT NULL,
    hashed_password VARCHAR(255) NOT NULL,
    full_name       VARCHAR(255) NOT NULL,
    role            VARCHAR(50) NOT NULL DEFAULT 'owner' CHECK (role IN ('owner','reviewer','admin')),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW(),
    deleted_at      TIMESTAMPTZ
);

-- 2. Ideas
CREATE TABLE IF NOT EXISTS ideas (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id        UUID NOT NULL REFERENCES users(id),
    title           VARCHAR(500) NOT NULL,
    description     TEXT NOT NULL,
    current_stage   VARCHAR(50) NOT NULL DEFAULT 'intake' CHECK (current_stage IN ('intake','evaluation','market_analysis','business_case','critic','venture_ready','rejected')),
    langgraph_thread_id VARCHAR(255) UNIQUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_ideas_owner ON ideas(owner_id);
CREATE INDEX IF NOT EXISTS ix_ideas_stage ON ideas(current_stage);

-- 3. Stage Runs
CREATE TABLE IF NOT EXISTS stage_runs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id         UUID NOT NULL REFERENCES ideas(id),
    stage           VARCHAR(50) NOT NULL CHECK (stage IN ('intake','evaluation','market_analysis','business_case','critic','venture_ready','rejected')),
    run_number      SMALLINT NOT NULL DEFAULT 1,
    status          VARCHAR(50) NOT NULL DEFAULT 'running' CHECK (status IN ('running','deciding','done','approved','rejected','edited','failed','sent_back','stale')),
    agent_output    JSONB,
    error_message   TEXT,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at    TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS ix_stage_runs_idea ON stage_runs(idea_id);
CREATE INDEX IF NOT EXISTS ix_stage_runs_status ON stage_runs(status);

-- 4. Approvals
CREATE TABLE IF NOT EXISTS approvals (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    stage_run_id    UUID NOT NULL REFERENCES stage_runs(id),
    idea_id         UUID NOT NULL REFERENCES ideas(id),
    decided_by      UUID NOT NULL REFERENCES users(id),
    decision        VARCHAR(50) NOT NULL CHECK (decision IN ('approved','rejected','edited','send_back')),
    comment         TEXT,
    edit_payload    JSONB,
    decided_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_approvals_stage_run_id ON approvals(stage_run_id);
CREATE INDEX IF NOT EXISTS ix_approvals_idea ON approvals(idea_id);
CREATE INDEX IF NOT EXISTS ix_approvals_decided_by ON approvals(decided_by);

-- 5. LLM Calls
CREATE TABLE IF NOT EXISTS llm_calls (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    stage_run_id    UUID REFERENCES stage_runs(id),
    provider        VARCHAR(50) NOT NULL,
    model           VARCHAR(100) NOT NULL,
    tokens_in       INTEGER NOT NULL DEFAULT 0,
    tokens_out      INTEGER NOT NULL DEFAULT 0,
    cost_eur        NUMERIC(10, 6) NOT NULL DEFAULT 0,
    latency_ms      INTEGER NOT NULL,
    status          VARCHAR(50) NOT NULL DEFAULT 'success' CHECK (status IN ('success','timeout','provider_error','fallback_used')),
    error_message   TEXT,
    called_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_llm_calls_stage_run ON llm_calls(stage_run_id);
CREATE INDEX IF NOT EXISTS ix_llm_calls_called_at ON llm_calls(called_at);

-- 6. Audit Log
CREATE SEQUENCE IF NOT EXISTS audit_log_seq START 1;

CREATE TABLE IF NOT EXISTS audit_logs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    sequence_number BIGINT NOT NULL DEFAULT nextval('audit_log_seq'),
    actor_user_id   UUID REFERENCES users(id),
    actor_ip        INET,
    event_type      VARCHAR(50) NOT NULL CHECK (event_type IN ('idea_submitted','stage_started','stage_completed','stage_failed','approval_requested','approval_decided','idea_rejected','idea_venture_ready','user_login','permission_denied','intake_owner_answers')),
    idea_id         UUID,
    stage_run_id    UUID,
    meta            JSONB NOT NULL DEFAULT '{}',
    content_hash    VARCHAR(64) NOT NULL DEFAULT 'pending',
    previous_hash   VARCHAR(64),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_audit_event_type ON audit_logs(event_type);
CREATE INDEX IF NOT EXISTS ix_audit_created_at ON audit_logs(created_at);
CREATE INDEX IF NOT EXISTS ix_audit_idea_id ON audit_logs(idea_id);

-- RLS
ALTER TABLE ideas      ENABLE ROW LEVEL SECURITY;
ALTER TABLE ideas      FORCE  ROW LEVEL SECURITY;
ALTER TABLE stage_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE stage_runs FORCE  ROW LEVEL SECURITY;
ALTER TABLE approvals  ENABLE ROW LEVEL SECURITY;
ALTER TABLE approvals  FORCE  ROW LEVEL SECURITY;
ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_logs FORCE  ROW LEVEL SECURITY;

-- Ideas policies
DROP POLICY IF EXISTS ideas_select ON ideas;
CREATE POLICY ideas_select ON ideas FOR SELECT TO app_user
    USING (
        owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
    );

DROP POLICY IF EXISTS ideas_insert ON ideas;
CREATE POLICY ideas_insert ON ideas FOR INSERT TO app_user
    WITH CHECK (
        owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
    );

-- Stage runs policies
DROP POLICY IF EXISTS stage_runs_select ON stage_runs;
CREATE POLICY stage_runs_select ON stage_runs FOR SELECT TO app_user
    USING (
        EXISTS (
            SELECT 1 FROM ideas i
            WHERE i.id = stage_runs.idea_id
            AND (
                i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
            )
        )
    );

DROP POLICY IF EXISTS stage_runs_insert ON stage_runs;
CREATE POLICY stage_runs_insert ON stage_runs FOR INSERT TO agent_role
    WITH CHECK (true);

DROP POLICY IF EXISTS stage_runs_update ON stage_runs;
CREATE POLICY stage_runs_update ON stage_runs FOR UPDATE TO agent_role
    USING (true);

DROP POLICY IF EXISTS stage_runs_insert_app ON stage_runs;
CREATE POLICY stage_runs_insert_app ON stage_runs FOR INSERT TO app_user
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM ideas i
            WHERE i.id = stage_runs.idea_id
            AND (
                i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
            )
        )
    );

DROP POLICY IF EXISTS stage_runs_update_app ON stage_runs;
CREATE POLICY stage_runs_update_app ON stage_runs FOR UPDATE TO app_user
    USING (
        EXISTS (
            SELECT 1 FROM ideas i
            WHERE i.id = stage_runs.idea_id
            AND (
                i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
            )
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM ideas i
            WHERE i.id = stage_runs.idea_id
            AND (
                i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
            )
        )
    );

-- Approvals policies (owner history SELECT + SoD INSERT)
DROP POLICY IF EXISTS approvals_select ON approvals;
CREATE POLICY approvals_select ON approvals FOR SELECT TO app_user
    USING (
        current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
        OR decided_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        OR EXISTS (
            SELECT 1 FROM ideas i
            WHERE i.id = approvals.idea_id
              AND i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    );

DROP POLICY IF EXISTS approvals_insert ON approvals;
CREATE POLICY approvals_insert ON approvals FOR INSERT TO app_user
    WITH CHECK (
        current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
        AND decided_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        AND NOT EXISTS (
            SELECT 1 FROM ideas i
            WHERE i.id = approvals.idea_id
              AND i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    );

-- Audit policies
DROP POLICY IF EXISTS audit_insert ON audit_logs;
CREATE POLICY audit_insert ON audit_logs FOR INSERT TO app_user
    WITH CHECK (true);

DROP POLICY IF EXISTS audit_insert_agent ON audit_logs;
CREATE POLICY audit_insert_agent ON audit_logs FOR INSERT TO agent_role
    WITH CHECK (true);

DROP POLICY IF EXISTS audit_select ON audit_logs;
CREATE POLICY audit_select ON audit_logs FOR SELECT TO app_user
    USING (current_setting('app.current_user_role', true) = 'admin');

-- Grants
GRANT SELECT, INSERT, UPDATE ON users, ideas, approvals TO app_user;
GRANT SELECT, INSERT ON audit_logs TO app_user;
GRANT SELECT, INSERT, UPDATE ON stage_runs TO app_user;
GRANT SELECT, INSERT ON llm_calls TO app_user;
GRANT DELETE ON users, ideas, stage_runs, approvals TO app_user;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_user;

GRANT SELECT ON ideas TO agent_role;
GRANT SELECT, INSERT, UPDATE ON stage_runs TO agent_role;
GRANT SELECT, INSERT ON llm_calls TO agent_role;
GRANT INSERT ON audit_logs TO agent_role;

REVOKE TRUNCATE ON audit_logs FROM app_user, agent_role;
REVOKE UPDATE, DELETE ON audit_logs FROM app_user, agent_role;

-- Immutable audit triggers
CREATE OR REPLACE FUNCTION prevent_audit_modification()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION
        'SECURITY: audit_logs is immutable. Operation=%, id=%',
        TG_OP, OLD.id;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

DROP TRIGGER IF EXISTS trg_audit_no_modify ON audit_logs;
CREATE TRIGGER trg_audit_no_modify
    BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION prevent_audit_modification();

CREATE OR REPLACE FUNCTION prevent_audit_truncate()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'SECURITY: TRUNCATE on audit_logs is forbidden.';
    RETURN NULL;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

DROP TRIGGER IF EXISTS trg_audit_no_truncate ON audit_logs;
CREATE TRIGGER trg_audit_no_truncate
    BEFORE TRUNCATE ON audit_logs
    FOR EACH STATEMENT EXECUTE FUNCTION prevent_audit_truncate();

CREATE OR REPLACE FUNCTION compute_audit_hash()
RETURNS TRIGGER AS $$
DECLARE
    prev_hash TEXT;
    content   TEXT;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('audit_chain_lock'));

    SELECT content_hash INTO prev_hash
    FROM audit_logs
    ORDER BY sequence_number DESC
    LIMIT 1;

    prev_hash := COALESCE(prev_hash, 'GENESIS_IDEA_VENTURE');

    content := CONCAT(
        NEW.id::text,                                       '|',
        COALESCE(NEW.actor_user_id::text, 'system'),        '|',
        NEW.event_type::text,                               '|',
        COALESCE(NEW.idea_id::text, 'null'),                '|',
        COALESCE(NEW.stage_run_id::text, 'null'),           '|',
        NEW.created_at::text,                               '|',
        prev_hash
    );

    NEW.content_hash  := encode(digest(content, 'sha256'), 'hex');
    NEW.previous_hash := prev_hash;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

DROP TRIGGER IF EXISTS trg_audit_hash ON audit_logs;
CREATE TRIGGER trg_audit_hash
    BEFORE INSERT ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION compute_audit_hash();

CREATE OR REPLACE FUNCTION verify_audit_chain()
RETURNS TABLE(record_id UUID, seq BIGINT, is_valid BOOLEAN) AS $$
DECLARE
    rec       RECORD;
    prev_hash TEXT := 'GENESIS_IDEA_VENTURE';
    content   TEXT;
    expected  TEXT;
BEGIN
    FOR rec IN SELECT * FROM audit_logs ORDER BY sequence_number ASC LOOP
        content := CONCAT(
            rec.id::text,                                       '|',
            COALESCE(rec.actor_user_id::text, 'system'),        '|',
            rec.event_type::text,                               '|',
            COALESCE(rec.idea_id::text, 'null'),                '|',
            COALESCE(rec.stage_run_id::text, 'null'),           '|',
            rec.created_at::text,                               '|',
            prev_hash
        );
        expected := encode(digest(content, 'sha256'), 'hex');
        RETURN QUERY SELECT rec.id, rec.sequence_number, (expected = rec.content_hash);
        prev_hash := rec.content_hash;
    END LOOP;
END;
$$ LANGUAGE plpgsql;

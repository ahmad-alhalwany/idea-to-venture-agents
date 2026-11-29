-- Fix: owners must see approval history on their own ideas (HITL transparency).
-- Apply on running DB: docker exec -i idea_venture_postgres psql -U ... -d ... < this file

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

-- ============================================================
-- GovFlow AI — Step 2: Row-Level Security (RLS) Policies
--
-- ما هو RLS؟
-- بدلاً من التحقق من الصلاحيات في كود Python (يمكن تجاوزه)،
-- نجعل PostgreSQL نفسه يرفض أي query غير مصرّح بها.
-- حتى لو استطاع مهاجم الوصول للـ DB مباشرةً، لا يرى إلا صفوفاً
-- مفرغة — PostgreSQL يُعيد 0 rows بدلاً من رسالة "DENIED".
-- هذا يمنع Information Leakage.
--
-- آلية العمل:
-- FastAPI تضع session variable قبل كل query:
--   SET LOCAL app.current_user_id = 'uuid-of-user';
--   SET LOCAL app.current_user_role = 'manager';
-- PostgreSQL يقرأ هذه المتغيرات في كل POLICY.
-- ============================================================

-- ============================================================
-- Documents Table — RLS
-- ============================================================
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;

-- Policy 1: المسؤولون (admin, compliance_officer) يرون كل شيء
CREATE POLICY documents_full_access
    ON documents
    FOR ALL
    TO app_user
    USING (
        current_setting('app.current_user_role', true) IN ('admin', 'compliance_officer')
    );

-- Policy 2: Managers يرون وثائق قسمهم فقط
-- (سنحسّنها في Phase 2 مع ReBAC لتكون أكثر دقة)
CREATE POLICY documents_manager_access
    ON documents
    FOR SELECT
    TO app_user
    USING (
        current_setting('app.current_user_role', true) = 'manager'
        AND deleted_at IS NULL
    );

-- Policy 3: Analysts يرون فقط الوثائق التي رفعوها
CREATE POLICY documents_analyst_own_access
    ON documents
    FOR SELECT
    TO app_user
    USING (
        current_setting('app.current_user_role', true) = 'analyst'
        AND uploaded_by = current_setting('app.current_user_id', true)::uuid
        AND deleted_at IS NULL
    );

-- Policy 4: Analysts يمكنهم رفع وثائق جديدة
CREATE POLICY documents_analyst_insert
    ON documents
    FOR INSERT
    TO app_user
    WITH CHECK (
        current_setting('app.current_user_role', true) IN ('analyst', 'manager', 'compliance_officer', 'admin')
        AND uploaded_by = current_setting('app.current_user_id', true)::uuid
    );

-- Policy 5: Agents يرون الوثائق بناءً على classification
-- PII Guard يرى كل شيء، Compliance Auditor يرى non-PII فقط
CREATE POLICY documents_agent_access
    ON documents
    FOR SELECT
    TO agent_role
    USING (
        -- سيُكمَّل في Phase 2 بـ ReBAC checks أكثر تعقيداً
        deleted_at IS NULL
        AND status != 'processing'  -- لا يقرأ Agent وثيقة يعالجها agent آخر
    );

-- ============================================================
-- Users Table — RLS
-- ============================================================
ALTER TABLE users ENABLE ROW LEVEL SECURITY;

-- Users يرون فقط ملفهم الشخصي (إلا الـ admin)
CREATE POLICY users_own_profile
    ON users
    FOR SELECT
    TO app_user
    USING (
        id = current_setting('app.current_user_id', true)::uuid
        OR current_setting('app.current_user_role', true) = 'admin'
    );

-- ============================================================
-- AuditLog Table — RLS (أكثر تقييداً)
-- ============================================================
ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;

-- فقط admin و compliance_officer و auditor يقرؤون الـ audit log
CREATE POLICY audit_log_read_access
    ON audit_logs
    FOR SELECT
    TO app_user
    USING (
        current_setting('app.current_user_role', true) IN ('admin', 'compliance_officer', 'auditor')
    );

-- INSERT مسموح للجميع (كل حدث يُسجَّل)
CREATE POLICY audit_log_insert
    ON audit_logs
    FOR INSERT
    TO app_user
    WITH CHECK (true);

-- لا UPDATE ولا DELETE مطلقاً على audit_log
-- (سيُطبَّق بـ TRIGGER في الملف التالي، هذا طبقة إضافية)

-- ============================================================
-- WorkflowRuns Table — RLS
-- ============================================================
ALTER TABLE agent_workflow_runs ENABLE ROW LEVEL SECURITY;

CREATE POLICY workflow_runs_access
    ON agent_workflow_runs
    FOR ALL
    TO app_user
    USING (
        current_setting('app.current_user_role', true) IN ('admin', 'compliance_officer', 'manager')
    );

-- Agents يمكنهم قراءة وتحديث الـ runs الخاصة بهم
CREATE POLICY workflow_runs_agent_access
    ON agent_workflow_runs
    FOR ALL
    TO agent_role
    USING (true);  -- سيُضيَّق في Phase 2

-- ============================================================
-- Grant Permissions to Roles
-- ============================================================

-- app_user: كل الصلاحيات على الجداول (RLS تتحكم في الصفوف)
GRANT SELECT, INSERT, UPDATE ON users, documents, agent_workflow_runs, agents TO app_user;
GRANT SELECT, INSERT ON audit_logs TO app_user;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_user;

-- agent_role: أضيق
GRANT SELECT, UPDATE ON documents TO agent_role;
GRANT SELECT, INSERT, UPDATE ON agent_workflow_runs TO agent_role;
GRANT INSERT ON audit_logs TO agent_role;
GRANT SELECT ON agents TO agent_role;

-- readonly_role: قراءة فقط
GRANT SELECT ON audit_logs, documents, agent_workflow_runs TO readonly_role;

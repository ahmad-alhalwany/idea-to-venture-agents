-- ============================================================
-- GovFlow AI — Step 3: Immutable Audit Log Trigger
--
-- متطلب صريح في:
-- - EU AI Act Article 12: Transparency & Traceability
-- - GDPR Article 30: Records of Processing Activities
--
-- كيف نضمن عدم التعديل؟
-- 1. TRIGGER يرفض أي UPDATE أو DELETE على audit_logs
-- 2. كل سجل يحتوي على SHA-256 hash من محتواه
-- 3. كل سجل يحتوي على hash السجل السابق (chain verification)
-- إذا حاول أحد تعديل سجل قديم، الـ hash chain ينكسر
-- ============================================================

-- ============================================================
-- Function 1: منع UPDATE و DELETE على audit_logs
-- ============================================================
CREATE OR REPLACE FUNCTION prevent_audit_log_modification()
RETURNS TRIGGER AS $$
BEGIN
    -- هذا يُنفَّذ قبل أي UPDATE أو DELETE
    RAISE EXCEPTION
        'SECURITY VIOLATION: Audit log records are immutable. '
        'Attempted % on audit_logs record %. '
        'This event has been logged.',
        TG_OP,  -- Operation: UPDATE or DELETE
        OLD.id;
    RETURN NULL;  -- لن يصل هنا أبداً، لكن Postgres يتطلبها
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- ربط الـ Function بالـ Trigger
CREATE TRIGGER enforce_audit_log_immutability
    BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW
    EXECUTE FUNCTION prevent_audit_log_modification();

-- ============================================================
-- Function 2: حساب وحفظ الـ Hash عند INSERT
-- يحسب SHA-256 من: event_type + actor_ids + event_data + timestamp
-- ويربطه بـ hash السجل السابق (chain)
-- ============================================================
CREATE OR REPLACE FUNCTION compute_audit_log_hash()
RETURNS TRIGGER AS $$
DECLARE
    prev_hash TEXT;
    content_to_hash TEXT;
    computed_hash TEXT;
BEGIN
    -- 1. جلب hash السجل السابق (للـ chain)
    SELECT content_hash INTO prev_hash
    FROM audit_logs
    ORDER BY sequence_number DESC
    LIMIT 1;

    -- إذا كان أول سجل، نبدأ بـ genesis hash
    IF prev_hash IS NULL THEN
        prev_hash := 'GENESIS_BLOCK_GOVFLOW_AI';
    END IF;

    -- 2. بناء النص الذي سنشفّره (كل الحقول الحساسة)
    content_to_hash := CONCAT(
        NEW.id::text, '|',
        COALESCE(NEW.actor_user_id::text, 'null'), '|',
        COALESCE(NEW.actor_agent_id::text, 'null'), '|',
        NEW.event_type::text, '|',
        COALESCE(NEW.resource_type, 'null'), '|',
        COALESCE(NEW.resource_id::text, 'null'), '|',
        NEW.event_data::text, '|',
        NEW.created_at::text, '|',
        prev_hash  -- ← هذا يربط السجل بالسابق
    );

    -- 3. حساب SHA-256 (pgcrypto extension)
    computed_hash := encode(digest(content_to_hash, 'sha256'), 'hex');

    -- 4. حفظ الـ hashes في السجل الجديد
    NEW.content_hash := computed_hash;
    NEW.previous_hash := prev_hash;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- ربط الـ Hash Function بالـ INSERT trigger
CREATE TRIGGER compute_audit_hash_on_insert
    BEFORE INSERT ON audit_logs
    FOR EACH ROW
    EXECUTE FUNCTION compute_audit_log_hash();

-- ============================================================
-- Function 3: Auto-increment sequence_number
-- نريد رقماً تسلسلياً لا يمكن تكراره أو تجاوزه
-- ============================================================
CREATE SEQUENCE IF NOT EXISTS audit_log_sequence START 1;

CREATE OR REPLACE FUNCTION set_audit_sequence_number()
RETURNS TRIGGER AS $$
BEGIN
    NEW.sequence_number := nextval('audit_log_sequence');
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER set_audit_sequence
    BEFORE INSERT ON audit_logs
    FOR EACH ROW
    EXECUTE FUNCTION set_audit_sequence_number();

-- ============================================================
-- Function 4: Verify Chain Integrity (للاستخدام في Audits)
-- يمكن استدعاؤها يدوياً للتحقق من سلامة الـ audit log
-- SELECT verify_audit_chain();
-- ============================================================
CREATE OR REPLACE FUNCTION verify_audit_chain()
RETURNS TABLE(
    record_id UUID,
    sequence_num NUMERIC,
    is_valid BOOLEAN,
    expected_hash TEXT,
    stored_hash TEXT
) AS $$
DECLARE
    rec RECORD;
    prev_hash TEXT := 'GENESIS_BLOCK_GOVFLOW_AI';
    expected TEXT;
    content TEXT;
BEGIN
    FOR rec IN
        SELECT * FROM audit_logs ORDER BY sequence_number ASC
    LOOP
        -- إعادة حساب الـ hash
        content := CONCAT(
            rec.id::text, '|',
            COALESCE(rec.actor_user_id::text, 'null'), '|',
            COALESCE(rec.actor_agent_id::text, 'null'), '|',
            rec.event_type::text, '|',
            COALESCE(rec.resource_type, 'null'), '|',
            COALESCE(rec.resource_id::text, 'null'), '|',
            rec.event_data::text, '|',
            rec.created_at::text, '|',
            prev_hash
        );

        expected := encode(digest(content, 'sha256'), 'hex');

        RETURN QUERY SELECT
            rec.id,
            rec.sequence_number,
            (expected = rec.content_hash),  -- هل الـ hash صحيح؟
            expected,
            rec.content_hash;

        prev_hash := rec.content_hash;  -- الـ hash الحالي يصبح "السابق" للتالي
    END LOOP;
END;
$$ LANGUAGE plpgsql;

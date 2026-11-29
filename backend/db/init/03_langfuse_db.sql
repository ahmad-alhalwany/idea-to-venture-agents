-- ============================================================
-- Langfuse Database
-- يُنشئ قاعدة بيانات منفصلة لـ Langfuse tracing
-- هذا يفصل بين بيانات الـ application وبيانات الـ observability
-- ============================================================

-- ننشئ langfuse_db فقط إذا لم تكن موجودة
-- (هذا السكريبت يُنفَّذ مرة واحدة عند أول تشغيل الـ container)
SELECT 'CREATE DATABASE langfuse_db'
  WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'langfuse_db')
\gexec

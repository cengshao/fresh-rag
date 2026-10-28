-- 初始化扩展（容器首次启动时执行）
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- 不再默认创建只读账号：
-- 之前用固定弱口令 fresh_reader 并对 public schema 全表授 SELECT，
-- 等于把 students（手机号、身份证密文）、materials、audit_logs 全部开放。
-- 需要 BI/报表账号时，请由 DBA 手动创建强口令账号，并只授予脱敏视图：
--   CREATE VIEW bi_students AS SELECT student_no, name, department_id FROM students;
--   GRANT SELECT ON bi_students TO <reader_role>;

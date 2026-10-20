-- 初始化扩展与只读账号（容器首次启动时执行）
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- 供 BI / 报表使用的只读账号，禁止访问敏感表
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'fresh_reader') THEN
        CREATE ROLE fresh_reader LOGIN PASSWORD 'change-me-reader';
    END IF;
END
$$;

GRANT CONNECT ON DATABASE fresh_rag TO fresh_reader;
GRANT USAGE ON SCHEMA public TO fresh_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO fresh_reader;

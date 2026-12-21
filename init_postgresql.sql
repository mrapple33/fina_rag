-- 在目标 PostgreSQL 数据库执行。重复执行不会重置已有 admin 的密码或权限。
-- 初始账号 admin，开发初始密码 admin123。部署前请替换下方 Argon2id 哈希。
BEGIN;

CREATE TABLE IF NOT EXISTS users (
    id            BIGSERIAL PRIMARY KEY,
    username      VARCHAR(64) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    permissions   TEXT[] NOT NULL DEFAULT ARRAY['login', 'retrieve'],
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT users_permissions_valid CHECK (
        permissions <@ ARRAY['login','retrieve','import','user:create']
        AND array_position(permissions, NULL) IS NULL
    )
);

INSERT INTO users (username, password_hash, permissions)
VALUES (
    'admin',
    '$argon2id$v=19$m=65536,t=3,p=4$xDDGaiIOrHHaLTWdJ/HQ1Q$jdWqQcqcGcuFaZQWJGfnQE6FYs/oGNjNF7iE7N7tB5M',
    ARRAY['login','retrieve','import','user:create']
)
ON CONFLICT (username) DO NOTHING;

-- 导入历史。每个任务只有少量节点，事件和任务摘要在同一行原子更新。
CREATE TABLE IF NOT EXISTS ingest_tasks (
    task_id       VARCHAR(64) PRIMARY KEY,
    user_id       BIGINT NOT NULL REFERENCES users(id),
    file_name     TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ,
    stored_count  INTEGER NOT NULL DEFAULT 0 CHECK (stored_count >= 0),
    error         TEXT,
    events        JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(events) = 'array')
);

CREATE INDEX IF NOT EXISTS ingest_tasks_user_created_idx
    ON ingest_tasks (user_id, created_at DESC, task_id DESC);
CREATE INDEX IF NOT EXISTS ingest_tasks_running_idx
    ON ingest_tasks (status) WHERE status = 'running';

COMMIT;

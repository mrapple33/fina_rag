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

COMMIT;

CREATE TABLE IF NOT EXISTS login_attempts (id BIGSERIAL PRIMARY KEY, attempt_key VARCHAR(64) NOT NULL, attempted_at BIGINT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_login_attempts_attempt_key ON login_attempts(attempt_key);
CREATE INDEX IF NOT EXISTS ix_login_attempts_attempted_at ON login_attempts(attempted_at);
ALTER TABLE login_attempts ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS widget_keys (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL, key_digest VARCHAR(64) NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), last_used_on DATE);
CREATE INDEX IF NOT EXISTS ix_widget_keys_user_id ON widget_keys(user_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_widget_keys_key_digest ON widget_keys(key_digest);
ALTER TABLE widget_keys ENABLE ROW LEVEL SECURITY;

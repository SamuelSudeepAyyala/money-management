ALTER TABLE bank_connections ADD COLUMN IF NOT EXISTS refresh_started_at TIMESTAMPTZ;
ALTER TABLE bank_connections ADD COLUMN IF NOT EXISTS refresh_available_at TIMESTAMPTZ;
ALTER TABLE bank_connections ADD COLUMN IF NOT EXISTS refresh_error VARCHAR(64);
ALTER TABLE bank_accounts ADD COLUMN IF NOT EXISTS available TEXT;
ALTER TABLE bank_accounts ADD COLUMN IF NOT EXISTS balance_at TIMESTAMPTZ;
CREATE TABLE IF NOT EXISTS bank_balance_calls (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, connection_id INTEGER REFERENCES bank_connections(id) ON DELETE SET NULL, called_at TIMESTAMPTZ NOT NULL, outcome VARCHAR(10) NOT NULL);
CREATE INDEX IF NOT EXISTS ix_bank_balance_calls_user_id ON bank_balance_calls(user_id);
CREATE INDEX IF NOT EXISTS ix_bank_balance_calls_connection_id ON bank_balance_calls(connection_id);
ALTER TABLE bank_balance_calls ENABLE ROW LEVEL SECURITY;

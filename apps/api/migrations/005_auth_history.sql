CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower ON users (lower(email));
CREATE INDEX IF NOT EXISTS idx_workspaces_owner_user_id ON workspaces(owner_user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);

ALTER TABLE messages
    ADD COLUMN IF NOT EXISTS run_id uuid REFERENCES run_logs(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_messages_run_id ON messages(run_id);

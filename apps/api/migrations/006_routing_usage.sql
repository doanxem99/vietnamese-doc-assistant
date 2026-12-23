ALTER TABLE run_logs ADD COLUMN IF NOT EXISTS model text;
ALTER TABLE run_logs ADD COLUMN IF NOT EXISTS routing_decision jsonb;

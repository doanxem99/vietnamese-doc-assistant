ALTER TABLE feedback
    ADD COLUMN IF NOT EXISTS run_id uuid REFERENCES run_logs(id) ON DELETE CASCADE;

ALTER TABLE feedback
    ALTER COLUMN message_id DROP NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_feedback_run_id_unique ON feedback(run_id);

ALTER TABLE feedback DROP CONSTRAINT IF EXISTS feedback_target_check;
ALTER TABLE feedback ADD CONSTRAINT feedback_target_check
    CHECK (
        (message_id IS NOT NULL AND run_id IS NULL)
        OR (message_id IS NULL AND run_id IS NOT NULL)
    );

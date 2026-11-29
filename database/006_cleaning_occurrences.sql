-- Record which schedule settings authorized this occurrence. Existing runs retain
-- their original links; their exact historical settings cannot be reconstructed.
ALTER TABLE cleaning_runs ADD COLUMN schedule_snapshot jsonb;
ALTER TABLE cleaning_schedules ADD COLUMN effective_at timestamptz;
UPDATE cleaning_schedules SET effective_at = created_at;
ALTER TABLE cleaning_schedules ALTER COLUMN effective_at SET DEFAULT CURRENT_TIMESTAMP;
ALTER TABLE cleaning_schedules ALTER COLUMN effective_at SET NOT NULL;

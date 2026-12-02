-- Historical desk_commands and their rows remain available to their owners.
-- New movements use the operation state only; no command-ledger writes.
ALTER TABLE group_operation_desks DROP CONSTRAINT IF EXISTS group_operation_desks_command_id_fkey;
ALTER TABLE cleaning_schedules ADD COLUMN kind text NOT NULL DEFAULT 'cleaning'
    CHECK (kind IN ('cleaning', 'standup'));
ALTER TABLE cleaning_schedules ALTER COLUMN return_height_mm DROP NOT NULL;
ALTER TABLE cleaning_schedules ADD CONSTRAINT schedule_shape CHECK (
    (kind = 'cleaning' AND end_time IS NOT NULL AND return_height_mm IS NOT NULL)
    OR (kind = 'standup' AND return_height_mm IS NULL)
);
ALTER TABLE cleaning_runs ADD COLUMN kind text NOT NULL DEFAULT 'cleaning'
    CHECK (kind IN ('cleaning', 'standup'));
ALTER TABLE cleaning_runs ADD COLUMN desk_ids text[] NOT NULL DEFAULT '{}';
ALTER TABLE cleaning_runs ADD COLUMN start_at timestamptz;
ALTER TABLE cleaning_runs ADD COLUMN end_at timestamptz;
ALTER TABLE cleaning_runs ADD COLUMN cleaning_height_mm integer;
ALTER TABLE cleaning_runs ADD COLUMN return_height_mm integer;
UPDATE cleaning_runs AS r SET
    start_at = (r.occurrence_date + s.start_time) AT TIME ZONE s.timezone,
    end_at = ((r.occurrence_date + (s.end_time < s.start_time)::integer) + s.end_time) AT TIME ZONE s.timezone,
    cleaning_height_mm = s.cleaning_height_mm, return_height_mm = s.return_height_mm
FROM cleaning_schedules AS s WHERE s.schedule_id = r.schedule_id;
UPDATE cleaning_runs AS r SET desk_ids = ARRAY(
    SELECT DISTINCT d.desk_id FROM group_operation_desks AS d
    WHERE d.operation_id IN (r.raise_operation_id, r.return_operation_id)
    UNION
    SELECT sd.desk_id FROM cleaning_schedule_desks AS sd
    WHERE sd.schedule_id = r.schedule_id AND r.raise_operation_id IS NULL
    ORDER BY 1
);
ALTER TABLE cleaning_runs DROP CONSTRAINT cleaning_runs_status_check;
ALTER TABLE cleaning_runs ADD CONSTRAINT cleaning_runs_status_check CHECK (
    status IN ('scheduled','raising','cleaning','returning','completed',
               'cancelled','blocked','skipped','needs_review','resolved')
);

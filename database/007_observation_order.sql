ALTER TABLE desk_readings ADD COLUMN observed_at timestamptz;
UPDATE desk_readings SET observed_at = recorded_at;
ALTER TABLE desk_readings ALTER COLUMN observed_at SET DEFAULT clock_timestamp();
ALTER TABLE desk_readings ALTER COLUMN observed_at SET NOT NULL;
CREATE INDEX idx_desk_observation_order ON desk_readings (desk_id, observed_at DESC, reading_id DESC);

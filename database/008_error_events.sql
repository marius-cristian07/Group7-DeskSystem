-- Each new reading references the simulator's ordered error list. Consecutive
-- readings and overlapping rolling windows share the underlying error events.
CREATE TABLE desk_error_events (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    desk_id text NOT NULL REFERENCES desk(desk_id),
    time_s integer NOT NULL CHECK (time_s >= 0),
    error_code integer NOT NULL CHECK (error_code >= 0),
    UNIQUE (desk_id, time_s, error_code)
);
ALTER TABLE desk_readings ADD COLUMN error_event_ids bigint[];
INSERT INTO desk_error_events (desk_id, time_s, error_code)
SELECT DISTINCT r.desk_id, e.time_s, e.error_code
FROM desk_errors e JOIN desk_readings r USING (reading_id);
-- Existing readings keep their exact original error indices and source rows.
CREATE VIEW desk_reading_errors AS
SELECT reading_id, error_index, time_s, error_code FROM desk_errors
UNION ALL
SELECT r.reading_id, (slot.ordinality-1)::integer AS error_index, e.time_s, e.error_code
FROM desk_readings r
CROSS JOIN LATERAL unnest(r.error_event_ids) WITH ORDINALITY AS slot(event_id, ordinality)
JOIN desk_error_events e ON e.event_id=slot.event_id;

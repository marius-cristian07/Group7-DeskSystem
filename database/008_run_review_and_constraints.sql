ALTER TABLE cleaning_runs ADD COLUMN overdue_review boolean NOT NULL DEFAULT false;

-- Old installations can contain unmapped pre-persistence operation IDs and free-text
-- statuses. Enforce these constraints on future writes without rewriting evidence.
ALTER TABLE cleaning_runs ADD CONSTRAINT cleaning_runs_raise_operation_fk
    FOREIGN KEY (raise_operation_id) REFERENCES group_operations(operation_id) NOT VALID;
ALTER TABLE cleaning_runs ADD CONSTRAINT cleaning_runs_return_operation_fk
    FOREIGN KEY (return_operation_id) REFERENCES group_operations(operation_id) NOT VALID;
ALTER TABLE desk_commands ADD CONSTRAINT desk_commands_known_status
    CHECK (status IN ('accepted','failed','unknown')) NOT VALID;
ALTER TABLE group_operation_desks ADD CONSTRAINT group_desk_known_result
    CHECK (result IN ('pending','moving','reached','not_reached','unverified','desk_error',
                      'rejected','unknown','not_sent','cancelled')) NOT VALID;
ALTER TABLE group_operation_desks ADD CONSTRAINT group_desk_known_command_status
    CHECK (command_status IN ('accepted','failed','unknown')) NOT VALID;

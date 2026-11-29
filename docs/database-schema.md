# Stored desk data

Install or upgrade using the versioned migration runner. [PostgreSQL setup](../database/SETUP.md)

- `desk` stores identities. Each `desk_readings` row belongs to one desk. `observed_at` orders incident updates, while `recorded_at` records storage time. `desk_errors` preserves the order of simulator errors for a specific reading.
- `desk_commands` stores the requested target and delivery status. Position confirmation comes from observations. Historical free-text values remain readable.
- `cleaning_schedules` and `cleaning_schedule_desks` define the daily local window and membership. `cleaning_runs` has one occurrence per schedule and date. New claims retain a schedule snapshot and two optional phase links. Legacy links may reference operations that predate persistence.
- `group_operations` stores the target, warning requirements, state and review status. `group_operation_desks` stores dispatch intent, a nullable command link, fault flags and the last observed result for each desk. An unsent desk can have no command row.
- `desk_incidents` links fault episodes to readings and optionally to the active group. Clearance, acknowledgement and review have distinct timestamps.
- `review_records` stores the subject, action, decision, explanation, reviewer and evidence used. A resolved run can also resolve linked operations and incidents.
- `desk_schema_versions` records applied migration checksums. New constraints preserve existing legacy data. [SQL migrations](../database)

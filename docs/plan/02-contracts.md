# Contracts

Change this file first, in its own PR, when a contract has to change.

## 1. WiFi2BLE simulator (observed behaviour, do not change)

Base: `{SIMULATOR_URL}/api/v2/{SIMULATOR_API_KEY}/desks`

| Request | Answer |
| --- | --- |
| `GET /desks` | `200 ["cd:fb:1a:53:fb:e6", ...]`. Powered-off desks are **absent** |
| `GET /desks/{id}` | `200` desk object; `404 {"error":"Desk not found"}` if unknown or powered off |
| `PUT /desks/{id}/state` body `{"position_mm": 1000}` | `200 {"position_mm": <accepted target>}`. Not the current height |
| `POST`, `DELETE`, `PATCH` | `405` |
| bad key | `401` |

```json
{"config": {"name": "DESK 4486", "manufacturer": "Desk-O-Matic Co."},
 "state": {"position_mm": 680, "speed_mms": 0, "status": "Normal", "isPositionLost": false,
           "isOverloadProtectionUp": false, "isOverloadProtectionDown": false,
           "isAntiCollision": false},
 "usage": {"activationsCounter": 25, "sitStandCounter": 1},
 "lastErrors": [{"time_s": 120, "errorCode": 93}]}
```

Facts that code must respect:

- Range 680 to 1320 mm. Speed 32 mm/s. Full travel is 20 s.
- Out-of-range targets are clamped silently; decimals are accepted. Send only integers in range.
- No stop route. Best-effort stop: read the position, then PUT that position, then confirm
  `speed_mms == 0` on a later read.
- Collision: `status "Collision"`, `isAntiCollision true`, desk backs off 10 mm and keeps the
  flag until a later command actually moves it. The first tick of that movement clears the
  flag without a new collision roll; later ticks roll again.
- `isPositionLost` and overload flags are never set by this simulator.
- `lastErrors` is newest first, at most 10; `time_s` is a per-desk counter. New desks already
  contain one entry.
- `activationsCounter` rises on every target that differs from the current position.
- The server handles one request at a time and uses HTTP/1.0.

## 2. Database

PostgreSQL, SQLAlchemy 2 models in `Data/tables.py`, Alembic migrations only. All times are
`timestamptz`. IDs are identity integers unless stated. Enumerations are `text` with `CHECK`.

| Table (stage) | Columns | Constraints |
| --- | --- | --- |
| `desks` (02) | `desk_id text pk`, `name`, `manufacturer`, `zone text default 'A'`, `pos_x int null`, `pos_y int null`, `min_height_mm default 680`, `max_height_mm default 1320`, `height_mm null`, `speed_mms null`, `status text null`, `is_position_lost bool`, `is_overload_up bool`, `is_overload_down bool`, `is_anti_collision bool` (all default false), `activations_counter null`, `sit_stand_counter null`, `connectivity` (`online`,`offline`,`unknown`), `posture` (`sitting`,`standing`,`moving`,`unknown`), `last_seen_at null`, `last_errors jsonb default '[]'` | unique (`pos_x`,`pos_y`) |
| `desk_readings` (02) | `reading_id bigint pk`, `desk_id fk`, `recorded_at`, `height_mm`, `speed_mms`, `posture`, `status`, `activations_counter` | index (`desk_id`, `recorded_at desc`) |
| `desk_errors` (02) | `error_id pk`, `desk_id fk`, `kind` (`error_code`,`anti_collision`,`position_lost`,`overload_up`,`overload_down`,`status_fault`,`offline`), `error_code null`, `source_time_s null`, `first_seen_at`, `cleared_at null`, `acknowledged_at null`, `acknowledged_by null` (fk added in 03) | unique (`desk_id`,`kind`) where `cleared_at is null` and `kind <> 'error_code'` |
| `users` (03) | `user_id pk`, `name`, `email`, `password_hash`, `role` (`user`,`manager`), `sit_height_mm default 720`, `stand_height_mm default 1100`, `sit_limit_min default 45` | unique `lower(email)`; heights in range, stand - sit >= 100; limit 1..240 |
| `sessions` (03) | `token_hash text pk`, `user_id fk cascade`, `created_at`, `expires_at` | |
| `desk_claims` (05) | `claim_id pk`, `user_id fk`, `desk_id fk`, `claimed_at`, `released_at null`, `release_reason null` | unique `desk_id` where `released_at is null`; unique `user_id` where `released_at is null` |
| `movement_batches` (05) | `batch_id pk`, `kind` (`manual`,`group`,`recovery`,`cleaning_raise`,`cleaning_return`,`standup_raise`,`standup_return`), `zone`, `requested_by fk null`, `requires_warning bool`, `state`, `state_reason null`, `pico_id text null`, `created_at`, `delivery_deadline_at null`, `delivered_at null`, `countdown_ends_at null`, `clear_deadline_at null`, `dispatched_at null`, `finished_at null` | |
| `desk_commands` (05) | `command_id pk`, `batch_id fk`, `desk_id fk`, `target_height_mm`, `accepted_height_mm null`, `state`, `state_reason null`, `sent_at null`, `finished_at null` | unique `desk_id` where `state in ('pending','executing')` |
| `pico_devices` (06) | `pico_id text pk`, `zone`, `boot_id null`, `last_seen_at null`, `reminder_desk_id fk null` (09) | |
| `schedules` (08) | `schedule_id pk`, `created_by fk`, `type` (`cleaning`,`standup`), `name`, `target_height_mm`, `return_height_mm`, `start_time time`, `end_time time`, `days int[]` (ISO 1..7), `zone null` (all), `active bool`, `created_at` | `start_time <> end_time` |
| `schedule_runs` (08) | `run_id pk`, `schedule_id fk`, `local_date date`, `phase` (`start`,`end`), `due_at`, `state` (`started`,`missed`,`skipped`), `state_reason null`, `created_at` | unique (`schedule_id`,`local_date`,`phase`) |
| `schedule_run_batches` (08) | `run_id fk`, `batch_id fk` | pk both |
| `posture_intervals` (09) | `interval_id bigint pk`, `desk_id fk`, `claim_id fk null`, `posture`, `started_at`, `last_seen_at` | index (`desk_id`,`interval_id desc`) |
| `reminders` (09) | `reminder_id pk`, `user_id fk`, `desk_id fk`, `claim_id fk`, `created_at`, `delivered_at null`, `response` (`ack`,`snooze`,`expired`,`cancelled`) null, `responded_at null` | unique `claim_id` where `response is null` |
| `maintenance_flags` (10) | `flag_id pk`, `desk_id fk`, `rule` (`errors`,`activations`), `reason`, `created_at`, `status` (`open`,`done`), `closed_by null`, `closed_at null` | unique (`desk_id`,`rule`) where `status = 'open'` |

Deleting schedules: set `active = false`; rows with runs are never removed.

## 3. SmartOffice REST API

Prefix `/api`. JSON, `snake_case`, heights in mm, times as ISO 8601 UTC.
Errors: `{"error": {"code": "desk_busy", "message": "Desk is already moving."}}`.
Login sets cookie `desk_session` (`HttpOnly`, `SameSite=Lax`, path `/`). The browser always
uses the same origin through the Vite proxy, so there is no CORS configuration.
Roles: **A** any signed-in user, **M** manager, **-** public.

| Method and path | Role | Request | Success | Error codes | Stage |
| --- | --- | --- | --- | --- | --- |
| `GET /health` | - | | `{"status":"ok","database":"ok","simulator":"ok"\|"unreachable"}` | database down: `503 {"status":"unavailable","database":"unreachable","simulator":...}` | 01 |
| `POST /auth/login` | - | `{email,password}` | `200 User` + cookie | `invalid_credentials` 401 | 03 |
| `POST /auth/logout` | A | | `204` | | 03 |
| `GET /me` | A | | `User` | | 03 |
| `PATCH /me/preferences` | A | `{sit_height_mm?,stand_height_mm?,sit_limit_min?}` | `User` | `invalid_preferences` 422 | 03 |
| `GET /users` / `POST /users` | M | `{name,email,password,role}` | `[User]` / `201 User` | `email_taken` 409 | 03 |
| `GET /desks`, `GET /desks/{id}` | A | | `[Desk]` / `Desk` | `desk_not_found` 404 | 03 |
| `PATCH /desks/{id}` | M | `{zone?,pos_x?,pos_y?}` | `Desk` | `position_taken` 409 | 03 |
| `GET /desks/{id}/history?hours=24&limit=500` | A: own claim, M: all | | `[Reading]` newest first, hours 1..168, limit 1..2000 | `forbidden` 403 | 03 |
| `GET /errors?open=true` | A: own desk, M: all | | `[DeskError]` | | 03 |
| `POST /errors/{id}/acknowledge` | M | | `DeskError` | | 03 |
| `POST /desks/{id}/claim` | A | | `201 Desk` | `desk_already_claimed`, `user_already_has_claim` 409 | 05 |
| `DELETE /desks/{id}/claim` | claimant or M | | `204` | `forbidden` 403 (another user's claim, not a manager), `not_claimed` 409 | 05 |
| `POST /desks/{id}/move` | claimant | `{target_height_mm}` | `202 Batch` (manual) | `not_your_desk` 403, `desk_busy`, `desk_unavailable`, `desk_faulty` 409, `height_out_of_range` 422 | 05 |
| `GET /movements?active=true`, `GET /movements/{id}` | A: batches touching own desk or requested by self, M: all | | `[Batch]` / `Batch` | `batch_not_found` 404 (also for a batch the viewer may not see) | 05 |
| `POST /movements` | M | `{target_height_mm, zone}` or `{target_height_mm, desk_ids}` | `202 {"batches":[Batch]}`, one per zone | `no_eligible_desks` 409 | 06 |
| `POST /movements/{id}/cancel` | requester or M | | `200 Batch` | `too_late` 409 | 06 |
| `POST /commands/{id}/cancel` | claimant of that desk or M | | `200 Batch` | `too_late` 409 | 06 |
| `POST /desks/{id}/recover` | M | `{target_height_mm, area_confirmed_clear: true}` | `202 Batch` | `no_collision`, `confirmation_required` 409 | 06 |
| `GET /pico` | M | | `[PicoDevice]` | | 06 |
| `PATCH /pico/{id}` | M | `{zone?}` (06), `{reminder_desk_id?}` (09) | `PicoDevice` | | 06 |
| `POST /pico/{id}/sync` | device token | section 4 | section 4 | `bad_device_token` 401 | 06 |
| `GET /schedules` / `POST /schedules` | M | `ScheduleInput` | `[Schedule]` / `201` | `invalid_schedule` 422 | 08 |
| `PUT /schedules/{id}` / `DELETE` | M | `ScheduleInput` | `200` / `204` | | 08 |
| `GET /schedules/{id}/runs` | M | | `[ScheduleRun]` | | 08 |
| `GET /schedules/next` | A | | `{"schedule_name","due_at"}` or `null` | | 08 |
| `GET /reminders/current` | A | | `Reminder` or `null` | | 09 |
| `POST /reminders/{id}/response` | owner | `{response:"ack"\|"snooze"}` | `204` | `reminder_closed` 409 | 09 |
| `GET /analytics/usage?days=7` | M | | `[DeskUsage]` | | 10 |
| `GET /maintenance`, `POST /maintenance/{id}/close` | M | | `[Flag]` / `Flag` | | 10 |

### Objects

```json
User   {"user_id":1,"name":"Ada","email":"ada@example.com","role":"user",
        "sit_height_mm":720,"stand_height_mm":1100,"sit_limit_min":45}

Desk   {"desk_id":"cd:fb:1a:53:fb:e6","name":"DESK 4486","zone":"A","pos_x":0,"pos_y":0,
        "height_mm":720,"speed_mms":0,"posture":"sitting","connectivity":"online",
        "stale":false,"faults":[],"min_height_mm":680,"max_height_mm":1320,
        "last_seen_at":"2026-12-04T10:00:00Z",
        "claim":{"claimed":true,"is_me":false,"user_name":null},
        "active_batch_id":null}

Reading   {"recorded_at":"...","height_mm":720,"speed_mms":0,"posture":"sitting","status":"Normal"}
DeskError {"error_id":3,"desk_id":"...","kind":"anti_collision","error_code":null,
           "first_seen_at":"...","cleared_at":null,"acknowledged_at":null}
Batch  {"batch_id":12,"kind":"group","zone":"A","state":"countdown","state_reason":null,
        "requires_warning":true,"seconds_remaining":9,"created_at":"...",
        "commands":[{"command_id":40,"desk_id":"...","target_height_mm":1100,
                     "state":"pending","state_reason":null}]}
```

`claim.user_name` is filled only for managers and for the claimant. `claim` is
`{"claimed":false,"is_me":false,"user_name":null}` when free. `stale` is true when
`last_seen_at` is older than `STALE_AFTER_SECONDS`. `seconds_remaining` is null outside
`countdown`. A user without manager role sees only their own desk's command inside a batch.

## 4. Pico protocol

One request does heartbeat, delivery and response.
`POST /api/pico/{pico_id}/sync`, header `X-Device-Token: <PICO_DEVICE_TOKEN>`.

```json
{"boot_id":"9f2c11aa","showing":null,"report":"idle"}
```

```json
{"instruction":{"type":"warning","event_id":"warn-12","seconds_remaining":15},"next_poll_ms":500}
```

| `report` | `showing` | Meaning |
| --- | --- | --- |
| `idle` | null | Nothing displayed |
| `showing` | event id | The signal is on right now |
| `cancel` | `warn-N` | Button pressed during a movement warning |
| `clear` | `warn-N` | Countdown finished, no button press was latched |
| `ack` | `rem-N` | Short press on a reminder |
| `snooze` | `rem-N` | Press held 1 s or longer on a reminder |

| `instruction.type` | Board behaviour | `next_poll_ms` |
| --- | --- | --- |
| `none` | Outputs off | 1000 |
| `warning` (`warn-N`) | Fast: red LED and buzzer pulse together, 250 ms on/off | 500 |
| `confirm` (`warn-N`) | Outputs stay as warning; answer `clear` or `cancel` immediately | 200 |
| `reminder` (`rem-N`) | Slow: red LED flashes 750 ms on/off; buzzer gives one 120 ms chirp at start, then stays silent | 1000 |

`seconds_remaining` is an integer for `warning`, otherwise null. `event_id` is null for `none`.

Rules:

- Every request refreshes `last_seen_at`. Unknown device IDs are registered in `PICO_DEFAULT_ZONE`.
- A report for an event that is not current is ignored; the answer carries the current instruction.
- A button press during a warning is latched and repeated as `cancel` until the instruction
  for that event disappears.
- A warning replaces a reminder immediately.
- The board has one LED (red) for both signals. A short press or hold never carries over
  from one event to the next, except that a button held when a warning starts cancels it.
- A changed `boot_id` during a warning blocks that batch (`device_restarted`).
- If the board gets no answer for 5 s during a warning it stops outputs, shows the
  connection error pattern and never sends `clear` for that event.

## 5. Movement state machine

Batch states and transitions (only `Domain/` changes them):

```text
manual (no warning):  created as dispatching
automatic:            queued -> pending_delivery -> countdown -> awaiting_clear -> dispatching
both:                 dispatching -> executing -> completed | partial | failed | unverified
before dispatching:   any state -> cancelled | blocked
```

| From | Event | To |
| --- | --- | --- |
| `queued` | exactly one online Pico for the zone and it has no other warning | `pending_delivery` (`delivery_deadline_at`) |
| `queued` | older than `QUEUE_TIMEOUT_SECONDS` | `blocked` (`no_warning_device` or `ambiguous_warning_device`) |
| `pending_delivery` | Pico reports `showing` for it | `countdown` (`delivered_at`, `countdown_ends_at`) |
| `pending_delivery` | deadline passed | `blocked` (`warning_not_delivered`) |
| `countdown` | device silent longer than `PICO_OFFLINE_AFTER_SECONDS` | `blocked` (`device_lost`) |
| `countdown` | `countdown_ends_at` reached | `awaiting_clear` (`clear_deadline_at`) |
| `awaiting_clear` | Pico reports `clear` | `dispatching` |
| `awaiting_clear` | deadline passed | `blocked` (`no_clearance`) |
| any pre-dispatch | Pico `cancel`, or API cancel | `cancelled` |
| `dispatching` | engine finished prechecks and sends | `executing`, or `blocked` if no command was sent |
| `executing` | all commands final | see below |

Command states: `pending -> executing -> completed | failed | unverified`, or
`pending -> cancelled | blocked`.

Batch result from its commands: all `completed` -> `completed`; all `cancelled` ->
`cancelled`; none sent -> `blocked`; at least one `completed` and any other -> `partial`;
none completed and any `unverified` -> `unverified`; otherwise `failed`.
Cancelling the last pending command cancels the batch.

Precheck for each command, immediately before sending, using a fresh simulator read:
desk reachable; reading no older than `STALE_AFTER_SECONDS`; no fault (a `recovery` batch
ignores only `anti_collision`); target integer within the desk limits; for a `manual` batch,
the requester still holds the claim (`not_claimed`). Failure -> `blocked`.

Result of a sent command:

- `completed`: a reading newer than `sent_at` shows `speed 0`, within 5 mm of the accepted
  target, no fault.
- `failed`: a fault appears (`desk_fault`, engine calls `stop_desk` once; `recovery`
  ignores `anti_collision` for the first 3 s); or more than 5 s after sending the desk is at
  speed 0 away from the target (`stopped_short`); or the gateway rejected it (`rejected`);
  or the connection failed and the request never reached the simulator (`not_sent`), which
  is never resent.
  An accepted height different from the requested one (silent clamping) is also `rejected`:
  the engine commits the failure, then calls `stop_desk` once. The command stays `failed`
  even if the stop fails; neither the command nor the stop is ever retried or resent.
- `unverified`: `COMMAND_TIMEOUT_SECONDS` passed, or the send outcome is unknown and the
  readings never confirm it. Never resent.

Backend start-up: pre-dispatch batches -> `cancelled` (`backend_restart`); commands in
`executing` -> `unverified`; pending commands of `dispatching` batches -> `blocked`.

## 6. Desk rules

- Faults: `anti_collision`, `position_lost`, `overload_up`, `overload_down` from the flags;
  `status_fault` when `status != "Normal"` and no flag is set.
- Posture: `unknown` if not online; `moving` if `speed_mms != 0`; otherwise compare height
  with the midpoint of the claimant's sit and stand heights (1000 mm if unclaimed):
  above is `standing`, below is `sitting`; within 10 mm keep the previous value; if the
  previous value is not `sitting` or `standing` (moving, unknown or first sight), compare
  plainly: at or above the midpoint is `standing`, below is `sitting`.
- Connectivity: absent from the list or 404 -> `offline`; simulator unreachable or invalid
  answer -> `unknown`; successful read -> `online`.

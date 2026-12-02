# Stage 08: Cleaning schedules

**Goal:** at a set time desks rise for cleaning and later return, each leg with its own
warning and cancellation.
**Requires:** stage 07 gate (if the hardware is blocked, stage 06 gate plus a team decision).

## Context

F16 and F18. A schedule never moves desks itself: it creates `cleaning_raise` and
`cleaning_return` batches that go through the stage 06 warning flow unchanged.

## Files

```text
Domain/models.py ports.py schedule_rules.py schedule_service.py movement_service.py
Data/tables.py unit_of_work.py repositories/schedule_repository.py
Data/migrations/versions/0008_schedules.py
UI/routes/schedules.py  UI/schemas/schedules.py
main.py config.py workers.py
Tests/fakes.py test_schedule_rules.py test_schedule_service.py test_schedule_repository.py test_schedule_api.py
frontend/src/api/schedules.js
frontend/src/pages/SchedulesPage.jsx  App.jsx
frontend/src/components/ScheduleForm.jsx ScheduleList.jsx ScheduleRuns.jsx NextCleaning.jsx
frontend/src/pages/DashboardPage.jsx
.env.example README.md
```

## Build

`ScheduleInput`: `{name, type:"cleaning", target_height_mm:1150, return_height_mm:720,
start_time:"22:00", end_time:"23:00", days:[1,2,3,4,5], zone:null, active:true}`.
`type:"standup"` is rejected until stage 10. Times are office local time.

- `schedule_rules.py` (pure): validation; `due_instants(schedule, local_date, tz)` giving
  start and end in UTC. `end_time <= start_time` means the next day. `days` refers to the
  start date. A non-existent local time (spring change) gives no occurrence; an ambiguous one
  uses the first.
- `ScheduleService.tick()` looks at yesterday and today:
  - **Start:** due, no run yet, schedule created before the due time. If at most
    `SCHEDULE_GRACE_SECONDS` late: in one transaction insert the run `started` and its batches
    (one per zone, ineligible desks recorded as blocked). If later: run `missed`, no batch.
  - **End:** needs a `started` start run for the same date, otherwise run `skipped`. First
    cancel raise batches that have not been dispatched; wait while any is executing. Eligible
    desks: raise command `completed`, current height within 20 mm of the target, no fault, no
    active command. Target: the current claimant's sitting height, else `return_height_mm`.
    Nothing eligible: `skipped` with reason. Same grace rule.
  - The unique key makes repeated ticks and restarts harmless.
- Deleting or deactivating a schedule cancels its batches that have not been dispatched.
- `GET /schedules/next`: earliest future due time of active schedules.
- Frontend `/schedules` (manager): list, create, edit, deactivate, recent runs with state and
  reason. Dashboard shows the next cleaning to everyone.

## Tests

On time; repeated ticks create one run; restart between ticks; 6 minutes late -> `missed`,
no `set_target`; overnight window; both 2026-2027 DST changes for `Europe/Copenhagen`;
raise cancelled -> nothing to return; desk moved by someone during cleaning is not returned;
partial raise returns only raised desks; deactivation during countdown.

## Reference (read only)

`git show refactor-trying:DeskSystemPROJECT/Domain/cleaning_schedule_timing.py`.

## Gate

- [ ] All tests pass, 0 skipped.
- [ ] With the mock (or board): schedule start 2 minutes ahead, end 5 minutes ahead. Warning,
      rise to 1150, second warning, return to 720; dashboard closed during the first leg.
- [ ] Press cancel on the first leg: no movement and the end phase is skipped.
- [ ] Restart the backend just after the start run: no second raise.
- [ ] Stop the backend across the start time for 7 minutes: run is `missed`, no desk moves.

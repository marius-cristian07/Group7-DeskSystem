# Stage 09: Sitting reminders (completes the MVP)

**Goal:** after a configurable continuous sitting time (default 45 minutes) the Pico flashes
its red LED slowly (there is no yellow LED, D13); the person acknowledges or snoozes.
**Requires:** stage 08 gate.

## Context

F27. Desk height is only a proxy for sitting. Do not claim presence detection anywhere in
code or interface text. A reminder never moves a desk.

## Files

```text
Domain/models.py ports.py ergonomics_service.py pico_service.py claim_service.py
Data/tables.py unit_of_work.py repositories/ergonomics_repository.py repositories/pico_repository.py
Data/migrations/versions/0009_reminders.py
UI/routes/reminders.py pico.py  UI/schemas/reminders.py pico.py
main.py config.py workers.py
Tests/fakes.py test_ergonomics.py test_reminder_pico.py test_ergonomics_repository.py test_reminder_api.py
tools/mock_pico.py
frontend/src/api/reminders.js pico.js
frontend/src/components/ReminderBanner.jsx PicoStatus.jsx
frontend/src/App.jsx  pages/MyDeskPage.jsx
.env.example README.md
```

## Build

`ErgonomicsService.tick()`:

1. **Intervals** for every desk. Effective posture is the stored posture, but `unknown` when
   the desk is not online, stale, or has an active command. Extend the latest interval if
   posture and claim are the same and the gap is at most `STALE_AFTER_SECONDS`; else start one.
2. **Continuous sitting** for a claim: walk back from now, add `sitting` time. Stop at a
   `standing` interval of at least `STAND_RESET_SECONDS`, an `unknown` interval or gap of at
   least 120 s, the claim start, or the last `ack`. `moving` and shorter pauses neither add
   nor reset.
3. **Create** a reminder when the desk is sitting now, the sum reaches the limit
   (`SIT_LIMIT_OVERRIDE_SECONDS` if set, else the user's `sit_limit_min`), none is open, and
   no snooze or expiry is younger than `SNOOZE_SECONDS`.
4. **Close**: unanswered for `REMINDER_EXPIRE_SECONDS` -> `expired`; standing long enough or
   claim released -> `cancelled`.

Pico: when no warning is current, the instruction is the oldest open reminder for a desk in
the device zone, limited to `reminder_desk_id` when set. `showing` sets `delivered_at`.
`ack` and `snooze` close it if the event is current. A warning always wins; the reminder
returns afterwards if still open.

Dashboard: `ReminderBanner` for the claimant with Acknowledge and Snooze.
Manager: choose the device's reminder desk in `PicoStatus`.
Mock: add `--behaviour ack|snooze` for reminders (movement warnings are still cleared).

## Tests

Limit reached exactly; short stand does not reset, 60 s stand does; moving; 119 s versus 120 s
offline gap; release; ack restarts the full limit; snooze 10 minutes; expiry; one open
reminder only; warning preempts; stale event id; no `set_target` in any reminder test.

## Reference (read only)

`git show refactor-trying:DeskSystemPROJECT/workplace.py` (posture hysteresis).

## Gate (this is the MVP gate)

- [ ] All tests pass, 0 skipped.
- [ ] With `SIT_LIMIT_OVERRIDE_SECONDS=60`: claim, stay sitting: slow red flash and one chirp on the board
      after about a minute and banner in the browser.
- [ ] Short press: gone, returns a minute later. Hold 1 s: returns after the snooze (set
      `SNOOZE_SECONDS=90` for the test).
- [ ] Stand for over a minute: no reminder; sitting again restarts from zero.
- [ ] Start a group move during a reminder: the fast warning with pulsing buzzer takes over.
- [ ] A teammate who is not told which signal is running can tell reminder from warning.
- [ ] Unset both overrides; the default limit is 45 minutes.
- [ ] Walk through every item of "Required features" in the proposal using the table in
      `stage-11-delivery.md`; rows for stages 01 to 09 all pass.
- [ ] Product Owner accepts the MVP.

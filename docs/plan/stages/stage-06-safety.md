# Stage 06: Warnings, cancellation, group moves, recovery, mock Pico

**Goal:** a manager moves many desks with one action, and no automatic movement happens
without a delivered warning, a countdown and a clearance.
Requirements: safety warning with cancellation, group control, error handling.
**Requires:** stage 05 gate. **This is the most important stage. Review it with two people.**

## Context

Read `02-contracts.md` sections 4 and 5 completely, and F03-F05, F10-F13. The mock Pico
speaks exactly the protocol the firmware will speak in stage 07.

## Files

```text
Domain/models.py ports.py movement_service.py movement_engine.py pico_service.py
Data/tables.py unit_of_work.py repositories/pico_repository.py repositories/movement_repository.py
Data/migrations/versions/0006_pico.py
UI/deps.py  UI/routes/movements.py pico.py  UI/schemas/movements.py pico.py
main.py config.py
Tests/fakes.py test_warning_flow.py test_pico_service.py test_group_movement.py test_recovery.py test_pico_api.py test_mock_pico.py
tools/mock_pico.py
compose.yaml .env.example README.md
frontend/src/api/movements.js pico.js
frontend/src/components/WarningBanner.jsx GroupControl.jsx MovementList.jsx RecoveryDialog.jsx PicoStatus.jsx
frontend/src/pages/DashboardPage.jsx MyDeskPage.jsx  App.jsx
frontend/src/components/WarningBanner.test.jsx
```

## Build

- `movement_service`:
  - `create_group(manager, target, zone | desk_ids)`: eligible desks are online, fresh,
    without faults and without an active command; ineligible desks are listed in the answer's
    batches as `blocked` commands with the reason. One batch per zone, state `queued`. If no
    desk is eligible: `no_eligible_desks` and nothing is stored.
  - `create_recovery(manager, desk_id, target, area_confirmed_clear)`: desk must have
    `anti_collision` and no other fault; target differs from the current height; batch kind
    `recovery`, state `queued`.
  - `cancel_batch`, `cancel_command`: lock the batch, allow only pre-dispatch states,
    otherwise `too_late`.
- `pico_service.sync(pico_id, boot_id, showing, report) -> instruction`: implement section 4.
  Only locks and changes batches; never moves desks. Current instruction: the single
  non-queued pre-dispatch batch assigned to this device, as `warning` or `confirm`; else
  `none` (reminders come in stage 09). `clear` is accepted only in `awaiting_clear` with
  matching `showing`; it sets `dispatching`.
- `movement_engine.tick`: add every transition of section 5 before the dispatching logic.
  One device handles one warning at a time; queue in creation order.
- `UI/routes/pico.py`: compare the token with `hmac.compare_digest`. The sync route needs no
  session cookie. `GET /pico` returns `{pico_id, zone, online, last_seen_at, current_event}`.
- `tools/mock_pico.py` (standard library only):
  `python tools/mock_pico.py --url http://localhost:8000 --id mock-1 --token T --behaviour clear|cancel|silent`
  - `clear`: reports `showing`, then `clear` on `confirm`.
  - `cancel`: reports `showing`, then `cancel` after 3 s.
  - `silent`: syncs as `idle` only and never reports `showing`.
  - Follows `next_poll_ms`, prints every instruction change, sends a random `boot_id`.
- `compose.yaml`: service `mock-pico` with `profiles: [mock]`, the same `build` as the
  backend, `volumes: ./tools:/app/tools:ro`, command running the tool against
  `http://backend:8000` with `PICO_DEVICE_TOKEN` and `MOCK_PICO_BEHAVIOUR` (default `clear`).
  The backend does not depend on it. Also add the same read-only `tools` volume to the
  `backend` service so that `test_mock_pico.py` can load the file by path.
  Never run the mock while a physical board covers the same zone.
- Frontend: `WarningBanner` on every page for signed-in people, polling
  `/movements?active=true` every second: state, countdown, affected desk, Cancel button
  (own desk for users, whole batch for requester or manager), final reason. `GroupControl`
  (manager): zone or selected desks, height. `RecoveryDialog` with an unticked
  "I have checked that the area is clear" box. `PicoStatus` shows device online or missing.

## Tests

`test_warning_flow.py`, fake clock and gateway, each asserting the recorded `set_target` calls:

1. Happy path: nothing sent before `clear`; sent exactly once after.
2. No device online -> `blocked` after the queue timeout, nothing sent.
3. Two devices in one zone -> `ambiguous_warning_device`.
4. Never reports `showing` -> `warning_not_delivered`.
5. `cancel` during countdown, and during `awaiting_clear`.
6. Dashboard cancel during countdown; cancel after dispatching -> `too_late`.
7. No `clear` -> `no_clearance`. Early `clear` during countdown is ignored.
8. Stale or wrong `event_id` reports ignored.
9. Device silent during countdown -> `device_lost`. New `boot_id` -> `device_restarted`.
10. Backend restart in each pre-dispatch state -> `cancelled`, nothing sent.
11. Desk becomes faulty during countdown -> that command `blocked`, others move.
12. One command cancelled by its claimant; the rest move.
13. Two batches in a zone run one after the other.

`test_warning_flow.py` also includes one database test where cancel and clear run in two
threads against PostgreSQL: exactly one wins. `test_recovery.py`: only for collision, needs
confirmation, goes through the warning. `test_pico_api.py`: missing or wrong token -> 401.
`test_mock_pico.py`: the decision function of the mock for each behaviour.

## Out of scope

Schedules, reminders, firmware.

## Gate

- [ ] All tests pass, 0 skipped; all 13 scenarios exist as named tests.
- [ ] No mock running: group move -> `blocked` after about 2 minutes, simulator desks unchanged.
- [ ] `docker compose --profile mock up -d mock-pico`: group move shows a 15 s countdown,
      desks stay still during it, then move and finish `completed`.
- [ ] Dashboard cancel during countdown: no desk moves.
- [ ] `MOCK_PICO_BEHAVIOUR=cancel`: cancelled, no movement. `silent`: blocked, no movement.
- [ ] Stop the mock during a countdown: blocked.
- [ ] Collision: `SIM_COLLISION_CHANCE=100 docker compose up -d simulator`, group-move one
      desk from 680: command `failed`, further moves refused. Use Recovery with a target of
      **680** (22 mm away): flag clears, desk `Normal`. At 100% any longer recovery collides
      again on its second second of travel, which is expected. Then recreate with 0.
- [ ] Wrong device token -> 401.
- [ ] Second reviewer walks through `movement_engine.py` against section 5, line by line.

# Sprint 6-6 — Integration, failure-scenario tests and acceptance evidence

## Purpose

Verify the complete fault/recovery workflow using repeatable tests. The automated tests use deterministic fakes and do not send movement commands to real desks. Database integration is run only against a disposable PostgreSQL database whose name ends in `_test`. Physical Pico checks are manual and must be recorded separately.

## Automated checks

Run from the repository root in the project virtual environment.

### 1. Frontend unit tests

```bash
npm --prefix frontend test
```

This runs the Node built-in test runner for API-client and desk-status tests. The current suite verifies fault status priority, anti-collision and overload flags, stale historical errors, and API error handling.

### 2. Backend unit and integration tests

```bash
python -m pytest DeskSystemPROJECT/Tests -v
```

The default suite covers the service logic, simulator behavior, and USB message handling. Supplying `TEST_DATABASE_URL` also enables the PostgreSQL tests.

### 3. PostgreSQL persistence tests

Create a separate local database, for example `group7_desksystem_test`, apply no production data to it, and set:

```bash
# Linux/macOS
export TEST_DATABASE_URL="postgresql://USER:PASSWORD@127.0.0.1:5432/group7_desksystem_test"

# Windows PowerShell
$env:TEST_DATABASE_URL = "postgresql://USER:PASSWORD@127.0.0.1:5432/group7_desksystem_test"
```

Then run:

```bash
python -m pytest DeskSystemPROJECT/Tests/test_s6_2_persistence.py DeskSystemPROJECT/Tests/test_scheduled_office_integration.py -v
```

The fixture requires a disposable database name ending in `_test`. It applies migrations and clears test data between cases. The scheduler integration tests use signed-in Admin and User sessions, the simulator's HTTP interface, and a simulated USB board. They verify the actual target requests, final heights, and persisted run outcomes.

### 4. Optional simulator HTTP integration

The simulator integration tests are opt-in. Start only with the isolated test simulator setup described in `README.md` and the simulator documentation:

```bash
# Set this only when the isolated simulator is ready
export DESK_RUN_MOVEMENT_TESTS=1
python -m pytest DeskSystemPROJECT/Tests/test_movement_integration.py -v
```

The tests create in-memory simulator desks and use a temporary HTTP server; they must not load or overwrite a user's simulator state. Unset the variable afterward.

## Sprint 6 acceptance scenarios

| Scenario | Automated evidence | Result |
|---|---|---|
| Collision at target height is not reported as clean success | `test_desk_workflow.py`, `test_group_operations.py`, `test_s6_6_acceptance.py` | Record test run |
| Unresolved/uncertain cleaning run blocks unsafe automatic follow-up | `test_s5_2.py` and scheduler/review tests | Record test run + DB integration |
| Operation results survive service restart | `test_s6_2_persistence.py` memory-store restart test; PostgreSQL persistence test | Record test run + DB integration |
| Resolution requires fresh healthy desk checks and does not issue movement | `test_s6_6_acceptance.py` and review API tests | Record test run |
| Historical desk history is available without live simulator | `test_history_api.py` | Record test run |
| Frontend displays fault states consistently | `frontend/src/utils/deskStatus.test.js` | Record `npm test` |
| Scheduled cleaning raises and returns with a User logged in, including restart after a confirmed raise | `test_scheduled_office_integration.py` | Record PostgreSQL integration run |
| Pico cancellation on either cleaning leg prevents dispatch and replay | `test_scheduled_office_integration.py` | Record PostgreSQL integration run |
| Scheduled stand-up raises once within the window | `test_scheduled_office_integration.py` | Record PostgreSQL integration run |
| Pico warning/cancel works on the actual board | Manual hardware checklist below | Must be verified physically |

## Physical Pico checks

Use the Pico W firmware and pin assignments in the [board guide](../pico-firmware/README.md). Record the tester, date, expected behavior, observed result and evidence for each physical check.

- [ ] The dashboard reports a connected board after the USB handshake. Disconnect and reconnect the single Pico and check that its status follows the connection.
- [ ] While signed in as a User at a claimed sitting desk, verify a slow red flash and one short chirp when the reminder is due. A short press acknowledges. A press held for one second snoozes for ten minutes. Check the User's dashboard for the result.
- [ ] Switch to an Admin account and verify that the previous User's reminder clears from the shared board.
- [ ] Start a group or scheduled movement and observe the fast red flash, pulsing buzzer and dashboard warning. A movement warning takes priority over an active posture reminder.
- [ ] Press the physical button during a raise and during a return, in separate runs. Check each target's actual height and the group result. Repeat near the countdown boundary and with the button already held.
- [ ] Disconnect USB before a warning and again during a countdown. Verify that every target stays still. Reconnect and verify that a fresh request can complete.
- [ ] Reset the board during a countdown and verify that the interrupted operation cannot release later.
- [ ] With the User still signed in and the browser closed, allow both cleaning warnings to complete. Confirm the rise and the scheduled return at the desks.
- [ ] Inspect cancellation before dispatch separately from controller behavior after dispatch.

## Test evidence record

Copy this table into the sprint report and fill in the actual results after running the checks.

| Check | Status (Passed / Failed / Not verified) | Evidence / issue link | Tester + date |
|---|---|---|---|
| Frontend tests | Not verified | | |
| Backend default tests | Not verified | | |
| PostgreSQL persistence | Not verified | | |
| Simulator integration | Not verified | | |
| Pico physical checklist | Not verified | | |

A test suite passing does not prove that the real desk's collision protection or physical stopping behaviour has been verified. Report unrun database, simulator, or hardware checks as **Not verified**, not Passed.

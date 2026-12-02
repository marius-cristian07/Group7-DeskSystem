# Stage 05: Claims, preferences, manual control

**Goal:** a user claims one desk, saves heights and moves **their own** desk. The movement
engine exists and is the only code that moves desks.
Requirements: claim a desk, save sitting and standing height.
**Requires:** stage 04 gate. **Checkpoint:** see README, Sunday 6 December.

## Context

Read `02-contracts.md` section 5. This stage implements only *manual* batches
(`requires_warning = false`, created in `dispatching`). Automatic movement arrives in stage
06. Do not add any way to move a desk that the requester has not claimed.

## Files

```text
Domain/models.py errors.py ports.py claim_service.py movement_service.py movement_engine.py desk_service.py monitoring_service.py
Data/tables.py unit_of_work.py repositories/claim_repository.py repositories/movement_repository.py
Data/migrations/versions/0005_claims_movements.py
UI/routes/claims.py movements.py   UI/schemas/movements.py
main.py config.py workers.py
Tests/fakes.py test_claims.py test_movement_service.py test_movement_engine.py test_movement_repository.py test_movement_api.py
frontend/src/api/desks.js movements.js
frontend/src/pages/MyDeskPage.jsx  App.jsx
frontend/src/components/ClaimButton.jsx HeightControls.jsx PreferencesForm.jsx MovementStatus.jsx DeskDetails.jsx
frontend/src/components/HeightControls.test.jsx
.env.example
```

## Build

- `claim_service.py`: `claim`, `release`, `release_expired()`. Expired means `claimed_at` is
  before the most recent `CLAIM_RELEASE_TIME` in `OFFICE_TIMEZONE`. Claiming a desk with an
  open fault or offline is allowed.
- Monitoring now uses the claimant's heights for posture.
- `movement_service.create_manual(user, desk_id, target)`: requires an own claim, integer
  target in desk limits, desk online and fresh, no faults, no active command. Stores the batch
  and one command. Sends nothing.
- `movement_engine.MovementEngine(gateway, uow_factory, clock, settings)`:
  `recover_after_restart()` and `tick()`. For `dispatching` batches follow this order for each
  command: (1) fresh `get_desk` outside a transaction; (2) transaction: lock batch, precheck,
  mark command `executing` with `sent_at` or `blocked`; (3) `set_target` outside a
  transaction; (4) transaction: store accepted height, or `failed`/`rejected`; on
  `GatewayOutcomeUnknown` leave it `executing`; (5) if the accepted height differs from the
  request, the command is already committed as `failed` (`rejected`) in step 4, then
  `stop_desk` is called once outside a transaction and never retried, even if it fails.
  Then evaluate `executing` commands from the stored desk rows with the rules in section 5
  and set the batch result.
- Repository: `lock_batch`, `create_batch`, `save_batch`, `save_command`, `active_batches`,
  `batches_for_viewer`, `active_command_for_desk`. A violation of the unique active command
  index becomes `Conflict("desk_busy")`.
- `workers.py`: second thread calling `engine.tick()` and `claims.release_expired()`;
  `main.py` calls `recover_after_restart()` before starting threads.
- Frontend `/my-desk`: claim or release, Sit and Stand buttons using saved heights, number
  field for another height, preferences form, status of the current batch until it is final
  with the reason in plain words. Buttons are disabled while a batch is active.

## Tests

- `test_claims.py`: both uniqueness rules; release by manager; expiry just before and after
  18:00 local, including a summer-time date.
- `test_movement_service.py`: every rejection code; nothing sent at creation.
- `test_movement_engine.py` with fakes: completed; stopped short; fault during movement calls
  `stop_desk` exactly once; rejected; unknown outcome later confirmed; unknown outcome ->
  `unverified` and `set_target` called only once; precheck blocks a desk that became faulty;
  restart rules; clamped acceptance different from request -> `failed` (`rejected`) and
  `stop_desk` called exactly once; a failed stop after clamping is not retried and the
  command stays `failed` (`rejected`).
- `test_movement_repository.py` (database): second active command for a desk raises.

## Reference (read only)

`git show refactor-trying:DeskSystemPROJECT/Domain/group_operations.py`, only for how it
treats unknown send results and desks reserved by another operation. Do not copy structure.

## Out of scope

Warnings, Pico, group movement, cancel, schedules.

## Gate

- [ ] All backend and frontend tests pass, 0 skipped.
- [ ] User A claims desk 1; user B cannot claim it; A cannot claim desk 2.
- [ ] A presses Stand: the simulator reaches the saved height, status ends `completed`.
- [ ] B calls `POST /api/desks/{desk1}/move` in `/docs`: 403.
- [ ] Target 5000 -> 422 and the simulator desk does not move.
- [ ] Press Stand, restart the backend during travel: command ends `unverified`, nothing is resent.
- [ ] `grep -rn "set_target\|stop_desk" DeskSystemPROJECT/Domain DeskSystemPROJECT/UI` shows
      calls only in `movement_engine.py`.

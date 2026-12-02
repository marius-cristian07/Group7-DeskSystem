# Stage 11: Integration, CI, demonstration

**Goal:** a clean clone works, tests run automatically, and the demonstration is rehearsed.
**Requires:** stage 09 gate, and stage 10 either passed or dropped. No new features.

## Files

```text
.github/workflows/ci.yml
tests/e2e/package.json  package-lock.json  playwright.config.js  warning-flow.spec.js
README.md   docs/demo.md
bug fixes in existing files, each with a test
```

## Build

- CI on pull requests and `rebuild/main`: checkout with `submodules: recursive`; backend tests
  with a PostgreSQL 17 service and `TEST_DATABASE_URL`, failing if anything is skipped;
  frontend `npm ci`, test, build; firmware host test; `docker compose config`.
  If the runner cannot fetch the submodule, report it; do not copy the simulator into the repo.
- One Playwright test against the running Compose stack with the mock: manager logs in, moves
  a group, sees the warning, waits, sees `completed`; second run cancels and verifies the
  heights are unchanged.
- `docs/demo.md`: reset steps, accounts to create, a 10 minute script covering every row
  below, and what is simulated.
- README: setup from zero, the commands, limits of the prototype (F04, F13, F25, F27: virtual
  desks only, not a safety-certified system, plain HTTP).

## Requirement traceability

| Proposal item | Stage | Proof |
| --- | --- | --- |
| Read all desk height and error data | 02 | stage 02 gate |
| Save desk data in a database | 02 | readings query |
| Show all desks in a web interface (2D floor plan) | 04 | dashboard |
| Sitting or standing from height, sitting time | 02, 09 | reminder test |
| Pico signals long sitting (slow red flash; proposal said yellow, see D13) | 07, 09 | board |
| Cleaning mode raise and return on time | 08 | schedule run |
| Warning with sound, red flashing, dashboard notice, cancel | 06, 07 | board and banner |
| Detect errors and show them to the manager | 02, 04 | collision test |
| Claim a desk, save sitting and standing height | 03, 05 | My desk page |
| User and manager roles | 03 | 403 checks |
| Move all or a group of desks with one action or schedule | 06, 08 | group move |
| State change visible within a few seconds | 04 | timed: under 5 s |
| Reminder time configurable, default 45 minutes | 09 | preferences |
| Works with the simulator | all | whole plan |
| Group stand-up (additional) | 10a | |
| Usage report (additional) | 10b | |
| Maintenance flagging (additional) | 10c | |

## Gate

- [ ] CI green on `rebuild/main`.
- [ ] Fresh clone on a laptop that never ran it: running in under 15 minutes by README only.
- [ ] `docker compose down` then `up`: accounts, claims, schedules and history survive.
- [ ] `docker compose restart backend` during a countdown, during travel, and during cleaning:
      no unexpected movement, states explained in the interface.
- [ ] `git grep` finds no simulator key, token, password or Wi-Fi name.
- [ ] Demonstration rehearsed twice with the real board on the demonstration network.
- [ ] Every traceability row ticked or listed as not delivered.

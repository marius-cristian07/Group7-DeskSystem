# Flaws found before development

Reviewed: the final proposal, the architecture handoff, the repository including its other
branches, and the simulator source. Severity: **Blocker** stops a requirement from working or
puts the deadline at risk, **High** causes rework late in the project, **Medium** causes bugs
or lost hours.

Evidence: **Ran** = reproduced on 2 December 2026 with the simulator from the repository
(or the stated test suite). **Code** = read in the source. **Design** = from the documents.

## Summary

| ID | Severity | Flaw | Evidence | Handled in stage |
| --- | --- | --- | --- | --- |
| F01 | Blocker | 11 days left, base branch is nearly empty, a working build already exists | Ran | 00, checkpoints |
| F02 | Blocker | Simulator listens only on localhost, so Docker services cannot reach it | Ran | 01 |
| F03 | Blocker | A collided desk stays faulty until moved; "never move a faulty desk" deadlocks it | Ran | 06 |
| F04 | Blocker | One Pico, many desks: who gets warned is undefined | Design | 06 |
| F05 | High | The simulator has no stop operation | Ran | 02, 05 |
| F06 | High | Default collision chance fails about 46% of full-height moves | Ran | 01 |
| F07 | High | Simulated users undo backend commands | Ran | 01 |
| F08 | High | Saved state overrides flags, `SIGTERM` loses state, extra desk IDs are random | Ran | 01 |
| F09 | High | Every new desk already reports error 93; error history is not current state | Ran | 02 |
| F10 | High | "Automatic" versus "manual" movement is undefined | Design | 05, 06 |
| F11 | High | "Warn on the dashboard first" cannot be proven at night with nobody logged in | Design | 06 |
| F12 | High | No delivery proof, cancel scope or cancel/dispatch race rule | Design | 06 |
| F13 | High | Proposed Pico endpoints have no authentication | Design | 06 |
| F14 | High | Pico networking is untested and the protocol is heavier than needed | Design | 00, 07 |
| F15 | Medium | Proposal asks for a yellow reminder LED; the board has only a red one | Design, team | 07, 09 |
| F16 | High | Cleaning "return to sitting" is underspecified | Design | 08 |
| F17 | High | Claims never expire, so reminders continue after people leave | Design | 05 |
| F18 | High | Scheduler rules for restarts, missed runs, DST and duplicates are missing | Design | 08 |
| F19 | High | Proposed folder structure is not a clean three-layer design | Design, Code | 01 |
| F20 | High | Database model is missing entities and constraints | Design | 02-09 |
| F21 | High | API contract is incomplete | Design | contracts |
| F22 | High | The Compose blueprint does not run as written | Design, Code | 01 |
| F23 | Medium | Simulator input handling quirks | Ran, Code | 02 |
| F24 | Medium | API key travels in the URL; keys and a private key are committed; certificate expired | Ran, Code | 02 |
| F25 | Medium | Some faults can never be produced by the simulator | Code | 02 |
| F26 | Medium | Storing every poll grows the database fast | Design | 02 |
| F27 | Medium | Desk height does not prove a person is sitting; timer rules are missing | Design | 09 |
| F28 | Medium | Sitting time is personal data; manager visibility is not limited | Design | 10 |
| F29 | Medium | Scope is blurred by ideas that are not requirements | Design | this file |
| F30 | Medium | Repository hygiene: line endings, leftovers, branch sprawl | Ran, Code | 00, 01 |

## Details

### F01. Schedule and starting point
Today is 2 December. The proposal's MVP milestone was the end of sprint 6 (29 November) and
the project ends on 13 December. `new_try` (last commit 20 October) holds only empty
`UI/`, `Domain/`, `Data/` packages and the simulator submodule. `main` (1 December) and
`refactor-trying` (2 December) hold a much larger build. On `refactor-trying`, I ran
113 backend tests (passed, 17 skipped because they need a database or live services),
25 frontend tests (passed) and a production build (succeeded). Its own handoff note says the
physical Pico checks are still pending.
**Risk:** rebuilding from scratch can end the semester with less than the team has today.
**Plan:** rebuild from `new_try` as requested, allow named files from `refactor-trying` as
reading material, and enforce a fallback checkpoint on 6 December (see README).
**Ask your supervisor** whether the rebuild is expected.

### F02. Localhost binding
`simulator/main.py` uses `server_address = ("localhost", port)`. A request to the machine's
non-loopback address was refused. In Compose the backend would never connect.
**Fix:** a small entry wrapper outside the submodule (stage 01). I tested it natively: it
answered on a non-loopback address.

### F03. Collision deadlock
After a collision the desk reports `status: "Collision"` and `isAntiCollision: true`. It was
still set five seconds later, and sending the current position again did not clear it. It
cleared after a command to a different height. A rule that blocks all movement of faulty
desks therefore leaves the desk faulty forever.
**Fix:** a manager-only *recovery movement* that requires the manager to confirm the area is
clear, goes through the normal Pico warning, and ignores only the anti-collision fault.

### F04. Warning coverage
The success criterion says no desk moves automatically without a warning on the Pico. The
prototype has one Pico and many desks.
**Fix:** a Pico covers a *zone*. Desks in a zone move automatically only when exactly one
device covering that zone is online. The prototype treats one room as zone `A`. State this
limit in the report: it is only acceptable for virtual desks.

### F05. No stop operation
The simulator accepts only `PUT .../state {"position_mm": n}`. The handoff's adapter lists
`stop_desk` and `get_errors`, which are not routes. Writing the current position back did stop
a moving desk in my test, but it is a retarget based on a reading that may be old.
**Fix:** cancel is guaranteed only before dispatch. After dispatch the engine does a
best-effort stop on faults and confirms from a fresh reading. Never call it an emergency stop.

### F06. Collision probability
The 3% chance applies to every one-second movement tick. In 20,000 simulated trips from 680
to 1320 mm, 45.9% hit a collision. Group cleaning would almost never succeed.
**Fix:** development default 0%. A fault profile is used deliberately for fault tests.

### F07. Simulated users
With user simulation on, the "standing" user's desk was ordered to 680 mm and was still at
1320 mm eight seconds later. **Fix:** `--no-user-simulation` by default.

### F08. Simulator state
`data/desks_state.json` is tracked and its saved collision and power-off values replace the
command line flags (a run started with 100% collision moved without colliding).
`SIGTERM`, which `docker stop` sends, ended the process without saving. Two fresh starts with
extra desks produced different IDs, which would fill the database with dead desks.
**Fix:** the wrapper deletes the state file inside the container, seeds the random generator
and converts `SIGTERM`. Tested natively: same six IDs across restarts.

### F09. Error semantics
A brand new desk returns `lastErrors: [{"time_s": 120, "errorCode": 93}]` with status
Normal. `time_s` is a per-desk simulator counter, not clock time, and the list keeps the last
ten. **Fix:** current faults come from `status` and the boolean flags. `lastErrors` is only a
source of history, compared against the previous snapshot, with the first sight as baseline.

### F10. Automatic versus manual
**Fix:** *Manual* means a signed-in person moves the desk they have claimed. Everything else
(group action, schedule, recovery, a manager moving a desk they have not claimed) is
*automatic* and needs a warning.

### F11. Dashboard warning
**Fix:** the backend publishes the warning on the dashboard API when the movement is created.
The gate that permits movement is the Pico. Requiring an open browser would block every night
cleaning. Confirm this reading of the success criterion with the supervisor.

### F12. Warning handshake
**Fix:** delivery report from the Pico, countdown, then a final clearance request. One database
lock decides between cancel and dispatch. The Pico button cancels the whole batch it is
showing; a user can cancel only their own desk from the dashboard.

### F13. Pico authentication
Anyone on the network could fake a warning acknowledgement and release a movement.
**Fix:** a shared device token header. Plain HTTP on a private network remains a prototype
limit; write it in the report.

### F14. Pico networking
The Pico must reach the laptop over Wi-Fi. Campus networks often isolate clients or use
enterprise authentication that is hard to use on a Pico W. The existing builds on `main` and
`refactor-trying` send warnings over USB; I found no recorded reason, so ask whoever made
that choice.
**Fix:** network test on day one. One `sync` endpoint replaces three Pico endpoints.

### F15. One LED for two signals
The proposal asks for yellow flashing for sitting and red flashing plus sound for movement.
The team confirmed on 2 December that the board has only a red LED and that no yellow LED
is needed. **Fix:** both signals use the red LED and differ by rhythm and sound: a movement
warning flashes fast (250 ms) with a pulsing buzzer; a sitting reminder flashes slowly
(750 ms) with one short chirp at the start. One button serves both, so a press only counts
for the signal it belongs to (stage 07). Change the "yellow" wording in the proposal's
required features and have the Product Owner accept it.

### F16. Cleaning return
Undefined: return to whose height, what if the raise was cancelled or partly failed, what if
someone moved the desk during cleaning.
**Fix:** return only desks the schedule actually raised and that are still at cleaning height;
use the current claimant's sitting height, otherwise the schedule's return height.

### F17. Claim expiry
**Fix:** one active claim per user and per desk; all claims are released daily at 18:00
office time (configurable).

### F18. Scheduler
**Fix:** state in the database, a unique key per schedule, date and phase; a run more than
five minutes late is recorded as missed and never moves desks; times are office local time
(`Europe/Copenhagen`), non-existent DST times are skipped; one backend process.
APScheduler is replaced by a plain one-second engine loop that tests can step.

### F19. Layering
The handoff tree mixes routes, ORM models, schemas, repositories and integrations as sibling
folders with no direction rule. On `refactor-trying`, `Domain/group_operations.py` imports
from `Data/`, and SQL also sits in root modules such as `workplace.py` and `accounts.py`.
**Fix:** `01-architecture.md`, enforced by a test from stage 01.

### F20. Data model
Missing compared with the preliminary ER diagram: movement batches (a warning covers many
desks), more command states than `warned/done/cancelled`, sessions, schedule runs, posture
history for the sitting timer and reports, Pico devices, and "one active claim" and "one
active command per desk" constraints. **Fix:** `02-contracts.md` section 2.

### F21. API contract
Missing: logout and current user, user creation, preferences, movement list for warnings,
group movement, recovery, device status, reminders, maintenance, error format.
**Fix:** `02-contracts.md` section 3.

### F22. Compose blueprint
No simulator Dockerfile or API key for the backend, no migration step, `service_started` is
not readiness, no file-watch polling for Windows bind mounts, and F02. **Fix:** stage 01.

### F23. Input quirks
An out-of-range target (5000) returns 200 and is silently clamped to 1320. A decimal target
(700.5) is accepted and stored. An empty body returns 404, a string returns 400. From the
code, an empty `lastErrors` category request returns 404.
**Fix:** validate integers and range before sending; compare the accepted value; read whole
desks only.

### F24. Secrets
The simulator logs request URLs that contain the key at INFO level. `config/api_keys.json`
and `key.pem` are in the submodule; the certificate expired on 13 September 2025.
**Fix:** HTTP inside the Compose network, key from `.env`, HTTP client logging at WARNING.
These keys are for development only.

### F25. Untestable faults
The simulator never sets `isPositionLost` or the overload flags. Test them with a fake
gateway and do not claim they were verified against the simulator.

### F26. Volume
Fifty desks sampled every second are 4.3 million rows a day.
**Fix:** store on change, plus one heartbeat row per desk per minute.

### F27. Sitting detection
**Fix:** posture is a proxy; define thresholds, reset and gap rules (stage 09) and a test
override for the 45-minute limit.

### F28. Privacy
**Fix:** managers see usage per desk, never a named person's sitting time.

### F29. Scope
Not requirements, do not build: temperature and humidity, calorie or posture claims, claiming
a desk on the Pico, a Pico text display, physical desk support, collision *prediction*.
"Collision detection" (sprint 6) means reading the simulator's collision flag.

### F30. Repository
Files in the shared working tree have Windows line endings and the repository has no
`.gitattributes`, so Git without line-ending conversion (Linux, containers, cloud agents) can
report them as modified. The shared archive contains `.vs/`, `.venv/` (Windows only) and compiled files left from other
branches. There are many branches, and the same names mean different things on different ones.
**Fix:** `.gitattributes` in stage 01, share through git, work only from `rebuild/main`.

## Decisions the team must confirm in stage 00

The plan already uses the default. If you change one, edit `02-contracts.md` before building.

| ID | Question | Default in this plan |
| --- | --- | --- |
| D1 | Start point | Rebuild from `new_try`, fallback checkpoint 6 December |
| D2 | Layer style | `Domain/` declares interfaces, `Data/` implements them |
| D3 | Manual versus automatic | As in F10 |
| D4 | What releases an automatic movement | Pico delivery, countdown, Pico clearance |
| D5 | Dashboard warning | Published, not required to be seen (F11) |
| D6 | Warning countdown | 15 seconds |
| D7 | Pico transport | Wi-Fi HTTP, as in the proposal |
| D8 | Cancel after dispatch | Not offered to people; engine stops best-effort on faults |
| D9 | Claim release | Daily at 18:00 office time |
| D10 | Reminder behaviour | Acknowledge restarts the full limit; snooze 10 minutes; standing 60 s resets |
| D11 | Role names | `user` and `manager` (ER diagram) |
| D12 | Office time zone | `Europe/Copenhagen` |
| D13 | Reminder signal (decided by the team) | Red LED, slow flash, one chirp; no yellow LED |

## Questions for the supervisor

1. Is a rebuild expected, or restructuring the existing build?
2. Is one Pico covering a room acceptable for the demonstration (F04)?
3. Does "warning on the dashboard" mean published, or seen by someone (F11)?
4. Is a strict dependency direction (`UI -> Domain -> Data`, with `Domain` importing `Data`)
   required by the course, or is the interface version (D2) accepted as three layers?

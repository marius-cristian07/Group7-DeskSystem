# Group 7 agent handoff

This is the starting brief for teammates working on `refactor-trying`. The implementation and verification notes below describe commit `706b85b` as of 2 December 2026.

## Get started on Windows

1. Check out `refactor-trying` and create your own feature branch from it.
2. Follow [SETUP.md](../SETUP.md) to initialize the simulator submodule, install the Python and frontend dependencies, set up PostgreSQL, and create your local Admin account.
3. Run `python run.py --stable-simulator` from the repository root for repeatable tests with two fresh simulated desks and random faults disabled. Use a disposable database for tests that change or clear records.
4. Open [the dashboard](http://127.0.0.1:5173/). The launcher defaults to simulator port 8000 and backend port 8080. If Windows reserves 8080, set `$env:DESK_BACKEND_PORT = '8085'` in that terminal before starting it.

## Project map

| Area | Start here |
| --- | --- |
| Admin fleet, desk details, floor plan, schedules, usage, faults, and accounts | [ManagerDashboard.jsx](../frontend/src/components/ManagerDashboard.jsx) |
| User desk claim, personal heights, Sit and Stand controls, posture, and sitting reminders | [Workstation.jsx](../frontend/src/components/Workstation.jsx), [workplace_api.py](../DeskSystemPROJECT/workplace_api.py) |
| Login and backend role checks | [accounts.py](../DeskSystemPROJECT/accounts.py) |
| Live desk readings and saving settled heights | [fleet.py](../DeskSystemPROJECT/fleet.py) |
| Movement reservations, group warnings, and scheduled cleaning | [group_operations.py](../DeskSystemPROJECT/Domain/group_operations.py), [cleaning_scheduler.py](../DeskSystemPROJECT/Domain/cleaning_scheduler.py) |
| Simulator, database migrations, and USB integration | [dev_simulator.py](../DeskSystemPROJECT/dev_simulator.py), [database setup](../database/SETUP.md), [pico_bridge.py](../DeskSystemPROJECT/pico_bridge.py) |

## What was verified

- Four Playwright checks passed in Chrome against an isolated simulator and PostgreSQL database. The Admin desk list and floor plan opened the correct details. A desk moved from 680 to 1000 mm, and both the live display and the history showed 1000 mm after it settled. User Sit and Stand worked in sequence. An Admin cancelled a group movement from the desk details dialog.
- The backend suite reported 113 passed and 17 skipped with the default test settings. All 25 frontend tests and the production build passed. See [SETUP.md](../SETUP.md#tests) for the commands and the optional tests that use a disposable database.
- The Playwright checks were run for verification and are not part of the repository's automated suite.

## What still needs a physical test

Run the [Pico W acceptance checklist](../pico-firmware/README.md#physical-acceptance-checks). Verify the sitting reminder, LED and buzzer, button cancellation, safe USB disconnect, and both legs of a scheduled cleaning run. The browser checks used simulated desks and dashboard cancellation. Automatic movement requires a connected Pico to confirm the warning before dispatch.

## Starter prompt for Codex or another coding agent

> Read `docs/agent-handoff.md` and `SETUP.md`. This branch starts from `refactor-trying`. Inspect the current code and recent commits for my task before editing. Work on my feature branch and use the stable simulator with an isolated database for repeatable checks. Preserve the Pico warning and cancellation requirements for automatic movement. Report what you changed, what you verified, and which hardware checks are still pending. My task is: [describe the change here].

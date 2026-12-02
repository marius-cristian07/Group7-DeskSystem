# AGENTS.md: rules for any coding agent working in this repository

Smart Office Desk Coordination (Group 7). A Python backend coordinates simulated LINAK desks
(WiFi2BLE simulator), stores data in PostgreSQL, serves a React dashboard and talks to a
Raspberry Pi Pico W that warns people before a desk moves.

## Read before writing any code

1. This file.
2. `docs/plan/01-architecture.md` (layers, folder tree, dependency rules).
3. `docs/plan/02-contracts.md` (simulator facts, database, API, Pico protocol, state machines).
4. `docs/plan/stages/stage-NN-*.md` for **the one stage you were asked to build**.

Order of authority when documents disagree: this file, then `02-contracts.md`, then
`01-architecture.md`, then the stage file. Report the disagreement; do not pick silently.
The two original PDFs are background. Where they differ from `docs/plan/`, `docs/plan/` wins
(the differences and reasons are in `00-flaws.md`).

## Scope rules

- Build exactly one stage per task. Do not start, prepare or stub a later stage.
- Create or modify only the files listed under **Files** in that stage. Empty `__init__.py`
  files inside listed folders are allowed. If you believe another file is needed, stop and ask.
- No extra documentation, READMEs, helper scripts, example files, "utils" modules, base
  classes or abstractions that the stage does not ask for.
- No dependency outside the allowlist below. Pin exact versions (`==` in
  `requirements.txt`, committed `package-lock.json`).
- Never edit anything inside `wifi2ble-box-simulator/`. It is an upstream submodule.
- Do not invent simulator routes. The only ones are in `02-contracts.md` section 1.
- Do not read or copy code from other git branches, except files the stage names under
  **Reference**, and then only as reading material: rewrite into this structure.
- Ignore leftover `__pycache__/`, `.vs/` and `.venv/` folders. Never commit them.
- If a requirement is ambiguous, contradicts a document, or a gate cannot pass, stop and
  say so. Do not work around it, weaken a test or skip a check.

## Architecture rules (enforced by `DeskSystemPROJECT/Tests/test_architecture.py`)

- Three layers in `DeskSystemPROJECT/`: `UI/` -> `Domain/` <- `Data/`.
- `Domain/` imports only the Python standard library and `Domain/`. No `os`, FastAPI,
  Pydantic, SQLAlchemy or httpx. Time comes from the `Clock` port.
- `UI/` imports `Domain/` and web libraries. Never `Data/`, SQLAlchemy, psycopg, httpx.
- `Data/` implements the interfaces in `Domain/ports.py`. Never imports `UI/` or FastAPI.
- Only `main.py`, `workers.py` and `config.py` may import from all layers.
- Business decisions live in `Domain/`. Routes translate HTTP. Repositories read and write.

## Safety invariants (never violate, never "temporarily" bypass)

1. Only `Domain/movement_engine.py` calls `DeskGateway.set_target` or `DeskGateway.stop_desk`.
2. Every automatic movement needs a warning delivered to a Pico (physical or mock) and an
   explicit clearance from it after the countdown. A dashboard click never substitutes.
3. Fail closed: missing device, stale reading, fault, timeout or restart means no movement.
4. A movement command is never resent automatically.
5. Record the intent in the database and commit before sending a command.
6. No HTTP call while a database transaction is open.
7. The browser and the Pico talk only to the backend.
8. API keys, passwords, tokens and Wi-Fi credentials never appear in code, logs or git.

## Dependency allowlist

| Part | Allowed |
| --- | --- |
| Backend | fastapi, uvicorn, pydantic, pydantic-settings, sqlalchemy (2.x), alembic, psycopg[binary] (3.x), httpx, tzdata, pytest |
| Frontend | react, react-dom, react-router-dom, vite, @vitejs/plugin-react, vitest, jsdom, @testing-library/react, @testing-library/dom; @playwright/test in stage 11 only |
| Firmware | Raspberry Pi Pico SDK and the lwIP it ships. No third-party libraries |
| Tools | Python standard library only |

Not allowed without a team decision: APScheduler, Celery, Redis, WebSockets, JWT libraries,
ORMs other than SQLAlchemy, UI component kits, CSS frameworks, state management libraries.

## Code conventions

- Python 3.12. Type hints on public functions. Synchronous code (no `async def` services).
- Names: modules `snake_case`, classes `PascalCase`. JSON fields `snake_case`.
- Heights are integers in millimetres with the suffix `_mm`. Times are timezone-aware UTC.
- React: function components, one component per file, plain CSS. API calls only in `src/api/`.
- Comments explain why, not what. No author or date headers.

## Finishing a stage

Run every command in the stage's **Gate** section. Then reply (and use as the PR text):

1. Files created or changed.
2. Each gate item with PASS, FAIL or NOT RUN, and the real command output.
3. Anything that needs a human check (hardware, browser) listed as NOT VERIFIED.
4. Questions or deviations. "None" if none.

Never mark a gate item passed without running it. Do not tick the stage tracker; a human does.

# Architecture

## 1. System

```text
 Browser (React)          Pico W (C++)  or  tools/mock_pico.py
      |  /api (Vite proxy)      |  POST /api/pico/{id}/sync
      v                         v
 +-----------------------------------------------------------+
 | backend (one Python process)                              |
 |   UI layer      HTTP routes, request/response schemas, CLI|
 |   Domain layer  rules, services, movement engine          |
 |   Data layer    PostgreSQL repositories, simulator client |
 +-----------------------------------------------------------+
      |  SQL                          |  HTTP /api/v2/<key>/desks
      v                               v
   PostgreSQL                     WiFi2BLE simulator
```

## 2. The three layers

| Layer | Folder | Does | Never does |
| --- | --- | --- | --- |
| Presentation | `DeskSystemPROJECT/UI/` (plus `frontend/` and `pico-firmware/` as remote clients) | Parse and validate requests, authenticate, call one service, format the answer | Business decisions, SQL, calls to the simulator |
| Business logic | `DeskSystemPROJECT/Domain/` | Rules, state machines, permissions, timing | Import web, database or HTTP libraries; read environment variables; read the system clock |
| Data access | `DeskSystemPROJECT/Data/` | SQL, migrations, simulator HTTP, translation to domain objects | Business decisions, HTTP routes |

Calls flow `UI -> Domain -> Data`. For source imports, `Domain` declares the interfaces it
needs (`Domain/ports.py`) and `Data` implements them, so both `UI` and `Data` depend on
`Domain` and `Domain` depends on nothing. This is what lets every rule be tested with fakes.

Composition root (outside the layers): `config.py` reads the environment, `main.py` creates
the Data objects, injects them into Domain services and mounts the UI routes, `workers.py`
runs the background loops.

### Example: a manager moves all desks

1. `UI/routes/movements.py` checks the session and role, validates the body.
2. It calls `Domain/movement_service.create_group(...)`.
3. The service checks the rules and stores a batch through `UnitOfWork.movements`
   (implemented in `Data/repositories/movement_repository.py`).
4. The route returns 202. Nothing has moved.
5. `Domain/movement_engine.tick()` (called by `workers.py`) runs the warning handshake and
   only then calls `DeskGateway.set_target` (implemented in `Data/wifi2ble_client.py`).

## 3. Folder tree (end state)

The number is the stage that creates the file. Nothing outside this tree is created.

```text
Group7-DeskSystem/
  AGENTS.md  CLAUDE.md                           00
  README.md                                      01 (rewrite), 11
  .gitignore                                     01 (append)
  .gitattributes  .dockerignore  .env.example    01
  compose.yaml                                   01, 06
  docs/plan/                                     00
  docs/demo.md                                   11
  docker/
    simulator.Dockerfile  simulator_entry.py     01
  wifi2ble-box-simulator/                        upstream submodule, read only
  DeskSystemPROJECT/
    __init__.py                                  01
    DeskSystemPROJECT.py                         01 (starts main:app, keeps the VS project)
    DeskSystemPROJECT.pyproj  .slnx              existing, untouched
    main.py  config.py                           01
    workers.py                                   02
    requirements.txt  Dockerfile  alembic.ini    01 (alembic.ini 02)
    UI/
      __init__.py                                existing
      errors.py                                  03
      deps.py                                    03
      cli.py                                     03
      routes/health.py                           01
      routes/auth.py users.py desks.py errors.py 03
      routes/claims.py                           05
      routes/movements.py                        05
      routes/pico.py                             06
      routes/schedules.py                        08
      routes/reminders.py                        09
      routes/analytics.py maintenance.py         10
      schemas/common.py auth.py desks.py         03
      schemas/movements.py                       05
      schemas/pico.py                            06
      schemas/schedules.py                       08
      schemas/reminders.py                       09
      schemas/analytics.py                       10
    Domain/
      __init__.py                                existing
      models.py  errors.py  ports.py             02 (extended later)
      desk_rules.py  monitoring_service.py       02
      auth_service.py  desk_service.py           03
      claim_service.py  movement_service.py      05
      movement_engine.py                         05, 06
      pico_service.py                            06
      schedule_rules.py  schedule_service.py     08
      ergonomics_service.py                      09
      analytics_service.py  maintenance_service.py 10
    Data/
      __init__.py                                existing
      clock.py                                   02
      database.py  tables.py  unit_of_work.py    02
      wifi2ble_client.py                         02
      repositories/desk_repository.py            02
      repositories/user_repository.py            03
      repositories/claim_repository.py           05
      repositories/movement_repository.py        05
      repositories/pico_repository.py            06
      repositories/schedule_repository.py        08
      repositories/ergonomics_repository.py      09
      repositories/analytics_repository.py       10
      repositories/maintenance_repository.py     10
      migrations/env.py  script.py.mako          02
      migrations/versions/                       one revision per stage that adds tables
    Tests/
      __init__.py  test_architecture.py          01
      test_health.py                             01
      conftest.py  fakes.py                      02 (extended later)
      test_*.py                                  named in each stage
  frontend/                                      01 skeleton, 04 onward (see stage files)
  pico-firmware/                                 07
  tools/mock_pico.py                             06
  tests/e2e/                                     11
  .github/workflows/ci.yml                       11
```

The handoff's `backend/`, `embedded/` and `simulator/` folders are intentionally not used:
the base repository already has `DeskSystemPROJECT/` and the `wifi2ble-box-simulator`
submodule, and earlier firmware used the name `pico-firmware/`.

## 4. Runtime

- Compose services: `database`, `simulator`, `backend`, `frontend`, and `mock-pico`
  (profile `mock`).
- Exactly one backend process with one Uvicorn worker and no `--reload` (a reload would
  cancel running warnings). After changing backend code: `docker compose restart backend`.
- Two background threads started by `workers.py`:
  - **monitor**: every `POLL_INTERVAL_SECONDS`, `MonitoringService.poll_once()`.
  - **engine**: every `ENGINE_TICK_SECONDS`, `MovementEngine.tick()`, later also
    `ScheduleService.tick()`, `ErgonomicsService.tick()`, `ClaimService.release_expired()`.
- A thread catches and logs every exception and continues. Services never sleep or loop;
  they do one step per call, so tests drive them with a fake clock.
- All durable state is in PostgreSQL. In-memory state may be lost at any time.

## 5. Transactions and concurrency

- `UnitOfWork` (port) is a context manager: commit on normal exit, rollback on exception.
  `with uow_factory() as uow: uow.desks...`
- Cancel, clearance, delivery and dispatch lock the batch row (`SELECT ... FOR UPDATE`)
  through `uow.movements.lock_batch(batch_id)` and re-check the state before changing it.
- The database enforces: one active command per desk, one active claim per desk and per user,
  one run per schedule, date and phase.
- Read from the simulator first, then open the transaction.

## 6. Errors

`Domain/errors.py` defines `DomainError(code, message)` with subclasses `Invalid`,
`Unauthorized`, `Forbidden`, `NotFound`, `Conflict`, and the gateway errors
`GatewayUnavailable`, `DeskNotFound`, `GatewayRejected`, `GatewayOutcomeUnknown`.
`UI/errors.py` maps them to 422, 401, 403, 404, 409. Gateway errors are never sent to
clients with URLs or keys.

## 7. Configuration

Only `config.py` reads these (pydantic-settings). Domain receives plain values.

| Variable | Default | Since |
| --- | --- | --- |
| `DATABASE_URL` | none, required | 01 |
| `TEST_DATABASE_URL` | unset (database tests skip) | 02 |
| `SIMULATOR_URL` | `http://simulator:8000` | 01 |
| `SIMULATOR_API_KEY` | none, required | 01 |
| `POLL_INTERVAL_SECONDS` | 1 | 02 |
| `STALE_AFTER_SECONDS` | 5 | 02 |
| `READING_HEARTBEAT_SECONDS` | 60 | 02 |
| `OFFICE_TIMEZONE` | `Europe/Copenhagen` | 03 |
| `SESSION_HOURS` | 12 | 03 |
| `CLAIM_RELEASE_TIME` | `18:00` | 05 |
| `ENGINE_TICK_SECONDS` | 0.5 | 05 |
| `COMMAND_TIMEOUT_SECONDS` | 45 | 05 |
| `PICO_DEVICE_TOKEN` | none, required | 06 |
| `PICO_DEFAULT_ZONE` | `A` | 06 |
| `PICO_OFFLINE_AFTER_SECONDS` | 5 | 06 |
| `WARNING_COUNTDOWN_SECONDS` | 15 | 06 |
| `WARNING_DELIVERY_TIMEOUT_SECONDS` | 15 | 06 |
| `WARNING_CLEAR_TIMEOUT_SECONDS` | 5 | 06 |
| `QUEUE_TIMEOUT_SECONDS` | 120 | 06 |
| `SCHEDULE_GRACE_SECONDS` | 300 | 08 |
| `SIT_LIMIT_OVERRIDE_SECONDS` | unset | 09 |
| `STAND_RESET_SECONDS` | 60 | 09 |
| `SNOOZE_SECONDS` | 600 | 09 |
| `REMINDER_EXPIRE_SECONDS` | 300 | 09 |
| `MAINTENANCE_ERROR_THRESHOLD` | 3 | 10 |
| `MAINTENANCE_ACTIVATION_THRESHOLD` | 250 | 10 |

Each stage that adds a variable adds it to `.env.example` and, when `compose.yaml` does not
already pass the whole `.env` file to the backend, to `compose.yaml`.

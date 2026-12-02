# Stage 02: Desk data, monitoring, persistence

**Goal:** the backend reads every simulated desk about once per second and stores current
state, history and errors. Requirements: read all desk data, save it, detect errors,
determine sitting or standing.
**Requires:** stage 01 gate.

## Context

Read `02-contracts.md` sections 1, 2 and 6 and F09, F23-F26. The first vertical slice is
simulator -> Domain -> database. There is no user interface and no movement in this stage.

## Files

```text
DeskSystemPROJECT/Domain/models.py errors.py ports.py desk_rules.py monitoring_service.py
DeskSystemPROJECT/Data/clock.py database.py tables.py unit_of_work.py wifi2ble_client.py
DeskSystemPROJECT/Data/repositories/__init__.py desk_repository.py
DeskSystemPROJECT/Data/migrations/env.py script.py.mako versions/0002_desks.py
DeskSystemPROJECT/alembic.ini  workers.py  main.py  config.py  Dockerfile  requirements.txt
DeskSystemPROJECT/Tests/conftest.py fakes.py
DeskSystemPROJECT/Tests/test_desk_rules.py test_monitoring.py test_wifi2ble_client.py test_desk_repository.py
.env.example  compose.yaml  README.md
```

## Build

### Domain

- `models.py` (dataclasses and `StrEnum`): `Connectivity`, `Posture`, `Fault`, `ErrorEntry(time_s, code)`,
  `DeskSnapshot` (one simulator read), `Desk` (stored state, columns of `desks`), `Reading`,
  `DeskError`.
- `errors.py`: the classes in `01-architecture.md` section 6.
- `ports.py` (`typing.Protocol`):
  - `Clock.now() -> datetime`
  - `DeskGateway.list_desk_ids() -> list[str]`, `get_desk(desk_id) -> DeskSnapshot`,
    `set_target(desk_id, height_mm: int) -> int`, `stop_desk(desk_id) -> int`
  - `DeskRepository.list() / get(desk_id) / upsert(desk) / add_reading(reading) /
    last_reading(desk_id) / history(desk_id, since, limit) / open_error(desk_id, kind, at) /
    clear_error(desk_id, kind, at) / add_error_event(desk_id, entry, at) /
    list_errors(open_only, desk_ids)`
  - `UnitOfWork` with attribute `desks`; `UowFactory = Callable[[], UnitOfWork]`
- `desk_rules.py` (pure functions): `faults(snapshot_or_desk)`, `posture(connectivity, height_mm,
  speed_mms, sit_mm, stand_mm, previous)`, `new_error_entries(previous, current)`,
  `should_store_reading(last_reading, desk, now, heartbeat_s)`.
  - `new_error_entries`: if `previous` is None (first sight) -> none. If the newest `time_s`
    in `current` is lower than in `previous` (simulator restarted) -> none. Otherwise the
    entries of `current` that are not in `previous`.
  - Store a reading when none exists, or height, speed, status, posture or activation counter
    changed, or the last one is older than the heartbeat.
- `monitoring_service.py`: `MonitoringService(gateway, uow_factory, clock, heartbeat_s)`
  with `poll_once()`:
  1. `list_desk_ids()`. On `GatewayUnavailable`: set every known desk to `unknown`, posture
     `unknown`; open no offline errors; return.
  2. Read every listed desk outside any transaction. One failure does not stop the others.
     Take the clock time immediately **before** each read; that is its `last_seen_at`.
  3. For each known or listed desk: compute connectivity (section 6), update the row. Offline
     and unknown desks keep their last height and flags. `last_seen_at` changes only on a
     successful read.
  4. Open or clear fault incidents when a fault starts or ends; open or clear `offline`.
     Fault incidents are not cleared merely because a desk went offline.
  5. Add `error_code` events (already cleared, `cleared_at = first_seen_at`) for new entries.
  6. Add a reading for online desks when `should_store_reading` says so.

### Data

- `wifi2ble_client.py`: implements `DeskGateway` with a synchronous `httpx.Client`, timeout
  3 s, URL built from base and quoted key and desk ID. Validate the whole response shape and
  types (`bool` is not an `int`). Map: connection error or timeout on GET ->
  `GatewayUnavailable`; 404 -> `DeskNotFound`; other 4xx/5xx or bad JSON ->
  `GatewayUnavailable`. For `set_target`: refuse non-integers; 4xx -> `GatewayRejected`;
  timeout or connection lost after sending -> `GatewayOutcomeUnknown`; 5xx or a 200 with a
  malformed body -> `GatewayOutcomeUnknown`; connection error before sending ->
  `GatewayUnavailable`; return the accepted
  value. `stop_desk` = `get_desk`, then `set_target(current height)`. No retries on PUT.
  Exceptions and logs never contain the URL or key; set the `httpx` and `httpcore` loggers to
  WARNING.
- `tables.py`: `desks`, `desk_readings`, `desk_errors` exactly as in the contract.
- `unit_of_work.py`: SQLAlchemy session per unit; commit or rollback.
- `clock.py`: `SystemClock`.

### Composition

- `workers.py`: `Workers(monitoring, interval)` with `start()` and `stop()`; one daemon thread.
- `main.py`: build the objects, start workers in the FastAPI lifespan, stop them on shutdown.
  Move the health checks into `Data/` classes. Tests can create the app with workers off.
- `Dockerfile` command becomes
  `sh -c "alembic -c DeskSystemPROJECT/alembic.ini upgrade head && exec uvicorn DeskSystemPROJECT.main:app --host 0.0.0.0 --port 8000"`.
- `compose.yaml` backend environment adds
  `TEST_DATABASE_URL: postgresql+psycopg://office:${DB_PASSWORD}@database:5432/smartoffice_test`.

## Tests

- `fakes.py`: `FakeClock` (settable), `FakeGateway` (scripted desks, failures, records every
  `set_target`), in-memory unit of work.
- `test_desk_rules.py`: each fault flag; posture on both sides of the midpoint, in the 10 mm
  band, moving, offline; the three `new_error_entries` cases; reading storage rules.
- `test_monitoring.py`: first sight imports no error events although `lastErrors` is not
  empty; new collision opens one incident, repeated polls add nothing, recovery clears it;
  desk disappears -> offline and keeps height; simulator unreachable -> `unknown`, no offline
  incidents; heartbeat reading after 60 fake seconds.
- `test_wifi2ble_client.py`: use `httpx.MockTransport`; every mapping above; the key is
  absent from exception text and captured logs.
- `test_desk_repository.py` (needs `TEST_DATABASE_URL`; the fixture refuses a database name
  not ending in `_test`, runs migrations, truncates between tests): round trip, unique open
  incident, history order.

## Reference (read only, rewrite)

`git show refactor-trying:DeskSystemPROJECT/Data/desk_api_client.py` (payload validation,
key-safe errors) and `...:DeskSystemPROJECT/Domain/desk_faults.py` (fault mapping).

## Out of scope

HTTP desk routes, users, movement calls from any service.

## Gate

- [ ] `docker compose exec database createdb -U office smartoffice_test` (once).
- [ ] `docker compose up --build -d`; `docker compose exec backend pytest DeskSystemPROJECT/Tests -q`
      passes with **0 skipped**.
- [ ] `docker compose exec database psql -U office -d smartoffice -c "select desk_id,height_mm,connectivity,posture from desks"`
      shows 6 online desks.
- [ ] `select count(*) from desk_errors where kind='error_code'` is 0 on a fresh volume.
- [ ] PUT a height to the simulator on port 8001 with curl: readings show the movement and
      the final height.
- [ ] After 5 idle minutes each desk has about 5 more readings, not 300.
- [ ] `docker compose stop simulator`: desks become `unknown`; start it: `online` again.
- [ ] Backend logs contain no API key: `docker compose logs backend | grep -c "<key>"` is 0.

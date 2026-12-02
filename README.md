# Smart Office Desk Coordination (Group 7)

A Python backend coordinates simulated LINAK desks (WiFi2BLE simulator), stores data in
PostgreSQL, serves a React dashboard and talks to a Raspberry Pi Pico W that warns people
before a desk moves. The plan and the rules for contributors are in `AGENTS.md` and
`docs/plan/`.

## Prerequisites

- Git
- Docker Desktop, running

Python and Node do not need to be installed locally; everything runs in containers.

## Setup (once)

```bash
git clone --recurse-submodules <repository-url>
cd Group7-DeskSystem
# in an existing clone instead: git submodule update --init --recursive
cp .env.example .env
```

In `.env`, set `SIMULATOR_API_KEY` to one of the keys in
`wifi2ble-box-simulator/config/api_keys.json`. `DB_PASSWORD` must contain only letters and
digits. Never commit `.env`.

## Run

```bash
docker compose up --build -d
docker compose ps
```

| Service | Address |
| --- | --- |
| Dashboard | http://localhost:5173 |
| Backend API | http://localhost:8000/api/health |
| Simulator | `http://127.0.0.1:8001/api/v2/<key>/desks` |

Port 8000 is reachable from the local network so that the Pico can connect. Use only a
trusted network.

The backend runs without auto-reload. After changing backend code:
`docker compose restart backend`. The frontend reloads by itself.

Stop with `docker compose stop`; remove the containers with `docker compose down`
(add `-v` to also delete the database).

## Database

The backend applies the Alembic migrations every time it starts, then polls every desk about
once a second. To look at the stored state:

```bash
docker compose exec database psql -U office -d smartoffice -c "select desk_id,height_mm,connectivity,posture from desks"
```

## Accounts

There is no sign-up page. Create the first manager from the command line; the password is
asked twice and never shown:

```bash
docker compose exec backend python -m DeskSystemPROJECT.main create-user --role manager --name "Maja" --email maja@example.com
```

Use `--role user` for an ordinary account. A signed-in manager can also create accounts with
`POST /api/users` (try it at http://localhost:8000/docs). Sessions last `SESSION_HOURS`
(default 12) and survive a backend restart.

## Test

Backend tests run inside the backend container, which has Python 3.12, the pinned packages
and the environment variables the app needs at import. The repository tests need a separate
test database. Create it once per database volume:

```bash
docker compose exec database createdb -U office smartoffice_test
docker compose exec backend pytest DeskSystemPROJECT/Tests -q
```

The test fixture only accepts a database whose name ends in `_test` and empties its tables
between tests.

Frontend tests:

```bash
docker compose exec frontend npm test
```

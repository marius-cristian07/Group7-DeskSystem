# Stage 01: Skeleton, three layers, Docker

**Goal:** `docker compose up --build` starts database, simulator, backend and frontend, and
the layer rules are tested from the first commit.
**Requires:** stage 00 gate.

## Context

The base has empty `UI/`, `Domain/`, `Data/` packages, an empty
`DeskSystemPROJECT/DeskSystemPROJECT.py`, a Visual Studio project and the simulator
submodule. The simulator needs no packages but listens on localhost, ignores `SIGTERM`, lets
`data/desks_state.json` override flags and creates random extra desk IDs (F02, F06-F08).
The existing `.gitignore` already ignores `*.env`, `__pycache__/`, `.venv/`, `node_modules/`.

## Files

```text
.gitattributes  .dockerignore  .env.example  compose.yaml
.gitignore                      append only if something below is not ignored
README.md                       rewrite: prerequisites, setup, run, test commands
docker/simulator.Dockerfile     docker/simulator_entry.py
DeskSystemPROJECT/__init__.py   DeskSystemPROJECT/DeskSystemPROJECT.py
DeskSystemPROJECT/main.py       DeskSystemPROJECT/config.py
DeskSystemPROJECT/requirements.txt   DeskSystemPROJECT/Dockerfile
DeskSystemPROJECT/UI/routes/__init__.py  DeskSystemPROJECT/UI/routes/health.py
DeskSystemPROJECT/Tests/__init__.py  test_architecture.py  test_health.py
frontend/package.json  package-lock.json  vite.config.js  index.html  Dockerfile  .dockerignore
frontend/src/main.jsx  frontend/src/App.jsx
```

## Build

1. `config.py`: a `Settings` class (pydantic-settings) with `DATABASE_URL`, `SIMULATOR_URL`,
   `SIMULATOR_API_KEY`.
2. `main.py`: `create_app(settings=None, checks=None)` returns the FastAPI app; module level
   `app = create_app()` must not require a live database at import. Health checks are passed
   in as callables so the test can fake them.
3. `GET /api/health`: `database` is `ok` after `SELECT 1` with psycopg, otherwise the route
   answers 503 with `"database":"unreachable"`. `simulator` is `ok` if the desk list request
   succeeds within 2 s, otherwise `unreachable` (still 200). Put both check functions in
   `main.py` for now; stage 02 moves them into `Data/`. The URL or key is never logged.
4. `DeskSystemPROJECT.py`: only starts Uvicorn. It has the same name as its package, so a
   plain version fails with `'DeskSystemPROJECT' is not a package` (reproduced). Use exactly:

   ```python
   """Visual Studio start file: runs the backend from the repository root."""
   import sys
   from pathlib import Path

   here = Path(__file__).resolve().parent
   # This file has the same name as its package; make "DeskSystemPROJECT" mean the package.
   sys.path = [str(here.parent)] + [p for p in sys.path if Path(p or ".").resolve() != here]

   if __name__ == "__main__":
       import uvicorn

       uvicorn.run("DeskSystemPROJECT.main:app", port=8000)
   ```
5. Frontend: Vite + React. `App.jsx` fetches `/api/health` and prints the result.
   `vite.config.js`: `server.host true`, port 5173, `strictPort true`,
   `watch.usePolling true`, proxy `/api` to `process.env.VITE_PROXY_TARGET ||
   "http://localhost:8000"`. `package.json` scripts: `dev`, `build`, `test` (`vitest run
   --passWithNoTests`).
6. `.gitattributes`: `* text=auto eol=lf`, and mark `*.png`, `*.uf2` binary. Do not
   renormalise the submodule.
7. `.dockerignore`: `.git`, `**/.vs`, `**/.venv`, `**/__pycache__`, `**/node_modules`,
   `pico-firmware`, `.env`.

### `docker/simulator_entry.py` (use exactly this; it was tested natively)

```python
"""Start the untouched upstream simulator inside a container.

Upstream binds to localhost, ignores SIGTERM, lets a saved state file override
command line flags, and generates random IDs for extra desks. This wrapper fixes
those four things without editing the submodule.
"""
import http.server
import os
import random
import runpy
import signal
import sys

SIM_ROOT = os.environ.get("SIM_ROOT", "/sim")


class AllInterfacesServer(http.server.HTTPServer):
    def __init__(self, address, handler):
        super().__init__(("0.0.0.0", address[1]), handler)


# main.py does `from http.server import HTTPServer`, so patch before it runs.
http.server.HTTPServer = AllInterfacesServer
# `docker stop` sends SIGTERM; upstream only shuts down cleanly on KeyboardInterrupt.
signal.signal(signal.SIGTERM, signal.default_int_handler)

os.chdir(SIM_ROOT)  # upstream uses relative paths for config/ and data/
state_file = os.path.join("data", "desks_state.json")
if os.path.exists(state_file):
    os.remove(state_file)  # start fresh so that command line flags are honoured

random.seed(int(os.environ.get("SIM_SEED", "7")))  # same extra desk IDs every start
if os.environ.get("SIM_USER_SIMULATION", "0") != "1":
    sys.argv.append("--no-user-simulation")

main_py = os.path.join(SIM_ROOT, "simulator", "main.py")
sys.path.insert(0, os.path.dirname(main_py))
sys.argv[0] = main_py
runpy.run_path(main_py, run_name="__main__")
```

### `docker/simulator.Dockerfile`

```dockerfile
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SIM_ROOT=/sim
COPY wifi2ble-box-simulator/ /sim/
COPY docker/simulator_entry.py /opt/simulator_entry.py
ENTRYPOINT ["python", "/opt/simulator_entry.py"]
```

### `DeskSystemPROJECT/Dockerfile`

```dockerfile
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY DeskSystemPROJECT/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY DeskSystemPROJECT ./DeskSystemPROJECT
CMD ["uvicorn", "DeskSystemPROJECT.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### `frontend/Dockerfile`

```dockerfile
FROM node:22-alpine
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
CMD ["npm", "run", "dev"]
```

`frontend/.dockerignore` lists `node_modules` and `dist` (the root `.dockerignore` does not
apply to this build context).

### `compose.yaml`

```yaml
services:
  database:
    image: postgres:17
    environment:
      POSTGRES_DB: smartoffice
      POSTGRES_USER: office
      POSTGRES_PASSWORD: ${DB_PASSWORD:?set DB_PASSWORD in .env}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U office -d smartoffice"]
      interval: 3s
      timeout: 3s
      retries: 20

  simulator:
    build:
      context: .
      dockerfile: docker/simulator.Dockerfile
    command: ["--port", "8000", "--desks", "6", "--log-level", "WARNING",
              "--desk-collision-chance", "${SIM_COLLISION_CHANCE:-0}",
              "--desk-poweroff-chance", "${SIM_POWEROFF_CHANCE:-0}"]
    environment:
      SIM_USER_SIMULATION: ${SIM_USER_SIMULATION:-0}
      SIM_SEED: ${SIM_SEED:-7}
    ports:
      - "127.0.0.1:8001:8000"
    healthcheck:
      test: ["CMD", "python", "-c", "import socket; socket.create_connection(('127.0.0.1', 8000), 2).close()"]
      interval: 5s
      timeout: 3s
      retries: 10

  backend:
    build:
      context: .
      dockerfile: DeskSystemPROJECT/Dockerfile
    env_file: .env
    environment:
      DATABASE_URL: postgresql+psycopg://office:${DB_PASSWORD}@database:5432/smartoffice
      SIMULATOR_URL: http://simulator:8000
    ports:
      - "8000:8000"
    volumes:
      - ./DeskSystemPROJECT:/app/DeskSystemPROJECT
    depends_on:
      database:
        condition: service_healthy
      simulator:
        condition: service_healthy

  frontend:
    build: ./frontend
    environment:
      VITE_PROXY_TARGET: http://backend:8000
    ports:
      - "127.0.0.1:5173:5173"
    volumes:
      - ./frontend:/app
      - frontend_modules:/app/node_modules
    depends_on:
      - backend

volumes:
  postgres_data:
  frontend_modules:
```

Port 8000 is published on all interfaces so that the Pico can reach it. Use only a trusted
network. `DATABASE_URL` uses the SQLAlchemy form; when calling psycopg directly in stage 01,
strip `+psycopg`. `DB_PASSWORD` must be letters and digits only.

### `.env.example`

```dotenv
DB_PASSWORD=changeme123
# copy one entry from wifi2ble-box-simulator/config/api_keys.json
SIMULATOR_API_KEY=
SIM_COLLISION_CHANCE=0
SIM_POWEROFF_CHANCE=0
SIM_USER_SIMULATION=0
SIM_SEED=7
```

### `Tests/test_architecture.py` (use exactly this)

```python
"""Fails the build when a layer rule from docs/plan/01-architecture.md is broken."""
import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT.name
WEB_AND_DB = {"fastapi", "starlette", "pydantic", "sqlalchemy", "psycopg", "alembic", "httpx"}


def python_files(layer):
    return sorted((ROOT / layer).rglob("*.py"))


def imported_modules(path):
    package = [PACKAGE, *path.relative_to(ROOT).parts[:-1]]
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            module = ".".join(base + ([node.module] if node.module else []))
            yield from (f"{module}.{alias.name}" for alias in node.names)


def inside(module, prefix):
    return module == prefix or module.startswith(prefix + ".")


@pytest.mark.parametrize("path", python_files("Domain"), ids=str)
def test_domain_depends_only_on_itself_and_stdlib(path):
    for module in imported_modules(path):
        top = module.split(".")[0]
        allowed = inside(module, f"{PACKAGE}.Domain") or (
            top in sys.stdlib_module_names and top != "os"
        )
        assert allowed, f"{path.name} imports {module}"


@pytest.mark.parametrize("path", python_files("UI"), ids=str)
def test_ui_never_reaches_data(path):
    for module in imported_modules(path):
        assert not inside(module, f"{PACKAGE}.Data"), f"{path.name} imports {module}"
        assert module.split(".")[0] not in {"sqlalchemy", "psycopg", "alembic", "httpx"}, (
            f"{path.name} imports {module}"
        )
        assert not inside(module, f"{PACKAGE}.main"), f"{path.name} imports {module}"


@pytest.mark.parametrize("path", python_files("Data"), ids=str)
def test_data_never_reaches_ui(path):
    for module in imported_modules(path):
        assert not inside(module, f"{PACKAGE}.UI"), f"{path.name} imports {module}"
        assert module.split(".")[0] not in {"fastapi", "starlette"}, f"{path.name} imports {module}"


@pytest.mark.parametrize("path", python_files("Domain") + python_files("UI"), ids=str)
def test_only_the_engine_moves_desks(path):
    if path.name == "movement_engine.py":
        return
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in {"set_target", "stop_desk"}, f"{path.name} moves a desk"


@pytest.mark.parametrize("path", python_files("Domain"), ids=str)
def test_domain_uses_the_clock_port(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            owner = getattr(node.func.value, "id", getattr(node.func.value, "attr", ""))
            assert not (owner in {"datetime", "date"} and node.func.attr in {"now", "utcnow", "today"}), (
                f"{path.name} reads the system clock"
            )
```

## Tests

`test_health.py`: with fake checks, both ok -> 200; database failing -> 503; simulator
failing -> 200 with `unreachable`.

## Out of scope

Database tables, desk code, login, styling.

## Gate

- [ ] `cp .env.example .env`, add the key, `docker compose up --build -d`, `docker compose ps`
      shows four running services, database and simulator healthy.
- [ ] `curl http://localhost:8000/api/health` -> all `ok`.
- [ ] http://localhost:5173 shows the same result through the proxy.
- [ ] `curl http://127.0.0.1:8001/api/v2/<key>/desks` lists 6 IDs; after
      `docker compose restart simulator` the same 6 IDs.
- [ ] `docker compose exec backend pytest DeskSystemPROJECT/Tests -q` passes.
- [ ] Temporarily add `import sqlalchemy` to a file in `Domain/`: the test fails. Remove it.
- [ ] `docker compose stop` finishes within about 15 seconds.
- [ ] `git status` shows no `.env`, caches or leftovers; `git diff --submodule` is empty.
- [ ] A second team member repeats the first two items from a fresh clone.

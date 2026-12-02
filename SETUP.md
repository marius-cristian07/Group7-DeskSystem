# Run the desk system locally

Use PowerShell from the repository root. Install Git, Python 3.11 or newer, Node.js 22.12 or newer and PostgreSQL. On macOS or Linux the project interpreter is `.venv/bin/python`.

## First-time setup

```powershell
git submodule update --init --recursive
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm --prefix frontend ci
```

Create or select a PostgreSQL database owned by your local database role. Set its connection URL in the terminal that will start the app. Replace the placeholders with your own connection details. [Database and migration details](database/SETUP.md)

```powershell
$env:DATABASE_URL = 'postgresql://USERNAME:PASSWORD@127.0.0.1:5432/group7_desksystem'
python run.py --create-admin USERNAME
```

Replace the final `USERNAME` with the first application's Admin username. Enter and confirm a password of 8–128 characters at the private prompts. Bootstrap applies pending schema migrations. Once signed in, create further accounts under **Accounts**.

## Start and verify

1. Flash the project firmware onto the Pico W and connect its USB data cable. The backend automatically detects a single supported Pico and retries after a disconnect. If detection is ambiguous, set `$env:DESK_PICO_PORT = 'COM6'` to the actual port. [Wiring, firmware and physical checks](pico-firmware/README.md)
2. Run `python run.py` in the same terminal. The launcher starts the simulator on 8000, backend on 8080 and dashboard on 5173. If 8080 is reserved on a laptop, set e.g. `$env:DESK_BACKEND_PORT = '8085'` before launch. The frontend proxy follows that port.
3. Open [the dashboard](http://127.0.0.1:5173). Sign in as Admin, check the Pico connection and live desk heights, then create a User. Sign out and sign in as the User to claim a desk and save heights. The same board serves the active user's reminders and the room's movement warnings.
4. For a cleaning trial, create a daily cleaning schedule with a future start and return time, choose the desks and set the cleaning height above the return height. Keep the backend, simulator and connected Pico running across both times. Each leg starts its own red warning and allows cancellation. The dashboard can be closed while the scheduler runs. Check **Schedules → Recent scheduled runs** and **Faults** for blocked or incomplete runs.
5. Press Ctrl+C in the launcher terminal to stop all three services. PostgreSQL runs separately. Scheduling operates only while the launcher is running.

The workstation reminder defaults to 45 minutes of continuous sitting. Daytime sessions end at 18:00 in Europe/Copenhagen. A session started after 18:00 ends at midnight. Fresh logins restore saved preferences and offer the last desk for confirmation.

## Simulator and configuration

- Normal startup preserves desk state across clean restarts. Desks remain still until commanded. Each new nonzero trip has a 0.5% simulated collision probability and 0.1% simulated power-loss probability.
- `python run.py --stable-simulator` starts two fresh desks with random faults disabled. Add `--stable-desks N` to choose 2–50 desks. This still uses the configured office database.
- The backend checks the fleet roughly every three seconds. `DESK_HISTORY_INTERVAL_SECONDS` controls periodic database snapshots (default 60 seconds). Fault and activation changes also trigger snapshots. `CLEANING_SCHEDULER_ENABLED=0` pauses scheduled starts.
- The launcher reads the simulator key from the submodule. Keep database and simulator credentials in the backend environment. Set `DATABASE_URL` again in a new terminal. [Database setup](database/SETUP.md)
- If startup reports an occupied port, stop the other instance or select an available backend port. The startup readiness line distinguishes database, scheduler and Pico status. Missing Pico clearance blocks automatic movement.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
```

The optional launcher smoke test starts real local services, logs in, moves a simulated desk, verifies the reported height and checks shutdown. Use a disposable PostgreSQL database with a name ending in `_test`. Stop your application first so the three local ports are available.

```powershell
$env:TEST_DATABASE_URL = 'postgresql://USERNAME:PASSWORD@127.0.0.1:5432/group7_office_test'
$env:DESK_RUN_LIVE_TESTS = '1'
.\.venv\Scripts\python.exe -m pytest -q DeskSystemPROJECT/Tests/test_live_integration.py
Remove-Item Env:DESK_RUN_LIVE_TESTS
```

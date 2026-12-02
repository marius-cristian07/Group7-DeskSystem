# Group 7 · Smart Office Desk Coordination

A local React dashboard, Python service and PostgreSQL database coordinate simulated LINAK desks. A USB-connected Raspberry Pi Pico W warns the room before automatic movements and reminds the person at a claimed desk to stand.

Joining the project with a coding agent? Start with the [team handoff and starter prompt](docs/agent-handoff.md).

## Start the application

Complete [first-time setup](SETUP.md) to install dependencies, configure the database and create the first Admin. From the repository root, in a terminal with `DATABASE_URL` set, start the launcher.

```powershell
python run.py
```

On the first interactive launch, the terminal prompts for an Admin username and password if no Admin exists yet. Open [the local dashboard](http://127.0.0.1:5173) and sign in. The launcher prints database, scheduler and Pico readiness. Keep the terminal and computer running during a scheduled window. Ctrl+C stops the web application and simulator.

## What each role can do

| User | Admin |
| --- | --- |
| Claim a desk and save sitting and standing heights. On a fresh login, confirm the previous desk if available or choose another. | Monitor the live fleet and individual faults, place desks on the floor plan and review weekly usage and maintenance flags. |
| Check desk height, posture and continuous sitting time. Move to a saved height, acknowledge a reminder or snooze it for ten minutes. | Move a group, schedule a daily stand-up window or configure a cleaning raise and separate sitting return. |
| Cancel an automatic movement involving the claimed desk before dispatch. | Cancel an automatic movement, review interrupted runs and create User or Admin accounts. |

The default simulator moves desks only on command. Use `python run.py --stable-simulator` for two fresh desks and fault-free movement. The physical board is required to complete the automatic warning sequence. See [Pico firmware and wiring](pico-firmware/README.md) and [database setup](database/SETUP.md).

## Checks

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
```

The [setup guide](SETUP.md) covers the opt-in live launcher smoke test and its disposable database.

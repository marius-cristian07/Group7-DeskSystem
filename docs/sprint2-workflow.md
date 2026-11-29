# Desk CLI

From the repository root in the project Python environment, read desks or save independent snapshots using the configured simulator address and key. `sync` also needs a migrated database. A per-desk failure lets other desks finish. [Setup](../SETUP.md)

```powershell
python DeskSystemPROJECT/DeskSystemPROJECT.py show
python DeskSystemPROJECT/DeskSystemPROJECT.py sync
python DeskSystemPROJECT/DeskSystemPROJECT.py move --help
```

To move a simulator desk, use `move DESK_ID HEIGHT_MM --wait SECONDS` with an ID from `show` and an integer from 680 through 1320. The CLI posts to the backend on loopback port 8080 and shares dashboard reservations. Configure storage and the simulator on the backend. The finite, nonnegative wait defaults to two seconds. Zero takes an immediate follow-up reading.

Delivery can be accepted, rejected or unknown. A transport failure can follow delivery. Check the observed position and fault flags before another request. A stationary reading away from the target is reported as awaiting movement. Exit code 0 means the requested work succeeded, 1 reports failure or uncertainty, and argparse returns 2 for malformed arguments.
